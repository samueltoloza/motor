"""Cámara y matrices de proyección.

`camera.py` se entregó en 5b con **cero tests**, y la revisión adversarial
encontró allí un NaN silencioso que dejaba la pantalla en negro con el motor
creyendo que había dibujado. Estos tests son sus reproductores.
"""

import gc
import math

import numpy as np
import pytest

from engine.platform.input import InputState, Key, MouseButton
from engine.render import (
    FlyCamera,
    fill_follow_view_proj_batch,
    follow_view_proj,
    look_at,
    look_to,
    perspective,
)
from engine.render import (
    camera as cam_mod,
)


def _finito(m: np.ndarray) -> bool:
    return bool(np.all(np.isfinite(m)))


class TestCabeceo:
    def test_el_constructor_acota_el_cabeceo(self) -> None:
        """``update()`` acotaba, pero el constructor no: ±90° exactos degeneran
        la base de la cámara y ``look_at`` emitía NaN **sin lanzar**."""
        for grados in (90.0, -90.0, 180.0, 1e6):
            cam = FlyCamera(position=(0.0, 3.0, 14.0), pitch=math.radians(grados))
            assert abs(cam.pitch) <= math.radians(89.0) + 1e-6
            assert _finito(cam.view_proj(16 / 9)), f"NaN con pitch={grados}°"

    def test_la_asignacion_directa_tambien_acota(self) -> None:
        cam = FlyCamera(position=(0.0, 3.0, 14.0))
        cam.pitch = math.pi  # el juego escribiendo el campo a mano
        assert abs(cam.pitch) <= math.radians(89.0) + 1e-6
        assert _finito(cam.view_proj(1.0))

    def test_el_raton_no_puede_sacar_el_cabeceo_del_limite(self) -> None:
        cam = FlyCamera(position=(0.0, 3.0, 14.0))
        estado = InputState()
        estado._buttons[MouseButton.RIGHT] = True
        for _ in range(200):
            estado.mouse_delta = (0.0, -500.0)  # arrastre sostenido hacia arriba
            cam.update(estado, 1 / 60)
        assert abs(cam.pitch) <= math.radians(89.0) + 1e-6
        assert _finito(cam.view_proj(1.0))


class TestLookTo:
    def test_una_direccion_paralela_al_arriba_lanza_en_vez_de_dar_nan(self) -> None:
        eye = np.array([0.0, 3.0, 14.0], dtype=np.float32)
        up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        with pytest.raises(ValueError, match="paralela"):
            look_to(eye, up, up)
        with pytest.raises(ValueError, match="nula"):
            look_to(eye, np.zeros(3, dtype=np.float32), up)

    def test_look_at_sobre_el_propio_ojo_lanza(self) -> None:
        eye = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        with pytest.raises(ValueError):
            look_at(eye, eye, np.array([0.0, 1.0, 0.0], dtype=np.float32))

    def test_la_direccion_no_se_degrada_con_la_distancia(self) -> None:
        """``target = eye + fwd`` y luego ``target - eye`` es una resta de dos
        float32 casi iguales: a |eye|~1e7 la dirección reconstruida salía con
        22° de error. ``look_to`` consume la dirección sin ese viaje."""
        up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        fwd = np.array([0.3, 0.2, -0.9], dtype=np.float32)
        fwd /= np.linalg.norm(fwd)
        referencia = look_to(np.zeros(3, dtype=np.float32), fwd, up)
        for escala in (1e2, 1e4, 1e6, 1e7):
            eye = (fwd * -escala).astype(np.float32)
            m = look_to(eye, fwd, up)
            # La base (3x3 superior) no debe depender de dónde esté la cámara.
            assert np.allclose(m[:3, :3], referencia[:3, :3], atol=1e-6), f"escala {escala:g}"


