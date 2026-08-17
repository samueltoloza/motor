"""Subsistema 55 de la Fase 15 — ¿el veredicto de publicabilidad es estable?

    .venv/Scripts/python.exe benchmarks/m55_publicabilidad.py [corridas]

## Qué se arregla y con qué número

`publicabilidad()` decide si el p99 del motor mide el motor o mide el ruido de la
plataforma. El panel del diseño de la Fase 15 midió que **no decidía nada**:

- **True en 2 de 8** y **3 de 9** corridas sobre **código idéntico**,
- con motivo «estable» en **8 de 8** — el guardián que existe para no emitir
  veredictos inestables no disparó ni una vez,
- y el margen barriendo **132,54 ms** (de −65,97 a +66,57) sobre el mismo commit.

La causa no era la fórmula: era el **emparejamiento**. El suelo se medía después
de la corrida, en otra ventana térmica, así que `motor_p99 − suelo_p99` restaba
dos absolutos que derivan por separado — justo lo que la Constitución §4.1
prohíbe, y la reincidencia literal del fallo que la Fase 6b decía haber cerrado.

## Por qué este banco es pareado y no dos corridas

**Las dos reglas se evalúan sobre LA MISMA corrida.** El JSON de la colonia trae
todo lo necesario para reconstruir el veredicto viejo —`python_total_p99_ms`,
`suelo_p99_ms` y las colas— y el nuevo lo publica ya calculado. Así la
comparación no puede achacarse a que una regla tuvo suerte con la máquina: las
dos vieron exactamente los mismos frames.

## Qué se mide, y qué NO es un fallo

Lo que se cuenta es **cuántas veces el veredicto cambia de booleano entre
corridas del mismo commit**. `None` no cuenta como cambio: es la regla diciendo
que no puede decidir, que es la respuesta correcta cuando el instrumento no se
sostiene. Un instrumento honesto puede callar; lo que no puede es decir «sí» y
«no» sobre el mismo código.
"""

import json
import pathlib
import statistics
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PY = RAIZ / ".venv/Scripts/python.exe"
#: Lo que este banco compara (N1). Ver `benchmarks/m56_diff.py`.
PUERTAS = {
    "55/publicabilidad": {
        "magnitud": "tiempo",
        "denominador": "el suelo fijo de 720.000 flops, intercalado con el frame",
        "umbral": 1.5,  # literal: ver `benchmarks/m56_diff.PUERTAS`
    }
}


AGENTES = "2000"


def _corrida() -> dict:
    r = subprocess.run(
        [str(PY), "-m", "games.colonia", AGENTES, "--headless"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        timeout=900,
    )
    for linea in reversed(r.stdout.splitlines()):
        linea = linea.strip()
        if linea.startswith("{"):
            return json.loads(linea)
    raise RuntimeError("la colonia no publico su JSON:\n" + r.stdout[-2000:])


def _veredicto_viejo(d: dict) -> bool | None:
    """La regla retirada, reconstruida sobre la MISMA corrida.

    `margen = motor_p99 − suelo_p99` contra la cola del suelo, con las colas p10
    y p90. Es literalmente lo que el codigo hacia antes del subsistema 55.
    """
    margen = d["python_total_p99_ms"] - d["suelo_p99_ms"]
    p10, _, p90 = d["suelo_cola_p10_p50_p90_ms"]
    con_p10, con_p90 = margen > p10, margen > p90
    if con_p10 != con_p90 or not d["suelo_sonda_convergio"]:
        return None
    return con_p90


def main(corridas: int = 8) -> int:
    filas = []
    for i in range(corridas):
        d = _corrida()
        filas.append(
            {
                "viejo": _veredicto_viejo(d),
                "nuevo": d["p99_publicable"],
                "margen_ms": round(d["python_total_p99_ms"] - d["suelo_p99_ms"], 3),
                "razon": d["motor_sobre_suelo_pareado"],
                # `suelo_ajuste` se retiro en la Fase 16 (U3): medía si el suelo
                # habia conseguido parecerse al frame, que era el defecto.
                "iters": d["suelo_iteraciones"],
                "motivo": d["p99_publicable_motivo"],
            }
        )
        print(
            f"  corrida {i + 1}: viejo={filas[-1]['viejo']!s:>5} "
            f"nuevo={filas[-1]['nuevo']!s:>5} · "
            f"margen {filas[-1]['margen_ms']:+9.3f} ms · razon {filas[-1]['razon']:.4f}x "
            f"· suelo {filas[-1]['iters']} iters fijas"
        )

    def cuenta(clave: str) -> tuple[int, int, int]:
        v = [f[clave] for f in filas]
        return v.count(True), v.count(False), v.count(None)

    # **El estadistico que de verdad discrimina**, y no es el que yo esperaba.
    # **El desemparejamiento ya no se puede medir así**, porque el suelo dejó de
    # perseguir al frame (Fase 16, U3). Lo que se comprueba ahora es que el
    # trabajo del suelo sea el MISMO en todas las corridas: si `suelo_iteraciones`
    # se mueve, alguien volvió a calibrarlo contra lo que mide.
    fuera = [f for f in filas if f["iters"] != filas[0]["iters"]]
    margenes = [f["margen_ms"] for f in filas]
    razones = [f["razon"] for f in filas]
    vt, vf, vn = cuenta("viejo")
    nt, nf, nn = cuenta("nuevo")
    print(
        f"\n55/publicabilidad - {corridas} corridas del MISMO commit, {AGENTES} agentes\n"
        f"  REGLA VIEJA (margen = resta de dos p99 absolutos)\n"
        f"    True {vt} · False {vf} · sin veredicto {vn}"
        f"   -> {'CONTRADICE' if vt and vf else 'coherente'}\n"
        f"    el margen barre {max(margenes) - min(margenes):.2f} ms "
        f"[{min(margenes):+.2f} .. {max(margenes):+.2f}]\n"
        f"  REGLA NUEVA (cociente pareado, suelo intercalado)\n"
        f"    True {nt} · False {nf} · sin veredicto {nn}"
        f"   -> {'CONTRADICE' if nt and nf else 'coherente'}\n"
        f"    la razon barre {max(razones) - min(razones):.4f}x "
        f"[{min(razones):.4f} .. {max(razones):.4f}]"
        f" (cv {statistics.pstdev(razones) / statistics.fmean(razones):.1%})\n"
        f"  EL SUELO NO ESTABA EMPAREJADO en {len(fuera)} de {corridas} corridas\n"
        f"    (ajuste fuera de 0,9-1,1: "
        f"{', '.join(str(f['ajuste']) for f in fuera) if fuera else 'ninguna'})\n"
        f"    la regla vieja emitio veredicto igual en "
        f"{sum(1 for f in fuera if f['viejo'] is not None)} de esas\n"
        f"    la nueva callo en {sum(1 for f in fuera if f['nuevo'] is None)} de esas\n"
        f"  estado termico: no controlado, portatil pasivo"
    )
    # El criterio del subsistema: la regla nueva no puede decir «si» y «no» sobre
    # el mismo codigo. Callar —sin veredicto— si vale.
    contradice_nuevo = bool(nt and nf)
    print(
        "\n  VEREDICTO DEL 55: "
        + ("la regla nueva se contradice, no arregla nada" if contradice_nuevo else "coherente")
    )
    return 1 if contradice_nuevo else 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8))
