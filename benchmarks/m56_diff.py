"""Subsistema 56 de la Fase 15 — **N2a**: el diff por par, con y sin marcado.

    .venv/Scripts/python.exe benchmarks/m56_diff.py [rondas]

## Qué se mide y contra qué

Cociente pareado intra-proceso `diff_con_marcado / diff_por_columnas`, alternando
muestra a muestra con inversión de orden y control nulo publicado, a los
parámetros normativos de la fase: 20.000 entidades · 50 clientes · radio 24 m ·
**B = 18 bases distintas** · **71,7 % moviéndose**.

**Umbral: 0,60**, y no el 0,35 que el diseño v1 pedía. El panel midió que el
suelo del emparejamiento gratis —o sea lo que quedaría si la comparación de
columnas costara cero— está en **0,45–0,60×**, porque `searchsorted` y `argsort`
siguen ahí. Un umbral por debajo del suelo no es exigente: es inejecutable.

## Por qué el reparto va en porcentajes

Los milisegundos derivan **1,57×** entre corridas de esta máquina; los
porcentajes del reparto reproducen a **±1,5 puntos**. Lo que decide la fase
siguiente es **qué partida queda arriba**, no cuántos milisegundos costaba la de
hoy.

## La tercera rama que el diseño v1 no tenía

Si el cociente sale **sin veredicto** —la banda cruza el umbral—, la conclusión
**no** es «hay que bajar a C». Es que no se pudo medir, y se dice.
"""

import statistics
import sys
import time

import numpy as np

from engine.net import DeltaEncoder, FieldSpec, WireSchema
from engine.net.interest import NORMATIVE_RADIUS, visible
from engine.spatial import SpatialGrid

ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "float32", width=3),
        FieldSpec("accion", "uint8"),
        FieldSpec("fatiga", "float16"),
        FieldSpec("carga", "float16"),
        FieldSpec("objetivo", "uint32"),
    ]
)

ENTIDADES = 20_000
CLIENTES = 50
LADO, CELDA = 240.0, 12.0
FRACCION_MOVIL = 0.717
BASES_DISTINTAS = 18
UMBRAL = 0.60


