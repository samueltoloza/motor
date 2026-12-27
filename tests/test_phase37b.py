"""Paridad del paso completo de sólidos con la referencia Python."""

import math
import random

import pytest

from engine.physics import RigidBody, RigidWorld, add_ragdoll, axis_angle

ZERO = (0.0, 0.0, 0.0)
DT = 1 / 60


@pytest.fixture
def extension():
    module = pytest.importorskip("engine.native.rigid_ext")
    if not hasattr(module, "step"):
        pytest.skip("recompilar la extensión de la fase 37")
    return module


def snapshot(world):
    bodies = world.bodies
    return (
        [
            (b.position, b.velocity, b.angular_velocity, b.rotation, b.axes, b._force, b._torque)
            for b in bodies
        ],
        [
            (bodies.index(c.first), bodies.index(c.second), c.point, c.normal, c.depth)
            for c in world.contacts
        ],
        [j.error for j in world.joints],
    )


def advance(worlds, count=1, dt=DT):
    reference, accelerated = worlds
    for _ in range(count):
        reference.step(dt)
        accelerated.step(dt)
        assert snapshot(reference) == snapshot(accelerated)


def test_articulated_trajectory(extension):
    worlds = [RigidWorld(native=flag) for flag in (False, True)]
    for world in worlds:
        world.add_plane()
        add_ragdoll(world, (0, 0.4, 0))["torso"].apply_impulse((12, 0, 9))
    assert worlds[0]._accelerator is None
    assert worlds[1]._accelerator is extension.step
    advance(worlds, 160)
    assert len(worlds[1].contacts) == 18
    advance(worlds, 20)


def test_rotation_threshold(extension):
    # Redondear la norma con sqrt(dot(v,v)) duplica las subdivisiones.
    spin = (-14.790665840085465, -1.6677358523235888, 1.8587256747039118)
    worlds = [RigidWorld(native=flag, substeps=1, gravity=ZERO) for flag in (False, True)]
    for world in worlds:
        world.add(RigidBody.box((4, 2, 1), angular_velocity=spin))
        world.add(RigidBody.sphere(0.5, position=(5, 0, 0), angular_velocity=(3, 4, 5)))
    advance(worlds, 10)


def test_rebuild_anchors_and_forces(extension):
    worlds = [RigidWorld(native=flag, substeps=4, iterations=3) for flag in (False, True)]
    advance(worlds)
    for world in worlds:
        world.add_plane()
        a = world.add(RigidBody.sphere(0.5, position=(0, 3, 0), mass=0))
        b = world.add(RigidBody.box((1, 2, 3), position=(0, 1, 0)))
        world.distance(a, b, length=1.8, point_b=(0.3, 1, 0.2))
        b.apply_force((3, 7, -1), point=(0, 1.3, 1))
        b.apply_torque((1, 0, 0))
    advance(worlds, 5)
    for world in worlds:
        assert world.bodies[2]._force == world.bodies[2]._torque == ZERO
        world.remove(world.bodies[0])
    advance(worlds)
    for world in worlds:
        a, b = world.bodies
        c = world.add(RigidBody.sphere(0.5, position=b.position))
        world.pivot(c, b, b.position, max_swing=0.01)
        c.rotation = axis_angle((1, 0, 0), math.pi)
    advance(worlds, 5)
    for world in worlds:
        world.remove(world.bodies[1])
        assert not world.joints
    advance(worlds)


@pytest.mark.parametrize(("gap", "count"), [(9e-10, 4), (1.1e-9, 0)])
def test_separation_epsilon(extension, gap, count):
    worlds = [RigidWorld(native=flag, substeps=1) for flag in (False, True)]
    for world in worlds:
        world.add(RigidBody.box((1, 1, 1), mass=0))
        world.add(RigidBody.box((1, 1, 1), position=(0, 1 + gap, 0)))
    advance(worlds)
    assert len(worlds[1].contacts) == count


def test_dense_order_and_growth(extension):
    worlds = [RigidWorld(native=flag, substeps=1) for flag in (False, True)]
    for world in worlds:
        ground = world.add_plane()
        for index in range(12):
            ball = world.add(RigidBody.sphere(0.1))
            if index == 0:
                world.pivot(ground, ball, ZERO)
        world.add(RigidBody.box((1, 1, 1), mass=0))
    advance(worlds)
    assert len(worlds[1].contacts) == 66 + 11 + 12


def test_contacts_and_clipping(extension):
    rng = random.Random(37)
    for _ in range(40):
        worlds = [RigidWorld(native=flag, substeps=1, iterations=2) for flag in (False, True)]
        for world in worlds:
            world.add_plane((0.1, 1, -0.3), offset=-0.5)
        for index in range(6):
            position = tuple(rng.uniform(-0.6, 0.6) for _ in range(3))
            rotation = axis_angle((1, 2, -1), rng.uniform(-math.pi, math.pi))
            for world in worlds:
                body = RigidBody.sphere(0.4) if index % 3 == 0 else RigidBody.box((0.7, 0.9, 1))
                body.position = position
                body.rotation = rotation
                world.add(body)
        expected = worlds[0].detect()
        advance(worlds)
        assert worlds[0].contacts == expected


def test_missing_full_step(monkeypatch, extension):
    monkeypatch.delattr(extension, "step")
    worlds = [RigidWorld(native=flag) for flag in (False, True)]
    assert worlds[1].native and worlds[1]._accelerator is None
    for world in worlds:
        world.add_plane()
        world.add(RigidBody.sphere(1, position=(0, 1, 0)))
    advance(worlds, 3)


def test_invalid_batches(extension):
    assert extension.step((), (), ZERO, 1, 1, DT, math.hypot) == ((), ())
    with pytest.raises(ValueError):
        extension.step((), ((0, 1, ZERO, ZERO, 0, 1),), ZERO, 8, 2, DT, math.hypot)
    with pytest.raises(TypeError):
        extension.step((None,), (), ZERO, 8, 2, DT, math.hypot)
    with pytest.raises(TypeError):
        extension.step((), (), ZERO, 8, 2, DT, None)
    with pytest.raises(ValueError):
        extension.step((), (), ZERO, 8, 0, DT, math.hypot)
    with pytest.raises(ValueError):
        extension.step((), (), ZERO, 8, 2, math.nan, math.hypot)


def test_far_apart(extension):
    worlds = [RigidWorld(native=flag) for flag in (False, True)]
    for world in worlds:
        for y in (1e308, -1e308):
            world.add(RigidBody.sphere(0.5, position=(0, y, 0)))
    advance(worlds)
    assert not worlds[1].contacts


def test_custom_methods(extension):
    class NoContacts(RigidWorld):
        def detect(self):
            return ()

    class NoTorque(RigidBody):
        def inverse_inertia(self, vector):
            return ZERO

    worlds = [NoContacts(native=flag) for flag in (False, True)]
    for world in worlds:
        world.add_plane()
        world.add(RigidBody.sphere(0.5, position=(0, 0.4, 0)))
    advance(worlds)
    assert not worlds[1].contacts
    worlds = [RigidWorld(native=flag) for flag in (False, True)]
    for world in worlds:
        body = world.add(NoTorque.sphere(0.5))
        body.apply_torque((0, 6, 0))
    advance(worlds)
    assert worlds[1].bodies[0].angular_velocity == ZERO
    for world in worlds:
        world.remove(world.bodies[0])
        world.add(RigidBody.sphere(0.5))
        assert not world._custom_bodies
    advance(worlds)
