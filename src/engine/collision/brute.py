"""Fuerza bruta: el oráculo de las consultas (L2) — subsistema 63.

**Este módulo se escribió antes que el índice, y esa es su razón de ser.** El
orden no es capricho: es lo que hizo que el raycast de la Fase 11 saliera
correcto. Un índice espacial es una optimización, y una optimización sin oráculo
no se puede declarar correcta — solo rápida. Los criterios `S2`, `S2b` y `S3` de
esta fase comparan contra lo de aquí, y el control de `S4` repite el banco de
fugas recogiendo por fuerza bruta para distinguir un túnel real de un fallo del
índice.

También lo pide la Constitución §2: el camino puro se **conserva** como
referencia y test, porque es lo que hace falsable a la optimización.

No es rápido y no pretende serlo: prueba todos los triángulos de la clase contra
todos los puntos. En el panel, una consulta de 1.000 puntos contra 43.808 suelos
costó **6.474,9 ms** frente a los 0,73 ms de la rejilla. Se trocea por bloques de
puntos porque la matriz completa no cabe: 10.000 × 43.808 son 438 millones de
elementos por array temporal.

## La semántica que el oráculo define

Lo que estas funciones devuelven **es** la definición de las consultas; lo que
haga el índice se juzga contra esto y no al revés.

- **`find_floor`**: de los triángulos de clase suelo cuya proyección XZ contiene
  al punto y cuya altura de plano no está por encima del punto (con tolerancia),
  el de **mayor** altura. Acotado por abajo por `max_drop`.
- **`find_ceiling`**: el simétrico por arriba, el de **menor** altura, acotado
  por `max_rise`.
- **`find_walls`**: todos los pares punto-triángulo de clase pared cuya
  distancia en 3D no supera el radio del cuerpo. Devuelve el **conjunto**, no un
  reducido: `S2b` compara conjuntos porque un reducido esconde qué se perdió.

## Las dos cotas no son afinado, son semántica

`max_drop` existe porque «el suelo más alto por debajo», sin cota inferior, hace
candidata a **toda** planta inferior de un edificio: el panel midió que los
candidatos crecen ×7,2 en una rejilla y ×9,0 en un BVH al pasar de 1 a 32
plantas. Es una propiedad de la pregunta, no de la estructura, y por eso la cota
vive en la firma de las dos —oráculo e índice— o dejarían de responder a la
misma pregunta.
"""

import numpy as np

from engine.collision.mesh import CollisionMesh, SurfaceClass

#: Cuánto puede estar un suelo por encima del punto y seguir contando como suyo.
#:
#: Sin tolerancia, un cuerpo exactamente apoyado se queda sin suelo en cuanto el
#: redondeo de float32 pone el plano un ULP por encima de sus pies, y el frame
#: siguiente cae. Es el mismo motivo por el que la resolución de penetración
#: tiene piel.
FLOOR_TOLERANCE = 1e-4

#: Puntos por bloque. La matriz temporal es `bloque × triángulos`, así que esto
#: acota la memoria del oráculo, no su velocidad.
_BLOCK = 256


def _contains_xz(
    mesh: CollisionMesh, tris: np.ndarray, px: np.ndarray, pz: np.ndarray
) -> np.ndarray:
    """`(p, t)` booleano: la proyección XZ del triángulo contiene al punto.

    Signo de los tres productos cruzados en 2D. Se acepta cualquier orientación
    —un triángulo mirando hacia abajo proyecta invertido— exigiendo que los tres
    tengan el mismo signo, con el cero admitido en los dos lados para que un
    punto exactamente sobre una arista pertenezca a los dos triángulos que la
    comparten. Si no perteneciera a ninguno, una costura de la teselación sería
    un agujero por el que se cae.
    """
    ax, az = mesh.v0[tris, 0], mesh.v0[tris, 2]
    bx, bz = mesh.v1[tris, 0], mesh.v1[tris, 2]
    cx, cz = mesh.v2[tris, 0], mesh.v2[tris, 2]

    qx = px[:, None]
    qz = pz[:, None]
    c1 = (bx - ax) * (qz - az) - (bz - az) * (qx - ax)
    c2 = (cx - bx) * (qz - bz) - (cz - bz) * (qx - bx)
    c3 = (ax - cx) * (qz - cz) - (az - cz) * (qx - cx)
    return ((c1 >= 0) & (c2 >= 0) & (c3 >= 0)) | ((c1 <= 0) & (c2 <= 0) & (c3 <= 0))


