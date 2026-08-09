"""Todos los ejemplos del manual (`docs/MANUAL.md`), ejecutados.

Existe por la misma razón que los oráculos del motor viven en `src/` y no en su
propio test: **un ejemplo de documentación que nadie ejecuta se pudre en
silencio**. Cuando una firma cambia, el manual sigue enseñando la anterior y el
lector descubre el desfase con un `TypeError` en su primera hora.

Cada función de aquí es un bloque de código del manual, íntegro y sin recortar.
Si este fichero pasa, el manual dice la verdad.

Ejecutar:  .venv\\Scripts\\python.exe examples/manual_verificado.py
"""

import math
import tempfile
from pathlib import Path

import numpy as np

# ══════════════════════════════════════════════════════════════════════════
#  §4 — Los datos: componentes, entidades, queries
# ══════════════════════════════════════════════════════════════════════════
from engine.ecs import World, component, f32, tag


@component
class Position:
    xyz: tuple[f32, 3]


@component
class Velocity:
    xyz: tuple[f32, 3]


@component
class Health:
    hp: f32 = 100.0


@tag
class Enemy:
    """Un tag no guarda datos: solo marca."""


def ej_mundo_basico() -> None:
    world = World()

    # Una entidad suelta.
    hero = world.spawn(Position(xyz=(0.0, 0.0, 0.0)), Health(hp=250.0))
    assert world.alive(hero)

    # Mil de golpe, con columnas de numpy: este es el camino rápido.
    rng = np.random.default_rng(7)
    world.spawn_batch(
        1000,
        Position(xyz=rng.uniform(-50, 50, (1000, 3)).astype(np.float32)),
        Velocity(xyz=np.zeros((1000, 3), dtype=np.float32)),
        Enemy(),
    )

    # Leer y escribir: la query devuelve COLUMNAS, no entidades.
    for pos, vel in world.query(Position, Velocity, write=(Position,)):
        pos.xyz += vel.xyz * 0.016

    # Filtrar por tag.
    enemigos = sum(len(p.xyz) for (p,) in world.query(Position, with_tags=(Enemy,)))
    assert enemigos == 1000, enemigos

    world.despawn(hero)
    assert not world.alive(hero)


def ej_command_buffer() -> None:
    """Los cambios de estructura no se hacen a mitad de un recorrido."""
    world = World()
    world.spawn_batch(10, Position(xyz=np.zeros((10, 3), dtype=np.float32)))

    cb = world.commands()
    for entidades, pos in world.query(Position, entities=True):
        for e in entidades[pos.xyz[:, 1] <= 0.0].tolist():
            cb.add(e, Enemy())
    world.apply(cb)

    marcados = sum(len(p.xyz) for (p,) in world.query(Position, with_tags=(Enemy,)))
    assert marcados == 10, marcados


# ══════════════════════════════════════════════════════════════════════════
#  §5 — Los sistemas y el planificador
# ══════════════════════════════════════════════════════════════════════════

from engine.ecs import system
from engine.jobs import Schedule


@system(
    queries=[dict(comps=(Velocity,), write=(Velocity,))],
    reads=(Velocity,),
    writes=(Velocity,),
)
def gravedad(ctx) -> None:
    for (vel,) in ctx.queries[0]:
        vel.xyz[:, 1] -= 9.81 * ctx.dt


@system(
    queries=[dict(comps=(Position, Velocity), write=(Position,))],
    reads=(Position, Velocity),
    writes=(Position,),
)
def mover(ctx) -> None:
    for pos, vel in ctx.queries[0]:
        pos.xyz += vel.xyz * ctx.dt


def ej_schedule() -> None:
    world = World()
    world.spawn_batch(
        100,
        Position(xyz=np.zeros((100, 3), dtype=np.float32)),
        Velocity(xyz=np.zeros((100, 3), dtype=np.float32)),
    )
    sched = Schedule()
    sched.add(gravedad)
    sched.add(mover)
    sched.build(world)

    # `mover` escribe Position y lee Velocity, que `gravedad` escribe: hay
    # conflicto, así que el planificador los pone en etapas distintas.
    assert len(sched.stages) == 2, sched.stages

    for _ in range(60):
        sched.run(world, 1 / 60)
    for (pos,) in world.query(Position):
        assert pos.xyz[0, 1] < -4.0  # ha caído


