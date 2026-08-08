"""engine.render.raymarch — la máquina del raymarch y su ODE de referencia.

`feature` es genérico y no sabe de física; `schwarzschild` es la ODE que la
Fase 8 midió, promovida del juego al motor (criterio C9).
"""

from engine.render.raymarch.acumulador import AccumulateFeature, halton, jitter_halton
from engine.render.raymarch.feature import RaymarchBlit, RaymarchFeature
from engine.render.raymarch.schwarzschild import (
    DISTANCIA_CAMARA,
    DOPPLER_INVERTIDO,
    PASOS,
    PHI_MAX,
    RS,
    SANO,
    SIN_CURVATURA,
    SOMBRA_PINTADA,
    SOMBRA_TEORICA_RS,
    WGSL_FS,
    SchwarzschildUniform,
)

__all__ = [
    "DISTANCIA_CAMARA",
    "DOPPLER_INVERTIDO",
    "PASOS",
    "PHI_MAX",
    "RS",
    "SANO",
    "SIN_CURVATURA",
    "SOMBRA_PINTADA",
    "SOMBRA_TEORICA_RS",
    "WGSL_FS",
    "AccumulateFeature",
    "RaymarchBlit",
    "RaymarchFeature",
    "SchwarzschildUniform",
    "halton",
    "jitter_halton",
]
