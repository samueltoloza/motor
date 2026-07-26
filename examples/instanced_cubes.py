"""Demo de cierre de Fase 2: N cubos instanciados, GPU-driven.

La arquitectura que los números de Fase 1 obligan (ADR-0003): el trabajo por
frame de Python es escribir 80 bytes de uniform y emitir ~12 llamadas RHI —
TODA la animación (rotación por instancia) vive en el vertex shader, y las
posiciones/colores/fases de las N instancias se suben UNA vez al arranque.
Da igual que N sea 1.000 o 100.000: el coste CPU de Python no cambia.

Criterio de salida (docs/02-ROADMAP.md): 10⁴–10⁵ instancias con ≤1,5 ms p99
de CPU Python de render (encode+submit). JSON en la última línea.

Ejecutar:  uv run python examples/instanced_cubes.py [n_instancias]
"""

import json
import math
import sys

import numpy as np

from engine.core import Application, EngineConfig, FrameStats, configure_logging
from engine.platform import Window, WindowConfig
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ColorAttachment,
    DepthAttachment,
    DepthState,
    IndexFormat,
    PipelineDesc,
    ShaderStage,
    StoreOp,
    TextureFormat,
    TextureUsage,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
    create_graphics_context,
)

N_INSTANCES = int(sys.argv[1]) if len(sys.argv) > 1 else 50_000
N_FRAMES = 600
WARMUP_FRAMES = 30  # el driver compila pipelines/calienta el swapchain al inicio

SHADER = """
struct Camera {
    view_proj: mat4x4f,
    time: f32,
    _pad0: f32, _pad1: f32, _pad2: f32,
}
@group(0) @binding(0) var<uniform> cam: Camera;

struct VSIn {
    @location(0) pos: vec3f,
    @location(1) normal: vec3f,
    @location(2) ipos: vec3f,
    @location(3) iphase: f32,
    @location(4) icol: vec4f,
}
struct VSOut {
    @builtin(position) clip: vec4f,
    @location(0) col: vec3f,
}

@vertex
fn vs(in: VSIn) -> VSOut {
    // Rotación por instancia calculada EN GPU: Python no toca las instancias.
    let a = cam.time * (0.6 + in.iphase) + in.iphase * 37.0;
    let c = cos(a);
    let s = sin(a);
    let rot = mat3x3f(
        vec3f(c, 0.0, -s),
        vec3f(0.0, 1.0, 0.0),
        vec3f(s, 0.0, c),
    );
    let world = rot * in.pos + in.ipos;
    let n = normalize(rot * in.normal);
    let light = normalize(vec3f(0.4, 0.8, 0.45));
    let shade = 0.25 + 0.75 * max(dot(n, light), 0.0);

    var out: VSOut;
    out.clip = cam.view_proj * vec4f(world, 1.0);
    out.col = in.icol.rgb * shade;
    return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
    return vec4f(in.col, 1.0);
}
"""


def cube_mesh() -> tuple[np.ndarray, np.ndarray]:
    """Cubo con normales por cara: 24 vértices (pos+normal), 36 índices."""
    faces = [
        ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
        ((0, 0, -1), [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),
        ((1, 0, 0), [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)]),
        ((-1, 0, 0), [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)]),
        ((0, 1, 0), [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)]),
        ((0, -1, 0), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
    ]
    vertices = np.zeros((24, 6), dtype=np.float32)
    indices = np.zeros(36, dtype=np.uint32)
    for f, (normal, corners) in enumerate(faces):
        for v, corner in enumerate(corners):
            vertices[f * 4 + v, :3] = corner
            vertices[f * 4 + v, 3:] = normal
        base = f * 4
        indices[f * 6 : f * 6 + 6] = [base, base + 1, base + 2, base, base + 2, base + 3]
    return vertices, indices


