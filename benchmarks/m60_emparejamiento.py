"""Subsistema U2 de la Fase 16 — el emparejamiento. Aquí viven **P4 y P5**.

    .venv/Scripts/python.exe benchmarks/m60_emparejamiento.py [rondas]

## Qué se compara, y contra qué exactamente

> **P4 mide `_diff` CON MARCADO del subsistema 56, pareado, mismo tick, mismo
> conjunto de entidades, contra el mismo `_diff` con el emparejamiento nuevo.**

El denominador va escrito porque el diseño v1 no lo definía y **las dos lecturas
daban veredictos opuestos**: contra el diff *por columnas* el marcado ya vale
0,6640× de regalo; contra el diff *con marcado* el suelo está en 0,6136–0,7441.
Difieren **1,51×** sobre el mismo trabajo, así que sin nombrarlo P4 se aprueba
refacturando la victoria de otro subsistema.

## De dónde sale la puerta de 0,60

De la ablación, no de la ambición. Con `searchsorted` costando **cero** el diff
solo baja a 0,6136 / 0,6941 / 0,7441; con `argsort` *y* `searchsorted` regalados,
a 0,3839 / 0,3622 / 0,3462. El 0,50 del diseño v1 exigía borrar **≥ 77 %** del
emparejamiento entero: estaba **por debajo del suelo del mecanismo**, que es el
mismo error que el panel de la Fase 15 corrigió en N2a subiendo el umbral de 0,35
a 0,60.

## Tres ramas, no dos

El v1 solo contemplaba ≤ 0,50 y > 0,50, y trataba el sin veredicto como un «>»
implícito. **SIN VEREDICTO no es no superado: es que no se pudo medir**, y con
este banco pasa de verdad — el veredicto del de N2a cambió en **2 de 8 corridas
del mismo commit**, con zona ciega medida en [0,45..0,55].

Por eso el mínimo son **40 rondas**: la semianchura del IC es 0,0233 a 40 y
0,1539 a 4. Con cuatro rondas P4 no puede arbitrar nunca.

## Se cronometra `_diff`, no `encode`

En la corrida del panel el **55,4 %** de las llamadas a `encode` empaquetaban dos
veces (438 baselines, 262 deltas, 388 fallbacks), trabajo idéntico en los dos
brazos que diluye cualquier cociente hacia 1,0.
"""

import importlib.util
import json
import pathlib
import statistics
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from engine.net import DeltaEncoder, FieldSpec, WireSchema, visible  # noqa: E402
from engine.net.interest import NORMATIVE_RADIUS  # noqa: E402
from engine.spatial import SpatialGrid  # noqa: E402

_spec = importlib.util.spec_from_file_location("m56", RAIZ / "benchmarks" / "m56_diff.py")
_m56 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m56)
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
#: **De la ablación.** Ver la cabecera. El 0,50 del diseño v1 estaba por debajo
#: del suelo de lo que el mecanismo puede quitar.
UMBRAL = 0.60
#: Mínimo para que el IC pueda arbitrar. Ver la cabecera.
RONDAS_MINIMAS = 40

