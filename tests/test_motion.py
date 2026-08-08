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
    DT_CRITERIO,
    GRAVEDAD,
    aplicar_impulso,
    caida_analitica,
    integrar,
    masas_a_inversas,
)
from engine.spatial import SIN_IMPACTO, SpatialGrid, raycast, raycast_fuerza_bruta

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
    g = np.array([0.0, -GRAVEDAD, 0.0], dtype=np.float32)
    for _ in range(pasos):
        if explicito:
            # El sabotaje: Euler explícito — mover con la velocidad VIEJA y sin
            # el término ½·g·dt², y actualizarla después.
            pos += vel * np.float32(dt)
            vel += g * np.float32(dt)
        else:
            integrar(pos, vel, dt=dt, gravedad=g)
    return -float(pos[0, 1])


class TestCaidaLibre:
    def test_c12_la_caida_libre_esta_dentro_del_1_por_ciento(self) -> None:
        pasos = 60
        h = _caer(pasos, DT_CRITERIO, explicito=False)
        exacta = caida_analitica(pasos * DT_CRITERIO)
        error = abs(h - exacta) / exacta
        assert error <= 0.01, f"{h:.5f} contra {exacta:.5f}: {error * 100:.3f} %"

    def test_c12_sabotaje_euler_explicito_suspende(self) -> None:
        """El sabotaje tiene que **fallar** el criterio, no quedarse cerca."""
        pasos = 60
        h = _caer(pasos, DT_CRITERIO, explicito=True)
        exacta = caida_analitica(pasos * DT_CRITERIO)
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
        error = abs(h - caida_analitica(pasos * dt)) / caida_analitica(pasos * dt)
        assert error <= 0.01, f"{error * 100:.3f} %"

    def test_un_cuerpo_de_masa_infinita_no_acelera(self) -> None:
        pos = np.zeros((2, 3), dtype=np.float32)
        vel = np.zeros((2, 3), dtype=np.float32)
        w = masas_a_inversas(np.array([1.0, 0.0], dtype=np.float32))
        integrar(pos, vel, dt=DT_CRITERIO, gravedad=(0.0, -GRAVEDAD, 0.0), inv_masa=w)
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
        integrar(pos, vel, dt=1.0, gravedad=(0.0, -GRAVEDAD, 0.0), inv_masa=w)
        assert pos[0] == pytest.approx([3.0, 0.0, 0.0])

    def test_el_impulso_no_mueve_lo_inmovil(self) -> None:
        vel = np.zeros((2, 3), dtype=np.float32)
        w = masas_a_inversas(np.array([2.0, 0.0], dtype=np.float32))
        aplicar_impulso(vel, np.array([[4.0, 0.0, 0.0], [4.0, 0.0, 0.0]]), w)
        assert vel[0, 0] == pytest.approx(2.0)
        assert vel[1, 0] == 0.0

    def test_integrar_rechaza_columnas_que_no_son_del_ecs(self) -> None:
        pos = np.zeros((2, 3), dtype=np.float64)
        vel = np.zeros((2, 3), dtype=np.float64)
        with pytest.raises(ValueError, match="float32"):
            integrar(pos, vel, dt=DT_CRITERIO)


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
        _mundo_colision(2).step(b, inv_masa=np.ones(2, dtype=np.float32))
        assert np.array_equal(a, b), f"{a.tolist()} != {b.tolist()}"

    def test_el_pesado_se_mueve_menos_que_el_ligero(self) -> None:
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        inicial = pos.copy()
        w = masas_a_inversas(np.array([10.0, 1.0], dtype=np.float32))
        _mundo_colision(2).step(pos, inv_masa=w)
        movio_pesado = abs(float(pos[0, 0] - inicial[0, 0]))
        movio_ligero = abs(float(pos[1, 0] - inicial[1, 0]))
        assert movio_ligero > movio_pesado
        # El reparto es 1/10 contra 1/1 → el ligero se lleva 10/11 del total.
        assert movio_ligero / (movio_ligero + movio_pesado) == pytest.approx(10 / 11, abs=1e-3)

    def test_un_cuerpo_inmovil_no_cede_nada(self) -> None:
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        w = masas_a_inversas(np.array([0.0, 1.0], dtype=np.float32))
        _mundo_colision(2).step(pos, inv_masa=w)
        assert pos[0, 0] == 0.0
        assert pos[1, 0] > 0.6

    def test_dos_inmoviles_no_producen_nan(self) -> None:
        """`w_i + w_j = 0` es una división 0/0 esperando a contaminar `pos`.

        Un NaN aquí no lanza: viaja a la posición, de ahí a la rejilla, y la
        entidad desaparece del mundo sin un solo error en el registro.
        """
        pos = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0]], dtype=np.float32)
        w = np.zeros(2, dtype=np.float32)
        _mundo_colision(2).step(pos, inv_masa=w)
        assert np.isfinite(pos).all()
        assert pos[:, 0] == pytest.approx([0.0, 0.6])

    def test_pasar_masas_rechaza_capacidad_incoherente(self) -> None:
        pos = np.zeros((2, 3), dtype=np.float32)
        with pytest.raises(ValueError, match="inv_masa"):
            _mundo_colision(2).step(pos, inv_masa=np.ones(3, dtype=np.float32))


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
            a = raycast(grid, o, d, radios=RADIO, centros_xz=centros)
            b = raycast_fuerza_bruta(o, d, radios=RADIO, centros_xz=centros)
            if a.indice != b.indice:
                discrepancias.append((k, o, d, a.indice, b.indice, a.t, b.t))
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
        radios = (rng.random(len(centros)).astype(np.float32) * 1.4 + 0.1).astype(np.float32)
        malos = 0
        for o, d in _rayos(400, 13):
            a = raycast(grid, o, d, radios=radios, centros_xz=centros)
            b = raycast_fuerza_bruta(o, d, radios=radios, centros_xz=centros)
            malos += a.indice != b.indice
        assert malos == 0, f"{malos}/400 discrepan con radios por entidad"

    def test_c11_sabotaje_parar_en_la_primera_celda_con_impacto(self) -> None:
        """Sin la cota `t − r_max`, el raycast devuelve impactos más lejanos.

        El sabotaje se implementa como lo haría alguien convencido de que
        recorrer en orden basta: cortar en cuanto una celda produzca impacto.
        Tiene que **discrepar**, o la cota no estaría comprando nada y sobraría.
        """
        grid, centros = _escena_rayos(600, 3)
        malos = lejanos = 0
        for o, d in _rayos(1000, 11):
            b = raycast_fuerza_bruta(o, d, radios=RADIO, centros_xz=centros)
            m = _raycast_saboteado(grid, o, d, radio=RADIO, centros=centros)
            if m == b.indice:
                continue
            malos += 1
            # Y no discrepa de cualquier manera: devuelve algo MÁS LEJOS. Un
            # sabotaje que devolviera impactos más cercanos indicaría que el
            # camino sano se está dejando cosas, que es el fallo contrario.
            if m != SIN_IMPACTO:
                c = centros[m]
                t = math.hypot(c[0] - o[0], c[1] - o[1])
                lejanos += t >= b.t
        assert malos > 0, "el sabotaje no separa: el anillo no está comprando nada"
        assert lejanos > 0, "el sabotaje separa, pero no por la razón declarada"

    def test_el_rayo_que_no_toca_nada_lo_dice(self) -> None:
        grid, centros = _escena_rayos(5, 9)
        # Un rayo que sale del mundo por una esquina, alejándose.
        r = raycast(grid, (MUNDO * 0.99, MUNDO * 0.99), (1.0, 1.0), radios=0.01, centros_xz=centros)
        assert r.indice == SIN_IMPACTO
        assert not r.hubo

    def test_el_rayo_no_recorre_la_rejilla_entera(self) -> None:
        """Acertar mirándolo todo no es acertar: sería la fuerza bruta con DDA.

        Con 3.600 celdas y una escena densa, un rayo tiene que resolverse en
        unas decenas. Sin esta cota, C11 lo pasaría una implementación que
        visita las 3.600 y el criterio no diría nada del índice espacial.
        """
        grid, centros = _escena_rayos(2000, 3)
        visitas = [
            raycast(grid, o, d, radios=RADIO, centros_xz=centros).celdas for o, d in _rayos(200, 17)
        ]
        assert max(visitas) < grid.n_cells * 0.2, f"máximo {max(visitas)} de {grid.n_cells}"

    def test_un_rayo_que_nace_dentro_de_un_circulo_toca_al_salir(self) -> None:
        centros = np.array([[0.0, 0.0]], dtype=np.float32)
        grid = SpatialGrid(origin=(-10.0, -10.0), extent=(20.0, 20.0), cell_size=1.0)
        grid.rebuild(centros)
        r = raycast(grid, (0.0, 0.0), (1.0, 0.0), radios=1.0, centros_xz=centros)
        assert r.indice == 0
        assert r.t == pytest.approx(1.0, abs=1e-5)

    def test_la_rejilla_y_las_posiciones_tienen_que_ser_del_mismo_instante(self) -> None:
        grid, centros = _escena_rayos(10, 2)
        with pytest.raises(ValueError, match="mismo instante"):
            raycast(grid, (0.0, 0.0), (1.0, 0.0), radios=RADIO, centros_xz=centros[:5])

    def test_la_direccion_nula_se_rechaza(self) -> None:
        grid, centros = _escena_rayos(10, 2)
        with pytest.raises(ValueError, match="nula"):
            raycast(grid, (0.0, 0.0), (0.0, 0.0), radios=RADIO, centros_xz=centros)


