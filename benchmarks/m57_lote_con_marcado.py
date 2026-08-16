"""Subsistema 57 de la Fase 15 — el lote, reabierto con el marcado del 56.

    .venv/Scripts/python.exe benchmarks/m57_lote_con_marcado.py [rondas]

## Por qué se reabre

La Fase 14 midió el lote y **no lo entregó**: su puerta era `lote / bucle ≤ 0,25`
y salió **0,67–0,85×**. La razón estaba en el desglose — el **73 %** del coste era
el diff, y agrupar llamadas no lo tocaba.

El 56 quitó la comparación de columnas, que era el 59–60 % de ese diff. Con el
diff más barato, el residuo por cliente pesa relativamente más y **el lote vuelve
a ser candidato con la misma puerta que lo suspendió**.

## Los dos brazos llevan marcado, y eso no es un detalle

Si el lote se midiera sin `modified_tick` contra un bucle que sí lo tiene, esto
compararía **dos productos distintos** — el error que la Fase 14 evitó con N1 y
que aquí habría sido fácil cometer. Los dos brazos lo llevan, y la igualdad byte
a byte se comprueba antes de cronometrar nada.

## La hipótesis propia de este subsistema

El panel mató el ataque «ordenar la foto al guardarla» midiendo que en el **bucle
por cliente** es neutro: 50 fotos y 50 diffs, **1:1**, neto ~0,98×. Pero en el
lote no es 1:1 — con **B = 18** hay dieciocho grupos que comparten base, así que
lo que en el bucle se ordena una vez por diff, aquí se ordenaría una vez por
**grupo**. El ataque está muerto para el bucle y podía estar vivo para el lote.

Este banco publica **cuántos `argsort` hace cada brazo**, que es el número que
decide si esa hipótesis vale algo.
"""

import importlib.util
import pathlib
import statistics
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from engine.net import DeltaEncoder, FieldSpec, WireSchema  # noqa: E402
from engine.net.interest import NORMATIVE_RADIUS, visible  # noqa: E402
from engine.spatial import SpatialGrid  # noqa: E402

# El lote vive en el banco de la Fase 14, que **no es producción**: se importa de
# ahí a propósito, para medir exactamente el código que aquella fase dejó
# verificado byte a byte y no una copia.
_spec = importlib.util.spec_from_file_location("m52b", RAIZ / "benchmarks" / "m52b_lote.py")
_m52b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m52b)
BatchEncoder = _m52b.BatchEncoder

# El estadístico vive en el banco de N2a y se importa: dos implementaciones del
# mismo intervalo es cómo se acaban teniendo dos veredictos.
_spec56 = importlib.util.spec_from_file_location("m56", RAIZ / "benchmarks" / "m56_diff.py")
_m56 = importlib.util.module_from_spec(_spec56)
_spec56.loader.exec_module(_m56)
ic_bootstrap = _m56.ic_bootstrap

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
#: La misma puerta que suspendió en la Fase 14. No se mueve.
UMBRAL = 0.25

#: Lo que este banco compara (N1). Ver `benchmarks/m56_diff.py`.
PUERTAS = {
    "57/lote": {
        "magnitud": "tiempo",
        "denominador": "el bucle por cliente con marcado, pareado",
        "umbral": 0.25,  # literal: ver `m56_diff.PUERTAS`
        "constante": "UMBRAL",
    }
}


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
    return rng, xz, grid, clientes, columnas, np.full(ENTIDADES, -1, dtype=np.int64)


def _mover(rng, xz, grid, clientes, columnas, modified, tick: int) -> None:
    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    quienes = rng.choice(ENTIDADES, cuantos, replace=False)
    xz[quienes] += rng.normal(0.0, 0.6, (cuantos, 2)).astype(np.float32)
    np.clip(xz, 0.0, LADO, out=xz)
    columnas["pos"][:, :2] = xz
    modified[quienes] = tick
    grid.rebuild(xz)
    clientes += rng.normal(0.0, 0.8, clientes.shape).astype(np.float32)
    np.clip(clientes, 0.0, LADO, out=clientes)


def _bases(tick: int) -> list[int | None]:
    if tick == 0:
        return [None] * CLIENTES
    return [max(0, tick - 1 - (i % BASES_DISTINTAS)) for i in range(CLIENTES)]


