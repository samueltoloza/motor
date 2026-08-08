"""Criterio C3 de la Fase 10 — UI interactiva.

El criterio falla si (a) un clic ejecuta un comando distinto del suyo o ninguno,
en **≥200 interacciones sintéticas**; (b) con widgets **solapados** no se
respeta el orden declarado; o (c) el coste no se publica pareado con inversión
de orden.

**El banco incluye solapes, y esa es la mitad del criterio.** Con widgets
disjuntos el sabotaje —invertir el orden de resolución— **no se nota**, porque
cada punto pertenece a un solo widget y da igual por qué extremo se busque. El
diseño lo dice con esas palabras y aquí hay un test que lo demuestra: el mismo
sabotaje sobre un banco disjunto pasa, y sobre el banco con solapes falla.

Todo corre **sin GPU**: `engine.ui` es CPU pura y `tests/test_layering.py` lo
fija. Un criterio de interfaz que exigiera adaptador no se ejecutaría en el CI
por defecto.

Números medidos en esta máquina (200 widgets con solapes):

| Medida | Valor |
|---|---|
| Un clic: `hit()` vectorizado sobre los widgets | **15,2 µs** |
| 256 clics de golpe con `hit_many` | 0,2002 ms → **0,782 µs/clic** |
| Readback del buffer de identificadores (panel, F8) | **1.695,6 µs** |

O sea **111×** a favor de resolver la interfaz en CPU, del mismo orden que el
73× que midió el panel. Y el número no es lo importante: lo importante es que el
orden de solape lo decide un `z` **declarado** y no la profundidad ni el orden
de emisión de un búfer de identificadores.
"""

import time

import numpy as np
import pytest

from engine.ui import NADA, Ui, Widget

CLICS = 256  # ≥ 200, y PAR para el pareado del coste
WIDGETS = 200
RONDAS = 20  # PAR (regla 1 de §5 del diseño)
ANCHO, ALTO = 1280, 720


def _banco_con_solapes(semilla: int = 3) -> Ui:
    """200 widgets que **se pisan**: rejilla densa con z aleatorio.

    Los rectángulos miden más que el paso de la rejilla, así que cada punto cae
    dentro de varios. Es el caso que el criterio exige y el que hace observable
    el orden.
    """
    rng = np.random.default_rng(semilla)
    ui = Ui()
    paso = 60.0
    columnas = 16
    for i in range(WIDGETS):
        fila, col = divmod(i, columnas)
        ui.add(
            Widget(
                x=col * paso,
                y=fila * paso,
                ancho=paso * 2.5,  # 2,5 pasos: cada punto cae en varios
                alto=paso * 2.5,
                z=float(rng.integers(0, 8)),
                comando=f"cmd{i}",
                etiqueta=f"w{i}",
            )
        )
    return ui


def _banco_disjunto() -> Ui:
    """El control: los mismos 200 widgets **sin tocarse**."""
    ui = Ui()
    paso = 60.0
    columnas = 16
    for i in range(WIDGETS):
        fila, col = divmod(i, columnas)
        ui.add(
            Widget(
                x=col * paso,
                y=fila * paso,
                ancho=paso - 4.0,
                alto=paso - 4.0,
                z=float(i % 8),
                comando=f"cmd{i}",
            )
        )
    return ui


def _puntos(ui: Ui, n: int, semilla: int = 5) -> np.ndarray:
    """Puntos que caen **dentro de algún widget**: un clic al aire no prueba
    nada sobre el reparto de comandos."""
    rng = np.random.default_rng(semilla)
    salida = []
    while len(salida) < n:
        x = float(rng.uniform(0, ANCHO))
        y = float(rng.uniform(0, ALTO))
        if ui.hit(x, y) != NADA:
            salida.append((x, y))
    return np.array(salida, dtype=np.float32)


