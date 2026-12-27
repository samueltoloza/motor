"""Coste de streaming y del enlace con autenticación."""

import argparse
import tempfile
import tracemalloc
from itertools import repeat
from pathlib import Path

from engine.assets import SceneStream, write_scene
from engine.net import LocalLink, SecureLink
from engine.ui.editor import example_scene


def memory():
    zone = example_scene().compile()
    count = (256 * 1024 * 1024) // len(zone) + 1
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "world.zones"
        write_scene(path, repeat(zone, count))
        tracemalloc.start()

        def consume(index, data):
            if data != zone:
                raise ValueError("zona incorrecta")

        with SceneStream(path) as reader:
            while not reader.done:
                reader.advance(64 * 1024, consume)
            assert reader.loaded == count
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        print("zonas", count, "bytes", path.stat().st_size, "pico_python", peak, flush=True)


def measurements(profile):
    from benchmarks.paired import measure

    raw = LocalLink()
    raw.bind("b", lambda *_: None)
    channel = LocalLink()
    key = SecureLink.new_key()
    host = SecureLink(channel, {"a": key}, server=True)
    client = SecureLink(channel, {"b": key}, server=False)
    host.bind("b", lambda *_: None)
    client.bind("a", lambda *_: None)
    payload = bytes(1200)
    client.send("a", "b", payload)
    for _ in range(4):
        channel.pump(0)

    def plain():
        raw.send("a", "b", payload)
        raw.pump(0)

    def encrypted():
        client.send("a", "b", payload)
        channel.pump(0)

    measure("canal", plain, encrypted, pairs=256, profile=profile)
    zone = example_scene().compile()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "world.zones"
        write_scene(path, repeat(zone, 16))

        def consume(index, data):
            assert len(data) == len(zone)

        def stream():
            with SceneStream(path) as reader:
                while not reader.done:
                    reader.advance(65536, consume)

        measure("escena", stream, stream, pairs=24, profile=profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--memoria", action="store_true", dest="memory")
    parser.add_argument("--perfil", action="store_true", dest="profile")
    args = parser.parse_args()
    if args.memory:
        memory()
    else:
        measurements(args.profile)
