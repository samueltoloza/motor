"""Pruebas unitarias y en GPU del bloom HDR real (`BloomPipeline`)."""

from types import SimpleNamespace

import numpy as np
import pytest

from engine.core import EngineConfig, RunMode
from engine.platform import WindowConfig
from engine.render import (
    CURVA_ACES,
    BloomPipeline,
    FullscreenPass,
    RenderFeature,
    TonemapFeature,
    tonemap_wgsl,
)
from engine.rhi import DepthState, TextureFormat
from engine.runtime import Engine


class _BrightSpot(RenderFeature):
    """Dibuja un cuadro HDR intenso sobre fondo negro para medir el halo."""

    def __init__(self, gfx):
        self.gfx = gfx
        self.pass_ = None

    def build(self, world, destination):
        self.pass_ = FullscreenPass(
            self.gfx,
            fragment_wgsl="""
@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let q = abs(in.uv);
  let inside = q.x < 0.20 && q.y < 0.20;
  let color = select(vec3f(0.0), vec3f(6.0, 3.0, 1.0), inside);
  return vec4f(color, 1.0);
}
""",
            bindings=(),
            entries=(),
            color_format=destination.color_format,
            depth=DepthState(format=destination.depth),
            label="bright-spot",
        )

    def extract(self, frame):
        return 0

    def render(self, render_pass):
        self.pass_.draw(render_pass)


def test_tonemap_wgsl_bloom_toggle():
    plain = tonemap_wgsl(encode_srgb=False, with_bloom=False)
    with_bloom = tonemap_wgsl(encode_srgb=False, with_bloom=True)
    assert "bloom_source" not in plain
    assert "bloom_source" in with_bloom
    assert "@binding(3)" in with_bloom


def test_bloom_validacion_parametros():
    bad_source = SimpleNamespace(format=TextureFormat.RGBA8_UNORM, width=64, height=64)
    with pytest.raises(ValueError, match="RGBA16_FLOAT"):
        BloomPipeline(None, bad_source)

    good_source = SimpleNamespace(format=TextureFormat.RGBA16_FLOAT, width=64, height=64)
    with pytest.raises(ValueError, match="threshold"):
        BloomPipeline(None, good_source, threshold=-0.1)
    with pytest.raises(ValueError, match="knee"):
        BloomPipeline(None, good_source, knee=1.5)
    with pytest.raises(ValueError, match="intensity"):
        BloomPipeline(None, good_source, intensity=-1.0)
    with pytest.raises(ValueError, match="levels"):
        BloomPipeline(None, good_source, levels=0)


@pytest.mark.gpu
@pytest.mark.window
def test_bloom_gpu_genera_halo_y_redimensiona():
    def render_halo(intensity: float) -> tuple[np.ndarray, int]:
        engine = Engine(
            EngineConfig(app_name="test-bloom", mode=RunMode.PERF),
            window_config=WindowConfig(title="test-bloom", width=160, height=160),
            headless=False,
            scene_hdr=True,
            scene_clear=(0.0, 0.0, 0.0, 1.0),
        )
        try:
            bloom = BloomPipeline(
                engine.gfx,
                engine.scene_target,
                threshold=0.8,
                knee=0.5,
                intensity=intensity,
                levels=4,
            )
            engine.add_feature(_BrightSpot(engine.gfx))
            engine.add_feature(
                TonemapFeature(engine.gfx, engine.scene_target, curva=CURVA_ACES, bloom=bloom)
            )
            engine.start(scene=lambda w: None)
            engine.request_backbuffer_read(width=160, height=160)
            engine.step(1 / 60, tick=True)
            img = np.frombuffer(engine.last_backbuffer, dtype=np.uint8).reshape(160, 160, 4).copy()
            # También comprueba que resize() recrea los mips sin fallos.
            bloom.resize(80, 80)
            overflow = engine.gfx.gpu_timestamp_overflow
            bloom.close()
            return img, overflow
        finally:
            engine.close()

    sin_bloom, ov0 = render_halo(0.0)
    con_bloom, ov1 = render_halo(0.6)
    assert ov0 == 0
    assert ov1 == 0
    # Un píxel justo fuera del cuadro (x=104, y=80; borde ~96 px) debe pasar
    # de negro puro (sin bloom) a resplandor cálido (con bloom).
    halo_sin = sin_bloom[80, 104, :3].astype(np.float32).mean()
    halo_con = con_bloom[80, 104, :3].astype(np.float32).mean()
    assert halo_sin == 0.0
    assert halo_con > 5.0
