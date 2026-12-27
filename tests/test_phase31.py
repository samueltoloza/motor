"""Simulación fija en el núcleo, continuidad y errores del reloj integrado."""

import struct
from unittest.mock import patch

import pytest

from engine.core import FIXED_DT as DT
from engine.core import MAX_STEPS, AppState, EngineConfig, GameClock, RunMode
from engine.ecs import SystemPhase, component, i64, system
from engine.runtime import Engine
from engine.serial import SaveError, checksum, save


@component
class Counter:
    value: i64


@system(queries=[dict(comps=(Counter,), write=(Counter,))], writes=(Counter,))
def accumulate(ctx):
    for (counter,) in ctx.queries[0]:
        counter.value += ctx.frame


def runtime(mode=RunMode.DEV, *, empty=False, clock=None):
    engine = Engine(EngineConfig(mode=mode), headless=True, game_clock=clock or GameClock())
    engine.add_system(accumulate)
    engine.start()
    if not empty:
        engine.world.spawn(Counter(value=0))
    return engine


def value(engine):
    return int(next(iter(engine.world.query(Counter)))[0].value[0])


@pytest.mark.parametrize("mode", list(RunMode))
@pytest.mark.parametrize("rate", [30, 60, 120, 144])
def test_identical_world_at_different_cadences(mode, rate):
    control = runtime()
    for _ in range(60):
        control.step(DT, tick=True)
    expected = checksum(control.world)
    control.close()

    updates = []
    observations = []
    controls = []
    engine = runtime(mode)

    def update(context, dt):
        assert context.game_clock is engine.game_clock
        assert context.simulation_frame == context.game_clock.sim_frame + 1
        assert dt == DT
        updates.append(context.simulation_frame)

    engine.run(
        rate,
        fixed_dt=1 / rate,
        update=update,
        before_frame=lambda ctx, dt: controls.append(dt),
        after_frame=lambda ctx, stats: observations.append(stats),
    )
    assert updates == list(range(1, 61))
    assert controls == [1 / rate] * rate
    assert len(engine.phase_stats) == len(engine.app.stats) == len(observations) == rate
    assert sum(s.simulation_steps for s in observations) == 60
    assert [s.simulation_frame for s in observations] == [
        i * 60 // rate for i in range(1, rate + 1)
    ]
    assert [s.wall_frame for s in observations] == list(range(1, rate + 1))
    assert all(s.status == "headless" and not s.dropped_steps for s in observations)
    assert engine.game_clock.sim_frame == 60
    assert value(engine) == 1830 and checksum(engine.world) == expected


def test_legacy_order_and_fixed_interval_unchanged():
    events = []

    @system(phase=SystemPhase.PRESENTATION)
    def display(ctx):
        events.append(("view", ctx.dt, ctx.frame))

    @system()
    def drive(ctx):
        events.append(("sim", ctx.dt, ctx.frame))

    engine = Engine(headless=True)
    engine.add_system(display)
    engine.add_system(drive)
    engine.run(2, fixed_dt=DT / 2)
    assert events == [(name, DT / 2, i) for i in (1, 2) for name in ("view", "sim")]
    assert engine.last_frame.simulation_steps == 1 and engine.last_frame.simulation_frame == 2


def test_pause_scale_and_inspection():
    engine = runtime()
    clock = engine.game_clock
    try:
        assert engine.step(DT / 2).interpolation_fraction == pytest.approx(0.5)
        original = checksum(engine.world)
        clock.pause()
        for i in range(60):
            stats = engine.step(
                0.5, tick=True, update=lambda *args: pytest.fail("se simuló en pausa")
            )
            assert stats.simulation_steps == stats.simulation_frame == stats.dropped_steps == 0
            assert stats.wall_frame == i + 2 and stats.interpolation_fraction == 1.0
        assert checksum(engine.world) == original

        def inspect(context, dt):
            context.game_clock.request_step()

        stats = engine.step(20, before_frame=inspect)
        assert stats.simulation_steps == 1 and stats.interpolation_fraction == 1.0
        assert clock.paused and clock.interpolation_fraction == 0.5
        assert engine.step(50).simulation_steps == 0
        clock.request_step()
        with pytest.raises(ValueError):
            clock.request_step()
        clock.resume()
        assert engine.step(DT / 2).simulation_steps == 0
        assert engine.step(DT / 2).simulation_frame == 2
        assert value(engine) == 3
        clock.scale = 0.0
        assert engine.step(10).simulation_steps == 0 and not clock.paused
        clock.scale = 0.5
        assert engine.step(DT).simulation_steps == 0
        assert engine.step(DT).simulation_steps == 1
        clock.scale = 2.0
        assert engine.step(DT).simulation_steps == 2
        assert value(engine) == 15
    finally:
        engine.close()


