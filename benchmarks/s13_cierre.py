"""S13 — re-derivación del número de agentes sostenible (Fase 6b, criterio E).

Sustituye al barrido de la Fase 6, que comparaba **medianas de una sola corrida
por escala**. Tres cosas cambian, y las tres vienen del panel:

1. **Se decide sobre la MEDIANA, no sobre el p99** (Constitución §4.1). El panel
   midió 0 de 77 corridas cumpliendo `p99 <= 3,0 ms` a ninguna escala, incluidas
   200 agentes, un agente y carga nula sin motor: el p99 absoluto de esta máquina
   mide su suelo de ruido. El p99 se publica al lado, como dispersión.

2. **Orden round-robin entre escalas.** Correr 2.000 tres veces y luego 5.000
   tres veces mide la deriva térmica y la llama «escala»: el panel midió 2,91× de
   deriva en p50 a configuración fija y +114 % entre la primera y la cuarta
   corrida del mismo experimento. Aquí cada ronda visita todas las escalas, y las
   rondas impares invierten el orden (Constitución §4.2).

3. **Control nulo N-vs-N.** Dos «escalas» idénticas con nombre distinto. Sus
   rangos DEBEN solaparse —miden lo mismo—, y el ancho de ese solape es el ruido
   propio del instrumento. Ninguna diferencia entre escalas menor que ese ancho
   es publicable, y una serie no monótona (más carga costando menos) declara el
   barrido no resuelto: entonces se publica un **rango**, no un número.

Cada corrida es un proceso nuevo: el estado del juego vive en singletons de
módulo dimensionados a `CAPACIDAD`, así que el pareado intra-proceso entre
escalas no es implementable sin tocar `gameplay.py`. Queda declarado.

    uv run python benchmarks/s13_cierre.py [rondas] [--pausa N] [--rapido]
"""

import itertools
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

# Con la salida redirigida, Windows decodifica en cp1252 y un "→" mata el
# script. Un benchmark que peta según a dónde escriba no mide nada.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RAIZ = Path(__file__).resolve().parent.parent
ESCALAS = (2000, 3000, 4000, 5000)
PRESUPUESTO_MS = 3.0

RONDAS = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 3
PAUSA = 20.0
if "--pausa" in sys.argv:
    PAUSA = float(sys.argv[sys.argv.index("--pausa") + 1])
if "--rapido" in sys.argv:
    PAUSA = 0.0


