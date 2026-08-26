"""`U7` de la Fase 22 — la cápsula distingue lo que la esfera no puede.

## La escena del v1 se retira, y con número

El v1 usaba un **escalón**: la cápsula debía comportarse distinto que la esfera
al subirlo. Medido por el panel: **idénticas en 11 de 11 alturas**. Subir un
escalón es código de juego, y ninguno de los dos cuerpos lo hace.

Donde la cápsula **sí** compra algo es en **paneles verticales en bandas de
altura**: una lámina a la altura de la cabeza que la esfera de los pies pasa de
largo y la cápsula no. El panel lo midió en **9,30 m** de separación.

## Y el nivel del slice no puede ejercerlo

**Cero cruces en 4.900 emplazamientos y cero divergencias en 3.600**: sus
paredes son verticales y de altura completa, así que tocan a la esfera igual que
a la cápsula. La geometría de este criterio se **autora**.

## El sabotaje del v1 era imposible por construcción

«Invertir el orden de los casquetes» separa **0,000e+00**: la distancia a un
segmento es invariante al orden de sus extremos. En su lugar va **desplazar el
casquete superior a `h` en vez de a `h − r`**, que sí cambia la geometría.

## El oráculo resuelve el cruce, y no comparte el filtro de clase

El oráculo ingenuo —mínimo sobre los dos extremos y las tres aristas— da hasta
**1,000000 m donde la distancia real es 0,0** cuando el segmento atraviesa la
cara, y firmaría en verde un cuerpo que cruza la pared. Aquí el oráculo muestrea
el eje densamente, que no puede tener ese punto ciego.
"""

import math

import numpy as np
import pytest

from engine.collision import (
    BODY_RADIUS,
    CollisionMesh,
    ScalarCollider,
    TriangleGrid,
    suggest_cell_size,
)
from engine.collision.brute import closest_point_triangle
from engine.collision.resolve import BODY_HEIGHT, capsule_segment

#: Muestras del eje para el oráculo. 400 deja el error de discretización en
#: `largo/400` ≈ 2 mm sobre una cápsula de 1,8, muy por debajo de lo que
#: cualquier brazo de este criterio mide.
MUESTRAS = 400


def _malla(triangulos) -> CollisionMesh:
    vertices = np.array([v for tri in triangulos for v in tri], dtype=np.float32)
    return CollisionMesh(vertices, np.arange(len(vertices), dtype=np.int32).reshape(-1, 3))


def _quad(x0, y0, z0, x1, y1, z1):
    """Un panel vertical en XY, con sus dos triángulos."""
    a, b, c, d = (x0, y0, z0), (x1, y0, z1), (x1, y1, z1), (x0, y1, z0)
    return [(a, b, c), (a, c, d)]


def _oraculo(malla: CollisionMesh, lo, hi) -> float:
    """Distancia real del eje a la malla, **por muestreo denso**.

    No comparte código con la consulta y **no tiene el punto ciego del cruce**:
    si el eje atraviesa la cara, alguna muestra cae encima y la distancia sale 0.
    """
    puntos = np.array(
        [[lo[i] + (hi[i] - lo[i]) * k / MUESTRAS for i in range(3)] for k in range(MUESTRAS + 1)],
        dtype=np.float32,
    )
    mejor = math.inf
    for t in range(malla.count):
        q = closest_point_triangle(
            puntos,
            np.repeat(malla.v0[t : t + 1], len(puntos), 0),
            np.repeat(malla.v1[t : t + 1], len(puntos), 0),
            np.repeat(malla.v2[t : t + 1], len(puntos), 0),
        )
        mejor = min(mejor, float(np.linalg.norm(q - puntos, axis=1).min()))
    return mejor


def _d(contacto) -> str:
    """La distancia de un contacto, o «sin contacto». Para los informes."""
    return "sin contacto" if contacto is None else f"{math.sqrt(contacto[0]):.4f}"


def _colisionador(malla):
    return ScalarCollider(TriangleGrid(malla, cell_size=suggest_cell_size(malla)))


