"""Descriptores declarativos de la RHI (L0) — sin dependencia de wgpu.

Principio del diseño (docs/design/rhi-v1.md): descriptores inmutables que se
construyen y validan UNA vez fuera del frame; el hot path jamás valida.
Todos son ``frozen`` (hashables → el backend puede internarlos) y
``kw_only`` (añadir campos nunca rompe call sites).

Los valores de los enums coinciden con los strings de WebGPU: el backend
traduce con ``.value``, sin tablas de mapeo que mantener.
"""

import enum
from dataclasses import dataclass, field


class RhiValidationError(ValueError):
    """Descriptor o uso inválido, detectado por el motor antes de tocar wgpu."""


class TextureFormat(enum.Enum):
    BGRA8_UNORM = "bgra8unorm"
    BGRA8_UNORM_SRGB = "bgra8unorm-srgb"
    RGBA8_UNORM = "rgba8unorm"
    RGBA16_FLOAT = "rgba16float"
    R32_UINT = "r32uint"
    DEPTH32_FLOAT = "depth32float"

    @property
    def bytes_per_pixel(self) -> int:
        return _FORMAT_SIZES[self]

    @property
    def is_depth(self) -> bool:
        return self is TextureFormat.DEPTH32_FLOAT


_FORMAT_SIZES = {
    TextureFormat.BGRA8_UNORM: 4,
    TextureFormat.BGRA8_UNORM_SRGB: 4,
    TextureFormat.RGBA8_UNORM: 4,
    TextureFormat.RGBA16_FLOAT: 8,
    TextureFormat.R32_UINT: 4,
    TextureFormat.DEPTH32_FLOAT: 4,
}


class BufferUsage(enum.Flag):
    VERTEX = enum.auto()
    INDEX = enum.auto()
    UNIFORM = enum.auto()
    STORAGE = enum.auto()
    INDIRECT = enum.auto()
    COPY_SRC = enum.auto()
    COPY_DST = enum.auto()


class TextureUsage(enum.Flag):
    """Usage de texturas del dominio del motor (juez de evolución: un bool
    ``render_target`` cerraba compute/copy; los flags son aditivos)."""

    SAMPLED = enum.auto()
    RENDER_TARGET = enum.auto()
    STORAGE = enum.auto()
    COPY_SRC = enum.auto()
    COPY_DST = enum.auto()


class VertexFormat(enum.Enum):
    FLOAT32 = "float32"
    FLOAT32X2 = "float32x2"
    FLOAT32X3 = "float32x3"
    FLOAT32X4 = "float32x4"
    UINT32 = "uint32"
    UNORM8X4 = "unorm8x4"

    @property
    def byte_size(self) -> int:
        return _VERTEX_SIZES[self]


_VERTEX_SIZES = {
    VertexFormat.FLOAT32: 4,
    VertexFormat.FLOAT32X2: 8,
    VertexFormat.FLOAT32X3: 12,
    VertexFormat.FLOAT32X4: 16,
    VertexFormat.UINT32: 4,
    VertexFormat.UNORM8X4: 4,
}


class IndexFormat(enum.Enum):
    UINT16 = "uint16"
    UINT32 = "uint32"


class PrimitiveTopology(enum.Enum):
    TRIANGLE_LIST = "triangle-list"
    TRIANGLE_STRIP = "triangle-strip"
    LINE_LIST = "line-list"
    POINT_LIST = "point-list"


class CullMode(enum.Enum):
    NONE = "none"
    FRONT = "front"
    BACK = "back"


class CompareFunction(enum.Enum):
    LESS = "less"
    LESS_EQUAL = "less-equal"
    GREATER = "greater"
    ALWAYS = "always"


class FilterMode(enum.Enum):
    NEAREST = "nearest"
    LINEAR = "linear"


class LoadOp(enum.Enum):
    CLEAR = "clear"
    LOAD = "load"


class StoreOp(enum.Enum):
    STORE = "store"
    DISCARD = "discard"


class ShaderStage(enum.Flag):
    VERTEX = enum.auto()
    FRAGMENT = enum.auto()


class BindingType(enum.Enum):
    UNIFORM_BUFFER = enum.auto()
    STORAGE_BUFFER_RO = enum.auto()
    TEXTURE_2D = enum.auto()
    SAMPLER = enum.auto()


@dataclass(slots=True, frozen=True, kw_only=True)
class VertexAttribute:
    location: int
    format: VertexFormat
    offset: int

    def __post_init__(self) -> None:
        if self.location < 0 or self.offset < 0:
            raise RhiValidationError("location y offset deben ser no negativos")


