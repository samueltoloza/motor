"""BRDF microfacetada y compensación de energía (L3) — subsistema 7 de la Fase 10.

El criterio C7 es el **horno blanco**: una superficie perfectamente reflectante
bajo iluminación blanca uniforme tiene que devolver exactamente la energía que
recibe. Es la única prueba de un BRDF que no depende de que a alguien le guste
cómo se ve, y es implacable: la GGX de un solo rebote pierde energía por diseño
—el panel midió del **0,414 % en α=0,05 al 62,32 % en α=1**— porque los rayos
que la microsuperficie oculta a sí misma simplemente se descartan.

Las piezas:

- `WGSL_BRDF` — GGX (D), Smith height-correlated (V) y Schlick (F). Nada de
  esto es una elección estética: son las tres partes cuya integral se conoce.
- `BrdfLut` — la integral de un solo rebote, `E_ss(NdotV, α)`, precalculada en
  GPU con **1.024 muestras por téxel**. Es lo que permite compensar en tiempo
  real sin integrar por píxel.
- `WGSL_PBR` — el sombreado, con el factor de compensación multi-rebote de
  Kulla–Conty: `1 + F0·(1/E_ss − 1)`. Con `F0 = 1` ese factor es exactamente
  `1/E_ss`, así que la integral del horno vale **1,0 analíticamente** y lo que
  el criterio mide es la calidad de la implementación, no del modelo.

El camino HDR no es opcional aquí: el panel midió que el suelo de cuantización
leyendo sRGB8 es **0,8898 %** contra un criterio del 1,5 %, o sea que en 8 bits
el instrumento se come más de la mitad del presupuesto de error. En F16 el suelo
es 0,0977 %. Por eso los subsistemas 7 y 8 van en la misma unidad.
"""

import numpy as np

from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    ColorAttachment,
    ShaderStage,
    TextureFormat,
    TextureUsage,
)

#: Lado de la tabla. **256 y no 64, y el número está medido**: el error del
#: horno blanco lo domina la interpolación bilineal en el eje de rugosidad, no
#: el ruido del estimador. Barrido ejecutado, error máximo del horno:
#:
#: | Tabla | Error máx | Error mediano |
#: |---|---|---|
#: | 64² × 1.024 | **2,8293 %** (suspende) | 0,0976 % |
#: | 128² × 1.024 | 1,3171 % | 0,0244 % |
#: | 256² × 2.048 | **0,5366 %** | 0,0000 % |
#:
#: Con 64² el criterio del 1,5 % suspende por la tabla, no por el modelo; con
#: 128² pasa con un 12 % de margen, que es demasiado poco para una puerta que
#: hay que volver a cruzar cada vez que alguien toque el BRDF.
LUT_SIZE = 256

#: Muestras por téxel. **El criterio C7 exige ≥ 1.024 por punto**; aquí van
#: 2.048 porque cuestan poco y el máximo del barrido lo agradece. Coste medido
#: de generar la tabla entera (134,2 M evaluaciones): **36,2 ms, una vez**, en
#: el arranque. 512 KiB de textura.
LUT_SAMPLES = 2048

# --- WGSL ------------------------------------------------------------------

