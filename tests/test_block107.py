"""Bloque 107. Cámara, visibilidad y entrega de la postura al pintor."""

import math
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.informe_valle import foto
from games.plataformas.jugar_valle import DT, SesionValle, pintor_valle
from tests.test_camera_follow import _segmento_bloqueado as segment_blocked

from engine.collision import CollisionMesh, ScalarCollider, SegmentSweep, TriangleGrid


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def advance(session, count, *, right=False):
    while count:
        steps = min(8, count)
        assert session.avanzar(steps * DT, float(right), float(not right)) == steps
        count -= steps


def snapshot(session):
    camera = session.partida.camara
    return SimpleNamespace(eye=camera.eye.astype(float), target=camera.target.astype(float))


def blend(previous, current, weight):
    return SimpleNamespace(
        eye=(1 - weight) * previous.eye + weight * current.eye,
        target=(1 - weight) * previous.target + weight * current.target,
    )


@pytest.mark.parametrize(
    "forward, right, weight",
    [(460, 42, 0.5), (454, 40, 0.95), (450, 48, 0.08), (458, 41, 0.85), (462, 42, 0.90)],
)
def test_i5_real_wall_between_clear_frames(level, forward, right, weight):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, forward)
    advance(session, right - 1, right=True)
    previous = snapshot(session)
    session.avanzar((1 + weight) * DT, 1.0, 0.0)
    state = session.partida
    current = snapshot(session)
    grid = state.rejilla
    assert not segment_blocked(grid, previous)
    assert not segment_blocked(grid, current)
    assert segment_blocked(grid, blend(previous, current, weight))
    if forward == 454:
        for sample in (0.25, 0.5, 0.75, 0.94, 0.97):
            assert not segment_blocked(grid, blend(previous, current, sample))

    # El cierre del brazo debe entregar los tres objetos en el mismo instante.
    measured, expected = Projection(), Projection()
    # El bloque 109 inclina también el dibujo directo. Deben coincidir
    # las tres matrices con la sesión que no mezcla posturas.
    direct = SesionValle(level, manual=True)
    advance(direct, forward)
    advance(direct, right, right=True)
    direct.render(expected.draw)
    np.testing.assert_array_equal(expected.eye, state.camara.eye)
    np.testing.assert_array_equal(expected.positions, (state.mundo.source_origin(1), state.pos))
    before = foto(session)
    for _ in range(2):
        session.render(measured.draw)
        np.testing.assert_array_equal(measured.matrices, expected.matrices)
    assert before == foto(session)
    assert not session.view.ready
    # Un ciclo sin paso mantiene la postura segura. La pareja siguiente
    # vuelve a ser interpolable y no puede retener la postura descartada.
    session.avanzar((1 - weight) * DT / 2, 1.0, 0.0)
    assert not session.view.ready
    session.render(measured.draw)
    np.testing.assert_array_equal(measured.matrices, expected.matrices)
    assert session.avanzar(DT, 1.0, 0.0) == 1
    assert session.view.ready
    session.render(measured.draw)
    next_pose = blend(current, snapshot(session), session.reloj.interpolation_fraction)
    np.testing.assert_allclose(measured.eye, next_pose.eye, atol=1e-12, rtol=0)


def triangle(vertices, *, reverse=False):
    indices = [[2, 1, 0]] if reverse else [[0, 1, 2]]
    mesh = CollisionMesh(np.array(vertices, np.float32), np.array(indices, np.int32))
    return ScalarCollider(TriangleGrid(mesh, cell_size=0.25))


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("width", [0.001, 0.002, 0.004])
def test_i5_thin_face_between_quarter_samples(reverse, width):
    direction = np.array([0.0, math.sin(0.32), math.cos(0.32)])
    y = 2 * math.tan(0.32)
    start, end = np.zeros(3), np.array([0.08, 0.0, 0.0])
    points = (start, start + direction * 5, end, end + direction * 5)
    vertices = [[0.03 - width, y - 0.1, 2], [0.03 + width, y - 0.1, 2], [0.03, y + 0.1, 2]]
    wall = triangle(vertices, reverse=reverse)
    for weight in (0, 0.25, 0.5, 0.75, 1):
        assert math.isinf(wall.ray_distance(end * weight, direction, 5))
    assert wall.ray_distance(end * 0.375, direction, 5) == pytest.approx(2 / direction[2])
    sweep = SegmentSweep()
    assert sweep.intersects(wall, *points)
    # Misma caja global, pero la cara elevada está por encima de todos los rayos.
    above = triangle(np.array(vertices) + np.array([0, 0.2, 0]))
    assert not sweep.intersects(above, *points)