def _referencia(ui: Ui, x: float, y: float) -> int:
    """El ganador, calculado a mano y sin numpy. **Es la referencia.**

    Recorre la lista en orden de registro y se queda con el de z máximo,
    prefiriendo el último en caso de empate. Si el hit-test se comparase contra
    otra pasada de sí mismo, el criterio no comprobaría nada — la trampa que la
    Fase 8 pagó dos veces.
    """
    ganador = NADA
    mejor = None
    for i, w in enumerate(ui.widgets):
        if w.activo and w.contiene(x, y) and (mejor is None or w.z >= mejor):
            mejor, ganador = w.z, i
    return ganador


class TestCriterioC3:
    def test_a_doscientos_clics_ejecutan_su_propio_comando(self) -> None:
        """Cláusulas (a) y (b) sobre el banco con solapes."""
        ui = _banco_con_solapes()
        puntos = _puntos(ui, CLICS)
        ejecutados: list[str] = []
        despacho = {w.comando: (lambda c=w.comando: ejecutados.append(c)) for w in ui.widgets}

        errores = 0
        for x, y in puntos:
            esperado = _referencia(ui, float(x), float(y))
            antes = len(ejecutados)
            comando = ui.click(float(x), float(y), despacho)
            if comando != ui.widgets[esperado].comando or len(ejecutados) != antes + 1:
                errores += 1
        assert len(puntos) >= 200
        assert errores == 0, f"{errores} de {len(puntos)} clics ejecutaron otro comando o ninguno"

    def test_b_el_solape_respeta_el_z_declarado(self) -> None:
        """Dos widgets superpuestos: gana el de mayor z, no el último ni el
        primero. Y a igual z gana el registrado más tarde, que es el convenio
        declarado y va con su propio caso."""
        ui = Ui(
            [
                Widget(x=0, y=0, ancho=100, alto=100, z=5.0, comando="alto"),
                Widget(x=10, y=10, ancho=50, alto=50, z=1.0, comando="bajo"),
            ]
        )
        assert ui.click(20, 20) == "alto", "el registrado después ganó pese a tener menos z"

        empate = Ui(
            [
                Widget(x=0, y=0, ancho=100, alto=100, z=2.0, comando="primero"),
                Widget(x=10, y=10, ancho=50, alto=50, z=2.0, comando="segundo"),
            ]
        )
        assert empate.click(20, 20) == "segundo", "a igual z debe ganar el registrado más tarde"

    def test_sabotaje_invertir_el_orden_de_resolucion(self) -> None:
        """**El sabotaje del criterio**, y su control.

        Resolver el empate por el primero en vez de por el último, y quedarse
        con el z mínimo en vez del máximo: sobre el banco **con solapes** falla
        de largo; sobre el banco **disjunto** no falla ni una vez, que es
        exactamente por lo que el diseño exige solapes.
        """

        def resolver_invertido(ui: Ui, x: float, y: float) -> int:
            dentro = [i for i, w in enumerate(ui.widgets) if w.activo and w.contiene(x, y)]
            if not dentro:
                return NADA
            # z MÍNIMO y primer registrado: el orden dado la vuelta.
            return min(dentro, key=lambda i: (ui.widgets[i].z, i))

        con_solapes = _banco_con_solapes()
        puntos = _puntos(con_solapes, CLICS)
        malos = sum(
            resolver_invertido(con_solapes, float(x), float(y))
            != con_solapes.hit(float(x), float(y))
            for x, y in puntos
        )
        assert malos > CLICS // 4, (
            f"el sabotaje solo cambia {malos} de {CLICS} resoluciones con solapes"
        )

        disjunto = _banco_disjunto()
        puntos_d = _puntos(disjunto, CLICS, semilla=9)
        malos_d = sum(
            resolver_invertido(disjunto, float(x), float(y)) != disjunto.hit(float(x), float(y))
            for x, y in puntos_d
        )
        assert malos_d == 0, (
            f"el sabotaje se nota {malos_d} veces en un banco disjunto: entonces el "
            f"banco no demuestra que hagan falta solapes"
        )

    def test_c_coste_publicado_con_inversion_de_orden(self) -> None:
        """Cláusula (c): vectorizado contra bucle, pareado y con inversión.

        El brazo «bucle» no es un hombre de paja: es la implementación obvia, y
        el número existe para justificar por qué el hit-test vive en numpy.
        """
        ui = _banco_con_solapes()
        puntos = _puntos(ui, CLICS)
        t_vec: list[float] = []
        t_bucle: list[float] = []
        for ronda in range(RONDAS):
            orden = ("vec", "bucle") if ronda % 2 == 0 else ("bucle", "vec")
            for cual in orden:
                if cual == "vec":
                    t0 = time.perf_counter()
                    ui.hit_many(puntos)
                    t_vec.append((time.perf_counter() - t0) * 1e3)
                else:
                    t0 = time.perf_counter()
                    for x, y in puntos:
                        ui.hit(float(x), float(y))
                    t_bucle.append((time.perf_counter() - t0) * 1e3)

        p50_vec = float(np.median(t_vec))
        p50_bucle = float(np.median(t_bucle))
        por_clic_us = p50_vec / len(puntos) * 1e3
        print(
            f"\nhit-test de {WIDGETS} widgets con solapes, {len(puntos)} clics: "
            f"vectorizado p50 {p50_vec:.4f} ms ({por_clic_us:.3f} µs/clic) · "
            f"bucle p50 {p50_bucle:.4f} ms · cociente {p50_vec / p50_bucle:.4f} · "
            f"{RONDAS} rondas (par, con inversión de orden)"
        )
        assert len(t_vec) == len(t_bucle) == RONDAS
        assert np.array_equal(
            ui.hit_many(puntos), np.array([ui.hit(float(x), float(y)) for x, y in puntos])
        ), "las dos rutas no coinciden: el número compararía dos cosas distintas"


