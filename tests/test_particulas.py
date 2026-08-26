"""Criterio C15 de la Fase 11 — partículas GPU-driven.

C15: 100.000 partículas con emisión, integración y dibujo indirecto, y **cero
bytes de readback por frame**, con el contador publicado. Sabotaje: traerse el
recuento a la CPU reproduce el coste del readback y rompe el criterio.

El banco tiene una tensión que hay que declarar: **para comprobar que el sistema
simula de verdad hay que mirar el recuento alguna vez**, y mirarlo es
exactamente lo que el criterio prohíbe hacer por frame. Se resuelve con el mismo
truco que hace honesto al criterio: `alive_reading_gpu()` **suma a
`readback_bytes`**. El test de C15 corre frames sin llamarla y comprueba que el
contador vale cero; los tests de comportamiento la llaman y aceptan que el
contador suba. Un instrumento que se cuenta a sí mismo no puede mentir sobre su
propio coste.
"""

import numpy as np
import pytest

from engine.render.particles import ARGS_BYTES, WORKGROUP, ParticleFeature
from engine.rhi import ColorAttachment, TextureFormat

ANCHO, ALTO = 128, 128
DT = 1.0 / 60.0


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="particulas-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="particulas-test", width=ANCHO, height=ALTO),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _camara_cenital(feature: ParticleFeature) -> None:
    """Ortográfica desde arriba, con los ejes de billboard explícitos."""
    from engine.render import look_to, orthographic

    vista = look_to(
        np.array([0.0, 10.0, 0.0], dtype=np.float32),
        np.array([0.0, -1.0, 0.0], dtype=np.float32),
        np.array([0.0, 0.0, -1.0], dtype=np.float32),
    )
    proj = orthographic(-8.0, 8.0, -8.0, 8.0, 0.01, 40.0)
    feature.set_camera(
        (vista @ proj).astype(np.float32),
        (0.0, 10.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, 0.0, -1.0),
    )


def _target(gfx):
    from engine.render import OffscreenTarget

    return OffscreenTarget(gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA8_UNORM)


def _sistema(engine, **kwargs) -> tuple[ParticleFeature, object]:
    from engine.render.passes import RenderDestination

    target = _target(engine.gfx)
    f = ParticleFeature(engine.gfx, **kwargs)
    f.build(
        None,
        # `depth=None` explícito: el banco dibuja a un target sin profundidad,
        # y el valor por omisión de `RenderDestination` sí la trae. Con la
        # profundidad horneada en el pipeline y ausente en el pase, wgpu rechaza
        # el `set_pipeline` — que es la validación funcionando, no un estorbo.
        RenderDestination(
            color_formats=(TextureFormat.RGBA8_UNORM,), depth=None, width=ANCHO, height=ALTO
        ),
    )
    _camara_cenital(f)
    return f, target


def _frame(engine, f: ParticleFeature, target, *, dt: float = DT):
    """Un frame completo: compute → render. Devuelve (stats, imagen).

    El pase de compute lo abre `extract` desde que la feature es autónoma; este
    banco solo pone el `dt` y dibuja. Abrirlo aquí también daba «label de pass
    duplicado», que es la RHI haciendo su trabajo.
    """
    f.dt = dt
    frame = engine.gfx.begin_frame()
    assert frame is not None
    f.extract(frame)
    rp = frame.render_pass(
        colors=(ColorAttachment(target=target.texture, clear_value=(0.0, 0.0, 0.0, 1.0)),),
        label="particulas",
    )
    f.render(rp)
    rp.end()
    stats = frame.finish()
    # **La lectura de verificacion es del BANCO, no del motor**, y no puede
    # entrar en `readback_bytes` — que es justo el estadistico de C15.
    #
    # Antes daba igual porque el contador solo veia `read_buffer` y esto es un
    # `read_texture`. Desde la Fase 21 tambien cuenta las texturas, y con razon:
    # la enmienda de leer profundidad volvio barato ese camino, y una regresion
    # que leyera por frame dejaba C15 en verde. Pero el precio es que el banco
    # tiene que devolver lo que gasta mirando, o mediria su propio instrumento.
    antes = engine.gfx.readback_bytes
    imagen = target.read()
    engine.gfx.readback_bytes = antes
    return stats, imagen


