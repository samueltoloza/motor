"""Tests de la RHI: mapeo de features (puro) y contexto real (marcado gpu/window)."""

import contextlib

import pytest

from engine.rhi.api import AdapterDescription, FeatureBit


class TestFeatureBits:
    def test_map_features_traduce_solo_lo_modelado(self) -> None:
        from engine.rhi._wgpu import map_features

        bits = map_features(
            {
                "timestamp-query",
                "push-constants",
                "una-feature-exotica-que-no-modelamos",
            }
        )
        assert bits == FeatureBit.TIMESTAMP_QUERY | FeatureBit.PUSH_CONSTANTS

    def test_map_features_vacio(self) -> None:
        from engine.rhi._wgpu import map_features

        assert map_features(set()) == FeatureBit.NONE

    def test_supports_exige_todos_los_bits(self) -> None:
        desc = AdapterDescription(
            name="x",
            backend="Vulkan",
            adapter_type="IntegratedGPU",
            features=FeatureBit.TIMESTAMP_QUERY | FeatureBit.PUSH_CONSTANTS,
        )
        assert desc.supports(FeatureBit.TIMESTAMP_QUERY)
        assert desc.supports(FeatureBit.TIMESTAMP_QUERY | FeatureBit.PUSH_CONSTANTS)
        assert not desc.supports(FeatureBit.MESH_SHADER)
        assert not desc.supports(FeatureBit.TIMESTAMP_QUERY | FeatureBit.MESH_SHADER)


@pytest.mark.gpu
@pytest.mark.window
class TestGraphicsContextReal:
    def test_clear_frames_en_ventana_real(self) -> None:
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with (
            Window(WindowConfig(title="test-rhi", width=320, height=240)) as window,
            create_graphics_context(window) as gfx,
        ):
            assert gfx.adapter.name
            for _ in range(3):
                window.poll_events()
                gfx.render_clear((0.1, 0.2, 0.3, 1.0))

    def test_render_tras_close_lanza_error_propio(self) -> None:
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with Window(WindowConfig(title="test-rhi-close", width=320, height=240)) as window:
            gfx = create_graphics_context(window)
            gfx.close()
            gfx.close()  # idempotente
            with pytest.raises(RuntimeError, match="cerrado"):
                gfx.render_clear((0.0, 0.0, 0.0, 1.0))
            with pytest.raises(RuntimeError, match="cerrado"):
                gfx.resize(100, 100)

    def test_minimizado_salta_el_frame_sin_fallar(self) -> None:
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with (
            Window(WindowConfig(title="test-rhi-min", width=320, height=240)) as window,
            create_graphics_context(window) as gfx,
        ):
            gfx.resize(0, 0)  # simula minimización notificada por la ventana
            gfx.render_clear((0.0, 0.0, 0.0, 1.0))  # no-op, no explota
            gfx.resize(320, 240)
            gfx.render_clear((0.0, 0.0, 0.0, 1.0))  # vuelve a presentar


# ══════════════════════════════════════════════════════════════════════════
#  Subsistema 34 (Fase 12) — vistas de cubo
# ══════════════════════════════════════════════════════════════════════════


class TestVistaDeCuboValidacion:
    """Lo que se puede comprobar sin GPU: la forma de la vista.

    Se valida en el motor y no solo en el driver porque el mensaje de wgpu para
    este caso habla de `arrayLayerCount` **sin mencionar el cubo**, y con seis
    caras de por medio el error se lee como un problema de índices.
    """

    def test_un_cubo_son_seis_capas(self) -> None:
        from engine.rhi import RhiValidationError, TextureViewDesc, ViewDimension

        TextureViewDesc(dimension=ViewDimension.CUBE, array_layer_count=6)
        TextureViewDesc(dimension=ViewDimension.CUBE)  # None = las que haya
        with pytest.raises(RhiValidationError, match="exactamente 6"):
            TextureViewDesc(dimension=ViewDimension.CUBE, array_layer_count=3)

    def test_un_cube_array_es_multiplo_de_seis(self) -> None:
        from engine.rhi import RhiValidationError, TextureViewDesc, ViewDimension

        TextureViewDesc(dimension=ViewDimension.CUBE_ARRAY, array_layer_count=12)
        with pytest.raises(RhiValidationError, match="múltiplo de 6"):
            TextureViewDesc(dimension=ViewDimension.CUBE_ARRAY, array_layer_count=8)


