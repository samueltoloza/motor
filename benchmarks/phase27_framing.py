"""Fase 27. Encuadre del valle frente al control por distancia del bloque 108."""

import argparse
import cProfile
import math
import pstats
import statistics
import time
from types import SimpleNamespace

import numpy as np
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, Partida, SesionValle
from games.plataformas.jugar_valle import INCLINACION as PITCH
from games.plataformas.valley_view import CloseView

HEAD = np.array([0.0, 0.56, 0.0, 1.0])
EVEN = range(422, 469, 2)
ODD = range(421, 470, 2)


class DistanceView:
    """Referencia anterior, solo para comparar las mismas posturas."""

    def __init__(self):
        self.forward = [0.0, 0.0, -1.0]

    def prepare(self, camera):
        if camera.distance >= 1.10:
            return camera
        t = min(1.0, (1.10 - camera.distance) / (1.10 - 0.8))
        pitch = PITCH + (math.pi / 3 - PITCH) * t * t * (3 - 2 * t)
        self.eye = camera.eye
        self.up = camera.up
        self.forward[1] = -math.sin(pitch)
        self.forward[2] = -math.cos(pitch)
        return self


def snapshot(state):
    camera = state.camara
    pose = SimpleNamespace(
        eye=camera.eye.copy(),
        forward=camera.forward.copy(),
        up=camera.up,
        distance=camera.distance,
        nominal_distance=camera.nominal_distance,
        obstacle_distance=camera.obstacle_distance,
    )
    return pose, (state.mundo.source_origin(1), state.pos)


def record_paths(level):
    state = Partida(level)
    route = []
    paths = [route]
    for step in range(1, 586):
        state.paso()
        route.append(snapshot(state))
        if step in EVEN:
            for side in (-1, 1):
                turn = state.copia_practica()
                path = []
                for _ in range(54):
                    turn.paso(side, 0)
                    path.append(snapshot(turn))
                paths.append(path)
    if not state.victoria or state.hitos != 7:
        raise RuntimeError("la ruta central no llegó a los siete hitos")
    return paths


def in_frame(projection):
    x, y, z, w = HEAD @ projection.matrices[2].reshape(4, 4)
    return abs(x) < w and abs(y) < w and 0 < z < w


def clipped_heads(matrices):
    """Contrastar la esfera completa con los seis planos del volumen de visión."""
    # El pintor multiplica los puntos por la izquierda. Cada plano se
    # obtiene de las columnas de la matriz, aún sin dividir por w.
    x, y, z, w = matrices.reshape(-1, 4, 4).transpose(2, 0, 1)
    clipped = np.zeros(len(x), dtype=bool)
    for plane in (w - x, w + x, w - y, w + y, z, w - z):
        radius = 0.34 * np.linalg.norm(plane[:, :3], axis=1)
        clipped |= plane[:, 1] * 0.56 + plane[:, 3] <= radius
    return clipped


def measure_pair(paths, round_index, sample):
    samples = np.empty((2, sum(map(len, paths))))
    baseline = []
    index = missed = 0
    old = DistanceView()
    current = CloseView(PITCH)
    projections = Projection(), Projection()
    draws = projections[0].draw, projections[1].draw
    for group, path in enumerate(paths):
        current.reset()
        for camera, origins in path:
            if index % 96 == 0:
                baseline.extend(sample(1))
            for i in (0, 1) if (round_index + index) % 2 else (1, 0):
                draw = draws[i]
                start = time.perf_counter_ns()
                if i:
                    current.advance(camera, origins[1])
                    draw(current.prepare(camera), origins)
                else:
                    draw(old.prepare(camera), origins)
                samples[i, index] = (time.perf_counter_ns() - start) * 1e-6
            if group:
                missed += int(not in_frame(projections[0]))
                if not in_frame(projections[1]):
                    raise RuntimeError(f"cabeza fuera del cuadro en la pareja {index}")
            elif not np.array_equal(projections[0].matrices, projections[1].matrices):
                raise RuntimeError("la ruta libre cambió de encuadre")
            index += 1
    if missed != 84:
        raise RuntimeError(f"el control anterior perdió {missed} centros en lugar de 84")
    return samples, baseline


def read_pitch(camera):
    x, y, z = camera.forward
    return math.degrees(math.atan2(-y, math.hypot(x, z)))


