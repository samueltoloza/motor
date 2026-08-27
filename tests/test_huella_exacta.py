"""Subsistema 83 de la Fase 23 — la rejilla inserta por **huella**, no por caja.

Es el tercer brazo de `V3` y el que decide si el subsistema hizo algo.

## El defecto, medido por el panel sobre la colisión REAL de la referencia

`TriangleGrid` metía cada triángulo en todas las celdas que cortaba su **caja
XZ**, mientras el docstring de la clase prometía la huella. La caja XZ mediana de
un triángulo de la referencia mide entre 2,00 y 3,63 veces el área del triángulo.

Eso no es desperdicio de memoria: es un **suelo de ocupación que ninguna celda
baja**. Con `cell_size → 0` la ocupación converge al número máximo de cajas que
cubren un mismo punto, y ese número no depende de la celda:

    nivel            cobertura por CAJA   por HUELLA   ganancia
    castle_grounds          16                 5        x3,20
    bob                     38                 6        x6,33
    castle_inside           25                 6        x4,17
    bbh                     30                12        x2,50

En `bob` (38) y `bbh` (30) el suelo estaba en o por encima de
`MAX_CELL_OCCUPANCY`, así que **ninguna parametrización de rejilla uniforme podía
cumplirlo, nunca**. La causa era la política de inserción y no la geometría, y
por eso el arreglo es rasterización conservadora y no un BVH — que es lo que el
diseño v1 había descartado por caro sin mirar la alternativa barata.

## Dos errores míos al escribir este criterio, y los dos son defectos catalogados

**Medí la magnitud equivocada.** La primera versión usaba `max_occupancy` a una
celda concreta, y el ×2,50–6,33 de la tabla es **cobertura por punto** — el suelo
asintótico. No son lo mismo: a la celda sugerida la ganancia real sobre la
referencia es ×1,13–1,61, y por punto es ×2,50–6,33. Poner la puerta de una
magnitud sobre la medida de otra la habría hecho fallar con el motor sano.

**Y mi escena no visitaba el régimen.** Una escalinata de cuadriláteros alineados
con los ejes da ×1,20, y un abanico de triángulos que comparten vértice da
**×1,00** — ahí la caja *es* la huella, o todos cubren el vértice de verdad. Lo
que reproduce el defecto son **triángulos largos y finos cruzados en ángulo**,
que es la firma de la geometría de la referencia.

## Lo que este criterio NO promete

**No promete que la rejilla pase `MAX_CELL_OCCUPANCY`.** Medido a la celda
sugerida, 8 de 8 niveles reales siguen por encima. Lo que promete es la
**ganancia** y que **no se pierda ni un contacto**, que es lo único que podría
corromper.

Que la rejilla quepa es asunto de la celda, y la celda la decide `V3` contra
candidatos por consulta. Prometer aquí lo que no se entrega sería exactamente el
defecto que este proyecto lleva veintitrés fases cazando.
"""

import math

import numpy as np
import pytest
from games.plataformas.nivel import build_level

from engine.collision import (
    BODY_RADIUS,
    CollisionMesh,
    ScalarCollider,
    TriangleGrid,
    find_ceiling,
    find_floor,
    find_walls,
)
from engine.collision.brute import closest_point_triangle

#: La ganancia mínima sobre la cobertura del peor punto. **Medida, no elegida:**
#: es el peor de los cuatro niveles de la referencia que el panel midió
#: (`bbh`, ×2,50). La escena de abajo da ×3,00, dentro de ese rango.
GANANCIA_MINIMA = 2.5

CELDA = 1.5


def _por_caja(self, cell, tri):
    """La política vieja: todo par sobrevive. Es el saboteador de este fichero."""
    return np.ones(len(cell), dtype=bool)


def _rejilla(malla, cs, *, exacta: bool) -> TriangleGrid:
    original = TriangleGrid._footprint_mask
    if not exacta:
        TriangleGrid._footprint_mask = _por_caja
    try:
        return TriangleGrid(malla, cell_size=cs)
    finally:
        TriangleGrid._footprint_mask = original


def _agujas(n: int = 24, largo: float = 25.0, ancho: float = 0.6) -> CollisionMesh:
    """Triángulos **largos y finos cruzados en ángulo** — la firma del defecto.

    Es la geometría que reproduce el régimen de la referencia, y llegar a ella
    costó dos escenas que no lo hacían. Ver el encabezado.

    Cada aguja tiene una caja XZ enorme y una huella que es una astilla, así que
    las 24 cajas se solapan en el centro y las 24 huellas no.
    """
    v, idx = [], []
    for i in range(n):
        a = math.pi * i / n
        cx, cz = math.cos(a), math.sin(a)
        px, pz = -cz, cx
        base = len(v)
        v += [
            (-largo * cx - ancho * px, 0.15 * i, -largo * cz - ancho * pz),
            (largo * cx, 0.3 + 0.15 * i, largo * cz),
            (-largo * cx + ancho * px, 0.15 * i, -largo * cz + ancho * pz),
        ]
        idx.append((base, base + 1, base + 2))
    return CollisionMesh(np.array(v, dtype=np.float32), np.array(idx, dtype=np.int32))


