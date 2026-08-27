"""`U10` — la campaña de mutantes de la Fase 22, contra el camino escalar.

**Existe por un número de la revisión adversarial**: sembrados 15 mutantes en el
camino escalar, **7 sobrevivían a la batería completa**. Este fichero vuelve a
hacer la pregunta después de los cuatro bloques de arreglos, y la respuesta se
ejecuta en vez de suponerse.

Reusa el arnés de `m59_mutantes.py` —el de la Fase 16, con sus cuatro defectos ya
arreglados— igual que `m63`. No se escribe el quinto arnés: el panel de la Fase
17 midió que cuatro copias sin una línea en común arrastraron cada una sus
propias trampas.

    uv run python benchmarks/u10_mutantes.py [subcadena]

## Qué es un mutante bueno aquí

Uno que **revierta un arreglo de esta fase**. No sirve inventar un defecto que
nadie cometió: lo que hay que saber es si los criterios que se escribieron cazan
lo que decían cazar. Por eso casi todos los de abajo son literalmente el código
que estaba escrito antes de la revisión.

## El resultado, ejecutado

    17 mutantes corridos, 17 con el veredicto esperado

      12 MUEREN     (los 12 que revierten un arreglo de la fase)
       5 SOBREVIVEN  2 controles no-op
                     1 reescritura equivalente (`e8`)
                     1 de coste, no de resultado (`e7`: `U6` lo publica)
                     1 EQUIVALENTE medido (`e3`: ver su comentario)

**Y encontrar los detectores costó cerrar dos huecos reales**, que es para lo que
sirve la campaña:

- `e6-transporte-pegajoso` sobrevivía a la **batería completa** —2.000 tests,
  cero fallos— y no era equivalente: el cuerpo acaba en **x=2,000 en vez de
  1,000**. Ningún banco visitaba su régimen —`set_transform` una vez y `step`
  dos— porque todos llaman a `set_transform` una vez por frame, y ahí `_consume`
  es redundante. Cerrado con `TestU3ElDeltaNoEsPEGAJOSO`.
- `p2-plataforma-en-la-constante` sobrevivía a `U9`, el criterio escrito
  expresamente para cazarlo. `U9` detectaba que la casa del `.glb` afectaba a
  *algo* —el guion la persigue, y eso mueve observables por otra vía—, no que la
  plataforma estuviera donde el fichero dice. Cerrado publicando
  `ScalarDynamicWorld.source_origin`, que lo dice **el motor** y no la cuenta que
  el bucle lleva en Python.

Los dos son el mismo defecto de criterio catalogado en este proyecto: el banco
que no visita el régimen, y el observable que escribe quien lo juzga.

## Cada mutante declara su detector, y su veredicto esperado

Requisito heredado de `m63`: inferir el esperado del nombre obliga a que todo lo
que no sea control muera, y hay defectos reales cuyo detector no está en la
batería. Contarlos como fallo del arnés o esconderlos son las dos formas de
mentir aquí.
"""

import importlib.util
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]

#: Este arnés también se descubre a sí mismo (ver `m59_mutantes.PUERTAS`).
PUERTAS = {
    "u10/mutantes": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
}


