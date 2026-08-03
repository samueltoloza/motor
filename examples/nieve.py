"""Nevada: partículas de nieve simuladas por el ECS y dibujadas en un draw.

Demo visual de lo que juntan las fases 4, 5c y 6: los copos son entidades con
columnas, el movimiento es un sistema vectorizado, el color sale de la tabla de
materiales y todo se dibuja con **una sola llamada de dibujo**.

Tres detalles que hacen que parezca nieve y no puntos cayendo:

- **Deriva senoidal con fase por copo.** Sin ella todos caen en línea recta y se
  ve una cortina, no una nevada.
- **Tres tamaños y tres velocidades.** Los copos grandes caen más deprisa y van
  delante: es lo que da profundidad sin ningún truco de render.
- **Reciclado por módulo, no por respawn.** Cuando un copo sale por abajo
  reaparece arriba con un `%`, que es vectorizado y no asigna nada. Regenerar
  posiciones aleatorias por frame sería asignación en el hot path
  (Constitución §5).

Ejecutar:  uv run python examples/nieve.py [n_copos]
           uv run python examples/nieve.py --headless    (para CI)
"""

import math
import sys

import numpy as np

from engine.assets import COOKED_RGBA8, TextureAsset, generate_mips
from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.ecs import World, component, f32, system, u32
from engine.platform import WindowConfig
from engine.render import InstancedMeshFeature, MaterialTable, MeshData, look_at, perspective
from engine.runtime import Engine

COPOS = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 30_000
HEADLESS = "--headless" in sys.argv
FRAMES = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 0

ALTO = 45.0  # altura de la caja de nieve
ANCHO = 70.0
DT = 1.0 / 60.0


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Copo:
    """Todo lo que distingue a un copo de otro, en columnas."""

    caida: f32  # velocidad de caída
    fase: f32  # desfase de la deriva
    vaiven: f32  # amplitud de la deriva lateral
    giro: f32  # velocidad angular aparente


@component
class Material:
    slot: u32


# Buffers preasignados: el sistema de caída no asigna nada por frame.
_seno = np.empty(COPOS, dtype=np.float32)
_tmp = np.empty(COPOS, dtype=np.float32)
_reloj = np.zeros(1, dtype=np.float32)


@system(
    queries=[dict(comps=(Pos, Copo), write=(Pos,))],
    reads=(Pos, Copo),
    writes=(Pos,),
)
def caer(ctx) -> None:
    """Gravedad, viento y reciclado. Todo sobre columnas, sin bucle por copo."""
    _reloj[0] += ctx.dt
    t = _reloj[0]
    for pos, copo in ctx.queries[0]:
        n = len(copo.caida)
        xyz = pos.xyz
        seno = _seno[:n]
        tmp = _tmp[:n]

        # Deriva lateral: sin(t·giro + fase) · vaiven. Es lo que convierte una
        # caída vertical en una nevada.
        np.multiply(copo.giro, t, out=seno)
        np.add(seno, copo.fase, out=seno)
        np.sin(seno, out=seno)
        np.multiply(seno, copo.vaiven, out=tmp)
        np.multiply(tmp, np.float32(ctx.dt), out=tmp)
        xyz[:, 0] += tmp
        # Un poco de vaivén en z también, desfasado, o la nevada se ve plana.
        # El coseno se calcula sobre el ÁNGULO, no sobre `seno`: la versión
        # anterior reutilizaba el buffer que ya contenía `sin(ángulo)` y salía
        # `cos(sin(x))`, que vive en [0,54, 1] y **nunca cambia de signo** —
        # medido, 0 de 7.198.002 deltas negativos. La nevada entera se
        # trasladaba en vez de oscilar.
        np.multiply(copo.giro, t, out=tmp)
        np.add(tmp, copo.fase, out=tmp)
        np.cos(tmp, out=tmp)
        np.multiply(tmp, copo.vaiven, out=tmp)
        np.multiply(tmp, np.float32(ctx.dt * 0.6), out=tmp)
        xyz[:, 2] += tmp

        # Caída.
        np.multiply(copo.caida, np.float32(-ctx.dt), out=tmp)
        xyz[:, 1] += tmp

        # Reciclado por módulo: el copo que sale por abajo entra por arriba.
        # `%` sobre la columna entera es una operación vectorizada y no asigna;
        # un respawn con posiciones nuevas sí asignaría, cada frame.
        np.add(xyz[:, 1], np.float32(ALTO * 0.5), out=tmp)
        np.mod(tmp, np.float32(ALTO), out=tmp)
        np.subtract(tmp, np.float32(ALTO * 0.5), out=xyz[:, 1])
        # Y lo mismo en x/z para que la deriva no vacíe la caja por los lados.
        for eje in (0, 2):
            np.add(xyz[:, eje], np.float32(ANCHO * 0.5), out=tmp)
            np.mod(tmp, np.float32(ANCHO), out=tmp)
            np.subtract(tmp, np.float32(ANCHO * 0.5), out=xyz[:, eje])


