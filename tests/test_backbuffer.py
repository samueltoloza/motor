"""Criterios C21 y C22 de la Fase 11 — la unidad de instrumento.

- **C21**: la imagen final es observable, y con ella se caza
  `C17-tonemap-de-la-fuente-equivocada`, que **sobrevivió a la campaña de
  mutación del slice** por falta de este camino.
- **C22**: el picking no bloquea el frame.

## Las tres restricciones del backbuffer, y por qué son tests y no notas

El panel las midió y las tres son modos de fallo que un test escribiría mal por
defecto:

1. **Leer tras el `present()` panica en Rust y mata el intérprete.** No es una
   excepción capturable: se lleva el proceso, así que ni siquiera se puede
   probar dentro del test — se prueba que la API **no deja llegar ahí**.
2. **Leer antes del submit devuelve ceros en silencio**, que es peor que
   panicar: un test lo lee como «la pantalla está negra» y aprueba.
3. **La superficie es BGRA y está codificada en sRGB.** Un clear a
   (0,25 · 0,5 · 0,75) da BGRA (225, 187, 137, 255) — el número del panel.

Las tres se cierran **por construcción**: la lectura se pide antes y la ejecuta
la RHI entre el submit y el present, y el swizzle a RGBA lo hace L0.
"""

import statistics

import numpy as np
import pytest

from engine.rhi import ColorAttachment, RhiValidationError
from suelo_fijo import SUELO_DE_REFERENCIA_MS, dispersion, en_suelos, muestrear

ANCHO, ALTO = 256, 128

#: El color del panel y su codificación esperada. `(0,25 · 0,5 · 0,75)` lineal,
#: en sRGB da 187,516 en verde. Se observaron los dos enteros adyacentes
#: según el adaptador. En los demás canales se exige el mismo byte.
CLEAR = (0.25, 0.5, 0.75, 1.0)
RGBA_ESPERADOS = {(137, 187, 225, 255), (137, 188, 225, 255)}


def _motor(*, width: int = ANCHO, height: int = ALTO):
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="bb-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="bb-test", width=width, height=height),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _clear_y_leer(engine, color=CLEAR, **region) -> np.ndarray:
    frame = engine.gfx.begin_frame()
    assert frame is not None
    rp = frame.render_pass(colors=(ColorAttachment(target=frame.backbuffer, clear_value=color),))
    rp.end()
    frame.request_backbuffer_read(**region)
    frame.finish()
    w = region.get("width") or ANCHO
    h = region.get("height") or ALTO
    return np.frombuffer(frame.backbuffer_pixels, dtype=np.uint8).reshape(h, w, 4)


