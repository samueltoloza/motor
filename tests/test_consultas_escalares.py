"""`U4` de la Fase 22 — la consulta de suelo responde en el borde.

## El defecto, medido sobre el nivel real

El voladizo del slice es una losa a `y = 4,0` con el borde en `x = 6,0`. Un
cuerpo de radio 0,5 **posado en la arista** —a `y = 4 + √(r² − dx²)`, que es
donde el resolutor lo deja— tiene contacto real con la losa a distancia 0,5000
clavada. `find_floor`, que toma un punto y exige contención XZ, en esa banda:

- con `max_drop = 4`: **«sin suelo» en 19 de 19** posiciones barridas.
- con `max_drop = inf`: **no dice «sin suelo»**, dice `h = −0,0000` — el suelo
  del nivel, **4,0000 m por debajo** del triángulo que el cuerpo está tocando.
  Una respuesta **equivocada**, que es peor que una ausencia.

La banda mide exactamente `radius` alrededor de **cada** borde del nivel. En un
plataformas 3D los bordes son el género entero.

## Por qué el arreglo del v1 no arreglaba nada

El diseño v1 decía «la consulta de hoy desplazada al casquete inferior, más el
radio como tolerancia». Medido: consultar desde el casquete devuelve
**exactamente el mismo `h`** que desde el centro. El defecto no es la altura del
punto, es la **contención XZ**.

## La referencia no es la esfera

Es un oráculo geométrico: la distancia punto-triángulo por fuerza bruta sobre
**todos** los triángulos. Comparar la consulta con radio contra la de punto no
arbitraría —las dos fallan igual en el borde—, y comparar cápsula contra esfera
tampoco: el panel midió que ahí las dos fallan.

## `find_walls` se compara contra la FUERZA BRUTA, y no contra nada

La consulta de pared entró tarde —el subsistema 76 la dejó sin escribir y la
destapó `U1`— y entró **sin árbitro**: nada la comparaba con el camino de numpy
ni con la fuerza bruta, y `U1` sólo comprobaba que existiera y devolviera una
lista. Con eso puesto, su alcance era `radius + SUPPORT_SKIN` cuando el contrato
que numpy documenta y `S2b` valida es **`distancia ≤ radius`**.

Lo levantó migrar el producto, no un test: el slice publicaba 270 pares de pared
por el camino vectorizado y **333** por el escalar. Barrido de 8.100 posiciones
sobre el nivel real: el escalar **inventaba 3 triángulos y no perdía ninguno**,
que es la firma de un alcance de más y no de una recolección rota. Con `radius`
los dos conjuntos coinciden exactamente y el slice vuelve a 270.

El criterio de abajo es el que faltaba, y su saboteador es justo el defecto que
tenía: devolver la piel al alcance.

## La piel, y por qué el criterio la necesita declarada

Un cuerpo posado queda a distancia `radius` **clavada**, así que `d <= r` es una
comparación en el filo. Medido sin piel: **5 respuestas ciegas de 9**, en un
patrón alterno que es la firma de un empate decidido por el error de float; a
0,999 r y a 0,98 r, cero. Por eso la consulta usa `SUPPORT_SKIN`, la misma que
el subsistema 66 escribió para el mismo motivo, y no una piel propia.
"""

import math

import numpy as np
import pytest
from games.plataformas.nivel import LEDGE_Y, build_level

from engine.collision import (
    SUPPORT_SKIN,
    CollisionMesh,
    ScalarCollider,
    TriangleGrid,
    find_floor,
    suggest_cell_size,
)
from engine.collision.brute import closest_point_triangle, find_walls_brute

# El saboteador replica el interior de la consulta, y para eso necesita su
# constante de clase: escribir un 2 a mano sería un banco que se cree lo que
# el código dice en vez de leerlo.
from engine.collision.resolve import _WALL

RADIO = 0.5
BORDE_X = 6.0
Z_DEL_BARRIDO = 8.0

