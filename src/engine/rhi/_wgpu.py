"""Backend wgpu de la RHI (L0, privado).

Único módulo del motor que importa wgpu. Los tipos de wgpu no salen de aquí:
la verificación es un test de capas, no una convención.
"""

import wgpu
from wgpu.backends.wgpu_native import GPUCanvasContext

from engine.core.log import get_logger
from engine.rhi.api import AdapterDescription, ClearColor, FeatureBit, GraphicsContext

_log = get_logger("rhi.wgpu")

# Mapeo wgpu → dominio del motor. Solo se solicitan al device las features
# que el adaptador expone Y el motor modela: todo lo demás queda fuera para
# que el fallback sea el camino por defecto (ADR-0003).
_FEATURE_MAP: dict[str, FeatureBit] = {
    "timestamp-query": FeatureBit.TIMESTAMP_QUERY,
    "push-constants": FeatureBit.PUSH_CONSTANTS,
    "multi-draw-indirect": FeatureBit.MULTI_DRAW_INDIRECT,
    "multi-draw-indirect-count": FeatureBit.MULTI_DRAW_INDIRECT_COUNT,
    "indirect-first-instance": FeatureBit.INDIRECT_FIRST_INSTANCE,
    "texture-binding-array": FeatureBit.TEXTURE_BINDING_ARRAY,
    "buffer-binding-array": FeatureBit.BUFFER_BINDING_ARRAY,
    "partially-bound-binding-array": FeatureBit.BINDING_ARRAY_PARTIAL,
    "experimental-mesh-shader": FeatureBit.MESH_SHADER,
    "mesh-shader": FeatureBit.MESH_SHADER,
}


def map_features(wgpu_features: set[str]) -> FeatureBit:
    """Traduce el set de features de wgpu al Flag del motor."""
    bits = FeatureBit.NONE
    for name, bit in _FEATURE_MAP.items():
        if name in wgpu_features:
            bits |= bit
    return bits


class WgpuGraphicsContext(GraphicsContext):
    """Device wgpu + superficie de ventana, con presentación configurada."""

    __slots__ = ("_adapter_desc", "_canvas", "_closed", "_device", "_format", "_queue", "_size")

    def __init__(self, window, *, prefer_high_performance: bool = True) -> None:
        power = "high-performance" if prefer_high_performance else "low-power"
        adapter = wgpu.gpu.request_adapter_sync(power_preference=power)
        available = set(adapter.features)
        wanted = [name for name in _FEATURE_MAP if name in available]
        self._device = adapter.request_device_sync(required_features=wanted)
        self._queue = self._device.queue
        self._adapter_desc = AdapterDescription(
            name=adapter.info.get("device", "desconocido"),
            backend=adapter.info.get("backend_type", "desconocido"),
            adapter_type=adapter.info.get("adapter_type", "desconocido"),
            features=map_features(available),
        )

        self._canvas = GPUCanvasContext(window.present_info())
        width, height = window.framebuffer_size
        self._size = (width, height)
        self._canvas.set_physical_size(width, height)
        self._format = self._canvas.get_preferred_format(adapter)
        self._canvas.configure(device=self._device, format=self._format)
        self._closed = False
        _log.info(
            "contexto gráfico: %s (%s, %s) · formato %s · features %s",
            self._adapter_desc.name,
            self._adapter_desc.backend,
            self._adapter_desc.adapter_type,
            self._format,
            self._adapter_desc.features,
        )

    @property
    def adapter(self) -> AdapterDescription:
        return self._adapter_desc

    def resize(self, width: int, height: int) -> None:
        if self._closed:
            raise RuntimeError("resize() sobre un GraphicsContext cerrado")
        # Se registra siempre (incluida la minimización a 0x0, que suspende
        # el render); la superficie solo se reconfigura con tamaño válido.
        self._size = (width, height)
        if width > 0 and height > 0:
            self._canvas.set_physical_size(width, height)

    def render_clear(self, color: ClearColor) -> None:
        if self._closed:
            raise RuntimeError("render_clear() sobre un GraphicsContext cerrado")
        if 0 in self._size:
            # Ventana minimizada: presentar sobre una superficie 0x0 mete a
            # wgpu en su camino de rescate (reconfigure fallido + textura
            # dummy por frame). El frame se salta, sin trabajo ni warnings.
            return
        texture = self._canvas.get_current_texture()
        encoder = self._device.create_command_encoder()
        render_pass = encoder.begin_render_pass(
            color_attachments=[
                {
                    "view": texture.create_view(),
                    "clear_value": color,
                    "load_op": wgpu.LoadOp.clear,
                    "store_op": wgpu.StoreOp.store,
                }
            ]
        )
        render_pass.end()
        self._queue.submit([encoder.finish()])
        self._canvas.present()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._canvas.unconfigure()
        # Suelta la superficie wgpu de forma determinista AHORA (vía
        # refcount), no en un __del__ tardío que podría ejecutarse después de
        # glfw.destroy_window()/terminate() con la ventana ya muerta.
        self._canvas = None
        self._device.destroy()
