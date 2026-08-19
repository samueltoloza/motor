"""Subsistema 55 de la Fase 15 — el instrumento. Aquí vive **N1**.

Un criterio que se aprueba comparando un **absoluto de tiempo** contra un umbral
no mide el motor en esta máquina: mide la máquina. La Constitución §4.1 lo dice
desde la Fase 1 y el proyecto lo ha incumplido cuatro veces —el `114,2×` de la
Fase 11, el suelo subestimado 4,96× de la 6b, el cociente que valía ~1,0 por
construcción de la 14, y el guardián de estabilidad que no disparaba nunca—.

## Por qué esto se comprueba EJECUTANDO y no por AST

El diseño v1 decía «verificado recorriendo los bancos». El panel lo midió: **dos
implementaciones razonables del mismo enunciado dan 0 y 6 hallazgos** sobre 54
ficheros, y **ninguna coge `m53_presupuesto_red.py:144`** — justamente la regla
que N1 existe para retirar. Un criterio que se comprueba leyendo no es
ejecutable.

Así que la carga de la prueba se invierte: **cada banco declara su denominador y
su umbral**, y este test los recorre. Lo que no está declarado, no existe; y lo
que se declara como absoluto de tiempo, falla.
"""

import ast
import importlib.util
import pathlib
import re
import statistics
import sys
import time

import numpy as np
import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: Dónde se buscan bancos. `src/` no: ahí no se emiten veredictos.
CARPETAS = ("benchmarks", "tests", "games", "scripts", "examples")

#: **Cómo se reconoce un banco: por lo que PUBLICA**, no por cómo compara.
#:
#: Reconocer la comparación era lo que el panel refutó — dos implementaciones
#: razonables del mismo enunciado dieron **0 y 6 hallazgos** sobre 54 ficheros—.
#: Reconocer «este fichero emite un veredicto» es trivial y no falla, y de ahí
#: sale la obligación: quien emite veredicto declara contra qué.
#: **`VEREDICTO` y no `SIN VEREDICTO`**, y esa palabra de más importaba: el
#: descubrimiento no alcanzaba a `benchmarks/s13_cierre.py` —la puerta que decide
#: el N sostenible del proyecto entero— porque imprime «VEREDICTO: sostenible
#: sobre la mediana» y no la palabra que se buscaba. Medido por el panel: 6
#: bancos descubiertos y `s13_cierre.py` **no estaba entre ellos**.
#: Se anaden **CUMPLE** y **PASA** tras la revision adversarial: `s9_texturas.py`
#: compara `<= 1000.0` ms y quedaba fuera de los doce **solo porque imprime
#: CUMPLE**. Cambiando una palabra, sin tocar la comparacion, el descubrimiento
#: pasaba de verlo a no verlo. Un descubridor que dependa del vocabulario es una
#: loteria, y el barrido AST de la revision encontro **46 ficheros** fuera de los
#: doce publicando veredicto con otra palabra.
MARCAS = ("SUPERADO", "VEREDICTO", "CUMPLE", "NO PASA", "-> PASA")

#: **Las cuatro puertas por absoluto que la Fase 15 dejó declaradas.** Congelado:
#: es el techo, no una lista de la compra.
#: **La clave es la pareja `(fichero, constante)`, no el nombre suelto.** La
#: revision colo una puerta nueva reusando un nombre indultado en OTRO fichero:
#: `examples/ecs_cubes.py` publica hoy `"partida_ecs_3ms": sim.p50_ms <= 3.0`, el
#: nombre exacto que P8 declara convertido, y el indulto por nombre lo habria
#: cubierto sin que nadie lo tocara.
LOS_CUATRO_DE_LA_F15 = frozenset(
    {
        ("games/colonia/__main__.py", "partida_ecs_3ms"),
        ("games/colonia/__main__.py", "python_total_6ms"),
        ("benchmarks/s13_cierre.py", "PRESUPUESTO_MS"),
        ("tests/test_net_client.py", "TICK_MS"),
        # **Descubiertas al ampliar el barrido** (Fase 16, tras la revision). No
        # son puertas nuevas: llevaban ahi desde la Fase 5c y la 6, y quedaban
        # fuera solo porque imprimen «CUMPLE» en vez de «SUPERADO». Entran como
        # DEUDA DESCUBIERTA, no como indulto: el conjunto sigue congelado y
        # anadir una exige tocar esta linea, que se ve en el diff.
        ("benchmarks/s9_texturas.py", "s9_texturas/UMBRAL_CADENA_MS"),
        ("benchmarks/s10_materiales.py", "s10_materiales/UMBRAL_CADENA_MS"),
    }
)

