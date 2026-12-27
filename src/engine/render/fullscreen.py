"""Pases de pantalla completa (L3).

**Dos piezas separadas, y la separación es la decisión de diseño.** El panel de
la Fase 8 la exigió con su razón: un raymarch es un pase **fuente** —no muestrea
nada, escribe una textura— y un upscale es un pase **transformación** —muestrea
la anterior con un sampler y escribe otro destino—. Es exactamente la forma que
tienen un tone mapping o un bloom. Escribir las dos como una sola pieza
«raymarch de pantalla completa» la dejaría inservible para el upscale, que es su
segundo caso de uso **dentro de la propia fase**.

Nada de esto necesita tocar `engine.runtime.engine`: `Frame.render_pass` no
tiene guarda de un-solo-pase-por-frame, el backbuffer se adquiere de forma
perezosa —así que un pase offscreen antes del de escena no fuerza su
adquisición— y hay 8 ranuras de timestamp. Verificado ejecutando el bucle real.
"""

from copy import copy
from typing import ClassVar

import numpy as np

from engine.rhi import (
    AddressMode,
    BindGroup,
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    ColorAttachment,
    DepthState,
    FilterMode,
    GraphicsContext,
    Pipeline,
    PipelineDesc,
    RenderPass,
    SamplerDesc,
    ShaderStage,
    Texture,
    TextureFormat,
    TextureSampleType,
    TextureUsage,
    TextureViewDesc,
)

# El triángulo que cubre la pantalla. Tres vértices y ningún vertex buffer: las
# posiciones salen de `vertex_index`, así que el pipeline se declara con
# `vertex_layouts=()` y el dibujo es `draw(3)`.
#
# Un triángulo y no dos (un quad): con dos triángulos, los quads de fragmentos
# que cruzan la diagonal se sombrean dos veces. Con uno, no hay diagonal.
VERTICES_PANTALLA_COMPLETA = 3

WGSL_VS_TRIANGULO = """
struct VSOut {
  @builtin(position) clip: vec4f,
  @location(0) uv: vec2f,
};

@vertex
fn vs(@builtin(vertex_index) i: u32) -> VSOut {
  // (-1,-1), (3,-1), (-1,3): cubre el cuadrado [-1,1]² con un solo triángulo.
  var pos = array<vec2f, 3>(vec2f(-1.0, -1.0), vec2f(3.0, -1.0), vec2f(-1.0, 3.0));
  var out: VSOut;
  out.clip = vec4f(pos[i], 0.0, 1.0);
  out.uv = pos[i];
  return out;
}
"""

# El fragment del upscale: muestrea la textura fuente y la escribe. `uv` viene en
# [-1,1] del triángulo, así que se remapea a [0,1] con la Y invertida (el origen
# de textura está arriba).
WGSL_FS_BLIT = """
@group(0) @binding(0) var source: texture_2d<f32>;
@group(0) @binding(1) var samp: sampler;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  return textureSample(source, samp, st);
}
"""


class FullscreenPass:
    """Pase **fuente**: dibuja un triángulo de pantalla completa con su shader.

    No muestrea nada por sí mismo; lo que lea sale de los bindings que le pase
    el llamante. Posee su pipeline y su bind group.
    """

    __slots__ = ("_bind_group", "_gfx", "_layout", "_pipeline", "label")

    def __init__(
        self,
        gfx: GraphicsContext,
        *,
        fragment_wgsl: str,
        bindings: tuple[Binding, ...],
        entries: tuple,
        color_format: TextureFormat,
        depth: DepthState | None = None,
        label: str = "fullscreen",
    ) -> None:
        self._gfx = gfx
        self.label = label
        self._layout = BindGroupLayoutDesc(bindings=bindings)
        self._pipeline: Pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=WGSL_VS_TRIANGULO + fragment_wgsl,
                # Sin vertex layouts: las posiciones salen de `vertex_index`.
                vertex_layouts=(),
                bind_layouts=(self._layout,),
                color_formats=(color_format,),
                depth=depth,
                label=label,
            )
        )
        self._bind_group: BindGroup = gfx.create_bind_group(self._layout, entries, label=label)

    def rebind(self, entries: tuple) -> None:
        """Rehace el bind group. Necesario cuando el target offscreen cambia de
        tamaño: la textura es otra y el grupo apunta a la anterior."""
        self._bind_group = self._gfx.create_bind_group(self._layout, entries, label=self.label)

    def draw(self, render_pass: RenderPass, *, group: int = 0) -> None:
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(group, self._bind_group)
        render_pass.draw(VERTICES_PANTALLA_COMPLETA)


