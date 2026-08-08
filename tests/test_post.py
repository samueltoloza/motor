"""Criterio C8 de la Fase 10 — post-proceso / HDR.

El criterio falla si (a) la curva aplicada no coincide con la analítica
declarada dentro del **0,5 %** en F16; (b) hay **doble gamma**; o (c) el target
de escena no es HDR. El sabotaje declarado es **aplicar el tone mapping dos
veces**.

El instrumento vuelve a ser el mismo patrón que en C10, y por la misma razón: se
ejecuta el WGSL real contra una rampa de valores conocidos y se compara con la
fórmula en float64. La rampa **no** se dibuja: se escribe con `write_texture`
sobre la textura HDR, así que el dato de entrada es exacto y no depende de
ningún otro shader.

Números medidos en esta máquina (256 valores, rampa [0, W] con W = 4,0):

| Medida | Valor | Puerta |
|---|---|---|
| Curva aplicada **una** vez, F16 | **0,0594 %** | 0,5 % |
| Curva aplicada **dos** veces (sabotaje) | **46,8750 %** | separación **789×** |
| Destino sRGB8 contra `srgb(curva(x))·255` | **0,65 niveles** de 255 | ≤ 1,5 |
| Doble gamma forzada (sabotaje) | **73,14 niveles** | separación **112×** |

El 0,0594 % del camino sano queda **por debajo del suelo de cuantización de F16**
(0,0977 % según el panel): el error de la curva no es medible con este formato,
que es la mejor noticia posible para un criterio del 0,5 %.
"""

import numpy as np
import pytest

from engine.render import (
    CURVA_REINHARD,
    CURVAS,
    DEFAULT_EXPOSURE,
    DEFAULT_WHITE,
    TonemapFeature,
    aces_reference,
    needs_manual_encode,
    reference_for,
    srgb_encode,
    tonemap_reference,
    tonemap_wgsl,
)
from engine.rhi import TextureFormat

# -- sin GPU: la curva declarada y la regla de codificación ------------------


class TestCurvaDeclarada:
    def test_los_dos_extremos_son_exactos(self) -> None:
        """`y(0)=0` e `y(W)=1`. Son las dos anclas que hacen comparable la curva:
        sin ellas, «coincide dentro del 0,5 %» admite un factor de escala."""
        assert tonemap_reference(np.array([0.0]))[0] == 0.0
        assert tonemap_reference(np.array([DEFAULT_WHITE]))[0] == pytest.approx(1.0)

    def test_es_monotona_y_no_se_pasa_de_uno(self) -> None:
        x = np.linspace(0.0, 4 * DEFAULT_WHITE, 4096)
        y = tonemap_reference(x)
        assert np.all(np.diff(y) >= 0.0)
        assert y.max() <= 1.0

    def test_la_exposicion_escala_la_entrada_no_la_salida(self) -> None:
        """Doblar la exposición tiene que dar lo mismo que doblar la entrada. Si
        escalara la salida, un valor por debajo del blanco podría pasarse de 1."""
        x = np.linspace(0.0, DEFAULT_WHITE, 64)
        assert np.allclose(tonemap_reference(x, exposure=2.0), tonemap_reference(2.0 * x))


class TestReglaDeGamma:
    def test_un_destino_srgb_no_lo_codifica_el_shader(self) -> None:
        assert not needs_manual_encode(TextureFormat.BGRA8_UNORM_SRGB)
        assert not needs_manual_encode(TextureFormat.RGBA8_UNORM_SRGB)

    def test_un_destino_de_8_bits_lineal_si(self) -> None:
        assert needs_manual_encode(TextureFormat.RGBA8_UNORM)
        assert needs_manual_encode(TextureFormat.BGRA8_UNORM)

    def test_un_destino_en_coma_flotante_no(self) -> None:
        """La regla NO es «todo lo que no sea sRGB»: codificar un destino F16
        sería aplicar la transferencia a un dato escena-referido — la misma
        confusión de la doble gamma, en el otro extremo de la cadena."""
        assert not needs_manual_encode(TextureFormat.RGBA16_FLOAT)

    def test_el_shader_generado_refleja_la_decision(self) -> None:
        con = tonemap_wgsl(encode_srgb=True)
        sin = tonemap_wgsl(encode_srgb=False)
        assert "1.0 / 2.4" in con
        assert "1.0 / 2.4" not in sin, "el shader codificaría una segunda vez"


