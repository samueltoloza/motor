"""Los patrones de IA de la Fase 6 (docs/design/slice-v1.md §2.1).

No hay tests de GPU aquí a propósito: la IA es L3 pero **no toca L0**, y esa
independencia es lo que permite validar el presupuesto de CPU headless como
exige Constitución §4.4.
"""

import numpy as np
import pytest

from engine.ai import (
    NUNCA,
    Consideration,
    Curve,
    SliceScheduler,
    UtilityBrain,
    UtilityPolicy,
)
from engine.spatial import SpatialGrid, sin_objetivo

ACCIONES = ("comer", "dormir", "socializar", "trabajar")
PESOS = np.array(
    [
        [0.9, 0.05, 0.05, 0.30],  # hambre
        [0.05, 0.9, 0.05, 0.30],  # energía
        [0.05, 0.05, 0.9, 0.40],  # social
    ],
    dtype=np.float32,
)


def _politica(curvas=(Curve.LINEAR, Curve.LINEAR, Curve.LINEAR)) -> UtilityPolicy:
    return UtilityPolicy(
        actions=ACCIONES,
        considerations=tuple(
            Consideration(n, c)
            for n, c in zip(("hambre", "energia", "social"), curvas, strict=True)
        ),
        weights=PESOS,
    )


def _columnas(n: int, semilla: int = 7):
    rng = np.random.default_rng(semilla)
    return tuple(rng.random(n, dtype=np.float32) for _ in range(3))


class TestUtilityAI:
    def test_equivale_al_calculo_ingenuo(self) -> None:
        """**La equivalencia es criterio, no extra.** El kernel prescrito es una
        formulación GEMM y el ingenuo un bucle: si divergen, la IA elige otra
        acción y no lo dice nadie. La referencia se escribe aquí **aparte**, sin
        compartir una línea con la implementación."""
        n = 500
        cols = _columnas(n)
        brain = UtilityBrain(_politica(), capacity=n)
        acciones = np.zeros(n, dtype=np.uint8)
        puntos = np.zeros(n, dtype=np.float32)
        brain.decide(cols, acciones, puntos)

        pesos = PESOS.tolist()
        h, e, s = (c.tolist() for c in cols)
        for i in range(n):
            mejor, mejor_a = -1e30, -1
            for a in range(len(ACCIONES)):
                p = pesos[0][a] * h[i] + pesos[1][a] * e[i] + pesos[2][a] * s[i]
                if p > mejor:
                    mejor, mejor_a = p, a
            assert acciones[i] == mejor_a, f"agente {i}: {acciones[i]} en vez de {mejor_a}"
            assert abs(float(puntos[i]) - mejor) < 1e-5

    def test_no_asigna_memoria_por_decision(self) -> None:
        """Constitución §5: buffers preasignados. El kernel que este sustituye
        creaba un temporal por consideración y un `arange` por frame."""
        import tracemalloc

        n = 2_000
        cols = _columnas(n)
        brain = UtilityBrain(_politica(), capacity=n)
        acciones = np.zeros(n, dtype=np.uint8)
        puntos = np.zeros(n, dtype=np.float32)
        brain.decide(cols, acciones, puntos)  # calienta

        # Se mide el **pico**, no el crecimiento neto. El neto no ve nada que se
        # asigne y se libere dentro del frame, que es exactamente lo que hace un
        # kernel con temporales: el kernel prohibido —un temporal (n,K) por
        # consideración y un `arange` por frame— pasaba este test con 3.024 B de
        # crecimiento neto mientras su PICO era 4,3× el del kernel bueno.
        tracemalloc.start()
        base = tracemalloc.get_traced_memory()[0]
        for _ in range(20):
            brain.decide(cols, acciones, puntos)
        pico = tracemalloc.get_traced_memory()[1] - base
        tracemalloc.stop()
        # El techo va entre los dos picos MEDIDOS, que es lo que hace que el
        # test discrimine: el kernel bueno pica ~42 KB con n=2.000 y el
        # prohibido ~130 KB (4,3×). Dos matrices de puntuación (8·n·K) cae justo
        # en medio. Un umbral por debajo del bueno sería un test que falla solo;
        # uno por encima del malo es el guardián vacío que había antes.
        techo = n * len(ACCIONES) * 8
        assert pico < techo, f"pico de {pico} B en decisiones de {n} agentes (techo {techo})"

    def test_la_disponibilidad_impide_elegir_lo_prohibido(self) -> None:
        """Sin ella la matriz elige acciones imposibles: al 65 % de
        disponibilidad, el 35 % de los agentes cambia de acción al aplicarla."""
        n = 300
        cols = _columnas(n)
        brain = UtilityBrain(_politica(), capacity=n)
        acciones = np.zeros(n, dtype=np.uint8)
        brain.decide(cols, acciones)
        libres = acciones.copy()

        prohibido = np.zeros((n, len(ACCIONES)), dtype=bool)
        prohibido[np.arange(n), libres] = True  # prohibir justo lo que elegiría
        brain.decide(cols, acciones, unavailable=prohibido)
        assert not np.any(acciones == libres), "eligió una acción prohibida"

    def test_una_penalizacion_no_produce_nan(self) -> None:
        """-inf sería lo natural y es una trampa: un NaN gana cualquier
        comparación de `argmax` **en silencio**, o sea que el agente elegiría
        justo la acción prohibida."""
        n = 64
        cols = _columnas(n)
        brain = UtilityBrain(_politica(), capacity=n)
        acciones = np.zeros(n, dtype=np.uint8)
        puntos = np.zeros(n, dtype=np.float32)
        todo_prohibido_menos_una = np.ones((n, len(ACCIONES)), dtype=bool)
        todo_prohibido_menos_una[:, 2] = False
        brain.decide(cols, acciones, puntos, unavailable=todo_prohibido_menos_una)
        assert np.all(acciones == 2)
        assert not np.isnan(puntos).any()

    @pytest.mark.parametrize("curva", list(Curve))
    def test_las_curvas_no_sacan_valores_del_rango(self, curva: Curve) -> None:
        n = 256
        cols = _columnas(n)
        brain = UtilityBrain(_politica((curva, curva, curva)), capacity=n)
        acciones = np.zeros(n, dtype=np.uint8)
        puntos = np.zeros(n, dtype=np.float32)
        brain.decide(cols, acciones, puntos)
        assert np.all(np.isfinite(puntos))
        assert np.all(acciones < len(ACCIONES))

    def test_rechaza_pesos_con_forma_equivocada(self) -> None:
        with pytest.raises(ValueError, match="consideraciones, acciones"):
            UtilityPolicy(ACCIONES, (Consideration("a"),), np.zeros((3, 4), np.float32))

    def test_rechaza_mas_agentes_que_capacidad(self) -> None:
        brain = UtilityBrain(_politica(), capacity=10)
        with pytest.raises(ValueError, match="capacidad"):
            brain.decide(_columnas(20), np.zeros(20, dtype=np.uint8))


