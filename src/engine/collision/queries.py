"""Las tres consultas del cuerpo (L2) — subsistema 64, criterios `S2`, `S2b`, `S3`.

Lo que un cuerpo pregunta cada frame: qué suelo tengo debajo, qué techo encima, y
qué paredes me rodean. Son tres preguntas distintas sobre tres subconjuntos
distintos de la misma malla, y las tres se responden **por lotes**.

## Por lotes, y con un aviso

La firma es `find_floor(grid, points)` con `points` de forma `(M, 3)`; un
personaje solo es `M = 1`. El panel midió **336× de caída del coste por cuerpo**
entre M=1 y M=1.000 (241,90 µs/cuerpo contra 0,73), así que el mismo código sirve
a quinientos enemigos — que es donde este motor gana.

El aviso es la otra cara: **a M pequeña el impuesto fijo de numpy domina**. Una
consulta de un solo cuerpo cuesta 0,19–0,24 ms de suelo puro sobre un techo de
gameplay de 1,5 ms, porque son decenas de llamadas de numpy sobre arrays
diminutos. Por eso el movimiento (subsistema 65) tiene **camino doble** con su M
de cruce declarada, y por eso conviene meter al jugador en el mismo lote que todo
lo demás en vez de consultarlo aparte.

## Las cotas son parte de la pregunta, no afinado

`max_drop` y `max_rise` van en la firma porque sin ellas la pregunta cambia:
«el suelo más alto por debajo», sin cota inferior, hace candidata a **toda**
planta inferior de un edificio. Medido en el panel sobre torres de 1 a 32
plantas: los candidatos crecen ×7,2 en la rejilla y ×9,0 en un BVH, y declarar
una ventana recupera **×3,01 con cero discrepancias** contra la fuerza bruta
dentro de la ventana.

## El desempate está declarado

Cuando dos triángulos empatan en altura —una costura de la teselación, dos
suelos coplanarios—, gana **el de índice menor**. No es un detalle: sin fijarlo,
dos caminos de código matemáticamente equivalentes eligen distinto y dejan de ser
comparables. El panel lo midió en el resolvedor, donde dos `argmax` sobre
penetraciones idénticas divergían 2,4e-02 m.
"""

import numpy as np

from engine.collision.brute import FLOOR_TOLERANCE, closest_point_triangle
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import SurfaceClass


def _contains_xz_pairs(mesh, point_xz: np.ndarray, tri: np.ndarray, pairs) -> np.ndarray:
    """Contención XZ, par a par. Misma regla que el oráculo de fuerza bruta.

    Se admite el cero en los dos lados para que un punto exactamente sobre una
    arista pertenezca a los dos triángulos que la comparten: si no perteneciera
    a ninguno, cada costura de la teselación sería un agujero por el que caerse.
    """
    qx = point_xz[pairs, 0]
    qz = point_xz[pairs, 1]
    ax, az = mesh.v0[tri, 0], mesh.v0[tri, 2]
    bx, bz = mesh.v1[tri, 0], mesh.v1[tri, 2]
    cx, cz = mesh.v2[tri, 0], mesh.v2[tri, 2]
    c1 = (bx - ax) * (qz - az) - (bz - az) * (qx - ax)
    c2 = (cx - bx) * (qz - bz) - (cz - bz) * (qx - bx)
    c3 = (ax - cx) * (qz - cz) - (az - cz) * (qx - cx)
    return ((c1 >= 0) & (c2 >= 0) & (c3 >= 0)) | ((c1 <= 0) & (c2 <= 0) & (c3 <= 0))


def _reduce_extreme(
    n: int, pairs: np.ndarray, tri: np.ndarray, height: np.ndarray, *, want_max: bool
):
    """El extremo por punto, con el desempate declarado: índice menor gana.

    `lexsort` ordena por la **última** clave primero, así que el orden efectivo
    es (punto, altura, índice) y el primero de cada grupo es el que se busca.
    """
    fill = -np.inf if want_max else np.inf
    out_h = np.full(n, fill, dtype=np.float32)
    out_i = np.full(n, -1, dtype=np.int32)
    if len(pairs) == 0:
        return out_h, out_i

    ranked = -height if want_max else height
    order = np.lexsort((tri, ranked, pairs))
    p = pairs[order]
    first = np.empty(len(p), dtype=bool)
    first[0] = True
    np.not_equal(p[1:], p[:-1], out=first[1:])

    rows = p[first]
    out_h[rows] = height[order][first]
    out_i[rows] = tri[order][first]
    return out_h, out_i


