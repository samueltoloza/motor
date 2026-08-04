"""API pública de la RHI (L0) — sin dependencia de wgpu.

v1: recursos, pipelines, frames con passes, timestamps y stats
(docs/design/rhi-v1.md). El backend concreto implementa estas clases; el
resto del motor solo ve estos tipos. Contrato del hot path: los métodos de
``RenderPass`` son una única capa Python sobre el nativo + contador.
"""

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass

from engine.rhi.descriptors import (
    BindGroupLayoutDesc,
    BufferUsage,
    GpuTimings,
    IndexFormat,
    LoadOp,
    PipelineDesc,
    RhiFrameStats,
    SamplerDesc,
    StoreOp,
    TextureFormat,
    TextureUsage,
    TextureViewDesc,
)

type ClearColor = tuple[float, float, float, float]


class FeatureBit(enum.Flag):
    """Capacidades opcionales relevantes para el renderer GPU-driven.

    Los nombres son del dominio del motor, no de wgpu: el mapeo desde el
    backend es responsabilidad exclusiva de este (``_wgpu.map_features``).
    Medido en Fase 1 (spike S2): la máquina de desarrollo expone TIMESTAMP_QUERY,
    PUSH_CONSTANTS, INDIRECT_FIRST_INSTANCE, MULTI_DRAW_INDIRECT_COUNT y
    BINDING_ARRAY_PARTIAL; mesh shading y binding arrays completos, no.
    """

    NONE = 0
    TEXTURE_COMPRESSION_BC = enum.auto()
    TIMESTAMP_QUERY = enum.auto()
    PUSH_CONSTANTS = enum.auto()
    MULTI_DRAW_INDIRECT = enum.auto()
    MULTI_DRAW_INDIRECT_COUNT = enum.auto()
    INDIRECT_FIRST_INSTANCE = enum.auto()
    TEXTURE_BINDING_ARRAY = enum.auto()
    BUFFER_BINDING_ARRAY = enum.auto()
    BINDING_ARRAY_PARTIAL = enum.auto()
    MESH_SHADER = enum.auto()


@dataclass(slots=True, frozen=True)
class AdapterDescription:
    """Identidad y capacidades del adaptador gráfico activo."""

    name: str
    backend: str
    adapter_type: str
    features: FeatureBit

    def supports(self, required: FeatureBit) -> bool:
        return (self.features & required) == required


# --- Recursos opacos ------------------------------------------------------
# Marcadores de tipo: el backend define las clases concretas. El código de
# usuario jamás construye estos objetos directamente.


class Buffer(ABC):
    __slots__ = ()

    @property
    @abstractmethod
    def size(self) -> int: ...

    @property
    @abstractmethod
    def usage(self) -> BufferUsage: ...


class Texture(ABC):
    __slots__ = ()

    @property
    @abstractmethod
    def width(self) -> int: ...

    @property
    @abstractmethod
    def height(self) -> int: ...

    @property
    @abstractmethod
    def format(self) -> TextureFormat: ...

    @property
    @abstractmethod
    def mip_levels(self) -> int: ...

    @property
    @abstractmethod
    def array_layers(self) -> int: ...

    @abstractmethod
    def view_of(self, desc: TextureViewDesc | None = None) -> object:
        """Vista cacheada de una parte de la textura.

        Existe en el ABC porque el consumidor la necesita: una vista de **todos**
        los mips no es renderizable y una vista ``2d`` no sirve para muestrear un
        array, así que «la vista de la textura» no es una noción que se pueda
        dejar implícita. **Crear fuera del frame**: 25,7 µs cada una.
        """

    @abstractmethod
    def destroy(self) -> None:
        """Libera la memoria de GPU sin esperar al recolector. Idempotente.

        El refcount no basta: medido en 5b, sin ``destroy`` cada recarga dejaba
        un residuo monótono de 1,18 MiB; con él, 0,00 sobre 30 recargas.
        """


