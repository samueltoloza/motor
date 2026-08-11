"""engine.anim — L2: animación de esqueletos.

Capa L2: **no importa la RHI ni la plataforma**. Aquí viven la anotación de
contacto, la mezcla de clips y el grafo de estados; quien sube las matrices a la
GPU es `engine.render.skinning`, que es L3. Lo verifica `tests/test_layering.py`
con `_CHECK_ANIM`, añadido en el mismo commit que este paquete porque el panel
de diseño contó (hallazgo B8) que un paquete nuevo sin su frontera no dispara
ningún test: `test_layering` nombra los paquetes **uno a uno**.

Que sea L2 no es una etiqueta: es lo que permite que los criterios de animación
—C7, C8 y C9— corran enteros sin adaptador gráfico, y por tanto que el CI por
defecto los ejecute en vez de saltárselos.
"""

from engine.anim.blend import (
    SLERP_LINEAR_THRESHOLD,
    blend_poses,
    lerp_many,
    quat_angle_between,
    sample_blended,
    slerp_many,
)
from engine.anim.contacts import (
    DEFAULT_CONTACT_MARGIN,
    DEFAULT_HEIGHT_MARGIN,
    DEFAULT_SAMPLES,
    ClipContacts,
    ContactInterval,
    detect_contacts,
    node_heights,
    phase_of,
)
from engine.anim.graph import DEFAULT_TRANSITION, AnimGraph, AnimState, support_world_position
from engine.anim.root_motion import FootLock, RootMotion, root_translation, strip_root

__all__ = [
    "DEFAULT_CONTACT_MARGIN",
    "DEFAULT_HEIGHT_MARGIN",
    "DEFAULT_SAMPLES",
    "DEFAULT_TRANSITION",
    "SLERP_LINEAR_THRESHOLD",
    "AnimGraph",
    "AnimState",
    "ClipContacts",
    "ContactInterval",
    "FootLock",
    "RootMotion",
    "blend_poses",
    "detect_contacts",
    "lerp_many",
    "node_heights",
    "phase_of",
    "quat_angle_between",
    "root_translation",
    "sample_blended",
    "slerp_many",
    "strip_root",
    "support_world_position",
]
