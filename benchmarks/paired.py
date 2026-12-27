"""Mediciones por pares alternos. La comparación nula repite B contra sí misma."""

import cProfile
import pstats
import time
from statistics import median

from tests.suelo_fijo import dispersion
from tests.suelo_fijo import muestrear as sample_floor


def measure(label, baseline, candidate, *, pairs=16, rounds=5, profile=False, warm=True):
    def timed(task):
        start = time.perf_counter_ns()
        task()
        return time.perf_counter_ns() - start

    if warm:
        baseline()
        candidate()
    samples = []
    for control in (False, True):
        left = candidate if control else baseline
        ratios = []
        diffs = []
        floors = []
        first = []
        second = []
        for turn in range(rounds):
            values = []
            for index in range(pairs):
                if index % 128 == 0:
                    floors.extend(sample_floor(2))
                if (index + turn) % 2:
                    b = timed(candidate)
                    a = timed(left)
                else:
                    a = timed(left)
                    b = timed(candidate)
                first.append(a)
                second.append(b)
                values.append(b / a)
                diffs.append((b - a) / 1e6)
            ratios.append(round(median(values), 5))
        samples.append(second)
        pos = round(0.99 * (len(first) - 1))
        print(
            f"{label} {'nulo' if control else 'B/A'} {ratios} "
            f"p50/p99 ms A={median(first) / 1e6:.5f}/{sorted(first)[pos] / 1e6:.5f} "
            f"B={median(second) / 1e6:.5f}/{sorted(second)[pos] / 1e6:.5f} "
            f"delta={median(diffs):.6f} suelo={median(floors):.4f} "
            f"dispersion={dispersion(floors):.3f}",
            flush=True,
        )
    if profile:
        profiler = cProfile.Profile()
        with profiler:
            for _ in range(pairs):
                candidate()
        pstats.Stats(profiler).strip_dirs().sort_stats("tottime").print_stats(8)
    return tuple(samples)