class Sampler:
    """Marcador opaco: solo el backend construye samplers."""

    __slots__ = ()


class Pipeline(ABC):
    __slots__ = ()

    @property
    @abstractmethod
    def bind_layouts(self) -> tuple[BindGroupLayoutDesc, ...]:
        """Layouts canónicos del pipeline (para validar bind groups)."""


class BindGroup:
    """Marcador opaco: solo el backend construye bind groups."""

    __slots__ = ()


class BackbufferTarget:
    """Sentinela tipado del backbuffer del frame en curso.

    Solo es válido como ``target`` de un ``ColorAttachment`` dentro del frame
    que lo entregó (``frame.backbuffer``).
    """

    __slots__ = ()


# --- Attachments (descriptores con referencias a recursos) ----------------


@dataclass(slots=True, frozen=True, kw_only=True)
class ColorAttachment:
    """Un destino de color. El par ``(textura, vista)`` elige nivel y capa.

    Sin vista, se dibuja sobre **un solo nivel y una sola capa**: una vista de
    todos los mips no es renderizable, así que «la textura entera» no es un
    destino expresable. El par es lo que hace posibles la generación de mipmaps
    en GPU, los shadow maps por capa y el post-proceso por nivel.
    """

    target: Texture | BackbufferTarget | tuple[Texture, TextureViewDesc]
    load: LoadOp = LoadOp.CLEAR
    clear_value: ClearColor = (0.0, 0.0, 0.0, 1.0)
    store: StoreOp = StoreOp.STORE


@dataclass(slots=True, frozen=True, kw_only=True)
class DepthAttachment:
    texture: Texture | tuple[Texture, TextureViewDesc]
    load: LoadOp = LoadOp.CLEAR
    clear_value: float = 1.0
    store: StoreOp = StoreOp.STORE


# --- Frame y passes -------------------------------------------------------


class RenderPass(ABC):
    """Encoder de un render pass. Métodos = hot path: una capa + contador."""

    __slots__ = ()

    @abstractmethod
    def set_pipeline(self, pipeline: Pipeline) -> None: ...

    @abstractmethod
    def set_bind_group(self, index: int, group: BindGroup) -> None: ...

    @abstractmethod
    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None: ...

    @abstractmethod
    def set_index_buffer(self, buffer: Buffer, format: IndexFormat) -> None: ...

    @abstractmethod
    def draw(self, vertex_count: int, *, instances: int = 1) -> None: ...

    @abstractmethod
    def draw_indexed(self, index_count: int, *, instances: int = 1) -> None: ...

    @abstractmethod
    def end(self) -> None: ...


class Frame(ABC):
    """Un frame en grabación: passes → ``finish()`` (submit + present).

    ``backbuffer`` se adquiere perezosamente: un frame 100 % offscreen no
    toca el swapchain y ``finish()`` no presenta.
    """

    __slots__ = ()

    @property
    @abstractmethod
    def backbuffer(self) -> BackbufferTarget: ...

    @abstractmethod
    def render_pass(
        self,
        *,
        colors: tuple[ColorAttachment, ...] = (),
        depth: DepthAttachment | None = None,
        label: str = "",
    ) -> RenderPass: ...

    @abstractmethod
    def finish(self) -> RhiFrameStats: ...


