"""Spike S5 — benchmark de aceptación del ECS v1 (criterio de Fase 3).

Escenario normativo (docs/design/ecs-v1.md): 10⁵ entidades en 3 sistemas
vectorizados + 5·10³ en 1 sistema escalar materializado, sostenido 1.000
frames.

Criterio (Constitución §4, metodología enmendada en Fase 3): **p50 ≤ 1,5 ms
con la máquina fría**, declarando el estado térmico junto al número. El p99
se reporta como contexto, no como criterio: en esta máquina lo domina el
suelo de ruido de la plataforma. El sobrecoste de la abstracción se mide
aparte y de forma pareada en ``s5_ecs_overhead.py``.

Incluye la métrica de churn de tags (enmienda a ADR-0004) y el coste de un
command buffer realista por frame. JSON en la última línea.
"""

import gc
import json
import math
import statistics
import time

import numpy as np

from engine.ecs import World, component, f32, system, tag

N_VECTORIZED = 100_000
N_SCALAR = 5_000
N_FRAMES = 1_000
WARMUP = 30
DT = 1.0 / 60.0
TAG_CHURN = 64  # entidades que ganan/pierden un tag por frame (vía commands)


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


@tag
class Stunned: ...


# Scratch preasignado por tamaño de tabla (Constitución §5: cero temporales
# por frame en el hot path — cada `a + b*dt` ingenuo asigna 400 KB con 10⁵).
_scratch: dict[int, np.ndarray] = {}
_mask: dict[int, np.ndarray] = {}


def _scratch_for(n: int) -> np.ndarray:
    buf = _scratch.get(n)
    if buf is None:
        buf = _scratch[n] = np.empty(n, dtype=np.float32)
    return buf


def _mask_for(n: int) -> np.ndarray:
    buf = _mask.get(n)
    if buf is None:
        buf = _mask[n] = np.empty(n, dtype=np.bool_)
    return buf


@system(queries=[dict(comps=(Position, Velocity), write=(Position,))])
def integrate(q, dt: float) -> None:
    for pos, vel in q:
        s = _scratch_for(len(pos.x))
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
        mask = _mask_for(len(pos.y))
        np.less(pos.y, 0.0, out=mask)
        np.multiply(vel.y, -0.9, out=vel.y, where=mask)


def scalar_brains(world: World, dt: float) -> int:
    """Sistema escalar materializado: el workload del panel (leer, comparar,
    escritura condicional, acumular). Devuelve cuántas 'decisiones' tomó."""
    decisions = 0
    for t in world.iter(Brain, Position, write=(Brain,)):
        health = t.brain_health
        cooldown = t.brain_cooldown
        px = t.position_x
        for i in t.rows():
            cd = cooldown[i] - dt
            if cd < 0.0:
                if health[i] < 30.0 or px[i] > 100.0:
                    health[i] = min(health[i] + 5.0, 100.0)
                    decisions += 1
                cd = 0.5
            cooldown[i] = cd
    return decisions


def main() -> dict[str, object]:
    # Higiene de benchmark: prioridad alta de proceso (lo que hace un juego
    # real) para que el p99 mida el motor, no al planificador de Windows.
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    world = World()
    rng = np.random.default_rng(7)

    world.spawn_batch(
        N_VECTORIZED,
        Position(
            x=rng.uniform(-100, 100, N_VECTORIZED).astype(np.float32),
            y=rng.uniform(0, 50, N_VECTORIZED).astype(np.float32),
            z=rng.uniform(-100, 100, N_VECTORIZED).astype(np.float32),
        ),
        Velocity(
            x=rng.normal(0, 2, N_VECTORIZED).astype(np.float32),
            y=rng.normal(0, 2, N_VECTORIZED).astype(np.float32),
            z=rng.normal(0, 2, N_VECTORIZED).astype(np.float32),
        ),
    )
    brains = world.spawn_batch(
        N_SCALAR,
        Brain(health=rng.uniform(10, 100, N_SCALAR).astype(np.float32), cooldown=0.0),
        Position(
            x=rng.uniform(-200, 200, N_SCALAR).astype(np.float32),
            y=0.0,
            z=0.0,
        ),
    )

    from engine.ecs import bind_queries

    (q_integrate,) = bind_queries(world, integrate)
    (q_dampen,) = bind_queries(world, dampen)
    (q_bounce,) = bind_queries(world, bounce)

    samples: list[float] = []
    tag_samples: list[float] = []
    stunned = False
    gc.disable()
    try:
        for frame in range(N_FRAMES + WARMUP):
            t0 = time.perf_counter()
            integrate(q_integrate, DT)
            dampen(q_dampen, DT)
            bounce(q_bounce, DT)
            scalar_brains(world, DT)
            elapsed = time.perf_counter() - t0

            # Churn de tags vía command buffer (fuera del tiempo del frame ECS
            # puro: se mide aparte como métrica propia).
            t1 = time.perf_counter()
            cmd = world.commands()
            for e in brains[:TAG_CHURN]:
                if stunned:
                    cmd.remove(int(e), Stunned)
                else:
                    cmd.add(int(e), Stunned())
            world.apply(cmd)
            stunned = not stunned
            tag_elapsed = time.perf_counter() - t1

            if frame >= WARMUP:
                samples.append(elapsed)
                tag_samples.append(tag_elapsed)
    finally:
        gc.enable()

    ordered = sorted(samples)
    p50 = statistics.median(samples)
    p99 = ordered[math.ceil(0.99 * len(samples)) - 1]
    tag_p50 = statistics.median(tag_samples)
    return {
        "spike": "S5",
        "n_vectorized": N_VECTORIZED,
        "n_scalar": N_SCALAR,
        "frames": N_FRAMES,
        "frame_p50_ms": round(p50 * 1e3, 3),
        "frame_p99_ms": round(p99 * 1e3, 3),
        "frame_max_ms": round(ordered[-1] * 1e3, 3),
        "criterio_p50_1_5ms_cumplido": p50 * 1e3 <= 1.5,
        "p99_ms_comparar_con_control": round(p99 * 1e3, 3),
        "tag_churn_n": TAG_CHURN,
        "tag_churn_p50_ms": round(tag_p50 * 1e3, 3),
        "us_por_mudanza_de_tag": round(tag_p50 * 1e6 / TAG_CHURN, 2),
        "world_stats": world.stats(),
    }


if __name__ == "__main__":
    r = main()
    print(
        f"S5 · {r['n_vectorized']:,} vec + {r['n_scalar']:,} escalar · "
        f"p50 {r['frame_p50_ms']} ms "
        f"(criterio <=1.5 ms: {'CUMPLIDO' if r['criterio_p50_1_5ms_cumplido'] else 'NO'}) · "
        f"p99 {r['frame_p99_ms']} ms (comparar con s5_control_sin_ecs.py) · "
        f"tag churn {r['us_por_mudanza_de_tag']} µs/mudanza"
    )
    print(json.dumps(r, default=str))
