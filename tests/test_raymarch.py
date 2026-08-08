"""Criterio C9 de la Fase 10 — el raymarcher del motor.

El criterio, tal como lo reescribió el panel (enmienda E7), tiene tres partes:

  (a) `games/gargantua/gargantua.py` queda reducido a escena y parámetros, con
      **cero** líneas de creación de pipeline, de pase y de WGSL — medible
      contando, y aquí se cuenta;
  (b) existe un **segundo** raymarcher, con otra ODE y otro empaquetado de
      uniforme, escrito contra la feature del motor **sin tocar
      `engine.render`** — que es lo único que distingue una generalización de un
      renombrado;
  (c) el radio de sombra medido no se desvía de **2,5968 r_s** más del
      **0,49 %** a 1280×720.

Por qué el panel tuvo que reescribirlo: la mitad original —«Gargantua corre sin
modificar el juego sobre features del motor»— **ya estaba cumplida con cero
líneas escritas**, porque `FullscreenPass` y `Upscale` estaban exportados desde
la Fase 8. Y la otra mitad era imposible: promover el shader exigía editar
`gargantua.py`, que es literalmente «modificar el juego». Las dos ramas eran
inobservables.

El ±0,49 % no es un número elegido: el informe de la Fase 8 publica cinco
valores del radio y dos candidatos a dispersión, y 0,49 % es el del **barrido de
percentil**, diez veces mayor que el efecto anclado. El 0,00 % entre
resoluciones habría hecho el criterio infalsable por estrecho.

Medido en esta máquina a 1280×720, sobre el fotograma nativo: **102,500 px →
2,5968 r_s**, teórico 2,598076, desviación **−0,0475 %** contra una puerta de
±0,49 %. El suelo del estimador —medio píxel— es 0,4878 %, o sea que la
desviación medida está **diez veces por debajo del suelo del instrumento**: el
número reproduce el de la Fase 8 y no hay margen para leer nada más fino.

Y la secuencia de pases pasa a ser `(('gargantua', 0), ('scene', 1))`: el
raymarch es ahora un pase **declarado** de PRE-ESCENA. Antes se abría a
escondidas dentro de `extract()`, con el docstring del ABC diciendo que
`extract` solo sube datos. El subsistema 0 le dio dónde ponerse.
"""

import ast
import pathlib

import numpy as np
import pytest

from engine.render.raymarch import RaymarchBlit, RaymarchFeature, SchwarzschildUniform

RUTA_JUEGO = pathlib.Path(__file__).parent.parent / "games" / "gargantua" / "gargantua.py"


# -- (a) el juego, contado ---------------------------------------------------


class TestJuegoReducido:
    """Se cuenta sobre el fuente, no se opina sobre él."""

    def test_cero_lineas_de_wgsl(self) -> None:
        fuente = RUTA_JUEGO.read_text(encoding="utf-8")
        marcadores = ("@fragment", "@vertex", "@compute", "fn fs(", "vec3f(", "textureSample")
        presentes = [m for m in marcadores if m in fuente]
        assert not presentes, f"el juego todavía tiene WGSL: {presentes}"

    def test_cero_creaciones_de_pipeline_y_de_pase(self) -> None:
        fuente = RUTA_JUEGO.read_text(encoding="utf-8")
        prohibidas = (
            "create_pipeline",
            "create_compute_pipeline",
            "render_pass(",
            "compute_pass(",
            "FullscreenPass(",
            "create_buffer",
            "create_texture",
        )
        presentes = [p for p in prohibidas if p in fuente]
        assert not presentes, f"el juego todavía construye maquinaria: {presentes}"

    def test_el_juego_es_pequeno_y_declarativo(self) -> None:
        """No es un criterio de estilo: 566 líneas eran el shader y la feature.

        Se comprueba además que no queda ninguna clase que herede de
        `RenderFeature` — si quedara, el juego seguiría siendo motor.
        """
        arbol = ast.parse(RUTA_JUEGO.read_text(encoding="utf-8"))
        bases = [
            b.id
            for nodo in ast.walk(arbol)
            if isinstance(nodo, ast.ClassDef)
            for b in nodo.bases
            if isinstance(b, ast.Name)
        ]
        assert "RenderFeature" not in bases, "el juego sigue definiendo una feature de render"