class TestOrigenNoHdr:
    """Cláusula (c): la comprobación vive donde todavía se puede corregir."""

    class _Falso:
        def __init__(self, fmt):
            self.format = fmt

    def test_un_origen_de_8_bits_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="no HDR"):
            TonemapFeature(None, self._Falso(TextureFormat.RGBA8_UNORM))

    def test_control_un_origen_f16_no_se_rechaza_por_el_formato(self) -> None:
        """El control del anterior: con formato válido el rechazo no salta (y el
        fallo pasa a ser el `gfx` nulo, que es otro problema)."""
        with pytest.raises(AttributeError):
            TonemapFeature(None, self._Falso(TextureFormat.RGBA16_FLOAT))


# -- con GPU: la curva ejecutada --------------------------------------------

ANCHO, ALTO = 256, 2
X_MAX = DEFAULT_WHITE  # se barre hasta el punto blanco: [0, 4]


def _rampa() -> np.ndarray:
    """La entrada, exacta: [0, W] repartido en `ANCHO` valores."""
    return np.linspace(0.0, X_MAX, ANCHO, dtype=np.float64)


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    return Engine(
        EngineConfig(app_name="post-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="post-test", width=320, height=200),
        headless=False,
    )


class _Fuente:
    """Lo mínimo que `TonemapFeature` pide de un origen: formato y textura.

    Se construye a mano en vez de con `OffscreenTarget` porque este origen se
    **escribe desde CPU** y aquel no lleva `COPY_DST` (es un destino de render,
    no un buzón). Entrar el dato exacto y no dibujarlo es justo el punto: así la
    entrada de la curva no depende de ningún otro shader.
    """

    __slots__ = ("format", "texture")

    def __init__(self, texture, fmt) -> None:
        self.texture = texture
        self.format = fmt


def _fuente_hdr(gfx):
    """Textura HDR con la rampa escrita a mano. Sin shader de por medio."""
    from engine.rhi import TextureUsage

    textura = gfx.create_texture(
        width=ANCHO,
        height=ALTO,
        format=TextureFormat.RGBA16_FLOAT,
        usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
        label="hdr-rampa",
    )
    datos = np.zeros((ALTO, ANCHO, 4), dtype=np.float16)
    datos[:, :, 0] = _rampa()
    datos[:, :, 1] = _rampa()
    datos[:, :, 2] = _rampa()
    datos[:, :, 3] = 1.0
    gfx.write_texture(textura, datos)
    return _Fuente(textura, TextureFormat.RGBA16_FLOAT)


def _aplicar(
    gfx,
    origen,
    *,
    destino_formato,
    veces: int = 1,
    forzar_encode: bool | None = None,
    curva: str = CURVA_REINHARD,
):
    """Corre el tone mapping `veces` sobre `origen` y devuelve el fotograma.

    `veces=2` es el sabotaje declarado; `forzar_encode` permite provocar la
    doble gamma sin tocar `engine.render.post`.
    """
    from engine.render import FullscreenPass, OffscreenTarget
    from engine.rhi import (
        AddressMode,
        Binding,
        BindingType,
        BufferUsage,
        FilterMode,
        SamplerDesc,
        ShaderStage,
        TextureViewDesc,
    )

    params = np.array([DEFAULT_EXPOSURE, DEFAULT_WHITE, 0.0, 0.0], dtype=np.float32)
    ub = gfx.create_buffer(
        size=params.nbytes, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="tm"
    )
    gfx.write_buffer(ub, params)
    muestreador = gfx.create_sampler(
        SamplerDesc(
            filter=FilterMode.NEAREST,  # NEAREST: filtrar mezclaría columnas vecinas
            mip_filter=FilterMode.NEAREST,
            address_u=AddressMode.CLAMP_TO_EDGE,
            address_v=AddressMode.CLAMP_TO_EDGE,
        )
    )
    bindings = (
        Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
        Binding(slot=1, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT),
        Binding(slot=2, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
    )
    actual = origen
    for paso in range(veces):
        ultimo = paso == veces - 1
        fmt = destino_formato if ultimo else TextureFormat.RGBA16_FLOAT
        encode = needs_manual_encode(fmt) if forzar_encode is None else (forzar_encode and ultimo)
        destino = OffscreenTarget(gfx, width=ANCHO, height=ALTO, format=fmt, label=f"tm-{paso}")
        pase = FullscreenPass(
            gfx,
            fragment_wgsl=tonemap_wgsl(encode_srgb=encode, curva=curva),
            bindings=bindings,
            entries=(ub, (actual.texture, TextureViewDesc()), muestreador),
            color_format=fmt,
            label=f"tm-{paso}",
        )
        frame = gfx.begin_frame()
        assert frame is not None
        rp = frame.render_pass(colors=(destino.attachment(),), label=f"tm-{paso}")
        pase.draw(rp)
        rp.end()
        frame.finish()
        actual = destino
    return actual.read().astype(np.float64)


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioC8:
    def test_la_curva_ejecutada_coincide_con_la_analitica(self) -> None:
        """Cláusula (a), medida en F16 y contra float64."""
        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            img = _aplicar(
                engine.gfx, _fuente_hdr(engine.gfx), destino_formato=TextureFormat.RGBA16_FLOAT
            )
        finally:
            engine.close()
        esperado = tonemap_reference(_rampa())
        obtenido = img[0, :, 0]
        # Error relativo sobre el MÁXIMO del barrido, no sobre cada punto: cerca
        # de cero la curva vale casi nada y un relativo puntual diverge por
        # construcción — mediría el cero, no la curva.
        error = np.max(np.abs(obtenido - esperado)) / esperado.max()
        assert error <= 0.005, f"la curva se desvía {error * 100:.4f} % (puerta 0,5 %)"
        # Medido 0,0594 %, por debajo del suelo de F16. Esta segunda cota impide
        # que una regresión se instale en el 0,4 % —dentro de la puerta, siete
        # veces el suelo— sin que nadie se entere.
        assert error <= 0.001, f"la curva se desvía {error * 100:.4f} %, muy por encima del suelo"

    def test_sabotaje_tone_mapping_aplicado_dos_veces(self) -> None:
        """**El sabotaje que exige C8.** La curva, dos veces seguidas."""
        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            gfx = engine.gfx
            una = _aplicar(gfx, _fuente_hdr(gfx), destino_formato=TextureFormat.RGBA16_FLOAT)
            dos = _aplicar(
                gfx, _fuente_hdr(gfx), destino_formato=TextureFormat.RGBA16_FLOAT, veces=2
            )
        finally:
            engine.close()
        esperado = tonemap_reference(_rampa())
        err = lambda v: np.max(np.abs(v - esperado)) / esperado.max()  # noqa: E731
        e_una, e_dos = err(una[0, :, 0]), err(dos[0, :, 0])
        assert e_una <= 0.005
        # Medido: 46,8750 % contra 0,0594 % → separación 789×.
        assert e_dos > 0.01, f"aplicarla dos veces solo desvía {e_dos * 100:.2f} %"
        assert e_dos / max(e_una, 1e-9) > 2.0, "el sabotaje no separa por 2× del sano"

    def test_sin_doble_gamma_sobre_un_destino_srgb(self) -> None:
        """Cláusula (b), contra el valor esperado del formato.

        El destino sRGB codifica por hardware, así que el byte leído tiene que
        ser `srgb(curva(x))·255`. Es exactamente la comprobación que a la Fase 8
        le faltaba: allí el cielo salió a ~90/255 donde tocaban ~25.
        """
        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            img = _aplicar(
                engine.gfx, _fuente_hdr(engine.gfx), destino_formato=TextureFormat.RGBA8_UNORM_SRGB
            )
        finally:
            engine.close()
        esperado = srgb_encode(tonemap_reference(_rampa())) * 255.0
        obtenido = img[0, :, 0]
        assert np.max(np.abs(obtenido - esperado)) <= 1.5, (
            f"máx {np.max(np.abs(obtenido - esperado)):.2f} niveles de 255"
        )

    def test_sabotaje_doble_gamma(self) -> None:
        """El shader codificando **además** del hardware. El defecto real de F8."""
        engine = _motor()
        try:
            engine.start(scene=lambda w: None)
            gfx = engine.gfx
            sana = _aplicar(gfx, _fuente_hdr(gfx), destino_formato=TextureFormat.RGBA8_UNORM_SRGB)
            rota = _aplicar(
                gfx,
                _fuente_hdr(gfx),
                destino_formato=TextureFormat.RGBA8_UNORM_SRGB,
                forzar_encode=True,
            )
        finally:
            engine.close()
        esperado = srgb_encode(tonemap_reference(_rampa())) * 255.0
        e_sana = np.max(np.abs(sana[0, :, 0] - esperado))
        e_rota = np.max(np.abs(rota[0, :, 0] - esperado))
        assert e_sana <= 1.5
        # Medido: 73,14 niveles contra 0,65 → separación 112×. El máximo cae en
        # los tonos medios y oscuros, que es exactamente donde la Fase 8 vio el
        # cielo levantado a ~90/255.
        assert e_rota > 3.0, f"la doble gamma solo desvía {e_rota:.2f} niveles"
        assert e_rota / max(e_sana, 1e-9) > 2.0

    def test_el_motor_entero_presenta_por_la_etapa_post(self) -> None:
        """De punta a punta: escena HDR → POST → backbuffer, con la secuencia
        declarada cumpliéndose y **un draw de verdad** (`draws > 0`).

        `draws` es lo único que separa «se dibujó» de «se abrió el pase y no se
        emitió nada»: la lección del criterio B de la Fase 9.
        """
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="post-e2e", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="post-e2e", width=320, height=200),
            headless=False,
            scene_hdr=True,
            scene_clear=(2.0, 1.0, 0.5, 1.0),  # por encima de 1: solo cabe en HDR
        )
        try:
            engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))
            engine.start(scene=lambda w: None)
            stats = engine.step(1 / 60, tick=True)
            assert engine.executed_passes == engine.declared_passes
            assert engine.declared_passes == (("scene", 1), ("post", 2))
            assert stats.draws > 0, "el pase de post se abrió y no emitió nada"
            hdr = engine.scene_target.read()
            assert hdr.dtype == np.float16
            assert np.allclose(hdr[0, 0, :3].astype(np.float64), [2.0, 1.0, 0.5], atol=1e-3)
        finally:
            engine.close()


