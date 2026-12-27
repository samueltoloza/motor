"""Coste pareado de los subsistemas de propósito general sin pantalla."""

import argparse
import io

import numpy as np
import soundfile as sf
from benchmarks.paired import measure

from engine.ai import NavMesh
from engine.audio import OggStream, load_ogg
from engine.i18n import Translator
from engine.physics import RigidWorld, add_ragdoll
from engine.scripting import Script


def physics(profile):
    def setup(native):
        world = RigidWorld(native=native)
        world.add_plane()
        parts = add_ragdoll(world, (0, 0.4, 0))
        parts["torso"].apply_impulse((12, 0, 9))
        for _ in range(160):
            world.step(1 / 60)
        # La comparación parte del mismo estado en cada llamada.
        state = [
            (body, body.position, body.velocity, body.rotation, body.angular_velocity)
            for body in world.bodies
        ]

        def frame():
            for body, position, velocity, rotation, spin in state:
                body.position = position
                body.velocity = velocity
                body.rotation = rotation
                body.angular_velocity = spin
            world.step(1 / 60)

        return world, frame

    baseline, reference = setup(False)
    candidate, solver = setup(None)
    print("nativo", candidate.native, "contactos", len(baseline.contacts), len(candidate.contacts))
    measure("rigid", reference, solver, pairs=12, profile=profile)


def navigation(profile):
    mask = np.ones((16, 16), bool)
    mask[:13, 8] = False
    mesh = NavMesh.from_grid(mask)
    start, goal = (0.1, 0, 0.1), (15.6, 0, 0.3)

    def rebuild():
        return NavMesh.from_grid(mask).find_path(start, goal)

    def reuse():
        return mesh.find_path(start, goal)

    assert reuse() == rebuild() and reuse() is not None
    measure("nav", rebuild, reuse, pairs=8, profile=profile)


def audio(codec, profile):
    buffer = io.BytesIO()
    sf.write(
        buffer,
        np.random.default_rng(37).normal(0, 0.1, (48001, 2)),
        48000,
        format="OGG",
        subtype=codec,
    )
    raw = buffer.getvalue()
    output = np.empty((256, 2), np.float32)

    def stream():
        with OggStream(raw) as source:
            while source.position < source.frames:
                source.read_into(output)

    measure(codec, lambda: load_ogg(raw), stream, pairs=8, profile=profile)


def localization(profile):
    catalog = Translator("es")
    catalog.install("es", {"score": {"one": "{count} punto", "other": "{count} puntos"}})

    def base():
        return "24 puntos"

    def translated():
        return catalog.text("score", count=24)

    assert base() == translated()
    measure("i18n", base, translated, pairs=100, profile=profile)


def scripts(profile):
    cases = (
        ("lua", "function step(a) return 2*a+1 end"),
        (
            "wasm",
            '(module(func(export "step")(param i32)(result i32) '
            "local.get 0 i32.const 2 i32.mul i32.const 1 i32.add))",
        ),
    )
    for language, code in cases:
        with Script(language, code) as module:

            def direct():
                return sum(2 * x + 1 for x in range(64))

            def bridge(instance=module):
                return sum(instance.call("step", x) for x in range(64))

            assert direct() == bridge()
            measure(language, direct, bridge, pairs=12, profile=profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    args = parser.parse_args()
    navigation(args.profile)
    physics(args.profile)
    for name in ("VORBIS", "OPUS"):
        audio(name, args.profile)
    localization(args.profile)
    scripts(args.profile)
