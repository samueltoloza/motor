"""Criterios `S4` y `S5` de la Fase 20: que un cuerpo no atraviese una pared.

`S4` es el criterio que el diseño v1 escribió **sin declarar las constantes de
las que depende**, y por eso no arbitraba: a 60 Hz con radio 0,5 hacen falta más
de 30 m/s para que se produzca una fuga sin subpasos, así que a velocidades de
plataformas ni el código sano ni el saboteado fugaban. El panel lo reescribió
alrededor de un adimensional:

    ρ = k · radius / (v_limit · dt)

y midió, sobre 320.000 pruebas cuerpo-frame: ρ=0,50 → hasta 16.295 fugas;
ρ=0,86 → 2.715; ρ=1,00 → **1**; ρ≥1,20 → **0**.

**Aquí se atan la conducta y la separación del sabotaje, no el número del
criterio.** Las 320.000 pruebas son trabajo de banco; este test corre unas miles
para que el CI siga siendo CI, y lo dice en vez de dejarlo entender.
"""

import math

import numpy as np
import pytest

from collision_meshes import closed_box
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import CollisionMesh
from engine.collision.resolve import (
    BODY_RADIUS,
    DT,
    RESOLVE_PASSES,
    V_MAX,
    V_MAX_FALL,
    ScalarCollider,
    move_and_slide,
    residual_penetration,
    resolve_penetration,
    rho,
    substeps_for,
)

SIZE = 20.0


def _caja():
    verts, faces = closed_box(SIZE)
    return CollisionMesh(verts, faces)


def _rejilla(mesh, cell_size=2.0):
    return TriangleGrid(mesh, cell_size=cell_size)


def _rejilla_de_fuerza_bruta(mesh):
    """Una sola celda con todos los triángulos: el control de `S4`.

    Recoger de una celda que cubre el mundo entero **es** fuerza bruta, y pasa
    por el mismo resolvedor. Si las fugas salieran distintas, la culpa sería del
    índice y no del integrador — que es exactamente lo que el control tiene que
    poder distinguir.
    """
    return TriangleGrid(mesh, cell_size=SIZE * 4.0)


def _fugas(p: np.ndarray) -> int:
    fuera = (p < -BODY_RADIUS) | (p > SIZE + BODY_RADIUS)
    return int(np.any(fuera, axis=1).sum())


def _correr(grid, *, v_limit, substeps, frames=400, bodies=16, seed=0, v_max_fall=V_MAX_FALL):
    """Recorrido aleatorio renormalizado a `v_limit` cada frame, dentro de la caja.

    La renormalización es la lectura estricta de `S4`: sin ella el módulo de una
    dirección aleatoria promedia menos que el máximo declarado y el criterio
    mediría un régimen más suave que el que dice medir.
    """
    rng = np.random.default_rng(seed)
    p = rng.uniform(3.0, SIZE - 3.0, (bodies, 3)).astype(np.float32)
    escapados = 0
    for _ in range(frames):
        d = rng.normal(size=(bodies, 3))
        d /= np.linalg.norm(d, axis=1)[:, None]
        v = (d * v_limit).astype(np.float32)
        p, _ = move_and_slide(
            grid,
            p,
            v,
            substeps=substeps,
            v_limit=v_limit,
            v_max_fall=v_max_fall,
        )
        salidos = _fugas(p)
        if salidos:
            escapados += salidos
            # Reinsertar a los fugados: sin esto, un cuerpo que se escapa sigue
            # contando en todos los frames siguientes y una sola fuga se
            # convierte en cientos.
            fuera = np.any((p < -BODY_RADIUS) | (p > SIZE + BODY_RADIUS), axis=1)
            p[fuera] = rng.uniform(3.0, SIZE - 3.0, (int(fuera.sum()), 3)).astype(np.float32)
    return escapados, frames * bodies


