"""Tutorial: tu primera simulación con el motor (acompaña a docs/GUIA.md).

Un enjambre de partículas que caen, rebotan en el suelo y se apagan; cuando
una se apaga del todo, desaparece. Toca todas las piezas del motor: mundo,
componentes, sistemas, queries, command buffers, tags, render y bucle.

Ejecutar:
    uv run python examples/tutorial_particulas.py            (con ventana)
    uv run python examples/tutorial_particulas.py --headless (sin GPU, para probar)
"""

import math
import sys

import numpy as np

from engine.core import EngineConfig, RunMode, configure_logging
from engine.ecs import World, component, f32, system, tag
from engine.platform import WindowConfig
from engine.render import InstancedMeshFeature, cube_mesh
from engine.runtime import Engine

HEADLESS = "--headless" in sys.argv
N_PARTICULAS = 30_000
SUELO = -20.0
# Paso FIJO: la simulación avanza siempre lo mismo por frame, corra la
# máquina rápida o lenta. Es lo que hace la simulación determinista (misma
# entrada → mismo resultado) y evita que el comportamiento dependa del
# rendimiento. El reloj real solo se usa para la cámara.
DT = 1.0 / 60.0
DESGASTE_POR_SEGUNDO = 0.15


# ---------------------------------------------------------------- 1. DATOS
# Un componente es una COLUMNA de datos. No tiene comportamiento: solo dice
# "las entidades que me tengan guardan estos números".


@component
class Transform:
    # Campo vectorial: la columna es (n, 3) contigua — el layout exacto que
    # la GPU espera para posiciones por instancia. Se llama `xyz` porque es
    # lo que InstancedMeshFeature busca.
    xyz: tuple[f32, 3]


@component
class Velocity:
    xyz: tuple[f32, 3]


@component
class Vida:
    restante: f32 = 1.0  # de 1.0 a 0.0


@tag
class Agotada:
    """Un tag no guarda datos: solo marca. Sirve para filtrar queries."""


# ------------------------------------------------------------- 2. SISTEMAS
# Un sistema es una función que transforma columnas. Declara qué lee y qué
# escribe: con eso el planificador sabe quién puede correr a la vez.

_scratch: dict[int, np.ndarray] = {}


def _buffer(n: int) -> np.ndarray:
    """Memoria reutilizada: crear arrays por frame sería basura para el GC."""
    buf = _scratch.get(n)
    if buf is None:
        buf = _scratch[n] = np.empty((n, 3), dtype=np.float32)
    return buf


@system(
    queries=[dict(comps=(Velocity,), write=(Velocity,))],
    reads=(Velocity,),
    writes=(Velocity,),
)
def gravedad(ctx) -> None:
    for (vel,) in ctx.queries[0]:
        vel.xyz[:, 1] -= 9.81 * ctx.dt


@system(
    queries=[dict(comps=(Transform, Velocity), write=(Transform,))],
    reads=(Transform, Velocity),
    writes=(Transform,),
)
def mover(ctx) -> None:
    for tr, vel in ctx.queries[0]:
        paso = _buffer(len(tr.xyz))
        np.multiply(vel.xyz, ctx.dt, out=paso)
        np.add(tr.xyz, paso, out=tr.xyz)


@system(
    queries=[dict(comps=(Transform, Velocity), write=(Velocity,))],
    reads=(Transform, Velocity),
    writes=(Velocity,),
)
def rebotar(ctx) -> None:
    for tr, vel in ctx.queries[0]:
        bajo_suelo = tr.xyz[:, 1] < SUELO
        np.multiply(vel.xyz[:, 1], -0.75, out=vel.xyz[:, 1], where=bajo_suelo)


@system(
    queries=[dict(comps=(Vida,), write=(Vida,))],
    reads=(Vida,),
    writes=(Vida,),
)
def envejecer(ctx) -> None:
    for (vida,) in ctx.queries[0]:
        np.subtract(vida.restante, DESGASTE_POR_SEGUNDO * ctx.dt, out=vida.restante)
        np.maximum(vida.restante, 0.0, out=vida.restante)


