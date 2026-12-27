"""Fase 28. Proyección adaptable, encuadre y coste de cambiar de ventana."""

import argparse
import cProfile
import pstats
import statistics
import time
from functools import partial
from types import SimpleNamespace

import numpy as np
from benchmarks.phase27_framing import EVEN, ODD, PITCH, clipped_heads, record_paths
from benchmarks.phase27_view import Projection
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, SesionValle, pintor_valle
from games.plataformas.valley_view import CloseView
from games.plataformas.viewport import DEFAULT_SIZE, LevelSurface, vertical_fov

from engine.render import fill_follow_view_proj_batch

SIZES = (DEFAULT_SIZE, (1024, 768), (720, 720), (720, 1280), (2560, 1080), (801, 603))


def measure_pair(paths, round_index, sample):
    """Comparar la proyección original y la sincronizada sobre las mismas posturas."""
    controls = Projection(), Projection()
    size = DEFAULT_SIZE
    device = SimpleNamespace(
        surface_size=size, create_texture=lambda **_: SimpleNamespace(destroy=lambda: None)
    )
    surface = LevelSurface(device, adaptive=True)
    surface.sync(size)
    times = np.empty((2, sum(map(len, paths))))
    baseline = []
    index = 0
    view = CloseView(PITCH)
    for path in paths:
        view.reset()
        for camera, origins in path:
            if index % 64 == 0:
                baseline.extend(sample(1))
            view.advance(camera, origins[1])
            pose = view.prepare(camera)
            for i in (0, 1) if (index + round_index) % 2 else (1, 0):
                projection = controls[i]
                start = time.perf_counter_ns()
                if i:
                    surface.sync(size)
                    fill_follow_view_proj_batch(
                        pose,
                        surface.aspect,
                        projection.base,
                        origins,
                        projection.moving,
                        fov_y=surface.fov_y,
                    )
                else:
                    width, height = size
                    fill_follow_view_proj_batch(
                        pose, width / height, projection.base, origins, projection.moving
                    )
                times[i, index] = (time.perf_counter_ns() - start) * 1e-6
            if not np.array_equal(controls[0].matrices, controls[1].matrices):
                raise RuntimeError(f"la proyección base cambió en la pareja {index}")
            index += 1
    surface.close()
    return times, baseline


def audit(level, starts, sizes=SIZES):
    """Cotejar las tres matrices a cada tamaño usando la sesión real y sus cortes."""
    if sizes[0] != DEFAULT_SIZE:
        raise ValueError("la primera proyección debe ser la referencia 16∶9")
    projections = [Projection() for _ in sizes]
    control = Projection()
    aspects = [width / height for width, height in sizes]
    fields = [vertical_fov(value) for value in aspects]
    frames = np.empty((len(sizes), 5400, 3, 16), dtype=np.float32)
    reference = np.empty_like(frames[0])
    count = cuts = 0
    worst = 0.0

    def draw(camera, positions):
        control.draw(camera, positions)
        reference[index] = control.matrices
        for i, projection in enumerate(projections):
            fill_follow_view_proj_batch(
                camera, aspects[i], projection.base, positions, projection.moving, fov_y=fields[i]
            )
            frames[i, index] = projection.matrices

    for start in starts:
        for side in (-1, 1):
            session = SesionValle(level, manual=True, interpolate=True)
            while session.partida.pasos < start:
                session.avanzar(min(8, start - session.partida.pasos) * DT)
            index = 0
            for step in range(54):
                if session.avanzar(DT if not step else DT / 100, side, 0) != 1:
                    raise RuntimeError("el reloj no produjo el paso de giro")
                cuts += int(not session.view.ready)
                for weight in range(100):
                    if weight and session.avanzar(DT / 100, side, 0):
                        raise RuntimeError("la lectura avanzó la física")
                    session.render(draw)
                    index += 1
            if not np.isfinite(frames).all() or not np.isfinite(reference).all():
                raise RuntimeError(f"matriz no finita en {start}, lado {side}")
            for i, (width, height) in enumerate(sizes):
                if clipped_heads(frames[i, :, 2].astype(float)).any():
                    raise RuntimeError(f"recorte en {start}, lado {side}, tamaño {width}×{height}")
                # Oráculo por escala de las columnas, independiente del cálculo del ángulo.
                ratio = 9 * width / (16 * height)
                expected = reference.astype(float).reshape(-1, 4, 4)
                expected[:, :, 0] *= min(1.0, 1.0 / ratio)
                expected[:, :, 1] *= min(1.0, ratio)
                actual = frames[i].reshape(-1, 4, 4)
                error = np.abs(actual - expected)
                worst = max(worst, float(error.max()))
                if np.any(error > 3e-6 + 2e-7 * np.abs(expected)):
                    raise RuntimeError(
                        f"proyección alterada en {start}, lado {side}, tamaño {width}×{height}"
                    )
            count += index
    expected_cuts = 49 if starts == EVEN else 50 if starts == ODD else None
    if expected_cuts is not None and cuts != expected_cuts:
        raise RuntimeError(f"cambió el número de cortes de {expected_cuts} a {cuts}")
    print(
        f"{2 * len(starts)} giros, {count} poses × {len(sizes)} formatos, {cuts} cortes, "
        f"cero recortes, error máximo {worst:.9g}"
    )
    return count, cuts, worst