def _plane_height(mesh: CollisionMesh, tris: np.ndarray, px: np.ndarray, pz: np.ndarray):
    """Altura del plano del triángulo sobre cada `(x, z)`. `(p, t)`.

    Despejar `y` de `n·x + d = 0` es exacto mientras `ny != 0`, y eso lo
    garantiza la clase: un suelo tiene `ny > NORMAL_Y_FLOOR` y un techo
    `ny < -NORMAL_Y_FLOOR`. Llamarla con triángulos de clase pared divide por
    algo que puede ser cero, y por eso no se llama con ellos.
    """
    nx = mesh.normal[tris, 0]
    ny = mesh.normal[tris, 1]
    nz = mesh.normal[tris, 2]
    d = mesh.plane_d[tris]
    return -(nx * px[:, None] + nz * pz[:, None] + d) / ny


def _find_extreme(
    mesh: CollisionMesh,
    points: np.ndarray,
    surface: SurfaceClass,
    *,
    window: float,
    tolerance: float,
    above: bool,
):
    """Núcleo común de suelo y techo. `above=False` busca por debajo del punto."""
    points = np.ascontiguousarray(points, dtype=np.float32)
    n = len(points)
    height = np.full(n, -np.inf if not above else np.inf, dtype=np.float32)
    index = np.full(n, -1, dtype=np.int32)

    tris = mesh.of_class(surface)
    if len(tris) == 0:
        return height, index

    for lo in range(0, n, _BLOCK):
        hi = min(lo + _BLOCK, n)
        px, py, pz = points[lo:hi, 0], points[lo:hi, 1], points[lo:hi, 2]

        y = _plane_height(mesh, tris, px, pz)
        ok = _contains_xz(mesh, tris, px, pz)
        if not above:
            ok &= y <= py[:, None] + tolerance
            ok &= y >= py[:, None] - window
            best = np.where(ok, y, -np.inf).argmax(axis=1)
        else:
            ok &= y >= py[:, None] - tolerance
            ok &= y <= py[:, None] + window
            best = np.where(ok, y, np.inf).argmin(axis=1)

        found = ok.any(axis=1)
        rows = np.flatnonzero(found)
        if len(rows):
            chosen = best[rows]
            height[lo + rows] = y[rows, chosen]
            index[lo + rows] = tris[chosen]
    return height, index


def find_floor_brute(
    mesh: CollisionMesh,
    points: np.ndarray,
    *,
    max_drop: float = np.inf,
    tolerance: float = FLOOR_TOLERANCE,
):
    """El suelo más alto bajo cada punto. `(height, index)`, `index = -1` si no hay.

    `height` vale `-inf` donde no hay suelo, que es lo correcto y no un centinela
    arbitrario: cualquier comparación «¿estoy por encima de mi suelo?» sigue
    dando la respuesta buena sin ramas especiales.
    """
    return _find_extreme(
        mesh, points, SurfaceClass.FLOOR, window=max_drop, tolerance=tolerance, above=False
    )


def find_ceiling_brute(
    mesh: CollisionMesh,
    points: np.ndarray,
    *,
    max_rise: float = np.inf,
    tolerance: float = FLOOR_TOLERANCE,
):
    """El techo más bajo sobre cada punto. `(height, index)`, `+inf` si no hay."""
    return _find_extreme(
        mesh, points, SurfaceClass.CEILING, window=max_rise, tolerance=tolerance, above=True
    )


