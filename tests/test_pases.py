"""Criterio C0 de la Fase 10 — pases y destino de escena.

El criterio falla si (a) el orden de pases ejecutado no coincide con el
declarado, (b) una feature dibuja en una etapa que no declaró, o (c) el número
de pases con timestamp supera las ranuras sin que un contador lo diga.

Cada test de aquí corresponde a algo que **antes del subsistema 0 no se podía
ni preguntar**: no había etapas, no había secuencia y el único pase del frame lo
abría el `Engine` a mano. Los que llevan `control_` existen para demostrar que
su pareja puede fallar; el sabotaje que exige el diseño —dos features con las
etapas intercambiadas— es `test_sabotaje_etapas_intercambiadas`.
"""

import numpy as np
import pytest

from engine.render import (
    DeclaredPass,
    RenderDestination,
    RenderFeature,
    RenderStage,
    StageMismatch,
    compose_sequence,
)
from engine.rhi import ColorAttachment, TextureFormat

# -- dobles de feature, sin GPU ----------------------------------------------


class _Falsa(RenderFeature):
    """Feature de mentira: cuenta en qué pase la llamaron, no toca la GPU."""

    def __init__(self, stage: RenderStage, label: str = "") -> None:
        self.stage = stage  # de instancia: aquí es un parámetro del test
        self.pass_label = label or f"pre-{id(self):x}"
        self.dibujos: list[object] = []

    def build(self, world, destination) -> None:
        self.destination = destination

    def extract(self, frame) -> int:
        return 0

    def render(self, render_pass) -> None:
        self.dibujos.append(render_pass)

    def own_destination(self, width: int, height: int):
        return RenderDestination.of_color(
            TextureFormat.RGBA8_UNORM, depth=None, width=width, height=height
        )


class TestRenderDestination:
    def test_el_mrt_se_puede_expresar(self) -> None:
        """Dos formatos de color a la vez. Con un solo `color_format` —lo que
        entregaba `Engine.start` a las seis features— el pase de identificadores
        del picking no era describible."""
        d = RenderDestination(
            color_formats=(TextureFormat.RGBA16_FLOAT, TextureFormat.R32_UINT),
            width=1280,
            height=720,
        )
        assert len(d.color_formats) == 2
        assert d.is_hdr
        with pytest.raises(ValueError, match="usa color_formats"):
            d.color_format  # noqa: B018 — un MRT no tiene «el» formato

    def test_un_formato_de_profundidad_no_vale_como_color(self) -> None:
        with pytest.raises(ValueError, match="profundidad"):
            RenderDestination.of_color(TextureFormat.DEPTH32_FLOAT)

    def test_sin_targets_no_hay_destino(self) -> None:
        with pytest.raises(ValueError, match="sin targets"):
            RenderDestination(color_formats=(), depth=None)


class TestComposicion:
    def test_la_etapa_manda_sobre_el_orden_de_registro(self) -> None:
        """Registradas al revés, se ejecutan en el orden de sus etapas.

        Este es el defecto que el subsistema 0 cierra: antes, el orden de dibujo
        era el orden de `add_feature` y no estaba declarado en ningún sitio.
        """
        post = _Falsa(RenderStage.POST)
        escena = _Falsa(RenderStage.SCENE)
        pre = _Falsa(RenderStage.PRE_SCENE, label="sombras")
        sec = compose_sequence([post, escena, pre])
        assert sec.labels == ("sombras", "scene", "post")
        assert [s.stage for s in sec] == [
            RenderStage.PRE_SCENE,
            RenderStage.SCENE,
            RenderStage.POST,
        ]

    def test_cada_pre_escena_tiene_su_propio_pase(self) -> None:
        """Un shadow map y un buffer de ids no comparten attachment: agruparlos
        sería declarar un pase que no existe."""
        sec = compose_sequence(
            [
                _Falsa(RenderStage.PRE_SCENE, label="sombras"),
                _Falsa(RenderStage.PRE_SCENE, label="ids"),
                _Falsa(RenderStage.SCENE),
            ]
        )
        assert sec.labels == ("sombras", "ids", "scene")

    def test_dos_pases_con_el_mismo_label_se_rechazan_al_componer(self) -> None:
        """La RHI ya los rechaza, pero con el frame abierto. Aquí es en `start()`."""
        with pytest.raises(StageMismatch, match="comparten label"):
            compose_sequence(
                [
                    _Falsa(RenderStage.PRE_SCENE, label="sombras"),
                    _Falsa(RenderStage.PRE_SCENE, label="sombras"),
                ]
            )

    def test_el_pase_de_escena_existe_aunque_no_haya_features(self) -> None:
        """Sin él, un frame sin escena dejaría el target sin limpiar y el post
        leería el fotograma anterior."""
        assert compose_sequence([]).labels == ("scene",)

    def test_el_orden_dentro_de_una_etapa_sigue_siendo_el_de_registro(self) -> None:
        """Es contrato declarado: el HUD va sobre el tone mapping porque se
        registra después, no por casualidad."""
        a, b = _Falsa(RenderStage.POST), _Falsa(RenderStage.POST)
        sec = compose_sequence([a, b])
        assert sec.steps[-1].features == (a, b)


