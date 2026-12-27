"""Ejemplo de composición del motor. No requiere pantalla ni dispositivo de sonido."""

import argparse
import io

import numpy as np
import soundfile as sf

from engine.ai import NavMesh
from engine.audio import AudioRing, Mixer, OggStream, Voice
from engine.core import GameClock
from engine.i18n import Translator
from engine.physics import RigidBody, RigidWorld
from engine.runtime import Engine
from engine.scripting import Script

_RULE = """function score(count) return 10*count end"""
_BONUS = """(module (func (export "bonus") (param i32) (result i32)
  local.get 0 i32.const 3 i32.add))"""


def signal(codec):
    # Un pulso de ruido sintético sirve para comprobar el camino de audio.
    output = io.BytesIO()
    data = np.zeros(4800, dtype=np.float32)
    data[:480] = np.random.default_rng(37).normal(0, 0.1, 480)
    sf.write(output, data, 48000, format="OGG", subtype=codec)
    return output.getvalue()


def run(language, codec):
    text = Translator("es")
    text.install(
        "es", {"summary": {"one": "{count} punto", "other": "{count} puntos en {steps} pasos"}}
    )
    text.install(
        "en", {"summary": {"one": "{count} point", "other": "{count} points in {steps} steps"}}
    )
    text.select(language)
    grid = np.ones((5, 7), bool)
    grid[:3, 3] = False
    nav = NavMesh.from_grid(grid, radius=0.12)
    path = nav.find_path((0.3, 0, 0.4), (6.4, 0, 0.3))
    if path is None:
        raise RuntimeError("ruta inalcanzable")
    world = RigidWorld()
    world.add_plane(friction=0)
    world.add(RigidBody.box((1, 1, 3), mass=0, position=(3.5, 0.5, 1.5)))
    ball = world.add(RigidBody.sphere(0.12, position=(0.3, 0.12, 0.4)))
    mixer = Mixer()
    ring = AudioRing()
    count = 0
    ticks = 0
    peak = 0.0
    output = np.empty((256, 2), np.float32)
    with (
        OggStream(signal(codec)) as stream,
        Script("lua", _RULE) as rules,
        Script("wasm", _BONUS) as bonus,
    ):
        mixer.add(Voice.from_stream(stream, loop=True))

        def update(context, dt):
            nonlocal count, ticks, peak
            ticks += 1
            x, _, z = ball.position
            tx, _, tz = path.points[count + 1]
            dx, dz = tx - x, tz - z
            if dx * dx + dz * dz < 0.01:
                count += 1
                if count == len(path.points) - 1:
                    context.app.request_stop()
                    return
            ball.apply_force(
                (100 * dx - 18 * ball.velocity[0], 0, 100 * dz - 18 * ball.velocity[2])
            )
            world.step(dt)
            # A 60 Hz corresponden 800 muestras por paso con el mezclador a 48 kHz.
            for _ in range(ticks * 800 // 256 - (ticks - 1) * 800 // 256):
                if not ring.push(mixer.mezclar()) or not ring.pop(output):
                    raise RuntimeError("mezcla interrumpida")
                peak = max(peak, float(np.abs(output).max()))

        Engine(headless=True, game_clock=GameClock()).run(
            frames=1200, fixed_dt=1 / 60, update=update
        )
        if count != len(path.points) - 1 or not peak:
            raise RuntimeError("prueba integrada incompleta")
        score = bonus.call("bonus", rules.call("score", count))
        print(text.text("summary", count=score, steps=ticks))
        print(f"{codec} · {peak:.5f} · {stream.cache_bytes} bytes · {len(path.faces)} caras")
        return ticks, score


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--idioma", dest="language", default="es")
    parser.add_argument("--codec", choices=("VORBIS", "OPUS"), default="OPUS")
    args = parser.parse_args()
    run(args.language, args.codec)