def audit(level, starts):
    """100 dibujos por paso con la sesión real, incluidos cortes de visibilidad."""
    projection = Projection()
    old = DistanceView()
    cuts = changes = previous_misses = near_misses = 0
    rise = fall = 0.0
    matrices = np.empty((54, 101, 16), dtype=np.float64)
    for start in starts:
        for side in (-1, 1):
            session = SesionValle(level, manual=True, interpolate=True)
            while session.partida.pasos < start:
                session.avanzar(min(8, start - session.partida.pasos) * DT)
            state = session.partida
            last = math.degrees(PITCH)
            for step in range(1, 55):
                interval = DT if step == 1 else DT / 100
                if session.avanzar(interval, side, 0) != 1:
                    raise RuntimeError("el reloj no entregó el paso lateral")
                direct = session._framing.prepare(state.camara)
                current = read_pitch(direct)
                projection.draw(direct, (state.mundo.source_origin(1), state.pos))
                matrices[step - 1, 100] = projection.matrices[2]
                rise = max(rise, current - last)
                fall = max(fall, last - current)
                changes += int(abs(current - last) > 30)
                last = current
                cuts += int(not session.view.ready)
                for weight in range(100):
                    if weight and session.avanzar(DT / 100, side, 0) != 0:
                        raise RuntimeError("avance inesperado durante la mezcla")
                    session.render(projection.draw)
                    matrices[step - 1, weight] = projection.matrices[2]
                    if not in_frame(projection):
                        raise RuntimeError(
                            f"pérdida en giro {start}, lado {side}, paso {step}, peso {weight}"
                        )
                    pose = session.view if session.view.ready else state.camara
                    projection.draw(old.prepare(pose), projection.positions)
                    if not in_frame(projection):
                        previous_misses += 1
                        near_misses += int(pose.distance < 1.1)
            clipped = clipped_heads(matrices).reshape(54, 101)
            if clipped.any():
                index, weight = np.argwhere(clipped)[0]
                raise RuntimeError(
                    f"recorte en giro {start}, lado {side}, paso {index + 1}, peso {weight}"
                )
    pairs = len(starts) * 2 * 54
    print(
        f"Desde {starts.start} · {pairs} pasos, {pairs * 100} dibujos, {cuts} cortes, "
        f"centros fuera {previous_misses} antes ({near_misses} cercanos) y 0 ahora, "
        f"0 recortes de esfera, entrada {rise:.5f}°, salida {fall:.5f}°, "
        f"{changes} cambios mayores de 30°"
    )
    if cuts != (49 if starts == EVEN else 50):
        raise RuntimeError(f"número de cortes inesperado en los giros desde {starts.start}")
    if changes or fall > 4.00001:
        raise RuntimeError("se superó el cambio de inclinación esperado")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--rondas", dest="rounds", type=int, default=5)
    parser.add_argument("--perfil", dest="profile", action="store_true")
    parser.add_argument("--auditar", dest="audit", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("se requiere al menos una ronda")

    from tests.suelo_fijo import dispersion as spread
    from tests.suelo_fijo import muestrear as sample

    level = valle.cargar()
    paths = record_paths(level)
    split = len(paths[0])
    print("Sin ventana, temperatura sin controlar, A distancia y B ángulo, AB/BA")
    measure_pair(paths, 0, sample)
    for round_index in range(1, args.rounds + 1):
        times, baseline = measure_pair(paths, round_index, sample)
        print(
            f"Ronda {round_index} · suelo {statistics.median(baseline):.4f} ms, "
            f"p90/p10 {spread(baseline):.3f}"
        )
        for label, group in (("ruta", times[:, :split]), ("giros", times[:, split:])):
            a, b = group
            p50, p99 = np.percentile(group, (50, 99), axis=1)
            print(
                f"{label} · {len(a)} pares · p50 {p50[0]:.5f}/{p50[1]:.5f} ms, "
                f"p99 {p99[0]:.5f}/{p99[1]:.5f} ms, mediana B/A {np.median(b / a):.4f}, "
                f"mediana B−A {np.median(b - a):.5f} ms"
            )
    print("Mismas matrices en la ruta central, 84 centros fuera antes y 0 ahora en los giros")
    if args.profile:
        with cProfile.Profile() as profile:
            measure_pair(paths, 0, lambda _: [])
        pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(
            "valley_view.py|fill_follow"
        )
    if args.audit:
        audit(level, EVEN)
        audit(level, ODD)


if __name__ == "__main__":
    main()
