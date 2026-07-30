"""IOThread: carga y cocinado fuera del hilo del frame (L2).

Topología y reglas normativas (docs/design/assets-v1.md §4), todas nacidas
de una medición del panel:

- **El cruce hilo principal → loop es ``call_soon_threadsafe``**, nunca un
  método de ``asyncio.Queue`` desde otro hilo: medido, esa vía «funciona»
  pero con 580 ms de latencia mediana.
- Las peticiones viajan por una ``queue.Queue`` de stdlib (0,94 µs por put,
  17× más barato) y se avisa al loop **una vez por lote**, no por petición.
- **Todo el trabajo pesado ocurre aquí**, incluido dejar los arrays
  contiguos: lo que cruza de vuelta está listo para subir a GPU, de modo
  que integrar en el frame sea O(1) (medido: 0,267 µs por swap).
- ``TaskGroup`` **no** envuelve cargas independientes: su semántica es «un
  hijo que lanza cancela a sus hermanos», y eso colgaba las cargas sanas.
  Cada tarea captura lo suyo.
"""

import asyncio
import queue
import threading
import time
from dataclasses import dataclass, field

from engine.core.log import get_logger

_log = get_logger("assets.io")


@dataclass(slots=True, order=True)
class Request:
    """Petición de trabajo. ``priority`` menor = antes."""

    priority: int
    sequence: int
    key: str = field(compare=False)
    work: object = field(compare=False)  # callable sin argumentos, corre en el IOThread


@dataclass(slots=True)
class Result:
    key: str
    value: object = None
    error: str = ""
    cancelled: bool = False
    seconds: float = 0.0


@dataclass(slots=True, frozen=True)
class IoStats:
    submitted: int = 0
    completed: int = 0
    failed: int = 0
    cancelled: int = 0
    rejected: int = 0
    queue_depth: int = 0
    inflight: int = 0


class IOThread:
    """Hilo dedicado con su event loop. Propiedad del Engine, **no daemon**.

    No daemon a propósito: un hilo daemon muere a mitad de una escritura de
    fichero cuando el proceso acaba. El apagado es explícito y ordenado.
    """

    __slots__ = (
        "_cancelled",
        "_completed",
        "_failed",
        "_inflight",
        "_loop",
        "_max_queue",
        "_rejected",
        "_requests",
        "_results",
        "_running",
        "_sequence",
        "_started",
        "_submitted",
        "_thread",
    )

    def __init__(self, max_queue: int = 256) -> None:
        self._requests: queue.PriorityQueue[Request] = queue.PriorityQueue()
        self._results: queue.SimpleQueue[Result] = queue.SimpleQueue()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._running = False
        self._max_queue = max_queue
        self._sequence = 0
        self._submitted = 0
        self._completed = 0
        self._failed = 0
        self._cancelled = 0
        self._rejected = 0
        self._inflight = 0

    # -- ciclo de vida -----------------------------------------------------

    def start(self) -> None:
        if self._running:
            return
        # Limpiar el Event es obligatorio para poder reiniciar: si queda
        # activo de un ciclo anterior, wait() vuelve al instante con _loop
        # todavía a None, y el stop() siguiente no encuentra loop que parar —
        # el hilo (no daemon a propósito) queda huérfano en run_forever y el
        # proceso ya no puede terminar. Reproducido 5 de 5 veces.
        self._started.clear()
        self._running = True
        self._thread = threading.Thread(target=self._run, name="motor-io", daemon=False)
        self._thread.start()
        if not self._started.wait(timeout=5.0):
            self._running = False
            raise RuntimeError("el IOThread no arrancó en 5 s")
        _log.info("IOThread arrancado")

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._started.set()
        try:
            self._loop.run_forever()
        finally:
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            if pending:
                self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop.close()

    def stop(self, timeout: float = 5.0) -> None:
        """Apagado ordenado: cancela lo pendiente y espera al hilo."""
        if not self._running:
            return
        self._running = False
        loop = self._loop
        if loop is not None:
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                _log.warning("el IOThread no paró en %.1fs", timeout)
        self._thread = None
        self._loop = None
        _log.info("IOThread detenido")

    @property
    def running(self) -> bool:
        return self._running

    # -- envío de trabajo --------------------------------------------------

    def submit(self, key: str, work, *, priority: int = 100) -> bool:
        """Encola trabajo. **Nunca bloquea**: devuelve False si está llena.

        La invariante «load() no bloquea» del hot path manda sobre la cola
        acotada; la contrapresión se expresa rechazando, no esperando.
        """
        if not self._running:
            return False
        if self._requests.qsize() >= self._max_queue:
            self._rejected += 1
            return False
        self._sequence += 1
        self._requests.put(Request(priority, self._sequence, key, work))
        self._submitted += 1
        return True

    def pump(self) -> None:
        """Avisa al loop de que hay trabajo. **Una vez por frame**, no por
        petición: el despertar es lo caro, encolar no."""
        loop = self._loop
        if loop is not None and self._running and not self._requests.empty():
            loop.call_soon_threadsafe(self._drain_requests)

    def _drain_requests(self) -> None:
        """Corre EN el loop: saca peticiones y lanza una tarea por cada una."""
        while True:
            try:
                request = self._requests.get_nowait()
            except queue.Empty:
                return
            self._inflight += 1
            asyncio.get_running_loop().create_task(self._execute(request))

    async def _execute(self, request: Request) -> None:
        """Cada tarea captura lo SUYO: un fallo no cancela a sus hermanas."""
        started = time.perf_counter()
        try:
            value = await asyncio.to_thread(request.work)
        except asyncio.CancelledError:
            self._cancelled += 1
            self._inflight -= 1
            self._results.put(Result(key=request.key, cancelled=True))
            raise
        except BaseException as exc:
            self._failed += 1
            self._inflight -= 1
            self._results.put(Result(key=request.key, error=f"{type(exc).__name__}: {exc}"))
            _log.exception("fallo cargando %s", request.key)
            return
        self._completed += 1
        self._inflight -= 1
        self._results.put(
            Result(key=request.key, value=value, seconds=time.perf_counter() - started)
        )

    # -- recogida (hilo principal) ----------------------------------------

    def next_result(self) -> Result | None:
        """Saca UN resultado, o None si no hay. No bloquea jamás.

        De uno en uno a propósito: drenar la cola entera y luego cortar por
        presupuesto **perdía** los resultados no procesados y dejaba sus
        handles en LOADING para siempre. Lo que no se consume se queda en la
        cola y lo recoge el frame siguiente.
        """
        try:
            return self._results.get_nowait()
        except queue.Empty:
            return None

    def stats(self) -> IoStats:
        return IoStats(
            submitted=self._submitted,
            completed=self._completed,
            failed=self._failed,
            cancelled=self._cancelled,
            rejected=self._rejected,
            queue_depth=self._requests.qsize(),
            inflight=self._inflight,
        )
