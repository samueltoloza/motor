"""Reproducción local de partidas y comprobación de los ciclos de simulación."""

import sys
from dataclasses import replace
from types import SimpleNamespace

import glfw
import pytest
from games.plataformas import jugar_valle as game
from games.plataformas import replay, valle
from games.plataformas.control_valle import PRIORITARIAS, ControlManual
from games.plataformas.informe_valle import foto
from games.plataformas.mando_valle import MandoValle

from engine.core import GameClock
from engine.ecs import SystemPhase, system
from engine.platform import FakeGamepadSource, Gamepad, GamepadAxis, GamepadButton, Input, Key
from engine.runtime import Engine, ReplayTape


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def test_format(tmp_path):
    path = tmp_path / "route.rpl"
    with pytest.raises(ValueError):
        ReplayTape(b"", 3)
    tape = ReplayTape(bytes(16), 3)
    with pytest.raises(ValueError):
        tape.save(path)
    for dt in (-1, float("nan"), float("inf"), 86401):
        with pytest.raises(ValueError):
            tape.record(dt, b"abc", b"")
    with pytest.raises(ValueError):
        tape.record(0, b"", b"")
    assert len(tape) == 0
    tape.record(0, b"abc", b"initial")
    tape.save(path)
    with pytest.raises(FileExistsError):
        tape.save(path)
    data = path.read_bytes()
    for bad in (
        data[:1],
        data[:-1],
        data + b"!",
        bytes(len(data)),
        data[:31] + bytes([data[31] ^ 1]) + data[32:],
    ):
        path.write_bytes(bad)
        with pytest.raises(ValueError):
            ReplayTape.load(path)


def test_partial_or_divergent():
    tape = ReplayTape(bytes(16), 1)
    for command in (b"a", b"b", b"c"):
        tape.record(game.DT, command, command)
    received = []

    def apply(context, command):
        received.append(command)

    def observe(context, stats):
        return b"a"

    with pytest.raises(ValueError, match="ciclo 2"):
        tape.play(
            Engine(headless=True, game_clock=GameClock()), apply=apply, update=None, observe=observe
        )
    assert received == [b"a", b"b"]
    with pytest.raises(ValueError, match="interrumpida tras 1"):
        tape.play(
            Engine(headless=True, game_clock=GameClock()),
            apply=apply,
            update=lambda context, dt: context.app.request_stop(),
            observe=observe,
        )


def test_cli_and_level(monkeypatch, tmp_path, capsys):
    path = tmp_path / "run.rpl"
    monkeypatch.setattr(sys, "argv", ["valle", "--grabar", str(path)])
    assert game.main() == 0
    first = capsys.readouterr().out.splitlines()[-1]
    assert "7/7 en 585" in first
    with pytest.raises(SystemExit):
        game.main()
    with pytest.raises(ValueError):
        replay.load_recording(path, b"otro nivel")
    monkeypatch.setattr(sys, "argv", ["valle", "--reproducir", str(path)])
    assert game.main() == 0
    assert capsys.readouterr().out.splitlines()[-1] == first
    monkeypatch.setattr(sys, "argv", ["valle", "--reproducir", str(path), "--manual"])
    with pytest.raises(SystemExit):
        game.main()


def test_manual_roundtrip(level, tmp_path, monkeypatch):
    session = game.SesionValle(level, manual=True, driven=True, interpolate=True)
    raw = valle.DESTINO.read_bytes()
    recorder = session.recorder = replay.ValleyRecorder(raw, True)
    source = FakeGamepadSource()
    control = ControlManual(session, mando=MandoValle(Gamepad(source)))
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    device = Input(SimpleNamespace(_handle=None), priority_keys=PRIORITARIAS)
    sequence = [
        (1, None),
        (1, "axis"),
        (0.25, Key.SPACE),
        (0.75, None),
        (1, "away"),
        (3, "back"),
        (2, None),
        (1, "start"),
        (13, Key.B),
        (4, None),
        (4, Key.C),
        (80, Key.X),
        (80, Key.Z),
        (80, Key.P),
        (4, None),
        (5, Key.R),
        (1, None),
    ]
    counts = []

    def before(context, dt):
        factor, action = sequence[len(counts)]
        source.press()
        source.set_axis(GamepadAxis.LEFT_X, 1 if action == "axis" else 0)
        source.set_axis(GamepadAxis.LEFT_Y, 1 if action == "axis" else 0)
        if action in ("away", "back"):
            device._on_focus(None, action == "back")
        elif action == "start":
            source.press(GamepadButton.START)
        elif action is not None and action != "axis":
            device._on_key(None, action, 0, glfw.PRESS, 0)
            device._on_key(None, action, 0, glfw.RELEASE, 0)
        context.wall_dt = factor * game.DT
        previous = session.partida
        control.avanzar(device.update(), context.wall_dt)
        if previous is not session.partida:
            context.wall_dt = 0.0

    def after(context, stats):
        session.finish_interval()
        recorder.finish(session, context, stats)
        counts.append(stats.simulation_steps)
        if len(counts) == 2:
            assert session.partida.pos[0] > 0
            assert session.lateral > 1 and session.forward < -1
        if len(counts) == 3:
            assert session.salto_pendiente
        if len(counts) == 4:
            assert session.partida.vel[1] > 0
        if len(counts) == 11:
            assert session.marca is not None

    Engine(headless=True, game_clock=session.reloj).run(
        frames=len(sequence), before_frame=before, update=session.update, after_frame=after
    )
    assert counts == [1, 1, 0, 1, 0, 0, 0, 0, 8, 1, 0, 1, 0, 0, 1, 0, 1]
    assert session.reloj.dropped_steps == 5
    path = tmp_path / "manual.rpl"
    recorder.tape.save(path)
    tape, manual = replay.load_recording(path, raw)
    assert len(tape) == len(sequence) and manual
    restored = game.SesionValle(level, manual=True, driven=True)
    replay.play(restored, tape)
    assert foto(restored) == foto(session)


