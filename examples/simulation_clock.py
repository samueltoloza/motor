"""Sonda visual de simulación fija. Arriba se ve el paso confirmado y abajo su interpolación."""

import argparse
import json
import math
from struct import Struct

from engine.core import EngineConfig, GameClock, RunMode
from engine.ecs import SystemPhase, system
from engine.platform import WindowConfig
from engine.render import FullscreenPass, RenderFeature
from engine.rhi import Binding, BindingType, BufferUsage, DepthState, ShaderStage
from engine.runtime import Engine

POSITIONS = Struct("<4f")

# Las dos pistas usan el mismo reloj. La inferior interpola entre las dos
# últimas muestras confirmadas y por tanto introduce un paso de latencia.
SHADER = """
@group(0) @binding(0) var<uniform> sample_data: vec4f;

@fragment
fn fs(input: VSOut) -> @location(0) vec4f {
    let uv = vec2f(input.uv.x * 0.5 + 0.5, 0.5 - 0.5 * input.uv.y);
    let lower = uv.y > 0.5;
    let offset = vec2f(uv.x, abs(fract(2.0 * uv.y) - 0.5));
    let marker = select(sample_data.x, sample_data.y, lower);
    let color = select(vec3f(1.0, 0.56, 0.10), vec3f(0.04, 0.87, 0.82), lower);
    let background = vec3f(0.008, 0.017, 0.038);
    let tick = abs(fract(16.0 * uv.x + 0.5) - 0.5);
    let grid = select(0.0, 0.13, tick < 0.018 && offset.y < 0.10);
    let track = select(grid, 0.28, offset.y < 0.012);
    let distance = abs(offset.x - marker);
    let glow = exp(-80.0 * distance - 5.0 * offset.y);
    let bar = (1.0 - smoothstep(0.005, 0.008, distance)) *
              (1.0 - smoothstep(0.27, 0.30, offset.y));
    return vec4f(background + color * (track + bar + 0.28 * glow), 1.0);
}
"""


class Probe:
    """Estado de la sonda. Los dos sistemas se registran en el plan del motor."""

    __slots__ = ("current", "previous", "samples", "steps", "views", "visual")

    def __init__(self):
        self.steps = self.views = 0
        self.previous = self.current = self.visual = 0.5
        self.samples = bytearray(POSITIONS.size)

    @system()
    def simulate(self, ctx):
        self.steps += 1
        self.previous = self.current
        self.current = 0.5 + 0.4 * math.sin(math.pi * ctx.frame * ctx.dt)

    @system(phase=SystemPhase.PRESENTATION)
    def present(self, ctx):
        self.views += 1
        self.visual = self.previous + (self.current - self.previous) * ctx.interpolation_fraction
        POSITIONS.pack_into(self.samples, 0, self.current, self.visual, 0.0, 0.0)


class ClockDisplay(RenderFeature):
    """Envía dos posiciones al dispositivo una vez por imagen visible."""

    __slots__ = ("buffer", "gfx", "pipeline", "samples")

    def __init__(self, gfx, samples):
        self.gfx = gfx
        self.samples = samples
        self.buffer = self.pipeline = None

    def build(self, world, destination):
        self.buffer = self.gfx.create_buffer(
            size=POSITIONS.size,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="clock-position",
        )
        self.pipeline = FullscreenPass(
            self.gfx,
            fragment_wgsl=SHADER,
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            ),
            entries=(self.buffer,),
            color_format=destination.color_format,
            depth=DepthState(format=destination.depth),
            label="clock-probe",
        )

    def extract(self, frame):
        self.gfx.write_buffer(self.buffer, self.samples)
        return POSITIONS.size

    def render(self, render_pass):
        self.pipeline.draw(render_pass)

    def close(self):
        self.pipeline = self.buffer = self.gfx = None


def diagnose(
    frames=144,
    *,
    window=False,
    rate=144,
    simulation_rate=60,
    scale=1.0,
    capture=False,
    realtime=False,
):
    """Inyectar una cadencia conocida o usar el reloj real para la prueba manual."""
    if not window and (capture or realtime):
        raise ValueError("el modo en tiempo real y la captura requieren una ventana")
    if frames < 1 or rate < 1 or simulation_rate < 1 or scale < 0 or not math.isfinite(scale):
        raise ValueError("revisa las frecuencias, los pasos y la escala")
    clock = GameClock(fixed_dt=1 / simulation_rate, scale=scale)
    probe = Probe()
    engine = Engine(
        EngineConfig(mode=RunMode.PERF),
        game_clock=clock,
        headless=not window,
        window_config=WindowConfig(
            width=640, height=240, vsync=realtime, title="Paso fijo e interpolación"
        ),
    )
    rendered = draws = readback = creations = 0

    def observe(context, stats):
        nonlocal rendered, draws, readback, creations
        rendered += int(stats.rendered)
        draws += stats.draws
        readback += stats.readback_bytes
        creations += stats.creations_in_frame

    try:
        engine.add_system(probe.simulate)
        engine.add_system(probe.present)
        adapter = None
        if window:
            adapter = engine.gfx.adapter.name
            engine.add_feature(ClockDisplay(engine.gfx, probe.samples))
            if capture:
                engine.request_backbuffer_read(x=320, y=60, width=1, height=1)
        engine.run(frames, fixed_dt=None if realtime else 1 / rate, after_frame=observe)
        return dict(
            adapter=adapter,
            iterations=clock.wall_frame,
            simulation_steps=probe.steps,
            presentations=probe.views,
            dropped_steps=clock.dropped_steps,
            interpolation_fraction=engine.last_frame.interpolation_fraction,
            rendered=rendered,
            draws=draws,
            readback_bytes=readback,
            creations_in_frame=creations,
        )
    finally:
        engine.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headless", dest="window", action="store_false")
    mode.add_argument("--ventana", dest="window", action="store_true")
    parser.set_defaults(window=False)
    parser.add_argument("--frames", type=int, default=144)
    speed = parser.add_mutually_exclusive_group()
    speed.add_argument("--hz", dest="rate", type=int, default=144)
    speed.add_argument("--tiempo-real", dest="realtime", action="store_true")
    parser.add_argument("--simulacion-hz", dest="simulation_rate", type=int, default=60)
    parser.add_argument("--escala", dest="scale", type=float, default=1.0)
    parser.add_argument("--captura", dest="capture", action="store_true")
    try:
        result = diagnose(**vars(parser.parse_args()))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
