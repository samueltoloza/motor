"""Spike S2 — coste por llamada de la API wgpu-py y features expuestas (Fase 1).

Responde dos preguntas del ADR-0003:
1. ¿Cuántos µs cuesta cada llamada real de wgpu-py en esta máquina? (De ahí
   sale el presupuesto de llamadas por frame de la Constitución §4.)
2. ¿Qué features del diseño GPU-driven (multi-draw indirect, push constants,
   binding arrays, timestamps, mesh shading) expone realmente el adaptador
   a través del binding Python?

Todo se mide en CPU Python (coste de grabación/emisión), que es lo que
consume el presupuesto del frame; el trabajo GPU va aparte. Render offscreen:
no necesita ventana. JSON en la última línea.
"""

from __future__ import annotations

import json
import statistics
import time

import wgpu

K_DRAWS = 2_000
REPS = 40

INTERESTING_FEATURES = [
    # spec WebGPU
    "timestamp-query",
    "indirect-first-instance",
    # extensiones nativas de wgpu (ADR-0003, feature bits de la RHI)
    "multi-draw-indirect",
    "multi-draw-indirect-count",
    "push-constants",
    "texture-binding-array",
    "buffer-binding-array",
    "partially-bound-binding-array",
    "sampled-texture-and-storage-buffer-array-non-uniform-indexing",
    "mesh-shader",
    "experimental-mesh-shader",
]

SHADER = """
@vertex
fn vs(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
    let x = f32(i32(i) - 1);
    let y = f32(i32(i & 1u) * 2 - 1);
    return vec4f(x, y, 0.0, 1.0);
}
@fragment
fn fs() -> @location(0) vec4f {
    return vec4f(0.1, 0.4, 0.8, 1.0);
}
"""


def median_us(fn, reps: int = REPS) -> float:
    samples = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - t0)
    return statistics.median(samples) * 1e6


def main() -> dict[str, object]:
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    available = set(adapter.features)
    wanted = [f for f in INTERESTING_FEATURES if f in available]
    device = adapter.request_device_sync(required_features=wanted)
    queue = device.queue

    target = device.create_texture(
        size=(256, 256, 1),
        format=wgpu.TextureFormat.rgba8unorm,
        usage=wgpu.TextureUsage.RENDER_ATTACHMENT,
    )
    view = target.create_view()
    shader = device.create_shader_module(code=SHADER)
    pipeline = device.create_render_pipeline(
        layout=device.create_pipeline_layout(bind_group_layouts=[]),
        vertex={"module": shader, "entry_point": "vs"},
        fragment={
            "module": shader,
            "entry_point": "fs",
            "targets": [{"format": wgpu.TextureFormat.rgba8unorm}],
        },
        primitive={"topology": wgpu.PrimitiveTopology.triangle_list},
    )
    attachment = {
        "view": view,
        "clear_value": (0, 0, 0, 1),
        "load_op": wgpu.LoadOp.clear,
        "store_op": wgpu.StoreOp.store,
    }
    small_buf = device.create_buffer(
        size=256, usage=wgpu.BufferUsage.COPY_DST | wgpu.BufferUsage.UNIFORM
    )
    payload = bytes(256)

    # --- costes unitarios -------------------------------------------------
    t_encoder = median_us(device.create_command_encoder)

    def empty_pass() -> None:
        enc = device.create_command_encoder()
        rp = enc.begin_render_pass(color_attachments=[attachment])
        rp.end()
        queue.submit([enc.finish()])

    t_empty_pass_submit = median_us(empty_pass)

    def k_draws() -> None:
        enc = device.create_command_encoder()
        rp = enc.begin_render_pass(color_attachments=[attachment])
        rp.set_pipeline(pipeline)
        for _ in range(K_DRAWS):
            rp.draw(3)
        rp.end()
        queue.submit([enc.finish()])

    t_k_draws = median_us(k_draws, reps=10)
    t_per_draw = (t_k_draws - t_empty_pass_submit) / K_DRAWS

    # Render bundle: se graba una vez, se re-emite cada frame (ADR-0003).
    bundle_enc = device.create_render_bundle_encoder(color_formats=[wgpu.TextureFormat.rgba8unorm])
    bundle_enc.set_pipeline(pipeline)
    for _ in range(K_DRAWS):
        bundle_enc.draw(3)
    bundle = bundle_enc.finish()

    def replay_bundle() -> None:
        enc = device.create_command_encoder()
        rp = enc.begin_render_pass(color_attachments=[attachment])
        rp.execute_bundles([bundle])
        rp.end()
        queue.submit([enc.finish()])

    t_bundle_replay = median_us(replay_bundle)
    t_write_small = median_us(lambda: queue.write_buffer(small_buf, 0, payload))

    return {
        "spike": "S2",
        "adapter": adapter.summary,
        "features_available": sorted(available),
        "features_interesting_present": wanted,
        "features_interesting_missing": [f for f in INTERESTING_FEATURES if f not in available],
        "us_create_encoder": round(t_encoder, 2),
        "us_empty_pass_and_submit": round(t_empty_pass_submit, 2),
        "us_per_recorded_draw": round(t_per_draw, 3),
        "us_replay_bundle_2000_draws": round(t_bundle_replay, 2),
        "us_write_buffer_256B": round(t_write_small, 2),
        "k_draws": K_DRAWS,
        "draws_affordable_in_1_5ms_recorded": int(1_500 / t_per_draw) if t_per_draw > 0 else None,
    }


if __name__ == "__main__":
    r = main()
    print(f"S2 · {r['adapter']}")
    print(
        f"  draw grabado: {r['us_per_recorded_draw']} µs → "
        f"{r['draws_affordable_in_1_5ms_recorded']:,} draws en 1.5 ms; "
        f"bundle de {r['k_draws']} draws re-emitido: {r['us_replay_bundle_2000_draws']} µs"
    )
    print(f"  presentes: {r['features_interesting_present']}")
    print(f"  ausentes:  {r['features_interesting_missing']}")
    print(json.dumps(r))