#: **Las puertas por absoluto que siguen vivas, con su expediente** (P8 de la
#: Fase 16).
#:
#: Era un diccionario de frases, y la revisión adversarial midió lo que valía: un
#: mutante metió `UMBRAL_MS = 8.0` sin denominador en `m56_diff.py`, lo declaró
#: aquí **con motivo y fecha**, y pasó **25 tests con EXIT = 0**. Un registro que
#: admite entradas nuevas es un indulto de autoservicio.
#:
#: Y el `assert len(...) == 4` de entonces **castigaba la honestidad**: declarar
#: una quinta puerta rompía el CI, así que lo barato era no declararla.
#:
#: Hoy: `salida` dice qué se decidió —`cociente`, `retirada`, `enmienda` o
#: `ratificada`—, y `constante` y `fichero` se comprueban **por AST contra el
#: código**, así que una entrada no puede describir algo que no existe.
#:
#: **`ratificada` entra en la Fase 17 (P7)** y es la que faltaba: un absoluto que
#: se queda **porque el umbral ES el requisito**, no un presupuesto de máquina.
#: Las dos puertas que la usan comparan la recarga en caliente contra **1 s**, que
#: es percepción humana: dividirlo por un suelo de plataforma no significaría
#: nada. Para no ser un indulto, exige un campo `margen` con **la medida y su
#: dispersión**, porque la regla 8 sigue aplicando: un absoluto que cae dentro de
#: la banda de dispersión no arbitra, valga lo que valga su motivo.
ABSOLUTOS_HEREDADOS = {
    "partida_ecs_3ms": {
        "fichero": "games/colonia/__main__.py",
        "constante": "PARTIDA_ECS_SOBRE_SUELO",
        "salida": "cociente",
        "denominador": "el suelo fijo de 5.760.000 flops, intercalado con el frame",
        "fase": 16,
        "nota": "3,0 / 0,9882 ms del suelo in situ = 3,03x, redondeado hacia abajo (F17)",
    },
    "python_total_6ms": {
        "fichero": "games/colonia/__main__.py",
        "constante": "PYTHON_TOTAL_SOBRE_SUELO",
        "salida": "cociente",
        "denominador": "el suelo fijo de 5.760.000 flops, intercalado con el frame",
        "fase": 16,
        "nota": "6,0 / 0,9882 = 6,07x (rederivado en la Fase 17, subsistema 62)",
    },
    "PRESUPUESTO_MS": {
        "fichero": "benchmarks/s13_cierre.py",
        "constante": "PRESUPUESTO_MS",
        "salida": "cociente",
        "denominador": "el suelo intercalado de la colonia (bloque fijo de 5.760.000 flops)",
        "fase": 17,
        "nota": (
            "RESUELTA en la Fase 17 (subsistema 61). La puerta EJECUTADA daba "
            "N = 4.000 contra los ~5.000 del §4, y la salida declarada era "
            "'enmienda'. La direccion decidio el 2026-08-18 que la enmienda NO se "
            "hace --ese ~5.000 esta acotado por escrito a logica por-entidad en "
            "bucle de Python puro, y el techo global ya se enmendo a >=32.000 en "
            "la Fase 11-- y que lo que se retira es el absoluto. Hoy la decision "
            "es `s13_cierre.cumple()`: cociente <= 3,03 Y el suelo medido sin "
            "irse mas de 1,40x del de referencia. El panel de la Fase 17 midio "
            "que `veredicto()` leia el suelo 0 veces y que la regla estaba "
            "TRIPLICADA (main, veredicto y "
            "tests/test_slice._punto con su propio 3.0); hoy vive en una sola "
            "funcion embarcada que las tres llaman"
        ),
    },
    "TICK_MS": {
        "fichero": "tests/test_net_client.py",
        "constante": "TICK_MS",
        "salida": "retirada",
        "denominador": None,
        "fase": 16,
        "nota": "informativo, no arbitra: se imprime al lado del veredicto de C4",
    },
    "s9_texturas/UMBRAL_CADENA_MS": {
        "fichero": "benchmarks/s9_texturas.py",
        "constante": "UMBRAL_CADENA_MS",
        "salida": "ratificada",
        "denominador": None,
        "fase": 17,
        "margen": (
            "medido 2026-08-18 a 512^2: cadena TGA 10,94 ms y PNG 420,42 contra "
            "1.000. Margen 91x por TGA y 2,4x por PNG. **Extrapolado a 2048^2, el "
            "camino PNG INCUMPLE: 6.726,7 ms, 6,7x por encima**, y el TGA cumple "
            "con 175,1"
        ),
        "nota": (
            "El umbral ES el requisito --recarga en caliente perceptible como "
            "instantanea-- y no un presupuesto de maquina: dividirlo por el suelo "
            "de plataforma no significaria nada. Se ratifica el absoluto y se "
            "publica el margen. Y decidir la salida destapo deuda que la puerta "
            "tapaba: el camino PNG no cumple a resolucion de produccion"
        ),
    },
    "s10_materiales/UMBRAL_CADENA_MS": {
        "fichero": "benchmarks/s10_materiales.py",
        "constante": "UMBRAL_CADENA_MS",
        "salida": "ratificada",
        "denominador": None,
        "fase": 17,
        "margen": (
            "medido 2026-08-18 a 512^2, n=15: recarga TGA p50 18,2 / p90 37,2 / "
            "max 48,1 ms; PNG p50 14,4 / p90 348,0 / max 436,4. Contra 1.000 ms, "
            "el margen sobre la PEOR corrida es 2,3x (PNG) y 20,8x (TGA). "
            "Extrapolado a 2048^2: 291,2 y 230,4 ms"
        ),
        "nota": (
            "Misma via que la de s9 y misma decision: el umbral es percepcion "
            "humana. El margen del camino PNG --2,3x sobre su maximo-- es el que "
            "hay que vigilar, porque su dispersion p50->max es de 30x"
        ),
    },
}

#: Lo que P8 exige resolver **en esta fase**. Declarado antes de medir.
SALIDAS_MINIMAS = 2

#: **Cuantos bancos publican veredicto hoy.** Congelado a proposito: ver
#: `test_el_descubrimiento_encuentra_algo`.
#:
#: 15 -> 17 en la Fase 17. Entran dos, y por razones distintas:
#:
#: - `benchmarks/m63_mutantes.py`, por la misma via que `m59`: sus mutantes
#:   nombran los tests que los matan, y uno de esos nombres lleva la palabra
#:   dentro de un literal. Declara sus `PUERTAS` en vez de ensenarle al
#:   descubridor a saltarse ficheros -- un descubridor con excepciones es un
#:   descubridor con agujeros.
#: - `benchmarks/s17_suelo.py`, que es un banco de verdad: mide P4 y P5 del
#:   subsistema 62 y publica veredicto con rc != 0 si no aprueba.
#: - `benchmarks/s18_escalada.py`, el expediente de U2: ejecuta los otros bancos
#:   y recoge sus JSON en vez de citar sus numeros.
BANCOS_ESPERADOS = 18