def _arnes():
    """El de la Fase 16, cargado por ruta. No se copia: se llama."""
    ruta = RAIZ / "benchmarks" / "m59_mutantes.py"
    spec = importlib.util.spec_from_file_location("m59_mutantes", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


COLISION = "src/engine/collision/resolve.py"
DINAMICO = "src/engine/collision/dynamic.py"
GLTF = "src/engine/assets/gltf.py"

#: `nombre -> (fichero, original, mutado, bancos, detector, esperado)`.
MUTANTES = {
    # ======================= el camino escalar =============================
    # El alcance de mas que el slice destapo publicando 333 pares en vez de 270.
    "e1-pared-con-piel": (
        COLISION,
        "        reach = radius\n        fuera: list[int] = []",
        "        reach = radius + SUPPORT_SKIN\n        fuera: list[int] = []",
        ["tests/test_consultas_escalares.py"],
        "TestU4LasParedesContraLaFuerzaBruta::test_el_conjunto_coincide_con_la_fuerza_bruta",
        "MUERE",
    ),
    # La rama de contacto antes de la contencion XZ: 1.951 alturas equivocadas.
    "e2-extreme-sin-contencion": (
        COLISION,
        "            if _inside_xz(a, b, c, x, z):",
        "            if False and _inside_xz(a, b, c, x, z):",
        ["tests/test_consultas_escalares.py", "tests/test_escalar_dinamico.py"],
        "U4 y el barrido de nivel de U3",
        "MUERE",
    ),
    # **Mutante EQUIVALENTE, y declarado como tal despues de medirlo.**
    #
    # El desempate por distancia entro para arreglar 72 discrepancias de apoyo,
    # y eso era cierto cuando entro. Despues, el arreglo de `_pick_support`
    # -recorrer `contacts_within`, o sea TODOS los contactos al alcance en vez
    # de uno por fuente- absorbio ese trabajo, y el desempate dejo de cambiar
    # nada. Tres medidas independientes:
    #
    #   barrido de 100.800 posiciones del nivel real, 16.813 con contacto:
    #     el desempate cambia la respuesta en **0**
    #   484 cuerpos x 45 frames: posicion, fuente, `slope_deg` y punto de
    #     apoyo **identicos** con y sin el
    #   la BATERIA COMPLETA -2.000 tests-: **0 fallos**
    #
    # Que sobreviva no es un hueco de cobertura: es que no hay nada que cubrir.
    # **No se retira igualmente**, y eso es deliberado: «no encontre un caso» no
    # es «no existe ninguno», y el coste esta cronometrado en x1,00. Queda como
    # pregunta abierta declarada, que es mas honesto que borrarlo por corazonada
    # o que fingir que un criterio lo vigila.
    "e3-desempate-sin-distancia": (
        COLISION,
        "            if d2 < best_d2 or (d2 == best_d2 and best_t >= 0 and t < best_t):",
        "            if d2 < best_d2:",
        ["tests/test_escalar_dinamico.py", "tests/test_apoyo.py"],
        "ninguno: es EQUIVALENTE desde el arreglo de `_pick_support`. Ver arriba",
        "SOBREVIVE",
    ),
    # **El grave**: restar la velocidad DENTRO del bucle de subpasos. Se simula
    # por el camino barato --desalinear la integracion-- porque el original no es
    # una linea sino un bloque movido, y un mutante por texto no puede moverlo.
    "e4-subpasos-desalineados": (
        DINAMICO,
        # **El ancla es el docstring del ESCALAR**, que es único. La firma sola
        # aparece dos veces —los dos mundos la comparten— y el arnés la marcó
        # `NO APLICA`, que es exactamente lo que tiene que hacer: confundir
        # «no se aplicó» con «sobrevivió» contaría como muerto lo que no corrió.
        "        substeps: int | None = None,\n        v_limit: float = V_MAX,\n"
        "        v_max_fall: float = V_MAX_FALL,\n        stats: dict | None = None,\n"
        "    ):\n"
        '        """Un frame: transportar, integrar en subpasos, resolver y recalcular.\n\n'
        "        **Mismo orden que `DynamicWorld.step`, y el orden es el contrato.**",
        "        substeps: int | None = 1,\n        v_limit: float = V_MAX,\n"
        "        v_max_fall: float = V_MAX_FALL,\n        stats: dict | None = None,\n"
        "    ):\n"
        '        """Un frame: transportar, integrar en subpasos, resolver y recalcular.\n\n'
        "        **Mismo orden que `DynamicWorld.step`, y el orden es el contrato.**",
        ["tests/test_escalar_dinamico.py"],
        "U3::test_el_barrido_del_nivel_real_no_se_descalza",
        "MUERE",
    ),
    # El segundo deslizamiento, el que sostiene contra la pared.
    "e5-sin-deslizar-contra-el-cercano": (
        DINAMICO,
        # Ancla en `_exit_direction`, que sólo aparece en el PRIMER
        # deslizamiento: la línea de `into` sola sale dos veces.
        "            nx, ny, nz, _dist = self._exit_direction("
        "contact, point[0], point[1], point[2])\n"
        "            speed = speeds[row]\n"
        "            into = speed[0] * nx + speed[1] * ny + speed[2] * nz\n"
        "            if into < 0.0:",
        "            nx, ny, nz, _dist = self._exit_direction("
        "contact, point[0], point[1], point[2])\n"
        "            speed = speeds[row]\n"
        "            into = speed[0] * nx + speed[1] * ny + speed[2] * nz\n"
        "            if False and into < 0.0:",
        ["tests/test_escalar_dinamico.py"],
        "U3::test_el_barrido_del_nivel_real_no_se_descalza",
        "MUERE",
    ),
    # El delta pegajoso: sin `_consume` se reaplica cada frame.
    "e6-transporte-pegajoso": (
        DINAMICO,
        "        self._transported = moved\n        self._consume()",
        "        self._transported = moved",
        ["tests/test_escalar_dinamico.py"],
        "U3::TestU3ElDeltaNoEsPEGAJOSO::test_el_segundo_step_no_reaplica_el_delta",
        "MUERE",
    ),
    # El atajo muerto de la capsula degenerada, que `U6` ahora cronometra.
    "e7-capsula-atajo-por-identidad": (
        COLISION,
        "        if lo == hi or best_d2 == 0.0:",
        "        if lo is hi or best_d2 == 0.0:",
        ["tests/test_capsula_coste.py"],
        "ninguno: el resultado no cambia, solo el COSTE. U6 lo publica, no lo cierra",
        "SOBREVIVE",
    ),
    # El mando pintado: atar el valor por omision en la firma otra vez.
    "e8-support-ny-atado-en-la-firma": (
        DINAMICO,
        "        # Igual que en el vectorizado: resuelto en la llamada, no en la firma.\n"
        "        self._support_ny = SUPPORT_NY if support_ny is None else float(support_ny)",
        "        # Igual que en el vectorizado: resuelto en la llamada, no en la firma.\n"
        "        self._support_ny = float(SUPPORT_NY if support_ny is None else support_ny)",
        ["tests/test_apoyo.py"],
        "ninguno: es el MISMO comportamiento escrito de otra forma",
        "SOBREVIVE",
    ),
    # ======================= las puertas del importador ====================
    "g1-sin-cota-de-anidamiento": (
        GLTF,
        "            _check_json_depth(raw_json)\n",
        "",
        ["tests/test_gltf_puertas.py"],
        "TestChunkJsonHondo::test_la_cota_salta_antes_de_parsear",
        "MUERE",
    ),
    "g2-import_scene-sin-extensiones": (
        GLTF,
        '    _check_extensions(gltf)\n    nodes = gltf.get("nodes", [])\n'
        "    instancias = scene_instances(gltf)",
        '    nodes = gltf.get("nodes", [])\n    instancias = scene_instances(gltf)',
        ["tests/test_gltf_puertas.py"],
        "TestExtensionesEnTodasLasPuertas::test_las_tres_puertas_rechazan_una_extension_requerida",
        "MUERE",
    ),
    "g3-sin-respaldo-sin-scenes": (
        GLTF,
        '    if not instancias and not gltf.get("scenes"):',
        '    if False and not instancias and not gltf.get("scenes"):',
        ["tests/test_gltf_puertas.py"],
        "TestGlbSinEscena::test_import_scene_no_pierde_las_mallas",
        "MUERE",
    ),
    "g4-indice-de-nodo-sin-validar": (
        GLTF,
        "        if not 0 <= node_index < len(nodes):",
        "        if False and not 0 <= node_index < len(nodes):",
        ["tests/test_gltf_puertas.py"],
        "TestIndicesFueraDeRango::test_el_indice_malo_sale_como_AssetError_y_se_nombra",
        "MUERE",
    ),
    "g5-exportador-sin-validar-extras": (
        GLTF,
        '            _check_extras(entry.extras, 1, f"la entrada «{entry.name}»")\n',
        "",
        ["tests/test_gltf_puertas.py"],
        "TestExtrasAlEscribir::test_el_exportador_rechaza_lo_que_no_es_JSON",
        "MUERE",
    ),
    # ======================= el producto ===================================
    "p1-salto-por-la-vertical": (
        "games/plataformas/__main__.py",
        "            apoyado = bool(contactos) and contactos[0] is not None",
        "            apoyado = abs(vy) < 0.6",
        ["tests/test_apoyo.py"],
        "TestU5ElProductoUsaESTADefinicion::"
        "test_el_slice_decide_el_salto_con_el_contacto_del_motor",
        "MUERE",
    ),
    "p2-plataforma-en-la-constante": (
        "games/plataformas/__main__.py",
        "                mundo.set_transform("
        "fuente, rigid(None, (casa[0] + offset, casa[1], casa[2])))",
        "                mundo.set_transform(fuente, rigid(None, (20.0 + offset, 0.9, 30.0)))",
        ["tests/test_nodo_dinamico.py"],
        "TestU9LaPosicionDelNodoEsUnDatoVIVO::test_desplazar_el_nodo_mueve_los_observables",
        "MUERE",
    ),
    # ======================= los controles =================================
    # Un arnes donde todo muere no distingue nada.
    "CONTROL-parentesis": (
        COLISION,
        "        reach = radius\n        fuera: list[int] = []",
        "        reach = (radius)\n        fuera: list[int] = []",
        ["tests/test_consultas_escalares.py"],
        "ninguno: es un no-op y tiene que sobrevivir",
        "SOBREVIVE",
    ),
    "CONTROL-mismo-alcance-de-otra-forma": (
        DINAMICO,
        "        reach = radius + SUPPORT_SKIN\n        for row, point in enumerate(points):",
        "        reach = SUPPORT_SKIN + radius\n        for row, point in enumerate(points):",
        ["tests/test_escalar_dinamico.py"],
        "ninguno: la suma es conmutativa en float para estos dos valores",
        "SOBREVIVE",
    ),
}

#: **Lo que NO tiene mutante, y por qué.** Declararlo es lo que impide que «13 de
#: 13 mueren» se lea como «la fase entera está cubierta».
SIN_MUTANTE = {
    "U1": "es un cociente de tiempo; un mutante que lo mate mide la máquina, no el motor",
    "U2": "su mecanismo ES una trampa sobre `np`: mutarlo sería mutar el banco",
    "U6": "publica un coste, no cierra una puerta. `e7` está declarado SOBREVIVE por eso",
    "el asset cocinado": "su saboteador ya vive dentro del criterio y muta la receta en memoria",
}


def main(solo: str | None = None) -> int:
    arnes = _arnes()
    import subprocess

    antes = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print("== mutantes del camino escalar y sus puertas (Fase 22) ==\n")
    inesperados = 0
    corridos = 0
    for nombre, entrada in MUTANTES.items():
        fichero, viejo, nuevo, bancos, detector, esperado = entrada
        if solo and solo not in nombre:
            continue
        n, veredicto, detalle = arnes.corre(nombre, fichero, viejo, nuevo, bancos)
        corridos += 1
        if veredicto != esperado:
            inesperados += 1
        print(
            f"  {'ok ' if veredicto == esperado else '!! '}{n:34} {veredicto:10} "
            f"(esperado {esperado}) {detalle}"
        )
        print(f"      detector declarado: {detector}")
    despues = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print(f"\ngit status igual antes y despues: {antes.stdout == despues.stdout}")
    print(f"mutantes corridos: {corridos} de {len(MUTANTES)}")
    print(f"mutantes con veredicto inesperado: {inesperados}")
    print(f"piezas SIN mutante, declaradas: {len(SIN_MUTANTE)}")
    for pieza, motivo in SIN_MUTANTE.items():
        print(f"  {pieza}: {motivo}")
    return 1 if inesperados else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
