"""engine.render — L3: features de render que consumen el ECS.

Capa L3: puede importar L2 (ecs, jobs) y L0 (rhi, platform) — las
dependencias descendentes son legales. Es aquí donde el `gfx` entra en
escena, nunca en el `SystemContext` de L2.
"""

from engine.render.bloom import (
    DEFAULT_BLOOM_INTENSITY,
    DEFAULT_BLOOM_KNEE,
    DEFAULT_BLOOM_LEVELS,
    DEFAULT_BLOOM_THRESHOLD,
    BloomPipeline,
)
from engine.render.camera import (
    FOLLOW_FOV_Y,
    FlyCamera,
    fill_follow_view_proj_batch,
    follow_view_proj,
    look_at,
    look_to,
    orthographic,
    perspective,
)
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
    sphere_mesh,
)
from engine.render.level import LevelFeature
from engine.render.materials import (
    MAX_SIZE_CLASSES,
    MaterialError,
    MaterialTable,
    load_gltf_textures,
    plan_size_classes,
    register_gltf_materials,
)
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
from engine.render.point_shadow import PointShadowFeature, PointShadowMap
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
from engine.render.skinning import (
    SkinningCompute,
    SkinningFeature,
    normal_matrices,
    skin_cpu,
)
from engine.render.surface import RenderSurface, scaled_extent, validate_render_scale
from engine.render.texto import TextOverlayFeature
from engine.render.transform import DEFAULT_SCALE, IDENTITY
from engine.render.vertex import (
    BASE_LAYOUT,
    GEOMETRY_LAYOUTS,
    VERTEX_FLOATS,
    VERTEX_STRIDE,
    InstanceLayout,
)

__all__ = [
    "BASE_LAYOUT",
    "CURVAS",
    "CURVA_ACES",
    "CURVA_REINHARD",
    "DEFAULT_BLOOM_INTENSITY",
    "DEFAULT_BLOOM_KNEE",
    "DEFAULT_BLOOM_LEVELS",
    "DEFAULT_BLOOM_THRESHOLD",
    "DEFAULT_DEPTH_BIAS",
    "DEFAULT_EXPOSURE",
    "DEFAULT_NORMAL_BIAS",
    "DEFAULT_SCALE",
    "DEFAULT_SHADOW_SIZE",
    "DEFAULT_WHITE",
    "FOLLOW_FOV_Y",
    "GEOMETRY_LAYOUTS",
    "HDR_FORMATS",
    "IDENTITY",
    "LINEAR_8BIT_FORMATS",
    "LUT_SAMPLES",
    "LUT_SIZE",
    "MAX_SIZE_CLASSES",
    "SRGB_FORMATS",
    "VERTEX_FLOATS",
    "VERTEX_STRIDE",
    "VERTICES_PANTALLA_COMPLETA",
    "BloomPipeline",
    "BrdfLut",
    "DeclaredPass",
    "FlyCamera",
    "FullscreenPass",
    "InstanceLayout",
    "InstancedMeshFeature",
    "LevelFeature",
    "MaterialError",
    "MaterialTable",
    "MeshData",
    "MeshGroup",
    "MeshLayoutError",
    "OffscreenTarget",
    "ParticleFeature",
    "PassSequence",
    "PbrParams",
    "PointShadowFeature",
    "PointShadowMap",
    "RenderDestination",
    "RenderFeature",
    "RenderStage",
    "RenderSurface",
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
    "fill_follow_view_proj_batch",
    "follow_view_proj",
    "light_view_proj",
    "load_gltf_textures",
    "look_at",
    "look_to",
    "needs_manual_encode",
    "normal_matrices",
    "orthographic",
    "perspective",
    "plan_size_classes",
    "reference_for",
    "register_gltf_materials",
    "scaled_extent",
    "shadow_wgsl",
    "skin_cpu",
    "sphere_mesh",
    "srgb_encode",
    "tonemap_reference",
    "tonemap_wgsl",
    "validate_render_scale",
    "wgsl_pbr",
]
