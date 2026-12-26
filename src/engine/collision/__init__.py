"""Colisión contra malla triangular (L2) — Fase 20.

Diecinueve fases construyeron un motor de simulación: agentes vectorizados sobre
un plano, colisión de círculos en XZ (`engine.physics`, L3) y terreno de altura
por columna (`engine.terrain`). **Nada de eso sabe qué es una pared** — un
heightmap no puede representar un voladizo, una pared vertical ni un techo, por
construcción, porque es una altura por columna.

Este paquete es la respuesta, y es **L2**: motor puro, sin plataforma. No cuelga
de `engine.physics`, que es L3 y es *dinámica de agentes*, otra cosa; ni de
`engine.spatial`, que indexa **puntos** y cuya `SpatialGrid` no sirve aquí — el
panel de diseño lo midió: `cell_of` devuelve **una** celda por elemento y
`rebuild` hace `bincount` sobre esa clave, mientras que un triángulo necesita
entre 2,5 y 186 entradas según el tamaño de celda. Lo que se hereda de aquel
módulo es la **forma** `order`/`start`/`counts`, no el código.

La frontera la cierra `tests/test_layering.py` con su propia entrada. Un paquete
nuevo sin comprobación de capas no dispara ningún test: su capa sería una
afirmación de la documentación y nadie se enteraría hasta romperla.
"""

from engine.collision.dynamic import (
    DEFAULT_FRICTION,
    STATIC_SOURCE,
    SUPPORT_SKIN,
    WALKABLE_NY,
    DynamicMesh,
    DynamicWorld,
    ScalarDynamicWorld,
    SupportContact,
    SurfacePhysics,
    invert_rigid,
    rigid,
    rotation_y,
)
from engine.collision.grid import MAX_CELL_OCCUPANCY, TriangleGrid, suggest_cell_size
from engine.collision.mesh import (
    NORMAL_Y_FLOOR,
    CollisionMesh,
    InconsistentClassification,
    SurfaceClass,
)
from engine.collision.queries import find_ceiling, find_floor, find_walls, raycast
from engine.collision.resolve import (
    BODY_HEIGHT,
    BODY_RADIUS,
    DT,
    M_CROSSOVER,
    RESOLVE_PASSES,
    V_MAX,
    V_MAX_FALL,
    ScalarCollider,
    move_and_slide,
    residual_penetration,
    rho,
    substeps_for,
)
from engine.collision.sweep import SegmentSweep

__all__ = [
    "BODY_HEIGHT",
    "BODY_RADIUS",
    "DEFAULT_FRICTION",
    "DT",
    "MAX_CELL_OCCUPANCY",
    "M_CROSSOVER",
    "NORMAL_Y_FLOOR",
    "RESOLVE_PASSES",
    "STATIC_SOURCE",
    "SUPPORT_SKIN",
    "V_MAX",
    "V_MAX_FALL",
    "WALKABLE_NY",
    "CollisionMesh",
    "DynamicMesh",
    "DynamicWorld",
    "InconsistentClassification",
    "ScalarCollider",
    "ScalarDynamicWorld",
    "SegmentSweep",
    "SupportContact",
    "SurfaceClass",
    "SurfacePhysics",
    "TriangleGrid",
    "find_ceiling",
    "find_floor",
    "find_walls",
    "invert_rigid",
    "move_and_slide",
    "raycast",
    "residual_penetration",
    "rho",
    "rigid",
    "rotation_y",
    "substeps_for",
    "suggest_cell_size",
]
