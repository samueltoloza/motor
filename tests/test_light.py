"""Criterio C10 de la Fase 10 — iluminación.

El criterio falla si (a) la irradiancia recibida por una superficie no sigue la
ley del inverso del cuadrado dentro del **1 %** sobre un barrido de distancia de
al menos una década, o (b) el número de luces activas no es un observable
publicado. El sabotaje declarado es la **caída lineal** en vez de cuadrática.

Cómo se mide, y por qué así. El instrumento es un **pase de pantalla completa
que ejecuta el WGSL de `engine.light` sin tocarlo**: cada columna de píxeles es
una distancia distinta, espaciada logarítmicamente sobre una década, y el
fotograma sale en RGBA16_FLOAT —el camino HDR que abrió el subsistema 0—. La
referencia NO es otro shader ni un espejo en Python de la misma cuenta: es la
ley analítica `E = I/d²` en float64. Un instrumento que solo se puede comparar
contra su propia salida no comprueba nada, que es la lección literal de la
Fase 8.

Números medidos en esta máquina (256 puntos, década 1,0 → 10,0, I = 10,0):

| Modelo | `E·d²` mín | `E·d²` máx | Desviación máx |
|---|---|---|---|
| `1/d²` (sano) | 9,9905 | 10,0000 | **0,0950 %** |
| `1/d` (saboteado) | 10,0431 | 99,4917 | **894,9171 %** |

La desviación del sano —0,0950 %— **coincide con el suelo de cuantización de
F16** (0,098 % según el panel): el error del modelo queda por debajo de lo que
el instrumento distingue, y la puerta del 1 % tiene diez veces ese suelo de
margen. El sabotaje separa **9.420×**, no 2×.
"""

import numpy as np
import pytest

from engine.light import (
    FLOATS_PER_LIGHT,
    MAX_LIGHTS,
    Light,
    LightKind,
    LightSet,
    wgsl_lighting,
)

# -- sin GPU: el empaquetado -------------------------------------------------


