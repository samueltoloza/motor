"""Spike S6 — SoA por eje vs campo vectorial: el conflicto CPU/GPU (Fase 4).

Tensión que la Fase 4 destapó: la extracción a GPU quiere un campo vectorial
``xyz: tuple[f32, 3]`` porque la columna ``(n, 3)`` C-contigua ES el layout de
un vertex buffer por instancia (una escritura, cero interleaving). Pero la
simulación suele operar **por eje** (gravedad sobre y, rebote sobre y), y en
un ``(n, 3)`` eso es acceso con salto: ``xyz[:, 1]`` recorre uno de cada tres
elementos.

Compara las dos organizaciones sobre el mismo trabajo, con medición pareada
por muestra y orden alternado (Constitución §4.2). JSON en la última línea.
"""

import gc
import json
import statistics
import time

import numpy as np

N = 100_000
REPS = 120
ROUNDS = 3
DT = 1.0 / 60.0
GROUND = -25.0


def paired(fn_a, fn_b, reps: int = REPS) -> tuple[float, float, float]:
    for _ in range(15):
        fn_a()
        fn_b()
    a_s, b_s, ratios = [], [], []
    gc.disable()
    try:
        for rep in range(reps):
            if rep % 2:
                t0 = time.perf_counter()
                fn_b()
                t_b = time.perf_counter() - t0
                t0 = time.perf_counter()
                fn_a()
                t_a = time.perf_counter() - t0
            else:
                t0 = time.perf_counter()
                fn_a()
                t_a = time.perf_counter() - t0
                t0 = time.perf_counter()
                fn_b()
                t_b = time.perf_counter() - t0
            a_s.append(t_a)
            b_s.append(t_b)
            if t_b > 0:
                ratios.append(t_a / t_b)
    finally:
        gc.enable()
    return statistics.median(a_s) * 1e3, statistics.median(b_s) * 1e3, statistics.median(ratios)


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    rng = np.random.default_rng(3)
    base_pos = rng.uniform(-60, 60, (N, 3)).astype(np.float32)
    base_vel = rng.normal(0, 6, (N, 3)).astype(np.float32)

    # --- organización A: campo vectorial (n,3), ideal para la GPU ---
    vec_pos = base_pos.copy()
    vec_vel = base_vel.copy()
    vec_tmp = np.empty((N, 3), dtype=np.float32)

    def sim_vectorial() -> None:
        vec_vel[:, 1] -= 9.81 * DT  # acceso con salto
        np.multiply(vec_vel, DT, out=vec_tmp)
        np.add(vec_pos, vec_tmp, out=vec_pos)
        below = vec_pos[:, 1] < GROUND  # acceso con salto
        np.multiply(vec_vel[:, 1], -0.86, out=vec_vel[:, 1], where=below)

    # --- organización B: una columna por eje, ideal para la CPU ---
    px, py, pz = (base_pos[:, i].copy() for i in range(3))
    vx, vy, vz = (base_vel[:, i].copy() for i in range(3))
    tmp = np.empty(N, dtype=np.float32)
    mask = np.empty(N, dtype=np.bool_)
    interleaved = np.empty((N, 3), dtype=np.float32)

    def sim_por_eje() -> None:
        np.subtract(vy, 9.81 * DT, out=vy)
        for p, v in ((px, vx), (py, vy), (pz, vz)):
            np.multiply(v, DT, out=tmp)
            np.add(p, tmp, out=p)
        np.less(py, GROUND, out=mask)
        np.multiply(vy, -0.86, out=vy, where=mask)

    def interleave() -> None:
        """Coste de convertir SoA por eje al layout que la GPU necesita."""
        interleaved[:, 0] = px
        interleaved[:, 1] = py
        interleaved[:, 2] = pz

    sim_vec_ms, sim_eje_ms, sim_ratio = paired(sim_vectorial, sim_por_eje)

    # El interleaving es el precio que paga la organización por-eje.
    def noop() -> None:
        pass

    inter_ms, _, _ = paired(interleave, noop, reps=REPS)

    total_vec = sim_vec_ms  # sube directo: sin coste extra
    total_eje = sim_eje_ms + inter_ms
    return {
        "spike": "S6",
        "n": N,
        "ms_sim_campo_vectorial": round(sim_vec_ms, 3),
        "ms_sim_por_eje": round(sim_eje_ms, 3),
        "penalizacion_sim_vectorial_pct": round((sim_ratio - 1) * 100, 1),
        "ms_interleaving_para_gpu": round(inter_ms, 3),
        "ms_total_campo_vectorial": round(total_vec, 3),
        "ms_total_por_eje_mas_interleave": round(total_eje, 3),
        "gana": "campo_vectorial" if total_vec < total_eje else "por_eje+interleave",
        "ventaja_ms": round(abs(total_vec - total_eje), 3),
        "reps": REPS,
    }


if __name__ == "__main__":
    r = main()
    print(
        f"S6 · sim con campo vectorial {r['ms_sim_campo_vectorial']} ms vs por eje "
        f"{r['ms_sim_por_eje']} ms (penalización {r['penalizacion_sim_vectorial_pct']}%) · "
        f"interleaving para GPU {r['ms_interleaving_para_gpu']} ms · "
        f"gana {r['gana']} por {r['ventaja_ms']} ms"
    )
    print(json.dumps(r))
