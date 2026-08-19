"""M63 — la campaña de mutantes de la Fase 17.

**Reusa el arnés de `m59_mutantes.py` en vez de escribir el cuarto.** El panel del
diseño lo midió como hallazgo medio: `m52b`, `m54`, `m58` y `m59` son cuatro
arneses de mutación **sin una línea en común**, y cada copia arrastró sus propias
trampas —el worktree que no copiaba `examples/`, el `PYTHONPATH` que no incluía
`games`, el mutante no-op, el que apagaba a su detector—. Aquí solo viven los
mutantes; el que levanta el `git worktree`, copia el árbol de trabajo y comprueba
que el repositorio no se toca es el de la Fase 16, ya con sus cuatro defectos
arreglados y ejecutados.

**Cada mutante declara el test que lo mata.** Es el requisito 7 del §7 del diseño
v2, y sale de que el panel midió que de los diez mutantes que el v1 prometía,
**0 tenían detector nombrado** — y de los tres que el refutador muestreó, tres ya
morían por asertos que nadie había relacionado con ellos.

    uv run python benchmarks/m63_mutantes.py [subcadena]
"""

import importlib.util
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]

#: Este arnés también se descubre a sí mismo (ver `m59_mutantes.PUERTAS`).
PUERTAS = {
    "m63/mutantes": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
}


def _arnes():
    """El de la Fase 16, cargado por ruta. No se copia: se llama."""
    ruta = RAIZ / "benchmarks" / "m59_mutantes.py"
    spec = importlib.util.spec_from_file_location("m59_mutantes", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


#: `nombre -> (fichero, original, mutado, bancos, detector)`. El quinto campo es
#: nuevo respecto de `m59` y es el que el v2 exige: **qué test tiene que morir**.
MUTANTES = {
    # --- P1: la puerta lee el suelo -----------------------------------------
    # El defecto que el panel midió: `veredicto()` leía el suelo 0 veces, así que
    # el sabotaje declarado --multiplicarlo por 4-- daba veredictos idénticos.
    # Este mutante devuelve la regla vieja, la de antes de la Fase 17.
    "p1-suelo-no-leido": (
        "benchmarks/s13_cierre.py",
        '        "cumple_mediana": por_cociente and por_absoluto,',
        '        "cumple_mediana": p50_ms <= PRESUPUESTO_MS,',
        ["tests/test_slice.py"],
        "test_el_SABOTAJE_DEL_SUELO_cambia_el_veredicto",
    ),
    # --- P2: ninguna puerta se cierra en silencio ----------------------------
    # **El mutante aterriza el suelo del subsistema 62 SIN rederivar K**, que es
    # exactamente el contra-número del panel: la batería pasaba con rc=0 y las
    # dos puertas de la colonia quedaban cerradas sin que nada avisara.
    #
    # Sube el trabajo por la MUESTRA y no por las iteraciones, a propósito: así
    # la identidad `iteraciones x 2 x muestra == flops` sigue cumpliéndose y el
    # mutante no muere por el aserto de la Fase 16. Tiene que morir por el
    # trinquete, o no está midiendo lo que dice.
    "p2-cierre-silencioso": (
        "games/colonia/__main__.py",
        "SUELO_MUESTRA = 30_000\nSUELO_FLOPS = 720_000",
        "SUELO_MUESTRA = 240_000\nSUELO_FLOPS = 5_760_000",
        ["tests/test_publicabilidad.py"],
        "test_ninguna_puerta_se_cierra_en_SILENCIO",
    ),
    # --- P3: el banco sale rojo si no aprueba --------------------------------
    "p3-rc-cero-siempre": (
        "benchmarks/s13_cierre.py",
        '    raise SystemExit(0 if v["estado"] == ESTADO_APROBADO else 1)',
        "    raise SystemExit(0)",
        ["tests/test_slice.py"],
        "test_el_banco_sale_ROJO_si_no_es_SUPERADO",
    ),
    # --- Los controles: NO deben morir ---------------------------------------
    # Un arnés donde todo muere no distingue nada. Y la Fase 16 midió el fallo
    # contrario: un control que sobrevivía porque su fichero nunca se importaba.
    "CONTROL-parentesis": (
        "benchmarks/s13_cierre.py",
        "    cociente = p50_ms / suelo_p50_ms",
        "    cociente = (p50_ms) / suelo_p50_ms",
        ["tests/test_slice.py"],
        "ninguno: es un no-op y tiene que sobrevivir",
    ),
    "CONTROL-suelo-mismo-trabajo": (
        "games/colonia/__main__.py",
        "SUELO_ITERACIONES = 12",
        "SUELO_ITERACIONES = 6 + 6",
        ["tests/test_publicabilidad.py"],
        "ninguno: mismo trabajo escrito de otra forma",
    ),
}


def main(solo: str | None = None) -> int:
    arnes = _arnes()
    import subprocess

    antes = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print("== mutantes de los criterios de la Fase 17 (subsistema 61) ==\n")
    inesperados = 0
    for nombre, (fichero, viejo, nuevo, bancos, detector) in MUTANTES.items():
        if solo and solo not in nombre:
            continue
        n, veredicto, detalle = arnes.corre(nombre, fichero, viejo, nuevo, bancos)
        esperado = "SOBREVIVE" if n.startswith("CONTROL") else "MUERE"
        if veredicto != esperado:
            inesperados += 1
        print(f"  {'ok ' if veredicto == esperado else '!! '}{n:24} {veredicto:10} {detalle}")
        print(f"      detector declarado: {detector}")
    despues = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print(f"\ngit status igual antes y despues: {antes.stdout == despues.stdout}")
    print(f"mutantes con veredicto inesperado: {inesperados}")
    return 1 if inesperados else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