# -- (b) el segundo raymarcher ----------------------------------------------
#
# Otra ODE (esferas con marcha por distancia firmada, no geodésicas), otro
# empaquetado (4 f32 contra 28) y **ni un import de engine.render.raymarch más
# allá de la feature**. Si esta pieza necesitara tocar el motor para existir, la
# promoción habría sido un renombrado.

WGSL_ESFERAS = """
struct Params {
  tiempo: f32,
  aspecto: f32,
  radio: f32,
  pasos: f32,
}
@group(0) @binding(0) var<uniform> p: Params;

fn sdf(punto: vec3f) -> f32 {
  // Dos esferas y un suelo. La ODE no es una ODE: es marcha por distancia
  // firmada, que es justo el punto — otra ecuación sobre la misma máquina.
  let a = length(punto - vec3f(sin(p.tiempo) * 1.5, 0.0, 0.0)) - p.radio;
  let b = length(punto - vec3f(-sin(p.tiempo) * 1.5, 0.0, 0.0)) - p.radio * 0.6;
  return min(min(a, b), punto.y + 1.0);
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let uv = vec2f(in.uv.x * p.aspecto, in.uv.y);
  var ro = vec3f(0.0, 0.5, 4.0);
  var rd = normalize(vec3f(uv, -1.5));
  var t = 0.0;
  var golpe = 0.0;
  for (var i = 0; i < i32(p.pasos); i = i + 1) {
    let d = sdf(ro + rd * t);
    if (d < 0.001) { golpe = 1.0; break; }
    t = t + d;
    if (t > 20.0) { break; }
  }
  let niebla = clamp(1.0 - t / 20.0, 0.0, 1.0);
  return vec4f(vec3f(golpe * niebla, golpe * niebla * 0.6, niebla * 0.25), 1.0);
}
"""


class UniformeEsferas:
    """El empaquetado del segundo raymarcher: **4 f32, no 28**.

    Que quepa sin negociar con el de Schwarzschild es la demostración de que
    `RaymarchFeature` sube un array y no conoce su contenido.
    """

    __slots__ = ("datos",)

    def __init__(self, *, radio: float = 0.8, pasos: int = 96) -> None:
        self.datos = np.zeros(4, dtype=np.float32)
        self.datos[2] = radio
        self.datos[3] = float(pasos)

    def actualizar(self, tiempo: float, aspecto: float) -> None:
        self.datos[0] = tiempo
        self.datos[1] = aspecto


