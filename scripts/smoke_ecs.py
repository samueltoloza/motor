"""Smoke del ECS: el módulo L2 arranca y simula sin GPU ni ventana.

Vive en un fichero y no en un `python -c` con here-string porque Windows
PowerShell 5.1 **se come las comillas** al pasar el here-string a un ejecutable
nativo: el CI local llevaba fallando con `SyntaxError: '(' was never closed` en
la línea del `print`, después de los tests y sin que el fallo dijera nada del
motor. Un CI que se rompe por su propio andamiaje no mide el proyecto.
"""

from engine.ecs import World, component, f32


@component
class P:
    x: f32


def main() -> int:
    w = World()
    w.spawn_batch(1000, P(x=1.0))
    for (p,) in w.query(P, write=(P,)):
        p.x += 1.0
    assert w.stats()["entities"] == 1000
    print("smoke ECS OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