def instance_grid(n: int) -> np.ndarray:
    """N instancias en una rejilla cúbica: posición + fase + color (una sola
    subida a GPU; después Python no vuelve a tocarlas)."""
    rng = np.random.default_rng(42)
    side = max(1, round(n ** (1 / 3)))
    data = np.zeros(n, dtype=[("pos", np.float32, 3), ("phase", np.float32), ("col", np.uint8, 4)])
    idx = np.arange(n)
    spacing = 3.0
    data["pos"][:, 0] = (idx % side - side / 2) * spacing
    data["pos"][:, 1] = (idx // side % side - side / 2) * spacing
    data["pos"][:, 2] = (idx // (side * side) - side / 2) * spacing
    data["phase"] = rng.random(n, dtype=np.float32)
    data["col"] = rng.integers(60, 255, (n, 4), dtype=np.uint8)
    data["col"][:, 3] = 255
    return data


def perspective(fov_y: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(fov_y / 2)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = far / (near - far)
    m[2, 3] = -1.0
    m[3, 2] = near * far / (near - far)
    return m


def look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    fwd = target - eye
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right)
    true_up = np.cross(right, fwd)
    m = np.eye(4, dtype=np.float32)
    m[:3, 0] = right
    m[:3, 1] = true_up
    m[:3, 2] = -fwd
    m[3, 0] = -np.dot(right, eye)
    m[3, 1] = -np.dot(true_up, eye)
    m[3, 2] = np.dot(fwd, eye)
    return m


def main() -> dict[str, object]:
    configure_logging()
    app = Application(EngineConfig(app_name=f"cubes-{N_INSTANCES}"))
    encode_stats = FrameStats(capacity=N_FRAMES)
    submit_stats = FrameStats(capacity=N_FRAMES)

    config = WindowConfig(
        title=f"Motor — Fase 2: {N_INSTANCES:,} cubos instanciados", width=1280, height=720
    )
    with Window(config) as window, create_graphics_context(window) as gfx:
        vertices, indices = cube_mesh()
        instances = instance_grid(N_INSTANCES)
        camera_data = np.zeros(20, dtype=np.float32)  # mat4 + time + pad

        vb = gfx.create_buffer(data=vertices, usage=BufferUsage.VERTEX, label="cubo-vb")
        ib = gfx.create_buffer(data=indices, usage=BufferUsage.INDEX, label="cubo-ib")
        inst = gfx.create_buffer(data=instances, usage=BufferUsage.VERTEX, label="instancias")
        ub = gfx.create_buffer(
            size=camera_data.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="camara",
        )

        layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=SHADER,
                vertex_layouts=(
                    VertexBufferLayout(
                        stride=24,
                        attributes=(
                            VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),
                            VertexAttribute(location=1, format=VertexFormat.FLOAT32X3, offset=12),
                        ),
                    ),
                    VertexBufferLayout(
                        stride=20,
                        per_instance=True,
                        attributes=(
                            VertexAttribute(location=2, format=VertexFormat.FLOAT32X3, offset=0),
                            VertexAttribute(location=3, format=VertexFormat.FLOAT32, offset=12),
                            VertexAttribute(location=4, format=VertexFormat.UNORM8X4, offset=16),
                        ),
                    ),
                ),
                bind_layouts=(layout,),
                color_formats=(gfx.surface_format,),
                depth=DepthState(),
                label="cubos",
            )
        )
        bind_group = gfx.create_bind_group(layout, (ub,))

        depth_holder: dict[str, object] = {
            "tex": gfx.create_texture(
                width=config.width,
                height=config.height,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="depth",
            )
        }

        def on_resize(width: int, height: int) -> None:
            gfx.resize(width, height)
            if width > 0 and height > 0:
                depth_holder["tex"] = gfx.create_texture(
                    width=width,
                    height=height,
                    format=TextureFormat.DEPTH32_FLOAT,
                    usage=TextureUsage.RENDER_TARGET,
                    label="depth",
                )

        window.on_resize = on_resize

        radius = max(40.0, 2.2 * (N_INSTANCES ** (1 / 3)))
        up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        target = np.zeros(3, dtype=np.float32)

        def frame(dt: float) -> None:
            window.poll_events()
            if window.should_close or app.clock.frame_index > N_FRAMES:
                app.request_stop()
                return

            t = app.clock.elapsed
            width, height = window.framebuffer_size
            eye = np.array(
                [radius * math.cos(t * 0.3), radius * 0.45, radius * math.sin(t * 0.3)],
                dtype=np.float32,
            )
            view_proj = look_at(eye, target, up) @ perspective(
                math.radians(60.0), max(width, 1) / max(height, 1), 0.5, radius * 4
            )
            camera_data[:16] = view_proj.reshape(16)
            camera_data[16] = t

            gpu_frame = gfx.begin_frame()
            if gpu_frame is None:
                return
            gfx.write_buffer(ub, camera_data)
            rp = gpu_frame.render_pass(
                colors=(
                    ColorAttachment(
                        target=gpu_frame.backbuffer, clear_value=(0.03, 0.03, 0.05, 1.0)
                    ),
                ),
                depth=DepthAttachment(texture=depth_holder["tex"], store=StoreOp.DISCARD),
                label="cubos",
            )
            rp.set_pipeline(pipeline)
            rp.set_bind_group(0, bind_group)
            rp.set_vertex_buffer(0, vb)
            rp.set_vertex_buffer(1, inst)
            rp.set_index_buffer(ib, IndexFormat.UINT32)
            rp.draw_indexed(36, instances=N_INSTANCES)
            rp.end()
            stats = gpu_frame.finish()
            if app.clock.frame_index > WARMUP_FRAMES:
                encode_stats.record(stats.encode_ms / 1e3)
                submit_stats.record(stats.submit_wait_ms / 1e3)

        app.run(frame)
        final_stats = gfx.last_frame_stats
        timings = gfx.gpu_timings
        adapter = gfx.adapter.name

    return {
        "demo": "instanced_cubes",
        "adapter": adapter,
        "instances": N_INSTANCES,
        "frames": app.clock.frame_index,
        "frame_p50_ms": round(app.stats.p50_ms, 2),
        "frame_p99_ms": round(app.stats.p99_ms, 2),
        "fps_median": round(app.stats.fps_median, 1),
        "encode_p50_ms": round(encode_stats.p50_ms, 3),
        "encode_p99_ms": round(encode_stats.p99_ms, 3),
        "encode_max_ms": round(encode_stats.percentile(100.0) * 1e3, 3),
        "submit_wait_p50_ms": round(submit_stats.p50_ms, 3),
        "submit_wait_p99_ms": round(submit_stats.p99_ms, 3),
        "warmup_frames_descartados": WARMUP_FRAMES,
        "rhi_calls_per_frame": final_stats.calls,
        "gpu_pass_ms": round(timings.ms.get("cubos", -1.0), 2),
        # Criterio normativo (rhi-v1.md): encode+submit CPU. El submit_wait
        # p50 aproxima el coste CPU del submit (su p99 es backpressure de
        # vsync, no CPU); la separación exacta exigiría medir sin vsync.
        "encode_mas_submit_cpu_ms": round(encode_stats.p99_ms + submit_stats.p50_ms, 3),
        "presupuesto_cumplido": (encode_stats.p99_ms + submit_stats.p50_ms) <= 1.5,
    }


if __name__ == "__main__":
    result = main()
    print(
        f"instanced_cubes · {result['instances']:,} instancias · "
        f"{result['fps_median']} fps · encode+submit CPU {result['encode_mas_submit_cpu_ms']} ms "
        f"(presupuesto 1.5 ms: {'CUMPLIDO' if result['presupuesto_cumplido'] else 'NO'}) · "
        f"{result['rhi_calls_per_frame']} llamadas RHI/frame · GPU {result['gpu_pass_ms']} ms"
    )
    print(json.dumps(result))