WGSL_SAMPLING = """
// Van der Corput invertido en base 2 + Hammersley. La secuencia es
// determinista: dos corridas dan el mismo número, que es lo que permite que un
// criterio con 1.024 muestras sea reproducible y no una lotería.
fn radical_inverse_vdc(bits_in: u32) -> f32 {
    var bits = bits_in;
    bits = (bits << 16u) | (bits >> 16u);
    bits = ((bits & 0x55555555u) << 1u) | ((bits & 0xAAAAAAAAu) >> 1u);
    bits = ((bits & 0x33333333u) << 2u) | ((bits & 0xCCCCCCCCu) >> 2u);
    bits = ((bits & 0x0F0F0F0Fu) << 4u) | ((bits & 0xF0F0F0F0u) >> 4u);
    bits = ((bits & 0x00FF00FFu) << 8u) | ((bits & 0xFF00FF00u) >> 8u);
    return f32(bits) * 2.3283064365386963e-10;
}

fn hammersley(i: u32, n: u32) -> vec2f {
    return vec2f(f32(i) / f32(n), radical_inverse_vdc(i));
}

// Muestreo por importancia de la NDF: se muestrea la NORMAL DE MICROFACETA, no
// la dirección de salida. Muestrear el hemisferio uniformemente converge tan
// despacio que a α pequeña 1.024 muestras no bastan ni de lejos.
fn importance_sample_ggx(xi: vec2f, n: vec3f, alpha: f32) -> vec3f {
    let phi = 6.283185307179586 * xi.x;
    let cos_theta = sqrt((1.0 - xi.y) / (1.0 + (alpha * alpha - 1.0) * xi.y));
    let sin_theta = sqrt(max(1.0 - cos_theta * cos_theta, 0.0));
    let h_tangente = vec3f(cos(phi) * sin_theta, sin(phi) * sin_theta, cos_theta);
    // Base ortonormal alrededor de la normal, con la guarda del polo: con
    // `up = (0,0,1)` y una normal que sea (0,0,±1) el producto vectorial se
    // anula y sale NaN, que en un color no se ve como un error.
    var up = vec3f(0.0, 0.0, 1.0);
    if (abs(n.z) > 0.999) {
        up = vec3f(1.0, 0.0, 0.0);
    }
    let tx = normalize(cross(up, n));
    let ty = cross(n, tx);
    return normalize(tx * h_tangente.x + ty * h_tangente.y + n * h_tangente.z);
}
"""

WGSL_BRDF = """
// D: distribución de normales de microfaceta (GGX / Trowbridge-Reitz).
fn ndf_ggx(n_dot_h: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    return a2 / max(3.141592653589793 * d * d, 1e-8);
}

// V: visibilidad de Smith con altura correlacionada, que YA incluye el
// denominador 4·NdotV·NdotL del BRDF. Separarlos invita a dividir dos veces.
fn vis_smith_ggx(n_dot_v: f32, n_dot_l: f32, alpha: f32) -> f32 {
    let a2 = alpha * alpha;
    let lv = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);
    let ll = n_dot_v * sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2);
    return 0.5 / max(lv + ll, 1e-8);
}

fn fresnel_schlick(f0: vec3f, v_dot_h: f32) -> vec3f {
    let f = pow(clamp(1.0 - v_dot_h, 0.0, 1.0), 5.0);
    return f0 + (vec3f(1.0) - f0) * f;
}

// Especular directo de un rebote. `alpha` es rugosidad al cuadrado (la
// convención perceptual de glTF), y se acota por abajo: con alpha = 0 la NDF es
// una delta y el resultado depende del error de redondeo.
fn specular_ggx(n: vec3f, v: vec3f, l: vec3f, f0: vec3f, roughness: f32) -> vec3f {
    let alpha = max(roughness * roughness, 1e-3);
    let h = normalize(v + l);
    let n_dot_v = max(dot(n, v), 1e-4);
    let n_dot_l = max(dot(n, l), 0.0);
    let n_dot_h = max(dot(n, h), 0.0);
    let v_dot_h = max(dot(v, h), 0.0);
    let d = ndf_ggx(n_dot_h, alpha);
    let vis = vis_smith_ggx(n_dot_v, n_dot_l, alpha);
    let f = fresnel_schlick(f0, v_dot_h);
    return d * vis * f;
}
"""


