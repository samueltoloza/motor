"""¿Cuándo gana la tabla inversa? — Fase 16, U2 corregido.

    .venv/Scripts/python.exe benchmarks/m62_densidad_emparejamiento.py [rondas]

## Por qué existe

U2 entregó el emparejamiento por **tabla inversa densa** midiendo su cociente
aislado: **0,8482×** IC90 [0,8252..0,8669] sobre `_diff` con marcado. P6 midió
después lo que eso le hacía a C4 —el criterio que ese camino domina— y salió
**1,0917×** IC90 [1,0485..1,1263]: **un 9,2 % PEOR**, con el intervalo sin cruzar
1,0 en 40 rondas.

O sea: se optimizó el mecanismo y se empeoró el criterio. Es la misma forma que
esta fase lleva corrigiendo en otros sitios, cometida en el propio subsistema.

## La hipótesis, y este banco existe para no dejarla como hipótesis

La tabla se dimensiona al **mayor `NetId` de la base**, no al tamaño de la
rebanada. Un cliente ve ~600 entidades de 20.000, así que rellena y limpia
~20.000 posiciones para consultar 600. Donde el diff hace poco más —con marcado—
eso sale rentable; donde la comparación de columnas domina, es sobrecoste puro.

Si la hipótesis vale, lo que decide es la **densidad**:

    densidad = (mayor NetId de la base + 1) / entidades de la base

Con densidad 1 la tabla es perfecta; con densidad 30 rellena treinta posiciones
por cada una que consulta.

## Qué se mide

Los dos emparejamientos, pareados, en los **dos regímenes del producto**:

| régimen | qué hace el diff |
|---|---|
| `marcado` | compara enteros — el camino del subsistema 56 |
| `columnas` | compara las cinco columnas — el camino de C4 y del delta sin marcar |

La constante sale de aquí, no de la intuición.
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

#: Entidades por cliente. Es lo que el escenario normativo da: 28.190 pares
#: entre 50 clientes.
POR_CLIENTE = 563
#: Densidades barridas. **35 esta dentro a proposito**: es la del escenario
#: normativo (20.000/563 = 35,5) y la primera version la interpolaba entre 32 y
#: 64 en vez de medirla, que es lo mismo que no medirla.
DENSIDADES = (1, 2, 4, 8, 16, 32, 35, 64)
RONDAS = 24

PUERTAS = {
    "U2/densidad": {
        "magnitud": "tiempo",
        "denominador": "el mismo _diff emparejando por ordenacion",
        "umbral": 1.0,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "UMBRAL_EMPATE",
    }
}

#: Por debajo de este cociente la tabla gana de verdad; por encima, empata o
#: pierde. Se compara contra 1,0 porque lo que se busca es el **punto de corte**.
UMBRAL_EMPATE = 1.0


def _escena(densidad: int, seed: int = 5):
    rng = np.random.default_rng(seed)
    rango = POR_CLIENTE * densidad
    # **Los ids NO se ordenan**, y esa linea era el defecto del banco. El
    # conjunto de interes sale en orden de rejilla, no ascendente: ordenarlo aqui
    # le daba al brazo `argsort` su MEJOR CASO --la revision lo midio en 5,67 us
    # sobre un array ya ordenado contra 44,14 us en el orden del producto, el
    # 87 % del coste del denominador-- y por eso este banco decia que la tabla no
    # ganaba mientras P4 y P6, que miden el camino real, decian que si.
    ids = rng.choice(np.arange(1, rango + 1, dtype=np.uint32), POR_CLIENTE, replace=False)
    cols = {
        "pos": rng.uniform(-50.0, 50.0, (POR_CLIENTE, 3)).astype(np.float32),
        "accion": rng.integers(0, 4, POR_CLIENTE, dtype=np.uint8),
        "fatiga": rng.random(POR_CLIENTE, dtype=np.float32).astype(np.float16),
        "carga": rng.random(POR_CLIENTE, dtype=np.float32).astype(np.float16),
        "objetivo": rng.integers(0, 10_000, POR_CLIENTE, dtype=np.uint32),
    }
    marcas = np.full(POR_CLIENTE, -1, dtype=np.int64)
    marcas[: int(POR_CLIENTE * 0.717)] = 1
    return rng, ids, cols, marcas


def _preparar(pairing: str, densidad: int):
    """**El codificador y la base se montan UNA vez.**

    La revision adversarial midio que `_mide` construia un `DeltaEncoder` nuevo
    **por muestra**, asi que la reserva de `_inverse` --que solo paga el brazo de
    la tabla-- caia dentro del cronometro. El sesgo resulto despreciable
    --medido en -0,003, 40x menor y de signo contrario al que se temia-- pero el
    arnes estaba mal igual, y un cociente pareado con una reserva asimetrica
    dentro no es un cociente.
    """
    rng, ids, cols, marcas = _escena(densidad)
    enc = DeltaEncoder(ESQUEMA, pairing=pairing)
    enc.encode(ids, cols, tick=0, acked_tick=None)
    # Una llamada en seco para que la reserva del scratch quede fuera del
    # cronometro en los dos brazos.
    enc._diff(enc._pending[0], ids, cols, marcas, 0)
    return rng, ids, cols, marcas, enc, enc._pending[0]


def _mide(preparado, *, con_marcado: bool, rondas: int) -> list[float]:
    rng, ids, cols, marcas, enc, base = preparado
    muestras = []
    for _ in range(rondas):
        cols["pos"] += rng.normal(0.0, 0.01, cols["pos"].shape).astype(np.float32)
        t0 = time.perf_counter()
        for _ in range(20):  # 20 clientes por muestra: el bucle real es por cliente
            enc._diff(base, ids, cols, marcas if con_marcado else None, 0)
        muestras.append((time.perf_counter() - t0) * 1000.0)
    return muestras


def main(rondas: int = RONDAS) -> int:
    print(
        f"\nU2/densidad - cuando gana la tabla inversa\n"
        f"  {POR_CLIENTE} entidades por cliente · {rondas} rondas pares con inversion\n"
        f"  estado termico: no controlado, portatil pasivo\n"
        f"  el escenario normativo tiene densidad 20.000/{POR_CLIENTE} = "
        f"{20_000 / POR_CLIENTE:.1f}\n"
    )
    print(f"  {'densidad':>8} {'con marcado':>22} {'por columnas':>22}")
    corte_marcado = corte_columnas = None
    for densidad in DENSIDADES:
        fila = [f"  {densidad:>8}"]
        for con_marcado in (True, False):
            pt = _preparar("table", densidad)
            po = _preparar("sort", densidad)
            tabla, orden = [], []
            for ronda in range(rondas):
                if ronda % 2 == 0:
                    tabla += _mide(pt, con_marcado=con_marcado, rondas=1)
                    orden += _mide(po, con_marcado=con_marcado, rondas=1)
                else:
                    orden += _mide(po, con_marcado=con_marcado, rondas=1)
                    tabla += _mide(pt, con_marcado=con_marcado, rondas=1)
            por_ronda = [t / o for t, o in zip(tabla, orden, strict=True)]
            cociente = statistics.median(por_ronda)
            banda = ic_bootstrap(por_ronda)
            gana = banda[1] < UMBRAL_EMPATE
            if gana:
                if con_marcado:
                    corte_marcado = densidad
                else:
                    corte_columnas = densidad
            fila.append(f"{cociente:>8.4f} [{banda[0]:.2f}..{banda[1]:.2f}]{'*' if gana else ' '}")
        print(" ".join(fila))
    print(
        f"\n  * = el IC90 queda ENTERO por debajo de 1,0, o sea que la tabla gana\n"
        f"  ultima densidad en la que gana: con marcado {corte_marcado} · "
        f"por columnas {corte_columnas}\n"
        f"  y el escenario normativo esta en {20_000 / POR_CLIENTE:.1f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else RONDAS))