class TestPresupuesto:
    def test_update_no_crea_arrays_temporales(self) -> None:
        """La docstring afirmaba «no asigna memoria» mientras la expresión de
        movimiento creaba cuatro ndarray por llamada: 240 por segundo."""
        cam = FlyCamera(position=(0.0, 3.0, 14.0))
        estado = InputState()
        estado._keys[Key.W] = True
        estado._keys[Key.D] = True
        cam.update(estado, 1 / 60)  # calienta

        gc.collect()
        antes = len([o for o in gc.get_objects() if isinstance(o, np.ndarray)])
        for _ in range(50):
            cam.update(estado, 1 / 60)
        gc.collect()
        despues = len([o for o in gc.get_objects() if isinstance(o, np.ndarray)])
        assert despues <= antes, f"{despues - antes} ndarray nuevos en 50 update()"

    def test_el_movimiento_sigue_siendo_correcto(self) -> None:
        """Regresión de la optimización anterior: el `out=` no puede cambiar
        el resultado."""
        cam = FlyCamera(position=(0.0, 0.0, 0.0), yaw=0.0, pitch=0.0, speed=10.0)
        estado = InputState()
        estado._keys[Key.W] = True
        cam.update(estado, 0.5)
        # yaw=0, pitch=0 ⇒ avance = -Z
        assert np.allclose(cam.position, [0.0, 0.0, -5.0], atol=1e-5)

        estado._keys[Key.W] = False
        estado._keys[Key.D] = True
        cam.update(estado, 0.5)
        assert np.allclose(cam.position, [5.0, 0.0, -5.0], atol=1e-5)


class TestProyeccion:
    def test_profundidad_en_cero_uno(self) -> None:
        """La RHI compara con LESS y espera [0,1], no el [-1,1] de OpenGL."""
        p = perspective(math.radians(60.0), 1.0, 0.1, 100.0)
        for z, esperado in ((-0.1, 0.0), (-100.0, 1.0)):
            clip = np.array([0.0, 0.0, z, 1.0], dtype=np.float32) @ p
            assert clip[3] != 0
            assert abs(clip[2] / clip[3] - esperado) < 1e-3, f"z={z} → {clip[2] / clip[3]}"

    def test_lo_cercano_tiene_menos_profundidad_que_lo_lejano(self) -> None:
        p = perspective(math.radians(60.0), 1.0, 0.1, 100.0)
        cerca = np.array([0.0, 0.0, -1.0, 1.0], dtype=np.float32) @ p
        lejos = np.array([0.0, 0.0, -50.0, 1.0], dtype=np.float32) @ p
        assert cerca[2] / cerca[3] < lejos[2] / lejos[3]


class _CamaraPrueba:
    def __init__(self, eye, forward, up=(0.0, 1.0, 0.0), *, dtype=np.float32) -> None:
        self.eye = np.array(eye, dtype=dtype)
        self.forward = np.array(forward, dtype=dtype)
        self.up = np.array(up, dtype=dtype)


def _referencia_local(cam, origen, aspecto, fov, cerca, lejos):
    """Compone vista y proyección en float64 con el ojo en el marco de la pieza."""
    avance = cam.forward.astype(np.float64)
    avance /= np.linalg.norm(avance)
    derecha = np.cross(avance, cam.up)
    derecha /= np.linalg.norm(derecha)
    vista = np.eye(4)
    vista[:3, :3] = np.column_stack((derecha, np.cross(derecha, avance), -avance))
    vista[3, :3] = (np.asarray(origen, dtype=np.float64) - cam.eye) @ vista[:3, :3]
    f = 1 / math.tan(float(fov) / 2)
    cerca, lejos = float(cerca), float(lejos)
    proyeccion = np.diag([f / float(aspecto), f, lejos / (cerca - lejos), 0.0])
    proyeccion[2, 3] = -1.0
    proyeccion[3, 2] = cerca * proyeccion[2, 2]
    return (vista @ proyeccion).astype(np.float32).ravel()