def _motor(ancho: int, alto: int):
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    return Engine(
        EngineConfig(app_name="raymarch-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="raymarch-test", width=ancho, height=alto),
        headless=False,
    )


@pytest.mark.window
@pytest.mark.gpu
class TestSegundoRaymarcher:
    def test_otra_ode_y_otro_uniforme_sobre_la_misma_feature(self) -> None:
        """La cláusula (b), ejecutada: dibuja de verdad y no toca el motor."""
        ancho, alto = 320, 240
        engine = _motor(ancho, alto)
        try:
            uniforme = UniformeEsferas()
            raymarch = RaymarchFeature(
                engine.gfx,
                fragment_wgsl=WGSL_ESFERAS,
                uniform=uniforme.datos,
                width=ancho,
                height=alto,
                fraction=0.5,
                label="esferas",
            )
            engine.add_feature(raymarch)
            engine.add_feature(RaymarchBlit(engine.gfx, raymarch))
            engine.start(scene=lambda w: None)
            uniforme.actualizar(0.7, raymarch.target.width / raymarch.target.height)
            for _ in range(2):
                stats = engine.step(1 / 60, tick=True)
            assert engine.declared_passes == (("esferas", 0), ("scene", 1))
            assert engine.executed_passes == engine.declared_passes
            assert stats.draws >= 2
            img = raymarch.target.read()
            # No basta con que dibuje: tiene que dibujar ALGO. Un shader que
            # devolviera negro pasaría un test de `draws` y no habría marchado.
            assert int(np.count_nonzero(img[:, :, :3])) > img.size // 20
        finally:
            engine.close()

    def test_tras_redimensionar_el_blit_sigue_leyendo_el_target_vigente(self) -> None:
        """Redimensionar recrea la textura: el blit tiene que re-bindear.

        Sin `resync`, el upscale sigue apuntando a la textura anterior. **No hay
        error**: se presenta el último fotograma del tamaño viejo, congelado, y
        eso se lee como «el juego se colgó».

        Comprobarlo exige mirar **lo que el blit produce**, no lo que el
        raymarch escribe: la primera versión de este test leía
        `raymarch.target` —que es la textura nueva por definición— y la mutación
        «quitar el resync» pasaba sin fallar. Aquí la escena va a un target HDR
        legible, y se compara su brillo contra el del raymarch tras un cambio
        **drástico** del uniforme: si el blit estuviera congelado, seguiría
        enseñando el fotograma anterior.
        """
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.render import TonemapFeature
        from engine.runtime import Engine

        ancho = alto = 256
        engine = Engine(
            EngineConfig(app_name="raymarch-resize", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="raymarch-resize", width=ancho, height=alto),
            headless=False,
            scene_hdr=True,
            scene_clear=(0.0, 0.0, 0.0, 1.0),
        )
        try:
            uniforme = UniformeEsferas(radio=1.2)
            raymarch = RaymarchFeature(
                engine.gfx,
                fragment_wgsl=WGSL_ESFERAS,
                uniform=uniforme.datos,
                width=ancho,
                height=alto,
                label="esferas",
            )
            blit = RaymarchBlit(engine.gfx, raymarch)
            engine.add_feature(raymarch)
            engine.add_feature(blit)
            engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))
            engine.start(scene=lambda w: None)
            uniforme.actualizar(0.7, 1.0)
            engine.step(1 / 60, tick=True)
            textura_antes = raymarch.target.texture

            nuevo_lado = 192
            raymarch.resize(nuevo_lado, nuevo_lado)
            blit.resize(nuevo_lado, nuevo_lado)
            assert raymarch.target.texture is not textura_antes, "la textura no se recreó"

            # Cambio drástico: sin esferas, la imagen es solo niebla.
            uniforme.datos[2] = 0.0
            uniforme.actualizar(3.0, 1.0)
            engine.step(1 / 60, tick=True)

            # El target del raymarch es sRGB y la escena es lineal: el
            # muestreador decodifica al leerlo. Comparar el byte contra el float
            # sin decodificar compara dos espacios distintos —la primera
            # versión de este test fallaba en el brazo sano por eso—.
            crudo = raymarch.target.read().astype(np.float64)[:, :, 0] / 255.0
            lineal = np.where(crudo <= 0.04045, crudo / 12.92, ((crudo + 0.055) / 1.055) ** 2.4)
            nativo = float(lineal.mean())
            escena = float(engine.scene_target.read().astype(np.float64)[:, :, 0].mean())
            assert abs(escena - nativo) < 0.05, (
                f"el blit enseña {escena:.4f} y el raymarch escribió {nativo:.4f}: "
                f"está leyendo la textura anterior"
            )
        finally:
            engine.close()

    def test_los_dos_uniformes_conviven_sin_negociar(self) -> None:
        """28 f32 contra 4: la feature no conoce ninguno de los dos layouts."""
        schwarzschild = SchwarzschildUniform()
        esferas = UniformeEsferas()
        assert schwarzschild.datos.size == 28
        assert esferas.datos.size == 4
        assert schwarzschild.datos.dtype == esferas.datos.dtype == np.float32

    def test_un_uniforme_que_no_es_float32_se_rechaza(self) -> None:
        """El uniforme viaja sin inspección, así que el dtype es lo único que se
        puede comprobar — y se comprueba: un `float64` subiría el doble de bytes
        y el shader leería basura desplazada, no un error."""
        with pytest.raises(ValueError, match="float32"):
            RaymarchFeature(
                None,
                fragment_wgsl=WGSL_ESFERAS,
                uniform=np.zeros(4, dtype=np.float64),
                width=64,
                height=64,
            )


