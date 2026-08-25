"""Tests de la RHI v1: descriptores (puros) y render real verificado por píxeles."""

import numpy as np
import pytest

from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ColorAttachment,
    CullMode,
    DepthAttachment,
    DepthState,
    FeatureBit,
    FilterMode,
    IndexFormat,
    PipelineDesc,
    RhiValidationError,
    SamplerDesc,
    TextureFormat,
    TextureUsage,
    TextureViewDesc,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
    ViewDimension,
)

# --- Descriptores: validación en creación, sin GPU -------------------------


class TestDescriptores:
    def test_atributo_no_cabe_en_stride(self) -> None:
        with pytest.raises(RhiValidationError, match="no cabe"):
            VertexBufferLayout(
                stride=8,
                attributes=(VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),),
            )

    def test_locations_duplicadas(self) -> None:
        with pytest.raises(RhiValidationError, match="duplicadas"):
            VertexBufferLayout(
                stride=16,
                attributes=(
                    VertexAttribute(location=0, format=VertexFormat.FLOAT32X2, offset=0),
                    VertexAttribute(location=0, format=VertexFormat.FLOAT32X2, offset=8),
                ),
            )

    def test_formatos_de_bloque_describen_bloques_y_no_pixeles(self) -> None:
        """``bytes_per_pixel: int`` no puede representar BC1 (0,5 B/píxel)."""
        bc1 = TextureFormat.BC1_RGBA_UNORM
        assert (bc1.block_width, bc1.block_height, bc1.bytes_per_block) == (4, 4, 8)
        assert bc1.is_block_compressed
        assert bc1.row_bytes(2048) == 4096  # 512 bloques × 8 B
        assert not TextureFormat.RGBA8_UNORM.is_block_compressed
        assert TextureFormat.RGBA8_UNORM.row_bytes(2048) == 8192

    def test_la_dimension_de_vista_separa_las_entradas_de_cache(self) -> None:
        """El hallazgo BLOQUEANTE del panel: sin la dimensión en el descriptor,
        una textura 2D y un array 2D compartían entrada de caché de layout, así
        que el array fallaba por un ACIERTO de caché."""
        dos_d = Binding(slot=0, type=BindingType.TEXTURE_2D)
        array = Binding(slot=0, type=BindingType.TEXTURE_2D, dimension=ViewDimension.D2_ARRAY)
        assert dos_d != array
        assert hash(dos_d) != hash(array)
        assert BindGroupLayoutDesc(bindings=(dos_d,)) != BindGroupLayoutDesc(bindings=(array,))

    def test_el_sampler_valida_la_anisotropia(self) -> None:
        """wgpu rechaza anisotropía con filtros no lineales, y `nearest` es
        justo lo que produciría un llamante despistado."""
        with pytest.raises(RhiValidationError, match="lineales"):
            SamplerDesc(filter=FilterMode.NEAREST, anisotropy=4)
        with pytest.raises(RhiValidationError, match="mínimo 1"):
            SamplerDesc(anisotropy=0)
        SamplerDesc(anisotropy=16)  # con los defectos lineales, válido

    def test_slots_de_binding_duplicados(self) -> None:
        with pytest.raises(RhiValidationError, match="duplicados"):
            BindGroupLayoutDesc(
                bindings=(
                    Binding(slot=0, type=BindingType.UNIFORM_BUFFER),
                    Binding(slot=0, type=BindingType.SAMPLER),
                )
            )

    def test_pipeline_sin_targets(self) -> None:
        with pytest.raises(RhiValidationError, match="sin targets"):
            PipelineDesc(shader_wgsl="@vertex fn vs() {}")

    def test_formato_depth_como_color(self) -> None:
        with pytest.raises(RhiValidationError, match="profundidad"):
            PipelineDesc(
                shader_wgsl="x",
                color_formats=(TextureFormat.DEPTH32_FLOAT,),
            )

    def test_depth_state_exige_formato_depth(self) -> None:
        with pytest.raises(RhiValidationError):
            DepthState(format=TextureFormat.RGBA8_UNORM)

    def test_layouts_iguales_son_hashables_e_iguales(self) -> None:
        a = BindGroupLayoutDesc(bindings=(Binding(slot=0, type=BindingType.UNIFORM_BUFFER),))
        b = BindGroupLayoutDesc(bindings=(Binding(slot=0, type=BindingType.UNIFORM_BUFFER),))
        assert a == b
        assert hash(a) == hash(b)

    def test_tamanos_de_vertex_format(self) -> None:
        assert VertexFormat.FLOAT32X3.byte_size == 12
        assert VertexFormat.UNORM8X4.byte_size == 4


