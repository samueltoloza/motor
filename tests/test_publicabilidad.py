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
import sys

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent

#: Dónde se buscan bancos. `src/` no: ahí no se emiten veredictos.
CARPETAS = ("benchmarks", "tests", "games")

#: **Cómo se reconoce un banco: por lo que PUBLICA**, no por cómo compara.
#:
#: Reconocer la comparación era lo que el panel refutó — dos implementaciones
#: razonables del mismo enunciado dieron **0 y 6 hallazgos** sobre 54 ficheros—.
#: Reconocer «este fichero emite un veredicto» es trivial y no falla, y de ahí
#: sale la obligación: quien emite veredicto declara contra qué.
MARCAS = ("SUPERADO", "SIN VEREDICTO")

#: **Las puertas por absoluto que siguen vivas en el repositorio**, y que el
#: diseño v1 no nombraba. Las destapó el panel. No se arreglan en esta fase: se
#: declaran, que es lo que la Constitución pide cuando algo se aplaza.
ABSOLUTOS_HEREDADOS = {
    "partida_ecs_3ms": "games/colonia — hoy False con sim a 30,2264 ms, 10,1x el umbral",
    "python_total_6ms": "games/colonia — mismo problema, otro umbral",
    "PRESUPUESTO_MS": "benchmarks/s13_cierre.py — decide el N sostenible del proyecto",
    "TICK_MS": "tests/test_net_client.py — informativo, pero se imprime junto al veredicto",
}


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
        assert len(BANCOS) >= 5, (
            f"solo {len(BANCOS)} ficheros publican veredicto: o el repositorio "
            f"cambió mucho o el descubrimiento está roto, y un criterio con cero "
            f"casos pasa siempre"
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
            if nombre in ABSOLUTOS_HEREDADOS:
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

    def test_los_absolutos_heredados_estan_declarados(self, capsys) -> None:
        """No se arreglan aquí, pero **dejan de estar sin nombrar**.

        El diseño v1 afirmaba que ninguna puerta usaba absolutos y no había
        mirado. El panel destapó tres, el CI una cuarta —el sabotaje de C14, que
        pasó a cociente pareado— y la revisión adversarial una quinta, el
        `TICK_MS = 50,0` de `test_net_client.py`, que **corre en el CI**.
        """
        with capsys.disabled():
            print("\nN1 - puertas por absoluto que la Fase 15 NO arregla:")
            for clave, donde in sorted(ABSOLUTOS_HEREDADOS.items()):
                print(f"  {clave:18} {donde}")
            print(f"  bancos con veredicto descubiertos: {len(BANCOS)}")
        assert len(ABSOLUTOS_HEREDADOS) == 4, (
            "si esta lista cambia, la deuda del informe cambia con ella"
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
