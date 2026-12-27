"""Planificación de sistemas por read/write sets (L2).

Semántica normativa en docs/design/frame-v1.md §1. Las decisiones no obvias
llevan la razón por la que existen: casi todas vienen de un reproductor del
panel que demostró que la alternativa era incorrecta.
"""

import traceback
from dataclasses import dataclass, field

from engine.core.log import get_logger
from engine.ecs import CommandBuffer, World
from engine.ecs.components import ComponentId, meta_of
from engine.ecs.systems import SystemPhase, SystemSpec

_log = get_logger("jobs")


class ScheduleError(RuntimeError):
    """Registro o construcción inválidos del schedule."""


class Structural:
    """Recurso sintético: lo escribe todo sistema que grabe comandos.

    Los conflictos del DAG son por tipo de componente, pero los comandos
    operan sobre ENTIDADES: dos sistemas con sets disjuntos podían grabar
    comandos que se pisaban sobre la misma entidad (reproducido por el
    panel, con divergencia añadida entre dev y perf). Serializándolos entre
    sí desaparece el problema y, de paso, el orden de grabación —y con él
    los Entity id asignados— se vuelve determinista incluso en paralelo.
    """

    __slots__ = ()


class MainThread:
    """Recurso sintético de los sistemas que tocan cosas no-ECS (GPU, SO).

    Quedan aislados en etapas de un solo miembro: el ejecutor paralelo no
    puede colocarlos junto a nadie.
    """

    __slots__ = ()


# Ids sintéticos fuera del espacio de ComponentId (que es denso desde 0).
_STRUCTURAL_ID = -1
_MAIN_THREAD_ID = -2


class SystemContext:
    """Lo que recibe un sistema. Uno por sistema, reutilizado entre frames.

    Deliberadamente NO lleva el contexto gráfico: L2 no conoce L0, y la
    extracción es una fase del Engine, no un sistema (docs/design/frame-v1.md §2).
    """

    __slots__ = (
        "commands",
        "dt",
        "frame",
        "interpolation_fraction",
        "queries",
        "simulation_frame",
        "wall_frame",
        "world",
    )

    def __init__(self, world: World, queries: list) -> None:
        self.world = world
        self.queries = queries
        self.commands = CommandBuffer(world)
        self.dt = 0.0
        self.frame = 0
        self.simulation_frame = self.wall_frame = 0
        self.interpolation_fraction = 1.0


@dataclass(slots=True, frozen=True, kw_only=True)
class ScheduleStats:
    systems: int = 0
    stages: int = 0
    stage_widths: tuple[int, ...] = ()
    commands_applied: int = 0
    ms_por_sistema: dict[str, float] = field(default_factory=dict)


class _Entry:
    """Un sistema registrado con todo lo que el schedule necesita de él."""

    __slots__ = ("ctx", "fn", "module", "name", "qualname", "reads", "spec", "stage", "writes")

    def __init__(self, fn, spec: SystemSpec) -> None:
        self.fn = fn
        self.spec = spec
        self.name = spec.name
        # Coordenadas para re-resolver la función tras un reload: guardar la
        # referencia dura no basta, porque importlib.reload crea funciones
        # NUEVAS y el schedule seguiría llamando a la vieja (con los globals
        # nuevos, que es aún peor: recarga a medias en silencio).
        target = getattr(fn, "__func__", fn)
        self.module = getattr(target, "__module__", "")
        self.qualname = getattr(target, "__qualname__", "")
        self.reads: frozenset[int] = frozenset()
        self.writes: frozenset[int] = frozenset()
        self.stage = 0
        self.ctx: SystemContext | None = None

    @property
    def reloadable(self) -> bool:
        """Solo las funciones de nivel de módulo se pueden re-resolver.

        Un método ligado sigue apuntando a la clase vieja tras el reload, y
        una closure no es alcanzable por nombre desde el módulo: ambos casos
        producirían una recarga silenciosamente parcial.
        """
        return (
            bool(self.module)
            and "<locals>" not in self.qualname
            and not hasattr(self.fn, "__self__")
        )

    def conflicts_with(self, other: _Entry) -> bool:
        # Un recurso de hilo principal debe aislarse también de los trabajos
        # ordinarios para que el ejecutor no lo envíe a un hilo auxiliar.
        if self.spec.main_thread or other.spec.main_thread:
            return True
        # Simétrico: cubre RAW, WAR y WAW.
        return bool(self.writes & (other.reads | other.writes)) or bool(
            other.writes & (self.reads | self.writes)
        )


def _ids(components: tuple[type, ...]) -> frozenset[ComponentId]:
    return frozenset(meta_of(c).id for c in components)