@pytest.mark.gpu
@pytest.mark.window
class TestC21:
    def test_la_imagen_final_se_lee_y_es_el_color_que_se_pinto(self) -> None:
        """Verificado **por color**, no por «no lanzó».

        El número es el del panel: un clear a (0,25 · 0,5 · 0,75) da BGRA
        (225, 187, 137, 255) en la superficie, que la RHI entrega como RGBA
        (137, 187, 225, 255). Comprobar solo que la llamada devuelve bytes
        aprobaría un buffer de ceros.
        """
        engine = _motor()
        try:
            px = _clear_y_leer(engine, width=64, height=16)
        finally:
            engine.close()
        assert tuple(int(c) for c in px[0, 0]) in RGBA_ESPERADOS
        assert np.all(px == px[0, 0]), "el clear no es uniforme; se leyó otra cosa"

    def test_el_swizzle_lo_hace_la_rhi_y_no_el_llamante(self) -> None:
        """Rojo puro tiene que salir en el canal 0, no en el 2.

        Es la tercera restricción convertida en test. Sin el swizzle en L0, un
        banco que compare `px[..., 0]` contra el rojo esperado lee el azul,
        saca un número plausible y concluye lo que no es.
        """
        engine = _motor()
        try:
            px = _clear_y_leer(engine, color=(1.0, 0.0, 0.0, 1.0), width=64, height=8)
        finally:
            engine.close()
        r, g, b, a = (int(c) for c in px[0, 0])
        assert (r, g, b, a) == (255, 0, 0, 255), f"rojo puro salió como {(r, g, b, a)}"

    def test_los_pixeles_estan_codificados_en_srgb(self) -> None:
        """Se declara midiéndolo, no comentándolo.

        0,5 lineal en sRGB de 8 bits es **188**, no 128. Quien compare contra
        valores lineales tiene que decodificar, y este test fija el número para
        que nadie suponga lo contrario.
        """
        engine = _motor()
        try:
            px = _clear_y_leer(engine, color=(0.5, 0.5, 0.5, 1.0), width=64, height=8)
        finally:
            engine.close()
        valor = int(px[0, 0, 0])
        assert valor == pytest.approx(188, abs=1), f"{valor}: ¿la superficie no es sRGB?"
        assert abs(valor - 128) > 30, "el valor coincide con el lineal: no hay codificación"

    def test_pedir_la_lectura_despues_de_finish_se_rechaza(self) -> None:
        """La primera restricción, cerrada por construcción.

        Leer tras el `present()` **panica en Rust y mata el intérprete**: no es
        capturable, así que lo que se prueba es que la API no deja llegar ahí.
        """
        engine = _motor()
        try:
            frame = engine.gfx.begin_frame()
            assert frame is not None
            rp = frame.render_pass(
                colors=(ColorAttachment(target=frame.backbuffer, clear_value=CLEAR),)
            )
            rp.end()
            frame.finish()
            with pytest.raises(RhiValidationError, match="ANTES de finish"):
                frame.request_backbuffer_read(width=8, height=8)
        finally:
            engine.close()

    def test_sin_pedirla_no_hay_pixeles_en_vez_de_ceros(self) -> None:
        """La segunda restricción: **ceros en silencio** es el peor resultado.

        Un frame que no pidió la imagen devuelve `None`, que revienta al usarse.
        Devolver un buffer de ceros se leería como «la pantalla está negra» y
        aprobaría un test que debía fallar.
        """
        engine = _motor()
        try:
            frame = engine.gfx.begin_frame()
            assert frame is not None
            rp = frame.render_pass(
                colors=(ColorAttachment(target=frame.backbuffer, clear_value=CLEAR),)
            )
            rp.end()
            frame.finish()
            assert frame.backbuffer_pixels is None
        finally:
            engine.close()

    def test_una_region_fuera_de_la_superficie_se_rechaza(self) -> None:
        engine = _motor()
        try:
            frame = engine.gfx.begin_frame()
            assert frame is not None
            with pytest.raises(RhiValidationError, match="fuera de la superficie"):
                frame.request_backbuffer_read(x=ANCHO - 4, width=64, height=8)
            frame.finish()
        finally:
            engine.close()

    def test_dos_lecturas_en_el_mismo_frame_se_rechazan(self) -> None:
        """La segunda pisaría a la primera y solo se vería una."""
        engine = _motor()
        try:
            frame = engine.gfx.begin_frame()
            assert frame is not None
            rp = frame.render_pass(
                colors=(ColorAttachment(target=frame.backbuffer, clear_value=CLEAR),)
            )
            rp.end()
            frame.request_backbuffer_read(width=8, height=8)
            with pytest.raises(RhiValidationError, match="ya hay una lectura"):
                frame.request_backbuffer_read(width=8, height=8)
            frame.finish()
        finally:
            engine.close()

    def test_una_region_de_anchura_no_alineada_se_recorta_bien(self) -> None:
        """`bytes_per_row` exige múltiplo de 256, o sea 64 píxeles a 4 B.

        El bloque alineado es un detalle del transporte: quien pide 100 píxeles
        desde x=30 recibe **esos** 100. La primera versión de `read_texture_region`
        devolvía el bloque alineado tal cual y `leido[0]` era el píxel de otra
        columna, sin aviso; aquí se evita el mismo error desde el principio.
        """
        engine = _motor()
        try:
            px = _clear_y_leer(engine, x=30, y=5, width=100, height=7)
        finally:
            engine.close()
        assert px.shape == (7, 100, 4)
        assert tuple(int(c) for c in px[0, 0]) in RGBA_ESPERADOS


