"""S17 — el suelo de plataforma, medido con el instrumento de la puerta.

Subsistema 62 de la Fase 17. Aquí viven **P4** (el suelo mide en la ventana del
frame normativo) y **P5** (el suelo separa dos motores de coste distinto), y aquí
se comprueba que el `SUELO_DE_REFERENCIA_MS` que la colonia declara sigue siendo
el de esta máquina.

## Por qué esto es un banco y no un test

Porque el suelo hay que medirlo **in situ** —intercalado con los frames del
juego— y eso es lo que hace la colonia. Medirlo dentro de pytest da otro número:
sobre el mismo commit, el bloque dio **1,31 ms** desde el juego y **10,61 desde
pytest**, o sea 8,1× de diferencia por el instrumento y no por el motor. Un
trinquete que compare una medida de pytest contra una banda derivada de corridas
del juego falla por la diferencia de aparato, que es lo contrario de arbitrar.

Así que el reparto es: la batería comprueba **la cadena de constantes**
—determinista, sin cronómetro— y este banco comprueba **que esas constantes
siguen describiendo la máquina**.

    uv run python benchmarks/s17_suelo.py [rondas]
"""

import json
import random
import statistics
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RAIZ = Path(__file__).resolve().parent.parent
PY = RAIZ / ".venv" / "Scripts" / "python.exe"

#: Las dos escalas de P5. Lejos a propósito: si el suelo no separa un motor 6,7×
#: más cargado, no está midiendo el motor.
ESCALAS = (3_000, 20_000)

#: **La ventana de P4, expresada como cociente contra el §4** y no como absoluto.
#: Es la misma frase del diseño —«el suelo mide en la ventana del frame
#: normativo»— escrita en la unidad que la Constitución §4.1 permite arbitrar:
#: `[0,5 … 2,0] ms` sobre los 3,0 ms del presupuesto de ECS.
PRESUPUESTO_ECS_MS = 3.0
VENTANA_MIN = 0.17
VENTANA_MAX = 0.67

#: **Lo que P5 pide**: la regla de publicabilidad del proyecto. Un suelo que no
#: separa dos motores de coste distinto se está midiendo a sí mismo.
SEPARACION_MINIMA = 1.5

#: **Lo que P6 pide**: que el bloque no encarezca el frame que acompaña. El IC90
#: de la razón pareada, **corregida por el control nulo**, tiene que contener 1,0
#: con anchura ≤ 0,10.
#:
#: La anchura entra en el criterio porque sin ella «contiene 1,0» lo cumple
#: cualquier banda ancha — que es exactamente cómo la Fase 15 dejó esta deuda SIN
#: VEREDICTO con `0,9650 [0,6297..1,2983]`.
ANCHURA_MAXIMA_P6 = 0.10

PUERTAS = {
    "suelo_en_ventana_del_p4": {
        "magnitud": "cociente",
        "denominador": "el presupuesto de ECS de la Constitucion §4 (3,0 ms)",
        "umbral": 0.67,
        "constante": "VENTANA_MAX",
    },
    "suelo_separa_dos_motores": {
        "magnitud": "cociente",
        "denominador": "el cociente sim/suelo a 3.000 agentes",
        "umbral": 1.5,
        "constante": "SEPARACION_MINIMA",
    },
}

RONDAS = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 4