class TestGuardaDeEtapa:
    def test_una_pre_escena_no_puede_llamarse_scene_ni_post(self) -> None:
        """Los dos labels fijos también son labels.

        Una feature PRE-ESCENA llamada `scene` pasaba el compose y reventaba con
        `RhiValidationError` en el primer frame, ya con el frame abierto. El
        sitio para negarse es al componer (hallazgo 15 de la revisión).
        """
        for label in ("scene", "post"):
            f = _Falsa(RenderStage.PRE_SCENE)
            f.pass_label = label
            with pytest.raises(StageMismatch, match="label"):
                compose_sequence([f])

    def test_dibujar_en_otra_etapa_lanza(self) -> None:
        f = _Falsa(RenderStage.SCENE)
        with pytest.raises(StageMismatch, match="SCENE"):
            f.render_in(object(), RenderStage.POST)
        assert f.dibujos == [], "no debe haber llegado a dibujar"

    def test_control_dibujar_en_la_suya_no_lanza(self) -> None:
        f = _Falsa(RenderStage.SCENE)
        pase = object()
        f.render_in(pase, RenderStage.SCENE)
        assert f.dibujos == [pase]

    def test_sabotaje_etapas_intercambiadas(self) -> None:
        """**El sabotaje que exige C0.** Dos features con las etapas cambiadas.

        El orden ejecutado tiene que delatarlo. Antes del subsistema 0 no había
        nada que delatar: ambas dibujaban en el mismo y único pase, en el orden
        en que se registraron, y el resultado era indistinguible del sano.
        """
        hud = _Falsa(RenderStage.POST)
        mundo = _Falsa(RenderStage.SCENE)
        registro = [hud, mundo]  # el orden de registro NO cambia en el sabotaje

        def reparto(features):
            return tuple(
                (step.label, tuple(f is hud for f in step.features))
                for step in compose_sequence(features)
            )

        sano = reparto(registro)
        hud.stage, mundo.stage = RenderStage.SCENE, RenderStage.POST
        saboteado = reparto(registro)

        assert sano != saboteado, "el sabotaje tiene que ser visible en el plan"
        assert sano == (("scene", (False,)), ("post", (True,)))
        assert saboteado == (("scene", (True,)), ("post", (False,)))
        # Y la parte que importa: con el orden de registro —lo ÚNICO que
        # decidía el dibujo antes del subsistema 0— el sabotaje es invisible.
        assert [type(f).__name__ for f in registro] == ["_Falsa", "_Falsa"]

        # Además, si alguien fuerza el reparto viejo, la guarda de etapa lo caza.
        with pytest.raises(StageMismatch):
            hud.render_in(object(), RenderStage.POST)


# -- lo que exige GPU y ventana ----------------------------------------------


class _ClearPre(RenderFeature):
    """PRE-SCENE de verdad: posee su target y lo limpia a un color conocido."""

    stage = RenderStage.PRE_SCENE
    pass_label = "pre-test"

    def __init__(self, gfx, width: int, height: int, color) -> None:
        from engine.render import OffscreenTarget

        self.target = OffscreenTarget(gfx, width=width, height=height, label="pre-test")
        self.color = color

    def own_destination(self, width: int, height: int):
        return RenderDestination.of_color(
            self.target.format, depth=None, width=self.target.width, height=self.target.height
        )

    def build(self, world, destination) -> None:
        pass

    def extract(self, frame) -> int:
        return 0

    def pass_target(self, frame):
        return DeclaredPass(
            label=self.pass_label, colors=(self.target.attachment(clear=self.color),)
        )

    def render(self, render_pass) -> None:
        pass  # el pase es el clear; `draws` sigue siendo 0 y eso es correcto aquí