class TestTimeSlicing:
    def test_todos_deciden_dentro_de_la_ventana(self) -> None:
        """**Criterio 2 de la fase.** Con S rebanadas ningún agente puede pasar
        más de S frames sin decidir, y ninguno puede quedarse sin decidir jamás."""
        n, s = 1_000, 8
        turnos = SliceScheduler(slices=s, capacity=n)
        for frame in range(s * 3):
            turnos.mark(turnos.current(n), frame)
            turnos.advance()
            if frame >= s - 1:
                assert turnos.max_latency(frame, n) < s
        assert turnos.never_decided(n) == 0

    def test_el_recuento_de_nunca_delata_al_troceado_apagado(self) -> None:
        """La latencia máxima **sola** no basta: solo mira a los que decidieron.

        Es el fallo que el panel midió — un criterio daba PASA con 0 de 4.000
        agentes decidiendo — y por eso el criterio exige las dos cifras.
        """
        n, s = 100, 4
        turnos = SliceScheduler(slices=s, capacity=n)
        # Un troceado "apagado": el frame nunca avanza, así que siempre marca el
        # mismo turno. La latencia sale 0 y parece perfecta.
        for _ in range(20):
            turnos.mark(turnos.current(n), 0)
        assert turnos.max_latency(0, n) == 0, "la latencia sola no detecta nada"
        assert turnos.never_decided(n) == 75, "y el recuento de nunca sí lo detecta"

    def test_el_centinela_no_se_confunde_con_el_frame_cero(self) -> None:
        """Un centinela de 0 o -1 haría que «nunca decidió» y «decidió en el
        frame 0» fueran indistinguibles."""
        turnos = SliceScheduler(slices=2, capacity=4)
        turnos.mark(slice(0, 4, 2), 0)  # deciden en el frame 0
        assert turnos.never_decided(4) == 2
        assert NUNCA < 0

    def test_la_rebanada_es_una_vista_sin_copia(self) -> None:
        turnos = SliceScheduler(slices=4, capacity=100)
        col = np.arange(100, dtype=np.float32)
        vista = col[turnos.current(100)]
        assert vista.base is col, "la rebanada copió en vez de ser una vista"


