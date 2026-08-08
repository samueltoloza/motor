"""Acumulación temporal con jitter subpíxel (L3).

Un raymarcher de agujero negro tiene dos cosas que **ningún filtro arregla**: el
anillo de fotones, que es una línea de menos de un píxel de ancho, y el borde
del disco, que es una discontinuidad de varios órdenes de magnitud en radiancia.
Con una muestra por píxel eso no es ruido: es escalera, y se ve.

La solución barata es supermuestrear en el tiempo. Cada frame se desplaza el
plano de imagen **una fracción de píxel** y se promedia con lo acumulado. A
cámara quieta converge a un supermuestreo de N muestras sin costar más por
frame; a cámara en movimiento, la media móvil se comporta como un filtro
temporal y el desenfoque es el precio declarado.

Dos decisiones:

- **La secuencia de jitter es de Halton (2, 3)**, no aleatoria. Una secuencia de
  baja discrepancia cubre el píxel de forma uniforme desde las primeras
  muestras; con ruido blanco, 16 muestras dejan huecos y grumos y la imagen
  converge más despacio de lo que el ojo tolera.
- **El acumulador es RGBA32_FLOAT**, no F16. Con 16 bits, sumar 256 muestras de
  un disco cuya radiancia pasa de 40 pierde los últimos bits en cada suma: el
  escalón relativo de F16 es ~10⁻³ y a 256 muestras el error se acumula justo en
  las zonas brillantes, que son las que se están intentando limpiar.
"""

import numpy as np

from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.render.fullscreen import FullscreenPass, OffscreenTarget
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage
from engine.rhi import (
    AddressMode,
    Binding,
    BindingType,
    BufferUsage,
    FilterMode,
    Frame,
    RenderPass,
    SamplerDesc,
    ShaderStage,
    TextureFormat,
    TextureSampleType,
    TextureViewDesc,
)


def sample_type_de(formato: TextureFormat) -> TextureSampleType:
    """`RGBA32_FLOAT` **no es filtrable** en WebGPU, y el layout lo hornea.

    Declararlo como `FLOAT` no da un filtrado peor: hace que wgpu rechace el
    bind group con un mensaje sobre el binding, no sobre el formato.
    """
    if formato is TextureFormat.RGBA32_FLOAT:
        return TextureSampleType.UNFILTERABLE_FLOAT
    return TextureSampleType.FLOAT


WGSL_ACUMULA = """
struct Acc {
  peso: f32,   // 1/(n+1): media incremental exacta, no exponencial
  pad0: f32,
  pad1: f32,
  pad2: f32,
}
@group(0) @binding(0) var<uniform> acc: Acc;
@group(0) @binding(1) var muestra: texture_2d<f32>;
@group(0) @binding(2) var previa: texture_2d<f32>;
@group(0) @binding(3) var muestreador: sampler;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  let nueva = textureSample(muestra, muestreador, st).rgb;
  let vieja = textureSample(previa, muestreador, st).rgb;
  // Media incremental: acc = vieja + (nueva - vieja)/n. Es la media aritmética
  // EXACTA de las n muestras, no un filtro exponencial que nunca converge y
  // deja un rastro permanente de las primeras.
  return vec4f(mix(vieja, nueva, acc.peso), 1.0);
}
"""


def halton(indice: int, base: int) -> float:
    """Secuencia de baja discrepancia. `indice` empieza en 1."""
    resultado, f, i = 0.0, 1.0 / base, indice
    while i > 0:
        resultado += f * (i % base)
        i //= base
        f /= base
    return resultado


def jitter_halton(indice: int) -> tuple[float, float]:
    """Desplazamiento subpíxel en `[-0,5, +0,5]²` para la muestra `indice`."""
    return halton(indice + 1, 2) - 0.5, halton(indice + 1, 3) - 0.5


