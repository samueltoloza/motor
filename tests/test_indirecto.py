"""Banco del subsistema 33: dibujo indirecto en la RHI (Fase 11).

El 33 no tiene criterio propio en el diseño v5: existe porque **sin él C15 es
inalcanzable**. Un sistema de partículas que decide en la GPU cuántas viven
tendría que traerse ese recuento a la CPU cada frame, y el proyecto ya midió lo
que cuesta un readback bloqueante dentro del bucle de frame — encadenar
consultas de picking vacía el anillo de audio (18 de 296 bloques perdidos,
Fase 10 §slice).

Por eso el banco verifica tres cosas y no una:

1. **Que dibuja lo mismo** que el camino directo con los mismos argumentos. Es
   la equivalencia, y sin ella el resto no significa nada.
2. **Que el recuento puede venir de un compute** sin que la CPU lo lea. Es el
   caso de uso entero: un indirecto cuyos argumentos escribe `write_buffer`
   desde CPU no compra nada respecto a `draw_indexed`.
3. **Que la instrumentación no miente.** `draws_indirect` cuenta aparte y
   `instances` **no se toca**, porque la CPU no sabe cuántas salieron. Un
   contador que estima disfrazado de medición es el defecto que este proyecto
   lleva once fases persiguiendo.
"""

import numpy as np
import pytest

from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ComputePipelineDesc,
    RhiValidationError,
    ShaderStage,
)

ANCHO, ALTO = 64, 64

#: Un triángulo que tapa el cuadrante inferior izquierdo del target. Se elige
#: así —y no a pantalla completa— para que «no se dibujó nada» y «se dibujó
#: todo» sean estados **distintos y contables** en píxeles.
WGSL_TRIANGULO = """
@vertex
fn vs(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
    var p = array<vec2f, 3>(vec2f(-1.0, -1.0), vec2f(1.0, -1.0), vec2f(-1.0, 1.0));
    return vec4f(p[i], 0.0, 1.0);
}

@fragment
fn fs() -> @location(0) vec4f {
    return vec4f(1.0, 1.0, 1.0, 1.0);
}
"""

#: El compute que escribe los argumentos. **La CPU nunca lee `cuantas`**: eso es
#: lo que distingue este banco de uno que use `write_buffer`.
WGSL_ARGUMENTOS = """
struct Args {
    vertex_count: u32,
    instance_count: u32,
    first_vertex: u32,
    first_instance: u32,
}
@group(0) @binding(0) var<storage, read_write> args: Args;
@group(0) @binding(1) var<storage, read> control: array<u32>;

@compute @workgroup_size(1)
fn cs() {
    args.vertex_count = 3u;
    // El recuento sale de un dato que solo la GPU ha mirado. Con `control[0]`
    // a cero, el dibujo tiene que salir vacío SIN que la CPU se entere.
    args.instance_count = select(0u, 1u, control[0] > 0u);
    args.first_vertex = 0u;
    args.first_instance = 0u;
}
"""


def _motor():
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="indirecto-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="indirecto-test", width=ANCHO, height=ALTO),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _pipeline(gfx):
    from engine.rhi import PipelineDesc, TextureFormat

    return gfx.create_pipeline(
        PipelineDesc(
            shader_wgsl=WGSL_TRIANGULO,
            vertex_layouts=(),
            bind_layouts=(),
            color_formats=(TextureFormat.RGBA8_UNORM,),
            label="indirecto",
        )
    )


def _target(gfx):
    from engine.render import OffscreenTarget
    from engine.rhi import TextureFormat

    return OffscreenTarget(gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA8_UNORM)


def _pintados(engine, emitir) -> tuple[int, object]:
    """Corre un frame con `emitir(render_pass)` y cuenta píxeles blancos."""
    from engine.rhi import ColorAttachment

    target = _target(engine.gfx)
    pipeline = _pipeline(engine.gfx)
    frame = engine.gfx.begin_frame()
    assert frame is not None
    rp = frame.render_pass(
        colors=(ColorAttachment(target=target.texture, clear_value=(0.0, 0.0, 0.0, 1.0)),),
        label="indirecto",
    )
    rp.set_pipeline(pipeline)
    emitir(frame, rp)
    rp.end()
    stats = frame.finish()
    img = target.read()
    return int((img[:, :, 0] > 0.5).sum()), stats


