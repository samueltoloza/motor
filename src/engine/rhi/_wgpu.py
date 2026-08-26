"""Backend wgpu de la RHI (L0, privado).

Único módulo del motor que importa wgpu. Los tipos de wgpu no salen de aquí:
la verificación es un test de capas, no una convención.

Contrato del hot path (docs/design/rhi-v1.md): cada método de RenderPass es
una llamada nativa con argumentos pre-resueltos más un contador. Toda la
validación y traducción de descriptores ocurre en la creación de recursos.
"""

import time
from collections import deque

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
    BindGroupLayoutDesc,
    BindingType,
    BlendMode,
    BufferUsage,
    ComputePipelineDesc,
    GpuTimings,
    IndexFormat,
    PipelineDesc,
    RhiFrameStats,
    RhiValidationError,
    SamplerDesc,
    ShaderStage,
    TextureFormat,
    TextureUsage,
    TextureViewDesc,
    ViewDimension,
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
    # Sin esta línea el device NO pide la feature aunque el adaptador la tenga,
    # y crear una BC1 falla con «can't be used due to missing features» — que
    # se lee como «este hardware no soporta BC» cuando el hardware sí puede.
    # El panel de diseño perdió dos de sus seis lentes en ese diagnóstico.
    "texture-compression-bc": FeatureBit.TEXTURE_COMPRESSION_BC,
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

# `None` y no un diccionario «equivalente a opaco»: pasar una mezcla explícita
# donde antes no había ninguna cambia el pipeline, y el motor tiene once fases de
# imágenes de referencia que se comparan contra fotogramas concretos.
_BLEND_MAP: dict[BlendMode, dict | None] = {
    BlendMode.OPAQUE: None,
    BlendMode.ALPHA: {
        "color": {
            "src_factor": "src-alpha",
            "dst_factor": "one-minus-src-alpha",
            "operation": "add",
        },
        "alpha": {"src_factor": "one", "dst_factor": "one-minus-src-alpha", "operation": "add"},
    },
    BlendMode.ADDITIVE: {
        "color": {"src_factor": "one", "dst_factor": "one", "operation": "add"},
        "alpha": {"src_factor": "one", "dst_factor": "one", "operation": "add"},
    },
}

_STAGE_MAP: dict[ShaderStage, int] = {
    ShaderStage.VERTEX: wgpu.ShaderStage.VERTEX,
    ShaderStage.FRAGMENT: wgpu.ShaderStage.FRAGMENT,
    ShaderStage.COMPUTE: wgpu.ShaderStage.COMPUTE,
}

