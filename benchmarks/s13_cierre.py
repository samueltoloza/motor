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
módulo dimensionados a `CAPACITY`, así que el pareado intra-proceso entre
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

#: Lo que este banco compara (N1). **Es la puerta que decide el N sostenible del
#: proyecto entero**, y el descubrimiento no la alcanzaba: imprime «VEREDICTO:
#: sostenible sobre la mediana» y el buscador miraba «SIN VEREDICTO». Seis bancos
#: descubiertos y este no estaba entre ellos.
#:
#: Sigue siendo un absoluto de tiempo, y su salida declarada en
#: `tests/test_publicabilidad.ABSOLUTOS_HEREDADOS` es **enmienda**: ejecutada da
#: N = 4.000 y la Constitucion §4 declara ~5.000.
#:
#: **La direccion decidio el 2026-08-18 que la enmienda no se hace**, y por que:
#: ese ~5.000 esta acotado por escrito a *logica por-entidad en bucle de Python
#: puro* —que no es lo que la colonia ejecuta— y el techo global del §4 ya se
#: enmendo a >=32.000 medido en la Fase 11. Lo que se retira es **el absoluto de
#: esta puerta**: pasa a conjuncion de cociente sobre el suelo fijo Y presupuesto
#: efectivo <= §4, igual que `partida_ecs_3ms` y `python_total_6ms`. Hasta que
#: eso este escrito, este banco sigue comparando 3,0 ms absolutos y su entrada del
#: registro sigue diciendo `enmienda`, que es el estado del codigo y no el de la
#: decision.
PUERTAS = {
    "PRESUPUESTO_MS": {
        "magnitud": "tiempo",
        "denominador": None,
        "umbral": 3.0,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "PRESUPUESTO_MS",
    }
}
# CONTROL POSITIVO. Sin él, «el barrido no resuelve» es un veredicto que sale
# IGUAL con el motor sustituido por `pass`: en los dos casos las escalas miden
# lo mismo y los saltos caen bajo el ruido. Es decir, no distinguía «hay efecto
# tapado por el ruido» de «no hay efecto que medir», que es la diferencia entre
# un instrumento sordo y un motor plano. Esta escala está lejos de las demás a
# propósito: si el barrido tampoco la separa de la base, el instrumento no
# discrimina y ningún número suyo es publicable, se resuelva o no lo demás.
POSITIVO = 20_000

# `sys.argv[1].isdigit()`, no `not startswith("-")`: con lo segundo, importar
# este módulo desde pytest explota (argv[1] es la ruta del fichero de test), y
# el veredicto del barrido vive aquí y tiene que poder importarse desde un test.
RONDAS = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 3
PAUSA = 20.0
if "--pausa" in sys.argv:
    PAUSA = float(sys.argv[sys.argv.index("--pausa") + 1])
if "--rapido" in sys.argv:
    PAUSA = 0.0


