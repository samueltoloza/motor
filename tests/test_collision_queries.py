"""Criterios `S2`, `S2b` y `S3` de la Fase 20: las consultas contra su oráculo.

Un índice espacial es una optimización, y una optimización sin oráculo solo se
puede declarar rápida. Aquí todo se compara contra `engine.collision.brute`, que
prueba todos los triángulos de la clase y cuya semántica **es** la definición de
las consultas.

**Estos tests atan la conducta; no publican el número del criterio.** `S2` pide
10.000 puntos × 20 semillas sobre una malla de ≥ 50.000 triángulos y eso es
trabajo de banco: aquí la malla es de unos pocos miles para que el CI siga siendo
CI. Lo que sí se conserva entero es lo que hace falsable al criterio — el
oráculo, el barrido de `r/cs`, y **sabotajes que separan con su número medido**.
"""

from collections import Counter

import numpy as np
import pytest

from collision_meshes import closed_box, overhang, two_floors, wall_field
from engine.collision.brute import find_ceiling_brute, find_floor_brute, find_walls_brute
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import CollisionMesh, SurfaceClass
from engine.collision.queries import find_ceiling, find_floor, find_walls


class _MallaIndexadaPorCentroide:
    """El sabotaje de `S2`: cada triángulo entra solo en la celda de su centroide.

    Se implementa colapsando la caja XZ a su centro, que es exactamente lo que
    produciría una inserción por centroide, sin tocar el módulo. El defecto es
    el que se comete de verdad al escribir el índice —una entrada por triángulo,
    como en `SpatialGrid`— y el que el diseño v1 no tenía como sabotaje porque
    heredó el del raycast de la Fase 11, que aquí no puede fallar.
    """

    def __init__(self, mesh: CollisionMesh) -> None:
        self._mesh = mesh
        cx = (mesh.bbox_xz[:, 0] + mesh.bbox_xz[:, 2]) * 0.5
        cz = (mesh.bbox_xz[:, 1] + mesh.bbox_xz[:, 3]) * 0.5
        self.bbox_xz = np.ascontiguousarray(np.stack((cx, cz, cx, cz), axis=1), dtype=np.float32)

    def __getattr__(self, name):
        return getattr(self._mesh, name)


def _malla_con_voladizo():
    verts, idx = overhang()
    return CollisionMesh(verts, idx)


def _puntos_pegados_a_paredes(mesh: CollisionMesh, n: int, alcance: float, seed: int) -> np.ndarray:
    """Puntos a distancia del orden de `alcance` de alguna pared.

    **Los puntos uniformes no sirven para un criterio de radio**, y esto costó
    un fallo antes de escribirse: con 1.500 puntos repartidos por 1.600 m² y
    sesenta paredes cortas, casi ninguno cae a menos de 20 cm de una pared, así
    que el sabotaje no pierde nada y el criterio pasa en verde sin haber
    ejercido nada. Es el defecto de rango dinámico que el panel encontró seis
    veces en el diseño v1, cometido otra vez en el banco.

    Se muestrea un punto dentro de cada triángulo de pared y se desplaza a lo
    largo de su normal una distancia uniforme en `[0, 1,5·alcance]`, con signo
    al azar. Así una fracción grande queda dentro del radio, y las paredes están
    en posiciones arbitrarias respecto de la rejilla, que es lo que hace que
    algunos pares crucen un borde de celda.
    """
    rng = np.random.default_rng(seed)
    walls = mesh.of_class(SurfaceClass.WALL)
    tri = rng.choice(walls, n)
    u = rng.random(n)
    v = rng.random(n)
    fuera = u + v > 1.0
    u[fuera], v[fuera] = 1.0 - u[fuera], 1.0 - v[fuera]

    a, b, c = mesh.v0[tri], mesh.v1[tri], mesh.v2[tri]
    p = a + (b - a) * u[:, None] + (c - a) * v[:, None]
    offset = rng.uniform(0.0, 1.5 * alcance, n) * rng.choice([-1.0, 1.0], n)
    return np.ascontiguousarray(p + mesh.normal[tri] * offset[:, None], dtype=np.float32)