class GraphicsContext(ABC):
    """Contexto gráfico ligado a una ventana: device + superficie + recursos.

    Contratos de vida:
    - ``close()`` debe llamarse **antes** de destruir la ventana asociada
      (los ``with`` anidados ventana→contexto lo garantizan solos).
    - Tras ``close()``, todas las operaciones lanzan ``RuntimeError``.
    - ``begin_frame()`` devuelve ``None`` con la ventana minimizada.
    - ``read_texture`` es BLOQUEANTE: herramienta de tests/debug, prohibida
      en el frame loop (Constitución §5).
    """

    @property
    @abstractmethod
    def adapter(self) -> AdapterDescription: ...

    @property
    @abstractmethod
    def surface_format(self) -> TextureFormat: ...

    @property
    @abstractmethod
    def last_frame_stats(self) -> RhiFrameStats: ...

    @property
    @abstractmethod
    def gpu_timings(self) -> GpuTimings: ...

    @abstractmethod
    def drain_gpu_timings(self) -> tuple[GpuTimings, ...]:
        """Todas las muestras de GPU resueltas desde la llamada anterior.

        ``gpu_timings`` es una foto —la muestra más reciente— y leerla una vez
        por frame **pierde muestras en silencio**: varias resuelven juntas y se
        sobrescriben entre sí. Quien mida usa esto.
        """

    @property
    @abstractmethod
    def gpu_timings_dropped(self) -> int:
        """Muestras resueltas que nadie llegó a ver. Se publica siempre."""

    @property
    @abstractmethod
    def gpu_timestamp_period_ns(self) -> float:
        """Nanosegundos por tick del reloj de GPU. Cota de cordura publicable."""

    # -- recursos --
    @abstractmethod
    def create_buffer(
        self,
        *,
        size: int = 0,
        data: object = None,
        usage: BufferUsage,
        label: str = "",
    ) -> Buffer: ...

    @abstractmethod
    def create_texture(
        self,
        *,
        width: int,
        height: int,
        format: TextureFormat,
        usage: TextureUsage = TextureUsage.SAMPLED | TextureUsage.COPY_DST,
        mip_levels: int = 1,
        array_layers: int = 1,
        label: str = "",
    ) -> Texture: ...

    @abstractmethod
    def create_sampler(self, desc: SamplerDesc | None = None) -> Sampler: ...

    @abstractmethod
    def create_pipeline(self, desc: PipelineDesc) -> Pipeline: ...

    @abstractmethod
    def create_bind_group(
        self,
        layout: BindGroupLayoutDesc,
        # Una entrada de textura puede ser la textura —y entonces la vista se
        # deriva de la dimensión del binding— o el par ``(textura, vista)`` para
        # acotar niveles o capas. Tener la dimensión en el binding y en la vista
        # a la vez sería tenerla en ninguno, así que se validan la una contra la
        # otra.
        entries: tuple[Buffer | Texture | Sampler | tuple[Texture, TextureViewDesc], ...],
        *,
        label: str = "",
    ) -> BindGroup: ...

    # -- escritura de datos --
    @abstractmethod
    def write_buffer(self, buffer: Buffer, data: object, *, offset: int = 0) -> None: ...

    @abstractmethod
    def write_texture(
        self,
        texture: Texture,
        data: object,
        *,
        bytes_per_row: int | None = None,
        mip_level: int = 0,
        origin: tuple[int, int, int] = (0, 0, 0),
        size: tuple[int, int, int] | None = None,
        rows_per_image: int | None = None,
    ) -> None:
        """Escribe una región de una textura.

        Contrato que el backend debe cumplir y que **no es opcional**:
        ``bytes_per_row=0`` y ``rows_per_image=0`` abortan el proceso con un
        panic no capturable desde Python (exit 127), así que se validan antes de
        tocar el nativo; y unos datos que no midan exactamente lo que la copia
        declara son un error, no un truncamiento silencioso. En formatos de
        bloque, las cuentas van **en bloques**.
        """

    # -- frame --
    @abstractmethod
    def begin_frame(self) -> Frame | None: ...

    # -- utilidades fuera del frame loop --
    @abstractmethod
    def read_texture(self, texture: Texture) -> memoryview: ...

    @abstractmethod
    def resize(self, width: int, height: int) -> None:
        """Notifica un cambio de tamaño del framebuffer."""

    @abstractmethod
    def render_clear(self, color: ClearColor) -> None:
        """Frame mínimo de un clear (v0; azúcar sobre begin_frame/finish)."""

    @abstractmethod
    def close(self) -> None:
        """Libera device y superficie. Idempotente."""

    def __enter__(self) -> GraphicsContext:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