class _BlitPost(RenderFeature):
    """POST de verdad: lleva el target de escena al backbuffer."""

    stage = RenderStage.POST

    def __init__(self, gfx, source) -> None:
        self._gfx = gfx
        self._source = source
        self._upscale = None

    def build(self, world, destination) -> None:
        from engine.render import Upscale

        assert destination.depth is None, "POST dibuja sobre el backbuffer sin z"
        self._upscale = Upscale(self._gfx, self._source, color_format=destination.color_format)

    def extract(self, frame) -> int:
        return 0

    def resize(self, width: int, height: int) -> None:
        self._upscale.resync()

    def render(self, render_pass) -> None:
        self._upscale.draw(render_pass)


def _motor(*, hdr: bool = False, clear=(0.02, 0.02, 0.04, 1.0), width=320, height=200):
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    return Engine(
        EngineConfig(app_name="pases-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="pases-test", width=width, height=height),
        headless=False,
        scene_hdr=hdr,
        scene_clear=clear,
    )


@pytest.mark.window
@pytest.mark.gpu
class TestSecuenciaReal:
    def test_lo_ejecutado_coincide_con_lo_declarado(self) -> None:
        """La cláusula (a) de C0, sobre el motor real y no sobre un doble."""
        engine = _motor(hdr=True)
        try:
            engine.add_feature(_ClearPre(engine.gfx, 64, 64, (1.0, 0.0, 0.0, 1.0)))
            engine.add_feature(_BlitPost(engine.gfx, engine.scene_target))
            engine.start(scene=lambda w: None)
            assert engine.declared_passes == (("pre-test", 0), ("scene", 1), ("post", 2))
            for _ in range(3):
                engine.step(1 / 60, tick=True)
                assert engine.executed_passes == engine.declared_passes
        finally:
            engine.close()

    def test_el_target_de_escena_es_hdr_y_se_lee_con_su_dtype(self) -> None:
        """La escena en RGBA16_FLOAT conserva valores > 1 y `leer()` los devuelve.

        Es la mitad «HDR» del subsistema 8, que sin el subsistema 0 era
        inejecutable por dos motivos independientes: el pase de escena solo
        sabía ir al backbuffer, y `OffscreenTarget.read()` clavaba `uint8`, así
        que un buffer F16 reventaba con `ValueError` al reinterpretarlo.
        """
        engine = _motor(hdr=True, clear=(4.0, 2.0, 0.5, 1.0))
        try:
            engine.add_feature(_BlitPost(engine.gfx, engine.scene_target))
            engine.start(scene=lambda w: None)
            engine.step(1 / 60, tick=True)
            img = engine.scene_target.read()
            assert img.dtype == np.float16
            assert img.shape == (engine.scene_target.height, engine.scene_target.width, 4)
            assert np.allclose(img[0, 0, :3].astype(np.float64), [4.0, 2.0, 0.5], atol=1e-3)
        finally:
            engine.close()

    def test_control_en_8_bits_el_mismo_valor_se_satura(self) -> None:
        """El control del anterior: sin camino HDR, 4,0 y 2,0 son el mismo 255.

        Sin este test, «el target es HDR» lo pasaría igual un target UNORM8.
        """
        from engine.render import OffscreenTarget
        from engine.rhi import DepthAttachment, TextureUsage

        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            t = OffscreenTarget(
                engine.gfx, width=64, height=64, format=TextureFormat.RGBA8_UNORM, label="ldr"
            )
            prof = engine.gfx.create_texture(
                width=64,
                height=64,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="ldr-z",
            )
            frame = engine.gfx.begin_frame()
            assert frame is not None
            paso = frame.render_pass(
                colors=(ColorAttachment(target=t.texture, clear_value=(4.0, 2.0, 0.5, 1.0)),),
                depth=DepthAttachment(texture=prof),
                label="ldr",
            )
            paso.end()
            frame.finish()
            img = t.read()
            assert img.dtype == np.uint8
            assert img[0, 0, 0] == img[0, 0, 1] == 255, "4,0 y 2,0 colapsan en el mismo 255"
        finally:
            engine.close()

    def test_un_frame_que_no_ocurre_no_deja_pases_ejecutados(self) -> None:
        """Si `begin_frame()` devuelve `None` —ventana minimizada— no se abre un
        solo pase, y el observable tiene que decirlo.

        La revisión adversarial lo encontró: `_executed_passes` conservaba el
        valor del frame anterior, así que la comparación del criterio C0
        —`executed == declared`— daba **verde sobre un frame que no ocurrió**.
        """
        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            engine.step(1 / 60, tick=True)
            assert engine.executed_passes == engine.declared_passes

            # Se fuerza el camino de «sin frame» sustituyendo `begin_frame`, que
            # es lo que hace la ventana minimizada según el contrato de la RHI.
            original = engine.gfx.begin_frame
            engine.gfx.begin_frame = lambda: None
            try:
                stats = engine.step(1 / 60, tick=True)
            finally:
                engine.gfx.begin_frame = original
            assert stats.draws == 0
            assert engine.executed_passes == (), (
                "el observable conserva el frame anterior: C0 aprobaría un frame que no se dibujó"
            )
        finally:
            engine.close()

    def test_hdr_sin_etapa_post_se_niega_a_arrancar(self) -> None:
        """Sin POST, la escena se dibuja en el target HDR y nadie lo presenta:
        pantalla negra, cero errores. El fallo silencioso que C0 elimina."""
        engine = _motor(hdr=True)
        try:
            with pytest.raises(RuntimeError, match="POST"):
                engine.start(scene=lambda w: None)
        finally:
            engine.close()

    def test_una_feature_pre_escena_sin_destino_no_arranca(self) -> None:
        class _Muda(_ClearPre):
            def own_destination(self, ancho, alto):
                return None

        engine = _motor()
        try:
            engine.add_feature(_Muda(engine.gfx, 64, 64, (0.0, 1.0, 0.0, 1.0)))
            with pytest.raises(RuntimeError, match="destino propio"):
                engine.start(scene=lambda w: None)
        finally:
            engine.close()


@pytest.mark.window
@pytest.mark.gpu
class TestRanurasDeTimestamp:
    """Cláusula (c) de C0: ningún pase se ejecuta sin medirse, y si ocurre, se dice."""

    PASES = 12  # por encima de las 8 ranuras de antes de la Fase 10

    def test_doce_pases_en_un_frame_se_miden_todos(self) -> None:
        from engine.rhi._wgpu import MAX_TIMESTAMP_PASSES

        assert MAX_TIMESTAMP_PASSES >= self.PASES, (
            f"con {MAX_TIMESTAMP_PASSES} ranuras este test mediría el límite viejo"
        )
        from engine.render import OffscreenTarget

        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            gfx = engine.gfx
            t = OffscreenTarget(gfx, width=32, height=32, label="ts")
            antes = gfx.gpu_timestamp_overflow
            frame = gfx.begin_frame()
            assert frame is not None
            for i in range(self.PASES):
                paso = frame.render_pass(colors=(t.attachment(),), label=f"ts-{i}")
                paso.end()
            stats = frame.finish()
            assert stats.passes == self.PASES
            assert stats.timestamp_overflow == 0, "algún pase se ejecutó sin medirse"
            assert gfx.gpu_timestamp_overflow == antes
        finally:
            engine.close()

    def test_control_pasarse_de_ranuras_lo_dice_el_contador(self) -> None:
        """El instrumento tiene que **acusar** el desbordamiento, no tragárselo:
        un pase que desborda se ejecuta igual y desaparece del numerador de
        `gpu_total_p50_ms` sin que nada falle."""
        from engine.render import OffscreenTarget
        from engine.rhi._wgpu import MAX_TIMESTAMP_PASSES

        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            gfx = engine.gfx
            t = OffscreenTarget(gfx, width=32, height=32, label="ts")
            exceso = 3
            frame = gfx.begin_frame()
            assert frame is not None
            for i in range(MAX_TIMESTAMP_PASSES + exceso):
                paso = frame.render_pass(colors=(t.attachment(),), label=f"ts-{i}")
                paso.end()
            stats = frame.finish()
            assert stats.timestamp_overflow == exceso
            assert gfx.gpu_timestamp_overflow >= exceso
            assert gfx.gpu_passes_opened >= MAX_TIMESTAMP_PASSES + exceso
        finally:
            engine.close()