class TestU7Capsula:
    #: Las dos bandas que separan, **medidas y no elegidas**. Con el cuerpo de
    #: pie, la esfera alcanza `y` en [0,40 .. 1,40] y la cápsula en
    #: [0,00 .. 1,80], así que separan las bandas que caen fuera de la primera y
    #: dentro de la segunda: por arriba y por abajo.
    #:
    #: **Y la banda del pecho NO separa**, medido: a (0,90 .. 1,20) los dos
    #: cuerpos dan 0,3000. Es donde la esfera está centrada. Ponerla ahí sería un
    #: brazo que no puede fallar.
    @pytest.mark.parametrize(
        ("nombre", "banda"),
        [("a la cabeza", (1.60, 2.20)), ("a los pies", (0.00, 0.30))],
    )
    def test_la_capsula_ve_el_panel_que_la_esfera_no(self, nombre, banda, capsys) -> None:
        """**La geometría autorada, porque el nivel del slice no la tiene.**"""
        y0, y1 = banda
        # x=0,30: dentro del radio. Con 0,70 el panel queda fuera del alcance
        # de los DOS cuerpos y la escena no separa nada -- medido.
        malla = _malla(_quad(0.30, y0, -3.0, 0.30, y1, 3.0))
        escalar = _colisionador(malla)
        # El cuerpo, con los pies en el suelo: su centro está a `h/2`.
        x, y, z = 0.0, BODY_HEIGHT * 0.5, 0.0

        capsula = escalar.closest_contact_capsule(x, y, z, BODY_RADIUS, BODY_HEIGHT)
        esfera = escalar.closest_contact_capsule(x, y, z, BODY_RADIUS, 2 * BODY_RADIUS)
        d_capsula = math.sqrt(capsula[0]) if capsula else math.inf
        d_esfera = math.sqrt(esfera[0]) if esfera else math.inf

        lo, hi = capsule_segment(x, y, z, BODY_RADIUS, BODY_HEIGHT)
        referencia = _oraculo(malla, lo, hi)
        with capsys.disabled():
            print(
                f"\nU7/{nombre} - panel en y=[{y0}, {y1}], cuerpo con los pies en 0\n"
                f"  capsula {d_capsula:.4f} (oraculo {referencia:.4f}) · "
                f"esfera {'sin contacto' if d_esfera == math.inf else f'{d_esfera:.4f}'}"
            )
        assert capsula is not None, "la cápsula no ve el panel: no compra nada"
        assert abs(d_capsula - referencia) < 5e-3, (
            f"la cápsula dice {d_capsula:.6f} y el oráculo {referencia:.6f}"
        )
        assert esfera is None, (
            "la esfera TAMBIÉN ve el panel: la escena no separa los dos cuerpos y "
            "el criterio no diría si la cápsula compra algo"
        )

    def test_la_prueba_de_cruce_separa(self, capsys) -> None:
        """**El sabotaje que decide si la prueba de cruce hace falta.**

        Se desactiva la rama de cruce y se mide sobre un caso donde el eje
        **atraviesa** una losa horizontal. Sin la prueba, la distancia sale la de
        la arista más cercana en vez de cero.
        """
        import engine.collision.resolve as modulo

        # Losa pequeña a la altura del pecho: el eje la atraviesa por el centro y
        # sus aristas quedan lejos, para que la diferencia sea grande.
        losa = _malla(
            [
                ((-1.0, 0.9, -1.0), (1.0, 0.9, -1.0), (1.0, 0.9, 1.0)),
                ((-1.0, 0.9, -1.0), (1.0, 0.9, 1.0), (-1.0, 0.9, 1.0)),
            ]
        )
        escalar = _colisionador(losa)
        # **El eje NO puede caer sobre la diagonal del quad.** Medido: en
        # `(0, 0)` el eje corta la arista COMPARTIDA de los dos triángulos, así
        # que la versión barata encuentra distancia 0 por ahí y el sabotaje
        # separa 0,0000 -- sin que la prueba de cruce tenga nada que ver.
        # Apartado a `(0,40, -0,20)`, dentro de la cara, separa **0,4000**.
        x, y, z = 0.40, 0.9, -0.20
        lo, hi = capsule_segment(x, y, z, BODY_RADIUS, BODY_HEIGHT)
        referencia = _oraculo(losa, lo, hi)

        con = escalar.closest_contact_capsule(x, y, z, BODY_RADIUS, BODY_HEIGHT)
        d_con = math.sqrt(con[0]) if con else math.inf

        original = modulo.ScalarCollider._capsule_triangle

        def sin_cruce(self, lo_, hi_, t):
            """La versión barata: casquetes y aristas, sin prueba de cruce."""
            qa = self._closest(lo_, t)
            d2a = sum((lo_[i] - qa[i]) ** 2 for i in range(3))
            qb = self._closest(hi_, t)
            d2b = sum((hi_[i] - qb[i]) ** 2 for i in range(3))
            mejor_d2, mejor_q = (d2a, qa) if d2a <= d2b else (d2b, qb)
            a, b, c = self._v0[t], self._v1[t], self._v2[t]
            for e0, e1 in ((a, b), (b, c), (c, a)):
                d2 = modulo._segment_segment_d2(lo_, hi_, e0, e1)
                if d2 < mejor_d2:
                    mejor_d2 = d2
                    mejor_q = modulo._closest_on_segment(lo_, hi_, e0, e1)
            return mejor_d2, mejor_q

        modulo.ScalarCollider._capsule_triangle = sin_cruce
        try:
            sin = escalar.closest_contact_capsule(x, y, z, BODY_RADIUS, BODY_HEIGHT)
            d_sin = math.sqrt(sin[0]) if sin else math.inf
        finally:
            modulo.ScalarCollider._capsule_triangle = original

        with capsys.disabled():
            print(
                f"U7/cruce - el eje ATRAVIESA la losa. oraculo {referencia:.6f}\n"
                f"  con prueba de cruce: {d_con:.6f}\n"
                f"  SIN prueba de cruce: {'sin contacto' if d_sin == math.inf else f'{d_sin:.6f}'}"
                f"  -> separa {abs(d_sin - d_con) if d_sin != math.inf else math.inf}"
            )
        assert referencia < 1e-4, "el eje no atraviesa la losa: la escena no vale"
        assert d_con < 1e-4, f"con la prueba de cruce la distancia sale {d_con:.6f}, debería ser 0"
        assert d_sin > 1e-3, (
            "la versión sin prueba de cruce da lo mismo: el sabotaje no separa y "
            "conservar la prueba no estaría justificado"
        )

    def test_el_sabotaje_del_casquete_desplazado_separa(self, capsys) -> None:
        """**El sabotaje que sustituye al imposible del v1.**

        «Invertir el orden de los casquetes» separa 0,000e+00 por construcción.
        Éste desplaza el casquete superior a `h` en vez de a `h − r`: la cápsula
        sobresale un radio y toca lo que no debía.
        """
        # Banda (1,90 .. 2,40) a x=0,30: la cápsula sana llega a 1,80 y no la
        # toca; con el casquete desplazado llega a 2,30 y la toca a 0,3162.
        malla = _malla(_quad(0.30, 1.90, -3.0, 0.30, 2.40, 3.0))
        escalar = _colisionador(malla)
        x, y, z = 0.0, BODY_HEIGHT * 0.5, 0.0

        sano = escalar.closest_contact_capsule(x, y, z, BODY_RADIUS, BODY_HEIGHT)
        # El sabotaje: la cápsula mide `h` de eje en vez de `h - 2r`.
        saboteada = escalar.closest_contact_capsule(
            x, y, z, BODY_RADIUS, BODY_HEIGHT + 2 * BODY_RADIUS
        )
        with capsys.disabled():
            print(
                f"U7/casquete - panel justo encima de la coronilla:\n"
                f"  sano      {_d(sano)}\n"
                f"  saboteado {_d(saboteada)}"
            )
        assert sano is None, "la cápsula sana ya toca el panel: la escena no separa"
        assert saboteada is not None, (
            "desplazar el casquete no cambia nada: el sabotaje no separa, igual que "
            "el de «invertir el orden» que el v1 traía"
        )

    def test_el_orden_de_los_casquetes_NO_separa(self) -> None:
        """**Fijado como sabotaje inválido, para que no vuelva.**

        La distancia a un segmento es invariante al orden de sus extremos, así
        que este «sabotaje» es un no-op por construcción. El v1 lo traía.
        """
        malla = _malla(_quad(0.30, 0.9, -3.0, 0.30, 1.2, 3.0))
        escalar = _colisionador(malla)
        lo, hi = capsule_segment(0.0, BODY_HEIGHT * 0.5, 0.0, BODY_RADIUS, BODY_HEIGHT)
        directo = escalar._capsule_triangle(lo, hi, 0)[0]
        invertido = escalar._capsule_triangle(hi, lo, 0)[0]
        assert directo == invertido, (
            "invertir los casquetes SÍ cambia el resultado: o la implementación "
            "depende del orden, que sería un defecto, o este test ya no aplica"
        )

    def test_con_altura_de_esfera_la_capsula_ES_la_esfera(self) -> None:
        """El control que impide que la cápsula sea otro motor.

        Con `height = 2r` el segmento degenera a un punto. Si los dos caminos
        divergieran ahí, la M de cruce entre cuerpos pasaría a ser una frontera
        entre dos geometrías distintas.
        """
        malla = _malla(_quad(0.30, 0.0, -3.0, 0.30, 3.0, 3.0))
        escalar = _colisionador(malla)
        for y in (0.5, 1.0, 1.5):
            esfera = escalar.closest_contact(0.0, y, 0.0, BODY_RADIUS)
            degenerada = escalar.closest_contact_capsule(0.0, y, 0.0, BODY_RADIUS, 2 * BODY_RADIUS)
            assert (esfera is None) == (degenerada is None)
            if esfera is not None:
                assert abs(esfera[0] - degenerada[0]) < 1e-9
                assert esfera[1] == degenerada[1]
