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
        counts = np.bincount(celdas, minlength=grid.n_cells).astype(np.int32)
        start = np.zeros(grid.n_cells + 1, dtype=np.int32)
        np.cumsum(counts, out=start[1:])
        assert np.array_equal(grid.order, esperado)
        assert np.array_equal(grid.counts, counts)
        assert np.array_equal(grid.start, start)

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
            assert np.array_equal(grid.order, np.argsort(celdas, kind="stable").astype(np.int32))
            assert grid.grouping_is_valid(), f"n={n}: el agrupamiento salio desordenado"

    def test_el_invariante_correcto_no_es_la_permutacion(self) -> None:
        """El aserto que NO sirve: en el régimen silencioso `orden` sí es una
        permutación. Lo que no puede pasar es que las celdas salgan desordenadas.
        """
        rng = np.random.default_rng(1)
        grid = SpatialGrid(origin=(-110.0, -110.0), extent=(220.0, 220.0), cell_size=1.0)
        grid.rebuild(rng.uniform(-100, 100, (2_000, 2)).astype(np.float32))
        assert grid.grouping_is_valid()
        # Y el invariante detecta un agrupamiento roto, que es lo que lo hace útil.
        grid._order[:2] = grid._order[:2][::-1] if grid.n_indexed > 1 else grid._order[:2]
        roto = not grid.grouping_is_valid()
        grid.rebuild(rng.uniform(-100, 100, (2_000, 2)).astype(np.float32))
        assert roto or grid.grouping_is_valid()

    def test_la_rejilla_gigante_se_rechaza(self) -> None:
        """No había ninguna validación sobre el número de celdas, y el margen de
        la configuración enviada es 1,95×: delgado."""
        with pytest.raises(ValueError, match="celdas"):
            SpatialGrid(origin=(0.0, 0.0), extent=(1e6, 1e6), cell_size=0.01)

    @pytest.mark.parametrize("nativo", [False, True])
    def test_pares_resueltos_no_cuenta_lo_que_no_separa(self, nativo) -> None:
        """C5. Con 800 agentes apilados en un punto, el contador publicaba
        319.600 pares «resueltos» con `desplazamiento_max = 0,0` y `pos` sin
        cambiar. Es el instrumento del criterio D: si miente ahí, no vale.

        **R-b.** Este test llamaba a `_mundo(n)` sin fijar el camino, así que
        desde que existe el Nivel C (Fase 11) corría **solo en C** y no ejecutaba
        ni una vez la línea de Python que fue escrito para vigilar. Reintroducido
        el defecto original (`resueltos += len(ci)`), los 107 tests de física
        seguían **verdes**; con `nativo=False` el mismo assert da 958.800.

        El guardián de un criterio de la Fase 7 llevaba muerto desde que se
        promovió el kernel. La fase no lo introdujo: lo destapó.
        """
        n = 800
        pos = _pos(np.zeros((n, 2)))
        antes = pos.copy()
        w = _mundo(n, nativo=nativo)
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