def window_check(level, rounds):
    """Tiempos observados de fin a fin en el adaptador, fuera del banco de CPU."""
    session = SesionValle(level, manual=True)
    renderer = pintor_valle(level, vsync=False, size=(641, 359))
    elapsed = np.empty((rounds, 3))
    try:
        draw = renderer.frame
        capture = partial(draw, capturar=True)
        print(renderer.gfx.adapter.name, renderer.gfx.adapter.adapter_type)
        for index in range(rounds + 1):
            size = (641, 359) if index % 2 else (801, 603)
            start = time.perf_counter_ns()
            renderer.ventana.set_size(*size)
            for measurement, callback in enumerate((draw, draw, capture)):
                if not session.render(callback):
                    raise RuntimeError("se cerró la ventana durante la medida")
                end = time.perf_counter_ns()
                if renderer.ultimo_frame is None or renderer.surface.size != size:
                    raise RuntimeError(f"la superficie no llegó al tamaño {size}")
                if index:
                    elapsed[index - 1, measurement] = (end - start) * 1e-6
                start = time.perf_counter_ns()
            if renderer.captura.shape != (size[1], size[0], 4):
                raise RuntimeError("captura de tamaño incorrecto")
            if index:
                print(
                    f"Ronda {index} · {size} · cambio, estable y captura en ms", elapsed[index - 1]
                )
    finally:
        renderer.cerrar()
    print("Medianas en ms", np.median(elapsed, axis=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--headless", action="store_true")
    mode.add_argument("--ventana", dest="window", action="store_true")
    parser.add_argument("--rondas", dest="rounds", default=5, type=int)
    parser.add_argument("--auditar", dest="audit", action="store_true")
    parser.add_argument("--perfil", dest="profile", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("se requiere al menos una ronda")
    if args.window and (args.profile or args.audit):
        parser.error("--auditar y --perfil requieren --headless")
    level = valle.cargar()
    print("Temperatura sin controlar")
    if args.window:
        window_check(level, args.rounds)
        return
    from tests.suelo_fijo import dispersion as spread
    from tests.suelo_fijo import muestrear as sample

    paths = record_paths(level)
    print("CPU sin ventana, A tamaño fijo, B adaptable, AB/BA")
    measure_pair(paths, 0, sample)
    for index in range(1, args.rounds + 1):
        times, baseline = measure_pair(paths, index, sample)
        print(
            f"Ronda {index} · suelo {statistics.median(baseline):.4f} ms, "
            f"p90/p10 {spread(baseline):.3f}"
        )
        split = len(paths[0])
        for label, group in (("ruta", times[:, :split]), ("giros", times[:, split:])):
            a, b = group
            p50, p99 = np.percentile(group, (50, 99), axis=1)
            print(
                f"{label} · {len(a)} pares · p50 {p50[0]:.5f}/{p50[1]:.5f} ms, "
                f"p99 {p99[0]:.5f}/{p99[1]:.5f} ms, mediana B/A {np.median(b / a):.4f}, "
                f"mediana B−A {np.median(b - a):.5f} ms"
            )
    if args.profile:
        with cProfile.Profile() as profile:
            measure_pair(paths, 0, lambda _: [])
        pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(
            "viewport.py.*sync|fill_follow"
        )
    if args.audit:
        audit(level, EVEN)
        audit(level, ODD)


if __name__ == "__main__":
    main()