class OffscreenTarget:
    """Textura de render a resolución propia, para dibujar a fracción.

    Existe porque `RenderPass` **no expone `set_viewport` ni `set_scissor`**: en
    esta RHI, render a fracción de resolución obliga sí o sí a textura offscreen
    más un segundo pase. No es una preferencia de diseño, es lo que hay.
    """

    __slots__ = ("_gfx", "format", "height", "label", "texture", "width")

    def __init__(
        self,
        gfx: GraphicsContext,
        *,
        width: int,
        height: int,
        format: TextureFormat = TextureFormat.RGBA8_UNORM,
        label: str = "offscreen",
    ) -> None:
        self._gfx = gfx
        self.format = format
        self.label = label
        self.width = 0
        self.height = 0
        self.texture: Texture | None = None
        self.resize(width, height)

    def resize(self, width: int, height: int) -> bool:
        """Devuelve `True` si la textura se recreó (el llamante debe re-bindear)."""
        width = max(int(width), 1)
        height = max(int(height), 1)
        if width == self.width and height == self.height and self.texture is not None:
            return False
        self.texture = self._gfx.create_texture(
            width=width,
            height=height,
            format=self.format,
            # COPY_SRC porque el criterio de corrección de la Fase 8 lee el
            # fotograma con `read_texture` **antes del upscale**: medir sobre la
            # imagen escalada mete el antialiasing del blit dentro del número.
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            label=f"{self.label}-{width}x{height}",
        )
        self.width = width
        self.height = height
        return True

    def attachment(self, *, clear: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)):
        return ColorAttachment(target=self.texture, clear_value=clear)

    #: Formato de textura → dtype de numpy con el que se lee de vuelta.
    _DTYPES: ClassVar[dict] = {
        TextureFormat.RGBA8_UNORM: np.uint8,
        TextureFormat.RGBA8_UNORM_SRGB: np.uint8,
        TextureFormat.BGRA8_UNORM: np.uint8,
        TextureFormat.BGRA8_UNORM_SRGB: np.uint8,
        TextureFormat.RGBA16_FLOAT: np.float16,
        TextureFormat.RGBA32_FLOAT: np.float32,
        TextureFormat.R32_UINT: np.uint32,
    }

    def read(self) -> np.ndarray:
        """El fotograma como `(height, width, canales)`, con el dtype del formato.

        Clavaba `uint8`. Sobre un target RGBA16_FLOAT eso no daba un número
        malo: daba `ValueError` al reinterpretar 7.372.800 bytes como
        (720,1280,4) — o sea que el camino HDR del subsistema 8 no era legible
        y su criterio no se podía ni ejecutar.
        """
        dtype = self._DTYPES.get(self.format)
        if dtype is None:
            raise ValueError(f"read() no sabe interpretar {self.format.name}")
        channels = self.format.bytes_per_block // np.dtype(dtype).itemsize
        data = self._gfx.read_texture(self.texture)
        return np.frombuffer(data, dtype=dtype).reshape(self.height, self.width, channels)


