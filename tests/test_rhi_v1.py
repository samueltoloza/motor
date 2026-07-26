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
    DepthState,
    IndexFormat,
    PipelineDesc,
    RhiValidationError,
    TextureFormat,
    TextureUsage,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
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

    def test_read_texture_depth_rechazado(self, gfx) -> None:
        depth = gfx.create_texture(
            width=8,
            height=8,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
        )
        with pytest.raises(RhiValidationError, match="profundidad"):
            gfx.read_texture(depth)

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