#: Cuántas posiciones se barren dentro de la banda. La banda mide `RADIO`, así
#: que 19 pasos de 0,025 m la cubren sin tocar sus dos extremos.
PASOS = 19


@pytest.fixture(scope="module")
def nivel():
    malla = CollisionMesh(*build_level())
    return malla, TriangleGrid(malla, cell_size=suggest_cell_size(malla))


def _distancia_real(malla, punto) -> float:
    """**El oráculo, y no comparte nada con la consulta.** Fuerza bruta sobre
    todos los triángulos, sin rejilla y sin clase de superficie."""
    indices = np.arange(malla.count)
    q = closest_point_triangle(
        np.repeat(punto, malla.count, axis=0),
        malla.v0[indices],
        malla.v1[indices],
        malla.v2[indices],
    )
    return float(np.linalg.norm(q - punto, axis=1).min())


def _posiciones_en_la_banda():
    """El cuerpo posado en la arista, que es donde el resolutor lo deja."""
    for i in range(1, PASOS + 1):
        dx = i * (RADIO / (PASOS + 1))
        yield dx, BORDE_X - dx, LEDGE_Y + math.sqrt(RADIO * RADIO - dx * dx)


class TestU4ElBordeTieneSuelo:
    def test_la_escena_pone_al_cuerpo_en_contacto(self, nivel) -> None:
        """**Precondición.** Si el cuerpo no toca, el criterio no mide nada."""
        malla, _rejilla = nivel
        for dx, x, y in _posiciones_en_la_banda():
            punto = np.array([[x, y, Z_DEL_BARRIDO]], dtype=np.float32)
            distancia = _distancia_real(malla, punto)
            assert distancia <= RADIO + 1e-5, (
                f"a dx={dx:.3f} el cuerpo está a {distancia:.6f} del nivel y el radio "
                f"es {RADIO}: no hay contacto y la posición no vale para el criterio"
            )

    def test_la_consulta_con_radio_responde_el_suelo_que_toca(self, nivel, capsys) -> None:
        _malla, rejilla = nivel
        escalar = ScalarCollider(rejilla)
        ciegos, equivocadas = 0, 0
        for _dx, x, y in _posiciones_en_la_banda():
            altura, triangulo = escalar.find_floor(x, y, Z_DEL_BARRIDO, RADIO, max_drop=4.0)
            if triangulo < 0:
                ciegos += 1
            elif abs(altura - LEDGE_Y) > 0.01:
                equivocadas += 1
        with capsys.disabled():
            print(
                f"\nU4 - banda de {RADIO} m en el borde del voladizo, {PASOS} posiciones\n"
                f"  con radio + piel ({SUPPORT_SKIN}): {ciegos} ciegos, "
                f"{equivocadas} respuestas equivocadas"
            )
        assert ciegos == 0, f"{ciegos} de {PASOS} posiciones sin suelo con contacto real"
        assert equivocadas == 0, f"{equivocadas} de {PASOS} responden un suelo que no toca"

    def test_el_sabotaje_es_la_consulta_de_punto_y_separa(self, nivel, capsys) -> None:
        """**El sabotaje ejecutado: la consulta de hoy, sin radio.**

        Y sus dos formas de fallar, que son distintas y las dos importan.
        """
        _malla, rejilla = nivel
        ciegos, equivocadas, peor_error = 0, 0, 0.0
        for _dx, x, y in _posiciones_en_la_banda():
            punto = np.array([[x, y, Z_DEL_BARRIDO]], dtype=np.float32)
            _h, t_acotado = find_floor(rejilla, punto, max_drop=4.0)
            altura, t_libre = find_floor(rejilla, punto, max_drop=np.inf)
            if int(t_acotado[0]) < 0:
                ciegos += 1
            if int(t_libre[0]) >= 0 and abs(float(altura[0]) - LEDGE_Y) > 0.01:
                equivocadas += 1
                peor_error = max(peor_error, abs(float(altura[0]) - LEDGE_Y))
        with capsys.disabled():
            print(
                f"U4/sabotaje - la consulta de PUNTO sobre la misma banda:\n"
                f"  con max_drop=4:   {ciegos}/{PASOS} sin suelo\n"
                f"  con max_drop=inf: {equivocadas}/{PASOS} equivocadas, "
                f"peor error {peor_error:.4f} m"
            )
        assert ciegos == PASOS, (
            f"la consulta de punto solo queda ciega en {ciegos} de {PASOS}: el "
            f"sabotaje no separa y el criterio no arbitraría"
        )
        assert peor_error > 1.0, (
            f"la consulta de punto solo se equivoca por {peor_error:.4f} m: sin un "
            f"error grande, «responde otro suelo» no se distingue de ruido"
        )

    def test_desplazar_el_punto_al_casquete_NO_arregla_nada(self, nivel, capsys) -> None:
        """**Lo que el diseño v1 proponía, medido.**

        Decía «la consulta de hoy desplazada, más el radio como tolerancia». Si
        eso bastara, este subsistema no haría falta.
        """
        _malla, rejilla = nivel
        iguales = 0
        for _dx, x, y in _posiciones_en_la_banda():
            centro = np.array([[x, y, Z_DEL_BARRIDO]], dtype=np.float32)
            casquete = np.array([[x, y - RADIO, Z_DEL_BARRIDO]], dtype=np.float32)
            h_centro, _t = find_floor(rejilla, centro, max_drop=np.inf)
            h_casquete, _t2 = find_floor(rejilla, casquete, max_drop=np.inf)
            if abs(float(h_centro[0]) - float(h_casquete[0])) < 1e-6:
                iguales += 1
        with capsys.disabled():
            print(
                f"U4/v1 - consultar desde el casquete da el MISMO resultado que desde "
                f"el centro en {iguales}/{PASOS} posiciones"
            )
        assert iguales == PASOS, (
            "desplazar el punto al casquete cambia el resultado en alguna posición: "
            "revisa el argumento de que el defecto es la contención XZ y no la altura"
        )

    def test_lejos_del_borde_los_dos_caminos_coinciden(self, nivel, capsys) -> None:
        """**El control.** Fuera de la banda la consulta con radio no inventa nada.

        Sin este brazo, una consulta que devolviera siempre el triángulo más
        cercano pasaría el criterio de arriba y rompería el caso normal.
        """
        _malla, rejilla = nivel
        escalar = ScalarCollider(rejilla)
        for x in (8.0, 10.0, 12.0, 14.0):
            punto = np.array([[x, LEDGE_Y + RADIO, Z_DEL_BARRIDO]], dtype=np.float32)
            altura, _t = find_floor(rejilla, punto, max_drop=4.0)
            escalar_h, escalar_t = escalar.find_floor(
                x, LEDGE_Y + RADIO, Z_DEL_BARRIDO, RADIO, max_drop=4.0
            )
            assert escalar_t >= 0
            assert abs(float(altura[0]) - escalar_h) < 1e-4, (
                f"en x={x}, bien dentro del voladizo, numpy da {altura[0]:.4f} y el "
                f"escalar {escalar_h:.4f}: los dos caminos han dejado de ser el mismo"
            )
        with capsys.disabled():
            print("U4/control - dentro del voladizo los dos caminos coinciden en 4 de 4")

    def test_el_techo_tambien_lleva_radio(self, nivel) -> None:
        """La cara inferior del voladizo, por simetría del mismo código."""
        _malla, rejilla = nivel
        escalar = ScalarCollider(rejilla)
        altura, triangulo = escalar.find_ceiling(10.0, 1.0, Z_DEL_BARRIDO, RADIO)
        assert triangulo >= 0, "no encuentra el techo del voladizo desde debajo"
        assert abs(altura - LEDGE_Y) < 0.01, f"el techo sale a {altura:.4f} y está a {LEDGE_Y}"