@system(
    queries=[dict(comps=(Vida,), entities=True, without_tags=(Agotada,))],
    reads=(Vida,),
    records_commands=True,  # este sistema graba cambios estructurales
)
def marcar_agotadas(ctx) -> None:
    """Los cambios estructurales NO se hacen en el momento: se anotan en el
    command buffer y el planificador los aplica en un punto seguro."""
    for entidades, vida in ctx.queries[0]:
        muertas = entidades[vida.restante <= 0.0]
        for entidad in muertas.tolist():
            ctx.commands.add(entidad, Agotada())


# --------------------------------------------------------------- 3. ESCENA


def poblar(mundo: World) -> None:
    """Crea las entidades. Se llama una vez, antes del primer frame."""
    rng = np.random.default_rng(7)
    mundo.spawn_batch(
        N_PARTICULAS,
        Transform(xyz=rng.uniform(-40, 40, (N_PARTICULAS, 3)).astype(np.float32)),
        Velocity(xyz=rng.normal(0, 5, (N_PARTICULAS, 3)).astype(np.float32)),
        Vida(restante=rng.uniform(0.3, 1.0, N_PARTICULAS).astype(np.float32)),
    )


# ------------------------------------------------------------- 4. CÁMARA


def proyeccion(fov: float, aspecto: float, cerca: float, lejos: float) -> np.ndarray:
    f = 1.0 / math.tan(fov / 2)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / aspecto
    m[1, 1] = f
    m[2, 2] = lejos / (cerca - lejos)
    m[2, 3] = -1.0
    m[3, 2] = cerca * lejos / (cerca - lejos)
    return m


def mirar_a(ojo: np.ndarray, objetivo: np.ndarray) -> np.ndarray:
    arriba = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    frente = objetivo - ojo
    frente /= np.linalg.norm(frente)
    derecha = np.cross(frente, arriba)
    derecha /= np.linalg.norm(derecha)
    arriba_real = np.cross(derecha, frente)
    m = np.eye(4, dtype=np.float32)
    m[:3, 0] = derecha
    m[:3, 1] = arriba_real
    m[:3, 2] = -frente
    m[3, 0] = -np.dot(derecha, ojo)
    m[3, 1] = -np.dot(arriba_real, ojo)
    m[3, 2] = np.dot(frente, ojo)
    return m


# ----------------------------------------------------------- 5. EL MOTOR


def main() -> None:
    configure_logging()

    engine = Engine(
        EngineConfig(app_name="tutorial", mode=RunMode.DEV),
        window_config=None if HEADLESS else WindowConfig(title="Tutorial", width=1024, height=640),
        headless=HEADLESS,
    )

    # El orden de registro importa: define el orden de ejecución.
    engine.add_system(gravedad)
    engine.add_system(mover)
    engine.add_system(rebotar)
    engine.add_system(envejecer)
    engine.add_system(marcar_agotadas)

    feature = None
    if not HEADLESS:
        feature = InstancedMeshFeature(engine.gfx, cube_mesh(), Transform)
        engine.add_feature(feature)

    # start() ordena todo: activa plugins, calcula etapas, puebla la escena,
    # construye las features y prepara el GC.
    engine.start(scene=poblar)
    print(f"etapas del planificador: {engine.schedule.stages}")
    print(f"mundo inicial: {engine.world.stats()}")

    frames = 240
    try:
        for i in range(frames):
            if engine.window is not None and engine.window.should_close:
                break
            engine.app.clock.tick()  # avanza el reloj real (para la cámara)
            if feature is not None:
                t = engine.app.clock.elapsed
                ancho, alto = engine.window.framebuffer_size
                ojo = np.array(
                    [80 * math.cos(t * 0.3), 25.0, 80 * math.sin(t * 0.3)], dtype=np.float32
                )
                feature.set_camera(
                    mirar_a(ojo, np.array([0.0, -5.0, 0.0], dtype=np.float32))
                    @ proyeccion(math.radians(60), max(ancho, 1) / max(alto, 1), 0.5, 400.0)
                )
            fase = engine.step(DT)  # paso fijo: simulación determinista
            if i == frames - 1:
                print(
                    f"último frame: sim {fase.sim_ms:.2f} ms · "
                    f"extract {fase.extract_ms:.2f} ms · "
                    f"render {fase.render_cpu_ms:.2f} ms"
                )
    finally:
        stats = engine.world.stats()
        engine.close()

    print(f"mundo final: {stats}")
    print("(las partículas agotadas se movieron a otro arquetipo al recibir el tag)")


if __name__ == "__main__":
    main()