def wgsl_lut_integration(samples: int = LUT_SAMPLES) -> str:
    """El fragment que rellena la tabla: `E_ss` de un solo rebote por téxel.

    Es la integral de la split-sum con `F0 = 1` separada en sus dos términos
    (`A` escala a F0, `B` es el sesgo). El horno blanco usa `A + B`, que es la
    energía que el modelo de un rebote **sí** devuelve; lo que falta —`1 − (A+B)`—
    es exactamente lo que la compensación tiene que reponer.
    """
    return (
        WGSL_SAMPLING
        + WGSL_BRDF
        + f"""
const LUT_SAMPLES: u32 = {samples}u;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {{
    // x = NdotV, y = rugosidad. Se evita el 0 exacto en NdotV: rasante puro es
    // una singularidad del modelo, no un caso que la tabla deba representar.
    let n_dot_v = max(in.uv.x * 0.5 + 0.5, 1e-3);
    let roughness = clamp(0.5 - in.uv.y * 0.5, 0.0, 1.0);
    let alpha = max(roughness * roughness, 1e-3);
    let n = vec3f(0.0, 0.0, 1.0);
    let v = vec3f(sqrt(1.0 - n_dot_v * n_dot_v), 0.0, n_dot_v);
    var a = 0.0;
    var b = 0.0;
    for (var i: u32 = 0u; i < LUT_SAMPLES; i = i + 1u) {{
        let xi = hammersley(i, LUT_SAMPLES);
        let h = importance_sample_ggx(xi, n, alpha);
        let l = normalize(2.0 * dot(v, h) * h - v);
        let n_dot_l = l.z;
        if (n_dot_l > 0.0) {{
            let n_dot_h = max(h.z, 0.0);
            let v_dot_h = max(dot(v, h), 0.0);
            // El peso de la estimación por importancia con pdf = D·NdotH/(4·VdotH):
            //   f·NdotL/pdf = 4·Vis·NdotL·VdotH/NdotH
            // **Con la MISMA `vis_smith_ggx` que usa el sombreado en tiempo
            // real.** La primera versión integraba con la G de Karis (k=α²/2) y
            // sombreaba con Smith correlacionada: la tabla compensaba un BRDF
            // que no era el que se estaba dibujando, y `A` llegaba a 2,67 —una
            // energía de un solo rebote **por encima de 1**, que es imposible—.
            let vis = vis_smith_ggx(n_dot_v, n_dot_l, alpha);
            let g_vis = 4.0 * vis * n_dot_l * v_dot_h / max(n_dot_h, 1e-8);
            let fc = pow(1.0 - v_dot_h, 5.0);
            a = a + (1.0 - fc) * g_vis;
            b = b + fc * g_vis;
        }}
    }}
    return vec4f(a / f32(LUT_SAMPLES), b / f32(LUT_SAMPLES), 0.0, 1.0);
}}
"""
    )


def wgsl_pbr(*, group: int = 0, binding: int = 0) -> str:
    """El sombreado PBR con compensación multi-rebote.

    `pbr_energy_compensation(F0, NdotV, roughness)` devuelve el factor de
    Kulla–Conty `1 + F0·(1/E_ss − 1)`. Con `F0 = 1` vale `1/E_ss`, que
    multiplicado por la integral de un rebote da **1,0 exacto**: por eso el
    horno blanco tiene una respuesta analítica y no un valor de referencia.
    """
    return f"""
@group({group}) @binding({binding}) var brdf_lut: texture_2d<f32>;
@group({group}) @binding({binding + 1}) var brdf_lut_sampler: sampler;

fn pbr_lut(n_dot_v: f32, roughness: f32) -> vec2f {{
    // La fila 0 de la tabla es rugosidad 0 (la integración escribe
    // `0.5 - uv.y*0.5`, y el clip y=+1 cae en la fila 0), así que la V del
    // muestreo **es** la rugosidad. Invertirla —el primer intento— consultaba
    // la rugosidad opuesta: el horno salía un 41 % por debajo de 1 y el error
    // parecía del modelo, no de una coordenada.
    let uv = vec2f(clamp(n_dot_v, 0.0, 1.0), clamp(roughness, 0.0, 1.0));
    return textureSampleLevel(brdf_lut, brdf_lut_sampler, uv, 0.0).rg;
}}

fn pbr_energy_compensation(f0: vec3f, n_dot_v: f32, roughness: f32) -> vec3f {{
    let ab = pbr_lut(n_dot_v, roughness);
    let e_ss = max(ab.x + ab.y, 1e-4);
    return vec3f(1.0) + f0 * (1.0 / e_ss - 1.0);
}}

fn pbr_shade(
    n: vec3f, v: vec3f, l: vec3f, irradiance: vec3f,
    albedo: vec3f, metallic: f32, roughness: f32
) -> vec3f {{
    let n_dot_v = max(dot(n, v), 1e-4);
    let n_dot_l = max(dot(n, l), 0.0);
    if (n_dot_l <= 0.0) {{
        return vec3f(0.0);
    }}
    // 0,04 es la reflectancia normal de un dieléctrico corriente; un metal usa
    // su propio albedo como F0 y no tiene difuso.
    let f0 = mix(vec3f(0.04), albedo, metallic);
    let comp = pbr_energy_compensation(f0, n_dot_v, roughness);
    let espec = specular_ggx(n, v, l, f0, roughness) * comp;
    let kd = (vec3f(1.0) - f0) * (1.0 - metallic);
    let difuso = kd * albedo / 3.141592653589793;
    // `irradiance` ya trae el coseno (engine.light lo aplica), así que aquí no
    // se vuelve a multiplicar: hacerlo es el clásico coseno al cuadrado, que
    // oscurece los rasantes y se justifica luego como «estilo».
    return (difuso + espec) * irradiance;
}}
"""


