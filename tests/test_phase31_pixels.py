"""Presentación del reloj con estados visibles y capturas del dispositivo real."""

import pytest
from examples.simulation_clock import POSITIONS, ClockDisplay, Probe, diagnose

from engine.core import FIXED_DT as DT
from engine.core import GameClock
from engine.platform import WindowConfig
from engine.runtime import Engine


@pytest.mark.parametrize("rate", [30, 60, 144])
def test_probe(rate):
    result = diagnose(rate, rate=rate)
    assert result["iterations"] == result["presentations"] == rate
    assert result["simulation_steps"] == 60
    assert result["rendered"] == result["dropped_steps"] == 0


@pytest.mark.gpu
@pytest.mark.window
def test_interpolation_in_actual_pixels():
    engine = Engine(
        game_clock=GameClock(), window_config=WindowConfig(width=640, height=240, vsync=False)
    )
    probe = Probe()
    try:
        engine.add_system(probe.simulate)
        engine.add_system(probe.present)
        engine.add_feature(ClockDisplay(engine.gfx, probe.samples))
        engine.start()

        def read(dt):
            engine.request_backbuffer_read()
            stats = engine.step(dt, tick=True)
            assert stats.readback_bytes == 640 * 240 * 4
            assert stats.draws == stats.passes == 1 and stats.bytes_extracted == POSITIONS.size
            assert not stats.creations_in_frame
            return engine.last_backbuffer

        first = read(6 * DT)
        assert probe.steps == 6 and probe.views == 1
        assert probe.visual == probe.previous and probe.current > probe.previous
        second = read(DT / 2)
        assert probe.steps == 6 and probe.views == 2
        assert probe.previous < probe.visual < probe.current
        half = len(first) // 2
        assert first[:half] == second[:half] and first[half:] != second[half:]
        engine.game_clock.pause()
        paused = read(1.0)
        assert probe.visual == probe.current and read(1.0) == paused
        engine.game_clock.request_step()
        assert read(1.0) != paused
        assert probe.steps == 7 and probe.views == 5
        last = probe.visual
        engine.game_clock.resume()
        read(DT / 8)
        assert probe.visual == last and probe.steps == 7
        stats = engine.step(DT)
        assert stats.readback_bytes == 0 and engine.last_backbuffer is None
        assert stats.rendered and stats.simulation_steps == 1
    finally:
        engine.close()