@pytest.mark.gpu
@pytest.mark.window
class TestC15:
    def test_cien_mil_particulas_sin_un_byte_de_readback(self) -> None:
        """El criterio, tal cual: 100.000, 60 frames, `readback_bytes == 0`."""
        engine = _motor()
        try:
            f, target = _sistema(engine, capacity=100_000, emission_per_second=60_000.0)
            for _ in range(60):
                stats, img = _frame(engine, f, target)
            readback = f.readback_bytes
            pintados = int((img[:, :, 0] > 0.01).sum())
        finally:
            engine.close()
        assert readback == 0, f"{readback} B de readback por frame: C15 suspende"
        assert stats.draws_indirect == 1, "el dibujo tiene que ser indirecto"
        assert stats.dispatches == 2, "reiniciar + simular"
        assert pintados > 0, "60 frames emitiendo y no se pintó una partícula"

    def test_el_sabotaje_de_traer_el_recuento_rompe_el_criterio(self) -> None:
        """Leer el contador por frame es el sabotaje, y se ve en el contador.

        No se afirma aquí que sea *lento* —eso lo mide el banco S24— sino que
        **es visible**. Un sabotaje que el instrumento no distingue del camino
        sano no verifica nada.
        """
        engine = _motor()
        try:
            f, target = _sistema(engine, capacity=4096, emission_per_second=60_000.0)
            for _ in range(10):
                _frame(engine, f, target)
                f.alive_reading_gpu()  # ← el sabotaje
            readback = f.readback_bytes
        finally:
            engine.close()
        assert readback == 10 * ARGS_BYTES
        assert readback > 0, "el sabotaje tiene que ser detectable por el propio contador"


@pytest.mark.gpu
@pytest.mark.window
class TestComportamiento:
    """Que el sistema simule de verdad. Aquí sí se lee el contador."""

    def test_nace_muerto_y_el_primer_frame_no_pinta_de_la_nada(self) -> None:
        """Un pozo que naciera vivo pintaría 100.000 partículas en el origen.

        Se comprueba con emisión CERO: sin emitir, la cuenta de vivas tiene que
        ser 0 en el primer frame y seguirlo estando en el décimo.
        """
        engine = _motor()
        try:
            f, target = _sistema(engine, capacity=4096, emission_per_second=0.0)
            _frame(engine, f, target)
            primero = f.alive_reading_gpu()
            for _ in range(9):
                _frame(engine, f, target)
            decimo = f.alive_reading_gpu()
        finally:
            engine.close()
        assert primero == 0, f"{primero} partículas vivas sin emitir ninguna"
        assert decimo == 0

    def test_emite_lo_que_dice_emitir(self) -> None:
        engine = _motor()
        try:
            # 600/s a 1/60 = 10 por frame. Vida larga para que no muera ninguna.
            f, target = _sistema(
                engine, capacity=4096, emission_per_second=600.0, initial_life=100.0
            )
            _frame(engine, f, target)
            uno = f.alive_reading_gpu()
            for _ in range(4):
                _frame(engine, f, target)
            cinco = f.alive_reading_gpu()
        finally:
            engine.close()
        assert uno == 10, f"un frame a 10/frame dio {uno}"
        assert cinco == 50, f"cinco frames a 10/frame dieron {cinco}"

    def test_mueren_cuando_se_les_acaba_la_vida(self) -> None:
        """Sin muerte, el pozo se llena y el sistema deja de ser un sistema."""
        engine = _motor()
        try:
            f, target = _sistema(
                engine,
                capacity=4096,
                emission_per_second=600.0,
                initial_life=5.0 * DT,  # cinco frames exactos
            )
            for _ in range(5):
                _frame(engine, f, target)
            pico = f.alive_reading_gpu()
            for _ in range(10):
                _frame(engine, f, target)
            meseta = f.alive_reading_gpu()
        finally:
            engine.close()
        assert pico > 0
        # En régimen permanente, vivas ≈ emisión × vida = 10 × 5 = 50. Se acota
        # en vez de fijarse: la vida se descuenta con el dt en float32 y el
        # frame de la muerte puede caer a un lado o a otro del límite.
        assert 30 <= meseta <= 70, f"meseta en {meseta}, se esperaba ~50"

    def test_la_gravedad_las_hace_caer(self) -> None:
        """La integración existe: con gravedad, la nube baja; sin ella, no.

        Es el par que separa «se emitió» de «se simuló». Un sistema que emite y
        no integra pinta lo mismo en el frame 1 y en el 30.
        """
        engine = _motor()
        try:
            f, target = _sistema(
                engine,
                capacity=4096,
                emission_per_second=600.0,
                initial_life=100.0,
                initial_speed=0.0,
                gravity=-20.0,
            )
            for _ in range(30):
                _frame(engine, f, target)
            con = f.alive_reading_gpu()
            pos = np.frombuffer(
                engine.gfx.read_buffer(f._pos, size=4096 * 16), dtype=np.float32
            ).reshape(-1, 4)
        finally:
            engine.close()
        vivas = pos[pos[:, 3] > 0.0]
        assert con > 0 and len(vivas) > 0
        # Con v0 = 0 y g = −20, tras la primera emisión toda partícula está por
        # debajo del origen. La más alta es la recién nacida, en y = 0.
        assert vivas[:, 1].min() < -0.01, f"la más baja está en y={vivas[:, 1].min()}"
        assert vivas[:, 1].max() <= 1e-6

    def test_la_division_del_dispatch_va_con_techo(self) -> None:
        """Una capacidad que NO sea múltiplo del grupo, a propósito.

        Con capacidad múltiplo de 64, la división hacia abajo y la división con
        techo dan lo mismo y el defecto es indetectable — es literalmente el
        agujero que la Fase 10 encontró en el criterio C1 con N = 2²⁰. Aquí la
        capacidad tiene 17 de más para que el último grupo exista.
        """
        cap = 4096 + 17
        engine = _motor()
        try:
            f, target = _sistema(
                engine, capacity=cap, emission_per_second=60_000.0, initial_life=100.0
            )
            # Emitir MÁS que la capacidad de un frame para que el cursor recorra
            # el pozo entero y llegue a las últimas ranuras.
            for _ in range(10):
                _frame(engine, f, target)
            vivas = f.alive_reading_gpu()
        finally:
            engine.close()
        assert vivas == cap, (
            f"{vivas} de {cap}: las últimas {cap - vivas} partículas no se simulan, "
            f"que es exactamente lo que deja una división de dispatch sin techo"
        )