# Ranuras de medición por frame. Eran 8, y el inventario proyectado de la Fase
# 10 es de 7 a 8 pases: al desbordar, el pase **se ejecuta sin medirse** y
# `gpu_total_p50_ms` lo pierde del numerador, así que el instrumento habría
# empezado a mentir justo en la fase que más pases añade. 16 deja el doble de
# margen y cuesta 256 B de query set más 4 buffers de 256 B.
MAX_TIMESTAMP_PASSES = 16
_TS_QUERIES = MAX_TIMESTAMP_PASSES * 2
_TS_BUFFER_SIZE = _TS_QUERIES * 8
# Cuatro y no tres: con más pases por frame el mapeo tarda más en resolverse y
# un anillo agotado deja el frame sin timestamps **sin** tocar `_timings_dropped`
# (lo dejó escrito la revisión de la Fase 9).
_TS_STAGING_RING = 4
# Cota de la cola de muestras sin drenar. El consumidor drena cada frame, así
# que 256 son ~4 s a 60 Hz: suficiente para que un parón no pierda nada, y lo
# bastante acotado para que un consumidor que NO drena se note en el contador
# en vez de crecer sin límite.
_TS_PENDING_MAX = 256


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
    __slots__ = (
        "_destroyed",
        "_format",
        "_height",
        "_layers",
        "_mips",
        "_usage",
        "_views",
        "_width",
        "native",
        "view",
    )

    def __init__(
        self,
        native,
        width: int,
        height: int,
        fmt: TextureFormat,
        mips: int = 1,
        layers: int = 1,
        usage: TextureUsage | None = None,
    ) -> None:
        self.native = native
        self._width = width
        self._height = height
        self._format = fmt
        self._mips = mips
        self._layers = layers
        self._destroyed = False
        # El `usage` con el que se creo. Lo guarda para que `read_texture` pueda
        # decir «falta COPY_SRC» en vez de dejar que el driver saque un
        # `GPUValidationError` sin nombre de textura ni de flag.
        self._usage = usage
        self._views: dict[TextureViewDesc, object] = {}
        # `view` sigue siendo la vista completa por compatibilidad, pero NO es
        # renderizable si hay varios mips: el attachment la rechaza. Para eso
        # está `view_of(...)`, que es lo que consumen los attachments.
        self.view = native.create_view()

    def view_of(self, desc: TextureViewDesc | None = None):
        """Vista cacheada. **Crear fuera del frame**: 25,7 µs cada una."""
        desc = desc if desc is not None else TextureViewDesc()
        if desc.base_mip_level >= self._mips:
            raise RhiValidationError(
                f"vista con base_mip_level={desc.base_mip_level} sobre una textura "
                f"de {self._mips} niveles"
            )
        # Lo que `TextureViewDesc` no puede saber solo: cuántas capas hay de
        # verdad y si son cuadradas. Un cubo exige las dos cosas, y wgpu lo
        # rechaza con un mensaje sobre `arrayLayerCount` que no menciona ni el
        # cubo ni la relación de aspecto.
        if desc.dimension in (ViewDimension.CUBE, ViewDimension.CUBE_ARRAY):
            disponibles = self._layers - desc.base_array_layer
            pedidas = desc.array_layer_count or disponibles
            if pedidas < 6 or pedidas % 6:
                raise RhiValidationError(
                    f"vista {desc.dimension.value} sobre una textura de {self._layers} capas "
                    f"desde la {desc.base_array_layer}: quedan {pedidas}, y hace falta un "
                    "múltiplo de 6"
                )
            if self._width != self._height:
                raise RhiValidationError(
                    f"vista {desc.dimension.value} sobre una textura de "
                    f"{self._width}x{self._height}: las caras de un cubo son cuadradas"
                )
        cached = self._views.get(desc)
        if cached is None:
            kwargs: dict[str, object] = {
                "dimension": desc.dimension.value,
                "base_mip_level": desc.base_mip_level,
                "base_array_layer": desc.base_array_layer,
            }
            if desc.mip_level_count is not None:
                kwargs["mip_level_count"] = desc.mip_level_count
            if desc.array_layer_count is not None:
                kwargs["array_layer_count"] = desc.array_layer_count
            cached = self.native.create_view(**kwargs)
            self._views[desc] = cached
        return cached

    @property
    def mip_levels(self) -> int:
        return self._mips

    @property
    def array_layers(self) -> int:
        return self._layers

    def destroy(self) -> None:
        """Libera la memoria de GPU sin esperar al recolector.

        Es explícito porque el refcount no basta: medido en 5b, sin `destroy`
        cada recarga dejaba un residuo monótono de 1,18 MiB; con él, 0,00 sobre
        30 recargas. Idempotente.
        """
        if self._destroyed:
            return
        self._destroyed = True
        self._views.clear()
        self.view = None
        self.native.destroy()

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

    __slots__ = ("_frame", "_ib_count", "_native")

    def __init__(self, native, frame: WgpuFrame) -> None:
        self._native = native
        self._frame = frame
        #: Índices que caben en el buffer ligado, o `None` si no hay ninguno.
        #: Lo necesita la validación de rango de `draw_indexed`, y es la única
        #: forma de tenerlo: WebGPU no lo devuelve y wgpu no lo comprueba.
        self._ib_count: int | None = None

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
        # Se recuerda cuántos índices hay para poder validar el rango en
        # `draw_indexed`. Sin esto, un `first_index` fuera del buffer lee lo que
        # haya detrás y dibuja una cantidad arbitraria de primitivas — el mismo
        # modo de fallo que `_validate_indirect` existe para impedir en el otro
        # camino, donde un offset mal puesto **cuelga el driver**.
        self._ib_count = buffer.size // (2 if format is IndexFormat.UINT16 else 4)
        self._frame.calls += 1

    def set_scissor_rect(self, x: int, y: int, width: int, height: int) -> None:
        # wgpu **aborta el proceso** con un rectángulo de anchura o altura cero
        # —no lanza, no valida: exit 127—, igual que `bytes_per_row=0` en las
        # copias. Se comprueba aquí, que es el único sitio donde el error todavía
        # es una excepción de Python.
        if width <= 0 or height <= 0:
            raise RhiValidationError(
                f"set_scissor_rect({x}, {y}, {width}, {height}): "
                "anchura y altura han de ser > 0 (un 0 aborta el proceso)"
            )
        if x < 0 or y < 0:
            raise RhiValidationError(f"set_scissor_rect: origen negativo ({x}, {y})")
        self._native.set_scissor_rect(x, y, width, height)
        self._frame.calls += 1

    def draw(self, vertex_count: int, *, instances: int = 1) -> None:
        self._native.draw(vertex_count, instances)
        self._frame.calls += 1
        self._frame.draws += 1
        self._frame.instances += instances

    def draw_indexed(
        self,
        index_count: int,
        *,
        instances: int = 1,
        first_index: int = 0,
        base_vertex: int = 0,
        first_instance: int = 0,
    ) -> None:
        # **La validación solo se paga usando los parámetros nuevos.** Este
        # método es hot path: 128 submallas son 128 llamadas por pasada.
        #
        # `base_vertex` **sí entra en la condición**, y antes no: el comentario
        # decía «con los tres a cero» y el `or` miraba dos. Un draw con solo
        # `base_vertex` se saltaba la validación entera.
        #
        # Honestidad sobre el coste: el nivel usa estos parámetros en **todos**
        # sus draws, así que nunca está en el camino barato. Medido por la
        # revisión: 89–242 ns por draw, o sea 11–31 µs con 128 submallas.
        if first_index or first_instance or base_vertex:
            self._validar_rango(index_count, instances, first_index, first_instance)
        self._native.draw_indexed(index_count, instances, first_index, base_vertex, first_instance)
        self._frame.calls += 1
        self._frame.draws += 1
        self._frame.instances += instances

    def _validar_rango(
        self, index_count: int, instances: int, first_index: int, first_instance: int
    ) -> None:
        """Lo que se puede comprobar aquí, y **`base_vertex` no está**.

        La revisión adversarial midió que `base_vertex` es el único de los cinco
        que ni esta capa ni el driver validan, y el único que produce imagen
        falsa sin lanzar: con un buffer de 12 vértices, `base_vertex=4` dibuja
        otra banda y `base_vertex=1000` no dibuja nada, las dos con éxito.

        No se valida aquí porque **no se puede**: acotarlo exige el stride del
        layout de vértices, y `WgpuPipeline` solo guarda los layouts de enlace.
        Los índices se leen en GPU, así que tampoco hay forma de saber el índice
        máximo del rango sin traerse el buffer de vuelta. Queda declarado como
        responsabilidad del llamante, que es lo que WebGPU también hace.
        """
        if index_count < 0 or instances < 0:
            raise RhiValidationError(
                f"draw_indexed: index_count={index_count} e instances={instances} no pueden "
                f"ser negativos; con un negativo la comprobación de rango es vacua y el "
                f"error acaba saliendo de ctypes sin nombrar el parámetro"
            )
        if first_index < 0 or first_instance < 0:
            raise RhiValidationError(
                f"draw_indexed: first_index={first_index} y first_instance={first_instance} "
                f"no pueden ser negativos"
            )
        if self._ib_count is None:
            raise RhiValidationError(
                "draw_indexed con un rango sin haber ligado un índice: set_index_buffer va antes"
            )
        if first_index + index_count > self._ib_count:
            # **El mensaje decía que fuera del buffer «no falla nada», y es
            # falso**: `wgpu-core` valida `firstIndex + indexCount` en
            # `finish()` y tira el command buffer entero. Medido — «Index 19
            # extends beyond limit 18». Esta guarda no evita un fallo mudo:
            # evita perder el frame y da el mensaje antes y con nombres.
            raise RhiValidationError(
                f"draw_indexed: el rango [{first_index}, {first_index + index_count}) se sale "
                f"de un índice de {self._ib_count} elementos. El driver lo caza en finish() y "
                f"descarta el frame entero; aquí se dice antes y con el número"
            )

    def draw_indirect(self, buffer: WgpuBuffer, *, offset: int = 0) -> None:
        _validate_indirect(buffer, offset, 16, "draw_indirect")
        self._native.draw_indirect(buffer.native, offset)
        self._frame.calls += 1
        # `draws_indirect`, y **`instances` no se toca**. La CPU no sabe cuántas
        # instancias se dibujaron —ese es el punto entero— y sumar 1 «por si
        # acaso» convertiría el contador en una estimación disfrazada de
        # medición. Un instrumento que inventa es peor que uno que falta.
        self._frame.draws_indirect += 1

    def draw_indexed_indirect(self, buffer: WgpuBuffer, *, offset: int = 0) -> None:
        _validate_indirect(buffer, offset, 20, "draw_indexed_indirect")
        self._native.draw_indexed_indirect(buffer.native, offset)
        self._frame.calls += 1
        self._frame.draws_indirect += 1

    def end(self) -> None:
        self._native.end()
        self._frame.calls += 1