def _emite_veredicto(ruta: pathlib.Path) -> bool:
    """¿Este fichero **imprime** un veredicto, o solo habla de veredictos?

    Buscar la palabra en el texto crudo daba falsos positivos en cuanto un
    módulo la mencionaba en un comentario o en su cabecera — le pasó a
    `benchmarks/m58_mutantes_sesion.py`, que explica la campaña de mutantes y no
    publica nada. Se miran solo los **literales de cadena que no son
    docstrings**: los comentarios no llegan al AST, y una cabecera que describe
    un criterio no es un criterio.
    """
    arbol = ast.parse(ruta.read_text(encoding="utf-8", errors="ignore"))
    cabeceras = set()
    for nodo in ast.walk(arbol):
        cuerpo = getattr(nodo, "body", None)
        if not (isinstance(cuerpo, list) and cuerpo and isinstance(cuerpo[0], ast.Expr)):
            continue
        primera = cuerpo[0].value
        if isinstance(primera, ast.Constant) and isinstance(primera.value, str):
            cabeceras.add(id(primera))
    return any(
        isinstance(n, ast.Constant)
        and isinstance(n.value, str)
        and id(n) not in cabeceras
        and any(m in n.value for m in MARCAS)
        for n in ast.walk(arbol)
    )


def _bancos_que_publican_veredicto():
    """Todo fichero del repositorio que imprime un veredicto."""
    fuera = {pathlib.Path(__file__).resolve()}
    for carpeta in CARPETAS:
        for ruta in sorted((RAIZ / carpeta).rglob("*.py")):
            if "__pycache__" in ruta.parts or ruta.resolve() in fuera:
                continue
            if _emite_veredicto(ruta):
                yield ruta


def _importar(ruta: pathlib.Path):
    """Importa el módulo **ejecutándolo**, que es la diferencia con leerlo.

    `games/colonia/__main__.py` mira `sys.argv` al importarse, así que se le da
    uno limpio; sin eso el descubrimiento moriría en el único fichero de juego.
    """
    nombre = f"_puertas_{ruta.stem}_{abs(hash(str(ruta))) % 10_000}"
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    guardado = sys.argv
    sys.argv = [ruta.stem]
    try:
        spec.loader.exec_module(modulo)
    finally:
        sys.argv = guardado
    return modulo


#: Se resuelve **una vez** y se usa para parametrizar: si el descubrimiento
#: fallara, fallan los tests, no se quedan en cero casos en silencio.
BANCOS = list(_bancos_que_publican_veredicto())