def main(rondas: int = 16) -> int:
    rng, xz, grid, clientes, columnas, modified = _mundo(13)
    lote = BatchEncoder(ESQUEMA)
    sueltos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    control = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    claves = list(range(CLIENTES))
    argsorts = {"lote": 0, "bucle": 0}
    original = np.argsort

    def contando(destino):
        def envoltorio(*a, **k):
            argsorts[destino] += 1
            return original(*a, **k)

        return envoltorio

    def escena(tick: int):
        _mover(rng, xz, grid, clientes, columnas, modified, tick)
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        netids = (conjunto.members + 1).astype(np.uint32)
        valores = {k: np.asarray(v)[conjunto.members] for k, v in columnas.items()}
        return conjunto.offsets, netids, valores, modified[conjunto.members], _bases(tick)

    def por_lotes(off, ids, val, marcas, tick, acuses) -> float:
        t0 = time.perf_counter()
        lote.encode_all(claves, off, ids, val, tick=tick, acked_ticks=acuses, modified=marcas)
        return (time.perf_counter() - t0) * 1000.0

    def en_bucle(encoders, off, ids, val, marcas, tick, acuses) -> float:
        t0 = time.perf_counter()
        for i in range(CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            encoders[i].encode(
                ids[tramo],
                {k: v[tramo] for k, v in val.items()},
                tick=tick,
                acked_tick=acuses[i],
                modified=marcas[tramo],
            )
        return (time.perf_counter() - t0) * 1000.0

    # -- N1: los mismos bytes, antes de cronometrar nada -------------------
    verif_lote = BatchEncoder(ESQUEMA)
    verif_sueltos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    distintos = 0
    for tick in range(6):
        off, ids, val, marcas, acuses = escena(tick)
        del_lote = verif_lote.encode_all(
            claves, off, ids, val, tick=tick, acked_ticks=acuses, modified=marcas
        )
        for i in range(CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            del_bucle = verif_sueltos[i].encode(
                ids[tramo],
                {k: v[tramo] for k, v in val.items()},
                tick=tick,
                acked_tick=acuses[i],
                modified=marcas[tramo],
            )
            distintos += del_lote[i] != del_bucle
    print(f"N1 con marcado: {distintos} paquetes distintos de {6 * CLIENTES}")
    if distintos:
        print("  -> el lote y el bucle NO son el mismo codificador. El cociente no vale.")
        return 1

    # -- rodaje: los tres brazos necesitan LAS DIECIOCHO bases -------------
    #
    # **Y tienen que existir todas.** Con un rodaje corto solo existían 4 de las
    # 18, así que 38 de los 50 clientes mandaban foto completa y el diff —lo que
    # este banco mide— no llegaba a correr para ellos. El cociente salía de un
    # escenario que no ejercitaba B = 18.
    for tick in range(6, 6 + BASES_DISTINTAS + 4):
        off, ids, val, marcas, acuses = escena(tick)
        por_lotes(off, ids, val, marcas, tick, acuses)
        en_bucle(sueltos, off, ids, val, marcas, tick, acuses)
        en_bucle(control, off, ids, val, marcas, tick, acuses)

    # -- cuántos argsort hace cada brazo -----------------------------------
    #
    # **Después del rodaje, no antes.** El primer intento contó en un tick sin
    # base: los dos brazos mandaban foto completa, `_diff` no llegaba a correr y
    # el contador decía 0 y 0 — un número que parecía confirmar la hipótesis y
    # solo decía que el escenario no la ejercitaba.
    tick_cuenta = 6 + BASES_DISTINTAS + 4
    off, ids, val, marcas, acuses = escena(tick_cuenta)
    np.argsort = contando("lote")
    por_lotes(off, ids, val, marcas, tick_cuenta, acuses)
    np.argsort = contando("bucle")
    en_bucle(sueltos, off, ids, val, marcas, tick_cuenta, acuses)
    np.argsort = original

    medidas = {"lote": [], "bucle": [], "control": []}
    for ronda in range(rondas):
        tick = tick_cuenta + 1 + ronda
        off, ids, val, marcas, acuses = escena(tick)
        if ronda % 2 == 0:
            medidas["lote"].append(por_lotes(off, ids, val, marcas, tick, acuses))
            medidas["bucle"].append(en_bucle(sueltos, off, ids, val, marcas, tick, acuses))
        else:
            medidas["bucle"].append(en_bucle(sueltos, off, ids, val, marcas, tick, acuses))
            medidas["lote"].append(por_lotes(off, ids, val, marcas, tick, acuses))
        medidas["control"].append(en_bucle(control, off, ids, val, marcas, tick, acuses))

    por_ronda = [x / y for x, y in zip(medidas["lote"], medidas["bucle"], strict=True)]
    nulos = [x / y for x, y in zip(medidas["control"], medidas["bucle"], strict=True)]
    cociente = statistics.median(por_ronda)
    # **IC bootstrap de la mediana pareada, no el p10-p90.** Ver el porqué en
    # `m56_diff.ic_bootstrap`: el segundo es dispersión poblacional y no encoge
    # al medir más, así que un criterio que lo use no concluye nunca.
    banda = ic_bootstrap(por_ronda)
    print(
        f"\n57 - el lote reabierto, LOS DOS BRAZOS CON MARCADO\n"
        f"  {ENTIDADES:,} entidades · {CLIENTES} clientes · B = {BASES_DISTINTAS} · "
        f"{FRACCION_MOVIL:.1%} moviendose\n"
        f"  estado termico: no controlado, portatil pasivo\n"
        f"  BUCLE: {statistics.median(medidas['bucle']):.4f} ms · "
        f"LOTE: {statistics.median(medidas['lote']):.4f} ms\n"
        f"  cociente lote/bucle: {cociente:.4f}x   (umbral {UMBRAL}, el de la Fase 14)\n"
        f"  CONTROL NULO: {statistics.median(nulos):.4f}x\n"
        f"  IC90 bootstrap de la mediana pareada [{banda[0]:.4f} .. {banda[1]:.4f}]\n"
        f"  p10-p90 por ronda (dispersion, NO intervalo): "
        f"[{statistics.quantiles(por_ronda, n=10)[0]:.4f} .. "
        f"{statistics.quantiles(por_ronda, n=10)[-1]:.4f}] · "
        f"cv {statistics.pstdev(por_ronda) / statistics.fmean(por_ronda):.1%}\n"
        f"  argsort por tick: lote {argsorts['lote']} · bucle {argsorts['bucle']}"
        f"   <- la hipotesis del §57"
    )
    if banda[0] < UMBRAL < banda[1]:
        print("\n  57: SIN VEREDICTO — la banda cruza el umbral.")
    else:
        print(f"\n  57: {'SUPERADO' if cociente <= UMBRAL else 'NO SUPERADO'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 16))
