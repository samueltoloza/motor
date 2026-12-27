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
        "_activation_context",
        "_gc_frozen",
        "_gc_managed",
        "_manual_step",
        "_starting",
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
        self._activation_context = None
        self._starting = False
        self._manual_step = False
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
        if self._state is not AppState.CREATED or self._starting:
            raise RuntimeError(f"start() en estado {self._state.name}")
        self._starting = True
        try:
            self.plugins.activate_all(context if context is not None else self)
        finally:
            self._starting = False
        self._activation_context = context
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

    def begin_manual_step(self) -> None:
        """Diferir la parada hasta la barrera de un paso dirigido por el anfitrión."""
        if self._manual_step or self._state is not AppState.STARTED:
            raise RuntimeError("no se puede iniciar otro paso manual")
        self._manual_step = True

    def end_manual_step(self) -> None:
        self._manual_step = False

    def shutdown(self) -> None:
        """Apagado explícito e idempotente para anfitriones con bucle propio."""
        if self._starting:
            raise RuntimeError("no se puede cerrar durante la activación de plugins")
        if self._state is AppState.RUNNING or self._manual_step:
            self.request_stop()
            return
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
        if self.config.mode is RunMode.PERF and not self._gc_frozen and not gc.get_freeze_count():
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

    @property
    def stop_requested(self) -> bool:
        """Permite terminar el paso actual sin iniciar otro en la misma iteración."""
        return self._stop_requested

    @staticmethod
    def validate_frames(frames: int | None) -> None:
        if frames is not None and (type(frames) is not int or frames < 0):
            raise ValueError("frames debe ser un entero no negativo")

    def run(self, frame_fn: Callable[[float], None], *, frames: int | None = None) -> None:
        """Ejecutar como máximo `frames` ciclos desde esta llamada, sin un tick de salida."""
        self.validate_frames(frames)
        if self._state is AppState.CREATED:
            self.start()
        if self._manual_step or self._state is not AppState.STARTED:
            raise RuntimeError(f"run() en estado {self._state.name}")
        self._state = AppState.RUNNING
        clock = self.clock
        stats = self.stats
        try:
            self.begin_frame_loop()
            clock.resync()
            while not self._stop_requested and frames != 0:
                if frames is not None:
                    frames -= 1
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
        # Un plugin que llame a shutdown al desactivarse ya no puede entrar otra vez.
        self._state = AppState.STOPPED
        try:
            context = self._activation_context
            self._activation_context = None
            self.plugins.deactivate_all(self if context is None else context)
        finally:
            if self._gc_frozen:
                gc.unfreeze()
                self._gc_frozen = False
        _log.info(
            "%s detenida tras %d frames (p50=%.2f ms, p99=%.2f ms)",
            self.config.app_name,
            self.clock.frame_index,
            self.stats.p50_ms,
            self.stats.p99_ms,
        )