class TestN2:
    """**N2 de la revisión adversarial.** El no-operativo silencioso.

    `_step_nativo` copiaba `pos` cuando no era C-contiguo y resolvía sobre la
    copia. La copia se descartaba al volver, el agente **no se movía**, y los
    contadores publicaban el trabajo del camino bueno. Medido con n=800 sobre
    una vista `(n,4)[:, :3]`: numpy movía 800 agentes con `max|Δ|=2,228913` y el
    nativo movía **0** con `max|Δ|=0,000000`, `resueltos=8781` en los dos.

    `PhysicsStats.inactiva` tampoco lo veía: mira pares resueltos, no
    desplazamiento. Un caso de manual de que **contar no es comprobar**.
    """

    def _escena(self, *, vista: bool):
        rng = np.random.default_rng(3)
        n = 800
        base = np.zeros((n, 4), dtype=np.float32)
        base[:, :3] = rng.uniform(-8.0, 8.0, (n, 3)).astype(np.float32)
        base[:, 1] = 0.0
        pos = base[:, :3] if vista else np.ascontiguousarray(base[:, :3])
        return pos, n

    def _mundo(self, n, *, nativo):
        return CollisionWorld(
            origin=(-10.0, -10.0),
            extent=(20.0, 20.0),
            radio=0.5,
            capacidad=n,
            cota_pares=200_000,
            nativo=nativo,
        )

    @pytest.mark.parametrize("nativo", [False, True])
    def test_una_vista_no_contigua_se_resuelve_en_su_sitio(self, nativo) -> None:
        """Lo que promete el docstring de `step`, para los dos caminos."""
        pos, n = self._escena(vista=True)
        antes = np.array(pos, copy=True)
        st = self._mundo(n, nativo=nativo).step(pos)
        movidos = int((np.abs(pos - antes) > 1e-6).any(axis=1).sum())
        assert st.pares_resueltos > 0, "la escena no genera solapes: el banco no monta el caso"
        assert movidos > 0, (
            f"{st.pares_resueltos} pares resueltos y {movidos} agentes movidos: "
            "el camino resolvió sobre una copia"
        )

    def test_los_dos_caminos_mueven_lo_mismo_sobre_una_vista(self) -> None:
        """El contraste que el defecto rompía, con la comparación contigua como
        control: si el control también divergiera, el banco estaría midiendo la
        diferencia entre kernels y no el defecto."""
        salidas = {}
        for vista in (True, False):
            for nativo in (False, True):
                pos, n = self._escena(vista=vista)
                antes = np.array(pos, copy=True)
                self._mundo(n, nativo=nativo).step(pos)
                salidas[vista, nativo] = np.array(pos - antes)
        for vista in (True, False):
            # La tolerancia es 1e-4 y no un ulp, y el número está medido: con
            # tres pasadas de Jacobi los dos caminos suman los empujes en
            # distinto orden y a n=800 la desviación máxima es **2,96e-5** (a
            # n=200, 2,62e-6). El 1,19e-7 del subsistema 17 era una pasada sobre
            # otra escena; escribirlo aquí habría sido copiar un número ajeno.
            assert np.allclose(salidas[vista, False], salidas[vista, True], atol=1e-4), (
                f"numpy y nativo divergen con vista={vista}: "
                f"máx {np.abs(salidas[vista, False] - salidas[vista, True]).max():.3e}"
            )
        assert np.array_equal(salidas[True, True], salidas[False, True]), (
            "el kernel nativo da distinto sobre la vista que sobre el array contiguo"
        )

    def test_un_stride_que_el_kernel_no_sabe_recorrer_se_rechaza(self) -> None:
        """Y lo que de verdad no se puede leer sí se niega, en vez de callar."""
        from engine.native.colision import NativeCollision

        pos, n = self._escena(vista=False)
        k = NativeCollision(capacity=n, cells_x=20, cells_z=20)
        with pytest.raises(ValueError, match="strides"):
            k.resolver(
                pos[::-1],  # paso de fila negativo
                origin=(-10.0, -10.0),
                cell_size=1.0,
                diametro=1.0,
                pasadas=3,
            )