# --- Render real: offscreen + lectura de píxeles ---------------------------

_SHADER_QUADS = """
struct U { scale: vec2f, _pad: vec2f }
@group(0) @binding(0) var<uniform> u: U;

struct VSIn {
    @location(0) pos: vec2f,
    @location(1) ioff: vec2f,
    @location(2) icol: vec4f,
}
struct VSOut {
    @builtin(position) p: vec4f,
    @location(0) col: vec4f,
}

@vertex
fn vs(in: VSIn) -> VSOut {
    var out: VSOut;
    out.p = vec4f(in.pos * u.scale + in.ioff, 0.0, 1.0);
    out.col = in.icol;
    return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
    return in.col;
}
"""


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-rhi-v1", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


def _pixel(data: memoryview, width: int, x: int, y: int) -> tuple[int, int, int, int]:
    base = (y * width + x) * 4
    return tuple(data[base : base + 4].tolist())


@pytest.mark.gpu
@pytest.mark.window
class TestRenderOffscreen:
    def test_quads_instanciados_pintan_los_cuatro_cuadrantes(self, gfx) -> None:
        size = 64
        target = gfx.create_texture(
            width=size,
            height=size,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        )

        quad = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], dtype=np.float32)
        indices = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
        # 4 instancias: offset vec2f + color unorm8x4 (stride 12)
        instance_data = np.zeros(4, dtype=[("off", np.float32, 2), ("col", np.uint8, 4)])
        instance_data["off"] = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
        instance_data["col"] = [
            (255, 0, 0, 255),
            (0, 255, 0, 255),
            (0, 0, 255, 255),
            (255, 255, 255, 255),
        ]
        uniform = np.array([0.2, 0.2, 0.0, 0.0], dtype=np.float32)  # scale + pad

        vb = gfx.create_buffer(data=quad, usage=BufferUsage.VERTEX)
        ib = gfx.create_buffer(data=indices, usage=BufferUsage.INDEX)
        inst = gfx.create_buffer(data=instance_data, usage=BufferUsage.VERTEX)
        ub = gfx.create_buffer(data=uniform, usage=BufferUsage.UNIFORM)

        layout = BindGroupLayoutDesc(bindings=(Binding(slot=0, type=BindingType.UNIFORM_BUFFER),))
        # Desc construido APARTE (igual por valor, distinto objeto): ejercita
        # el interning de layouts pipeline↔bind group.
        layout_gemelo = BindGroupLayoutDesc(
            bindings=(Binding(slot=0, type=BindingType.UNIFORM_BUFFER),)
        )
        pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=_SHADER_QUADS,
                vertex_layouts=(
                    VertexBufferLayout(
                        stride=8,
                        attributes=(
                            VertexAttribute(location=0, format=VertexFormat.FLOAT32X2, offset=0),
                        ),
                    ),
                    VertexBufferLayout(
                        stride=12,
                        per_instance=True,
                        attributes=(
                            VertexAttribute(location=1, format=VertexFormat.FLOAT32X2, offset=0),
                            VertexAttribute(location=2, format=VertexFormat.UNORM8X4, offset=8),
                        ),
                    ),
                ),
                bind_layouts=(layout,),
                color_formats=(TextureFormat.RGBA8_UNORM,),
                cull=CullMode.NONE,
            )
        )
        bind_group = gfx.create_bind_group(layout_gemelo, (ub,))

        frame = gfx.begin_frame()
        assert frame is not None
        rp = frame.render_pass(
            colors=(ColorAttachment(target=target, clear_value=(0.0, 0.0, 0.0, 1.0)),),
            label="quads",
        )
        rp.set_pipeline(pipeline)
        rp.set_bind_group(0, bind_group)
        rp.set_vertex_buffer(0, vb)
        rp.set_vertex_buffer(1, inst)
        rp.set_index_buffer(ib, IndexFormat.UINT16)
        rp.draw_indexed(6, instances=4)
        rp.end()
        stats = frame.finish()

        data = gfx.read_texture(target)
        # NDC (-0.5,-0.5) → píxel (16, 48); y de textura crece hacia abajo
        assert _pixel(data, size, 16, 48)[:3] == (255, 0, 0)  # instancia 0: rojo
        assert _pixel(data, size, 48, 48)[:3] == (0, 255, 0)  # instancia 1: verde
        assert _pixel(data, size, 48, 16)[:3] == (0, 0, 255)  # instancia 2: azul
        assert _pixel(data, size, 16, 16)[:3] == (255, 255, 255)  # instancia 3: blanco
        assert _pixel(data, size, 32, 32)[:3] == (0, 0, 0)  # centro: clear

        # Instrumentación del frame
        assert stats.draws == 1
        assert stats.instances == 4
        assert stats.passes == 1
        assert stats.calls > 0

    def test_label_duplicado_en_frame(self, gfx) -> None:
        target = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        frame = gfx.begin_frame()
        att = (ColorAttachment(target=target),)
        frame.render_pass(colors=att, label="x").end()
        with pytest.raises(RhiValidationError, match="duplicado"):
            frame.render_pass(colors=att, label="x")
        # cierre limpio del frame a pesar del error de validación
        frame.finish()

    def test_write_buffer_desalineado(self, gfx) -> None:
        buf = gfx.create_buffer(size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST)
        with pytest.raises(RhiValidationError, match="múltiplos de 4"):
            gfx.write_buffer(buf, b"abc")
        with pytest.raises(RhiValidationError, match="múltiplos de 4"):
            gfx.write_buffer(buf, b"abcd", offset=2)

    def test_buffer_tamano_desalineado(self, gfx) -> None:
        with pytest.raises(RhiValidationError, match="múltiplo de 4"):
            gfx.create_buffer(size=10, usage=BufferUsage.UNIFORM)

    def test_el_device_pide_compresion_de_bloques(self, gfx) -> None:
        """El adaptador la tenía y el motor no la pedía: `_FEATURE_MAP` no la
        mapeaba, así que crear una BC1 fallaba con «missing features» — un
        mensaje que se lee como «este hardware no puede»."""
        if not gfx.adapter.supports(FeatureBit.TEXTURE_COMPRESSION_BC):
            pytest.skip("adaptador sin texture-compression-bc")
        assert gfx.adapter.supports(FeatureBit.TEXTURE_COMPRESSION_BC)
        tex = gfx.create_texture(
            width=64, height=64, format=TextureFormat.BC1_RGBA_UNORM, label="bc1"
        )
        assert tex.format.is_block_compressed
        tex.destroy()
        tex.destroy()  # idempotente

    def test_los_niveles_por_debajo_de_4x4_se_escriben_alineando_al_bloque(self, gfx) -> None:
        """Un juez publicó «no hay vía»; el sintetizador encontró la que no
        probó: el tamaño FÍSICO de un nivel en formato de bloque se redondea al
        bloque, así que hay que declarar el extent alineado, no el lógico."""
        if not gfx.adapter.supports(FeatureBit.TEXTURE_COMPRESSION_BC):
            pytest.skip("adaptador sin texture-compression-bc")
        fmt = TextureFormat.BC1_RGBA_UNORM
        niveles = 6  # 32,16,8,4,2,1
        tex = gfx.create_texture(
            width=32, height=32, format=fmt, mip_levels=niveles, label="mips-bc1"
        )
        try:
            for nivel in range(niveles):
                ancho = max(32 >> nivel, 1)
                bloques_fila = max((ancho + 3) // 4, 1)
                datos = bytes(bloques_fila * bloques_fila * fmt.bytes_per_block)
                gfx.write_texture(tex, datos, mip_level=nivel)  # incluidos 2×2 y 1×1
        finally:
            tex.destroy()

    def test_write_texture_valida_en_python_los_dos_valores_que_matan_el_proceso(self, gfx) -> None:
        """``bytes_per_row=0`` y ``rows_per_image=0`` no lanzan: **abortan** el
        proceso con un panic no capturable (exit 127). Tienen que rebotar antes
        de llegar a wgpu."""
        tex = gfx.create_texture(width=8, height=8, format=TextureFormat.RGBA8_UNORM)
        try:
            datos = bytes(8 * 8 * 4)
            with pytest.raises(RhiValidationError, match="bytes_per_row"):
                gfx.write_texture(tex, datos, bytes_per_row=0)
            with pytest.raises(RhiValidationError, match="rows_per_image"):
                gfx.write_texture(tex, datos, bytes_per_row=32, rows_per_image=0)
            with pytest.raises(RhiValidationError, match="mip_level"):
                gfx.write_texture(tex, datos, mip_level=3)
        finally:
            tex.destroy()

    def test_write_texture_rechaza_datos_de_mas_y_de_menos(self, gfx) -> None:
        """Sobrar era legal y silencioso: pasarle cuatro capas escribía la capa
        0 y dejaba tres a cero sin avisar. Eso es pérdida de datos."""
        tex = gfx.create_texture(
            width=8, height=8, format=TextureFormat.RGBA8_UNORM, array_layers=4
        )
        try:
            with pytest.raises(RhiValidationError, match="pérdida de datos"):
                gfx.write_texture(tex, bytes(8 * 8 * 4 * 4))  # 4 capas, extent de 1
            with pytest.raises(RhiValidationError, match="pérdida de datos"):
                gfx.write_texture(tex, bytes(8 * 8 * 4 - 16))
            gfx.write_texture(tex, bytes(8 * 8 * 4), origin=(0, 0, 2))  # la capa 2, exacta
        finally:
            tex.destroy()

    def test_una_vista_de_array_se_liga_con_su_dimension_declarada(self, gfx) -> None:
        """Cierra el hueco bloqueante de la opción A de materiales."""
        tex = gfx.create_texture(
            width=8, height=8, format=TextureFormat.RGBA8_UNORM, array_layers=3, label="array"
        )
        try:
            layout = BindGroupLayoutDesc(
                bindings=(
                    Binding(
                        slot=0,
                        type=BindingType.TEXTURE_2D,
                        dimension=ViewDimension.D2_ARRAY,
                    ),
                )
            )
            vista = tex.view_of(TextureViewDesc(dimension=ViewDimension.D2_ARRAY))
            assert vista is tex.view_of(TextureViewDesc(dimension=ViewDimension.D2_ARRAY)), (
                "las vistas deben cachearse: 25,7 µs cada una"
            )
            # La vista se deriva de la dimensión del binding, sin repetirla.
            gfx.create_bind_group(layout, (tex,))
            # Y una vista explícita incoherente con el layout se rechaza.
            with pytest.raises(RhiValidationError, match="layout"):
                gfx.create_bind_group(layout, ((tex, TextureViewDesc()),))
        finally:
            tex.destroy()

    def test_read_texture_rechaza_formatos_de_bloque(self, gfx) -> None:
        """wgpu-py devuelve 4× los bytes reales. Mejor rechazar que entregar
        basura plausible."""
        if not gfx.adapter.supports(FeatureBit.TEXTURE_COMPRESSION_BC):
            pytest.skip("adaptador sin texture-compression-bc")
        tex = gfx.create_texture(width=256, height=256, format=TextureFormat.BC1_RGBA_UNORM)
        try:
            with pytest.raises(RhiValidationError, match="formatos de bloque"):
                gfx.read_texture(tex)
        finally:
            tex.destroy()

    def test_read_texture_sin_copy_src_lo_dice_el_motor(self, gfx) -> None:
        """La guarda que `read_buffer` ya tenía y `read_texture` no.

        **Este test decía lo contrario hasta la Fase 21.** Afirmaba que la
        profundidad se rechazaba siempre, porque `wgpu-py 0.31 no expone el
        aspecto depth-only». Comprobado en 0.31.1: **sí lo expone**, así que el
        rechazo se levantó y `R3` puede leer la profundidad en vez de una copia
        escrita a un target de color.

        Al levantarlo apareció lo que el rechazo tapaba: sin `COPY_SRC` la
        llamada dejaba de dar un mensaje del motor y pasaba a dar un
        `GPUValidationError` del driver, que no dice ni qué textura ni qué flag.
        """
        depth = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
        )
        with pytest.raises(RhiValidationError, match="COPY_SRC"):
            gfx.read_texture(depth)

    def test_read_texture_lee_la_profundidad(self, gfx) -> None:
        """Y con `COPY_SRC`, la lee. Contra un `clear_value` conocido.

        Se comprueba el **valor**, no que la llamada no lance: una lectura que
        devolviera un buffer de staging a ceros tampoco lanzaría, y sobre una
        textura recién creada los ceros se leerían como un resultado plausible.
        """
        depth = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        )
        frame = gfx.begin_frame()
        assert frame is not None
        rp = frame.render_pass(
            colors=(),
            depth=DepthAttachment(texture=depth, clear_value=0.75),
            label="solo-profundidad",
        )
        rp.end()
        frame.finish()

        z = np.frombuffer(gfx.read_texture(depth), dtype=np.float32)
        assert len(z) == 64, f"salieron {len(z)} valores y la textura son 8x8"
        assert np.allclose(z, 0.75), f"el clear era 0,75 y se leyó [{z.min()}..{z.max()}]"

    def test_bind_group_con_tipo_incorrecto(self, gfx) -> None:
        layout = BindGroupLayoutDesc(bindings=(Binding(slot=0, type=BindingType.SAMPLER),))
        buf = gfx.create_buffer(size=16, usage=BufferUsage.UNIFORM)
        with pytest.raises(RhiValidationError, match="espera"):
            gfx.create_bind_group(layout, (buf,))

    def test_timings_gpu_aparecen_tras_varios_frames(self, gfx) -> None:
        from engine.rhi import FeatureBit

        if not gfx.adapter.supports(FeatureBit.TIMESTAMP_QUERY):
            pytest.skip("sin TIMESTAMP_QUERY en este adaptador")
        target = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        for _ in range(12):
            frame = gfx.begin_frame()
            frame.render_pass(colors=(ColorAttachment(target=target),), label="medido").end()
            frame.finish()
        timings = gfx.gpu_timings
        assert "medido" in timings.ms, "los timestamps nunca se resolvieron"
        assert 0.0 <= timings.ms["medido"] < 100.0, (
            f"timing implausible: {timings.ms['medido']} ms (¿conversión de unidades rota?)"
        )
        assert timings.frame_index >= 0

    def test_drenar_timings_no_pierde_ninguna_muestra_resuelta(self, gfx) -> None:
        """Regresión del hallazgo crítico del panel de Fase 6b.

        `gpu_timings` es UNA ranura que `_collect_timings` puede sobrescribir
        varias veces dentro de la misma llamada: con latencia de 1–3 frames,
        varias muestras resuelven juntas y las anteriores se pierden aunque se
        hayan publicado. Medido en el panel: 196 de 209 muestras perdidas eran
        eso, y con ellas el máximo publicado salía 7,82× corto.

        El test compara las dos vías sobre la MISMA corrida: leer la foto una
        vez por frame contra drenar. Reproducido aquí, offscreen 8×8 y sin
        vsync —o sea, en el caso MÁS favorable a la foto—: 240 frames, 239
        muestras resueltas, **la foto solo ve 217 (pierde el 9,2 %)**, y 22 de
        las llamadas a `drain` devuelven dos muestras de golpe. El umbral
        `frames - 3` de abajo es lo que caza una regresión al camino de foto.
        """
        from engine.rhi import FeatureBit

        if not gfx.adapter.supports(FeatureBit.TIMESTAMP_QUERY):
            pytest.skip("sin TIMESTAMP_QUERY en este adaptador")
        target = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        gfx.drain_gpu_timings()  # descarta lo que dejaran los tests anteriores
        # `gpu_timings_dropped` es ACUMULATIVO y la fixture es de módulo, así
        # que hay que medir el DELTA. Comparar el contador absoluto contra 0
        # hacía que este test fallase 3 de 3 si pytest lo colectaba después de
        # `test_no_drenar...` —que desborda la cola a propósito— con un
        # `assert 38 == 0` que acusa al motor de pérdidas causadas por otro
        # test. El test de al lado ya usaba el patrón del delta; este no.
        base_perdidas = gfx.gpu_timings_dropped
        frames = 60
        drenadas: list[int] = []
        foto: set[int] = set()
        for _ in range(frames):
            frame = gfx.begin_frame()
            frame.render_pass(colors=(ColorAttachment(target=target),), label="medido").end()
            frame.finish()
            drenadas.extend(t.frame_index for t in gfx.drain_gpu_timings())
            foto.add(gfx.gpu_timings.frame_index)
        # Drenar no puede duplicar: cada muestra sale una sola vez.
        assert len(drenadas) == len(set(drenadas)), (
            f"drain devolvió {len(drenadas)} muestras con solo "
            f"{len(set(drenadas))} frame_index distintos"
        )
        assert len(drenadas) >= frames - 3, (
            f"se resolvieron {len(drenadas)} muestras de {frames} frames; "
            f"descartes de esta corrida: {gfx.gpu_timings_dropped - base_perdidas}"
        )
        # La foto, leída una vez por frame, ve menos: eso es el defecto.
        foto.discard(-1)
        assert len(foto) <= len(drenadas), "la foto no puede ver más que el drenaje"
        perdidas = gfx.gpu_timings_dropped - base_perdidas
        assert perdidas == 0, (
            f"{perdidas} muestras resueltas se perdieron en esta corrida; "
            "el consumidor drena cada frame, así que no debería perderse ninguna"
        )

    def test_no_drenar_no_crece_sin_limite_y_lo_declara(self, gfx) -> None:
        """La cota de la cola es un contador, no una fuga.

        Un consumidor que no drena no puede hacer crecer la memoria sin
        límite; lo que tiene que pasar es que el contador de descartes suba,
        que es justo lo que permite distinguir «la GPU iba adelantada» de «el
        instrumento perdió la muestra».
        """
        from engine.rhi import FeatureBit
        from engine.rhi._wgpu import _TS_PENDING_MAX

        if not gfx.adapter.supports(FeatureBit.TIMESTAMP_QUERY):
            pytest.skip("sin TIMESTAMP_QUERY en este adaptador")
        target = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        gfx.drain_gpu_timings()
        base = gfx.gpu_timings_dropped
        for _ in range(_TS_PENDING_MAX + 40):
            frame = gfx.begin_frame()
            frame.render_pass(colors=(ColorAttachment(target=target),), label="medido").end()
            frame.finish()
        assert len(gfx._timings_pending) <= _TS_PENDING_MAX
        assert gfx.gpu_timings_dropped > base, (
            "se desbordó la cola sin que subiera el contador de descartes"
        )
        gfx.drain_gpu_timings()

    def test_render_clear_v0_sigue_funcionando(self, gfx) -> None:
        gfx.render_clear((0.1, 0.2, 0.3, 1.0))
        assert gfx.last_frame_stats.passes == 1

    def test_frame_abandonado_no_envenena_el_contexto(self, gfx) -> None:
        """Regresión del hallazgo alto: una excepción a mitad de frame
        (frame nunca finalizado) no puede matar el render para siempre."""
        target = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        frame = gfx.begin_frame()
        frame.render_pass(colors=(ColorAttachment(target=target),))
        # el usuario sufre una excepción y abandona el frame sin end()/finish()
        del frame
        siguiente = gfx.begin_frame()  # se recupera con warning, no lanza
        assert siguiente is not None
        rp = siguiente.render_pass(colors=(ColorAttachment(target=target),))
        rp.end()
        siguiente.finish()

    def test_attachment_de_color_con_textura_depth_rechazado(self, gfx) -> None:
        depth = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
        )
        frame = gfx.begin_frame()
        with pytest.raises(RhiValidationError, match="profundidad"):
            frame.render_pass(colors=(ColorAttachment(target=depth),))
        frame.finish()

    def test_depth_attachment_con_textura_de_color_rechazado(self, gfx) -> None:
        from engine.rhi import DepthAttachment

        color = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        frame = gfx.begin_frame()
        with pytest.raises(RhiValidationError, match="color"):
            frame.render_pass(colors=(), depth=DepthAttachment(texture=color))
        frame.finish()