def _puntos_sobre(mesh: CollisionMesh, n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    lo = mesh.bbox_xz[:, :2].min(axis=0)
    hi = mesh.bbox_xz[:, 2:].max(axis=0)
    x = rng.uniform(lo[0], hi[0], n)
    z = rng.uniform(lo[1], hi[1], n)
    y = rng.uniform(-1.0, 9.0, n)
    return np.stack((x, y, z), axis=1).astype(np.float32)


class TestS2Suelo:
    def test_find_floor_coincide_con_la_fuerza_bruta(self) -> None:
        """Cero discrepancias. El criterio central de la fase."""
        mesh = _malla_con_voladizo()
        grid = TriangleGrid(mesh)

        total = 0
        for seed in range(20):
            points = _puntos_sobre(mesh, 500, seed)
            h, i = find_floor(grid, points)
            hb, ib = find_floor_brute(mesh, points)

            assert np.array_equal(i, ib), f"semilla {seed}: índice distinto al del oráculo"
            np.testing.assert_array_equal(h, hb)
            total += int((ib >= 0).sum())

        # Rango dinámico: sin decir cuántos suelos se encontraron de verdad, un
        # «0 discrepancias» puede venir de un banco donde no había nada que
        # encontrar. Es el defecto del subsistema 48, con su 0,14 %.
        assert total > 5_000, f"el banco apenas ejerció la consulta: {total} suelos hallados"

    def test_el_sabotaje_por_centroide_separa(self) -> None:
        """El sabotaje tiene que romper `S2`, y con el número que el panel midió.

        Insertar por centroide en vez de por caja produjo **375–554
        discrepancias por 1.000** según el tamaño de celda. Se exige un listón
        conservador de 100 por 1.000: por debajo de eso el sabotaje no estaría
        separando y `S2` no miraría donde dice.
        """
        mesh = _malla_con_voladizo()
        sano = TriangleGrid(mesh)
        roto = TriangleGrid(_MallaIndexadaPorCentroide(mesh), cell_size=sano.cell_size)

        points = _puntos_sobre(mesh, 2_000, seed=99)
        _, esperado = find_floor(sano, points)
        _, obtenido = find_floor(roto, points)

        por_mil = int((obtenido != esperado).sum()) * 1000 // len(points)
        assert por_mil >= 100, (
            f"el sabotaje solo produjo {por_mil} discrepancias por 1.000: "
            "S2 no estaría mirando donde dice"
        )

    def test_la_consulta_a_una_celda_es_exacta_y_no_hay_anillo(self) -> None:
        """La propiedad de la que depende que no haya anillo de vecinas.

        Con inserción por caja XZ, todo triángulo cuya proyección contiene al
        punto está registrado en la celda del punto. El diseño v1 declaraba
        como sabotaje «quitar el anillo», heredándolo del raycast de la Fase 11
        — donde la rejilla indexa centros de círculos y el anillo sí hace falta.
        Aquí no hay anillo, y este test es lo que deja escrito el porqué.
        """
        mesh = _malla_con_voladizo()
        for cell_size in (1.0, 2.0, 4.0):
            grid = TriangleGrid(mesh, cell_size=cell_size)
            points = _puntos_sobre(mesh, 1_000, seed=5)
            _, i = find_floor(grid, points)
            _, ib = find_floor_brute(mesh, points)
            assert np.array_equal(i, ib), f"celda {cell_size}: la celda suelta no fue exacta"

    def test_max_drop_no_cambia_lo_que_hay_dentro_de_la_ventana(self) -> None:
        """La cota abarata sin alterar la respuesta dentro de su alcance.

        El panel midió ×3,01 de ganancia con cero discrepancias **dentro de la
        ventana**. Si la cota cambiara alguna respuesta que cae dentro, no sería
        una cota: sería un defecto.
        """
        mesh = _malla_con_voladizo()
        grid = TriangleGrid(mesh)
        points = _puntos_sobre(mesh, 1_000, seed=3)

        h_todo, i_todo = find_floor(grid, points)
        h_win, i_win = find_floor(grid, points, max_drop=3.0)

        dentro = (h_todo >= points[:, 1] - 3.0) & (i_todo >= 0)
        assert dentro.sum() > 100, "la ventana no ejerció nada"
        np.testing.assert_array_equal(i_win[dentro], i_todo[dentro])
        np.testing.assert_array_equal(h_win[dentro], h_todo[dentro])

    def test_los_candidatos_se_publican(self) -> None:
        """`candidates` es el predictor del coste, y se mide o no existe."""
        mesh = _malla_con_voladizo()
        grid = TriangleGrid(mesh)
        stats: dict = {}
        find_floor(grid, _puntos_sobre(mesh, 500, seed=1), stats=stats)

        assert stats["candidates"] > 0
        assert 0.0 < stats["candidates_per_point"] < mesh.count
        assert grid.max_occupancy > 0


class TestS3Techo:
    def test_find_ceiling_distingue_plantas(self) -> None:
        """Un punto entre pisos recibe el techo de **su** piso.

        Es exactamente lo que un heightmap no puede hacer, así que es la prueba
        de que la fase entregó lo que decía.
        """
        verts, idx = two_floors()
        mesh = CollisionMesh(verts, idx)
        grid = TriangleGrid(mesh)

        rng = np.random.default_rng(4)
        n = 800
        x = rng.uniform(1.0, 19.0, n)
        z = rng.uniform(1.0, 19.0, n)
        planta = rng.integers(0, 2, n)
        y = planta * 4.0 + rng.uniform(0.2, 3.8, n)
        points = np.stack((x, y, z), axis=1).astype(np.float32)

        h, i = find_ceiling(grid, points)
        hb, ib = find_ceiling_brute(mesh, points)
        np.testing.assert_array_equal(i, ib)
        np.testing.assert_array_equal(h, hb)

        esperado = np.where(planta == 0, 4.0, 8.0)
        np.testing.assert_allclose(h, esperado, atol=1e-5)

    def test_el_sabotaje_del_extremo_separa(self) -> None:
        """Quedarse con el techo más alto en vez del más bajo tiene que romperlo.

        El diseño v1 declaraba `S3` sin sabotaje, pese a prometerlo a todos sus
        criterios en el preámbulo. Éste es el defecto real: confundir «el más
        cercano por encima» con «el máximo».
        """
        verts, idx = two_floors()
        mesh = CollisionMesh(verts, idx)
        grid = TriangleGrid(mesh)

        rng = np.random.default_rng(6)
        n = 400
        points = np.stack(
            (
                rng.uniform(1.0, 19.0, n),
                rng.uniform(0.2, 3.8, n),  # todos en la planta baja
                rng.uniform(1.0, 19.0, n),
            ),
            axis=1,
        ).astype(np.float32)

        h, _ = find_ceiling(grid, points)
        # El "máximo por encima" que el sabotaje devolvería: el techo superior.
        assert np.allclose(h, 4.0, atol=1e-5)
        assert not np.any(np.isclose(h, 8.0, atol=1e-5)), (
            "la consulta devolvió el techo del otro piso: es el defecto que S3 caza"
        )


class TestS2bParedes:
    @pytest.mark.parametrize("ratio", [0.1, 0.25, 0.5, 1.0, 1.5, 2.0])
    def test_find_walls_coincide_con_la_fuerza_bruta(self, ratio: float) -> None:
        """Mismo **conjunto** de pares, barriendo `r/cs` de 0,1 a 2,0.

        Se compara el conjunto y no un reducido: quedarse con «la pared más
        cercana» escondería justo lo que el criterio busca, que es cuáles se
        perdieron.
        """
        verts, idx = wall_field()
        mesh = CollisionMesh(verts, idx)
        cell_size = 2.0
        grid = TriangleGrid(mesh, cell_size=cell_size)
        radius = ratio * cell_size

        points = _puntos_pegados_a_paredes(mesh, 600, radius, seed=int(ratio * 100))

        pi, ti = find_walls(grid, points, radius)
        pb, tb = find_walls_brute(mesh, points, radius)

        # **Multiconjunto, no conjunto.** Comparar con `set()` dejaba ciego al
        # criterio ante los duplicados: quitar el `np.unique` de `find_walls`
        # producía entre un 16,5 % y un 26,7 % de pares repetidos y el test
        # seguía en verde, pese a que el propio docstring del módulo llama a eso
        # «una discrepancia contra la fuerza bruta».
        obtenido = Counter(zip(pi.tolist(), ti.tolist(), strict=True))
        esperado = Counter(zip(pb.tolist(), tb.tolist(), strict=True))
        assert obtenido == esperado, (
            f"r/cs={ratio}: {sum((esperado - obtenido).values())} pares perdidos, "
            f"{sum((obtenido - esperado).values())} de más (inventados o duplicados)"
        )
        assert max(obtenido.values(), default=0) <= 1, (
            f"r/cs={ratio}: hay pares repetidos y el conjunto dejó de ser un conjunto"
        )
        # Rango dinámico del punto del barrido: los pares verdaderos, que es lo
        # que el criterio pide publicar y no un simple «> 0».
        print(f"\n  S2b r/cs={ratio}: {len(esperado)} pares verdaderos")
        assert len(esperado) > 0, f"r/cs={ratio}: el banco no tenía nada que encontrar"

    def test_la_celda_suelta_pierde_paredes_desde_el_primer_punto(self) -> None:
        """El sabotaje de `S2b`, y la razón de que la dilatación sea por caja.

        Recoger de la celda del punto —en vez de la caja del cuerpo dilatada por
        su radio— pierde pares **desde `r/cs` = 0,10**. Es la objeción que el
        panel confirmó: la conclusión «no hace falta anillo», cierta para el
        suelo, **no se generaliza a una consulta con radio**.
        """
        verts, idx = wall_field()
        mesh = CollisionMesh(verts, idx)
        grid = TriangleGrid(mesh, cell_size=2.0)

        perdidos_por_ratio = {}
        for ratio in (0.1, 1.0, 2.0):
            radius = ratio * grid.cell_size
            points = _puntos_pegados_a_paredes(mesh, 1_500, radius, seed=31)
            pb, tb = find_walls_brute(mesh, points, radius)
            esperado = set(zip(pb.tolist(), tb.tolist(), strict=True))

            pairs, tri = grid.candidates_at(points[:, 0], points[:, 2])
            keep = mesh.surface[tri] == int(SurfaceClass.WALL)
            desde_una_celda = set(zip(pairs[keep].tolist(), tri[keep].tolist(), strict=True))
            perdidos_por_ratio[ratio] = len(esperado - desde_una_celda)

        assert perdidos_por_ratio[0.1] > 0, (
            "la celda suelta no perdió nada a r/cs=0,10: el barrido no ejerce el defecto"
        )
        assert perdidos_por_ratio[2.0] > perdidos_por_ratio[0.1], (
            "las pérdidas no crecen con el radio: el sabotaje no separa por su razón"
        )

    def test_la_caja_cerrada_no_deja_escapar_pares(self) -> None:
        """La misma comparación sobre la geometría del banco de fugas de `S4`."""
        verts, idx = closed_box()
        mesh = CollisionMesh(verts, idx)
        grid = TriangleGrid(mesh, cell_size=2.0)

        rng = np.random.default_rng(12)
        points = rng.uniform(0.3, 19.7, (400, 3)).astype(np.float32)

        pi, ti = find_walls(grid, points, 1.0)
        pb, tb = find_walls_brute(mesh, points, 1.0)
        assert set(zip(pi.tolist(), ti.tolist(), strict=True)) == set(
            zip(pb.tolist(), tb.tolist(), strict=True)
        )
