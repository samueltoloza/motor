"""La enmienda de la RHI: dibujar un rango del índice — Fase 21, subsistema 72.

`draw_indexed` exponía `index_count` e `instances` y nada más. `wgpu-py` expone
además `first_index`, `base_vertex` y `first_instance`, y **sin ellos un nivel con
varios materiales no se puede dibujar**: el slot de material viaja en un stream
por instancia, así que la única salida era un grupo —con su buffer de vértices
duplicado y sus dos `write_buffer` por frame— por cada material.

El panel de la Fase 21 midió lo que costaba esa salida sobre un nivel de 131.072
triángulos: **253,10 µs con 16 submallas contra 35,05** por el camino nuevo, y
2.107,95 contra 249,00 con 128. Entre ×7,1 y ×8,5. Con el camino viejo, dieciséis
submallas ya se comen el presupuesto de render del §4 — 1,421 ms de 1,5.

**La validación se prueba sin hardware a propósito.** Es la mitad del entregable:
fuera del buffer se dibujan primitivas con lo que haya detrás y no falla nada, que
es el mismo modo de fallo que `_validate_indirect` impide en el otro camino, donde
un offset mal puesto **cuelga el driver**. Un test que solo corriera con GPU
dejaría esa mitad sin ejercer en el CI por omisión.
"""

import types

import numpy as np
import pytest

from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ColorAttachment,
    CullMode,
    IndexFormat,
    PipelineDesc,
    RhiValidationError,
    TextureFormat,
    TextureUsage,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
)

_SHADER_BANDAS = """
struct U { _pad: vec4f }
@group(0) @binding(0) var<uniform> u: U;

struct VSIn {
    @location(0) pos: vec2f,
    @location(1) icol: vec4f,
}
struct VSOut {
    @builtin(position) p: vec4f,
    @location(0) col: vec4f,
}

@vertex
fn vs(in: VSIn) -> VSOut {
    var out: VSOut;
    out.p = vec4f(in.pos + u._pad.xy, 0.0, 1.0);
    out.col = in.icol;
    return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
    return in.col;
}
"""

#: Tres bandas horizontales, cuatro vértices y seis índices cada una.
_TERCIO = 1.0 / 3.0
_VERTICES = np.array(
    [
        [-1.0, -1.0],
        [1.0, -1.0],
        [1.0, -_TERCIO],
        [-1.0, -_TERCIO],
        [-1.0, -_TERCIO],
        [1.0, -_TERCIO],
        [1.0, _TERCIO],
        [-1.0, _TERCIO],
        [-1.0, _TERCIO],
        [1.0, _TERCIO],
        [1.0, 1.0],
        [-1.0, 1.0],
    ],
    dtype=np.float32,
)
_INDICES = np.array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7, 8, 9, 10, 8, 10, 11], dtype=np.uint16)
_COLORES = [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]

#: Centro de cada banda en una textura de 64², con la Y de textura hacia abajo.
_FILAS = (53, 32, 10)


def _pixel(data: memoryview, width: int, x: int, y: int) -> tuple[int, int, int, int]:
    base = (y * width + x) * 4
    return tuple(data[base : base + 4].tolist())


class _NativoFalso:
    """Registra la llamada nativa sin tocar GPU. Solo para la validación."""

    def __init__(self) -> None:
        self.llamadas: list[tuple] = []

    def set_index_buffer(self, buffer, formato) -> None:
        self.llamadas.append(("set_index_buffer", formato))

    def draw_indexed(self, *args) -> None:
        self.llamadas.append(("draw_indexed", *args))


def _pase_falso():
    """Un `WgpuRenderPass` sin dispositivo, para ejercer solo la validación."""
    from engine.rhi._wgpu import WgpuRenderPass

    frame = types.SimpleNamespace(calls=0, draws=0, instances=0)
    nativo = _NativoFalso()
    return WgpuRenderPass(nativo, frame), nativo


class _BufferFalso:
    def __init__(self, size: int) -> None:
        self.size = size
        self.native = None


class TestValidacionDelRango:
    """Corre **sin hardware**: es la mitad del entregable que el CI ejerce siempre."""

    def test_el_camino_de_siempre_no_valida_nada(self) -> None:
        """Con los tres parámetros a cero no se paga ni una comprobación.

        Es hot path: 128 submallas son 128 llamadas por pasada de geometría, y
        con las cascadas hay cinco pasadas. Que la validación no cueste en el
        camino existente **es parte del diseño**, y esto lo ata: sin índice
        ligado —o sea sin `_ib_count`— el camino viejo pasa igualmente.
        """
        pase, nativo = _pase_falso()
        pase.draw_indexed(6, instances=4)
        assert nativo.llamadas == [("draw_indexed", 6, 4, 0, 0, 0)]

    def test_un_rango_fuera_del_indice_lanza(self) -> None:
        """Fuera del buffer se dibuja con lo que haya detrás, sin fallar nada."""
        pase, _ = _pase_falso()
        pase.set_index_buffer(_BufferFalso(size=36), IndexFormat.UINT16)  # 18 índices

        pase.draw_indexed(6, first_index=12)  # [12, 18) cabe justo
        with pytest.raises(RhiValidationError, match=r"se sale de un índice de 18"):
            pase.draw_indexed(6, first_index=13)

    def test_el_tamano_del_indice_depende_del_formato(self) -> None:
        """36 bytes son 18 índices de 16 bits y **9** de 32. El formato manda."""
        pase, _ = _pase_falso()
        pase.set_index_buffer(_BufferFalso(size=36), IndexFormat.UINT32)
        pase.draw_indexed(3, first_index=6)
        with pytest.raises(RhiValidationError, match=r"índice de 9 elementos"):
            pase.draw_indexed(3, first_index=7)

    def test_sin_indice_ligado_lanza(self) -> None:
        pase, _ = _pase_falso()
        with pytest.raises(RhiValidationError, match="set_index_buffer va antes"):
            pase.draw_indexed(3, first_index=1)

    def test_los_negativos_lanzan(self) -> None:
        pase, _ = _pase_falso()
        pase.set_index_buffer(_BufferFalso(size=36), IndexFormat.UINT16)
        with pytest.raises(RhiValidationError, match="no pueden ser negativos"):
            pase.draw_indexed(3, first_index=-1)
        with pytest.raises(RhiValidationError, match="no pueden ser negativos"):
            pase.draw_indexed(3, first_instance=-1)

    def test_base_vertex_admite_negativos(self) -> None:
        """WebGPU lo define con signo, y rechazarlo sería más estricto que el estándar."""
        pase, nativo = _pase_falso()
        pase.set_index_buffer(_BufferFalso(size=36), IndexFormat.UINT16)
        pase.draw_indexed(3, first_index=3, base_vertex=-2)
        assert nativo.llamadas[-1] == ("draw_indexed", 3, 1, 3, -2, 0)


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-rhi-draw-range", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


