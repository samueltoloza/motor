"""Fase 27, bloque 106. Contrastar lo que recibe el pintor con pasos físicos reales."""

import sys
from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.fase26_control import entrada_activa
from benchmarks.phase27_view import Projection, measure_pair
from games.plataformas import jugar_valle as game
from games.plataformas import valle
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import foto, foto_fisica
from games.plataformas.jugar_valle import DT, SesionValle
from games.plataformas.valley_view import InterpolatedView
from tests.test_bloque99 import enviar
from tests.test_bloque103 import leer, preparar_cli, simular_pintor

from engine.core import GameClock
from engine.platform import Key


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def pose(p):
    return np.array([p.camara.eye, p.mundo.source_origin(1), p.pos], dtype=np.float64)


def rendered_pose(session):
    samples = []

    def frame(camera, positions):
        samples.append(np.array([camera.eye, *positions], dtype=np.float64))
        return True

    before = foto(session)
    assert session.render(frame)
    assert foto(session) == before
    (result,) = samples
    return result


def assert_exact(session):
    np.testing.assert_array_equal(rendered_pose(session), pose(session.partida))


def test_i1_read_only_fraction():
    clock = GameClock()
    assert clock.interpolation_fraction == 0
    assert clock.advance(2.75 * DT) == 2
    assert clock.interpolation_fraction == pytest.approx(0.75)
    assert clock.sim_frame == 2 and clock.wall_frame == 1
    with pytest.raises(AttributeError):
        clock.interpolation_fraction = 0.0
    clock.fixed_dt /= 2
    assert clock.interpolation_fraction == 1
    clock.resume()
    assert clock.interpolation_fraction == 0
    for dt in (0, -DT, np.inf, np.nan):
        clock.fixed_dt = dt
        with pytest.raises(ValueError, match="fixed_dt"):
            _ = clock.interpolation_fraction


@pytest.fixture(scope="module")
def reference(level):
    p = SesionValle(level, manual=False).partida
    trace, poses = [], [pose(p)]
    for _ in range(585):
        p.paso()
        trace.append(foto_fisica(p))
        poses.append(pose(p))
    assert p.victoria and p.hitos == 7
    return trace, np.array(poses)


