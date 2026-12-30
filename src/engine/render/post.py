"""Post-proceso y camino HDR (L3) — subsistema 8 de la Fase 10.

Es la etapa POST que el subsistema 0 abrió: la escena se dibuja en un target
RGBA16_FLOAT, donde un valor puede valer 4,0 sin saturar, y este pase la lleva
al backbuffer aplicando **una curva declarada**.

Dos decisiones, y las dos las paga la Fase 8 si se equivocan:

1. **La curva es analítica y está escrita**, no «lo que se veía bien». El
   criterio C8 compara la salida contra esa fórmula en float64 dentro del 0,5 %;
   una curva ajustada a ojo no se puede comparar contra nada.
2. **La codificación gamma la hace el hardware si el destino es sRGB, y el
   shader si no.** Nunca los dos. La Fase 8 pagó una doble gamma real —el suelo
   del cielo a ~90/255 en vez de ~25— y no se vio hasta comparar contra el valor
   esperado del formato. Aquí el shader se genera **desde el formato del
   destino**, así que la decisión no depende de que alguien se acuerde.
"""

import numpy as np

from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.render.fullscreen import FullscreenPass
from engine.render.passes import RenderDestination, RenderStage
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
    TextureViewDesc,
)

#: Formatos que valen como origen de escena. Un tone mapping sobre un target de
#: 8 bits no es post-proceso: los valores por encima de 1,0 ya se perdieron al
#: escribirlos, así que la curva recibe algo que ya está saturado.
HDR_FORMATS = (TextureFormat.RGBA16_FLOAT,)

#: Formatos cuyo *hardware* codifica sRGB al escribir. Si el destino es uno de
#: estos, el shader **no** debe codificar.
SRGB_FORMATS = (
    TextureFormat.BGRA8_UNORM_SRGB,
    TextureFormat.RGBA8_UNORM_SRGB,
)

#: Los únicos destinos en los que codifica el shader: 8 bits **sin** sRGB de
#: hardware. La regla no es «todo lo que no sea sRGB»: un destino en coma
#: flotante es escena-referido y codificarlo sería aplicar la transferencia a un
#: dato que todavía no es una imagen — el mismo error de la doble gamma, solo
#: que en el otro extremo de la cadena.
LINEAR_8BIT_FORMATS = (
    TextureFormat.BGRA8_UNORM,
    TextureFormat.RGBA8_UNORM,
)


def needs_manual_encode(fmt: TextureFormat) -> bool:
    """¿Tiene que codificar el shader? Una sola función, un solo sitio."""
    return fmt in LINEAR_8BIT_FORMATS


DEFAULT_WHITE = 4.0
DEFAULT_EXPOSURE = 1.0

#: Las dos curvas declaradas. **Cada una con su referencia analítica**, porque
#: el criterio C8 compara contra la fórmula y no contra una imagen: una curva
#: sin referencia cerrada no se puede verificar, solo admirar.
CURVA_REINHARD = "reinhard"
CURVA_ACES = "aces"
CURVAS = (CURVA_REINHARD, CURVA_ACES)


def tonemap_reference(
    x: np.ndarray, *, exposure: float = DEFAULT_EXPOSURE, white: float = DEFAULT_WHITE
) -> np.ndarray:
    """La curva declarada, en float64. **Esta es la referencia del criterio C8.**

    Reinhard extendido con punto blanco:

        y = e·x · (1 + e·x / W²) / (1 + e·x)

    Propiedades que la hacen comparable, y por las que se elige esta y no una
    ajustada a ojo: `y(0) = 0` exacto, `y(W) = 1` exacto, monótona creciente, y
    forma cerrada — o sea que «la curva aplicada coincide con la analítica» es
    una pregunta con respuesta numérica y no una opinión sobre el aspecto.

    Se satura en 1,0 por arriba: por encima del punto blanco no hay más rango
    que dar, y dejarlo pasar en F16 escondería el desbordamiento hasta el
    momento de escribir en 8 bits.
    """
    e = np.asarray(x, dtype=np.float64) * float(exposure)
    y = e * (1.0 + e / (float(white) ** 2)) / (1.0 + e)
    return np.clip(y, 0.0, 1.0)