def test_i5_coplanar_touch_stationary_and_nonplanar():
    sweep = SegmentSweep()
    wall = triangle([[0, 0, 0], [2, 0, 0], [0, 2, 0]])
    a, b = (0.5, 0.5, 0), (1, 1, 0)
    assert sweep.intersects(wall, a, b, a, b)
    assert sweep.intersects(wall, b, b, b, b)
    assert not sweep.intersects(wall, (1.5, 1.5, 0), (1.5, 2, 0), (2, 1.5, 0), (2, 2, 0))
    assert sweep.intersects(wall, (0, 0, 1), (1, 0, 1), (1, 0, -1), (1, 1, 0))
    for value in (np.nan, np.inf, -np.inf):
        with pytest.raises(ValueError, match="finitos"):
            sweep.intersects(wall, a, b, a, (value, 0, 0))


def test_i6_no_query_on_render_or_cut(level, monkeypatch):
    calls = 0
    original = SegmentSweep.intersects

    def count(self, *args):
        nonlocal calls
        calls += 1
        return original(self, *args)

    monkeypatch.setattr(SegmentSweep, "intersects", count)
    projection = Projection()
    direct = SesionValle(level, manual=True)
    session = SesionValle(level, manual=True, interpolate=True)
    for interval, options, expected in (
        (8.25 * DT, {}, 1),
        (DT / 4, {}, 1),
        (1, {"marcar": True}, 1),
        (1, {"paso_unico": True}, 1),
        (1, {"volver": True}, 1),
        (1, {"pausa": True}, 1),
        (1, {}, 1),
        (DT / 2, {}, 1),
        (DT, {}, 2),
        (0, {"reinicio": True}, 2),
    ):
        assert direct.avanzar(interval, **options) == session.avanzar(interval, **options)
        assert calls == expected
        for _ in range(3):
            session.render(projection.draw)
            direct.render(projection.draw)
        assert foto(session) == foto(direct)
        assert calls == expected


@pytest.mark.parametrize("hz, expected", [(30, 292), (60, 584), (144, 584)])
def test_i7_one_check_per_new_pair_on_clear_route(level, monkeypatch, hz, expected):
    checks = []
    original = SegmentSweep.intersects

    def record(self, *args):
        checks.append(original(self, *args))
        return checks[-1]

    monkeypatch.setattr(SegmentSweep, "intersects", record)
    session = SesionValle(level, manual=False, interpolate=True)
    while not session.terminada:
        session.avanzar(1 / hz)
    assert session.partida.pasos == 585 and session.partida.hitos == 7
    assert checks == [False] * expected


@pytest.mark.gpu
@pytest.mark.window
def test_i6_window_matches_current_frame_at_wall(level):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, 460)
    advance(session, 41, right=True)
    state = session.partida
    first = snapshot(session)
    old_origins = np.array([state.mundo.source_origin(1), state.pos])
    session.avanzar(1.5 * DT, 1.0, 0.0)
    renderer = pintor_valle(level)
    try:
        capture = partial(renderer.frame, capturar=True)
        assert session.render(capture)
        assert renderer.ultimo_frame.draws == 16
        visible = renderer.captura.copy()
        origins = (state.mundo.source_origin(1), state.pos)
        # En este corte manda la tangente inferior de la esfera.
        _, y, z = state.camara.eye.astype(float) - state.pos
        y -= 0.56
        pitch = math.atan2(y, z) + math.asin(0.34 / math.hypot(y, z)) - math.radians(29.75)
        current = snapshot(session)
        current.forward = (0, -math.sin(pitch), -math.cos(pitch))
        current.up = state.camara.up
        assert capture(current, origins)
        np.testing.assert_array_equal(visible, renderer.captura)
        # Control negativo del bloque 106 con el ojo al otro lado de la cara.
        midpoint = blend(first, snapshot(session), 0.5)
        midpoint.forward = current.forward
        midpoint.up = state.camara.up
        assert capture(midpoint, (old_origins + origins) / 2)
        assert np.count_nonzero(visible != renderer.captura) > 0
    finally:
        renderer.cerrar()


@pytest.mark.parametrize(
    "hz, scale, first_tick, first_draw",
    [
        (30, 1, 1, 1),
        (60, 1, 1, 2),
        (120, 1, 2, 3),
        (144, 1, 3, 3),
        (30, 0.25, 2, 3),
        (60, 0.25, 4, 5),
        (120, 0.25, 8, 9),
        (144, 0.25, 10, 10),
    ],
)
def test_i7_first_visible_jump(level, hz, scale, first_tick, first_draw):
    """Ciclos hasta el primer ascenso tras pedir el salto con el acumulador vacío."""
    session = SesionValle(level, manual=True, interpolate=True)
    for _ in range(3):
        session.avanzar(8 * DT, 0, 0)
    session.reloj.scale = scale
    initial = session.partida.pos[1]

    def height(camera, positions):
        return positions[1][1]

    for cycle in range(1, first_draw + 1):
        session.avanzar(1 / hz, 0, 0, salto=cycle == 1)
        assert (session.partida.pos[1] > initial + 1e-6) == (cycle >= first_tick)
        assert (session.render(height) > initial + 1e-6) == (cycle >= first_draw)