def _cobertura(malla: CollisionMesh, n: int = 220) -> tuple[int, int]:
    """Cuántos triángulos cubren el peor punto: `(por caja, por huella)`.

    **Es la magnitud de la que sale la puerta**, y no `max_occupancy`. Medirlo a
    una celda concreta mezcla el suelo con el efecto de la celda y da un número
    la mitad de grande.

    Se calcula aquí y no se le pide al motor **a propósito**: si la referencia
    saliera de `TriangleGrid`, el criterio compararía el motor consigo mismo por
    otra ruta, que es el defecto que la Fase 21 cometió cuatro veces.
    """
    bb = malla.bbox_xz
    xs = np.linspace(float(malla.v0[:, 0].min()), float(malla.v0[:, 0].max()), n)
    zs = np.linspace(float(malla.v0[:, 2].min()), float(malla.v0[:, 2].max()), n)
    peor_caja = peor_huella = 0
    for x in xs:
        dentro = np.nonzero((bb[:, 0] <= x) & (x <= bb[:, 2]))[0]
        if not len(dentro):
            continue
        for z in zs:
            sel = dentro[(bb[dentro, 1] <= z) & (z <= bb[dentro, 3])]
            peor_caja = max(peor_caja, len(sel))
            if len(sel) <= peor_huella:
                continue
            a, b, c = malla.v0[sel], malla.v1[sel], malla.v2[sel]
            d1 = (x - b[:, 0]) * (a[:, 2] - b[:, 2]) - (a[:, 0] - b[:, 0]) * (z - b[:, 2])
            d2 = (x - c[:, 0]) * (b[:, 2] - c[:, 2]) - (b[:, 0] - c[:, 0]) * (z - c[:, 2])
            d3 = (x - a[:, 0]) * (c[:, 2] - a[:, 2]) - (c[:, 0] - a[:, 0]) * (z - a[:, 2])
            neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
            pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
            peor_huella = max(peor_huella, int((~(neg & pos)).sum()))
    return peor_caja, peor_huella


@pytest.fixture(scope="module")
def escena():
    return _agujas()


class TestLaHuellaExactaGana:
    def test_la_escena_visita_el_regimen(self, escena, capsys) -> None:
        """**Precondición**, y me hizo falta dos veces. Ver el encabezado."""
        caja, huella = _cobertura(escena)
        with capsys.disabled():
            print(
                f"\n83/escena - {escena.count} agujas largas cruzadas en angulo\n"
                f"  cobertura del peor punto: CAJA {caja} · HUELLA {huella} · "
                f"ganancia x{caja / huella:.2f}\n"
                f"  (referencia: bbh x2,50 · castle_grounds x3,20 · bob x6,33)"
            )
        assert caja > huella, (
            f"caja {caja} y huella {huella}: la escena no distingue las dos "
            f"políticas y el brazo de abajo pasaría por casualidad"
        )

    def test_la_ganancia_llega_al_minimo_declarado(self, escena) -> None:
        caja, huella = _cobertura(escena)
        assert caja / huella >= GANANCIA_MINIMA, (
            f"la huella exacta sólo gana ×{caja / huella:.2f} y el mínimo declarado "
            f"es ×{GANANCIA_MINIMA} — el peor de los cuatro niveles de la referencia. "
            f"O la rasterización no recorta, o la escena dejó de visitar el régimen"
        )

    def test_el_indice_encoge(self, escena, capsys) -> None:
        """El otro lado del mismo hecho: menos pares (celda, triángulo)."""
        caja = _rejilla(escena, CELDA, exacta=False)
        huella = _rejilla(escena, CELDA, exacta=True)
        a, b = int(np.asarray(caja.counts).sum()), int(np.asarray(huella.counts).sum())
        with capsys.disabled():
            print(f"83/indice - entradas: caja {a:,} -> huella {b:,}  ({b / a - 1:+.1%})")
        assert b < a, "la huella exacta no quita ni una entrada: no está recortando nada"


