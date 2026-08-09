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
enmienda 1 del ADR-0002 detrás: el banco demuestra que el cuello es el
intérprete, igual que con `nearest`.

## Corrección 2: el «114,2×» no lo producía este banco (R-c)

Aquí vivía una tabla con «0,694 ms y 114,2×» que **ningún banco del repositorio
reproducía**: este fichero importaba `raycast` y `raycast_brute_force` y no
`raycast_many`, así que el camino nativo no se medía. El número salió de un
script suelto, de **una sola corrida y sin banda**, y el script se borró.

Con la máquina ociosa y tres corridas, el camino nativo da 0,7724 / 0,6282 /
1,1699 ms y los cocientes 110,0× / 121,5× / 77,8×: el 114,2× **sí cae** en esa
dispersión, o sea que el número no era falso. Falsa era la forma de publicarlo,
que es la lección de la Fase 9 por tercera vez — un número sin su configuración
es tan irreproducible como uno sin banda. Por eso el arreglo no fue cambiar la
cifra sino que **este banco mida `raycast_many`** y publique su dispersión.

Y el cociente que sale de aquí **no es el de aquella tabla**: con la máquina
cargada da 55× y con ella ociosa, del orden de 110×. Ese factor dos entre
estados térmicos es justo la razón de no fijar un número en un docstring. El
banco publica lo que midió, con su banda y su estado declarado; quien quiera un
número comparable corre el banco.

Lo que el banco medía antes y sigue midiendo es el **algoritmo**: las celdas
abiertas no dependen del lenguaje, y el cruce contra la fuerza bruta vectorizada
tampoco. Desde N4 ese contador cuenta celdas de verdad y no pasos del DDA, y por
eso hay una escala de **radios heterogéneos**: era el punto ciego exacto del
banco, que llamaba a los cuatro caminos con `RADIO` uniforme.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s23_raycast [n...]`
"""

import json
import math
import statistics
import sys
import time

import numpy as np

from engine.spatial import SpatialGrid, raycast, raycast_brute_force, raycast_many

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


def _lote(rayos):
    """Los mismos rayos en la forma `(n,2)` que come `raycast_many`."""
    o = np.array([r[0] for r in rayos], dtype=np.float32)
    d = np.array([r[1] for r in rayos], dtype=np.float32)
    return o, d


def _heterogeneos(n: int) -> np.ndarray:
    """`n−1` guijarros y **una roca**: el punto ciego de N4.

    El banco llamaba a los cuatro caminos con `RADIO` uniforme, que es
    exactamente el régimen en que el contador de celdas no puede equivocarse: el
    anillo mide una celda y una celda por paso es un paso. Con una roca de r=40
    el anillo pasa a 1.681 celdas por paso y el coste sube x21,8.
    """
    r = np.full(n, RADIO, dtype=np.float32)
    r[0] = 40.0
    return r


def _medir(n: int, *, radios=None, etiqueta: str = "radio uniforme") -> dict:
    grid, centros = _escena(n, 3)
    if radios is None:
        radios = RADIO
    rayos = _rayos(RAYOS, 11)
    lo, ld = _lote(rayos)
    for o, d in rayos[:20]:  # calentamiento
        raycast(grid, o, d, radii=radios, centers_xz=centros)
        raycast_brute_force(o, d, radii=radios, centers_xz=centros)
    raycast_many(grid, lo, ld, radii=radios, centers_xz=centros)

    rej, bru, nat, cells = [], [], [], []
    for ronda in range(RONDAS):
        # Inversión de orden dentro del par: sin ella, cualquier calentamiento
        # del proceso se atribuye entero al camino que corre segundo. Con tres
        # caminos se invierte el orden entero, que es la misma idea con tres.
        orden = [(0, 1, 2), (2, 1, 0)][ronda % 2]
        for cual in orden:
            t0 = time.perf_counter()
            if cual == 0:
                vis = [
                    raycast(grid, o, d, radii=radios, centers_xz=centros).cells for o, d in rayos
                ]
                rej.append((time.perf_counter() - t0) * 1e6 / RAYOS)
                cells.extend(vis)
            elif cual == 1:
                for o, d in rayos:
                    raycast_brute_force(o, d, radii=radios, centers_xz=centros)
                bru.append((time.perf_counter() - t0) * 1e6 / RAYOS)
            else:
                # **R-c.** El camino que el motor usa de verdad, y el que este
                # banco no medía: la tabla del «114,2×» salía de un script
                # suelto que ya no existe.
                raycast_many(grid, lo, ld, radii=radios, centers_xz=centros)
                nat.append((time.perf_counter() - t0) * 1e6 / RAYOS)

    p_rej = statistics.median(rej)
    p_bru = statistics.median(bru)
    p_nat = statistics.median(nat)
    return {
        "escena": etiqueta,
        "entidades": n,
        "rayos": RAYOS,
        "rondas": RONDAS,
        "nativo_us_por_rayo": round(p_nat, 4),
        "rejilla_python_us_por_rayo": round(p_rej, 3),
        "fuerza_bruta_us_por_rayo": round(p_bru, 3),
        "cociente_python_entre_nativo": round(p_rej / p_nat, 1),
        "cociente_bruta_entre_rejilla": round(p_bru / p_rej, 2),
        "celdas_abiertas_p50": statistics.median(cells),
        "celdas_abiertas_max": max(cells),
        "celdas_de_la_rejilla": grid.n_cells,
        # La dispersión de los TRES, no de dos: publicar un cociente sin la
        # banda del denominador es lo que hizo irreproducible al 114,2×.
        "dispersion_nativo_min_max_us": [round(min(nat), 4), round(max(nat), 4)],
        "dispersion_rejilla_min_max_us": [round(min(rej), 3), round(max(rej), 3)],
        "dispersion_bruta_min_max_us": [round(min(bru), 3), round(max(bru), 3)],
    }


def _heterogenea(n: int) -> dict:
    return _medir(n, radios=_heterogeneos(n), etiqueta="una roca r=40 entre guijarros r=0,5")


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
        "escalas": [_medir(n) for n in escalas]
        + [_heterogenea(n) for n in escalas[:1] + escalas[-1:]],
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
