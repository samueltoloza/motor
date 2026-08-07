"""engine.text — L2: fuente de trazos, metricas y atlas.

Sin GPU, sin assets y sin dependencias nuevas: la lista blanca de la
Constitucion §2 esta cerrada y no contiene ninguna libreria de fuentes.

Es L2 por la misma regla que hizo nacer `engine.spatial` en la Fase 7: una
fuente no sabe quien la dibuja. El batch, el pipeline y el pase viven en L3.
"""

from engine.text.fuente import (
    ANCHURA_TRAZO,
    AVANCE,
    COMPONENTES,
    PX_EM_MINIMO,
    SIN_GLIFO,
    TRAZOS,
    Fuente,
)

__all__ = [
    "ANCHURA_TRAZO",
    "AVANCE",
    "COMPONENTES",
    "PX_EM_MINIMO",
    "SIN_GLIFO",
    "TRAZOS",
    "Fuente",
]
