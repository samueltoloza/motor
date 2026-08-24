"""Geometría procedimental para los bancos y tests de colisión de la Fase 20.

**Es procedimental por decisión declarada, no por comodidad.** El diseño v1 pedía
«malla real importada por glTF» y el panel encontró dos cosas: todo el `.glb` del
repositorio son un cubo de 12 triángulos y una pirámide de 5; y `import_glb`
**ignora las transformadas de nodo**, así que un nivel autorado se importaría con
todas las mallas apiladas en el origen — y el oráculo de fuerza bruta comería la
misma malla equivocada sin poder verlo.

Lo que esto NO cubre, y está en el §8 del diseño: una malla de artista tiene
distribución continua de tamaños de triángulo y la de aquí es bimodal por
construcción. La *dirección* de los resultados es geométrica y no debería
moverse; las magnitudes sí.
"""

import numpy as np


def _quad(v: list, a, b, c, d) -> None:
    """Dos triángulos con la vuelta que hace que la normal salga hacia fuera."""
    v += [a, b, c, a, c, d]


def terrain(cells: int = 24, cell: float = 2.0, relief: float = 1.5, seed: int = 7):
    """Terreno teselado con relieve suave. Suelos, sin paredes ni techos."""
    rng = np.random.default_rng(seed)
    height = rng.uniform(0.0, relief, (cells + 1, cells + 1))
    verts: list = []
    for i in range(cells):
        for j in range(cells):
            x0, x1 = i * cell, (i + 1) * cell
            z0, z1 = j * cell, (j + 1) * cell
            _quad(
                verts,
                [x0, height[i, j], z0],
                [x0, height[i, j + 1], z1],
                [x1, height[i + 1, j + 1], z1],
                [x1, height[i + 1, j], z0],
            )
    return np.array(verts, dtype=np.float32), np.arange(len(verts), dtype=np.uint32)


def overhang(cells: int = 24, cell: float = 2.0, seed: int = 7):
    """Terreno con una plataforma suspendida encima: **suelos superpuestos**.

    Es lo que un heightmap no puede representar, y por eso está aquí: sobre la
    zona cubierta hay dos suelos a alturas distintas y `find_floor` tiene que
    elegir el de arriba cuando el punto está sobre él y el de abajo cuando está
    debajo. Una malla sin superposición no ejerce esa decisión.
    """
    verts, _ = terrain(cells, cell, seed=seed)
    verts = list(verts.tolist())
    extent = cells * cell
    lo, hi = extent * 0.3, extent * 0.7
    y = 6.0
    _quad(verts, [lo, y, lo], [lo, y, hi], [hi, y, hi], [hi, y, lo])
    # Y su cara inferior, que es techo: sin ella, la plataforma sería una
    # lámina de un solo lado y `find_ceiling` no tendría nada que encontrar.
    _quad(verts, [lo, y, lo], [hi, y, lo], [hi, y, hi], [lo, y, hi])
    return np.array(verts, dtype=np.float32), np.arange(len(verts), dtype=np.uint32)


def two_floors(size: float = 20.0, gap: float = 4.0):
    """Dos plantas con su techo: la prueba de que el motor distingue pisos.

    Planta baja en y=0 con techo en y=`gap`, planta alta en y=`gap` con techo en
    y=2·`gap`. Un punto entre plantas tiene dos suelos por debajo y dos techos
    por encima, y la respuesta correcta es siempre la de **su** piso.
    """
    verts: list = []
    for k in (0, 1):
        floor_y = k * gap
        ceil_y = floor_y + gap
        _quad(verts, [0, floor_y, 0], [0, floor_y, size], [size, floor_y, size], [size, floor_y, 0])
        _quad(verts, [0, ceil_y, 0], [size, ceil_y, 0], [size, ceil_y, size], [0, ceil_y, size])
    return np.array(verts, dtype=np.float32), np.arange(len(verts), dtype=np.uint32)


def closed_box(size: float = 20.0, subdivisions: int = 6):
    """Caja cerrada y teselada. El banco de fugas de `S4`, y paredes para `S2b`.

    Cerrada a propósito: **salir de ella es medible sin ambigüedad**, que es lo
    que hace falsable al criterio de túnel sin necesitar un test de interioridad
    sobre malla no estanca.
    """
    verts: list = []
    step = size / subdivisions
    for i in range(subdivisions):
        for j in range(subdivisions):
            a0, a1 = i * step, (i + 1) * step
            b0, b1 = j * step, (j + 1) * step
            _quad(verts, [a0, 0, b0], [a0, 0, b1], [a1, 0, b1], [a1, 0, b0])
            _quad(verts, [a0, size, b0], [a1, size, b0], [a1, size, b1], [a0, size, b1])
            _quad(verts, [0, a0, b0], [0, a1, b0], [0, a1, b1], [0, a0, b1])
            _quad(verts, [size, a0, b0], [size, a0, b1], [size, a1, b1], [size, a1, b0])
            _quad(verts, [a0, b0, 0], [a1, b0, 0], [a1, b1, 0], [a0, b1, 0])
            _quad(verts, [a0, b0, size], [a0, b1, size], [a1, b1, size], [a1, b0, size])
    return np.array(verts, dtype=np.float32), np.arange(len(verts), dtype=np.uint32)


def wall_field(
    count: int = 60,
    extent: float = 40.0,
    height: float = 4.0,
    seed: int = 11,
    segments: int = 8,
):
    """Paredes verticales sueltas, orientadas al azar y **teseladas**, sobre un suelo.

    Para `S2b`: lo que se barre es `r/cs`, así que hacen falta paredes repartidas
    con separaciones variadas, no una caja cuyas paredes estén alineadas con los
    ejes de la rejilla.

    **La teselación no es decorativa, y costó un fallo descubrirlo.** Con paredes
    de una pieza —de 1,6 a 5 unidades de largo— su caja XZ es mayor que una celda
    de 2, así que siempre corta la celda del punto y **la consulta a una celda
    suelta no pierde nada**: el sabotaje del criterio quedaba en cero y `S2b`
    pasaba en verde sin ejercer su defecto. Con los trozos por debajo del tamaño
    de celda, un triángulo puede vivir entero en la celda vecina y estar aun así
    al alcance del cuerpo, que es justo el caso que la dilatación por caja
    resuelve y la celda suelta no. Una malla de artista está teselada; la de una
    pieza era el artefacto.
    """
    rng = np.random.default_rng(seed)
    verts: list = []
    _quad(verts, [0, 0, 0], [0, 0, extent], [extent, 0, extent], [extent, 0, 0])
    dy = height / segments
    for _ in range(count):
        cx, cz = rng.uniform(2.0, extent - 2.0, 2)
        angle = rng.uniform(0.0, np.pi)
        half = rng.uniform(0.8, 2.5)
        dx, dz = float(np.cos(angle) * half), float(np.sin(angle) * half)
        for s in range(segments):
            t0, t1 = s / segments, (s + 1) / segments
            ax, az = cx - dx + 2 * dx * t0, cz - dz + 2 * dz * t0
            bx, bz = cx - dx + 2 * dx * t1, cz - dz + 2 * dz * t1
            for k in range(segments):
                y0, y1 = k * dy, (k + 1) * dy
                _quad(verts, [ax, y0, az], [ax, y1, az], [bx, y1, bz], [bx, y0, bz])
    return np.array(verts, dtype=np.float32), np.arange(len(verts), dtype=np.uint32)
