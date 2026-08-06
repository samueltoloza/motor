"""Tests de la Fase 8.

**Casi todo lo que hay aquí corre sin GPU**, y es deliberado: los instrumentos
del criterio A y B entran imágenes y sacan números, así que se pueden probar
contra fotogramas sintéticos de radio **conocido**. Un instrumento que solo se
puede probar contra la imagen que produce el shader no se puede probar.

Lo que sí exige ventana va marcado y lo salta el CI por defecto — que es
exactamente el modo de fallo que el diseño §2 declara: un criterio falsable que
no se ejecuta. Por eso el arnés publica `frames_sin_present` y el informe dice
que corrió, no solo su veredicto.
"""

import math

import numpy as np
import pytest
from games.gargantua import medir

RS = 1.0
TEORICO = 3.0 * math.sqrt(3.0) / 2.0


def _disco(radio_px: float, alto: int = 720, ancho: int = 1280, fondo: int = 33) -> np.ndarray:
    """Fotograma sintético: disco negro de radio conocido sobre cielo plano."""
    img = np.full((alto, ancho, 4), fondo, dtype=np.uint8)
    img[:, :, 3] = 255
    ys, xs = np.mgrid[0:alto, 0:ancho]
    img[np.hypot(xs - ancho / 2.0, ys - alto / 2.0) < radio_px, :3] = 0
    return img


class TestEstimadorDeSombra:
    @pytest.mark.parametrize("radio", [40.0, 104.3, 180.0])
    def test_recupera_un_radio_conocido(self, radio: float) -> None:
        med = medir.radio_sombra_px(_disco(radio))
        assert abs(med["radio_px"] - radio) <= 1.0, f"leyó {med['radio_px']:.2f} de {radio}"

    def test_es_robusto_a_la_oclusion_lateral(self) -> None:
        """La imagen lenteada del disco **recorta** la región negra por los
        lados. El estimador de área se desploma −27,9 % con eso; el azimutal no,
        porque un percentil alto sobre azimutes ignora los recortados."""
        radio = 104.0
        img = _disco(radio)
        alto, ancho = img.shape[:2]
        ys, xs = np.mgrid[0:alto, 0:ancho]
        banda = (np.abs(ys - alto / 2.0) < radio * 0.45) & (np.abs(xs - ancho / 2.0) > radio * 0.55)
        img[banda, :3] = 220
        med = medir.radio_sombra_px(img)
        assert abs(med["radio_px"] - radio) <= 1.0

    def test_el_moteado_interior_no_lo_hunde(self) -> None:
        """Sin endurecimiento, un 3 % de píxeles claros dentro de la sombra
        hunde la lectura −31,9 %: el rayo se corta en el primer píxel claro."""
        rng = np.random.default_rng(4)
        radio = 104.0
        img = _disco(radio)
        alto, ancho = img.shape[:2]
        ys, xs = np.mgrid[0:alto, 0:ancho]
        dentro = np.hypot(xs - ancho / 2.0, ys - alto / 2.0) < radio
        moteado = dentro & (rng.random((alto, ancho)) < 0.03)
        img[moteado, :3] = 200
        med = medir.radio_sombra_px(img, racha_minima=3)
        assert abs(med["radio_px"] - radio) <= 2.0, f"leyó {med['radio_px']:.2f}"

    def test_sin_endurecimiento_el_moteado_si_lo_hunde(self) -> None:
        """El control del test anterior: si `racha_minima=1` el moteado **sí**
        rompe la lectura. Sin esto, el test de arriba podría estar pasando por
        una razón que no es el endurecimiento."""
        rng = np.random.default_rng(4)
        radio = 104.0
        img = _disco(radio)
        alto, ancho = img.shape[:2]
        ys, xs = np.mgrid[0:alto, 0:ancho]
        dentro = np.hypot(xs - ancho / 2.0, ys - alto / 2.0) < radio
        img[dentro & (rng.random((alto, ancho)) < 0.03), :3] = 200
        med = medir.radio_sombra_px(img, racha_minima=1)
        assert med["radio_px"] < radio * 0.9


