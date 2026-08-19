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


#: **Un mutante se declara por TEXTO, asi que renombrar una constante lo despega
#: sin que nada avise.** Ha pasado tres veces en esta fase: `p3-rc-cero-siempre` y
#: `p1-suelo-no-leido` quedaron en NO APLICA al tocar sus lineas. Lo unico que lo
#: caza es que el arnes distinga NO APLICA de SOBREVIVE --confundirlos contaria
#: como muerto un mutante que nunca corrio-- y que la campana se ejecute despues
#: de cada cambio, no antes.
#:
#: `nombre -> (fichero, original, mutado, bancos, detector, esperado)`. El quinto
#: campo es el que el v2 exige --**qué test tiene que morir**-- y el sexto es lo
#: que el subsistema 62 obligó a añadir: **P4, P5 y P6 viven en un banco que el CI
#: no corre**, así que sus mutantes no pueden morir en la batería por mucho que el
#: defecto sea real. Declararlo es más honesto que contar como muerto lo que no
#: corre, y deja el hueco a la vista: quien quiera cerrarlo tiene que meter el
#: banco en el CI o escribir un detector barato.
MUTANTES = {
    # --- P1: la puerta lee el suelo -----------------------------------------
    # El defecto que el panel midió: `veredicto()` leía el suelo 0 veces, así que
    # el sabotaje declarado --multiplicarlo por 4-- daba veredictos idénticos.
    # Este mutante devuelve la regla vieja, la de antes de la Fase 17.
    "p1-suelo-no-leido": (
        "benchmarks/s13_cierre.py",
        '        "cumple_mediana": (por_cociente and por_absoluto) if valido else None,',
        '        "cumple_mediana": p50_ms <= PRESUPUESTO_MS,',
        ["tests/test_slice.py"],
        "test_el_SABOTAJE_DEL_SUELO_cambia_el_veredicto",
        "MUERE",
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
        "SUELO_MUESTRA = 30_000\nSUELO_FLOPS = 5_760_000",
        "SUELO_MUESTRA = 240_000\nSUELO_FLOPS = 46_080_000",
        ["tests/test_publicabilidad.py"],
        "test_ninguna_puerta_se_cierra_en_SILENCIO",
        "MUERE",
    ),
    # --- P3: el banco sale rojo si no aprueba --------------------------------
    "p3-rc-cero-siempre": (
        "benchmarks/s13_cierre.py",
        '    raise SystemExit(0 if v["estado"] == ESTADO_APROBADO else 1)',
        "    raise SystemExit(0)",
        ["tests/test_slice.py"],
        "test_el_banco_sale_ROJO_si_no_es_SUPERADO",
        "MUERE",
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
        "SOBREVIVE",
    ),
    "CONTROL-suelo-mismo-trabajo": (
        "games/colonia/__main__.py",
        "SUELO_ITERACIONES = 96",
        "SUELO_ITERACIONES = 48 + 48",
        ["tests/test_publicabilidad.py"],
        "ninguno: mismo trabajo escrito de otra forma",
        "SOBREVIVE",
    ),
    # --- Subsistema 62 --------------------------------------------------------
    # **El defecto que la Fase 15 cometió y la 16 arregló**: publicar el suelo
    # desde el retorno de la sonda en vez de desde la constante, o sea que vuelve
    # a perseguir al frame. Su detector es P4 del banco, no un test.
    "p5-suelo-espejo": (
        "games/colonia/__main__.py",
        "    iters = SUELO_ITERACIONES",
        "    iters = _iters_de_la_sonda",
        ["tests/test_publicabilidad.py"],
        # **Declaré que sobreviviría y la campaña me corrigió.** Lo caza un test
        # que escribió la Fase 16 --compara el `suelo_iteraciones` publicado
        # contra la constante-- y que nadie había relacionado con este defecto.
        # El banco (P4) también lo vería, pero la batería llega antes.
        "test_lo_publicado_sale_de_la_CONSTANTE (Fase 16) · y P4 del banco",
        "MUERE",
    ),
    # **P4: la ventana, que la revision marco como criterio sin mutante.**
    "p4-ventana-a-medida": (
        "benchmarks/s17_suelo.py",
        "VENTANA_MAX = 0.67",
        "VENTANA_MAX = 2.0",
        ["tests/test_publicabilidad.py"],
        "test_la_ventana_es_la_que_el_diseno_declara",
        "MUERE",
    ),
    # **P7: el indulto por texto.** La primera carga de prueba de `ratificada` era
    # `assert entrada.get("margen")`, o sea verdad de cadena: la revision indulto
    # `partida_ecs_3ms` con 26 caracteres y 0 fallos.
    "p7-margen-de-palabra": (
        "tests/test_publicabilidad.py",
        '            "medido 2026-08-18 a 512^2: cadena TGA 10,94 ms y PNG 420,42 contra "',
        '            "porque si, y punto. "',
        ["tests/test_publicabilidad.py"],
        "test_cada_entrada_describe_algo_que_EXISTE",
        "MUERE",
    ),
    # **La corrección por el control nulo de P6.** Sin ella, el banco publicaría
    # la alternancia propia del motor --4,6 % medido-- como contaminación del
    # bloque. Este sí tiene detector barato, porque es una función pura.
    "p6-sin-control-nulo": (
        "benchmarks/s17_suelo.py",
        "    return statistics.median(real) / statistics.median(nulo), lo, hi",
        "    return statistics.median(real), lo, hi",
        ["tests/test_publicabilidad.py"],
        "test_la_correccion_de_P6_divide_por_su_control",
        "MUERE",
    ),
}