class TestFillFollowViewProjBatch:
    @pytest.fixture(params=["python", "nativo"])
    def calcular(self, request, monkeypatch):
        if request.param == "python":
            monkeypatch.setattr(cam_mod, "_camera_ext", None)
        elif cam_mod._camera_ext is None:
            pytest.skip("extensión nativa camera_ext no compilada")
        return fill_follow_view_proj_batch

    def test_centro_optico_lejos_del_origen(self, calcular) -> None:
        direccion = np.array([2.0, -1.0, -3.0])
        salida = np.empty((3, 16), dtype=np.float32)
        base, a, b = map(memoryview, salida)
        for s in (1e4, 1e6, 1e7):
            for y in (5.0, 10.0):
                cam = _CamaraPrueba((s, y, s), direccion / np.linalg.norm(direccion))
                origen = (s + 2, y - 1, s - 3)
                calcular(cam, 16 / 9, base, (origen, np.array(origen, np.float32)), (a, b))
                np.testing.assert_array_equal(a, b)
                assert abs(1920 * a[12] / a[15]) < 0.0005
                assert abs(1080 * a[13] / a[15]) < 0.0005
                assert a[15] == pytest.approx(np.linalg.norm(direccion), abs=1e-6)

    def test_rechaza_vectores_oblicuos_paralelos(self, calcular) -> None:
        base = np.empty(16, dtype=np.float32)
        direccion = np.array([1.0, 3.0, 5.0])
        for factor in (1, -1, 2):
            cam = _CamaraPrueba((0, 0, 0), direccion, factor * direccion)
            with pytest.raises(ValueError, match="paralela"):
                calcular(cam, 16 / 9, base)

    def test_base_con_ojo_casi_sobre_el_eje_optico(self, calcular) -> None:
        direccion = np.array([2.0, -1.0, -3.0])
        base, copia = np.empty((2, 16), dtype=np.float32)
        for s in (1e4, 1e6, 1e7):
            # A 2·10⁷, float32 ya perdería la unidad lateral antes de llamar al motor.
            cam = _CamaraPrueba(-s * direccion + (1, 0, 0), direccion, dtype=np.float64)
            calcular(cam, 16 / 9, base, ((0, 0, 0),), (copia,))
            assert base[12] == pytest.approx(-3 * math.sqrt(3) * 9 / (16 * math.sqrt(13)), abs=1e-6)
            np.testing.assert_array_equal(base, copia)

    def test_trasladar_el_mundo_preserva_las_matrices_moviles(self, calcular) -> None:
        aspecto, fov, cerca, lejos = map(np.float32, (21 / 9, 1.15, 0.25, 1000))
        salida = np.empty((4, 16), dtype=np.float32)
        vistas = tuple(map(memoryview, salida))
        for s in (0.0, 1e4, 1e6, 1e7, 2**40):
            ojo = np.array([s + 0.25, -s + 0.125, s + 0.375])
            cam = _CamaraPrueba(ojo, (2.125, -1.25, -3), (0.1, 1, 0.25), dtype=np.float64)
            origenes = (
                ojo + cam.forward,
                ojo + np.array([-0.5, 2, -7.25]),
                np.array([s, -s, s], np.float32),
            )
            calcular(
                cam, aspecto, vistas[0], origenes, vistas[1:], fov_y=fov, near=cerca, far=lejos
            )
            for i, origen in enumerate(((0, 0, 0), *origenes)):
                ref = _referencia_local(cam, origen, aspecto, fov, cerca, lejos)
                np.testing.assert_allclose(salida[i], ref, rtol=1e-6, atol=1e-6)
            if s == 0:
                locales = salida[1:].copy()
            else:
                np.testing.assert_array_equal(salida[1:], locales)

    @pytest.mark.parametrize("usar_nativo", [False, True])
    def test_paridad_con_follow_view_proj_y_traslaciones(self, monkeypatch, usar_nativo) -> None:
        if usar_nativo and cam_mod._camera_ext is None:
            pytest.skip("extensión nativa camera_ext no compilada")
        if not usar_nativo:
            monkeypatch.setattr(cam_mod, "_camera_ext", None)

        cam = _CamaraPrueba((1.2, 4.5, 12.3), (-0.15, -0.32, -0.935))
        aspect = 16.0 / 9.0
        ref = follow_view_proj(cam, aspect).reshape(16)
        offsets = ((3.5, 0.2, -10.4), (-0.4, 0.9, -23.8))
        esperadas = []
        for origen in offsets:
            traslacion = np.eye(4, dtype=np.float32)
            traslacion[3, :3] = origen
            esperadas.append((traslacion @ ref.reshape(4, 4)).reshape(16))

        base = np.zeros(16, dtype=np.float32)
        moviles = tuple(np.zeros(16, dtype=np.float32) for _ in offsets)
        fill_follow_view_proj_batch(
            cam,
            aspect,
            memoryview(base),
            offsets,
            tuple(memoryview(m) for m in moviles),
        )
        assert np.allclose(base, ref, atol=1e-5)
        for obtenida, esperada in zip(moviles, esperadas, strict=True):
            assert np.allclose(obtenida, esperada, atol=1e-5)

        # También funciona sin piezas móviles (cero traslaciones).
        solo_base = np.zeros(16, dtype=np.float32)
        fill_follow_view_proj_batch(cam, aspect, solo_base)
        assert np.allclose(solo_base, ref, atol=1e-5)

    def test_camino_c_y_fallback_python_coinciden(self, monkeypatch) -> None:
        if cam_mod._camera_ext is None:
            pytest.skip("extensión nativa camera_ext no compilada")
        cam = _CamaraPrueba((-8.0, 2.5, 30.0), (0.25, -0.18, -0.95))
        offsets = ((0.0, 0.0, 0.0), (12.0, -3.5, 7.25))
        c_base = np.zeros(16, dtype=np.float32)
        c_mov = tuple(np.zeros(16, dtype=np.float32) for _ in offsets)
        fill_follow_view_proj_batch(cam, 4.0 / 3.0, c_base, offsets, c_mov)

        monkeypatch.setattr(cam_mod, "_camera_ext", None)
        p_base = np.zeros(16, dtype=np.float32)
        p_mov = tuple(np.zeros(16, dtype=np.float32) for _ in offsets)
        fill_follow_view_proj_batch(cam, 4.0 / 3.0, p_base, offsets, p_mov)

        assert np.allclose(c_base, p_base, atol=1e-5)
        for mc, mp in zip(c_mov, p_mov, strict=True):
            assert np.allclose(mc, mp, atol=1e-5)

    @pytest.mark.parametrize("usar_nativo", [False, True])
    def test_entradas_invalidas_lanzan_value_error(self, monkeypatch, usar_nativo) -> None:
        if usar_nativo and cam_mod._camera_ext is None:
            pytest.skip("extensión nativa camera_ext no compilada")
        if not usar_nativo:
            monkeypatch.setattr(cam_mod, "_camera_ext", None)

        base = np.zeros(16, dtype=np.float32)
        cam = _CamaraPrueba((0.0, 2.0, 5.0), (0.0, 0.0, -1.0))
        with pytest.raises(ValueError, match="aspecto"):
            fill_follow_view_proj_batch(cam, 0.0, base)
        with pytest.raises(ValueError, match="nula"):
            fill_follow_view_proj_batch(_CamaraPrueba((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), 1.0, base)
        with pytest.raises(ValueError, match="paralela"):
            fill_follow_view_proj_batch(_CamaraPrueba((0.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 1.0, base)
        with pytest.raises(ValueError, match="longitud"):
            fill_follow_view_proj_batch(cam, 1.0, base, ((1.0, 0.0, 0.0),), ())

        if usar_nativo:
            corto = np.zeros(15, dtype=np.float32)
            with pytest.raises(ValueError, match="16 float32"):
                fill_follow_view_proj_batch(cam, 1.0, corto)