def aces_reference(x: np.ndarray, *, exposure: float = DEFAULT_EXPOSURE, **_) -> np.ndarray:
    """Ajuste de Narkowicz a la curva RRT+ODT de ACES. Forma cerrada:

        y = (x(2,51x + 0,03)) / (x(2,43x + 0,59) + 0,14)

    Se ofrece **además** de Reinhard y no en su lugar. Las dos son verificables
    —las dos son racionales y monótonas— y se diferencian en lo que el ojo nota:
    ACES comprime los altos con un hombro y satura hacia el blanco en vez de
    hacia el color del canal que primero se clava, que es lo que hace que un
    disco de acreción a radiancia 40 se vea **caliente** en vez de rosa plano.

    No tiene punto blanco: el hombro es asintótico, así que `white` se ignora y
    se dice aquí en vez de fingir que el parámetro hace algo.
    """
    v = np.clip(np.asarray(x, dtype=np.float64) * float(exposure), 0.0, None)
    y = (v * (2.51 * v + 0.03)) / (v * (2.43 * v + 0.59) + 0.14)
    return np.clip(y, 0.0, 1.0)


def reference_for(curva: str):
    """La referencia analítica de la curva. Lanza si la curva no existe."""
    if curva == CURVA_REINHARD:
        return tonemap_reference
    if curva == CURVA_ACES:
        return aces_reference
    raise ValueError(f"curva {curva!r} desconocida; hay {CURVAS}")