class TestGuardianes:
    def test_falla_si_el_centro_no_es_negro(self) -> None:
        img = np.full((240, 320, 4), 120, dtype=np.uint8)
        with pytest.raises(medir.MedicionInvalida, match="centro no es negro"):
            medir.radio_sombra_px(img)

    def test_falla_si_la_sombra_toca_el_borde(self) -> None:
        """El modo de fallo silencioso de +419 %: sin gamma, el cielo codifica a
        2–4/255, cuenta como negro y la región se come el fotograma. Aquí hay un
        marco brillante en el borde para que los rayos encuentren *algo*: sin él
        salta el otro guardián, y lo que se quiere probar es éste."""
        alto, ancho = 240, 320
        img = np.zeros((alto, ancho, 4), dtype=np.uint8)
        img[:, :, 3] = 255
        img[:, :, :3] = 3  # cielo lineal, por debajo del umbral
        # El brillo va en el radio máximo que el estimador muestrea, no en el
        # marco rectangular: con el marco, los azimutes horizontales se quedan
        # sin alcance y salta el guardián de cobertura en vez de éste.
        ys, xs = np.mgrid[0:alto, 0:ancho]
        max_r = min(alto, ancho) / 2.0 - 1.0
        img[np.hypot(xs - ancho / 2.0, ys - alto / 2.0) >= max_r - 1.0, :3] = 255
        with pytest.raises(medir.MedicionInvalida, match="borde de la imagen"):
            medir.radio_sombra_px(img)

    def test_falla_si_ningun_azimut_encuentra_borde(self) -> None:
        """Todo negro: no hay nada que medir y el aparato lo dice."""
        img = np.zeros((240, 320, 4), dtype=np.uint8)
        img[:, :, 3] = 255
        with pytest.raises(medir.MedicionInvalida, match="azimutes"):
            medir.radio_sombra_px(img)

    def test_la_imagen_diminuta_se_rechaza(self) -> None:
        img = np.zeros((6, 6, 4), dtype=np.uint8)
        with pytest.raises(medir.MedicionInvalida):
            medir.radio_sombra_px(img)


class TestConversor:
    def test_no_es_la_aproximacion_ingenua(self) -> None:
        """El conversor no es `D·tan θ` ni ninguna aproximación de ángulo
        pequeño: sale de la tétrada del observador estático. Los valores se
        comparan contra la forma cerrada, calculada aquí, no contra constantes
        copiadas — una constante copiada de la implementación sería otra vez un
        espejo."""
        alto, fov = 720, 0.30
        for distancia in (30.0, 13.0, 10.0):
            b = medir.SOMBRA_TEORICA_RS * RS
            psi = math.asin(b * math.sqrt(1.0 - RS / distancia) / distancia)
            esperado = (alto / 2.0) * (math.tan(psi) / fov) / b
            assert abs(medir.px_por_rs(alto, fov, distancia, RS) - esperado) < 1e-9
            # Y difiere de la ingenua lo bastante como para importar.
            ingenuo = (alto / 2.0) / (fov * distancia)
            assert abs(100.0 * (medir.px_por_rs(alto, fov, distancia, RS) / ingenuo - 1.0)) > 1.0

    def test_un_disco_del_radio_teorico_lee_el_radio_teorico(self) -> None:
        """De punta a punta: si la imagen tiene la sombra donde la teoría dice,
        el aparato tiene que leer 2,598 r_s."""
        alto, ancho, fov, dist = 1440, 2560, 0.30, 30.0
        escala = medir.px_por_rs(alto, fov, dist, RS)
        med = medir.radio_sombra_rs(
            _disco(TEORICO * escala, alto=alto, ancho=ancho),
            fov_escala=fov,
            distancia=dist,
            rs=RS,
        )
        assert abs(med["desviacion_pct"]) < 0.25, f"{med['desviacion_pct']:.3f} %"