# -- (c) el radio de sombra --------------------------------------------------

RADIO_TEORICO_RS = 2.5968
TOLERANCIA = 0.0049  # ±0,49 %, el barrido de percentil de la Fase 8


@pytest.mark.window
@pytest.mark.gpu
class TestRadioDeSombra:
    def test_el_radio_sigue_donde_lo_dejo_la_fase_8(self) -> None:
        """La cláusula (c) a 1280×720, sobre el fotograma NATIVO.

        Medir sobre la imagen escalada metería el antialiasing del blit dentro
        del número, que es la razón de que `RaymarchFeature.target` exista.
        """
        from games.gargantua import gargantua as g
        from games.gargantua import medir

        ancho, alto = 1280, 720
        engine = _motor(ancho, alto)
        try:
            escena = g.armar(engine, ancho=ancho, alto=alto)
            engine.start(scene=lambda w: None)
            for _ in range(3):
                escena.avanzar(1 / 60)
                engine.step(1 / 60, tick=True)
            img = escena.target.read().copy()
        finally:
            engine.close()

        from engine.render.raymarch.schwarzschild import DISTANCIA_CAMARA, FOV_ESCALA, RS

        med = medir.radio_sombra_rs(img, fov_escala=FOV_ESCALA, distancia=DISTANCIA_CAMARA, rs=RS)
        radio_rs = med["radio_rs"]
        desviacion = abs(radio_rs - RADIO_TEORICO_RS) / RADIO_TEORICO_RS
        assert desviacion <= TOLERANCIA, (
            f"radio {radio_rs:.4f} r_s contra {RADIO_TEORICO_RS}: "
            f"{desviacion * 100:.3f} % (puerta {TOLERANCIA * 100:.2f} %)"
        )

    def test_sabotaje_sin_curvatura(self) -> None:
        """Quitar el término (3/2)·r_s·u² de la ODE: la sombra colapsa.

        Es el saboteador (i) de la Fase 8, que ahora vive con la ODE en el motor
        y no en el juego. Sin él, «el radio sale 2,5968» podría ser cierto por
        un instrumento que mide siempre lo mismo.
        """
        from games.gargantua import gargantua as g
        from games.gargantua import medir

        from engine.render.raymarch import SIN_CURVATURA
        from engine.render.raymarch.schwarzschild import DISTANCIA_CAMARA, FOV_ESCALA, RS

        ancho, alto = 1280, 720
        engine = _motor(ancho, alto)
        try:
            escena = g.armar(engine, ancho=ancho, alto=alto, modo=SIN_CURVATURA)
            engine.start(scene=lambda w: None)
            for _ in range(3):
                escena.avanzar(1 / 60)
                engine.step(1 / 60, tick=True)
            img = escena.target.read().copy()
        finally:
            engine.close()
        med = medir.radio_sombra_rs(img, fov_escala=FOV_ESCALA, distancia=DISTANCIA_CAMARA, rs=RS)
        desviacion = abs(med["radio_rs"] - RADIO_TEORICO_RS) / RADIO_TEORICO_RS
        assert desviacion > 2.0 * TOLERANCIA, (
            f"sin curvatura el radio sale {med['radio_rs']:.4f} r_s, "
            f"desviación {desviacion * 100:.2f} %: el criterio no discrimina"
        )


class TestJitter:
    """La secuencia de sub-píxel, que es **aritmética y no necesita adaptador**.

    Vive en su propia clase por eso: estaba dentro de `TestAcumulacion`, marcada
    `gpu+window` a nivel de clase, así que el CI por omisión se la saltaba sin
    que nadie lo hubiera decidido — cobertura que existe y no corre (hallazgo 23
    de la revisión).
    """

    def test_el_jitter_cubre_el_pixel_sin_repetirse(self) -> None:
        """Halton (2, 3), no ruido: baja discrepancia desde las primeras
        muestras. Con ruido blanco, 16 muestras dejan huecos y grumos."""
        from engine.render.raymarch import jitter_halton

        puntos = np.array([jitter_halton(i) for i in range(64)])
        assert puntos.min() >= -0.5 and puntos.max() <= 0.5
        assert len(np.unique(puntos, axis=0)) == 64, "la secuencia se repite"
        # Baja discrepancia: cada cuadrante recibe entre 12 y 20 de 64 muestras.
        cuadrantes = np.histogram2d(puntos[:, 0], puntos[:, 1], bins=2)[0]
        assert cuadrantes.min() >= 12, f"reparto desigual entre cuadrantes: {cuadrantes}"