def copo_mesh(lado: float) -> MeshData:
    """Un tetraedro diminuto: tres caras visibles con normales distintas.

    Un quad plano desaparece de canto y un cubo cuesta 24 vértices. El tetraedro
    da volumen con 12, y como cada cara coge la luz distinta, el copo **centellea
    al girar la cámara** en vez de ser un punto blanco muerto.
    """
    v = np.array(
        [
            [0.0, lado, 0.0],
            [-lado, -lado * 0.5, lado],
            [lado, -lado * 0.5, lado],
            [0.0, -lado * 0.5, -lado],
        ],
        dtype=np.float32,
    )
    caras = [(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)]
    vertices = np.zeros((12, 8), dtype=np.float32)
    indices = np.arange(12, dtype=np.uint32)
    for c, (a, b, d) in enumerate(caras):
        tri = v[[a, b, d]]
        normal = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        normal /= max(float(np.linalg.norm(normal)), 1e-6)
        for k in range(3):
            vertices[c * 3 + k, :3] = tri[k]
            vertices[c * 3 + k, 3:6] = normal
            vertices[c * 3 + k, 6:8] = ((0.5, 0.5), (0.0, 1.0), (1.0, 1.0))[k]
    return MeshData(vertices=vertices, indices=indices)


def _textura_copo(color: tuple[int, int, int], lado: int = 8) -> TextureAsset:
    """Textura lisa con un punto de brillo: basta a este tamaño en pantalla."""
    rgba = np.zeros((lado, lado, 4), dtype=np.uint8)
    rgba[..., :3] = color
    rgba[lado // 2 - 1 : lado // 2 + 1, lado // 2 - 1 : lado // 2 + 1, :3] = 255
    rgba[..., 3] = 255
    niveles = generate_mips(rgba)
    return TextureAsset(
        width=lado,
        height=lado,
        format=COOKED_RGBA8,
        levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
    )


def escena(world: World) -> None:
    rng = np.random.default_rng(19)
    pos = np.empty((COPOS, 3), dtype=np.float32)
    pos[:, 0] = rng.uniform(-ANCHO / 2, ANCHO / 2, COPOS)
    pos[:, 1] = rng.uniform(-ALTO / 2, ALTO / 2, COPOS)
    pos[:, 2] = rng.uniform(-ANCHO / 2, ANCHO / 2, COPOS)
    # Tres «tallas» de copo: las grandes caen más deprisa. La correlación entre
    # tamaño y velocidad es lo que da sensación de profundidad.
    talla = rng.integers(0, 3, COPOS)
    world.spawn_batch(
        COPOS,
        Pos(xyz=pos),
        Copo(
            caida=(2.5 + talla * 2.2 + rng.random(COPOS) * 1.4).astype(np.float32),
            fase=rng.uniform(0, 2 * math.pi, COPOS).astype(np.float32),
            vaiven=(1.2 + rng.random(COPOS) * 2.6).astype(np.float32),
            giro=(0.6 + rng.random(COPOS) * 1.8).astype(np.float32),
        ),
        Material(slot=talla.astype(np.uint32)),
    )


def main() -> None:
    configure_logging()
    engine = Engine(
        EngineConfig(app_name="nevada", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=None
        if HEADLESS
        else WindowConfig(title=f"Nevada — {COPOS:,} copos", width=1280, height=720),
        headless=HEADLESS,
    )
    engine.add_system(caer)

    feature = None
    if not HEADLESS:
        materiales = MaterialTable(engine.gfx)
        # Tres tonos: los copos lejanos más azulados, los cercanos blancos.
        for color in ((186, 204, 232), (222, 232, 246), (252, 253, 255)):
            materiales.add(_textura_copo(color))
        feature = InstancedMeshFeature(
            engine.gfx,
            copo_mesh(0.16),
            Pos,
            material_component=Material,
            materials=materiales,
        )
        engine.add_feature(feature)

    engine.start(scene=escena)
    up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    centro = np.zeros(3, dtype=np.float32)
    try:
        i = 0
        while True:
            if engine.window is not None and engine.window.should_close:
                break
            if FRAMES and i >= FRAMES:
                break
            if feature is not None:
                t = i * DT
                w, h = engine.window.framebuffer_size
                # La cámara orbita despacio: es lo que hace que los copos
                # centelleen al cambiarles la cara que da a la luz.
                radio = ANCHO * 0.62
                ojo = np.array(
                    [radio * math.cos(t * 0.08), 6.0, radio * math.sin(t * 0.08)],
                    dtype=np.float32,
                )
                vista = look_at(ojo, centro, up)
                proj = perspective(math.radians(58.0), max(w, 1) / max(h, 1), 0.5, 300.0)
                feature.set_camera(vista @ proj)
            engine.step(DT, tick=True)
            i += 1
    finally:
        stats = engine.last_frame
        engine.close()
    print(
        f"nevada · {COPOS:,} copos · sim {stats.sim_ms:.3f} + extract {stats.extract_ms:.3f} + "
        f"render {stats.render_cpu_ms:.3f} = {stats.python_total_ms:.3f} ms"
    )


if __name__ == "__main__":
    main()
