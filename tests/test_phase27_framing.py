"""Cierre de la fase 27. Detección anticipada y silueta completa de la cabeza."""

import math
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.phase27_framing import clipped_heads
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, INCLINACION, SesionValle, pintor_valle
from games.plataformas.valley_view import CloseView
from tests.test_block107 import advance
from tests.test_block109 import display_pitch

from engine.camera import FollowCamera
from engine.collision import CollisionMesh, ScalarCollider, TriangleGrid
from engine.geometry import Solid


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


@pytest.mark.parametrize("margin", [-0.1, math.inf, math.nan])
def test_invalid_probe_margin(margin):
    with pytest.raises(ValueError, match="probe_margin"):
        FollowCamera(probe_margin=margin)


@pytest.mark.parametrize("scalar", [False, True])
@pytest.mark.parametrize("minimum", [0.8, None])
def test_probe_preserves_contact_and_clears_on_reset(scalar, minimum):
    wall = CollisionMesh([[-2, -2, 5], [2, -2, 5], [0, 2, 5]], [[0, 1, 2]])
    grid = TriangleGrid(wall, cell_size=0.5)
    query = ScalarCollider(grid) if scalar else grid
    plain, preview = (
        FollowCamera(distance=5, focus_height=0, min_distance=minimum, tau=0, probe_margin=margin)
        for margin in (0, 1)
    )
    # El contacto dentro del margen solo es informativo. A una distancia
    # de 5 + 10⁻⁸ m, la salida del lote puede redondear a 5 m.
    for z in (-1.01, -1, -0.5, -1e-8, 0, 0.3, 4.8):
        for camera in (plain, preview):
            camera.update((0, 0, z), 0, 0, dt=DT, grid=query)
        assert preview.distance == plain.distance
        np.testing.assert_array_equal(plain.eye, preview.eye)
        assert preview.shortened_frames == plain.shortened_frames
        assert preview.close_frames == plain.close_frames
        if z < -1:
            assert math.isinf(preview.obstacle_distance)
        else:
            assert preview.obstacle_distance == pytest.approx(5 - z, abs=1e-6)
        if -1 <= z < -1e-7:
            assert preview.distance == 5 and math.isinf(plain.obstacle_distance)
    preview.reset((0, 0, 0))
    assert math.isinf(preview.obstacle_distance)
    preview.update((0, 0, 0), 0, 0, dt=DT, grid=query)
    preview.update((0, 0, 0), 0, 0, dt=DT, grid=None)
    assert math.isinf(preview.obstacle_distance) and preview.distance == 5


@pytest.mark.parametrize("gap", [0.5, 0.75, 1.0])
def test_progressive_warning_and_return(gap):
    pose = SimpleNamespace(nominal_distance=5.0, obstacle_distance=5.0 + gap, eye=(0.0, 2.6, 4.75))
    control = CloseView(INCLINACION)
    for _ in range(4):
        control.advance(pose, (0, 0, 0))
    expected = np.interp(gap, [0.5, 1.0], [30, math.degrees(INCLINACION)])
    assert math.degrees(control.pitch) == pytest.approx(expected)
    pose.obstacle_distance = math.inf
    for _ in range(3):
        control.advance(pose, (0, 0, 0))
        expected = max(math.degrees(INCLINACION), expected - 4)
        assert math.degrees(control.pitch) == pytest.approx(expected)
    assert control.prepare(pose) is pose


@pytest.mark.parametrize("yaw", [2.7, 2.8])
@pytest.mark.parametrize("z", [0.0, 1e-8])
def test_oblique_contact_at_cell_boundary(yaw, z):
    mesh = CollisionMesh(
        [[-1, -1, 0], [1, -1, 0], [0, 1, 0], [-1, 5, -1], [1, 5, -1], [0, 7, -1]],
        [[0, 1, 2], [3, 4, 5]],
    )
    grid = TriangleGrid(mesh, cell_size=0.5)
    for margin in (0.0, 1.0):
        for query in (grid, ScalarCollider(grid)):
            camera = FollowCamera(
                distance=5, min_distance=None, focus_height=0, probe_margin=margin
            )
            camera.update((0, 0, z), yaw, 0.0, dt=0.0, grid=query)
            assert camera.distance == pytest.approx(-z / (2 * math.cos(yaw)), abs=1e-15)


@pytest.mark.parametrize(
    "start,side,forward,steps",
    [
        (442, 1, 0, 54),
        (447, 1, 0, 45),
        (448, 1, 0, 45),
        (446, 1, -0.1, 47),
        (452, 1, -0.2, 41),
        (446, -1, 0, 54),
    ],
)
def test_entire_head_in_projection(level, start, side, forward, steps):
    session = SesionValle(level, manual=True, interpolate=True)
    advance(session, start)
    mesh = Solid.sphere(0.34, center=(0, 0.56, 0))
    points = np.column_stack((mesh.positions, np.ones(len(mesh.positions))))
    projection = Projection()
    angles = [math.degrees(INCLINACION)] * 3
    warned = False
    for step in range(1, steps + 1):
        assert session.avanzar(DT if step == 1 else DT / 4, side, forward) == 1
        state = session.partida
        camera = state.camara
        if camera.distance == 5 and math.isfinite(camera.obstacle_distance):
            warned = True
        pose = session._framing.prepare(camera)
        pitch = display_pitch(pose, None)
        assert pitch - min(angles[-3:]) <= 29.50001
        assert pitch >= angles[-1] - 4.00001
        angles.append(pitch)
        projection.draw(pose, (state.mundo.source_origin(1), state.pos))
        for index in range(5):
            if index:
                if index > 1:
                    assert session.avanzar(DT / 4, side, forward) == 0
                session.render(projection.draw)
            projected = points @ projection.matrices[2].reshape(4, 4)
            x, y, z, w = projected.T
            assert np.all((abs(x) < w) & (abs(y) < w) & (z > 0) & (z < w))
            assert not clipped_heads(projection.matrices[2]).any()
    if start in (447, 448):
        assert warned and max(angles) > 49
    if forward == -0.1:
        assert 61 < max(angles) <= 62