class TestS4Fugas:
    def test_rho_seguro_no_deja_escapar_a_nadie(self) -> None:
        """Con el k declarado, cero fugas."""
        grid = _rejilla(_caja())
        k = substeps_for()
        assert k == 2, "el k por omisión dejó de ser el que el diseño declara"
        assert rho(k) >= 1.2

        escapados, pruebas = _correr(grid, v_limit=V_MAX, substeps=k)
        assert escapados == 0, f"{escapados} fugas en {pruebas} pruebas con ρ={rho(k):.2f}"

    def test_el_sabotaje_separa_y_se_hace_donde_separa(self) -> None:
        """`k = 1` **a ρ = 0,50**, no en la frontera.

        A ρ = 1,00 el sabotaje deja 1 fuga por cada 320.000 pruebas y no se
        vería; el sabotaje se hace donde de verdad separa. El panel midió 16.295
        de 320.000 a ρ = 0,50, o sea unas 51 por cada 1.000: se exige un listón
        conservador de 5 por 1.000.
        """
        grid = _rejilla(_caja())
        v_limit = 60.0  # con r=0,5 y dt=1/60, k=1 da ρ = 0,50
        assert rho(1, v_limit=v_limit) == pytest.approx(0.5)

        escapados, pruebas = _correr(grid, v_limit=v_limit, substeps=1, seed=1)
        por_mil = escapados * 1000 // pruebas
        assert por_mil >= 5, (
            f"el sabotaje solo produjo {por_mil} fugas por 1.000 (ρ=0,50): "
            "S4 no estaría midiendo el túnel"
        )

    def test_subir_k_al_mismo_v_limit_cierra_las_fugas(self) -> None:
        """La otra mitad del sabotaje: que el arreglo arregle.

        Sin este brazo, `S4` no distingue «los subpasos sirven» de «esta
        velocidad no fuga». Al mismo `v_limit` que el sabotaje, con k=2 —ρ=1,00—
        las fugas tienen que desaparecer casi del todo.
        """
        grid = _rejilla(_caja())
        escapados, pruebas = _correr(grid, v_limit=60.0, substeps=2, seed=1)
        assert escapados * 1000 // pruebas == 0, (
            f"{escapados} fugas en {pruebas} con ρ=1,00: los subpasos no cierran el túnel"
        )

    def test_el_control_por_fuerza_bruta_da_lo_mismo(self) -> None:
        """Si el índice perdiera candidatos, las fugas serían suyas y no del túnel.

        Es el control que `S4` exige, y separa dos diagnósticos que se confunden
        con facilidad: un cuerpo que atraviesa porque el paso es largo, y uno que
        atraviesa porque nadie le enseñó la pared.
        """
        mesh = _caja()
        indexado, _ = _correr(_rejilla(mesh), v_limit=60.0, substeps=1, seed=3, frames=150)
        bruto, _ = _correr(
            _rejilla_de_fuerza_bruta(mesh), v_limit=60.0, substeps=1, seed=3, frames=150
        )
        assert indexado == bruto, (
            f"índice {indexado} fugas contra fuerza bruta {bruto}: "
            "la diferencia es del índice, no del integrador"
        )

    def test_sin_cota_de_caida_ningun_k_fijo_basta(self) -> None:
        """El brazo obligatorio, y el hallazgo que no salía de razonar.

        La caída libre es la única velocidad que crece sin cota: un pozo de 400 m
        alcanza 88,5 m/s y fuga con k=1 **y con k=2**. Por eso `V_MAX_FALL` es
        obligatoria y no una comodidad.
        """
        grid = _rejilla(_caja())
        altura = 400.0
        v_pico = math.sqrt(2 * 9.81 * altura)
        assert v_pico > 80.0

        # Un cuerpo cayendo sobre el suelo de la caja desde muy arriba, con la
        # cota de caída desactivada.
        p = np.array([[10.0, altura, 10.0]], dtype=np.float32)
        v = np.zeros((1, 3), dtype=np.float32)
        for _ in range(600):
            p, v = move_and_slide(
                grid, p, v, substeps=2, gravity=-9.81, v_limit=1e9, v_max_fall=1e9
            )
        assert p[0, 1] < -BODY_RADIUS, (
            "el cuerpo no atravesó el suelo sin cota de caída: el brazo no ejerce "
            "el defecto que justifica V_MAX_FALL"
        )

        # Y con la cota puesta, se queda dentro.
        p = np.array([[10.0, altura, 10.0]], dtype=np.float32)
        v = np.zeros((1, 3), dtype=np.float32)
        for _ in range(2000):
            p, v = move_and_slide(grid, p, v, substeps=2, gravity=-9.81)
        assert p[0, 1] > -BODY_RADIUS, "con V_MAX_FALL declarada el cuerpo se escapó igual"

    def test_las_estadisticas_publican_rho_y_no_los_subpasos(self) -> None:
        """`S4` publica ρ. El número de subpasos suelto no dice nada."""
        grid = _rejilla(_caja())
        stats: dict = {}
        p = np.array([[10.0, 10.0, 10.0]], dtype=np.float32)
        move_and_slide(grid, p, np.zeros((1, 3), dtype=np.float32), stats=stats)
        assert stats["substeps"] == 2
        assert stats["rho"] == pytest.approx(rho(2))