def _corre(agentes: int, extra: tuple[str, ...] = ()) -> dict:
    salida = subprocess.run(
        [str(PY), "-m", "games.colonia", str(agentes), "--headless", "--sin-fisica", *extra],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return json.loads([ln for ln in salida.stdout.splitlines() if ln.startswith("{")][-1])


def _colonia():
    """El modulo del juego, importable desde `benchmarks/`.

    Dos trampas, las dos documentadas en `m59_mutantes`: **`games` no vive en
    `src`**, asi que hay que meter la raiz en el path; y el modulo lee `sys.argv`
    al importarse, asi que hay que dejarselo limpio o toma el numero de rondas de
    este banco por el numero de agentes del juego.
    """
    guardado = sys.argv
    sys.path.insert(0, str(RAIZ))
    sys.argv = ["colonia"]
    try:
        import games.colonia.__main__ as c

        return c
    finally:
        sys.argv = guardado
        sys.path.pop(0)


def _razones(d: dict) -> list[float]:
    """La razón pareada frame a frame: el que viene tras el bloque contra el limpio."""
    limpio, tras = d["sim_limpio"], d["sim_tras_bloque"]
    n = min(len(limpio), len(tras))
    return [tras[i] / limpio[i] for i in range(n) if limpio[i] > 0]


def _bootstrap_corregido(real: list[float], nulo: list[float], b: int = 20_000, semilla: int = 7):
    """IC90 percentil de la **razón corregida por el control nulo**.

    Los dos brazos son corridas distintas, así que se remuestrean por separado y
    se dividen: `mediana(real*) / mediana(nulo*)`. Semilla fija — un intervalo que
    cambiara de corrida a corrida sobre el mismo dato tendría ruido propio.
    """
    rng = random.Random(semilla)
    muestras = []
    for _ in range(b):
        r = statistics.median([real[rng.randrange(len(real))] for _ in range(len(real))])
        n = statistics.median([nulo[rng.randrange(len(nulo))] for _ in range(len(nulo))])
        muestras.append(r / n)
    muestras.sort()
    lo = muestras[int(0.05 * b)]
    hi = muestras[int(0.95 * b)]
    return statistics.median(real) / statistics.median(nulo), lo, hi


def main() -> int:
    c = _colonia()

    suelos: dict[int, list[float]] = {n: [] for n in ESCALAS}
    cocientes: dict[int, list[float]] = {n: [] for n in ESCALAS}
    print(f"S17 · {RONDAS} rondas × {len(ESCALAS)} escalas · orden invertido en rondas impares")
    for ronda in range(RONDAS):
        orden = ESCALAS if ronda % 2 == 0 else tuple(reversed(ESCALAS))
        for n in orden:
            d = _corre(n)
            suelos[n].append(d["suelo_p50_ms"])
            cocientes[n].append(d["sim_p50_ms"] / d["suelo_p50_ms"])
            print(
                f"  [{ronda + 1}/{RONDAS}] {n:6,} ag. · sim {d['sim_p50_ms']:7.4f} · "
                f"suelo {d['suelo_p50_ms']:.4f} · sim/suelo {cocientes[n][-1]:6.3f} · "
                f"deriva {d['suelo_deriva']:.3f}",
                flush=True,
            )

    # ------------------------------------------------------------------ P6
    # **Pareado por frames adyacentes dentro de una corrida**, no por corridas.
    # El bloque corre al final del frame, así que quien lo sufre es el siguiente:
    # con `--suelo-alterno` el bloque va en los pares y el impar es el que viene
    # detrás. Y va con **control nulo obligatorio** --el bloque en todos los
    # frames, la misma etiqueta-- porque sin él la alternancia propia del motor
    # se lee como contaminación: medido, 1,0599 el brazo real contra **1,0458 el
    # control**, o sea que el 76 % del efecto no era del bloque.
    real = _corre(ESCALAS[0], ("--suelo-alterno",))
    nulo = _corre(ESCALAS[0], ("--suelo-alterno", "--suelo-alterno-nulo"))
    razones_real = _razones(real)
    razones_nulo = _razones(nulo)
    corregida, lo6, hi6 = _bootstrap_corregido(razones_real, razones_nulo)
    anchura = hi6 - lo6
    p6 = lo6 <= 1.0 <= hi6 and anchura <= ANCHURA_MAXIMA_P6

    todos = [s for lista in suelos.values() for s in lista]
    todos.sort()
    suelo_p50 = statistics.median(todos)
    fraccion = suelo_p50 / PRESUPUESTO_ECS_MS
    deriva = suelo_p50 / c.SUELO_DE_REFERENCIA_MS
    bajo = statistics.median(cocientes[ESCALAS[0]])
    alto = statistics.median(cocientes[ESCALAS[1]])
    separacion = alto / bajo

    p4 = VENTANA_MIN <= fraccion <= VENTANA_MAX
    p5 = separacion >= SEPARACION_MINIMA
    # La referencia declarada tiene que seguir siendo la de esta máquina. No es
    # un criterio de la fase: es lo que impide que las constantes envejezcan sin
    # que nadie lo note, que es como la Fase 16 llegó a un presupuesto efectivo
    # de 6,21 ms creyendo que eran 3,0.
    referencia_vigente = deriva <= c.SUELO_DERIVA_MAXIMA

    print()
    print(
        f"  suelo p50 {suelo_p50:.4f} ms (n={len(todos)}, {todos[0]:.4f}..{todos[-1]:.4f})"
        f" · p99/p50 informativo {todos[-1] / suelo_p50:.3f}"
    )
    print(
        f"  P4 · fracción del presupuesto §4: {fraccion:.4f} "
        f"(ventana [{VENTANA_MIN}..{VENTANA_MAX}]) -> {'PASA' if p4 else 'NO PASA'}"
    )
    print(
        f"  P5 · sim/suelo {bajo:.3f} a {ESCALAS[0]:,} contra {alto:.3f} a {ESCALAS[1]:,}: "
        f"separa {separacion:.2f}x (mínimo {SEPARACION_MINIMA}) -> {'PASA' if p5 else 'NO PASA'}"
    )
    print(
        f"  referencia declarada {c.SUELO_DE_REFERENCIA_MS} ms · deriva medida {deriva:.3f} "
        f"(tolerancia {c.SUELO_DERIVA_MAXIMA}) -> "
        f"{'vigente' if referencia_vigente else 'ENVEJECIDA: hay que rederivar'}"
    )

    print(
        f"  P6 · razón pareada real {statistics.median(razones_real):.4f} · control nulo "
        f"{statistics.median(razones_nulo):.4f} · corregida {corregida:.4f} "
        f"IC90 [{lo6:.4f}..{hi6:.4f}] anchura {anchura:.4f} -> {'PASA' if p6 else 'NO PASA'}"
    )

    estado = "SUPERADO" if (p4 and p5 and p6 and referencia_vigente) else "NO SUPERADO"
    print(f"VEREDICTO: {estado}")
    print(
        json.dumps(
            {
                "bench": "s17_suelo",
                "rondas": RONDAS,
                "estado_termico": "no controlado; portatil pasivo, sin pausa de enfriado",
                "suelo_p50_ms": round(suelo_p50, 4),
                "suelo_n": len(todos),
                "suelo_min_ms": round(todos[0], 4),
                "suelo_max_ms": round(todos[-1], 4),
                "fraccion_del_presupuesto": round(fraccion, 4),
                "p4_en_ventana": p4,
                "cociente_bajo": round(bajo, 4),
                "cociente_alto": round(alto, 4),
                "separacion": round(separacion, 4),
                "p5_separa": p5,
                "p6_razon_real": round(statistics.median(razones_real), 4),
                "p6_razon_nula": round(statistics.median(razones_nulo), 4),
                "p6_corregida": round(corregida, 4),
                "p6_ic90": [round(lo6, 4), round(hi6, 4)],
                "p6_anchura": round(anchura, 4),
                "p6_pares": len(razones_real),
                "p6_no_contamina": p6,
                "suelo_de_referencia_ms": c.SUELO_DE_REFERENCIA_MS,
                "deriva_medida": round(deriva, 4),
                "referencia_vigente": referencia_vigente,
                "estado": estado,
            }
        )
    )
    # La regla de la Fase 16, que la 17 convierte en criterio (P3).
    return 0 if estado == "SUPERADO" else 1


if __name__ == "__main__":
    raise SystemExit(main())
