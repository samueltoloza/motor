"""Registro mínimo de sistemas (L2).

Requisito del panel (juez de evolución): el scheduler de Fase 4 debe poder
leer los read/write sets de un sistema SIN ejecutar su cuerpo. En v1 el
decorador solo adjunta la declaración; el scheduler secuencial la ignora.
"""

import enum
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(slots=True, frozen=True, kw_only=True)
class QuerySpec:
    comps: tuple[type, ...]
    write: tuple[type, ...] = ()
    changed: tuple[type, ...] = ()
    entities: bool = False
    with_tags: tuple[type, ...] = ()
    without_tags: tuple[type, ...] = ()


class SystemPhase(enum.Enum):
    """A qué mitad del frame pertenece un sistema (subsistema 28, Fase 11).

    La partición existe para que **la pausa sea no ejecutar la simulación**, y
    no `dt = 0`. El panel midió que con `dt = 0` los datos no se mueven ni un
    bit **y el checksum del mundo sí cambia** —versiones 2 → 62 en 60 frames—
    porque declarar `write=` incrementa la versión al entregar la tabla y las
    versiones viajan en el checksum. O sea: `dt = 0` parece una pausa y no lo
    es, y el criterio C20 lo caza.

    `PRESENTATION` es lo que tiene que seguir corriendo en pausa: cámara,
    interfaz, lo que colorea. Si un sistema de esos escribe en el mundo, su
    escritura entra en el checksum y la pausa deja de ser bit-idéntica — es
    correcto que se note, porque entonces no era un sistema de presentación.

    ## Qué garantiza exactamente la pausa (F1)

    Esa última frase estaba escrita **aquí** y no en el enunciado de C20, que
    decía «bit-idéntico» a secas. El criterio lo pasaba porque su banco eligió un
    sistema de solo lectura; con otros, no. Los cuatro casos, medidos sobre 60
    frames de pausa:

    | sistema PRESENTATION | bit-idéntico |
    |---|---|
    | solo lee (el del banco original) | **sí** |
    | graba comandos y no graba nada | **sí** |
    | declara `write=` sin iterar | **sí** |
    | spawn + despawn con saldo cero | **NO** (generaciones 0→60, free-list 0→1) |

    Y el rompedor más canónico: una cámara que itera una vista de escritura deja
    los **datos idénticos** y el checksum distinto, con las versiones de tabla
    de 1 a 61. Es el mismo mecanismo del sabotaje `dt = 0`.

    O sea que la pausa garantiza bit-identidad **si y solo si los sistemas de
    presentación no mutan el mundo**, ni en datos ni en estructura. No es una
    limitación del schedule: `phases` filtra exactamente lo que se le pide. Es la
    definición de «presentación», y el criterio tiene que enunciarla en vez de
    darla por supuesta — un criterio cuyo veredicto depende de qué sistema eligió
    su banco no es un criterio.

    Con reloj de simulación integrado, el motor ejecuta PRESENTATION una vez
    por iteración, incluso cuando todavía no se ha acumulado un paso completo.
    """

    SIMULATION = "simulation"
    PRESENTATION = "presentation"


@dataclass(slots=True, frozen=True, kw_only=True)
class SystemSpec:
    """Declaración estática de un sistema: el scheduler la lee sin ejecutarlo.

    ``reads``/``writes`` son obligatorios para lo que no es inspeccionable en
    los queries — es decir, para todo acceso vía ``world.iter()``/``world.get()``.
    ``records_commands`` y ``main_thread`` mapean a los recursos sintéticos
    ``Structural`` y ``MainThread`` del schedule (docs/design/frame-v1.md §1).
    """

    name: str
    queries: tuple[QuerySpec, ...] = field(default_factory=tuple)
    reads: tuple[type, ...] = field(default_factory=tuple)
    writes: tuple[type, ...] = field(default_factory=tuple)
    records_commands: bool = False
    main_thread: bool = False
    #: SIMULACIÓN por omisión. Es el valor conservador: un sistema que nadie
    #: clasificó se detiene con la pausa, que es lo que casi siempre se quiere.
    #: Al revés —presentación por omisión— la pausa no pararía nada y el fallo
    #: sería que el juego sigue corriendo con el menú abierto.
    phase: SystemPhase = SystemPhase.SIMULATION


def system(
    *,
    queries: list[dict] | tuple[dict, ...] = (),
    reads: tuple[type, ...] = (),
    writes: tuple[type, ...] = (),
    records_commands: bool = False,
    main_thread: bool = False,
    phase: SystemPhase = SystemPhase.SIMULATION,
) -> Callable:
    """Declara un sistema ECS con sus sets como metadatos estáticos.

    Uso::

        @system(queries=[dict(comps=(Position, Velocity), write=(Position,))],
                reads=(Position, Velocity), writes=(Position,))
        def integrate(ctx): ...

    El sistema recibe un único ``SystemContext`` (world, dt, frame, queries,
    commands). ``bind_queries`` sigue disponible para uso manual sin schedule.
    """

    specs = tuple(QuerySpec(**q) for q in queries)

    def decorate(fn: Callable) -> Callable:
        fn.__ecs_system__ = SystemSpec(
            name=fn.__qualname__,
            queries=specs,
            reads=tuple(reads),
            writes=tuple(writes),
            records_commands=records_commands,
            main_thread=main_thread,
            phase=phase,
        )
        return fn

    return decorate


def bind_queries(world, fn: Callable) -> list:
    """Crea los handles de query declarados por un sistema (una vez, en
    inicialización — regla del panel sobre el estado de ``changed=``)."""
    spec: SystemSpec | None = getattr(fn, "__ecs_system__", None)
    if spec is None:
        raise TypeError(f"{fn!r} no es un sistema (@system)")
    return [
        world.query(
            *q.comps,
            write=q.write,
            changed=q.changed,
            entities=q.entities,
            with_tags=q.with_tags,
            without_tags=q.without_tags,
        )
        for q in spec.queries
    ]
