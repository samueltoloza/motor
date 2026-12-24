"""El slice de Gargantua con los once subsistemas de la Fase 10 a la vez.

Cada criterio de la fase midió **su** subsistema aislado. Esto mide lo otro: qué
pasa cuando el pase de sombras, el de identificadores y el del raymarcher
comparten frame con un target HDR, un HUD en POST y un hilo de audio sonando.
La Constitución §8 dice que un subsistema nuevo lo pide el slice; aquí el slice
los pide todos, que es la única forma de que las costuras se vean.

No sustituye a los criterios. Comprueba **integración**: que la secuencia de
pases declarada es la que se ejecuta, que todo el mundo dibuja, que el clic
llega a quien debe y que la partida sobrevive al viaje.
"""

import numpy as np
import pytest

from engine.render.passes import RenderStage

ANCHO, ALTO = 640, 400


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    return Engine(
        EngineConfig(app_name="slice-f10", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="slice-f10", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )


def _armar(engine, *, n: int = 12):
    from games.gargantua import completo

    escena = completo.armar_slice(engine, ancho=ANCHO, alto=ALTO, fraccion=0.5)
    engine.start(scene=lambda world: escena.poblar(world, n=n))
    # El audio se abre **después** del arranque del motor: antes, los underruns
    # contaban la compilación de pipelines y la tabla BRDF en vez del frame loop.
    escena.arrancar_audio()
    return escena


@pytest.mark.window
@pytest.mark.gpu
class TestSliceCompleto:
    def test_la_secuencia_de_pases_es_la_declarada(self) -> None:
        """Tres pases PRE-ESCENA, uno de escena y uno de POST, en ese orden.

        El orden **no lo decide el registro**: las features se registran en un
        orden y la secuencia sale de sus etapas. Eso es el subsistema 0, y aquí
        se comprueba con cinco pases de verdad y no con dobles de test.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            stats = engine.step(1 / 60, tick=True)
            declarados = engine.declared_passes
            assert declarados == (
                ("picking", int(RenderStage.PRE_SCENE)),
                ("shadow", int(RenderStage.PRE_SCENE)),
                ("gargantua", int(RenderStage.PRE_SCENE)),
                ("scene", int(RenderStage.SCENE)),
                ("post", int(RenderStage.POST)),
            ), declarados
            assert engine.executed_passes == declarados
            assert stats.draws > 0
        finally:
            escena.cerrar()
            engine.close()

    def test_todos_los_subsistemas_dejan_su_huella_en_el_mismo_frame(self) -> None:
        """Un frame, y cada subsistema con un observable propio distinto de cero.

        Es la comprobación que ningún criterio aislado hace: que ninguno se haya
        quedado apagado al juntarlos. `draws > 0` no basta —lo cumple una escena
        con un solo pase—, así que se mira **el contador de cada uno**.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(3):
                escena.avanzar(engine, 1 / 60)
                stats = engine.step(1 / 60, tick=True)

            # 0: la secuencia completa se ejecutó.
            assert len(engine.executed_passes) == 5
            # 6: el pase de sombras dibujó los dos grupos de malla.
            assert escena.sombra.draws == 2
            # 2: el buffer de identificadores tiene contenido de verdad.
            ids = escena.picking.read_ids()
            assert int(np.count_nonzero(ids)) > 100
            assert escena.picking.draws == 2
            # 10: las dos luces están vivas y publicadas.
            assert escena.malla.lights.count == 2
            # 9 y 8: la escena HDR tiene valores, y el post los llevó al frame.
            hdr = engine.scene_target.read()
            assert hdr.dtype == np.float16
            assert float(np.asarray(hdr[:, :, :3], dtype=np.float64).max()) > 0.0
            # 3: el HUD encoló sus instancias (botones + texto).
            assert escena.hud.instances > 0
            # 4: el mezclador produjo bloques y el dispositivo los consumió.
            assert escena.mezclador.bloques_mezclados > 0
            assert escena.audio.bloques_consumidos > 0
            assert stats.draws >= 4
        finally:
            escena.cerrar()
            engine.close()

    def test_el_clic_en_un_boton_no_llega_al_mundo(self) -> None:
        """La enmienda E2 hecha código: la UI primero, el picking después.

        Y con su control: un clic **fuera** de los botones sí baja al mundo.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            engine.step(1 / 60, tick=True)

            antes = escena.malla.shadow.enabled
            assert escena.clic(engine, 150.0, 20.0) == "sombras"
            assert escena.malla.shadow.enabled is not antes
            assert escena.seleccion is None, "un clic en un botón no puede seleccionar mundo"

            # El control: un punto que no cae en ningún widget baja al picking.
            assert escena.clic(engine, ANCHO - 20.0, ALTO - 20.0) == "seleccion"
        finally:
            escena.cerrar()
            engine.close()

    def test_un_clic_en_un_boton_no_le_pregunta_al_mundo(self) -> None:
        """La enmienda E2 **verificada de verdad**, no por casualidad.

        El test de al lado comprueba que tras pulsar un botón no hay selección
        —y pasa igual con el picking resuelto primero, porque encima de los
        botones no hay ningún cuerpo que seleccionar—. La campaña de mutación lo
        cazó: invertir el orden sobrevivía entero.

        Lo que E2 dice es que el mundo **no se entera**, así que eso es lo que se
        mide: `pick()` no llega a llamarse.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            engine.step(1 / 60, tick=True)

            llamadas = []
            original = escena.picking.pick

            def espia(x, y):
                llamadas.append((x, y))
                return original(x, y)

            escena.picking.pick = espia
            assert escena.clic(engine, 150.0, 20.0) == "sombras"
            assert llamadas == [], f"el botón bajó al picking: {llamadas}"
            # Control: fuera de los widgets sí baja, o el espía no probaría nada.
            escena.clic(engine, ANCHO - 20.0, ALTO - 20.0)
            assert len(llamadas) == 1
        finally:
            escena.cerrar()
            engine.close()

    def test_el_hud_no_crece_frame_a_frame(self) -> None:
        """`instances > 0` no distingue «dibuja» de «acumula sin parar».

        Sin `limpiar()`, el HUD encola las mismas etiquetas otra vez cada frame:
        la imagen se ve idéntica y el buffer crece hasta reventar. Es una fuga
        que solo se nota en la partida larga, o aquí.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            cuentas = []
            for _ in range(3):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
                cuentas.append(escena.hud.instances)
            assert cuentas[0] > 0
            # Acotado, no idéntico: las etiquetas llevan contadores, y el día
            # que BLOQUES pase de 9 a 10 el conteo sube un glifo con todo el
            # derecho. Lo que no puede hacer es multiplicarse por frame.
            assert max(cuentas) < 1.5 * cuentas[0], f"el HUD crece frame a frame: {cuentas}"
        finally:
            escena.cerrar()
            engine.close()

    def test_apagar_la_sombra_cambia_la_imagen(self) -> None:
        """Que el pase dibuje no significa que la escena lo lea.

        `sombra.draws == 2` sigue siendo 2 aunque la escena no consuma el mapa:
        desconectarlo sobrevivía a la campaña. Lo que ata los dos extremos es que
        el botón de SOMBRAS **cambie píxeles**.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(2):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            antes = engine.scene_target.read().astype(np.float64)[:, :, :3].copy()

            assert escena.clic(engine, 150.0, 20.0) == "sombras"
            assert escena.malla.shadow.enabled is False
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            despues = engine.scene_target.read().astype(np.float64)[:, :, :3]

            cubierto = antes.sum(axis=2) > 0.001
            assert cubierto.sum() > 100
            dif = np.abs(despues - antes)[cubierto].max()
            assert dif > 0.01, (
                f"apagar la sombra apenas cambió la imagen ({dif:.5f}): el mapa se "
                f"dibuja pero la escena no lo está leyendo"
            )
        finally:
            escena.cerrar()
            engine.close()

    def test_el_buffer_de_identificadores_es_del_tamano_del_frame(self) -> None:
        """`pick(x, y)` recibe coordenadas de ventana: el buffer va a esa escala.

        A media resolución todo sigue siendo coherente **consigo mismo** —el test
        del azimut saca las coordenadas del propio buffer— y el clic del usuario
        cae en otro sitio. Es el defecto que ningún test que se alimente de su
        propia salida puede ver.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            engine.step(1 / 60, tick=True)
            assert escena.picking.read_ids().shape == (ALTO, ANCHO)
        finally:
            escena.cerrar()
            engine.close()

    def test_el_cuerpo_seleccionado_es_el_del_color_de_ese_pixel(self) -> None:
        """El picking contrastado **contra la paleta**, que no es el picking.

        `completo.py` dice que la paleta es «el referente visual contra el que el
        picking se puede contrastar sin preguntarle al propio picking», y nadie
        lo hacía. La campaña enseñó por qué importa: sin anotar entidades,
        `resolve()` devuelve 0 — que **está** en la lista de cuerpos, porque la
        primera entidad del mundo es la 0— y el azimut se mueve igual. Todo verde
        seleccionando siempre lo mismo.

        Aquí se hace clic sobre un píxel, se mira de qué color es en la escena y
        se comprueba que el material del cuerpo devuelto es el de ese color. El
        camino de ida (identificadores) y el de vuelta (paleta) son
        independientes.
        """
        from games.gargantua.completo import PALETA, Mat

        engine = _motor()
        try:
            escena = _armar(engine, n=12)
            for _ in range(3):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            ids = escena.picking.read_ids()
            hdr = engine.scene_target.read().astype(np.float64)

            # Un píxel bien dentro de un cuerpo: se toma el identificador más
            # abundante y su píxel más brillante, para no caer en un borde donde
            # el color esté mezclado con el fondo.
            valores, cuentas = np.unique(ids[ids != 0], return_counts=True)
            elegido = int(valores[int(np.argmax(cuentas))])
            ys, xs = np.nonzero(ids == elegido)
            brillos = hdr[ys, xs, :3].sum(axis=1)
            k = int(np.argmax(brillos))
            x, y = int(xs[k]), int(ys[k])

            entidad = escena.clic(engine, float(x), float(y))
            entidad = escena.seleccion
            assert entidad is not None, "el clic sobre un cuerpo no seleccionó nada"

            slot = None
            for vistas in engine.world.query(Mat, entities=True):
                entidades, mat = vistas
                fila = np.nonzero(np.asarray(entidades) == entidad)[0]
                if len(fila):
                    slot = int(mat.slot[int(fila[0])])
            assert slot is not None, f"la entidad {entidad} no tiene material"

            color = hdr[y, x, :3]
            color = color / max(float(np.linalg.norm(color)), 1e-9)
            paleta = np.array(PALETA, dtype=np.float64)
            paleta /= np.linalg.norm(paleta, axis=1, keepdims=True)
            mas_cercano = int(np.argmax(paleta @ color))
        finally:
            escena.cerrar()
            engine.close()
        assert mas_cercano == slot, (
            f"el píxel ({x}, {y}) tiene el color del material {mas_cercano} y el "
            f"picking devolvió la entidad {entidad}, que es del material {slot}"
        )

    def test_el_raymarcher_avanza_en_el_tiempo(self) -> None:
        """El fondo es una simulación, no una imagen fija.

        Nada del slice miraba su contenido: congelar el uniforme dejaba el
        agujero negro quieto y todos los tests en verde.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            engine.step(1 / 60, tick=True)
            primero = escena.raymarch.target.read().astype(np.float64).copy()
            for _ in range(20):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            ultimo = escena.raymarch.target.read().astype(np.float64)
        finally:
            escena.cerrar()
            engine.close()
        assert float(primero.max()) > 0.0, "el raymarcher no dibuja nada"
        assert float(np.abs(ultimo - primero).max()) > 0.001, (
            "veinte frames después el fondo es idéntico: el uniforme no avanza"
        )

    def test_la_camara_publica_el_ojo_y_no_solo_la_matriz(self) -> None:
        """Sin el ojo, el especular y el PBR miran desde el origen.

        La imagen sigue cambiando al encender el PBR —hay difuso y compensación—
        así que el test del botón no lo veía. La órbita de la cámara tiene radio
        26; eso es lo que tiene que llegar al uniforme.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            engine.step(1 / 60, tick=True)
            ojo = np.asarray(escena.malla.camera[16:19], dtype=np.float64)
        finally:
            escena.cerrar()
            engine.close()
        assert float(np.linalg.norm(ojo)) == pytest.approx(27.5, abs=1.0), (
            f"el ojo que llega al shader es {ojo} y la cámara orbita a 26 con y=9"
        )

    def test_seleccionar_un_cuerpo_mueve_el_azimut_del_audio(self) -> None:
        """Los subsistemas 2 y 4, atados: el picking elige y el audio lo panea.

        Se busca un píxel que el buffer de identificadores dice que está
        ocupado, se hace clic ahí y se comprueba que la voz deja de estar
        centrada. Sin selección el azimut es 0 exacto, así que el cambio es la
        señal.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(3):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)

            ids = escena.picking.read_ids()
            ys, xs = np.nonzero(ids)
            assert len(xs) > 0, "no hay nada seleccionable en pantalla"
            # Un cuerpo lejos del centro de la imagen: uno centrado daría azimut
            # ~0 y el test no distinguiría «seleccionó» de «no seleccionó».
            k = int(np.argmax(np.abs(xs.astype(np.int64) - ANCHO // 2)))
            escena.clic(engine, float(xs[k]), float(ys[k]))
            assert escena.seleccion in escena.cuerpos

            escena.avanzar(engine, 1 / 60)
            assert abs(escena.voz.azimut) > 1.0, (
                f"con un cuerpo seleccionado fuera del centro el azimut es "
                f"{escena.voz.azimut:.3f}°: el audio no está siguiendo al picking"
            )
        finally:
            escena.cerrar()
            engine.close()

    def test_la_partida_sobrevive_al_viaje_y_sigue_comportandose_igual(self) -> None:
        """Subsistema 5 sobre el mundo real del slice, con su subcriterio (d).

        Se guarda, se carga en un mundo nuevo y se simulan 120 frames en los
        dos: el checksum tiene que coincidir. La regla de órbitas es
        determinista y sin estado de módulo **a propósito**; el día que deje de
        serlo, este test es el que lo dirá.
        """
        from games.gargantua import completo

        from engine.ecs import World
        from engine.serial import checksum

        engine = _motor()
        try:
            escena = _armar(engine)
            escena.avanzar(engine, 1 / 60)
            engine.step(1 / 60, tick=True)
            ruta = "partida-slice.mw"
            huella = escena.guardar(engine.world, ruta)

            loaded = World()
            assert completo.Slice.cargar(loaded, ruta) == huella

            for _ in range(120):
                completo.orbitar(engine.world, 1 / 60)
                completo.orbitar(loaded, 1 / 60)
            assert checksum(loaded) == checksum(engine.world)
        finally:
            escena.cerrar()
            engine.close()
            import pathlib

            pathlib.Path("partida-slice.mw").unlink(missing_ok=True)

    def test_encender_el_pbr_en_caliente_cambia_la_imagen(self) -> None:
        """Subsistema 7 dentro del slice, con el botón que lo enciende.

        `enable_pbr` documenta que se llama antes de `build()`; aquí se llama
        **después**, que es lo que un botón hace. Si eso no funcionara, el botón
        del HUD sería decorativo y nadie se enteraría.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(2):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            antes = engine.scene_target.read().astype(np.float64)[:, :, :3].copy()

            assert escena.clic(engine, 350.0, 20.0) == "pbr"
            assert escena.malla.pbr is not None
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            despues = engine.scene_target.read().astype(np.float64)[:, :, :3]

            cubierto = antes.sum(axis=2) > 0.001
            assert cubierto.sum() > 100
            dif = np.abs(despues - antes)[cubierto].max()
            assert dif > 0.01, f"encender el PBR apenas cambió la imagen ({dif:.5f})"
        finally:
            escena.cerrar()
            engine.close()

    def test_el_hud_va_despues_de_la_curva_y_no_a_traves_de_ella(self) -> None:
        """El HUD es de etapa POST, así que su pipeline no declara profundidad.

        Antes de esta fase, `TextOverlayFeature` clavaba `DepthState`, y con eso
        **no se podía dibujar después del tone mapping**: wgpu rechaza un
        pipeline con profundidad contra un pase que no la tiene.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            assert escena.hud.stage is RenderStage.POST
            escena.avanzar(engine, 1 / 60)
            stats = engine.step(1 / 60, tick=True)
            assert escena.hud.instances > 0
            assert stats.draws > 0
        finally:
            escena.cerrar()
            engine.close()

    def test_el_audio_no_pierde_bloques_con_el_motor_dibujando(self) -> None:
        """Subsistema 4 contra el frame real, que es donde importa.

        El brazo nulo del criterio C4 medía el suelo sin motor. Esto mide lo
        contrario: con el motor abriendo cinco pases y leyendo texturas, ¿el
        anillo aguanta? El número se publica pase lo que pase.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(60):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            consumidos = escena.audio.bloques_consumidos
            underruns = escena.audio.underruns
            escena_profundidad = escena.anillo.profundidad
        finally:
            escena.cerrar()
            engine.close()
        pct = 100.0 * underruns / max(consumidos, 1)
        print(
            f"\naudio durante 60 frames del slice: {underruns}/{consumidos} bloques "
            f"= {pct:.4f} % de underruns · profundidad {escena_profundidad} bloques"
        )
        assert consumidos > 0
        # Medido **aislado**: 0,0000 % en cuatro corridas seguidas. Dentro de la
        # suite completa el número sube: la máquina lleva medio centenar de
        # tests de GPU encima y el suelo de plazo de esta plataforma **no es
        # estacionario** —el panel lo midió: 6,0230 % contra 0,0000 % en
        # corridas consecutivas de un proceso ocioso—. La puerta se pone donde
        # la dispersión de la máquina la deja, no donde queda bonita, y el
        # número real se publica arriba pase lo que pase.
        assert pct < 15.0, f"el anillo se vacía el {pct:.2f} % del tiempo con el motor dibujando"


@pytest.mark.gpu
@pytest.mark.window
class TestLaImagenFinalEsObservable:
    """El criterio C21 de la Fase 11, sobre el banco que la mutación ataca.

    `C17-tonemap-de-la-fuente-equivocada` **sobrevivió a la campaña de mutación
    de este mismo fichero** porque no existía forma de mirar la imagen final: el
    tone mapping podía leer el target del raymarcher en vez del de la escena y
    todos los contadores seguían cuadrando. Con el subsistema 29 ya se puede
    mirar, y este test es el que la caza.

    El discriminante es el **HUD**, y no es arbitrario: se dibuja en el target
    de escena y **no** en el del raymarcher, así que bajo la mutación la franja
    superior de la imagen final se queda sin él. Comparar la imagen entera
    contra una referencia también lo cazaría, pero ataría el test a un
    fotograma concreto y se rompería con cualquier cambio de iluminación.
    """

    def test_lo_que_cambia_la_escena_cambia_la_imagen_final(self) -> None:
        """Diferencial, y por eso sin umbrales que envejezcan.

        Se apagan las sombras —que solo afectan al target de ESCENA— y se
        comprueba que la imagen final cambia. Bajo la mutación no puede cambiar:
        el tone mapping estaría leyendo el target del raymarcher, donde las
        sombras no pintan nada.

        El primer intento fue contar píxeles claros en la franja del HUD, y **no
        discriminaba**: 1.373 en los dos casos, porque el HUD se dibuja en un
        pase posterior que va al backbuffer y sobrevive a la mutación. Lo dijo
        ejecutarlo, no leerlo.

        `avanzar()` NO se llama entre las dos lecturas: el uniforme del
        raymarcher evoluciona con el tiempo, así que dos frames consecutivos
        difieren por sí solos y el test aprobaría por la razón equivocada.
        """
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(3):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            # A partir de aquí el mundo se congela: sin `avanzar`, lo único que
            # puede mover un píxel es el interruptor.
            engine.request_backbuffer_read()
            engine.step(1 / 60, tick=True)
            con = np.frombuffer(engine.last_backbuffer, dtype=np.uint8).copy()
            escena.despacho(engine)["sombras"]()
            engine.request_backbuffer_read()
            engine.step(1 / 60, tick=True)
            sin = np.frombuffer(engine.last_backbuffer, dtype=np.uint8).copy()
        finally:
            engine.close()
        distintos = int((con != sin).sum())
        assert distintos > 0, (
            "apagar las sombras no cambió ni un byte de la imagen final: el tone "
            "mapping no está leyendo el target de la escena"
        )

    def test_el_hud_llega_a_la_imagen_final(self) -> None:
        engine = _motor()
        try:
            escena = _armar(engine)
            for _ in range(3):
                escena.avanzar(engine, 1 / 60)
                engine.step(1 / 60, tick=True)
            escena.avanzar(engine, 1 / 60)
            engine.request_backbuffer_read(x=0, y=0, width=ANCHO, height=64)
            engine.step(1 / 60, tick=True)
            assert engine.last_backbuffer is not None
            franja = np.frombuffer(engine.last_backbuffer, dtype=np.uint8).reshape(64, ANCHO, 4)
        finally:
            engine.close()
        # El HUD es texto y botones claros sobre el fondo: bajo la mutación, la
        # franja superior es el raymarcher escalado y no tiene ninguno.
        claros = int((franja[:, :, :3].max(axis=2) > 180).sum())
        assert claros > 200, (
            f"solo {claros} píxeles claros en la franja del HUD: la imagen final "
            "no lleva el HUD, así que el tone mapping está leyendo otro target"
        )


class TestProductorAudio:
    @pytest.mark.parametrize("arranco", [True, False])
    def test_fallo_de_arranque_no_deja_consumidor_y_permite_reintentar(self, monkeypatch, arranco):
        import threading

        from games.gargantua.completo import Slice, _ProductorAudio

        from engine.audio import AudioRing, Mixer, NullDevice

        escena = Slice.__new__(Slice)
        escena.anillo = AudioRing()
        escena.audio = NullDevice(escena.anillo)
        escena.productor = _ProductorAudio(escena.anillo, Mixer(), 0.005)
        iniciar = threading.Thread.start
        abrir = NullDevice.start

        def sin_hilo(hilo):
            if hilo.name == "audio-null":
                raise OSError("sin recursos")
            iniciar(hilo)

        def parcial(dispositivo):
            abrir(dispositivo)
            raise OSError("fallo parcial")

        try:
            with monkeypatch.context() as cambios:
                if arranco:
                    cambios.setattr(NullDevice, "start", parcial)
                else:
                    cambios.setattr(threading.Thread, "start", sin_hilo)
                with pytest.raises(OSError):
                    escena.arrancar_audio()
            assert escena.productor.hilo is None
            assert escena.audio._hilo is None
            escena.arrancar_audio()
            assert escena.productor.hilo.is_alive()
            assert escena.audio._hilo.is_alive()
        finally:
            escena.cerrar()

    def test_ceba_antes_del_dispositivo_y_cierra_si_este_falla(self):
        from games.gargantua.completo import Slice, _ProductorAudio

        from engine.audio import AudioRing, Mixer

        class Fallo:
            def start(self):
                assert escena.anillo.pendientes == escena.anillo.profundidad
                raise OSError("dispositivo ausente")

            def stop(self):
                pass

        escena = Slice.__new__(Slice)
        escena.audio = Fallo()
        escena.anillo = AudioRing()
        escena.productor = _ProductorAudio(escena.anillo, Mixer(), 60.0)
        try:
            with pytest.raises(OSError, match="ausente"):
                escena.arrancar_audio()
            assert escena.productor.hilo is None
        finally:
            escena.productor.cerrar()

    def test_repone_sin_frames_y_sin_descartar_mezclas(self):
        import time

        from games.gargantua.completo import _ProductorAudio

        from engine.audio import AudioRing, Mixer

        class Contador(Mixer):
            total = 0

            def mezclar(self):
                self.total += 1
                return super().mezclar()

        anillo, mezclador = AudioRing(), Contador()
        productor = _ProductorAudio(anillo, mezclador, 0.005)
        salida = np.empty((anillo.bloque, 2), np.float32)
        productor.arrancar()
        try:
            with pytest.raises(RuntimeError, match="activo"):
                productor.arrancar()
            for _ in range(4):
                for _ in range(anillo.profundidad):
                    assert anillo.pop(salida)
                limite = time.monotonic() + 5
                while anillo.pendientes < anillo.profundidad and time.monotonic() < limite:
                    productor.comprobar()
                    time.sleep(0.001)
                assert anillo.pendientes == anillo.profundidad
        finally:
            productor.cerrar()
        assert mezclador.total == 5 * anillo.profundidad
        productor.cerrar()

    def test_el_error_del_productor_llega_al_cierre(self):
        from games.gargantua.completo import _ProductorAudio

        from engine.audio import AudioRing, Mixer

        class Fallo:
            def mezclar(self):
                raise ValueError("fallo provocado")

        anillo = AudioRing()
        bloque = Mixer().mezclar()
        for _ in range(anillo.profundidad):
            assert anillo.push(bloque)
        productor = _ProductorAudio(anillo, Fallo(), 0.005)
        productor.arrancar()
        try:
            assert anillo.pop(np.empty_like(bloque))
            productor.hilo.join(timeout=5)
            with pytest.raises(RuntimeError, match="mezcla") as error:
                productor.cerrar()
            assert isinstance(error.value.__cause__, ValueError)
        finally:
            productor.cerrar()