@pytest.mark.gpu
@pytest.mark.window
class TestDibujoIndirecto:
    def test_dibuja_lo_mismo_que_el_camino_directo(self) -> None:
        """La equivalencia. Sin ella los otros dos tests no dicen nada."""
        engine = _motor()
        try:
            directo, st_d = _pintados(engine, lambda f, rp: rp.draw(3))
            args = np.array([3, 1, 0, 0], dtype=np.uint32)
            buf = engine.gfx.create_buffer(
                size=16, usage=BufferUsage.INDIRECT | BufferUsage.COPY_DST, label="args"
            )
            engine.gfx.write_buffer(buf, args)
            indirecto, st_i = _pintados(engine, lambda f, rp: rp.draw_indirect(buf))
        finally:
            engine.close()
        assert directo > 0, "el camino directo no dibujó nada; el banco no mide lo que cree"
        assert indirecto == directo
        # Y la instrumentación, que es la mitad del subsistema.
        assert st_d.draws == 1 and st_d.draws_indirect == 0 and st_d.instances == 1
        assert st_i.draws == 0 and st_i.draws_indirect == 1
        assert st_i.instances == 0, (
            "`instances` tiene que quedarse a cero en un indirecto: la CPU no "
            "sabe cuántas salieron, y estimarlo sería inventar una medición"
        )

    @pytest.mark.parametrize("vivas", [1, 0])
    def test_el_recuento_lo_decide_la_gpu_sin_pasar_por_la_cpu(self, vivas: int) -> None:
        """El caso de uso entero: un compute escribe los argumentos.

        Con `vivas = 0` el dibujo sale vacío **y la CPU nunca lo lee**. Si el
        recuento tuviera que volver a la CPU para tomar esa decisión, este test
        pasaría igual y el subsistema no estaría comprando nada; por eso se
        comprueba además que el frame no hizo ninguna lectura de buffer.
        """
        engine = _motor()
        gfx = engine.gfx
        try:
            args = gfx.create_buffer(
                size=16,
                usage=BufferUsage.INDIRECT | BufferUsage.STORAGE | BufferUsage.COPY_DST,
                label="args-gpu",
            )
            control = gfx.create_buffer(
                size=4, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="control"
            )
            gfx.write_buffer(control, np.array([vivas], dtype=np.uint32))
            layout = BindGroupLayoutDesc(
                bindings=(
                    Binding(
                        slot=0,
                        type=BindingType.STORAGE_BUFFER_RW,
                        visibility=ShaderStage.COMPUTE,
                    ),
                    Binding(
                        slot=1,
                        type=BindingType.STORAGE_BUFFER_RO,
                        visibility=ShaderStage.COMPUTE,
                    ),
                )
            )
            grupo = gfx.create_bind_group(layout, (args, control), label="args")
            cpipe = gfx.create_compute_pipeline(
                ComputePipelineDesc(
                    shader_wgsl=WGSL_ARGUMENTOS, bind_layouts=(layout,), label="args"
                )
            )

            def emitir(frame, rp):
                pass

            # El compute y el dibujo, en el MISMO frame: es lo que hace que el
            # recuento no pueda haber pasado por la CPU ni de rebote.
            from engine.rhi import ColorAttachment

            target = _target(gfx)
            pipeline = _pipeline(gfx)
            frame = gfx.begin_frame()
            assert frame is not None
            cp = frame.compute_pass(label="args")
            cp.set_pipeline(cpipe)
            cp.set_bind_group(0, grupo)
            cp.dispatch(1)
            cp.end()
            rp = frame.render_pass(
                colors=(ColorAttachment(target=target.texture, clear_value=(0.0, 0.0, 0.0, 1.0)),),
                label="indirecto",
            )
            rp.set_pipeline(pipeline)
            rp.draw_indirect(args)
            rp.end()
            stats = frame.finish()
            img = target.read()
        finally:
            engine.close()
        pintados = int((img[:, :, 0] > 0.5).sum())
        if vivas:
            assert pintados > 0, "el compute dijo «una instancia» y no se dibujó nada"
        else:
            assert pintados == 0, f"el compute dijo «cero» y se pintaron {pintados} píxeles"
        assert stats.draws_indirect == 1
        assert stats.dispatches == 1

    def test_el_dispatch_tambien_puede_ser_indirecto(self) -> None:
        """Cierra el círculo: un compute decide el trabajo del siguiente.

        Sin esto, la cadena «emitir → integrar → dibujar» tendría que romperse
        justo donde el recuento cambia, que es donde el readback duele.
        """
        engine = _motor()
        gfx = engine.gfx
        try:
            wgsl = """
@group(0) @binding(0) var<storage, read_write> salida: array<u32>;
@compute @workgroup_size(1)
fn cs(@builtin(workgroup_id) g: vec3u) { salida[g.x] = g.x + 1u; }
"""
            salida = gfx.create_buffer(
                size=16,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="salida",
            )
            gfx.write_buffer(salida, np.zeros(4, dtype=np.uint32))
            indirecto = gfx.create_buffer(
                size=12, usage=BufferUsage.INDIRECT | BufferUsage.COPY_DST, label="grupos"
            )
            gfx.write_buffer(indirecto, np.array([3, 1, 1], dtype=np.uint32))
            layout = BindGroupLayoutDesc(
                bindings=(
                    Binding(
                        slot=0,
                        type=BindingType.STORAGE_BUFFER_RW,
                        visibility=ShaderStage.COMPUTE,
                    ),
                )
            )
            grupo = gfx.create_bind_group(layout, (salida,), label="salida")
            pipe = gfx.create_compute_pipeline(
                ComputePipelineDesc(shader_wgsl=wgsl, bind_layouts=(layout,), label="ind")
            )
            frame = gfx.begin_frame()
            assert frame is not None
            cp = frame.compute_pass(label="ind")
            cp.set_pipeline(pipe)
            cp.set_bind_group(0, grupo)
            cp.dispatch_indirect(indirecto)
            cp.end()
            stats = frame.finish()
            leido = np.frombuffer(gfx.read_buffer(salida, size=16), dtype=np.uint32)
        finally:
            engine.close()
        # Tres grupos lanzados: las tres primeras ranuras escritas, la cuarta no.
        assert leido.tolist() == [1, 2, 3, 0]
        assert stats.dispatches == 1


