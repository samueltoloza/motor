"""`U6` de la Fase 22 — el coste de la cápsula se publica con su covariable.

## Por qué la covariable es la puerta y no el tiempo

Dos jueces del panel midieron **lo mismo** —el sobrecoste de la cápsula sobre la
esfera en el camino escalar a M=1— y publicaron **×2,02** y **×3,832**. No se
contradecían: el cociente es una función monótona de **cuántas pruebas finas
ejecuta la llamada**, con una banda de **×1,015** (cuerpo sin nada en rango) a
**×5,404**, y ninguno de los dos publicó esa covariable.

Y hay algo peor, que el refutador midió: con el conjunto de cuerpos del banco
`S28`, el test fino de `find_walls` corre sobre **cero triángulos de clase
pared** —12/0 a M=1, 320/0 a M=16, 26/0 con el cuerpo del juego—. **El código de
la cápsula nunca se ejecuta ahí**, así que cualquier cociente medido es máquina y
no cápsula. Es el mismo defecto que el §2.1 del diseño v1 confesaba, repetido en
el banco de otro.

Por eso la puerta dura de este criterio **no es un tiempo**: es que
`fine_tests > 0`. Un banco de coste que no ejecuta el código que cronometra no
mide nada, y esa comprobación no depende de la máquina.

## La referencia es `closest_contact`, y no la cápsula degenerada

**El error más caro de este fichero, y lo levantó la revisión adversarial.** El
brazo «esfera» era `closest_contact_capsule(..., height=2·radius)`: **la misma
función**, con el segmento degenerado a un punto. Un brazo así no mide el coste
de la cápsula sobre la esfera; mide el de una cápsula alta sobre una cápsula
baja, que es otra pregunta.

Y no es un matiz de estilo: la cápsula degenerada **sigue ejecutando 8 pruebas
finas** de las 12 de la cápsula alta, así que no es un camino barato. Medido en
la posición pegada, 41 rondas pareadas de 200 repeticiones:

    capsula h=1,8                            p50  127,040 us
    capsula h=2r  (la «esfera» de antes)     p50   41,168 us
    closest_contact (la esfera de VERDAD)    p50   12,927 us

      cociente que este criterio publicaba : x3,0858
      cociente contra la esfera real       : x9,8271
      factor de subestimacion              : x3,18

La referencia correcta es **`closest_contact`**, que es la consulta de esfera que
el motor ya tenía y la que un llamante usaría si no necesitara cápsula. Y las dos
responden lo mismo: barrido de 6.400 posiciones sobre el nivel real, **367 con
contacto y cero discrepancias de triángulo**. Esa igualdad es precondición del
cociente y está escrita como brazo — sin ella el cociente compararía trabajos
distintos y no sería un sobrecoste.

## Ningún absoluto en milisegundos

Durante el panel la dispersión intrínseca de esta máquina salió **2,04**, contra
el 1,041 caracterizado en la Fase 17 y el 1,30 que `S28` declara como frontera.
Aquí se publica el **cociente pareado** cápsula/esfera con su dispersión, y los
milisegundos van como informativos.
"""

import math
import statistics
import time

import numpy as np
import pytest
from games.plataformas.nivel import build_level

from engine.collision import (
    BODY_RADIUS,
    CollisionMesh,
    ScalarCollider,
    TriangleGrid,
    suggest_cell_size,
)
from engine.collision.resolve import BODY_HEIGHT

#: Rondas del cociente pareado. Los dos brazos van **adyacentes dentro de la
#: misma ronda**: con la rueda separada, el mismo cociente dio 19,5 / 18,1 / 14,6
#: en tres corridas del panel, porque en esta máquina 13 ms bastan para que la
#: frecuencia cambie.
RONDAS = 41

#: Repeticiones por brazo, para que una llamada suelta no mida el reloj.
REPETICIONES = 200

