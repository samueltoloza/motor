"""Ciclo de vida de la aplicación (L1).

``Application`` orquesta: arranque (plugins, política GC), bucle de frames y
apagado limpio. No sabe de ventanas ni de render: el callback de frame decide
qué ocurre; L0 se compone desde fuera (ejemplos, o el Engine de fases
posteriores).

La política de GC implementa la Constitución §6 y respeta el ADR-0006: solo
toca ``gc`` global si la configuración lo autoriza (``GcPolicy.ENGINE``) y
solo aplica freeze/disable en ``RunMode.PERF``.
"""

import enum
import gc
from collections.abc import Callable

from engine.core.clock import FrameClock, FrameStats
from engine.core.config import EngineConfig, GcPolicy, RunMode
from engine.core.events import EventBus
from engine.core.log import get_logger
from engine.core.plugins import PluginRegistry

_log = get_logger("lifecycle")


class AppState(enum.Enum):
    CREATED = "created"
    STARTED = "started"
    RUNNING = "running"
    STOPPED = "stopped"


class Application:
    """Instancia raíz del motor: config, eventos, reloj, plugins y bucle."""

    __slots__ = (
        "_gc_frozen",
        "_gc_managed",
        "_state",
        "_stop_requested",
        "clock",
        "config",
        "events",
        "plugins",
        "stats",
    )

    def __init__(self, config: EngineConfig | None = None) -> None:
        self.config = config if config is not None else EngineConfig()
        self.events = EventBus()
        self.clock = FrameClock(max_dt=self.config.max_frame_dt)
        self.stats = FrameStats(capacity=self.config.stats_window)
        self.plugins = PluginRegistry()
        self._state = AppState.CREATED
        self._stop_requested = False
        self._gc_managed = False
        self._gc_frozen = False

    @property
    def state(self) -> AppState:
        return self._state

    def start(self) -> None:
        """Activa plugins y aplica la política GC.

        Con ``GcPolicy.ENGINE`` + ``RunMode.PERF``, ``gc.freeze()`` congela
        **todo lo vivo en este instante**, incluidos los objetos que el
        anfitrión creara antes de ``start()``; se revierte en el apagado.
        Cuando exista carga de escenas, el punto de freeze se moverá tras la
        carga (Constitución §6.1) — desviación registrada en Fase 1.
        """
        if self._state is not AppState.CREATED:
            raise RuntimeError(f"start() en estado {self._state.name}")
        self.plugins.activate_all(self)
        if self.config.gc_policy is GcPolicy.ENGINE:
            # Todo lo vivo tras el arranque es de larga vida: fuera del GC.
            gc.collect()
            if self.config.mode is RunMode.PERF:
                gc.freeze()
                self._gc_frozen = True
        self._state = AppState.STARTED
        _log.info(
            "%s arrancada (modo=%s, gc=%s)",
            self.config.app_name,
            self.config.mode.value,
            self.config.gc_policy.value,
        )

    def request_stop(self) -> None:
        self._stop_requested = True

    def run(self, frame_fn: Callable[[float], None]) -> None:
        """Bucle principal: llama ``frame_fn(dt)`` hasta ``request_stop()``."""
        if self._state is AppState.CREATED:
            self.start()
        if self._state is not AppState.STARTED:
            raise RuntimeError(f"run() en estado {self._state.name}")
        self._state = AppState.RUNNING
        gc_frame_managed = (
            self.config.gc_policy is GcPolicy.ENGINE and self.config.mode is RunMode.PERF
        )
        if gc_frame_managed and gc.isenabled():
            gc.disable()
            self._gc_managed = True
        clock = self.clock
        stats = self.stats
        clock.resync()  # descarta el tiempo transcurrido entre start() y run()
        try:
            while not self._stop_requested:
                dt = clock.tick()
                frame_fn(dt)
                # Telemetría con el dt real, jamás el clampeado: el p99
                # normativo existe para ver los stalls, no para taparlos.
                stats.record(clock.last_raw_dt)
        finally:
            if self._gc_managed:
                gc.enable()
                self._gc_managed = False
            self._shutdown()

    def collect_at_safe_point(self, generation: int = 0) -> int:
        """Recolección manual en un punto seguro (Constitución §6.2).

        Para fades, menús o cambios de nivel en modo rendimiento. Devuelve el
        número de objetos recolectados.
        """
        return gc.collect(generation)

    def _shutdown(self) -> None:
        try:
            self.plugins.deactivate_all(self)
        finally:
            if self._gc_frozen:
                gc.unfreeze()
                self._gc_frozen = False
            self._state = AppState.STOPPED
        _log.info(
            "%s detenida tras %d frames (p50=%.2f ms, p99=%.2f ms)",
            self.config.app_name,
            self.clock.frame_index,
            self.stats.p50_ms,
            self.stats.p99_ms,
        )