class TestS5Penetracion:
    def _cuerpos_encajados(self, n=2001, seed=5):
        """Cuerpos metidos a propósito en caras, aristas y esquinas de la caja.

        Los tres grupos son el rango dinámico del criterio: **la esquina es la
        que una sola pasada no resuelve**, porque el cuerpo toca tres triángulos
        y sacarlo de uno lo mete más en los otros dos. Un banco de solo caras
        aprobaría con una pasada y `S5` no distinguiría el número de pasadas.
        """
        rng = np.random.default_rng(seed)
        tercio = n // 3
        resto = n - 2 * tercio

        def pegado(k):
            return rng.uniform(0.05, 0.45, k).astype(np.float32)

        def interior(k):
            return rng.uniform(2.0, SIZE - 2.0, k).astype(np.float32)

        p = np.empty((n, 3), dtype=np.float32)
        cara = slice(0, tercio)
        p[cara, 0], p[cara, 1], p[cara, 2] = pegado(tercio), interior(tercio), interior(tercio)

        arista = slice(tercio, 2 * tercio)
        p[arista, 0], p[arista, 1], p[arista, 2] = pegado(tercio), pegado(tercio), interior(tercio)

        esquina = slice(2 * tercio, n)
        p[esquina, 0], p[esquina, 1], p[esquina, 2] = pegado(resto), pegado(resto), pegado(resto)
        return p

    def test_tres_pasadas_resuelven_hasta_el_epsilon(self) -> None:
        """La puerta de `S5`, y la tabla que la justifica.

        El diseño v1 declaraba `S5` sin puerta —«no hay aprobado, hay número
        publicado»— mientras su preámbulo prometía que todos sus criterios eran
        falsables. Las dos cosas no podían ser: ahora tiene puerta, y la tabla
        por número de pasadas se publica al lado.
        """
        mesh = _caja()
        grid = _rejilla(mesh)
        tabla = {}
        for passes in (1, 2, 3, 4):
            p = self._cuerpos_encajados()
            resolve_penetration(grid, p, passes=passes)
            residual, _ = residual_penetration(grid, p)
            tabla[passes] = residual

        print("\npenetración residual por pasadas:")
        for passes, residual in tabla.items():
            print(f"  {passes} pasada(s): {residual:.6e} m")

        assert tabla[RESOLVE_PASSES] <= 1e-5, (
            f"con {RESOLVE_PASSES} pasadas queda {tabla[RESOLVE_PASSES]:.3e} m dentro"
        )
        assert tabla[1] > tabla[RESOLVE_PASSES], (
            "una sola pasada resolvió tan bien como tres: el banco no tiene esquinas "
            "y el criterio no distingue el número de pasadas"
        )

    def test_la_cuarta_pasada_no_compra_nada(self) -> None:
        """Lo que justifica que `RESOLVE_PASSES` sea 3 y no 8.

        Sin este control, subir las pasadas parecería siempre gratis y el
        presupuesto se iría en trabajo que no cambia el resultado.
        """
        grid = _rejilla(_caja())
        p3 = self._cuerpos_encajados()
        resolve_penetration(grid, p3, passes=3)
        r3, _ = residual_penetration(grid, p3)

        p8 = self._cuerpos_encajados()
        resolve_penetration(grid, p8, passes=8)
        r8, _ = residual_penetration(grid, p8)

        assert abs(r3 - r8) < 1e-5, f"3 pasadas {r3:.3e} contra 8 pasadas {r8:.3e}"