def _validate_indirect(buffer: WgpuBuffer, offset: int, bloque: int, quien: str) -> None:
    """Las tres cosas que WebGPU no perdona y que fallan de forma distinta.

    Sin el flag `INDIRECT` el error viene del validador de wgpu y es legible.
    Los otros dos no: un `offset` desalineado o un bloque que se sale del buffer
    **leen los bytes que haya** —o basura— y dibujan una cantidad arbitraria de
    primitivas. Un millón de instancias por un offset mal puesto cuelga el
    driver, y el mensaje que llega no menciona el offset.
    """
    if BufferUsage.INDIRECT not in buffer.usage:
        raise RhiValidationError(
            f"{quien}: el buffer no declara BufferUsage.INDIRECT (declara {buffer.usage})"
        )
    if offset < 0 or offset % 4:
        raise RhiValidationError(f"{quien}: offset={offset} debe ser múltiplo de 4 y no negativo")
    if offset + bloque > buffer.size:
        raise RhiValidationError(
            f"{quien}: el bloque de {bloque} B en offset {offset} se sale de un "
            f"buffer de {buffer.size} B"
        )


class WgpuComputePass(ComputePass):
    """Hot path del compute. Mismo contrato que el pase de render."""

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

    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        if x < 1 or y < 1 or z < 1:
            # Un dispatch de cero grupos no lanza nada y **no falla**: el buffer
            # de salida se queda como estaba, que es normalmente ceros, y eso se
            # lee como «el kernel dio cero» en vez de «el kernel no corrió».
            raise RhiValidationError(f"dispatch({x}, {y}, {z}): los grupos deben ser ≥ 1")
        self._native.dispatch_workgroups(x, y, z)
        self._frame.calls += 1
        self._frame.dispatches += 1

    def dispatch_indirect(self, buffer: WgpuBuffer, *, offset: int = 0) -> None:
        _validate_indirect(buffer, offset, 12, "dispatch_indirect")
        self._native.dispatch_workgroups_indirect(buffer.native, offset)
        self._frame.calls += 1
        self._frame.dispatches += 1

    def end(self) -> None:
        self._native.end()
        self._frame.calls += 1


def _destino(target) -> tuple[WgpuTexture, TextureViewDesc]:
    """Normaliza el destino de un attachment a ``(textura, vista)``.

    El diseño (textures-v1.md §6) exige literalmente que «los attachments dejen
    de consumir ``texture.view``», porque una vista de **todos** los mips **no es
    renderizable** —wgpu la rechaza con «more than one mipmap level»— y porque
    con varias capas no hay forma de elegir a cuál se dibuja. Se ensanchó
    ``create_bind_group`` y este lado se quedó sin ensanchar, así que ``view_of``
    era inalcanzable desde un attachment y el comentario de ``WgpuTexture``
    afirmaba lo contrario de lo que hacía el código.

    Sin vista explícita se toma **un solo nivel**, que es lo único renderizable.
    """
    if isinstance(target, tuple):
        return target
    return target, TextureViewDesc(mip_level_count=1, array_layer_count=1)


