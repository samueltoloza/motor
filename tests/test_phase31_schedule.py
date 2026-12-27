"""Fases del plan ECS, recarga en caliente y presentación a cadencia independiente."""

import importlib
import sys
import threading
from unittest.mock import MagicMock, patch

import pytest

from engine.core import FIXED_DT as DT
from engine.core import GameClock
from engine.ecs import SystemPhase, World, component, i64, system
from engine.jobs import Schedule, ScheduleError, SequentialExecutor, ThreadPoolExecutor
from engine.runtime import Engine

SIM = SystemPhase.SIMULATION
VIEW = SystemPhase.PRESENTATION


@component
class Sample:
    index: i64


@pytest.mark.parametrize("executor_type", [SequentialExecutor, ThreadPoolExecutor])
def test_barriers_context_and_main_thread(executor_type):
    owner = threading.get_ident()
    snapshots = []
    indices = []
    views = []

    @system(writes=(Sample,), records_commands=True)
    def produce(ctx):
        ctx.commands.spawn(Sample(index=ctx.frame))

    @system(reads=(Sample,), queries=[dict(comps=(Sample,))])
    def consume(ctx):
        indices.append((ctx.frame, ctx.wall_frame, ctx.simulation_frame))
        snapshots.append(sum(len(values.index) for (values,) in ctx.queries[0]))

    @system(phase=VIEW, main_thread=True)
    def display(ctx):
        views.append(
            (
                ctx.frame,
                ctx.wall_frame,
                ctx.simulation_frame,
                ctx.interpolation_fraction,
                ctx.dt,
                threading.get_ident(),
            )
        )

    @system(phase=VIEW)
    def independent(ctx):
        pass

    engine = Engine(headless=True, game_clock=GameClock(), executor=executor_type())
    for fn in (independent, produce, consume, display):
        engine.add_system(fn)
    engine.start()
    try:
        assert engine.schedule.stats.stage_widths[-1] == 1
        engine.step(2 * DT)
        engine.step(DT / 2)
        engine.step(1.5 * DT)
        engine.game_clock.pause()
        engine.step(1.0)
        assert indices == [(1, 1, 1), (2, 1, 2), (3, 3, 3), (4, 3, 4)]
        assert snapshots == [1, 2, 3, 4]
        assert views == [
            (1, 1, 2, 0, 2 * DT, owner),
            (2, 2, 2, 0.5, DT / 2, owner),
            (3, 3, 4, 0, 1.5 * DT, owner),
            (4, 4, 4, 1, 1.0, owner),
        ]
    finally:
        engine.close()


def test_reuse_and_filter_without_reordering():
    calls = []

    class Capture(SequentialExecutor):
        def __init__(self):
            self.stages = []

        def run_stage(self, stage, world, timings):
            self.stages.append(stage)
            super().run_stage(stage, world, timings)

    @system(phase=VIEW)
    def display(ctx):
        calls.append("P")

    @system()
    def compute(ctx):
        calls.append("S")

    executor = Capture()
    world = World(debug=False)
    schedule = Schedule(executor)
    schedule.add(display)
    schedule.add(compute)
    initial = schedule.build(world)
    mask = set()
    for _ in range(60):
        for phase in (SIM, VIEW):
            mask.clear()
            mask.add(phase)
            schedule.run(world, DT, phases=mask)
    assert len(executor.stages) == 120 and len({id(s) for s in executor.stages}) == 2
    assert schedule.stats is initial
    assert calls == ["S", "P"] * 60
    for selection in [None, (VIEW, SIM), (phase for phase in (SIM, VIEW))]:
        calls.clear()
        schedule.run(world, DT, phases=selection)
        assert calls == ["P", "S"]
    calls.clear()
    schedule.run(world, DT, phases=[])
    with pytest.raises(ScheduleError):
        schedule.run(world, DT, phases=(SIM, "unknown"))
    assert not calls


def test_reject_unclassified_system():
    @system(phase="presentation")
    def invalid(ctx):
        pass

    schedule = Schedule()
    schedule.add(invalid)
    with pytest.raises(ScheduleError):
        schedule.build(World())


def test_presentation_failure_preserves_completed_steps():
    @system(phase=VIEW)
    def display(ctx):
        if ctx.frame == 1:
            raise ValueError("prueba")

    engine = Engine(headless=True, game_clock=GameClock())
    engine.add_system(display)
    engine.start()
    try:
        with pytest.raises(ValueError):
            engine.step(3 * DT)
        assert engine.game_clock.sim_frame == 3 and not engine.game_clock.in_frame
        assert not engine.game_clock.dropped_steps and not len(engine.phase_stats)
        assert engine.step(DT).simulation_frame == 4
    finally:
        engine.close()


