"""AssetServer: la cara pública del sistema de assets (L2).

Orquesta base de datos, cocinado, IOThread y handles. Regla que gobierna
todo el módulo: **el hilo principal solo publica; el IOThread solo produce**
(docs/design/assets-v1.md §3–§5).
"""

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from engine.assets.database import AssetDatabase, AssetRecord, content_hash
from engine.assets.errors import AssetError
from engine.assets.formats import MESH_VERSION, MeshAsset, read_mesh, write_mesh
from engine.assets.gltf import import_glb
from engine.assets.handle import AssetState, Handle
from engine.assets.heightmaps import (
    HEIGHTMAP_VERSION,
    import_r16,
    read_heightmap,
    write_heightmap,
)
from engine.assets.images import TEXTURE_VERSION, TextureAsset, cook_image, read_texture_asset
from engine.assets.iothread import IOThread
from engine.assets.skeleton import (
    SKELETON_VERSION,
    SkeletonAsset,
    import_skeleton,
    read_skeleton,
    write_skeleton,
)

if TYPE_CHECKING:
    # Solo para la anotación del resultado. Importarlo de verdad ataría
    # `engine.assets` a `engine.terrain` sin necesidad: el servidor no
    # construye heightmaps, solo devuelve lo que `read_heightmap` le da.
    from engine.terrain import HeightMap


COOKED_DIR = Path(".motor") / "cooked"

# Sufijo del fuente → tipo de asset. El tipo NO se cablea en `load()`: hacerlo
# era lo que impedía que hubiera un segundo tipo de asset, y el sufijo es la
# única señal que el llamante ya da sin tener que declarar nada.
_KIND_POR_SUFIJO = {
    ".glb": "mesh",
    ".gltf": "mesh",
    ".png": "texture",
    ".tga": "texture",
    # `.r16` y no `.png`: un PNG en escala de grises ya mapea a `texture`, y un
    # heightmap no es una textura — se muestrea en CPU, con interpolación
    # bilineal propia y sin pasar por la GPU.
    ".r16": "heightmap",
}

# tipo → sufijo del cocinado.
_SUFIJO_COCINADO = {
    "mesh": ".mmesh",
    "texture": ".mtex",
    "skeleton": ".mskel",
    "heightmap": ".mheight",
}


def _clave(asset_id: str, kind: str) -> str:
    """La clave de un COCINADO, que no es la de un asset.

    Un `.glb` produce **dos** cocinados: su malla y su esqueleto (subsistema
    23a). Es la relación 1:N fuente→cocinado que exige C13, y hasta aquí el
    servidor no podía expresarla: handles, secuencias y trabajos de IO estaban
    todos indexados por `asset_id`, así que pedir el mismo fichero con dos
    `kind` distintos devolvía **el mismo handle** y el segundo pisaba al
    primero — sin error, y con el tipo equivocado dentro.

    El vigilante sigue indexado por `asset_id`, porque lo que se vigila es el
    FICHERO. Cuando cambia, se re-cocinan todos sus tipos.
    """
    return f"{asset_id}#{kind}"


def _version_cocinador(kind: str) -> int:
    """Versión del cocinador, **leída en el momento y no congelada**.

    Entra en la clave del cocinado: sin ella, subir una versión no re-cocina
    —el fuente no ha cambiado— y el lector rechaza el fichero viejo para
    siempre (3 de 3 arranques en FAILED, reproducido por el panel de 5b).

    Se lee aquí y no desde una tabla construida al importar porque una tabla
    congela el valor: subir la constante dejaría de cambiar la clave, que es
    exactamente el fallo que la clave existe para evitar.
    """
    if kind == "mesh":
        return MESH_VERSION
    if kind == "skeleton":
        return SKELETON_VERSION
    if kind == "heightmap":
        return HEIGHTMAP_VERSION
    return TEXTURE_VERSION


# Valores admitidos de la opción `compress` del `.meta`.
_COMPRESIONES = {None: False, "none": False, "bc1": True}


