"""Identidad y base de datos de assets (L2).

Dos nombres por asset (docs/design/assets-v1.md §2): un **UUID estable** que
sobrevive renombrados y movimientos, y una **ruta relativa** que es la
identidad de autoría. El vínculo vive en un `.meta` junto al fichero.

La invalidación es **por hash de contenido**, no por mtime: el panel de
diseño midió que 159 de 200 escrituras consecutivas comparten `st_mtime_ns`
en este sistema de ficheros, así que el mtime pierde cambios. El mtime solo
se usa como pista barata para decidir a quién hashear.
"""

import json
import os
import uuid
from dataclasses import dataclass, field
from hashlib import blake2b
from pathlib import Path

from engine.assets.errors import AssetError, AssetNotFound, DependencyCycle
from engine.core.log import get_logger

_log = get_logger("assets.db")

type AssetId = str  # UUID en forma canónica: legible en el .meta y en git

_META_SUFFIX = ".meta"
_DB_RELATIVE = Path(".motor") / "assets.json"
_HASH_CHUNK = 1 << 20


def content_hash(path: Path) -> str:
    """Hash del contenido (blake2b de stdlib). Es la verdad sobre si cambió."""
    digest = blake2b(digest_size=16)
    with path.open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(slots=True)
class AssetRecord:
    """Lo que la base de datos sabe de un asset."""

    asset_id: AssetId
    source: str  # ruta relativa a la raíz del proyecto
    kind: str  # "mesh", "texture", …
    content_hash: str = ""
    mtime_ns: int = 0  # solo pista: el hash es la verdad
    cooked: str = ""  # ruta relativa del artefacto cocinado del `kind` actual
    #: Cocinados **por tipo**. Un `.glb` produce una malla y un esqueleto
    #: (subsistema 23a), y con un solo `cooked` por registro el segundo pisaba
    #: al primero: al arrancar, la poda veía huérfano el cocinado del otro tipo
    #: y lo borraba, así que se re-importaba en **cada sesión**. Medido sobre un
    #: `.glb` que no cambia: 6 sesiones seguidas escriben `['mesh','skel']` y
    #: luego `['mesh']` cinco veces — **re-cocinado en 5 de 5 arranques**, contra
    #: 0 escrituras en el control de un solo tipo. Coste: 1,415 ms por arranque
    #: en el glb de banco (1,025 y 0,838 en los otros dos).
    #:
    #: No hay corrupción: el asset publicado siempre es correcto. Es desperdicio
    #: silencioso, y es específico de la relación 1:N que estrena la fase (H2).
    cooked_by_kind: dict = field(default_factory=dict)
    dependencies: tuple[AssetId, ...] = ()
    # Opciones de cocinado declaradas en el `.meta`. Existen porque la
    # compresión BC1 **no se puede aplicar a ciegas**: mide 43,4 dB en albedo
    # difuso y 13,0 en bordes duros saturados (UI, atlas de texto), que es
    # basura visible. La decisión es por asset, así que viaja con el asset.
    options: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {
            "id": self.asset_id,
            "source": self.source,
            "kind": self.kind,
            "hash": self.content_hash,
            "mtime_ns": self.mtime_ns,
            "cooked": self.cooked,
            "cooked_by_kind": dict(self.cooked_by_kind),
            "deps": list(self.dependencies),
            "options": self.options,
        }

    @staticmethod
    def from_json(data: dict) -> AssetRecord:
        return AssetRecord(
            asset_id=data["id"],
            source=data["source"],
            kind=data["kind"],
            content_hash=data.get("hash", ""),
            mtime_ns=data.get("mtime_ns", 0),
            cooked=data.get("cooked", ""),
            # Una base de datos anterior a H2 no trae el mapa. Se siembra con lo
            # único que se sabe —el cocinado del tipo persistido— en vez de
            # dejarlo vacío: así la primera sesión tras el cambio conserva el
            # cocinado que ya existía en vez de re-cocinarlo por la migración.
            cooked_by_kind=dict(
                data.get("cooked_by_kind")
                or ({data["kind"]: data["cooked"]} if data.get("cooked") else {})
            ),
            dependencies=tuple(data.get("deps", ())),
            options=dict(data.get("options", {})),
        )


