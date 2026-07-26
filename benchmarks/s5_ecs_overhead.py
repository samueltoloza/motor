"""Control de overhead del ECS: mismo trabajo, con y sin motor, mismo proceso.

Responde la pregunta que importa: **¿cuánto cuesta la abstracción del ECS
frente a escribir el mismo bucle a mano con numpy?**

Metodología (aprendida a base de equivocarse en Fase 3): comparar dos
PROCESOS distintos no vale — datos aleatorios distintos, perfiles térmicos
distintos y órdenes de ejecución distintos producen diferencias mayores que
el efecto medido, hasta el punto de que el ECS parecía *más rápido* que su
propio control. La única medición válida en esta máquina es **en el mismo
proceso, sobre los mismos datos y alternando las variantes** para neutralizar
la deriva térmica.

El control opera sobre COPIAS de las columnas reales del mundo ECS, de modo
que ambos caminos ejecutan exactamente la misma aritmética sobre los mismos
valores. JSON en la última línea.
"""

import gc
import json
import statistics
import time

import numpy as np

from engine.ecs import World, bind_queries, component, f32, system
from engine.ecs.components import meta_of

N_VEC = 100_000
N_SCALAR = 5_000
DT = 1.0 / 60.0
REPS = 200
ROUNDS = 3


@component
class Position:
    x: f32
    y: f32
    z: f32


@component
class Velocity:
    x: f32
    y: f32
    z: f32


@component
class Brain:
    health: f32 = 100.0
    cooldown: f32 = 0.0


_scratch = np.empty(N_VEC, dtype=np.float32)
_mask = np.empty(N_VEC, dtype=np.bool_)


@system(queries=[dict(comps=(Position, Velocity), write=(Position,))])
def integrate(q, dt: float) -> None:
    for pos, vel in q:
        s = _scratch[: len(pos.x)]
        np.multiply(vel.x, dt, out=s)
        np.add(pos.x, s, out=pos.x)
        np.multiply(vel.y, dt, out=s)
        np.add(pos.y, s, out=pos.y)
        np.multiply(vel.z, dt, out=s)
        np.add(pos.z, s, out=pos.z)


@system(queries=[dict(comps=(Velocity,), write=(Velocity,))])
def dampen(q, dt: float) -> None:
    factor = 1.0 - 0.1 * dt
    for (vel,) in q:
        np.multiply(vel.x, factor, out=vel.x)
        np.multiply(vel.y, factor, out=vel.y)
        np.multiply(vel.z, factor, out=vel.z)


@system(queries=[dict(comps=(Position, Velocity), write=(Velocity,))])
def bounce(q, dt: float) -> None:
    for pos, vel in q:
        m = _mask[: len(pos.y)]
        np.less(pos.y, 0.0, out=m)
        np.multiply(vel.y, -0.9, out=vel.y, where=m)


def build_world() -> World:
    rng = np.random.default_rng(7)
    world = World()
    world.spawn_batch(
        N_VEC,
        Position(
            x=rng.uniform(-100, 100, N_VEC).astype(np.float32),
            y=rng.uniform(0, 50, N_VEC).astype(np.float32),
            z=rng.uniform(-100, 100, N_VEC).astype(np.float32),
        ),
        Velocity(
            x=rng.normal(0, 2, N_VEC).astype(np.float32),
            y=rng.normal(0, 2, N_VEC).astype(np.float32),
            z=rng.normal(0, 2, N_VEC).astype(np.float32),
        ),
    )
    world.spawn_batch(
        N_SCALAR,
        Brain(health=rng.uniform(10, 100, N_SCALAR).astype(np.float32), cooldown=0.0),
        Position(x=rng.uniform(-200, 200, N_SCALAR).astype(np.float32), y=0.0, z=0.0),
    )
    return world