def _corre(agentes: int) -> dict:
    """Una corrida headless en su propio proceso. El JSON va en la última línea."""
    salida = subprocess.run(
        [sys.executable, "-m", "games.colonia", str(agentes), "--headless"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    ultima = [ln for ln in salida.stdout.splitlines() if ln.startswith("{")][-1]
    return json.loads(ultima)


def _plan() -> list[tuple[str, int]]:
    """Round-robin con orden invertido en las rondas impares.

    El control nulo es una escala más, con el mismo N que la primera: así pasa
    exactamente por el mismo tratamiento térmico que las de verdad, que es lo
    único que lo hace un control.
    """
    puntos = [(f"{n}", n) for n in ESCALAS] + [("nulo", ESCALAS[0])]
    plan = []
    for ronda in range(RONDAS):
        orden = puntos if ronda % 2 == 0 else list(reversed(puntos))
        plan.extend(orden)
    return plan


def main() -> None:
    plan = _plan()
    print(
        f"S13 · {RONDAS} rondas × {len(ESCALAS) + 1} puntos = {len(plan)} corridas · "
        f"pausa de enfriado {PAUSA:.0f} s · orden round-robin invertido en impares"
    )
    muestras: dict[str, list[dict]] = {}
    t0 = time.perf_counter()
    for i, (nombre, agentes) in enumerate(plan, 1):
        # También ANTES de la primera: la máquina llega caliente de lo que
        # estuviera haciendo antes, y la primera corrida es una escala concreta.
        # Sin esta pausa, esa escala carga con todo el calor previo.
        if PAUSA:
            time.sleep(PAUSA)
        r = _corre(agentes)
        muestras.setdefault(nombre, []).append(r)
        print(
            f"  [{i:2d}/{len(plan)}] {nombre:>5s} ({agentes:5d} ag.) · "
            f"sim p50 {r['sim_p50_ms']:6.3f} · p99 {r['sim_p99_ms']:7.3f} · "
            f"suelo p50 {r['suelo_p50_ms']:.3f} · GC {r['frames_con_gc']:3d} frames",
            flush=True,
        )

    print(f"\n{'punto':>6s} {'n':>2s} {'p50 mediana':>12s} {'rango p50':>18s} {'p99 mediana':>12s}")
    resumen: dict[str, dict] = {}
    for nombre, filas in muestras.items():
        p50s = [f["sim_p50_ms"] for f in filas]
        p99s = [f["sim_p99_ms"] for f in filas]
        resumen[nombre] = {
            "n": len(filas),
            "p50_mediana": round(statistics.median(p50s), 4),
            "p50_min": round(min(p50s), 4),
            "p50_max": round(max(p50s), 4),
            "p99_mediana": round(statistics.median(p99s), 4),
            "suelo_p50_mediana": round(statistics.median([f["suelo_p50_ms"] for f in filas]), 4),
            "cumple_mediana": statistics.median(p50s) <= PRESUPUESTO_MS,
        }
        d = resumen[nombre]
        print(
            f"{nombre:>6s} {d['n']:2d} {d['p50_mediana']:12.4f} "
            f"{f'[{d["p50_min"]:.3f}-{d["p50_max"]:.3f}]':>18s} {d['p99_mediana']:12.4f}"
        )

    # -- ¿Resuelve el barrido? Tres pruebas, y las tres pueden fallar.
    #
    # La primera versión de esta regla cogía «el mayor N que cumple» y publicó
    # 5.000 sobre unos datos en los que 5.000 salía MÁS RÁPIDO que 4.000. Un
    # barrido que se contradice a sí mismo no se arregla eligiendo bien dentro
    # de él: se declara no resuelto.
    base = resumen[f"{ESCALAS[0]}"]
    nulo = resumen["nulo"]
    # 1. El control nulo mide trabajo IDÉNTICO al de su gemela, así que sus
    #    rangos DEBEN solaparse. Si no lo hacen, lo que varía no es la carga y
    #    ninguna comparación de este barrido vale nada.
    nulo_sano = not (nulo["p50_max"] < base["p50_min"] or base["p50_max"] < nulo["p50_min"])
    ancho_nulo = round(nulo["p50_max"] - nulo["p50_min"], 4)
    # 2. Ninguna diferencia entre escalas contiguas por debajo de ese ancho es
    #    separable del ruido.
    medianas = [resumen[f"{n}"]["p50_mediana"] for n in ESCALAS]
    saltos = [round(b - a, 4) for a, b in itertools.pairwise(medianas)]
    bajo_ruido = [
        f"{a}->{b}: {s:+.4f} ms"
        for a, b, s in zip(ESCALAS, ESCALAS[1:], saltos, strict=False)
        if abs(s) < ancho_nulo
    ]
    # 3. Más carga no puede costar menos. Si la serie no es monótona, el
    #    experimento está midiendo otra cosa (deriva térmica, casi seguro).
    monotona = all(s >= 0 for s in saltos)

    print()
    print(
        f"control nulo {ESCALAS[0]}-vs-{ESCALAS[0]}: {'SANO' if nulo_sano else 'ROTO'} "
        f"(rangos {'solapados, como debe ser' if nulo_sano else 'DISJUNTOS: no es un control'}) · "
        f"ruido propio {ancho_nulo} ms"
    )
    print(f"monotonía de las medianas: {'SÍ' if monotona else 'NO'} · saltos {saltos}")
    if bajo_ruido:
        print(f"saltos por DEBAJO del ruido del control nulo: {', '.join(bajo_ruido)}")

    # Prefijo monótono: el sostenible es el mayor N tal que TODAS las escalas
    # hasta él cumplen. Coger el máximo que cumple saltándose un fallo por el
    # medio es lo que produjo el 5.000 falso.
    prefijo = []
    for n in ESCALAS:
        if not resumen[f"{n}"]["cumple_mediana"]:
            break
        prefijo.append(n)

    if not nulo_sano:
        veredicto = "el control nulo está roto: NINGÚN número de este barrido es publicable"
    elif not monotona or bajo_ruido:
        veredicto = (
            f"el barrido NO RESUELVE (monotonía {'sí' if monotona else 'no'}, "
            f"{len(bajo_ruido)} saltos bajo el ruido de {ancho_nulo} ms): se publica el "
            f"RANGO {min(ESCALAS)}–{max(ESCALAS)} agentes, no un número"
        )
    elif prefijo:
        veredicto = f"sostenible sobre la mediana: {max(prefijo)} agentes"
    else:
        veredicto = f"NINGUNA escala cumple la mediana de {PRESUPUESTO_MS} ms"
    print(f"VEREDICTO: {veredicto}")

    salida = {
        "bench": "s13_cierre",
        "rondas": RONDAS,
        "pausa_s": PAUSA,
        "presupuesto_mediana_ms": PRESUPUESTO_MS,
        "estadistico": "mediana (Constitucion 4.1); el p99 va como dispersion",
        "orden": "round-robin, invertido en rondas impares",
        "duracion_s": round(time.perf_counter() - t0, 1),
        "estado_termico": "no controlado; portatil pasivo con pausa de enfriado declarada",
        "puntos": resumen,
        "control_nulo_sano": nulo_sano,
        "control_nulo_ruido_ms": ancho_nulo,
        "saltos_entre_escalas_ms": saltos,
        "saltos_bajo_ruido": bajo_ruido,
        "monotona": monotona,
        "veredicto": veredicto,
    }
    print(json.dumps(salida))


if __name__ == "__main__":
    main()
