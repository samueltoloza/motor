"""El guardián que cierra el punto ciego de `TestN1` sobre `tests/`.

`TestN1` reconoce un banco **por lo que imprime**, así que no ve las puertas que
viven dentro de un `assert` de la batería. Así sobrevivió `C14` seis fases, hasta
que el CI del cierre de la Fase 21 pasó de 4 xfailed a 3 xfailed + 1 xpassed sin
que nadie tocara el terreno.

## Por qué la mitad de este fichero son sabotajes

Porque **la primera versión del detector daba cero sobre todo el repositorio, y
era falso**: no propagaba la marca a través de `muestras.append(t)`, que es el
patrón más común de todos. Un detector que no se prueba contra algo que TIENE
que encontrar no ha demostrado poder encontrar nada — y el mío ya me mintió una
vez, así que su sabotaje no es ceremonia.

Es la misma regla que `R8` de la Fase 21: no basta con que la lista de paquetes
esté cubierta, hay que sembrar un paquete vacío y ver la batería en rojo.
"""

import pathlib

import pytest

from puertas_absolutas import barrer, barrer_fuente

RAIZ = pathlib.Path(__file__).resolve().parent


#: El `C14` de antes del arreglo, reducido a su esqueleto. **Es un positivo
#: conocido**: si el detector no lo caza, no vale para buscar nada.
#:
#: Reproduce el patrón entero, no una versión fácil: el reloj entra en una lista
#: por `append`, la lista se agrega en otra por `extend`, y el estadístico sale
#: de `np.median`. Cada uno de esos tres saltos rompió alguna versión.
C14_ANTES_DEL_ARREGLO = """
import time
import numpy as np

class TestC14:
    UMBRAL_MS = 0.5

    def test_la_cadencia_hace_que_quepa(self):
        todas = []
        for _ in range(5):
            bloque = []
            for _ in range(60):
                t0 = time.perf_counter()
                trabajar()
                bloque.append((time.perf_counter() - t0) * 1e3)
            todas.extend(bloque)
        p50 = float(np.median(todas))
        assert p50 <= self.UMBRAL_MS
"""

#: El mismo criterio **arreglado**. Es un negativo conocido: si el detector lo
#: marca, marca el arreglo como el defecto y nadie lo podría usar.
C14_ARREGLADO = """
import time
import numpy as np
from suelo_fijo import en_suelos, muestrear

class TestC14:
    UMBRAL_SOBRE_SUELO = 0.506

    def test_la_cadencia_hace_que_quepa(self):
        suelos = muestrear()
        todas = []
        for _ in range(300):
            t0 = time.perf_counter()
            trabajar()
            todas.append((time.perf_counter() - t0) * 1e3)
        suelos.extend(muestrear())
        cociente = en_suelos(float(np.median(todas)), suelos)
        assert cociente <= self.UMBRAL_SOBRE_SUELO
"""


#: `C22` de `test_backbuffer` antes de la conversión. Dos puertas, umbral
#: literal, y el tiempo sale de la función por un **subíndice** — no por una
#: variable con nombre, que es la forma fácil.
BACKBUFFER_ANTES_DEL_ARREGLO = """
import time

def medir(consultas, asincrono):
    muestras = []
    for _ in range(30):
        t0 = time.perf_counter()
        trabajar()
        muestras.append((time.perf_counter() - t0) * 1e3)
    muestras.sort()
    return muestras[len(muestras) // 2]

def test_c():
    una = medir(1, True)
    cinco = medir(5, True)
    assert cinco < 0.1
    assert una < 0.1
"""

#: `45c` de `test_scratch_arena` antes de la conversión. El umbral no es un
#: literal: es `tick_ms * 0.05`, un **producto de constantes**, que es el disfraz
#: con el que un absoluto se lee como si tuviera denominador.
SCRATCH_ANTES_DEL_ARREGLO = """
import time
import numpy as np

def test_s():
    muestras = []
    for _ in range(200):
        t0 = time.perf_counter()
        trabajar()
        muestras.append((time.perf_counter() - t0) * 1000.0)
    p50 = float(np.median(muestras))
    tick_ms = 50.0
    assert p50 < tick_ms * 0.05
"""