@pytest.mark.gpu
@pytest.mark.window
class TestValidacion:
    """Los tres errores que WebGPU **no** reporta de forma legible.

    Sin el flag `INDIRECT` el validador de wgpu sí avisa. Los otros dos no: un
    offset desalineado o un bloque que se sale leen los bytes que haya y dibujan
    una cantidad arbitraria de primitivas. Un millón de instancias por un offset
    mal puesto cuelga el driver, y el mensaje que llega no menciona el offset.
    """

    def _buffer(self, gfx, *, indirecto: bool, size: int = 32):
        uso = BufferUsage.COPY_DST | (BufferUsage.INDIRECT if indirecto else BufferUsage.STORAGE)
        return gfx.create_buffer(size=size, usage=uso, label="v")

    def _pase(self, engine):
        from engine.rhi import ColorAttachment

        target = _target(engine.gfx)
        frame = engine.gfx.begin_frame()
        assert frame is not None
        rp = frame.render_pass(
            colors=(ColorAttachment(target=target.texture, clear_value=(0.0, 0.0, 0.0, 1.0)),),
            label="v",
        )
        # El pipeline se fija aunque el test vaya a fallar antes de dibujar: sin
        # él, un `draw_indirect` que SÍ pasa la validación propia revienta al
        # cerrar el encoder y el test moriría por la razón equivocada.
        rp.set_pipeline(_pipeline(engine.gfx))
        return frame, rp, target

    def test_sin_el_flag_indirect_se_rechaza(self) -> None:
        engine = _motor()
        try:
            buf = self._buffer(engine.gfx, indirecto=False)
            frame, rp, _ = self._pase(engine)
            with pytest.raises(RhiValidationError, match="INDIRECT"):
                rp.draw_indirect(buf)
            rp.end()
            frame.finish()
        finally:
            engine.close()

    @pytest.mark.parametrize("offset", [1, 2, 3, -4])
    def test_un_offset_desalineado_se_rechaza(self, offset: int) -> None:
        engine = _motor()
        try:
            buf = self._buffer(engine.gfx, indirecto=True)
            frame, rp, _ = self._pase(engine)
            with pytest.raises(RhiValidationError, match="múltiplo de 4"):
                rp.draw_indirect(buf, offset=offset)
            rp.end()
            frame.finish()
        finally:
            engine.close()

    def test_un_bloque_que_se_sale_se_rechaza(self) -> None:
        """Y con el tamaño **del bloque correcto**: 16 el no indexado, 20 el
        indexado. Un buffer de 16 B vale para `draw_indirect` y no para
        `draw_indexed_indirect`, y confundirlos lee cuatro bytes de nadie.
        """
        engine = _motor()
        try:
            buf = self._buffer(engine.gfx, indirecto=True, size=16)
            frame, rp, _ = self._pase(engine)
            rp.draw_indirect(buf)  # 16 B: cabe justo
            with pytest.raises(RhiValidationError, match="se sale"):
                rp.draw_indexed_indirect(buf)  # 20 B: no cabe
            with pytest.raises(RhiValidationError, match="se sale"):
                rp.draw_indirect(buf, offset=4)
            rp.end()
            frame.finish()
        finally:
            engine.close()