class TestEmpaquetado:
    def test_la_cabecera_lleva_ambiente_y_cuenta(self) -> None:
        """Cuenta y datos viajan en el MISMO buffer.

        Con el contador en un uniform aparte, subir uno y no el otro no falla:
        la luz 3 ilumina con los datos de la 2.
        """
        s = LightSet(ambient=(0.1, 0.2, 0.3))
        assert s.count == 0
        assert s.data[0, 3] == 0.0
        s.add(Light(position=(1.0, 2.0, 3.0), intensity=4.0))
        assert s.count == 1
        assert s.data[0, 3] == 1.0
        assert np.allclose(s.data[0, 0:3], [0.1, 0.2, 0.3])

    def test_el_color_va_premultiplicado_por_la_intensidad(self) -> None:
        s = LightSet()
        s.add(Light(color=(0.5, 0.25, 1.0), intensity=8.0))
        assert np.allclose(s.data[1, 4:7], [4.0, 2.0, 8.0])

    def test_una_direccional_guarda_la_direccion_normalizada(self) -> None:
        s = LightSet()
        s.add(Light(kind=LightKind.DIRECTIONAL, direction=(0.0, -2.0, 0.0)))
        assert np.allclose(s.data[1, 0:3], [0.0, -1.0, 0.0])
        assert s.data[1, 3] == float(LightKind.DIRECTIONAL)

    def test_clear_borra_la_cuenta_tambien_en_el_buffer(self) -> None:
        """`count` en Python y `lights[0].w` en el buffer no pueden discrepar:
        el shader lee el segundo y los tests el primero."""
        s = LightSet()
        s.add(Light())
        s.clear()
        assert s.count == 0
        assert s.data[0, 3] == 0.0

    def test_pasarse_de_capacidad_lanza(self) -> None:
        """Se llena hasta `MAX_LIGHTS` y la siguiente se rechaza.

        Antes esto se probaba con `capacity=2`, que era barato pero medía otra
        cosa: la capacidad menor no existe desde que la guarda la rechaza —el
        WGSL declara un array fijo de 16 y una capacidad menor deja el 88 % del
        array sin respaldo (hallazgo 17 de la revisión)—.
        """

        s = LightSet()
        for _ in range(MAX_LIGHTS):
            s.add(Light())
        with pytest.raises(ValueError, match="lleno"):
            s.add(Light())

    def test_la_capacidad_vuelve_a_ser_un_parametro(self) -> None:
        """**Subsistema 37 de la Fase 12.** El shader ya no tiene tamaño fijo.

        En la Fase 10 esto se rechazaba, y con razón: el WGSL emitía un
        `array<vec4f, 34u>` y una capacidad de 2 dejaba el 88 % del array sin
        memoria detrás. Ahora el array es de tamaño dinámico y el shader lee su
        longitud con `arrayLength`, así que la capacidad es del llamante.

        El panel midió que el 16 no salía de ningún límite: el buffer es storage
        y **65.536 luces compilan y ejecutan**. Lo que no escala es el bucle por
        píxel, y eso lo arregla el clustering.
        """
        for capacidad in (1, 2, 16, 256, 4096):
            s = LightSet(capacity=capacidad)
            assert s.capacity == capacidad
            assert s.nbytes == (capacidad + 1) * FLOATS_PER_LIGHT * 4

    def test_una_capacidad_imposible_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="al menos una luz"):
            LightSet(capacity=0)

    def test_el_default_no_esta_congelado_en_la_firma(self) -> None:
        """La trampa que el panel encontró y que 37 tenía que quitar primero.

        `LightSet.__init__(capacity=MAX_LIGHTS)` evalúa la constante **al
        importar**. Con la guarda vieja, subir la constante después hacía que el
        propio valor por omisión fuese rechazado y fallaban **todos** los
        llamantes a la vez. Hoy el default es un número y no una cota, así que
        subirlo no puede romper nada.
        """
        import inspect

        from engine.light import DEFAULT_LIGHTS

        firma = inspect.signature(LightSet.__init__)
        assert firma.parameters["capacity"].default == DEFAULT_LIGHTS
        # Y lo que importa: el default NO se valida contra sí mismo.
        assert LightSet().capacity == DEFAULT_LIGHTS
        assert LightSet(capacity=DEFAULT_LIGHTS * 4).capacity == DEFAULT_LIGHTS * 4

    def test_una_direccional_sin_direccion_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="dirección nula"):
            Light(kind=LightKind.DIRECTIONAL, direction=(0.0, 0.0, 0.0))

    def test_intensidad_negativa_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="intensity negativa"):
            Light(intensity=-1.0)

    def test_el_wgsl_no_hornea_ningun_limite_de_luces(self) -> None:
        """**Subsistema 37.** El array es de tamaño dinámico.

        Antes el shader declaraba `array<vec4f, 34u>` con `MAX_LIGHTS` dentro, y
        el docstring del módulo lo defendía: la constante era «a la vez el array,
        el buffer y el bucle». El problema es que ese número no salía de ningún
        límite del dispositivo — era arbitrario, y el clustering necesitaba
        subirlo. Con `arrayLength` no hay nada que subir.
        """
        wgsl = wgsl_lighting(group=0, binding=5)
        assert "@group(0) @binding(5)" in wgsl
        assert "array<vec4f>" in wgsl, "el array tiene que ser de tamaño dinámico"
        assert "arrayLength" in wgsl
        # Se miran las líneas de CÓDIGO, no los comentarios: el WGSL explica
        # por qué el límite se fue, y esa explicación tiene que poder nombrarlo.
        codigo = [
            linea
            for linea in wgsl.splitlines()
            if linea.strip() and not linea.strip().startswith("//")
        ]
        assert not [linea for linea in codigo if "MAX_LIGHTS" in linea], (
            "queda un límite de luces horneado en el shader"
        )
        assert not [linea for linea in codigo if "array<vec4f," in linea], (
            "queda un array de tamaño fijo"
        )

    def test_el_wgsl_expone_la_indireccion_de_luces_visibles(self) -> None:
        """La pieza que hace posible Forward+ sin tocar los bucles.

        Un shader no itera «las luces»: itera las que le tocan. Con la
        indirección, el clustering cambia de dónde sale la lista y ningún
        consumidor se entera — que es lo que hace falsable a C3 sin depender de
        que dos implementaciones coincidan.
        """
        wgsl = wgsl_lighting()
        assert "fn visible_light_count(" in wgsl
        assert "fn visible_light_index(" in wgsl
        # Y el bucle de `lighting_direct` pasa por ella, no por `light_count`.
        cuerpo = wgsl.split("fn lighting_direct(")[1]
        assert "visible_light_count(" in cuerpo
        assert "visible_light_index(" in cuerpo


# -- con GPU: la ley ---------------------------------------------------------

ANCHO, ALTO = 256, 4
D0, D1 = 1.0, 10.0  # una década exacta
INTENSIDAD = 10.0