def test_center_alone_does_not_detect_cropping(level):
    session = SesionValle(level, manual=True)
    advance(session, 442)
    advance(session, 48, right=True)
    projection = Projection()
    session.render(projection.draw)
    assert not clipped_heads(projection.matrices[2]).any()
    state = session.partida
    # La vista anterior daba un centro válido, con parte de la cabeza fuera.
    pitch = math.radians(46.752629)
    pose = SimpleNamespace(
        eye=state.camara.eye, up=state.camara.up, forward=(0, -math.sin(pitch), -math.cos(pitch))
    )
    projection.draw(pose, (state.mundo.source_origin(1), state.pos))
    matrix = projection.matrices[2].reshape(4, 4)
    x, y, z, w = np.array([0, 0.56, 0, 1]) @ matrix
    assert abs(x) < w and abs(y) < w and 0 < z < w
    assert clipped_heads(matrix).all()


def jumping_turn(level, interpolate):
    session = SesionValle(level, manual=True, interpolate=interpolate)
    advance(session, 444)
    advance(session, 34, right=True)
    for step in range(11):
        assert session.avanzar(DT, 1, 0, step == 0) == 1
    return session


@pytest.mark.parametrize("interpolate", [False, True])
def test_side_correction_replays_on_return(level, interpolate):
    session = jumping_turn(level, interpolate)
    session.avanzar(0, marcar=True)
    projection = Projection()
    session.render(projection.draw)
    saved = projection.matrices.copy()
    assert not clipped_heads(saved[2]).any()
    assert 19 < math.degrees(session.marca.yaw) < 20
    assert session.partida.camara.forward[0] == 0
    frames = []
    for replay in (False, True):
        if replay:
            session.avanzar(0, volver=True)
            session.render(projection.draw)
            np.testing.assert_array_equal(projection.matrices, saved)
        session.avanzar(0, pausa=True)
        for step in range(18):
            assert session.avanzar((1.5 if step == 0 else 1) * DT, 1, 0) == 1
            session.render(projection.draw)
            assert not clipped_heads(projection.matrices[2]).any()
            if replay:
                np.testing.assert_array_equal(projection.matrices, frames[step])
            else:
                frames.append(projection.matrices.copy())
    assert session._framing.yaw == 0.0
    session.avanzar(0, reinicio=True)
    assert session._framing.yaw == 0 and session.marca is None


@pytest.mark.parametrize("sign", [-1, 1])
def test_side_angles_are_symmetric_and_interpolated(sign):
    view = CloseView(INCLINACION)
    near = SimpleNamespace(
        eye=(-sign * 0.547, 1.287, 0.358),
        nominal_distance=5.0,
        obstacle_distance=0.51,
        up=(0, 1, 0),
    )
    view.advance(near, (0, 0, 0))
    assert 18 < math.degrees(view.yaw) * sign < 20
    for fraction in (0.1, 0.37, 0.5, 1.0):
        x, y, z = view.prepare(near, fraction).forward
        assert math.atan2(x, -z) == pytest.approx(view.yaw * fraction)
        assert math.hypot(x, y, z) == pytest.approx(1.0)


@pytest.mark.gpu
@pytest.mark.window
def test_window_jump_at_wall(level):
    session = jumping_turn(level, False)
    renderer = pintor_valle(level)
    projection = Projection()
    try:
        capture = partial(renderer.frame, capturar=True)
        assert session.render(capture)
        assert renderer.ultimo_frame.draws == 16
        frame = renderer.captura.copy()
        state = session.partida
        origins = (state.mundo.source_origin(1), state.pos)
        camera = state.camara
        pitch = session._framing.pitch
        straight = SimpleNamespace(
            eye=camera.eye, up=camera.up, forward=(0, -math.sin(pitch), -math.cos(pitch))
        )
        session.render(projection.draw)
        assert not clipped_heads(projection.matrices[2]).any()
        projection.draw(straight, origins)
        assert clipped_heads(projection.matrices[2]).all()
        assert capture(straight, origins)
        assert np.any(renderer.captura != frame)
        session.avanzar(0, marcar=True)
        session.avanzar(0, 1, 0, paso_unico=True)
        session.avanzar(0, volver=True)
        assert session.render(capture)
        np.testing.assert_array_equal(renderer.captura, frame)
    finally:
        renderer.cerrar()