#: Los **dos extremos de la banda**, elegidos midiendo la distribución sobre el
#: nivel real (3.000 posiciones):
#:
#:     0 finas: 1.970 posiciones      6 finas:  20
#:     2 finas:   326                 8 finas: 124
#:     4 finas:   520                12 finas:   2  <- el máximo
#:
#: La primera versión de este banco puso los dos puntos en **8 finas cada uno**,
#: así que los «dos regímenes» eran el mismo y la puerta `fine_tests > 0` no
#: podía fallar. Es el defecto de criterio-que-no-puede-fallar, cometido en el
#: criterio escrito para cazar justo eso.
PEGADO = (26.0, 3.2, 7.0)
ABIERTO = (13.0, 3.5, 20.0)


@pytest.fixture(scope="module")
def escalar():
    malla = CollisionMesh(*build_level())
    return ScalarCollider(TriangleGrid(malla, cell_size=suggest_cell_size(malla)))


def _finas(escalar, punto, altura) -> int:
    stats: dict = {}
    escalar.closest_contact_capsule(*punto, BODY_RADIUS, altura, stats=stats)
    return stats["fine_tests"]


def _muestras_pareadas(escalar, punto):
    """Los **tres** brazos, adyacentes dentro de cada ronda.

    Tres y no dos porque el tercero —la cápsula degenerada— es la referencia
    equivocada que este criterio usaba, y publicarla al lado de la buena es lo
    que impide que vuelva. Devuelve microsegundos por llamada, sin dividir:
    dividir aquí escondería cuál es el denominador.
    """

    def capsula():
        return escalar.closest_contact_capsule(*punto, BODY_RADIUS, BODY_HEIGHT)

    def esfera():
        return escalar.closest_contact(*punto, BODY_RADIUS)

    def degenerada():
        return escalar.closest_contact_capsule(*punto, BODY_RADIUS, 2 * BODY_RADIUS)

    brazos = {"capsula": capsula, "esfera": esfera, "degenerada": degenerada}
    for llamar in brazos.values():
        for _ in range(3):  # calentar
            llamar()

    fuera: dict[str, list[float]] = {k: [] for k in brazos}
    for ronda in range(RONDAS):
        # El orden se invierte en las impares: así la deriva dentro de la ronda
        # no se le carga siempre al mismo brazo.
        orden = list(brazos) if ronda % 2 == 0 else list(brazos)[::-1]
        for nombre in orden:
            llamar = brazos[nombre]
            t0 = time.perf_counter()
            for _ in range(REPETICIONES):
                llamar()
            fuera[nombre].append((time.perf_counter() - t0) * 1e6 / REPETICIONES)
    return fuera


def _cociente_pareado(escalar, punto):
    """El cociente cápsula/esfera, ordenado. La esfera es `closest_contact`."""
    muestras = _muestras_pareadas(escalar, punto)
    cocientes = [
        c / max(e, 1e-12) for c, e in zip(muestras["capsula"], muestras["esfera"], strict=True)
    ]
    cocientes.sort()
    return cocientes