def test_drift_and_checkpoint(level):
    session = game.SesionValle(level, manual=True, driven=True)
    recorder = session.recorder = replay.ValleyRecorder(valle.DESTINO.read_bytes(), True)
    trace = []

    def before(context, dt):
        index = len(trace)
        context.wall_dt = (0.03 if index == 0 else 0.97 if index == 1 else 1) * game.DT
        session.avanzar(
            context.wall_dt,
            marcar=index == 445,
            volver=index == 447,
            paso_unico=index in (446, 448),
        )

    def after(context, stats):
        session.finish_interval()
        recorder.finish(session, context, stats)
        trace.append((session.reloj.sim_frame, session.partida.transporte))

    Engine(headless=True, game_clock=session.reloj).run(
        frames=449, before_frame=before, update=session.update, after_frame=after
    )
    assert trace[0][0] == 0 and trace[1][0] == 1
    assert trace[446] == trace[448] and trace[448][1] > 0
    second = game.SesionValle(level, manual=True, driven=True)
    replay.play(second, recorder.tape)
    assert foto(second) == foto(session)
    assert second.marca.paso == 444


@pytest.mark.parametrize("fixed", [True, False])
def test_replay_intervals(fixed):
    intervals = [0.0, 0.25, 0.01]
    engine = Engine(headless=True, game_clock=GameClock() if fixed else None)
    tape = ReplayTape(bytes(16), 1)
    for seconds in intervals:
        tape.record(seconds, b"x", b"y")
    shown = []
    seen = []

    @system(phase=SystemPhase.PRESENTATION)
    def display(context):
        shown.append(context.dt)

    engine.add_system(display)
    tape.play(
        engine,
        apply=lambda *_: None,
        update=lambda context, dt: seen.append(dt),
        observe=lambda *_: b"y",
    )
    assert shown == intervals
    assert seen == ([game.DT] * 8 if fixed else intervals)


def test_snapshot(level, monkeypatch):
    session = game.SesionValle(level, manual=True)
    for _ in range(444):
        session.avanzar(game.DT)
    player = session.partida
    state = replay.snapshot(session, 1)
    player.mundo.support[0] = -2
    assert replay.snapshot(session, 1) != state
    player.mundo.support[0] = 1
    previous = player.camara.up[0]
    player.camara.up[0] = 0.5
    assert replay.snapshot(session, 1) != state
    player.camara.up[0] = previous
    assert replay.snapshot(session, 1) == state
    monkeypatch.setattr(player, "apoyo", replace(player.apoyo, friction=0.53))
    assert replay.snapshot(session, 1) != state
    session.avanzar(game.DT, marcar=True)
    state = replay.snapshot(session, 0)
    monkeypatch.setattr(session, "marca", replace(session.marca, escala=0.25))
    assert replay.snapshot(session, 0) != state


@pytest.mark.gpu
@pytest.mark.window
def test_reopen_display():
    from engine.platform import Window, WindowConfig

    with Window(WindowConfig(width=128, height=96)) as window:
        first = window.present_info()
    with Window(WindowConfig(width=128, height=96)) as window:
        second = window.present_info()
    assert first["window"] and second["window"]
    if first.get("platform") in ("x11", "wayland"):
        assert first["display"] == second["display"]
