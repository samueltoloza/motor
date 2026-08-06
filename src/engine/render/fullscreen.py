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
@group(0) @binding(0) var origen: texture_2d<f32>;
@group(0) @binding(1) var muestreador: sampler;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  return textureSample(origen, muestreador, st);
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

    def draw(self, render_pass: RenderPass, *, grupo: int = 0) -> None:
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(grupo, self._bind_group)
        render_pass.draw(VERTICES_PANTALLA_COMPLETA)


class OffscreenTarget:
    """Textura de render a resolución propia, para dibujar a fracción.

    Existe porque `RenderPass` **no expone `set_viewport` ni `set_scissor`**: en
    esta RHI, render a fracción de resolución obliga sí o sí a textura offscreen
    más un segundo pase. No es una preferencia de diseño, es lo que hay.
    """

    __slots__ = ("_gfx", "alto", "ancho", "formato", "label", "textura")

    def __init__(
        self,
        gfx: GraphicsContext,
        *,
        ancho: int,
        alto: int,
        formato: TextureFormat = TextureFormat.RGBA8_UNORM,
        label: str = "offscreen",
    ) -> None:
        self._gfx = gfx
        self.formato = formato
        self.label = label
        self.ancho = 0
        self.alto = 0
        self.textura: Texture | None = None
        self.redimensionar(ancho, alto)

    def redimensionar(self, ancho: int, alto: int) -> bool:
        """Devuelve `True` si la textura se recreó (el llamante debe re-bindear)."""
        ancho = max(int(ancho), 1)
        alto = max(int(alto), 1)
        if ancho == self.ancho and alto == self.alto and self.textura is not None:
            return False
        self.textura = self._gfx.create_texture(
            width=ancho,
            height=alto,
            format=self.formato,
            # COPY_SRC porque el criterio de corrección de la Fase 8 lee el
            # fotograma con `read_texture` **antes del upscale**: medir sobre la
            # imagen escalada mete el antialiasing del blit dentro del número.
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            label=f"{self.label}-{ancho}x{alto}",
        )
        self.ancho = ancho
        self.alto = alto
        return True

    def attachment(self, *, clear: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)):
        return ColorAttachment(target=self.textura, clear_value=clear)

    def leer(self) -> np.ndarray:
        """El fotograma como `(alto, ancho, 4)` uint8. Para los criterios."""
        datos = self._gfx.read_texture(self.textura)
        return np.frombuffer(datos, dtype=np.uint8).reshape(self.alto, self.ancho, 4)


class Upscale:
    """Pase **transformación**: muestrea un `OffscreenTarget` y lo escribe.

    Es la segunda pieza, y la que demuestra que la API de `FullscreenPass`
    sobrevive a un caso de uso distinto del que la motivó. Un tone mapping o un
    bloom tienen exactamente esta forma.
    """

    __slots__ = ("_muestreador", "_origen", "_pase")

    def __init__(
        self,
        gfx: GraphicsContext,
        origen: OffscreenTarget,
        *,
        color_format: TextureFormat,
        depth: DepthState | None = None,
        filtro: FilterMode = FilterMode.LINEAR,
        label: str = "upscale",
    ) -> None:
        self._origen = origen
        self._muestreador = gfx.create_sampler(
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
        self._pase = FullscreenPass(
            gfx,
            fragment_wgsl=WGSL_FS_BLIT,
            bindings=(
                Binding(slot=0, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
                Binding(slot=1, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
            ),
            entries=(
                (origen.textura, TextureViewDesc()),
                self._muestreador,
            ),
            color_format=color_format,
            depth=depth,
            label=label,
        )

    def resincronizar(self) -> None:
        """Re-bindea tras un redimensionado del origen."""
        self._pase.rebind(((self._origen.textura, TextureViewDesc()), self._muestreador))

    def draw(self, render_pass: RenderPass) -> None:
        self._pase.draw(render_pass)
