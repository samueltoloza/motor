"""Spike S3 — camino de datos numpy→GPU y economía de llamadas numpy (Fase 1).

Tres preguntas del ADR-0004 y de la Constitución §5:
1. ¿Cuánto cuesta la "exactamente una copia" (columna numpy → write_buffer)
   según tamaño? ¿Cuál es el coste fijo y el ancho de banda?
2. ¿El camino mapped buffer (map + write_mapped + unmap) bate a write_buffer
   para streams grandes?
3. ¿Dónde está el umbral tabla-pequeña en el que un bucle Python gana a la
   llamada numpy vectorizada? (Calibra la ruta dual del ECS.)

JSON en la última línea.
"""

from __future__ import annotations

import json
import statistics
import time

import numpy as np
import wgpu

REPS = 40
SIZES = [4 * 1024, 64 * 1024, 1024 * 1024, 16 * 1024 * 1024]
TABLE_SIZES = [8, 32, 128, 512, 2_048, 16_384, 131_072, 1_048_576]
DT = 1.0 / 60.0


def median_us(fn, reps: int = REPS) -> float:
    samples = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - t0)
    return statistics.median(samples) * 1e6


def main() -> dict[str, object]:
    adapter = wgpu.gpu.request_adapter_sync(power_preference="high-performance")
    device = adapter.request_device_sync()
    queue = device.queue

    # --- 1: write_buffer por tamaño --------------------------------------
    write_costs: dict[str, float] = {}
    for size in SIZES:
        data = np.zeros(size // 4, dtype=np.float32)
        buf = device.create_buffer(
            size=size, usage=wgpu.BufferUsage.COPY_DST | wgpu.BufferUsage.VERTEX
        )
        us = median_us(lambda b=buf, d=data: queue.write_buffer(b, 0, d))
        write_costs[f"{size // 1024}KiB"] = round(us, 2)
        buf.destroy()

    # --- 2: mapped buffer para el stream de 1 MiB -------------------------
    size = 1024 * 1024
    data = np.zeros(size // 4, dtype=np.float32)
    mapped_costs: dict[str, float] = {}

    def mapped_write() -> None:
        # Buffer nuevo por iteración: mapear uno recién creado no espera a la
        # GPU. (Un ring buffer amortizaría esto; es el caso pesimista honesto.)
        buf = device.create_buffer(
            size=size,
            usage=wgpu.BufferUsage.MAP_WRITE | wgpu.BufferUsage.COPY_SRC,
        )
        buf.map_sync(wgpu.MapMode.WRITE)
        buf.write_mapped(data)
        buf.unmap()
        buf.destroy()

    mapped_costs["create_map_write_unmap_1MiB"] = round(median_us(mapped_write, reps=20), 2)

    # --- 3: umbral escalar vs vectorizado ---------------------------------
    threshold_rows: list[dict[str, float | int]] = []
    crossover: int | None = None
    for n in TABLE_SIZES:
        pos = np.zeros(n, dtype=np.float32)
        vel = np.ones(n, dtype=np.float32)
        us_numpy = median_us(lambda p=pos, v=vel: p.__iadd__(v * DT))

        lpos = [0.0] * n
        lvel = [1.0] * n

        def loop(lp=lpos, lv=lvel) -> None:
            for i in range(len(lp)):
                lp[i] += lv[i] * DT

        us_loop = median_us(loop, reps=10 if n >= 131_072 else REPS)
        threshold_rows.append(
            {"n": n, "us_numpy": round(us_numpy, 2), "us_python_loop": round(us_loop, 2)}
        )
        if crossover is None and us_numpy < us_loop:
            crossover = n

    # Coste fijo de una llamada numpy (tamaño mínimo).
    tiny = np.zeros(1, dtype=np.float32)
    tiny2 = np.ones(1, dtype=np.float32)
    us_numpy_fixed = median_us(lambda: tiny.__iadd__(tiny2))

    return {
        "spike": "S3",
        "write_buffer_us_by_size": write_costs,
        "mapped_buffer_us": mapped_costs,
        "numpy_fixed_overhead_us": round(us_numpy_fixed, 3),
        "scalar_vs_vector_table": threshold_rows,
        "crossover_rows_numpy_wins": crossover,
    }


if __name__ == "__main__":
    r = main()
    print(f"S3 · write_buffer: {r['write_buffer_us_by_size']}")
    print(
        f"  mapped 1MiB: {r['mapped_buffer_us']} · "
        f"overhead fijo numpy: {r['numpy_fixed_overhead_us']} µs · "
        f"numpy gana desde n={r['crossover_rows_numpy_wins']}"
    )
    print(json.dumps(r))
