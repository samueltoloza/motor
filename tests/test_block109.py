"""Bloque 109. El giro de dibujo sigue al personaje en tiempo de simulación."""

import math
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.informe_valle import foto
from games.plataformas.jugar_valle import DT, INCLINACION, SesionValle, pintor_valle
from tests.test_block107 import advance
from tests.test_block108 import assert_head_visible

BASE = math.degrees(INCLINACION)


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def display_pitch(camera, positions):
    x, y, z = camera.forward
    return math.degrees(math.atan2(-y, math.hypot(x, z)))


def reference(history, state):
    """Oráculo en grados. Resolver los intervalos de inclinación con sus cotas."""
    camera = state.camara
    if not math.isfinite(camera.obstacle_distance):
        return max(BASE, history[-1] - 4)
    _, y, z = camera.eye.astype(float) - state.pos
    head = math.degrees(math.atan2(y - 0.56, z))
    width = math.degrees(math.asin(0.34 / math.hypot(y - 0.56, z)))
    margin = np.clip(29.75 - width, 0, 26)
    target = max(30, head - 15)
    desired = np.interp(camera.obstacle_distance, [5.5, 6.0], [target, BASE])
    low = history[-1] - 4
    high = history[-1] + 4
    pitch = np.clip(desired, low, high)
    secured = np.clip(pitch, head - margin, head + margin)
    ceiling = max(min(history[-3:]) + 29.5, head - 29)
    return float(np.clip(min(secured, ceiling), BASE, 62))


@pytest.mark.parametrize(
    "start,missing", [(446, (53,)), (448, (51, 52)), (450, (49, 50)), (452, (46, 47, 48))]
)
def test_i14_head_in_left_turn(level, start, missing):
    direct = SesionValle(level, manual=True)
    blended = SesionValle(level, manual=True, interpolate=True)
    for session in (direct, blended):
        advance(session, start)
    projection = Projection()
    for step in range(1, 55):
        for session in (direct, blended):
            assert session.avanzar(DT * (1.25 if step == 1 else 1), -1, 0) == 1
            session.render(projection.draw)
            assert_head_visible(projection)
        assert foto(direct) == foto(blended)
        if step in missing:
            # Control negativo del bloque 108 con las mismas posiciones.
            state = direct.partida
            t = (1.10 - state.camara.distance) / 0.30
            old_pitch = INCLINACION + (math.pi / 3 - INCLINACION) * t * t * (3 - 2 * t)
            _, y, z = state.camara.eye.astype(float) - state.pos
            assert math.atan2(y - 0.56, z) - old_pitch > math.pi / 6


@pytest.mark.parametrize("start,side", [(444, 1), (447, 1), (448, -1), (458, -1)])
def test_i15_reference_and_blended_pitch(level, start, side):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, start)
    history = [BASE] * 3
    weight = 0.1 if start == 447 else 0.5
    for step in range(1, 55):
        assert session.avanzar(DT * (1 + weight if step == 1 else 1), side, 0) == 1
        current = reference(history, session.partida)
        expected = history[-1] * (1 - weight) + current * weight if session.view.ready else current
        before = foto(session)
        for _ in range(3):
            assert session.render(display_pitch) == pytest.approx(expected, abs=2e-6)
        assert foto(session) == before
        assert -4.000001 <= current - history[-1] < 30
        assert current - history[-3] <= 29.500001
        history.append(current)
    if start == 444:
        assert max(history) == pytest.approx(59.448419, abs=1e-5)
        assert history[-1] == pytest.approx(31.448419, abs=1e-5)


@pytest.mark.parametrize(
    "start,count,forward", [(466, 53, -0.75), (472, 56, -0.75), (496, 70, -0.6)]
)
def test_i15_oblique_entry(level, start, count, forward):
    session = SesionValle(level, manual=True)
    advance(session, start)
    projection = Projection()
    previous = BASE
    for _ in range(count):
        session.avanzar(DT, 1, forward)
        pitch = session.render(display_pitch)
        assert abs(pitch - previous) <= 29.50001
        session.render(projection.draw)
        assert_head_visible(projection)
        previous = pitch
    if start == 496:
        assert 2.5 < session.partida.camara.distance < 2.51
    else:
        assert pitch == pytest.approx(59.499768 if start == 466 else 57.836175, abs=1e-5)


