"""Regresiones de PNG y consultas compartidas."""

import sys

import numpy as np
import pytest
from tests.test_collision_dynamic import _placa as plate
from tests.test_images import _imagen as pixels
from tests.test_images import _png as encode

from engine.assets import images
from engine.collision import DynamicMesh, DynamicWorld, TriangleGrid, dynamic, rigid, rotation_y


@pytest.mark.parametrize("scale", [1e9, 1e-12])
def test_extreme_scale(scale):
    with pytest.raises(ValueError):
        DynamicMesh.bake_affine(plate(divisions=1), 1, np.diag([scale, scale, scale, 1.0]))


@pytest.mark.parametrize("channels", range(1, 5))
def test_mixed_rows(channels):
    if images._native_unfilter is None:
        pytest.skip("extensión opcional sin compilar")
    for width in (1, 2, 7, 129):
        raw = np.random.default_rng(33).integers(
            0, 256, (101, 1 + width * channels), dtype=np.uint8
        )
        raw[:, 0] = np.arange(len(raw)) % 5
        for first in range(5):
            raw[0, 0] = first
            expected = images._desfiltrar(raw.ravel(), 101, width, channels)
            assert (
                images._native_unfilter(raw.tobytes(), 101, width, channels) == expected.tobytes()
            )


def test_reject_before_read():
    kernel = images._native_unfilter
    if kernel is None:
        pytest.skip("extensión opcional sin compilar")
    for shape in [
        (1, 0, 4),
        (0, 1, 1),
        (1, 1, 5),
        (1, sys.maxsize, 4),
        (sys.maxsize, 1, 1),
        (1, 1, 1),
    ]:
        with pytest.raises(ValueError):
            kernel(b"\0", *shape)
    with pytest.raises(TypeError):
        kernel(bytearray(5), 1, 1, 4)
    with pytest.raises(ValueError, match=r"255.*fila 1"):
        kernel(bytes([0, 0, 255, 0]), 2, 1, 1)


@pytest.mark.parametrize("filter_id", range(5))
def test_fallback(monkeypatch, filter_id):
    expected = pixels(17, 11)
    data = encode(expected, filtro=filter_id)
    decoded = images.decode_png(data)
    monkeypatch.setattr(images, "_native_unfilter", None)
    np.testing.assert_array_equal(images.decode_png(data), expected)
    np.testing.assert_array_equal(decoded, expected)


def test_grouping(monkeypatch):
    grid = plate(divisions=1)
    world = DynamicWorld()
    for index in range(64, 0, -1):
        world.add(DynamicMesh(grid, index))
    positions = np.array([[0, 0.5, 0], [2, 0.5, 2], [0, 8, 0]], dtype=np.float32)
    calls = []
    original = TriangleGrid.candidates_in_box

    def record(self, x, z, radius):
        calls.append(len(x))
        return original(self, x, z, radius)

    monkeypatch.setattr(TriangleGrid, "candidates_in_box", record)
    for budget, expected in [(16384, 1), (30, 7), (1, 64)]:
        calls.clear()
        monkeypatch.setattr(dynamic, "_BATCH_POINTS", budget)
        contacts = world._all_contacts(positions, 0.51)
        assert len(calls) == expected and sum(calls) == 192
        assert sum(len(item.rows) for item in contacts) == 256
        np.testing.assert_array_equal(world._pick_support(contacts, positions, 0.5), [1, 1, -2])


def test_differential(monkeypatch):
    grid = plate(divisions=3)
    world = DynamicWorld()
    for index in range(12):
        world.add(DynamicMesh(grid, index, rigid(rotation_y(index * 0.3), (index, 0.1, 0))))
    rng = np.random.default_rng(41)
    points = rng.uniform((-2, 0.1, -2), (10, 0.56, 2), (41, 3)).astype(np.float32)

    def observe(budget):
        monkeypatch.setattr(dynamic, "_BATCH_POINTS", budget)
        contacts = world._all_contacts(points, 0.6)
        values = world._deepest(contacts, None)
        return [*values, world._pick_support(contacts, points, 0.5)]

    expected = observe(1)
    for result in [observe(200), observe(16384)]:
        for left, right in zip(expected, result, strict=True):
            np.testing.assert_allclose(left, right, rtol=0, atol=1e-6)


def test_scaled_mirror_transport():
    grid = plate(divisions=1)
    matrix = np.diag([-2.0, 1, 1, 1])
    matrix[0, 2] = 0.25
    item = DynamicMesh.bake_affine(grid, 5, matrix)
    assert np.all(item.grid.mesh.normal[:, 1] == 1)
    np.testing.assert_array_equal(item.grid.mesh.surface_ids, grid.mesh.surface_ids)
    world = DynamicWorld()
    world.add(item)
    positions = np.array([[6, 0.5, 0]], dtype=np.float32)
    world.step(positions, np.zeros_like(positions), radius=0.5, dt=1 / 60)
    assert world.support[0] == 5
    item.set_transform(rigid(translation=(1, 0, 0)))
    world.transport(positions)
    assert positions[0, 0] == 7


@pytest.mark.parametrize("diagonal", [[1, 0, 1, 1], [np.nan, 1, 1, 1], [1, 1, 1, 2]])
def test_invalid_transform(diagonal):
    grid = plate(divisions=1)
    with pytest.raises(ValueError):
        DynamicMesh.bake_affine(grid, 1, np.diag(diagonal))
    with pytest.raises(ValueError):
        DynamicMesh(grid, 1, np.diag(diagonal))