def _barrido():
    """8.100 posiciones sobre el nivel real, en cuatro alturas.

    Cuatro y no una porque una pared es una superficie **vertical**: barrer un
    solo plano de altura visita cada pared por una sola franja y un alcance de
    más se ve o no se ve según la franja que toque.
    """
    return [
        (1.0 + i * 0.8, y, 1.0 + j * 0.8)
        for i in range(45)
        for j in range(45)
        for y in (0.5, 1.4, 2.5, 4.5)
    ]


class TestU4LasParedesContraLaFuerzaBruta:
    """**El árbitro que a `find_walls` escalar le faltaba.** Ver el encabezado."""

    @staticmethod
    def _referencia(malla, posiciones) -> dict[int, set[int]]:
        pares, triangulos = find_walls_brute(malla, np.array(posiciones, dtype=np.float32), RADIO)
        salida: dict[int, set[int]] = {}
        for cuerpo, triangulo in zip(pares.tolist(), triangulos.tolist(), strict=True):
            salida.setdefault(cuerpo, set()).add(triangulo)
        return salida

    def test_el_conjunto_coincide_con_la_fuerza_bruta(self, nivel, capsys) -> None:
        malla, rejilla = nivel
        escalar = ScalarCollider(rejilla)
        posiciones = _barrido()
        referencia = self._referencia(malla, posiciones)

        de_mas = de_menos = distintas = 0
        total_bruta = total_escalar = 0
        for indice, (x, y, z) in enumerate(posiciones):
            esperado = referencia.get(indice, set())
            obtenido = set(escalar.find_walls(x, y, z, RADIO))
            total_bruta += len(esperado)
            total_escalar += len(obtenido)
            if obtenido != esperado:
                distintas += 1
                de_mas += len(obtenido - esperado)
                de_menos += len(esperado - obtenido)

        with capsys.disabled():
            print(
                f"\nU4/paredes - `find_walls` escalar contra la fuerza bruta\n"
                f"  {len(posiciones)} posiciones, radio {RADIO}, cuatro alturas\n"
                f"  triangulos de pared: bruta {total_bruta} - escalar {total_escalar}\n"
                f"  posiciones con conjunto distinto: {distintas}\n"
                f"  de mas {de_mas} - perdidos {de_menos}"
            )
        assert de_menos == 0, f"el escalar PIERDE {de_menos} paredes que el cuerpo sí toca"
        assert de_mas == 0, (
            f"el escalar inventa {de_mas} paredes que el cuerpo no toca: el contrato "
            f"de esta consulta es `distancia <= radius`, no `radius` más nada"
        )

    def test_el_sabotaje_es_devolverle_la_piel_al_alcance(self, nivel, capsys) -> None:
        """**El defecto que tenía, sembrado.** Si no separa, el criterio no arbitra.

        No es un saboteador inventado para la ocasión: es literalmente el
        `reach = radius + SUPPORT_SKIN` que esta consulta llevaba escrito hasta
        que migrar el producto lo destapó.
        """
        malla, rejilla = nivel
        escalar = ScalarCollider(rejilla)
        posiciones = _barrido()
        referencia = self._referencia(malla, posiciones)

        de_mas = 0
        for indice, (x, y, z) in enumerate(posiciones):
            # La consulta con la piel de vuelta, escrita aquí tal cual estaba.
            alcance = RADIO + SUPPORT_SKIN
            con_piel = set()
            for triangulo in escalar._candidates(x, z, y, alcance):
                if escalar._surface[triangulo] != _WALL:
                    continue
                q = escalar._closest((x, y, z), triangulo)
                dx, dy, dz = x - q[0], y - q[1], z - q[2]
                if dx * dx + dy * dy + dz * dz <= alcance * alcance:
                    con_piel.add(triangulo)
            de_mas += len(con_piel - referencia.get(indice, set()))

        with capsys.disabled():
            print(
                f"U4/sabotaje - con `radius + SUPPORT_SKIN` de alcance: "
                f"{de_mas} paredes inventadas sobre {len(posiciones)} posiciones "
                f"(el slice publicaba 333 pares en vez de 270)"
            )
        assert de_mas > 0, (
            "devolverle la piel al alcance no produce ni una pared de más: el "
            "criterio de arriba no está midiendo lo que dice medir"
        )
