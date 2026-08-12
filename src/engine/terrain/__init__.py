"""engine.terrain — L2: datos de terreno.

Capa L2: **no importa la RHI ni la plataforma**. Aquí viven el heightmap, su
muestreo y su gradiente; quien los convierte en triángulos es
`engine.render` (subsistema 43b, L3). Lo verifica `tests/test_layering.py` con
`_CHECK_TERRAIN`, añadido en el mismo commit que este paquete porque el hallazgo
B8 del panel contó que `test_layering` nombra los paquetes **uno a uno**: uno
nuevo sin su comprobación no dispara ningún test.

Que sea L2 es lo que permite medir la física con altura **headless**, y eso no
es cosmético — la Constitución fija que la CPU se mide sin iGPU dibujando,
porque con ella la contención de bus multiplica la simulación por ~4.
"""

from engine.terrain.chunks import DEFAULT_CHUNK, ChunkGrid, chunk_mesh
from engine.terrain.heightmap import HeightCache, HeightMap, ramp, triangle_slope

__all__ = [
    "DEFAULT_CHUNK",
    "ChunkGrid",
    "HeightCache",
    "HeightMap",
    "chunk_mesh",
    "ramp",
    "triangle_slope",
]