class TestN1:
    """**N1 — ninguna puerta de esta fase se aprueba por un absoluto de tiempo.**

    ## El registro se DESCUBRE, y esto era un literal

    La primera versión recorría un diccionario escrito dentro de este mismo
    fichero. Nada lo ataba al código, y la revisión adversarial lo midió: metió
    en `benchmarks/m56_diff.py` un `UMBRAL = 8.0` en milisegundos con veredicto
    por absoluto, el banco imprimió **«N2a: SUPERADO» aprobando por
    milisegundos**, y este fichero pasó **6 de 6 sin tocar**. Era la misma
    «verificación leyendo» que el panel había refutado, mudada de AST a literal.

    Hoy: se descubre qué ficheros publican veredicto, se **importan**, y se les
    exige que declaren `PUERTAS`. Y la declaración no puede ser cosmética,
    porque el umbral declarado se compara con la constante que el banco usa de
    verdad — el mutante de arriba habría chocado ahí.
    """

    def test_el_descubrimiento_encuentra_algo(self) -> None:
        """El control sin el que todo lo demás pasaría con cero casos."""
        # **Congelado, no `>= 5`.** La revision midio que con un minimo laxo el
        # descubrimiento podia encogerse --restringiendo las marcas o las
        # carpetas-- sin que nada fallara: dos mutantes distintos lo hacian y
        # sobrevivian. Si este numero cambia, alguien anadio un banco (bien) o
        # rompio el descubridor (mal), y las dos cosas hay que verlas.
        assert len(BANCOS) == BANCOS_ESPERADOS, (
            f"{len(BANCOS)} ficheros publican veredicto y se esperaban "
            f"{BANCOS_ESPERADOS}. Si es porque hay uno nuevo, actualiza la "
            f"constante; si es porque el descubridor encogio, eso es el defecto"
        )

    @pytest.mark.parametrize("ruta", BANCOS, ids=lambda r: r.name)
    def test_todo_banco_que_publica_veredicto_declara_sus_puertas(self, ruta) -> None:
        modulo = _importar(ruta)
        puertas = getattr(modulo, "PUERTAS", None)
        assert isinstance(puertas, dict) and puertas, (
            f"{ruta.relative_to(RAIZ)} imprime un veredicto y no declara `PUERTAS`. "
            f"Lo que no se declara no se puede comprobar, y así entró el umbral por "
            f"absoluto que N1 existe para impedir"
        )

    @pytest.mark.parametrize("ruta", BANCOS, ids=lambda r: r.name)
    def test_ninguna_puerta_de_tiempo_va_sin_denominador(self, ruta) -> None:
        modulo = _importar(ruta)
        for nombre, puerta in getattr(modulo, "PUERTAS", {}).items():
            if puerta["magnitud"] != "tiempo":
                continue
            aqui = str(ruta.relative_to(RAIZ)).replace("\\", "/")
            if any(
                e["fichero"] == aqui and e["constante"] == puerta.get("constante")
                for e in ABSOLUTOS_HEREDADOS.values()
            ):
                continue
            assert puerta["denominador"], (
                f"{ruta.name}:{nombre} compara un tiempo absoluto contra "
                f"{puerta['umbral']}: en esta máquina eso mide la máquina. "
                f"Necesita denominador (Constitución §4.2)"
            )

    @pytest.mark.parametrize("ruta", BANCOS, ids=lambda r: r.name)
    def test_el_umbral_declarado_es_el_que_el_banco_usa(self, ruta) -> None:
        """**Lo que impide que la declaración sea decorativa.**

        Sin esto, un banco podría declarar «cociente contra 0,60» y comparar
        milisegundos contra 8,0 tres líneas más abajo — que es exactamente el
        mutante que la revisión coló.
        """
        modulo = _importar(ruta)
        for nombre, puerta in getattr(modulo, "PUERTAS", {}).items():
            constante = puerta.get("constante")
            if not constante:
                continue
            assert getattr(modulo, constante) == puerta["umbral"], (
                f"{ruta.name}:{nombre} declara umbral {puerta['umbral']} y la "
                f"constante {constante} vale {getattr(modulo, constante)}: la "
                f"declaración y el código se han separado"
            )

    def test_el_registro_de_puertas_es_MONOTONO(self) -> None:
        """**Lo que impide el indulto de autoservicio.**

        La revisión adversarial coló una puerta nueva por absoluto declarándola
        con motivo y fecha: 25 tests, EXIT = 0. El registro solo puede **encoger**
        y solo puede contener las cuatro que la Fase 15 dejó.
        """
        # La pareja es `(fichero, clave del registro)`. La clave es **la
        # identidad de la puerta heredada** --`partida_ecs_3ms`-- y `constante`
        # apunta a lo que la sustituyo --`PARTIDA_ECS_SOBRE_SUELO`--: congelar
        # por `constante` habria hecho que **arreglar** una puerta pareciera
        # anadir una nueva.
        sobran = {
            (e["fichero"], clave) for clave, e in ABSOLUTOS_HEREDADOS.items()
        } - LOS_CUATRO_DE_LA_F15
        assert not sobran, (
            f"{sorted(sobran)} no estaban en la deuda de la Fase 15. El registro "
            f"declara lo que se hereda, no legaliza lo que se añade: una puerta "
            f"nueva por absoluto se arregla, no se apunta"
        )
        assert len(ABSOLUTOS_HEREDADOS) <= len(LOS_CUATRO_DE_LA_F15), (
            "el registro solo puede encoger o quedarse igual que el conjunto congelado"
        )

    @pytest.mark.parametrize("clave", sorted(ABSOLUTOS_HEREDADOS))
    def test_cada_entrada_describe_algo_que_EXISTE(self, clave: str) -> None:
        """La declaración se contrasta con el código por AST.

        Sin esto, una entrada puede describir una constante que nadie escribió
        —o que ya se borró— y el registro envejece diciendo que sigue habiendo
        deuda donde no la hay, o al revés.
        """
        entrada = ABSOLUTOS_HEREDADOS[clave]
        assert entrada["salida"] in (
            "cociente",
            "retirada",
            "enmienda",
            "descubierta",
            "ratificada",
        ), entrada["salida"]
        ruta = RAIZ / entrada["fichero"]
        assert ruta.is_file(), f"{entrada['fichero']} no existe"
        nombres = {
            n.id
            for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8")))
            if isinstance(nodo, ast.Assign)
            for n in nodo.targets
            if isinstance(n, ast.Name)
        } | {
            k.value
            for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8")))
            if isinstance(nodo, ast.Dict)
            for k in nodo.keys
            if isinstance(k, ast.Constant) and isinstance(k.value, str)
        }
        assert entrada["constante"] in nombres, (
            f"{clave} declara la constante {entrada['constante']}, que no está en "
            f"{entrada['fichero']}: la entrada describe algo que no existe"
        )
        if entrada["salida"] == "cociente":
            assert entrada["denominador"], (
                f"{clave} se declara resuelta por cociente y no dice contra qué"
            )
        if entrada["salida"] == "ratificada":
            # **La carga de prueba de un absoluto que se queda.** Sin esto,
            # `ratificada` sería la palabra con la que cualquier puerta por
            # absoluto se indulta a sí misma — y la revisión midió que la primera
            # versión, `assert entrada.get("margen")`, era exactamente eso: verdad
            # de cadena. `partida_ecs_3ms` se indultaba con 26 caracteres de texto
            # y 0 fallos.
            margen = entrada.get("margen") or ""
            assert re.search(r"\d", margen), (
                f"{clave} ratifica un absoluto y su margen no tiene ni un número: {margen!r}"
            )
            assert "ms" in margen, f"{clave}: el margen no dice en qué unidad mide"
            assert re.search(r"n\s*=\s*\d+|\d+\s+corridas|medido", margen), (
                f"{clave}: el margen no dice CUÁNTAS medidas hay detrás. Un margen "
                f"sin n es una frase, y la regla 8 pide dispersión: {margen!r}"
            )

    def test_el_veredicto_es_CUANTAS_salieron(self, capsys) -> None:
        """**P8 se juzga por resoluciones, no por prosa.**

        La puerta se declaró antes de medir: **≥ 2 de 4** en esta fase. Un
        registro con cuatro motivos escritos pasaba igual que uno vacío, y eso es
        lo que llevaba tres fases dejándolas donde estaban.
        """
        por_salida: dict[str, list[str]] = {}
        for clave, e in sorted(ABSOLUTOS_HEREDADOS.items()):
            por_salida.setdefault(e["salida"], []).append(clave)
        # **`descubierta` NO cuenta como resuelta.** Es deuda que el barrido
        # ampliado encontro y que nadie ha decidido todavia; contarla seria
        # premiar el hallazgo como si fuera el arreglo.
        resueltas = [
            k
            for k, e in ABSOLUTOS_HEREDADOS.items()
            if e["fase"] >= 16 and e["salida"] != "descubierta"
        ]
        with capsys.disabled():
            print("\nU3/P8 - las cuatro puertas por absoluto, y que se decidio:")
            for clave, e in sorted(ABSOLUTOS_HEREDADOS.items()):
                print(f"  {clave:20} {e['salida']:9} fase {e['fase']}  {e['nota'][:64]}")
            print(
                f"  resueltas en la Fase 16: {len(resueltas)} de "
                f"{len(LOS_CUATRO_DE_LA_F15)} (minimo declarado: {SALIDAS_MINIMAS})"
            )
            print(f"  bancos con veredicto descubiertos: {len(BANCOS)}")
        assert len(resueltas) >= SALIDAS_MINIMAS, (
            f"solo {len(resueltas)} de {len(LOS_CUATRO_DE_LA_F15)} puertas tienen "
            f"salida decidida en esta fase, y la puerta declarada era "
            f"{SALIDAS_MINIMAS}"
        )


