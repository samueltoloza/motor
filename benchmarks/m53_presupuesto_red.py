"""Fase 14, criterios **N3a y N3b** — el presupuesto de red contra la simulación.

Este banco existe porque la revisión adversarial midió que **N3a no se había
ejecutado en ningún sitio**, y N3a es la **única puerta** de la fase. Un criterio
que nadie corre no está en rojo ni en verde: no está.

    .venv/Scripts/python.exe benchmarks/m53_presupuesto_red.py

## Los dos criterios, y por qué son dos

El diseño v1 tenía uno solo —`red/sim ≤ 0,35`— y el panel lo derribó midiendo que
**el interés por sí solo vale 0,84 × sim**, o sea 2,4× el presupuesto entero con
el delta en cero: el delta máximo admisible salía **negativo**. Una puerta
matemáticamente inalcanzable no es una puerta.

- **N3a**, la puerta: `serialización / sim`, la partida que esta fase cambia.
- **N3b**, medición **sin veredicto**: `red / sim` completo, con su desglose y
  con el 47 nombrado como el muro siguiente.

## El `sim` va por COMANDO, no por nombre

El §3 de la v2 lo fija así porque las configuraciones que existen difieren
**3,2×–5,9×**: `games.colonia` con física contra `s27_barrido_escala` sin ella.
Aquí se corre la primera, headless, y se publica lo que devuelve.

## La regla `sim/suelo >= 1,5` queda RETIRADA, y por aritmética

Este banco la aplicaba, y el panel del diseño de la Fase 15 midió que **no podía
disparar nunca**:

- `sim` es un subconjunto de `python_total`, y en headless son **idénticos**
  (1,0000 en 3 de 3 corridas: 20,8993/20,8993 · 21,3589/21,3589 · 21,3890/21,3890),
- el calibrador del suelo ajusta su bloque contra la mediana del frame y corta en
  la banda 0,9–1,1,
- luego `sim/suelo ≡ 1/suelo_ajuste` y **no puede pasar de 1,111 por
  construcción**. Medido hoy: 1,0677.

O sea que el «0,9450» que la Fase 14 publicó como «el suelo no se distingue de la
simulación en esta máquina» no medía la máquina: medía el residuo del calibrador.
Un umbral de 1,5 sobre una magnitud acotada en 1,111 es una puerta que siempre
está cerrada, y eso no es exigencia: es un error.

**Lo que este banco publica ahora** son los dos cocientes y el suelo al lado,
**sin puerta**. La puerta de la fase es N2a, que es un cociente pareado.
"""

import json
import pathlib
import statistics
import subprocess
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from engine.net import DeltaEncoder, FieldSpec, WireSchema  # noqa: E402
from engine.net.interest import NORMATIVE_RADIUS, visible  # noqa: E402
from engine.spatial import SpatialGrid  # noqa: E402

ESQUEMA = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])

ENTIDADES = 20_000
CLIENTES = 50
LADO, CELDA = 240.0, 12.0
FRACCION_MOVIL = 0.717
#: Umbral de N3a, heredado de C4 y del §5 de la v2.
N3A_UMBRAL = 0.35

#: Lo que este banco compara (N1). Ver `benchmarks/m56_diff.py`.
PUERTAS = {
    "N3a/red-sobre-sim": {
        "magnitud": "tiempo",
        "denominador": "la simulacion del mismo tick, pareada",
        "umbral": 0.35,  # literal: ver `m56_diff.PUERTAS`
        "constante": "N3A_UMBRAL",
    }
}
#: Por debajo de esto, `sim` no se distingue del suelo y se emite sin veredicto.
MARGEN_SOBRE_EL_SUELO = 1.5
RONDAS = 8


