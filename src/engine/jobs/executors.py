"""Ejecutores intercambiables del schedule (L2).

El secuencial es **el contrato** (ADR-0005): determinista y base de todos los
presupuestos. El ThreadPool es un experimento cuyo valor se mide y se publica;
ambos recorren las mismas etapas y aplican comandos en la misma barrera, sin
lo cual producirían estados distintos ante cualquier cambio estructural.
"""

import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor as _Pool

from engine.core.log import get_logger

_log = get_logger("jobs.executor")


class Executor(ABC):
    """Ejecuta los sistemas de una etapa (sin conflictos entre sí)."""

    @abstractmethod
    def run_stage(self, stage: list, world, timings: dict[str, float] | None) -> None: ...

    def prepare(self, stages: list[list]) -> None:  # noqa: B027 — hook opcional
        """Oportunidad de reservar recursos en build(). No todos la necesitan."""

    def shutdown(self) -> None:  # noqa: B027 — hook opcional
        """Libera recursos. El secuencial no tiene ninguno que liberar."""

    @property
    def name(self) -> str:
        return type(self).__name__


class SequentialExecutor(Executor):
    """Orden de registro estricto dentro de cada etapa. Determinista."""

    __slots__ = ()

    def run_stage(self, stage: list, world, timings: dict[str, float] | None) -> None:
        from engine.jobs.schedule import invoke

        if timings is None:
            for entry in stage:
                invoke(entry, world)
        else:
            for entry in stage:
                t0 = time.perf_counter()
                invoke(entry, world)
                timings[entry.name] = (time.perf_counter() - t0) * 1e3


class ThreadPoolExecutor(Executor):
    """Los miembros de una etapa en paralelo, barrera entre etapas.

    Experimental (ADR-0005 §2.2): bajo GIL solo rinde donde numpy lo suelta.
    Las etapas de un solo sistema se ejecutan en línea — repartir a un worker
    para esperarlo inmediatamente solo añade latencia.
    """

    __slots__ = ("_pool", "_workers")

    def __init__(self, workers: int | None = None) -> None:
        self._workers = workers
        self._pool: _Pool | None = None

    def prepare(self, stages: list[list]) -> None:
        widest = max((len(s) for s in stages), default=1)
        workers = self._workers if self._workers is not None else widest
        if workers > 1:
            self._pool = _Pool(max_workers=workers, thread_name_prefix="motor-job")
            _log.info("ThreadPoolExecutor con %d workers (etapa más ancha: %d)", workers, widest)

    def run_stage(self, stage: list, world, timings: dict[str, float] | None) -> None:
        from engine.jobs.schedule import invoke

        # Sin pool (workers<=1, o tras shutdown) el fallback debe recorrer la
        # etapa ENTERA. La versión anterior ejecutaba solo stage[0] y
        # descartaba los demás sistemas en silencio: con workers=1 —la
        # configuración natural para comparar 1 hilo contra N, que ADR-0005
        # exige medir— dos tercios de la simulación no corrían y el resultado
        # parecía más rápido (crítica reproducida por el panel).
        if self._pool is None or len(stage) == 1:
            if timings is None:
                for entry in stage:
                    invoke(entry, world)
            else:
                for entry in stage:
                    t0 = time.perf_counter()
                    invoke(entry, world)
                    timings[entry.name] = (time.perf_counter() - t0) * 1e3
            return
        futures = [self._pool.submit(invoke, entry, world) for entry in stage]
        error: BaseException | None = None
        for future in futures:
            try:
                future.result()
            except BaseException as exc:
                error = error or exc
        if error is not None:
            raise error

    def shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True)
            self._pool = None