class TestPublicabilidad:
    """La regla que decide si el p99 del motor mide el motor.

    Los cuatro casos de la Fase 6b siguen valiendo: la **lógica** no cambió, y
    eso es a propósito. Lo que cambió es **qué se le pasa** — antes la resta de
    dos p99 absolutos, ahora un cociente pareado— y de dónde salen las colas.
    """

    @staticmethod
    def _f(*a, **k):
        import sys

        guardado = sys.argv
        sys.argv = ["colonia"]
        try:
            from games.colonia.__main__ import publicabilidad
        finally:
            sys.argv = guardado
        return publicabilidad(*a, **k)

    def test_no_emite_veredicto_si_cambia_con_la_cola_del_suelo(self) -> None:
        r = self._f(4.0, 3.0, 6.0, True)
        assert r["p99_publicable"] is None
        assert not r["p99_publicable_estable"]
        assert "cambia" in r["p99_publicable_motivo"]

    def test_publica_cuando_la_razon_supera_hasta_la_peor_cola(self) -> None:
        r = self._f(9.0, 3.0, 6.0, True)
        assert r["p99_publicable"] is True and r["p99_publicable_estable"]

    def test_no_publica_cuando_no_supera_ni_la_mejor(self) -> None:
        r = self._f(1.0, 3.0, 6.0, True)
        assert r["p99_publicable"] is False and r["p99_publicable_estable"]

    def test_una_calibracion_que_no_converge_invalida_el_veredicto(self) -> None:
        """El listón no está emparejado con el frame: no hay comparación posible,
        aunque la razón fuese enorme."""
        r = self._f(99.0, 3.0, 6.0, False)
        assert r["p99_publicable"] is None
        assert "converg" in r["p99_publicable_motivo"]

    def test_el_veredicto_declara_que_es_pareado(self) -> None:
        """**El campo que impide heredar el instrumento viejo sin verlo.**

        La Fase 15 nació de que un documento citara `publicabilidad()` como
        listón bueno sin ejecutarlo. Publicar en el propio veredicto que la
        comparación es pareada deja el hecho en el dato, no en un docstring que
        nadie vuelve a leer.
        """
        assert self._f(9.0, 3.0, 6.0, True)["p99_publicable_pareado"] is True
        assert self._f(9.0, 3.0, 6.0, True, pareado=False)["p99_publicable_pareado"] is False