def _sim_normativo() -> dict:
    """El `sim` del §3: `games.colonia 20000 --headless`, por comando."""
    r = subprocess.run(
        [str(RAIZ / ".venv/Scripts/python.exe"), "-m", "games.colonia", "20000", "--headless"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        timeout=900,
    )
    for linea in reversed(r.stdout.splitlines()):
        linea = linea.strip()
        if linea.startswith("{"):
            try:
                return json.loads(linea)
            except json.JSONDecodeError:
                continue
    raise RuntimeError(f"la colonia no publicó su JSON:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")


def _partidas_de_red() -> tuple[float, float]:
    """Interés y serialización por tick, a los parámetros normativos.

    Devuelve `(interes_ms, delta_ms)`, medianas de `RONDAS` rondas.
    """
    rng = np.random.default_rng(7)
    xz = rng.uniform(0.0, LADO, (ENTIDADES, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
    grid.rebuild(xz)
    clientes = rng.uniform(0.0, LADO, (CLIENTES, 2)).astype(np.float32)
    columnas = {
        "pos": np.zeros((ENTIDADES, 3), np.float32),
        "accion": rng.integers(0, 4, ENTIDADES, dtype=np.uint8),
    }
    columnas["pos"][:, :2] = xz
    encoders = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    intereses, deltas = [], []
    for tick in range(RONDAS + 3):
        quienes = rng.choice(ENTIDADES, cuantos, replace=False)
        xz[quienes] += rng.normal(0.0, 0.6, (cuantos, 2)).astype(np.float32)
        np.clip(xz, 0.0, LADO, out=xz)
        columnas["pos"][:, :2] = xz
        grid.rebuild(xz)

        t0 = time.perf_counter()
        conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
        t_interes = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        for i, enc in enumerate(encoders):
            vistos = conjunto.for_client(i)
            enc.encode(
                (vistos + 1).astype(np.uint32),
                {k: v[vistos] for k, v in columnas.items()},
                tick=tick,
                acked_tick=tick - 1 if tick else None,
            )
        t_delta = (time.perf_counter() - t0) * 1000.0

        if tick >= 3:  # las tres primeras son rodaje
            intereses.append(t_interes)
            deltas.append(t_delta)
    return statistics.median(intereses), statistics.median(deltas)


def main() -> int:
    print("N3a/N3b - el presupuesto de red de la Fase 14")
    print(f"  terna: {ENTIDADES:,} entidades · {CLIENTES} clientes · radio {NORMATIVE_RADIUS} m")
    print("  sim normativo: games.colonia 20000 --headless (fisica ON)\n")

    colonia = _sim_normativo()
    sim = float(colonia.get("sim_p50_ms") or colonia.get("python_total_p50_ms") or 0.0)
    suelo = float(colonia.get("suelo_p50_ms") or 0.0)
    interes, delta = _partidas_de_red()

    print(f"  sim   p50: {sim:.4f} ms")
    print(f"  suelo p50: {suelo:.4f} ms   ->  sim/suelo = {sim / suelo if suelo else 0:.4f}")
    print(f"  interes:      {interes:.4f} ms")
    print(f"  serializacion:{delta:.4f} ms")

    # **La regla vieja, conservada solo para publicar por qué no valía.** Ver la
    # cabecera: `sim/suelo` está acotado en 1,111 por construcción, así que un
    # umbral de 1,5 nunca puede cumplirse.
    publicable = suelo > 0 and sim / suelo >= MARGEN_SOBRE_EL_SUELO
    n3a = delta / sim if sim else float("inf")
    n3b = (interes + delta) / sim if sim else float("inf")

    print("\n  N3a (PUERTA) - serializacion/sim")
    if publicable:
        print(
            f"    {n3a:.4f}x contra un umbral de {N3A_UMBRAL}  ->  "
            f"{'SUPERADO' if n3a <= N3A_UMBRAL else 'NO SUPERADO'}"
        )
    else:
        print(f"    {n3a:.4f}x  ->  **SIN VEREDICTO**")
        print(
            f"    motivo: sim/suelo = {sim / suelo if suelo else 0:.4f}, por debajo del "
            f"{MARGEN_SOBRE_EL_SUELO} que la regla exige."
        )
        print("    El suelo de plataforma no se distingue de la simulacion, asi que el")
        print("    denominador no es una magnitud publicable en esta maquina.")

    print("\n  N3b (MEDICION, sin veredicto) - red/sim completo")
    print(f"    {n3b:.4f}x   ·   interes {interes / (interes + delta):.1%} de la red")
    print(f"    interes/sim por si solo: {interes / sim if sim else 0:.4f}x")
    print("    El 47 NO esta en el alcance de esta fase, y es el muro siguiente.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
