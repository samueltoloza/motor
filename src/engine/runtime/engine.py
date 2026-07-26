"""El `Engine`: raíz de composición y ciclo del frame (L3).

Implementa Arquitectura §4 con la estructura que fijó el panel de Fase 4
(docs/design/frame-v1.md §3): orden de arranque normativo, cuatro fases
cronometradas siempre, escalera de GC y modos dev/perf con paridad testeable.
"""

import gc
import time
from dataclasses import dataclass, field

from engine.core import Application, EngineConfig, FrameStats, GcPolicy, RunMode, get_logger
from engine.ecs import World
from engine.jobs import Schedule

_log = get_logger("runtime")


@dataclass(slots=True, frozen=True, kw_only=True)
class GcLadderConfig:
    """Escalera de GC (Constitución §6 + hallazgo del panel).

    Con ``gc.disable()``, un ``collect(0)`` por frame solo PROMUEVE: gen1 y
    gen2 no se recolectarían nunca y la basura cíclica que sobreviva a un
    solo ciclo queda inmortal (medido: 8.008 objetos acumulados en 2.000
    frames). De ahí los tres peldaños.
    """

    enabled: bool = True
    gen0_threshold: int = 700  # puerta por ESTADO (gc.get_count), no por tiempo
    min_frames_between: int = 2  # nunca dos frames seguidos
    max_frames_without: int = 600  # garantiza uno cada N aunque no se dispare


@dataclass(slots=True, frozen=True, kw_only=True)
class FramePhaseStats:
    """Las tres partidas de Constitución §4, medidas por separado.

    El dt del reloj no sirve para el criterio: incluye la espera de vsync
    (Fase 2 midió 18,8 ms de backpressure en p99). Cuatro pares de
    ``perf_counter`` ≈ 0,8 µs por frame.
    """

    poll_ms: float = 0.0
    sim_ms: float = 0.0
    extract_ms: float = 0.0
    render_cpu_ms: float = 0.0
    render_wall_ms: float = 0.0
    gc_ms: float = 0.0
    bytes_extracted: int = 0
    instances: int = 0
    tables: int = 0

    @property
    def python_total_ms(self) -> float:
        """CPU de Python del frame, SIN esperas de driver.

        ``render_cpu_ms`` viene de ``RhiFrameStats.encode_ms``, no del reloj
        de pared: Fase 2 midió que la espera de vsync aterriza dentro de
        ``submit``, así que cronometrar la fase de render con perf_counter
        mediría el vsync (14 ms observados) en vez del motor (1,2 ms).
        ``render_wall_ms`` conserva el reloj de pared como contexto.
        """
        return self.poll_ms + self.sim_ms + self.extract_ms + self.render_cpu_ms + self.gc_ms


@dataclass(slots=True)
class EngineContext:
    """Lo que reciben los plugins al activarse (antes solo veían la App)."""

    app: Application
    world: World
    schedule: Schedule
    gfx: object | None
    window: object | None
    config: EngineConfig
    features: list = field(default_factory=list)