def test_stall_and_recovery():
    engine = runtime()
    stats = engine.step(1)
    assert stats.simulation_steps == MAX_STEPS == 8
    assert stats.dropped_steps == engine.game_clock.dropped_steps == 52
    assert value(engine) == 36 and stats.interpolation_fraction == 0
    stats = engine.step(DT)
    assert stats.simulation_frame == 9 and stats.dropped_steps == 0
    assert engine.game_clock.dropped_steps == 52
    engine.close()


def test_raw_wall_time_before_clamp():
    engine = runtime()
    # Reloj sintético aislado del cronómetro de fases.
    from types import SimpleNamespace

    times = iter([10.0, 11.0])
    with patch("engine.core.clock.time", SimpleNamespace(perf_counter=lambda: next(times))):
        engine.run(1)
    assert engine.last_frame.simulation_steps == 8 and engine.last_frame.dropped_steps == 52
    assert engine.app.clock.last_raw_dt == 1.0


@pytest.mark.parametrize("invalid", [True, -1, float("nan"), float("inf"), 10**400, "1", None])
def test_invalid_wall_interval(invalid):
    engine = runtime()
    try:
        engine.step(DT / 2)
        clock = engine.game_clock
        with pytest.raises(ValueError):
            engine.step(invalid, tick=True)
        assert clock.wall_frame == 1 and clock.sim_frame == engine.app.clock.frame_index == 0
        assert not clock.in_frame
        assert engine.step(DT / 2).simulation_steps == 1
    finally:
        engine.close()


@pytest.mark.parametrize("invalid", [-1, True, 3.5])
def test_no_truncated_indices(invalid):
    clock = GameClock(sim_frame=4)
    with pytest.raises(ValueError):
        clock.restore(invalid)
    assert clock.sim_frame == 4


def test_clock_confirmation_contract():
    clock = GameClock()
    with pytest.raises(ValueError):
        clock.request_step()
    driver = clock.acquire()
    assert driver.begin_frame(3 * DT) == 3 and clock.sim_frame == 0
    with pytest.raises(RuntimeError):
        clock.advance(0.0)
    with pytest.raises(RuntimeError):
        driver.begin_frame(DT)
    with pytest.raises(RuntimeError):
        clock.restore(99)
    driver.commit_step()
    driver.end_frame()
    assert clock.sim_frame == 1 and clock.dropped_steps == 2
    with pytest.raises(RuntimeError):
        driver.commit_step()
    with pytest.raises(RuntimeError):
        driver.end_frame()
    driver.close()
    assert clock.advance(DT) == 1 and clock.sim_frame == 2


@pytest.mark.parametrize("source", ["update", "system"])
def test_failed_step_does_not_claim_a_burst(source):
    events = []

    def update(context, dt):
        if source == "update" and context.simulation_frame == 2:
            raise LookupError("prueba")

    @system()
    def drive(ctx):
        if source == "system" and ctx.frame == 2 and len(events) == 1:
            events.append("failed")
            raise LookupError("prueba")
        events.append(ctx.frame)

    engine = Engine(headless=True, game_clock=GameClock())
    engine.add_system(drive)
    engine.start()
    try:
        with pytest.raises(LookupError, match="prueba"):
            engine.step(1.0, tick=True, update=update)
        clock = engine.game_clock
        assert not clock.in_frame and engine.last_frame.status == "idle"
        assert clock.sim_frame == engine.context.simulation_frame == 1
        assert clock.dropped_steps == 59 and not len(engine.phase_stats)
        assert engine.step(DT).simulation_frame == 2 and events[-1] == 2
    finally:
        engine.close()


def test_stop_finishes_only_current_simulation():
    engine = runtime()

    def update(context, dt):
        if context.simulation_frame == 2:
            context.app.request_stop()

    engine.run(10, update=update, fixed_dt=4 * DT)
    assert engine.app.state is AppState.STOPPED and engine.game_clock.wall_frame == 1
    assert engine.last_frame.simulation_steps == engine.last_frame.dropped_steps == 2
    assert value(engine) == 3