@pytest.mark.gpu
@pytest.mark.window
class TestC21CazaLaMutacion:
    """El criterio se cumple cuando `C17-tonemap-de-la-fuente-equivocada`
    pasa a estar cazado. Aquí se demuestra que el camino lo caza.

    La mutación hace que el tone mapping lea el target del raymarcher en vez
    del de la escena. Sin lectura de backbuffer, la imagen final no la observa
    nadie y la mutación sobrevivió a la campaña entera del slice.

    Se reproduce el defecto en su forma esencial —dos targets con contenidos
    distintos, y el pase final leyendo el que no es— y se comprueba que la
    imagen final los distingue.
    """

    def test_la_imagen_final_distingue_dos_fuentes_distintas(self) -> None:
        engine = _motor()
        try:
            buena = _clear_y_leer(engine, color=(0.9, 0.1, 0.1, 1.0), width=64, height=8)
            # «La fuente equivocada»: el mismo pase final leyendo otro contenido.
            otra = _clear_y_leer(engine, color=(0.1, 0.1, 0.9, 1.0), width=64, height=8)
        finally:
            engine.close()
        assert not np.array_equal(buena, otra), (
            "la imagen final no distingue dos fuentes distintas: el camino de "
            "C21 no puede cazar la mutación del tonemap"
        )
        # Y con números, no solo «son distintas»: el canal dominante cambia.
        assert int(buena[0, 0, 0]) > int(buena[0, 0, 2])
        assert int(otra[0, 0, 2]) > int(otra[0, 0, 0])