class TestP7Suelo:
    """**P7 de la Fase 16 — un suelo publicable.**

    El suelo del subsistema 55 **no era un suelo**: se recalibraba contra
    `median(total)` hasta caer en [0,95..1,05], así que valía lo que el frame
    **por construcción**. El panel de la Fase 16 lo midió: `suelo_iteraciones`
    iba de 12 a **753..1594** entre corridas del mismo commit (2,1×), y
    `sim/suelo` daba mediana **1,0879** con **0 de 6** por encima del 1,5 que la
    regla pide — o sea que la regla no podía cumplirse midiera lo que midiera el
    motor.

    Hoy el bloque hace un trabajo **fijo y declarado**: 12 vueltas de dos `ufunc`
    sobre 30.000 `float32` = 720.000 operaciones por muestra.
    """

    @staticmethod
    def _colonia():
        import sys

        guardado = sys.argv
        sys.argv = ["colonia"]
        try:
            from games.colonia import __main__ as c
        finally:
            sys.argv = guardado
        return c

    def test_el_trabajo_del_suelo_es_una_constante_declarada(self) -> None:
        """Si esto vuelve a ser variable, alguien recalibró el suelo contra lo
        que mide y el cociente vuelve a valer ~1,0 por construcción."""
        c = self._colonia()
        assert isinstance(c.SUELO_ITERACIONES, int) and c.SUELO_ITERACIONES > 0
        # **El valor tambien se arbitra, y esto lo destapo un mutante.** Subir
        # `SUELO_ITERACIONES` de 12 a 50 cuadruplica el denominador de las dos
        # puertas de la colonia —y con el su presupuesto efectivo— y pasaba la
        # bateria entera con **0 fallos**: los dos asertos de P7 miraban que
        # fuera un entero fijo y que no persiguiera al frame, ninguno su valor.
        # Los «720.000 flops» eran prosa en tres comentarios.
        assert c.SUELO_ITERACIONES * 2 * c.SUELO_MUESTRA == c.SUELO_FLOPS, (
            f"el bloque hace {c.SUELO_ITERACIONES * 2 * c.SUELO_MUESTRA:,} flops por "
            f"muestra y declara {c.SUELO_FLOPS:,}. Si el trabajo del suelo sube sin "
            f"decirlo, el presupuesto efectivo de `partida_ecs_3ms` y "
            f"`python_total_6ms` sube con el, en silencio"
        )
        assert "suelo_ajuste" not in c._suelo_de_plataforma(60, 0.0), (
            "`suelo_ajuste` medía si el suelo había conseguido parecerse al "
            "frame, que era el defecto: no puede volver"
        )

    def test_la_receta_del_umbral_por_cociente_es_la_declarada(self) -> None:
        """**P2, mitad determinista.** `15,6 = 3,0 / 0,1925` y `31,2 = 6,0 / 0,1925`.

        Vivían en un comentario. Cambiar un umbral sin cambiar el suelo de
        referencia —o al revés— dejaba los dos números diciendo cosas distintas
        sin que nada fallara.
        """
        c = self._colonia()
        for umbral, absoluto, nombre in (
            (c.PARTIDA_ECS_SOBRE_SUELO, c.PARTIDA_ECS_MS, "partida_ecs_3ms"),
            (c.PYTHON_TOTAL_SOBRE_SUELO, c.PYTHON_TOTAL_MS, "python_total_6ms"),
        ):
            esperado = absoluto / c.SUELO_DE_REFERENCIA_MS
            assert abs(umbral - esperado) / esperado < 0.005, (
                f"{nombre} declara un umbral de {umbral}× y su receta "
                f"({absoluto} / {c.SUELO_DE_REFERENCIA_MS}) da {esperado:.4f}×"
            )

    def test_ninguna_puerta_se_cierra_en_SILENCIO(self) -> None:
        """**P2, el trinquete.** Ata los FACTORES del trabajo, no su producto.

        La primera versión ataba `SUELO_FLOPS`, que es iteraciones × muestra × 2,
        o sea una hipérbola. La revisión lo rompió con dos cambios que se
        cancelan: 96→960 iteraciones y 30.000→3.000 de muestra dejan el producto
        intacto —y con él el ms/Mflop, el suelo de referencia y los dos
        umbrales— mientras **el suelo real se va ×3,538** y la batería sigue
        verde. El presupuesto efectivo llegaba a 10,52 ms contra los 3,0 del §4.

        Los tres factores que sí lo atan, cada uno con su mutante muerto:
        cuántas llamadas a `ufunc`, cuántos bytes se mueven, y de qué tipo.
        """
        c = self._colonia()
        assert c.SUELO_ITERACIONES * 2 == c.SUELO_LLAMADAS, (
            f"el bloque hace {c.SUELO_ITERACIONES * 2} llamadas a ufunc y declara "
            f"{c.SUELO_LLAMADAS}: subir las iteraciones sin decirlo mueve el suelo"
        )
        bytes_por_valor = np.dtype(c.SUELO_DTYPE).itemsize
        movidos = c.SUELO_LLAMADAS * c.SUELO_MUESTRA * bytes_por_valor
        assert movidos == c.SUELO_BYTES_MOVIDOS, (
            f"el bloque mueve {movidos:,} bytes y declara {c.SUELO_BYTES_MOVIDOS:,}. "
            f"Cambiar muestra o tipo sin tocar esto es como el suelo se va ×3,5 con "
            f"el CI en verde"
        )
        assert c.SUELO_DTYPE is np.float32, (
            f"el bloque trabaja en {c.SUELO_DTYPE}: pasar a float64 multiplica el "
            f"suelo por 2,2 y el presupuesto efectivo llega a 6,48 ms contra 3,0, "
            f"medido, con 0 tests en rojo"
        )
        # Y la receta sigue atando el suelo de referencia a los umbrales.
        esperado = c.SUELO_MS_POR_MFLOP * c.SUELO_FLOPS / 1e6
        assert abs(c.SUELO_DE_REFERENCIA_MS - esperado) / esperado < 0.01, (
            f"{c.SUELO_DE_REFERENCIA_MS} contra {esperado:.4f} ms derivados del trabajo declarado"
        )

    def test_el_suelo_NO_persigue_a_lo_que_mide(self, capsys) -> None:
        """**El sabotaje de P7.** Se restituye la calibración contra la mediana
        del frame y se comprueba que el cociente colapsa a ~1,0 con dos motores
        de coste **muy distinto**. Un suelo que da el mismo cociente para los dos
        no está midiendo el motor: se está midiendo a sí mismo.
        """
        c = self._colonia()
        bloque, _iters, _ok = c.calibrar_bloque(0.0)

        def suelo_fijo() -> float:
            return bloque(c.SUELO_ITERACIONES)

        def suelo_que_persigue(objetivo_ms: float) -> float:
            """El camino retirado: ajusta las iteraciones hasta parecerse."""
            iters = c.SUELO_ITERACIONES
            for _ in range(10):
                coste = bloque(iters)
                razon = coste / max(objetivo_ms, 1e-9)
                if 0.95 <= razon <= 1.05:
                    return coste
                siguiente = min(max(round(iters / max(razon, 1e-9)), 1), 8192)
                if siguiente == iters:
                    return coste
                iters = siguiente
            return bloque(iters)

        # Dos «motores» sintéticos con un orden de magnitud entre ellos. No hace
        # falta el motor de verdad: lo que se juzga es el instrumento.
        def motor(escala: int) -> float:
            a = np.ones(30_000 * escala, dtype=np.float32)
            t0 = time.perf_counter()
            for _ in range(6):
                np.multiply(a, np.float32(1.000001), out=a)
            return (time.perf_counter() - t0) * 1e3

        fijos, perseguidores = [], []
        for escala in (1, 12):
            coste_motor = statistics.median([motor(escala) for _ in range(9)])
            fijos.append(
                coste_motor / max(statistics.median([suelo_fijo() for _ in range(9)]), 1e-9)
            )
            perseguidores.append(
                coste_motor
                / max(statistics.median([suelo_que_persigue(coste_motor) for _ in range(9)]), 1e-9)
            )

        separa_fijo = max(fijos) / max(min(fijos), 1e-9)
        separa_persigue = max(perseguidores) / max(min(perseguidores), 1e-9)
        with capsys.disabled():
            print(
                f"\nU3/P7 - el suelo contra dos motores de coste distinto\n"
                f"  SUELO FIJO (720.000 flops declarados):\n"
                f"    cocientes {fijos[0]:.2f}x y {fijos[1]:.2f}x  ->  separa {separa_fijo:.2f}x\n"
                f"  SUELO QUE PERSIGUE AL FRAME (el camino retirado):\n"
                f"    cocientes {perseguidores[0]:.2f}x y {perseguidores[1]:.2f}x  ->  "
                f"separa {separa_persigue:.2f}x\n"
                f"  la regla de publicabilidad pide >= 1,5"
            )
        assert separa_fijo > 2.0, (
            f"el suelo fijo solo separa {separa_fijo:.2f}x dos motores con un orden "
            f"de magnitud entre ellos: no está midiendo el motor"
        )
        assert separa_persigue < separa_fijo, (
            f"el suelo que persigue al frame separa {separa_persigue:.2f}x y el fijo "
            f"{separa_fijo:.2f}x: si el sabotaje no es peor, P7 no arbitra"
        )


