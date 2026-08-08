"""Criterio C7 de la Fase 10 — PBR.

El criterio falla si el **horno blanco** no conserva energía dentro del **1,5 %
sobre el máximo del barrido**, con α ∈ {0,05 … 1,0} y **≥1.024 muestras por
punto**.

Qué es el horno blanco. Una superficie perfectamente reflectante (`F0 = 1`) bajo
iluminación blanca uniforme de valor 1 tiene que devolver exactamente 1: ni un
fotón más ni uno menos. Integrando el BRDF sobre el hemisferio, eso es
`∫ f(v,l)·cosθ dl = 1`. **La referencia es la conservación de la energía, no
otra imagen ni otro shader**, y por eso el criterio no admite discusión estética.

Por qué el sabotaje se evalúa a rugosidad alta. La GGX de un solo rebote pierde
energía por construcción, y la pérdida depende de α: el panel midió 0,414 % en
α=0,05 y 62,32 % en α=1. A rugosidad baja, quitar la compensación **no llega al
2× que exige la regla** — no porque el instrumento sea malo, sino porque ahí no
hay casi nada que compensar. Medir un solo punto de rugosidad no cumple la regla.

Cómo se evita la circularidad. La tabla `E_ss` se integra con Hammersley sin
desplazar; el horno usa la **misma cuenta con la secuencia rotada por píxel**
(rotación de Cranley–Patterson), así que su estimador no es el de la tabla. Si
la tabla estuviera mal, el producto `E_ss_estimada / E_ss_tabla` no daría 1.

Números medidos en esta máquina (256 puntos, tabla 256² × 2.048, F16):

| α | Horno compensado | Sin compensar (sabotaje) |
|---|---|---|
| 0,052 | 1,00000 (**0,0000 %**) | 0,99756 (**0,2441 %**) |
| 0,100 | 1,00000 (0,0000 %) | 0,98828 (1,1719 %) |
| 0,249 | 1,00000 (0,0000 %) | 0,91699 (8,3008 %) |
| 0,501 | 0,99951 (0,0488 %) | 0,68652 (31,3477 %) |
| 0,750 | 1,00000 (0,0000 %) | 0,46460 (53,5400 %) |
| 0,998 | 0,99463 (**0,5371 %**) | 0,30762 (**69,2383 %**) |

Error máximo del sano sobre el barrido: **0,5366 %** contra una puerta del
1,5 %. Y el número que hay que leer dos veces: a α=0,05 el sabotaje se desvía
**0,2441 %, por debajo de la propia puerta** — medido solo ahí, un BRDF sin
compensación aprobaría. El panel había predicho 0,414 % y 62,32 % en los dos
extremos; lo medido es 0,2441 % y 69,2383 %.
"""

import numpy as np
import pytest

from engine.render.pbr import LUT_SAMPLES, LUT_SIZE, WGSL_BRDF, WGSL_SAMPLING, BrdfLut, wgsl_pbr

ANCHO, ALTO = 256, 2
ALPHA_MIN, ALPHA_MAX = 0.05, 1.0
MUESTRAS = 1024  # el mínimo que exige el criterio

WGSL_HORNO = """
struct Furnace {
  alpha_min: f32,
  alpha_max: f32,
  n_dot_v: f32,
  compensar: f32,
}
@group(0) @binding(3) var<uniform> horno: Furnace;

// Rotación de Cranley-Patterson: desplaza la secuencia con un valor que depende
// del píxel. Sin esto, el horno usaría exactamente las mismas muestras que la
// tabla y el cociente daría 1 por construcción — el test se verificaría a sí
// mismo, que es la trampa que la Fase 8 pagó dos veces.
fn jitter(x: f32) -> vec2f {
  let a = fract(sin(x * 12.9898) * 43758.5453);
  let b = fract(sin(x * 78.2330) * 12345.6789);
  return vec2f(a, b);
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let t = clamp(in.uv.x * 0.5 + 0.5, 0.0, 1.0);
  let alpha = mix(horno.alpha_min, horno.alpha_max, t);
  // El sombreado trabaja en rugosidad perceptual (α = rugosidad²), así que la
  // tabla se consulta con la misma convención con la que se rellenó.
  let roughness = sqrt(alpha);
  let n_dot_v = horno.n_dot_v;
  let n = vec3f(0.0, 0.0, 1.0);
  let v = vec3f(sqrt(max(1.0 - n_dot_v * n_dot_v, 0.0)), 0.0, n_dot_v);
  let f0 = vec3f(1.0);  // blanco perfecto: ni absorbe ni tiñe
  let desfase = jitter(t * 977.0);
  var total = 0.0;
  for (var i: u32 = 0u; i < MUESTRAS; i = i + 1u) {
    let xi = fract(hammersley(i, MUESTRAS) + desfase);
    let h = importance_sample_ggx(xi, n, alpha);
    let l = normalize(2.0 * dot(v, h) * h - v);
    let n_dot_l = l.z;
    if (n_dot_l > 0.0) {
      let n_dot_h = max(h.z, 0.0);
      let v_dot_h = max(dot(v, h), 0.0);
      let vis = vis_smith_ggx(n_dot_v, n_dot_l, alpha);
      let f = fresnel_schlick(f0, v_dot_h);
      // f·NdotL/pdf con pdf = D·NdotH/(4·VdotH).
      total = total + 4.0 * vis * n_dot_l * v_dot_h / max(n_dot_h, 1e-8) * f.r;
    }
  }
  var e = total / f32(MUESTRAS);
  if (horno.compensar > 0.5) {
    e = e * pbr_energy_compensation(f0, n_dot_v, roughness).r;
  }
  return vec4f(e, alpha, roughness, 1.0);
}
"""