def _find_extreme(
    grid: TriangleGrid,
    points: np.ndarray,
    surface: SurfaceClass,
    *,
    window: float,
    tolerance: float,
    above: bool,
    stats: dict | None,
):
    points = np.ascontiguousarray(points, dtype=np.float32)
    n = len(points)
    mesh = grid.mesh

    pairs, tri = grid.candidates_at(points[:, 0], points[:, 2])
    if stats is not None:
        stats["candidates"] = len(tri)
        stats["candidates_per_point"] = float(len(tri) / n) if n else 0.0

    keep = mesh.surface[tri] == int(surface)
    pairs, tri = pairs[keep], tri[keep]
    if len(tri) == 0:
        fill = -np.inf if not above else np.inf
        return np.full(n, fill, dtype=np.float32), np.full(n, -1, dtype=np.int32)

    inside = _contains_xz_pairs(mesh, points[:, [0, 2]], tri, pairs)
    pairs, tri = pairs[inside], tri[inside]

    px = points[pairs, 0]
    py = points[pairs, 1]
    pz = points[pairs, 2]
    nx, ny, nz = mesh.normal[tri, 0], mesh.normal[tri, 1], mesh.normal[tri, 2]
    height = -(nx * px + nz * pz + mesh.plane_d[tri]) / ny

    if not above:
        ok = (height <= py + tolerance) & (height >= py - window)
    else:
        ok = (height >= py - tolerance) & (height <= py + window)
    return _reduce_extreme(n, pairs[ok], tri[ok], height[ok], want_max=not above)


def find_floor(
    grid: TriangleGrid,
    points: np.ndarray,
    *,
    max_drop: float = np.inf,
    tolerance: float = FLOOR_TOLERANCE,
    stats: dict | None = None,
):
    """El suelo más alto bajo cada punto. `(height, index)`, `-1` si no hay.

    `stats`, si se pasa, recibe `candidates` y `candidates_per_point`: el
    predictor del coste de la rejilla, que el panel midió casi lineal — 0,23 ms
    por candidato y consulta a M=1.000, plano sobre un factor 14 de candidatos.
    Sin publicarlo, una degradación por celda mal dimensionada solo se ve
    cronometrando.
    """
    return _find_extreme(
        grid,
        points,
        SurfaceClass.FLOOR,
        window=max_drop,
        tolerance=tolerance,
        above=False,
        stats=stats,
    )


def find_ceiling(
    grid: TriangleGrid,
    points: np.ndarray,
    *,
    max_rise: float = np.inf,
    tolerance: float = FLOOR_TOLERANCE,
    stats: dict | None = None,
):
    """El techo más bajo sobre cada punto. `(height, index)`, `+inf` si no hay."""
    return _find_extreme(
        grid,
        points,
        SurfaceClass.CEILING,
        window=max_rise,
        tolerance=tolerance,
        above=True,
        stats=stats,
    )


def find_walls(grid: TriangleGrid, points: np.ndarray, radius: float, *, stats: dict | None = None):
    """Pares `(punto, triángulo)` de clase pared a distancia ≤ `radius`.

    Devuelve el **conjunto**, ordenado por punto y luego por triángulo, no un
    reducido: quedarse con «la pared más cercana» escondería justo lo que `S2b`
    busca, que es cuáles se perdieron.

    La recolección va por la **caja del cuerpo dilatada por su radio**
    (`candidates_in_box`), no por la celda del punto ni por un anillo fijo. Con
    la celda suelta se pierden pares desde `r/cs = 0,10`; con anillo 3×3 se
    aguanta hasta `r/cs = 1,0` y se rompe después.
    """
    points = np.ascontiguousarray(points, dtype=np.float32)
    mesh = grid.mesh

    pairs, tri = grid.candidates_in_box(points[:, 0], points[:, 2], radius)
    if stats is not None:
        stats["candidates"] = len(tri)
        stats["candidates_per_point"] = float(len(tri) / len(points)) if len(points) else 0.0

    keep = mesh.surface[tri] == int(SurfaceClass.WALL)
    pairs, tri = pairs[keep], tri[keep]
    if len(tri) == 0:
        empty = np.empty(0, dtype=np.int32)
        return empty, empty.copy()

    # Una caja puede cubrir varias celdas y un triángulo estar en varias de
    # ellas: el mismo par aparecería dos veces y el conjunto dejaría de ser un
    # conjunto. `S2b` compara conjuntos, así que el duplicado sería una
    # discrepancia contra la fuerza bruta y no un detalle de eficiencia.
    key = pairs * (mesh.count + 1) + tri
    key = np.unique(key)
    pairs = key // (mesh.count + 1)
    tri = (key % (mesh.count + 1)).astype(np.int32)

    q = closest_point_triangle(points[pairs], mesh.v0[tri], mesh.v1[tri], mesh.v2[tri])
    delta = q - points[pairs]
    hit = np.einsum("ij,ij->i", delta, delta) <= np.float32(radius) ** 2
    return pairs[hit].astype(np.int32), tri[hit]


