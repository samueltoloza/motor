"""Banco del subsistema 22: velocidad, masa, gravedad y raycast (C11 y C12).

**C11 — El raycast acierta lo que la fuerza bruta.** Sobre 1.000 rayos
aleatorios, el primer impacto coincide *exactamente* con comprobar contra todas
las entidades. Sabotaje: no recorrer las celdas en orden de distancia.

**C12 — La caída libre cae como la física dice**, con `dt = 1/60` fijado dentro
del criterio. Error ≤ 1 % contra `h = ½·g·t²` tras 60 frames. Sabotaje: Euler
explícito, que a ese mismo `dt` da 1,667 % y suspende.

**Corrección al diseño v5, medida aquí.** El diseño declaraba Euler
semi-implícito como integrador. A `dt = 1/60` yerra **1,667 %** — exactamente la
misma magnitud que su propio sabotaje, con el signo cambiado. O sea que C12, tal
como estaba escrito, no lo pasaba el integrador declarado *y* no distinguía el
declarado del saboteado. El motor usa **Verlet de velocidad**, que para
aceleración constante es exacto (0,000 %) y deja al sabotaje suspendiendo solo.
Ver `engine.physics.motion`.

El `dt` está en el criterio y no en el banco por lo que sí acertó el panel: a
1/240 el integrador equivocado **también aprueba** (0,417 %), porque su error es
O(dt). Un criterio cuyo veredicto depende de un parámetro que el banco elige no
es un criterio, es una preferencia.
"""

import math

import numpy as np
import pytest

from engine.physics import CollisionWorld
from engine.physics.motion import (
    CRITERION_DT,
    GRAVITY,
    analytic_fall,
    apply_impulse,
    integrate,
    masses_to_inverse,
)
from engine.spatial import (
    NO_HIT,
    SpatialGrid,
    raycast,
    raycast_brute_force,
    raycast_many,
)

MUNDO = 60.0
CELDA = 2.0
RADIO = 0.5


# ══════════════════════════════════════════════════════════════════════════
#  C12 — caída libre
# ══════════════════════════════════════════════════════════════════════════


def _caer(pasos: int, dt: float, *, explicito: bool) -> float:
    """Altura caída tras `pasos` pasos. Devuelve un número positivo."""
    pos = np.zeros((1, 3), dtype=np.float32)
    vel = np.zeros((1, 3), dtype=np.float32)
    g = np.array([0.0, -GRAVITY, 0.0], dtype=np.float32)
    for _ in range(pasos):
        if explicito:
            # El sabotaje: Euler explícito — mover con la velocidad VIEJA y sin
            # el término ½·g·dt², y actualizarla después.
            pos += vel * np.float32(dt)
            vel += g * np.float32(dt)
        else:
            integrate(pos, vel, dt=dt, gravity=g)
    return -float(pos[0, 1])


