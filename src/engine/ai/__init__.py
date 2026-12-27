"""engine.ai — L3: patrones de IA por-entidad, vectorizados por lotes.

Los patrones que la Fase 6 entrega como piezas de primera clase del motor, no
como trucos del juego: **utility AI por lotes** y **time-slicing** de decisiones.

La **consulta espacial** vivía aquí y bajó a `engine.spatial` (L2) en la Fase 7:
una rejilla uniforme no sabe qué indexa, y `engine.physics` —que es L3, igual
que este paquete— también la necesita.

Capa L3 (Arquitectura §5, «AI/Navigation»), pero **sin dependencias de L0**: la
IA no toca GPU ni ventana, y el test de capas lo verifica. Es lo que permite
medir el presupuesto de CPU headless, como exige Constitución §4.4.

Lo que estos módulos NO son: un framework de comportamiento. No hay árboles de
decisión, ni máquinas de estado, ni planificador. Hay tres piezas que el juego
compone, porque el eje del motor es que el gameplay se escribe en Python y el
motor aporta el camino de datos.
"""

from engine.ai.navigation import NavMesh, NavPath
from engine.ai.slicing import NUNCA, SliceScheduler
from engine.ai.utility import Consideration, Curve, UtilityBrain, UtilityPolicy

__all__ = [
    "NUNCA",
    "Consideration",
    "Curve",
    "NavMesh",
    "NavPath",
    "SliceScheduler",
    "UtilityBrain",
    "UtilityPolicy",
]
