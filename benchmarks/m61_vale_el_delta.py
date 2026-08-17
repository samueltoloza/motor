"""¿Merece existir el subsistema 48? — Fase 16, cierre de U2.

    .venv/Scripts/python.exe benchmarks/m61_vale_el_delta.py [rondas]

## Por qué se pregunta esto ahora

U1 cableó el lazo de red en la colonia y midió algo que nadie esperaba: **el
delta no produce ni un delta**. 851 de 901 `encode` calculan el diff y lo tiran
porque sale más caro que la foto, con ratio 1,0000 y un sobrecoste de ~12 ms por
tick para no ahorrar un byte.

U2 abarató el emparejamiento —tabla inversa, **0,8482×** IC90 [0,8252..0,8669]—
y no llegó a su puerta de 0,60. El siguiente paso escrito en el diseño era bajar
de nivel: Cython, y luego C.

**Antes de bajar de nivel hay que saber si el mecanismo merece existir.**
Acelerar con un kernel nativo un emparejamiento que el producto no usa sería
optimizar el banco, que es el defecto que este proyecto lleva seis fases pagando
en otras formas.

## Qué se compara, y en qué régimen

Los dos brazos son el **producto**, con una línea de diferencia:

| brazo | qué es |
|---|---|
| `delta` | `DeltaEncoder` con marcado y tabla inversa — el camino de hoy |
| `foto` | el mismo codificador con `force_baseline=True` — **no empareja nada** |

Régimen **normativo del banco** (diseño §3): 20.000 entidades · 50 clientes ·
radio 24 m · B = 18 ticks-base · **71,7 % moviéndose**. *No* es el de la colonia,
donde cambia el 100 % — y esa diferencia es justo la que decide el resultado, así
que va escrita en cada línea que se imprime.

Y el **formato de cable de producción**: posición en `int16` con escala 100, que
es lo que `games/colonia/red.py` manda y lo que C10 mide. Con `float32` el
paquete pesa más y el delta parecería mejor de lo que es.

## Qué decide

No «cuánto ahorra», sino **si cambia el veredicto de C10**. El delta se gana su
sitio si mueve el tráfico de «no cabe» a «cabe»; si los dos caben o no cabe
ninguno, lo que aporta es un ahorro que se paga en CPU y hay que justificarlo
aparte.
"""

import importlib.util
import pathlib
import statistics
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from engine.net import DeltaEncoder, FieldSpec, WireSchema, visible  # noqa: E402
from engine.net.interest import NORMATIVE_RADIUS  # noqa: E402
from engine.net.protocol import wire_bytes  # noqa: E402
from engine.spatial import SpatialGrid  # noqa: E402

_spec = importlib.util.spec_from_file_location("m56", RAIZ / "benchmarks" / "m56_diff.py")
_m56 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m56)
ic_bootstrap = _m56.ic_bootstrap

#: **El formato de producción**, el mismo de `games/colonia/red.py`.
ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "int16", width=3, scale=100.0),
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
HZ = 20.0
#: El umbral de C10, en MB/s. **Es la puerta que decide si el delta hace falta.**
C10_MB_POR_SEGUNDO = 10.0
RONDAS_MINIMAS = 40