def _raycast_saboteado(grid, origen, direccion, *, radio: float, centros) -> int:
    """DDA que **para en la primera celda con impacto**. El sabotaje de C11.

    Es una copia deliberada del bucle bueno con la cota quitada. Se escribe
    entera en vez de parametrizar la versión de producción con un `bool`: un
    interruptor de sabotaje dentro del motor es una rama que algún día se activa
    en producción.
    """
    dx, dz = direccion
    norma = math.hypot(dx, dz)
    dx, dz = dx / norma, dz / norma
    ox, oz = origen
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
    from engine.spatial.raycast import _circulo

    while True:
        c = cz * nx + cx
        mejor_t, mejor_i = math.inf, SIN_IMPACTO
        for k in range(int(grid.inicio[c]), int(grid.inicio[c + 1])):
            j = int(grid.orden[k])
            t = _circulo(ox, oz, dx, dz, float(centros[j, 0]), float(centros[j, 1]), radio)
            if t < mejor_t:
                mejor_t, mejor_i = t, j
        if mejor_i != SIN_IMPACTO:
            return mejor_i  # ← el sabotaje: parar aquí
        if tmx < tmz:
            cx += paso_x
            if cx < 0 or cx >= nx:
                return SIN_IMPACTO
            tmx += tdx
        else:
            cz += paso_z
            if cz < 0 or cz >= nz:
                return SIN_IMPACTO
            tmz += tdz
