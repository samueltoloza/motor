"""El ciclo del núcleo debe funcionar por sí solo y conducir el ejemplo de integración."""

import gc
from unittest.mock import MagicMock, patch

import pytest

from engine.core import Application, AppState, EngineConfig, GcPolicy, PluginInfo, RunMode
from engine.runtime import Engine

DT = 1 / 60


@pytest.mark.parametrize("mode", list(RunMode))
@pytest.mark.parametrize(("start", "count"), [(0, 0), (0, 1), (5, 6), (450, 6)])
def test_relative_budget_and_fixed_step(mode, start, count):
    engine = Engine(EngineConfig(mode=mode), headless=True)
    engine.start()
    engine.app.clock.restore(start)
    events = []

    def update(context, dt):
        assert context is engine.context
        events.append(("update", context.app.clock.frame_index, dt))

    def observe(context, stats):
        assert stats is engine.last_frame
        assert stats.status == "headless" and not stats.rendered
        assert stats.surface_size is stats.render_size is context.surface is None
        assert not (stats.draws or stats.passes or stats.creations_in_frame or stats.readback_bytes)
        events.append(("after", stats.frame_index, None))

    def system(world, dt, index):
        assert world is engine.world
        events.append(("systems", index, dt))

    with patch.object(type(engine.schedule), "run", side_effect=system):
        engine.run(count, update=update, after_frame=observe, fixed_dt=DT)
    assert events == [
        (phase, index, dt)
        for index in range(start + 1, start + count + 1)
        for phase, dt in (("update", DT), ("systems", DT), ("after", None))
    ]
    assert engine.app.clock.frame_index == start + count
    assert len(engine.app.stats) == len(engine.phase_stats) == count
    assert engine.app.state is AppState.STOPPED


def test_raw_clock_survives_fixed_step():
    engine = Engine(headless=True)
    engine.start()
    update = MagicMock()
    with patch("engine.core.clock.time.perf_counter", side_effect=[11.0, 11.5, 11.6, 11.7]):
        engine.run(1, update=update, fixed_dt=DT)
    update.assert_called_once_with(engine.context, DT)
    assert engine.app.stats.p50_ms == 500.0


@pytest.mark.parametrize("value", [-1, True, 2.7, "3"])
def test_invalid_frame_budget(value):
    app = Application()
    with pytest.raises(ValueError):
        app.run(lambda dt: pytest.fail("se ejecutó una iteración"), frames=value)
    assert app.state is AppState.CREATED
    engine = Engine(headless=True)
    with pytest.raises(ValueError):
        engine.run(value)
    assert engine.app.state is AppState.STOPPED and not engine.app.clock.frame_index


@pytest.mark.parametrize("value", [0, -1, True, float("inf"), float("nan"), "3", 10**400])
def test_invalid_time_step(value):
    engine = Engine(headless=True)
    with pytest.raises(ValueError):
        engine.run(1, fixed_dt=value)
    assert engine.app.state is AppState.STOPPED and not engine.app.clock.frame_index


def test_stop_and_reentry():
    engine = Engine(headless=True)
    observed = []

    def update(context, dt):
        with pytest.raises(RuntimeError):
            engine.step(dt)
        with pytest.raises(RuntimeError):
            engine.run(1)
        if context.app.clock.frame_index == 3:
            context.app.request_stop()

    engine.run(update=update, after_frame=lambda context, stats: observed.append(stats.frame_index))
    assert observed == [1, 2, 3]
    assert engine.app.clock.frame_index == 3


@pytest.mark.parametrize("action", ["close", "run", "shutdown"])
def test_no_gc_policy_after_interrupted_start(action):
    engine = Engine(EngineConfig(mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE), headless=True)
    operation = {
        "close": engine.close,
        "run": lambda: engine.run(1),
        "shutdown": engine.app.shutdown,
    }[action]
    with patch.object(gc, "disable") as disable, patch.object(gc, "freeze") as freeze:
        with pytest.raises(RuntimeError):
            engine.start(lambda world: operation())
        engine.close()
    assert engine.app.state is AppState.STOPPED
    freeze.assert_not_called()
    disable.assert_not_called()


def test_observer_cannot_add_steps():
    engine = Engine(headless=True)

    def observe(context, stats):
        with pytest.raises(RuntimeError):
            engine.step(DT, tick=True)
        with pytest.raises(RuntimeError):
            engine.close()
        if stats.frame_index == 2:
            context.app.shutdown()
            assert context.app.state is AppState.RUNNING

    engine.run(5, after_frame=observe)
    assert engine.app.clock.frame_index == len(engine.app.stats) == len(engine.phase_stats) == 2


def test_recursive_plugin_and_invalid_budget():
    plugin = MagicMock()
    plugin.info = PluginInfo(name="probe")
    engine = Engine(headless=True)
    engine.app.plugins.register(plugin)
    with pytest.raises(ValueError):
        engine.run(-1)
    plugin.activate.assert_not_called()
    engine = Engine(headless=True)
    engine.app.plugins.register(plugin)

    def activate(context):
        with pytest.raises(RuntimeError):
            engine.close()
        with pytest.raises(RuntimeError):
            engine.run(0)
        with pytest.raises(RuntimeError):
            context.app.start()

    plugin.activate.side_effect = activate
    plugin.deactivate.side_effect = lambda context: context.app.shutdown()
    engine.run(0)
    assert plugin.activate.call_count == plugin.deactivate.call_count == 1