class AssetDatabase:
    """Registro de assets, sus artefactos cocinados y sus dependencias."""

    __slots__ = ("_by_id", "_by_source", "_dependents", "root")

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        self._by_id: dict[AssetId, AssetRecord] = {}
        self._by_source: dict[str, AssetId] = {}
        # Grafo INVERSO: quién depende de quién. Es el que permite invalidar
        # en cascada cuando cambia una dependencia.
        self._dependents: dict[AssetId, set[AssetId]] = {}

    # -- rutas -------------------------------------------------------------

    def relative(self, path: Path | str) -> str:
        """Ruta relativa a la raíz, con separadores normalizados."""
        p = Path(path)
        if p.is_absolute():
            p = p.resolve().relative_to(self.root)
        return p.as_posix()

    def absolute(self, relative: str) -> Path:
        return self.root / relative

    def cooked_path(self, record: AssetRecord) -> Path:
        return self.root / record.cooked if record.cooked else self.root / ".motor" / "cooked"

    # -- registro ----------------------------------------------------------

    def register(self, source: Path | str, kind: str) -> AssetRecord:
        """Da de alta un asset (o devuelve el existente), leyendo o creando
        su `.meta`. El UUID vive en el `.meta`, no en la base de datos: por
        eso mover el par (asset + meta) no rompe ninguna referencia."""
        rel = self.relative(source)
        absolute = self.absolute(rel)
        if not absolute.is_file():
            raise AssetNotFound(f"no existe el fichero fuente: {rel}")

        # El `.meta` se lee SIEMPRE, también cuando el asset ya está en la base
        # de datos. Con el atajo por ruta delante, las opciones de cocinado que
        # persistió la sesión anterior ganaban al `.meta` del disco: editar el
        # `.meta` para pedir compresión no surtía efecto **nunca**, ni
        # reiniciando, y el único síntoma habría sido la memoria. Cuesta leer
        # ~100 bytes una vez por asset y por sesión.
        meta_path = absolute.with_name(absolute.name + _META_SUFFIX)
        options: dict = {}
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            asset_id = meta["id"]
            options = dict(meta.get("options", {}))
        else:
            asset_id = str(uuid.uuid4())
            _write_atomic(meta_path, json.dumps({"id": asset_id, "kind": kind}, indent=2))
            _log.debug("nuevo asset %s → %s", rel, asset_id)

        existing_id = self._by_source.get(rel)
        if existing_id is not None:
            existente = self._by_id[existing_id]
            existente.options = options
            self._refrescar_kind(existente, kind)
            return existente

        record = self._by_id.get(asset_id)
        if record is not None and record.source != rel:
            # Movido o DUPLICADO: la diferencia es si el original sigue ahí.
            # Sin esta comprobación, copiar un asset con su .meta hacía que
            # el segundo se aliasara silenciosamente sobre el primero y
            # devolviera la malla equivocada.
            if self.absolute(record.source).is_file():
                raise AssetError(
                    f"{rel} reutiliza el UUID de {record.source}: parece una copia con "
                    f"su .meta. Borra el .meta duplicado para que se genere uno nuevo."
                )
            _log.info("asset %s movido: %s → %s", asset_id, record.source, rel)
            self._by_source.pop(record.source, None)
            record.source = rel
        elif record is None:
            record = AssetRecord(asset_id=asset_id, source=rel, kind=kind)
            self._by_id[asset_id] = record
        record.options = options
        self._refrescar_kind(record, kind)
        self._by_source[rel] = asset_id
        return record

    def _refrescar_kind(self, record: AssetRecord, kind: str) -> None:
        """El tipo del registro sigue al que pide el llamante, no al persistido.

        ``kind`` solo se usaba al **construir** un registro nuevo, y se persiste
        en `assets.json`. Dos consecuencias, las dos medidas:

        - un `.glb` renombrado a `.png` (con su `.meta`) se resolvía por la rama
          de movimiento conservando `kind='mesh'`, y `load('cubo.png')` devolvía
          **READY con un `MeshAsset`**: quien pidió una textura por el sufijo se
          llevaba una malla, sin un solo aviso, y el fallo aparecía lejos.
        - una sola llamada equivocada a `load(p, kind='mesh')` sobre un `.png`
          fijaba `kind='mesh'` en `assets.json` **para siempre**: el llamante
          correcto no conseguía cargarla nunca más, ni reiniciando, y no había
          API para corregirlo salvo borrar la base de datos a mano.

        Al cambiar el tipo, el cocinado anterior deja de ser válido: es de otro
        formato. Se olvida para que se re-cocine en vez de leerse con el lector
        equivocado.
        """
        if record.kind == kind:
            return
        _log.info("asset %s cambia de tipo: %s → %s", record.source, record.kind, kind)
        record.kind = kind
        # **H2.** Esto ponía los dos a vacío, y con la relación 1:N eso no es
        # «olvidar un cocinado inválido» sino «olvidar el del otro tipo», que es
        # perfectamente válido y está en disco. Ahora se **recuerda** por tipo:
        # si hay cocinado para el que se pide, se recupera; si no, queda vacío y
        # se cocina, que es el comportamiento que este método buscaba.
        record.cooked = record.cooked_by_kind.get(kind, "")
        if not record.cooked:
            record.content_hash = ""

    def get(self, asset_id: AssetId) -> AssetRecord:
        record = self._by_id.get(asset_id)
        if record is None:
            raise AssetNotFound(f"UUID desconocido: {asset_id}")
        return record

    def by_source(self, source: Path | str) -> AssetRecord:
        rel = self.relative(source)
        asset_id = self._by_source.get(rel)
        if asset_id is None:
            raise AssetNotFound(f"ruta no registrada: {rel}")
        return self._by_id[asset_id]

    def records(self):
        """Todos los registros. Para poda de cocinados y herramientas."""
        return tuple(self._by_id.values())

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, asset_id: AssetId) -> bool:
        return asset_id in self._by_id

    # -- dependencias ------------------------------------------------------

    def set_dependencies(self, asset_id: AssetId, deps: tuple[AssetId, ...]) -> None:
        """Declara de qué depende un asset y mantiene el grafo inverso."""
        record = self.get(asset_id)
        for dep in deps:
            if dep not in self._by_id:
                raise AssetError(f"{asset_id} depende de un asset no registrado: {dep}")
        for old in record.dependencies:
            self._dependents.get(old, set()).discard(asset_id)
        record.dependencies = deps
        for dep in deps:
            self._dependents.setdefault(dep, set()).add(asset_id)
        self._check_cycles(asset_id)

    def _check_cycles(self, start: AssetId) -> None:
        """Un ciclo es error explícito, jamás algo que se tolere en silencio."""
        stack = [(start, (start,))]
        seen: set[AssetId] = set()
        while stack:
            current, chain = stack.pop()
            for dep in self._by_id[current].dependencies:
                if dep == start:
                    raise DependencyCycle(f"ciclo de dependencias: {' → '.join((*chain, dep))}")
                if dep not in seen:
                    seen.add(dep)
                    stack.append((dep, (*chain, dep)))

    def dependents_of(self, asset_id: AssetId) -> frozenset[AssetId]:
        """Quiénes hay que reimportar si este asset cambia (transitivo)."""
        out: set[AssetId] = set()
        pending = [asset_id]
        while pending:
            current = pending.pop()
            for dependent in self._dependents.get(current, ()):
                if dependent not in out:
                    out.add(dependent)
                    pending.append(dependent)
        return frozenset(out)

    # -- estado de cocinado ------------------------------------------------

    def needs_cook(self, record: AssetRecord) -> bool:
        """¿Hay que (re)cocinar? Decide **siempre por hash**.

        Sin atajo por mtime: un mtime igual NO prueba que el contenido sea el
        mismo — medido, 159 de 200 escrituras consecutivas comparten
        ``st_mtime_ns``, así que el atajo devolvía «no hace falta cocinar»
        sobre ficheros que sí habían cambiado. El coste de leer se paga en el
        IOThread, nunca en el hilo del frame.
        """
        source = self.absolute(record.source)
        if not source.is_file():
            return False
        if not record.cooked or not (self.root / record.cooked).is_file():
            return True
        return content_hash(source) != record.content_hash

    def mark_cooked(self, record: AssetRecord, cooked: Path) -> None:
        source = self.absolute(record.source)
        record.content_hash = content_hash(source)
        record.mtime_ns = source.stat().st_mtime_ns
        record.cooked = self.relative(cooked)

    # -- persistencia ------------------------------------------------------

    def save(self) -> None:
        """Escritura atómica: un fallo a mitad no deja la base corrupta."""
        path = self.root / _DB_RELATIVE
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "assets": [r.to_json() for r in self._by_id.values()]}
        _write_atomic(path, json.dumps(payload, indent=1))

    def load(self) -> int:
        """Carga la base si existe. Reconstruible desde los .meta si falta."""
        path = self.root / _DB_RELATIVE
        if not path.is_file():
            return 0
        data = json.loads(path.read_text(encoding="utf-8"))
        for entry in data.get("assets", ()):
            record = AssetRecord.from_json(entry)
            self._by_id[record.asset_id] = record
            self._by_source[record.source] = record.asset_id
        for record in self._by_id.values():
            for dep in record.dependencies:
                self._dependents.setdefault(dep, set()).add(record.asset_id)
        return len(self._by_id)

    def stats(self) -> dict[str, int]:
        return {
            "assets": len(self._by_id),
            "cooked": sum(1 for r in self._by_id.values() if r.cooked),
            "with_dependencies": sum(1 for r in self._by_id.values() if r.dependencies),
        }


def _write_atomic(path: Path, text: str) -> None:
    """Temporal + os.replace: nunca se ve un fichero a medio escribir."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