# ══════════════════════════════════════════════════════════════════════════
#  §6 — Prefabs y escenas
# ══════════════════════════════════════════════════════════════════════════

from engine.ecs import Prefab, Scene, SceneEntry


def ej_prefabs() -> None:
    torreta = Prefab("torreta", (Position(xyz=(0.0, 0.0, 0.0)), Health(hp=500.0)))
    soldado = Prefab("soldado", (Position(xyz=(0.0, 0.0, 0.0)), Health(hp=100.0), Enemy()))

    nivel = Scene(
        "nivel-1",
        (
            SceneEntry(torreta, count=4),
            SceneEntry(soldado, count=40),
        ),
    )

    # La escena es DATO: se puede preguntar sin crear nada.
    assert nivel.entity_count == 44, nivel.entity_count

    world = World()
    creadas = nivel.load(world)  # vacía el mundo y puebla
    assert len(creadas["soldado"]) == 40


# ══════════════════════════════════════════════════════════════════════════
#  §8 — Física: colisión, movimiento, raycast
# ══════════════════════════════════════════════════════════════════════════

from engine.physics import GRAVITY, CollisionWorld, integrate, masses_to_inverse
from engine.spatial import NO_HIT, SpatialGrid, raycast, raycast_many


def ej_colision() -> None:
    n = 500
    rng = np.random.default_rng(3)
    pos = np.zeros((n, 3), dtype=np.float32)
    pos[:, ::2] = rng.uniform(-20, 20, (n, 2)).astype(np.float32)

    mundo = CollisionWorld(
        origin=(-30.0, -30.0),
        extent=(60.0, 60.0),
        radio=0.5,
        capacidad=n,
        cota_pares=200_000,
    )
    for _ in range(20):
        stats = mundo.step(pos)  # resuelve EN SU SITIO sobre `pos`

    peor, sobre = mundo.penetracion_honesta(pos)
    assert sobre == 0, f"quedan {sobre} pares solapados (peor {peor:.4f})"
    assert isinstance(stats.pares_resueltos, int)


def ej_movimiento() -> None:
    pos = np.zeros((3, 3), dtype=np.float32)
    vel = np.zeros((3, 3), dtype=np.float32)
    g = np.array([0.0, -GRAVITY, 0.0], dtype=np.float32)
    # Masa 0 = inmóvil. Se guarda la INVERSA para que «inmóvil» sea un cero.
    w = masses_to_inverse(np.array([1.0, 5.0, 0.0], dtype=np.float32))

    for _ in range(60):
        integrate(pos, vel, dt=1 / 60, gravity=g, inv_mass=w)

    assert pos[0, 1] == pos[1, 1]  # la masa no cambia la caída libre
    assert pos[2, 1] == 0.0  # el de masa infinita no cae