class TestCaidaLibre:
    def test_c12_la_caida_libre_esta_dentro_del_1_por_ciento(self) -> None:
        pasos = 60
        h = _caer(pasos, CRITERION_DT, explicito=False)
        exacta = analytic_fall(pasos * CRITERION_DT)
        error = abs(h - exacta) / exacta
        assert error <= 0.01, f"{h:.5f} contra {exacta:.5f}: {error * 100:.3f} %"

    def test_c12_sabotaje_euler_explicito_suspende(self) -> None:
        """El sabotaje tiene que **fallar** el criterio, no quedarse cerca."""
        pasos = 60
        h = _caer(pasos, CRITERION_DT, explicito=True)
        exacta = analytic_fall(pasos * CRITERION_DT)
        error = abs(h - exacta) / exacta
        assert error > 0.01, f"el sabotaje pasó el criterio con {error * 100:.3f} %"

    def test_el_dt_pequeno_esconde_el_sabotaje(self) -> None:
        """Por qué C12 fija `dt` dentro del criterio: a 1/240 el malo aprueba.

        Este test no verifica el motor: verifica que **el criterio está bien
        escrito**. Si algún día alguien mide C12 con otro paso, este número dice
        exactamente cuánto valdría entonces el veredicto.
        """
        pasos, dt = 240, 1.0 / 240.0
        h = _caer(pasos, dt, explicito=True)
        error = abs(h - analytic_fall(pasos * dt)) / analytic_fall(pasos * dt)
        assert error <= 0.01, f"{error * 100:.3f} %"

    def test_un_cuerpo_de_masa_infinita_no_acelera(self) -> None:
        pos = np.zeros((2, 3), dtype=np.float32)
        vel = np.zeros((2, 3), dtype=np.float32)
        w = masses_to_inverse(np.array([1.0, 0.0], dtype=np.float32))
        integrate(pos, vel, dt=CRITERION_DT, gravity=(0.0, -GRAVITY, 0.0), inv_mass=w)
        assert pos[0, 1] < 0.0
        assert pos[1, 1] == 0.0

    def test_un_cuerpo_cinematico_conserva_su_velocidad(self) -> None:
        """`w = 0` significa «la gravedad no me afecta», no «no me muevo».

        Un ascensor o una plataforma móvil son cuerpos de masa infinita que sí
        se desplazan. Congelarlos aquí obligaría al juego a moverlos por fuera
        del integrador, y entonces el orden entre integrar y colisionar dejaría
        de estar bajo control del motor.
        """
        pos = np.zeros((1, 3), dtype=np.float32)
        vel = np.array([[3.0, 0.0, 0.0]], dtype=np.float32)
        w = np.zeros(1, dtype=np.float32)
        integrate(pos, vel, dt=1.0, gravity=(0.0, -GRAVITY, 0.0), inv_mass=w)
        assert pos[0] == pytest.approx([3.0, 0.0, 0.0])

    def test_el_impulso_no_mueve_lo_inmovil(self) -> None:
        vel = np.zeros((2, 3), dtype=np.float32)
        w = masses_to_inverse(np.array([2.0, 0.0], dtype=np.float32))
        apply_impulse(vel, np.array([[4.0, 0.0, 0.0], [4.0, 0.0, 0.0]]), w)
        assert vel[0, 0] == pytest.approx(2.0)
        assert vel[1, 0] == 0.0

    def test_integrar_rechaza_columnas_que_no_son_del_ecs(self) -> None:
        pos = np.zeros((2, 3), dtype=np.float64)
        vel = np.zeros((2, 3), dtype=np.float64)
        with pytest.raises(ValueError, match="float32"):
            integrate(pos, vel, dt=CRITERION_DT)


# ══════════════════════════════════════════════════════════════════════════
#  Masa en el solver de colisión
# ══════════════════════════════════════════════════════════════════════════


def _mundo_colision(n: int) -> CollisionWorld:
    return CollisionWorld(
        origin=(-MUNDO, -MUNDO),
        extent=(2 * MUNDO, 2 * MUNDO),
        radio=RADIO,
        capacidad=n,
        cota_pares=1 << 20,
        nativo=False,
    )


class TestMasaEnElSolver:
    def test_sin_masas_el_resultado_es_el_de_siempre(self) -> None:
        """Masas iguales tienen que dar **bit a bit** lo mismo que no pasarlas.

        No es una comprobación de cortesía: `w/(w_i+w_j)` con pesos iguales vale
        0,5 en aritmética exacta, pero se calcula con una división que en
        float32 no tiene por qué devolver exactamente 0,5. Que salga igual es lo
        que permite decir que el camino con masas no es un segundo solver.
        """
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        a = pos.copy()
        b = pos.copy()
        _mundo_colision(2).step(a)
        _mundo_colision(2).step(b, inv_mass=np.ones(2, dtype=np.float32))
        assert np.array_equal(a, b), f"{a.tolist()} != {b.tolist()}"

    def test_el_pesado_se_mueve_menos_que_el_ligero(self) -> None:
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        inicial = pos.copy()
        w = masses_to_inverse(np.array([10.0, 1.0], dtype=np.float32))
        _mundo_colision(2).step(pos, inv_mass=w)
        movio_pesado = abs(float(pos[0, 0] - inicial[0, 0]))
        movio_ligero = abs(float(pos[1, 0] - inicial[1, 0]))
        assert movio_ligero > movio_pesado
        # El reparto es 1/10 contra 1/1 → el ligero se lleva 10/11 del total.
        assert movio_ligero / (movio_ligero + movio_pesado) == pytest.approx(10 / 11, abs=1e-3)

    def test_un_cuerpo_inmovil_no_cede_nada(self) -> None:
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        w = masses_to_inverse(np.array([0.0, 1.0], dtype=np.float32))
        _mundo_colision(2).step(pos, inv_mass=w)
        assert pos[0, 0] == 0.0
        assert pos[1, 0] > 0.6

    def test_dos_inmoviles_no_producen_nan(self) -> None:
        """`w_i + w_j = 0` es una división 0/0 esperando a contaminar `pos`.

        Un NaN aquí no lanza: viaja a la posición, de ahí a la rejilla, y la
        entidad desaparece del mundo sin un solo error en el registro.
        """
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        w = np.zeros(2, dtype=np.float32)
        _mundo_colision(2).step(pos, inv_mass=w)
        assert np.isfinite(pos).all()
        assert pos[:, 0] == pytest.approx([0.0, 0.6])

    def test_pasar_masas_rechaza_capacidad_incoherente(self) -> None:
        pos = np.zeros((2, 3), dtype=np.float32)
        with pytest.raises(ValueError, match="inv_mass"):
            _mundo_colision(2).step(pos, inv_mass=np.ones(3, dtype=np.float32))