@pytest.mark.parametrize("interpolate", [False, True])
@pytest.mark.parametrize("step", [40, 50])
def test_i16_bookmark_replays_pitch_history(level, interpolate, step):
    session = SesionValle(level, manual=True, interpolate=interpolate)
    advance(session, 444)
    advance(session, step - 1, right=True)
    session.avanzar(1.25 * DT, 1, 0)
    if step == 50 and interpolate:
        assert session.render(display_pitch) == pytest.approx(50.448419, abs=1e-5)
    session.avanzar(0, marcar=True)
    saved = session.render(display_pitch)
    assert saved == pytest.approx(59.345219 if step == 40 else 47.448419, abs=1e-5)
    frames = []
    for _ in range(4):
        assert session.avanzar(0, 1, 0, paso_unico=True) == 1
        frames.append((foto(session), session.render(display_pitch)))
    assert frames[0][1] == pytest.approx(59.353847 if step == 40 else saved - 4, abs=1e-5)
    session.avanzar(0, pausa=True)
    session.partida.vida = 0
    session.avanzar(DT)
    assert session.render(display_pitch) == pytest.approx(BASE)
    session.avanzar(0, volver=True)
    assert session.render(display_pitch) == saved
    for physical, pitch in frames:
        session.avanzar(0, 1, 0, paso_unico=True)
        assert foto(session) == physical and session.render(display_pitch) == pitch
    session.avanzar(0, reinicio=True)
    assert session.marca is None and session.render(display_pitch) == pytest.approx(BASE)


@pytest.mark.parametrize("delay,dropped", [(8.5 * DT, 0), (1, 52)])
def test_i16_full_batch_and_discard(level, delay, dropped):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, 444)
    advance(session, 47, right=True)
    assert session.avanzar(delay, 1, 0) == 8
    assert session.reloj.dropped_steps == dropped
    # El brazo permanece acortado y se conserva la preparación para la pared.
    expected = 30.0 if dropped else 30.7242095
    assert session.render(display_pitch) == pytest.approx(expected, abs=1e-5)
    session.reloj.pause()
    assert session.render(display_pitch) == pytest.approx(30.0, abs=1e-5)
    session.reloj.resume()
    assert session.render(display_pitch) == pytest.approx(30.0, abs=1e-5)
    session.avanzar(0, pausa=True)
    for _ in range(3):
        session.avanzar(0, 1, 0, paso_unico=True)
    assert session.render(display_pitch) == pytest.approx(30.0)


@pytest.mark.parametrize("draw_paused", [False, True])
def test_i16_external_pause_without_intermediate_cycle(level, draw_paused):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, 444)
    advance(session, 49, right=True)
    session.avanzar(1.25 * DT, 1, 0)
    assert session.render(display_pitch) == pytest.approx(50.448419, abs=1e-5)
    session.reloj.pause()
    if draw_paused:
        session.render(display_pitch)
    session.reloj.resume()
    assert session.render(display_pitch) == pytest.approx(47.448419, abs=1e-5)
    assert not session.view.ready
    session.avanzar(1.5 * DT, 1, 0)
    assert session.view.ready
    assert session.render(display_pitch) == pytest.approx(45.448419, abs=1e-5)


@pytest.mark.gpu
@pytest.mark.window
def test_i14_window_restores_head_in_transition(level):
    session = SesionValle(level, manual=True)
    advance(session, 448)
    for _ in range(52):
        session.avanzar(DT, -1, 0)
    state = session.partida
    camera = state.camara
    _, y, z = camera.eye.astype(float) - state.pos
    pitch = math.atan2(y - 0.56, z) - math.radians(15)
    expected = SimpleNamespace(
        eye=camera.eye, up=camera.up, forward=(0, -math.sin(pitch), -math.cos(pitch))
    )
    renderer = pintor_valle(level)
    try:
        capture = partial(renderer.frame, capturar=True)
        assert session.render(capture)
        assert renderer.ultimo_frame.draws == 16
        image = renderer.captura.copy()
        origins = (state.mundo.source_origin(1), state.pos)
        assert capture(expected, origins)
        np.testing.assert_array_equal(image, renderer.captura)
        assert capture(expected, (origins[0], (0, -1000, 0)))
        visible = np.any(image != renderer.captura, axis=2)
        t = (1.10 - camera.distance) / 0.30
        old = INCLINACION + (math.pi / 3 - INCLINACION) * t * t * (3 - 2 * t)
        expected.forward = (0, -math.sin(old), -math.cos(old))
        assert capture(expected, origins)
        before = renderer.captura.copy()
        assert capture(expected, (origins[0], (0, -1000, 0)))
        assert visible.sum() > np.any(before != renderer.captura, axis=2).sum()
    finally:
        renderer.cerrar()