class WgpuFrame(Frame):
    __slots__ = (
        "_acquire_wait",
        "_backbuffer_request",
        "_ctx",
        "_encoder",
        "_labels",
        "_surface_view",
        "_t0",
        "_ts_labels",
        "backbuffer_pixels",
        "bytes_written",
        "calls",
        "creations",
        "dispatches",
        "draws",
        "draws_indirect",
        "instances",
        "passes",
        "timestamp_overflow",
        "writes",
    )

    def __init__(self, ctx: WgpuGraphicsContext) -> None:
        self._ctx = ctx
        self._encoder = ctx._device.create_command_encoder()
        self._surface_view = None
        self._backbuffer_request = None
        self.backbuffer_pixels = None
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
        self.dispatches = 0
        self.draws_indirect = 0

    def request_backbuffer_read(
        self, *, x: int = 0, y: int = 0, width: int = 0, height: int = 0
    ) -> None:
        """Pide leer la imagen final. El resultado llega en `backbuffer_pixels`.

        **Se pide antes y se lee después, y esa forma no es incomodidad: es la
        única correcta.** El subsistema 29 tiene tres modos de fallo, y los
        tres se cierran POR CONSTRUCCIÓN en vez de documentarse:

        1. **Leer tras el `present()` panica en Rust y mata el intérprete.** No
           es una excepción que se pueda capturar: se lleva el proceso. Aquí la
           copia ocurre dentro de `finish()`, **antes** del present, así que no
           hay forma de pedirla tarde.
        2. **Leer antes del submit devuelve ceros en silencio**, que es peor:
           un test lo interpreta como «la pantalla está negra». Igual: la copia
           va después del submit, dentro de `finish()`.
        3. **La superficie es BGRA y ya está codificada en sRGB.** Los píxeles
           que se devuelven están **reordenados a RGBA** por la RHI; la
           codificación sRGB se conserva y se dice, porque deshacerla es una
           decisión del que compara y no del transporte.

        `width`/`height` a 0 significan «la superficie entera».
        """
        self._check_frame_open()
        if self._backbuffer_request is not None:
            raise RhiValidationError("ya hay una lectura de backbuffer pedida en este frame")
        ancho, alto = self._ctx.surface_size
        w = ancho if width <= 0 else int(width)
        h = alto if height <= 0 else int(height)
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > ancho or y + h > alto:
            raise RhiValidationError(
                f"región ({x}, {y}, {w}, {h}) fuera de la superficie {ancho}×{alto}"
            )
        # Adquirir la vista aquí obliga a que el frame TENGA backbuffer: pedir
        # la imagen final de un frame que no dibuja a pantalla devolvería el
        # contenido anterior del swapchain, que es plausible y falso.
        self.backbuffer  # noqa: B018 — adquisición perezosa deliberada
        self._backbuffer_request = (int(x), int(y), w, h)

    def _check_frame_open(self) -> None:
        if self._ctx._frame is not self:
            raise RhiValidationError(
                "el frame ya se cerró: la lectura de backbuffer se pide ANTES de finish()"
            )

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
                texture, vista = _destino(att.target)
                if texture.format.is_depth:
                    raise RhiValidationError(
                        f"ColorAttachment con textura de profundidad ({texture.format.name})"
                    )
                view = texture.view_of(vista)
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
            textura_z, vista_z = _destino(depth.texture)
            if not textura_z.format.is_depth:
                raise RhiValidationError(
                    f"DepthAttachment con textura de color ({textura_z.format.name})"
                )
            depth_attachment = {
                "view": textura_z.view_of(vista_z),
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

    def compute_pass(self, *, label: str = "") -> WgpuComputePass:
        """Pase de compute, con timestamp igual que uno de render.

        Comparte el mismo pozo de ranuras: si un compute desborda, `pases
        medidos != pases abiertos` y el veredicto de presupuesto (C11b) no vale.
        Medirlo en otro sitio sería exactamente el agujero que la Fase 10 vino a
        tapar en el instrumento.
        """
        if label:
            if label in self._labels:
                raise RhiValidationError(f"label de pass duplicado en el frame: {label!r}")
            self._labels.add(label)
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
        native = self._encoder.begin_compute_pass(label=label, timestamp_writes=timestamp_writes)
        self.calls += 1
        self.passes += 1
        return WgpuComputePass(native, self)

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

        # ENTRE EL SUBMIT Y EL PRESENT. Antes del submit la copia devolvería
        # ceros en silencio; después del present, wgpu PANICA EN RUST y se
        # lleva el intérprete. Es la única ventana válida, y por eso la lectura
        # vive aquí dentro y no en un método que alguien pueda llamar cuando le
        # parezca (subsistema 29).
        if self._backbuffer_request is not None:
            self.backbuffer_pixels = ctx._read_backbuffer(self._backbuffer_request)
            self.calls += 1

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
            dispatches=self.dispatches,
            draws_indirect=self.draws_indirect,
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
        "_passes_opened",
        "_queue",
        "_size",
        "_staging_quemadas",
        "_surface_format",
        "_timestamp_overflow",
        "_timings",
        "_timings_dropped",
        "_timings_pending",
        "_ts_period",
        "_ts_query_set",
        "_ts_resolve_buffer",
        "_ts_staging",
        "readback_bytes",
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
        # `COPY_SRC` además del uso por omisión: sin él, copiar el backbuffer
        # a un buffer es un error de validación, y ese camino es el subsistema
        # 29 entero. Cuesta cero cuando nadie lee (es un bit de uso, no una
        # asignación) y sin él la imagen final no la puede observar nadie.
        self._canvas.configure(
            device=self._device,
            format=self._format,
            usage=wgpu.TextureUsage.RENDER_ATTACHMENT | wgpu.TextureUsage.COPY_SRC,
        )

        self._bgl_cache: dict[BindGroupLayoutDesc, object] = {}
        self._frame: WgpuFrame | None = None
        self._frame_index = 0
        #: Bytes leídos de la GPU a la CPU en toda la vida del adaptador (X2).
        #: El criterio C15 lo quiere en cero por frame; contarlo aquí y no en el
        #: llamante es lo que impide que un readback nuevo pase invisible.
        self.readback_bytes = 0
        self._last_stats = RhiFrameStats()
        self._timings = GpuTimings()
        self._timings_pending: deque[GpuTimings] = deque()
        self._timings_dropped = 0
        # Entradas del anillo retiradas por no poder desmapearse. Sin este
        # contador, agotar el anillo es indistinguible de no medir nada.
        self._staging_quemadas = 0
        self._timestamp_overflow = 0
        self._passes_opened = 0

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
        """La muestra resuelta más reciente. **Foto, no serie.**

        Para medir hay que usar ``drain_gpu_timings()``: leer esta propiedad
        una vez por frame pierde muestras en silencio, porque varias resuelven
        juntas dentro de una misma llamada a ``_collect_timings``.
        """
        return self._timings

    def drain_gpu_timings(self) -> tuple[GpuTimings, ...]:
        """Todas las muestras resueltas desde la llamada anterior, y las vacía.

        Es el canal de medición. Puede devolver 0, 1 o varias muestras por
        frame —la resolución es asíncrona con latencia de 1–3 frames— y puede
        devolverlas fuera de orden; cada una trae su ``frame_index``.
        """
        muestras = tuple(self._timings_pending)
        self._timings_pending.clear()
        return muestras

    @property
    def gpu_timestamp_period_ns(self) -> float:
        """Nanosegundos por tick del reloj de la GPU.

        Es pública porque es una **cota de cordura publicable**: un valor
        implausible delata que los `ms` de `GpuTimings` están escalados mal, y
        quien mide tiene que poder pegarlo al informe sin tocar `_ts_period`.
        """
        return self._ts_period

    @property
    def gpu_staging_quemadas(self) -> int:
        """Entradas del anillo de staging retiradas por fallo al desmapear.

        Si esto crece, el instrumento de GPU se esta quedando sin anillo y las
        muestras se pierden **antes** de resolverse, o sea sin incrementar
        `gpu_timings_dropped`.
        """
        return self._staging_quemadas

    @property
    def gpu_timestamp_overflow(self) -> int:
        """Pases abiertos que no cupieron en las ranuras de medición, acumulado.

        Un pase que desborda **se ejecuta igual**: no aparece como error, no
        aparece en `gpu_timings.ms` y por tanto desaparece del numerador de
        `gpu_total_p50_ms`. El veredicto de presupuesto no vale si esto no es 0.
        """
        return self._timestamp_overflow

    @property
    def gpu_passes_opened(self) -> int:
        """Pases abiertos desde que existe el contexto, acumulado.

        Su pareja es la cuenta de labels medidos: `pases_medidos ==
        pases_abiertos` es la guarda que exige el criterio C11b.
        """
        return self._passes_opened

    @property
    def gpu_timings_dropped(self) -> int:
        """Muestras resueltas que nadie llegó a ver.

        Sube por dos motivos: una excepción al resolver el mapeo, o un
        consumidor que no drena y desborda la cota de ``_TS_PENDING_MAX``.
        Publicarlo es lo que permite distinguir «la GPU iba adelantada» de «el
        instrumento perdió la muestra», que es la confusión que hundió al
        criterio B en el diseño original.
        """
        return self._timings_dropped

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
        mip_levels: int = 1,
        array_layers: int = 1,
        label: str = "",
    ) -> WgpuTexture:
        self._check_open()
        if width <= 0 or height <= 0:
            raise RhiValidationError(f"textura {label!r}: dimensiones inválidas {width}x{height}")
        if mip_levels < 1 or array_layers < 1:
            raise RhiValidationError(
                f"textura {label!r}: mip_levels={mip_levels} array_layers={array_layers}, "
                "los dos deben ser ≥ 1"
            )
        bw, bh = format.block_width, format.block_height
        if width % bw or height % bh:
            raise RhiValidationError(
                f"textura {label!r}: {width}x{height} no es múltiplo del bloque {bw}x{bh} "
                f"de {format.name}"
            )
        native = self._device.create_texture(
            label=label,
            size=(width, height, array_layers),
            format=format.value,
            usage=_map_flags(usage, _TEXTURE_USAGE_MAP),
            mip_level_count=mip_levels,
        )
        self._count_creation()
        return WgpuTexture(native, width, height, format, mip_levels, array_layers, usage)

    def create_sampler(self, desc: SamplerDesc | None = None) -> WgpuSampler:
        self._check_open()
        desc = desc if desc is not None else SamplerDesc()
        native = self._device.create_sampler(
            mag_filter=desc.filter.value,
            min_filter=desc.filter.value,
            mipmap_filter=desc.mip_filter.value,
            address_mode_u=desc.address_u.value,
            address_mode_v=desc.address_v.value,
            address_mode_w=desc.address_w.value,
            max_anisotropy=desc.anisotropy,
            lod_min_clamp=desc.lod_min_clamp,
            lod_max_clamp=desc.lod_max_clamp,
            compare=None if desc.compare is None else desc.compare.value,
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
                    case BindingType.STORAGE_BUFFER_RW:
                        entry["buffer"] = {"type": wgpu.BufferBindingType.storage}
                    case BindingType.TEXTURE_2D:
                        # `{}` significaba view_dimension="2d" y sample_type
                        # "float" por omisión. Los dos ejes son ahora campos
                        # del descriptor, así que el internado los distingue
                        # y `R32_UINT` —que fallaba desde la Fase 2— funciona.
                        entry["texture"] = {
                            "view_dimension": b.dimension.value,
                            "sample_type": b.sample_type.value,
                        }
                    case BindingType.SAMPLER:
                        entry["sampler"] = {"type": wgpu.SamplerBindingType.filtering}
                    case BindingType.SAMPLER_COMPARISON:
                        entry["sampler"] = {"type": wgpu.SamplerBindingType.comparison}
                    case BindingType.SAMPLER_NON_FILTERING:
                        entry["sampler"] = {"type": wgpu.SamplerBindingType.non_filtering}
                    case _:
                        # Sin esta rama, un BindingType nuevo se colaba hasta
                        # wgpu y salía un ValueError nombrando campos de WebGPU
                        # que el motor ni siquiera modela.
                        raise RhiValidationError(
                            f"BindingType {b.type} sin traducción en el backend"
                        )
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
            mezcla = _BLEND_MAP[desc.blend]
            fragment = {
                "module": shader,
                "entry_point": desc.fs_entry,
                "targets": [
                    {"format": f.value} if mezcla is None else {"format": f.value, "blend": mezcla}
                    for f in desc.color_formats
                ],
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

    def create_compute_pipeline(self, desc: ComputePipelineDesc) -> WgpuPipeline:
        self._check_open()
        shader = self._device.create_shader_module(code=desc.shader_wgsl, label=desc.label)
        layout = self._device.create_pipeline_layout(
            bind_group_layouts=[self._intern_bgl(b) for b in desc.bind_layouts],
            label=desc.label,
        )
        native = self._device.create_compute_pipeline(
            label=desc.label,
            layout=layout,
            compute={"module": shader, "entry_point": desc.entry},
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
                case (
                    BindingType.UNIFORM_BUFFER
                    | BindingType.STORAGE_BUFFER_RO
                    | BindingType.STORAGE_BUFFER_RW,
                    WgpuBuffer(),
                ):
                    resource: object = {
                        "buffer": entry.native,
                        "offset": 0,
                        "size": entry.size,
                    }
                case (BindingType.TEXTURE_2D, WgpuTexture()):
                    # La vista se DERIVA de la dimensión declarada en el
                    # binding: es el mismo eje que WebGPU hornea en el layout,
                    # así que tenerlo en dos sitios sería tenerlo en ninguno.
                    resource = entry.view_of(TextureViewDesc(dimension=binding.dimension))
                case (BindingType.TEXTURE_2D, (WgpuTexture(), TextureViewDesc())):
                    # Vista explícita, para acotar niveles o capas.
                    texture, vista = entry
                    if vista.dimension is not binding.dimension:
                        raise RhiValidationError(
                            f"slot {binding.slot}: la vista declara {vista.dimension.value} "
                            f"y el layout {binding.dimension.value}"
                        )
                    resource = texture.view_of(vista)
                case (
                    BindingType.SAMPLER
                    | BindingType.SAMPLER_COMPARISON
                    | BindingType.SAMPLER_NON_FILTERING,
                    WgpuSampler(),
                ):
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

    def write_texture(
        self,
        texture: WgpuTexture,
        data: object,
        *,
        bytes_per_row: int | None = None,
        mip_level: int = 0,
        origin: tuple[int, int, int] = (0, 0, 0),
        size: tuple[int, int, int] | None = None,
        rows_per_image: int | None = None,
    ) -> None:
        """Escribe una región de una textura.

        Todo se valida **en Python antes de tocar wgpu**, y no por gusto:
        ``bytes_per_row=0`` y ``rows_per_image=0`` no lanzan una excepción, sino
        que **abortan el proceso** con un panic no capturable (exit 127). Y la
        versión anterior aceptaba en silencio datos de más y de menos: pasarle
        cuatro capas escribía la capa 0 y dejaba tres a cero **sin avisar**, que
        es pérdida de datos con cara de éxito.

        En formatos de bloque, ``bytes_per_row`` y ``rows_per_image`` se cuentan
        **en bloques**, y el extent se redondea al bloque — que es lo que hace
        escribibles los niveles de mip por debajo de 4×4.
        """
        self._check_open()
        fmt = texture.format
        bw, bh, bpb = fmt.block_width, fmt.block_height, fmt.bytes_per_block

        if mip_level < 0 or mip_level >= texture.mip_levels:
            raise RhiValidationError(
                f"mip_level {mip_level} fuera de rango: la textura tiene {texture.mip_levels}"
            )
        ancho = max(texture.width >> mip_level, 1)
        alto = max(texture.height >> mip_level, 1)
        # El tamaño FÍSICO de un nivel en un formato de bloque se redondea
        # ARRIBA al bloque, no solo cuando el nivel es menor que un bloque. Un
        # nivel de 6×6 ocupa 8×8 físicos, y declarar (8,8) —la única forma de
        # escribirlo— era rechazado por «se sale del nivel» mientras que
        # declarar (6,6) lo rechazaba el filtro de múltiplo de bloque: el nivel
        # quedaba **inescribible por las dos vías**, y con él toda textura
        # comprimida que no fuera potencia de dos (640×480, 1920×1080…).
        # Verificado que no es una limitación de wgpu: la llamada nativa acepta
        # (8,8,1) sobre ese nivel. En formatos sin bloque, bw=bh=1 y estas dos
        # líneas son la identidad.
        ancho_fisico = ((ancho + bw - 1) // bw) * bw
        alto_fisico = ((alto + bh - 1) // bh) * bh
        if size is None:
            size = (ancho_fisico, alto_fisico, 1)
        ancho_copia, alto_copia, capas = size
        if ancho_copia <= 0 or alto_copia <= 0 or capas <= 0:
            raise RhiValidationError(f"extent de copia inválido {size}")
        if ancho_copia % bw or alto_copia % bh:
            raise RhiValidationError(
                f"extent {ancho_copia}x{alto_copia} no es múltiplo del bloque {bw}x{bh}"
            )
        if origin[0] + ancho_copia > ancho_fisico or origin[1] + alto_copia > alto_fisico:
            raise RhiValidationError(
                f"origen {origin} + extent {size} se sale del nivel {mip_level} "
                f"({ancho}x{alto}, físico {ancho_fisico}x{alto_fisico})"
            )
        if origin[2] + capas > texture.array_layers:
            raise RhiValidationError(
                f"capas {origin[2]}..{origin[2] + capas} sobre una textura de "
                f"{texture.array_layers}"
            )

        filas_bloque = alto_copia // bh
        if bytes_per_row is None:
            bytes_per_row = (ancho_copia // bw) * bpb
        if bytes_per_row <= 0:
            raise RhiValidationError("bytes_per_row debe ser > 0 (un 0 aborta el proceso)")
        if rows_per_image is None and capas > 1:
            rows_per_image = filas_bloque
        if rows_per_image is not None and rows_per_image <= 0:
            raise RhiValidationError("rows_per_image debe ser > 0 (un 0 aborta el proceso)")

        view = memoryview(data).cast("B")
        esperado = bytes_per_row * filas_bloque * capas
        if view.nbytes != esperado:
            raise RhiValidationError(
                f"datos de {view.nbytes} B para una copia de {esperado} B "
                f"({bytes_per_row} B/fila × {filas_bloque} filas × {capas} capas). "
                "Sobrar era legal y silencioso: eso es pérdida de datos."
            )

        layout: dict[str, object] = {"offset": 0, "bytes_per_row": bytes_per_row}
        if rows_per_image is not None:
            layout["rows_per_image"] = rows_per_image
        self._queue.write_texture(
            {"texture": texture.native, "mip_level": mip_level, "origin": origin},
            view,
            layout,
            size,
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
        # Acumulado, no por frame: el desbordamiento es raro y esporádico, y un
        # veredicto de presupuesto que se toma sobre una ventana de frames no
        # puede consultar un contador que se reinicia en cada uno.
        self._timestamp_overflow += stats.timestamp_overflow
        self._passes_opened += stats.passes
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
            except Exception:
                _log.exception("fallo resolviendo timestamps de GPU; se descarta la muestra")
                self._timings_dropped += 1
                ms = None
            else:
                muestra = GpuTimings(frame_index=entry["frame"], ms=ms)
                # La cola se queda con TODAS las muestras resueltas, incluidas
                # las que llegan fuera de orden. `_timings` conserva la
                # semántica antigua (la más reciente) para quien solo quiera
                # una foto, pero **no es el canal de medición**: el panel de la
                # Fase 6b midió que 196 de 209 muestras perdidas se perdían
                # justo aquí, sobrescritas dentro de una misma llamada, y que
                # con eso el máximo publicado salía 7,82× corto.
                self._timings_pending.append(muestra)
                if len(self._timings_pending) > _TS_PENDING_MAX:
                    self._timings_pending.popleft()
                    self._timings_dropped += 1
                if entry["frame"] > self._timings.frame_index:
                    self._timings = muestra
            # `unmap()` va en `finally` y NO dentro del `try`. Estaba dentro, asi
            # que un unico fallo transitorio de `read_mapped` dejaba el buffer
            # MAPEADO para siempre; la entrada volvia al pool como 'free' y todo
            # `map_async` posterior sobre ella fallaba. Medido con anillo y
            # buffers reales, un solo fallo inyectado: 11 usos, 0 unmaps, UNA
            # muestra resuelta y `_timings_dropped` = 11. Perdida silenciosa del
            # 100 % de las muestras de GPU el resto del proceso, y el unico
            # sintoma era un contador que el ataque 5 exige que valga cero.
            quemada = False
            try:
                buf.unmap()
            except Exception:
                _log.exception("no se pudo desmapear el buffer de timestamps; se retira")
                quemada = True
                self._staging_quemadas += 1
            entry["state"] = "quemada" if quemada else "free"
            entry["promise"] = None
            entry["labels"] = ()
            entry["frame"] = -1

    # -- utilidades --------------------------------------------------------

    def read_texture(self, texture: WgpuTexture) -> memoryview:
        """Readback bloqueante. SOLO tests/debug (Constitución §5)."""
        self._check_open()
        aspect_kwargs = {}
        if texture.format.is_depth:
            # **Segunda enmienda a L0 de la Fase 21, y con medida.** Esto lo
            # rechazaba diciendo que «wgpu-py 0.31 no expone el aspecto
            # depth-only». Comprobado en 0.31.1 y **sí lo expone**: dibujando un
            # quad a z = 0,25 sobre un `clear_value` de 1,0, la lectura devuelve
            # **0,250000 exacto** donde se dibujó y **1,000000** donde no, con
            # una cobertura de 50,0000 % sobre media pantalla.
            #
            # Hace falta para `R3`, que lee la profundidad y no el color a
            # propósito: con `clear_value` de alfa 1,0 —todos los del
            # repositorio— «píxeles no nulos» vale 100 % dibuje lo que dibuje.
            # La alternativa era escribir la profundidad a un target de color
            # desde un shader, o sea medir una copia en vez del buffer que la
            # escena uso de verdad.
            if texture.format is not TextureFormat.DEPTH32_FLOAT:
                raise RhiValidationError(
                    f"read_texture solo lee profundidad en DEPTH32_FLOAT, no en "
                    f"{texture.format.name}: los formatos con stencil necesitan elegir "
                    f"aspecto y ninguno se usa hoy"
                )
            aspect_kwargs = {"aspect": "depth-only"}
        if texture.format.is_block_compressed:
            # Medido por el panel: wgpu-py devuelve 4× los bytes reales
            # (`_api.py` cuenta `size[1]` en filas de píxel, no de bloque) y
            # `copy_texture_to_buffer` exige bytes_per_row múltiplo de 256, lo
            # que hace IMPOSIBLE leer una BC1 de menos de 128 px de ancho.
            # Declarado no soportado en vez de devolver basura plausible.
            raise RhiValidationError(
                f"read_texture no soporta formatos de bloque ({texture.format.name}): "
                "wgpu-py devuelve 4× los bytes. Verifica por píxeles sobre el render target."
            )
        # **La misma guarda que `read_buffer` ya tenía**, y aquí no estaba: el
        # rechazo general de la profundidad la tapaba, así que al levantarlo una
        # textura sin `COPY_SRC` dejó de dar un mensaje del motor y pasó a dar un
        # `GPUValidationError` del driver, que no dice ni qué textura ni qué flag.
        #
        # Va **después** de los rechazos por formato a propósito. Aquellos dicen
        # «esto no se puede leer nunca» y éste dice «a esta textura le falta un
        # flag»: cuando las dos cosas son ciertas, la primera es la útil.
        if texture._usage is not None and not (texture._usage & TextureUsage.COPY_SRC):
            raise RhiValidationError(
                f"read_texture exige que la textura se creara con TextureUsage.COPY_SRC; "
                f"esta ({texture.format.name}, {texture.width}×{texture.height}) no lo tiene"
            )
        data = self._queue.read_texture(
            {"texture": texture.native, **aspect_kwargs},
            {"offset": 0, "bytes_per_row": texture.format.row_bytes(texture.width)},
            (texture.width, texture.height, 1),
        )
        # **Suma a `readback_bytes`, que es el estadístico del criterio C15.**
        #
        # No sumaba, y el contador vivía solo en `read_buffer` con un docstring
        # que se declaraba «el único sitio por el que sale un buffer hacia la
        # CPU». Literalmente cierto —dice *buffer*— y funcionalmente engañoso:
        # medido, 16.384 B de profundidad leídos y el contador sin moverse.
        #
        # Importa por la enmienda de esta misma fase: leer la profundidad acaba
        # de volverse barato de escribir —`R3` lo hace— y C15 exige
        # `readback_bytes == 0` durante 60 frames. Una regresión que leyera la
        # profundidad por frame dejaba C15 en verde. Es el mismo agujero que
        # motivó mover el contador a `read_buffer`, un nivel más arriba.
        self.readback_bytes += len(data)
        return memoryview(data)

    def read_buffer(self, buffer, *, offset: int = 0, size: int | None = None) -> memoryview:
        """Readback de buffer. BLOQUEANTE: tests y arranque (Constitución §5).

        **X2.** Suma a `readback_bytes`, que es el estadístico del criterio C15.
        Vivía en `ParticleFeature.alive_reading_gpu`, o sea **dentro del único
        método que hace la lectura que el criterio prohíbe**: un contador así
        solo puede detectar su propio camino, y cualquier otro readback pasa
        invisible. Medido con una mutación de tres líneas —un `read_buffer` de
        los 16 B de ARGS dentro de `extract`—: `pytest --hardware` daba **8
        passed con `readback_bytes = 0`**, y el coste real era **+86 %, +61 % y
        +69 %** en tres pares A/B interleavados (2,03/2,06/1,96 ms contra
        3,77/3,32/3,31). El criterio se quedaba en verde con la regresión dentro.

        Aquí abajo no puede escapar ninguno: es el único sitio de la RHI por el
        que sale un buffer hacia la CPU.
        """
        self._check_open()
        total = buffer.size
        if size is None:
            size = total - offset
        if offset < 0 or size < 0 or offset + size > total:
            raise RhiValidationError(
                f"read_buffer fuera de rango: offset {offset} + size {size} > {total}"
            )
        if size == 0:
            # wgpu interpreta `size=0` como «hasta el final del buffer», así que
            # un tamaño **calculado** que sale cero devolvía el buffer entero:
            # datos viejos, plausibles y sin una sola excepción. Aquí cero es
            # cero (hallazgo 6 de la revisión de la Fase 10).
            return memoryview(b"")
        if BufferUsage.COPY_SRC not in buffer.usage:
            # wgpu lo rechazaría con un mensaje sobre usages; aquí se dice qué
            # hay que cambiar y dónde.
            raise RhiValidationError(
                "read_buffer exige que el buffer se creara con BufferUsage.COPY_SRC"
            )
        self.readback_bytes += size
        return memoryview(self._queue.read_buffer(buffer.native, buffer_offset=offset, size=size))

    def read_texture_region(
        self, texture: WgpuTexture, *, x: int, y: int, width: int, height: int
    ) -> memoryview:
        """Lee una región. La anchura se redondea ARRIBA a múltiplo de 64 px.

        El redondeo no es una comodidad: `copy_texture_to_buffer` exige
        `bytes_per_row` múltiplo de 256 y en 4 B/píxel eso son 64 píxeles. Sin
        redondear, **64 de 4.096 anchuras son válidas (1,5625 %)** y fallan las
        habituales —800, 1366, 1370, 1440—. El llamante recorta lo que sobra.
        """
        self._check_open()
        if texture.format.is_depth or texture.format.is_block_compressed:
            raise RhiValidationError(
                f"read_texture_region no soporta {texture.format.name} (ver read_texture)"
            )
        if width < 1 or height < 1:
            raise RhiValidationError(f"región vacía: {width}×{height}")
        if x < 0 or y < 0 or x + width > texture.width or y + height > texture.height:
            raise RhiValidationError(
                f"región ({x}, {y}, {width}, {height}) fuera de {texture.width}×{texture.height}"
            )
        bpp = texture.format.bytes_per_block
        aligned = max(256 // bpp, 1)
        # Se lee un bloque ALINEADO que contenga la región pedida, y después se
        # recorta. La primera versión devolvía el bloque alineado tal cual: al
        # pedir la columna 1279 de una textura de 1280 el origen se desplazaba a
        # 1216 y `leido[0]` era **el píxel de otra columna**, sin aviso. El
        # llamante pide una región y recibe esa región; el redondeo es un
        # detalle del transporte, no del contrato.
        x0 = (x // aligned) * aligned
        aligned_width = ((x + width - x0 + aligned - 1) // aligned) * aligned
        if x0 + aligned_width > texture.width:
            # Contra el borde derecho no cabe el bloque: se retrocede lo justo.
            x0 = max(((texture.width - aligned_width) // aligned) * aligned, 0)
            aligned_width = min(aligned_width, texture.width - x0)
            if (aligned_width * bpp) % 256:
                aligned_width = min(aligned, texture.width)
                x0 = max(texture.width - aligned_width, 0)
        data = self._queue.read_texture(
            {"texture": texture.native, "origin": (x0, y, 0)},
            {"offset": 0, "bytes_per_row": aligned_width * bpp},
            (aligned_width, height, 1),
        )
        # Igual que en `read_texture`: por aquí salen bytes hacia la CPU y C15
        # los tiene que ver. Se cuenta lo LEIDO, no lo devuelto: el recorte de
        # abajo tira parte, pero el trafico ya se pago.
        self.readback_bytes += len(data)
        dx = x - x0
        if dx == 0 and aligned_width == width:
            return memoryview(data)
        # Recorte sin numpy: la RHI es L0 y no depende del lenguaje de datos.
        row_bytes = aligned_width * bpp
        raw = bytes(data)
        trozos = [
            raw[f * row_bytes + dx * bpp : f * row_bytes + (dx + width) * bpp]
            for f in range(height)
        ]
        return memoryview(b"".join(trozos))

    def _read_backbuffer(self, region: tuple[int, int, int, int]):
        """Copia la superficie a CPU y la devuelve en RGBA. Solo desde `finish`.

        Devuelve `bytes` de `h × w × 4` en **RGBA**, reordenados desde el BGRA
        de la superficie. El reordenado lo hace la RHI y no el llamante porque
        es el tercero de los tres modos de fallo del subsistema 29: un test que
        compare el canal 0 contra el rojo esperado ve el azul, saca un número
        plausible y concluye lo que no es.

        La codificación sRGB **no** se deshace: la superficie es sRGB y quien
        compare contra valores lineales tiene que decidir cómo convertir, que es
        una decisión de la comparación y no del transporte.
        """
        x, y, w, h = region
        bpp = 4
        aligned = 256 // bpp  # 64 píxeles
        x0 = (x // aligned) * aligned
        aligned_width = ((x + w - x0 + aligned - 1) // aligned) * aligned
        surf_w = self._size[0]
        if x0 + aligned_width > surf_w:
            x0 = max(((surf_w - aligned_width) // aligned) * aligned, 0)
            aligned_width = min(aligned_width, surf_w - x0)
            if (aligned_width * bpp) % 256:
                aligned_width = min(aligned, surf_w)
                x0 = max(surf_w - aligned_width, 0)
        texture = self._canvas.get_current_texture()
        raw = bytes(
            self._queue.read_texture(
                {"texture": texture, "origin": (x0, y, 0)},
                {"offset": 0, "bytes_per_row": aligned_width * bpp},
                (aligned_width, h, 1),
            )
        )
        dx = x - x0
        row_bytes = aligned_width * bpp
        out = bytearray(w * h * bpp)
        bgra = "bgra" in str(self._format).lower()
        for f in range(h):
            base = f * row_bytes + dx * bpp
            dst = f * w * bpp
            chunk = raw[base : base + w * bpp]
            if bgra:
                # BGRA → RGBA. El swizzle va aquí, en L0, para que ningún
                # llamante pueda equivocarse de canal.
                out[dst : dst + w * bpp] = bytes(
                    chunk[i + 2] if i % 4 == 0 else chunk[i - 2] if i % 4 == 2 else chunk[i]
                    for i in range(w * bpp)
                )
            else:
                out[dst : dst + w * bpp] = chunk
        return bytes(out)

    @property
    def surface_size(self) -> tuple[int, int]:
        """Tamano actual de la superficie, en pixeles.

        Existe porque un overlay que dibuja en coordenadas de pantalla necesita
        saber cuando la ventana cambia de tamano. Sin esto, el HUD de la Fase 9
        se deformaba en silencio al redimensionar --framebuffer 1280x720 ->
        1370x749 con el uniforme clavado en 1280x720, o sea con RELACION DE
        ASPECTO distinta-- y la unica alternativa era leer `_size` desde L3.
        """
        return self._size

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
