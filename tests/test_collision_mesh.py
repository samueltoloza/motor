"""Criterio `S1` de la Fase 20: la clasificación por normal.

La partición de los triángulos en suelo, pared y techo tiene que ser
**exhaustiva y disjunta**. Suena trivial y no lo es: el panel de diseño midió
que con `np.select` o con una cadena `if-elif-else` la partición es exhaustiva y
disjunta **por construcción**, con la comparación estricta y con la no estricta,
así que el criterio no puede suspender pase lo que pase — el mismo modo de fallo
del subsistema 48, un resultado acotado por construcción.

Por eso la forma es normativa y estos tests la ejercen donde separa: con
normales cuya componente Y cae **exactamente** en el umbral. Una malla aleatoria
no produce ninguna —en float32 la probabilidad es cero—, así que se inyectan.
Sin ellas, el sabotaje no se distingue del código sano.
"""

import numpy as np
import pytest

from engine.collision.mesh import (
    MARGINAL_BAND,
    NORMAL_Y_FLOOR,
    CollisionMesh,
    InconsistentClassification,
    SurfaceClass,
    classify,
)


def _classify_saboteada(normal_y: np.ndarray, threshold: float) -> np.ndarray:
    """El sabotaje declarado en `S1`: comparación no estricta en el umbral.

    Es el defecto que se comete de verdad —un `>=` donde iba un `>`— y el que
    mete un triángulo en dos clases sin que nada falle aguas abajo: lo verían la
    consulta de suelo y la de pared, cada una con su respuesta.
    """
    floor = normal_y >= threshold
    wall = np.abs(normal_y) <= threshold
    ceiling = normal_y <= -threshold
    return np.stack((floor, wall, ceiling))


def _normales_con_el_borde(n: int = 200_000, borde: int = 2_000) -> np.ndarray:
    """Componentes Y barriendo todo el rango, más el borde exacto y ±1 ULP."""
    rng = np.random.default_rng(20)
    barrido = rng.uniform(-1.0, 1.0, n).astype(np.float32)
    t = np.float32(NORMAL_Y_FLOOR)
    exacto = np.full(borde, t, dtype=np.float32)
    arriba = np.nextafter(exacto, np.float32(1.0))
    abajo = np.nextafter(exacto, np.float32(-1.0))
    return np.concatenate((barrido, exacto, -exacto, arriba, abajo))


