"""engine.spatial — L2: estructuras espaciales, sin política de dominio.

Nació en la Fase 7 al bajar `SpatialGrid` desde `engine.ai`. La razón es de
capas y no de gusto: `engine.ai` y `engine.physics` son **ambos L3**, y dos
módulos de la misma capa no deben depender entre sí. Una rejilla uniforme no
sabe qué indexa —recursos para la IA, agentes para la física— y por tanto es un
dato, no una política: su sitio es L2.

Lo que este paquete **no** hace: no decide radios, ni cotas de candidatos, ni
cadencias de reconstrucción. Esas son decisiones del que la usa, y cada usuario
declara las suyas.
"""

from engine.spatial.grid import RhiGridDesincronizada, SpatialGrid, sin_objetivo
from engine.spatial.raycast import (
    NO_HIT,
    Hit,
    raycast,
    raycast_brute_force,
    raycast_many,
)

__all__ = [
    "NO_HIT",
    "Hit",
    "RhiGridDesincronizada",
    "SpatialGrid",
    "raycast",
    "raycast_brute_force",
    "raycast_many",
    "sin_objetivo",
]
