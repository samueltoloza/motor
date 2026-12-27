"""Fase 27. Contrastar el brazo y el coste del aviso anticipado en el valle."""

import argparse
import cProfile
import pstats
import statistics
import time
from copy import copy, deepcopy

import numpy as np
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, Partida
from games.plataformas.jugar_valle import INCLINACION as PITCH

from engine.camera import MIN_DISTANCE, FollowCamera

# Lugar del giro y sentido lateral. Incluye los 42 pasos bajo el mínimo anterior.
TURNS = ((442, 1), (444, 1), (446, 1), (448, 1), (450, 1), (444, -1))


def record_paths(level, probe=False):
    """Conservar los objetivos reales y el estado inicial de cada brazo."""
    state = Partida(level)
    if not probe:
        state.camara = FollowCamera(distance=state.camara.nominal_distance, min_distance=None)
        state.camara.reset(state.pos)
    rigid = FollowCamera(
        distance=state.camara.nominal_distance, min_distance=None if probe else MIN_DISTANCE
    )
    rigid.reset(state.pos)
    route = []
    paths = [(deepcopy(rigid), deepcopy(state.camara), route)]
    for step in range(1, 586):
        state.paso()
        route.append(state.pos)
        rigid.update(state.pos, 0, PITCH, dt=DT, grid=state.consultas)
        for start, side in TURNS:
            if step == start:
                branch = state.copia_practica()
                turn = []
                paths.append((deepcopy(rigid), deepcopy(state.camara), turn))
                for _ in range(54):
                    branch.paso(side, 0)
                    turn.append(branch.pos)
    if not state.victoria or state.hitos != 7:
        raise RuntimeError("la ruta de referencia no alcanzó los siete hitos")
    return paths, state.consultas


def measure_pair(paths, grid, round_index, sample, probe=False):
    # Cada brazo conserva su última caja de celdas. Compartir el mismo
    # colisionador haría que el rayo de 6 m expulsase la caja del de 5 m
    # en cada pareja. La copia superficial comparte malla y listas de datos.
    grids = copy(grid), copy(grid)
    samples = np.empty((2, sum(len(points) for _, _, points in paths)))
    baseline = []
    index = changed = 0
    for path_index, (rigid, flexible, points) in enumerate(paths):
        cameras = deepcopy(rigid), deepcopy(flexible)
        updates = cameras[0].update, cameras[1].update
        for point in points:
            if index % 48 == 0:
                baseline.extend(sample(1))
            for i in (0, 1) if (round_index + index) % 2 else (1, 0):
                update = updates[i]
                start = time.perf_counter_ns()
                update(point, 0.0, PITCH, dt=DT, grid=grids[i])
                samples[i, index] = (time.perf_counter_ns() - start) * 1e-6
            a, b = cameras
            if a.focus != b.focus:
                raise RuntimeError("las cámaras no siguieron el mismo foco")
            if probe:
                if a.distance != b.distance or not np.array_equal(a.eye, b.eye):
                    raise RuntimeError(f"el aviso movió el ojo en la pareja {index}")
                changed += int(b.distance < MIN_DISTANCE)
            if a.distance != b.distance:
                if (
                    path_index == 0
                    or a.distance != MIN_DISTANCE
                    or not 0 < b.distance < MIN_DISTANCE
                ):
                    raise RuntimeError(f"cambio inesperado de distancia en la pareja {index}")
                changed += 1
            index += 1
    if changed != 42:
        raise RuntimeError(f"se esperaban 42 brazos cortos y se midieron {changed}")
    return samples, baseline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--rondas", dest="rounds", type=int, default=5)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    parser.add_argument(
        "--aviso",
        dest="probe",
        action="store_true",
        help="comparar el mismo brazo con detección a 5 y 6 m",
    )
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("se requiere al menos una ronda")

    from tests.suelo_fijo import dispersion as spread
    from tests.suelo_fijo import muestrear as sample

    paths, grid = record_paths(valle.cargar(), args.probe)
    route_size = len(paths[0][2])
    modes = "A alcance de 5 m y B de 6 m" if args.probe else "A mínimo rígido y B sin mínimo"
    print(f"Sin ventana, temperatura sin controlar, {modes}, AB/BA")
    measure_pair(paths, grid, 0, sample, args.probe)
    for round_index in range(1, args.rounds + 1):
        times, baseline = measure_pair(paths, grid, round_index, sample, args.probe)
        print(
            f"Ronda {round_index} · suelo {statistics.median(baseline):.4f} ms, "
            f"p90/p10 {spread(baseline):.3f}"
        )
        for label, group in (("ruta", times[:, :route_size]), ("giros", times[:, route_size:])):
            a, b = group
            p50, p99 = np.percentile(group, (50, 99), axis=1)
            print(
                f"{label} · {len(a)} pares · p50 {p50[0]:.5f}/{p50[1]:.5f} ms, "
                f"p99 {p99[0]:.5f}/{p99[1]:.5f} ms, mediana B/A {np.median(b / a):.4f}, "
                f"mediana B−A {np.median(b - a):.5f} ms"
            )
    print("42 brazos bajo 0,8 m en los giros y cero en la ruta")
    if args.profile:
        with cProfile.Profile() as profile:
            measure_pair(paths, grid, 0, lambda _: [], args.probe)
        pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(
            "follow.py.*update|resolve.py.*ray_distance"
        )


if __name__ == "__main__":
    main()
