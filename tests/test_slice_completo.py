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

            cargado = World()
            assert completo.Slice.cargar(cargado, ruta) == huella

            for _ in range(120):
                completo.orbitar(engine.world, 1 / 60)
                completo.orbitar(cargado, 1 / 60)
            assert checksum(cargado) == checksum(engine.world)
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
