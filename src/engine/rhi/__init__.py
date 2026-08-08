"""engine.rhi — L0: Render Hardware Interface.

Frontera con la GPU (Constitución §2, Nivel A; diseño en ADR-0003 y
docs/design/rhi-v1.md). El resto del motor consume exclusivamente los tipos
de ``engine.rhi.api`` y ``engine.rhi.descriptors``; el backend wgpu vive en
``engine.rhi._wgpu`` y sus tipos jamás lo abandonan.

v1 (Fase 2): recursos (buffers, texturas, samplers), pipelines WGSL con
layouts declarativos, frames con passes multi-attachment, instancing,
timestamps de GPU y stats por frame.
"""

from engine.rhi.api import (
    AdapterDescription,
    BackbufferTarget,
    BindGroup,
    Buffer,
    ColorAttachment,
    ComputePass,
    DepthAttachment,
    FeatureBit,
    Frame,
    GraphicsContext,
    Pipeline,
    RenderPass,
    Sampler,
    Texture,
)
from engine.rhi.descriptors import (
    AddressMode,
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BlendMode,
    BufferUsage,
    CompareFunction,
    ComputePipelineDesc,
    CullMode,
    DepthState,
    FilterMode,
    GpuTimings,
    IndexFormat,
    LoadOp,
    PipelineDesc,
    PrimitiveTopology,
    RhiFrameStats,
    RhiValidationError,
    SamplerDesc,
    ShaderStage,
    StoreOp,
    TextureFormat,
    TextureSampleType,
    TextureUsage,
    TextureViewDesc,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
    ViewDimension,
)

__all__ = [
    "AdapterDescription",
    "AddressMode",
    "BackbufferTarget",
    "BindGroup",
    "BindGroupLayoutDesc",
    "Binding",
    "BindingType",
    "BlendMode",
    "Buffer",
    "BufferUsage",
    "ColorAttachment",
    "CompareFunction",
    "ComputePass",
    "ComputePipelineDesc",
    "CullMode",
    "DepthAttachment",
    "DepthState",
    "FeatureBit",
    "FilterMode",
    "Frame",
    "GpuTimings",
    "GraphicsContext",
    "IndexFormat",
    "LoadOp",
    "Pipeline",
    "PipelineDesc",
    "PrimitiveTopology",
    "RenderPass",
    "RhiFrameStats",
    "RhiValidationError",
    "Sampler",
    "SamplerDesc",
    "ShaderStage",
    "StoreOp",
    "Texture",
    "TextureFormat",
    "TextureSampleType",
    "TextureUsage",
    "TextureViewDesc",
    "VertexAttribute",
    "VertexBufferLayout",
    "VertexFormat",
    "ViewDimension",
    "create_graphics_context",
]


def create_graphics_context(window, *, prefer_high_performance: bool = True) -> GraphicsContext:
    """Crea el contexto gráfico del backend activo para una ventana.

    Import perezoso del backend: importar ``engine.rhi`` no debe cargar
    wgpu (regla de capas, verificada por test).
    """
    from engine.rhi._wgpu import WgpuGraphicsContext

    return WgpuGraphicsContext(window, prefer_high_performance=prefer_high_performance)