class TestResolucion:
    def test_un_clic_al_aire_no_ejecuta_nada(self) -> None:
        ui = _banco_disjunto()
        assert ui.click(ANCHO + 100, ALTO + 100) == ""

    def test_un_widget_inactivo_no_recibe(self) -> None:
        """Y el de debajo sí: desactivar no es hacer un agujero."""
        ui = Ui(
            [
                Widget(x=0, y=0, ancho=100, alto=100, z=0.0, comando="fondo"),
                Widget(x=0, y=0, ancho=100, alto=100, z=9.0, comando="tapa", activo=False),
            ]
        )
        assert ui.click(50, 50) == "fondo"

    def test_un_comando_sin_quien_lo_atienda_lanza(self) -> None:
        """Un botón que no hace nada es indistinguible de un botón mal
        colocado, y el segundo se busca durante horas."""
        ui = Ui([Widget(x=0, y=0, ancho=10, alto=10, comando="inexistente")])
        with pytest.raises(KeyError, match="inexistente"):
            ui.click(5, 5, {})

    def test_un_widget_degenerado_se_rechaza_al_construirlo(self) -> None:
        with pytest.raises(ValueError, match="tamaño"):
            Widget(x=0, y=0, ancho=0, alto=10)

    def test_los_bordes_no_se_solapan_consigo_mismos(self) -> None:
        """Intervalo semiabierto `[x, x+ancho)`: dos widgets pegados no
        comparten la columna de píxeles del borde."""
        # Los z son DISTINTOS a propósito. Con z iguales gana el registrado más
        # tarde, o sea `der`, que es la misma respuesta que da un `<=` roto: la
        # mutación del intervalo semiabierto pasaba el banco entero. Con `izq`
        # por encima, el borde exacto solo cae en `der` si la comparación es
        # estricta (hallazgo 14 de la revisión).
        ui = Ui(
            [
                Widget(x=0, y=0, ancho=10, alto=10, z=9.0, comando="izq"),
                Widget(x=10, y=0, ancho=10, alto=10, z=0.0, comando="der"),
            ]
        )
        assert ui.click(9.999, 5) == "izq"
        assert ui.click(10.0, 5) == "der"

    def test_hit_y_hit_many_resuelven_igual_en_float64(self) -> None:
        """Las dos rutas son la misma resolución, y el tipo no puede cambiarla.

        Medido antes del arreglo: **59,77 %** de discrepancia con `np.float64` y
        0,00 % con `float` de Python — el único tipo que el banco pasaba
        (hallazgo 11). El caso mínimo es un widget en x=0,1: `hit` decía NADA y
        `hit_many` decía 0.
        """
        ui = Ui([Widget(x=0.1, y=0.0, ancho=10.0, alto=10.0, comando="uno")])
        assert ui.hit(np.float64(0.1), np.float64(0.5)) == 0
        assert int(ui.hit_many([[0.1, 0.5]])[0]) == 0

        rng = np.random.default_rng(5)
        puntos = rng.uniform(-1.0, 12.0, (2000, 2)).astype(np.float64)
        uno = np.array([ui.hit(float(px), float(py)) for px, py in puntos])
        lote = ui.hit_many(puntos)
        assert np.array_equal(uno, lote), (
            f"{int(np.count_nonzero(uno != lote))} de {len(puntos)} puntos se "
            f"resuelven distinto según por qué API entren"
        )

    def test_un_widget_con_z_no_finito_se_rechaza(self) -> None:
        """Un `z` NaN se llevaba **todos** los clics, en los dos órdenes de
        registro probados, sin lanzar nada (hallazgo 18)."""
        with pytest.raises(ValueError, match="z"):
            Widget(x=0, y=0, ancho=10, alto=10, z=float("nan"))
        with pytest.raises(ValueError, match="z"):
            Widget(x=0, y=0, ancho=10, alto=10, z=float("inf"))