# ══════════════════════════════════════════════════════════════════════════
#  C11 — raycast
# ══════════════════════════════════════════════════════════════════════════


def _escena_rayos(n: int, semilla: int) -> tuple[SpatialGrid, np.ndarray]:
    rng = np.random.default_rng(semilla)
    centros = rng.uniform(-MUNDO, MUNDO, (n, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(-MUNDO, -MUNDO), extent=(2 * MUNDO, 2 * MUNDO), cell_size=CELDA)
    grid.rebuild(centros)
    return grid, centros


def _rayos(cuantos: int, semilla: int):
    rng = np.random.default_rng(semilla)
    for _ in range(cuantos):
        o = rng.uniform(-MUNDO * 1.2, MUNDO * 1.2, 2)
        ang = rng.uniform(0.0, 2.0 * math.pi)
        yield (float(o[0]), float(o[1])), (math.cos(ang), math.sin(ang))


class TestRaycast:
    def test_c11_mil_rayos_coinciden_con_la_fuerza_bruta(self) -> None:
        """El criterio: índice **idéntico**, no «parecido», sobre 1.000 rayos."""
        grid, centros = _escena_rayos(600, 3)
        discrepancias = []
        for k, (o, d) in enumerate(_rayos(1000, 11)):
            a = raycast(grid, o, d, radii=RADIO, centers_xz=centros)
            b = raycast_brute_force(o, d, radii=RADIO, centers_xz=centros)
            if a.index != b.index:
                discrepancias.append((k, o, d, a.index, b.index, a.t, b.t))
        assert not discrepancias, f"{len(discrepancias)}/1000: {discrepancias[:3]}"

    def test_c11_con_radios_por_entidad(self) -> None:
        """Radios distintos rompen la cota `t − r_max` si se usa el radio propio.

        Es el caso que separa una implementación correcta de una que funciona
        solo porque todos los círculos miden lo mismo: la cota de parada tiene
        que usar el radio **máximo de la escena**, no el del círculo que se está
        mirando.
        """
        grid, centros = _escena_rayos(400, 5)
        rng = np.random.default_rng(7)
        radii = (rng.random(len(centros)).astype(np.float32) * 1.4 + 0.1).astype(np.float32)
        malos = 0
        for o, d in _rayos(400, 13):
            a = raycast(grid, o, d, radii=radii, centers_xz=centros)
            b = raycast_brute_force(o, d, radii=radii, centers_xz=centros)
            malos += a.index != b.index
        assert malos == 0, f"{malos}/400 discrepan con radii por entidad"

    def test_c11_sabotaje_parar_en_la_primera_celda_con_impacto(self) -> None:
        """Sin la cota `t − r_max`, el raycast devuelve impactos más lejanos.

        El sabotaje se implementa como lo haría alguien convencido de que
        recorrer en orden basta: cortar en cuanto una celda produzca impacto.
        Tiene que **discrepar**, o la cota no estaría comprando nada y sobraría.
        """
        grid, centros = _escena_rayos(600, 3)
        malos = lejanos = 0
        for o, d in _rayos(1000, 11):
            b = raycast_brute_force(o, d, radii=RADIO, centers_xz=centros)
            m = _raycast_saboteado(grid, o, d, radio=RADIO, centros=centros)
            if m == b.index:
                continue
            malos += 1
            # Y no discrepa de cualquier manera: devuelve algo MÁS LEJOS. Un
            # sabotaje que devolviera impactos más cercanos indicaría que el
            # camino sano se está dejando cosas, que es el fallo contrario.
            if m != NO_HIT:
                c = centros[m]
                t = math.hypot(c[0] - o[0], c[1] - o[1])
                lejanos += t >= b.t
        assert malos > 0, "el sabotaje no separa: el anillo no está comprando nada"
        assert lejanos > 0, "el sabotaje separa, pero no por la razón declarada"

    def test_el_rayo_que_no_toca_nada_lo_dice(self) -> None:
        grid, centros = _escena_rayos(5, 9)
        # Un rayo que sale del mundo por una esquina, alejándose.
        r = raycast(grid, (MUNDO * 0.99, MUNDO * 0.99), (1.0, 1.0), radii=0.01, centers_xz=centros)
        assert r.index == NO_HIT
        assert not r.hit

    def test_el_rayo_no_recorre_la_rejilla_entera(self) -> None:
        """Acertar mirándolo todo no es acertar: sería la fuerza bruta con DDA.

        Con 3.600 celdas y una escena densa, un rayo tiene que resolverse en
        unas decenas. Sin esta cota, C11 lo pasaría una implementación que
        visita las 3.600 y el criterio no diría nada del índice espacial.

        Desde **N4** el contador cuenta celdas **abiertas** y no pasos, así que
        el número que sale es el del anillo: con `RADIO=0,5` y celda 2,0 el
        anillo es 3×3 y las cifras se multiplican por nueve. La cota es relativa
        a la rejilla, así que sigue significando lo mismo — pero el punto ciego
        que tenía (radios heterogéneos) lo cubre `TestN4`, no este test.
        """
        grid, centros = _escena_rayos(2000, 3)
        visitas = [
            raycast(grid, o, d, radii=RADIO, centers_xz=centros).cells for o, d in _rayos(200, 17)
        ]
        assert max(visitas) < grid.n_cells * 0.2, f"máximo {max(visitas)} de {grid.n_cells}"

    def test_un_rayo_que_nace_dentro_de_un_circulo_toca_al_salir(self) -> None:
        centros = np.array([[0.0, 0.0]], dtype=np.float32)
        grid = SpatialGrid(origin=(-10.0, -10.0), extent=(20.0, 20.0), cell_size=1.0)
        grid.rebuild(centros)
        r = raycast(grid, (0.0, 0.0), (1.0, 0.0), radii=1.0, centers_xz=centros)
        assert r.index == 0
        assert r.t == pytest.approx(1.0, abs=1e-5)

    def test_la_rejilla_y_las_posiciones_tienen_que_ser_del_mismo_instante(self) -> None:
        grid, centros = _escena_rayos(10, 2)
        with pytest.raises(ValueError, match="mismo instante"):
            raycast(grid, (0.0, 0.0), (1.0, 0.0), radii=RADIO, centers_xz=centros[:5])

    def test_la_direccion_nula_se_rechaza(self) -> None:
        grid, centros = _escena_rayos(10, 2)
        with pytest.raises(ValueError, match="nula"):
            raycast(grid, (0.0, 0.0), (0.0, 0.0), radii=RADIO, centers_xz=centros)


def _raycast_saboteado(grid, origin, direction, *, radio: float, centros) -> int:
    """DDA que **para en la primera celda con impacto**. El sabotaje de C11.

    Es una copia deliberada del bucle bueno con la cota quitada. Se escribe
    entera en vez de parametrizar la versión de producción con un `bool`: un
    interruptor de sabotaje dentro del motor es una rama que algún día se activa
    en producción.
    """
    dx, dz = direction
    norma = math.hypot(dx, dz)
    dx, dz = dx / norma, dz / norma
    ox, oz = origin
    celda, (o_x, o_z) = grid.cell_size, grid.origin
    nx, nz = grid.cells_x, grid.cells_z
    cx = min(max(int((ox - o_x) / celda), 0), nx - 1)
    cz = min(max(int((oz - o_z) / celda), 0), nz - 1)
    paso_x = 1 if dx > 0 else (-1 if dx < 0 else 0)
    paso_z = 1 if dz > 0 else (-1 if dz < 0 else 0)

    def cruce(o, base, c, d, paso):
        if paso == 0:
            return math.inf, math.inf
        return (base + (c + (1 if paso > 0 else 0)) * celda - o) / d, celda / abs(d)

    tmx, tdx = cruce(ox, o_x, cx, dx, paso_x)
    tmz, tdz = cruce(oz, o_z, cz, dz, paso_z)
    from engine.spatial.raycast import _circle

    while True:
        c = cz * nx + cx
        mejor_t, mejor_i = math.inf, NO_HIT
        for k in range(int(grid.start[c]), int(grid.start[c + 1])):
            j = int(grid.order[k])
            t = _circle(ox, oz, dx, dz, float(centros[j, 0]), float(centros[j, 1]), radio)
            if t < mejor_t:
                mejor_t, mejor_i = t, j
        if mejor_i != NO_HIT:
            return mejor_i  # ← el sabotaje: parar aquí
        if tmx < tmz:
            cx += paso_x
            if cx < 0 or cx >= nx:
                return NO_HIT
            tmx += tdx
        else:
            cz += paso_z
            if cz < 0 or cz >= nz:
                return NO_HIT
            tmz += tdz


class TestRaycastEnLote:
    """C11 sobre el camino nativo (subsistema 22 revisado, Fase 11).

    El camino de uno en uno **no cabe en un frame**: 79,30 µs por rayo, o sea
    79,3 ms por cada mil — 4,7 veces el presupuesto entero. Un DDA es un
    recorrido escalar con salida temprana y no se vectoriza sin materializar
    candidatos, así que baja a C con la enmienda 1 del ADR-0002 detrás: el banco
    demuestra que el cuello es el intérprete.

    Medido: **0,694 ms los mismos mil rayos, 114,2×**, con 1.000 de 1.000
    índices idénticos a la fuerza bruta.
    """

    def _escena(self, n=600, semilla=3):
        grid, centros = _escena_rayos(n, semilla)
        return grid, centros

    def _rayos_np(self, cuantos, semilla):
        rng = np.random.default_rng(semilla)
        rr = rng.uniform([-MUNDO, -MUNDO, 0.0], [MUNDO, MUNDO, 2 * math.pi], (cuantos, 3))
        o = np.ascontiguousarray(rr[:, :2], dtype=np.float32)
        d = np.stack([np.cos(rr[:, 2]), np.sin(rr[:, 2])], axis=1).astype(np.float32)
        return o, d

    def test_c11_mil_rayos_en_lote_coinciden_con_la_fuerza_bruta(self) -> None:
        """El criterio, sobre el camino que el juego usará de verdad."""
        grid, centros = self._escena()
        o, d = self._rayos_np(1000, 11)
        idx, _t, _c = raycast_many(grid, o, d, radii=RADIO, centers_xz=centros)
        esperado = np.array(
            [
                raycast_brute_force(
                    (float(o[i, 0]), float(o[i, 1])),
                    (float(d[i, 0]), float(d[i, 1])),
                    radii=RADIO,
                    centers_xz=centros,
                ).index
                for i in range(len(o))
            ],
            dtype=np.int32,
        )
        distintos = int((idx != esperado).sum())
        assert distintos == 0, f"{distintos}/1000 índices distintos de la fuerza bruta"

    def test_el_lote_y_el_camino_de_uno_en_uno_dan_lo_mismo(self) -> None:
        """La equivalencia que hace que el respaldo sirva de respaldo.

        Sin biblioteca nativa, `raycast_many` recorre en Python; con ella, en C.
        Que den lo mismo es lo que permite que el fallback no sea otro motor.
        """
        grid, centros = self._escena(400, 5)
        o, d = self._rayos_np(300, 13)
        idx, ts, cells = raycast_many(grid, o, d, radii=RADIO, centers_xz=centros)
        for i in range(len(o)):
            h = raycast(
                grid,
                (float(o[i, 0]), float(o[i, 1])),
                (float(d[i, 0]), float(d[i, 1])),
                radii=RADIO,
                centers_xz=centros,
            )
            assert int(idx[i]) == h.index, f"rayo {i}: {idx[i]} contra {h.index}"
            assert int(cells[i]) == h.cells
            if h.index != NO_HIT:
                # `rel=1e-4` y no exactitud: **el índice sí es idéntico —que es
                # lo que C11 exige— pero la distancia no puede serlo**. El
                # kernel calcula en float32, que es el tipo de los datos, y el
                # camino de Python promueve a float64 en `math.sqrt`. Medido:
                # 77,73592 contra 77,73865, o sea 3,5e-5 relativo.
                #
                # Se declara aquí en vez de igualar los tipos porque igualarlos
                # significaría bajar Python a float32 —perdiendo precisión en la
                # referencia— o subir C a double, que dobla el ancho de banda
                # del kernel para un número que nadie compara con esa exigencia.
                assert float(ts[i]) == pytest.approx(h.t, rel=1e-4)

    def test_con_radios_por_entidad_tambien(self) -> None:
        grid, centros = self._escena(400, 5)
        rng = np.random.default_rng(7)
        radii = (rng.random(len(centros)).astype(np.float32) * 1.4 + 0.1).astype(np.float32)
        o, d = self._rayos_np(400, 13)
        idx, _t, _c = raycast_many(grid, o, d, radii=radii, centers_xz=centros)
        esperado = np.array(
            [
                raycast_brute_force(
                    (float(o[i, 0]), float(o[i, 1])),
                    (float(d[i, 0]), float(d[i, 1])),
                    radii=radii,
                    centers_xz=centros,
                ).index
                for i in range(len(o))
            ],
            dtype=np.int32,
        )
        assert int((idx != esperado).sum()) == 0

    def test_no_recorre_la_rejilla_entera(self) -> None:
        """Acertar mirándolo todo no es acertar, también en C."""
        grid, centros = self._escena(2000, 3)
        o, d = self._rayos_np(200, 17)
        _i, _t, cells = raycast_many(grid, o, d, radii=RADIO, centers_xz=centros)
        assert int(cells.max()) < grid.n_cells * 0.2

    def test_una_forma_que_no_es_de_rayos_se_rechaza(self) -> None:
        grid, centros = self._escena(10, 2)
        with pytest.raises(ValueError, match="se esperaba"):
            raycast_many(
                grid,
                np.zeros((3, 3), np.float32),
                np.zeros((3, 3), np.float32),
                radii=RADIO,
                centers_xz=centros,
            )

    def test_la_rejilla_y_las_posiciones_tienen_que_ser_del_mismo_instante(self) -> None:
        grid, centros = self._escena(10, 2)
        o, d = self._rayos_np(4, 1)
        with pytest.raises(ValueError, match="mismo instante"):
            raycast_many(grid, o, d, radii=RADIO, centers_xz=centros[:5])


class TestRayosEnElBorde:
    """**RAY-1 de la revisión adversarial.** El defecto que C11 no podía ver.

    Los centros están dentro de la rejilla pero los CUERPOS asoman hasta `r_max`
    fuera. Con la caja de recorrido exacta, un rayo que solo roza el exterior
    descartaba círculos reales: medido, **458 de 500**.

    Y lo grave era que **C y Python fallaban idéntico** —0 de 500 entre ellos—,
    así que la comprobación cruzada que el banco usa como red era ciega por
    construcción. El único oráculo que lo veía era la fuerza bruta, que corría
    con **una sola semilla**. Por eso este banco barre veinte.
    """

    def _muro(self):
        """200 círculos pegados al borde: centros dentro, cuerpos fuera."""
        m, r = 30.0, 1.5
        rng = np.random.default_rng(7)
        c = np.stack(
            [np.full(200, m - 0.2, dtype=np.float32), rng.uniform(-m, m, 200).astype(np.float32)],
            axis=1,
        ).astype(np.float32)
        grid = SpatialGrid(origin=(-m, -m), extent=(2 * m, 2 * m), cell_size=2.0)
        grid.rebuild(c)
        n = 500
        # Rayos verticales que pasan JUSTO por fuera de la caja, dentro de r.
        xs = rng.uniform(m + 0.05, m + r - 0.05, n).astype(np.float32)
        o = np.stack([xs, np.full(n, -m - 5.0, dtype=np.float32)], axis=1).astype(np.float32)
        d = np.tile(np.array([[0.0, 1.0]], dtype=np.float32), (n, 1)).astype(np.float32)
        return grid, c, o, d, r

    def _bruta(self, o, d, radii, centers):
        return np.array(
            [
                raycast_brute_force(
                    (float(o[i, 0]), float(o[i, 1])),
                    (float(d[i, 0]), float(d[i, 1])),
                    radii=radii,
                    centers_xz=centers,
                ).index
                for i in range(len(o))
            ],
            dtype=np.int32,
        )

    def test_un_cuerpo_que_asoma_fuera_de_la_caja_se_alcanza(self) -> None:
        grid, c, o, d, r = self._muro()
        esperado = self._bruta(o, d, r, c)
        assert int((esperado >= 0).sum()) > 400, (
            "la fuerza bruta casi no encuentra impactos: el banco no monta el caso"
        )
        idx, _t, _c = raycast_many(grid, o, d, radii=r, centers_xz=c)
        assert int((idx != esperado).sum()) == 0

    def test_el_camino_de_python_tambien(self) -> None:
        """Los dos caminos por separado, porque compararlos entre sí era ciego."""
        grid, c, o, d, r = self._muro()
        esperado = self._bruta(o, d, r, c)
        obtenido = np.array(
            [
                raycast(
                    grid,
                    (float(o[i, 0]), float(o[i, 1])),
                    (float(d[i, 0]), float(d[i, 1])),
                    radii=r,
                    centers_xz=c,
                ).index
                for i in range(len(o))
            ],
            dtype=np.int32,
        )
        assert int((obtenido != esperado).sum()) == 0

    def test_veinte_semillas_de_rayo_y_no_una(self) -> None:
        """C11 con una sola semilla pasaba con el defecto dentro.

        Con veinte, tres suspendían por el borde y otras tres —distintas— por un
        rayo casi tangente cada una: `b² − (|m|² − r²)` en float32 con el origen
        lejos se come los dígitos, y un rayo a perpendicular **0,500042** de un
        círculo de radio 0,5 daba impacto. La forma estable lo cierra.
        """
        grid, centros = _escena_rayos(600, 3)
        malas = []
        for semilla in range(1, 21):
            rng = np.random.default_rng(semilla)
            rr = rng.uniform(
                [-MUNDO * 1.2, -MUNDO * 1.2, 0.0],
                [MUNDO * 1.2, MUNDO * 1.2, 2 * math.pi],
                (300, 3),
            )
            o = np.ascontiguousarray(rr[:, :2], dtype=np.float32)
            d = np.stack([np.cos(rr[:, 2]), np.sin(rr[:, 2])], axis=1).astype(np.float32)
            idx, _t, _c = raycast_many(grid, o, d, radii=RADIO, centers_xz=centros)
            fallos = int((idx != self._bruta(o, d, RADIO, centros)).sum())
            if fallos:
                malas.append((semilla, fallos))
        assert not malas, f"semillas que suspenden C11: {malas}"

    def test_un_rayo_casi_tangente_no_da_falso_impacto(self) -> None:
        """El caso aislado, con el número que lo delató.

        Un círculo de radio 0,5 y un rayo que pasa a 0,50004 de su centro: no lo
        toca. Con la forma ingenua en float32 y el origen a 60 unidades, sí.
        """
        c = np.array([[0.0, 0.0]], dtype=np.float32)
        grid = SpatialGrid(origin=(-MUNDO, -MUNDO), extent=(2 * MUNDO, 2 * MUNDO), cell_size=CELDA)
        grid.rebuild(c)
        o = np.array([[-MUNDO, 0.50004]], dtype=np.float32)
        d = np.array([[1.0, 0.0]], dtype=np.float32)
        idx, _t, _cc = raycast_many(grid, o, d, radii=0.5, centers_xz=c)
        assert int(idx[0]) == NO_HIT, "impacto falso sobre un rayo que pasa de largo"
        # Y el control: 0,49996 sí toca, o el test aprobaría rechazándolo todo.
        o[0, 1] = 0.49996
        idx, _t, _cc = raycast_many(grid, o, d, radii=0.5, centers_xz=c)
        assert int(idx[0]) == 0, "el control no toca: el banco rechaza cualquier cosa"


class TestN4:
    """**N4.** El contador que decía celdas y contaba pasos.

    `Hit.cells` existe para distinguir «acertó» de «acertó recorriendo la
    rejilla entera». Contaba **pasos del DDA**, que es exactamente la magnitud
    que no depende del radio: cada paso abre `(2·ring+1)²` celdas, y con radios
    heterogéneos el anillo crece sin que el contador se entere.

    Medido con 599 guijarros de r=1 y **una roca de r=40** sobre 900 celdas:
    el coste pasa de 0,465 a 10,137 ms por 1.000 rayos —**×21,8**— y
    `cells.max()` marcaba **12 en los dos casos, ni un punto de diferencia**,
    con la puerta del banco en 180. El peor rayo abría 12·1681 = **20.172**
    celdas: 22,4 veces la rejilla entera.
    """

    def _escena(self, roca: bool):
        m = 15.0
        rng = np.random.default_rng(4)
        c = rng.uniform(-m, m, (600, 2)).astype(np.float32)
        grid = SpatialGrid(origin=(-m, -m), extent=(2 * m, 2 * m), cell_size=1.0)
        grid.rebuild(c)
        r = np.full(600, 1.0, dtype=np.float32)
        if roca:
            r[0] = 40.0
        return grid, c, r

    def _celdas(self, grid, c, r):
        return [
            raycast(grid, o, d, radii=r, centers_xz=c).cells
            for o, d in [((-20.0, y), (1.0, 0.0)) for y in np.linspace(-14, 14, 40)]
        ]

    def test_una_roca_entre_guijarros_mueve_el_contador(self) -> None:
        """El defecto en una línea: con y sin roca, el mismo número."""
        grid, c, r = self._escena(roca=False)
        sin = max(self._celdas(grid, c, r))
        grid, c, r = self._escena(roca=True)
        con = max(self._celdas(grid, c, r))
        assert con > sin * 10, (
            f"con roca {con} celdas y sin ella {sin}: el contador no ve el anillo. "
            "El anillo pasa de 3x3 a 81x81 y el instrumento tiene que notarlo"
        )

    def test_el_contador_cuadra_con_el_anillo_de_la_escena(self) -> None:
        """Y no solo sube: sube **lo que tiene que subir**.

        Un contador que subiera por cualquier otra razón pasaría el test de
        arriba. Aquí se comprueba contra la aritmética: celdas abiertas = pasos
        × (2·ring+1)², con los pasos acotados por el ancho de la rejilla.
        """
        m, cell = 15.0, 1.0
        for r_max, ring in ((1.0, 1), (4.0, 4)):
            rng = np.random.default_rng(4)
            c = rng.uniform(-m, m, (200, 2)).astype(np.float32)
            grid = SpatialGrid(origin=(-m, -m), extent=(2 * m, 2 * m), cell_size=cell)
            grid.rebuild(c)
            # Un rayo que atraviesa la rejilla entera sin tocar nada: se conocen
            # los pasos (el ancho en celdas) y por tanto las celdas abiertas.
            lejos = np.array([[100.0, 100.0]], dtype=np.float32)
            g2 = SpatialGrid(origin=(-m, -m), extent=(2 * m, 2 * m), cell_size=cell)
            g2.rebuild(lejos)
            h = raycast(g2, (-m - 1.0, 0.5), (1.0, 0.0), radii=r_max, centers_xz=lejos)
            anillo = (2 * ring + 1) ** 2
            # Los pasos son el ancho más el margen que el recorrido camina por
            # fuera; las celdas abiertas son un múltiplo del anillo, recortado
            # en los bordes. La cota floja de abajo es la que discrimina: con el
            # contador de pasos, `cells` valdría los pasos y no su múltiplo.
            assert h.cells >= grid.cells_x * anillo * 0.4, (
                f"ring={ring}: {h.cells} celdas para {grid.cells_x} pasos de anillo {anillo}"
            )

    def test_el_camino_nativo_cuenta_igual(self) -> None:
        """El espejo en C tiene que contar lo mismo, o el contador significa dos
        cosas según el camino y deja de ser comparable entre bancos."""
        grid, c, r = self._escena(roca=True)
        o = np.array([[-20.0, y] for y in np.linspace(-14, 14, 40)], dtype=np.float32)
        d = np.tile(np.array([[1.0, 0.0]], dtype=np.float32), (40, 1))
        _i, _t, cells = raycast_many(grid, o, d, radii=r, centers_xz=c)
        py = self._celdas(grid, c, r)
        assert list(cells) == py, "C y Python cuentan celdas distintas"
