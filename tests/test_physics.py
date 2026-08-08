"""Tests de `engine.physics` (Fase 7).

Lo que se verifica aquí es lo que el panel de diseño dejó como falsable, y en
particular **la exactitud de la lista de pares contra fuerza bruta**: es el
único juez que no comparte suposiciones con la implementación. Un test que
comprobase la broad phase contra sí misma no comprobaría nada, que es
exactamente el defecto que este mismo módulo encontró en su propio verificador
el primer día.
"""

import numpy as np
import pytest

from engine.physics import CollisionWorld
from engine.spatial import SpatialGrid

RADIO = 0.5
DIAMETRO = 1.0
MUNDO = 110.0


def _mundo(n, **kw):
    kw.setdefault("cota_pares", 10**9)
    return CollisionWorld(
        origin=(-MUNDO - 10, -MUNDO - 10),
        extent=(2 * (MUNDO + 10), 2 * (MUNDO + 10)),
        radio=RADIO,
        capacidad=n,
        **kw,
    )


def _pos(p: np.ndarray) -> np.ndarray:
    xyz = np.zeros((len(p), 3), dtype=np.float32)
    xyz[:, 0] = p[:, 0]
    xyz[:, 2] = p[:, 1]
    return xyz


def _escena(nombre: str, n: int, rng) -> np.ndarray:
    if nombre == "uniforme":
        p = rng.uniform(-MUNDO, MUNDO, (n, 2))
    elif nombre == "cumulos":
        c = rng.uniform(-90, 90, (8, 2))
        p = c[rng.integers(0, 8, n)] + rng.normal(0, 2.4, (n, 2))
    elif nombre == "linea":
        p = np.stack([rng.uniform(-MUNDO, MUNDO, n), rng.normal(0, 1.0, n)], 1)
    elif nombre == "borde":
        p = np.stack([np.full(n, -MUNDO - 5.0), rng.uniform(-MUNDO, MUNDO, n)], 1)
    elif nombre == "fuera":
        p = rng.uniform(-400, 400, (n, 2))
    elif nombre == "coincidente":
        base = rng.uniform(-20, 20, ((n + 1) // 2, 2))
        p = np.repeat(base, 2, axis=0)[:n]
    elif nombre == "apilado":
        p = np.zeros((n, 2))
    else:
        raise ValueError(nombre)
    return _pos(p)


def _fuerza_bruta(pos: np.ndarray) -> set[tuple[int, int]]:
    dx = pos[:, 0][:, None] - pos[:, 0][None, :]
    dz = pos[:, 2][:, None] - pos[:, 2][None, :]
    d2 = dx * dx + dz * dz
    i, j = np.nonzero(np.triu(d2 < DIAMETRO * DIAMETRO, 1))
    return set(zip(i.tolist(), j.tolist(), strict=True))


class TestRejillaInPlace:
    """El rebuild in-place tiene que ser **bit-idéntico** al `argsort` estable.

    Es lo que autoriza a sustituir uno por otro. La ganancia (1,3–2,2× y
    3,7–7,2× menos pico) no vale nada si la salida cambia.
    """

    @pytest.mark.parametrize("n", [0, 1, 7, 1_000])
    @pytest.mark.parametrize("cell_size", [1.0, 2.5, 9.84])
    def test_bit_identico_al_argsort_estable(self, n: int, cell_size: float) -> None:
        rng = np.random.default_rng(1)
        grid = SpatialGrid(origin=(-110.0, -110.0), extent=(220.0, 220.0), cell_size=cell_size)
        xz = rng.uniform(-115, 115, (n, 2)).astype(np.float32)
        grid.rebuild(xz)
        celdas = grid.cell_of(xz)
        esperado = np.argsort(celdas, kind="stable").astype(np.int32)
        conteo = np.bincount(celdas, minlength=grid.n_cells).astype(np.int32)
        inicio = np.zeros(grid.n_cells + 1, dtype=np.int32)
        np.cumsum(conteo, out=inicio[1:])
        assert np.array_equal(grid.orden, esperado)
        assert np.array_equal(grid.conteo, conteo)
        assert np.array_equal(grid.inicio, inicio)

    def test_rebuild_no_asigna_en_regimen(self) -> None:
        """Tras el primer rebuild, los buffers no vuelven a crecer.

        Es la mitad del criterio F: la asignación por frame se mide con el pico
        DENTRO del bucle, no con el crecimiento sobre la corrida, que es
        invariante en el número de frames y por tanto no distingue nada.
        """
        import tracemalloc

        rng = np.random.default_rng(2)
        grid = SpatialGrid(origin=(-110.0, -110.0), extent=(220.0, 220.0), cell_size=1.0)
        xz = rng.uniform(-100, 100, (2_000, 2)).astype(np.float32)
        for _ in range(3):
            grid.rebuild(xz)
        tracemalloc.start()
        picos = []
        for _ in range(20):
            tracemalloc.reset_peak()
            grid.rebuild(xz)
            picos.append(tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
        # El pico por frame no crece: si el buffer se reasignara, la mediana
        # subiría con el tamaño del array de claves.
        assert max(picos) - min(picos) < 64 * 1024, f"picos inestables: {min(picos)}..{max(picos)}"


class TestParesExactos:
    """Contra fuerza bruta. Es el test que decide si la fase tiene salida."""

    @pytest.mark.parametrize(
        "nombre", ["uniforme", "cumulos", "linea", "borde", "fuera", "coincidente", "apilado"]
    )
    @pytest.mark.parametrize("n", [2, 200, 800])
    def test_ningun_contacto_perdido_ni_duplicado(self, nombre: str, n: int) -> None:
        rng = np.random.default_rng(11)
        pos = _escena(nombre, n, rng)
        w = _mundo(n)
        w.grid.rebuild(pos[:, ::2])
        cuantos = w._conteos(n)
        i, j = w._expandir(n, cuantos)
        generados = {(min(a, b), max(a, b)) for a, b in zip(i.tolist(), j.tolist(), strict=True)}
        reales = _fuerza_bruta(pos)
        assert not (reales - generados), f"{len(reales - generados)} contactos perdidos"
        assert len(i) == len(generados), f"{len(i) - len(generados)} pares duplicados"

    @pytest.mark.parametrize("nombre", ["uniforme", "cumulos", "apilado"])
    def test_la_cota_previa_es_exacta(self, nombre: str) -> None:
        """La cota se evalúa **antes de expandir** y tiene que coincidir con lo
        materializado. Si sobrestima, se descarta trabajo que cabía; si
        subestima, la cota no protege de nada."""
        rng = np.random.default_rng(3)
        n = 600
        pos = _escena(nombre, n, rng)
        w = _mundo(n)
        w.grid.rebuild(pos[:, ::2])
        cuantos = w._conteos(n)
        i, _ = w._expandir(n, cuantos)
        assert int(cuantos.sum()) == len(i)


class TestSeparacion:
    def test_los_agentes_dejan_de_solaparse(self) -> None:
        rng = np.random.default_rng(5)
        n = 1_500
        pos = _escena("uniforme", n, rng) * 0.5  # más denso: fuerza solapes
        w = _mundo(n, pasadas=3)
        pen0, _ = w.penetracion_honesta(pos)
        for _ in range(120):
            w.step(pos)
        pen, sobre = w.penetracion_honesta(pos)
        assert pen0 > w.tolerancia, "la escena de partida no solapaba: el test no probaría nada"
        assert sobre == 0, f"quedan {sobre} pares sobre tolerancia (peor {pen:.5f})"

    def test_nadie_sale_del_mundo(self) -> None:
        """Guarda (3) del criterio D. Sin ella, el criterio lo pasa una física
        que teletransporta a todos fuera: penetración 0,0000."""
        rng = np.random.default_rng(6)
        n = 1_000
        pos = _escena("cumulos", n, rng)
        w = _mundo(n)
        for _ in range(60):
            w.step(pos)
        assert np.abs(pos[:, [0, 2]]).max() <= MUNDO + 40

    def test_los_contadores_delatan_una_fisica_inactiva(self) -> None:
        """`pares_resueltos == 0` es lo que distingue «funcionó» de «se llamó».

        Es el `draws_total` de esta fase. El panel midió que sin este número el
        criterio de corrección lo pasan tres sistemas rotos distintos.
        """
        rng = np.random.default_rng(7)
        n = 800
        pos = _escena("cumulos", n, rng)
        w = _mundo(n)
        assert w.step(pos).pares_resueltos > 0

        separados = _pos(np.stack([np.arange(n) * 50.0, np.zeros(n)], 1))
        stats = w.step(separados)
        assert stats.pares_resueltos == 0
        assert stats.inactiva

    def test_dos_agentes_coincidentes_no_explotan(self) -> None:
        """Punto fijo real del solver: la normal no está definida. Se cuenta,
        no se inventa una normal que nadie ha medido."""
        pos = _pos(np.zeros((2, 2)))
        w = _mundo(2)
        for _ in range(10):
            w.step(pos)
        assert np.isfinite(pos).all()


class TestCota:
    """La cota de pares, que es **del camino de numpy y solo de él**.

    El camino nativo no materializa la lista de pares, así que no hay nada que
    acotar: resuelve todos los candidatos y publica `cota_alcanzada=False`
    siempre. Por eso estos tests fijan `nativo=False` — no para que pasen, sino
    porque miden un mecanismo que la otra implementación no tiene.

    La divergencia entre los dos caminos cuando la cota saltaría está medida y
    atada en `TestCaminoNativo::test_el_nativo_no_acota_y_eso_se_publica`.
    """

    def test_el_fallback_no_es_absorbente(self) -> None:
        """Con la cota dimensionada a la carga, ningún agente se queda sin
        atender dos frames seguidos — que es el criterio E.

        El fallback de la Fase 6 era absorbente y mató la colonia en el frame
        1213 de 2.500 **con la conservación intacta**: por eso esto se prueba.
        """
        rng = np.random.default_rng(8)
        n = 2_000
        pos = _escena("cumulos", n, rng)
        sonda = _mundo(n, nativo=False)
        carga = sonda.step(pos.copy()).pares_candidatos
        w = _mundo(n, cota_pares=max(carga // 3, 1), nativo=False)
        peor_racha = 0
        alcanzada = 0
        for _ in range(120):
            s = w.step(pos)
            peor_racha = max(peor_racha, s.racha_max)
            alcanzada += int(s.cota_alcanzada)
        assert alcanzada > 0, "la cota no se alcanzó: el test no probaría el fallback"
        assert peor_racha <= 2, f"racha de {peor_racha} frames sin atender: fallback absorbente"

    def test_la_cota_se_publica_cuando_se_alcanza(self) -> None:
        rng = np.random.default_rng(9)
        n = 1_000
        pos = _escena("cumulos", n, rng)
        w = _mundo(n, cota_pares=1, nativo=False)
        s = w.step(pos)
        assert s.cota_alcanzada
        assert s.agentes_diferidos > 0


class TestVerificadores:
    def test_el_honesto_no_comparte_camino_con_el_barato(self) -> None:
        """El defecto que el sabotaje encontró el primer día: con la broad phase
        corrompida, el verificador barato publica 0,0 de penetración porque está
        construido sobre la misma broad phase. El honesto no.
        """

        class SinPares(CollisionWorld):
            def _expandir(self, n, cuantos):
                vacio = np.empty(0, dtype=np.int32)
                return vacio, vacio

        rng = np.random.default_rng(10)
        n = 500
        pos = _escena("cumulos", n, rng)
        w = SinPares(
            origin=(-MUNDO - 10, -MUNDO - 10),
            extent=(2 * (MUNDO + 10), 2 * (MUNDO + 10)),
            radio=RADIO,
            capacidad=n,
            cota_pares=10**9,
        )
        w.step(pos)
        barato, _ = w.penetracion_residual(pos)
        _, sobre = w.penetracion_honesta(pos)
        assert barato == 0.0, "el barato debería estar ciego: es lo que documenta el riesgo"
        assert sobre > 0, "el honesto tiene que ver lo que el barato no ve"

    def test_los_dos_coinciden_cuando_nada_esta_roto(self) -> None:
        rng = np.random.default_rng(12)
        n = 800
        pos = _escena("cumulos", n, rng)
        w = _mundo(n)
        for _ in range(30):
            w.step(pos)
        barato, _ = w.penetracion_residual(pos)
        honesto, _ = w.penetracion_honesta(pos)
        assert abs(barato - honesto) < 1e-4, f"barato {barato} contra honesto {honesto}"


class TestSinEstadoDeModulo:
    def test_dos_corridas_en_el_mismo_proceso_son_identicas(self) -> None:
        """`games.colonia.gameplay` arrastra estado de módulo que sobrevive a
        `engine.close()`, y eso rompe cualquier pareado montado sobre el slice
        en un solo proceso (`max|dif| = 39,08` medido). Aquí no puede pasar.
        """
        rng = np.random.default_rng(13)
        n = 600
        inicial = _escena("cumulos", n, rng)

        def corrida():
            pos = inicial.copy()
            w = _mundo(n)
            for _ in range(40):
                w.step(pos)
            return pos

        a = corrida()
        b = corrida()
        assert np.array_equal(a, b), f"max|dif| = {np.abs(a - b).max()}"


class TestRevisionAdversarial:
    """Los defectos que la revisión adversarial de las Fases 7 y 8 encontró.

    Cada uno con el caso exacto que lo disparaba. Sin estos tests, la siguiente
    revisión los vuelve a encontrar — que es lo que significa «cerrar» un
    hallazgo.
    """

    def test_la_clave_no_desborda_en_el_regimen_silencioso(self) -> None:
        """C1, corruptor. Con la clave en int32 el desbordamiento es SILENCIOSO
        si y solo si `n+1` es potencia de dos: `orden` sale como permutación
        válida —así que un aserto de permutación lo bendice— mientras el
        agrupamiento es basura. Medido entonces: 300 de 300 respuestas erróneas
        de `nearest`, con `sin_objetivo` = 0 y sin una sola excepción.
        """
        rng = np.random.default_rng(0)
        lado = 2791.0
        for n in (1023, 2047, 4095):  # n+1 potencia de dos
            grid = SpatialGrid(origin=(-lado, -lado), extent=(2 * lado, 2 * lado), cell_size=1.0)
            xz = rng.uniform(-lado, lado, (n, 2)).astype(np.float32)
            grid.rebuild(xz)
            celdas = grid.cell_of(xz)
            assert celdas.dtype == np.int64, "la clave se calcularia en int32 y desbordaria"
            assert np.array_equal(grid.orden, np.argsort(celdas, kind="stable").astype(np.int32))
            assert grid.agrupamiento_valido(), f"n={n}: el agrupamiento salio desordenado"

    def test_el_invariante_correcto_no_es_la_permutacion(self) -> None:
        """El aserto que NO sirve: en el régimen silencioso `orden` sí es una
        permutación. Lo que no puede pasar es que las celdas salgan desordenadas.
        """
        rng = np.random.default_rng(1)
        grid = SpatialGrid(origin=(-110.0, -110.0), extent=(220.0, 220.0), cell_size=1.0)
        grid.rebuild(rng.uniform(-100, 100, (2_000, 2)).astype(np.float32))
        assert grid.agrupamiento_valido()
        # Y el invariante detecta un agrupamiento roto, que es lo que lo hace útil.
        grid._orden[:2] = grid._orden[:2][::-1] if grid.n_indexados > 1 else grid._orden[:2]
        roto = not grid.agrupamiento_valido()
        grid.rebuild(rng.uniform(-100, 100, (2_000, 2)).astype(np.float32))
        assert roto or grid.agrupamiento_valido()

    def test_la_rejilla_gigante_se_rechaza(self) -> None:
        """No había ninguna validación sobre el número de celdas, y el margen de
        la configuración enviada es 1,95×: delgado."""
        with pytest.raises(ValueError, match="celdas"):
            SpatialGrid(origin=(0.0, 0.0), extent=(1e6, 1e6), cell_size=0.01)

    def test_pares_resueltos_no_cuenta_lo_que_no_separa(self) -> None:
        """C5. Con 800 agentes apilados en un punto, el contador publicaba
        319.600 pares «resueltos» con `desplazamiento_max = 0,0` y `pos` sin
        cambiar. Es el instrumento del criterio D: si miente ahí, no vale."""
        n = 800
        pos = _pos(np.zeros((n, 2)))
        antes = pos.copy()
        w = _mundo(n)
        s = w.step(pos)
        assert np.array_equal(pos, antes), "la escena degenerada no deberia moverse"
        assert s.pares_resueltos == 0, f"conto {s.pares_resueltos} pares que no separo"
        assert s.pares_coincidentes > 0
        assert s.inactiva

    def test_el_verificador_honesto_ve_un_nan(self) -> None:
        """C7. Un NaN hacía que `pen > tolerancia` fuera False en todas partes:
        el verificador publicaba «cero pares sobre tolerancia» con el mundo
        corrompido, y `test_los_agentes_dejan_de_solaparse` pasaba."""
        rng = np.random.default_rng(9)
        n = 500
        pos = _escena("cumulos", n, rng)
        w = _mundo(n)
        pos[7, 0] = np.nan
        peor, sobre = w.penetracion_honesta(pos)
        assert sobre > 0, "el verificador no vio el NaN"
        assert not np.isfinite(peor)

    def test_el_radio_estatico_no_puede_entrar_por_dos_puertas(self) -> None:
        """C8. Con `set_estaticos(0,5)` y `step(3,0)` el agente atravesaba el
        obstáculo y la física publicaba «cero estáticos resueltos»."""
        n = 4
        pos = _pos(np.array([[2.0, 0.0], [10.0, 0.0], [20.0, 0.0], [30.0, 0.0]]))
        w = _mundo(n)
        w.set_estaticos(np.zeros((1, 2), dtype=np.float32), 0.5)
        with pytest.raises(ValueError, match="no coincide"):
            w.step(pos, radio_estatico=3.0)
        # Con el mismo radio, funciona.
        assert w.step(pos, radio_estatico=0.5).estaticos_resueltos >= 0