def raycast(
    grid: TriangleGrid,
    origins: np.ndarray,
    directions: np.ndarray,
    max_distance: float,
    *,
    stats: dict | None = None,
    precise: bool = False,
):
    """Primer impacto de cada rayo contra la malla. `(t, index)`, `inf` si no hay.

    Con `precise=True` se calcula la intersección en doble precisión y se
    admite el mismo redondeo en las aristas que en el colisionador escalar.
    El resultado del lote conserva el formato de precisión simple.

    Möller–Trumbore **sin descarte de caras traseras**: un rayo de cámara que
    arranca dentro de una columna tiene que chocar con su cara interior, y
    descartarla dejaría a la cámara atravesándola sin enterarse.

    ## La recolección es conservadora a propósito

    Los candidatos salen de la caja que envuelve el segmento, no de un recorrido
    DDA celda a celda. Es **exacto** —no pierde ningún triángulo— y toca más
    celdas de las necesarias: para un brazo de cámara de unos metros sobre celda
    de 2 son del orden de dieciséis, y ese es todo el coste. Un DDA como el de
    `engine.native.ray` sería más barato para rayos largos, y el día que haga
    falta disparar armas o trazar visibilidad a distancia habrá que escribirlo;
    para acortar un brazo de cámara, escribirlo hoy sería optimizar sin banco.
    """
    dtype = np.float64 if precise else np.float32
    origins = np.ascontiguousarray(origins, dtype=dtype)
    directions = np.ascontiguousarray(directions, dtype=dtype)
    n = len(origins)
    mesh = grid.mesh

    # **Un rayo enfermo no puede enfermar al lote.** El `reach` era un escalar
    # `np.max` sobre todos: un solo NaN volvía NaN la caja de consulta de todos
    # los rayos, `_cell_span` lo casteaba a la celda 0 y **tres rayos sanos
    # perdían su impacto** por culpa de uno malo. Y sin NaN pasaba lo mismo en
    # suave: un rayo de 60 m dilataba la caja de cuatro rayos cortos y los
    # candidatos pasaban de 248 a 21.824, ×88.
    finito = np.isfinite(origins).all(axis=1) & np.isfinite(directions).all(axis=1)
    if not np.all(finito):
        raise ValueError(
            f"{int((~finito).sum())} de {n} rayos tienen origen o dirección no finitos. "
            f"Un NaN aquí no se queda en su rayo: contamina la recolección de todo el lote"
        )

    ends = origins + directions * dtype(max_distance)
    center_x = (origins[:, 0] + ends[:, 0]) * 0.5
    center_z = (origins[:, 2] + ends[:, 2]) * 0.5
    half = np.maximum(np.abs(ends[:, 0] - origins[:, 0]), np.abs(ends[:, 2] - origins[:, 2])) * 0.5
    if precise:
        # La rejilla guarda el radio en float32. Redondear la caja hacia
        # fuera para conservar la celda del origen y la del extremo. El
        # límite del impacto sigue comprobándose con su valor original.
        half = np.nextafter(half.astype(np.float32), np.float32(np.inf))

    pairs, tri = grid.candidates_in_box(center_x, center_z, half)
    if stats is not None:
        stats["candidates"] = len(tri)
    out_t = np.full(n, np.inf, dtype=np.float32)
    out_i = np.full(n, -1, dtype=np.int32)
    if len(tri) == 0:
        return out_t, out_i

    vertices = mesh.v0[tri].astype(dtype, copy=False)
    e1 = mesh.v1[tri] - vertices
    e2 = mesh.v2[tri] - vertices
    d = directions[pairs]
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    parallel = np.abs(det) < 1e-9
    inv = np.where(parallel, 0.0, 1.0 / np.where(parallel, 1.0, det))

    tv = origins[pairs] - vertices
    u = np.einsum("ij,ij->i", tv, pv) * inv
    qv = np.cross(tv, e1)
    v = np.einsum("ij,ij->i", d, qv) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv

    margin = 1e-12 if precise else 0.0
    hit = (
        ~parallel
        & (u >= -margin)
        & (v >= -margin)
        & (u + v <= 1.0 + margin)
        & (t >= 0.0)
        & (t <= max_distance)
    )
    if not np.any(hit):
        return out_t, out_i
    return _reduce_extreme(n, pairs[hit], tri[hit], t[hit].astype(np.float32), want_max=False)