#: **Los criterios de la fase SIN mutante, y por que.** La revision midio que 5 de
#: 10 no lo tenian mientras los commits publicaban «5 muertos»: declararlos aqui
#: es lo que impide que «5 de 5 mueren» se lea como «los diez estan cubiertos».
SIN_MUTANTE = {
    "P8": "vive en `s18_escalada.py`, que el CI no corre; su defecto se caza reejecutando",
    "P9": "idem: la ablacion es del banco, no de la bateria",
    "P10": "es prosa con estimacion, no un mecanismo ejecutable: no hay que mutar",
}


def main(solo: str | None = None) -> int:
    arnes = _arnes()
    import subprocess

    antes = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print("== mutantes de los criterios de la Fase 17 (subsistema 61) ==\n")
    inesperados = 0
    for nombre, entrada in MUTANTES.items():
        fichero, viejo, nuevo, bancos, detector = entrada[:5]
        # **El esperado se declara, no se infiere del nombre.** Inferirlo obligaba
        # a que todo lo que no fuera control muriera, y hay defectos reales cuyo
        # detector no está en la batería: contarlos como fallo del arnés o
        # esconderlos son las dos formas de mentir aquí.
        esperado = (
            entrada[5]
            if len(entrada) > 5
            else ("SOBREVIVE" if nombre.startswith("CONTROL") else "MUERE")
        )
        if solo and solo not in nombre:
            continue
        n, veredicto, detalle = arnes.corre(nombre, fichero, viejo, nuevo, bancos)
        if veredicto != esperado:
            inesperados += 1
        print(
            f"  {'ok ' if veredicto == esperado else '!! '}{n:24} {veredicto:10} "
            f"(esperado {esperado}) {detalle}"
        )
        print(f"      detector declarado: {detector}")
    despues = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print(f"\ngit status igual antes y despues: {antes.stdout == despues.stdout}")
    print(f"mutantes con veredicto inesperado: {inesperados}")
    print(f"criterios SIN mutante, declarados: {len(SIN_MUTANTE)} de 10")
    for cid, motivo in SIN_MUTANTE.items():
        print(f"  {cid}: {motivo}")
    return 1 if inesperados else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
