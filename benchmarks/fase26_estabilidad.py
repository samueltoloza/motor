"""Bloque 104. Muestreo bilineal completo y caché con los mismos agentes móviles."""

import argparse
import cProfile
import pstats
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from engine.terrain import HeightCache, HeightMap


def escena(agentes):
    rng = np.random.default_rng(7)
    terreno = HeightMap(rng.uniform(0, 30, (1024, 1024)).astype(np.float32))
    pos = rng.uniform(50.0, 950.0, (agentes, 2))
    vel = rng.normal(size=pos.shape)
    vel /= np.linalg.norm(vel, axis=1, keepdims=True)
    return terreno, pos, vel


def pareja_terreno(ronda, muestrear, *, agentes=32_000, pasos=300):
    terreno, pos, vel = escena(agentes)
    cache = HeightCache(terreno, agentes)
    x, z = pos.T
    x.flags.writeable = z.flags.writeable = False
    if not np.allclose(np.linalg.norm(vel, axis=1), 1.0, rtol=0, atol=1e-14):
        raise RuntimeError("la escena requiere que todos los agentes estén en movimiento")
    inicial = terreno.sample(x, z)
    if not np.array_equal(cache.update(x, z), inicial) or cache.resampled != agentes:
        raise RuntimeError("la primera carga debe incluir las alturas de todos los agentes")
    celdas = np.floor(pos)
    muestras = np.empty((2, pasos))
    suelos, cambios = [], []
    muestrear(2)
    suelos.extend(muestrear(5))
    for paso in range(pasos):
        pos += vel * 1.5 * (1 / 60)
        for i in (0, 1) if (ronda + paso) % 2 == 0 else (1, 0):
            if i == 0:
                inicio = time.perf_counter_ns()
                directa = terreno.sample(x, z)
            else:
                inicio = time.perf_counter_ns()
                alturas = cache.update(x, z)
            muestras[i, paso] = (time.perf_counter_ns() - inicio) * 1e-6
        # La escena no sale de la rejilla. El control no usa índices de la caché.
        nuevas = np.floor(pos)
        cruces = int(np.count_nonzero(np.any(nuevas != celdas, axis=1)))
        if cache.resampled != cruces or not np.array_equal(alturas, directa):
            raise RuntimeError(f"altura o recargas incorrectas en el paso {paso + 1}")
        celdas = nuevas
        cambios.append(cruces)
        if (paso + 1) % 60 == 0:
            suelos.extend(muestrear(5))
    if not np.isfinite(muestras).all() or np.any(muestras <= 0):
        raise RuntimeError("el reloj no midió intervalos positivos")
    return muestras, suelos, cambios


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se necesita al menos una ronda")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    try:
        from suelo_fijo import dispersion, en_suelos, muestrear
    finally:
        sys.path.pop(0)
    print("CPU sin ventana, térmico sin controlar, 32.000 agentes, 300 pasos a 1,5 m/s")
    pareja_terreno(0, muestrear)
    rondas = []
    for ronda in range(args.rondas):
        muestras, suelos, cambios = pareja_terreno(ronda, muestrear)
        p50, p99 = np.percentile(muestras, [50, 99], axis=1)
        razones = muestras[0] / muestras[1]
        rondas.append(p99)
        print(
            f"{ronda + 1} · p50 directa/caché {p50[0]:.4f}/{p50[1]:.4f} ms, "
            f"p99 {p99[0]:.4f}/{p99[1]:.4f} ms, "
            f"razón pareada p50 {np.median(razones):.3f} "
            f"[{np.percentile(razones, 10):.3f} .. {np.percentile(razones, 90):.3f}], "
            f"suelo {statistics.median(suelos):.4f} ms, p90/p10 {dispersion(suelos):.3f}, "
            f"p50 caché/suelo {en_suelos(p50[1], suelos):.4f}, "
            f"cruces p50 {statistics.median(cambios):.0f}"
        )
    a, b = np.median(rondas, axis=0)
    print(f"medianas de p99 directa/caché {a:.4f}/{b:.4f} ms")
    if args.perfil:
        with cProfile.Profile() as perfil:
            pareja_terreno(0, lambda _: [])
        pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats(
            "heightmap.py|flatnonzero"
        )


if __name__ == "__main__":
    main()
