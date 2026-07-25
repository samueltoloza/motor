"""Tests de FrameClock y FrameStats (L1)."""

import pytest

from engine.core import FrameClock, FrameStats


class TestFrameClock:
    def test_tick_avanza_frame_y_devuelve_dt_positivo(self) -> None:
        clock = FrameClock()
        dt = clock.tick()
        assert dt >= 0.0
        assert clock.frame_index == 1
        clock.tick()
        assert clock.frame_index == 2

    def test_clamp_anti_espiral(self) -> None:
        clock = FrameClock(max_dt=0.05)
        clock._last -= 10.0  # simula un stall de 10 s
        assert clock.tick() == 0.05

    def test_max_dt_invalido(self) -> None:
        with pytest.raises(ValueError):
            FrameClock(max_dt=0.0)


class TestFrameStats:
    def test_percentiles_sobre_datos_conocidos(self) -> None:
        stats = FrameStats(capacity=100)
        for i in range(1, 101):
            stats.record(i / 1000.0)  # 1..100 ms
        assert stats.p50_ms == pytest.approx(50.0, abs=1.0)
        assert stats.p99_ms == pytest.approx(99.0, abs=1.0)
        assert stats.fps_median == pytest.approx(20.0, rel=0.05)

    def test_anillo_descarta_lo_viejo(self) -> None:
        stats = FrameStats(capacity=10)
        for _ in range(10):
            stats.record(1.0)  # 1000 ms
        for _ in range(10):
            stats.record(0.001)  # el anillo completo se sobrescribe
        assert stats.p99_ms == pytest.approx(1.0, abs=0.01)
        assert len(stats) == 10

    def test_vacio_devuelve_cero(self) -> None:
        stats = FrameStats()
        assert stats.p50_ms == 0.0
        assert stats.p99_ms == 0.0
        assert stats.fps_median == 0.0

    def test_percentil_fuera_de_rango(self) -> None:
        with pytest.raises(ValueError):
            FrameStats().percentile(101.0)

    def test_capacidad_invalida(self) -> None:
        with pytest.raises(ValueError):
            FrameStats(capacity=0)
