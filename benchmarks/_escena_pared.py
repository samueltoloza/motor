"""Escena mínima y **sin estado de módulo**, para los bancos de la Fase 7.

Existe por un defecto medido, no por comodidad. `games.colonia.gameplay` guarda
estado mutable a nivel de módulo (`_turnos`, `_grid`, contadores de fallback) que
**sobrevive a `engine.close()`**: dos corridas del mismo código en el mismo
proceso divergen con `max|dif| = 39,08`. Eso rompe cualquier pareado que monte
los dos brazos sobre el slice dentro de un proceso, que es justo lo que exigen
los criterios B y C de la Fase 7.

Aquí todo el estado vive en columnas del `World`. El único array de módulo es
inmutable. Dos corridas seguidas en un proceso son indistinguibles de dos
corridas en procesos distintos, y eso está verificado en `tests/test_physics.py`.

La escena no simula un colony sim: son agentes rebotando en una caja. Es
deliberado — un banco de **plataforma** no debe heredar la lógica del juego,
porque entonces mide las dos cosas y no puede atribuir ninguna.
"""

import numpy as np

from engine.ecs import component, f32, system, u32

MUNDO_ALTO = 0.0
VELOCIDAD = 12.0
# Constante, no estado: se lee y nunca se escribe, así que no arrastra nada
# entre corridas. Es la caja en la que rebotan los agentes.
LIMITE = np.float32(110.0)


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Vel:
    """La velocidad vive en una columna, no en un global del módulo.

    Es la diferencia entre una escena reproducible y una que arrastra estado
    entre corridas del mismo proceso.
    """

    xyz: tuple[f32, 3]


@component
class Material:
    slot: u32


@system(
    queries=[dict(comps=(Pos, Vel), write=(Pos, Vel))],
    reads=(Pos, Vel),
    writes=(Pos, Vel),
)
def mover_recto(ctx) -> None:
    """Avanza y rebota en las paredes de la caja. Vectorizado, sin temporales
    por entidad más allá de los que numpy necesita para la máscara."""
    limite = LIMITE
    for pos, vel in ctx.queries[0]:
        pos.xyz += vel.xyz * np.float32(ctx.dt)
        # Rebote: invertir la componente de quien se pasó, y recolocarlo dentro.
        # `np.where` sobre la columna entera, nunca elemento a elemento.
        fuera = np.abs(pos.xyz) > limite
        if fuera.any():
            np.copyto(vel.xyz, -vel.xyz, where=fuera)
            np.clip(pos.xyz, -limite, limite, out=pos.xyz)
        pos.xyz[:, 1] = MUNDO_ALTO


def poblar(world, agentes: int, mundo: float, *, semilla: int = 7) -> None:
    """Siembra `agentes` con posición y velocidad deterministas."""
    rng = np.random.default_rng(semilla)
    pos = rng.uniform(-mundo, mundo, (agentes, 3)).astype(np.float32)
    pos[:, 1] = MUNDO_ALTO
    ang = rng.uniform(0.0, 2.0 * np.pi, agentes)
    vel = np.zeros((agentes, 3), dtype=np.float32)
    vel[:, 0] = (np.cos(ang) * VELOCIDAD).astype(np.float32)
    vel[:, 2] = (np.sin(ang) * VELOCIDAD).astype(np.float32)
    world.spawn_batch(
        agentes,
        Pos(xyz=pos),
        Vel(xyz=vel),
        Material(slot=rng.integers(0, 4, agentes, dtype=np.uint32)),
    )


def material_liso(color):
    from engine.assets import COOKED_RGBA8, TextureAsset

    return TextureAsset(
        width=1,
        height=1,
        format=COOKED_RGBA8,
        levels=(np.array([*color, 255], dtype=np.uint8),),
    )


def camara(engine, feature, t: float, mundo: float) -> None:
    """Órbita lenta. La cámara importa en un banco de pared: sin ella la GPU
    puede quedarse sin nada que rasterizar y la espera medida sería otra."""
    import math

    from engine.render import look_at, perspective

    w, h = engine.window.framebuffer_size
    radio = mundo * 1.6
    ojo = np.array(
        [radio * math.cos(t * 0.15), radio * 0.55, radio * math.sin(t * 0.15)], dtype=np.float32
    )
    vista = look_at(ojo, np.zeros(3, dtype=np.float32), np.array([0, 1, 0], dtype=np.float32))
    proj = perspective(math.radians(55.0), max(w, 1) / max(h, 1), 1.0, radio * 4)
    feature.set_camera(vista @ proj)