class TestU6CosteDeLaCapsula:
    def test_el_banco_visita_el_regimen(self, escalar, capsys) -> None:
        """**La puerta dura, y no es de tiempo.** Ver el encabezado."""
        pegado = _finas(escalar, PEGADO, BODY_HEIGHT)
        abierto = _finas(escalar, ABIERTO, BODY_HEIGHT)
        with capsys.disabled():
            print(
                f"\nU6/covariable - pruebas finas por llamada: "
                f"pegado {pegado} · campo abierto {abierto}"
            )
        assert abierto == 0, (
            f"la posición de campo abierto ejecuta {abierto} pruebas finas: los dos "
            f"regímenes son el mismo y la puerta de abajo no puede fallar"
        )
        assert pegado > abierto, f"pegado {pegado} y abierto {abierto}: el banco no contrasta nada"
        assert pegado > 0, (
            f"el cuerpo de {PEGADO} ejecuta {pegado} pruebas finas: el código de la "
            f"cápsula NO se ejecuta y cronometrarlo mediría la máquina. Es el "
            f"defecto que el panel encontró en el banco de `S28`"
        )

    def test_la_esfera_de_referencia_responde_LO_MISMO(self, escalar, capsys) -> None:
        """**Precondición del cociente**, y corre antes que él.

        Un sobrecoste sólo es un sobrecoste si los dos brazos contestan a la
        misma pregunta. Si `closest_contact` devolviera otro triángulo que la
        cápsula degenerada, el cociente estaría comparando trabajos distintos y
        el número no significaría nada.
        """
        iguales = distintos = vacios = 0
        for i in range(40):
            for j in range(40):
                for y in (0.6, 1.4, 3.2, 4.6):
                    x, z = 1.0 + i * 1.1, 1.0 + j * 1.1
                    esfera = escalar.closest_contact(x, y, z, BODY_RADIUS)
                    degenerada = escalar.closest_contact_capsule(
                        x, y, z, BODY_RADIUS, 2 * BODY_RADIUS
                    )
                    if esfera is None and degenerada is None:
                        vacios += 1
                    elif esfera is None or degenerada is None or esfera[0] != degenerada[0]:
                        distintos += 1
                    else:
                        iguales += 1
        with capsys.disabled():
            print(
                f"\nU6/precondicion - `closest_contact` contra la capsula degenerada, "
                f"{iguales + distintos + vacios} posiciones\n"
                f"  mismo triangulo {iguales} · distintos {distintos} · sin contacto {vacios}"
            )
        assert iguales > 0, (
            "el barrido no encuentra ni una posición con contacto: la igualdad "
            "sale gratis y la precondición no comprueba nada"
        )
        assert distintos == 0, (
            f"la esfera y la cápsula degenerada discrepan en {distintos} posiciones: "
            f"el cociente compararía trabajos distintos y no sería un sobrecoste"
        )

    def test_el_cociente_se_publica_con_su_covariable(self, escalar, capsys) -> None:
        muestras = _muestras_pareadas(escalar, PEGADO)
        cocientes = sorted(
            c / max(e, 1e-12) for c, e in zip(muestras["capsula"], muestras["esfera"], strict=True)
        )
        p10 = cocientes[len(cocientes) // 10]
        p50 = statistics.median(cocientes)
        p90 = cocientes[-len(cocientes) // 10 - 1]
        finas = _finas(escalar, PEGADO, BODY_HEIGHT)
        # **La referencia equivocada, publicada al lado.** Es el sabotaje de este
        # brazo y no hace falta simularlo: es lo que este criterio medía.
        con_degenerada = statistics.median(
            c / max(d, 1e-12)
            for c, d in zip(muestras["capsula"], muestras["degenerada"], strict=True)
        )
        finas_degenerada = _finas(escalar, PEGADO, 2 * BODY_RADIUS)
        with capsys.disabled():
            print(
                f"U6/coste - cápsula/esfera, escalar, M=1, {RONDAS} rondas pareadas\n"
                f"  pegado a la geometría: p50 {p50:.4f}  [{p10:.4f} .. {p90:.4f}]\n"
                f"  pruebas finas por llamada: {finas}\n"
                f"  us por llamada: capsula {statistics.median(muestras['capsula']):.2f} · "
                f"esfera {statistics.median(muestras['esfera']):.2f} · "
                f"degenerada {statistics.median(muestras['degenerada']):.2f}\n"
                f"  con la referencia EQUIVOCADA (capsula h=2r, {finas_degenerada} finas): "
                f"x{con_degenerada:.4f} -> subestima x{p50 / max(con_degenerada, 1e-9):.2f}\n"
                f"  dispersión p90/p10: {p90 / max(p10, 1e-9):.3f}\n"
                f"  estado térmico: no controlado, portátil pasivo\n"
                f"  (ningún absoluto en ms: la dispersión intrínseca medida en el "
                f"panel fue 2,04 sobre una frontera de 1,30)"
            )
        assert finas > 0, "el régimen no se visita: el cociente no dice nada de la cápsula"
        assert math.isfinite(p50) and p50 > 0.0
        assert finas_degenerada > 0, (
            f"la cápsula degenerada ejecuta {finas_degenerada} pruebas finas: si "
            f"fuera 0 sería un camino barato de verdad y usarla de referencia no "
            f"habría sido el error que fue"
        )
        assert p50 > con_degenerada, (
            f"el cociente contra la esfera real ({p50:.4f}) no es mayor que el "
            f"cociente contra la cápsula degenerada ({con_degenerada:.4f}): "
            f"entonces la referencia de antes no subestimaba y este arreglo sobra"
        )

    def test_sin_nada_en_rango_la_capsula_no_cuesta(self, escalar, capsys) -> None:
        """El otro extremo de la banda, que es lo que la hace una banda.

        Sin triángulos en rango las dos formas hacen el mismo trabajo —ninguno—,
        así que el cociente tiene que rondar 1. Publicarlo es lo que impide leer
        el número del régimen pegado como «lo que cuesta la cápsula».
        """
        finas = _finas(escalar, ABIERTO, BODY_HEIGHT)
        cocientes = _cociente_pareado(escalar, ABIERTO)
        p50 = statistics.median(cocientes)
        with capsys.disabled():
            print(f"U6/abierto - p50 {p50:.4f} con {finas} pruebas finas por llamada")
        assert p50 < 2.0, (
            f"sin nada en rango la cápsula cuesta ×{p50:.2f} sobre la esfera: el "
            f"recorte por caja XZ no está descartando lo que debería"
        )

    def test_el_recorte_por_caja_no_pierde_contactos(self, escalar, capsys) -> None:
        """**El recorte es exacto, y eso hay que comprobarlo, no suponerlo.**

        El eje de una cápsula vertical es un punto en XZ, así que descartar un
        triángulo cuya caja XZ dilatada no lo contiene no puede perder un
        contacto. Aquí se compara contra la consulta **sin** recorte sobre un
        barrido del nivel real.
        """
        malla = CollisionMesh(*build_level())
        rng = np.random.default_rng(80)
        perdidos = 0
        con_contacto = 0
        for _ in range(240):
            x = float(rng.uniform(1.0, 25.0))
            z = float(rng.uniform(1.0, 25.0))
            y = float(rng.uniform(0.6, 4.5))
            got = escalar.closest_contact_capsule(x, y, z, BODY_RADIUS, BODY_HEIGHT)
            # Sin recorte: todos los candidatos, el mismo test fino.
            lo_hi = escalar._candidates(
                x, z, y, BODY_RADIUS, y_reach=BODY_HEIGHT * 0.5 + BODY_RADIUS
            )
            mejor = BODY_RADIUS * BODY_RADIUS
            from engine.collision.resolve import capsule_segment

            lo, hi = capsule_segment(x, y, z, BODY_RADIUS, BODY_HEIGHT)
            for t in lo_hi:
                d2, _q = escalar._capsule_triangle(lo, hi, t)
                mejor = min(mejor, d2)
            hay = mejor < BODY_RADIUS * BODY_RADIUS
            if hay:
                con_contacto += 1
                if got is None or abs(got[0] - mejor) > 1e-9:
                    perdidos += 1
        with capsys.disabled():
            print(
                f"U6/recorte - {con_contacto} posiciones con contacto de 240 · "
                f"{perdidos} pares perdidos por el recorte"
            )
        assert con_contacto > 0, "el barrido no encontró ni un contacto: no mide nada"
        assert perdidos == 0, (
            f"el recorte por caja XZ pierde {perdidos} contactos: no es exacto y la "
            f"salida (b) del diseño no estaría justificada"
        )
        assert malla.count > 0
