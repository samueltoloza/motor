"""Tests de la RHI: mapeo de features (puro) y contexto real (marcado gpu/window)."""

import pytest

from engine.rhi.api import AdapterDescription, FeatureBit


class TestFeatureBits:
    def test_map_features_traduce_solo_lo_modelado(self) -> None:
        from engine.rhi._wgpu import map_features

        bits = map_features(
            {
                "timestamp-query",
                "push-constants",
                "una-feature-exotica-que-no-modelamos",
            }
        )
        assert bits == FeatureBit.TIMESTAMP_QUERY | FeatureBit.PUSH_CONSTANTS

    def test_map_features_vacio(self) -> None:
        from engine.rhi._wgpu import map_features

        assert map_features(set()) == FeatureBit.NONE

    def test_supports_exige_todos_los_bits(self) -> None:
        desc = AdapterDescription(
            name="x",
            backend="Vulkan",
            adapter_type="IntegratedGPU",
            features=FeatureBit.TIMESTAMP_QUERY | FeatureBit.PUSH_CONSTANTS,
        )
        assert desc.supports(FeatureBit.TIMESTAMP_QUERY)
        assert desc.supports(FeatureBit.TIMESTAMP_QUERY | FeatureBit.PUSH_CONSTANTS)
        assert not desc.supports(FeatureBit.MESH_SHADER)
        assert not desc.supports(FeatureBit.TIMESTAMP_QUERY | FeatureBit.MESH_SHADER)


@pytest.mark.gpu
@pytest.mark.window
class TestGraphicsContextReal:
    def test_clear_frames_en_ventana_real(self) -> None:
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with (
            Window(WindowConfig(title="test-rhi", width=320, height=240)) as window,
            create_graphics_context(window) as gfx,
        ):
            assert gfx.adapter.name
            for _ in range(3):
                window.poll_events()
                gfx.render_clear((0.1, 0.2, 0.3, 1.0))

    def test_render_tras_close_lanza_error_propio(self) -> None:
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with Window(WindowConfig(title="test-rhi-close", width=320, height=240)) as window:
            gfx = create_graphics_context(window)
            gfx.close()
            gfx.close()  # idempotente
            with pytest.raises(RuntimeError, match="cerrado"):
                gfx.render_clear((0.0, 0.0, 0.0, 1.0))
            with pytest.raises(RuntimeError, match="cerrado"):
                gfx.resize(100, 100)

    def test_minimizado_salta_el_frame_sin_fallar(self) -> None:
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with (
            Window(WindowConfig(title="test-rhi-min", width=320, height=240)) as window,
            create_graphics_context(window) as gfx,
        ):
            gfx.resize(0, 0)  # simula minimización notificada por la ventana
            gfx.render_clear((0.0, 0.0, 0.0, 1.0))  # no-op, no explota
            gfx.resize(320, 240)
            gfx.render_clear((0.0, 0.0, 0.0, 1.0))  # vuelve a presentar