# ---------------------------- regresiones de la revisión adversarial de 5c


@pytest.mark.gpu
@pytest.mark.window
class TestRegresionesAdversariales5c:
    def test_los_niveles_de_bloque_no_multiplos_de_cuatro_son_escribibles(self, gfx) -> None:
        """**Defecto 2, crítico.** El límite del extent se calculaba con
        ``max(ancho, bw)``, que solo redondea cuando el nivel es MENOR que un
        bloque.

        Un nivel de 6×6 lógicos ocupa 8×8 físicos: declarar (8,8) se rechazaba
        por «se sale del nivel» y declarar (6,6) por no ser múltiplo de bloque.
        El nivel quedaba **inescribible por las dos vías**, y con él toda textura
        comprimida que no fuese potencia de dos (640×480, 1920×1080…). No es una
        limitación de wgpu: la llamada nativa acepta ese extent.
        """
        tex = gfx.create_texture(
            width=12,
            height=12,
            format=TextureFormat.BC1_RGBA_UNORM,
            usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            mip_levels=3,  # 12×12, 6×6, 3×3
            label="npot-bc1",
        )
        # Nivel 1: 6×6 lógicos → 8×8 físicos → 2×2 bloques de 8 B.
        gfx.write_texture(
            tex,
            np.zeros(2 * 2 * 8, dtype=np.uint8),
            bytes_per_row=2 * 8,
            mip_level=1,
            size=(8, 8, 1),
        )
        # Y con `size=None` la RHI tiene que calcular ese mismo extent físico.
        gfx.write_texture(tex, np.zeros(2 * 2 * 8, dtype=np.uint8), mip_level=1)
        # El nivel 2 (3×3 → 4×4 físicos) es el caso que ya funcionaba.
        gfx.write_texture(tex, np.zeros(8, dtype=np.uint8), mip_level=2)
        tex.destroy()

    def test_un_attachment_puede_elegir_nivel_y_capa(self, gfx) -> None:
        """**Defecto 11.** Los attachments consumían ``texture.view`` —la vista
        de TODOS los mips—, que **no es renderizable**.

        El diseño (textures-v1.md §6) exige que dejen de hacerlo; se ensanchó
        ``create_bind_group`` y este lado se quedó sin ensanchar, así que
        ``view_of`` era inalcanzable desde un attachment y el comentario del
        backend afirmaba lo contrario de lo que hacía el código. Cerraba la
        generación de mipmaps en GPU, los shadow maps por capa y el post-proceso
        por nivel.
        """
        from engine.rhi import TextureViewDesc, ViewDimension

        con_mips = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
            mip_levels=4,
            label="target-con-mips",
        )
        # Sin vista explícita: un solo nivel, que es lo único renderizable.
        frame = gfx.begin_frame()
        frame.render_pass(
            colors=(ColorAttachment(target=con_mips, clear_value=(1.0, 0.0, 0.0, 1.0)),),
            label="nivel-0",
        ).end()
        frame.finish()

        # Y con vista explícita se elige el nivel: es lo que hace posible
        # generar mipmaps dibujando de un nivel al siguiente.
        frame = gfx.begin_frame()
        frame.render_pass(
            colors=(
                ColorAttachment(
                    target=(con_mips, TextureViewDesc(base_mip_level=2, mip_level_count=1)),
                    clear_value=(0.0, 1.0, 0.0, 1.0),
                ),
            ),
            label="nivel-2",
        ).end()
        frame.finish()
        con_mips.destroy()

        # Lo mismo por capas: un render target de array puede elegir a cuál
        # dibuja, que antes no se podía expresar.
        capas = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
            array_layers=2,
            label="target-por-capas",
        )
        frame = gfx.begin_frame()
        frame.render_pass(
            colors=(
                ColorAttachment(
                    target=(
                        capas,
                        TextureViewDesc(
                            base_array_layer=1,
                            array_layer_count=1,
                            dimension=ViewDimension.D2,
                        ),
                    ),
                ),
            ),
            label="capa-1",
        ).end()
        frame.finish()
        capas.destroy()


