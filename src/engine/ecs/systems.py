"""Registro mínimo de sistemas (L2).

Requisito del panel (juez de evolución): el scheduler de Fase 4 debe poder
leer los read/write sets de un sistema SIN ejecutar su cuerpo. En v1 el
decorador solo adjunta la declaración; el scheduler secuencial la ignora.
"""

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


@dataclass(slots=True, frozen=True, kw_only=True)
class SystemSpec:
    name: str
    queries: tuple[QuerySpec, ...] = field(default_factory=tuple)


def system(*, queries: list[dict] | tuple[dict, ...] = ()) -> Callable:
    """Declara un sistema ECS con sus queries como metadatos estáticos.

    Uso::

        @system(queries=[dict(comps=(Position, Velocity), write=(Position,))])
        def integrate(world, q, dt): ...

    El binding real (crear los handles de query y pasarlos al cuerpo) lo hará
    el scheduler; hoy ``bind_queries(world, fn)`` lo hace manualmente.
    """

    specs = tuple(QuerySpec(**q) for q in queries)

    def decorate(fn: Callable) -> Callable:
        fn.__ecs_system__ = SystemSpec(name=fn.__qualname__, queries=specs)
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