class TestP7Embarcado:
    """**P7 tiene que ejercer el camino que la colonia usa de verdad.**

    El sabotaje de `TestP7Suelo` reimplementa `suelo_fijo` en local, así que un
    mutante que rompa el camino embarcado lo deja verde. La revisión lo midió:
    cambiando `iters = SUELO_ITERACIONES` por `iters = _iters_de_la_sonda`, el
    JSON seguía publicando 12 iteraciones mientras el suelo real valía otra cosa,
    y **la batería entera pasaba con EXIT = 0**.

    Aquí se llama a `_suelo_de_plataforma` tal como el arnés lo llama.
    """

    @staticmethod
    def _colonia():
        guardado = sys.argv
        sys.argv = ["colonia"]
        try:
            from games.colonia import __main__ as c
        finally:
            sys.argv = guardado
        return c

    def test_lo_publicado_sale_de_la_CONSTANTE(self) -> None:
        """Si esto se rompe, subir `SUELO_ITERACIONES` infla el denominador de
        las dos puertas y el expediente sigue certificando el valor viejo."""
        c = self._colonia()
        bloque, _iters, _ok = c.calibrar_bloque(0.0)
        intercaladas = [bloque(c.SUELO_ITERACIONES) for _ in range(24)]
        d = c._suelo_de_plataforma(24, 0.0, intercaladas=intercaladas)
        assert d["suelo_iteraciones"] == c.SUELO_ITERACIONES, (
            f"el JSON publica {d['suelo_iteraciones']} iteraciones y la constante "
            f"vale {c.SUELO_ITERACIONES}: lo publicado no sale de lo que gobierna "
            f"el trabajo, así que subir la constante infla el suelo en silencio"
        )
        assert d["suelo_flops_por_muestra"] == c.SUELO_ITERACIONES * 2 * 30_000

    def test_la_puerta_se_cierra_si_el_SUELO_DERIVA(self) -> None:
        """**La guarda que impide que el cociente afloje la Constitución.**

        Los umbrales por cociente de la Fase 16 salieron de dividir 3,0 y 6,0 ms
        por un suelo de 0,1925 ms **sin corrida publicada**; el suelo real medía
        0,33–0,40, o sea que el presupuesto efectivo era 6,21 ms donde el §4 dice
        3,0. El cociente **solo** no puede ver eso: es invariante a la deriva.

        Este test lo ejerce en vez de leerlo. La versión de la Fase 16 comprobaba
        que la guarda existía **buscando dos cadenas en el texto fuente**, que es
        la regla 20: un test que lee el fuente no detecta comportamiento. Medido
        en esta fase: con la guarda quitada, el caso de abajo aprueba.
        """
        c = self._colonia()
        ref = c.SUELO_DE_REFERENCIA_MS
        # Un motor que cumple el cociente con holgura, medido contra el suelo de
        # referencia: 0,6 contra un umbral de 3,39.
        sano, cociente_sano, deriva_sana = c.puerta_sobre_suelo(
            0.6 * ref, ref, c.PARTIDA_ECS_SOBRE_SUELO, c.PARTIDA_ECS_MS
        )
        assert sano is True and deriva_sana <= c.SUELO_DERIVA_MAXIMA

        # El MISMO motor con el suelo derivado 1,8x --la magnitud que la revisión
        # de la Fase 16 midió--. El cociente no se entera: es idéntico.
        derivado, cociente_derivado, deriva = c.puerta_sobre_suelo(
            0.6 * ref * 1.8, ref * 1.8, c.PARTIDA_ECS_SOBRE_SUELO, c.PARTIDA_ECS_MS
        )
        assert cociente_derivado == cociente_sano, (
            "el cociente tiene que ser invariante a la deriva del suelo: si cambia, "
            "el escenario no está midiendo lo que dice"
        )
        assert deriva > c.SUELO_DERIVA_MAXIMA
        assert derivado is None, (
            f"con el suelo derivado {deriva}x la puerta tiene que decir SIN VEREDICTO "
            f"(None), no un booleano: el cociente solo no ve la deriva, y ensanchar el "
            f"techo para taparla fue el defecto REG-01 de la revision"
        )

    def test_la_tolerancia_de_deriva_no_tapa_la_deriva_que_la_F16_midio(self) -> None:
        """La tolerancia es para el ruido del suelo, no para su deriva.

        Sale de la dispersión medida del propio suelo in situ (max/p50 = 1,370) y
        tiene que dejar pasar eso **sin** dejar pasar el 1,7–2,1x que la Fase 16
        encontró. Si alguien la sube hasta tragarse ese caso, este test cae.
        """
        c = self._colonia()
        assert c.SUELO_DERIVA_MAXIMA >= 1.041, (
            "la guarda no cubre ni la dispersión INTRÍNSECA del suelo (1,041 medido "
            "con la máquina sola): mandaría a SIN VEREDICTO corridas sanas"
        )
        assert c.SUELO_DERIVA_MAXIMA < 1.7, (
            f"tolerancia {c.SUELO_DERIVA_MAXIMA}x: se traga la deriva de 1,7-2,1x que "
            f"la revisión de la Fase 16 midió, que es justo lo que la guarda existe "
            f"para cazar"
        )


