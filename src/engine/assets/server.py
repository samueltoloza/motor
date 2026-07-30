"""AssetServer: la cara pública del sistema de assets (L2).

Orquesta base de datos, cocinado, IOThread y handles. Regla que gobierna
todo el módulo: **el hilo principal solo publica; el IOThread solo produce**
(docs/design/assets-v1.md §3–§5).
"""

import time
from dataclasses import dataclass
from pathlib import Path

from engine.assets.database import AssetDatabase, AssetRecord, content_hash
from engine.assets.errors import AssetError
from engine.assets.formats import MeshAsset, read_mesh, write_mesh
from engine.assets.gltf import import_glb
from engine.assets.handle import AssetState, Handle
from engine.assets.iothread import IOThread
from engine.core.log import get_logger

_log = get_logger("assets")

COOKED_DIR = Path(".motor") / "cooked"

# Cada cuántos sondeos se ignora el atajo (tamaño, mtime) y se hashea igual.
# A 60 fps son ~0,5 s: acota cuánto puede tardarse en detectar el caso raro
# de dos escrituras con idéntico tamaño y mtime.
FORCED_REHASH_POLLS = 30

# Prefijo que distingue las peticiones del vigilante de las cargas reales.
_WATCH_PREFIX = "\x00watch\x00"


