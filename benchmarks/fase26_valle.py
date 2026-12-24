"""Coste de conducir el valle desde el reloj. Ejecutar en serie y sin ventana."""

import argparse
import cProfile
import math
import pstats
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, Partida, SesionValle

from engine.core import GameClock


def cadencias(nivel):
    for hz in (24, 30, 60, 120, 144):
        reloj = GameClock()
        for _ in range(10 * hz):
            reloj.advance(1 / hz)
        sesion = SesionValle(nivel, manual=False)
        for _ in range(hz * 11):
            sesion.avanzar(1 / hz)
            if sesion.terminada:
                break
        p = sesion.partida
        if not (
            p.victoria
            and reloj.sim_frame == 600
            and sesion.reloj.sim_frame == p.pasos == 585
            and sesion.reloj.wall_frame == math.ceil(585 * hz / 60)
            and sesion.reloj.dropped_steps == 0
        ):
            raise RuntimeError(f"ruta o reloj incoherentes a {hz} Hz")
        print(
            f"{hz} Hz, {reloj.sim_frame} pasos en 10 s, meta en {p.pasos} pasos, "
            f"{sesion.reloj.wall_frame} dibujos simulados, {sesion.reloj.dropped_steps} descartes"
        )


def vuelta(nivel, ronda, muestrear):
    directo = Partida(nivel)
    sesion = SesionValle(nivel, manual=False)
    tiempos = ([], [])
    suelos = []
    for paso in range(1200):
        if paso % 60 == 0:
            suelos.extend(muestrear(1))
        for brazo in (0, 1) if (paso + ronda) % 2 else (1, 0):
            if brazo:
                inicio = time.perf_counter_ns()
                sesion.avanzar(DT)
            else:
                inicio = time.perf_counter_ns()
                directo.paso()
            tiempos[brazo].append((time.perf_counter_ns() - inicio) * 1e-6)
        if directo.victoria or sesion.terminada:
            break
    p = sesion.partida
    if not (directo.victoria and p.victoria and p.pasos == directo.pasos and p.pos == directo.pos):
        raise RuntimeError("las dos partidas no llegaron a la misma meta")
    return tiempos, suelos


def medir(nivel, rondas):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    try:
        from suelo_fijo import dispersion, muestrear
    finally:
        sys.path.pop(0)

    suelos = []
    p99 = []
    print("sin ventana, térmico sin controlar, AB/BA con orden invertido por vuelta")
    for ronda in range(rondas):
        tiempos, base = vuelta(nivel, ronda, muestrear)
        suelos.extend(base)
        a, b = np.percentile(tiempos, 99, axis=1)
        p99.append((a, b))
        print(
            f"{ronda + 1} · p99 directo {a:.4f} ms, con reloj {b:.4f} ms, "
            f"cociente {b / a:.4f}, reloj/suelo {b / statistics.median(base):.4f}"
        )
    a, b = np.median(p99, axis=0)
    print(f"medianas p99 en ms {a:.4f} y {b:.4f}")
    print(f"suelo mediano {statistics.median(suelos):.4f} ms, p90/p10 {dispersion(suelos):.3f}")


def perfilar(nivel):
    sesion = SesionValle(nivel, manual=False)
    with cProfile.Profile() as perfil:
        while not sesion.terminada:
            sesion.avanzar(DT)
    pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats("avanzar|advance|paso")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se requiere al menos una ronda")
    nivel = valle.cargar()
    cadencias(nivel)
    medir(nivel, args.rondas)
    if args.perfil:
        perfilar(nivel)