def closest_point_triangle(
    p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray
) -> np.ndarray:
    """Punto del triángulo más cercano a `p`, por regiones de Voronoi.

    Referencia legible y vectorizada, que es lo que la Constitución §2 llama
    *fallback puro conservado como oráculo*. Las siete regiones —tres vértices,
    tres aristas y el interior— se evalúan todas y se eligen en cascada; una
    versión rápida cortocircuitaría, pero entonces dejaría de ser el oráculo
    contra el que la rápida se compara.

    El panel la verificó contra un muestreo baricéntrico denso de 240
    subdivisiones, con triángulos casi degenerados incluidos: **≤ el oráculo en
    400 de 400**, con un exceso máximo de 4,667e-06 que es ruido de float32.
    """
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = np.einsum("...i,...i->...", ab, ap)
    d2 = np.einsum("...i,...i->...", ac, ap)

    bp = p - b
    d3 = np.einsum("...i,...i->...", ab, bp)
    d4 = np.einsum("...i,...i->...", ac, bp)

    cp = p - c
    d5 = np.einsum("...i,...i->...", ab, cp)
    d6 = np.einsum("...i,...i->...", ac, cp)

    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2

    with np.errstate(divide="ignore", invalid="ignore"):
        denom = va + vb + vc
        inv = np.where(denom != 0, 1.0 / np.where(denom != 0, denom, 1.0), 0.0)
        v = vb * inv
        w = vc * inv
        interior = a + ab * v[..., None] + ac * w[..., None]

        t_ab = np.where((d1 - d3) != 0, d1 / np.where((d1 - d3) != 0, d1 - d3, 1.0), 0.0)
        on_ab = a + ab * t_ab[..., None]

        t_ac = np.where((d2 - d6) != 0, d2 / np.where((d2 - d6) != 0, d2 - d6, 1.0), 0.0)
        on_ac = a + ac * t_ac[..., None]

        num_bc = d4 - d3
        den_bc = (d4 - d3) + (d5 - d6)
        t_bc = np.where(den_bc != 0, num_bc / np.where(den_bc != 0, den_bc, 1.0), 0.0)
        on_bc = b + (c - b) * t_bc[..., None]

    out = interior
    out = np.where(((va <= 0) & (num_bc >= 0) & ((d5 - d6) >= 0))[..., None], on_bc, out)
    out = np.where(((vb <= 0) & (d2 >= 0) & (d6 <= 0))[..., None], on_ac, out)
    out = np.where(((vc <= 0) & (d1 >= 0) & (d3 <= 0))[..., None], on_ab, out)
    out = np.where(((d6 >= 0) & (d5 <= d6))[..., None], c, out)
    out = np.where(((d3 >= 0) & (d4 <= d3))[..., None], b, out)
    out = np.where(((d1 <= 0) & (d2 <= 0))[..., None], a, out)
    return out


def find_walls_brute(mesh: CollisionMesh, points: np.ndarray, radius: float):
    """Pares `(punto, triángulo)` de clase pared a distancia ≤ `radius`.

    Devuelve dos arrays paralelos de índices, ordenados por punto y luego por
    triángulo. **Es un conjunto, no un reducido**, y `S2b` lo compara como tal:
    quedarse con «la pared más cercana» escondería exactamente lo que el
    criterio busca — cuáles se perdieron.
    """
    points = np.ascontiguousarray(points, dtype=np.float32)
    tris = mesh.of_class(SurfaceClass.WALL)
    if len(tris) == 0:
        empty = np.empty(0, dtype=np.int32)
        return empty, empty.copy()

    a = mesh.v0[tris]
    b = mesh.v1[tris]
    c = mesh.v2[tris]
    r2 = np.float32(radius) ** 2

    rows: list[np.ndarray] = []
    cols: list[np.ndarray] = []
    for lo in range(0, len(points), _BLOCK):
        hi = min(lo + _BLOCK, len(points))
        block = points[lo:hi, None, :]
        q = closest_point_triangle(block, a[None, :, :], b[None, :, :], c[None, :, :])
        delta = q - block
        hit = np.einsum("ptk,ptk->pt", delta, delta) <= r2
        pi, ti = np.nonzero(hit)
        if len(pi):
            rows.append(pi.astype(np.int32) + lo)
            cols.append(tris[ti])
    if not rows:
        empty = np.empty(0, dtype=np.int32)
        return empty, empty.copy()
    return np.concatenate(rows), np.concatenate(cols).astype(np.int32)