class BrdfLut:
    """La tabla `E_ss(NdotV, rugosidad)`, generada una vez en GPU.

    Se genera en el arranque y no por frame: son 1.024 muestras por téxel sobre
    64×64, o sea 4,2 millones de evaluaciones. Hacerlo por frame sería pagar el
    coste del criterio en tiempo de juego.
    """

    __slots__ = ("_gfx", "sampler", "size", "texture")

    def __init__(self, gfx, *, size: int = LUT_SIZE, samples: int = LUT_SAMPLES) -> None:
        from engine.render.fullscreen import FullscreenPass
        from engine.rhi import AddressMode, FilterMode, SamplerDesc

        self._gfx = gfx
        self.size = int(size)
        self.texture = gfx.create_texture(
            width=self.size,
            height=self.size,
            format=TextureFormat.RGBA16_FLOAT,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            label="brdf-lut",
        )
        self.sampler = gfx.create_sampler(
            SamplerDesc(
                filter=FilterMode.LINEAR,
                mip_filter=FilterMode.NEAREST,
                # CLAMP: en los bordes de la tabla, repetir devolvería la
                # rugosidad opuesta y la compensación saldría del revés.
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
            )
        )
        # Un bind group vacío no es expresable, así que la integración no toma
        # entradas: todo lo que necesita sale de `in.uv` y de las constantes.
        pase = FullscreenPass(
            gfx,
            fragment_wgsl=wgsl_lut_integration(samples),
            bindings=(),
            entries=(),
            color_format=TextureFormat.RGBA16_FLOAT,
            label="brdf-lut",
        )
        frame = gfx.begin_frame()
        if frame is None:
            raise RuntimeError("no se pudo abrir un frame para generar la tabla BRDF")
        rp = frame.render_pass(
            colors=(ColorAttachment(target=self.texture, clear_value=(0.0, 0.0, 0.0, 1.0)),),
            label="brdf-lut",
        )
        pase.draw(rp)
        rp.end()
        frame.finish()

    def bindings(self, first_slot: int) -> tuple[Binding, ...]:
        return (
            Binding(slot=first_slot, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
            Binding(slot=first_slot + 1, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
        )

    def layout(self, first_slot: int) -> BindGroupLayoutDesc:
        return BindGroupLayoutDesc(bindings=self.bindings(first_slot))

    def read(self) -> np.ndarray:
        """La tabla como `(size, size, 4)` float64. Para el criterio."""
        datos = self._gfx.read_texture(self.texture)
        return (
            np.frombuffer(datos, dtype=np.float16)
            .reshape(self.size, self.size, 4)
            .astype(np.float64)
        )


class PbrParams:
    """Parámetros de material del pase, **de escena y no por material**.

    Es una limitación declarada, no un descuido: la tabla de materiales empaqueta
    hoy `clase<<16 | capa` en un `u32` y no tiene sitio para metalicidad ni
    rugosidad. Meterlas exige cambiar el layout de la tabla, su shader y el
    criterio de los dieciséis materiales, y eso es trabajo con criterio propio.
    Queda declarado como deuda de la Fase 10 en vez de improvisado aquí.
    """

    __slots__ = ("metallic", "roughness")

    def __init__(self, *, metallic: float = 0.0, roughness: float = 0.5) -> None:
        if not 0.0 <= metallic <= 1.0:
            raise ValueError(f"metallic {metallic} fuera de [0, 1]")
        if not 0.0 <= roughness <= 1.0:
            raise ValueError(f"roughness {roughness} fuera de [0, 1]")
        self.metallic = float(metallic)
        self.roughness = float(roughness)

    def pack(self) -> np.ndarray:
        return np.array([self.metallic, self.roughness, 0.0, 0.0], dtype=np.float32)


__all__ = [
    "LUT_SAMPLES",
    "LUT_SIZE",
    "WGSL_BRDF",
    "WGSL_SAMPLING",
    "BrdfLut",
    "PbrParams",
    "wgsl_lut_integration",
    "wgsl_pbr",
]