@pytest.mark.gpu
@pytest.mark.window
class TestValidacion:
    def test_una_capacidad_menor_que_un_grupo_se_rechaza(self) -> None:
        engine = _motor()
        try:
            with pytest.raises(ValueError, match="al menos"):
                ParticleFeature(engine.gfx, capacity=WORKGROUP - 1)
        finally:
            engine.close()


@pytest.mark.gpu
@pytest.mark.window
class TestG3:
    """**G3 de la revisión adversarial.** El truncado sin acumulador.

    `int(emission_per_second · dt)` trunca **cada frame**, y como el truncado es
    función del frame y no del tiempo, el error no se compensa nunca: toda tasa
    por debajo de los fps emite CERO para siempre y las de encima pierden caudal.

    El banco no lo veía porque `test_emite_lo_que_dice_emitir` usa 600/s a 1/60,
    que da 10,0 **exacto**: el único régimen en el que el defecto es invisible.
    """

    @pytest.mark.parametrize(
        ("tasa", "dt", "frames", "esperado"),
        [
            (59.0, DT, 60, 59),  # justo por debajo de los fps: emitía 0
            (30.0, DT, 60, 30),  # media partícula por frame: emitía 0
            (100.0, 1.0 / 144.0, 60, 41),  # 0,694/frame a 144 fps: emitía 0
            (1000.0, DT, 60, 1000),  # 16,67/frame: perdía el 4 % del caudal
        ],
    )
    def test_una_tasa_por_debajo_de_los_fps_no_emite_cero(self, tasa, dt, frames, esperado) -> None:
        """Contador leído de la GPU tras 60 frames, contra `tasa · tiempo`.

        Antes del acumulador: 59/s → 0, 30/s → 0, 100/s a 144 fps → 0, 1.000/s →
        960. Y `readback_bytes` valía 0, el draw indirecto salía y la pantalla
        estaba vacía: nada en el motor decía que faltaba nada.
        """
        engine = _motor()
        try:
            f, target = _sistema(
                engine, capacity=4096, emission_per_second=tasa, initial_life=1000.0
            )
            for _ in range(frames):
                _frame(engine, f, target, dt=dt)
            vivas = f.alive_reading_gpu()
        finally:
            engine.close()
        assert vivas == esperado, f"{tasa}/s durante {frames} frames dio {vivas}, no {esperado}"

    def test_el_caudal_no_se_va_en_el_resto_a_la_larga(self) -> None:
        """Mil frames a una tasa fea. El error acumulado tiene que ser < 1.

        Un acumulador que redondeara en vez de acumular pasaría los de arriba y
        suspendería este: el resto de 0,617 por frame son 617 partículas perdidas
        en mil frames, un 62 % del caudal.
        """
        tasa, frames = 37.0, 1000
        engine = _motor()
        try:
            f, target = _sistema(
                engine, capacity=100_000, emission_per_second=tasa, initial_life=1e6
            )
            for _ in range(frames):
                _frame(engine, f, target)
            vivas = f.alive_reading_gpu()
        finally:
            engine.close()
        exacto = tasa * frames * DT
        assert abs(vivas - exacto) < 1.0, f"{vivas} vivas contra {exacto:.3f} exactas"

    def test_el_recorte_por_capacidad_no_acumula_deuda(self) -> None:
        """Sin GPU: el resto se descuenta también cuando la capacidad recorta.

        Guardarse la deuda que no cabe la hace crecer sin techo y luego revienta
        en un frame suelto, que es un defecto peor que el que se arregla.
        """

        class _GfxMudo:
            def write_buffer(self, *a, **k) -> None:
                pass

        f = ParticleFeature.__new__(ParticleFeature)
        f._gfx = _GfxMudo()
        f._capacidad = 100
        f._gotas = 0.0
        f.cursor = 0
        f.emission_per_second = 1_000_000.0
        f.gravity, f.initial_life, f.initial_speed = -9.8, 1.0, 1.0
        f.origin = (0.0, 0.0, 0.0)
        f._uniformes = np.zeros(12, dtype=np.uint32)
        f._sim_ub = None
        for _ in range(100):
            assert f._prepare(DT) == 100
        assert f._gotas < 1.0, f"deuda acumulada de {f._gotas:.1f} partículas que nunca caben"