def _quiere_bc1(source: str, options: dict) -> bool:
    """Traduce la opción `compress` del `.meta`, **rechazando lo que no entiende**.

    Un `== "bc1"` a secas convertía cualquier otro valor en «no comprimir», así
    que un typo (`bc7`, `BC1`, `true`) dejaba la compresión apagada con **8× más
    téxeles** y sin un solo aviso: el único síntoma era la memoria. El `.meta` es
    un fichero que el diseño invita a editar a mano, y este módulo ya declara en
    otro sitio que un fallo cuyo único síntoma sea la memoria es inaceptable.

    Se evalúa **dentro del trabajo del IOThread**, no al encolarlo: así un typo
    deja ese asset en FAILED con su mensaje, en vez de tumbar el `poll` del
    frame o el `load` de quien no tiene nada que ver.
    """
    valor = options.get("compress")
    if valor not in _COMPRESIONES:
        raise AssetError(
            f"{source}: compress={valor!r} no se reconoce. "
            f"Valores admitidos: {', '.join(repr(v) for v in _COMPRESIONES if v is not None)}."
        )
    return _COMPRESIONES[valor]


def _kind_of(source: Path | str) -> str:
    sufijo = Path(source).suffix.lower()
    kind = _KIND_POR_SUFIJO.get(sufijo)
    if kind is None:
        raise AssetError(
            f"no hay cocinador para {sufijo or 'un fichero sin extensión'} ({source}). "
            f"Soportados: {', '.join(sorted(_KIND_POR_SUFIJO))}"
        )
    return kind


# Cada cuántos barridos se ignora el atajo (tamaño, mtime) y se hashea igual.
# Con el periodo de abajo son ~0,5 s: acota cuánto puede tardarse en detectar
# el caso raro de dos escrituras con idéntico tamaño y mtime.
FORCED_REHASH_SCANS = 5

# Cada cuántos sondeos se pide un barrido al IOThread. A 60 fps son ~100 ms:
# sobra para el criterio de 1 s y deja el hilo de IO al 10 % de ocupación con
# 32 assets vigilados.
WATCH_SCAN_PERIOD_POLLS = 6

# Clave única del barrido en la cola del IOThread.
_WATCH_KEY = "\x00watch\x00"


_Hint = tuple[int, int]


def _barrido(
    trabajo: list[tuple[str, str, _Hint | None]], basura: tuple[str, ...] = ()
) -> tuple[list[tuple[str, _Hint, str]], list[str]]:
    """Corre EN EL IOThread: hace stat de todos los vigilados y hashea los que
    cambiaron. Devuelve lo que cambió y qué basura consiguió borrar.

    Está aquí, y no en el hilo del frame, porque ``os.stat`` cuesta en Windows
    **37,6–40,4 µs de mediana** con una cola larguísima: **p99 187–232 µs y max
    249–366** sobre 6 rondas × 500 muestras en proceso limpio. Es un orden de
    magnitud más que en Linux y es una syscall: irreducible. El coste del
    barrido es lineal en el
    número de assets de la escena, que es justo lo que crece cuando el motor se
    usa de verdad.

    La versión anterior sondeaba en el hilo del frame con una ración del
    presupuesto. Funcionaba —el barrido se limitaba a 1–3 assets por sondeo—
    pero seguía costando 0,15 ms de mediana por un solo ``stat`` de 0,054: el
    resto era coste fijo de llamada y recuperación del GIL tras la syscall. Con
    el barrido aquí, el hilo del frame **no hace ni un syscall de fichero**.

    Un ``hint`` a ``None`` significa «hashea igual»: es como se fuerza el
    re-hash de un asset con antirrebote pendiente o cuando toca la red de
    seguridad contra dos escrituras de idéntico tamaño y mtime.
    """
    cambios = []
    for asset_id, ruta, hint_conocido in trabajo:
        # El hash va DENTRO del try, por asset. Estando fuera, un
        # PermissionError en un solo fichero —el lock que muchos exportadores
        # ponen mientras escriben— abortaba el barrido entero y ningún otro
        # asset se comprobaba: medido, 24 barridos muertos seguidos y un asset
        # sano que no tenía nada que ver quedándose con la malla vieja mientras
        # durase el bloqueo. Nada se pierde saltándolo: los hints solo se
        # actualizan en barridos que terminan bien, así que al liberarse el
        # lock el barrido siguiente detecta los dos cambios.
        try:
            st = os.stat(ruta)
            hint = (st.st_size, st.st_mtime_ns)
            if hint_conocido is not None and hint == hint_conocido:
                continue
            cambios.append((asset_id, hint, content_hash(Path(ruta))))
        except OSError:
            continue

    # Los cocinados obsoletos se borran AQUÍ y no en el hilo del frame, por la
    # misma razón que el resto del barrido: es I/O. Y se reintentan barrido tras
    # barrido porque en Windows el primer intento falla casi siempre — el
    # consumidor todavía tiene el memmap del asset anterior cuando `poll`
    # publica el nuevo, así que `unlink` da WinError 32. Medido: 5 de 5 fallidos
    # y `.motor/cooked` creciendo un fichero por recarga durante toda la sesión.
    borrados = []
    for ruta in basura:
        try:
            Path(ruta).unlink()
            borrados.append(ruta)
        except FileNotFoundError:
            borrados.append(ruta)  # ya no está: fuera de la lista igualmente
        except OSError:
            continue  # sigue mapeado; se reintenta en el próximo barrido
    return cambios, borrados


