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
import statistics
import sys
import time

import numpy as np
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
#: **`VEREDICTO` y no `SIN VEREDICTO`**, y esa palabra de más importaba: el
#: descubrimiento no alcanzaba a `benchmarks/s13_cierre.py` —la puerta que decide
#: el N sostenible del proyecto entero— porque imprime «VEREDICTO: sostenible
#: sobre la mediana» y no la palabra que se buscaba. Medido por el panel: 6
#: bancos descubiertos y `s13_cierre.py` **no estaba entre ellos**.
MARCAS = ("SUPERADO", "VEREDICTO")

#: **Las cuatro puertas por absoluto que la Fase 15 dejó declaradas.** Congelado:
#: es el techo, no una lista de la compra.
LOS_CUATRO_DE_LA_F15 = frozenset(
    {"partida_ecs_3ms", "python_total_6ms", "PRESUPUESTO_MS", "TICK_MS"}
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
#: Hoy: `salida` dice qué se decidió —`cociente`, `retirada` o `enmienda`—, y
#: `constante` y `fichero` se comprueban **por AST contra el código**, así que
#: una entrada no puede describir algo que no existe.
ABSOLUTOS_HEREDADOS = {
    "partida_ecs_3ms": {
        "fichero": "games/colonia/__main__.py",
        "constante": "PARTIDA_ECS_SOBRE_SUELO",
        "salida": "cociente",
        "denominador": "el suelo fijo de 720.000 flops, intercalado con el frame",
        "fase": 16,
        "nota": "3,0 ms del presupuesto / 0,1925 ms del suelo medido = 15,6x",
    },
    "python_total_6ms": {
        "fichero": "games/colonia/__main__.py",
        "constante": "PYTHON_TOTAL_SOBRE_SUELO",
        "salida": "cociente",
        "denominador": "el suelo fijo de 720.000 flops, intercalado con el frame",
        "fase": 16,
        "nota": "6,0 ms / 0,1925 ms = 31,2x",
    },
    "PRESUPUESTO_MS": {
        "fichero": "benchmarks/s13_cierre.py",
        "constante": "PRESUPUESTO_MS",
        "salida": "enmienda",
        "denominador": None,
        "fase": 16,
        "nota": (
            "la puerta EJECUTADA da N = 4.000 y la Constitucion §4 declara ~5.000: "
            "a 5.000 el p50 es 3,0922 ms contra 3,0, falla por 0,0922 con un ruido "
            "nulo de 0,7415 (8,0x el margen). Lo que se decide es el numero de la "
            "Constitucion, no el de la puerta"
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
}

#: Lo que P8 exige resolver **en esta fase**. Declarado antes de medir.
SALIDAS_MINIMAS = 2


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

    def test_el_registro_de_puertas_es_MONOTONO(self) -> None:
        """**Lo que impide el indulto de autoservicio.**

        La revisión adversarial coló una puerta nueva por absoluto declarándola
        con motivo y fecha: 25 tests, EXIT = 0. El registro solo puede **encoger**
        y solo puede contener las cuatro que la Fase 15 dejó.
        """
        sobran = set(ABSOLUTOS_HEREDADOS) - LOS_CUATRO_DE_LA_F15
        assert not sobran, (
            f"{sorted(sobran)} no estaban en la deuda de la Fase 15. El registro "
            f"declara lo que se hereda, no legaliza lo que se añade: una puerta "
            f"nueva por absoluto se arregla, no se apunta"
        )
        assert len(ABSOLUTOS_HEREDADOS) <= len(LOS_CUATRO_DE_LA_F15)

    @pytest.mark.parametrize("clave", sorted(ABSOLUTOS_HEREDADOS))
    def test_cada_entrada_describe_algo_que_EXISTE(self, clave: str) -> None:
        """La declaración se contrasta con el código por AST.

        Sin esto, una entrada puede describir una constante que nadie escribió
        —o que ya se borró— y el registro envejece diciendo que sigue habiendo
        deuda donde no la hay, o al revés.
        """
        entrada = ABSOLUTOS_HEREDADOS[clave]
        assert entrada["salida"] in ("cociente", "retirada", "enmienda"), entrada["salida"]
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

    def test_el_veredicto_es_CUANTAS_salieron(self, capsys) -> None:
        """**P8 se juzga por resoluciones, no por prosa.**

        La puerta se declaró antes de medir: **≥ 2 de 4** en esta fase. Un
        registro con cuatro motivos escritos pasaba igual que uno vacío, y eso es
        lo que llevaba tres fases dejándolas donde estaban.
        """
        por_salida: dict[str, list[str]] = {}
        for clave, e in sorted(ABSOLUTOS_HEREDADOS.items()):
            por_salida.setdefault(e["salida"], []).append(clave)
        resueltas = [k for k, e in ABSOLUTOS_HEREDADOS.items() if e["fase"] >= 16]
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
        assert "suelo_ajuste" not in c._suelo_de_plataforma(60, 0.0), (
            "`suelo_ajuste` medía si el suelo había conseguido parecerse al "
            "frame, que era el defecto: no puede volver"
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
