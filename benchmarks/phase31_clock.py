"""Coste del ciclo integrado frente a la misma simulación conducida desde fuera."""

import argparse
import cProfile
import pstats
import time
from statistics import median

import numpy as np
from tests.suelo_fijo import dispersion
from tests.suelo_fijo import muestrear as sample_floor

from engine.core import EngineConfig, GameClock, RunMode
from engine.ecs import SystemPhase, component, i64, system
from engine.runtime import Engine, FramePhaseStats
from engine.serial import checksum


@component
class Workload:
    value: i64


class Work:
    __slots__ = ("score", "steps", "views")

    def __init__(self):
        self.steps = self.views = self.score = 0

    @system(queries=[dict(comps=(Workload,), write=(Workload,))], writes=(Workload,))
    def integrate(self, ctx):
        for (state,) in ctx.queries[0]:
            state.value += ctx.frame
        self.steps += 1

    @system(phase=SystemPhase.PRESENTATION, reads=(Workload,))
    def present(self, ctx):
        self.views += 1
        self.score += ctx.simulation_frame + ctx.wall_frame * ctx.interpolation_fraction


def create(clock, work):
    engine = Engine(EngineConfig(mode=RunMode.PERF), headless=True, game_clock=clock)
    engine.add_system(work.integrate)
    engine.add_system(work.present)
    engine.world.spawn_batch(128, Workload(value=np.zeros(128, dtype=np.int64)))
    engine.start()
    return engine


def manual(engine, clock, interval):
    """El control compone las API públicas por separado y registra la misma telemetría."""
    engine.app.clock.tick()
    start = time.perf_counter()
    initial = clock.sim_frame
    discarded = clock.dropped_steps
    count = clock.advance(interval)
    for index in range(initial + 1, initial + count + 1):
        engine.schedule.run(
            engine.world,
            clock.fixed_dt,
            index,
            phases=SystemPhase.SIMULATION,
            wall_frame=clock.wall_frame,
        )
    fraction = 1.0 if clock.paused else clock.interpolation_fraction
    boundary = time.perf_counter()
    engine.schedule.run(
        engine.world,
        interval,
        clock.wall_frame,
        phases=SystemPhase.PRESENTATION,
        simulation_frame=clock.sim_frame,
        interpolation_fraction=fraction,
    )
    end = time.perf_counter()
    stats = FramePhaseStats(
        frame_index=engine.app.clock.frame_index,
        status="headless",
        simulation_frame=clock.sim_frame,
        wall_frame=clock.wall_frame,
        simulation_steps=count,
        dropped_steps=clock.dropped_steps - discarded,
        interpolation_fraction=fraction,
        sim_ms=(boundary - start) * 1e3,
        presentation_ms=(end - boundary) * 1e3,
    )
    engine.phase_stats.record(stats.python_total_ms / 1e3)
    return stats


def timed(fn):
    start = time.perf_counter_ns()
    fn()
    return time.perf_counter_ns() - start


def measure(rate, paused, pairs, rounds, profile):
    interval = 1 / rate
    left, right = Work(), Work()
    reference = GameClock(paused=paused)
    current = GameClock(paused=paused)
    control = create(None, left)
    candidate = create(current, right)

    def external():
        manual(control, reference, interval)

    def integrated():
        candidate.step(interval, tick=True)

    def verify():
        expected = 0 if paused else (reference.wall_frame * 60) // rate
        if not (
            left.steps == right.steps == reference.sim_frame == current.sim_frame == expected
            and left.views == right.views == current.wall_frame == reference.wall_frame
            and reference.dropped_steps == current.dropped_steps == 0
            and left.score == right.score
            and checksum(control.world) == checksum(candidate.world)
        ):
            raise RuntimeError("los dos recorridos divergieron")

    try:
        for _ in range(512):
            external()
            integrated()
        verify()
        ratios = []
        changes = []
        floors = []
        print(f"hz={rate} pausa={int(paused)} pares={pairs} rondas={rounds} calentamiento=512")
        for number in range(rounds):
            old = [0] * pairs
            new = [0] * pairs
            floor = []
            for index in range(pairs):
                if index % 128 == 0:
                    floor.extend(sample_floor(2))
                if (index + number) % 2:
                    new[index] = timed(integrated)
                    old[index] = timed(external)
                else:
                    old[index] = timed(external)
                    new[index] = timed(integrated)
            verify()
            if min(old) <= 0 or min(new) <= 0:
                raise ValueError("resolución insuficiente del reloj")
            floors.extend(floor)
            position = round(0.99 * (pairs - 1))
            ratio = median(b / a for a, b in zip(old, new, strict=True))
            change = median(b - a for a, b in zip(old, new, strict=True)) / 1e6
            ratios.append(ratio)
            changes.append(change)
            print(
                f"ronda={number + 1} "
                f"A_us={median(old) / 1000:.3f}/{sorted(old)[position] / 1000:.3f} "
                f"B_us={median(new) / 1000:.3f}/{sorted(new)[position] / 1000:.3f} "
                f"B/A={ratio:.4f} delta_ms={change:.6f} "
                f"suelo_ms={median(floor):.4f} dispersion={dispersion(floor):.3f}"
            )
        print(
            f"mediana_B/A={median(ratios):.4f} mediana_delta_ms={median(changes):.6f} "
            f"suelo_ms={median(floors):.4f} dispersion={dispersion(floors):.3f} "
            f"pasos={right.steps} vistas={right.views}"
        )
        if profile:
            profiler = cProfile.Profile()
            with profiler:
                for _ in range(pairs):
                    integrated()
            pstats.Stats(profiler).strip_dirs().sort_stats("tottime").print_stats(12)
        return median(changes)
    finally:
        candidate.close()
        control.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--perfil", action="store_true", dest="profile")
    parser.add_argument("--pares", dest="pairs", type=int, default=2048)
    parser.add_argument("--rondas", dest="rounds", type=int, default=5)
    args = parser.parse_args()
    if args.pairs < 2 or args.rounds < 1:
        parser.error("se requieren al menos dos parejas y una ronda")
    for rate, paused in ((60, True), (144, False), (30, False)):
        if measure(rate, paused, args.pairs, args.rounds, args.profile) > 0.02:
            print("Investigar un incremento superior a 20 microsegundos por iteración.")


if __name__ == "__main__":
    main()