def _alphas() -> np.ndarray:
    t = (np.arange(ANCHO, dtype=np.float64) + 0.5) / ANCHO
    return ALPHA_MIN + (ALPHA_MAX - ALPHA_MIN) * t


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="pbr-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="pbr-test", width=320, height=200),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _horno(gfx, lut: BrdfLut, *, n_dot_v: float = 1.0, compensar: bool = True) -> np.ndarray:
    """Ejecuta el horno blanco y devuelve `(alto, ancho, 4)` en float64."""
    from engine.render import FullscreenPass, OffscreenTarget
    from engine.rhi import (
        Binding,
        BindingType,
        BufferUsage,
        ShaderStage,
        TextureFormat,
        TextureViewDesc,
    )

    destino = OffscreenTarget(
        gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA16_FLOAT, label="horno"
    )
    params = np.array([ALPHA_MIN, ALPHA_MAX, n_dot_v, 1.0 if compensar else 0.0], dtype=np.float32)
    ub = gfx.create_buffer(
        size=params.nbytes, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="horno"
    )
    gfx.write_buffer(ub, params)
    fragmento = (
        WGSL_SAMPLING
        + WGSL_BRDF
        + wgsl_pbr(group=0, binding=1)
        + f"const MUESTRAS: u32 = {MUESTRAS}u;\n"
        + WGSL_HORNO
    )
    pase = FullscreenPass(
        gfx,
        fragment_wgsl=fragmento,
        bindings=(
            *lut.bindings(1),
            Binding(slot=3, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
        ),
        entries=((lut.texture, TextureViewDesc()), lut.sampler, ub),
        color_format=TextureFormat.RGBA16_FLOAT,
        label="horno",
    )
    frame = gfx.begin_frame()
    assert frame is not None
    rp = frame.render_pass(colors=(destino.attachment(),), label="horno")
    pase.draw(rp)
    rp.end()
    frame.finish()
    return destino.read().astype(np.float64)


WGSL_SONDA_CABECERA = """
struct Sonda { a: vec4f, b: vec4f }
@group(0) @binding(3) var<uniform> sonda: Sonda;
"""


def _sonda(gfx, lut: BrdfLut, cuerpo: str, params) -> np.ndarray:
    """Evalúa un trozo de BRDF sobre un barrido de 256 puntos.

    El horno blanco mide **energía integrada**, y hay defectos que la energía no
    ve: la campaña de mutación lo enseñó con números —la NDF sin el cuadrado del
    denominador y `alpha = rugosidad` en vez de rugosidad² sobreviven al horno
    entero, porque el muestreo por importancia cancela la D—. Esta sonda evalúa
    las funciones **de una en una** contra su valor analítico, que es lo que el
    horno no puede hacer.
    """
    from engine.render import FullscreenPass, OffscreenTarget
    from engine.rhi import (
        Binding,
        BindingType,
        BufferUsage,
        ShaderStage,
        TextureFormat,
        TextureViewDesc,
    )

    destino = OffscreenTarget(
        gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA32_FLOAT, label="sonda"
    )
    datos = np.zeros(8, dtype=np.float32)
    datos[: len(params)] = params
    ub = gfx.create_buffer(
        size=datos.nbytes, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="sonda"
    )
    gfx.write_buffer(ub, datos)
    pase = FullscreenPass(
        gfx,
        fragment_wgsl=(
            WGSL_SAMPLING + WGSL_BRDF + wgsl_pbr(group=0, binding=1) + WGSL_SONDA_CABECERA + cuerpo
        ),
        bindings=(
            *lut.bindings(1),
            Binding(slot=3, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
        ),
        entries=((lut.texture, TextureViewDesc()), lut.sampler, ub),
        color_format=TextureFormat.RGBA32_FLOAT,
        label="sonda",
    )
    frame = gfx.begin_frame()
    assert frame is not None
    rp = frame.render_pass(colors=(destino.attachment(),), label="sonda")
    pase.draw(rp)
    rp.end()
    frame.finish()
    return destino.read().astype(np.float64)[0]


def _t() -> np.ndarray:
    """El parámetro del barrido, igual que lo calcula el shader."""
    return (np.arange(ANCHO, dtype=np.float64) + 0.5) / ANCHO


@pytest.mark.window
@pytest.mark.gpu
class TestPiezasContraLaAnalitica:
    """Cada función del BRDF contra su valor cerrado. **Lo que el horno no ve.**

    Nace de la campaña de mutación sobre este mismo fichero: con solo el horno y
    la escena, 10 de 20 mutaciones plausibles sobrevivían. Estas cuatro sondas
    matan a cinco de ellas, y las que quedan vivas están justificadas por
    construcción (§ informe).
    """

    def test_fresnel_sigue_la_ley_de_schlick(self) -> None:
        """`F = F0 + (1−F0)(1−VdotH)⁵`, con F0 = 0,04.

        **Con F0 = 1 esta función devuelve 1 pase lo que pase**, así que el horno
        —que es blanco perfecto por definición— no puede ver el exponente. Es
        exactamente la mutación «pow 4 en vez de pow 5», que sobrevivía al banco
        entero.
        """
        cuerpo = """
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let v_dot_h = clamp(in.uv.x * 0.5 + 0.5, 0.0, 1.0);
  let f = fresnel_schlick(vec3f(sonda.a.x), v_dot_h);
  return vec4f(f.r, v_dot_h, 0.0, 1.0);
}
"""
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            img = _sonda(engine.gfx, lut, cuerpo, [0.04])
        finally:
            engine.close()
        v_dot_h = img[:, 1]
        esperado = 0.04 + 0.96 * (1.0 - v_dot_h) ** 5.0
        error = float(np.max(np.abs(img[:, 0] - esperado)))
        assert error < 1e-4, f"Schlick se desvía {error:.6f} de su ley"

    def test_el_especular_en_el_espejo_vale_lo_que_dice_la_analitica(self) -> None:
        """Con `n = v = l` el especular se cierra: `0,25 / (π·α²)`.

        Sale de sustituir NdotH = VdotH = 1 en las tres piezas: D = 1/(π·α²),
        la visibilidad correlacionada vale 0,25 y Fresnel con F0 = 1 vale 1.

        Este es el único punto del banco que ve **la convención de rugosidad**:
        con `alpha = roughness` en vez de `roughness²` el valor cambia por r², y
        el horno no se entera porque el muestreo por importancia cancela la D.
        """
        cuerpo = """
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let t = clamp(in.uv.x * 0.5 + 0.5, 0.0, 1.0);
  let roughness = mix(sonda.a.x, sonda.a.y, t);
  let n = vec3f(0.0, 0.0, 1.0);
  let s = specular_ggx(n, n, n, vec3f(1.0), roughness);
  return vec4f(s.r, roughness, 0.0, 1.0);
}
"""
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            img = _sonda(engine.gfx, lut, cuerpo, [0.3, 1.0])
        finally:
            engine.close()
        roughness = img[:, 1]
        alpha = np.maximum(roughness * roughness, 1e-3)
        esperado = 0.25 / (np.pi * alpha * alpha)
        rel = float(np.max(np.abs(img[:, 0] - esperado) / esperado))
        assert rel < 0.01, f"el especular en el espejo se desvía {rel * 100:.3f} %"

    def test_un_metal_no_tiene_difuso(self) -> None:
        """`kd = (1 − F0)(1 − metalicidad)`: a metalicidad 1 el difuso es CERO.

        Se mide fuera del lóbulo especular —rugosidad 0,05 y la luz a 60° de la
        normal, donde la D es despreciable—, así que lo que quede es difuso y
        nada más. **Con albedo blanco esto sería infalsable**: `(1 − F0)` ya vale
        0 cuando F0 = albedo = 1, y la mutación que borra el factor `(1 −
        metalicidad)` pasaba desapercibida. Por eso el albedo aquí es 0,2.
        """
        cuerpo = """
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let n = vec3f(0.0, 0.0, 1.0);
  let v = n;
  let l = normalize(vec3f(0.8660254, 0.0, 0.5));  // 60° de la normal
  let c = pbr_shade(n, v, l, vec3f(sonda.a.w), vec3f(sonda.a.x), sonda.a.y, sonda.a.z);
  return vec4f(c.r, 0.0, 0.0, 1.0);
}
"""
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            metal = _sonda(engine.gfx, lut, cuerpo, [0.2, 1.0, 0.05, 10.0])[0, 0]
            dielectrico = _sonda(engine.gfx, lut, cuerpo, [0.2, 0.0, 0.05, 10.0])[0, 0]
        finally:
            engine.close()
        # El dieléctrico SÍ tiene difuso: es el brazo que demuestra que la sonda
        # está mirando donde dice mirar y no a un pixel apagado.
        assert dielectrico > 0.3, f"el dieléctrico tampoco ilumina ({dielectrico:.4f}): sonda ciega"
        assert metal < 0.02, f"un metal devuelve {metal:.4f} fuera del lóbulo: eso es difuso"

    def test_el_coseno_no_se_aplica_dos_veces(self) -> None:
        """`irradiance` ya trae el coseno, así que el sombreado no lo repite.

        Con la MISMA irradiancia y dos direcciones de luz distintas, un difuso
        tiene que dar lo mismo. Si el sombreado multiplica otra vez por NdotL, el
        cociente entre las dos direcciones se convierte en su cociente de
        cosenos: 0,95/0,30 = **3,17×**.
        """
        cuerpo = """
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let n = vec3f(0.0, 0.0, 1.0);
  let v = n;
  let n_dot_l = sonda.b.x;
  let l = vec3f(sqrt(max(1.0 - n_dot_l * n_dot_l, 0.0)), 0.0, n_dot_l);
  let c = pbr_shade(n, v, l, vec3f(sonda.a.w), vec3f(sonda.a.x), sonda.a.y, sonda.a.z);
  return vec4f(c.r, 0.0, 0.0, 1.0);
}
"""
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            alto = _sonda(engine.gfx, lut, cuerpo, [1.0, 0.0, 1.0, 1.0, 0.95])[0, 0]
            bajo = _sonda(engine.gfx, lut, cuerpo, [1.0, 0.0, 1.0, 1.0, 0.30])[0, 0]
        finally:
            engine.close()
        assert bajo > 0.05, f"la sonda no ilumina ({bajo:.4f}): el cociente no significaría nada"
        cociente = alto / bajo
        assert cociente < 1.5, (
            f"cambiar la dirección de la luz con la misma irradiancia multiplica "
            f"el resultado por {cociente:.3f}: el coseno se está aplicando dos veces"
        )

    def test_un_metal_refleja_mucho_mas_que_un_dielectrico(self) -> None:
        """F0 metálico = albedo; F0 dieléctrico = 0,04. **25× de diferencia.**

        Es lo que pone del derecho el `mix(0.04, albedo, metallic)`: con los
        argumentos cambiados, el metal se comporta como dieléctrico y el
        cociente se invierte.
        """
        cuerpo = """
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let n = vec3f(0.0, 0.0, 1.0);
  let c = pbr_shade(n, n, n, vec3f(sonda.a.w), vec3f(sonda.a.x), sonda.a.y, sonda.a.z);
  return vec4f(c.r, 0.0, 0.0, 1.0);
}
"""
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            metal = _sonda(engine.gfx, lut, cuerpo, [1.0, 1.0, 0.5, 1.0])[0, 0]
            dielectrico = _sonda(engine.gfx, lut, cuerpo, [1.0, 0.0, 0.5, 1.0])[0, 0]
        finally:
            engine.close()
        assert metal > 2.0 * dielectrico, (
            f"el metal ({metal:.4f}) no refleja más que el dieléctrico "
            f"({dielectrico:.4f}): F0 está del revés"
        )


class TestParamsDeMaterial:
    """`PbrParams`, que es CPU pura y no necesita adaptador."""

    def test_el_empaquetado_coincide_con_el_struct_del_shader(self) -> None:
        """El orden de `pack()` contra el `struct PbrParams` de WGSL.

        Nadie compara estas dos cosas en tiempo de ejecución: si el orden se
        cruza, la metalicidad entra por la rugosidad y el motor dibuja algo
        plausible, más liso o más rugoso, sin un solo error. La mutación que
        intercambia los dos campos sobrevivía al banco entero.
        """
        import re
        from pathlib import Path

        from engine.render.pbr import PbrParams

        fuente = Path("src/engine/render/instanced.py").read_text(encoding="utf-8")
        bloque = re.search(r"struct PbrParams \{\{(.*?)\}\}", fuente, re.S)
        assert bloque is not None, "no se encontró el struct PbrParams en el shader"
        campos = re.findall(r"(\w+)\s*:\s*f32", bloque.group(1))
        assert campos[:2] == ["metallic", "roughness"], (
            f"el shader espera {campos[:2]} y `pack()` escribe metallic, roughness"
        )
        empaquetado = PbrParams(metallic=1.0, roughness=0.25).pack()
        assert empaquetado[0] == pytest.approx(1.0)
        assert empaquetado[1] == pytest.approx(0.25)

    @pytest.mark.parametrize(
        ("metallic", "roughness"),
        [(-0.1, 0.5), (1.1, 0.5), (0.5, -0.1), (0.5, 1.1)],
    )
    def test_rechaza_valores_fuera_de_rango(self, metallic: float, roughness: float) -> None:
        from engine.render.pbr import PbrParams

        with pytest.raises(ValueError):
            PbrParams(metallic=metallic, roughness=roughness)


class TestTabla:
    """La tabla sola, antes de usarla para nada."""

    @pytest.mark.window
    @pytest.mark.gpu
    def test_la_energia_de_un_rebote_nunca_pasa_de_uno(self) -> None:
        """`E_ss > 1` es imposible: un solo rebote no puede devolver más de lo
        que entra. La primera versión daba **2,67** porque la tabla integraba la
        G de Karis mientras el sombreado usaba Smith correlacionada."""
        engine = _motor()
        try:
            tabla = BrdfLut(engine.gfx).read()
        finally:
            engine.close()
        e_ss = tabla[:, :, 0] + tabla[:, :, 1]
        assert e_ss.max() <= 1.0 + 1e-3, f"E_ss llega a {e_ss.max():.4f}"
        assert e_ss.min() > 0.0

    @pytest.mark.window
    @pytest.mark.gpu
    def test_pierde_energia_donde_la_teoria_dice(self) -> None:
        """A rugosidad 0 casi no se pierde; a rugosidad 1 se pierde mucho. Si
        saliera al revés, la compensación estaría corrigiendo el lado que no es
        y el horno lo taparía por simetría."""
        engine = _motor()
        try:
            tabla = BrdfLut(engine.gfx).read()
        finally:
            engine.close()
        e_ss = tabla[:, :, 0] + tabla[:, :, 1]
        liso = e_ss[0, LUT_SIZE - 1]  # rugosidad 0, incidencia normal
        rugoso = e_ss[LUT_SIZE - 1, LUT_SIZE - 1]  # rugosidad 1, incidencia normal
        assert liso > 0.99, f"a rugosidad 0 la pérdida debería ser despreciable y E_ss={liso:.4f}"
        assert rugoso < 0.5, f"a rugosidad 1 debería perderse la mitad larga y E_ss={rugoso:.4f}"

    @pytest.mark.window
    @pytest.mark.gpu
    def test_el_reparto_A_B_de_la_split_sum_es_real(self) -> None:
        """Los dos canales por separado, no solo su suma.

        **Hoy nadie consume A y B por separado**: la compensación usa `A + B`, y
        eso hace que el reparto sea invisible para todo lo demás. Medido: anular
        el término de Fresnel del reparto mueve cada canal hasta **0,9488** y la
        suma **0,000488** —un ulp de F16—, así que el horno, la escena y el
        criterio entero pasan igual con el reparto destruido.

        Que hoy no se use no lo hace opcional: el día que llegue IBL con F0 ≠ 1,
        A y B se consumen separados y el defecto aparecería entonces, lejos de
        aquí. Esto lo ancla ahora.
        """
        engine = _motor()
        try:
            tabla = BrdfLut(engine.gfx).read()
        finally:
            engine.close()
        a, b = tabla[:, :, 0], tabla[:, :, 1]
        assert b.max() > 0.01, f"el canal B (sesgo de Fresnel) es plano a {b.max():.6f}"
        # B es el peso de `(1−VdotH)⁵`, que crece hacia el rasante. La fila es
        # rugosidad media; la columna 0 es NdotV rasante y la última, normal.
        fila = LUT_SIZE // 2
        assert b[fila, 0] > 5.0 * b[fila, -1], (
            f"B no crece hacia el rasante ({b[fila, 0]:.5f} contra {b[fila, -1]:.5f}): "
            f"el reparto no sigue a Fresnel"
        )
        assert a.min() >= 0.0 and b.min() >= 0.0

    def test_las_muestras_por_punto_cumplen_el_criterio(self) -> None:
        assert LUT_SAMPLES >= 1024
        assert MUESTRAS >= 1024


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioC7:
    def test_el_horno_blanco_conserva_la_energia(self) -> None:
        """La cláusula única: 1,5 % sobre el máximo del barrido."""
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            img = _horno(engine.gfx, lut)
        finally:
            engine.close()
        e = img[0, :, 0]
        maximo = float(e.max())
        error = float(np.max(np.abs(e - 1.0))) / maximo
        assert error <= 0.015, f"el horno se desvía {error * 100:.4f} % (puerta 1,5 %)"

    def test_sabotaje_sin_compensacion_multirebote(self) -> None:
        """**El sabotaje que exige C7**, y la razón de que se mida a α alta.

        A α=0,05 la pérdida es de décimas de porcentaje y **no separa por 2×**;
        a α≥0,5 separa de sobra. Los dos números se publican, porque el que no
        separa es tan parte del resultado como el que sí.
        """
        engine = _motor()
        try:
            lut = BrdfLut(engine.gfx)
            sano = _horno(engine.gfx, lut)[0, :, 0]
            roto = _horno(engine.gfx, lut, compensar=False)[0, :, 0]
        finally:
            engine.close()
        alphas = _alphas()
        err_sano = np.abs(sano - 1.0) / sano.max()
        err_roto = np.abs(roto - 1.0) / max(roto.max(), 1e-9)

        i_baja = int(np.argmin(np.abs(alphas - 0.05)))
        i_alta = int(np.argmin(np.abs(alphas - 1.0)))
        sep_baja = err_roto[i_baja] / max(err_sano[i_baja], 1e-9)
        sep_alta = err_roto[i_alta] / max(err_sano[i_alta], 1e-9)

        assert err_sano.max() <= 0.015, f"el horno sano se desvía {err_sano.max() * 100:.4f} %"
        # A α alta el sabotaje es evidente: 69,24 % contra 0,54 % del sano.
        assert err_roto[i_alta] > 0.30, (
            f"a α=1 quitar la compensación solo desvía {err_roto[i_alta] * 100:.2f} %"
        )
        assert sep_alta > 2.0, f"a α=1 la separación es {sep_alta:.2f}×"
        # **Y el número que no favorece**: a α=0,05 el sabotaje se desvía 0,2441 %,
        # o sea **por debajo de la propia puerta del criterio**. Medido solo ahí,
        # un BRDF sin compensación multi-rebote PASARÍA. Por eso el barrido de
        # rugosidad no es un adorno del criterio: es el criterio.
        assert err_roto[i_baja] < 0.015, (
            f"a α=0,05 el sabotaje desvía {err_roto[i_baja] * 100:.4f} %, y el "
            f"argumento de esta fase es justamente que ahí no se nota"
        )
        assert sep_baja > 1.0  # separa algo, pero no lo suficiente para arbitrar

    def test_el_barrido_cubre_el_dominio_declarado(self) -> None:
        """α ∈ {0,05 … 1,0}: el shader tiene que estar barriendo lo que el
        criterio dice, no un tramo cómodo. Se lee del propio fotograma."""
        engine = _motor()
        try:
            img = _horno(engine.gfx, BrdfLut(engine.gfx))
        finally:
            engine.close()
        alphas_gpu = img[0, :, 1]
        assert alphas_gpu.min() == pytest.approx(ALPHA_MIN, abs=0.01)
        assert alphas_gpu.max() == pytest.approx(ALPHA_MAX, abs=0.01)
        assert np.all(np.diff(alphas_gpu) >= -1e-6), "el barrido debe ser monótono"


@pytest.mark.window
@pytest.mark.gpu
class TestPbrEnLaEscena:
    """El BRDF, dibujando mallas de verdad.

    Sin esto, `engine.render.pbr` sería un módulo que pasa su criterio en un
    pase de pantalla completa y **no ilumina nada**: la fase entregaría un horno
    blanco impecable y una escena que sigue siendo Lambert.
    """

    @staticmethod
    def _escena(pbr: bool):
        import numpy as np

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import component, f32
        from engine.light import Light, LightKind
        from engine.platform import WindowConfig
        from engine.render import PbrParams, TonemapFeature, look_at, perspective
        from engine.render.instanced import InstancedMeshFeature, cube_mesh
        from engine.runtime import Engine

        @component
        class Pos:
            xyz: tuple[f32, 3]

        engine = Engine(
            EngineConfig(app_name="pbr-escena", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="pbr-escena", width=256, height=256),
            headless=False,
            scene_hdr=True,
            scene_clear=(0.0, 0.0, 0.0, 1.0),
        )
        ojo = np.array([0.0, 1.5, 3.0], dtype=np.float32)
        feature = InstancedMeshFeature(engine.gfx, cube_mesh(), Pos)
        feature.lights.clear()
        feature.lights.ambient = (0.02, 0.02, 0.02)
        # La dirección NO es decorativa: es la que hace que la cara superior
        # refleje **hacia la cámara**. Con el ojo en (0, 1,5, 3) y esa cara en
        # y = 0,5, el vector hacia el ojo es (0, 0,316, 0,949); su reflejo en la
        # normal (0, 1, 0) es (0, 0,316, −0,949), así que la luz tiene que
        # viajar en el opuesto. Un metal pulido bajo una luz mal colocada sale
        # **negro y con razón**, y el primer intento de este test lo comprobó:
        # máximo 0,0286, o sea solo ambiente.
        feature.lights.add(
            Light(kind=LightKind.DIRECTIONAL, direction=(0.0, -0.316, 0.949), intensity=3.0)
        )
        vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
        feature.set_camera(vista @ perspective(0.9, 1.0, 0.1, 100.0), eye=ojo)
        if pbr:
            feature.enable_pbr(PbrParams(metallic=1.0, roughness=0.25), eye=ojo)
        engine.add_feature(feature)
        engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))
        engine.start(scene=lambda w: w.spawn(Pos(xyz=(0.0, 0.0, 0.0))))
        for _ in range(2):
            stats = engine.step(1 / 60, tick=True)
        img = engine.scene_target.read().astype(np.float64)
        engine.close()
        return img, stats

    def test_encender_el_pbr_cambia_lo_que_se_dibuja(self) -> None:
        """Y **solo** al encenderlo: apagado, el camino es el de siempre."""
        sin_pbr, stats_sin = self._escena(False)
        con_pbr, stats_con = self._escena(True)
        assert stats_sin.draws > 0 and stats_con.draws > 0
        cubierto = sin_pbr[:, :, 0] > 0.001
        assert cubierto.sum() > 500, "el cubo tiene que ocupar píxeles"
        dif = np.abs(con_pbr[:, :, 0] - sin_pbr[:, :, 0])[cubierto]
        assert dif.max() > 0.05, (
            f"encender el PBR apenas cambia la imagen (máx {dif.max():.4f}): "
            f"el uniforme llega pero el shader no lo usa"
        )

    @staticmethod
    def _montar_dos_cubos(*, izquierda: float = 0.10, derecha: float = 0.80, por_material=True):
        """Dos cubos simétricos, dos materiales, **una sola llamada de dibujo**.

        Mismo albedo blanco, mismo metal, posiciones simétricas respecto del eje
        de la cámara: lo único que los distingue es la rugosidad que declara la
        tabla. Con `por_material=False` los dos caen en los parámetros de escena
        y tienen que salir **iguales** — ese brazo es el que demuestra que la
        geometría es simétrica y que la diferencia la produce la tabla.
        """
        import numpy as np

        from engine.assets import COOKED_RGBA8, TextureAsset, generate_mips
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import component, f32, u32
        from engine.light import Light, LightKind
        from engine.platform import WindowConfig
        from engine.render import MaterialTable, PbrParams, TonemapFeature, look_at, perspective
        from engine.render.instanced import InstancedMeshFeature, cube_mesh
        from engine.runtime import Engine

        @component
        class Pos:
            xyz: tuple[f32, 3]

        @component
        class Mat:
            slot: u32

        def blanco():
            rgba = np.full((8, 8, 4), 255, dtype=np.uint8)
            niveles = generate_mips(rgba)
            return TextureAsset(
                width=8,
                height=8,
                format=COOKED_RGBA8,
                levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
            )

        engine = Engine(
            EngineConfig(app_name="pbr-mat", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="pbr-mat", width=256, height=256),
            headless=False,
            scene_hdr=True,
            scene_clear=(0.0, 0.0, 0.0, 1.0),
        )
        materiales = MaterialTable(engine.gfx)
        slot_izq = materiales.add(blanco())
        slot_der = materiales.add(blanco())
        if por_material:
            materiales.set_pbr(slot_izq, PbrParams(metallic=1.0, roughness=izquierda))
            materiales.set_pbr(slot_der, PbrParams(metallic=1.0, roughness=derecha))

        ojo = np.array([0.0, 1.5, 3.0], dtype=np.float32)
        feature = InstancedMeshFeature(
            engine.gfx, cube_mesh(), Pos, material_component=Mat, materials=materiales
        )
        feature.lights.clear()
        feature.lights.ambient = (0.02, 0.02, 0.02)
        feature.lights.add(
            Light(kind=LightKind.DIRECTIONAL, direction=(0.0, -0.316, 0.949), intensity=3.0)
        )
        vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
        feature.set_camera(vista @ perspective(0.9, 1.0, 0.1, 100.0), eye=ojo)
        feature.enable_pbr(PbrParams(metallic=1.0, roughness=0.45), eye=ojo)
        engine.add_feature(feature)
        engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

        def poblar(world):
            world.spawn(Pos(xyz=(-1.1, 0.0, 0.0)), Mat(slot=slot_izq))
            world.spawn(Pos(xyz=(1.1, 0.0, 0.0)), Mat(slot=slot_der))

        engine.start(scene=poblar)
        return engine, materiales, feature

    @classmethod
    def _dos_materiales(cls, **kwargs):
        """Monta la escena, la dibuja y devuelve las dos mitades del fotograma."""
        import numpy as np

        engine, _materiales, _feature = cls._montar_dos_cubos(**kwargs)
        try:
            for _ in range(3):
                stats = engine.step(1 / 60, tick=True)
            img = engine.scene_target.read().astype(np.float64)
        finally:
            engine.close()
        # La mitad izquierda es el cubo del material izquierdo; la derecha, el otro.
        mitad = img.shape[1] // 2
        return img[:, :mitad, 0], img[:, mitad:, 0], stats

    def test_dos_materiales_con_rugosidades_distintas_en_un_solo_draw(self) -> None:
        """**El criterio del PBR por material.** Un draw, dos acabados.

        Era la deuda #2 de la fase: los parámetros eran de escena, así que una
        escena entera compartía metalicidad y rugosidad. El estadístico es el
        **máximo especular**, que es donde la rugosidad se nota: a 0,10 la
        energía se concentra y a 0,80 se reparte.

        El sentido de la diferencia **está medido, no supuesto**: con esta luz y
        esta cámara el reflejo especular de esas caras no llega al ojo, así que
        el lóbulo estrecho de una rugosidad 0,10 deja el cubo casi negro (0,036)
        y el ancho de 0,80 sigue recogiendo energía (1,087). Treinta veces.

        Y dos brazos de control, porque uno solo no bastaría:

        - **Sin declarar nada por material** los dos cubos caen en los
          parámetros de escena y salen iguales: la geometría es simétrica.
        - **Intercambiando las dos rugosidades**, el lado brillante cambia de
          lado. Eso descarta cualquier explicación posicional: lo que manda es
          el material, no dónde está el cubo.
        """
        izq, der, stats = self._dos_materiales(izquierda=0.10, derecha=0.80)
        izq_sw, der_sw, _ = self._dos_materiales(izquierda=0.80, derecha=0.10)
        plano_a, plano_b, _ = self._dos_materiales(por_material=False)

        # Una tabla y dos instancias: los dos materiales van en la MISMA llamada
        # de dibujo. (`stats.draws` cuenta el frame entero, y ahí va también el
        # pase de tone mapping, que es de pantalla completa.)
        assert stats.tables == 1, f"los dos cubos deberían ir en una tabla y van en {stats.tables}"
        assert stats.instances == 2

        max_izq, max_der = float(izq.max()), float(der.max())
        assert max_der > 1.5 * max_izq, (
            f"el mate llega a {max_der:.4f} y el pulido a {max_izq:.4f}: la "
            f"rugosidad por material no está llegando al shader"
        )
        # Control 1: el brillo sigue a la rugosidad, no al lado.
        assert float(izq_sw.max()) > 1.5 * float(der_sw.max()), (
            f"al intercambiar las rugosidades el brillo no cambió de lado "
            f"({izq_sw.max():.4f} contra {der_sw.max():.4f}): manda la posición"
        )
        # Control 2: sin tabla, los dos son el mismo material de escena.
        control = abs(float(plano_a.max()) - float(plano_b.max()))
        assert control < 0.15 * max(float(plano_a.max()), 1e-9), (
            f"sin declarar nada por material los dos cubos ya difieren {control:.4f}: "
            f"la diferencia no la produce la tabla"
        )

    def test_cambiar_un_material_en_caliente_cambia_la_imagen(self) -> None:
        """Un botón que cambia el acabado de un material a media partida.

        Es el caso que la bandera de «sucia» existe para servir, y sin él la
        mutación que se la come sobrevivía: en un test que declara todo antes de
        arrancar, la tabla ya está sucia de fábrica y la primera subida la tapa.
        """
        import numpy as np

        from engine.render import MaterialTable, PbrParams

        engine, materiales, feature = self._montar_dos_cubos()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            antes = engine.scene_target.read().astype(np.float64)[:, :, 0].copy()

            materiales.set_pbr(0, PbrParams(metallic=1.0, roughness=0.95))
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            despues = engine.scene_target.read().astype(np.float64)[:, :, 0]
        finally:
            engine.close()
        assert isinstance(materiales, MaterialTable) and feature is not None
        dif = float(np.abs(despues - antes).max())
        assert dif > 0.05, (
            f"cambiar la rugosidad de un material en caliente movió {dif:.5f}: "
            f"la tabla no se está volviendo a subir"
        )

    def test_las_dos_tablas_de_material_crecen_juntas(self) -> None:
        """Diecisiete materiales: la de índices crece y la de PBR **también**.

        El criterio de la fase se llama «dieciséis materiales», así que con
        dieciséis nadie crece: la tabla nace con ese tamaño exacto. La mutación
        que deja la tabla de PBR sin crecer sobrevivía a todo el banco, y lo que
        produce es una lectura fuera de rango en el fragment shader.
        """
        from engine.render import MaterialTable, PbrParams

        engine = _motor()
        try:
            materiales = MaterialTable(engine.gfx)
            for _ in range(20):
                materiales.add()
            materiales.set_pbr(17, PbrParams(metallic=0.25, roughness=0.75))
            assert materiales.pbr_of(17).roughness == pytest.approx(0.75)
            assert materiales.pbr_table.size >= 20 * 16, (
                f"la tabla de PBR se quedó en {materiales.pbr_table.size} B para 20 materiales"
            )
        finally:
            engine.close()

    def test_un_material_sin_declarar_cae_en_los_de_escena(self) -> None:
        """Compatibilidad hacia atrás, y no por buena voluntad: es lo que evita
        que dieciséis materiales tengan que declararse todos para que uno pueda.

        `pbr_of` dice lo que hay declarado, y `None` es un valor legítimo."""
        from engine.render import MaterialTable, PbrParams

        engine = _motor()
        try:
            materiales = MaterialTable(engine.gfx)
            a = materiales.add()
            b = materiales.add()
            materiales.set_pbr(a, PbrParams(metallic=0.5, roughness=0.3))
            assert materiales.pbr_of(a) is not None
            assert materiales.pbr_of(a).roughness == pytest.approx(0.3)
            assert materiales.pbr_of(b) is None
            materiales.set_pbr(a, None)
            assert materiales.pbr_of(a) is None
            with pytest.raises(Exception, match="no registrado"):
                materiales.set_pbr(7, PbrParams())
        finally:
            engine.close()

    def test_un_metal_pulido_tiene_reflejo_especular(self) -> None:
        """Un metal a rugosidad 0,25 concentra energía en una zona pequeña.

        Es la firma que un difuso no puede producir: el máximo sube y el área
        que lo alcanza es una fracción del objeto.
        """
        con_pbr, _ = self._escena(True)
        cubierto = con_pbr[:, :, 0] > 0.001
        valores = con_pbr[:, :, 0][cubierto]
        maximo = float(valores.max())
        brillante = float(np.mean(valores > 0.5 * maximo))
        assert maximo > 0.2, f"el metal no refleja nada (máx {maximo:.4f})"
        assert brillante < 0.6, (
            f"el {brillante * 100:.1f} % del objeto está en el máximo: eso es un "
            f"difuso, no un especular"
        )
