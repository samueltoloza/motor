"""PNG real de 2048² y consultas de plataformas en el mismo proceso."""

import argparse
import struct
import tempfile
import time
import zlib
from pathlib import Path

import numpy as np
from benchmarks.paired import measure
from tests.test_collision_dynamic import _placa as plate

from engine.assets import images
from engine.collision import (
    DynamicMesh,
    DynamicWorld,
    ScalarCollider,
    ScalarDynamicWorld,
    SegmentSweep,
    rigid,
)
from engine.collision.dynamic import _contacts_against, invert_rigid
from engine.geometry import Solid, ear_clip_2d, render_preview, weld_vertices


def sample_png(side):
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    # Residuos pseudoaleatorios deterministas, no una imagen trivial de ceros.
    data = np.random.default_rng(33).integers(0, 256, (side, 1 + 4 * side), dtype=np.uint8)
    data[:, 0] = 4
    header = struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(data))
        + chunk(b"IEND", b"")
    )


def png(profile):
    native = images._native_unfilter
    if native is None:
        raise SystemExit("compila antes con scripts.build_native")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "input.png"
        output = Path(folder) / "output.mtex"
        source.write_bytes(sample_png(2048))

        def cook():
            images.cook_image(source.read_bytes(), output, comprimir=False)

        def baseline():
            images._native_unfilter = None
            try:
                cook()
            finally:
                images._native_unfilter = native

        baseline()
        reference = output.read_bytes()
        cook()
        assert output.read_bytes() == reference
        measure("PNG2048", baseline, cook, pairs=1, profile=profile, warm=False)
        trials = []
        for _ in range(5):
            start = time.perf_counter()
            cook()
            trials.append(round(1000 * (time.perf_counter() - start), 2))
        print("recargas_ms", trials, "bytes", len(reference), flush=True)


def queries(profile):
    grid = plate(divisions=2)
    world = DynamicWorld()
    for index in range(64):
        world.add(DynamicMesh(grid, index, rigid(translation=(index * 9.0, 0, 0))))
    positions = np.array([[0, 0.5, 0.25], [9, 0.5, 0.25]], dtype=np.float32)

    def reference():
        return [
            _contacts_against(
                grid,
                positions,
                0.51,
                to_local=invert_rigid(item.transform),
                to_world=item.transform,
                source=item.source_id,
            )
            for item in world._dynamic
        ]

    def batch():
        return world._all_contacts(positions, 0.51)

    measure("plataformas", reference, batch, pairs=16, profile=profile)
    mesh = DynamicMesh(grid, 1)
    vector = DynamicWorld()
    vector.add(mesh)
    scalar = ScalarDynamicWorld()
    scalar.add(grid, 1)
    position = positions[:1].copy()
    velocity = np.zeros_like(position)
    points = position.tolist()
    speeds = velocity.tolist()
    measure(
        "escalar",
        lambda: vector.step(position, velocity, dt=1 / 60, radius=0.5),
        lambda: scalar.step(points, speeds, dt=1 / 60, radius=0.5),
        pairs=32,
        profile=profile,
    )
    sweep = SegmentSweep()
    collider = ScalarCollider(grid)

    def camera():
        return sweep.intersects(collider, (0, 1, 0), (0, -1, 1), (1, 1, 0), (1, -1, 1))

    measure("barrido", camera, camera, pairs=64, profile=profile)

    solid = Solid.sphere(rings=12, segments=24)
    angle = np.arange(64, dtype=np.float64) * np.pi / 32
    polygon = np.stack((np.cos(angle), np.sin(angle)), axis=1)
    print("caras", solid.triangle_count, flush=True)
    for label, task in [
        ("soldar", lambda: weld_vertices(solid.positions, solid.faces)),
        ("triangular", lambda: ear_clip_2d(polygon)),
        ("cortar", lambda: solid.slice_plane((0.03, 0, 0), (1, 0, 0))),
        ("vista", lambda: render_preview(solid)),
    ]:
        measure(label, task, task, pairs=2, profile=profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--perfil", dest="profile", action="store_true")
    args = parser.parse_args()
    queries(args.profile)
    png(args.profile)


if __name__ == "__main__":
    main()
