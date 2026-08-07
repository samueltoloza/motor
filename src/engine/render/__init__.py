"""engine.render — L3: features de render que consumen el ECS.

Capa L3: puede importar L2 (ecs, jobs) y L0 (rhi, platform) — las
dependencias descendentes son legales. Es aquí donde el `gfx` entra en
escena, nunca en el `SystemContext` de L2.
"""

from engine.render.camera import FlyCamera, look_at, look_to, perspective
from engine.render.feature import RenderFeature
from engine.render.fullscreen import (
    VERTICES_PANTALLA_COMPLETA,
    FullscreenPass,
    OffscreenTarget,
    Upscale,
)
from engine.render.instanced import (
    InstancedMeshFeature,
    MeshData,
    MeshGroup,
    MeshLayoutError,
    cube_mesh,
)
from engine.render.materials import MAX_SIZE_CLASSES, MaterialError, MaterialTable
from engine.render.texto import TextOverlayFeature

__all__ = [
    "MAX_SIZE_CLASSES",
    "VERTICES_PANTALLA_COMPLETA",
    "FlyCamera",
    "FullscreenPass",
    "InstancedMeshFeature",
    "MaterialError",
    "MaterialTable",
    "MeshData",
    "MeshGroup",
    "MeshLayoutError",
    "OffscreenTarget",
    "RenderFeature",
    "TextOverlayFeature",
    "Upscale",
    "cube_mesh",
    "look_at",
    "look_to",
    "perspective",
]