def ej_raycast() -> None:
    rng = np.random.default_rng(5)
    centros = rng.uniform(-30, 30, (400, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(-30.0, -30.0), extent=(60.0, 60.0), cell_size=2.0)
    grid.rebuild(centros)

    # Un rayo suelto.
    h = raycast(grid, (-40.0, 0.0), (1.0, 0.0), radii=0.5, centers_xz=centros)
    if h.hit:
        assert 0.0 <= h.t < math.inf
        assert h.index != NO_HIT

    # Mil de golpe: este es el camino que baja a C.
    origenes = rng.uniform(-40, 40, (1000, 2)).astype(np.float32)
    angulos = rng.uniform(0, 2 * math.pi, 1000)
    dirs = np.stack([np.cos(angulos), np.sin(angulos)], axis=1).astype(np.float32)
    idx, t, celdas = raycast_many(grid, origenes, dirs, radii=0.5, centers_xz=centros)
    assert idx.shape == (1000,) and t.shape == (1000,) and celdas.shape == (1000,)


# ══════════════════════════════════════════════════════════════════════════
#  §11 — Entrada: acciones, no teclas
# ══════════════════════════════════════════════════════════════════════════

from engine.platform import (
    ActionMap,
    Binding,
    FakeGamepadSource,
    Gamepad,
    GamepadButton,
    InputState,
    Key,
)


def ej_acciones() -> None:
    acciones = ActionMap()
    acciones.bind("saltar", Binding(key=Key.SPACE), Binding(pad_button=GamepadButton.A))

    fuente = FakeGamepadSource()
    pad = Gamepad(source=fuente)
    # En un juego el estado del teclado lo trae ; aquí
    # basta uno vacío. **No puede ser **: si alguna acción tiene un
    # binding de tecla,  lo consulta.
    teclado = InputState()

    fuente.press(GamepadButton.A)
    pad.update()
    acciones.update(teclado, pad)
    assert acciones.pressed("saltar")
    assert acciones.just_pressed("saltar")

    pad.update()  # el botón sigue pulsado: ya no es un FLANCO
    acciones.update(teclado, pad)
    assert acciones.pressed("saltar") and not acciones.just_pressed("saltar")

    fuente.press()  # soltar
    pad.update()
    acciones.update(teclado, pad)
    assert acciones.just_released("saltar")


# ══════════════════════════════════════════════════════════════════════════
#  §12 — Audio: una voz en el mundo
# ══════════════════════════════════════════════════════════════════════════

from engine.audio import Listener, Mixer, Voice, tono


def ej_audio() -> None:
    oyente = Listener(position=(0.0, 0.0, 0.0), forward=(0.0, 0.0, -1.0), right=(1.0, 0.0, 0.0))
    mezclador = Mixer(listener=oyente)

    mezclador.add(Voice(tono(440.0, 512), world_pos=(0.0, 0.0, -1.0)))
    mezclador.add(Voice(tono(440.0, 512), world_pos=(0.0, 0.0, -10.0)))

    bloque = mezclador.mezclar()  # (BLOQUE, 2) float32, listo para la tarjeta
    assert bloque.shape[1] == 2
    assert mezclador.voces_activas == 2


# ══════════════════════════════════════════════════════════════════════════
#  §13 — Tiempo de juego: la pausa que sí es una pausa
# ══════════════════════════════════════════════════════════════════════════

from engine.core import GameClock
from engine.ecs import SystemPhase


def ej_reloj() -> None:
    reloj = GameClock(fixed_dt=1 / 60)

    pasos = sum(reloj.advance(1 / 60) for _ in range(60))
    assert pasos == 60 and reloj.sim_frame == 60

    reloj.pause()
    assert sum(reloj.advance(1 / 60) for _ in range(60)) == 0
    assert reloj.sim_frame == 60  # la simulación no avanzó

    reloj.resume()
    reloj.scale = 0.5  # cámara lenta
    assert sum(reloj.advance(1 / 60) for _ in range(120)) == 60

    assert SystemPhase.PRESENTATION is not SystemPhase.SIMULATION


# ══════════════════════════════════════════════════════════════════════════
#  §14 — Guardar y cargar
# ══════════════════════════════════════════════════════════════════════════

from engine.serial import ModuleScratch, checksum, load, save


def ej_guardado() -> None:
    world = World()
    world.spawn_batch(
        50,
        Position(xyz=np.arange(150, dtype=np.float32).reshape(50, 3)),
        Health(hp=np.full(50, 42.0, dtype=np.float32)),
    )

    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "partida.mw"
        save(world, ruta, frame_index=1234)

        destino = World()
        info = load(destino, ruta)

        assert info.frame_index == 1234
        assert checksum(destino) == checksum(world)  # bit a bit


def ej_scratch() -> None:
    """El estado que NO vive en el ECS también tiene que viajar en la partida."""
    from engine.serial.scratch import clear_registry

    clear_registry()
    try:
        s = ModuleScratch("mi_juego.oleadas")
        contador = s.array("cuenta", np.zeros(4, dtype=np.int32))

        world = World()
        world.spawn_batch(1, Position(xyz=np.zeros((1, 3), dtype=np.float32)))
        contador[:] = [3, 1, 4, 1]

        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "p.mw"
            save(world, ruta)
            contador[:] = 0  # el juego sigue corriendo y lo pisa
            destino = World()
            info = load(destino, ruta)

        assert info.scratch_modules == ("mi_juego.oleadas",)
        assert contador.tolist() == [3, 1, 4, 1]  # restaurado EN SU SITIO
    finally:
        clear_registry()


# ══════════════════════════════════════════════════════════════════════════
#  §9 — Animación: esqueletos y poses
# ══════════════════════════════════════════════════════════════════════════

from engine.assets import global_poses, skin_matrices
from engine.assets.skeleton import SkeletonAsset
from engine.render import transform as T


def ej_esqueleto() -> None:
    # Un esqueleto de tres huesos construido a mano. Lo normal es que venga de
    # un `.glb` con `import_skeleton`, pero así el ejemplo no necesita fichero.
    skel = SkeletonAsset(
        names=("raiz", "brazo", "mano"),
        parents=np.array([-1, 0, 1], dtype=np.int32),
        rest_t=np.array([[0, 0, 0], [1, 0, 0], [1, 0, 0]], dtype=np.float32),
        rest_r=np.tile(T.IDENTITY, (3, 1)),
        rest_s=np.ones((3, 3), dtype=np.float32),
        joints=np.arange(3, dtype=np.int32),
        inverse_bind=np.tile(np.eye(4, dtype=np.float32), (3, 1, 1)),
    )
    assert skel.levels == ((0, 1), (1, 2), (2, 3))  # derivados solos

    poses = global_poses(skel)  # (3,4,4) en mundo, ya compuestas con el padre
    assert poses[2, 3, 0] == 2.0  # la mano acumula 1 + 1 en X

    piel = skin_matrices(skel, poses)  # lo que se sube a la GPU
    assert piel.shape == (3, 4, 4)


# ══════════════════════════════════════════════════════════════════════════
#  §7 — Transform: rotar y escalar
# ══════════════════════════════════════════════════════════════════════════


def ej_transform() -> None:
    q = T.from_axis_angle([0.0, 1.0, 0.0], math.radians(90.0))
    v = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
    assert np.allclose(T.rotate(q, v)[0], [0.0, 0.0, -1.0], atol=1e-6)

    # Escalar → rotar → trasladar. El orden es el contrato.
    out = T.apply_trs(v, q, np.array([2.0, 1.0, 1.0]), np.array([10.0, 0.0, 0.0]))
    assert np.allclose(out[0], [10.0, 0.0, -2.0], atol=1e-5)


# ══════════════════════════════════════════════════════════════════════════
#  §16 — Medir: los presupuestos
# ══════════════════════════════════════════════════════════════════════════

from engine.core import FrameStats


def ej_medir() -> None:
    stats = FrameStats(capacity=600)
    for x in range(1, 101):
        stats.record(x / 1000.0)  # segundos
    assert 50.0 <= stats.p50_ms <= 51.0
    assert stats.p99_ms >= stats.p50_ms


# ══════════════════════════════════════════════════════════════════════════

EJEMPLOS = [
    ("§4  mundo, entidades y queries", ej_mundo_basico),
    ("§4  command buffer", ej_command_buffer),
    ("§5  sistemas y planificador", ej_schedule),
    ("§6  prefabs y escenas", ej_prefabs),
    ("§7  transform", ej_transform),
    ("§8  colisión", ej_colision),
    ("§8  movimiento", ej_movimiento),
    ("§8  raycast", ej_raycast),
    ("§9  esqueleto y poses", ej_esqueleto),
    ("§11 entrada por acciones", ej_acciones),
    ("§12 audio espacial", ej_audio),
    ("§13 tiempo de juego", ej_reloj),
    ("§14 guardar y cargar", ej_guardado),
    ("§14 scratch de módulo", ej_scratch),
    ("§16 medir", ej_medir),
]


def main() -> int:
    fallos = 0
    for nombre, fn in EJEMPLOS:
        try:
            fn()
            print(f"  ok   {nombre}")
        except Exception as exc:
            fallos += 1
            print(f"  FALLA {nombre}: {type(exc).__name__}: {exc}")
    print(f"\n{len(EJEMPLOS) - fallos} de {len(EJEMPLOS)} ejemplos del manual pasan.")
    return 1 if fallos else 0


if __name__ == "__main__":
    raise SystemExit(main())