def _mundo(seed: int):
    rng = np.random.default_rng(seed)
    xz = rng.uniform(0.0, LADO, (ENTIDADES, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
    grid.rebuild(xz)
    clientes = rng.uniform(0.0, LADO, (CLIENTES, 2)).astype(np.float32)
    columnas = {
        "pos": np.zeros((ENTIDADES, 3), np.float32),
        "accion": rng.integers(0, 4, ENTIDADES, dtype=np.uint8),
        "fatiga": rng.random(ENTIDADES, dtype=np.float32).astype(np.float16),
        "carga": rng.random(ENTIDADES, dtype=np.float32).astype(np.float16),
        "objetivo": rng.integers(0, 10_000, ENTIDADES, dtype=np.uint32),
    }
    columnas["pos"][:, :2] = xz
    modified = np.full(ENTIDADES, -1, dtype=np.int64)
    return rng, xz, grid, clientes, columnas, modified


def _mover(rng, xz, grid, clientes, columnas, modified, tick: int) -> None:
    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    quienes = rng.choice(ENTIDADES, cuantos, replace=False)
    xz[quienes] += rng.normal(0.0, 0.6, (cuantos, 2)).astype(np.float32)
    np.clip(xz, 0.0, LADO, out=xz)
    columnas["pos"][:, :2] = xz
    modified[quienes] = tick  # **quien muta, marca**
    grid.rebuild(xz)
    clientes += rng.normal(0.0, 0.8, clientes.shape).astype(np.float32)
    np.clip(clientes, 0.0, LADO, out=clientes)


def _bases(tick: int) -> list[int | None]:
    if tick == 0:
        return [None] * CLIENTES
    return [max(0, tick - 1 - (i % BASES_DISTINTAS)) for i in range(CLIENTES)]


def main(rondas: int = 12) -> int:
    rng, xz, grid, clientes, columnas, modified = _mundo(13)
    por_columnas = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    con_marcado = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    control = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]

    def tanda(encoders, offsets, netids, valores, marcas, tick, acuses) -> float:
        t0 = time.perf_counter()
        for i in range(CLIENTES):
            tramo = slice(int(offsets[i]), int(offsets[i + 1]))
            encoders[i].encode(
                netids[tramo],
                {k: v[tramo] for k, v in valores.items()},
                tick=tick,
                acked_tick=acuses[i],
                modified=None if marcas is None else marcas[tramo],
            )
        return (time.perf_counter() - t0) * 1000.0

    def escena(tick: int):
        _mover(rng, xz, grid, clientes, columnas, modified, tick)
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        netids = (conjunto.members + 1).astype(np.uint32)
        valores = {k: np.asarray(v)[conjunto.members] for k, v in columnas.items()}
        return conjunto.offsets, netids, valores, modified[conjunto.members], _bases(tick)

    # Rodaje: los tres brazos necesitan base antes de cronometrar nada.
    for tick in range(3):
        off, ids, val, marcas, acuses = escena(tick)
        tanda(por_columnas, off, ids, val, None, tick, acuses)
        tanda(con_marcado, off, ids, val, marcas, tick, acuses)
        tanda(control, off, ids, val, None, tick, acuses)

    medidas = {"columnas": [], "marcado": [], "control": []}
    pares = 0
    for ronda in range(rondas):
        tick = 3 + ronda
        off, ids, val, marcas, acuses = escena(tick)
        pares = int(off[-1])
        # Orden invertido intra-par (Constitución §4.2).
        if ronda % 2 == 0:
            medidas["columnas"].append(tanda(por_columnas, off, ids, val, None, tick, acuses))
            medidas["marcado"].append(tanda(con_marcado, off, ids, val, marcas, tick, acuses))
        else:
            medidas["marcado"].append(tanda(con_marcado, off, ids, val, marcas, tick, acuses))
            medidas["columnas"].append(tanda(por_columnas, off, ids, val, None, tick, acuses))
        medidas["control"].append(tanda(control, off, ids, val, None, tick, acuses))

    p50 = {k: statistics.median(v) for k, v in medidas.items()}
    # **El estimador es la MEDIANA DE LOS COCIENTES POR RONDA**, no el cociente
    # de las medianas. Cada ronda mide sus dos brazos consecutivamente y con el
    # orden invertido, así que el cociente de la ronda ya cancela la deriva; el
    # cociente de las medianas no lo hace, y aquí los dos difieren (0,5557
    # contra 0,6190) porque la máquina se movió durante la corrida.
    por_ronda = [m / c for m, c in zip(medidas["marcado"], medidas["columnas"], strict=True)]
    nulos = [n / c for n, c in zip(medidas["control"], medidas["columnas"], strict=True)]
    cociente = statistics.median(por_ronda)
    nulo = statistics.median(nulos)
    # **La banda es la del ESTIMADOR PAREADO, no el min/max de dos series
    # sueltas.** El panel refutó un hallazgo por confundirlas: el rango por
    # ronda dispersa ±43,9 % y la mediana pareada ±7,8 %. Cada ronda tiene sus
    # dos brazos medidos consecutivamente y con el orden invertido, así que el
    # cociente de la ronda ya está pareado; lo que se publica es su dispersión.
    banda = (
        statistics.quantiles(por_ronda, n=10)[0],
        statistics.quantiles(por_ronda, n=10)[-1],
    )
    print(
        f"\nN2a - diff con marcado contra diff por columnas\n"
        f"  {ENTIDADES:,} entidades · {CLIENTES} clientes · radio {NORMATIVE_RADIUS} m\n"
        f"  B = {BASES_DISTINTAS} bases distintas · {FRACCION_MOVIL:.1%} moviendose · "
        f"{pares:,} pares/tick\n"
        f"  estado termico: no controlado, portatil pasivo\n"
        f"  POR COLUMNAS: {p50['columnas']:.4f} ms "
        f"[{min(medidas['columnas']):.4f}..{max(medidas['columnas']):.4f}]\n"
        f"  CON MARCADO:  {p50['marcado']:.4f} ms "
        f"[{min(medidas['marcado']):.4f}..{max(medidas['marcado']):.4f}]\n"
        f"  cociente: {cociente:.4f}x   (umbral {UMBRAL})\n"
        f"  CONTROL NULO (columnas contra columnas): {nulo:.4f}x\n"
        f"  cociente de las medianas (informativo): "
        f"{p50['marcado'] / p50['columnas']:.4f}x\n"
        f"  banda p10-p90 del estimador [{banda[0]:.4f} .. {banda[1]:.4f}] · "
        f"cv {statistics.pstdev(por_ronda) / statistics.fmean(por_ronda):.1%}"
    )
    if banda[0] < UMBRAL < banda[1]:
        print("\n  N2a: **SIN VEREDICTO** — la banda cruza el umbral.")
        print("  Y la conclusion NO es «hay que bajar a C»: es que no se pudo medir.")
        return 0
    print(f"\n  N2a: {'SUPERADO' if cociente <= UMBRAL else 'NO SUPERADO'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 12))