class TestCalibracion:
    def test_el_control_esta_vivo(self) -> None:
        """C9. El control devolvia 0,0000 % siempre y no habia forma de
        distinguir «el aparato es bueno» de «el control no controla». La
        oclusion tampoco bastaba: tapa azimutes horizontales y el p90 se lo
        llevan los verticales. Lo que si lo distingue es barrer el PERCENTIL."""
        cal = medir.calibrar_estimador(104.0, 720, 1280, ocluir=0.45)
        assert cal["vivo"], f"el barrido salio plano: {cal['sesgo_por_percentil']}"
        assert cal["sesgo_por_percentil"][50.0] != cal["sesgo_por_percentil"][99.0]
        # Y el sesgo en el percentil que el criterio A usa sigue siendo cero:
        # ahora eso es un RESULTADO, no una coincidencia sin control.
        assert abs(cal["sesgo_pct"]) < 0.1

    def test_aguanta_una_oclusion_agresiva(self) -> None:
        """La propiedad por la que se eligio el azimutal sobre el de area, que
        con esta misma oclusion se desploma -27,9 %."""
        assert abs(medir.calibrar_estimador(104.0, 720, 1280, ocluir=3.0)["sesgo_pct"]) < 1.5


class TestEstadisticosB:
    def test_b1_separa_una_sombra_pintada(self) -> None:
        """B1 existe porque **el criterio A no puede cazar la sombra pintada**:
        mide el radio de un disco negro y ahí hay un disco negro del tamaño
        correcto. Lo que la lente añade es brillo pegado al borde."""
        radio = 104.0
        pintada = _disco(radio)
        con_anillo = _disco(radio)
        alto, ancho = con_anillo.shape[:2]
        ys, xs = np.mgrid[0:alto, 0:ancho]
        r = np.hypot(xs - ancho / 2.0, ys - alto / 2.0)
        con_anillo[(r >= radio) & (r < radio * 1.35), :3] = 200
        b1_pintada = medir.contraste_radial(pintada, radio_sombra_px=radio)
        b1_anillo = medir.contraste_radial(con_anillo, radio_sombra_px=radio)
        assert b1_anillo / b1_pintada >= 2.0, f"{b1_anillo:.2f} contra {b1_pintada:.2f}"

    def test_b2_caza_lo_que_ningun_estadistico_global_puede(self) -> None:
        """Invertir el beaming **permuta los dos lados** del anillo: el
        histograma no cambia, así que media, mediana y todos los percentiles dan
        separación 1,0000×. Solo un estadístico con lado separa."""
        alto, ancho, radio = 720, 1280, 104.0
        base = _disco(radio)
        ys, xs = np.mgrid[0:alto, 0:ancho]
        dx = xs - ancho / 2.0
        r = np.hypot(dx, ys - alto / 2.0)
        anillo = (r >= radio) & (r < radio * 1.7)
        sana = base.copy()
        sana[anillo & (dx < 0), :3] = 220
        sana[anillo & (dx > 0), :3] = 60
        saboteada = base.copy()
        saboteada[anillo & (dx < 0), :3] = 60
        saboteada[anillo & (dx > 0), :3] = 220

        # El control que hace el punto: el histograma es el mismo.
        assert np.array_equal(np.sort(sana.ravel()), np.sort(saboteada.ravel()))
        assert abs(sana[:, :, :3].mean() - saboteada[:, :, :3].mean()) < 1e-6

        b2_sana = medir.lateralidad(sana, radio_interior_px=radio * 1.7)
        b2_sab = medir.lateralidad(saboteada, radio_interior_px=radio * 1.7)
        assert max(b2_sana / b2_sab, b2_sab / b2_sana) >= 2.0


