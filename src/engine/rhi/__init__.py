"""engine.rhi — L0: Render Hardware Interface.

Frontera con la GPU (Constitución §2, Nivel A; diseño en ADR-0003). El resto
del motor consume exclusivamente los tipos de ``engine.rhi.api``; el backend
wgpu vive en ``engine.rhi._wgpu`` y sus tipos jamás lo abandonan.

v0 (Fase 1): adaptador + device + superficie + clear. Las primitivas de
render real (buffers, pipelines, bundles) llegan en Fase 2 sobre esta base.
"""

from engine.rhi.api import AdapterDescription, FeatureBit, GraphicsContext

__all__ = ["AdapterDescription", "FeatureBit", "GraphicsContext", "create_graphics_context"]


def create_graphics_context(window, *, prefer_high_performance: bool = True) -> GraphicsContext:
    """Crea el contexto gráfico del backend activo para una ventana.

    Import perezoso del backend: importar ``engine.rhi.api`` no debe cargar
    wgpu (regla de capas, verificada por test).
    """
    from engine.rhi._wgpu import WgpuGraphicsContext

    return WgpuGraphicsContext(window, prefer_high_performance=prefer_high_performance)
