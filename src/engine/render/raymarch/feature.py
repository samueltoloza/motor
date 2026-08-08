"""Raymarcher del motor (L3) — subsistema 9 de la Fase 10.

Lo que aquí vive es **la máquina**, no la física: un target offscreen a
resolución propia, un pase de pantalla completa que lo llena, y un upscale que
lo lleva a la escena. La ecuación la trae quien lo use, en su WGSL y con su
empaquetado de uniforme.

Esa frontera es el criterio C9, y no es retórica: el panel demostró que la
primera mitad del criterio original —«Gargantua corre sobre features del
motor»— **ya estaba cumplida sin escribir una línea**, porque `FullscreenPass`
y `Upscale` ya estaban exportados desde la Fase 8. Lo que faltaba, y es lo que
distingue una generalización de un renombrado, es que **un segundo raymarcher
con otra ODE y otro empaquetado quepa sin tocar este módulo**.

Dos features y no una, y aquí sí se nota el subsistema 0. Antes, el raymarch
abría su propio pase **dentro de `extract()`** —con el docstring del ABC
diciendo que `extract` solo sube datos— porque no había etapas donde ponerlo.
Ahora:

- `RaymarchFeature` es **PRE-ESCENA**: declara su pase, se mide con su propia
  etiqueta y el Engine lo abre en el sitio que le corresponde.
- `RaymarchBlit` es de **ESCENA** (o POST): dibuja el resultado.
"""

import numpy as np

from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.render.fullscreen import FullscreenPass, OffscreenTarget, Upscale
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage
from engine.rhi import (
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    DepthState,
    Frame,
    RenderPass,
    ShaderStage,
    TextureFormat,
)


class RaymarchFeature(RenderFeature):
    """Un raymarch de pantalla completa sobre un target a fracción de resolución.

    ``uniform`` es un array de numpy **del llamante**: la feature lo sube tal
    cual y no sabe qué hay dentro. Es lo que permite que dos raymarchers con
    empaquetados distintos compartan esta pieza sin que ninguno de los dos tenga
    que ceder su layout.

    El target va en `RGBA8_UNORM_SRGB` por omisión, y eso es un número medido:
    con un target lineal y gamma aplicada a mano, la cadena la aplicaba **dos
    veces** —el suelo del cielo salía a ~90/255 en vez de ~25— y no se vio hasta
    comparar contra el valor esperado del formato. Con el target en sRGB el
    hardware codifica una vez al escribir y decodifica al muestrear.
    """

    stage = RenderStage.PRE_SCENE

    __slots__ = (
        "_gfx",
        "_pass",
        "_target",
        "_ub",
        "_wgsl",
        "clear",
        "fraction",
        "height",
        "pass_label",
        "uniform",
        "width",
    )

    def __init__(
        self,
        gfx,
        *,
        fragment_wgsl: str,
        uniform: np.ndarray,
        width: int,
        height: int,
        fraction: float = 1.0,
        format: TextureFormat = TextureFormat.RGBA8_UNORM_SRGB,
        label: str = "raymarch",
        clear: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0),
    ) -> None:
        if uniform.dtype != np.float32:
            raise ValueError(f"el uniforme debe ser float32 y es {uniform.dtype}")
        self._gfx = gfx
        self._wgsl = fragment_wgsl
        self.uniform = uniform
        self.width = int(width)
        self.height = int(height)
        self.fraction = float(fraction)
        self.pass_label = label
        self.clear = clear
        self._target = OffscreenTarget(
            gfx,
            width=max(int(self.width * self.fraction), 1),
            height=max(int(self.height * self.fraction), 1),
            format=format,
            label=label,
        )
        self._ub = gfx.create_buffer(
            size=int(uniform.nbytes),
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label=f"{label}-ub",
        )
        self._pass: FullscreenPass | None = None

    @property
    def target(self) -> OffscreenTarget:
        """El fotograma nativo, **antes** del upscale. Donde miden los criterios:
        medir sobre la imagen escalada mete el antialiasing del blit dentro del
        número."""
        return self._target

    def own_destination(self, width: int, height: int) -> RenderDestination:
        return RenderDestination(
            color_formats=(self._target.format,),
            depth=None,  # un raymarch no testea profundidad contra nada
            width=self._target.width,
            height=self._target.height,
        )

    def build(self, world: World, destination: RenderDestination) -> None:
        self._pass = FullscreenPass(
            self._gfx,
            fragment_wgsl=self._wgsl,
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            ),
            entries=(self._ub,),
            color_format=destination.color_format,
            label=self.pass_label,
        )

    def resize(self, width: int, height: int) -> None:
        self.width, self.height = int(width), int(height)
        self._target.resize(
            max(int(self.width * self.fraction), 1), max(int(self.height * self.fraction), 1)
        )

    def extract(self, frame: Frame) -> int:
        """Solo sube el uniforme. **Ya no abre pases**, que es lo que el
        contrato del ABC decía y la implementación de la Fase 8 no cumplía."""
        self._gfx.write_buffer(self._ub, self.uniform)
        return int(self.uniform.nbytes)

    def pass_target(self, frame: Frame) -> DeclaredPass:
        return DeclaredPass(
            label=self.pass_label, colors=(self._target.attachment(clear=self.clear),)
        )

    def render(self, render_pass: RenderPass) -> None:
        self._pass.draw(render_pass)