@pytest.mark.parametrize("hz", [30, 60, 120, 144])
@pytest.mark.parametrize("factor", [1, 4])
def test_i1_i2_physics_and_pose_at_each_frame(level, reference, hz, factor, monkeypatch):
    trace, poses = reference
    s = SesionValle(level, manual=False, interpolate=True)
    s.reloj.scale = 1 / factor
    step = s.partida.paso
    observed = []

    def record():
        step()
        observed.append(foto_fisica(s.partida))

    monkeypatch.setattr(s.partida, "paso", record)
    assert_exact(s)
    previous = None
    repeats = 0
    for cycle in range(1, 585 * hz * factor // 60 + 2):
        s.avanzar(1 / hz)
        n, remainder = divmod(cycle * 60, hz * factor)
        assert s.partida.pasos == min(n, 585)
        if not n or n >= 585:
            expected = poses[min(n, 585)]
        else:
            weight = remainder / (hz * factor)
            assert s.reloj.interpolation_fraction == pytest.approx(weight, abs=1e-12)
            expected = (1 - weight) * poses[n - 1] + weight * poses[n]
        current = rendered_pose(s)
        np.testing.assert_allclose(current, expected, rtol=0, atol=1e-11)
        if hz < cycle <= 2 * hz:
            repeats += int(np.array_equal(current, previous))
        previous = current
        if s.terminada:
            break
    assert repeats == s.reloj.dropped_steps == 0
    assert s.terminada and s.partida.victoria and observed == trace


def test_i1_world_origin_and_jump_in_all_three_matrices(level):
    s = SesionValle(level, manual=True, interpolate=True)
    s.avanzar(8 * DT)
    p = s.partida
    x, y, z = p.mundo.source_origin(1)
    p.mundo.set_translation(1, x + 0.375, y, z)
    output = [0.0, 0.0, 0.0, -1.0]
    p.mundo.write_source_origin(1, output)
    assert output == [x + 0.375, y, z, -1.0]
    with pytest.raises(KeyError):
        p.mundo.write_source_origin(99, output)
    short = [-1.0, -1.0]
    with pytest.raises(ValueError, match="tres componentes"):
        p.mundo.write_source_origin(1, short)
    assert short == [-1.0, -1.0]
    a = pose(p)
    s.avanzar(1.25 * DT, salto=True)
    b = pose(p)
    assert b[0, 1] > a[0, 1] and b[2, 1] > a[2, 1]
    measured, control = Projection(), Projection()
    for weight in (0.25, 0.5, 0.75):
        expected = a * (1 - weight) + b * weight
        camera = SimpleNamespace(eye=expected[0], forward=p.camara.forward, up=p.camara.up)
        control.draw(camera, expected[1:])
        s.render(measured.draw)
        np.testing.assert_allclose(measured.matrices, control.matrices, rtol=1e-6, atol=1e-6)
        s.avanzar(DT / 4)


def test_i3_full_batch_dropped_time_and_early_finish(level, reference):
    s = SesionValle(level, manual=False, interpolate=True)
    assert s.avanzar(8.5 * DT) == 8
    data = reference[1]
    np.testing.assert_allclose(rendered_pose(s), (data[7] + data[8]) / 2)
    assert s.avanzar(1) == 8 and s.reloj.dropped_steps == 52
    assert_exact(s)
    s.avanzar(0.5 * DT)
    assert_exact(s)
    s.avanzar(DT)
    np.testing.assert_allclose(rendered_pose(s), (data[16] + data[17]) / 2)
    for _ in range(70):
        s.avanzar(8 * DT)
    s.avanzar(7 * DT)
    assert s.partida.pasos == 584
    assert s.avanzar(8 * DT) == 1 and s.terminada
    assert_exact(s)


def test_i3_external_pause_does_not_replay_old_pose(level):
    session = SesionValle(level, manual=True, interpolate=True)
    session.avanzar(1.5 * DT)
    assert not np.array_equal(rendered_pose(session), pose(session.partida))
    session.reloj.pause()
    assert_exact(session)
    session.reloj.resume()
    assert_exact(session)


def test_i3_checkpoint_focus_and_reset_on_the_raft(level):
    s = SesionValle(level, manual=True, interpolate=True)
    control, device = ControlManual(s), entrada_activa()
    for _ in range(60):
        s.avanzar(8 * DT)
    s.avanzar(DT / 2)
    assert s.partida.apoyo.source == 1
    assert not np.array_equal(rendered_pose(s), pose(s.partida))
    for events in (("fuera",), ("dentro",), (Key.P,)):
        enviar(device, events)
        control.avanzar(device.update(), 3)
    assert not s.reloj.paused and s.partida.pasos == 480
    assert_exact(s)
    s.avanzar(1.5 * DT)
    marked = pose(s.partida)
    for action in ("marcar", "paso_unico", "volver", "pausa"):
        s.avanzar(1, **{action: True})
        assert_exact(s)
    np.testing.assert_array_equal(rendered_pose(s), marked)
    s.avanzar(1.5 * DT)
    s.avanzar(0, pausa=True)
    assert_exact(s)
    s.avanzar(0, pausa=True)
    assert_exact(s)
    s.avanzar(1.5 * DT)
    s.avanzar(DT, reinicio=True)
    assert_exact(s)
    assert s.partida.pasos == 0 and s.marca is None
    s.avanzar(1.5 * DT)
    s.partida.pos = (0, -1.99, 30)
    s.partida.vel = (0, -10, 0)
    s.avanzar(DT)
    assert s.partida.perdido
    assert_exact(s)
    s.avanzar(DT)
    assert s.partida.pasos == 0
    assert_exact(s)


@pytest.mark.parametrize("manual", [True, False])
def test_i2_cli_with_frame_timing(level, reference, monkeypatch, tmp_path, manual):
    option = "--manual" if manual else "--ventana"
    preparar_cli(monkeypatch, tmp_path, level, [option, "--interpolar", "--cadencia"])
    renderer = simular_pintor(monkeypatch, ())
    frame = renderer.frame
    images = []
    timestamps = iter(i * DT / 2 for i in range(5))
    monkeypatch.setattr(game, "time", SimpleNamespace(perf_counter=lambda: next(timestamps)))

    def draw(camera, positions, **kwargs):
        images.append(np.array([camera.eye, *positions]))
        renderer.ventana.should_close = len(images) == 4
        return frame(camera, positions, **kwargs)

    renderer.frame = draw
    if manual:
        device = entrada_activa()
        monkeypatch.setattr("engine.platform.Input", lambda *args, **kwargs: device)
        monkeypatch.setattr(device.__class__, "close", lambda _: None)
    assert game.main() == (0 if manual else 1)
    start, step = reference[1][:2]
    np.testing.assert_allclose(images, [start, start, (start + step) / 2, step], atol=1e-12)
    data = leer(tmp_path)
    assert data["dibujos"] == 4 and data["paso_final"] == 2
    assert data["normal"]["sin_paso"] == 1


def test_i2_option_requires_window(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["valle", "--interpolar"])
    with pytest.raises(SystemExit) as error:
        game.main()
    assert error.value.code == 2


@pytest.mark.parametrize("eye_only", [False, True])
def test_i4_benchmark_rejects_incomplete_interpolation(level, monkeypatch, eye_only):
    if eye_only:
        prepare = InterpolatedView.prepare

        def skip_objects(view, state, weight):
            prepare(view, state, weight)
            state.mundo.write_source_origin(1, view.positions[0])
            view.positions[1][:] = state.pos

        monkeypatch.setattr(InterpolatedView, "prepare", skip_objects)
    else:
        monkeypatch.setattr(InterpolatedView, "ready", False)
    with pytest.raises(RuntimeError, match="posturas repetidas"):
        measure_pair(level, 0, lambda _: [])


@pytest.mark.gpu
@pytest.mark.window
def test_i4_renderer_displays_midpoint(level):
    s = SesionValle(level, manual=True, interpolate=True)
    for _ in range(60):
        s.avanzar(8 * DT)
    a = pose(s.partida)
    s.avanzar(1.5 * DT, salto=True)
    p = s.partida
    b = pose(p)
    renderer = game.pintor_valle(level)
    try:
        capture = partial(renderer.frame, capturar=True)
        assert s.render(capture)
        assert renderer.ultimo_frame.draws == 16
        midpoint_image = renderer.captura.copy()
        midpoint = (a + b) / 2
        camera = SimpleNamespace(eye=midpoint[0], forward=p.camara.forward, up=p.camara.up)
        assert capture(camera, midpoint[1:])
        np.testing.assert_array_equal(midpoint_image, renderer.captura)
        s.avanzar(0, pausa=True)
        assert s.render(capture)
        assert np.count_nonzero(midpoint_image != renderer.captura) > 0
    finally:
        renderer.cerrar()
