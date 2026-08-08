"""S24 — coste de las partículas GPU-driven (criterios C15/C16, Fase 11).

C15 exige publicar el coste por partícula y el recuento de bytes de readback.
C16 lo necesita como insumo: el coste por partícula sin un presupuesto de GPU al
lado no es una puerta, es una curiosidad.

Se miden tres cosas y una de ellas es el sabotaje:

1. **GPU por frame**, por pase (`particulas-sim` y `particulas`), a varias
   escalas. Sale de `drain_gpu_timings`, no del reloj de pared: la Fase 10
   midió que cronometrar un pase con el reloj de `step` mide el **vsync**
   (16,59 contra 16,51 ms).
2. **CPU por frame** del camino sano, que es lo que la CPU paga por no
   preguntar: dos `write_buffer` de uniformes y tres llamadas de encode.
3. **El sabotaje**: leer el contador de vivas cada frame. Es un `read_buffer`
   bloqueante de 16 B, y el proyecto ya sabe que el tamaño no es lo que cuesta
   — cuesta la sincronización.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s24_particulas [capacidades...]`
"""

import json
import statistics
import sys
import time

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.platform import WindowConfig
from engine.render import OffscreenTarget, look_to, orthographic
from engine.render.particles import ParticleFeature
from engine.render.passes import RenderDestination
from engine.rhi import ColorAttachment, TextureFormat
from engine.runtime import Engine

ANCHO, ALTO = 640, 360
DT = 1.0 / 60.0
FRAMES = 120
CALENTAMIENTO = 20


def _motor():
    engine = Engine(
        EngineConfig(app_name="s24", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="s24", width=ANCHO, height=ALTO),
        headless=False,
    )
    engine.start(scene=lambda w: None)
    return engine


def _sistema(engine, capacidad: int):
    target = OffscreenTarget(engine.gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA8_UNORM)
    f = ParticleFeature(
        engine.gfx,
        capacidad=capacidad,
        emision_por_segundo=capacidad / 2.0,
        vida_inicial=2.0,
    )
    f.build(
        None,
        RenderDestination(
            color_formats=(TextureFormat.RGBA8_UNORM,), depth=None, width=ANCHO, height=ALTO
        ),
    )
    vista = look_to(
        np.array([0.0, 20.0, 0.0], dtype=np.float32),
        np.array([0.0, -1.0, 0.0], dtype=np.float32),
        np.array([0.0, 0.0, -1.0], dtype=np.float32),
    )
    proj = orthographic(-20.0, 20.0, -20.0, 20.0, 0.01, 60.0)
    f.set_camera((vista @ proj).astype(np.float32), (0.0, 20.0, 0.0), (1, 0, 0), (0, 0, -1))
    return f, target


def _correr(engine, f, target, *, leer: bool) -> dict:
    """`FRAMES` frames. `leer=True` es el sabotaje de C15."""
    gpu: dict[str, list[float]] = {}
    cpu: list[float] = []
    for i in range(CALENTAMIENTO + FRAMES):
        t0 = time.perf_counter()
        frame = engine.gfx.begin_frame()
        if frame is None:
            continue
        f.extract(frame)
        cp = frame.compute_pass(label="particulas-sim")
        f.simular(cp, DT)
        cp.end()
        rp = frame.render_pass(
            colors=(ColorAttachment(target=target.texture, clear_value=(0.0, 0.0, 0.0, 1.0)),),
            label="particulas",
        )
        f.render(rp)
        rp.end()
        frame.finish()
        if leer:
            f.vivas_leyendo_la_gpu()
        dt_cpu = (time.perf_counter() - t0) * 1e3
        # Las muestras de GPU se drenan SIEMPRE, pero solo se apuntan pasado el
        # calentamiento. `drain_gpu_timings` resuelve con 1–3 frames de latencia
        # y no drenarlas dejaría la cola creciendo hasta su cota.
        muestras = engine.gfx.drain_gpu_timings()
        if i >= CALENTAMIENTO:
            cpu.append(dt_cpu)
            for m in muestras:
                for etiqueta, ms in m.ms.items():
                    gpu.setdefault(etiqueta, []).append(ms)
    return {
        "cpu_p50_ms": round(statistics.median(cpu), 4) if cpu else None,
        "cpu_p99_ms": round(sorted(cpu)[int(0.99 * len(cpu)) - 1], 4) if cpu else None,
        "gpu_por_pase_p50_ms": {k: round(statistics.median(v), 4) for k, v in sorted(gpu.items())},
        "gpu_total_p50_ms": round(sum(statistics.median(v) for v in gpu.values()), 4),
        "muestras_gpu": {k: len(v) for k, v in sorted(gpu.items())},
        "bytes_readback": f.bytes_readback,
    }


def _medir(capacidad: int) -> dict:
    fila: dict = {"capacidad": capacidad}
    for nombre, leer in (("sano", False), ("sabotaje_lee_el_recuento", True)):
        engine = _motor()
        try:
            f, target = _sistema(engine, capacidad)
            fila[nombre] = _correr(engine, f, target, leer=leer)
            if not leer:
                # Una sola lectura al final, FUERA de la ventana medida, para
                # decir cuántas partículas había de verdad. Un coste por
                # partícula calculado sobre la capacidad y no sobre las vivas
                # sería un coste por partícula que nadie simuló.
                fila["vivas_al_final"] = f.vivas_leyendo_la_gpu()
        finally:
            engine.close()
    vivas = max(fila.get("vivas_al_final") or 0, 1)
    sano = fila["sano"]
    fila["ns_de_gpu_por_particula"] = round(sano["gpu_total_p50_ms"] * 1e6 / vivas, 2)
    fila["sobrecoste_del_sabotaje_ms"] = round(
        (fila["sabotaje_lee_el_recuento"]["cpu_p50_ms"] or 0.0) - (sano["cpu_p50_ms"] or 0.0), 4
    )
    return fila


def main() -> int:
    escalas = [int(x) for x in sys.argv[1:]] or [10_000, 100_000]
    salida = {
        "estado_termico": "no controlado; portatil pasivo",
        "resolucion": [ANCHO, ALTO],
        "nota": (
            "GPU por drain_gpu_timings, no por reloj de pared: cronometrar un "
            "pase con el reloj de step mide el vsync (Fase 10). El coste por "
            "particula se divide entre las VIVAS medidas, no entre la capacidad."
        ),
        "limitacion_declarada": (
            "sobrecoste_del_sabotaje_ms NO esta pareado: los dos brazos corren "
            "en motores distintos y consecutivos, no muestra a muestra con "
            "inversion de orden como exige la Constitucion §4.2. Es un numero "
            "INDICATIVO. La senal que si es solida es bytes_readback, que es un "
            "contador exacto y no una medicion de tiempo. Sintoma de que la "
            "comparacion no esta pareada: el brazo saboteado publica MENOS GPU "
            "que el sano a 100.000 (0,7983 contra 0,9634 ms), que es imposible "
            "como efecto del sabotaje y solo se explica por deriva entre "
            "procesos."
        ),
        "escalas": [_medir(n) for n in escalas],
    }
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