class TestLaHuellaExactaNoPierdeNADA:
    """**El brazo que impide la corrupción silenciosa.**

    Un par conservado de más cuesta un candidato. Un par perdido es un contacto
    que el motor deja de ver, y eso no lo publica ningún observable — es la clase
    de fallo que este proyecto tiene catalogada como la peor.
    """

    @staticmethod
    def _puntos(m: CollisionMesh, n: int) -> np.ndarray:
        rng = np.random.default_rng(83)
        return np.stack(
            [
                rng.uniform(float(m.v0[:, 0].min()), float(m.v0[:, 0].max()), n),
                rng.uniform(float(m.v0[:, 1].min()), float(m.v0[:, 1].max()) + 1.0, n),
                rng.uniform(float(m.v0[:, 2].min()), float(m.v0[:, 2].max()), n),
            ],
            axis=1,
        ).astype(np.float32)

    @pytest.mark.parametrize("cual", ("agujas", "nivel del juego"))
    def test_las_consultas_dan_lo_MISMO_que_por_caja(self, cual, capsys) -> None:
        malla = _agujas() if cual == "agujas" else CollisionMesh(*build_level())
        caja = _rejilla(malla, CELDA, exacta=False)
        huella = _rejilla(malla, CELDA, exacta=True)
        p = self._puntos(malla, 4000)

        d_floor = int((find_floor(caja, p)[1] != find_floor(huella, p)[1]).sum())
        d_ceil = int((find_ceiling(caja, p)[1] != find_ceiling(huella, p)[1]).sum())
        a_pares, a_tri = find_walls(caja, p, BODY_RADIUS)
        b_pares, b_tri = find_walls(huella, p, BODY_RADIUS)
        d_walls = len(
            set(zip(a_pares.tolist(), a_tri.tolist(), strict=True))
            ^ set(zip(b_pares.tolist(), b_tri.tolist(), strict=True))
        )

        c_caja, c_huella = ScalarCollider(caja), ScalarCollider(huella)
        d_contacto = 0
        for x, y, z in p[:800]:
            u = c_caja.closest_contact(float(x), float(y), float(z), BODY_RADIUS)
            v = c_huella.closest_contact(float(x), float(y), float(z), BODY_RADIUS)
            if (u is None) != (v is None) or (u is not None and u[1] != v[1]):
                d_contacto += 1

        with capsys.disabled():
            print(
                f"83/exactitud [{cual}] - {len(p):,} consultas: floor {d_floor} · "
                f"ceiling {d_ceil} · walls {d_walls} · closest_contact {d_contacto}"
            )
        assert (d_floor, d_ceil, d_walls, d_contacto) == (0, 0, 0, 0), (
            "la huella exacta cambia el resultado de una consulta: no es conservadora "
            "y está perdiendo geometría que el motor tiene que ver"
        )

    def test_contra_la_fuerza_bruta(self, capsys) -> None:
        """**La referencia de fuera.** Comparar las dos rejillas entre sí no
        detectaría un defecto que las dos compartan.

        La referencia es un barrido **exhaustivo de todos los triángulos**, y no
        `find_walls_brute`, por una razón medida: las agujas de esta escena son
        casi horizontales, así que **ninguna es de clase PARED** y la bruta de
        paredes devolvía el conjunto vacío. Un brazo que compara dos conjuntos
        vacíos pasa siempre — el criterio que no puede fallar, otra vez.

        La exhaustiva no filtra por clase, así que ejerce sobre las 24 agujas.
        """
        malla = _agujas()
        huella = _rejilla(malla, CELDA, exacta=True)
        collider = ScalarCollider(huella)
        p = self._puntos(malla, 900)
        r2 = BODY_RADIUS * BODY_RADIUS

        perdidos = inventados = con_contacto = 0
        for x, y, z in p:
            punto = np.array([[x, y, z]], dtype=np.float32)
            q = closest_point_triangle(
                np.repeat(punto, malla.count, axis=0), malla.v0, malla.v1, malla.v2
            )
            d2 = ((q - punto) ** 2).sum(axis=1)
            esperado = set(np.flatnonzero(d2 <= r2).tolist())
            obtenido = set(
                t
                for _d2, t, *_q in collider.contacts_within(
                    float(x), float(y), float(z), BODY_RADIUS
                )
            )
            if esperado:
                con_contacto += 1
            perdidos += len(esperado - obtenido)
            inventados += len(obtenido - esperado)

        with capsys.disabled():
            print(
                f"83/bruta - {len(p):,} consultas exhaustivas sobre {malla.count} agujas: "
                f"{con_contacto} con contacto · perdidos {perdidos} · inventados {inventados}"
            )
        assert con_contacto > 0, "ninguna consulta encuentra contacto: el brazo no ejerce"
        assert perdidos == 0, "la rejilla por huella PIERDE triángulos que el cuerpo toca"
        assert inventados == 0, "la rejilla por huella devuelve triángulos fuera de alcance"

    def test_el_triangulo_de_canto_no_desaparece(self, capsys) -> None:
        """**El caso límite del mecanismo, escrito porque casi lo rompo.**

        Un triángulo vertical visto de canto tiene aristas cuya normal XZ es cero.
        Si el SAT tratara ese eje como separador, el triángulo no entraría en
        ninguna celda y **desaparecería del mundo sin un mensaje**.
        """
        v = np.array([(0.0, 0.0, 5.0), (10.0, 0.0, 5.0), (5.0, 4.0, 5.0)], dtype=np.float32)
        malla = CollisionMesh(v, np.array([[0, 1, 2]], dtype=np.int32))
        g = _rejilla(malla, 0.5, exacta=True)
        entradas = int(np.asarray(g.counts).sum())
        with capsys.disabled():
            print(f"83/canto - triangulo vertical de canto: {entradas} entradas en el indice")
        assert entradas > 0, (
            "un triángulo de canto no entra en ninguna celda: el SAT está tratando "
            "una normal nula como eje separador y la geometría desaparece"
        )
