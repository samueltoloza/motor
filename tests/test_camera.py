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
from engine.render import FlyCamera, look_at, look_to, perspective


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
        arriba = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        with pytest.raises(ValueError, match="paralela"):
            look_to(eye, arriba, arriba)
        with pytest.raises(ValueError, match="nula"):
            look_to(eye, np.zeros(3, dtype=np.float32), arriba)

    def test_look_at_sobre_el_propio_ojo_lanza(self) -> None:
        eye = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        with pytest.raises(ValueError):
            look_at(eye, eye, np.array([0.0, 1.0, 0.0], dtype=np.float32))

    def test_la_direccion_no_se_degrada_con_la_distancia(self) -> None:
        """``target = eye + fwd`` y luego ``target - eye`` es una resta de dos
        float32 casi iguales: a |eye|~1e7 la dirección reconstruida salía con
        22° de error. ``look_to`` consume la dirección sin ese viaje."""
        arriba = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        fwd = np.array([0.3, 0.2, -0.9], dtype=np.float32)
        fwd /= np.linalg.norm(fwd)
        referencia = look_to(np.zeros(3, dtype=np.float32), fwd, arriba)
        for escala in (1e2, 1e4, 1e6, 1e7):
            eye = (fwd * -escala).astype(np.float32)
            m = look_to(eye, fwd, arriba)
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