class AccumulateFeature(RenderFeature):
    """Promedia el target de una feature fuente sobre N frames. PRE-ESCENA.

    Va **después** de la fuente en el registro, que es lo que garantiza que el
    frame que acumula es el que se acaba de dibujar y no el anterior.
    """

    stage = RenderStage.PRE_SCENE
    pass_label = "acumulador"

    __slots__ = (
        "_binds",
        "_destino",
        "_gfx",
        "_layout",
        "_muestreador",
        "_params",
        "_pass",
        "_source",
        "_ub",
        "destinos",
        "muestras",
    )

    def __init__(self, gfx, source, *, label: str = "acumulador") -> None:
        self._gfx = gfx
        self._source = source
        self.pass_label = label
        self.muestras = 0
        objetivo = source.target
        # Ping-pong: se escribe en uno y se lee del otro. Sin dos texturas, el
        # pase leería y escribiría la misma, que WebGPU prohíbe con razón.
        self.destinos = [
            OffscreenTarget(
                gfx,
                width=objetivo.width,
                height=objetivo.height,
                format=TextureFormat.RGBA32_FLOAT,
                label=f"{label}-{i}",
            )
            for i in range(2)
        ]
        self._params = np.zeros(4, dtype=np.float32)
        self._ub = gfx.create_buffer(
            size=self._params.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label=f"{label}-ub",
        )
        self._muestreador = gfx.create_sampler(
            SamplerDesc(
                # NEAREST: el acumulador trabaja téxel a téxel. Interpolar aquí
                # emborronaría la muestra nueva antes de promediarla, que es
                # justo lo contrario de lo que se busca.
                filter=FilterMode.NEAREST,
                mip_filter=FilterMode.NEAREST,
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
            )
        )
        self._layout = None
        self._pass = None
        self._binds: list = []

    @property
    def target(self) -> OffscreenTarget:
        """El acumulado **vigente**: el que se acaba de escribir.

        El pase escribe en `destinos[(n+1) % 2]` con `n` **antes** de
        incrementar, así que después de incrementar el vigente es
        `destinos[muestras % 2]`. La primera versión repetía la fórmula del pase
        sin descontar el incremento y devolvía el búfer anterior: con muchas
        muestras los dos son casi iguales y no se notaba —4, 16 y 64 spp daban
        números creíbles—, pero **a 1 spp devolvía el búfer vacío**, con un RMSE
        del 421 % contra la referencia. Lo cazó medir la convergencia, no mirar
        la imagen.
        """
        return self.destinos[self.muestras % 2]

    def own_destination(self, width: int, height: int) -> RenderDestination:
        objetivo = self.destinos[0]
        return RenderDestination(
            color_formats=(objetivo.format,),
            depth=None,
            width=objetivo.width,
            height=objetivo.height,
        )

    def build(self, world: World, destination: RenderDestination) -> None:
        bindings = (
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            Binding(
                slot=1,
                type=BindingType.TEXTURE_2D,
                visibility=ShaderStage.FRAGMENT,
                sample_type=sample_type_de(self._source.target.format),
            ),
            Binding(
                slot=2,
                type=BindingType.TEXTURE_2D,
                visibility=ShaderStage.FRAGMENT,
                sample_type=sample_type_de(self.destinos[0].format),
            ),
            Binding(
                slot=3,
                # NON_FILTERING: con un sampler «de filtrado» contra una textura
                # no filtrable, wgpu rechaza el PIPELINE aunque el sampler sea
                # NEAREST. El eje es del layout, no del objeto.
                type=BindingType.SAMPLER_NON_FILTERING,
                visibility=ShaderStage.FRAGMENT,
            ),
        )
        self._pass = FullscreenPass(
            self._gfx,
            fragment_wgsl=WGSL_ACUMULA,
            bindings=bindings,
            entries=self._entradas(0),
            color_format=destination.color_format,
            label=self.pass_label,
        )
        # Los dos repartos posibles del ping-pong, creados una vez: rehacer un
        # bind group por frame cuesta 25,7 µs y aquí se sabe de antemano que
        # solo hay dos.
        self._binds = [self._entradas(0), self._entradas(1)]

    def _entradas(self, indice: int) -> tuple:
        return (
            self._ub,
            (self._source.target.texture, TextureViewDesc()),
            (self.destinos[indice].texture, TextureViewDesc()),
            self._muestreador,
        )

    def resize(self, width: int, height: int) -> None:
        """La fuente se redimensionó: hay que rehacer destinos y bind groups.

        Sin esto **no salta nada**: las texturas viejas siguen vivas por
        refcount, el bind group sigue siendo válido y la imagen se queda
        congelada al tamaño anterior — con `reiniciar()` sin efecto, porque el
        problema no es la cuenta de muestras sino a qué textura apunta el grupo
        (hallazgo 7 de la revisión).

        Las medidas del destino salen de la **fuente**, no de los argumentos: el
        raymarcher dibuja a una fracción del framebuffer, y copiar aquí el
        tamaño de la ventana acumularía sobre un lienzo del tamaño que no es.
        """
        objetivo = self._source.target
        if objetivo.width == self.destinos[0].width and objetivo.height == self.destinos[0].height:
            return
        self.destinos = [
            OffscreenTarget(
                self._gfx,
                width=objetivo.width,
                height=objetivo.height,
                format=TextureFormat.RGBA32_FLOAT,
                label=f"{self.pass_label}-{i}",
            )
            for i in range(2)
        ]
        self._binds = [self._entradas(0), self._entradas(1)]
        if self._pass is not None:
            self._pass.rebind(self._binds[0])
        # Lo acumulado era de otro tamaño: promediar encima mezclaría dos
        # imágenes distintas y el rastro duraría hasta la siguiente parada.
        self.reiniciar()

    def reiniciar(self) -> None:
        """Empieza otra acumulación. Se llama al mover la cámara.

        Sin esto, una cámara que se mueve promedia posiciones distintas y deja
        un rastro. Con esto, el movimiento cuesta nitidez —vuelve a una muestra
        por píxel— y la recupera al parar, que es el compromiso declarado.
        """
        self.muestras = 0

    def extract(self, frame: Frame) -> int:
        # Media incremental exacta: peso = 1/(n+1).
        self._params[0] = 1.0 / float(self.muestras + 1)
        self._gfx.write_buffer(self._ub, self._params)
        return int(self._params.nbytes)

    def pass_target(self, frame: Frame) -> DeclaredPass:
        destino = self.destinos[(self.muestras + 1) % 2]
        return DeclaredPass(
            label=self.pass_label, colors=(destino.attachment(clear=(0.0, 0.0, 0.0, 1.0)),)
        )

    def render(self, render_pass: RenderPass) -> None:
        # Se lee del OTRO: el que no se está escribiendo.
        self._pass.rebind(self._binds[self.muestras % 2])
        self._pass.draw(render_pass)
        self.muestras += 1


__all__ = ["WGSL_ACUMULA", "AccumulateFeature", "halton", "jitter_halton"]
