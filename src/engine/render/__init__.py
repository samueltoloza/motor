"""engine.render — L3: features de render que consumen el ECS.

Capa L3: puede importar L2 (ecs, jobs) y L0 (rhi, platform) — las
dependencias descendentes son legales. Es aquí donde el `gfx` entra en
escena, nunca en el `SystemContext` de L2.
"""

from engine.render.feature import RenderFeature
from engine.render.instanced import InstancedMeshFeature, MeshData, cube_mesh

__all__ = ["InstancedMeshFeature", "MeshData", "RenderFeature", "cube_mesh"]
