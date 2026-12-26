"""Bloque 106. Física y matrices del valle a 144 Hz sin rasterizar."""

import argparse
import cProfile
import pstats
import statistics
import time

import numpy as np
from games.plataformas import valle
from games.plataformas.informe_valle import foto
from games.plataformas.jugar_valle import SesionValle

from engine.render import fill_follow_view_proj_batch

HZ = 144
CYCLES = 585 * HZ // 60


class Projection:
    """La misma llamada de cámara del pintor con las tres salidas reutilizadas."""

    def __init__(self):
        self.matrices = np.empty((3, 16), dtype=np.float32)
        self.base, raft, player = map(memoryview, self.matrices)
        self.moving = (raft, player)

    def draw(self, camera, positions):
        self.eye = camera.eye
        self.positions = positions
        fill_follow_view_proj_batch(camera, 16 / 9, self.base, positions, self.moving)
        return True


def measure_pair(level, round_index, sample):
    sessions = [SesionValle(level, manual=False, interpolate=i) for i in (False, True)]
    renderers = Projection(), Projection()
    callbacks = [renderer.draw for renderer in renderers]
    samples = np.empty((2, CYCLES))
    previous = np.empty((2, 3, 16), dtype=np.float32)
    previous_pose = np.empty((2, 3, 3))
    pose = np.empty((3, 3))
    unchanged = np.zeros((2, 3), dtype=int)
    repeats = [0, 0]
    baselines = []
    for cycle in range(1, CYCLES + 1):
        if cycle % 72 == 1:
            baselines.extend(sample(1))
        for i in (0, 1) if (cycle + round_index) % 2 else (1, 0):
            session, renderer = sessions[i], renderers[i]
            start = time.perf_counter_ns()
            session.avanzar(1 / HZ)
            session.render(callbacks[i])
            samples[i, cycle - 1] = (time.perf_counter_ns() - start) * 1e-6
            # Tras el primer segundo ambas variantes ya tienen datos para comparar.
            if HZ <= cycle <= 2 * HZ:
                pose[0] = renderer.eye
                pose[1:] = renderer.positions
                if cycle > HZ:
                    repeats[i] += int(np.array_equal(previous[i], renderer.matrices))
                    unchanged[i] += np.all(pose == previous_pose[i], axis=1)
                previous_pose[i] = pose
            previous[i] = renderer.matrices
        if foto(sessions[0]) != foto(sessions[1]):
            raise RuntimeError(f"estado físico distinto en el ciclo {cycle}")
    for s in sessions:
        if not (s.terminada and s.partida.victoria and s.partida.pasos == 585):
            raise RuntimeError("llegada incorrecta")
    if repeats != [84, 0] or not np.array_equal(unchanged, [[84] * 3, [0] * 3]):
        raise RuntimeError(f"posturas repetidas por matriz {repeats} y por origen {unchanged}")
    if not np.array_equal(*previous):
        raise RuntimeError("matrices finales distintas")
    return samples, baselines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--rondas", dest="rounds", type=int, default=5)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("se requiere al menos una ronda")
    from tests.suelo_fijo import dispersion as spread
    from tests.suelo_fijo import muestrear as sample

    level = valle.cargar()
    print("Sin ventana, térmico sin controlar, A directo y B interpolado, AB/BA")
    measure_pair(level, 0, sample)
    increments = []
    for round_index in range(1, args.rounds + 1):
        times, baseline = measure_pair(level, round_index, sample)
        a, b = times
        p50, p99 = np.percentile(times, (50, 99), axis=1)
        increase = np.median(b - a)
        increments.append(increase)
        print(
            f"{round_index} · {CYCLES} pares · p50 {p50[0]:.5f}/{p50[1]:.5f} ms, "
            f"p99 {p99[0]:.5f}/{p99[1]:.5f} ms, mediana B/A {np.median(b / a):.4f}, "
            f"mediana B-A {increase:.5f} ms, suelo {statistics.median(baseline):.4f} ms, "
            f"p90/p10 {spread(baseline):.3f}"
        )
    print(f"Incremento mediano {statistics.median(increments):.5f} ms, repeticiones 84 y 0")
    if args.profile:
        with cProfile.Profile() as profile:
            measure_pair(level, 0, lambda _: [])
        pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(
            "valley_view|jugar_valle.py.*(avanzar|render)|fill_follow"
        )


if __name__ == "__main__":
    main()