def paired_bench(fn_a, fn_b, reps: int = REPS) -> tuple[float, float, float]:
    """Medición PAREADA por muestra con orden alternado.

    Comparar por lotes (todas las muestras de A, luego todas las de B) es
    inservible aquí: la deriva térmica entre lotes produjo diferencias de
    8 % a 25 % en el mismo experimento. Alternando A/B muestra a muestra —
    e invirtiendo el orden en reps pares — ambos ven el mismo estado de la
    máquina y la mediana de los cocientes por par es estable.

    Devuelve (mediana_a_ms, mediana_b_ms, mediana_del_cociente).
    """
    for _ in range(20):
        fn_a(DT)
        fn_b(DT)
    a_samples: list[float] = []
    b_samples: list[float] = []
    ratios: list[float] = []
    gc.disable()
    try:
        for rep in range(reps):
            if rep % 2:  # invierte el orden intra-par en la mitad de las reps
                t0 = time.perf_counter()
                fn_b(DT)
                t_b = time.perf_counter() - t0
                t0 = time.perf_counter()
                fn_a(DT)
                t_a = time.perf_counter() - t0
            else:
                t0 = time.perf_counter()
                fn_a(DT)
                t_a = time.perf_counter() - t0
                t0 = time.perf_counter()
                fn_b(DT)
                t_b = time.perf_counter() - t0
            a_samples.append(t_a)
            b_samples.append(t_b)
            if t_b > 0:
                ratios.append(t_a / t_b)
    finally:
        gc.enable()
    return (
        statistics.median(a_samples) * 1e3,
        statistics.median(b_samples) * 1e3,
        statistics.median(ratios),
    )


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    world = build_world()
    (q_int,) = bind_queries(world, integrate)
    (q_dmp,) = bind_queries(world, dampen)
    (q_bnc,) = bind_queries(world, bounce)

    # Copias de las MISMAS columnas: idéntica aritmética, idénticos valores.
    pid, vid, bid = meta_of(Position).id, meta_of(Velocity).id, meta_of(Brain).id
    big = max(world._tables.values(), key=lambda t: t.count)
    small = min((t for t in world._tables.values() if t.count), key=lambda t: t.count)
    px, py, pz = (big.columns[pid][a][: big.count].copy() for a in "xyz")
    vx, vy, vz = (big.columns[vid][a][: big.count].copy() for a in "xyz")
    health = small.columns[bid]["health"][: small.count].copy()
    cooldown = small.columns[bid]["cooldown"][: small.count].copy()
    sx = small.columns[pid]["x"][: small.count].copy()
    n_small = small.count

    def ecs_vec(dt: float) -> None:
        integrate(q_int, dt)
        dampen(q_dmp, dt)
        bounce(q_bnc, dt)

    def raw_vec(dt: float) -> None:
        s = _scratch[:N_VEC]
        np.multiply(vx, dt, out=s)
        np.add(px, s, out=px)
        np.multiply(vy, dt, out=s)
        np.add(py, s, out=py)
        np.multiply(vz, dt, out=s)
        np.add(pz, s, out=pz)
        factor = 1.0 - 0.1 * dt
        np.multiply(vx, factor, out=vx)
        np.multiply(vy, factor, out=vy)
        np.multiply(vz, factor, out=vz)
        m = _mask[:N_VEC]
        np.less(py, 0.0, out=m)
        np.multiply(vy, -0.9, out=vy, where=m)

    def ecs_scalar(dt: float) -> None:
        for t in world.iter(Brain, Position, write=(Brain,)):
            hp, cd, x = t.brain_health, t.brain_cooldown, t.position_x
            for i in t.rows():
                c = cd[i] - dt
                if c < 0.0:
                    if hp[i] < 30.0 or x[i] > 100.0:
                        hp[i] = min(hp[i] + 5.0, 100.0)
                    c = 0.5
                cd[i] = c

    def raw_scalar(dt: float) -> None:
        hp = health.tolist()
        cd = cooldown.tolist()
        xs = sx.tolist()
        for i in range(n_small):
            c = cd[i] - dt
            if c < 0.0:
                if hp[i] < 30.0 or xs[i] > 100.0:
                    hp[i] = min(hp[i] + 5.0, 100.0)
                c = 0.5
            cd[i] = c
        health[:] = hp
        cooldown[:] = cd

    vec_ratios: list[float] = []
    scalar_ratios: list[float] = []
    vec_ms: list[tuple[float, float]] = []
    scalar_ms: list[tuple[float, float]] = []
    for _ in range(ROUNDS):
        a, b, ratio = paired_bench(ecs_vec, raw_vec)
        vec_ms.append((a, b))
        vec_ratios.append(ratio)
        a, b, ratio = paired_bench(ecs_scalar, raw_scalar)
        scalar_ms.append((a, b))
        scalar_ratios.append(ratio)

    vec_ratio = statistics.median(vec_ratios)
    scalar_ratio = statistics.median(scalar_ratios)
    ecs_vec_ms = statistics.median(a for a, _ in vec_ms)
    raw_vec_ms = statistics.median(b for _, b in vec_ms)
    ecs_sc_ms = statistics.median(a for a, _ in scalar_ms)
    raw_sc_ms = statistics.median(b for _, b in scalar_ms)
    return {
        "spike": "S5-control",
        "ms_ecs_vectorizado": round(ecs_vec_ms, 3),
        "ms_raw_vectorizado": round(raw_vec_ms, 3),
        "overhead_vectorizado_pct": round((vec_ratio - 1) * 100, 1),
        "ms_ecs_escalar": round(ecs_sc_ms, 3),
        "ms_raw_escalar": round(raw_sc_ms, 3),
        "overhead_escalar_pct": round((scalar_ratio - 1) * 100, 1),
        "ms_ecs_total": round(ecs_vec_ms + ecs_sc_ms, 3),
        "ms_raw_total": round(raw_vec_ms + raw_sc_ms, 3),
        "overhead_total_pct": round(
            ((ecs_vec_ms + ecs_sc_ms) / (raw_vec_ms + raw_sc_ms) - 1) * 100, 1
        ),
        "dispersion_cociente_vectorizado": [round(r, 3) for r in vec_ratios],
        "dispersion_cociente_escalar": [round(r, 3) for r in scalar_ratios],
        "rondas": ROUNDS,
        "reps_por_ronda": REPS,
    }


if __name__ == "__main__":
    r = main()
    print(
        f"S5-control · overhead del ECS sobre numpy a mano: "
        f"vectorizado {r['overhead_vectorizado_pct']}% · "
        f"escalar {r['overhead_escalar_pct']}% · "
        f"total {r['overhead_total_pct']}% "
        f"({r['ms_ecs_total']} ms vs {r['ms_raw_total']} ms)"
    )
    print(json.dumps(r))
