"""Demo de cierre de Fase 4: el ECS simula, la GPU dibuja.

La diferencia con `instanced_cubes.py` (Fase 2) es toda la fase: allí la
animación vivía en el vertex shader y Python solo escribía la cámara. Aquí
**el movimiento lo decide el ECS**: sistemas reales integran velocidades,
rebotan contra el suelo y aplican gravedad sobre 10⁵ entidades, y la
extracción sube las posiciones resultantes a la GPU con una escritura por
tabla.

Mide las tres partidas de Constitución §4 por separado (el dt del reloj no
sirve: incluye la espera de vsync). JSON en la última línea.

``--headless`` corre exactamente los mismos sistemas sin ventana ni GPU: la
diferencia con la corrida normal mide la **contención de ancho de banda entre
CPU y GPU integrada**, que en esta máquina resultó ser el factor dominante
del presupuesto (4,1× sobre la simulación).

Ejecutar:  uv run python examples/ecs_cubes.py [n] [--dev] [--threads] [--headless]
"""

import gc
import json
import math
import sys

import numpy as np

from engine.core import EngineConfig, FrameStats, GcPolicy, RunMode, configure_logging
from engine.ecs import World, component, f32, system, u32
from engine.jobs import ThreadPoolExecutor
from engine.platform import WindowConfig
from engine.render import InstancedMeshFeature, MaterialTable, cube_mesh
from engine.runtime import Engine

N = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 100_000
DEV = "--dev" in sys.argv
THREADS = "--threads" in sys.argv
HEADLESS = "--headless" in sys.argv
N_FRAMES = 600
WARMUP = 30
GROUND = -25.0


@component
class Transform:
    xyz: tuple[f32, 3]  # campo vectorial: (n,3) C-contiguo = layout de GPU


@component
class Velocity:
    xyz: tuple[f32, 3]


@component
class Material:
    """Índice **lógico** de material, estable para toda la vida de la entidad.

    Hasta Fase 5b el color de cada cubo venía de un stream decorativo indexado
    por posición en el buffer, así que no identificaba a nadie: cambiaba solo
    con cada swap-remove del ECS. Ahora es una columna como cualquier otra, y
    se extrae en el **mismo query** que la posición — con dos queries y un
    arquetipo sin material en medio, el panel midió 6 de 12 instancias con el
    material equivocado.
    """

    slot: u32


# Paleta de la demo: una textura 1×1 por color. Un material no necesita ser una
# imagen grande, y así el ejemplo enseña el camino real (asset → capa de textura
# array → índice por instancia) sin arrastrar ficheros.
PALETA = [
    (232, 92, 72),
    (240, 176, 64),
    (96, 200, 128),
    (72, 160, 232),
    (160, 112, 224),
    (232, 128, 184),
    (96, 208, 208),
    (216, 216, 120),
]


_scratch: dict[int, np.ndarray] = {}


def _tmp(n: int) -> np.ndarray:
    buf = _scratch.get(n)
    if buf is None:
        buf = _scratch[n] = np.empty((n, 3), dtype=np.float32)
    return buf


@system(
    queries=[dict(comps=(Velocity,), write=(Velocity,))],
    reads=(Velocity,),
    writes=(Velocity,),
)
def gravity(ctx) -> None:
    for (vel,) in ctx.queries[0]:
        vel.xyz[:, 1] -= 9.81 * ctx.dt


@system(
    queries=[dict(comps=(Transform, Velocity), write=(Transform,))],
    reads=(Transform, Velocity),
    writes=(Transform,),
)
def integrate(ctx) -> None:
    for tr, vel in ctx.queries[0]:
        s = _tmp(len(tr.xyz))
        np.multiply(vel.xyz, ctx.dt, out=s)
        np.add(tr.xyz, s, out=tr.xyz)


@system(
    queries=[dict(comps=(Transform, Velocity), write=(Velocity,))],
    reads=(Transform, Velocity),
    writes=(Velocity,),
)
def bounce(ctx) -> None:
    for tr, vel in ctx.queries[0]:
        below = tr.xyz[:, 1] < GROUND
        np.multiply(vel.xyz[:, 1], -0.86, out=vel.xyz[:, 1], where=below)


def make_scene(n: int):
    def loader(world: World) -> None:
        rng = np.random.default_rng(3)
        world.spawn_batch(
            n,
            Transform(xyz=rng.uniform(-60, 60, (n, 3)).astype(np.float32)),
            Velocity(xyz=rng.normal(0, 6, (n, 3)).astype(np.float32)),
            Material(slot=rng.integers(0, len(PALETA), n, dtype=np.uint32)),
        )

    return loader