def _corre(agentes: int) -> dict:
    """Una corrida headless en su propio proceso. El JSON va en la última línea."""
    salida = subprocess.run(
        # `--sin-fisica` es OBLIGATORIO aqui, no una opcion. La Fase 7 encendio
        # la fisica en el slice y este banco no se entero: desde entonces mide un
        # motor DISTINTO del que produjo la tabla del §4 del informe de la 6b.
        # Medido: el arbol de 0c11f67 a 4.000 agentes da 12.708 recolecciones y
        # 3.177,0 almacenado; HEAD con --sin-fisica da lo MISMO byte a byte; HEAD
        # por defecto da 12.171 / 1.017,0. Y el barrido de hoy con fisica devuelve
        # `escalas_que_cumplen = []`, o sea que el veredicto se ha invertido sin
        # que nadie lo anotara. Con este flag el banco vuelve a comparar contra su
        # propia tabla; medir CON fisica es otra pregunta y necesita otra tabla.
        [sys.executable, "-m", "games.colonia", str(agentes), "--headless", "--sin-fisica"],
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
    puntos = [(f"{n}", n) for n in ESCALAS] + [("nulo", ESCALAS[0])] + [("positivo", POSITIVO)]
    plan = []
    for ronda in range(RONDAS):
        orden = puntos if ronda % 2 == 0 else list(reversed(puntos))
        plan.extend(orden)
    return plan


def veredicto(resumen: dict) -> dict:
    """Decide el barrido a partir de los puntos medidos. **Función pura.**

    Separada del script por lo mismo que la de S14: la revisión adversarial
    dejó dos hallazgos críticos aquí *sin refutar por presupuesto*, y ninguno
    era comprobable sin correr veinte procesos. Los dos eran ciertos:

    1. **El «RANGO 2.000–5.000» era `min(ESCALAS)`–`max(ESCALAS)`**, o sea la
       constante del módulo, no un resultado: se habría publicado igual con
       5.000 midiendo 500 ms. Ahora el rango son **las escalas que de verdad
       cumplen la mediana**, y si no cumple ninguna se dice.
    2. **«El barrido no resuelve» salía idéntico con el motor sustituido por
       `pass`.** No distinguía «hay efecto tapado por el ruido» de «no hay
       efecto». Lo arregla el control positivo: si el instrumento no separa
       20.000 agentes de 2.000, está sordo, y eso es una conclusión distinta.
    """
    base = resumen[f"{ESCALAS[0]}"]
    nulo = resumen["nulo"]
    # 1. El control nulo mide trabajo IDÉNTICO al de su gemela, así que sus
    #    rangos DEBEN solaparse. Si no, lo que varía no es la carga.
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
    # 4. Control POSITIVO: un efecto que TIENE que verse. Si no se ve, el
    #    instrumento no discrimina y da igual lo que digan las otras tres.
    positivo = resumen.get("positivo")
    salto_positivo = round(positivo["p50_mediana"] - base["p50_mediana"], 4) if positivo else 0.0
    positivo_discrimina = bool(positivo) and salto_positivo > ancho_nulo

    # El rango se calcula, no se escribe a mano: son las escalas que cumplen.
    # Y se publica como LISTA, no como `min–max`: con 4.000 fallando y 5.000
    # cumpliendo, un «rango 2.000–5.000» afirma de 4.000 justo lo contrario de
    # lo que se midió.
    cumplen = [n for n in ESCALAS if resumen[f"{n}"]["cumple_mediana"]]
    # Prefijo monótono: el sostenible es el mayor N tal que TODAS las escalas
    # hasta él cumplen. Coger el máximo que cumple saltándose un fallo por el
    # medio es lo que produjo el 5.000 falso de la Fase 6.
    prefijo = []
    for n in ESCALAS:
        if not resumen[f"{n}"]["cumple_mediana"]:
            break
        prefijo.append(n)

    if not nulo_sano:
        texto = "el control nulo está roto: NINGÚN número de este barrido es publicable"
    elif not positivo_discrimina:
        texto = (
            f"el instrumento NO DISCRIMINA: {POSITIVO:,} agentes no se separan de "
            f"{ESCALAS[0]:,} (+{salto_positivo:.4f} ms contra un ruido de {ancho_nulo} ms). "
            "No es que el barrido no resuelva: es que esta medición está sorda"
        )
    elif not cumplen:
        texto = f"NINGUNA escala cumple la mediana de {PRESUPUESTO_MS} ms"
    elif not monotona or bajo_ruido:
        texto = (
            f"el barrido NO RESUELVE (monotonía {'sí' if monotona else 'no'}, "
            f"{len(bajo_ruido)} saltos bajo el ruido de {ancho_nulo} ms), pero el "
            f"instrumento SÍ discrimina: cumplen la mediana {cumplen}, "
            "que son las escalas medidas y no los extremos del barrido"
        )
    elif prefijo:
        texto = f"sostenible sobre la mediana: {max(prefijo)} agentes"
    else:
        texto = f"NINGUNA escala cumple la mediana de {PRESUPUESTO_MS} ms"
    return {
        "nulo_sano": nulo_sano,
        "ancho_nulo": ancho_nulo,
        "saltos": saltos,
        "bajo_ruido": bajo_ruido,
        "monotona": monotona,
        "salto_positivo": salto_positivo,
        "positivo_discrimina": positivo_discrimina,
        "escalas_que_cumplen": cumplen,
        "prefijo_monotono": prefijo,
        "veredicto": texto,
    }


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

    v = veredicto(resumen)

    print()
    print(
        f"control nulo {ESCALAS[0]}-vs-{ESCALAS[0]}: {'SANO' if v['nulo_sano'] else 'ROTO'} "
        f"(rangos {'solapados' if v['nulo_sano'] else 'DISJUNTOS: no es un control'}) · "
        f"ruido propio {v['ancho_nulo']} ms"
    )
    print(
        f"control POSITIVO {POSITIVO:,} vs {ESCALAS[0]:,}: "
        f"{'DISCRIMINA' if v['positivo_discrimina'] else 'NO DISCRIMINA'} "
        f"(+{v['salto_positivo']:.4f} ms contra ruido {v['ancho_nulo']} ms)"
    )
    print(f"monotonía de las medianas: {'SÍ' if v['monotona'] else 'NO'} · saltos {v['saltos']}")
    if v["bajo_ruido"]:
        print(f"saltos por DEBAJO del ruido del control nulo: {', '.join(v['bajo_ruido'])}")
    veredicto_txt = v["veredicto"]
    nulo_sano, ancho_nulo = v["nulo_sano"], v["ancho_nulo"]
    saltos, bajo_ruido, monotona = v["saltos"], v["bajo_ruido"], v["monotona"]
    print(f"VEREDICTO: {veredicto_txt}")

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
        "control_positivo_agentes": POSITIVO,
        "control_positivo_salto_ms": v["salto_positivo"],
        "control_positivo_discrimina": v["positivo_discrimina"],
        "saltos_entre_escalas_ms": saltos,
        "saltos_bajo_ruido": bajo_ruido,
        "monotona": monotona,
        "escalas_que_cumplen": v["escalas_que_cumplen"],
        "veredicto": veredicto_txt,
    }
    print(json.dumps(salida))


if __name__ == "__main__":
    main()