@dataclass(slots=True, frozen=True)
class _Cooked:
    """Lo que el IOThread devuelve: el asset y con qué quedó cocinado.

    ``seq`` es el número de secuencia POR ASSET del trabajo que lo produjo. Sin
    él, dos guardados encadenados publicaban el dato **viejo con la versión
    nueva**: `_on_watch_result` reenvía sin la guarda que `load()` sí tiene, el
    IOThread ejecuta con varios workers, y el handle publica en orden de
    terminación — así que el cocinado más lento de la versión anterior ganaba
    la versión más alta. El consumidor, que compara ``version`` para decidir si
    re-subir, no tenía forma de distinguirlo.
    """

    asset: MeshAsset | TextureAsset
    cooked_rel: str
    content_hash: str
    seq: int = 0


@dataclass(slots=True, frozen=True)
class AssetStats:
    handles: int = 0
    ready: int = 0
    failed: int = 0
    rejected: int = 0
    published_last_poll: int = 0
    poll_ms: float = 0.0
    reloads: int = 0
    bytes_loaded: int = 0
    diagnostics_dropped: int = 0
    stop_timeouts: int = 0


class AssetServer:
    """Carga assets sin bloquear el frame y los recarga en caliente.

    Uso::

        assets = AssetServer(root="proyecto")
        handle = assets.load("naves/caza.glb")   # devuelve YA
        ...
        assets.poll(budget_ms=0.5)               # una vez por frame
        malla, version = handle.snapshot()
    """

    __slots__ = (
        "_basura",
        "_bytes_loaded",
        "_db",
        "_handles",
        "_io",
        "_kinds",
        "_pending",
        "_published",
        "_published_seq",
        "_reloads",
        "_seq",
        "_watch",
        "_watch_hint",
        "_watch_paths",
        "_watch_scan_inflight",
        "_watch_seen",
        "_watch_ticks",
        "dev_mode",
        "last_poll_ms",
    )

    def __init__(self, root: Path | str, *, dev_mode: bool = True, max_queue: int = 256) -> None:
        self._db = AssetDatabase(root)
        self._db.load()
        self._io = IOThread(max_queue=max_queue)
        self._handles: dict[str, Handle] = {}
        # asset_id → tipos cocinados que alguien ha pedido de ese fuente.
        self._kinds: dict[str, set[str]] = {}
        self._pending: set[str] = set()
        # Cocinados obsoletos que todavía no se han podido borrar: en Windows
        # el consumidor suele tener el memmap vivo cuando `poll` publica el
        # reemplazo, así que el borrado se reintenta desde el IOThread.
        self._basura: set[str] = set()
        self._watch: dict[str, str] = {}  # asset_id → hash visto por el vigilante
        self._watch_paths: dict[str, str] = {}  # ruta absoluta resuelta una vez
        self._watch_hint: dict[str, tuple[int, int]] = {}  # (tamaño, mtime): pista barata
        self._watch_seen: dict[str, tuple[str, int]] = {}  # antirrebote
        self._watch_scan_inflight = False  # barrido en vuelo en el IOThread
        self._watch_ticks = 0
        self._seq: dict[str, int] = {}  # último trabajo enviado por asset
        self._published_seq: dict[str, int] = {}  # último publicado por asset
        self._published = 0
        self._reloads = 0
        self._bytes_loaded = 0
        self.dev_mode = dev_mode
        self.last_poll_ms = 0.0

    # -- ciclo de vida -----------------------------------------------------

    def start(self) -> None:
        if not self._io.running and (self._pending or self._watch_scan_inflight):
            # Un cierre que agotó el plazo puede haber terminado después.
            self._io.stop()
            self._integrate(float("inf"), closing=True)
        self._prune_cooked()
        self._io.start()

    def _prune_cooked(self) -> int:
        """Borra cocinados obsoletos. **Solo al arrancar**, antes de mapear nada.

        Cada versión del contenido produce un fichero distinto (el hash y la
        versión del cocinador van en el nombre), así que sin poda se
        acumularían. Y tiene que ser al arrancar: un fichero ya mapeado no se
        puede borrar en Windows, que es justo por lo que los nombres llevan
        hash.

        Se poda **todo lo que no esté referenciado**, sin filtrar por sufijo.
        La versión anterior hacía ``glob("*.mmesh")``, así que el cocinado de
        cualquier otro tipo de asset no se podaba jamás: el panel llevó
        ``.motor/cooked`` a 134 MB con cinco ediciones de una sola textura.
        El directorio es propiedad del motor; lo que no está en la base de
        datos es basura, incluidos los ``.tmp`` que dejó un cierre abrupto.

        Esto es la red de seguridad, **no** el mecanismo principal: lo que se
        queda obsoleto durante la sesión lo borra ``_descartar_cocinado`` en
        cuanto se publica el reemplazo. Aquí solo cae lo que sobrevivió a un
        cierre abrupto o lo que estaba mapeado y no se pudo borrar entonces.
        """
        cooked_dir = self._db.root / COOKED_DIR
        if not cooked_dir.is_dir():
            return 0
        # **H2.** Vivos son TODOS los cocinados del registro, no solo el del
        # tipo actual. Con `{r.cooked}` a secas, el `.mskel` de un `.glb` cuyo
        # último `load` fue de malla quedaba huérfano y esta poda lo borraba en
        # el arranque siguiente: re-importación en 5 de 5 sesiones.
        vivos = {r.cooked for r in self._db.records() if r.cooked}
        for r in self._db.records():
            vivos.update(v for v in r.cooked_by_kind.values() if v)
        borrados = 0
        for path in cooked_dir.iterdir():
            # `relative()` puede lanzar ValueError si el fichero desaparece
            # entre las dos llamadas internas de `realpath` —un `.tmp` en vuelo
            # de OTRO proceso sobre el mismo proyecto—, y entonces el prefijo
            # `\\?\` no se quita y la ruta deja de ser relativa a la raíz.
            # Medido: 9 de 114.147 podas con dos procesos. Estaba fuera de
            # cualquier try, así que abortaba AssetServer.start() entero.
            try:
                if not path.is_file():
                    continue
                huerfano = self._db.relative(path) not in vivos
            except ValueError, OSError:
                continue
            if huerfano:
                try:
                    path.unlink()
                    borrados += 1
                except OSError:
                    pass  # en uso por otro proceso: se intentará en otro arranque
        return borrados

    def _descartar_cocinado(self, cooked_rel: str, asset_id: str) -> None:
        """Marca para borrado el cocinado que acaba de quedar obsoleto.

        **No borra aquí.** El docstring anterior afirmaba que los huérfanos sí
        se pueden borrar en caliente («5 de 5 y 8 de 8»), y eso solo es cierto
        cuando **nadie sujeta el asset publicado**. Con un consumidor real —una
        `MaterialTable`, o cualquiera que guarde lo que `snapshot()` le dio— el
        memmap del `.mtex` anterior sigue vivo en el instante del `poll`, porque
        `Engine.step` publica *antes* de que las features extraigan. No es una
        carrera: es determinista, 5 de 5, y `.motor/cooked` crecía un fichero
        por recarga durante toda la sesión.

        Así que se encola y lo intenta el barrido, en el IOThread, tantas veces
        como haga falta. La poda del arranque sigue siendo la red final.
        """
        if not cooked_rel:
            return
        for otro in self._db.records():
            if otro.asset_id != asset_id and otro.cooked == cooked_rel:
                return  # compartido por contenido: no es basura
        self._basura.add(str(self._db.root / cooked_rel))

    def stop(self) -> None:
        """Se llama ANTES de cerrar features y GPU: pueden tener handles vivos."""
        self._io.stop()
        # Integrar en el hilo propietario, sin abrir otro ciclo de vigilancia.
        self._integrate(float("inf"), closing=True)
        self._db.save()

    @property
    def database(self) -> AssetDatabase:
        return self._db

    # -- carga -------------------------------------------------------------

    def load(
        self, source: Path | str, *, priority: int = 100, kind: str | None = None
    ) -> Handle[MeshAsset | TextureAsset]:
        """Pide un asset. **Nunca bloquea.**

        Si la cola está llena el handle vuelve en ``REJECTED`` y el llamante
        reintenta: la invariante del hot path manda sobre la contrapresión.

        ``kind`` se deriva del sufijo; el parámetro solo existe para el fuente
        que miente sobre su contenido, y se valida contra los cocinadores
        conocidos en vez de aceptarse a ciegas.
        """
        if kind is None:
            kind = _kind_of(source)
        elif kind not in _SUFIJO_COCINADO:
            raise AssetError(f"tipo de asset desconocido: {kind!r}")
        record = self._db.register(source, kind=kind)
        clave = _clave(record.asset_id, kind)
        self._kinds.setdefault(record.asset_id, set()).add(kind)
        handle = self._handles.get(clave)
        if handle is None:
            handle = Handle(record.asset_id, record.source)
            self._handles[clave] = handle
        # Refrescar la ruta vigilada AQUÍ y no en `_submit`: `register` soporta
        # el renombrado (mismo handle, `source` nuevo), pero `_watch_paths` se
        # congelaba en `watch()` y el barrido seguía haciendo `stat` sobre la
        # ruta muerta, cayendo en el `except OSError: continue`. Ni excepción,
        # ni log, ni cambio de estado: ese asset no volvía a detectar un cambio
        # nunca más. En `_submit` no vale, porque el `return` de abajo se
        # ejecuta antes cuando el handle ya está READY.
        if record.asset_id in self._watch:
            nueva = str(self._db.absolute(record.source))
            if self._watch_paths.get(record.asset_id) != nueva:
                self._watch_paths[record.asset_id] = nueva
                self._watch_hint.pop(record.asset_id, None)
        if handle.state in (AssetState.LOADING, AssetState.READY):
            return handle
        self._submit(record, handle, priority=priority, kind=kind)
        return handle

    def _submit(
        self, record: AssetRecord, handle: Handle, *, priority: int, kind: str | None = None
    ) -> bool:
        """Encola el cocinado. Devuelve si el IOThread lo aceptó.

        El booleano no es decorativo: el llamante que ya ha dado por vista una
        edición tiene que saber si el trabajo entró, o la pierde en silencio.
        """
        root = self._db.root
        source_rel = record.source
        asset_id = record.asset_id
        # El `kind` llega por parámetro y solo cae al del registro como
        # respaldo: `record.kind` es «el último tipo que alguien pidió» y con un
        # fuente de dos cocinados eso cambia bajo los pies del trabajo en vuelo.
        kind = kind if kind is not None else record.kind
        clave = _clave(asset_id, kind)
        # Copia: el trabajo corre en otro hilo y el registro es mutable.
        opciones = dict(record.options)
        self._seq[clave] = seq = self._seq.get(clave, 0) + 1

        def work() -> _Cooked:
            """Corre EN EL IOThread: hashea, cocina si hace falta y devuelve el
            asset ya contiguo, listo para subir sin más trabajo.

            Todo el I/O vive aquí, incluido el hash: leer 50 MB en el hilo
            principal para decidir si hay que cocinar sería exactamente el
            bloqueo que esta fase existe para evitar.

            El nombre del cocinado incluye el hash del contenido. No es una
            elegancia: en Windows el ``memmap`` de un consumidor mantiene el
            fichero abierto, así que re-cocinar sobre la misma ruta falla con
            «acceso denegado» y el hot reload no funcionaría. Con el hash en
            el nombre, cada versión es un fichero distinto y además la caché
            por contenido sale gratis.
            """
            source = root / source_rel
            comprimir = _quiere_bc1(source_rel, opciones)
            digest = content_hash(source)
            version, sufijo = _version_cocinador(kind), _SUFIJO_COCINADO[kind]
            # En la clave va TODO lo que determina el contenido cocinado: la
            # versión del cocinador y sus opciones, no solo el hash del fuente.
            # Con la versión fuera, subirla no re-cocina —el fuente no ha
            # cambiado— y el lector rechaza el fichero viejo para siempre. Con
            # las opciones fuera pasa lo mismo y peor: cambiar `compress` en el
            # `.meta` no re-cocinaría, y el `.mtex` RGBA8 anterior se leería sin
            # error alguno, así que la textura seguiría sin comprimirse y el
            # único síntoma sería la memoria.
            firma = "-bc1" if (kind == "texture" and comprimir) else ""
            cooked_rel = (
                COOKED_DIR / f"{asset_id}-v{version}{firma}-{digest[:16]}{sufijo}"
            ).as_posix()
            cooked_path = root / cooked_rel
            if kind == "mesh":
                if not cooked_path.is_file():
                    write_mesh(cooked_path, import_glb(source.read_bytes()))
                asset: MeshAsset | TextureAsset | SkeletonAsset | HeightMap = read_mesh(cooked_path)
            elif kind == "skeleton":
                if not cooked_path.is_file():
                    # **H3.** Aquí ponía `esqueleto, _clips, _piel = ...` y el
                    # cocinado se quedaba en 616 B con 0 clips y 0 pesos: por el
                    # servidor no había forma de animar ni deformar un personaje.
                    esqueleto, clips_, piel = import_skeleton(source.read_bytes())
                    write_skeleton(cooked_path, esqueleto, clips_, piel)
                asset = read_skeleton(cooked_path)
            elif kind == "heightmap":
                if not cooked_path.is_file():
                    # La escala viaja en el `.meta` porque un `.r16` no la lleva
                    # dentro: sus 65.535 niveles pueden ser 100 m o 4.000, y
                    # adivinarla daría un terreno plausible y equivocado.
                    alturas, texel = import_r16(
                        source.read_bytes(),
                        texel_size=float(opciones.get("texel_size", 1.0)),
                        height_scale=float(opciones.get("height_scale", 1.0)),
                    )
                    write_heightmap(cooked_path, alturas, texel_size=texel)
                asset = read_heightmap(cooked_path)
            else:
                if not cooked_path.is_file():
                    cook_image(source.read_bytes(), cooked_path, comprimir=comprimir)
                asset = read_texture_asset(cooked_path)
            return _Cooked(asset, cooked_rel, digest, seq)

        if self._io.submit(clave, work, priority=priority):
            handle._mark(AssetState.LOADING)
            self._pending.add(clave)
            return True
        handle._mark(AssetState.REJECTED, "cola de IO llena")
        return False

    # -- integración por frame --------------------------------------------

    def poll(self, budget_ms: float = 0.5) -> int:
        """Publica lo que el IOThread terminó. Se llama una vez por frame.

        El presupuesto acota cuántos resultados se integran; medir cuesta
        114 ns por comprobación, así que la medición nunca es el cuello
        (verificado por el panel).
        """
        t0 = time.perf_counter()
        self._io.pump()
        published = self._integrate(t0 + budget_ms * 1e-3)
        if self.dev_mode:
            self._check_changes()
        self._published = published
        self.last_poll_ms = (time.perf_counter() - t0) * 1e3
        return published

    def _integrate(self, deadline: float, *, closing: bool = False) -> int:
        published = 0
        while True:
            # De uno en uno: drenar la cola entera y luego cortar por
            # presupuesto perdía los resultados sobrantes y sus handles se
            # quedaban en LOADING para siempre.
            result = self._io.next_result()
            if result is None:
                break
            if result.key == _WATCH_KEY:
                self._watch_scan_inflight = False
                if not (closing or result.error or result.cancelled):
                    cambios, borrados = result.value
                    self._basura.difference_update(borrados)
                    for asset_id, hint, digest in cambios:
                        self._watch_hint[asset_id] = hint
                        self._on_watch_result(asset_id, digest)
                continue
            handle = self._handles.get(result.key)
            self._pending.discard(result.key)
            if handle is None:
                continue
            if result.cancelled:
                handle._mark(AssetState.CANCELLED)
                # El vigilante había aceptado el hash al enviar la recarga.
                # Tras cancelar, el mismo contenido debe poder reintentarse.
                if handle.asset_id in self._watch:
                    self._watch[handle.asset_id] = ""
                    self._watch_hint.pop(handle.asset_id, None)
                    self._watch_seen.pop(handle.asset_id, None)
            elif result.error:
                handle._mark(AssetState.FAILED, result.error)
            else:
                cooked: _Cooked = result.value
                # Descartar lo obsoleto ANTES de tocar nada: un cocinado más
                # lento de una versión anterior no puede pisar al más reciente.
                if cooked.seq <= self._published_seq.get(result.key, 0):
                    continue
                self._published_seq[result.key] = cooked.seq
                # `result.key` es la clave del COCINADO; el registro y el
                # vigilante van por asset. Confundirlos daba `AssetNotFound`
                # con el UUID y el tipo pegados, que es el síntoma sano de una
                # clave que se coló donde iba un identificador.
                record = self._db.get(handle.asset_id)
                # El cocinado se apunta bajo SU tipo además de en `cooked`, que
                # sigue siendo «el del último tipo pedido» (**H2**). `anterior`
                # se toma del mapa por tipo y no de `record.cooked`: con dos
                # tipos vivos, `record.cooked` puede ser el del otro, y
                # descartarlo aquí borraría un cocinado en uso.
                kind_publicado = result.key.rsplit("#", 1)[-1]
                anterior = record.cooked_by_kind.get(kind_publicado, "")
                record.cooked_by_kind[kind_publicado] = cooked.cooked_rel
                record.cooked = cooked.cooked_rel
                record.content_hash = cooked.content_hash
                if handle.asset_id in self._watch:
                    self._watch[handle.asset_id] = cooked.content_hash
                # Publicación conjunta de dato y versión: el consumidor jamás
                # ve una versión nueva con un dato viejo.
                handle._publish(cooked.asset)
                self._bytes_loaded += cooked.asset.nbytes
                published += 1
                # Justo DESPUÉS de publicar: es el instante en que muere por
                # refcount la última referencia al memmap anterior. Sin esto
                # `.motor/cooked` crecía sin techo dentro de la sesión —medido:
                # 4,8 MB por guardado, 43,6 MB tras ocho ediciones de un solo
                # asset— porque la poda solo corría en `start()`.
                self._descartar_cocinado(anterior, result.key)
            if time.perf_counter() >= deadline:
                break
        return published

    # -- hot reload de assets ---------------------------------------------

    def watch(self, handle: Handle) -> None:
        """Vigila el fichero fuente de un handle (solo en modo dev)."""
        if not self.dev_mode:
            return
        record = self._db.get(handle.asset_id)
        self._watch[handle.asset_id] = record.content_hash
        # La ruta absoluta se resuelve UNA vez: hacerlo en el barrido costaba
        # 15 µs por asset y por sondeo en construcción de Path, encima de los
        # 35,8 µs irreducibles del propio stat.
        self._watch_paths[handle.asset_id] = str(self._db.absolute(record.source))

    def _check_changes(self) -> None:
        """Decide si toca pedir un barrido al IOThread. **No hace I/O.**

        Todo el coste de fichero —el ``stat`` y el ``content_hash``— vive en
        ``_barrido``, que corre en el IOThread. Aquí solo se construye la lista
        de trabajo y se encola, así que el coste en el hilo del frame es
        constante y no depende del número de assets de la escena.

        Nunca hay dos barridos en vuelo: si el anterior no ha vuelto, este
        sondeo no pide nada. Así la cola no se llena de trabajo redundante
        cuando el IOThread va por detrás.
        """
        if not self._watch or self._watch_scan_inflight:
            return
        self._watch_ticks += 1
        if self._watch_ticks % WATCH_SCAN_PERIOD_POLLS:
            return
        # El atajo (tamaño, mtime) no se toma en dos casos: con un antirrebote
        # pendiente —si no, el barrido que confirma el fin de la escritura
        # nunca hashearía— y cada FORCED_REHASH_SCANS barridos, como red de
        # seguridad contra dos escrituras de idéntico tamaño y mtime.
        forzar_todo = (self._watch_ticks // WATCH_SCAN_PERIOD_POLLS) % FORCED_REHASH_SCANS == 0
        trabajo = [
            (
                asset_id,
                self._watch_paths[asset_id],
                None
                if (forzar_todo or asset_id in self._watch_seen)
                else self._watch_hint.get(asset_id),
            )
            for asset_id in self._watch
        ]
        self._watch_scan_inflight = True
        # Si el submit se RECHAZA (cola llena), hay que bajar la bandera: el
        # flag solo se limpia al recibir el resultado, y de un trabajo que no
        # se encoló no llega ninguno. Un rechazo transitorio de un tick dejaba
        # el vigilante MUERTO para el resto del proceso, sin excepción, sin log
        # y sin que ningún estado lo delatara: el hot reload —el titular de
        # esta fase— dejaba de funcionar en silencio.
        basura = tuple(self._basura)
        if not self._io.submit(
            _WATCH_KEY,
            lambda t=trabajo, b=basura: _barrido(t, b),
            priority=200,  # la vigilancia jamás adelanta a una carga real
        ):
            self._watch_scan_inflight = False

    def _on_watch_result(self, asset_id: str, current: str) -> None:
        """Consume el hash calculado por el IOThread (hilo principal)."""
        known = self._watch.get(asset_id)
        if known is None or current == known:
            self._watch_seen.pop(asset_id, None)
            return
        # Antirrebote: leer un fichero mientras se escribe devuelve datos
        # incompletos (medido: 6 lecturas incompletas de 7 sobre un fichero
        # de 8 MB durante su escritura, que es el caso COMÚN de guardar desde
        # un exportador). Se exige ver el mismo hash dos veces.
        seen_hash, times = self._watch_seen.get(asset_id, ("", 0))
        if seen_hash != current or times < 1:
            self._watch_seen[asset_id] = (current, times + 1 if seen_hash == current else 1)
            return
        self._watch_seen.pop(asset_id, None)
        record = self._db.get(asset_id)
        # Todos los cocinados de este fuente, no solo uno: un `.glb` editado
        # invalida su malla Y su esqueleto, y recargar solo el primero deja al
        # segundo con datos de otra versión del fichero.
        tipos = sorted(self._kinds.get(asset_id, {record.kind}))
        handles = [(k, self._handles.get(_clave(asset_id, k))) for k in tipos]
        handles = [(k, h) for k, h in handles if h is not None]
        if not handles:
            self._watch[asset_id] = current
            return
        # Se observan recargas y rechazos en stats(). Escribir en un
        # manejador compartido aquí podría bloquear también el frame.
        # El vigilante NO da por visto el contenido nuevo hasta que el trabajo
        # está encolado. Al revés —que es como estaba— un rechazo por cola llena
        # dejaba a `_watch` creyendo que ya conocía ese hash, así que no lo
        # volvía a reportar: esa edición se perdía **sin excepción y sin log**,
        # y el handle se quedaba con el dato viejo. Es el mismo fallo que el
        # barrido ya tenía corregido veinte líneas más arriba, y al submit de la
        # recarga se le había quedado sin poner. Alcanzable con el `max_queue`
        # por defecto: un cambio de rama que toque más de 256 assets vigilados
        # perdió 44 de 300 ediciones, medido.
        record.content_hash = ""  # fuerza el re-cocinado
        # Si CUALQUIERA de los tipos no entra en la cola, no se da por visto el
        # hash: al contrario, el tipo rechazado se quedaría con el dato viejo
        # para siempre, que es el fallo que este submit ya tenía corregido para
        # el caso de un solo tipo.
        if not all(self._submit(record, h, priority=10, kind=k) for k, h in handles):
            return
        self._watch[asset_id] = current
        self._reloads += 1
        for dependent in self._db.dependents_of(asset_id):
            for k in sorted(self._kinds.get(dependent, ())):
                dep_handle = self._handles.get(_clave(dependent, k))
                if dep_handle is not None:
                    self._submit(self._db.get(dependent), dep_handle, priority=20, kind=k)

    # -- introspección -----------------------------------------------------

    def stats(self) -> AssetStats:
        io = self._io.stats()
        return AssetStats(
            handles=len(self._handles),
            ready=sum(1 for h in self._handles.values() if h.ready),
            failed=sum(1 for h in self._handles.values() if h.state is AssetState.FAILED),
            rejected=io.rejected,
            published_last_poll=self._published,
            poll_ms=self.last_poll_ms,
            reloads=self._reloads,
            bytes_loaded=self._bytes_loaded,
            diagnostics_dropped=io.diagnostics_dropped,
            stop_timeouts=io.stop_timeouts,
        )

    def wait_until_ready(self, handle: Handle, timeout: float = 10.0) -> bool:
        """Bombea el poll hasta que el handle esté listo. **Solo para carga
        inicial y tests**: bloquea, así que jamás en el frame loop."""
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            self.poll(budget_ms=1000.0)
            if handle.state in (AssetState.READY, AssetState.FAILED, AssetState.CANCELLED):
                return handle.ready
            if handle.state is AssetState.REJECTED:
                record = self._db.get(handle.asset_id)
                self._submit(record, handle, priority=0)
            time.sleep(0.002)
        raise AssetError(f"timeout esperando {handle.source}")
