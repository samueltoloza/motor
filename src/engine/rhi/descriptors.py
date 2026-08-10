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
    RGBA8_UNORM_SRGB = "rgba8unorm-srgb"
    RGBA16_FLOAT = "rgba16float"
    #: 32 bits por canal. Existe por la **acumulación temporal**: promediar 256
    #: muestras de un disco con radiancia > 40 en F16 pierde los últimos bits en
    #: cada suma —el escalón relativo es ~10⁻³— justo en las zonas brillantes,
    #: que son las que la acumulación intenta limpiar.
    RGBA32_FLOAT = "rgba32float"
    R32_UINT = "r32uint"
    DEPTH32_FLOAT = "depth32float"
    # Comprimidos por bloques de 4×4. Verificados de extremo a extremo en este
    # adaptador por el panel de diseño: creados, escritos, leídos byte a byte
    # idénticos y renderizados. Exigen `texture-compression-bc` en el device.
    BC1_RGBA_UNORM = "bc1-rgba-unorm"
    BC1_RGBA_UNORM_SRGB = "bc1-rgba-unorm-srgb"
    BC5_RG_UNORM = "bc5-rg-unorm"  # normales: dos canales, sin pérdida de eje
    BC7_RGBA_UNORM = "bc7-rgba-unorm"
    BC7_RGBA_UNORM_SRGB = "bc7-rgba-unorm-srgb"

    @property
    def block_width(self) -> int:
        return _FORMAT_INFO[self][0]

    @property
    def block_height(self) -> int:
        return _FORMAT_INFO[self][1]

    @property
    def bytes_per_block(self) -> int:
        """Bytes de un bloque. En formatos no comprimidos, de un píxel."""
        return _FORMAT_INFO[self][2]

    @property
    def is_block_compressed(self) -> bool:
        return _FORMAT_INFO[self][0] > 1

    @property
    def is_depth(self) -> bool:
        return self is TextureFormat.DEPTH32_FLOAT

    def row_bytes(self, width: int) -> int:
        """Bytes de una fila de bloques para una anchura en píxeles.

        Es lo que hay que pasar como ``bytes_per_row``. Sustituye a la vieja
        ``bytes_per_pixel: int``, que no puede representar BC1 (0,5 B/píxel) y
        obligaba a que cada llamante recordase que en formatos de bloque la
        cuenta va **en bloques, no en píxeles** — la fuente clásica de fallo,
        y con un mensaje de wgpu que culpa al buffer de origen.
        """
        bw, _, bpb = _FORMAT_INFO[self]
        return ((width + bw - 1) // bw) * bpb


# formato → (ancho de bloque, alto de bloque, bytes por bloque)
_FORMAT_INFO: dict[TextureFormat, tuple[int, int, int]] = {
    TextureFormat.BGRA8_UNORM: (1, 1, 4),
    TextureFormat.BGRA8_UNORM_SRGB: (1, 1, 4),
    TextureFormat.RGBA8_UNORM: (1, 1, 4),
    TextureFormat.RGBA8_UNORM_SRGB: (1, 1, 4),
    TextureFormat.RGBA16_FLOAT: (1, 1, 8),
    TextureFormat.RGBA32_FLOAT: (1, 1, 16),
    TextureFormat.R32_UINT: (1, 1, 4),
    TextureFormat.DEPTH32_FLOAT: (1, 1, 4),
    TextureFormat.BC1_RGBA_UNORM: (4, 4, 8),
    TextureFormat.BC1_RGBA_UNORM_SRGB: (4, 4, 8),
    TextureFormat.BC5_RG_UNORM: (4, 4, 16),
    TextureFormat.BC7_RGBA_UNORM: (4, 4, 16),
    TextureFormat.BC7_RGBA_UNORM_SRGB: (4, 4, 16),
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


class BlendMode(enum.Enum):
    """Mezcla del fragmento con el destino. Tres modos, no una ecuación libre.

    La RHI no expone factores y operaciones sueltos a propósito: son seis
    parámetros cuyas combinaciones válidas son un puñado y cuyas combinaciones
    inválidas no lanzan —dibujan mal—. Nombrar los tres casos que el motor sabe
    usar es lo mismo que se hizo con `SamplerDesc` y con `DepthState`.

    - `OPAQUE`: sin mezcla. Es lo que el motor hacía antes de la Fase 11 y sigue
      siendo el valor por omisión, para que ningún pipeline existente cambie.
    - `ALPHA`: `src·a + dst·(1−a)`. **Depende del orden de dibujo**, así que
      exige geometría ordenada por profundidad.
    - `ADDITIVE`: `src + dst`. Conmutativa, y por eso es la que usan las
      partículas del subsistema 24, que no están ordenadas y no pueden estarlo
      sin pagar una ordenación en GPU por frame.
    """

    OPAQUE = "opaque"
    ALPHA = "alpha"
    ADDITIVE = "additive"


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
    #: Subsistema 1 de la Fase 10. Antes de existir, `_STAGE_MAP` tenía dos
    #: entradas y un `PipelineDesc` con `@compute` lanzaba «pipeline sin
    #: targets»: un pipeline de compute no se podía **ni describir**.
    COMPUTE = enum.auto()


class TextureSampleType(enum.Enum):
    """Cómo muestrea el shader la textura.

    Es un eje que WebGPU **hornea en el BindGroupLayout**, así que tiene que
    ser campo del descriptor: `R32_UINT` no se puede filtrar y con el valor
    por defecto fallaba ya hoy, desde la Fase 2.
    """

    FLOAT = "float"
    UNFILTERABLE_FLOAT = "unfilterable-float"
    UINT = "uint"
    SINT = "sint"
    DEPTH = "depth"


class ViewDimension(enum.Enum):
    """Cómo interpreta un consumidor las capas de una textura.

    `CUBE` y `CUBE_ARRAY` entran en la Fase 12 para el IBL y las sombras de
    punto. **Son un miembro de enum y nada más**, y eso está verificado: el
    panel comprobó que `Texture.view_of` ya pasa `dimension.value` tal cual a
    `create_view`, que el bind group ya deriva la vista del binding, y que
    wgpu-py 0.31.1 responde en toda la cadena — muestreo cara a cara exacto
    (`[0 1 2 3 4 5]` sobre las seis caras), mips, `cube-array`, y
    `texture_depth_cube` con `sampler_comparison`.

    Una textura de cubo es un `2d-array` de **exactamente 6 capas cuadradas**.
    Esa es toda la diferencia, y por eso `TextureViewDesc` la valida ahí.
    """

    D2 = "2d"
    D2_ARRAY = "2d-array"
    CUBE = "cube"
    CUBE_ARRAY = "cube-array"


class BindingType(enum.Enum):
    UNIFORM_BUFFER = enum.auto()
    STORAGE_BUFFER_RO = enum.auto()
    #: Escritura desde compute. Es un eje que WebGPU hornea en el layout, así
    #: que va como miembro y no como bandera: un `STORAGE_BUFFER_RO` y un
    #: `STORAGE_BUFFER_RW` con los mismos campos compartirían entrada de caché
    #: y el segundo fallaría por un *acierto*, que es el fallo que costó la
    #: Fase 2 con `sample_type`.
    STORAGE_BUFFER_RW = enum.auto()
    TEXTURE_2D = enum.auto()
    SAMPLER = enum.auto()
    SAMPLER_COMPARISON = enum.auto()  # shadow maps: eje del layout, no del sampler
    #: Muestreador SIN filtrado. Hace falta para `RGBA32_FLOAT`, que WebGPU
    #: declara no filtrable: un sampler «de filtrado» contra una textura no
    #: filtrable es un error de pipeline, aunque el sampler sea NEAREST. Es otro
    #: eje que el layout hornea, así que va como miembro y no como bandera.
    SAMPLER_NON_FILTERING = enum.auto()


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
    """Una entrada del bind group layout.

    **Regla normativa del internado** (la RHI cachea los layouts por valor):
    *el internado es correcto si y solo si todo eje que WebGPU hornea en el
    ``BindGroupLayout`` es campo de este descriptor.* Cuando `dimension` y
    `sample_type` no estaban aquí, dos usos incompatibles —una textura 2D y un
    array 2D— **compartían entrada de caché**, así que el array fallaba por un
    *acierto* de caché: el layout devuelto declaraba `2d` y wgpu rechazaba la
    vista con «expects dimension = D2, but given a view with dimension =
    D2Array». Con los ejes dentro, `hash` y `==` los separan solos.
    """

    slot: int
    type: BindingType
    visibility: ShaderStage = ShaderStage.VERTEX | ShaderStage.FRAGMENT
    dimension: ViewDimension = ViewDimension.D2
    sample_type: TextureSampleType = TextureSampleType.FLOAT


@dataclass(slots=True, frozen=True, kw_only=True)
class BindGroupLayoutDesc:
    bindings: tuple[Binding, ...]

    def __post_init__(self) -> None:
        slots = [b.slot for b in self.bindings]
        if len(set(slots)) != len(slots):
            raise RhiValidationError(f"slots de binding duplicados: {sorted(slots)}")


@dataclass(slots=True, frozen=True, kw_only=True)
class TextureViewDesc:
    """Qué parte de una textura ve un consumidor.

    Existe porque una vista de **todos** los mips no es renderizable —el
    attachment la rechaza con «has more than one mipmap level»— y porque una
    vista `2d` no sirve para muestrear un array. La textura cacheaba una única
    vista `create_view()` y esa vista servía para los dos usos, así que ninguno
    de los dos podía expresarse. Se crean y cachean **fuera del frame**: 25,7 µs
    cada una, frente a 0,38 µs de un acierto de caché de layout.
    """

    base_mip_level: int = 0
    mip_level_count: int | None = None  # None = hasta el último
    base_array_layer: int = 0
    array_layer_count: int | None = None
    dimension: ViewDimension = ViewDimension.D2

    def __post_init__(self) -> None:
        if self.base_mip_level < 0 or self.base_array_layer < 0:
            raise RhiValidationError("base_mip_level y base_array_layer deben ser no negativos")
        for nombre, valor in (
            ("mip_level_count", self.mip_level_count),
            ("array_layer_count", self.array_layer_count),
        ):
            if valor is not None and valor < 1:
                raise RhiValidationError(f"{nombre} debe ser ≥ 1 o None, y es {valor}")
        # Un cubo son SEIS capas, y `cube-array` un múltiplo de seis. Se valida
        # aquí y no solo en el driver porque el mensaje de wgpu para este caso
        # habla de `array_layer_count` sin mencionar la dimensión, y con seis
        # caras de por medio el error se lee como un problema de índices.
        if self.dimension is ViewDimension.CUBE and self.array_layer_count not in (None, 6):
            raise RhiValidationError(
                f"una vista `cube` son exactamente 6 capas y se piden {self.array_layer_count}"
            )
        if (
            self.dimension is ViewDimension.CUBE_ARRAY
            and self.array_layer_count is not None
            and self.array_layer_count % 6
        ):
            raise RhiValidationError(
                f"una vista `cube-array` necesita un múltiplo de 6 capas y se piden "
                f"{self.array_layer_count}"
            )


@dataclass(slots=True, frozen=True, kw_only=True)
class DepthState:
    format: TextureFormat = TextureFormat.DEPTH32_FLOAT
    compare: CompareFunction = CompareFunction.LESS
    write: bool = True

    def __post_init__(self) -> None:
        if not self.format.is_depth:
            raise RhiValidationError(f"{self.format.name} no es un formato de profundidad")


@dataclass(slots=True, frozen=True, kw_only=True)
class ComputePipelineDesc:
    """Un pipeline de compute. Descriptor propio y no un `PipelineDesc` con
    campos apagados: no tiene vértices, ni targets, ni topología, ni culling, y
    un descriptor con cinco campos que hay que dejar vacíos es un descriptor que
    invita a rellenarlos.

    ``workgroup_size`` no viaja aquí: lo declara el WGSL con `@workgroup_size`.
    Tenerlo en los dos sitios es tenerlo en ninguno — y el sabotaje declarado
    del criterio C1 es justamente un `workgroup_size` que deja una franja sin
    escribir, que con el tamaño duplicado sería indetectable desde Python.
    """

    shader_wgsl: str
    entry: str = "cs"
    bind_layouts: tuple[BindGroupLayoutDesc, ...] = ()
    label: str = ""

    def __post_init__(self) -> None:
        if not self.shader_wgsl.strip():
            raise RhiValidationError("ComputePipelineDesc sin código WGSL")
        if not self.entry:
            raise RhiValidationError("ComputePipelineDesc sin punto de entrada")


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
    #: Cómo se combina el fragmento con lo que ya hay. Se aplica a **todos** los
    #: targets de color, que es lo que el motor necesita hoy; un blend por target
    #: sería una tupla, y se hará el día que algo lo pida en vez de por si acaso.
    blend: BlendMode = BlendMode.OPAQUE
    label: str = ""

    def __post_init__(self) -> None:
        if not self.shader_wgsl.strip():
            raise RhiValidationError("PipelineDesc sin código WGSL")
        if not self.color_formats and self.depth is None:
            raise RhiValidationError("pipeline sin targets: ni color_formats ni depth")
        for fmt in self.color_formats:
            if fmt.is_depth:
                raise RhiValidationError(f"{fmt.name} es de profundidad, no válido como color")


class AddressMode(enum.Enum):
    REPEAT = "repeat"
    CLAMP_TO_EDGE = "clamp-to-edge"
    MIRROR_REPEAT = "mirror-repeat"


@dataclass(slots=True, frozen=True, kw_only=True)
class SamplerDesc:
    """Cómo se lee una textura. Aditivo de verdad: todo tiene defecto.

    El recorte de LOD no es decorativo: una textura de bloques creada con más
    niveles de los que se pueden escribir dejaría al muestreador leer basura de
    los niveles vacíos.
    """

    filter: FilterMode = FilterMode.LINEAR
    mip_filter: FilterMode = FilterMode.LINEAR
    address_u: AddressMode = AddressMode.REPEAT
    address_v: AddressMode = AddressMode.REPEAT
    address_w: AddressMode = AddressMode.REPEAT
    anisotropy: int = 1
    lod_min_clamp: float = 0.0
    lod_max_clamp: float = 32.0
    #: Comparación en hardware, para muestrear un mapa de sombras. Es un eje del
    #: **objeto sampler**, no del layout: `BindingType.SAMPLER_COMPARISON` ya
    #: existía desde la Fase 2, pero sin esto el sampler que se le pasaba era de
    #: filtrado normal y wgpu lo rechazaba con un mensaje sobre el binding.
    compare: CompareFunction | None = None

    def __post_init__(self) -> None:
        if self.anisotropy < 1:
            raise RhiValidationError(f"anisotropy {self.anisotropy}: mínimo 1")
        # wgpu rechaza la anisotropía con filtros no lineales, y el defecto de
        # `nearest` que produciría un llamante despistado es justo el caso.
        if self.anisotropy > 1 and (
            self.filter is not FilterMode.LINEAR or self.mip_filter is not FilterMode.LINEAR
        ):
            raise RhiValidationError(
                "anisotropy > 1 exige filter y mip_filter lineales (lo exige WebGPU)"
            )
        if self.compare is not None and self.anisotropy > 1:
            raise RhiValidationError("un sampler de comparación no admite anisotropía")
        if self.lod_min_clamp < 0 or self.lod_max_clamp < self.lod_min_clamp:
            raise RhiValidationError(
                f"recorte de LOD inválido: [{self.lod_min_clamp}, {self.lod_max_clamp}]"
            )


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
    #: Dispatches de compute del frame. Es a un pase de compute lo que `draws` a
    #: uno de render: lo ÚNICO que separa «se ejecutó el kernel» de «se abrió el
    #: pase y no se lanzó nada», que es la lección literal del criterio B de la
    #: Fase 9 aplicada al subsistema nuevo.
    dispatches: int = 0
    #: Dibujos **indirectos** del frame, contados aparte de `draws`. Van aparte
    #: porque de ellos la CPU no sabe cuántas instancias salieron —el buffer de
    #: argumentos lo escribe la GPU— y por eso tampoco suman a `instances`.
    #: Mezclarlos con `draws` haría que `instances / draws` dejara de significar
    #: nada sin avisar; tenerlos como cero cuando el pase sí dibujó sería el
    #: fallo del criterio B de la Fase 9 otra vez, en el subsistema nuevo.
    draws_indirect: int = 0


@dataclass(slots=True, frozen=True, kw_only=True)
class GpuTimings:
    """Tiempos de GPU por label de pass del último frame RESUELTO.

    Latencia de 1–3 frames respecto al frame en curso (``frame_index`` dice
    cuál): es un profiler, no un contador en tiempo real.
    """

    frame_index: int = -1
    ms: dict[str, float] = field(default_factory=dict)
