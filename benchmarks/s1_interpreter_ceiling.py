"""Spike S1 — techo del intérprete para lógica por-entidad (Fase 1).

Mide el coste real del patrón que la Constitución §4 presupuesta en ~5.000
entidades: un update idiomático por-entidad (transform + física simple) con
objetos __slots__, lookups de atributo y despacho de método — es decir, el
gameplay frío que usará ``world.iter()``, NO el camino vectorizado.

Metodología: mediana de REPS pasadas sobre N entidades tras warmup (deja al
intérprete especializante PEP 659 estabilizarse). Sin GC durante la medición
(la política de frame lo deshabilita igualmente). Emite JSON en la última
línea para el informe de fase.

Ejecutar:            uv run python benchmarks/s1_interpreter_ceiling.py
Con JIT experimental: PYTHON_JIT=1 uv run python benchmarks/s1_interpreter_ceiling.py
"""

from __future__ import annotations

import gc
import json
import math
import statistics
import sys
import sysconfig
import time

N_ENTITIES = 20_000
REPS = 1_000  # un p99 con 30 muestras es estadísticamente vacío; con 1000 no
WARMUP = 10
DT = 1.0 / 60.0
ECS_BUDGET_MS = 3.0  # presupuesto ECS de la Constitución §4
GRAVITY = -9.81


class Entity:
    """Entidad de gameplay idiomática: la forma que el motor NO puede evitar
    cuando el usuario escribe lógica fría por-entidad."""

    __slots__ = ("grounded", "px", "py", "pz", "vx", "vy", "vz")

    def __init__(self, i: int) -> None:
        self.px = float(i)
        self.py = float(i % 7)
        self.pz = 0.0
        self.vx = 1.0
        self.vy = 0.0
        self.vz = 0.5
        self.grounded = False

    def update(self, dt: float) -> None:
        # Física simple representativa: integración + suelo + rozamiento.
        self.vy += GRAVITY * dt
        self.px += self.vx * dt
        self.py += self.vy * dt
        self.pz += self.vz * dt
        if self.py < 0.0:
            self.py = 0.0
            self.vy = 0.0
            self.grounded = True
            self.vx *= 0.99
            self.vz *= 0.99
        else:
            self.grounded = False


def run() -> dict[str, object]:
    entities = [Entity(i) for i in range(N_ENTITIES)]

    def tick() -> None:
        for e in entities:
            e.update(DT)

    for _ in range(WARMUP):
        tick()

    gc.disable()
    samples: list[float] = []
    try:
        for _ in range(REPS):
            t0 = time.perf_counter()
            tick()
            samples.append(time.perf_counter() - t0)
    finally:
        gc.enable()

    per_pass = statistics.median(samples)
    ns_per_entity = per_pass / N_ENTITIES * 1e9
    entities_in_budget = int(ECS_BUDGET_MS / 1e3 / (per_pass / N_ENTITIES))
    ordered = sorted(samples)
    p99 = ordered[math.ceil(0.99 * REPS) - 1]
    return {
        "spike": "S1",
        "python": sys.version.split()[0],
        "jit_env": bool(int(__import__("os").environ.get("PYTHON_JIT", "0") or "0")),
        "free_threaded": bool(sysconfig.get_config_var("Py_GIL_DISABLED")),
        "n_entities": N_ENTITIES,
        "reps": REPS,
        "median_pass_ms": round(per_pass * 1e3, 3),
        "ns_per_entity": round(ns_per_entity, 1),
        "entities_in_3ms_budget": entities_in_budget,
        "p99_pass_ms": round(p99 * 1e3, 3),
        "max_pass_ms": round(ordered[-1] * 1e3, 3),
    }


if __name__ == "__main__":
    result = run()
    print(
        f"S1 · {result['ns_per_entity']} ns/entidad · "
        f"{result['entities_in_3ms_budget']:,} entidades en {ECS_BUDGET_MS} ms "
        f"(JIT={'on' if result['jit_env'] else 'off'})"
    )
    print(json.dumps(result))
