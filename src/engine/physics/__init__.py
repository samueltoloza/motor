"""engine.physics — L3: colisión de círculos en XZ, vectorizada.

La Fase 7. Sale de lo que el slice pedía: en `games/colonia` los agentes se
atravesaban entre sí y atravesaban los montones.

Usa `engine.spatial` (L2) y **no** `engine.ai`, que es su igual en L3. Esa es la
razón por la que la rejilla bajó de capa.
"""

from engine.physics.collision import CollisionWorld, PhysicsStats
from engine.physics.motion import (
    DT_CRITERIO,
    GRAVEDAD,
    aplicar_impulso,
    caida_analitica,
    integrar,
    masas_a_inversas,
)

__all__ = [
    "DT_CRITERIO",
    "GRAVEDAD",
    "CollisionWorld",
    "PhysicsStats",
    "aplicar_impulso",
    "caida_analitica",
    "integrar",
    "masas_a_inversas",
]