@pytest.mark.gpu
@pytest.mark.window
class TestVistaDeCuboEnGpu:
    """**Subsistema 34.** El criterio de verdad: que la GPU muestree las seis
    caras y devuelva **cada una la suya**.

    Un test que solo comprobara «no lanza» aprobaría una vista de cubo que
    devolviera siempre la cara 0 — que es el modo de fallo real cuando el
    `base_array_layer` se ignora, y no da error en ninguna parte.
    """

    @contextlib.contextmanager
    def _contexto(self):
        """Ventana y contexto, cerrados en orden. `Window` es un gestor de
        contexto y no tiene `close()`: cerrarlo a mano deja el handle de glfw
        vivo y el siguiente test hereda una ventana fantasma."""
        from engine.platform import Window, WindowConfig
        from engine.rhi import create_graphics_context

        with (
            Window(WindowConfig(title="test-cubo", width=64, height=64)) as window,
            create_graphics_context(window) as gfx,
        ):
            yield gfx

    def test_las_seis_caras_devuelven_su_propio_valor(self) -> None:
        import numpy as np

        from engine.rhi import (
            BindGroupLayoutDesc,
            Binding,
            BindingType,
            BufferUsage,
            ComputePipelineDesc,
            FilterMode,
            SamplerDesc,
            ShaderStage,
            TextureFormat,
            TextureSampleType,
            TextureUsage,
            ViewDimension,
        )

        # Direcciones que apuntan al centro de cada cara, en el orden de WebGPU:
        # +X, −X, +Y, −Y, +Z, −Z.
        DIRECCIONES = [
            (1, 0, 0),
            (-1, 0, 0),
            (0, 1, 0),
            (0, -1, 0),
            (0, 0, 1),
            (0, 0, -1),
        ]
        wgsl = """
@group(0) @binding(0) var cubo: texture_cube<f32>;
@group(0) @binding(1) var muestreador: sampler;
@group(0) @binding(2) var<storage, read> dirs: array<vec4f>;
@group(0) @binding(3) var<storage, read_write> salida: array<f32>;

@compute @workgroup_size(1)
fn cs(@builtin(global_invocation_id) gid: vec3u) {
    let i = gid.x;
    salida[i] = textureSampleLevel(cubo, muestreador, dirs[i].xyz, 0.0).r;
}
"""
        with self._contexto() as gfx:
            # Una cara por capa, cada una con un valor distinto: la cara k vale k.
            tex = gfx.create_texture(
                width=1,
                height=1,
                format=TextureFormat.RGBA32_FLOAT,
                usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                array_layers=6,
                label="cubo",
            )
            for cara in range(6):
                gfx.write_texture(
                    tex,
                    np.array([cara, 0.0, 0.0, 1.0], dtype=np.float32),
                    origin=(0, 0, cara),  # la z del origen ES la capa
                    size=(1, 1, 1),
                )

            dirs = np.zeros((6, 4), dtype=np.float32)
            dirs[:, :3] = np.array(DIRECCIONES, dtype=np.float32)
            buf_dirs = gfx.create_buffer(
                data=dirs, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="dirs"
            )
            salida = gfx.create_buffer(
                size=6 * 4,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="out",
            )
            # RGBA32_FLOAT no es filtrable: el sampler tiene que declararse como
            # no filtrante o el pipeline se rechaza (lección de la Fase 10).
            muestreador = gfx.create_sampler(
                SamplerDesc(filter=FilterMode.NEAREST, mip_filter=FilterMode.NEAREST)
            )
            layout = BindGroupLayoutDesc(
                bindings=(
                    Binding(
                        slot=0,
                        type=BindingType.TEXTURE_2D,
                        visibility=ShaderStage.COMPUTE,
                        dimension=ViewDimension.CUBE,
                        sample_type=TextureSampleType.UNFILTERABLE_FLOAT,
                    ),
                    Binding(
                        slot=1,
                        type=BindingType.SAMPLER_NON_FILTERING,
                        visibility=ShaderStage.COMPUTE,
                    ),
                    Binding(
                        slot=2, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE
                    ),
                    Binding(
                        slot=3, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE
                    ),
                )
            )
            pipe = gfx.create_compute_pipeline(
                ComputePipelineDesc(shader_wgsl=wgsl, bind_layouts=(layout,), label="cubo")
            )
            grupo = gfx.create_bind_group(
                layout, (tex, muestreador, buf_dirs, salida), label="cubo"
            )
            frame = gfx.begin_frame()
            cp = frame.compute_pass(label="cubo")
            cp.set_pipeline(pipe)
            cp.set_bind_group(0, grupo)
            cp.dispatch(6)
            cp.end()
            frame.finish()
            leido = np.frombuffer(gfx.read_buffer(salida), dtype=np.float32)

        assert leido.tolist() == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0], (
            f"las caras no responden cada una la suya: {leido.tolist()}. "
            "Si salen todas iguales, el base_array_layer se está ignorando"
        )

    def test_una_textura_no_cuadrada_se_rechaza(self) -> None:
        from engine.rhi import (
            RhiValidationError,
            TextureFormat,
            TextureUsage,
            TextureViewDesc,
            ViewDimension,
        )

        with self._contexto() as gfx:
            tex = gfx.create_texture(
                width=8,
                height=4,
                format=TextureFormat.RGBA8_UNORM,
                usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                array_layers=6,
                label="no-cuadrada",
            )
            with pytest.raises(RhiValidationError, match="cuadradas"):
                tex.view_of(TextureViewDesc(dimension=ViewDimension.CUBE))

    def test_pocas_capas_se_rechaza_diciendo_cuantas_faltan(self) -> None:
        from engine.rhi import (
            RhiValidationError,
            TextureFormat,
            TextureUsage,
            TextureViewDesc,
            ViewDimension,
        )

        with self._contexto() as gfx:
            tex = gfx.create_texture(
                width=4,
                height=4,
                format=TextureFormat.RGBA8_UNORM,
                usage=TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                array_layers=4,
                label="cuatro-capas",
            )
            with pytest.raises(RhiValidationError, match="múltiplo de 6"):
                tex.view_of(TextureViewDesc(dimension=ViewDimension.CUBE))
