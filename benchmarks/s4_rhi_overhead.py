"""Spike S4 — overhead del wrapper RHI sobre wgpu desnudo (Fase 2).

Verifica el contrato del hot path (docs/design/rhi-v1.md): cada método de
pass debe costar ≤0,5 µs sobre la llamada wgpu equivalente. También separa
el coste marginal por pass del coste del submit (deuda declarada de Fase 1).

JSON en la última línea.
"""

import json
import statistics
import time

import numpy as np

from engine.platform import Window, WindowConfig
from engine.rhi import (
    BufferUsage,
    ColorAttachment,
    PipelineDesc,
    TextureFormat,
    TextureUsage,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
    create_graphics_context,
)

K_DRAWS = 2_000
REPS = 30

SHADER = """
@vertex
fn vs(@location(0) pos: vec2f) -> @builtin(position) vec4f {
    return vec4f(pos, 0.0, 1.0);
}
@fragment
fn fs() -> @location(0) vec4f {
    return vec4f(1.0, 0.0, 1.0, 1.0);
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
    with (
        Window(WindowConfig(title="s4", width=320, height=240)) as window,
        create_graphics_context(window) as gfx,
    ):
        target = gfx.create_texture(
            width=64,
            height=64,
            format=TextureFormat.RGBA8_UNORM,
            usage=TextureUsage.RENDER_TARGET,
        )
        tri = np.array([[-1, -1], [3, -1], [-1, 3]], dtype=np.float32)
        vb = gfx.create_buffer(data=tri, usage=BufferUsage.VERTEX)
        ib = gfx.create_buffer(
            data=np.array([0, 1, 2, 0], dtype=np.uint16), usage=BufferUsage.INDEX
        )
        pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=SHADER,
                vertex_layouts=(
                    VertexBufferLayout(
                        stride=8,
                        attributes=(
                            VertexAttribute(location=0, format=VertexFormat.FLOAT32X2, offset=0),
                        ),
                    ),
                ),
                color_formats=(TextureFormat.RGBA8_UNORM,),
            )
        )
        att = (ColorAttachment(target=target),)

        from engine.rhi import IndexFormat

        def record_wrapper() -> None:
            """K draws a través del wrapper RHI (grabación pura, sin submit)."""
            frame = gfx.begin_frame()
            rp = frame.render_pass(colors=att)
            rp.set_pipeline(pipeline)
            rp.set_vertex_buffer(0, vb)
            rp.set_index_buffer(ib, IndexFormat.UINT16)
            t0 = time.perf_counter()
            for _ in range(K_DRAWS):
                rp.draw_indexed(3)
            elapsed = time.perf_counter() - t0
            rp.end()
            frame.finish()
            record_wrapper.last = elapsed  # type: ignore[attr-defined]

        def record_native() -> None:
            """Los mismos K draws directamente sobre el encoder wgpu (bypass)."""
            frame = gfx.begin_frame()
            rp = frame.render_pass(colors=att)
            rp.set_pipeline(pipeline)
            rp.set_vertex_buffer(0, vb)
            rp.set_index_buffer(ib, IndexFormat.UINT16)
            native = rp._native  # poke deliberado: mide el suelo de wgpu-py
            t0 = time.perf_counter()
            for _ in range(K_DRAWS):
                native.draw_indexed(3, 1)
            elapsed = time.perf_counter() - t0
            rp.end()
            frame.finish()
            record_native.last = elapsed  # type: ignore[attr-defined]

        # Pares intercalados (wrapper, nativo) en el mismo instante térmico:
        # la resta de dos fases separadas sería sensible a la deriva de
        # frecuencia de una iGPU de portátil (hallazgo de la revisión).
        for _ in range(3):  # calentamiento no medido
            record_wrapper()
            record_native()
        wrapper_samples: list[float] = []
        native_samples: list[float] = []
        diffs: list[float] = []
        for _ in range(REPS):
            record_wrapper()
            record_native()
            wrapper_samples.append(record_wrapper.last)
            native_samples.append(record_native.last)
            diffs.append(record_wrapper.last - record_native.last)
        wrapper_us = statistics.median(wrapper_samples) * 1e6
        native_us = statistics.median(native_samples) * 1e6
        diff_us = statistics.median(diffs) * 1e6

        # Coste marginal por pass, sin submit (deuda de Fase 1): frames de 8
        # passes vs 1 pass; la diferencia de grabación / 7 = coste por pass.
        def n_passes(n: int) -> float:
            frame = gfx.begin_frame()
            t0 = time.perf_counter()
            for i in range(n):
                frame.render_pass(colors=att, label=f"p{i}").end()
            elapsed = time.perf_counter() - t0
            frame.finish()
            return elapsed

        one = statistics.median([n_passes(1) for _ in range(REPS)]) * 1e6
        eight = statistics.median([n_passes(8) for _ in range(REPS)]) * 1e6

        overhead_per_draw = diff_us / K_DRAWS
        return {
            "spike": "S4",
            "k_draws": K_DRAWS,
            "us_record_wrapper": round(wrapper_us, 1),
            "us_record_native": round(native_us, 1),
            "overhead_us_per_draw": round(overhead_per_draw, 4),
            "contrato_hotpath_05us": overhead_per_draw <= 0.5,
            "us_marginal_per_pass_sin_submit": round((eight - one) / 7, 2),
        }


if __name__ == "__main__":
    r = main()
    print(
        f"S4 · overhead wrapper: {r['overhead_us_per_draw']} µs/draw "
        f"(contrato ≤0.5 µs: {'CUMPLIDO' if r['contrato_hotpath_05us'] else 'NO'}) · "
        f"pass marginal sin submit: {r['us_marginal_per_pass_sin_submit']} µs"
    )
    print(json.dumps(r))