class Schedule:
    """Registra sistemas, calcula etapas y los ejecuta con el ejecutor dado."""

    __slots__ = (
        "_built",
        "_entries",
        "_presentation",
        "_simulation",
        "_stages",
        "_stats",
        "executor",
    )

    def __init__(self, executor=None) -> None:
        from engine.jobs.executors import SequentialExecutor

        self.executor = executor if executor is not None else SequentialExecutor()
        self._entries: list[_Entry] = []
        self._stages: list[list[_Entry]] = []
        self._simulation = self._presentation = ()
        self._built = False
        self._stats = ScheduleStats()

    def add(self, fn) -> None:
        """Registra un sistema (@system). El orden de registro es semántico."""
        if self._built:
            raise ScheduleError(
                f"add({getattr(fn, '__qualname__', fn)!r}) después de build(): "
                f"las etapas ya están calculadas"
            )
        spec = getattr(fn, "__ecs_system__", None)
        if spec is None:
            # Métodos ligados de features L3: el decorador vive en la función.
            spec = getattr(getattr(fn, "__func__", None), "__ecs_system__", None)
        if spec is None:
            raise ScheduleError(f"{fn!r} no es un sistema: falta el decorador @system")
        entry = _Entry(fn, spec)
        if not entry.reloadable:
            _log.warning(
                "sistema no recargable en caliente: %s (solo lo son las funciones "
                "de nivel de módulo; los métodos ligados y las closures quedan "
                "atados a la definición vieja tras un reload)",
                entry.name,
            )
        self._entries.append(entry)

    def system_targets(self) -> tuple[tuple[str, str], ...]:
        """Coordenadas (módulo, qualname) de los sistemas, en orden de registro."""
        return tuple((e.module, e.qualname) for e in self._entries)

    def non_reloadable(self) -> tuple[str, ...]:
        """Sistemas que no se pueden re-resolver por nombre tras un reload.

        Recargar con alguno de estos presente produciría una re-resolución
        equivocada en silencio, así que la recarga debe rechazarse antes de
        tocar nada.
        """
        return tuple(e.name for e in self._entries if not e.reloadable)

    def build(self, world: World) -> ScheduleStats:
        """Valida sets, liga queries y calcula etapas. Idempotente por diseño:
        una segunda llamada es un error explícito, no un rebind silencioso."""
        if self._built:
            raise ScheduleError("build() llamado dos veces")
        for entry in self._entries:
            self._prepare(entry, world)
        self._compute_stages()
        self._simulation = self._select(SystemPhase.SIMULATION)
        self._presentation = self._select(SystemPhase.PRESENTATION)
        self._built = True
        self.executor.prepare(self._stages)
        self._stats = ScheduleStats(
            systems=len(self._entries),
            stages=len(self._stages),
            stage_widths=tuple(len(s) for s in self._stages),
        )
        _log.info(
            "schedule: %d sistemas en %d etapas %s",
            self._stats.systems,
            self._stats.stages,
            self._stats.stage_widths,
        )
        return self._stats

    def _prepare(self, entry: _Entry, world: World) -> None:
        spec = entry.spec
        if not isinstance(spec.phase, SystemPhase):
            raise ScheduleError(f"fase desconocida en {entry.name}: {spec.phase!r}")
        reads = set(_ids(spec.reads))
        writes = set(_ids(spec.writes))
        queries = []
        for q in spec.queries:
            q_comps = _ids(q.comps)
            q_write = _ids(q.write)
            # Validación cruzada entre los dos sitios de declaración: sin
            # ella la unión tapaba declaraciones incoherentes (panel §1).
            if not q_write <= writes:
                raise ScheduleError(
                    f"{entry.name}: un query declara write={[c.__name__ for c in q.write]} "
                    f"pero el sistema no lo declara en writes="
                )
            if not q_comps <= (reads | writes):
                raise ScheduleError(
                    f"{entry.name}: un query usa componentes no declarados en "
                    f"reads=/writes= del sistema"
                )
            queries.append(
                world.query(
                    *q.comps,
                    write=q.write,
                    changed=q.changed,
                    entities=q.entities,
                    with_tags=q.with_tags,
                    without_tags=q.without_tags,
                )
            )
        if spec.records_commands:
            writes.add(_STRUCTURAL_ID)
        if spec.main_thread:
            writes.add(_MAIN_THREAD_ID)
        entry.reads = frozenset(reads)
        entry.writes = frozenset(writes)
        entry.ctx = SystemContext(world, queries)

    def _compute_stages(self) -> None:
        """etapa(i) = 1 + max(etapa(j)) sobre los j<i conflictivos.

        Verificado por el panel sobre 200.000 grafos aleatorios: ningún par
        conflictivo comparte etapa y todo par conflictivo conserva su orden
        relativo de registro.
        """
        for i, entry in enumerate(self._entries):
            stage = 0
            for previous in self._entries[:i]:
                if entry.conflicts_with(previous):
                    stage = max(stage, previous.stage + 1)
            entry.stage = stage
        n_stages = max((e.stage for e in self._entries), default=-1) + 1
        self._stages = [[] for _ in range(n_stages)]
        for entry in self._entries:
            self._stages[entry.stage].append(entry)

    def _select(self, phase):
        """Conservar las barreras del plan completo al preparar cada selección."""
        stages = []
        for stage in self._stages:
            selected = [entry for entry in stage if entry.spec.phase is phase]
            if selected:
                stages.append(stage if len(selected) == len(stage) else selected)
        return tuple(stages)

    def _plan_for(self, phases):
        if phases is SystemPhase.SIMULATION:
            return self._simulation
        if phases is SystemPhase.PRESENTATION:
            return self._presentation
        simulation = presentation = False
        for phase in phases:
            if phase is SystemPhase.SIMULATION:
                simulation = True
            elif phase is SystemPhase.PRESENTATION:
                presentation = True
            else:
                raise ScheduleError(f"fase desconocida: {phase!r}")
        if simulation and presentation:
            return self._stages
        if simulation:
            return self._simulation
        return self._presentation if presentation else ()

    def run(
        self,
        world: World,
        dt: float,
        frame: int = 0,
        *,
        phases=None,
        simulation_frame=None,
        wall_frame=None,
        interpolation_fraction: float = 1.0,
    ) -> ScheduleStats:
        """Ejecuta una pasada: etapas en orden, comandos aplicados en la barrera
        de cada etapa (el MISMO punto en ambos ejecutores).

        `phases` admite una fase o un iterable de fases. `None` es todos.
        **Se filtra por entrada y no se recalculan etapas**, y eso es correcto
        por construcción: un subconjunto de una etapa sin conflictos tampoco
        los tiene. Recalcular etapas por combinación de fases sería multiplicar
        el análisis por nada.

        Es lo que hace que la pausa sea «no ejecutar la simulación» en vez de
        `dt = 0`: con `dt = 0` los sistemas SÍ corren, declaran `write=`, y eso
        incrementa las versiones de tabla que viajan en el checksum. El panel lo
        midió: versiones 2 → 62 en 60 frames de pausa falsa.
        """
        if not self._built:
            raise ScheduleError("run() sin build()")
        debug = world.debug
        applied = 0
        timings = {} if debug else None
        stages = self._stages if phases is None else self._plan_for(phases)
        for stage in stages:
            for entry in stage:
                ctx = entry.ctx
                ctx.dt = dt
                ctx.frame = frame
                ctx.simulation_frame = frame if simulation_frame is None else simulation_frame
                ctx.wall_frame = frame if wall_frame is None else wall_frame
                ctx.interpolation_fraction = interpolation_fraction
            try:
                self.executor.run_stage(stage, world, timings)
            except BaseException:
                # Etapa abortada: se descartan los buffers de TODOS sus
                # sistemas, no solo el del que lanzó. Los comandos de los
                # compañeros ni se aplicaban ni se descartaban, y como el
                # buffer se reutiliza entre frames, reaparecían en el frame
                # siguiente con sus Entity reservados colgando (panel §4).
                for entry in stage:
                    entry.ctx.commands.discard()
                raise
            # Barrera: los comandos se aplican en orden de registro.
            for entry in stage:
                buffer = entry.ctx.commands
                if len(buffer):
                    applied += len(buffer)
                    world.apply(buffer)
        # En PERF no hay tiempos por sistema. Si tampoco cambió el recuento,
        # la pasada tiene exactamente el mismo registro que la anterior.
        if debug or applied != self._stats.commands_applied or self._stats.ms_por_sistema:
            self._stats = ScheduleStats(
                systems=self._stats.systems,
                stages=self._stats.stages,
                stage_widths=self._stats.stage_widths,
                commands_applied=applied,
                ms_por_sistema=timings if debug else {},
            )
        return self._stats

    @property
    def stats(self) -> ScheduleStats:
        return self._stats

    @property
    def stages(self) -> tuple[tuple[str, ...], ...]:
        return tuple(tuple(e.name for e in stage) for stage in self._stages)

    def shutdown(self) -> None:
        self.executor.shutdown()


def invoke(entry: _Entry, world: World) -> None:
    """Llama a un sistema con la política de errores del schedule.

    Ante excepción: restablece el guardia de iteración (un generador de query
    suspendido dejaba ``_iter_depth`` incrementado para siempre) y descarta el
    command buffer liberando los Entity reservados (si no, se fugaba un índice
    por frame fallido). Ambos hallazgos bloqueantes del panel.
    """
    world._current_system = entry
    try:
        entry.fn(entry.ctx)
    except BaseException as exc:
        pending = world.reset_iteration_guard()
        freed = entry.ctx.commands.discard()
        _log.error(
            "sistema %s lanzó %s: guardia de iteración restablecido (%d), "
            "%d entidades reservadas liberadas",
            entry.name,
            type(exc).__name__,
            pending,
            freed,
        )
        traceback.clear_frames(exc.__traceback__)
        raise
    finally:
        world._current_system = None