class TestCurvaAces:
    """La segunda curva declarada. **Con su referencia analítica**, como la
    primera: una curva sin forma cerrada no se puede verificar, solo admirar."""

    def test_es_monotona_y_acotada(self) -> None:
        x = np.linspace(0.0, 64.0, 4096)
        y = aces_reference(x)
        assert np.all(np.diff(y) >= -1e-12)
        assert y.max() <= 1.0
        assert y[0] == 0.0

    def test_comprime_los_altos_mas_que_reinhard(self) -> None:
        """Es la razón de tenerla: el hombro. A radiancia alta ACES deja
        recorrido donde Reinhard ya se ha clavado en el blanco."""
        x = np.array([8.0, 16.0, 40.0])
        assert np.all(aces_reference(x) < tonemap_reference(x, white=4.0) + 1e-9)

    def test_las_dos_curvas_no_son_la_misma(self) -> None:
        """Si coincidieran, ofrecer dos sería ofrecer una con dos nombres."""
        x = np.linspace(0.1, 8.0, 256)
        assert float(np.max(np.abs(aces_reference(x) - tonemap_reference(x)))) > 0.05

    def test_toda_curva_declarada_tiene_referencia(self) -> None:
        for curva in CURVAS:
            assert callable(reference_for(curva))
        with pytest.raises(ValueError, match="desconocida"):
            reference_for("la-que-me-guste")


@pytest.mark.window
@pytest.mark.gpu
@pytest.mark.parametrize("curva", CURVAS)
def test_la_curva_ejecutada_coincide_con_su_analitica(curva: str) -> None:
    """El criterio C8 sobre **las dos** curvas, no solo sobre la que venía.

    Añadir una curva sin extender el criterio sería añadir una curva sin
    criterio: el día que alguien la toque, nada lo diría.
    """
    engine = _motor()
    try:
        engine.start(scene=lambda w: None)
        img = _aplicar(
            engine.gfx,
            _fuente_hdr(engine.gfx),
            destino_formato=TextureFormat.RGBA16_FLOAT,
            curva=curva,
        )
    finally:
        engine.close()
    esperado = reference_for(curva)(_rampa())
    error = np.max(np.abs(img[0, :, 0] - esperado)) / esperado.max()
    assert error <= 0.005, f"{curva}: la curva se desvía {error * 100:.4f} % (puerta 0,5 %)"