@pytest.mark.window
@pytest.mark.gpu
class TestConGpu:
    """Lo que exige ventana. **El CI por defecto lo salta**, y eso es
    justamente lo que el diseño §2 declara como riesgo: un criterio falsable que
    no se ejecuta. Se corre con `check.ps1 -Hardware`."""

    def test_el_pase_de_pantalla_completa_convive_con_las_mallas(self) -> None:
        """Criterio de salida de §4.4: la feature de pantalla completa y
        `InstancedMeshFeature` en el mismo `Engine`, **sin tocar engine.py**."""
        from benchmarks._escena_pared import Material, Pos, material_liso, poblar
        from games.gargantua.gargantua import GargantuaFeature

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.render import InstancedMeshFeature, MaterialTable, cube_mesh
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="garg-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="garg-test", width=320, height=240),
            headless=False,
        )
        try:
            engine.add_feature(GargantuaFeature(engine.gfx, ancho=320, alto=240, fraccion=0.5))
            materiales = MaterialTable(engine.gfx)
            materiales.add(material_liso((200, 200, 200)))
            engine.add_feature(
                InstancedMeshFeature(
                    engine.gfx,
                    cube_mesh(),
                    Pos,
                    material_component=Material,
                    materials=materiales,
                )
            )
            engine.start(scene=lambda w: poblar(w, 64, 20.0))
            for _ in range(6):
                stats = engine.step(1 / 60, tick=True)
            assert stats.draws > 0, "no se dibujó nada: el conjunto no probaría nada"
        finally:
            engine.close()


class TestAntiCircularidad:
    """C3 de la revisión adversarial: el conversor se derivaba **invirtiendo la
    fórmula que el propio shader conserva**, así que el criterio A publicaba
    −0,0000 % de desviación *por construcción* a cualquier distancia. Bisección
    sobre la ODE y conversor coincidían a ocho cifras. Eso no es un criterio.
    """

    def test_las_dos_convenciones_no_coinciden(self) -> None:
        """Si algún día vuelven a coincidir, el criterio A ha vuelto a ser un
        espejo. Los porcentajes son los que la revisión midió con bisección
        RK4 independiente."""
        alto, fov = 720, 0.30
        # Los porcentajes son razones de PIXELES (que llevan `tan`), no de
        # angulos: la revision publico las de angulo (1,701 / 2,569 / 3,976 /
        # 5,171) y las de pixel salen algo mayores al acercarse.
        for distancia, esperado in ((30.0, 1.710), (20.0, 2.596), (13.0, 4.083), (10.0, 5.409)):
            tetrada = medir.px_por_rs(alto, fov, distancia)
            coordenada = medir.px_por_rs_coordenada(alto, fov, distancia)
            # La de coordenada da MÁS píxeles por r_s, así que lee MENOS r_s para
            # el mismo radio en píxeles: el sesgo de la lectura es el inverso.
            sesgo = 100.0 * (coordenada / tetrada - 1.0)
            assert abs(sesgo - esperado) < 0.2, f"D={distancia}: {sesgo:.3f} % contra {esperado} %"

    def test_el_conversor_sale_de_la_tetrada_y_no_del_shader(self) -> None:
        """La forma cerrada del observador estático: sin ψ = b·√(1−r_s/D)/D.
        Se comprueba contra la definición, no contra el shader."""
        alto, fov, D, rs = 720, 0.30, 30.0, 1.0
        b = medir.SOMBRA_TEORICA_RS
        sin_psi = b * math.sqrt(1.0 - rs / D) / D
        px_esperado = (alto / 2.0) * (math.tan(math.asin(sin_psi)) / fov) / b
        assert abs(medir.px_por_rs(alto, fov, D, rs) - px_esperado) < 1e-9

    def test_el_shader_viejo_suspenderia_con_el_conversor_nuevo(self) -> None:
        """La demostración de que el criterio recuperó los dientes: el radio en
        píxeles que producía el shader sin el factor de la tétrada (105,0 px a
        720p) leído con el conversor correcto da +2,39 %, por encima del 2 %."""
        alto, fov, D = 720, 0.30, 30.0
        radio_px_shader_viejo = 105.0
        leido = radio_px_shader_viejo / medir.px_por_rs(alto, fov, D)
        desviacion = 100.0 * (leido - medir.SOMBRA_TEORICA_RS) / medir.SOMBRA_TEORICA_RS
        assert desviacion > 2.0, f"el shader viejo pasaria con {desviacion:.3f} %"

    def test_la_camara_dentro_del_horizonte_se_rechaza(self) -> None:
        with pytest.raises(medir.MedicionInvalida):
            medir.px_por_rs(720, 0.30, 0.5, 1.0)