class TestS1Clasificacion:
    def test_la_particion_es_exhaustiva_y_disjunta(self) -> None:
        """Cada triángulo en exactamente una clase, incluido el borde exacto."""
        ny = _normales_con_el_borde()
        por_triangulo = classify(ny, NORMAL_Y_FLOOR).sum(axis=0)

        en_dos = int((por_triangulo > 1).sum())
        en_ninguna = int((por_triangulo == 0).sum())
        assert en_dos == 0, f"{en_dos} triángulos clasificados en dos clases"
        assert en_ninguna == 0, f"{en_ninguna} triángulos sin clase"

    def test_el_sabotaje_del_umbral_separa(self) -> None:
        """El sabotaje tiene que romper el criterio, y por su propia razón.

        Un sabotaje que no separa certifica un criterio que no mira donde dice.
        El panel encontró seis así en el diseño v1, y este es uno de los que
        reescribió: se exige que los del borde caigan en **dos** clases, no que
        «algo falle».
        """
        ny = _normales_con_el_borde()
        borde = ny == np.float32(NORMAL_Y_FLOOR)

        por_triangulo = _classify_saboteada(ny, NORMAL_Y_FLOOR).sum(axis=0)

        assert int((por_triangulo[borde] > 1).sum()) == int(borde.sum()), (
            "el sabotaje no metió en dos clases a los triángulos del umbral: "
            "el criterio S1 no estaría mirando donde dice"
        )

    def test_una_malla_aleatoria_no_ejerce_el_criterio(self) -> None:
        """El control que explica por qué el borde se inyecta.

        Sin este test, alguien podría cambiar la malla del banco por una
        aleatoria «más realista» y el criterio seguiría en verde sin ejercer
        nada. Aquí queda escrito que el sabotaje **no** separa sin el borde.
        """
        rng = np.random.default_rng(21)
        ny = rng.uniform(-1.0, 1.0, 200_000).astype(np.float32)
        assert not np.any(ny == np.float32(NORMAL_Y_FLOOR))

        por_triangulo = _classify_saboteada(ny, NORMAL_Y_FLOOR).sum(axis=0)
        assert np.all(por_triangulo == 1), (
            "una malla aleatoria distinguió sano de saboteado, lo que invalida "
            "el motivo por el que el borde se inyecta"
        )

    def test_las_clases_son_las_que_dice_la_geometria(self) -> None:
        """Un suelo, una pared y un techo conocidos caen donde deben."""
        vertices = np.array(
            [
                [0.0, 0.0, 0.0],  # suelo: (v1-v0)x(v2-v0) apunta a +Y
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],  # pared: normal en el plano XZ, ny = 0
                [0.0, 1.0, 0.0],
                [1.0, 0.0, 0.0],
                [0.0, 2.0, 0.0],  # techo: la misma vuelta al revés, -Y
                [1.0, 2.0, 0.0],
                [0.0, 2.0, 1.0],
            ],
            dtype=np.float32,
        )
        indices = np.arange(9, dtype=np.uint32).reshape(3, 3)
        mesh = CollisionMesh(vertices, indices)

        assert mesh.count == 3
        assert list(mesh.surface) == [
            int(SurfaceClass.FLOOR),
            int(SurfaceClass.WALL),
            int(SurfaceClass.CEILING),
        ]

    def test_los_degenerados_se_retiran_y_se_cuentan(self) -> None:
        """Un triángulo de área nula no tiene normal y no puede clasificarse.

        Si se dejara pasar, su normal sería el vector cero, `|ny| = 0` caería por
        debajo del umbral y acabaría **de pared**: un candidato fantasma que la
        rejilla indexa y consulta en todos los frames de la partida sin producir
        jamás un contacto.
        """
        vertices = np.array(
            [
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
                [5.0, 0.0, 5.0],  # colapsado a un punto
                [5.0, 0.0, 5.0],
                [5.0, 0.0, 5.0],
                [0.0, 0.0, 0.0],  # colapsado a un segmento
                [2.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
            ],
            dtype=np.float32,
        )
        indices = np.arange(9, dtype=np.uint32).reshape(3, 3)
        mesh = CollisionMesh(vertices, indices)

        assert mesh.degenerate_dropped == 2
        assert mesh.count == 1
        assert mesh.surface[0] == int(SurfaceClass.FLOOR)

    def test_la_banda_fragil_se_publica(self) -> None:
        """`marginal_count` cuenta lo que el criterio no puede garantizar.

        Un «la partición es correcta» sin decir cuántos triángulos viven a un
        cambio de última cifra de reclasificarse se lee como si esa banda no
        existiera.
        """
        # Rampas cuya normal se acerca al umbral por los dos lados.
        pendientes = np.array([0.0, NORMAL_Y_FLOOR * 0.5, 1.0], dtype=np.float64)
        vertices = []
        for i, ny_objetivo in enumerate(pendientes):
            # Triángulo con normal ≈ (0, ny, ±sqrt(1-ny²)) y desplazado en X.
            dz = float(np.sqrt(max(0.0, 1.0 - ny_objetivo**2)))
            base = float(i) * 10.0
            vertices += [
                [base, 0.0, 0.0],
                [base + 1.0, 0.0, 0.0],
                [base, dz, -ny_objetivo],
            ]
        mesh = CollisionMesh(np.array(vertices, dtype=np.float32), np.arange(9, dtype=np.uint32))

        esperados = int((np.abs(np.abs(mesh.normal[:, 1]) - NORMAL_Y_FLOOR) < MARGINAL_BAND).sum())
        assert mesh.marginal_count == esperados

    def test_una_particion_rota_lanza_en_la_construccion(self) -> None:
        """La guarda existe porque el defecto, sin ella, es mudo.

        Un triángulo en dos clases lo ven dos consultas distintas, cada una con
        su respuesta; uno en ninguna es geometría que deja de existir para el
        motor. Ninguna de las dos cosas falla por su cuenta.
        """
        # Una pared vertical: `ny = 0`. Con un umbral negativo, `ny > t` y
        # `ny < -t` se cumplen las dos a la vez y el triángulo cae en suelo y en
        # techo. Es la forma más barata de provocar la inconsistencia sin tocar
        # el módulo — y necesita **esta** geometría: con un suelo (`ny = 1`) o
        # un techo (`ny = -1`) el mismo umbral deja una sola clase y la guarda
        # no dispararía.
        vertices = np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]], dtype=np.float32)
        indices = np.arange(3, dtype=np.uint32).reshape(1, 3)

        with pytest.raises(InconsistentClassification):
            CollisionMesh(vertices, indices, threshold=-0.5)