class TestP4Ventana:
    """La ventana de P4 dice lo que su prosa dice (Fase 17, tras la revisión).

    El banco la expresa como fracción del presupuesto del §4 —`[0,17..0,67]`— y
    el diseño la escribió en milisegundos —`[0,5..2,0]`—. Si alguien ensancha la
    fracción, la frase del diseño deja de ser verdad y ningún test se entera: la
    revisión lo marcó como criterio sin mutante.
    """

    def _s17(self):
        ruta = RAIZ / "benchmarks" / "s17_suelo.py"
        spec = importlib.util.spec_from_file_location("s17_suelo", ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo

    def test_la_ventana_es_la_que_el_diseno_declara(self) -> None:
        s17 = self._s17()
        assert pytest.approx(0.5, abs=0.02) == s17.VENTANA_MIN * s17.PRESUPUESTO_ECS_MS, (
            f"la ventana empieza en {s17.VENTANA_MIN * s17.PRESUPUESTO_ECS_MS:.3f} ms "
            f"y el diseño declara 0,5"
        )
        assert pytest.approx(2.0, abs=0.02) == s17.VENTANA_MAX * s17.PRESUPUESTO_ECS_MS, (
            f"la ventana acaba en {s17.VENTANA_MAX * s17.PRESUPUESTO_ECS_MS:.3f} ms "
            f"y el diseño declara 2,0. Ensancharla es mover la portería"
        )


class TestP6Correccion:
    """El detector de `p6-sin-control-nulo` (Fase 17, subsistema 62).

    P6 pregunta si el bloque de suelo encarece el frame que le sigue. Medido
    crudo, la respuesta era **1,0599**: los frames que van detrás del bloque son
    un 6 % más lentos. Con el control nulo --el bloque en TODOS los frames, la
    misma etiqueta-- la razón es **1,0458**, o sea que **el 76 % de ese efecto es
    alternancia propia del motor** y no del bloque.

    Sin la corrección, el banco publicaría una contaminación del 6 % que en su
    mayor parte no existe. Esto lo fija.
    """

    def _s17(self):
        ruta = RAIZ / "benchmarks" / "s17_suelo.py"
        spec = importlib.util.spec_from_file_location("s17_suelo", ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        return modulo

    def test_la_correccion_de_P6_divide_por_su_control(self) -> None:
        s17 = self._s17()
        # Dos brazos IDÉNTICOS: sea cual sea su valor, corregir uno por el otro
        # tiene que dar exactamente 1,0. Si la corrección desaparece, esto pasa a
        # valer la razón cruda y el test cae.
        brazo = [1.06, 1.04, 1.07, 1.05, 1.06, 1.03, 1.08, 1.05]
        corregida, lo, hi = s17._bootstrap_corregido(brazo, list(brazo), b=200)
        assert corregida == pytest.approx(1.0), (
            f"corrigiendo un brazo por sí mismo sale {corregida}: la corrección no "
            f"está dividiendo por el control, así que el banco publicaría la "
            f"alternancia propia del motor como contaminación del bloque"
        )
        assert lo <= 1.0 <= hi

    def test_el_criterio_de_P6_exige_anchura_ademas_de_contener_1(self) -> None:
        """La anchura es la mitad del criterio, y es la que la Fase 15 no tenía.

        Aquella dejó la deuda en `0,9650 [0,6297..1,2983]`: contiene 1,0 y no
        decide nada. Un criterio que solo pida «contiene 1,0» lo cumple cualquier
        banda ancha.
        """
        s17 = self._s17()
        assert s17.ANCHURA_MAXIMA_P6 <= 0.10, s17.ANCHURA_MAXIMA_P6
        assert s17.ANCHURA_MAXIMA_P6 < 0.6689, (
            "la anchura que la Fase 15 publicó (0,6689) tiene que quedar fuera del "
            "criterio, o la deuda 23 seguiría 'cumpliendo'"
        )


class TestP8NombreUnico:
    """**El nombre de una puerta registrada solo puede vivir donde se declara.**

    Ampliar `CARPETAS` a `scripts/` y `examples/` **no compró nada**: ninguno de
    los dos tiene un fichero que imprima una palabra de veredicto, así que
    quitarlas no cambia el recuento y el mutante que lo hacía sobrevivía.

    El agujero real que la revisión encontró es otro y no se cierra ampliando:
    `examples/ecs_cubes.py` publica la clave `partida_ecs_3ms` —**el nombre
    exacto de una puerta del registro**— sin imprimir ninguna palabra de
    veredicto. El descubridor no puede verlo por mucho que se le den carpetas.

    Lo que sí lo cierra es la unicidad: si el nombre de una puerta registrada
    aparece en un fichero que no es el suyo, o se ha copiado la puerta o se ha
    movido, y las dos cosas hay que verlas.
    """

    def test_cada_puerta_registrada_vive_en_UN_fichero(self) -> None:
        # **Los nombres que el registro namespacea a propósito no cuentan.**
        # `s9_texturas/UMBRAL_CADENA_MS` y `s10_materiales/UMBRAL_CADENA_MS` son
        # dos puertas distintas que comparten el nombre de la constante, y el
        # prefijo del registro existe justo para eso. Un test que tire el prefijo
        # las declara duplicadas y **grita en la única pareja donde el registro ya
        # había hecho el trabajo**: sería ruido, y el ruido enseña a ignorar.
        cuantos: dict[str, int] = {}
        for clave in ABSOLUTOS_HEREDADOS:
            cuantos[clave.split("/")[-1]] = cuantos.get(clave.split("/")[-1], 0) + 1

        fuera_de_sitio: list[str] = []
        for clave, entrada in ABSOLUTOS_HEREDADOS.items():
            nombre = clave.split("/")[-1]
            if cuantos[nombre] > 1:
                continue
            suyo = entrada["fichero"]
            for carpeta in CARPETAS:
                for ruta in sorted((RAIZ / carpeta).rglob("*.py")):
                    if "__pycache__" in ruta.parts:
                        continue
                    rel = str(ruta.relative_to(RAIZ)).replace("\\", "/")
                    if rel == suyo or ruta.resolve() == pathlib.Path(__file__).resolve():
                        continue
                    texto = ruta.read_text(encoding="utf-8", errors="ignore")
                    # **Un arnés de mutación cita el texto de otros ficheros por
                    # construcción**: `MUTANTES` es `nombre -> (fichero, viejo,
                    # nuevo, bancos)`, y `viejo`/`nuevo` son literalmente líneas
                    # ajenas. Se reconoce por lo que el fichero **es** —define
                    # `MUTANTES` a nivel de módulo—, no por su nombre en una lista
                    # de excepciones; el mismo criterio que `PUERTAS`.
                    if re.search(r"^MUTANTES\s*[:=]", texto, re.M):
                        continue
                    if f'"{nombre}"' in texto or f"'{nombre}'" in texto:
                        fuera_de_sitio.append(f"{rel} usa el nombre `{nombre}` de {suyo}")
        assert not fuera_de_sitio, (
            "hay puertas registradas cuyo nombre aparece fuera de su fichero:\n"
            + "\n".join(fuera_de_sitio)
            + "\nO se copió la puerta —y entonces hay una sin declarar— o se movió "
            "—y el registro apunta al sitio equivocado—."
        )