class TestCaminoDoble:
    def test_los_dos_caminos_dan_lo_mismo(self) -> None:
        """La equivalencia que hace de la M de cruce una frontera y no una bifurcación.

        Si los dos caminos divergieran, `M_CROSSOVER` separaría dos motores con
        conducta distinta y el juego cambiaría de física al aparecer el enemigo
        número 65. El desempate declarado —índice de triángulo menor— es
        justamente lo que lo evita: el panel midió 2,4e-02 m de divergencia entre
        dos `argmax` que elegían distinto sobre penetraciones idénticas.
        """
        mesh = _caja()
        grid = _rejilla(mesh)
        escalar = ScalarCollider(grid)

        rng = np.random.default_rng(17)
        n = 24
        p = rng.uniform(2.0, SIZE - 2.0, (n, 3)).astype(np.float32)
        p_lista = [tuple(map(float, row)) for row in p]
        v_lista = [tuple(map(float, row)) for row in rng.normal(0, 8.0, (n, 3))]
        v = np.array(v_lista, dtype=np.float32)

        for _ in range(60):
            p, v = move_and_slide(grid, p, v, gravity=-9.81)
            p_lista, v_lista = escalar.move_and_slide(p_lista, v_lista, gravity=-9.81)

        delta = np.abs(np.array(p_lista, dtype=np.float64) - p.astype(np.float64))
        assert delta.max() < 5e-3, f"los dos caminos divergieron {delta.max():.3e} m"

    def test_el_camino_escalar_declara_su_memoria(self) -> None:
        """La copia a listas de Python es el precio, y se publica.

        Una lista de floats cuesta del orden de ocho veces lo que el mismo dato
        en `float32`. Con la malla de un nivel es asumible; sin publicarlo, el
        día que alguien construya un `ScalarCollider` de un mundo entero la
        memoria se irá sin que nada lo dijera.
        """
        grid = _rejilla(_caja())
        escalar = ScalarCollider(grid)
        assert escalar.nbytes_estimate > grid.mesh.count * 8

    def test_el_camino_escalar_tampoco_deja_escapar_a_nadie(self) -> None:
        """`S4` sobre el camino que el slice ejecuta de verdad.

        El producto entregado corre con M=1, o sea por el camino escalar. Medir
        el túnel solo en el camino de numpy sería certificar el régimen que el
        juego no visita — el defecto F14-N4 que el panel encontró en `S6`.
        """
        grid = _rejilla(_caja())
        escalar = ScalarCollider(grid)
        rng = np.random.default_rng(23)

        p = [tuple(map(float, row)) for row in rng.uniform(3.0, SIZE - 3.0, (4, 3))]
        fugas = 0
        for _ in range(400):
            d = rng.normal(size=(4, 3))
            d /= np.linalg.norm(d, axis=1)[:, None]
            v = [tuple(map(float, row * V_MAX)) for row in d]
            p, _ = escalar.move_and_slide(p, v, dt=DT)
            for punto in p:
                if any(c < -BODY_RADIUS or c > SIZE + BODY_RADIUS for c in punto):
                    fugas += 1
        assert fugas == 0, f"{fugas} fugas por el camino escalar"
