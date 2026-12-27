"""Sonda mínima del núcleo. Ejecutar con python -m examples.runtime_diagnostics."""

import argparse
import json
from dataclasses import asdict

from engine.core import EngineConfig, FrameStats, RunMode
from engine.platform import WindowConfig
from engine.render import RenderFeature, validate_render_scale
from engine.rhi import DepthState
from engine.runtime import Engine


class Gradient(RenderFeature):
    """Patrón de prueba para ver la orientación y los dos ejes de la superficie."""

    __slots__ = ("gfx", "pipeline")

    def __init__(self, gfx):
        self.gfx = gfx
        self.pipeline = None

    def build(self, world, destination):
        from engine.render import FullscreenPass

        self.pipeline = FullscreenPass(
            self.gfx,
            fragment_wgsl="""
@fragment
fn fs(input: VSOut) -> @location(0) vec4f {
    let uv = input.uv * 0.5 + 0.5;
    return vec4f(uv.x, uv.y, 0.16, 1.0);
}
""",
            bindings=(),
            entries=(),
            color_format=destination.color_format,
            depth=DepthState(format=destination.depth),
            label="gradient",
        )

    def extract(self, frame):
        return 0

    def render(self, render_pass):
        self.pipeline.draw(render_pass)

    def close(self):
        self.pipeline = self.gfx = None


def diagnose(frames, *, window=False, scale=100, capture=False):
    """Tomar una sola muestra de color opcional. Las demás observaciones son contadores."""
    if not window and (capture or scale != 100):
        raise ValueError("la escala y la captura requieren una ventana")
    engine = Engine(
        EngineConfig(mode=RunMode.PERF),
        headless=not window,
        window_config=WindowConfig(
            width=801, height=451, vsync=False, title="Diagnóstico del motor"
        ),
        render_scale=scale,
    )
    completed = presented = draws = creations = readback = 0
    color = None
    wall = FrameStats()

    def observe(context, stats):
        nonlocal completed, presented, draws, creations, readback, color
        completed += 1
        draws += stats.draws
        creations += stats.creations_in_frame
        readback += stats.readback_bytes
        if stats.rendered:
            presented += 1
            wall.record(stats.render_wall_ms / 1000)
        if engine.last_backbuffer is not None:
            color = engine.last_backbuffer.hex()

    try:
        adapter = None
        if window:
            adapter = engine.gfx.adapter.name
            engine.add_feature(Gradient(engine.gfx))
            if capture:
                engine.request_backbuffer_read(width=1, height=1)
        engine.run(frames, after_frame=observe)
        return {
            "adapter": adapter,
            "completed": completed,
            "presented": presented,
            "draws": draws,
            "creations_in_frame": creations,
            "readback_bytes": readback,
            "first_pixel_rgba": color,
            "last_frame": asdict(engine.last_frame),
            "render_wall_p50_ms": wall.p50_ms,
            "render_wall_p99_ms": wall.p99_ms,
            "render_samples": len(wall),
        }
    finally:
        engine.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", action="store_false", dest="window")
    mode.add_argument("--ventana", action="store_true", dest="window")
    parser.set_defaults(window=False)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--escala-render", type=int, dest="scale", default=100)
    parser.add_argument("--captura", dest="capture", action="store_true")
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("se necesita al menos un paso")
    try:
        validate_render_scale(args.scale)
        if not args.window and (args.capture or args.scale != 100):
            raise ValueError("la escala y la captura requieren --ventana")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(diagnose(**vars(args)), ensure_ascii=False))


if __name__ == "__main__":
    main()
