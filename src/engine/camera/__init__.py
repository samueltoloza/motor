"""engine.camera — cámaras de juego (L3), subsistema 67 de la Fase 20.

**L3 y no L2**, porque consume `engine.collision` para acortar el brazo contra la
geometría. Y **no vive en `engine.render`** aunque sea lo intuitivo: importar ese
paquete mete `engine.rhi` en `sys.modules`, y entonces cualquier criterio que
tocase la cámara pasaría a ser un test de hardware que el CI por omisión se salta.

De ahí el contrato: estas cámaras devuelven **puntos** —`eye`, `target`, `up`—,
nunca matrices. Componer la matriz de vista es trabajo de quien ya puede importar
render, y de un `look_to` que existe desde la Fase 2.
"""

from engine.camera.follow import (
    CLOSE_FRACTION,
    DEFAULT_DISTANCE,
    DEFAULT_TAU,
    MIN_DISTANCE,
    FollowCamera,
)

__all__ = [
    "CLOSE_FRACTION",
    "DEFAULT_DISTANCE",
    "DEFAULT_TAU",
    "MIN_DISTANCE",
    "FollowCamera",
]
