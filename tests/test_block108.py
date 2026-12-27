"""Bloque 108. Brazo de seguimiento, pared de la sala y lectura del pintor."""

import math
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.informe_valle import foto
from games.plataformas.jugar_valle import DT, INCLINACION, SesionValle, pintor_valle
from games.plataformas.valley_view import CloseView
from tests.test_block107 import advance
from tests.test_camera_follow import _segmento_bloqueado as segment_blocked

from engine.camera import FollowCamera
from engine.collision import CollisionMesh, ScalarCollider, TriangleGrid


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def rigid_camera(state):
    """Repetir la consulta con el foco ya amortiguado y el mínimo anterior."""
    camera = FollowCamera(distance=5.0, focus_height=0.0, tau=0.0)
    camera.update(state.camara.focus, 0.0, INCLINACION, dt=0, grid=state.consultas)
    return camera


def assert_head_visible(projection):
    x, y, z, w = np.array([0.0, 0.56, 0.0, 1.0]) @ projection.matrices[2].reshape(4, 4)
    assert abs(x) < w and abs(y) < w and 0.0 < z < w


@pytest.mark.parametrize(
    "forward,side,blocked,short",
    [
        (442, 1, 7, 7),
        (444, 1, 8, 8),
        (446, 1, 8, 8),
        (448, 1, 7, 7),
        (450, 1, 0, 8),
        (444, -1, 0, 4),
    ],
)
def test_i9_physical_arm_at_wall(level, forward, side, blocked, short):
    direct = SesionValle(level, manual=True)
    session = SesionValle(level, manual=True, interpolate=True)
    for game in (direct, session):
        advance(game, forward)
    projection = Projection()
    state = session.partida
    camera = state.camara
    old_hits = close_steps = 0
    for _ in range(54):
        for game in (direct, session):
            game.avanzar(DT, side, 0)
        assert foto(direct) == foto(session)
        old = rigid_camera(state)
        old_hits += segment_blocked(state.rejilla, old)
        assert not segment_blocked(state.rejilla, camera)
        if camera.distance < 0.8:
            close_steps += 1
            assert old.distance == 0.8
            # Impacto independiente contra la pared del nivel, en z = −12.
            distance = (-12 - camera.focus[2]) / np.cos(INCLINACION)
            assert camera.distance == pytest.approx(distance - 0.15, abs=1e-9)
        else:
            np.testing.assert_array_equal(camera.eye, old.eye)
        session.render(projection.draw)
        assert np.isfinite(projection.matrices).all()
        if camera.distance < 0.8:
            direct.render(projection.draw)
            assert_head_visible(projection)
    assert (old_hits, close_steps) == (blocked, short)