class RaymarchBlit(RenderFeature):
    """Lleva el resultado del raymarch al pase de escena. Etapa ESCENA.

    Existe separada porque las dos mitades ocurren en etapas distintas, y desde
    el subsistema 0 eso se declara en vez de resolverse abriendo pases a
    escondidas dentro de `extract()`.
    """

    stage = RenderStage.SCENE

    __slots__ = ("_gfx", "_source", "_upscale", "_with_depth")

    def __init__(self, gfx, source: RaymarchFeature, *, with_depth: bool = True) -> None:
        self._gfx = gfx
        self._source = source
        self._with_depth = with_depth
        self._upscale: Upscale | None = None

    def build(self, world: World, destination: RenderDestination) -> None:
        # El pase de escena trae profundidad y el upscale la comparte, así que
        # el pipeline tiene que declararla aunque no la use: ALWAYS + no
        # escribe. Sin declararla, wgpu rechaza el pipeline contra el pase.
        depth = (
            DepthState(compare=CompareFunction.ALWAYS, write=False)
            if (self._with_depth and destination.depth is not None)
            else None
        )
        self._upscale = Upscale(
            self._gfx,
            self._source.target,
            color_format=destination.color_format,
            depth=depth,
            label="raymarch-upscale",
        )

    def resize(self, width: int, height: int) -> None:
        if self._upscale is not None:
            self._upscale.resync()

    def extract(self, frame: Frame) -> int:
        return 0

    def render(self, render_pass: RenderPass) -> None:
        # La fuente puede **cambiar de textura entre frames**: el acumulador
        # hace ping-pong entre dos destinos, y capturarla al construir dejaba el
        # blit clavado en `destinos[0]`, mostrando solo los frames pares
        # (hallazgo 8 de la revisión).
        #
        # Va aquí y **no en `extract`**: el acumulador es PRE-ESCENA y escribe su
        # muestra durante su propio pase, así que en `extract` —que corre antes
        # de abrir ningún pase— `target` todavía apunta a la muestra ANTERIOR.
        # Bindear ahí cambia un parpadeo por otro. Crear un bind group no es una
        # operación del codificador, así que hacerlo con el pase abierto es
        # legal; solo hay que hacerlo antes del `draw`.
        #
        # Se compara por identidad y solo se rebindea cuando de verdad cambia:
        # rehacer el grupo cuesta 25,7 µs y aquí casi siempre es el mismo objeto.
        vigente = self._source.target
        if vigente is not self._upscale.source:
            self._upscale.rebind_source(vigente)
        self._upscale.draw(render_pass)


__all__ = ["RaymarchBlit", "RaymarchFeature"]