PUERTAS = {
    "P4/emparejamiento": {
        "magnitud": "tiempo",
        "denominador": "el mismo _diff CON MARCADO, emparejando por ordenacion",
        "umbral": 0.60,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "UMBRAL",
    },
    "P5/oraculo": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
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


def main(rondas: int = RONDAS_MINIMAS) -> int:
    rng, xz, grid, clientes, columnas, modified = _mundo(13)
    tabla = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    orden = [DeltaEncoder(ESQUEMA, pairing="sort") for _ in range(CLIENTES)]
    control = [DeltaEncoder(ESQUEMA, pairing="sort") for _ in range(CLIENTES)]
    #: El brazo del denominador AMBIGUO: ordenacion y comparando COLUMNAS, o sea
    #: sin el subsistema 56. Esta aqui para publicar las dos lecturas juntas y
    #: que se vea cuanta de la victoria es de quien.
    columnas_arm = [DeltaEncoder(ESQUEMA, pairing="sort") for _ in range(CLIENTES)]

    def escena(tick: int):
        _mover(rng, xz, grid, clientes, columnas, modified, tick)
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        netids = (conjunto.members + 1).astype(np.uint32)
        valores = {k: np.asarray(v)[conjunto.members] for k, v in columnas.items()}
        return conjunto.offsets, netids, valores, modified[conjunto.members], _bases(tick)

    def tanda(encoders, off, ids, val, marcas, tick, acuses) -> float:
        """**Cronometra `_diff`, no `encode`.** Ver la cabecera."""
        t0 = time.perf_counter()
        for i in range(CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            enc = encoders[i]
            base = None if acuses[i] is None else enc._pending.get(int(acuses[i]))
            if base is None:
                continue
            enc._diff(
                base,
                np.ascontiguousarray(ids[tramo], dtype=np.uint32),
                {k: v[tramo] for k, v in val.items()},
                None if marcas is None else marcas[tramo],
                acuses[i],
            )
        return (time.perf_counter() - t0) * 1000.0

    def alimentar(encoders, off, ids, val, marcas, tick, acuses):
        """Mantiene vivas las fotos que `_diff` necesita de base."""
        salida = []
        for i in range(CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            salida.append(
                encoders[i].encode(
                    np.ascontiguousarray(ids[tramo], dtype=np.uint32),
                    {k: v[tramo] for k, v in val.items()},
                    tick=tick,
                    acked_tick=acuses[i],
                    modified=marcas[tramo],
                )
            )
        return salida

    # -- P5: los mismos bytes, antes de cronometrar nada --------------------
    distintos = 0
    deltas = 0
    for tick in range(8):
        off, ids, val, marcas, acuses = escena(tick)
        a = alimentar(tabla, off, ids, val, marcas, tick, acuses)
        b = alimentar(orden, off, ids, val, marcas, tick, acuses)
        alimentar(control, off, ids, val, marcas, tick, acuses)
        distintos += sum(1 for x, y in zip(a, b, strict=True) if x != y)
    deltas = sum(e.stats.deltas for e in tabla)
    fotos = sum(e.stats.baselines for e in tabla)
    print(
        f"P5/oraculo: {distintos} paquetes distintos de {8 * CLIENTES}\n"
        f"  de esos paquetes, {deltas} son DELTA y {fotos} foto completa "
        f"— sin este recuento la igualdad puede cubrir el camino que no importa"
    )
    if distintos:
        print("  -> los dos emparejamientos NO producen lo mismo. El cociente no vale.")
        return 1
    if deltas == 0:
        print("  -> 0 deltas: la igualdad no ha ejercitado el camino que P5 juzga.")
        return 1

    # -- P4: el cociente ----------------------------------------------------
    medidas = {"tabla": [], "orden": [], "control": [], "columnas": []}
    pares = 0
    for ronda in range(rondas):
        tick = 8 + ronda
        off, ids, val, marcas, acuses = escena(tick)
        pares = int(off[-1])
        if ronda % 2 == 0:
            medidas["orden"].append(tanda(orden, off, ids, val, marcas, tick, acuses))
            medidas["tabla"].append(tanda(tabla, off, ids, val, marcas, tick, acuses))
        else:
            medidas["tabla"].append(tanda(tabla, off, ids, val, marcas, tick, acuses))
            medidas["orden"].append(tanda(orden, off, ids, val, marcas, tick, acuses))
        medidas["control"].append(tanda(control, off, ids, val, marcas, tick, acuses))
        medidas["columnas"].append(tanda(columnas_arm, off, ids, val, None, tick, acuses))
        for enc in (tabla, orden, control, columnas_arm):
            alimentar(enc, off, ids, val, marcas, tick, acuses)

    por_ronda = [t / o for t, o in zip(medidas["tabla"], medidas["orden"], strict=True)]
    contra_columnas = [t / c for t, c in zip(medidas["tabla"], medidas["columnas"], strict=True)]
    nulos = [c / o for c, o in zip(medidas["control"], medidas["orden"], strict=True)]
    cociente = statistics.median(por_ronda)
    banda = ic_bootstrap(por_ronda)
    print(
        f"\nP4 - emparejamiento por TABLA INVERSA contra ORDENACION\n"
        f"  {ENTIDADES:,} entidades · {CLIENTES} clientes · radio {NORMATIVE_RADIUS} m\n"
        f"  B = {BASES_DISTINTAS} ticks-base · {FRACCION_MOVIL:.1%} moviendose · "
        f"{pares:,} pares/tick\n"
        f"  estado termico: no controlado, portatil pasivo\n"
        f"  ORDENACION (denominador): {statistics.median(medidas['orden']):.4f} ms "
        f"[{min(medidas['orden']):.4f}..{max(medidas['orden']):.4f}]\n"
        f"  TABLA INVERSA:            {statistics.median(medidas['tabla']):.4f} ms "
        f"[{min(medidas['tabla']):.4f}..{max(medidas['tabla']):.4f}]\n"
        f"  cociente: {cociente:.4f}x   (umbral {UMBRAL})\n"
        f"  CONTROL NULO (ordenacion contra si misma): {statistics.median(nulos):.4f}x\n"
        f"  IC90 bootstrap de la mediana pareada [{banda[0]:.4f} .. {banda[1]:.4f}]  "
        f"(anchura {banda[1] - banda[0]:.4f}, {rondas} rondas)\n"
        f"  p10-p90 por ronda (dispersion, NO intervalo): "
        f"[{statistics.quantiles(por_ronda, n=10)[0]:.4f} .. "
        f"{statistics.quantiles(por_ronda, n=10)[-1]:.4f}]\n"
        f"\n  LAS DOS LECTURAS, juntas, que es lo que el panel pidio nombrar:\n"
        f"    contra el diff CON MARCADO (el denominador de P4): {cociente:.4f}x\n"
        f"    contra el diff POR COLUMNAS (sin el 56):           "
        f"{statistics.median(contra_columnas):.4f}x\n"
        f"    difieren {cociente / max(statistics.median(contra_columnas), 1e-9):.4f}x "
        f"sobre el MISMO trabajo.\n"
        f"    La segunda se apunta la victoria del 56, que ya estaba pagada."
    )
    # **El estado y el codigo de salida** (Fase 17, P3). Este banco devolvia 0 en
    # las TRES ramas --incluida la que imprime «NO SUPERADO»--, y la regla la
    # habia declarado normativa la fase anterior: el panel de la 17 lo midio y lo
    # llamo por su nombre. Un banco que sale con 0 sin aprobar dice que aprobo a
    # cualquiera que mire el codigo de salida en vez de leerle la prosa.
    if rondas < RONDAS_MINIMAS:
        estado = "SIN VEREDICTO"
        print(
            f"\n  P4: SIN VEREDICTO — {rondas} rondas. Con menos de "
            f"{RONDAS_MINIMAS} la semianchura del IC es mayor que la distancia al "
            f"umbral y el criterio no puede arbitrar."
        )
    elif banda[0] < UMBRAL < banda[1]:
        estado = "SIN VEREDICTO"
        print(
            "\n  P4: **SIN VEREDICTO** — el IC cruza el umbral.\n"
            "  Y eso NO es «no superado»: es que no se pudo medir."
        )
    else:
        estado = "SUPERADO" if cociente <= UMBRAL else "NO SUPERADO"
        print(f"\n  P4: {estado}")
    # JSON en la ultima linea, para que el expediente de U2 lo RECOJA en vez de
    # copiarlo de un informe -- que es el mutante `p8-numero-copiado`.
    print(
        json.dumps(
            {
                "bench": "m60_emparejamiento",
                "rondas": rondas,
                "cociente": round(cociente, 4),
                "ic90": [round(banda[0], 4), round(banda[1], 4)],
                "umbral": UMBRAL,
                "control_nulo": round(statistics.median(nulos), 4),
                "contra_columnas": round(statistics.median(contra_columnas), 4),
                "estado_termico": "no controlado; portatil pasivo",
                "estado": estado,
            }
        )
    )
    return 0 if estado == "SUPERADO" else 1
    print(f"\n  P4: {'SUPERADO' if cociente <= UMBRAL else 'NO SUPERADO'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else RONDAS_MINIMAS))