def test_una_entrada_de_staging_que_no_desmapea_se_retira_del_anillo() -> None:
    """Un fallo transitorio envenenaba el anillo de forma **permanente**.

    `unmap()` estaba dentro del `try` de `_collect_timings`, así que si
    `read_mapped` fallaba el buffer se quedaba mapeado y la entrada volvía al
    pool como `'free'`. Todo `map_async` posterior sobre ella fallaba. Medido
    con anillo y buffers reales, con **un solo** fallo inyectado: 11 usos, 0
    unmaps, **1** muestra resuelta y `_timings_dropped` = 11 — pérdida silenciosa
    del 100 % de las muestras de GPU durante el resto del proceso.

    Este test no necesita GPU: comprueba la máquina de estados del anillo.
    """
    import engine.rhi._wgpu as w

    class _BufRoto:
        def __init__(self):
            self.unmaps = 0

        def read_mapped(self, *a):
            raise RuntimeError("lectura fallida")

        def unmap(self):
            self.unmaps += 1
            raise RuntimeError("ya estaba desmapeado")

    class _Promesa:
        _state = "fulfilled"

        def sync_wait(self):
            return None

    ctx = w.WgpuGraphicsContext.__new__(w.WgpuGraphicsContext)
    buf = _BufRoto()
    entrada = {
        "state": "inflight",
        "promise": _Promesa(),
        "buffer": buf,
        "labels": ("escena",),
        "frame": 1,
    }
    ctx._ts_staging = [entrada]
    ctx._timings_dropped = 0
    ctx._staging_quemadas = 0
    ctx._ts_period = 1.0
    ctx._timings = w.GpuTimings(frame_index=-1, ms={})
    ctx._timings_pending = __import__("collections").deque()
    ctx._collect_timings()

    assert buf.unmaps == 1, "no se intentó desmapear: el buffer queda mapeado para siempre"
    assert entrada["state"] == "quemada", f"la entrada volvió al pool como {entrada['state']!r}"
    assert ctx._staging_quemadas == 1
    assert w.WgpuGraphicsContext._take_free_staging(ctx) is None, (
        "una entrada que no se pudo desmapear se sigue repartiendo"
    )
