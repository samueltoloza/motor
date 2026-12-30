"""El `Engine`: raíz de composición y ciclo del frame (L3).

Implementa Arquitectura §4 con la estructura que fijó el panel de Fase 4
(docs/design/frame-v1.md §3): orden de arranque normativo, cuatro fases
cronometradas siempre, escalera de GC y modos dev/perf con paridad testeable.
"""

import gc
import math
import time
from dataclasses import dataclass, field

from engine.core import (
    Application,
    AppState,
    EngineConfig,
    FrameStats,
    GameClock,
    GcPolicy,
    RunMode,
    get_logger,
)
from engine.ecs import SystemPhase, World
from engine.jobs import Schedule

_log = get_logger("runtime")

# Presupuesto de la integración de assets por frame (Constitución §4, sale de
# la partida «resto»). Diseño assets-v1.md §7.
ASSETS_BUDGET_MS = 0.5

# Frames que el gameplay recién recargado debe sobrevivir antes de que se
# apague el schedule anterior. Un `build()` correcto no garantiza que el
# cuerpo de un sistema no reviente en el primer frame.
QUARANTINE_FRAMES = 2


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

    events_ms: float = 0.0  # bombeo de eventos de la ventana
    input_ms: float = 0.0  # consolidación de teclado y ratón
    assets_ms: float = 0.0  # integración de assets cargados
    sim_ms: float = 0.0
    extract_ms: float = 0.0
    render_cpu_ms: float = 0.0
    render_wall_ms: float = 0.0
    gc_ms: float = 0.0
    bytes_extracted: int = 0
    instances: int = 0
    tables: int = 0
    # `draws` viene de la RHI, no del motor: es lo ÚNICO que distingue «se
    # dibujó» de «se abrió el pass y no se emitió nada». La revisión de la
    # Fase 6b midió que el ataque de instalación pasaba con `render` convertido
    # en no-op —0 draws, 0 instancias, pantalla en el color de limpieza— porque
    # nadie miraba este número.
    draws: int = 0
    frame_index: int = 0
    status: str = "idle"
    surface_size: tuple[int, int] | None = None
    render_size: tuple[int, int] | None = None
    passes: int = 0
    creations_in_frame: int = 0
    readback_bytes: int = 0
    wall_frame: int = 0
    simulation_frame: int = 0
    simulation_steps: int = 0
    dropped_steps: int = 0
    interpolation_fraction: float = 1.0
    presentation_ms: float = 0.0

    @property
    def rendered(self) -> bool:
        """Se terminó un frame gráfico, aunque la escena solo contuviera un borrado."""
        return self.status == "rendered"

    @property
    def poll_ms(self) -> float:
        """Alias histórico de ``events_ms`` (antes colisionaba con assets)."""
        return self.events_ms

    @property
    def python_total_ms(self) -> float:
        """CPU de Python del frame, SIN esperas de driver.

        ``render_cpu_ms`` viene de ``RhiFrameStats.encode_ms``, no del reloj
        de pared: Fase 2 midió que la espera de vsync aterriza dentro de
        ``submit``, así que cronometrar la fase de render con perf_counter
        mediría el vsync (14 ms observados) en vez del motor (1,2 ms).
        ``render_wall_ms`` conserva el reloj de pared como contexto.
        """
        return (
            self.events_ms
            + self.input_ms
            + self.assets_ms
            + self.sim_ms
            + self.presentation_ms
            + self.extract_ms
            + self.render_cpu_ms
            + self.gc_ms
        )


@dataclass(slots=True, kw_only=True)
class EngineContext:
    """Lo que reciben los plugins al activarse (antes solo veían la App).

    ``kw_only`` porque es API pública y ya la mordió: al ganar ``input`` en
    medio, una construcción posicional de siete campos **seguía funcionando**
    con todo desplazado —``ctx.input`` devolvía el ``EngineConfig``— y el fallo
    no aparecía hasta que alguien tocaba ``ctx.config.<algo>``.
    """

    app: Application
    world: World
    schedule: Schedule
    gfx: object | None
    window: object | None
    input: object | None
    config: EngineConfig
    features: list = field(default_factory=list)
    surface: object | None = None
    _game_clock: GameClock | None = field(default=None, repr=False)
    simulation_frame: int = 0
    # Controles efímeros. Se reinician antes de cada before_frame.
    input_state: object | None = None
    wall_dt: float = 0.0
    cancel_frame: bool = False
    render_enabled: bool = True
    end_batch: bool = False

    @property
    def game_clock(self) -> GameClock | None:
        """El reloj asignado al arrancar. Se controla sin sustituir su identidad."""
        return self._game_clock


_IDLE = FramePhaseStats()


