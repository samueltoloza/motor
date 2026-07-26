"""Backend wgpu de la RHI (L0, privado).

Único módulo del motor que importa wgpu. Los tipos de wgpu no salen de aquí:
la verificación es un test de capas, no una convención.

Contrato del hot path (docs/design/rhi-v1.md): cada método de RenderPass es
una llamada nativa con argumentos pre-resueltos más un contador. Toda la
validación y traducción de descriptores ocurre en la creación de recursos.
"""

import time

import wgpu
from wgpu.backends.wgpu_native import GPUCanvasContext

from engine.core.log import get_logger
from engine.rhi.api import (
    AdapterDescription,
    BackbufferTarget,
    BindGroup,
    Buffer,
    ClearColor,
    ColorAttachment,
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
    BindGroupLayoutDesc,
    BindingType,
    BufferUsage,
    GpuTimings,
    IndexFormat,
    PipelineDesc,
    RhiFrameStats,
    RhiValidationError,
    SamplerDesc,
    ShaderStage,
    TextureFormat,
    TextureUsage,
)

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

_BUFFER_USAGE_MAP: dict[BufferUsage, int] = {
    BufferUsage.VERTEX: wgpu.BufferUsage.VERTEX,
    BufferUsage.INDEX: wgpu.BufferUsage.INDEX,
    BufferUsage.UNIFORM: wgpu.BufferUsage.UNIFORM,
    BufferUsage.STORAGE: wgpu.BufferUsage.STORAGE,
    BufferUsage.INDIRECT: wgpu.BufferUsage.INDIRECT,
    BufferUsage.COPY_SRC: wgpu.BufferUsage.COPY_SRC,
    BufferUsage.COPY_DST: wgpu.BufferUsage.COPY_DST,
}

_TEXTURE_USAGE_MAP: dict[TextureUsage, int] = {
    TextureUsage.SAMPLED: wgpu.TextureUsage.TEXTURE_BINDING,
    TextureUsage.RENDER_TARGET: wgpu.TextureUsage.RENDER_ATTACHMENT,
    TextureUsage.STORAGE: wgpu.TextureUsage.STORAGE_BINDING,
    TextureUsage.COPY_SRC: wgpu.TextureUsage.COPY_SRC,
    TextureUsage.COPY_DST: wgpu.TextureUsage.COPY_DST,
}

_STAGE_MAP: dict[ShaderStage, int] = {
    ShaderStage.VERTEX: wgpu.ShaderStage.VERTEX,
    ShaderStage.FRAGMENT: wgpu.ShaderStage.FRAGMENT,
}

MAX_TIMESTAMP_PASSES = 8
_TS_QUERIES = MAX_TIMESTAMP_PASSES * 2
_TS_BUFFER_SIZE = _TS_QUERIES * 8
_TS_STAGING_RING = 3


def map_features(wgpu_features: set[str]) -> FeatureBit:
    """Traduce el set de features de wgpu al Flag del motor."""
    bits = FeatureBit.NONE
    for name, bit in _FEATURE_MAP.items():
        if name in wgpu_features:
            bits |= bit
    return bits


def _map_flags(flags, table: dict) -> int:
    value = 0
    for member, native in table.items():
        if member in flags:
            value |= native
    return value


def _timestamp_period(queue) -> float:
    """Ticks→ns del dispositivo, vía el ffi de wgpu-py (poke privado de L0)."""
    try:
        from wgpu.backends.wgpu_native._api import libf

        return float(libf.wgpuQueueGetTimestampPeriod(queue._internal))
    except Exception:
        _log.warning("wgpuQueueGetTimestampPeriod no disponible; timings de GPU en ticks crudos")
        return 1.0


class WgpuBuffer(Buffer):
    __slots__ = ("_size", "_usage", "native")

    def __init__(self, native, size: int, usage: BufferUsage) -> None:
        self.native = native
        self._size = size
        self._usage = usage

    @property
    def size(self) -> int:
        return self._size

    @property
    def usage(self) -> BufferUsage:
        return self._usage