@dataclass(slots=True, frozen=True)
class _Cooked:
    """Lo que el IOThread devuelve: la malla y con qué quedó cocinada."""

    mesh: MeshAsset
    cooked_rel: str
    content_hash: str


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
        "_bytes_loaded",
        "_db",
        "_handles",
        "_io",
        "_pending",
        "_published",
        "_reloads",
        "_watch",
        "_watch_hint",
        "_watch_inflight",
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
        self._pending: set[str] = set()
        self._watch: dict[str, str] = {}  # asset_id → hash visto por el vigilante
        self._watch_hint: dict[str, tuple[int, int]] = {}  # (tamaño, mtime): pista barata
        self._watch_seen: dict[str, tuple[str, int]] = {}  # antirrebote
        self._watch_inflight: set[str] = set()  # sondeos en vuelo en el IOThread
        self._watch_ticks = 0
        self._published = 0
        self._reloads = 0
        self._bytes_loaded = 0
        self.dev_mode = dev_mode
        self.last_poll_ms = 0.0

    # -- ciclo de vida -----------------------------------------------------

    def start(self) -> None:
        self._prune_cooked()
        self._io.start()

    def _prune_cooked(self) -> int:
        """Borra cocinados obsoletos. **Solo al arrancar**, antes de mapear nada.

        Cada versión del contenido produce un fichero distinto (el hash va en
        el nombre), así que sin poda se acumularían. Y tiene que ser al
        arrancar: un fichero ya mapeado no se puede borrar en Windows, que es
        justo por lo que los nombres llevan hash.
        """
        cooked_dir = self._db.root / COOKED_DIR
        if not cooked_dir.is_dir():
            return 0
        vivos = {r.cooked for r in self._db.records() if r.cooked}
        borrados = 0
        for path in cooked_dir.glob("*.mmesh"):
            if self._db.relative(path) not in vivos:
                try:
                    path.unlink()
                    borrados += 1
                except OSError:
                    pass  # en uso por otro proceso: se intentará en otro arranque
        if borrados:
            _log.info("podados %d cocinados obsoletos", borrados)
        return borrados

    def stop(self) -> None:
        """Se llama ANTES de cerrar features y GPU: pueden tener handles vivos."""
        self._io.stop()
        self._db.save()

    @property
    def database(self) -> AssetDatabase:
        return self._db

    # -- carga -------------------------------------------------------------

    def load(self, source: Path | str, *, priority: int = 100) -> Handle[MeshAsset]:
        """Pide un asset. **Nunca bloquea.**

        Si la cola está llena el handle vuelve en ``REJECTED`` y el llamante
        reintenta: la invariante del hot path manda sobre la contrapresión.
        """
        record = self._db.register(source, kind="mesh")
        handle = self._handles.get(record.asset_id)
        if handle is None:
            handle = Handle(record.asset_id, record.source)
            self._handles[record.asset_id] = handle
        if handle.state in (AssetState.LOADING, AssetState.READY):
            return handle
        self._submit(record, handle, priority=priority)
        return handle

    def _submit(self, record: AssetRecord, handle: Handle, *, priority: int) -> None:
        root = self._db.root
        source_rel = record.source
        asset_id = record.asset_id

        def work() -> _Cooked:
            """Corre EN EL IOThread: hashea, cocina si hace falta y devuelve la
            malla ya contigua, lista para subir sin más trabajo.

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
            digest = content_hash(source)
            cooked_rel = (COOKED_DIR / f"{asset_id}-{digest[:16]}.mmesh").as_posix()
            cooked_path = root / cooked_rel
            if not cooked_path.is_file():
                mesh = import_glb(source.read_bytes())
                write_mesh(cooked_path, mesh)
            return _Cooked(read_mesh(cooked_path), cooked_rel, digest)

        if self._io.submit(asset_id, work, priority=priority):
            handle._mark(AssetState.LOADING)
            self._pending.add(asset_id)
        else:
            handle._mark(AssetState.REJECTED, "cola de IO llena")

    # -- integración por frame --------------------------------------------

    def poll(self, budget_ms: float = 0.5) -> int:
        """Publica lo que el IOThread terminó. Se llama una vez por frame.

        El presupuesto acota cuántos resultados se integran; medir cuesta
        114 ns por comprobación, así que la medición nunca es el cuello
        (verificado por el panel).
        """
        t0 = time.perf_counter()
        self._io.pump()
        published = 0
        deadline = t0 + budget_ms / 1e3
        while True:
            # De uno en uno: drenar la cola entera y luego cortar por
            # presupuesto perdía los resultados sobrantes y sus handles se
            # quedaban en LOADING para siempre.
            result = self._io.next_result()
            if result is None:
                break
            if result.key.startswith(_WATCH_PREFIX):
                asset_id = result.key[len(_WATCH_PREFIX) :]
                if result.error or result.cancelled:
                    self._watch_inflight.discard(asset_id)
                else:
                    self._on_watch_result(asset_id, result.value)
                continue
            handle = self._handles.get(result.key)
            self._pending.discard(result.key)
            if handle is None:
                continue
            if result.cancelled:
                handle._mark(AssetState.CANCELLED)
            elif result.error:
                handle._mark(AssetState.FAILED, result.error)
            else:
                cooked: _Cooked = result.value
                record = self._db.get(result.key)
                record.cooked = cooked.cooked_rel
                record.content_hash = cooked.content_hash
                if result.key in self._watch:
                    self._watch[result.key] = cooked.content_hash
                # Publicación conjunta de dato y versión: el consumidor jamás
                # ve una versión nueva con un dato viejo.
                handle._publish(cooked.mesh)
                self._bytes_loaded += cooked.mesh.nbytes
                published += 1
            if time.perf_counter() >= deadline:
                break
        if self.dev_mode:
            self._check_changes()
        self._published = published
        self.last_poll_ms = (time.perf_counter() - t0) * 1e3
        return published

    # -- hot reload de assets ---------------------------------------------

    def watch(self, handle: Handle) -> None:
        """Vigila el fichero fuente de un handle (solo en modo dev)."""
        if not self.dev_mode:
            return
        record = self._db.get(handle.asset_id)
        self._watch[handle.asset_id] = record.content_hash

    def _check_changes(self) -> None:
        """Lanza el sondeo del vigilante **al IOThread** y consume su veredicto.

        El hilo del frame solo hace ``stat()`` (microsegundos) para decidir a
        quién merece la pena hashear; el ``content_hash`` —que lee el fichero
        entero— se hace en el IOThread. Hacerlo aquí costaba hasta 101 ms en
        un sondeo con un asset de 32 MiB: seis frames caídos, en el modo que
        es el de autoría por defecto. Es exactamente el bloqueo que esta fase
        existe para evitar, y el diseño §5 ya lo prohibía.
        """
        self._watch_ticks += 1  # por SONDEO, no por asset
        for indice, asset_id in enumerate(list(self._watch)):
            if asset_id in self._watch_inflight:
                continue
            record = self._db.get(asset_id)
            source = self._db.absolute(record.source)
            try:
                stat = source.stat()
            except OSError:
                continue
            hint = (stat.st_size, stat.st_mtime_ns)
            # El atajo no se toma en dos casos: con un antirrebote pendiente
            # (si no, el sondeo que confirma el fin de la escritura nunca
            # hashearía) y cada FORCED_REHASH_POLLS sondeos, desfasado por
            # asset para que la red de seguridad alcance a TODOS y no siempre
            # al mismo (el contador iba dentro del bucle y solo tocaba a uno).
            forzar = (self._watch_ticks + indice) % FORCED_REHASH_POLLS == 0
            if (
                not forzar
                and asset_id not in self._watch_seen
                and self._watch_hint.get(asset_id) == hint
            ):
                continue
            self._watch_hint[asset_id] = hint
            self._watch_inflight.add(asset_id)
            self._io.submit(
                _WATCH_PREFIX + asset_id,
                lambda p=source: content_hash(p),
                priority=200,  # la vigilancia jamás adelanta a una carga real
            )

    def _on_watch_result(self, asset_id: str, current: str) -> None:
        """Consume el hash calculado por el IOThread (hilo principal)."""
        self._watch_inflight.discard(asset_id)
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
        self._watch[asset_id] = current
        record = self._db.get(asset_id)
        record.content_hash = ""  # fuerza el re-cocinado
        handle = self._handles.get(asset_id)
        if handle is None:
            return
        self._reloads += 1
        _log.info("asset modificado, recargando: %s", record.source)
        self._submit(record, handle, priority=10)
        for dependent in self._db.dependents_of(asset_id):
            dep_handle = self._handles.get(dependent)
            if dep_handle is not None:
                self._submit(self._db.get(dependent), dep_handle, priority=20)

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