@pytest.mark.gpu
@pytest.mark.window
class TestX2:
    """**X2.** El contador de C15 contaba llamadas a un método, no readbacks.

    `readback_bytes` se incrementaba dentro de `alive_reading_gpu`, o sea dentro
    del único método que hace la lectura que el criterio prohíbe: solo podía
    detectar su propio camino. Se veía sin mutar nada — el `_frame()` de este
    banco llama a `target.read()` en los 60 frames y el contador seguía a cero.

    Medido con una mutación de tres líneas (un `read_buffer` de los 16 B de ARGS
    en `extract`): **8 passed con `readback_bytes = 0`**, y el coste real era
    +86 %, +61 % y +69 % en tres pares A/B interleavados. Ahora lo cuenta
    `read_buffer` en la RHI, que es por donde sale todo.
    """

    def test_un_readback_que_no_pasa_por_alive_tambien_cuenta(self) -> None:
        """La mutación del refutador, montada como test en vez de a mano."""
        engine = _motor()
        try:
            f, target = _sistema(engine, capacity=4096, emission_per_second=600.0)
            _frame(engine, f, target)
            limpio = f.readback_bytes
            for _ in range(10):
                _frame(engine, f, target)
                # El readback ajeno: nadie llama a `alive_reading_gpu`.
                engine.gfx.read_buffer(f._args, size=ARGS_BYTES)
            sucio = f.readback_bytes
        finally:
            engine.close()
        assert sucio - limpio == 10 * ARGS_BYTES, (
            f"{sucio - limpio} B contados de {10 * ARGS_BYTES} leídos: el contador "
            "sigue midiendo llamadas a un método y no bytes"
        )

    def test_el_camino_limpio_sigue_valiendo_cero(self) -> None:
        """El control, y el que hace útil al de arriba.

        Contar en la RHI podría haber metido en la cuenta el readback del
        arranque —cargar un asset **es** un readback legítimo, y C15 prohíbe el
        de FRAME—. Por eso `readback_bytes` resta lo que el adaptador ya llevaba
        cuando la feature se construyó; sin esa resta, C15 suspendería siempre.
        """
        engine = _motor()
        try:
            f, target = _sistema(engine, capacity=4096, emission_per_second=600.0)
            for _ in range(20):
                _frame(engine, f, target)
            medido = f.readback_bytes
        finally:
            engine.close()
        assert medido == 0, f"{medido} B en 20 frames sin pedir ninguna lectura"