class TestElDetectorSepara:
    """Los sabotajes, ejecutados. Sin esto el guardián no arbitra."""

    def test_caza_el_positivo_conocido(self, capsys) -> None:
        """`C14` tal y como estaba: `p50 <= self.UMBRAL_MS`."""
        hallazgos = barrer_fuente(C14_ANTES_DEL_ARREGLO)
        with capsys.disabled():
            print(
                f"\nSABOTAJE/positivo - `C14` de antes del arreglo: "
                f"{len(hallazgos)} hallazgo(s) -> {[h['assert'] for h in hallazgos]}"
            )
        assert len(hallazgos) == 1, (
            "el detector NO caza el positivo conocido: no ha demostrado poder "
            "encontrar nada, y su cero sobre el repositorio no vale"
        )
        assert "UMBRAL_MS" in hallazgos[0]["assert"]

    def test_no_marca_el_arreglo(self, capsys) -> None:
        """El mismo criterio como cociente. Marcarlo sería inservible."""
        hallazgos = barrer_fuente(C14_ARREGLADO, con=("suelo_fijo",))
        with capsys.disabled():
            print(f"SABOTAJE/negativo - `C14` arreglado: {len(hallazgos)} hallazgo(s)")
        assert hallazgos == [], (
            f"el detector marca el ARREGLO como defecto: {hallazgos}. Un detector "
            f"que no distingue el cociente del absoluto no se puede usar"
        )

    @pytest.mark.parametrize(
        ("fuente", "por_que"),
        [
            (
                "import time\ndef f():\n"
                "    t = time.perf_counter()\n"
                "    assert time.perf_counter() - t > 0.0\n",
                "un umbral en CERO es invariante de escala",
            ),
            (
                "import time\ndef f():\n"
                "    ms = []\n"
                "    t = time.perf_counter()\n"
                "    ms.append(time.perf_counter() - t)\n"
                "    assert len(ms) == 1\n",
                "`len()` es una longitud, no un tiempo",
            ),
            (
                "import time\ndef f():\n"
                "    t0 = time.perf_counter()\n"
                "    a = time.perf_counter() - t0\n"
                "    t1 = time.perf_counter()\n"
                "    b = time.perf_counter() - t1\n"
                "    assert b / a > 5.0\n",
                "un cociente de dos tiempos es adimensional",
            ),
            (
                # **El cociente ACUMULADO en una lista.** Lo destapó el propio
                # guardián sobre un banco de la Fase 22: `append` propagaba la
                # marca de «temporal» pero no la de «cociente», así que la
                # mediana de una lista de cocientes salía como puerta por
                # absoluto. Falso positivo, y el arreglo fue del detector.
                "import time\nimport statistics\ndef f():\n"
                "    cocientes = []\n"
                "    for _ in range(5):\n"
                "        t0 = time.perf_counter()\n"
                "        a = time.perf_counter() - t0\n"
                "        t1 = time.perf_counter()\n"
                "        b = time.perf_counter() - t1\n"
                "        cocientes.append(b / a)\n"
                "    assert statistics.median(cocientes) < 2.0\n",
                "una lista de cocientes sigue siendo adimensional",
            ),
        ],
    )
    def test_los_tres_descartes_son_los_declarados(self, fuente, por_que) -> None:
        """**Lo que NO es el defecto, y ejecutado uno por uno.**

        Los tres se decidieron midiendo, no razonando, y cada uno vino de un
        falso positivo real del detector sobre esta misma batería.
        """
        assert barrer_fuente(fuente) == [], f"marca como defecto algo que no lo es: {por_que}"

    @pytest.mark.parametrize(
        ("nombre", "fuente", "esperados"),
        [
            (
                "test_backbuffer C22 — umbral literal, tiempo devuelto por subíndice",
                BACKBUFFER_ANTES_DEL_ARREGLO,
                2,
            ),
            (
                "test_scratch_arena 45c — umbral como PRODUCTO de constantes",
                SCRATCH_ANTES_DEL_ARREGLO,
                1,
            ),
        ],
    )
    def test_caza_las_tres_puertas_historicas(self, nombre, fuente, esperados) -> None:
        """**Las que había de verdad en esta batería, en su forma de antes.**

        Es lo que hace que el cero del guardián signifique algo: si las tres
        reales dejaran de verse, el barrido saldría limpio **por ceguera** y no
        por estar limpio. Y son tres formas distintas —umbral literal, umbral
        como producto de constantes, y un tiempo devuelto por subíndice— que se
        pueden romper por separado.
        """
        hallazgos = barrer_fuente(fuente)
        assert len(hallazgos) == esperados, (
            f"{nombre}: esperaba {esperados} y salen {len(hallazgos)}. El cero del "
            f"guardián no vale si deja de ver las que ya hubo"
        )

    def test_ve_a_traves_de_un_acumulador(self) -> None:
        """**El agujero que tuvo la v1**, sembrado a propósito.

        `muestras.append(t)` es una llamada y no una asignación. Sin propagar por
        ahí el detector daba **cero sobre todo el repositorio** y yo me lo creí.
        """
        fuente = (
            "import time\nimport numpy as np\n"
            "def f():\n"
            "    ms = []\n"
            "    for _ in range(10):\n"
            "        t0 = time.perf_counter()\n"
            "        trabajar()\n"
            "        ms.append(time.perf_counter() - t0)\n"
            "    assert float(np.median(ms)) < 1.5\n"
        )
        assert len(barrer_fuente(fuente)) == 1, (
            "no propaga la marca a través de `append`: es el agujero exacto que "
            "hizo que la primera versión no encontrara nada"
        )

    def test_ve_a_traves_de_una_funcion_de_otro_modulo(self, tmp_path) -> None:
        """El segundo agujero: una puerta escondida detrás de un ayudante.

        Si el detector no ve que `medir()` devuelve un tiempo, la puerta que hay
        tres líneas más abajo es invisible — y los ayudantes de `tests/` viven en
        módulos aparte precisamente para compartirse.
        """
        (tmp_path / "ayudante.py").write_text(
            "import time\n"
            "def medir():\n"
            "    t0 = time.perf_counter()\n"
            "    trabajar()\n"
            "    return (time.perf_counter() - t0) * 1e3\n",
            encoding="utf-8",
        )
        (tmp_path / "banco.py").write_text(
            "from ayudante import medir\ndef f():\n    assert medir() < 2.0\n",
            encoding="utf-8",
        )
        hallazgos = barrer(tmp_path)
        assert len(hallazgos) == 1, (
            f"no ve a través de una función de otro módulo: {hallazgos}. Si no ve "
            f"la que devuelve un tiempo, la puerta que hay detrás no existe para él"
        )


class TestLaBateriaNoTienePuertasPorAbsoluto:
    """El guardián de verdad.

    **Sin lista de excepciones, y a propósito.** El descubridor de `TestN1` lleva
    escrito que «un descubridor con excepciones es un descubridor con agujeros»,
    y aquí el número es cero: cuando aparezca una puerta nueva por absoluto **se
    arregla, no se apunta**.
    """

    def test_ninguna(self, capsys) -> None:
        hallazgos = barrer(RAIZ)
        with capsys.disabled():
            print(f"\nN1/tests - puertas por absoluto de tiempo: {len(hallazgos)}")
            for h in hallazgos:
                print(f"    {h['fichero']}:{h['linea']}  {h['funcion']}  ->  {h['assert']}")
        assert hallazgos == [], (
            "hay puertas de tiempo comparadas contra una constante dentro de la "
            "batería. En esta máquina eso mide la máquina: exprésalas como "
            "cociente contra `suelo_fijo`, igual que `C14`. Ver el encabezado de "
            "`puertas_absolutas.py`"
        )
