"""engine.render — L3: features de render que consumen el ECS.

Capa L3: puede importar L2 (ecs, jobs) y L0 (rhi, platform) — las
dependencias descendentes son legales. Es aquí donde el `gfx` entra en
escena, nunca en el `SystemContext` de L2.
"""

from engine.render.camera import FlyCamera, look_at, look_to, orthographic, perspective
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
from engine.render.particles import ParticleFeature
from engine.render.passes import (
    DeclaredPass,
    PassSequence,
    RenderDestination,
    RenderStage,
    SequenceStep,
    StageMismatch,
    compose_sequence,
)
from engine.render.pbr import (
    LUT_SAMPLES,
    LUT_SIZE,
    BrdfLut,
    PbrParams,
    wgsl_pbr,
)
from engine.render.post import (
    CURVA_ACES,
    CURVA_REINHARD,
    CURVAS,
    DEFAULT_EXPOSURE,
    DEFAULT_WHITE,
    HDR_FORMATS,
    LINEAR_8BIT_FORMATS,
    SRGB_FORMATS,
    TonemapFeature,
    aces_reference,
    needs_manual_encode,
    reference_for,
    srgb_encode,
    tonemap_reference,
    tonemap_wgsl,
)
from engine.render.shadow import (
    DEFAULT_DEPTH_BIAS,
    DEFAULT_NORMAL_BIAS,
    DEFAULT_SHADOW_SIZE,
    ShadowMap,
    ShadowMapFeature,
    light_view_proj,
    shadow_wgsl,
)
from engine.render.skinning import SkinningCompute, SkinningFeature, piel_cpu
from engine.render.texto import TextOverlayFeature
from engine.render.transform import ESCALA_POR_OMISION, IDENTIDAD
from engine.render.vertex import (
    GEOMETRY_LAYOUTS,
    LAYOUT_BASE,
    VERTEX_FLOATS,
    VERTEX_STRIDE,
    InstanceLayout,
)

__all__ = [
    "CURVAS",
    "CURVA_ACES",
    "CURVA_REINHARD",
    "DEFAULT_DEPTH_BIAS",
    "DEFAULT_EXPOSURE",
    "DEFAULT_NORMAL_BIAS",
    "DEFAULT_SHADOW_SIZE",
    "DEFAULT_WHITE",
    "ESCALA_POR_OMISION",
    "GEOMETRY_LAYOUTS",
    "HDR_FORMATS",
    "IDENTIDAD",
    "LAYOUT_BASE",
    "LINEAR_8BIT_FORMATS",
    "LUT_SAMPLES",
    "LUT_SIZE",
    "MAX_SIZE_CLASSES",
    "SRGB_FORMATS",
    "VERTEX_FLOATS",
    "VERTEX_STRIDE",
    "VERTICES_PANTALLA_COMPLETA",
    "BrdfLut",
    "DeclaredPass",
    "FlyCamera",
    "FullscreenPass",
    "InstanceLayout",
    "InstancedMeshFeature",
    "MaterialError",
    "MaterialTable",
    "MeshData",
    "MeshGroup",
    "MeshLayoutError",
    "OffscreenTarget",
    "ParticleFeature",
    "PassSequence",
    "PbrParams",
    "RenderDestination",
    "RenderFeature",
    "RenderStage",
    "SequenceStep",
    "ShadowMap",
    "ShadowMapFeature",
    "SkinningCompute",
    "SkinningFeature",
    "StageMismatch",
    "TextOverlayFeature",
    "TonemapFeature",
    "Upscale",
    "aces_reference",
    "compose_sequence",
    "cube_mesh",
    "light_view_proj",
    "look_at",
    "look_to",
    "needs_manual_encode",
    "orthographic",
    "perspective",
    "piel_cpu",
    "reference_for",
    "shadow_wgsl",
    "srgb_encode",
    "tonemap_reference",
    "tonemap_wgsl",
    "wgsl_pbr",
]