class WgpuTexture(Texture):
    __slots__ = ("_format", "_height", "_width", "native", "view")

    def __init__(self, native, width: int, height: int, fmt: TextureFormat) -> None:
        self.native = native
        self.view = native.create_view()
        self._width = width
        self._height = height
        self._format = fmt

    @property
    def width(self) -> int:
        return self._width

    @property
    def height(self) -> int:
        return self._height

    @property
    def format(self) -> TextureFormat:
        return self._format


class WgpuSampler(Sampler):
    __slots__ = ("native",)

    def __init__(self, native) -> None:
        self.native = native


class WgpuPipeline(Pipeline):
    __slots__ = ("_bind_layouts", "native")

    def __init__(self, native, bind_layouts: tuple[BindGroupLayoutDesc, ...]) -> None:
        self.native = native
        self._bind_layouts = bind_layouts

    @property
    def bind_layouts(self) -> tuple[BindGroupLayoutDesc, ...]:
        return self._bind_layouts


class WgpuBindGroup(BindGroup):
    __slots__ = ("native",)

    def __init__(self, native) -> None:
        self.native = native


class WgpuRenderPass(RenderPass):
    """Hot path: cada método = llamada nativa pre-resuelta + contador."""

    __slots__ = ("_frame", "_native")

    def __init__(self, native, frame: WgpuFrame) -> None:
        self._native = native
        self._frame = frame

    def set_pipeline(self, pipeline: WgpuPipeline) -> None:
        self._native.set_pipeline(pipeline.native)
        self._frame.calls += 1

    def set_bind_group(self, index: int, group: WgpuBindGroup) -> None:
        self._native.set_bind_group(index, group.native)
        self._frame.calls += 1

    def set_vertex_buffer(self, slot: int, buffer: WgpuBuffer) -> None:
        self._native.set_vertex_buffer(slot, buffer.native)
        self._frame.calls += 1

    def set_index_buffer(self, buffer: WgpuBuffer, format: IndexFormat) -> None:
        self._native.set_index_buffer(buffer.native, format.value)
        self._frame.calls += 1

    def draw(self, vertex_count: int, *, instances: int = 1) -> None:
        self._native.draw(vertex_count, instances)
        self._frame.calls += 1
        self._frame.draws += 1
        self._frame.instances += instances

    def draw_indexed(self, index_count: int, *, instances: int = 1) -> None:
        self._native.draw_indexed(index_count, instances)
        self._frame.calls += 1
        self._frame.draws += 1
        self._frame.instances += instances

    def end(self) -> None:
        self._native.end()
        self._frame.calls += 1


