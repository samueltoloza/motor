"""engine.ai — L3: patrones de IA por-entidad, vectorizados por lotes.

Los tres patrones que la Fase 6 entrega como piezas de primera clase del motor,
no como trucos del juego: **utility AI por lotes**, **time-slicing** de
decisiones y **consulta espacial** de objetivo.

Capa L3 (Arquitectura §5, «AI/Navigation»), pero **sin dependencias de L0**: la
IA no toca GPU ni ventana, y el test de capas lo verifica. Es lo que permite
medir el presupuesto de CPU headless, como exige Constitución §4.4.

Lo que estos módulos NO son: un framework de comportamiento. No hay árboles de
decisión, ni máquinas de estado, ni planificador. Hay tres piezas que el juego
compone, porque el eje del motor es que el gameplay se escribe en Python y el
motor aporta el camino de datos.
"""

from engine.ai.slicing import NUNCA, SliceScheduler
from engine.ai.spatial import SpatialGrid, sin_objetivo
from engine.ai.utility import Consideration, Curve, UtilityBrain, UtilityPolicy

__all__ = [
    "NUNCA",
    "Consideration",
    "Curve",
    "SliceScheduler",
    "SpatialGrid",
    "UtilityBrain",
    "UtilityPolicy",
    "sin_objetivo",
]
