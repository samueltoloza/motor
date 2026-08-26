"""El nivel del slice, construido en código — subsistema 69 de la Fase 20.

**Procedimental, y declarado.** El diseño v1 pedía «malla real importada por
glTF» y el panel encontró dos cosas que lo impiden: todo el `.glb` del
repositorio son un cubo de 12 triángulos y una pirámide de 5; y `import_glb`
**ignora las transformadas de nodo**, así que un nivel autorado se importaría con
todas las mallas apiladas en el origen — sin que el oráculo de fuerza bruta
pudiera verlo, porque comería la misma malla equivocada.

Arreglar el importador es deuda con nombre y no alcance de esta fase. Mientras
tanto, la geometría de aquí tiene lo que los criterios necesitan ejercer:

- **rampas**, para que el suelo no sea plano y la clasificación por normal tenga
  algo que clasificar;
- **un voladizo**, que es lo que un heightmap no puede representar: dos suelos
  superpuestos y `find_floor` teniendo que elegir;
- **una sala con techo**, para `find_ceiling`;
- **paredes**, teseladas por debajo del tamaño de celda — con paredes de una
  pieza la consulta de radio no pierde nada y el criterio pasa sin ejercer nada;
- **una plataforma móvil**, con su propia malla y su transformada.
"""

import numpy as np

#: Lado del recinto. Cerrado por paredes: un cuerpo que se escapa es medible.
EXTENT = 40.0

#: Altura de las paredes y del techo de la sala.
WALL_HEIGHT = 8.0

#: Altura del voladizo sobre el suelo.
LEDGE_Y = 4.0


def _quad(v: list, a, b, c, d) -> None:
    v += [a, b, c, a, c, d]


def _wall(v: list, x0, z0, x1, z1, y0, y1, segments: int = 4) -> None:
    """Pared teselada. La teselación no es decorativa: ver el docstring."""
    for s in range(segments):
        t0, t1 = s / segments, (s + 1) / segments
        ax, az = x0 + (x1 - x0) * t0, z0 + (z1 - z0) * t0
        bx, bz = x0 + (x1 - x0) * t1, z0 + (z1 - z0) * t1
        for k in range(segments):
            u0, u1 = y0 + (y1 - y0) * k / segments, y0 + (y1 - y0) * (k + 1) / segments
            _quad(v, [ax, u0, az], [ax, u1, az], [bx, u1, bz], [bx, u0, bz])


def build_level():
    """Devuelve `(vertices, faces)` del mundo estático."""
    v: list = []
    e = EXTENT

    # Suelo con relieve: dos rampas suaves y una meseta.
    cells = 16
    step = e / cells
    for i in range(cells):
        for j in range(cells):
            x0, x1 = i * step, (i + 1) * step
            z0, z1 = j * step, (j + 1) * step

            def altura(x, z):
                if 8.0 <= x <= 20.0 and 4.0 <= z <= 16.0:
                    return min(2.0, (x - 8.0) * 0.25)  # rampa que sube al este
                if 24.0 <= x <= 34.0 and 20.0 <= z <= 32.0:
                    return 1.5
                return 0.0

            _quad(
                v,
                [x0, altura(x0, z0), z0],
                [x0, altura(x0, z1), z1],
                [x1, altura(x1, z1), z1],
                [x1, altura(x1, z0), z0],
            )

    # Paredes perimetrales, hacia dentro.
    _wall(v, 0.0, 0.0, e, 0.0, 0.0, WALL_HEIGHT)
    _wall(v, e, 0.0, e, e, 0.0, WALL_HEIGHT)
    _wall(v, e, e, 0.0, e, 0.0, WALL_HEIGHT)
    _wall(v, 0.0, e, 0.0, 0.0, 0.0, WALL_HEIGHT)

    # El voladizo: una losa suspendida, con su cara inferior. Sin la cara de
    # abajo sería una lámina de un solo lado y `find_ceiling` no tendría nada
    # que encontrar debajo de ella.
    lo, hi = 6.0, 16.0
    _quad(v, [lo, LEDGE_Y, lo], [lo, LEDGE_Y, hi], [hi, LEDGE_Y, hi], [hi, LEDGE_Y, lo])
    _quad(v, [lo, LEDGE_Y, lo], [hi, LEDGE_Y, lo], [hi, LEDGE_Y, hi], [lo, LEDGE_Y, hi])

    # Una sala con techo en la esquina lejana: dos plantas de verdad.
    sx0, sz0, sx1, sz1 = 26.0, 4.0, 38.0, 16.0
    _quad(
        v,
        [sx0, WALL_HEIGHT, sz0],
        [sx1, WALL_HEIGHT, sz0],
        [sx1, WALL_HEIGHT, sz1],
        [sx0, WALL_HEIGHT, sz1],
    )
    _quad(
        v,
        [sx0, WALL_HEIGHT, sz0],
        [sx0, WALL_HEIGHT, sz1],
        [sx1, WALL_HEIGHT, sz1],
        [sx1, WALL_HEIGHT, sz0],
    )
    _wall(v, sx0, sz0, sx0, sz1, 0.0, WALL_HEIGHT)

    verts = np.array(v, dtype=np.float32)
    return verts, np.arange(len(v), dtype=np.uint32)


#: Donde se coloca la plataforma movil en el mundo. Vive aqui y no en el bucle
#: del juego porque el **cocinado** tambien la necesita: desde la Fase 22 la
#: plataforma sale al `.glb` como un nodo propio con su transformada, y ese nodo
#: y el que el juego construye tienen que estar en el mismo sitio.
PLATAFORMA_CENTRO = (20.0, 0.9, 30.0)


def build_platform(size: float = 5.0, divisions: int = 4):
    """La plataforma móvil, en **espacio local** y centrada en su origen.

    Centrada porque su transformada la coloca: una malla con su posición
    horneada en los vértices obligaría a reindexarla cada vez que se mueve, que
    es exactamente lo que el subsistema 66 evita — el 93 % del coste de
    reinsertar es reconstruir el índice.
    """
    v: list = []
    step = size / divisions
    half = size / 2.0
    for i in range(divisions):
        for j in range(divisions):
            x0, x1 = -half + i * step, -half + (i + 1) * step
            z0, z1 = -half + j * step, -half + (j + 1) * step
            _quad(v, [x0, 0.0, z0], [x0, 0.0, z1], [x1, 0.0, z1], [x1, 0.0, z0])
    return np.array(v, dtype=np.float32), np.arange(len(v), dtype=np.uint32)