@pytest.mark.parametrize("action", ["pause", "scale", "shutdown"])
def test_interrupt_in_manual_step(action):
    engine = runtime()

    def update(context, dt):
        if action == "pause":
            context.game_clock.pause()
        elif action == "scale":
            context.game_clock.scale = 0
        else:
            context.app.shutdown()
        assert context.app.state is AppState.STARTED

    try:
        stats = engine.step(4 * DT, update=update)
        assert stats.simulation_steps == 1 and stats.dropped_steps == 3
        assert value(engine) == 1
        assert engine.app.stop_requested == (action == "shutdown")
    finally:
        engine.close()


def test_controls_cannot_advance_or_replace_the_clock():
    engine = runtime()
    clock = engine.game_clock
    clock.pause()
    clock.restore(50)

    def before(context, dt):
        assert context.simulation_frame == 50
        with pytest.raises(AttributeError):
            context.game_clock = GameClock()
        with pytest.raises(RuntimeError):
            clock.advance(4 * DT)
        with pytest.raises(RuntimeError):
            clock.acquire()
        with pytest.raises(RuntimeError):
            clock.step_once()
        clock.request_step()

    try:
        other = Engine(headless=True, game_clock=clock)
        with pytest.raises(RuntimeError):
            other.start()
        assert engine.step(30, before_frame=before).simulation_frame == 51
        assert value(engine) == 51 and clock.wall_frame == 1
        stats = engine.step(30, before_frame=lambda context, dt: clock.resume())
        assert stats.simulation_steps == stats.dropped_steps == 0
        assert engine.step(DT).simulation_frame == 52
    finally:
        engine.close()
    assert clock.advance(DT) == 1 and clock.sim_frame == 53


def test_save_restores_simulation_without_wall_debt(tmp_path):
    path = tmp_path / "clock.mw"
    source = runtime()
    for _ in range(120):
        source.step(DT / 2, tick=True)
    source.save_game(path)
    initial = checksum(source.world)
    source.step(DT)
    expected = checksum(source.world)
    source.close()

    restored = runtime(empty=True)
    try:
        restored.step(DT / 2, tick=True)
        restored.game_clock.pause()
        restored.game_clock.request_step()
        restored.app.clock.restore(5)
        info = restored.load_game(path)
        assert info.frame_index == restored.game_clock.sim_frame == 60
        assert restored.app.clock.frame_index == 5 and restored.game_clock.wall_frame == 1
        assert restored.game_clock.interpolation_fraction == 0
        assert restored.step(1.0).simulation_steps == 0 and checksum(restored.world) == initial
        restored.game_clock.resume()
        assert restored.step(DT).simulation_frame == 61
        assert checksum(restored.world) == expected
    finally:
        restored.close()


def test_save_only_at_confirmed_boundaries(tmp_path):
    engine = runtime()
    path = tmp_path / "clock.mw"

    def update(context, dt):
        with pytest.raises(RuntimeError):
            engine.save_game(path)
        with pytest.raises(RuntimeError):
            engine.load_game(path)
        assert not path.exists()

    engine.run(1, fixed_dt=2 * DT, update=update, after_frame=lambda c, s: engine.save_game(path))
    other = runtime(empty=True)
    try:
        assert other.load_game(path).frame_index == 2
    finally:
        other.close()


@pytest.mark.parametrize("integrated", [True, False])
def test_negative_saved_index_rejected_before_install(tmp_path, integrated):
    path = tmp_path / "clock.mw"
    source = runtime()
    # El registro de scratch puede estar poblado por otras pruebas.
    with patch("engine.serial.formato.snapshot_all", return_value={}):
        save(source.world, path, frame_index=2)
    source.close()
    data = path.read_bytes()
    marker = struct.pack("<q", 2)
    assert data[-12:-4] == marker
    path.write_bytes(data[:-12] + struct.pack("<q", -1) + data[-4:])
    engine = Engine(headless=True, game_clock=GameClock() if integrated else None)
    try:
        original = checksum(engine.world)
        with pytest.raises(SaveError):
            engine.load_game(path)
        assert original == checksum(engine.world)
        if integrated:
            assert engine.game_clock.sim_frame == 0
    finally:
        engine.close()
