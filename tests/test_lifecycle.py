"""Tests de Application (L1)."""

import gc
import time

import pytest

from engine.core import Application, AppState, EngineConfig, GcPolicy, RunMode


class TestApplication:
    def test_run_ejecuta_frames_y_para(self) -> None:
        app = Application()
        frames: list[float] = []

        def frame(dt: float) -> None:
            frames.append(dt)
            if len(frames) >= 5:
                app.request_stop()

        app.run(frame)
        assert len(frames) == 5
        assert app.state is AppState.STOPPED
        assert app.clock.frame_index == 5
        assert len(app.stats) == 5

    def test_estados_invalidos(self) -> None:
        app = Application()
        app.request_stop()
        app.run(lambda dt: None)
        with pytest.raises(RuntimeError):
            app.start()
        with pytest.raises(RuntimeError):
            app.run(lambda dt: None)

    def test_politica_host_no_toca_gc(self) -> None:
        assert gc.isenabled()
        app = Application(EngineConfig(gc_policy=GcPolicy.HOST, mode=RunMode.PERF))
        app.request_stop()
        app.run(lambda dt: None)
        assert gc.isenabled()

    def test_politica_engine_perf_desactiva_gc_solo_durante_run(self) -> None:
        observed: list[bool] = []
        app = Application(EngineConfig(gc_policy=GcPolicy.ENGINE, mode=RunMode.PERF))

        def frame(dt: float) -> None:
            observed.append(gc.isenabled())
            app.request_stop()

        try:
            app.run(frame)
            assert observed == [False]
            assert gc.isenabled()
        finally:
            gc.unfreeze()  # no dejar residuo del freeze en el runner de tests
            if not gc.isenabled():
                gc.enable()

    def test_telemetria_registra_dt_crudo_no_clampeado(self) -> None:
        """Constitución §4: el p99 debe ver los stalls reales, no el clamp."""
        app = Application(EngineConfig(max_frame_dt=0.001))  # clamp agresivo

        def frame(dt: float) -> None:
            assert dt <= 0.001  # la simulación recibe el dt clampeado
            time.sleep(0.02)  # stall de 20 ms, 20x el clamp
            if app.clock.frame_index >= 3:
                app.request_stop()

        app.run(frame)
        # la telemetría ve el stall real (>=20 ms), no el clamp de 1 ms
        assert app.stats.p99_ms >= 15.0

    def test_gc_freeze_se_revierte_en_el_apagado(self) -> None:
        app = Application(EngineConfig(gc_policy=GcPolicy.ENGINE, mode=RunMode.PERF))
        frozen_during: list[int] = []

        def frame(dt: float) -> None:
            frozen_during.append(gc.get_freeze_count())
            app.request_stop()

        try:
            app.start()
            app.apply_gc_policy()  # el freeze es explícito y posterior a la carga
            app.run(frame)
            assert frozen_during[0] > 0  # hubo freeze durante la ejecución
            assert gc.get_freeze_count() == 0  # y se revirtió al apagar
        finally:
            gc.unfreeze()
            if not gc.isenabled():
                gc.enable()

    def test_start_no_toca_el_gc(self) -> None:
        """El freeze debe ver la escena cargada, no el mundo vacío
        (Constitución §6.1; hallazgo bloqueante del panel de Fase 4)."""
        app = Application(EngineConfig(gc_policy=GcPolicy.ENGINE, mode=RunMode.PERF))
        try:
            app.start()
            assert gc.get_freeze_count() == 0  # start() ya no congela
            app.apply_gc_policy()
            assert gc.get_freeze_count() > 0
        finally:
            gc.unfreeze()

    def test_start_pasa_contexto_a_los_plugins(self) -> None:
        """Sin esto un plugin de L3 nunca vería world/schedule/gfx."""
        visto = []

        class Espia:
            @property
            def info(self):
                from engine.core import PluginInfo

                return PluginInfo(name="espia")

            def activate(self, ctx) -> None:
                visto.append(ctx)

            def deactivate(self, ctx) -> None:
                pass

        contexto = object()
        app = Application()
        app.plugins.register(Espia())
        app.start(context=contexto)
        assert visto == [contexto]

    def test_politica_engine_dev_no_desactiva_gc(self) -> None:
        observed: list[bool] = []
        app = Application(EngineConfig(gc_policy=GcPolicy.ENGINE, mode=RunMode.DEV))

        def frame(dt: float) -> None:
            observed.append(gc.isenabled())
            app.request_stop()

        app.run(frame)
        assert observed == [True]

    def test_excepcion_en_frame_restaura_gc_y_apaga(self) -> None:
        app = Application(EngineConfig(gc_policy=GcPolicy.ENGINE, mode=RunMode.PERF))

        def frame(dt: float) -> None:
            raise RuntimeError("boom")

        try:
            with pytest.raises(RuntimeError, match="boom"):
                app.run(frame)
            assert gc.isenabled()
            assert app.state is AppState.STOPPED
        finally:
            gc.unfreeze()
            if not gc.isenabled():
                gc.enable()
