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

    def start(self, context: object = None) -> None:
        """Activa plugins. **No toca el GC** (ver ``apply_gc_policy``).

        ``context`` es lo que reciben los plugins en ``activate``; por defecto
        la propia Application. El Engine pasa un contexto más rico (world,
        schedule, gfx): sin este parámetro un plugin de L3 solo veía la
        Application y nunca el mundo — hallazgo del panel de Fase 4.
        """
        if self._state is not AppState.CREATED:
            raise RuntimeError(f"start() en estado {self._state.name}")
        self.plugins.activate_all(context if context is not None else self)
        self._state = AppState.STARTED

    def begin_frame_loop(self) -> None:
        """Activa la disciplina de GC del bucle (Constitución §6.2).

        Existe aparte de ``run()`` para que un anfitrión con bucle propio
        —una demo que controla la cámara, un editor, un test— obtenga la
        misma política sin reimplementarla. Sin esto, medir en «modo perf»
        con un bucle propio medía en realidad con el GC cíclico activo.
        """
        if (
            self.config.gc_policy is GcPolicy.ENGINE
            and self.config.mode is RunMode.PERF
            and gc.isenabled()
        ):
            gc.disable()
            self._gc_managed = True

    def end_frame_loop(self) -> None:
        """Revierte ``begin_frame_loop``. Idempotente."""
        if self._gc_managed:
            gc.enable()
            self._gc_managed = False

    def shutdown(self) -> None:
        """Apagado explícito e idempotente para anfitriones con bucle propio."""
        if self._state is AppState.STOPPED:
            return
        self.end_frame_loop()
        self._shutdown()

    def apply_gc_policy(self) -> None:
        """Congela lo vivo y deja el GC listo para el bucle.

        Se invoca **después de poblar la escena** (Constitución §6.1): el
        freeze debe abarcar los datos cargados, no solo el arranque vacío.
        Antes vivía dentro de ``start()``, que corre antes de que exista la
        escena — desviación que registraba el propio docstring y que el panel
        de Fase 4 elevó a bloqueante.
        """
        if self.config.gc_policy is not GcPolicy.ENGINE:
            return
        gc.collect()
        if self.config.mode is RunMode.PERF and not self._gc_frozen:
            gc.freeze()
            self._gc_frozen = True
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
        self.begin_frame_loop()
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
            self.end_frame_loop()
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