WGSL_SONDA = """
struct Probe {
  d0: f32,
  d1: f32,
  pad0: f32,
  pad1: f32,
}
@group(0) @binding(0) var<uniform> probe: Probe;

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  // `in.uv.x` es la x de recorte, así que en el centro del píxel k vale
  // exactamente (k+0,5)/ancho tras el remapeo: la distancia se reconstruye en
  // Python sin depender de cómo interpole nadie.
  let t = clamp(in.uv.x * 0.5 + 0.5, 0.0, 1.0);
  let d = probe.d0 * pow(probe.d1 / probe.d0, t);
  let p = vec3f(0.0, 0.0, -d);
  let n = vec3f(0.0, 0.0, 1.0);
  // El tercer argumento es la coordenada de fragmento, que la indirección de
  // luces visibles necesita para saber a qué clúster pertenece este píxel. En
  // modo directo se ignora, pero la firma es la misma en los dos modos: es lo
  // que hace que C3 compare una implementación consigo misma.
  return vec4f(lighting_sum(p, n, in.clip), d);
}
"""


def _distancias() -> np.ndarray:
    """Las mismas distancias que calcula el shader, en float64."""
    t = (np.arange(ANCHO, dtype=np.float64) + 0.5) / ANCHO
    return D0 * (D1 / D0) ** t


def _sondear(gfx, lights: LightSet, *, wgsl_luz: str | None = None) -> np.ndarray:
    """Ejecuta la sonda y devuelve el fotograma `(alto, ancho, 4)` en float64.

    `wgsl_luz` permite inyectar una versión saboteada del shader de luces sin
    tocar `engine.light`: el sabotaje tiene que poder ejecutarse, no imaginarse.
    """
    from engine.render import FullscreenPass, OffscreenTarget
    from engine.rhi import (
        Binding,
        BindingType,
        BufferUsage,
        ShaderStage,
        TextureFormat,
    )

    destino = OffscreenTarget(
        gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA16_FLOAT, label="sonda-luz"
    )
    probe = np.array([D0, D1, 0.0, 0.0], dtype=np.float32)
    ub = gfx.create_buffer(
        size=probe.nbytes, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="sonda-probe"
    )
    sb = gfx.create_buffer(
        size=lights.nbytes, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="sonda-luces"
    )
    gfx.write_buffer(ub, probe)
    gfx.write_buffer(sb, lights.data)
    pase = FullscreenPass(
        gfx,
        fragment_wgsl=(wgsl_luz if wgsl_luz is not None else wgsl_lighting(group=0, binding=1))
        + WGSL_SONDA,
        bindings=(
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            Binding(slot=1, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.FRAGMENT),
        ),
        entries=(ub, sb),
        color_format=TextureFormat.RGBA16_FLOAT,
        label="sonda-luz",
    )
    frame = gfx.begin_frame()
    assert frame is not None
    rp = frame.render_pass(colors=(destino.attachment(),), label="sonda-luz")
    pase.draw(rp)
    rp.end()
    frame.finish()
    return destino.read().astype(np.float64)


