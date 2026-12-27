"""Comparación pareada del paso sin ventana contra el camino mínimo de la fase 29."""

import argparse
import cProfile
import pstats
import time
from dataclasses import dataclass
from statistics import median

from tests.suelo_fijo import dispersion
from tests.suelo_fijo import muestrear as sample_floor

from engine.core import EngineConfig, RunMode
from engine.runtime import Engine

DT = 1 / 60


@dataclass(slots=True, frozen=True, kw_only=True)
class ReferenceStats:
    """Registro de 12 campos que se construía en 133ec15."""

    events_ms: float = 0.0
    input_ms: float = 0.0
    assets_ms: float = 0.0
    sim_ms: float = 0.0
    extract_ms: float = 0.0
    render_cpu_ms: float = 0.0
    render_wall_ms: float = 0.0
    gc_ms: float = 0.0
    bytes_extracted: int = 0
    instances: int = 0
    tables: int = 0
    draws: int = 0

    @property
    def python_total_ms(self):
        return (
            self.events_ms
            + self.input_ms
            + self.assets_ms
            + self.sim_ms
            + self.extract_ms
            + self.render_cpu_ms
            + self.gc_ms
        )


class ReferenceEngine(Engine):
    """Especialización del control para el caso sin ventana, assets ni recarga."""

    __slots__ = ()

    def step(self, dt, *, tick=False):
        if self._closed:
            raise RuntimeError("motor cerrado")
        if tick:
            self.app.clock.tick()
        start = time.perf_counter()
        self.schedule.run(self.world, dt, self.app.clock.frame_index)
        self._quarantine_tick()
        elapsed = (time.perf_counter() - start) * 1e3
        self._executed_passes = ()
        stats = ReferenceStats(
            events_ms=0.0,
            input_ms=0.0,
            assets_ms=0.0,
            sim_ms=elapsed,
            extract_ms=0.0,
            render_cpu_ms=0.0,
            render_wall_ms=0.0,
            gc_ms=self._maybe_collect(),
            bytes_extracted=0,
            instances=0,
            tables=0,
            draws=0,
        )
        self._last_phase = stats
        self.phase_stats.record(stats.python_total_ms / 1e3)
        return stats


class Work:
    """El mismo trabajo antes de ambos planes de sistemas."""

    __slots__ = ("total", "width")

    def __init__(self, width):
        self.width = width
        self.total = 0.0

    def advance(self, context, dt):
        for index in range(self.width):
            self.total += dt * (index + 1)


def measure(pairs, rounds, width, profile):
    config = EngineConfig(mode=RunMode.PERF)
    reference = ReferenceEngine(config, headless=True)
    current = Engine(config, headless=True)
    left = Work(width)
    right = Work(width)
    update = right.advance if width else None

    def control():
        if width:
            left.advance(reference.context, DT)
        reference.step(DT, tick=True)

    def candidate():
        current.step(DT, tick=True, update=update)

    def timed(fn):
        start = time.perf_counter_ns()
        fn()
        return time.perf_counter_ns() - start

    try:
        reference.start()
        current.start()
        for _ in range(512):
            control()
            candidate()
        ratios = []
        changes = []
        floors = []
        print(f"trabajo={width} pares={pairs} rondas={rounds} calentamiento=512")
        for number in range(rounds):
            old = [0] * pairs
            new = [0] * pairs
            floor = []
            for index in range(pairs):
                if index % 128 == 0:
                    floor.extend(sample_floor(2))
                if (number + index) % 2:
                    new[index] = timed(candidate)
                    old[index] = timed(control)
                else:
                    old[index] = timed(control)
                    new[index] = timed(candidate)
            assert current.app.clock.frame_index == reference.app.clock.frame_index
            assert left.total == right.total
            floors.extend(floor)
            position = round(0.99 * (pairs - 1))
            if min(old) <= 0 or min(new) <= 0:
                raise ValueError("el reloj no resolvió la duración de un paso")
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
            f"suelo_ms={median(floors):.4f} dispersion={dispersion(floors):.3f}"
        )
        if profile:
            profiler = cProfile.Profile()
            with profiler:
                for _ in range(pairs):
                    candidate()
            pstats.Stats(profiler).strip_dirs().sort_stats("tottime").print_stats(12)
        return median(changes)
    finally:
        current.close()
        reference.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--perfil", dest="profile", action="store_true")
    parser.add_argument("--pares", dest="pairs", type=int, default=4096)
    parser.add_argument("--rondas", dest="rounds", type=int, default=5)
    args = parser.parse_args()
    if args.pairs < 2 or args.rounds < 1:
        parser.error("se requieren dos parejas como mínimo y al menos una ronda")
    for width in (0, 256):
        if measure(args.pairs, args.rounds, width, args.profile) > 0.01:
            print("Investigar el incremento por paso superior a 0,01 ms.")


if __name__ == "__main__":
    main()
