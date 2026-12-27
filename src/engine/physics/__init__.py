"""engine.physics — L3: colisión de círculos en XZ, vectorizada.

La Fase 7. Sale de lo que el slice pedía: en `games/colonia` los agentes se
atravesaban entre sí y atravesaban los montones.

Usa `engine.spatial` (L2) y **no** `engine.ai`, que es su igual en L3. Esa es la
razón por la que la rejilla bajó de capa.
"""

from engine.physics.collision import CollisionWorld, PhysicsStats
from engine.physics.motion import (
    CRITERION_DT,
    GRAVITY,
    analytic_fall,
    apply_impulse,
    integrate,
    masses_to_inverse,
)
from engine.physics.rigid import Contact, Joint, RigidBody, RigidWorld, add_ragdoll, axis_angle

__all__ = [
    "CRITERION_DT",
    "GRAVITY",
    "CollisionWorld",
    "Contact",
    "Joint",
    "PhysicsStats",
    "RigidBody",
    "RigidWorld",
    "add_ragdoll",
    "analytic_fall",
    "apply_impulse",
    "axis_angle",
    "integrate",
    "masses_to_inverse",
]