class TestDibujo:
    """La mitad visible: el mismo orden que resuelve es el que pinta.

    Los marcadores van **por método** y no por clase: agrupar por clase dejaba
    fuera del CI por omisión un test que no necesita adaptador ninguno, y eso no
    era una decisión declarada sino un efecto colateral (hallazgo 23).
    """

    def test_se_dibuja_en_orden_de_z_creciente(self) -> None:
        from engine.ui.feature import dibujar

        class _OverlayFalso:
            def __init__(self) -> None:
                self.rects: list[tuple] = []

            def panel_rect(self, x, y, ancho, alto) -> None:
                self.rects.append((x, y, ancho, alto))

            def label(self, x, y, texto) -> None:
                pass

        ui = Ui(
            [
                Widget(x=0, y=0, ancho=10, alto=10, z=5.0, comando="a"),
                Widget(x=1, y=1, ancho=10, alto=10, z=1.0, comando="b"),
            ]
        )
        overlay = _OverlayFalso()
        assert dibujar(ui, overlay) == 2
        # El de z menor se pinta primero, así que el de z mayor queda encima:
        # la misma ordenación que decide el clic.
        assert overlay.rects[0][0] == 1.0
        assert overlay.rects[1][0] == 0.0

    @pytest.mark.window
    @pytest.mark.gpu
    def test_el_overlay_real_acepta_lo_que_la_ui_le_pide(self) -> None:
        """Contra el `TextOverlayFeature` de verdad, no contra un doble: un
        doble solo demuestra que la UI llama a los métodos que el doble tiene."""
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.render import TextOverlayFeature
        from engine.runtime import Engine
        from engine.ui.feature import dibujar

        engine = Engine(
            EngineConfig(app_name="ui-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="ui-test", width=320, height=240),
            headless=False,
        )
        try:
            overlay = TextOverlayFeature(engine.gfx, ancho=320, alto=240, px_em=16)
            engine.add_feature(overlay)
            engine.start(scene=lambda w: None)
            ui = Ui(
                [
                    Widget(x=10, y=10, ancho=120, alto=40, z=0.0, comando="uno", etiqueta="UNO"),
                    Widget(x=60, y=30, ancho=120, alto=40, z=1.0, comando="dos", etiqueta="DOS"),
                ]
            )
            overlay.limpiar()
            assert dibujar(ui, overlay) == 2
            stats = engine.step(1 / 60, tick=True)
            assert stats.draws > 0
        finally:
            engine.close()