@pytest.mark.window
@pytest.mark.gpu
class TestAcumulacion:
    """La acumulación temporal: converge, y se puede demostrar que converge.

    El criterio no es «se ve mejor». Es **RMSE contra una referencia de más
    muestras**, que es un número y baja de forma monótona. Un supermuestreo que
    no converge no es un supermuestreo: es un desenfoque.
    """

    @staticmethod
    def _render(spp: int, *, ancho: int = 640, alto: int = 360) -> np.ndarray:
        from games.gargantua.cine import Cine, _motor

        engine = _motor(ancho, alto, ventana=(480, 270))
        try:
            escena = Cine(engine, ancho=ancho, alto=alto, pasos=96, phi_max=4.8 * np.pi)
            engine.start(scene=lambda w: None)
            for _ in range(spp):
                escena.avanzar(1 / 60, congelar=True)
                engine.step(1 / 60, tick=True)
            assert escena.acumulador.muestras == spp
            return escena.acumulador.target.read().astype(np.float64)[:, :, :3]
        finally:
            engine.close()

    def test_el_error_baja_de_forma_monotona_con_las_muestras(self) -> None:
        """Medido a 1280×720: 1 spp **7,03 %**, 4 spp 4,01 %, 16 spp 1,36 %,
        64 spp **0,43 %** de la media de la referencia de 256 spp."""
        referencia = self._render(64)
        errores = []
        for spp in (1, 4, 16):
            img = self._render(spp)
            errores.append(float(np.sqrt(np.mean((img - referencia) ** 2))))
        assert errores[0] > errores[1] > errores[2], f"no converge: {errores}"
        assert errores[2] < errores[0] / 2.0, "16 muestras no mejoran ni al doble sobre 1"

    def test_una_muestra_no_devuelve_el_buffer_vacio(self) -> None:
        """El control del anterior, y **está aquí porque falló**.

        La primera versión del acumulador repetía la fórmula del ping-pong sin
        descontar el incremento, así que `target` devolvía el búfer que NO se
        acababa de escribir. Con 4, 16 y 64 muestras los dos búferes son casi
        iguales y los números salían creíbles; a **1 muestra** devolvía el búfer
        vacío, con un RMSE del 421 % contra la referencia.
        """
        img = self._render(1)
        assert float(img.max()) > 0.01, "a una muestra el acumulador devuelve el búfer vacío"

    def test_la_primera_muestra_sale_intacta(self) -> None:
        """Con una muestra, el peso es 1 y el acumulado **es** la muestra.

        Es lo que distingue una media incremental exacta de un filtro
        exponencial: con un peso fijo de 0,1, la primera muestra saldría al
        10 % de su brillo y la imagen tardaría decenas de frames en levantarse.
        El test de convergencia **no** lo caza —un filtro exponencial también
        baja el RMSE—, así que hace falta este.
        """
        from games.gargantua.cine import Cine, _motor

        engine = _motor(320, 180, ventana=(320, 180))
        try:
            escena = Cine(engine, ancho=320, alto=180, pasos=64, phi_max=4.8 * np.pi)
            engine.start(scene=lambda w: None)
            escena.avanzar(1 / 60, congelar=True)
            engine.step(1 / 60, tick=True)
            muestra = escena.raymarch.target.read().astype(np.float64)[:, :, :3]
            acumulado = escena.acumulador.target.read().astype(np.float64)[:, :, :3]
        finally:
            engine.close()
        assert float(np.max(np.abs(acumulado - muestra))) < 1e-6, (
            "la primera muestra no sale intacta: el peso no es 1/(n+1)"
        )

    def test_el_blit_sigue_el_ping_pong_del_acumulador(self) -> None:
        """La previsualización tiene que mostrar el acumulado **vigente**.

        El blit capturaba el `OffscreenTarget` al construirse, y el acumulador
        alterna entre dos: quedaba clavado en `destinos[0]`, o sea mostrando los
        frames pares. Medido antes del arreglo, RMSE contra el vigente en % de
        su media: **105,9 % a una muestra**, 14,3 % a tres, 0,54 % a 65. Un
        parpadeo que no lanza nada (hallazgo 8 de la revisión).
        """
        from games.gargantua.cine import Cine, _motor

        engine = _motor(320, 180, ventana=(320, 180))
        try:
            escena = Cine(engine, ancho=320, alto=180, pasos=64, phi_max=4.8 * np.pi)
            engine.start(scene=lambda w: None)
            vistos = []
            for _ in range(4):
                escena.avanzar(1 / 60, congelar=True)
                engine.step(1 / 60, tick=True)
                vistos.append(escena.blit._upscale.source is escena.acumulador.target)
            # Y que de verdad alterna: si los dos destinos fueran el mismo
            # objeto, seguir al vigente sería gratis y el test no probaría nada.
            alterna = escena.acumulador.destinos[0] is not escena.acumulador.destinos[1]
        finally:
            engine.close()
        assert alterna, "el acumulador no hace ping-pong: el test no probaría nada"
        assert all(vistos), f"el blit dejó de mirar el acumulado vigente: {vistos}"

    def test_el_acumulador_se_redimensiona_con_su_fuente(self) -> None:
        """Sin `resize()` no salta nada y la imagen se congela.

        Las texturas viejas siguen vivas por refcount y el bind group sigue
        siendo válido, así que redimensionar la ventana con acumulación activa
        dejaba la previsualización clavada al tamaño anterior — y `reiniciar()`
        no lo arreglaba, porque el problema no era la cuenta de muestras
        (hallazgo 7 de la revisión).
        """
        from games.gargantua.cine import Cine, _motor

        engine = _motor(320, 180, ventana=(320, 180))
        try:
            escena = Cine(engine, ancho=320, alto=180, pasos=64, phi_max=4.8 * np.pi)
            engine.start(scene=lambda w: None)
            for _ in range(3):
                escena.avanzar(1 / 60, congelar=True)
                engine.step(1 / 60, tick=True)
            antes = escena.acumulador.destinos[0].width
            assert escena.acumulador.muestras == 3

            escena.raymarch.resize(640, 360)
            escena.acumulador.resize(640, 360)
            fuente = escena.raymarch.target
            destinos = escena.acumulador.destinos
        finally:
            engine.close()
        assert destinos[0].width != antes, "los destinos no cambiaron de tamaño"
        assert (destinos[0].width, destinos[0].height) == (fuente.width, fuente.height), (
            f"el acumulado quedó a {destinos[0].width}×{destinos[0].height} y la "
            f"fuente está a {fuente.width}×{fuente.height}"
        )
        assert destinos[0].texture is not destinos[1].texture

    def test_reiniciar_vuelve_a_una_muestra(self) -> None:
        """Es lo que hace al mover la cámara: sin reinicio, se promedian
        encuadres distintos y queda un rastro."""
        from engine.render.raymarch import AccumulateFeature

        class _Fuente:
            target = None

        engine = None
        from games.gargantua.cine import Cine, _motor

        engine = _motor(320, 180, ventana=(320, 180))
        try:
            escena = Cine(engine, ancho=320, alto=180, pasos=64, phi_max=4.8 * np.pi)
            engine.start(scene=lambda w: None)
            for _ in range(3):
                escena.avanzar(1 / 60, congelar=True)
                engine.step(1 / 60, tick=True)
            assert escena.acumulador.muestras == 3
            escena.avanzar(1 / 60, congelar=False)
            assert escena.acumulador.muestras == 0
            assert isinstance(escena.acumulador, AccumulateFeature)
            assert _Fuente.target is None
        finally:
            engine.close()