def srgb_encode(linear: np.ndarray) -> np.ndarray:
    """La transferencia sRGB, para comparar contra lo que escribe el hardware."""
    c = np.clip(np.asarray(linear, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)


WGSL_CURVAS = {
    CURVA_REINHARD: """
fn tonemap_curve(c: vec3f) -> vec3f {
  // Reinhard extendido: y = x(1 + x/W²)/(1 + x), con x = exposición·color.
  let x = max(c * tm.exposure, vec3f(0.0));
  let w2 = tm.white * tm.white;
  return clamp(x * (vec3f(1.0) + x / w2) / (vec3f(1.0) + x), vec3f(0.0), vec3f(1.0));
}
""",
    CURVA_ACES: """
fn tonemap_curve(c: vec3f) -> vec3f {
  // Ajuste de Narkowicz a ACES. `white` no interviene: el hombro es asintótico.
  let x = max(c * tm.exposure, vec3f(0.0));
  let y = (x * (2.51 * x + vec3f(0.03))) / (x * (2.43 * x + vec3f(0.59)) + vec3f(0.14));
  return clamp(y, vec3f(0.0), vec3f(1.0));
}
""",
}


def tonemap_wgsl(
    *,
    encode_srgb: bool,
    group: int = 0,
    binding: int = 0,
    curva: str = CURVA_REINHARD,
    dither: bool = False,
    with_bloom: bool = False,
) -> str:
    """El fragment del tone mapping, generado desde el formato del destino.

    ``encode_srgb`` **no es una opción de gusto**: es `True` si y solo si el
    destino NO codifica por hardware. Generarlo aquí en vez de dejarlo como
    parámetro suelto es lo que hace imposible la doble gamma por descuido.
    """
    codificacion = (
        """
  // El destino es lineal: la transferencia la aplica el shader, una vez.
  let out = select(12.92 * y, 1.055 * pow(y, vec3f(1.0 / 2.4)) - 0.055, y > vec3f(0.0031308));
"""
        if encode_srgb
        else """
  // El destino es sRGB: **el hardware codifica al escribir**. Si el shader
  // codificara aquí, serían dos veces — el defecto real de la Fase 8, que dejó
  // el suelo del cielo a ~90/255 en vez de ~25.
  let out = y;
"""
    )
    if curva not in WGSL_CURVAS:
        raise ValueError(f"curva {curva!r} desconocida; hay {CURVAS}")
    curva_wgsl = WGSL_CURVAS[curva].replace("{", "{{").replace("}", "}}")
    # DITHER. Un degradado de cielo en 8 bits tiene 256 escalones y el ojo ve
    # las bandas: es el defecto más visible que queda tras un tone mapping
    # correcto. Medio LSB de ruido ordenado los rompe sin ensuciar la imagen —el
    # ruido es de 1/512, por debajo del propio escalón de cuantización.
    ruido = (
        """
  let rejilla = vec2f(floor(in.clip.x), floor(in.clip.y));
  let n = fract(sin(dot(rejilla, vec2f(12.9898, 78.233))) * 43758.5453) - 0.5;
  let out2 = out + vec3f(n / 512.0);
"""
        if dither
        else ""
    )
    salida = "out2" if dither else "out"
    bloom_decl = (
        f"@group({group}) @binding({binding + 3}) var bloom_source: texture_2d<f32>;\n"
        if with_bloom
        else ""
    )
    bloom_add = (
        "  let hdr_final = hdr + textureSample(bloom_source, hdr_sampler, st).rgb * tm.bloom;\n"
        if with_bloom
        else "  let hdr_final = hdr;\n"
    )
    return f"""
struct Tonemap {{
  exposure: f32,
  white: f32,
  bloom: f32,
  pad1: f32,
}}
@group({group}) @binding({binding}) var<uniform> tm: Tonemap;
@group({group}) @binding({binding + 1}) var hdr_source: texture_2d<f32>;
@group({group}) @binding({binding + 2}) var hdr_sampler: sampler;
{bloom_decl}
{curva_wgsl}
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {{
  let st = vec2f(in.uv.x * 0.5 + 0.5, 0.5 - in.uv.y * 0.5);
  let hdr = textureSample(hdr_source, hdr_sampler, st).rgb;
{bloom_add}  let y = tonemap_curve(hdr_final);
{codificacion}{ruido}
  return vec4f({salida}, 1.0);
}}
"""


class TonemapFeature(RenderFeature):
    """Lleva el target HDR de escena al backbuffer aplicando la curva.

    Etapa POST, que es la que el subsistema 0 abrió: sin ella, un `Engine` con
    `scene_hdr=True` dibuja en una textura que nadie presenta —y el propio
    `start()` se niega a arrancar por eso—.
    """

    stage = RenderStage.POST

    __slots__ = (
        "_gfx",
        "_params",
        "_pass",
        "_sampler",
        "_source",
        "_ub",
        "bloom",
        "curva",
        "dither",
        "exposure",
        "white",
    )

    def __init__(
        self,
        gfx,
        source,
        *,
        exposure: float = DEFAULT_EXPOSURE,
        white: float = DEFAULT_WHITE,
        curva: str = CURVA_REINHARD,
        dither: bool = False,
        bloom=None,
    ) -> None:
        if source.format not in HDR_FORMATS:
            # Tercera cláusula de C8, comprobada donde se puede corregir. Un
            # tone mapping sobre 8 bits no falla: devuelve una imagen plausible
            # cuyos altos ya se recortaron antes de llegar aquí.
            raise ValueError(
                f"el origen del tone mapping es {source.format.name} y no HDR; "
                f"formatos válidos: {[f.name for f in HDR_FORMATS]}"
            )
        if white <= 0.0:
            raise ValueError(f"punto blanco {white}: la curva no tendría dónde llegar a 1")
        if exposure <= 0.0:
            raise ValueError(f"exposición {exposure}: no hay curva que salve un cero")
        self._gfx = gfx
        self._source = source
        self.exposure = exposure
        self.white = white
        if curva not in CURVAS:
            raise ValueError(f"curva {curva!r} desconocida; hay {CURVAS}")
        self.curva = curva
        self.dither = bool(dither)
        self.bloom = bloom
        self._params = np.zeros(4, dtype=np.float32)
        self._ub = gfx.create_buffer(
            size=self._params.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="tonemap",
        )
        self._sampler = gfx.create_sampler(
            SamplerDesc(
                filter=FilterMode.LINEAR,
                mip_filter=FilterMode.LINEAR,
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
            )
        )
        self._pass: FullscreenPass | None = None

    def build(self, world: World, destination: RenderDestination) -> None:
        encode = needs_manual_encode(destination.color_format)
        bindings = [
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            Binding(slot=1, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
            Binding(slot=2, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
        ]
        if self.bloom is not None:
            bindings.append(
                Binding(slot=3, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT)
            )
        self._pass = FullscreenPass(
            self._gfx,
            fragment_wgsl=tonemap_wgsl(
                encode_srgb=encode,
                curva=self.curva,
                dither=self.dither,
                with_bloom=self.bloom is not None,
            ),
            bindings=tuple(bindings),
            entries=self._entries(),
            color_format=destination.color_format,
            label="tonemap",
        )

    def _entries(self) -> tuple:
        base = (self._ub, (self._source.texture, TextureViewDesc()), self._sampler)
        if self.bloom is not None:
            return (*base, (self.bloom.texture, TextureViewDesc()))
        return base

    def prepare_post(self, frame: Frame) -> None:
        if self.bloom is not None:
            self.bloom.render_pyramid(frame)

    def resize(self, width: int, height: int) -> None:
        """El target de escena se recreó: el bind group apunta a la anterior.

        Sin esto no hay error — el grupo sigue siendo válido— y el post presenta
        el último fotograma del tamaño viejo, congelado.
        """
        if self.bloom is not None:
            self.bloom.resize(width, height)
        if self._pass is not None:
            self._pass.rebind(self._entries())

    def extract(self, frame: Frame) -> int:
        self._params[0] = self.exposure
        self._params[1] = self.white
        self._params[2] = self.bloom.intensity if self.bloom is not None else 0.0
        self._gfx.write_buffer(self._ub, self._params)
        return int(self._params.nbytes)

    def render(self, render_pass: RenderPass) -> None:
        self._pass.draw(render_pass)