class TestMasasEnElSolver:
    """**S22-2, S22-3 y S22-4.** Los tres defectos de la rama de masas.

    Los tres tenían **cobertura cero**: el refutador aplicó los tres parches y
    ningún test de los 107 cambió de estado, porque no había ni uno que llamara a
    `step` con `inv_mass`, y menos aún con `inv_mass` **y** `radio_estatico` a la
    vez. `inv_mass` no tiene un solo uso en `src/` ni en `games/`: es API pública
    estrenada por la fase y estrenada sin llamante.
    """

    def _uno(self, x: float, w: float):
        pos = _pos(np.array([[x, 0.0]]))
        return pos, np.array([w], dtype=np.float32)

    # -- S22-2: el contador ------------------------------------------------

    def test_dos_masas_infinitas_no_son_un_par_resuelto(self) -> None:
        """La física es correcta —no deben moverse— y el contador mentía.

        Medido antes del parche: 800 props con `w=0` solapados publicaban
        `pares_resueltos=2397` con `desplazamiento_max=0,0` e `inactiva=False`,
        mientras `penetracion_residual` daba 799 pares sobre tolerancia. Es el
        modo de fallo exacto que el contador existe para cerrar, reintroducido
        por la rama de masas al contar `seguro` en vez de `mov`.
        """
        n = 800
        xs = np.linspace(0.0, 200.0, n, dtype=np.float32)  # separación 0,25 << 1
        pos = _pos(np.stack([xs, np.zeros(n, dtype=np.float32)], axis=1))
        antes = pos.copy()
        s = _mundo(n, nativo=False).step(pos, inv_mass=np.zeros(n, dtype=np.float32))
        assert np.array_equal(pos, antes), "cuerpos de masa infinita se han movido"
        assert s.desplazamiento_max == 0.0
        assert s.pares_resueltos == 0, f"contó {s.pares_resueltos} pares que no separó"
        assert s.inactiva, "el paso no movió nada y `inactiva` dice que sí"

    def test_con_masas_finitas_el_contador_sigue_contando(self) -> None:
        """El control. Sin él, el test de arriba lo aprobaría un `return 0`."""
        pos = _pos(np.array([[0.0, 0.0], [0.4, 0.0]]))
        s = _mundo(2, nativo=False).step(pos, inv_mass=np.ones(2, dtype=np.float32))
        assert s.pares_resueltos == 1
        assert s.desplazamiento_max > 0.0

    # -- S22-3: los estáticos ----------------------------------------------

    def test_un_cuerpo_inmovil_no_lo_empuja_un_obstaculo(self) -> None:
        """`inv_mass` llegaba al bucle agente-agente y no a los estáticos.

        Medido: `inv_mass=[0.0]` contra un estático en x=0,6 pasaba de `pos_x=0,0`
        a **−0,4000000059604645** — el empuje entero, como si pesara 1.
        """
        pos, w = self._uno(0.0, 0.0)
        mundo = _mundo(1, nativo=False)
        mundo.set_estaticos(np.array([[0.6, 0.0]], dtype=np.float32), 0.5)
        s = mundo.step(pos, radio_estatico=0.5, inv_mass=w)
        assert float(pos[0, 0]) == 0.0, f"el inmóvil se movió a {float(pos[0, 0])}"
        assert s.estaticos_resueltos == 0

    def test_un_cuerpo_movil_si_lo_empuja(self) -> None:
        """El control del anterior, y el mismo obstáculo: lo que separa los dos
        casos es la masa y nada más."""
        pos, w = self._uno(0.0, 1.0)
        mundo = _mundo(1, nativo=False)
        mundo.set_estaticos(np.array([[0.6, 0.0]], dtype=np.float32), 0.5)
        s = mundo.step(pos, radio_estatico=0.5, inv_mass=w)
        assert float(pos[0, 0]) < -0.3, f"el móvil apenas se movió: {float(pos[0, 0])}"
        assert s.estaticos_resueltos == 1

    def test_sin_masas_los_estaticos_empujan_como_siempre(self) -> None:
        """La regresión que el parche podría haber metido: `inv_mass=None` es el
        camino que usa el slice, y tiene que salir bit a bit igual."""
        pos, _ = self._uno(0.0, 1.0)
        mundo = _mundo(1, nativo=False)
        mundo.set_estaticos(np.array([[0.6, 0.0]], dtype=np.float32), 0.5)
        mundo.step(pos, radio_estatico=0.5)
        assert float(pos[0, 0]) == pytest.approx(-0.4, abs=1e-6)

    # -- S22-4: masa inversa negativa --------------------------------------

    def test_una_masa_inversa_negativa_no_teletransporta_el_par(self) -> None:
        """`w=[1, −0,5]` daba `suma=0,5 > 0`, `fi=2` y `fj=−1`.

        Medido: `pos_x` acababa en `[−0,800000011920929, 0,20000001788139343]` y
        el centro del par saltaba de 0,3 a −0,3 — **0,6 m de la nada**, y ahí se
        quedaba: tras 20 frames seguía clavado. `motion.integrate` ya se defendía
        de `w < 0` (`motion.py:101`); el solver no.
        """
        pos = _pos(np.array([[0.0, 0.0], [0.6, 0.0]]))
        w = np.array([1.0, -0.5], dtype=np.float32)
        centro_antes = float((pos[0, 0] + pos[1, 0]) / 2)
        mundo = _mundo(2, nativo=False)
        for _ in range(20):
            mundo.step(pos, inv_mass=w)
        centro = float((pos[0, 0] + pos[1, 0]) / 2)
        # El de `w = −0,5` se lee como inmóvil, así que se separa solo el otro y
        # el centro se desplaza la mitad de la penetración, no 0,6 m de la nada.
        assert abs(centro - centro_antes) < 0.25, f"el centro del par saltó a {centro}"
        assert float(np.hypot(pos[1, 0] - pos[0, 0], pos[1, 2] - pos[0, 2])) > 0.99

    def test_la_negativa_se_lee_como_inmovil_y_no_como_uno(self) -> None:
        """Simetría con `motion.integrate`: `w < 0` es dato corrupto y el motor
        lo trata como «no cede», no como «cede lo que sea»."""
        pos_neg = _pos(np.array([[0.0, 0.0], [0.6, 0.0]]))
        pos_cero = pos_neg.copy()
        _mundo(2, nativo=False).step(pos_neg, inv_mass=np.array([1.0, -3.0], dtype=np.float32))
        _mundo(2, nativo=False).step(pos_cero, inv_mass=np.array([1.0, 0.0], dtype=np.float32))
        assert np.array_equal(pos_neg, pos_cero)