class TestConsultaEspacial:
    def _rejilla(self, objetivos: np.ndarray) -> SpatialGrid:
        grid = SpatialGrid(origin=(-50.0, -50.0), extent=(100.0, 100.0), cell_size=10.0)
        grid.rebuild(objetivos)
        return grid

    def test_encuentra_el_mas_cercano(self) -> None:
        objetivos = np.array([[0.0, 0.0], [5.0, 5.0], [-30.0, 20.0]], dtype=np.float32)
        grid = self._rejilla(objetivos)
        consultas = np.array([[1.0, 1.0], [-29.0, 21.0]], dtype=np.float32)
        idx = grid.nearest(consultas, objetivos, rings=1)
        assert idx.tolist() == [0, 2]

    def test_el_ocupado_no_se_elige(self) -> None:
        objetivos = np.array([[0.0, 0.0], [3.0, 0.0]], dtype=np.float32)
        grid = self._rejilla(objetivos)
        consultas = np.array([[0.5, 0.0]], dtype=np.float32)
        libre = np.array([False, True])
        assert grid.nearest(consultas, objetivos, libre=libre, rings=1).tolist() == [1]

    def test_sin_candidato_devuelve_menos_uno_y_es_contable(self) -> None:
        """**El fallback es explícito.** Un cero se confundiría con el objetivo 0,
        que es exactamente cómo el 16 % de los agentes se quedó parado en
        silencio durante el panel."""
        objetivos = np.array([[45.0, 45.0]], dtype=np.float32)
        grid = self._rejilla(objetivos)
        consultas = np.array([[-45.0, -45.0]], dtype=np.float32)
        idx = grid.nearest(consultas, objetivos, rings=1)
        assert idx.tolist() == [-1]
        assert sin_objetivo(idx) == 1

    def test_un_anillo_mayor_encuentra_lo_que_el_pequeno_no(self) -> None:
        objetivos = np.array([[25.0, 0.0]], dtype=np.float32)
        grid = self._rejilla(objetivos)
        consultas = np.array([[0.0, 0.0]], dtype=np.float32)
        assert sin_objetivo(grid.nearest(consultas, objetivos, rings=1)) == 1
        assert grid.nearest(consultas, objetivos, rings=3).tolist() == [0]

    def test_coincide_con_la_fuerza_bruta(self) -> None:
        """La rejilla es una optimización: si no da el mismo resultado que
        comparar contra todos, es un bug silencioso — el agente va a un sitio
        peor y nadie lo nota."""
        rng = np.random.default_rng(11)
        objetivos = rng.uniform(-40, 40, (400, 2)).astype(np.float32)
        consultas = rng.uniform(-40, 40, (200, 2)).astype(np.float32)
        libre = rng.random(400) > 0.3
        grid = self._rejilla(objetivos)
        # Anillo generoso para que la rejilla no pueda excusarse en la cota.
        idx = grid.nearest(consultas, objetivos, libre=libre, rings=10)

        d = ((objetivos[None, :, 0] - consultas[:, None, 0]) ** 2) + (
            (objetivos[None, :, 1] - consultas[:, None, 1]) ** 2
        )
        d[:, ~libre] = np.inf
        esperado = np.argmin(d, axis=1)
        encontrados = idx >= 0
        assert encontrados.all(), f"{sin_objetivo(idx)} consultas sin candidato"
        # Se comparan DISTANCIAS y no índices: con empates puede haber varios
        # objetivos igual de cerca y elegir otro no es un error.
        elegidas = d[np.arange(len(idx)), idx]
        optimas = d[np.arange(len(idx)), esperado]
        assert np.allclose(elegidas, optimas), "la rejilla eligió un objetivo peor"

    def test_reconstruir_cambia_la_generacion(self) -> None:
        objetivos = np.zeros((4, 2), dtype=np.float32)
        grid = self._rejilla(objetivos)
        antes = grid.generation
        grid.rebuild(objetivos)
        assert grid.generation == antes + 1