def _material_liso(color: tuple[int, int, int]):
    """Un ``TextureAsset`` de 1×1 con el color pedido, sin pasar por disco."""
    from engine.assets import COOKED_RGBA8, TextureAsset

    texel = np.array([*color, 255], dtype=np.uint8)
    return TextureAsset(width=1, height=1, format=COOKED_RGBA8, levels=(texel,))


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
    mode = RunMode.DEV if DEV else RunMode.PERF
    engine = Engine(
        EngineConfig(app_name=f"ecs-cubes-{N}", mode=mode, gc_policy=GcPolicy.ENGINE),
        window_config=None
        if HEADLESS
        else WindowConfig(title=f"Motor — Fase 4: {N:,} cubos simulados", width=1280, height=720),
        headless=HEADLESS,
        executor=ThreadPoolExecutor() if THREADS else None,
    )
    engine.add_system(gravity)
    engine.add_system(integrate)
    engine.add_system(bounce)
    feature = None
    if not HEADLESS:
        materiales = MaterialTable(engine.gfx)
        for color in PALETA:
            materiales.add(_material_liso(color))
        # Los ocho materiales caben en UNA clase de tamaño (todos son 1×1 RGBA8
        # de un nivel), así que los 100.000 cubos siguen costando **un draw**.
        feature = InstancedMeshFeature(
            engine.gfx,
            cube_mesh(),
            Transform,
            material_component=Material,
            materials=materiales,
        )
        engine.add_feature(feature)

    # Camino oficial: el Engine ordena arranque, carga de escena, freeze del
    # GC y begin_frame_loop. Pilotearlo a mano dejaba el GC cíclico activo y
    # falseaba la medición del modo perf (hallazgo del panel).
    engine.start(scene=make_scene(N))

    sim = FrameStats(capacity=N_FRAMES)
    extract = FrameStats(capacity=N_FRAMES)
    render = FrameStats(capacity=N_FRAMES)
    wall = FrameStats(capacity=N_FRAMES)
    total = FrameStats(capacity=N_FRAMES)
    radius = max(90.0, 2.6 * (N ** (1 / 3)))
    up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    target = np.array([0.0, GROUND / 2, 0.0], dtype=np.float32)

    try:
        while engine.app.clock.frame_index <= N_FRAMES + WARMUP:
            if engine.window is not None and engine.window.should_close:
                break
            dt = engine.app.clock.tick()
            if feature is not None:
                t = engine.app.clock.elapsed
                w, h = engine.window.framebuffer_size
                eye = np.array(
                    [radius * math.cos(t * 0.25), radius * 0.35, radius * math.sin(t * 0.25)],
                    dtype=np.float32,
                )
                feature.set_camera(
                    look_at(eye, target, up)
                    @ perspective(math.radians(60.0), max(w, 1) / max(h, 1), 0.5, radius * 5)
                )
            phase = engine.step(min(dt, 1 / 30))
            if engine.app.clock.frame_index > WARMUP:
                sim.record(phase.sim_ms / 1e3)
                extract.record(phase.extract_ms / 1e3)
                render.record(phase.render_cpu_ms / 1e3)
                wall.record(phase.render_wall_ms / 1e3)
                total.record(phase.python_total_ms / 1e3)
        last = engine.last_frame
        schedule_stats = engine.schedule.stats
        adapter = "headless" if HEADLESS else engine.gfx.adapter.name
        rhi = None if HEADLESS else engine.gfx.last_frame_stats
        gc_activo = gc.isenabled()  # se publica: la medición debe ser auditable
    finally:
        engine.close()

    return {
        "demo": "ecs_cubes",
        "adapter": adapter,
        "modo": mode.value,
        "ejecutor": "threadpool" if THREADS else "secuencial",
        "entidades": N,
        "frames": N_FRAMES,
        "etapas": list(schedule_stats.stage_widths),
        "instancias_dibujadas": last.instances,
        "tablas": last.tables,
        "bytes_extraidos": last.bytes_extracted,
        "sim_p50_ms": round(sim.p50_ms, 3),
        "extract_p50_ms": round(extract.p50_ms, 3),
        "render_cpu_p50_ms": round(render.p50_ms, 3),
        "render_wall_p50_ms": round(wall.p50_ms, 3),  # contexto: incluye vsync
        "python_total_p50_ms": round(total.p50_ms, 3),
        "python_total_p99_ms": round(total.p99_ms, 3),
        "gc_ciclico_activo_durante_medicion": gc_activo,
        "rhi_encode_ms": None if rhi is None else round(rhi.encode_ms, 3),
        "llamadas_rhi": None if rhi is None else rhi.calls,
        "presupuesto_6ms_p50": total.p50_ms <= 6.0,
        # **Renombrada en la Fase 16, y no es cosmetica.** Se llamaba
        # `partida_ecs_3ms`, el nombre EXACTO de la puerta que el registro de
        # `test_publicabilidad.py` declara para `games/colonia`. Dos puertas
        # distintas --otra escena, otro N, otro ejecutor-- compartiendo nombre
        # significa que un indulto concedido a una cubre a la otra sin que
        # nadie lo decida. Aqui el nombre dice de quien es.
        "ecs_cubes_sim_3ms": sim.p50_ms <= 3.0,
        "partida_render_1_5ms": (extract.p50_ms + render.p50_ms) <= 1.5,
    }


if __name__ == "__main__":
    r = main()
    print(
        f"ecs_cubes · {r['entidades']:,} entidades ({r['ejecutor']}, {r['modo']}) · "
        # «de», no «=»: el total incluye eventos, entrada, assets y GC además
        # de estas tres partidas, y además es el p50 de la SUMA por frame
        # mientras cada partida es su propio p50 — p50(suma) ≠ suma(p50).
        f"sim {r['sim_p50_ms']} + extract {r['extract_p50_ms']} "
        f"+ render {r['render_cpu_p50_ms']} "
        f"de {r['python_total_p50_ms']} ms p50 "
        f"(presupuesto 6 ms: {'CUMPLIDO' if r['presupuesto_6ms_p50'] else 'NO'}) · "
        f"{r['tablas']} tabla(s), {r['bytes_extraidos'] / 1024:.0f} KiB/frame"
    )
    print(json.dumps(r))