@pytest.mark.parametrize("scalar", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_i10_contact_margin_and_recovery(scalar, reverse):
    camera = FollowCamera(distance=5, min_distance=None, focus_height=0)
    rigid = FollowCamera(distance=5, min_distance=0.6, focus_height=0)
    projection = Projection()
    for z, expected in (
        (0.0, 0.0),
        (0.01, 0.005),
        (0.149, 0.0745),
        (0.299, 0.1495),
        (0.3, 0.15),
        (0.301, 0.151),
        (0.49, 0.34),
        (0.94, 0.79),
        (0.95, 0.8),
        (5.0, 4.85),
        (5.2, 5.0),
    ):
        points = np.array([[-2, -2, z], [2, -2, z], [0, 2, z]], np.float32)
        face = np.array([[0, 2, 1] if reverse else [0, 1, 2]], np.int32)
        grid = TriangleGrid(CollisionMesh(points, face), cell_size=0.5)
        query = ScalarCollider(grid) if scalar else grid
        for view in (camera, rigid):
            view.update((0, 0, 0), 0, 0, dt=DT, grid=query)
        assert camera.distance == pytest.approx(expected, abs=1e-6)
        assert rigid.distance == pytest.approx(max(0.6, expected), abs=1e-6)
        np.testing.assert_allclose(camera.eye, (0, 0, expected), atol=1e-6)
        np.testing.assert_array_equal(camera.forward, (0, 0, -1))
        projection.draw(camera, ((0, 0, 0), (0, 0, 0)))
        matrices = projection.matrices.reshape(3, 4, 4)
        assert np.isfinite(matrices).all() and (np.abs(np.linalg.det(matrices)) > 0.1).all()
    assert (camera.frames, camera.shortened_frames, camera.close_frames) == (11, 10, 9)
    assert camera.distance == camera.nominal_distance == 5


@pytest.mark.parametrize("value", [0, -1, np.inf, np.nan])
def test_i10_invalid_clearance(value):
    with pytest.raises(ValueError, match="skin"):
        FollowCamera(min_distance=None, skin=value)
    with pytest.raises(ValueError, match="distance"):
        FollowCamera(min_distance=None, distance=value)
    with pytest.raises(ValueError, match="min_distance"):
        FollowCamera(min_distance=value)


@pytest.mark.parametrize("scalar", [False, True])
def test_i10_custom_margin_and_close_boundary(scalar):
    camera = FollowCamera(distance=5, min_distance=None, focus_height=0, skin=0.25)
    for z, expected in ((0.4, 0.2), (2.75, 2.5)):
        mesh = CollisionMesh([[-1, -1, z], [1, -1, z], [0, 1, z]], [[0, 1, 2]])
        grid = TriangleGrid(mesh, cell_size=0.5)
        query = ScalarCollider(grid) if scalar else grid
        camera.update((0, 0, 0), 0, 0, dt=DT, grid=query)
        assert camera.distance == pytest.approx(expected)
    assert camera.close_frames == 1


def test_i10_ray_on_shared_edge():
    points = [[-1, -1, 0.15], [1, -1, 0.15], [1, 1, 0.15], [-1, 1, 0.15]]
    grid = TriangleGrid(CollisionMesh(points, [[0, 1, 2], [0, 2, 3]]), cell_size=0.5)
    origin = (-0.6838916504597907, -0.70176434184524, 0.0)
    yaw, pitch = -0.5287996698637358, -0.3819026106183774
    expected = 0.15 / (2 * math.cos(yaw) * math.cos(pitch))
    for query in (grid, ScalarCollider(grid)):
        camera = FollowCamera(distance=5, min_distance=None, focus_height=0, tau=0)
        camera.update(origin, yaw, pitch, dt=DT, grid=query)
        assert camera.distance == pytest.approx(expected)
        camera.update((1.00001, 0, 0), 0, 0, dt=DT, grid=query)
        assert camera.distance == 5


def test_i10_short_arm_on_bookmark_and_redraw(level, monkeypatch):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, 442)
    advance(session, 47, right=True)
    calls = 0
    original = ScalarCollider.ray_distance

    def count(self, *args):
        nonlocal calls
        calls += 1
        return original(self, *args)

    monkeypatch.setattr(ScalarCollider, "ray_distance", count)
    projection = Projection()
    assert session.avanzar(1.5 * DT, 1, 0) == 1
    assert not session.view.ready
    camera = session.partida.camara
    assert camera.distance == pytest.approx(0.34148317, abs=1e-7)
    for _ in range(3):
        session.render(projection.draw)
        np.testing.assert_array_equal(projection.eye, camera.eye)
    session.avanzar(0, marcar=True)
    saved = foto(session)
    assert session.reloj.paused and calls == 1
    session.avanzar(0, pausa=True)
    assert session.avanzar(DT, 1, 0) == 1
    assert session.view.ready
    next_frame = foto(session)
    session.avanzar(0, volver=True)
    assert session.reloj.paused and not session.view.ready
    assert foto(session) == saved
    session.render(projection.draw)
    assert calls == 2
    session.avanzar(0, 1, 0, paso_unico=True)
    assert foto(session) == next_frame and calls == 3


