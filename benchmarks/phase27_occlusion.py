"""Bloque 107. Coste del barrido y del dibujo de tres matrices sin GPU."""

import argparse
import cProfile
import pstats
import statistics
import time

import numpy as np
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, SesionValle
from games.plataformas.valley_view import InterpolatedView

from engine.camera import MIN_DISTANCE

# Pasos hacia delante y pasos laterales en los que se cruza la pared derecha.
TURNS = ((450, 40, 48), (454, 40, 48), (458, 41, 49), (460, 42, 50), (462, 42, 50))


def wall_hits(previous, current, weights, side):
    """Oráculo local de la cara frontal de la sala, en z = −12, sin usar el barrido."""
    start, end = previous
    focus = start + weights * (current[0] - start)
    eye = end + weights * (current[1] - end)
    t = (-12 - focus[:, 2]) / (eye[:, 2] - focus[:, 2])
    point = focus + (eye - focus) * t[:, None]
    x, y = side * point[:, 0], point[:, 1]
    return (t > 0) & (t < 1) & (x >= 2.5) & (x <= 3.1) & (y >= 0) & (y <= 5)


def audit_turns(level):
    """Separar cruces añadidos por la mezcla de extremos que ya tapan la imagen."""
    weights = np.linspace(0, 1, 1001)[:, None]
    for side in (-1, 1):
        crossings = missed_quarters = inherited = blocked_current = rejected = 0
        short = 0
        minimum = float("inf")
        for forward in range(422, 469, 2):
            session = SesionValle(level, manual=True, interpolate=True)
            for _ in range(forward):
                session.avanzar(DT)
            state = session.partida
            camera = state.camara
            previous = np.array([camera.target, camera.eye], dtype=float)
            for _ in range(54):
                session.avanzar(DT, side, 0)
                short += camera.distance < MIN_DISTANCE
                minimum = min(minimum, camera.distance)
                current = np.array([camera.target, camera.eye], dtype=float)
                hits = wall_hits(previous, current, weights, side)
                if hits[0] or hits[-1]:
                    inherited += 1
                    blocked_current += int(hits[-1])
                elif hits.any():
                    crossings += 1
                    missed_quarters += int(not hits[250:1000:250].any())
                if not session.view.ready:
                    rejected += 1
                elif hits.any():
                    raise RuntimeError(f"cruce omitido en el paso {state.pasos}, lado {side}")
                previous = current
        print(
            f"Lado {side} · 1296 parejas, {rejected} cortes, {crossings} cruces nuevos, "
            f"{missed_quarters} ausentes en cuartos, {inherited} con extremo bloqueado, "
            f"{blocked_current} con el paso actual bloqueado, "
            f"{short} brazos bajo {MIN_DISTANCE} m, mínimo {minimum:.6f} m"
        )
        if inherited or blocked_current:
            raise RuntimeError(f"la cámara física atraviesa la pared en el lado {side}")


def measure_pair(level, round_index, sample):
    """Preparar la misma pareja de pasos para las dos decisiones de dibujo.

    Se excluyen la física común y la copia previa. Cada intervalo medido
    incluye la decisión de visibilidad de B y la proyección completa de A o B.
    """
    views = InterpolatedView(), InterpolatedView()
    renderers = Projection(), Projection()
    draws = renderers[0].draw, renderers[1].draw
    samples = np.empty((2, 584 + 54 * len(TURNS)))
    baseline = []
    index = 0
    for forward, enter, leave in ((0, 0, 0), *TURNS):
        session = SesionValle(level, manual=True)
        for _ in range(forward):
            session.avanzar(DT)
        session.avanzar(DT / 2)
        blocked = []
        for step in range(1, 55 if forward else 585):
            if index % 48 == 0:
                baseline.extend(sample(1))
            state = session.partida
            for view in views:
                view.save_previous(state)
            # Sin vista durante el avance. Cada brazo recibe después exactamente
            # la misma física y el mismo peso de interpolación.
            session.view = None
            session.avanzar(DT, float(bool(forward)), float(not forward))
            for i in (0, 1) if (index + round_index) % 2 else (1, 0):
                session.view = view = views[i]
                draw = draws[i]
                start = time.perf_counter_ns()
                if i:
                    view.check_visibility(state)
                session.render(draw)
                samples[i, index] = (time.perf_counter_ns() - start) * 1e-6
            if not views[1].ready:
                blocked.append(step)
                if not np.array_equal(renderers[1].eye, state.camara.eye):
                    raise RuntimeError("el corte no entregó el ojo físico")
            elif not np.array_equal(renderers[0].matrices, renderers[1].matrices):
                raise RuntimeError("cambió una matriz libre")
            index += 1
        if blocked != ([enter, leave] if forward else []):
            raise RuntimeError(f"cortes tras {forward} pasos hacia delante, se obtuvo {blocked}")
    return samples, baseline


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
    print("Sin ventana, temperatura sin controlar, A lineal y B protegido, AB/BA")
    measure_pair(level, 0, sample)
    for round_index in range(1, args.rounds + 1):
        times, baseline = measure_pair(level, round_index, sample)
        print(
            f"Ronda {round_index} · suelo {statistics.median(baseline):.4f} ms, "
            f"p90/p10 {spread(baseline):.3f}"
        )
        for label, group in (("ruta", times[:, :584]), ("giros", times[:, 584:])):
            a, b = group
            p50, p99 = np.percentile(group, (50, 99), axis=1)
            print(
                f"{label} · {len(a)} pares · p50 {p50[0]:.5f}/{p50[1]:.5f} ms, "
                f"p99 {p99[0]:.5f}/{p99[1]:.5f} ms, mediana B/A {np.median(b / a):.4f}, "
                f"mediana B−A {np.median(b - a):.5f} ms"
            )
    print("Cortes comprobados en cada ronda, 0 en la ruta y 10 en los giros")
    if args.profile:
        with cProfile.Profile() as profile:
            measure_pair(level, 0, lambda _: [])
        pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(
            "sweep.py|valley_view.py|fill_follow"
        )
    if args.audit:
        audit_turns(level)


if __name__ == "__main__":
    main()
