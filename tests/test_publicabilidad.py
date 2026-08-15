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

import pytest

#: Lo que cada puerta de la Fase 15 compara y contra qué.
#:
#: `denominador` describe **contra qué se divide** la magnitud medida. `None`
#: significa que no hay denominador, o sea que el umbral se aplica a un valor
#: absoluto — y eso es lo que N1 prohíbe cuando la magnitud es tiempo.
PUERTAS_DE_LA_FASE = {
    "N2a/diff": {"magnitud": "tiempo", "denominador": "diff_actual", "umbral": 0.60},
    "N2b/marcado": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "N3/ficha": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "N4/sesion": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
}

#: **Las puertas por absoluto que siguen vivas en el repositorio**, y que el
#: diseño v1 no nombraba. Las destapó el panel. No se arreglan en esta fase: se
#: declaran, que es lo que la Constitución pide cuando algo se aplaza.
ABSOLUTOS_HEREDADOS = {
    "partida_ecs_3ms": "games/colonia — hoy False con sim a 30,2264 ms, 10,1x el umbral",
    "python_total_6ms": "games/colonia — mismo problema, otro umbral",
    "PRESUPUESTO_MS": "benchmarks/s13_cierre.py — decide el N sostenible del proyecto",
    # **La cuarta la encontró el CI de esta misma fase**, no el panel: el
    # sabotaje de C14 se compara contra `UMBRAL_MS * 2.0` en milisegundos, y en
    # la corrida del 55 falló con el árbol intacto — el sabotaje «cabía» porque
    # la máquina estaba rápida. Aislado da 2,36 / 3,23 / 2,43 ms y pasa 3 de 3.
    # El propio comentario del test dice que el coste varía «entre 1,82 y 6,53 ms
    # en esta misma sesión», o sea que la guarda se sabía frágil cuando se
    # escribió.
    "test_terrain::TestC14 sabotaje": "tests/test_terrain.py — absoluto en ms; falla por térmica",
}


class TestN1:
    """**N1 — ninguna puerta de esta fase se aprueba por un absoluto de tiempo.**"""

    @pytest.mark.parametrize("nombre", sorted(PUERTAS_DE_LA_FASE))
    def test_ninguna_puerta_de_tiempo_va_sin_denominador(self, nombre: str) -> None:
        puerta = PUERTAS_DE_LA_FASE[nombre]
        if puerta["magnitud"] != "tiempo":
            pytest.skip("no es una magnitud de tiempo; el absoluto no aplica")
        assert puerta["denominador"], (
            f"{nombre} compara un tiempo absoluto contra {puerta['umbral']}: en esta "
            f"máquina eso mide la máquina. Necesita denominador (Constitución §4.2)"
        )

    def test_los_absolutos_heredados_estan_declarados(self, capsys) -> None:
        """No se arreglan aquí, pero **dejan de estar sin nombrar**.

        El diseño v1 afirmaba que ninguna puerta usaba absolutos y no había
        mirado: quedan **cuatro** vivas. Una decide el N sostenible del proyecto
        entero, y otra la encontró el CI de esta misma fase fallando con el árbol
        intacto.
        """
        with capsys.disabled():
            print("\nN1 - puertas por absoluto que la Fase 15 NO arregla:")
            for clave, donde in sorted(ABSOLUTOS_HEREDADOS.items()):
                print(f"  {clave:18} {donde}")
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