class WgpuFrame(Frame):
    __slots__ = (
        "_acquire_wait",
        "_ctx",
        "_encoder",
        "_labels",
        "_surface_view",
        "_t0",
        "_ts_labels",
        "bytes_written",
        "calls",
        "creations",
        "draws",
        "instances",
        "passes",
        "timestamp_overflow",
        "writes",
    )

    def __init__(self, ctx: WgpuGraphicsContext) -> None:
        self._ctx = ctx
        self._encoder = ctx._device.create_command_encoder()
        self._surface_view = None
        self._acquire_wait = 0.0
        self._labels: set[str] = set()
        self._ts_labels: list[str] = []
        self._t0 = time.perf_counter()
        self.calls = 1  # el create_command_encoder de arriba
        self.draws = 0
        self.instances = 0
        self.passes = 0
        self.writes = 0
        self.bytes_written = 0
        self.creations = 0
        self.timestamp_overflow = 0

    @property
    def backbuffer(self) -> BackbufferTarget:
        # Adquisición perezosa: un frame offscreen no toca el swapchain.
        if self._surface_view is None:
            t0 = time.perf_counter()
            texture = self._ctx._canvas.get_current_texture()
            self._surface_view = texture.create_view()
            self._acquire_wait += time.perf_counter() - t0
            self.calls += 2
        return _BACKBUFFER

    def render_pass(
        self,
        *,
        colors: tuple[ColorAttachment, ...] = (),
        depth: DepthAttachment | None = None,
        label: str = "",
    ) -> WgpuRenderPass:
        if not colors and depth is None:
            raise RhiValidationError("render_pass sin attachments")
        if label:
            if label in self._labels:
                raise RhiValidationError(f"label de pass duplicado en el frame: {label!r}")
            self._labels.add(label)

        color_attachments = []
        for att in colors:
            if isinstance(att.target, BackbufferTarget):
                self.backbuffer  # noqa: B018 — fuerza la adquisición perezosa
                view = self._surface_view
            else:
                if att.target.format.is_depth:
                    raise RhiValidationError(
                        f"ColorAttachment con textura de profundidad ({att.target.format.name})"
                    )
                view = att.target.view
            color_attachments.append(
                {
                    "view": view,
                    "load_op": att.load.value,
                    "store_op": att.store.value,
                    "clear_value": att.clear_value,
                }
            )

        depth_attachment = None
        if depth is not None:
            if not depth.texture.format.is_depth:
                raise RhiValidationError(
                    f"DepthAttachment con textura de color ({depth.texture.format.name})"
                )
            depth_attachment = {
                "view": depth.texture.view,
                "depth_load_op": depth.load.value,
                "depth_store_op": depth.store.value,
                "depth_clear_value": depth.clear_value,
            }

        timestamp_writes = None
        ctx = self._ctx
        if ctx._ts_query_set is not None and label:
            slot = len(self._ts_labels)
            if slot < MAX_TIMESTAMP_PASSES:
                self._ts_labels.append(label)
                timestamp_writes = {
                    "query_set": ctx._ts_query_set,
                    "beginning_of_pass_write_index": slot * 2,
                    "end_of_pass_write_index": slot * 2 + 1,
                }
            else:
                self.timestamp_overflow += 1

        native = self._encoder.begin_render_pass(
            label=label,
            color_attachments=color_attachments,
            depth_stencil_attachment=depth_attachment,
            timestamp_writes=timestamp_writes,
        )
        self.calls += 1
        self.passes += 1
        return WgpuRenderPass(native, self)

    def finish(self) -> RhiFrameStats:
        # Un fallo aquí NO puede envenenar el contexto: pase lo que pase, el
        # frame deja de estar abierto (hallazgo alto de la revisión de fase).
        try:
            return self._finish()
        except BaseException:
            self._ctx._abandon_frame()
            raise

    def _finish(self) -> RhiFrameStats:
        ctx = self._ctx
        staging = None
        if self._ts_labels:
            staging = ctx._take_free_staging()
            if staging is not None:
                n_bytes = len(self._ts_labels) * 16
                self._encoder.resolve_query_set(
                    ctx._ts_query_set, 0, len(self._ts_labels) * 2, ctx._ts_resolve_buffer, 0
                )
                self._encoder.copy_buffer_to_buffer(
                    ctx._ts_resolve_buffer, 0, staging["buffer"], 0, n_bytes
                )
                self.calls += 2

        # El submit se mide aparte: además del coste CPU real de envío, el
        # backpressure del swapchain (FIFO/vsync) aterriza aquí cuando la GPU
        # va por detrás — es espera de driver, no CPU Python del motor.
        t0 = time.perf_counter()
        ctx._queue.submit([self._encoder.finish()])
        submit_wait = time.perf_counter() - t0
        self.calls += 2

        present_wait = 0.0
        if self._surface_view is not None:
            t0 = time.perf_counter()
            ctx._canvas.present()
            present_wait = time.perf_counter() - t0
            self.calls += 1

        if staging is not None:
            staging["promise"] = staging["buffer"].map_async(wgpu.MapMode.READ)
            staging["labels"] = tuple(self._ts_labels)
            staging["frame"] = ctx._frame_index
            staging["state"] = "inflight"
            self.calls += 1

        total = time.perf_counter() - self._t0
        stats = RhiFrameStats(
            frame_index=ctx._frame_index,
            calls=self.calls,
            draws=self.draws,
            instances=self.instances,
            passes=self.passes,
            buffer_writes=self.writes,
            bytes_written=self.bytes_written,
            creations_in_frame=self.creations,
            encode_ms=max(0.0, (total - self._acquire_wait - submit_wait - present_wait)) * 1e3,
            acquire_wait_ms=self._acquire_wait * 1e3,
            submit_wait_ms=submit_wait * 1e3,
            present_wait_ms=present_wait * 1e3,
            timestamp_overflow=self.timestamp_overflow,
        )
        ctx._end_frame(stats)
        return stats