def test_i13_display_pitch_is_reversible_and_does_not_change_physics():
    framing = CloseView(INCLINACION)
    camera = FollowCamera()
    camera.update((0, 0, 0), 0, INCLINACION, dt=0, grid=None)
    original = camera.forward.copy()
    pose = SimpleNamespace(
        eye=camera.target,
        forward=camera.forward,
        up=camera.up,
        distance=0.0,
        nominal_distance=5.0,
        obstacle_distance=0.0,
    )
    # El bloque 109 interpola el ángulo en el tiempo, con los dos extremos
    # acotados incluso cuando el ojo coincide con el foco físico.
    framing.advance(pose, (0, 0, 0))
    weights = (0.0, 0.25, 0.37, 0.5, 0.75, 1.0)
    for weight in (*weights, *reversed(weights)):
        view = framing.prepare(pose, weight)
        assert view.eye is pose.eye and view.up is pose.up
        # Con brazo nulo el centro queda a 90°. Se conserva un grado
        # sobre el borde de 30° aun si no cabe la esfera entera.
        expected = (1 - weight) * INCLINACION + weight * math.radians(61)
        np.testing.assert_allclose(
            view.forward, (0, -math.sin(expected), -math.cos(expected)), atol=1e-7
        )
        np.testing.assert_array_equal(camera.forward, original)
    for _ in range(11):
        framing.advance(camera, (0, 0, 0))
    assert framing.prepare(camera) is camera


def test_i13_head_during_interpolated_exit(level):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, 444)
    for _ in range(52):
        session.avanzar(DT, -1, 0)
    projection = Projection()
    camera = session.partida.camara
    for interval in (DT, DT / 4):
        previous = camera.distance
        assert session.avanzar(interval, -1, 0) == 1
        assert session.view.ready
        for index in range(4):
            session.render(projection.draw)
            assert_head_visible(projection)
            assert session.view.distance == pytest.approx(
                previous + (camera.distance - previous) * index / 4
            )
            if index != 3:
                assert session.avanzar(DT / 4, -1, 0) == 0


@pytest.mark.gpu
@pytest.mark.window
def test_i13_window_on_shortest_arm(level):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, 442)
    advance(session, 47, right=True)
    session.avanzar(1.5 * DT, 1, 0)
    state = session.partida
    old = rigid_camera(state)
    assert segment_blocked(state.rejilla, old)
    assert not segment_blocked(state.rejilla, state.camara)
    renderer = pintor_valle(level)
    try:
        capture = partial(renderer.frame, capturar=True)
        assert session.render(capture)
        assert renderer.ultimo_frame.draws == 16
        corrected = renderer.captura.copy()
        origins = (state.mundo.source_origin(1), state.pos)
        hidden = (origins[0], (0.0, -1000.0, 0.0))
        # En la entrada más brusca se reserva un cuarto de grado entre
        # la tangente inferior de la esfera y el borde de la imagen.
        _, y, z = state.camara.eye.astype(float) - state.pos
        y -= 0.56
        pitch = math.atan2(y, z) + math.asin(0.34 / math.hypot(y, z)) - math.radians(29.75)
        expected = SimpleNamespace(
            eye=state.camara.eye,
            forward=(0, -math.sin(pitch), -math.cos(pitch)),
            up=state.camara.up,
        )
        assert capture(expected, origins)
        np.testing.assert_array_equal(corrected, renderer.captura)
        assert capture(expected, hidden)
        assert np.any(corrected != renderer.captura)
        # Sin la inclinación de dibujo el personaje completo queda fuera.
        assert capture(state.camara, origins)
        unframed = renderer.captura.copy()
        assert capture(state.camara, hidden)
        np.testing.assert_array_equal(unframed, renderer.captura)
        assert capture(old, origins)
        assert np.count_nonzero(corrected != renderer.captura) > 0
    finally:
        renderer.cerrar()