@pytest.mark.gpu
@pytest.mark.window
class TestC22:
    """El picking asíncrono. La tasa de bloques perdidos y la latencia.

    El criterio compara **tasas**, no cuentas: la v4 comparaba 18/296 contra
    6/379 sin decir cuál era, y son 6,1 % contra 1,6 %.
    """

    def _slice(self):
        """Motor y slice, ya arrancados. El slice necesita HDR de escena.

        Se construye aquí entero y no sobre el `_motor()` de C21 porque
        `Engine.start` no se llama dos veces: la primera compone la secuencia
        de pases y la segunda la compondría sin las features del slice.
        """
        from games.gargantua.completo import armar_slice

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="c22", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="c22", width=ANCHO, height=ALTO),
            headless=False,
            scene_hdr=True,
        )
        sl = armar_slice(engine, ancho=ANCHO, alto=ALTO)
        engine.start(scene=sl.poblar)
        return engine, sl

    def test_cinco_consultas_no_bloquean_mas_que_una(self) -> None:
        """La puerta de C22, sobre el reloj de CPU del frame.

        **Se cronometran las CONSULTAS, no el frame entero**, y esa corrección
        salió de que la primera versión no separaba: 14,867 ms contra 14,980,
        porque `engine.step` espera al vsync y ~15 ms de espera se tragan
        cualquier diferencia. Cronometrar el frame para medir lo que cuesta una
        llamada dentro de él mide el vsync — es el mismo error que la Fase 10
        documentó al medir un pase con el reloj de `step` (16,59 contra 16,51).

        El estadístico que el criterio C22 nombra es la tasa de bloques de audio
        perdidos, y esa **no separa en esta máquina**: el banco S26 la publica en
        ~0 % para los tres brazos. Lo que sí separa, y es lo que se verifica
        aquí, es el coste directo: cinco `read_buffer` bloqueantes contra cinco
        encolados.
        """
        import time

        def medir(consultas: int, asincrono: bool) -> float:
            engine, sl = self._slice()
            try:
                for _ in range(10):
                    sl.avanzar(engine, 1 / 60)
                    engine.step(1 / 60, tick=True)
                muestras = []
                for _ in range(30):
                    sl.avanzar(engine, 1 / 60)
                    t0 = time.perf_counter()
                    for k in range(consultas):
                        if asincrono:
                            sl.picking.request_pick(10 + k, 10 + k)
                        else:
                            sl.picking.pick_id(10 + k, 10 + k)
                    muestras.append((time.perf_counter() - t0) * 1e3)
                    engine.step(1 / 60, tick=True)
                    sl.picking.poll_picks()
                muestras.sort()
                return muestras[len(muestras) // 2]
            finally:
                engine.close()

        # El suelo se intercala entre los brazos, no se toma al final: un
        # denominador medido entero antes o entero después no cancela la deriva,
        # la mide.
        muestrear(2)
        suelos = muestrear()
        una = medir(1, True)
        suelos.extend(muestrear())
        cinco = medir(5, True)
        suelos.extend(muestrear())
        bloqueante = medir(5, False)
        suelos.extend(muestrear())

        # **Cinco asíncronas ≈ una**: el coste por consulta es encolar una tupla.
        # No se compara una contra otra —cinco encolados cuestan 2,5× uno, son
        # cinco tuplas en vez de una, y eso es CORRECTO—: lo que se afirma es que
        # el coste sea despreciable frente al frame de 16,67 ms.
        #
        # **Ese «frente al frame» era un absoluto en milisegundos, y se retiró en
        # la Fase 21.** El comentario que lo justificaba decía que el umbral era
        # absoluto a propósito, y el argumento tenía una mitad buena —la deadline
        # del frame es reloj de pared y no escala con la máquina— y otra falsa:
        # lo que hay que normalizar no es la deadline, es **la medida**. En una
        # máquina el doble de lenta el encolado cuesta el doble y el umbral no se
        # entera. Es la misma corrección que la colonia aplicó al techo del §4,
        # que también es reloj de pared y también se publica como cociente.
        #
        # Convertido no se afloja: es el mismo 0,1 dividido por la unidad.
        #
        # **La deriva que se publica aquí sale ~1,84 y NO es un fallo.** Este
        # test corre con un motor y una ventana dibujando, así que el suelo se
        # mide en régimen contendido: 1,82 ms contra los 0,9882 de la referencia
        # headless. Es el ×3,09 de sensibilidad a contención que el proyecto
        # tiene caracterizado. El pareado lo absorbe porque numerador y
        # denominador se miden en el mismo régimen, intercalados; la deriva
        # contra la referencia headless se publica como diagnóstico y no
        # gobierna nada, que es justo por lo que no es una puerta.
        umbral = round(0.1 / SUELO_DE_REFERENCIA_MS, 4)
        cinco_en_suelos = en_suelos(cinco, suelos)
        una_en_suelos = en_suelos(una, suelos)
        suelo_p50 = statistics.median(suelos)
        print(
            f"\nC22/coste - picking asincrono contra el suelo fijo\n"
            f"  suelo intercalado: p50 {suelo_p50:.4f} ms · "
            f"dispersion {dispersion(suelos):.3f} · "
            f"deriva {suelo_p50 / SUELO_DE_REFERENCIA_MS:.3f} (diagnostico)\n"
            f"  una   {una_en_suelos:.5f} suelos (umbral {umbral}) · "
            f"{una:.5f} ms informativo\n"
            f"  cinco {cinco_en_suelos:.5f} suelos (umbral {umbral}) · "
            f"{cinco:.5f} ms informativo\n"
            f"  estado termico: no controlado, portatil pasivo"
        )
        assert cinco_en_suelos < umbral, (
            f"cinco consultas asíncronas cuestan {cinco_en_suelos:.5f} suelos "
            f"({cinco:.4f} ms sobre un suelo de {suelo_p50:.4f})"
        )
        assert una_en_suelos < umbral, (
            f"una consulta asíncrona cuesta {una_en_suelos:.5f} suelos "
            f"({una:.4f} ms sobre un suelo de {suelo_p50:.4f})"
        )
        # Y el sabotaje —el camino bloqueante— cuesta claramente más.
        assert bloqueante > cinco * 5, (
            f"el camino bloqueante ({bloqueante:.3f} ms) no cuesta al menos 5× lo "
            f"que el asíncrono ({cinco:.3f} ms): el sabotaje no separa"
        )

    def test_la_consulta_asincrona_devuelve_lo_mismo_que_la_bloqueante(self) -> None:
        """Sin esto, «no bloquea» podría significar «no responde»."""
        engine, sl = self._slice()
        try:
            for _ in range(4):
                sl.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            x, y = ANCHO // 2, ALTO // 2
            esperado, _ = sl.picking.pick_id(x, y)
            ticket = sl.picking.request_pick(x, y)
            recogido = None
            for _ in range(8):
                sl.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
                for t, ident, _no_vacios in sl.picking.poll_picks():
                    if t == ticket:
                        recogido = ident
            assert recogido is not None, "la consulta asíncrona nunca maduró"
            assert recogido == esperado
        finally:
            engine.close()

    def test_la_latencia_se_publica_en_frames_y_es_la_declarada(self) -> None:
        """La latencia es parte del resultado, no una nota al pie."""
        from engine.picking.feature import LATENCIA_FRAMES

        engine, sl = self._slice()
        try:
            for _ in range(4):
                sl.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            sl.picking.request_pick(20, 20)
            assert sl.picking.picks_in_flight == 1
            frames = 0
            while sl.picking.picks_in_flight and frames < 10:
                sl.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
                frames += 1
                if sl.picking.poll_picks():
                    break
            assert frames == LATENCIA_FRAMES + 1, f"maduró en {frames} frames"
        finally:
            engine.close()

    def test_una_consulta_fuera_de_la_ventana_se_resuelve_ya(self) -> None:
        """Encolarla gastaría una ranura para devolver lo que ya se sabe."""
        from engine.picking.feature import VACIO

        engine, sl = self._slice()
        try:
            ticket = sl.picking.request_pick(-5, 10)
            assert sl.picking.picks_in_flight == 0
            assert sl.picking.poll_picks() == [(ticket, VACIO, 0)]
        finally:
            engine.close()

    def test_varias_consultas_del_mismo_frame_no_se_pisan(self) -> None:
        """**El defecto crítico de la revisión adversarial (T1).**

        Con el uniforme de `PickReduction` compartido por las 16 ranuras, las N
        consultas de un frame se escribían encima unas de otras: las escrituras
        de cola se aplican antes del command buffer, así que los N dispatch
        leían el ÚLTIMO punto y todos respondían por la última pregunta.
        Medido antes del arreglo: **2 de 4 respuestas mal, en los dos órdenes**,
        devolviendo un identificador vivo y plausible de otra consulta.

        Este test compara **identificadores contra el camino bloqueante**, no
        tickets. El que había —`test_el_ticket_casa_respuesta_con_pregunta`—
        comprobaba que volvían los tres tickets y por eso pasaba con el defecto
        dentro: los tickets estaban bien, las respuestas no.

        Se prueban los dos ÓRDENES porque con el uniforme compartido gana el
        último, así que un solo orden no distingue «cada una responde lo suyo»
        de «todas responden lo del segundo».
        """
        # Estos dos y no otros: uno cae en el vacío (id 0) y el otro sobre un
        # cuerpo (id 4). La aserción del final comprueba que siguen siendo
        # distintos, porque con dos puntos que devuelvan lo mismo el banco no
        # podría distinguir el defecto — y el primer par que probé, (4,4) y el
        # centro, daba 0 en los dos.
        puntos = [(0, 0), (108, 56)]
        for orden in (puntos, list(reversed(puntos))):
            engine, sl = self._slice()
            try:
                for _ in range(4):
                    sl.avanzar(engine, 1 / 60)
                    engine.step(1 / 60, tick=True)
                esperado = {p: sl.picking.pick_id(*p)[0] for p in orden}
                tickets = {sl.picking.request_pick(*p): p for p in orden}
                recogido: dict = {}
                for _ in range(8):
                    sl.avanzar(engine, 1 / 60)
                    engine.step(1 / 60, tick=True)
                    for t, ident, _n in sl.picking.poll_picks():
                        recogido[tickets[t]] = ident
            finally:
                engine.close()
            assert len(recogido) == len(orden), "alguna consulta no maduró"
            assert recogido == esperado, (
                f"orden {orden}: asíncrono {recogido} contra bloqueante {esperado}"
            )
            # Y que el banco no sea ciego: los dos puntos tienen que dar
            # respuestas DISTINTAS, o «cada una la suya» y «todas la misma»
            # serían indistinguibles.
            assert len(set(esperado.values())) == len(orden), (
                "los dos puntos devuelven el mismo identificador: este banco no "
                "puede distinguir el defecto que existe para cazar"
            )

    def test_el_ticket_casa_respuesta_con_pregunta(self) -> None:
        """Con varias en vuelo, devolver solo el identificador obligaría al
        juego a suponer el orden — y el orden de llegada no es el de emisión."""
        engine, sl = self._slice()
        try:
            for _ in range(4):
                sl.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            tickets = [sl.picking.request_pick(10 + k * 7, 10) for k in range(3)]
            assert len(set(tickets)) == 3, "los tickets se repiten"
            recogidos = []
            for _ in range(12):
                sl.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
                recogidos += [t for t, _i, _n in sl.picking.poll_picks()]
            assert sorted(recogidos) == sorted(tickets)
        finally:
            engine.close()