_BACKBUFFER = BackbufferTarget()


class WgpuGraphicsContext(GraphicsContext):
    """Device wgpu + superficie de ventana + fábrica de recursos."""

    __slots__ = (
        "_adapter_desc",
        "_bgl_cache",
        "_canvas",
        "_closed",
        "_device",
        "_format",
        "_frame",
        "_frame_index",
        "_last_stats",
        "_queue",
        "_size",
        "_surface_format",
        "_timings",
        "_ts_period",
        "_ts_query_set",
        "_ts_resolve_buffer",
        "_ts_staging",
    )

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
        preferred = self._canvas.get_preferred_format(adapter)
        try:
            self._surface_format = TextureFormat(preferred)
        except ValueError:
            # Drivers de otras plataformas pueden preferir formatos que el
            # motor no modela; bgra8unorm está en las capacidades mínimas
            # garantizadas de toda superficie wgpu.
            _log.warning("formato de superficie %r no modelado; usando bgra8unorm", preferred)
            self._surface_format = TextureFormat.BGRA8_UNORM
        self._format = self._surface_format.value
        self._canvas.configure(device=self._device, format=self._format)

        self._bgl_cache: dict[BindGroupLayoutDesc, object] = {}
        self._frame: WgpuFrame | None = None
        self._frame_index = 0
        self._last_stats = RhiFrameStats()
        self._timings = GpuTimings()

        if FeatureBit.TIMESTAMP_QUERY in self._adapter_desc.features:
            self._ts_query_set = self._device.create_query_set(type="timestamp", count=_TS_QUERIES)
            self._ts_resolve_buffer = self._device.create_buffer(
                size=_TS_BUFFER_SIZE,
                usage=wgpu.BufferUsage.QUERY_RESOLVE | wgpu.BufferUsage.COPY_SRC,
            )
            self._ts_staging = [
                {
                    "buffer": self._device.create_buffer(
                        size=_TS_BUFFER_SIZE,
                        usage=wgpu.BufferUsage.COPY_DST | wgpu.BufferUsage.MAP_READ,
                    ),
                    "state": "free",
                    "promise": None,
                    "labels": (),
                    "frame": -1,
                }
                for _ in range(_TS_STAGING_RING)
            ]
            self._ts_period = _timestamp_period(self._queue)
        else:
            self._ts_query_set = None
            self._ts_resolve_buffer = None
            self._ts_staging = []
            self._ts_period = 1.0

        self._closed = False
        _log.info(
            "contexto gráfico: %s (%s, %s) · formato %s · features %s",
            self._adapter_desc.name,
            self._adapter_desc.backend,
            self._adapter_desc.adapter_type,
            self._format,
            self._adapter_desc.features,
        )

    # -- propiedades -------------------------------------------------------

    @property
    def adapter(self) -> AdapterDescription:
        return self._adapter_desc

    @property
    def surface_format(self) -> TextureFormat:
        return self._surface_format

    @property
    def last_frame_stats(self) -> RhiFrameStats:
        return self._last_stats

    @property
    def gpu_timings(self) -> GpuTimings:
        return self._timings

    # -- recursos ----------------------------------------------------------

    def _check_open(self) -> None:
        if self._closed:
            raise RuntimeError("operación sobre un GraphicsContext cerrado")

    def _count_creation(self) -> None:
        if self._frame is not None:
            self._frame.creations += 1

    def create_buffer(
        self, *, size: int = 0, data: object = None, usage: BufferUsage, label: str = ""
    ) -> WgpuBuffer:
        self._check_open()
        native_usage = _map_flags(usage, _BUFFER_USAGE_MAP)
        if data is not None:
            data = memoryview(data)
            size = data.nbytes
        if size <= 0:
            raise RhiValidationError(f"buffer {label!r}: tamaño inválido {size}")
        if size % 4:
            raise RhiValidationError(f"buffer {label!r}: el tamaño ({size}) debe ser múltiplo de 4")
        if data is not None:
            native = self._device.create_buffer_with_data(
                label=label, data=data, usage=native_usage
            )
        else:
            native = self._device.create_buffer(label=label, size=size, usage=native_usage)
        self._count_creation()
        return WgpuBuffer(native, size, usage)

    def create_texture(
        self,
        *,
        width: int,
        height: int,
        format: TextureFormat,
        usage: TextureUsage = TextureUsage.SAMPLED | TextureUsage.COPY_DST,
        label: str = "",
    ) -> WgpuTexture:
        self._check_open()
        if width <= 0 or height <= 0:
            raise RhiValidationError(f"textura {label!r}: dimensiones inválidas {width}x{height}")
        native = self._device.create_texture(
            label=label,
            size=(width, height, 1),
            format=format.value,
            usage=_map_flags(usage, _TEXTURE_USAGE_MAP),
        )
        self._count_creation()
        return WgpuTexture(native, width, height, format)

    def create_sampler(self, desc: SamplerDesc | None = None) -> WgpuSampler:
        self._check_open()
        desc = desc if desc is not None else SamplerDesc()
        native = self._device.create_sampler(
            mag_filter=desc.filter.value, min_filter=desc.filter.value
        )
        self._count_creation()
        return WgpuSampler(native)

    def _intern_bgl(self, desc: BindGroupLayoutDesc):
        """Mismo desc (por valor) ⇒ mismo BindGroupLayout nativo: la
        compatibilidad pipeline↔bind group queda garantizada por identidad."""
        native = self._bgl_cache.get(desc)
        if native is None:
            entries = []
            for b in desc.bindings:
                entry: dict[str, object] = {
                    "binding": b.slot,
                    "visibility": _map_flags(b.visibility, _STAGE_MAP),
                }
                match b.type:
                    case BindingType.UNIFORM_BUFFER:
                        entry["buffer"] = {"type": wgpu.BufferBindingType.uniform}
                    case BindingType.STORAGE_BUFFER_RO:
                        entry["buffer"] = {"type": wgpu.BufferBindingType.read_only_storage}
                    case BindingType.TEXTURE_2D:
                        entry["texture"] = {}
                    case BindingType.SAMPLER:
                        entry["sampler"] = {}
                entries.append(entry)
            native = self._device.create_bind_group_layout(entries=entries)
            self._bgl_cache[desc] = native
        return native

    def create_pipeline(self, desc: PipelineDesc) -> WgpuPipeline:
        self._check_open()
        shader = self._device.create_shader_module(label=desc.label, code=desc.shader_wgsl)
        layout = self._device.create_pipeline_layout(
            bind_group_layouts=[self._intern_bgl(d) for d in desc.bind_layouts]
        )
        vertex_buffers = [
            {
                "array_stride": vl.stride,
                "step_mode": "instance" if vl.per_instance else "vertex",
                "attributes": [
                    {
                        "format": a.format.value,
                        "offset": a.offset,
                        "shader_location": a.location,
                    }
                    for a in vl.attributes
                ],
            }
            for vl in desc.vertex_layouts
        ]
        fragment = None
        if desc.color_formats:
            fragment = {
                "module": shader,
                "entry_point": desc.fs_entry,
                "targets": [{"format": f.value} for f in desc.color_formats],
            }
        depth_stencil = None
        if desc.depth is not None:
            depth_stencil = {
                "format": desc.depth.format.value,
                "depth_write_enabled": desc.depth.write,
                "depth_compare": desc.depth.compare.value,
            }
        native = self._device.create_render_pipeline(
            label=desc.label,
            layout=layout,
            vertex={
                "module": shader,
                "entry_point": desc.vs_entry,
                "buffers": vertex_buffers,
            },
            fragment=fragment,
            primitive={"topology": desc.topology.value, "cull_mode": desc.cull.value},
            depth_stencil=depth_stencil,
        )
        self._count_creation()
        return WgpuPipeline(native, desc.bind_layouts)

    def create_bind_group(
        self,
        layout: BindGroupLayoutDesc,
        entries: tuple[Buffer | Texture | Sampler, ...],
        *,
        label: str = "",
    ) -> WgpuBindGroup:
        self._check_open()
        if len(entries) != len(layout.bindings):
            raise RhiValidationError(
                f"bind group {label!r}: {len(entries)} entries para "
                f"{len(layout.bindings)} bindings del layout"
            )
        native_entries = []
        for binding, entry in zip(layout.bindings, entries, strict=True):
            match binding.type, entry:
                case (BindingType.UNIFORM_BUFFER | BindingType.STORAGE_BUFFER_RO, WgpuBuffer()):
                    resource: object = {
                        "buffer": entry.native,
                        "offset": 0,
                        "size": entry.size,
                    }
                case (BindingType.TEXTURE_2D, WgpuTexture()):
                    resource = entry.view
                case (BindingType.SAMPLER, WgpuSampler()):
                    resource = entry.native
                case _:
                    raise RhiValidationError(
                        f"bind group {label!r}: el slot {binding.slot} espera "
                        f"{binding.type.name}, recibió {type(entry).__name__}"
                    )
            native_entries.append({"binding": binding.slot, "resource": resource})
        native = self._device.create_bind_group(
            label=label, layout=self._intern_bgl(layout), entries=native_entries
        )
        self._count_creation()
        return WgpuBindGroup(native)

    # -- escritura ---------------------------------------------------------

    def write_buffer(self, buffer: WgpuBuffer, data: object, *, offset: int = 0) -> None:
        self._check_open()
        view = memoryview(data)
        if offset % 4 or view.nbytes % 4:
            raise RhiValidationError(
                f"write_buffer: offset ({offset}) y tamaño ({view.nbytes}) deben ser múltiplos de 4"
            )
        self._queue.write_buffer(buffer.native, offset, view)
        frame = self._frame
        if frame is not None:
            frame.calls += 1
            frame.writes += 1
            frame.bytes_written += view.nbytes

    def write_texture(self, texture: WgpuTexture, data: object, *, bytes_per_row: int) -> None:
        self._check_open()
        view = memoryview(data)
        self._queue.write_texture(
            {"texture": texture.native},
            view,
            {"offset": 0, "bytes_per_row": bytes_per_row},
            (texture.width, texture.height, 1),
        )
        frame = self._frame
        if frame is not None:
            frame.calls += 1
            frame.writes += 1
            frame.bytes_written += view.nbytes

    # -- frame -------------------------------------------------------------

    def begin_frame(self) -> WgpuFrame | None:
        self._check_open()
        if self._frame is not None:
            # Frame huérfano (excepción del usuario a mitad de grabación que
            # nunca llegó a finish()): se descarta con aviso en vez de
            # envenenar el contexto para siempre.
            _log.warning("frame anterior abandonado sin finish(); descartado")
            self._abandon_frame()
        self._collect_timings()
        if 0 in self._size:
            return None
        self._frame = WgpuFrame(self)
        return self._frame

    def _end_frame(self, stats: RhiFrameStats) -> None:
        self._last_stats = stats
        self._frame = None
        self._frame_index += 1

    def _abandon_frame(self) -> None:
        """Descarta el frame en curso sin submit, liberando el backbuffer si
        estaba adquirido (dejarlo adquirido rompería el swapchain)."""
        frame = self._frame
        self._frame = None
        if frame is None:
            return
        self._frame_index += 1
        if frame._surface_view is not None and self._canvas is not None:
            try:
                self._canvas.present()
            except Exception:
                _log.exception("fallo presentando el backbuffer de un frame abandonado")

    def _take_free_staging(self) -> dict | None:
        for entry in self._ts_staging:
            if entry["state"] == "free":
                return entry
        return None

    def _collect_timings(self) -> None:
        """Recoge timestamps ya disponibles, sin bloquear jamás.

        El PollThread de wgpu-py dispara el callback C en segundo plano, lo
        que saca al promise del estado ``pending``; el handler que materializa
        el mapeo solo corre al resolver. Por eso el sondeo correcto es sobre
        el estado del promise (poke privado asumido por L0): si ya no está
        ``pending``, ``sync_wait()`` resuelve instantáneamente sin esperar.
        """
        for entry in self._ts_staging:
            if entry["state"] != "inflight":
                continue
            promise = entry["promise"]
            if promise._state == "pending":  # aún en vuelo: no tocar
                continue
            buf = entry["buffer"]
            labels = entry["labels"]
            try:
                promise.sync_wait()  # instantáneo: el callback ya disparó
                raw = buf.read_mapped(0, len(labels) * 16)
                ticks = memoryview(raw).cast("Q")
                ms = {
                    labels[i]: (ticks[i * 2 + 1] - ticks[i * 2]) * self._ts_period / 1e6
                    for i in range(len(labels))
                }
                buf.unmap()
            except Exception:
                _log.exception("fallo resolviendo timestamps de GPU; se descarta la muestra")
            else:
                if entry["frame"] > self._timings.frame_index:
                    self._timings = GpuTimings(frame_index=entry["frame"], ms=ms)
            entry["state"] = "free"
            entry["promise"] = None
            entry["labels"] = ()
            entry["frame"] = -1

    # -- utilidades --------------------------------------------------------

    def read_texture(self, texture: WgpuTexture) -> memoryview:
        """Readback bloqueante. SOLO tests/debug (Constitución §5)."""
        self._check_open()
        if texture.format.is_depth:
            raise RhiValidationError(
                "read_texture no soporta formatos de profundidad en v1 "
                "(wgpu-py 0.31 no expone el aspecto depth-only)"
            )
        data = self._queue.read_texture(
            {"texture": texture.native},
            {"offset": 0, "bytes_per_row": texture.width * texture.format.bytes_per_pixel},
            (texture.width, texture.height, 1),
        )
        return memoryview(data)

    def resize(self, width: int, height: int) -> None:
        self._check_open()
        # Se registra siempre (incluida la minimización a 0x0, que suspende
        # el render); la superficie solo se reconfigura con tamaño válido.
        self._size = (width, height)
        if width > 0 and height > 0:
            self._canvas.set_physical_size(width, height)

    def render_clear(self, color: ClearColor) -> None:
        """Frame mínimo (v0): azúcar sobre begin_frame/finish."""
        frame = self.begin_frame()
        if frame is None:
            return
        rp = frame.render_pass(
            colors=(ColorAttachment(target=frame.backbuffer, clear_value=color),),
        )
        rp.end()
        frame.finish()

    def close(self) -> None:
        if self._closed:
            return
        if self._frame is not None:
            _log.warning("close() con un frame abierto; el frame se descarta")
            self._abandon_frame()
        self._closed = True
        self._canvas.unconfigure()
        # Suelta la superficie wgpu de forma determinista AHORA (vía
        # refcount), no en un __del__ tardío que podría ejecutarse después de
        # glfw.destroy_window()/terminate() con la ventana ya muerta.
        self._canvas = None
        self._device.destroy()