class Engine:
    """Compone y ejecuta el motor.

    Orden de arranque normativo (el freeze del GC debe ver la escena ya
    cargada; antes ocurría en ``start()``, con el mundo vacío):

        window → gfx → world → plugins/sistemas → schedule.build
               → carga de escena → apply_gc_policy → resync → run
    """

    __slots__ = (
        "_features",
        "_frames_since_gc",
        "_gc_ladder",
        "_headless",
        "_last_phase",
        "_scene_loaded",
        "app",
        "context",
        "depth",
        "gfx",
        "phase_stats",
        "schedule",
        "window",
        "world",
    )

    def __init__(
        self,
        config: EngineConfig | None = None,
        *,
        window_config=None,
        headless: bool = False,
        executor=None,
        gc_ladder: GcLadderConfig | None = None,
    ) -> None:
        config = config if config is not None else EngineConfig()
        self.app = Application(config)
        self._headless = headless
        self._gc_ladder = gc_ladder if gc_ladder is not None else GcLadderConfig()
        self._frames_since_gc = 0
        self._scene_loaded = False
        self._features: list = []
        self.phase_stats = FrameStats(capacity=config.stats_window)
        self._last_phase = FramePhaseStats()
        self.depth = None

        # dev = mundo con validaciones; perf = mundo desnudo (ADR-0006).
        self.world = World(debug=config.mode is RunMode.DEV)
        self.schedule = Schedule(executor=executor)

        if headless:
            self.window = None
            self.gfx = None
        else:
            from engine.platform import Window, WindowConfig
            from engine.rhi import create_graphics_context

            self.window = Window(window_config if window_config is not None else WindowConfig())
            self.gfx = create_graphics_context(self.window)
            self.window.on_resize = self._on_resize

        self.context = EngineContext(
            app=self.app,
            world=self.world,
            schedule=self.schedule,
            gfx=self.gfx,
            window=self.window,
            config=config,
            features=self._features,
        )

    # -- composición -------------------------------------------------------

    def add_system(self, fn) -> None:
        self.schedule.add(fn)

    def add_feature(self, feature) -> None:
        if self._headless:
            raise RuntimeError("un Engine headless no admite features de render")
        self._features.append(feature)

    def _on_resize(self, width: int, height: int) -> None:
        self.gfx.resize(width, height)
        if width > 0 and height > 0:
            self._create_depth(width, height)

    def _create_depth(self, width: int, height: int) -> None:
        from engine.rhi import TextureFormat, TextureUsage

        self.depth = self.gfx.create_texture(
            width=width,
            height=height,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="depth",
        )

    def load_scene(self, loader) -> None:
        """Puebla el mundo. Debe ocurrir DESPUÉS de build() y ANTES del freeze."""
        loader(self.world)
        self._scene_loaded = True

    def start(self, scene=None) -> None:
        """Arranque en el orden normativo, alcanzable por API pública.

        ``scene`` es el cargador que puebla el mundo; se invoca entre
        ``schedule.build()`` y la construcción de features, de modo que el
        freeze del GC vea la escena cargada y las features dimensionen sus
        buffers con las tablas ya pobladas. Sin este parámetro el orden que
        el diseño declara normativo no se podía obtener sin pilotear el
        arranque a mano (hallazgo del panel).
        """
        self.app.start(context=self.context)
        self.schedule.build(self.world)
        if scene is not None:
            self.load_scene(scene)
        if not self._headless:
            width, height = self.window.framebuffer_size
            self._create_depth(max(width, 1), max(height, 1))
            for feature in self._features:
                feature.build(self.world, self.gfx.surface_format)
        # Freeze con la escena ya cargada (Constitución §6.1).
        self.app.apply_gc_policy()
        self.app.begin_frame_loop()
        self.app.clock.resync()

    # -- frame -------------------------------------------------------------

    def step(self, dt: float) -> FramePhaseStats:
        """Un frame completo. Público para que los tests puedan pilotarlo."""
        poll_ms = 0.0
        if self.window is not None:
            t0 = time.perf_counter()
            self.window.poll_events()
            poll_ms = (time.perf_counter() - t0) * 1e3

        t0 = time.perf_counter()
        self.schedule.run(self.world, dt, self.app.clock.frame_index)
        sim_ms = (time.perf_counter() - t0) * 1e3

        extract_ms = render_wall_ms = render_cpu_ms = 0.0
        written = instances = tables = 0
        if self.gfx is not None:
            frame = self.gfx.begin_frame()
            if frame is not None:
                from engine.rhi import ColorAttachment, DepthAttachment, StoreOp

                t0 = time.perf_counter()
                for feature in self._features:
                    written += feature.extract(frame)
                    instances += getattr(feature, "instances", 0)
                    tables += getattr(feature, "tables", 0)
                extract_ms = (time.perf_counter() - t0) * 1e3

                t0 = time.perf_counter()
                render_pass = frame.render_pass(
                    colors=(
                        ColorAttachment(
                            target=frame.backbuffer, clear_value=(0.02, 0.02, 0.04, 1.0)
                        ),
                    ),
                    depth=DepthAttachment(texture=self.depth, store=StoreOp.DISCARD),
                    label="escena",
                )
                for feature in self._features:
                    feature.render(render_pass)
                render_pass.end()
                rhi_stats = frame.finish()
                render_wall_ms = (time.perf_counter() - t0) * 1e3
                # La partida presupuestaria es el ENCODE, no el reloj de pared:
                # este último incluye la espera de vsync (medido en Fase 2).
                render_cpu_ms = rhi_stats.encode_ms

        gc_ms = self._maybe_collect()
        stats = FramePhaseStats(
            poll_ms=poll_ms,
            sim_ms=sim_ms,
            extract_ms=extract_ms,
            render_cpu_ms=render_cpu_ms,
            render_wall_ms=render_wall_ms,
            gc_ms=gc_ms,
            bytes_extracted=written,
            instances=instances,
            tables=tables,
        )
        self._last_phase = stats
        self.phase_stats.record(stats.python_total_ms / 1e3)
        return stats

    def _maybe_collect(self) -> float:
        """Peldaño 0 de la escalera: oportunista, con puerta por ESTADO.

        La puerta no puede ser temporal: la espera de vsync aterriza dentro de
        ``submit`` (Fase 2), así que al llegar aquí la holgura del frame ya se
        consumió. ``gc.get_count()[0]`` sí predice el coste.
        """
        ladder = self._gc_ladder
        if not ladder.enabled or self.app.config.gc_policy is not GcPolicy.ENGINE:
            return 0.0
        if self.app.config.mode is not RunMode.PERF:
            return 0.0  # en dev el GC corre solo
        self._frames_since_gc += 1
        if self._frames_since_gc < ladder.min_frames_between:
            return 0.0
        forced = self._frames_since_gc >= ladder.max_frames_without
        if not forced and gc.get_count()[0] <= ladder.gen0_threshold:
            return 0.0
        t0 = time.perf_counter()
        gc.collect(0)
        self._frames_since_gc = 0
        return (time.perf_counter() - t0) * 1e3

    def collect_safe_point(self, generation: int = 1) -> float:
        """Peldaño 1/2: cambio de nivel, menú, fade. Explícito por contrato."""
        t0 = time.perf_counter()
        gc.collect(generation)
        return (time.perf_counter() - t0) * 1e3

    def run(self, frames: int | None = None) -> None:
        """Bucle principal hasta cierre de ventana o ``frames`` iteraciones."""
        if self.app.state.name == "CREATED":
            self.start()

        def frame_fn(dt: float) -> None:
            if self.window is not None and self.window.should_close:
                self.app.request_stop()
                return
            if frames is not None and self.app.clock.frame_index > frames:
                self.app.request_stop()
                return
            self.step(dt)

        try:
            self.app.run(frame_fn)
        finally:
            self.close()

    @property
    def last_frame(self) -> FramePhaseStats:
        return self._last_phase

    def close(self) -> None:
        """Punto ÚNICO de apagado, idempotente y seguro tras excepción.

        Incluye el apagado de la Application (unfreeze del GC, desactivación
        de plugins): antes solo ocurría desde ``Application.run()``, así que
        un anfitrión con bucle propio dejaba el GC congelado y los plugins
        vivos al terminar (hallazgo del panel).
        """
        self.schedule.shutdown()
        for feature in self._features:
            feature.close()
        # gfx antes que window: contrato de vida de Fase 2.
        if self.gfx is not None:
            self.gfx.close()
            self.gfx = None
        if self.window is not None:
            self.window.destroy()
            self.window = None
        self.app.shutdown()
