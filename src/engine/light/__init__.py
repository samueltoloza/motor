"""engine.light — L2: iluminación.

Capa L2: **no importa la RHI ni la plataforma**. Aquí vive la representación de
las luces y el WGSL que hace la cuenta; el buffer de GPU lo crea la feature de
L3 que las consume. Lo verifica `tests/test_layering.py`.
"""

from engine.light.lights import (
    FLOATS_PER_LIGHT,
    MAX_LIGHTS,
    VEC4_PER_LIGHT,
    Light,
    LightKind,
    LightSet,
    wgsl_lighting,
)

__all__ = [
    "FLOATS_PER_LIGHT",
    "MAX_LIGHTS",
    "VEC4_PER_LIGHT",
    "Light",
    "LightKind",
    "LightSet",
    "wgsl_lighting",
]