@pytest.mark.parametrize("failure", ["simulation", "presentation", "global", "none"])
def test_real_reload_checks_both_phases(tmp_path, monkeypatch, failure):
    from engine.ecs.components import meta_by_id, meta_of

    name = "phase31_reload_probe"
    file = tmp_path / (name + ".py")
    code = """from engine.ecs import system,SystemPhase,component,i64

FACTOR = 1

@component
class Data:
    value: i64

@system()
def drive(ctx):
    result = ctx.frame / FACTOR
    pass  # drive

@system(phase=SystemPhase.PRESENTATION)
def display(ctx):
    pass  # display
"""
    file.write_text(code, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module(name)
    engine = Engine(headless=True, game_clock=GameClock())
    try:
        engine.add_system(module.drive)
        engine.add_system(module.display)
        engine.start()
        previous = engine.schedule
        original = module.Data
        if failure == "simulation":
            engine.game_clock.pause()
            code = code.replace("pass  # drive", "if ctx.frame == 2: raise LookupError('prueba')")
        elif failure == "presentation":
            code = code.replace("pass  # display", "raise LookupError('prueba')")
        elif failure == "global":
            code = code.replace("FACTOR = 1", "FACTOR = 0")
        file.write_text(code + "\n# recarga\n", encoding="utf-8")
        assert engine.reload_gameplay(module).ok and engine.schedule is not previous
        if failure == "simulation":
            for _ in range(3):
                assert engine.step(1.0).simulation_steps == 0
            engine.game_clock.resume()
        stats = engine.step(4 * DT)
        if failure == "none":
            assert engine.schedule is not previous
            assert stats.simulation_steps == 4 and engine._quarantine is not None
            assert engine.step(DT).simulation_frame == 5
            assert engine._quarantine is None
        else:
            assert engine.schedule is engine.context.schedule is previous
            assert stats.status == "recovered" and not stats.rendered
            assert module.FACTOR == 1 and module.Data is original
            assert meta_by_id(meta_of(original).id).cls is original
            count = {"simulation": 1, "presentation": 4, "global": 0}[failure]
            assert stats.simulation_steps == stats.simulation_frame == count
            assert stats.dropped_steps == 4 - count
            assert engine.step(DT).simulation_frame == count + 1
    finally:
        engine.close()
        sys.modules.pop(name, None)


def test_suspension_and_render_once_per_iteration():
    from engine.render import RenderStage
    from engine.rhi import RhiFrameStats, TextureFormat

    window = MagicMock(framebuffer_size=(320, 240), should_close=False)
    gfx = MagicMock(
        surface_size=(320, 240), surface_format=TextureFormat.BGRA8_UNORM_SRGB, readback_bytes=0
    )
    gfx.begin_frame.return_value.finish.return_value = RhiFrameStats(draws=1, passes=1)
    feature = MagicMock(stage=RenderStage.SCENE, instances=0, tables=0)
    feature.extract.return_value = 0
    events = []

    @system(phase=VIEW)
    def display(ctx):
        events.append("view")

    with (
        patch("engine.platform.Window", return_value=window),
        patch("engine.platform.Input") as device,
        patch("engine.rhi.create_graphics_context", return_value=gfx),
    ):
        engine = Engine(game_clock=GameClock())
        engine.add_feature(feature)
        engine.add_system(display)
        engine.start()
        try:

            def simulate(dt):
                return engine.step(
                    dt,
                    update=lambda c, t: events.append("sim"),
                    before_frame=lambda c, t: events.append("control"),
                )

            assert simulate(3 * DT).rendered
            assert simulate(DT / 2).rendered
            window.framebuffer_size = (0, 0)
            assert simulate(2 * DT).status == "suspended"
            assert events == [
                "control",
                "sim",
                "sim",
                "sim",
                "view",
                "control",
                "view",
                "control",
                "sim",
                "sim",
                "view",
            ]
            assert window.poll_events.call_count == device.return_value.update.call_count == 3
            assert (
                feature.extract.call_count
                == feature.render_in.call_count
                == gfx.begin_frame.call_count
                == 2
            )
        finally:
            engine.close()