class Upscale:
    """Pase **transformación**: muestrea un `OffscreenTarget` y lo escribe.

    Es la segunda pieza, y la que demuestra que la API de `FullscreenPass`
    sobrevive a un caso de uso distinto del que la motivó. Un tone mapping o un
    bloom tienen exactamente esta forma.
    """

    __slots__ = ("_pass", "_sampler", "_source")

    def __init__(
        self,
        gfx: GraphicsContext,
        source: OffscreenTarget,
        *,
        color_format: TextureFormat,
        depth: DepthState | None = None,
        filtro: FilterMode = FilterMode.LINEAR,
        label: str = "upscale",
    ) -> None:
        # `RGBA32_FLOAT` no es filtrable en WebGPU: el sampler tiene que ser
        # NEAREST y el layout declararlo, o wgpu rechaza el bind group con un
        # mensaje sobre el binding que no menciona el formato.
        filtrable = source.format is not TextureFormat.RGBA32_FLOAT
        if not filtrable:
            filtro = FilterMode.NEAREST
        self._source = source
        self._sampler = gfx.create_sampler(
            SamplerDesc(
                filter=filtro,
                mip_filter=filtro,
                # CLAMP y no REPEAT: con REPEAT, el filtrado del borde muestrea
                # el lado opuesto de la imagen y mete una franja del cielo dentro
                # de la sombra, justo donde el criterio A mide.
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
            )
        )
        self._pass = FullscreenPass(
            gfx,
            fragment_wgsl=WGSL_FS_BLIT,
            bindings=(
                Binding(
                    slot=0,
                    type=BindingType.TEXTURE_2D,
                    visibility=ShaderStage.FRAGMENT,
                    sample_type=(
                        TextureSampleType.FLOAT
                        if filtrable
                        else TextureSampleType.UNFILTERABLE_FLOAT
                    ),
                ),
                Binding(
                    slot=1,
                    type=(BindingType.SAMPLER if filtrable else BindingType.SAMPLER_NON_FILTERING),
                    visibility=ShaderStage.FRAGMENT,
                ),
            ),
            entries=(
                (source.texture, TextureViewDesc()),
                self._sampler,
            ),
            color_format=color_format,
            depth=depth,
            label=label,
        )

    def resync(self) -> None:
        """Re-bindea tras un redimensionado del origen."""
        self._pass.rebind(((self._source.texture, TextureViewDesc()), self._sampler))

    @property
    def source(self) -> OffscreenTarget:
        return self._source

    def rebind_source(self, source: OffscreenTarget) -> None:
        """Apunta a OTRA textura del mismo formato.

        Lo pide el ping-pong del acumulador: su `target` alterna entre dos
        texturas y quien capture una al construir se queda mirando la que toca
        los frames pares. Medido sobre la previsualización: RMSE contra el
        acumulado vigente del **105,9 %** a una muestra, 14,3 % a tres y 0,54 %
        a 65 — un parpadeo que no lanza nada (hallazgo 8 de la revisión).

        El formato tiene que coincidir: el layout declara el `sample_type` y el
        tipo de sampler, y cambiarlo exigiría otro pipeline.
        """
        if source.format is not self._source.format:
            raise ValueError(
                f"rebind_source de {self._source.format} a {source.format}: el "
                f"layout declara el tipo de muestreo y no se puede cambiar"
            )
        # Si falla la creación del enlace, el dibujo y la fuente declarada
        # deben seguir apuntando a la misma textura anterior.
        self._pass.rebind(((source.texture, TextureViewDesc()), self._sampler))
        self._source = source

    def with_source(self, source: OffscreenTarget) -> Upscale:
        """Preparar otro enlace sin alterar el pase vigente durante un cambio de tamaño.

        El programa, el dispositivo y el muestreador se comparten. Cada pase
        mantiene su propia referencia al grupo de enlace y a la fuente.
        """
        candidate = copy(self)
        candidate._pass = copy(self._pass)
        candidate.rebind_source(source)
        return candidate

    def draw(self, render_pass: RenderPass) -> None:
        self._pass.draw(render_pass)