def _gfx_de_pruebas():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="luz-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="luz-test", width=320, height=200),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _puntual() -> LightSet:
    """Una luz de punto en el origen, sin ambiente y sin corte.

    Sin corte **a propósito**: la ventana de `range` deja de ser 1/d² cerca del
    borde por diseño, y medir la ley con la ventana puesta sería medir la
    ventana. Sin ambiente porque el ambiente es una constante aditiva que
    aplanaría la curva y haría el criterio más fácil de pasar.
    """
    s = LightSet(ambient=(0.0, 0.0, 0.0))
    s.add(Light(position=(0.0, 0.0, 0.0), color=(1.0, 1.0, 1.0), intensity=INTENSIDAD))
    return s


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioC10:
    def test_la_irradiancia_sigue_el_inverso_del_cuadrado(self) -> None:
        """La cláusula (a): `E·d²` tiene que ser constante dentro del 1 %."""
        engine = _gfx_de_pruebas()
        try:
            img = _sondear(engine.gfx, _puntual())
        finally:
            engine.close()
        d = _distancias()
        # La fila es indiferente (el shader no depende de y): se toma la 0 y se
        # comprueba que las otras coinciden, que es la forma barata de detectar
        # que el mapeo de uv no es el que se cree.
        assert np.allclose(img[0, :, 0], img[-1, :, 0], rtol=1e-3)

        # La distancia que el shader usó, recuperada del canal alfa: valida el
        # mapeo contra la reconstrucción de Python en vez de darlo por hecho.
        d_gpu = img[0, :, 3]
        assert np.max(np.abs(d_gpu - d) / d) < 2e-3, "el mapeo de distancia no es el que se cree"

        e = img[0, :, 0]
        producto = e * d * d
        desviacion = np.max(np.abs(producto - INTENSIDAD)) / INTENSIDAD
        assert desviacion <= 0.01, f"E·d² se desvía {desviacion * 100:.3f} % (puerta 1 %)"
        # Medido: 0,0950 %, que es el suelo de F16. Esta segunda cota existe
        # para que una regresión que meta un 0,9 % —dentro de la puerta pero
        # diez veces el suelo— no pase como si nada.
        assert desviacion <= 0.002, (
            f"E·d² se desvía {desviacion * 100:.4f} %, muy por encima del suelo de F16"
        )

    def test_suelo_del_instrumento_muy_por_debajo_de_la_puerta(self) -> None:
        """El piso de cuantización de F16 en este rango, medido y publicado.

        Sin este número, un 0,9 % de desviación no se sabe si es el modelo o el
        formato. Medido aquí: el escalón relativo de F16 (11 bits de mantisa).
        """
        e = np.float16(INTENSIDAD / 4.0)
        escalon = float(np.spacing(e)) / float(e)
        assert escalon < 0.002, f"el escalón de F16 es {escalon * 100:.4f} %"

    def test_sabotaje_caida_lineal(self) -> None:
        """**El sabotaje que exige C10.** `1/d` en vez de `1/d²`.

        Separa por décadas, no por un 2×: sobre una década la desviación pasa de
        décimas de porcentaje a cientos por ciento. Por eso el barrido de
        distancia no es opcional — en un solo punto los dos modelos se pueden
        hacer coincidir eligiendo la intensidad.
        """
        sano = wgsl_lighting(group=0, binding=1)
        saboteado = sano.replace("var atten = 1.0 / dist2;", "var atten = inverseSqrt(dist2);")
        assert saboteado != sano, "el sabotaje no se aplicó: la línea cambió de forma"

        engine = _gfx_de_pruebas()
        try:
            img_sana = _sondear(engine.gfx, _puntual())
            img_rota = _sondear(engine.gfx, _puntual(), wgsl_luz=saboteado)
        finally:
            engine.close()
        d = _distancias()
        desv = lambda e: np.max(np.abs(e * d * d - INTENSIDAD)) / INTENSIDAD  # noqa: E731
        d_sana, d_rota = desv(img_sana[0, :, 0]), desv(img_rota[0, :, 0])
        assert d_sana <= 0.01
        # Medido: sano 0,0950 % contra saboteado 894,9171 % → separación 9.420×.
        assert d_rota > 2.0, f"la caída lineal solo se desvía {d_rota * 100:.1f} %"
        assert d_rota / max(d_sana, 1e-9) > 2.0, "el sabotaje no separa por 2× del sano"

    def test_cero_luces_da_exactamente_el_ambiente(self) -> None:
        """La cláusula (b): el número de luces es observable **y lo usa el shader**.

        Un conjunto vacío con ambiente 0,3 tiene que dar 0,3 exacto. Si el bucle
        leyera un contador desincronizado, aquí saldría luz de una luz que no
        existe — con basura del buffer, que es peor que negro.
        """
        s = LightSet(ambient=(0.3, 0.3, 0.3))
        assert s.count == 0
        engine = _gfx_de_pruebas()
        try:
            img = _sondear(engine.gfx, s)
        finally:
            engine.close()
        assert np.allclose(img[:, :, 0], 0.3, atol=1e-3)

    def test_la_luz_por_defecto_es_la_constante_vieja(self) -> None:
        """La iluminación cambia de sitio, no cambia la imagen.

        El shader viejo hacía `0.25 + 0.75·max(dot(n, L), 0)` con
        `L = normalize(0.4, 0.85, 0.35)`. Se comprueba contra esa fórmula en
        float64, no contra otra corrida del mismo shader. Si esto fallara, las
        imágenes de referencia de las Fases 5c y 6 dejarían de comparar.
        """
        from engine.render.instanced import default_light_set

        s = default_light_set()
        assert s.count == 1
        assert s.ambient == pytest.approx((0.25, 0.25, 0.25))
        esperado = -np.array([0.4, 0.85, 0.35]) / np.linalg.norm([0.4, 0.85, 0.35])
        assert np.allclose(s.data[1, 0:3], esperado, atol=1e-6)
        assert np.allclose(s.data[1, 4:7], 0.75)
        assert s.data[1, 3] == float(LightKind.DIRECTIONAL)
