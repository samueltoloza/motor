"""Demo de cierre de Fase 1: ventana + clear animado vía RHI v0.

Valida la cadena completa Window→RHI→present y mide el criterio de salida
del roadmap: 60 fps estables con p99 registrado. Se cierra sola tras N
frames (o antes si cierras la ventana). JSON en la última línea.

Ejecutar: uv run python examples/clear_window.py
"""

import json
import math

from engine.core import Application, EngineConfig, configure_logging
from engine.platform import Window, WindowConfig
from engine.rhi import create_graphics_context

N_FRAMES = 600


def main() -> dict[str, object]:
    configure_logging()
    app = Application(EngineConfig(app_name="clear-window"))

    with (
        Window(WindowConfig(title="Motor — Fase 1: clear vía RHI v0")) as window,
        create_graphics_context(window) as gfx,
    ):
        window.on_resize = gfx.resize  # la ventana notifica, la RHI reconfigura

        def frame(dt: float) -> None:
            window.poll_events()
            if window.should_close or app.clock.frame_index > N_FRAMES:
                app.request_stop()
                return
            t = app.clock.elapsed
            gfx.render_clear(
                (
                    0.5 + 0.5 * math.sin(t * 0.9),
                    0.5 + 0.5 * math.sin(t * 0.7 + 2.1),
                    0.5 + 0.5 * math.sin(t * 0.5 + 4.2),
                    1.0,
                )
            )

        app.run(frame)
        adapter = gfx.adapter

    return {
        "demo": "clear_window",
        "frames": app.clock.frame_index,
        "adapter": adapter.name,
        "backend": adapter.backend,
        "features": str(adapter.features),
        "p50_ms": round(app.stats.p50_ms, 2),
        "p99_ms": round(app.stats.p99_ms, 2),
        "fps_median": round(app.stats.fps_median, 1),
    }


if __name__ == "__main__":
    result = main()
    print(
        f"clear_window · {result['frames']} frames · p50 {result['p50_ms']} ms · "
        f"p99 {result['p99_ms']} ms · {result['fps_median']} fps"
    )
    print(json.dumps(result))