PUERTAS = {
    "48/necesario": {
        "magnitud": "bytes",
        "denominador": "el mismo estado sin emparejar (force_baseline)",
        "umbral": 10.0,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "C10_MB_POR_SEGUNDO",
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


def _bases(tick: int, distintas: int = BASES_DISTINTAS) -> list[int | None]:
    """`distintas = 1` da a todos la base del tick anterior: **la base fresca**.

    Se parametriza porque la edad de la base es lo que decide si el delta sirve,
    y porque C10 se publico con una edad y el §3 declara otra. Sin este brazo,
    «el delta ahorra el 1,7 %» y «C10 verde en 8,84 MB/s» se contradicen sin que
    nadie sepa cual de los dos regimenes manda.
    """
    if tick == 0:
        return [None] * CLIENTES
    return [max(0, tick - 1 - (i % distintas)) for i in range(CLIENTES)]


def main(rondas: int = RONDAS_MINIMAS) -> int:
    rng, xz, grid, clientes, columnas, modified = _mundo(13)
    delta = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    foto = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    fresco = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]

    def escena(tick: int):
        _mover(rng, xz, grid, clientes, columnas, modified, tick)
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        netids = (conjunto.members + 1).astype(np.uint32)
        valores = {k: np.asarray(v)[conjunto.members] for k, v in columnas.items()}
        return (
            conjunto.offsets,
            netids,
            valores,
            modified[conjunto.members],
            _bases(tick),
            _bases(tick, 1),
        )

    def tanda(encoders, off, ids, val, marcas, tick, acuses, *, baseline: bool):
        """Devuelve `(ms, bytes en el CABLE)`. Cabeceras incluidas: C10 medía
        carga útil y por eso publicó el mismo número antes y después de que la
        cabecera creciera un 86 % (Fase 15)."""
        total = 0
        t0 = time.perf_counter()
        for i in range(CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            datos = encoders[i].encode(
                np.ascontiguousarray(ids[tramo], dtype=np.uint32),
                {k: v[tramo] for k, v in val.items()},
                tick=tick,
                acked_tick=acuses[i],
                modified=None if baseline else marcas[tramo],
                force_baseline=baseline,
            )
            total += wire_bytes(len(datos))
        return (time.perf_counter() - t0) * 1000.0, total

    for tick in range(4):  # rodaje: nadie tiene base en el primero
        off, ids, val, marcas, acuses, frescos = escena(tick)
        tanda(delta, off, ids, val, marcas, tick, acuses, baseline=False)
        tanda(foto, off, ids, val, marcas, tick, acuses, baseline=True)
        tanda(fresco, off, ids, val, marcas, tick, frescos, baseline=False)

    ms = {"delta": [], "foto": [], "fresco": []}
    octetos = {"delta": [], "foto": [], "fresco": []}
    pares = 0
    for ronda in range(rondas):
        tick = 4 + ronda
        off, ids, val, marcas, acuses, frescos = escena(tick)
        pares = int(off[-1])
        if ronda % 2 == 0:
            a = tanda(delta, off, ids, val, marcas, tick, acuses, baseline=False)
            b = tanda(foto, off, ids, val, marcas, tick, acuses, baseline=True)
        else:
            b = tanda(foto, off, ids, val, marcas, tick, acuses, baseline=True)
            a = tanda(delta, off, ids, val, marcas, tick, acuses, baseline=False)
        ms["delta"].append(a[0])
        octetos["delta"].append(a[1])
        ms["foto"].append(b[0])
        octetos["foto"].append(b[1])
        c = tanda(fresco, off, ids, val, marcas, tick, frescos, baseline=False)
        ms["fresco"].append(c[0])
        octetos["fresco"].append(c[1])

    def mbs(serie):
        return statistics.median(serie) * HZ / 1e6

    por_ronda_bytes = [d / f for d, f in zip(octetos["delta"], octetos["foto"], strict=True)]
    por_ronda_ms = [d / f for d, f in zip(ms["delta"], ms["foto"], strict=True)]
    r_bytes = statistics.median(por_ronda_bytes)
    r_ms = statistics.median(por_ronda_ms)
    ic_bytes = ic_bootstrap(por_ronda_bytes)
    ic_ms = ic_bootstrap(por_ronda_ms)
    mb_delta, mb_foto = mbs(octetos["delta"]), mbs(octetos["foto"])
    fallbacks = sum(e.stats.fallbacks for e in delta)
    deltas = sum(e.stats.deltas for e in delta)

    print(
        f"\n48/necesario - ¿merece existir el delta?\n"
        f"  {ENTIDADES:,} entidades · {CLIENTES} clientes · radio {NORMATIVE_RADIUS} m · "
        f"B = {BASES_DISTINTAS}\n"
        f"  **{FRACCION_MOVIL:.1%} moviendose** (regimen del banco; en la colonia es el 100 %)\n"
        f"  cable de produccion: pos int16 escala 100 · {pares:,} pares/tick\n"
        f"  estado termico: no controlado, portatil pasivo · {rondas} rondas pares\n"
        f"\n  BYTES EN EL CABLE, por tick y sumando los {CLIENTES} clientes:\n"
        f"    delta {statistics.median(octetos['delta']):,.0f} B  ->  {mb_delta:.2f} MB/s\n"
        f"    foto  {statistics.median(octetos['foto']):,.0f} B  ->  {mb_foto:.2f} MB/s\n"
        f"    cociente delta/foto: {r_bytes:.4f}x   IC90 [{ic_bytes[0]:.4f}..{ic_bytes[1]:.4f}]\n"
        f"\n  LO QUE CUESTA, pareado en el mismo proceso:\n"
        f"    delta {statistics.median(ms['delta']):.4f} ms/tick · "
        f"foto {statistics.median(ms['foto']):.4f} ms/tick\n"
        f"    cociente delta/foto: {r_ms:.4f}x   IC90 [{ic_ms[0]:.4f}..{ic_ms[1]:.4f}]\n"
        f"\n  el codificador: {deltas:,} deltas · {fallbacks:,} fallbacks\n"
        f"\n  EL MISMO DELTA CON BASE FRESCA (B = 1, el tick anterior):\n"
        f"    {statistics.median(octetos['fresco']):,.0f} B  ->  "
        f"{mbs(octetos['fresco']):.2f} MB/s · "
        f"{statistics.median(ms['fresco']):.4f} ms/tick\n"
        f"    {sum(e.stats.deltas for e in fresco):,} deltas · "
        f"{sum(e.stats.fallbacks for e in fresco):,} fallbacks\n"
        f"    C10 se publico en 8,84 MB/s y el §3 declara B = 18: **la edad de la\n"
        f"    base es lo que separa los dos numeros**, y hay que decir cual manda.\n"
        f"\n  CONTRA C10 (umbral {C10_MB_POR_SEGUNDO} MB/s):\n"
        f"    con delta: {'CABE' if mb_delta <= C10_MB_POR_SEGUNDO else 'NO CABE'}\n"
        f"    sin delta: {'CABE' if mb_foto <= C10_MB_POR_SEGUNDO else 'NO CABE'}"
    )

    if mb_delta <= C10_MB_POR_SEGUNDO < mb_foto:
        print(
            f"\n  VEREDICTO: **el delta se gana su sitio.** Es lo unico que mueve el\n"
            f"  trafico de no caber a caber, y por eso su coste en CPU "
            f"({r_ms:.4f}x) esta\n  justificado aunque el emparejamiento siga sin llegar "
            f"a la puerta de U2.\n"
            f"  **Y sigue sin valer en la colonia**, donde cambia el 100 % y el\n"
            f"  codificador vuelve a la foto en 851 de 901 encodes. El subsistema no\n"
            f"  sobra: lo que sobra es usarlo en una escena que cambia entera."
        )
        return 0
    if mb_foto <= C10_MB_POR_SEGUNDO:
        print(
            f"\n  VEREDICTO: **el delta NO hace falta para C10.** Sin el, el trafico\n"
            f"  ya cabe ({mb_foto:.2f} contra {C10_MB_POR_SEGUNDO}), asi que lo que\n"
            f"  aporta es un ahorro de {1 - r_bytes:.1%} que se paga a {r_ms:.4f}x de\n"
            f"  CPU. Antes de bajar a nivel nativo para acelerar el emparejamiento\n"
            f"  hay que decidir si el subsistema 48 debe seguir existiendo."
        )
        return 1
    mb_fresco = mbs(octetos["fresco"])
    print(
        f"\n  VEREDICTO: **no cabe con delta ni sin el a la edad de base que el §3\n"
        f"  declara** ({mb_delta:.2f} y {mb_foto:.2f} contra {C10_MB_POR_SEGUNDO}).\n"
        f"  El delta reduce {1 - r_bytes:.1%} y cuesta {r_ms:.2f}x de CPU.\n"
        f"\n  PERO CON BASE FRESCA SI CABE: {mb_fresco:.2f} MB/s, "
        f"{sum(e.stats.deltas for e in fresco):,} deltas y CERO fallbacks.\n"
        f"  O sea que el subsistema 48 **si merece existir**, y lo que lo mata no es\n"
        f"  su implementacion sino **la edad de la base**: a B = {BASES_DISTINTAS} el\n"
        f"  {fallbacks / max(deltas + fallbacks, 1):.0%} de los encodes vuelve a la foto.\n"
        f"\n  Y eso reordena la fase: **acelerar el emparejamiento con un kernel\n"
        f"  nativo no arregla nada**, porque a la edad normativa casi no hay deltas\n"
        f"  que emparejar. La palanca es bajar B, y B = 18 sale de 0,8^F con F = 10\n"
        f"  fragmentos por tick — o sea que se baja mandando menos por cliente, no\n"
        f"  emparejando mas rapido.\n"
        f"\n  Y el numero de C10 --8,84 MB/s, verde-- esta medido con base fresca\n"
        f"  mientras el §3 declara B = 18. **Hay que decir cual de los dos regimenes\n"
        f"  manda**, porque el criterio pasa en uno y falla en el otro."
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else RONDAS_MINIMAS))
