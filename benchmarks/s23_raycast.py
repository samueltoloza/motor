"""S23 — coste del raycast contra la fuerza bruta (criterio C11, Fase 11).

C11 exige dos cosas: que el índice coincida *exactamente* con la fuerza bruta
—eso lo verifica `tests/test_motion.py`— y que **se publique el coste por rayo y
el cociente contra la fuerza bruta**. Esto último es lo que dice si el índice
espacial está comprando algo o solo complicando el código.

El resultado no favorece de forma uniforme, y por eso se publica entero: la
fuerza bruta está **vectorizada en numpy** y el recorrido de la rejilla es un
bucle de Python. A pocas entidades la fuerza bruta gana, y el cruce depende de
la densidad. Un número solo, a una escala sola, escondería justo eso.

## Corrección: el cociente escondía el absoluto

La primera versión de este banco publicó «22,52× más rápido que la fuerza bruta
a 20.000 entidades» y eso me hizo darlo por bueno. **Era el número equivocado
para la pregunta equivocada.** El absoluto es 39–65 µs por rayo, o sea **79,3 ms
por cada mil rayos: 4,7 veces el presupuesto entero del frame.** Ser 22× mejor
que algo que no cabe no significa caber.

El raycast bajó a C (`engine/native/ray.c`, `spatial.raycast_many`) con la
enmienda 1 del ADR-0002 detrás — el banco demuestra que el cuello es el
intérprete, igual que con `nearest`:

| 1.000 rayos, 5.000 entidades | Python | C | |
|---|---|---|---|
| total | 79,30 ms | **0,694 ms** | **114,2×** |
| por rayo | 79,30 µs | 0,694 µs | |
| índices idénticos a la fuerza bruta | — | **1.000 / 1.000** | |

Lo que este banco sigue midiendo, y por eso no se borra, es el **algoritmo**:
las celdas visitadas (p50 de 1 a 5 sobre 3.600) no dependen del lenguaje, y el
cruce contra la fuerza bruta vectorizada tampoco.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s23_raycast [n...]`
"""

import json
import math
import statistics
import sys
import time

import numpy as np

from engine.spatial import SpatialGrid, raycast, raycast_brute_force

MUNDO = 60.0
RADIO = 0.5
CELDA = 2.0
RAYOS = 500
#: PAR: la inversión de orden dentro del par exige un número par de rondas.
RONDAS = 6


def _escena(n: int, semilla: int):
    rng = np.random.default_rng(semilla)
    centros = rng.uniform(-MUNDO, MUNDO, (n, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(-MUNDO, -MUNDO), extent=(2 * MUNDO, 2 * MUNDO), cell_size=CELDA)
    grid.rebuild(centros)
    return grid, centros


def _rayos(cuantos: int, semilla: int) -> list:
    rng = np.random.default_rng(semilla)
    out = []
    for _ in range(cuantos):
        o = rng.uniform(-MUNDO, MUNDO, 2)
        ang = rng.uniform(0.0, 2.0 * math.pi)
        out.append(((float(o[0]), float(o[1])), (math.cos(ang), math.sin(ang))))
    return out


def _medir(n: int) -> dict:
    grid, centros = _escena(n, 3)
    rayos = _rayos(RAYOS, 11)
    for o, d in rayos[:20]:  # calentamiento
        raycast(grid, o, d, radii=RADIO, centers_xz=centros)
        raycast_brute_force(o, d, radii=RADIO, centers_xz=centros)

    rej, bru, cells = [], [], []
    for ronda in range(RONDAS):
        # Inversión de orden dentro del par: sin ella, cualquier calentamiento
        # del proceso se atribuye entero al camino que corre segundo.
        orden = (0, 1) if ronda % 2 == 0 else (1, 0)
        for cual in orden:
            t0 = time.perf_counter()
            if cual == 0:
                vis = [raycast(grid, o, d, radii=RADIO, centers_xz=centros).cells for o, d in rayos]
                rej.append((time.perf_counter() - t0) * 1e6 / RAYOS)
                cells.extend(vis)
            else:
                for o, d in rayos:
                    raycast_brute_force(o, d, radii=RADIO, centers_xz=centros)
                bru.append((time.perf_counter() - t0) * 1e6 / RAYOS)

    p_rej = statistics.median(rej)
    p_bru = statistics.median(bru)
    return {
        "entidades": n,
        "rayos": RAYOS,
        "rejilla_us_por_rayo": round(p_rej, 3),
        "fuerza_bruta_us_por_rayo": round(p_bru, 3),
        "cociente_bruta_entre_rejilla": round(p_bru / p_rej, 2),
        "celdas_visitadas_p50": statistics.median(cells),
        "celdas_visitadas_max": max(cells),
        "celdas_de_la_rejilla": grid.n_cells,
        "dispersion_rejilla_min_max_us": [round(min(rej), 3), round(max(rej), 3)],
        "dispersion_bruta_min_max_us": [round(min(bru), 3), round(max(bru), 3)],
    }


def main() -> int:
    escalas = [int(x) for x in sys.argv[1:]] or [200, 1_000, 5_000, 20_000]
    output = {
        "estado_termico": "no controlado; portatil pasivo",
        "aviso": (
            "La fuerza bruta esta VECTORIZADA en numpy y el recorrido de la "
            "rejilla es un bucle de Python. El cociente mide dos lenguajes ademas "
            "de dos algoritmos, y por eso se publica tambien el numero de celdas "
            "visitadas, que es el estadistico del algoritmo solo."
        ),
        "escalas": [_medir(n) for n in escalas],
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