@dataclass(slots=True, frozen=True, kw_only=True)
class VertexBufferLayout:
    stride: int
    attributes: tuple[VertexAttribute, ...]
    per_instance: bool = False

    def __post_init__(self) -> None:
        if not self.attributes:
            raise RhiValidationError("VertexBufferLayout sin atributos")
        locations = [a.location for a in self.attributes]
        if len(set(locations)) != len(locations):
            raise RhiValidationError(f"locations duplicadas en el layout: {sorted(locations)}")
        for a in self.attributes:
            if a.offset + a.format.byte_size > self.stride:
                raise RhiValidationError(
                    f"atributo en location {a.location} ({a.format.name}, offset {a.offset}) "
                    f"no cabe en el stride {self.stride}"
                )


@dataclass(slots=True, frozen=True, kw_only=True)
class Binding:
    slot: int
    type: BindingType
    visibility: ShaderStage = ShaderStage.VERTEX | ShaderStage.FRAGMENT


@dataclass(slots=True, frozen=True, kw_only=True)
class BindGroupLayoutDesc:
    bindings: tuple[Binding, ...]

    def __post_init__(self) -> None:
        slots = [b.slot for b in self.bindings]
        if len(set(slots)) != len(slots):
            raise RhiValidationError(f"slots de binding duplicados: {sorted(slots)}")


@dataclass(slots=True, frozen=True, kw_only=True)
class DepthState:
    format: TextureFormat = TextureFormat.DEPTH32_FLOAT
    compare: CompareFunction = CompareFunction.LESS
    write: bool = True

    def __post_init__(self) -> None:
        if not self.format.is_depth:
            raise RhiValidationError(f"{self.format.name} no es un formato de profundidad")


@dataclass(slots=True, frozen=True, kw_only=True)
class PipelineDesc:
    shader_wgsl: str
    vs_entry: str = "vs"
    fs_entry: str = "fs"
    vertex_layouts: tuple[VertexBufferLayout, ...] = ()
    bind_layouts: tuple[BindGroupLayoutDesc, ...] = ()
    color_formats: tuple[TextureFormat, ...] = ()
    depth: DepthState | None = None
    topology: PrimitiveTopology = PrimitiveTopology.TRIANGLE_LIST
    cull: CullMode = CullMode.BACK
    label: str = ""

    def __post_init__(self) -> None:
        if not self.shader_wgsl.strip():
            raise RhiValidationError("PipelineDesc sin código WGSL")
        if not self.color_formats and self.depth is None:
            raise RhiValidationError("pipeline sin targets: ni color_formats ni depth")
        for fmt in self.color_formats:
            if fmt.is_depth:
                raise RhiValidationError(f"{fmt.name} es de profundidad, no válido como color")


@dataclass(slots=True, frozen=True, kw_only=True)
class SamplerDesc:
    filter: FilterMode = FilterMode.LINEAR


@dataclass(slots=True, frozen=True, kw_only=True)
class RhiFrameStats:
    """Instrumentación de un frame, congelada en ``finish()``.

    ``calls`` cuenta las llamadas **nativas emitidas por la RHI** durante el
    frame — incluidas las de su propia instrumentación (timestamps), por lo
    que puede variar ±4 según el estado del ring de profiling. Es el detector
    de patrones por-objeto, no un contador exacto de la API del usuario.

    ``acquire_wait_ms``/``present_wait_ms`` son esperas de driver/vsync puras.
    ``submit_wait_ms`` mezcla el coste CPU real del submit con el backpressure
    del swapchain (en esta plataforma la espera de vsync aterriza ahí): su p50
    aproxima el coste CPU, su p99 es backpressure. El presupuesto normativo
    (encode+submit CPU) se evalúa como ``encode_ms`` p99 + ``submit_wait_ms``
    p50 — la descomposición exacta exige medir sin vsync.
    """

    frame_index: int = 0
    calls: int = 0
    draws: int = 0
    instances: int = 0
    passes: int = 0
    buffer_writes: int = 0
    bytes_written: int = 0
    creations_in_frame: int = 0
    encode_ms: float = 0.0
    acquire_wait_ms: float = 0.0
    submit_wait_ms: float = 0.0
    present_wait_ms: float = 0.0
    timestamp_overflow: int = 0


@dataclass(slots=True, frozen=True, kw_only=True)
class GpuTimings:
    """Tiempos de GPU por label de pass del último frame RESUELTO.

    Latencia de 1–3 frames respecto al frame en curso (``frame_index`` dice
    cuál): es un profiler, no un contador en tiempo real.
    """

    frame_index: int = -1
    ms: dict[str, float] = field(default_factory=dict)
