"""Presupuesto del paso 3D, con restauración idéntica al banco de la fase 37."""

import argparse
import time
from statistics import median

from benchmarks.paired import measure

from engine.physics import RigidWorld, add_ragdoll

DT = 1 / 60
PAIRS = 200
ROUNDS = 5
BUDGET_NS = 1_500_000


def figure(legacy):
    world = RigidWorld(native=True)
    if world._accelerator is None:
        raise RuntimeError("se debe recompilar rigid_ext con scripts.build_native")
    if legacy:
        world._accelerator = None
    world.add_plane()
    add_ragdoll(world, (0, 0.4, 0))["torso"].apply_impulse((12, 0, 9))
    return world


def state(world):
    return tuple((b.position, b.velocity, b.rotation, b.angular_velocity) for b in world.bodies)


def contacts(world):
    bodies = world.bodies
    return tuple(
        (bodies.index(c.first), bodies.index(c.second), c.point, c.normal, c.depth)
        for c in world.contacts
    )


def restored(world, snapshot):
    entries = [(body, *values) for body, values in zip(world.bodies, snapshot, strict=True)]

    def frame():
        for body, position, velocity, rotation, spin in entries:
            body.position = position
            body.velocity = velocity
            body.rotation = rotation
            body.angular_velocity = spin
        world.step(DT)

    return frame


def p99(samples):
    return sorted(samples)[round(0.99 * (len(samples) - 1))]


def summary(label, samples):
    rounds = [p99(samples[i : i + PAIRS]) for i in range(0, len(samples), PAIRS)]
    print(
        label,
        f"p50/p99 ms {median(samples) / 1e6:.5f}/{p99(samples) / 1e6:.5f}",
        "p99 por ronda",
        [round(t / 1e6, 5) for t in rounds],
        "fuera de presupuesto",
        sum(t > BUDGET_NS for t in samples),
    )


def run(profile=False):
    previous, current = figure(True), figure(False)
    for _ in range(160):
        previous.step(DT)
        current.step(DT)
    snapshot = state(previous)
    if state(current) != snapshot or contacts(previous) != contacts(current):
        raise RuntimeError("la postura inicial difiere")
    baseline, candidate = restored(previous, snapshot), restored(current, snapshot)
    baseline()
    candidate()
    if (
        state(previous) != state(current)
        or contacts(previous) != contacts(current)
        or len(current.contacts) != 18
        or len(current.bodies) != 12
        or len(current.joints) != 10
        or (current.substeps, current.iterations) != (2, 8)
    ):
        raise RuntimeError("no se ha reproducido la carga de la fase 37")
    print("Figura de 11 sólidos, plano, 10 pivotes y 18 contactos. Sin control térmico.")
    samples, control = measure(
        "rigid", baseline, candidate, pairs=PAIRS, rounds=ROUNDS, profile=profile
    )
    summary("Restauración y paso", samples)
    summary("Control B/B", control)
    continuous = []
    counts = []
    for _ in range(PAIRS * ROUNDS):
        start = time.perf_counter_ns()
        current.step(DT)
        continuous.append(time.perf_counter_ns() - start)
        counts.append(len(current.contacts))
    print("Contactos en movimiento", min(counts), max(counts))
    summary("Pasos consecutivos", continuous)
    if median(samples) > BUDGET_NS or p99(samples) > BUDGET_NS:
        raise SystemExit("El paso restaurado supera los 1,5 ms")
    print("Paso restaurado dentro del presupuesto de 1,5 ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    run(parser.parse_args().profile)