class Engine:
    """Compone y ejecuta el motor.

    Orden de arranque normativo (el freeze del GC debe ver la escena ya
    cargada; antes ocurría en ``start()``, con el mundo vacío):

        window → gfx → world → plugins/sistemas → schedule.build
               → carga de escena → apply_gc_policy → resync → run
    """

    __slots__ = (
        "_backbuffer_request",
        "_borrowed_display",
        "_busy",
        "_closed",
        "_executed_passes",
        "_features",
        "_frames_since_gc",
        "_gc_ladder",
        "_headless",
        "_last_phase",
        "_notified_size",
        "_quarantine",
        "_recorded_passes",
        "_scene_clear",
        "_scene_hdr",
        "_scene_loaded",
        "_sequence",
        "_time_driver",
        "app",
        "assets",
        "context",
        "gfx",
        "input",
        "last_backbuffer",
        "phase_stats",
        "schedule",
        "surface",
        "window",
        "world",
    )

    def __init__(
        self,
        config: EngineConfig | None = None,
        *,
        window_config=None,
        borrowed_display=None,
        headless: bool = False,
        executor=None,
        game_clock: GameClock | None = None,
        gc_ladder: GcLadderConfig | None = None,
        assets_root=None,
        scene_hdr: bool = False,
        render_scale: int = 100,
        scene_clear: tuple[float, float, float, float] = (0.02, 0.02, 0.04, 1.0),
    ) -> None:
        if game_clock is not None and (
            not isinstance(game_clock, GameClock) or game_clock.in_frame
        ):
            raise ValueError("se requiere un GameClock sin iteraciones en curso")
        if type(render_scale) is not int or not 25 <= render_scale <= 100:
            raise ValueError("la escala de dibujo debe ser un entero entre 25 y 100")
        if scene_hdr and render_scale != 100:
            raise ValueError("la escala reducida requiere una escena sin HDR")
        if borrowed_display is not None:
            if headless or window_config is not None or scene_hdr or render_scale != 100:
                raise ValueError("el anfitrión ya eligió la ventana y la superficie")
            window, input_device, graphics, surface = borrowed_display
            if window is None or input_device is None or (graphics is None) != (surface is None):
                raise ValueError(
                    "se requieren ventana, entrada y opcionalmente dispositivo con superficie"
                )
            headless = graphics is None
            if surface is not None:
                scene_hdr = surface.scene_hdr
        self._borrowed_display = borrowed_display is not None
        config = config if config is not None else EngineConfig()
        self.app = Application(config)
        self._quarantine: tuple | None = None
        self._time_driver = None
        self.assets = None
        if assets_root is not None:
            from engine.assets import AssetServer

            self.assets = AssetServer(assets_root, dev_mode=config.mode is RunMode.DEV)
        self._headless = headless
        self._gc_ladder = gc_ladder if gc_ladder is not None else GcLadderConfig()
        self._frames_since_gc = 0
        self._scene_loaded = False
        self._closed = False
        self._features: list = []
        self.phase_stats = FrameStats(capacity=config.stats_window)
        self._last_phase = _IDLE
        self._busy = False
        self._recorded_passes = ()
        self._notified_size = None
        self.surface = None
        self._scene_hdr = scene_hdr
        self._scene_clear = scene_clear
        self._sequence = None
        self._executed_passes: tuple[tuple[str, int], ...] = ()
        self._backbuffer_request: dict | None = None
        #: La imagen final del último `step` que la pidió. `None` si nadie la
        #: pidió, y **no** un buffer de ceros: ceros se leerían como «pantalla
        #: negra» y aprobarían un test que debía fallar (subsistema 29).
        self.last_backbuffer: bytes | None = None

        # dev = mundo con validaciones; perf = mundo desnudo (ADR-0006).
        self.world = World(debug=config.mode is RunMode.DEV)
        self.schedule = Schedule(executor=executor)

        self.window = self.gfx = self.input = None
        if self._borrowed_display:
            self.window, self.input, self.gfx, self.surface = (
                window,
                input_device,
                graphics,
                surface,
            )
        elif not headless:
            from engine.platform import Input, Window, WindowConfig
            from engine.render import RenderSurface
            from engine.rhi import create_graphics_context

            try:
                self.window = Window(window_config if window_config is not None else WindowConfig())
                self.gfx = create_graphics_context(self.window)
                self.input = Input(self.window)
                self.surface = RenderSurface(
                    self.gfx, render_scale=render_scale, scene_hdr=scene_hdr
                )
                # El destino HDR debe estar disponible antes de registrar el POST.
                self.surface.sync(self.window.framebuffer_size)
            except BaseException:
                self.close()
                raise

        self.context = EngineContext(
            app=self.app,
            world=self.world,
            schedule=self.schedule,
            gfx=self.gfx,
            window=self.window,
            input=self.input,
            config=config,
            features=self._features,
            surface=self.surface,
            _game_clock=game_clock,
            simulation_frame=game_clock.sim_frame if game_clock is not None else 0,
        )

    @property
    def game_clock(self) -> GameClock | None:
        """Reloj opcional. Sin él se conserva un paso por iteración."""
        return self.context.game_clock

    # -- composición -------------------------------------------------------

    def add_system(self, fn) -> None:
        self.schedule.add(fn)

    def add_feature(self, feature) -> None:
        if self._headless:
            raise RuntimeError("un Engine headless no admite features de render")
        self._features.append(feature)

    @property
    def depth(self):
        return self.surface.depth if self.surface is not None else None

    @property
    def scene_target(self):
        return self.surface.scene_target if self.surface is not None else None

    def _sync_surface(self):
        """Consumir una vez el último tamaño tras el sondeo, fuera de callbacks nativos."""
        surface = self.surface
        try:
            ready = surface.sync(self.window.framebuffer_size)
        except BaseException:
            # Los destinos pueden haber cambiado antes de fallar la liberación anterior.
            self._notified_size = None
            raise
        if not ready:
            return False
        if self._notified_size != surface.size:
            from engine.render.passes import RenderStage

            # Una notificación parcial invalida también el tamaño previo.
            self._notified_size = None
            for feature in self._features:
                size = surface.render_size if feature.stage is RenderStage.SCENE else surface.size
                feature.resize(*size)
            # Si un enlace no aceptó el cambio, reintentar antes del próximo dibujo.
            self._notified_size = surface.size
        return True

    # -- subsistema 0: secuencia declarada de pases -------------------------

    def destination_for(self, stage, width: int, height: int):
        """El `RenderDestination` de una etapa. Es lo que se hornea en el pipeline.

        La escena usa el formato físico salvo al pedir HDR.
        POST va siempre al backbuffer y **sin profundidad**, porque un tone
        mapping de pantalla completa no tiene nada que testear contra el z.
        """
        from engine.render.passes import RenderDestination, RenderStage
        from engine.rhi import TextureFormat

        if stage is RenderStage.SCENE:
            fmt = TextureFormat.RGBA16_FLOAT if self._scene_hdr else self.gfx.surface_format
            return RenderDestination.of_color(fmt, width=width, height=height)
        if stage is RenderStage.POST:
            return RenderDestination.of_color(
                self.gfx.surface_format, depth=None, width=width, height=height
            )
        raise ValueError(f"{stage!r} no tiene destino de motor: lo declara la feature")

    def _compose_sequence(self, width: int, height: int) -> None:
        """Construye cada feature contra el destino de SU etapa y arma el plan.

        El orden importa y es este: primero se construyen —una feature de POST
        necesita que el target de escena exista para muestrearlo, y existe desde
        el constructor del Engine— y luego se compone. Componer antes dejaría
        una secuencia que apunta a features a medio construir.
        """
        from engine.render.passes import RenderStage, compose_sequence

        for feature in self._features:
            if feature.stage is RenderStage.PRE_SCENE:
                destination = feature.own_destination(width, height)
                if destination is None:
                    raise RuntimeError(
                        f"{type(feature).__name__} declara etapa PRE_SCENE y no "
                        f"declara destino propio: no hay dónde abrirle el pase"
                    )
            elif feature.stage is RenderStage.SCENE and self.surface.render_size is not None:
                destination = self.destination_for(feature.stage, *self.surface.render_size)
            else:
                destination = self.destination_for(feature.stage, width, height)
            feature.build(self.world, destination)

        features = self._features
        if self.surface.render_scale < 100:
            from engine.render.surface import SurfaceUpscale

            # La escena se amplía antes de superponer la interfaz a resolución física.
            features = [SurfaceUpscale(self.surface), *features]
        self._sequence = compose_sequence(features)
        if self._scene_hdr and not any(step.stage is RenderStage.POST for step in self._sequence):
            # Sin una etapa POST, la escena se dibuja en el target HDR y nadie
            # lo lleva al backbuffer: pantalla negra, cero draws en el
            # backbuffer y ningún error. Es exactamente el fallo silencioso que
            # el subsistema 0 existe para eliminar.
            raise RuntimeError(
                "scene_hdr=True sin ninguna feature de etapa POST: el target HDR "
                "no llegaría nunca al backbuffer"
            )

    @property
    def sequence(self):
        """El plan de pases compuesto en `start()`. `None` en headless."""
        return self._sequence

    @property
    def declared_passes(self) -> tuple[tuple[str, int], ...]:
        """Firmas ``(label, etapa)`` del plan. Observable del criterio C0."""
        return () if self._sequence is None else self._sequence.signatures

    @property
    def executed_passes(self) -> tuple[tuple[str, int], ...]:
        """Firmas de los pases que de verdad se abrieron en el último frame."""
        return self._executed_passes

    def load_scene(self, loader) -> None:
        """Puebla el mundo. Debe ocurrir DESPUÉS de build() y ANTES del freeze."""
        loader(self.world)
        self._scene_loaded = True

    def request_backbuffer_read(
        self, *, x: int = 0, y: int = 0, width: int = 0, height: int = 0
    ) -> None:
        """Pide la imagen final del **próximo** `step`. Aparece en
        `last_backbuffer` como `bytes` RGBA ya codificados en sRGB.

        Existe aquí y no solo en la RHI porque el frame lo abre y lo cierra el
        motor: un juego —o un banco— no puede colarse dentro para pedirla, y
        hacerlo a mano significaría replicar la composición de pases fuera del
        motor y medir otra cosa.

        **Instrumento de test, no de frame**: la copia cuesta 3,65 ms una región
        de 64×64 y 8,90 ms el frame entero (medido por el panel). Pedirla cada
        frame convierte el bucle en un readback bloqueante, que es exactamente
        lo que el subsistema 30 existe para quitar del picking.
        """
        if self._closed:
            raise RuntimeError("no se puede solicitar una captura tras cerrar el motor")
        if self._backbuffer_request is not None:
            from engine.rhi import RhiValidationError

            raise RhiValidationError("ya hay una captura pendiente para el siguiente paso")
        self._backbuffer_request = {"x": x, "y": y, "width": width, "height": height}

    def save_game(self, path) -> int:
        """Guarda el mundo **y el contador de frames**. Devuelve bytes escritos.

        `engine.serial.save()` es L2 y no conoce el reloj: por eso el contador es
        un parámetro allí y una lectura aquí. Este método existe para que la
        pareja correcta sea la fácil de llamar, no la que hay que recordar.
        """
        from engine.serial import save

        clock = self.game_clock
        if clock is not None and clock.in_frame:
            raise RuntimeError("guarda entre iteraciones, después de confirmar la simulación")
        index = clock.sim_frame if clock is not None else self.app.clock.frame_index
        return save(self.world, path, frame_index=index)

    def load_game(self, path):
        """Carga el mundo y **restaura el contador de frames**. Devuelve `SaveInfo`.

        El contador no es telemetría. Los sistemas trocean trabajo por
        ``ctx.frame`` —rejilla cada N frames, turnos marcados con
        ``int(ctx.frame)``—, así que una partida cargada que empieza en 0 ejecuta
        otra fase del troceado con el estado ECS bit-idéntico. Medido en el
        subcriterio conductual de C5: sin restaurarlo divergen 21 agentes de 400;
        restaurándolo, 15. El resto de esa divergencia es scratch de módulo del
        gameplay y **no** lo arregla el motor.
        """
        from engine.serial import load

        clock = self.game_clock
        if clock is not None and clock.in_frame:
            raise RuntimeError("carga entre iteraciones, fuera de la simulación")
        info = load(self.world, path)
        if clock is None:
            self.app.clock.restore(info.frame_index)
        else:
            clock.restore(info.frame_index, reset_pending=True)
        self.context.simulation_frame = info.frame_index
        return info

    def start(self, scene=None) -> None:
        """Arranque en el orden normativo, alcanzable por API pública.

        ``scene`` es el cargador que puebla el mundo; se invoca entre
        ``schedule.build()`` y la construcción de features, de modo que el
        freeze del GC vea la escena cargada y las features dimensionen sus
        buffers con las tablas ya pobladas. Sin este parámetro el orden que
        el diseño declara normativo no se podía obtener sin pilotear el
        arranque a mano (hallazgo del panel).
        """
        if self._closed or self._busy or self.app.state is not AppState.CREATED:
            raise RuntimeError("el motor ya se inició o se cerró")
        self._busy = True
        try:
            self._start(scene)
        except BaseException:
            self._busy = False
            self.close()
            raise
        self._busy = False

    def _start(self, scene):
        if self.game_clock is not None:
            self._time_driver = self.game_clock.acquire()
            self.context.simulation_frame = self.game_clock.sim_frame
        self.app.start(context=self.context)
        if self.assets is not None:
            self.assets.start()  # antes de poblar: la escena puede pedir assets
        self.schedule.build(self.world)
        if scene is not None:
            self.load_scene(scene)
        if not self._headless:
            size = self.window.framebuffer_size
            self.surface.sync(size)
            width, height = size
            self._notified_size = self.surface.size if width and height else None
            self._compose_sequence(max(width, 1), max(height, 1))
        # Freeze con la escena ya cargada (Constitución §6.1).
        if self.app.state is not AppState.STARTED:
            raise RuntimeError("la aplicación se cerró durante el arranque")
        self.app.apply_gc_policy()
        self.app.begin_frame_loop()
        self.app.clock.resync()

    # -- frame -------------------------------------------------------------

    def step(
        self, dt: float, *, tick: bool = False, update=None, before_frame=None
    ) -> FramePhaseStats:
        """Un frame completo. Público para que los tests puedan pilotarlo.

        ``tick=True`` avanza además el reloj de frames. Existe porque ``step()``
        **lee** ``clock.frame_index`` pero solo ``clock.tick()`` lo avanza, y esa
        pareja de llamadas públicas tiene un modo de fallo silencioso: quien
        pilote el bucle a mano llamando solo a ``step()`` deja el índice de frame
        clavado en 0 para siempre. Un sistema que trocee trabajo por
        ``ctx.frame`` —el patrón que la Fase 6 entrega— **no trocearía nada**, y
        su instrumento de latencia daría PASA con cero agentes decidiendo.

        Sigue sin ser el defecto por omisión para no cambiar el contrato de
        ``run()`` ni de los ejemplos, que ya emparejan ``tick()`` con ``step()``.
        """
        # Sin esta guarda, un step() tras close() no lanzaba: el ThreadPool
        # apagado cae al camino en línea, así que los sistemas corrían y
        # MUTABAN el mundo sin ventana, sin render y con la Application ya en
        # STOPPED — ni excepción ni aviso.
        if self._closed:
            raise RuntimeError("step() sobre un Engine ya cerrado")
        if self._busy:
            raise RuntimeError("step() no admite una llamada recursiva")
        if self.app.state is not AppState.RUNNING and self.app.state is not AppState.STARTED:
            raise RuntimeError("step() requiere una aplicación iniciada")
        self._busy = True
        self._executed_passes = ()
        self._last_phase = _IDLE
        self.last_backbuffer = None
        request = self._backbuffer_request
        self._backbuffer_request = None
        manual = self.app.state is AppState.STARTED
        try:
            if manual:
                self.app.begin_manual_step()
            return self._step(dt, tick, update, request, before_frame)
        finally:
            if manual:
                self.app.end_manual_step()
            self._busy = False

    def _step(self, dt, tick, update, request, before_frame):
        clock = self.context.game_clock
        if clock is not None:
            dt = clock.wall_interval(dt)
        if tick:
            self.app.clock.tick()
        self.context.input_state = None
        self.context.wall_dt = dt
        self.context.cancel_frame = self.context.end_batch = False
        self.context.render_enabled = True
        ready = False
        before = self.gfx.readback_bytes if self.gfx is not None else 0
        poll_ms = 0.0
        input_ms = 0.0
        if self.window is not None:
            t0 = time.perf_counter()
            self.window.poll_events()
            if self.window.should_close:
                self.app.request_stop()
                self._last_phase = FramePhaseStats(
                    status="closed",
                    frame_index=self.app.clock.frame_index,
                    simulation_frame=clock.sim_frame
                    if clock is not None
                    else self.context.simulation_frame,
                    wall_frame=clock.wall_frame
                    if clock is not None
                    else self.app.clock.frame_index,
                    events_ms=(time.perf_counter() - t0) * 1e3,
                )
                return self._last_phase
            ready = self.surface is not None and self._sync_surface()
            poll_ms = (time.perf_counter() - t0) * 1e3
            # Consolidar DESPUÉS del bombeo y antes de la simulación: los
            # callbacks acaban de anotar y los sistemas van a leer el estado.
            t0 = time.perf_counter()
            self.context.input_state = self.input.update()
            input_ms = (time.perf_counter() - t0) * 1e3

        assets_ms = 0.0
        if self.assets is not None:
            t0 = time.perf_counter()
            self.assets.poll(budget_ms=ASSETS_BUDGET_MS)
            assets_ms = (time.perf_counter() - t0) * 1e3

        t0 = time.perf_counter()
        elapsed = dt
        if before_frame is not None:
            if clock is not None:
                self.context.simulation_frame = clock.sim_frame
                stopped = clock.paused or clock.scale == 0
                resumes = clock.resume_count
            before_frame(self.context, dt)
            if self.context.cancel_frame:
                self.app.request_stop()
                self._last_phase = FramePhaseStats(
                    status="closed",
                    frame_index=self.app.clock.frame_index,
                    simulation_frame=clock.sim_frame if clock else self.context.simulation_frame,
                    wall_frame=clock.wall_frame if clock else self.app.clock.frame_index,
                    events_ms=poll_ms,
                    input_ms=input_ms,
                    assets_ms=assets_ms,
                )
                return self._last_phase
            # Una reproducción sustituye el intervalo para todos los sistemas.
            # La pausa solo suprime los pasos de simulación que le corresponden.
            dt = elapsed = GameClock.wall_interval(self.context.wall_dt)
            if clock is not None and (stopped or clock.resume_count != resumes):
                # Este intervalo transcurrió con el reloj anterior detenido.
                elapsed = 0.0
        presentation_ms = 0.0
        dropped = 0
        fraction = 1.0
        recovered = False
        if clock is None:
            wall_frame = self.app.clock.frame_index
            self.context.simulation_frame = wall_frame
            steps = 1
            if update is not None:
                update(self.context, dt)
            try:
                self.schedule.run(self.world, dt, wall_frame)
            except BaseException as exc:
                if self._quarantine is not None:
                    self._quarantine_failed(exc)
                    steps = 0
                else:
                    raise
            else:
                self._quarantine_tick()
            sim_ms = (time.perf_counter() - t0) * 1e3
        else:
            initial = clock.sim_frame
            self.context.simulation_frame = initial
            discarded = clock.dropped_steps
            driver = self._time_driver
            budget = driver.begin_frame(elapsed)
            wall_frame = clock.wall_frame
            try:
                recovered = not self._simulate(clock, budget, update)
                steps = clock.sim_frame - initial
                fraction = driver.presentation_fraction
                boundary = time.perf_counter()
                sim_ms = (boundary - t0) * 1e3
                if not recovered:
                    try:
                        self.schedule.run(
                            self.world,
                            dt,
                            wall_frame,
                            phases=SystemPhase.PRESENTATION,
                            simulation_frame=clock.sim_frame,
                            interpolation_fraction=fraction,
                        )
                    except BaseException as exc:
                        if self._quarantine is None:
                            raise
                        self._quarantine_failed(exc)
                        recovered = True
                    else:
                        # La recarga debe sobrevivir a ambas fases, sin gastar
                        # su margen al presentar en pausa o al recuperar tiempo.
                        if steps:
                            self._quarantine_tick()
                presentation_ms = (time.perf_counter() - boundary) * 1e3
            finally:
                driver.end_frame()
                self.context.simulation_frame = clock.sim_frame
            dropped = clock.dropped_steps - discarded

        extract_ms = render_wall_ms = render_cpu_ms = 0.0
        written = instances = tables = 0
        rhi_stats = None
        status = "headless" if self.gfx is None else "suspended"
        if recovered:
            status = "recovered"
        elif ready and self.context.render_enabled:
            status = "unavailable"
            frame = self.gfx.begin_frame()
            if frame is not None:
                try:
                    t0 = time.perf_counter()
                    for feature in self._features:
                        written += feature.extract(frame)
                        instances += getattr(feature, "instances", 0)
                        tables += getattr(feature, "tables", 0)
                    extract_ms = (time.perf_counter() - t0) * 1e3
                    t0 = time.perf_counter()
                    self._execute_sequence(frame)
                    if request is not None:
                        frame.request_backbuffer_read(**request)
                    rhi_stats = frame.finish()
                except BaseException:
                    frame.abort()
                    raise
                render_wall_ms = (time.perf_counter() - t0) * 1e3
                render_cpu_ms = rhi_stats.encode_ms
                status = "rendered"
                self.last_backbuffer = frame.backbuffer_pixels
                self._executed_passes = self._recorded_passes

        gc_ms = self._maybe_collect()
        stats = FramePhaseStats(
            events_ms=poll_ms,
            input_ms=input_ms,
            assets_ms=assets_ms,
            sim_ms=sim_ms,
            presentation_ms=presentation_ms,
            wall_frame=wall_frame,
            simulation_frame=self.context.simulation_frame,
            simulation_steps=steps,
            dropped_steps=dropped,
            interpolation_fraction=fraction,
            extract_ms=extract_ms,
            render_cpu_ms=render_cpu_ms,
            render_wall_ms=render_wall_ms,
            gc_ms=gc_ms,
            bytes_extracted=written,
            instances=instances,
            tables=tables,
            draws=rhi_stats.draws if rhi_stats is not None else 0,
            frame_index=self.app.clock.frame_index,
            status=status,
            surface_size=self.surface.size if self.surface is not None else None,
            render_size=self.surface.render_size if ready else None,
            passes=rhi_stats.passes if rhi_stats is not None else 0,
            creations_in_frame=rhi_stats.creations_in_frame if rhi_stats is not None else 0,
            readback_bytes=self.gfx.readback_bytes - before if self.gfx is not None else 0,
        )
        self._last_phase = stats
        self.phase_stats.record(stats.python_total_ms / 1e3)
        return stats

    def _simulate(self, clock, budget, update):
        """Confirmar cada paso al terminar su barrera, sin repetir escrituras fallidas."""
        interval = float(clock.fixed_dt)
        for _ in range(budget):
            if self.app.stop_requested:
                break
            index = clock.sim_frame + 1
            self.context.simulation_frame = index
            if update is not None:
                update(self.context, interval)
            try:
                self.schedule.run(
                    self.world,
                    interval,
                    index,
                    phases=SystemPhase.SIMULATION,
                    wall_frame=clock.wall_frame,
                )
            except BaseException as exc:
                if self._quarantine is None:
                    raise
                self._quarantine_failed(exc)
                return False
            self._time_driver.commit_step()
            if self.context.end_batch:
                self._time_driver.finish_batch()
                break
            if clock.paused or clock.scale == 0:
                break
        return True

    def _execute_sequence(self, frame) -> None:
        """Recorre el plan y abre exactamente los pases que declara.

        Anota la firma de cada pase **ejecutado**, en orden. Es el único
        observable que distingue «el plan dice esto» de «esto es lo que pasó»,
        y sin él el sabotaje del criterio C0 —dos features con las etapas
        intercambiadas— no tendría dónde delatarse.
        """
        from engine.render.passes import RenderStage, StageMismatch
        from engine.rhi import ColorAttachment, DepthAttachment, StoreOp

        recorded = self._recorded_passes
        first = [] if not recorded else None
        count = 0
        for step in self._sequence:
            if step.stage is RenderStage.PRE_SCENE:
                feature = step.features[0]
                target = feature.pass_target(frame)
                if target is None:
                    raise StageMismatch(
                        f"{type(feature).__name__} declaró etapa PRE_SCENE y su "
                        f"pass_target() devolvió None: el pase declarado no se puede abrir"
                    )
                if target.label != step.label:
                    # El label es la clave con la que la RHI mide el pase: si el
                    # ejecutado no es el declarado, `gpu_total_p50_ms` suma bajo
                    # un nombre que el plan no contiene y nadie lo nota.
                    raise StageMismatch(
                        f"{type(feature).__name__} declaró el pase {step.label!r} y "
                        f"abrió {target.label!r}"
                    )
                render_pass = frame.render_pass(
                    colors=target.colors, depth=target.depth, label=target.label
                )
            elif step.stage is RenderStage.SCENE:
                destination = (
                    self.scene_target.attachment(clear=self._scene_clear)
                    if self.scene_target is not None
                    else ColorAttachment(target=frame.backbuffer, clear_value=self._scene_clear)
                )
                render_pass = frame.render_pass(
                    colors=(destination,),
                    depth=DepthAttachment(texture=self.depth, store=StoreOp.DISCARD),
                    label=step.label,
                )
            else:
                for feature in step.features:
                    feature.prepare_post(frame)
                render_pass = frame.render_pass(
                    colors=(
                        ColorAttachment(target=frame.backbuffer, clear_value=(0.0, 0.0, 0.0, 1.0)),
                    ),
                    depth=None,
                    label=step.label,
                )
            for feature in step.features:
                feature.render_in(render_pass, step.stage)
            render_pass.end()
            # Solo registrar una etapa después de cerrarla. La primera ejecución
            # fija la secuencia observada. Las siguientes verifican cada entrada.
            if first is not None:
                first.append(step.signature)
            elif (
                count >= len(recorded)
                or recorded[count][0] != step.label
                or recorded[count][1] != step.stage
            ):
                raise StageMismatch("cambió el orden de ejecución de los pases")
            count += 1
        if first is not None:
            self._recorded_passes = tuple(first)
        elif count != len(recorded):
            raise StageMismatch("faltan pases en la ejecución")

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

    def reload_gameplay(self, *modules) -> object:
        """Recarga módulos de gameplay dejando el estado del mundo intacto.

        Es la promesa del nicho, y solo funciona porque el ECS ancla la
        identidad de componente al nombre cualificado (Fase 3): las tablas
        sobreviven a que las clases sean otras.

        Transaccional: si algo falla —un typo, un schema incompatible, un
        query incoherente— se restaura el estado anterior y el motor sigue
        corriendo con la versión que funcionaba. Es la **única operación
        autorizada a exceder el presupuesto de frame** (medido: p50 17 ms,
        máximo 252 ms con 12 módulos): es una herramienta de desarrollo.
        """
        from engine.assets.reload import ReloadCheckpoint, ReloadError, reload_modules

        if self.game_clock is not None and self.game_clock.in_frame:
            raise ReloadError("la recarga solo es posible entre iteraciones de simulación")
        if self.app.config.mode is not RunMode.DEV:
            raise ReloadError("la recarga en caliente solo existe en RunMode.DEV")

        # Un sistema no recargable (método ligado, closure) se re-resolvería
        # al objeto equivocado en silencio: mejor negarse antes de tocar nada.
        rebeldes = self.schedule.non_reloadable()
        if rebeldes:
            raise ReloadError(
                f"hay sistemas no recargables en caliente: {', '.join(rebeldes)}. "
                f"Solo son recargables las funciones de nivel de módulo."
            )

        targets = self.schedule.system_targets()
        previous = self.schedule

        def build_schedule():
            from engine.assets.reload import resolve_system
            from engine.jobs import Schedule

            fresh = Schedule(executor=type(previous.executor)())
            for module_name, qualname in targets:
                fresh.add(resolve_system(module_name, qualname))
            fresh.build(self.world)
            return fresh

        checkpoint = ReloadCheckpoint()
        report, schedule = reload_modules(
            tuple(modules), world=self.world, build_schedule=build_schedule, checkpoint=checkpoint
        )
        if schedule is not None:
            # El intercambio es lo ÚLTIMO: hasta aquí nada se ha tocado.
            # El schedule anterior NO se apaga todavía: queda en cuarentena
            # por si el nuevo revienta en sus primeros frames (un typo que el
            # `build()` no puede detectar, como una división por cero dentro
            # del cuerpo del sistema).
            self.schedule = schedule
            self.context.schedule = schedule
            # El schedule que ya estuviera en cuarentena se apaga aquí: la
            # reversión solo retrocede UNA versión, así que el más viejo ya no
            # es destino válido de rollback. Sin esto, dos recargas seguidas
            # —lo normal en una sesión de editor— dejaban el original
            # inalcanzable con su pool de hilos vivo, y sobrevivía a
            # `engine.close()`.
            if self._quarantine is not None:
                self._quarantine[0].shutdown()
            self._quarantine = (previous, checkpoint, QUARANTINE_FRAMES)
            _log.info(
                "gameplay recargado: %d sistemas en %.1f ms (cuarentena de %d frames)",
                report.systems_resolved,
                report.total_ms,
                QUARANTINE_FRAMES,
            )
        return report

    def _quarantine_failed(self, exc: BaseException) -> None:
        """El schedule recién cargado falló en cuarentena: se vuelve atrás."""
        previous, checkpoint, _frames = self._quarantine
        self._quarantine = None
        self.schedule.shutdown()
        checkpoint.restore()
        self.schedule = previous
        self.context.schedule = previous
        _log.error(
            "el gameplay recargado falló en cuarentena (%s: %s); se vuelve a la "
            "versión anterior y el motor sigue corriendo",
            type(exc).__name__,
            exc,
        )

    def _quarantine_tick(self) -> None:
        """Un frame más superado: si se agota la cuarentena, se confirma."""
        if self._quarantine is None:
            return
        previous, checkpoint, frames = self._quarantine
        if frames > 1:
            self._quarantine = (previous, checkpoint, frames - 1)
            return
        self._quarantine = None
        previous.shutdown()  # ahora sí: la versión nueva se ha ganado su sitio

    def collect_safe_point(self, generation: int = 1) -> float:
        """Peldaño 1/2: cambio de nivel, menú, fade. Explícito por contrato."""
        t0 = time.perf_counter()
        gc.collect(generation)
        return (time.perf_counter() - t0) * 1e3

    def run(
        self,
        frames: int | None = None,
        *,
        update=None,
        after_frame=None,
        fixed_dt=None,
        before_frame=None,
    ) -> None:
        """Conducir y cerrar una sesión, con un máximo relativo de iteraciones.

        `before_frame(context, dt)` procesa controles una vez tras la entrada.
        `update(context, dt)` se invoca antes de cada paso de simulación.
        `after_frame(context, stats)` observa la iteración completa. Sin reloj
        adicional hay un paso por iteración. Con `game_clock`, `fixed_dt`
        sustituye la entrada de pared y el reloj decide cuántos pasos ejecutar.
        La telemetría de la aplicación siempre mide el intervalo real.
        """
        if self._closed or self._busy or self.app.state not in (AppState.CREATED, AppState.STARTED):
            raise RuntimeError("el motor ya está ejecutándose o se cerró")

        def frame_fn(dt: float) -> None:
            if fixed_dt is not None:
                dt = fixed_dt
            elif self.context.game_clock is not None:
                # La cota de GameClock ya protege del exceso. Usar aquí el
                # intervalo limitado ocultaría parte de los pasos descartados.
                dt = self.app.clock.last_raw_dt
            stats = self.step(dt, update=update, before_frame=before_frame)
            if stats.status == "closed":
                return
            if after_frame is not None:
                self._busy = True
                try:
                    after_frame(self.context, stats)
                finally:
                    self._busy = False
            if self.window is not None and self.window.should_close:
                self.app.request_stop()

        try:
            self.app.validate_frames(frames)
            if fixed_dt is not None:
                if type(fixed_dt) not in (float, int) or fixed_dt <= 0:
                    raise ValueError("fixed_dt debe ser positivo y finito")
                try:
                    fixed_dt = float(fixed_dt)
                except OverflowError as error:
                    raise ValueError("fixed_dt fuera del rango de float") from error
                if not math.isfinite(fixed_dt):
                    raise ValueError("fixed_dt debe ser positivo y finito")
            if self.app.state is AppState.CREATED:
                self.start()
            if self.window is not None and self.window.should_close:
                self.app.request_stop()
            self.app.run(frame_fn, frames=frames)
        finally:
            self.close()

    @property
    def last_frame(self) -> FramePhaseStats:
        return self._last_phase

    @staticmethod
    def _paso(nombre: str, fn) -> None:
        """Ejecuta un paso del apagado sin dejar que tumbe a los siguientes."""
        try:
            fn()
        except Exception:
            _log.exception("fallo cerrando %s; el apagado continúa", nombre)

    def close(self) -> None:
        """Punto ÚNICO de apagado, idempotente y seguro tras excepción.

        Incluye el apagado de la Application (unfreeze del GC, desactivación
        de plugins): antes solo ocurría desde ``Application.run()``, así que
        un anfitrión con bucle propio dejaba el GC congelado y los plugins
        vivos al terminar (hallazgo del panel).

        Cada paso va aislado y **el recurso se desliga del Engine ANTES de
        intentar cerrarlo**. Sin lo primero, una feature que reventaba en su
        ``close()`` dejaba vivos el dispositivo wgpu, la ventana, los callbacks
        de entrada y la Application en STARTED — y como ``run()`` cierra en un
        ``finally``, esa excepción además enmascaraba la original. Sin lo
        segundo, reintentar volvía a fallar en el mismo punto en vez de
        avanzar. El docstring prometía las dos cosas y no había un solo
        ``try`` en el método.
        """
        if self._closed:
            return
        if self._busy:
            raise RuntimeError("para detener el motor desde un callback usa app.request_stop()")
        self._closed = True
        self._backbuffer_request = None
        # También en el cierre manual, los plugins dejan de usar los recursos
        # antes de destruir la superficie, el dispositivo o el plan de sistemas.
        self._paso("application", self.app.shutdown)
        if self._time_driver is not None:
            self._time_driver.close()
            self._time_driver = None
        self._paso("schedule", self.schedule.shutdown)
        # El schedule en cuarentena también: dos recargas seguidas dejaban el
        # anterior inalcanzable y sus hilos sobrevivían al cierre del motor.
        if self._quarantine is not None:
            anterior, self._quarantine = self._quarantine[0], None
            self._paso("schedule en cuarentena", anterior.shutdown)
        # Los assets se paran ANTES que features y GPU: una feature puede
        # tener handles vivos y el IOThread podría estar publicando.
        if self.assets is not None:
            assets, self.assets = self.assets, None
            self._paso("assets", assets.stop)
        features, self._features = list(self._features), []
        for feature in features:
            self._paso(type(feature).__name__, feature.close)
        if self._borrowed_display:
            self.surface = self.gfx = self.window = self.input = None
            return
        if self.surface is not None:
            self._paso("surface", self.surface.close)
        # gfx antes que window: contrato de vida de Fase 2.
        if self.gfx is not None:
            gfx, self.gfx = self.gfx, None
            self._paso("gfx", gfx.close)
        # La entrada, antes de destruir la ventana: sus callbacks referencian
        # el handle de glfw y desregistrarlos exige que siga vivo.
        if self.input is not None:
            entrada, self.input = self.input, None
            self._paso("input", entrada.close)
        if self.window is not None:
            window, self.window = self.window, None
            self._paso("window", window.destroy)