@pytest.mark.gpu
@pytest.mark.window
class TestRangoDeIndices:
    """Que la enmienda hace lo que dice: **tres materiales en una sola malla**."""

    def _montar(self, gfx, size: int):
        target = gfx.create_texture(
            width=size,
            height=size,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        )
        instancias = np.zeros(3, dtype=[("col", np.uint8, 4)])
        instancias["col"] = _COLORES

        vb = gfx.create_buffer(data=_VERTICES, usage=BufferUsage.VERTEX)
        ib = gfx.create_buffer(data=_INDICES, usage=BufferUsage.INDEX)
        inst = gfx.create_buffer(data=instancias, usage=BufferUsage.VERTEX)
        ub = gfx.create_buffer(data=np.zeros(4, dtype=np.float32), usage=BufferUsage.UNIFORM)

        layout = BindGroupLayoutDesc(bindings=(Binding(slot=0, type=BindingType.UNIFORM_BUFFER),))
        pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=_SHADER_BANDAS,
                vertex_layouts=(
                    VertexBufferLayout(
                        stride=8,
                        attributes=(
                            VertexAttribute(location=0, format=VertexFormat.FLOAT32X2, offset=0),
                        ),
                    ),
                    VertexBufferLayout(
                        stride=4,
                        per_instance=True,
                        attributes=(
                            VertexAttribute(location=1, format=VertexFormat.UNORM8X4, offset=0),
                        ),
                    ),
                ),
                bind_layouts=(layout,),
                color_formats=(TextureFormat.RGBA8_UNORM,),
                cull=CullMode.NONE,
            )
        )
        bind_group = gfx.create_bind_group(layout, (ub,))
        return target, pipeline, bind_group, vb, ib, inst

    def _dibujar(self, gfx, size, por_rango: bool):
        target, pipeline, bind_group, vb, ib, inst = self._montar(gfx, size)
        frame = gfx.begin_frame()
        assert frame is not None
        rp = frame.render_pass(
            colors=(ColorAttachment(target=target, clear_value=(0.0, 0.0, 0.0, 1.0)),),
            label="bandas",
        )
        rp.set_pipeline(pipeline)
        rp.set_bind_group(0, bind_group)
        rp.set_vertex_buffer(0, vb)
        rp.set_vertex_buffer(1, inst)
        rp.set_index_buffer(ib, IndexFormat.UINT16)
        if por_rango:
            for i in range(3):
                rp.draw_indexed(6, instances=1, first_index=i * 6, first_instance=i)
        else:
            # El camino de antes de la enmienda: la malla entera de un tirón.
            rp.draw_indexed(len(_INDICES), instances=1)
        rp.end()
        stats = frame.finish()
        return gfx.read_texture(target), stats

    def test_cada_rango_se_dibuja_con_su_instancia(self, gfx) -> None:
        """Tres draws con `first_index` y `first_instance`: tres colores."""
        size = 64
        data, _ = self._dibujar(gfx, size, por_rango=True)
        vistos = [_pixel(data, size, 32, fila)[:3] for fila in _FILAS]
        assert vistos == [c[:3] for c in _COLORES], (
            f"las tres bandas salieron {vistos} y se esperaba {[c[:3] for c in _COLORES]}"
        )

    def test_sin_la_enmienda_las_tres_bandas_comparten_material(self, gfx) -> None:
        """El control que justifica que la enmienda exista.

        Dibujar la malla entera de un tirón —lo único que la RHI sabía hacer
        antes— pinta las tres bandas con el material de la instancia 0. Es el
        hallazgo del panel: el slot viaja **por instancia**, así que un nivel
        multimaterial no se podía dibujar sin duplicar la geometría.
        """
        size = 64
        data, _ = self._dibujar(gfx, size, por_rango=False)
        vistos = [_pixel(data, size, 32, fila)[:3] for fila in _FILAS]
        assert len(set(vistos)) == 1, (
            f"sin la enmienda salieron {len(set(vistos))} colores: el control ya no "
            "distingue el camino nuevo del viejo"
        )
        assert vistos[0] == _COLORES[0][:3]

    def test_los_contadores_del_frame_cuentan_los_tres_draws(self, gfx) -> None:
        """`draws` es observable publicado, y con tres rangos son tres."""
        _, stats = self._dibujar(gfx, 64, por_rango=True)
        assert stats.draws == 3
        assert stats.instances == 3