def test_paired_ratios(monkeypatch, capsys):
    from types import SimpleNamespace

    from benchmarks import phase30_runtime as bench

    samples = iter(
        t for duration in [1000, 2000, 100000, 10000, 100000, 200000] for t in (0, duration)
    )
    clock = SimpleNamespace(perf_counter=lambda: 0, perf_counter_ns=lambda: next(samples))
    monkeypatch.setattr(bench, "time", clock)
    monkeypatch.setattr(bench, "sample_floor", lambda count: [1.0] * count)
    bench.measure(3, 1, 0, False)
    assert "mediana_B/A=2.0000" in capsys.readouterr().out


@pytest.mark.parametrize("stage", ["start", "update", "after", "success"])
def test_plugin_context_and_shutdown(stage):
    engine = Engine(EngineConfig(mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE), headless=True)
    plugin = MagicMock()
    plugin.info = PluginInfo(name="probe")
    engine.app.plugins.register(plugin)
    enabled = gc.isenabled()
    frozen = bool(gc.get_freeze_count())

    def fail(*args):
        raise LookupError("prueba")

    if stage == "success":
        engine.run(1)
    else:
        with pytest.raises(LookupError, match="prueba"):
            if stage == "start":
                engine.start(scene=fail)
            else:
                engine.run(1, update=fail if stage == "update" else None, after_frame=fail)
    engine.close()
    assert engine.app.state is AppState.STOPPED
    assert plugin.activate.call_count == plugin.deactivate.call_count == 1
    assert (
        plugin.activate.call_args.args[0] is plugin.deactivate.call_args.args[0] is engine.context
    )
    assert gc.isenabled() == enabled and bool(gc.get_freeze_count()) == frozen


def test_host_freeze_preserved():
    app = Application(EngineConfig(mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE))
    with (
        patch.object(gc, "get_freeze_count", return_value=10),
        patch.object(gc, "freeze") as freeze,
        patch.object(gc, "unfreeze") as unfreeze,
    ):
        app.start()
        app.apply_gc_policy()
        app.shutdown()
    freeze.assert_not_called()
    unfreeze.assert_not_called()


def exercise_example(monkeypatch, count, window):
    from games.plataformas.__main__ import correr

    wiring = {}
    runs = []
    steps = []
    run, step = Engine.run, Engine.step

    def record_run(self, *args, **kwargs):
        runs.append(self)
        return run(self, *args, **kwargs)

    def record_step(self, dt, **kwargs):
        assert self is wiring["engine"] and dt == DT
        stats = step(self, dt, **kwargs)
        steps.append((stats.frame_index, stats.rendered))
        return stats

    monkeypatch.setattr(Engine, "run", record_run)
    monkeypatch.setattr(Engine, "step", record_step)
    result = correr(count, verbose=False, dibujar=window, inspector=wiring.update)
    assert runs == [wiring["engine"]]
    assert steps == [(i, window) for i in range(1, count + 1)]
    assert result["_frames"] == count
    assert result["_frames_dibujados"] == (count if window else 0)
    assert wiring["engine"].app.state is AppState.STOPPED
    return result


def test_reference_script(monkeypatch):
    # Referencia ejecutada antes del cambio. El consumo depende del hilo de audio.
    result = exercise_example(monkeypatch, 1200, False)
    assert result["63_64_frames_con_suelo"] == 1180
    assert result["64_pares_de_pared"] == 270
    assert result["64_frames_con_techo"] == 194
    assert result["65_contactos_resueltos"] == 1745
    assert result["66_metros_transportados"] == pytest.approx(4.946952548)
    assert result["67_frames_camara_acortada"] == 328
    assert result["68_bloques_con_audio"] == 1200
    assert result["_metros_recorridos"] == pytest.approx(97.252977865)
    assert result["_posicion_final"] == pytest.approx((22.72379111, 1.8, 30))
    assert result["_dentro_del_recinto"]


@pytest.mark.window
@pytest.mark.gpu
def test_presented_script(monkeypatch):
    exercise_example(monkeypatch, 2, True)


def test_standalone_probe():
    from examples.runtime_diagnostics import diagnose

    result = diagnose(3)
    assert result["completed"] == 3
    assert result["presented"] == result["readback_bytes"] == 0
    assert result["last_frame"]["status"] == "headless"
    with pytest.raises(ValueError):
        diagnose(1, capture=True)


@pytest.mark.window
@pytest.mark.gpu
def test_standalone_window():
    from examples.runtime_diagnostics import diagnose

    result = diagnose(4, window=True, scale=50, capture=True)
    assert result["completed"] == result["presented"] == 4
    assert result["draws"] == 8 and result["creations_in_frame"] == 0
    assert result["readback_bytes"] == 4 and len(result["first_pixel_rgba"]) == 8
    assert result["last_frame"]["readback_bytes"] == 0
    assert result["last_frame"]["render_size"] == (401, 226)
