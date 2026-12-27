"""Movimiento resuelto contra la malla (L2) — subsistema 65, criterios `S4` y `S5`.

Integrar y resolver, en subpasos acotados. Es el módulo que decide si un cuerpo
atraviesa una pared, y el panel de la Fase 20 midió que **el riesgo no está donde
el diseño v1 lo puso**.

## Los subpasos no son el problema; el núcleo sí

Los subpasos escalan lineal y limpio —×1,94 al doblar k, medido— y `k = 2` basta
para las constantes de un plataformas. Lo que cuesta es que **una ronda de
`move_and_slide` vale 5,63× una ronda de `find_floor`**: el núcleo de penetración
son ~40 operaciones de numpy en 3D contra las ~15 en 2D del test de arista de una
consulta. El multiplicador k viene *después* de ese 5,63.

Por eso `M_MOVE` está declarado en 16 en el diseño: a 1.000 cuerpos con k=2 el
movimiento cuesta 7,93 ms, que es 1,3× el presupuesto de Python **entero** por
frame. Un plataformas mueve al jugador y un puñado de cuerpos contra malla; el
resto de agentes siguen sobre el plano con `engine.physics`, cerrado en la Fase 11.

## ρ, el número que gobierna la fuga

No es «cuántos subpasos»: es un adimensional.

    ρ = k · radius / (v_limit · dt)

Medido sobre 320.000 pruebas cuerpo-frame: **ρ = 0,50 → hasta 16.295 fugas**;
ρ = 0,86 → 2.715; ρ = 1,00 → **1**; **ρ ≥ 1,20 → 0**. De ahí sale
`substeps_for`, y de ahí que `S4` publique ρ y no el número de subpasos, que
suelto no dice nada.

**`V_MAX_FALL` es obligatoria y no una comodidad.** Sin cota de caída la
velocidad no está acotada y **ningún k fijo basta**: un pozo de 200 m alcanza
62,5 m/s y fuga con k=1; uno de 400 m alcanza 88,5 m/s y fuga con k=1 **y con
k=2**.

## Camino doble, y no es una excepción a la norma

A M=1 un subpaso lanza **433 llamadas a numpy para 8 candidatos útiles** — 54
lanzamientos por candidato, todo coste de arranque. El camino de Python puro gana
**×21,7**, con el cruce en M ≈ 64.

La Constitución §2 Nivel B prohíbe el **acceso elemento-a-elemento a arrays
numpy** en hot paths, y lo justifica diciendo que Python puro es más rápido. El
diseño v1 usó esa frase para prohibir justo lo que la frase recomienda. Por eso
`ScalarCollider` **no indexa arrays de numpy elemento a elemento**: copia lo que
necesita a listas de Python una vez, y el coste de esa copia se declara en
`nbytes_estimate`.

## Tres pasadas, unificadas, y con el desempate escrito

La penetración residual contra el número de pasadas, medida: 3,455e-01 →
1,582e-01 → **4,470e-07** → 3,576e-07 para 1, 2, **3**, 4 pasadas. Tres resuelven
las esquinas hasta el épsilon de float32 y la cuarta no compra nada.

La resolución es **unificada sobre la unión de todos los contactos**, nunca
secuencial por fuente: resolver contra una plataforma y luego contra otra deja
**12,6 cm de dependencia del orden con penetración residual exactamente cero** —
un defecto que ningún criterio de penetración puede ver.

Y el desempate está declarado: cuando dos contactos empatan en profundidad, gana
**el de índice de triángulo menor**. Sin fijarlo, los dos caminos de este módulo
divergen —el panel midió 2,4e-02 m entre dos `argmax` que elegían distinto— y su
equivalencia deja de ser comprobable.
"""

import math

import numpy as np

from engine.collision.brute import closest_point_triangle
from engine.collision.grid import TriangleGrid

#: Paso fijo del motor.
DT = 1.0 / 60.0

#: Radio del cuerpo. La fuga arranca en v ≈ radius/dt: medido 15–20 m/s con
#: 0,25, 30–35 con 0,5 y 60–65 con 1,0.
BODY_RADIUS = 0.5

#: Módulo máximo de la velocidad. A 30 m/s con radio 0,5, k=1 dio **1 fuga en
#: 320.000**; a 35 m/s dio 2.715.
V_MAX = 30.0

#: Cota de la caída. **Obligatoria**: sin ella ningún k fijo basta.
V_MAX_FALL = 30.0

#: Margen sobre ρ = 1. La frontera exacta deja 1 fuga por cada 320.000 pruebas;
#: 1,2 deja cero.
RHO_SAFETY = 1.2

#: Pasadas de resolución por subpaso. La cuarta no compra nada.
RESOLVE_PASSES = 3

#: M por encima de la cual el camino de numpy gana al de Python puro.
M_CROSSOVER = 64


def substeps_for(
    *,
    v_limit: float = V_MAX,
    radius: float = BODY_RADIUS,
    dt: float = DT,
    safety: float = RHO_SAFETY,
) -> int:
    """El k que hace ρ ≥ `safety`. Con los valores por omisión, **2**."""
    return max(1, math.ceil(safety * v_limit * dt / radius))


def rho(
    substeps: int,
    *,
    v_limit: float = V_MAX,
    radius: float = BODY_RADIUS,
    dt: float = DT,
) -> float:
    """El adimensional que `S4` publica. Por debajo de 1 se atraviesan paredes."""
    return substeps * radius / (v_limit * dt)


def clamp_velocity(
    velocities: np.ndarray,
    *,
    v_limit: float = V_MAX,
    v_max_fall: float = V_MAX_FALL,
    stats: dict | None = None,
) -> np.ndarray:
    """Acota la caída primero y el módulo después. **En ese orden.**

    La caída es la única componente que crece sin cota, así que se recorta antes
    de mirar el módulo; si se hiciera al revés, un cuerpo en caída libre larga
    llegaría al clamp global con casi toda su velocidad en Y y el recorte le
    robaría la horizontal.

    **Los no finitos se sanean a cero y se cuentan.** Ninguna de las dos cotas
    los ve —`np.maximum(nan, x)` es NaN y `nan > v_limit` es `False`—, así que un
    NaN pasaba entero a la posición y el cuerpo desaparecía de la simulación con
    todos los contadores en verde: `residual_penetration` publicaba `(0.0, 0)`,
    que es el número que mide `S5`, y `find_floor` devolvía «sin suelo», que es
    indistinguible de estar en el aire. Sanear sin contar sería el mismo fallo
    mudo con otro disfraz, así que el contador viaja en `stats`.
    """
    v = np.array(velocities, dtype=np.float32, copy=True)
    malos = ~np.isfinite(v)
    n_malos = int(malos.any(axis=1).sum())
    if n_malos:
        v[malos] = 0.0
    if stats is not None:
        stats["non_finite_velocities"] = n_malos
    np.maximum(v[:, 1], np.float32(-v_max_fall), out=v[:, 1])
    speed = np.linalg.norm(v, axis=1)
    fast = speed > v_limit
    if np.any(fast):
        v[fast] *= (np.float32(v_limit) / speed[fast])[:, None]
    return v


def _deepest_contact(grid: TriangleGrid, p: np.ndarray, radius: float):
    """El contacto más profundo por cuerpo, con el desempate declarado.

    Devuelve `(rows, tri, q)`: qué cuerpos penetran, contra qué triángulo, y en
    qué punto. Vacío si no penetra ninguno.
    """
    mesh = grid.mesh
    pairs, tri = grid.candidates_in_box(p[:, 0], p[:, 2], radius)
    if len(tri) == 0:
        return None

    # La caja es XZ, así que un triángulo veinte metros más arriba entra en la
    # recolección. Descartar por el rango Y del triángulo es exacto —si está
    # entero fuera del alcance vertical del cuerpo, no puede tocarlo— y quita la
    # mayor parte de los candidatos de un nivel con varias plantas.
    y = p[pairs, 1]
    lo = mesh.y_range[tri, 0]
    hi = mesh.y_range[tri, 1]
    near = (lo - radius <= y) & (hi + radius >= y)
    pairs, tri = pairs[near], tri[near]
    if len(tri) == 0:
        return None

    q = closest_point_triangle(p[pairs], mesh.v0[tri], mesh.v1[tri], mesh.v2[tri])
    delta = p[pairs] - q
    dist2 = np.einsum("ij,ij->i", delta, delta)
    hit = dist2 < np.float32(radius) ** 2
    if not np.any(hit):
        return None

    pairs, tri, q, dist2 = pairs[hit], tri[hit], q[hit], dist2[hit]
    order = np.lexsort((tri, dist2, pairs))
    p_sorted = pairs[order]
    first = np.empty(len(p_sorted), dtype=bool)
    first[0] = True
    np.not_equal(p_sorted[1:], p_sorted[:-1], out=first[1:])
    sel = order[first]
    return pairs[sel], tri[sel], q[sel]


def resolve_penetration(
    grid: TriangleGrid,
    positions: np.ndarray,
    *,
    radius: float = BODY_RADIUS,
    passes: int = RESOLVE_PASSES,
) -> np.ndarray:
    """Empuja los cuerpos fuera de la geometría. In-place sobre `positions`.

    Cada pasada resuelve el contacto más profundo de cada cuerpo; las siguientes
    ven el estado ya movido, que es lo que hace converger las esquinas — un
    cuerpo encajado en un vértice de la caja toca tres triángulos y ninguna
    pasada suelta lo saca.
    """
    mesh = grid.mesh
    for _ in range(passes):
        found = _deepest_contact(grid, positions, radius)
        if found is None:
            break
        rows, tri, q = found
        delta = positions[rows] - q
        dist = np.linalg.norm(delta, axis=1)

        # Centro exactamente sobre la superficie: la dirección de salida es
        # indefinida y se toma la normal del triángulo. Sin esta rama, el
        # cuerpo se queda dentro con un 0/0 y la resolución no converge.
        degenerate = dist <= 0.0
        direction = np.empty_like(delta)
        safe = ~degenerate
        direction[safe] = delta[safe] / dist[safe, None]
        direction[degenerate] = mesh.normal[tri[degenerate]]

        positions[rows] += direction * (np.float32(radius) - dist)[:, None]
    return positions


def residual_penetration(
    grid: TriangleGrid, positions: np.ndarray, *, radius: float = BODY_RADIUS
) -> tuple[float, int]:
    """Cuánto queda dentro y cuántos cuerpos. El número que `S5` publica.

    Se mide **después** de resolver y contra la geometría, no contra el estado
    intermedio del resolvedor: lo que interesa no es si el algoritmo cree haber
    terminado, sino si queda alguien dentro.
    """
    found = _deepest_contact(grid, positions, radius)
    if found is None:
        return 0.0, 0
    rows, _, q = found
    dist = np.linalg.norm(positions[rows] - q, axis=1)
    return float(np.max(radius - dist)), len(rows)


def move_and_slide(
    grid: TriangleGrid,
    positions: np.ndarray,
    velocities: np.ndarray,
    *,
    dt: float = DT,
    radius: float = BODY_RADIUS,
    substeps: int | None = None,
    passes: int = RESOLVE_PASSES,
    v_limit: float = V_MAX,
    v_max_fall: float = V_MAX_FALL,
    gravity: float = 0.0,
    stats: dict | None = None,
):
    """Mueve los cuerpos y los saca de la geometría. Camino de numpy, `M ≥ 64`.

    Devuelve `(positions, velocities)` nuevos. La velocidad pierde su componente
    contra la superficie en cada contacto —eso es el deslizamiento— y por eso un
    cuerpo que llega a una pared en diagonal la recorre en vez de pararse.
    """
    p = np.array(positions, dtype=np.float32, copy=True)
    v = clamp_velocity(velocities, v_limit=v_limit, v_max_fall=v_max_fall, stats=stats)
    k = substeps if substeps is not None else substeps_for(v_limit=v_limit, radius=radius, dt=dt)
    sub_dt = np.float32(dt / k)
    mesh = grid.mesh

    if stats is not None:
        stats["substeps"] = k
        stats["rho"] = rho(k, v_limit=v_limit, radius=radius, dt=dt)
        stats["contacts"] = 0

    for _ in range(k):
        if gravity:
            v[:, 1] += np.float32(gravity) * sub_dt
            np.maximum(v[:, 1], np.float32(-v_max_fall), out=v[:, 1])
        p += v * sub_dt

        for _ in range(passes):
            found = _deepest_contact(grid, p, radius)
            if found is None:
                break
            rows, tri, q = found
            delta = p[rows] - q
            dist = np.linalg.norm(delta, axis=1)
            degenerate = dist <= 0.0
            direction = np.empty_like(delta)
            safe = ~degenerate
            direction[safe] = delta[safe] / dist[safe, None]
            direction[degenerate] = mesh.normal[tri[degenerate]]

            p[rows] += direction * (np.float32(radius) - dist)[:, None]

            # El deslizamiento: solo se retira la componente que **entra** en la
            # superficie. Retirarla siempre frenaría a un cuerpo que ya se está
            # separando, que es como se pierde el impulso al saltar pegado a una
            # pared.
            into = np.einsum("ij,ij->i", v[rows], direction)
            incoming = into < 0
            if np.any(incoming):
                idx = rows[incoming]
                v[idx] -= direction[incoming] * into[incoming, None]
            if stats is not None:
                stats["contacts"] += len(rows)
    return p, v


class ScalarCollider:
    """El camino de Python puro, para `M < M_CROSSOVER`.

    **No indexa arrays de numpy elemento a elemento** — eso es lo que la
    Constitución §2 Nivel B prohíbe en hot paths, y sería más lento que Python
    puro. Copia la malla y el índice a listas de Python una vez, y a partir de
    ahí no hay numpy en el camino caliente.

    Esa copia es el precio, y se declara: `nbytes_estimate` lo publica. A cambio,
    a M=1 el movimiento cuesta ~0,05 ms en vez de 1,23 — la diferencia entre el
    3,4 % del presupuesto de gameplay y el 82 %.
    """

    __slots__ = (
        "_bounds",
        "_cell_cache",
        "_cell_size",
        "_cells_x",
        "_cells_z",
        "_counts",
        "_min_x",
        "_min_z",
        "_normal",
        "_order",
        "_start",
        "_surface",
        "_v0",
        "_v1",
        "_v2",
        "_y_hi",
        "_y_lo",
        "surface_ids",
        "surface_params",
    )

    def __init__(self, grid: TriangleGrid) -> None:
        mesh = grid.mesh
        self._v0 = mesh.v0.tolist()
        self._bounds = mesh.bbox_xz.tolist()
        self._v1 = mesh.v1.tolist()
        self._v2 = mesh.v2.tolist()
        self._normal = mesh.normal.tolist()
        self._surface = mesh.surface.tolist()
        self.surface_ids = tuple(mesh.surface_ids.tolist())
        self.surface_params = tuple(mesh.surface_params.tolist())
        self._y_lo = mesh.y_range[:, 0].tolist()
        self._y_hi = mesh.y_range[:, 1].tolist()
        self._order = grid.order.tolist()
        self._start = grid.start.tolist()
        self._counts = grid.counts.tolist()
        self._cells_x, self._cells_z = grid.shape
        self._cell_cache = None
        self._cell_size = grid.cell_size
        self._min_x, self._min_z = grid.origin

    @property
    def nbytes_estimate(self) -> int:
        """Memoria aproximada de las listas de Python. El precio del camino.

        Una lista de floats de Python cuesta del orden de 8 bytes de puntero más
        24 del objeto por elemento, frente a los 4 de un `float32` en numpy: unas
        ocho veces más. Con la malla de un nivel es asumible; con un mundo
        entero, no, y por eso el camino escalar tiene su M de cruce y no es el
        único camino.
        """
        floats = len(self._v0) * 9 + len(self._normal) * 3 + len(self._y_lo) * 2
        return (floats + len(self._bounds) * 4) * 32 + (
            len(self._order) + len(self._start) + 2 * len(self.surface_ids)
        ) * 8

    def _candidates(
        self,
        x: float,
        z: float,
        y: float,
        radius: float,
        y_reach: float | None = None,
        *,
        z_reach: float | None = None,
    ) -> list[int]:
        """Triángulos al alcance del cuerpo. Caja dilatada, como el camino de numpy.

        `y_reach` separa el alcance VERTICAL del radio que dilata la caja XZ, y
        esa separación la obligó un defecto medido: `find_ceiling` desde 3 m por
        debajo del voladizo devolvía «no hay techo», porque el filtro de `y`
        usaba el radio y descartaba el triángulo **antes de mirarlo**. Dilatar la
        caja XZ por 3 m para arreglarlo habría recogido medio nivel.
        """
        cs = self._cell_size
        cx0 = int((x - radius - self._min_x) // cs)
        cx1 = int((x + radius - self._min_x) // cs)
        rz = radius if z_reach is None else z_reach
        cz0 = int((z - rz - self._min_z) // cs)
        cz1 = int((z + rz - self._min_z) // cs)
        if cx1 < -1 or cz1 < -1 or cx0 > self._cells_x or cz0 > self._cells_z:
            return []
        cx0 = 0 if cx0 < 0 else (self._cells_x - 1 if cx0 >= self._cells_x else cx0)
        cx1 = 0 if cx1 < 0 else (self._cells_x - 1 if cx1 >= self._cells_x else cx1)
        cz0 = 0 if cz0 < 0 else (self._cells_z - 1 if cz0 >= self._cells_z else cz0)
        cz1 = 0 if cz1 < 0 else (self._cells_z - 1 if cz1 >= self._cells_z else cz1)

        vertical_reach = radius if y_reach is None else y_reach
        # Los subpasos suelen recorrer las mismas celdas. Conservar sólo la
        # última caja pequeña, en orden de primera visita para los empates.
        # La altura y el alcance pueden cambiar incluso dentro de un subpaso.
        key = (cx0, cx1, cz0, cz1)
        cached = self._cell_cache
        if cached is not None and cached[0] == key:
            triangles = cached[1]
        else:
            unique = {}
            for cz in range(cz0, cz1 + 1):
                base = cz * self._cells_x
                for cx in range(cx0, cx1 + 1):
                    cell = base + cx
                    lo = self._start[cell]
                    for t in self._order[lo : lo + self._counts[cell]]:
                        unique[t] = None
            triangles = tuple(unique)
            if len(triangles) <= 256:
                self._cell_cache = (key, triangles)
        low, high = self._y_lo, self._y_hi
        return [t for t in triangles if low[t] - vertical_reach <= y <= high[t] + vertical_reach]

    def ray_distance(self, origin, direction, limit: float) -> float:
        """Primer impacto a dos caras de un rayo unitario, o infinito sin impacto.

        Möller–Trumbore con los mismos límites de baricéntricas que raycast.
        La caja de candidatos cubre todo el segmento, también en altura.
        """
        x, y, z = map(float, origin)
        dx, dy, dz = map(float, direction)
        if (
            not math.isfinite(limit)
            or limit < 0
            or not all(math.isfinite(n) for n in (x, y, z, dx, dy, dz))
            or abs(dx * dx + dy * dy + dz * dz - 1) > 1e-4
        ):
            raise ValueError("se requiere un rayo unitario finito y alcance no negativo")
        half = limit * 0.5
        # Dilatar cada eje por separado. Un rayo que mira al frente no
        # necesita examinar una banda lateral del largo de la cámara.
        center_x = x + half * dx
        center_z = z + half * dz
        reach_x = abs(dx) * half + 1e-6
        reach_z = abs(dz) * half + 1e-6
        hits = self._candidates(
            center_x,
            center_z,
            y + half * dy,
            reach_x,
            abs(dy) * half + 1e-6,
            z_reach=reach_z,
        )
        if not hits:
            return math.inf
        left, right = center_x - reach_x, center_x + reach_x
        front, back = center_z - reach_z, center_z + reach_z
        best = math.inf
        for tri in hits:
            # Compartir celda no implica que el triángulo alcance siquiera
            # la caja del segmento. Usar la misma holgura que en la rejilla.
            x0, z0, x1, z1 = self._bounds[tri]
            if x0 > right or x1 < left or z0 > back or z1 < front:
                continue
            ax, ay, az = self._v0[tri]
            b, c = self._v1[tri], self._v2[tri]
            ex, ey, ez = b[0] - ax, b[1] - ay, b[2] - az
            fx, fy, fz = c[0] - ax, c[1] - ay, c[2] - az
            px, py, pz = dy * fz - dz * fy, dz * fx - dx * fz, dx * fy - dy * fx
            det = ex * px + ey * py + ez * pz
            if abs(det) < 1e-9:
                continue
            tx, ty, tz = x - ax, y - ay, z - az
            u = (tx * px + ty * py + tz * pz) / det
            # Incluir el redondeo de una diagonal compartida. Sin este margen
            # ambos triángulos adyacentes pueden rechazar el mismo punto.
            if not -1e-12 <= u <= 1 + 1e-12:
                continue
            qx, qy, qz = ty * ez - tz * ey, tz * ex - tx * ez, tx * ey - ty * ex
            v = (dx * qx + dy * qy + dz * qz) / det
            if v < -1e-12 or u + v > 1 + 1e-12:
                continue
            distance = (fx * qx + fy * qy + fz * qz) / det
            if 0 <= distance <= limit and distance < best:
                best = distance
        return best

    def _closest(self, p, t):
        """Punto más cercano del triángulo `t` a `p`, en Python puro.

        Es la misma cascada de regiones de Voronoi que
        `engine.collision.brute.closest_point_triangle`, y esa equivalencia la
        ata un test: si los dos caminos dejaran de coincidir, la M de cruce
        pasaría a ser una frontera entre dos motores distintos.
        """
        a, b, c = self._v0[t], self._v1[t], self._v2[t]
        abx, aby, abz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        acx, acy, acz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        apx, apy, apz = p[0] - a[0], p[1] - a[1], p[2] - a[2]
        d1 = abx * apx + aby * apy + abz * apz
        d2 = acx * apx + acy * apy + acz * apz
        if d1 <= 0.0 and d2 <= 0.0:
            return a

        bpx, bpy, bpz = p[0] - b[0], p[1] - b[1], p[2] - b[2]
        d3 = abx * bpx + aby * bpy + abz * bpz
        d4 = acx * bpx + acy * bpy + acz * bpz
        if d3 >= 0.0 and d4 <= d3:
            return b

        cpx, cpy, cpz = p[0] - c[0], p[1] - c[1], p[2] - c[2]
        d5 = abx * cpx + aby * cpy + abz * cpz
        d6 = acx * cpx + acy * cpy + acz * cpz
        if d6 >= 0.0 and d5 <= d6:
            return c

        vc = d1 * d4 - d3 * d2
        if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
            t_ab = d1 / (d1 - d3) if (d1 - d3) != 0.0 else 0.0
            return (a[0] + abx * t_ab, a[1] + aby * t_ab, a[2] + abz * t_ab)

        vb = d5 * d2 - d1 * d6
        if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
            t_ac = d2 / (d2 - d6) if (d2 - d6) != 0.0 else 0.0
            return (a[0] + acx * t_ac, a[1] + acy * t_ac, a[2] + acz * t_ac)

        va = d3 * d6 - d5 * d4
        num = d4 - d3
        den = num + (d5 - d6)
        if va <= 0.0 and num >= 0.0 and (d5 - d6) >= 0.0:
            t_bc = num / den if den != 0.0 else 0.0
            return (
                b[0] + (c[0] - b[0]) * t_bc,
                b[1] + (c[1] - b[1]) * t_bc,
                b[2] + (c[2] - b[2]) * t_bc,
            )

        denom = va + vb + vc
        inv = 1.0 / denom if denom != 0.0 else 0.0
        v = vb * inv
        w = vc * inv
        return (a[0] + abx * v + acx * w, a[1] + aby * v + acy * w, a[2] + abz * v + acz * w)

    def closest_contact(self, x: float, y: float, z: float, radius: float):
        """El contacto mas cercano al punto, o `None`. `(dist2, tri, qx, qy, qz)`.

        **Primitivo compartido, y esa es su razon de ser.** El camino escalar
        con plataformas moviles necesita exactamente esta consulta en espacio
        local de cada malla, y escribirla dos veces habria dejado dos cascadas
        de Voronoi que pueden divergir. La Constitucion §1 llama costura a eso.

        El desempate es el mismo del modulo: con `<` y no `<=` gana el indice
        menor, que es lo que hace comparable este camino con el de numpy.
        """
        best_d2 = radius * radius
        best_t = -1
        best_q = None
        for t in self._candidates(x, z, y, radius):
            q = self._closest((x, y, z), t)
            dx, dy, dz = x - q[0], y - q[1], z - q[2]
            d2 = dx * dx + dy * dy + dz * dz
            # **El desempate, de verdad esta vez.** El docstring de arriba decia
            # que con `<` gana el indice menor, y era FALSO: `<` conserva el
            # PRIMERO VISITADO, y `_candidates` recorre celdas `(cz, cx)`, cuyo
            # orden no es creciente en indice de triangulo. La revision lo midio:
            # de 1.410 consultas con empate exacto, 15 devolvian otro triangulo;
            # y en las posiciones de reposo pegadas al perimetro, 360 de 3.120
            # devolvian la PARED cuando el indice menor era SUELO.
            #
            # Eso no es cosmetico: `_pick_support` del mundo escalar pide UN
            # contacto por fuente, y si le llega la pared descarta la fuente
            # entera. Medido, con esta linea: las 72 discrepancias de apoyo
            # contra el camino vectorizado pasan a CERO.
            #
            # El `or` cortocircuita, asi que solo se evalua en candidatos que ya
            # perdieron: +2,47 comparaciones por llamada de media, cronometrado
            # en x1,00.
            if d2 < best_d2 or (d2 == best_d2 and best_t >= 0 and t < best_t):
                best_d2, best_t, best_q = d2, t, q
        if best_t < 0:
            return None
        return best_d2, best_t, best_q[0], best_q[1], best_q[2]

    def contacts_within(self, x: float, y: float, z: float, reach: float):
        """**Todos** los contactos dentro del alcance. `[(d2, tri, qx, qy, qz)]`.

        `closest_contact` devuelve uno, y eso rompio la eleccion de apoyo del
        mundo escalar: `_pick_support` pedia UN contacto por fuente y, si ese no
        sostenia, descartaba **la fuente entera**. Con tres contactos empatados a
        `d = 0,5` -- dos de suelo y uno de pared-- devolvia la pared, y el cuerpo
        se quedaba «sin apoyo» para siempre con la posicion identica a la del
        camino vectorizado. Medido: **72 de 7.744 cuerpos posados**, y **80 de
        760** pegados al perimetro; arbitrado contra un oraculo independiente,
        acertaba el vectorizado en 82 de 87.

        **No cuesta mas que `closest_contact`**, y eso esta medido: aquel ya
        visita todos los candidatos y solo descarta a los perdedores. Lo unico
        que se anade es la lista -- 0,76 tuplas por frame contra las ~9,6
        llamadas a `_closest` que la funcion ya paga. Cronometrado en x0,97-1,04
        sobre el frame entero, +0,19 % del presupuesto.
        """
        fuera = []
        reach2 = reach * reach
        for t in self._candidates(x, z, y, reach):
            x0, z0, x1, z1 = self._bounds[t]
            if not (x0 - reach <= x <= x1 + reach and z0 - reach <= z <= z1 + reach):
                continue
            q = self._closest((x, y, z), t)
            dx, dy, dz = x - q[0], y - q[1], z - q[2]
            d2 = dx * dx + dy * dy + dz * dz
            if d2 <= reach2:
                fuera.append((d2, t, q[0], q[1], q[2]))
        return fuera

    @property
    def triangle_normals(self):
        """Las normales, para el caso degenerado en que el centro cae encima."""
        return self._normal

    def _extreme(self, x, y, z, radius, *, window, want, above):
        """El suelo o el techo que el cuerpo alcanza. `(height, tri)`.

        **Con RADIO, y no con el punto desplazado.** El §4.1 del diseno v1 decia
        «la consulta de hoy desplazada, mas el radio como tolerancia», y medido
        eso **no arregla nada**: consultar desde el casquete inferior devuelve
        exactamente el mismo resultado que desde el centro, porque el defecto no
        es la altura del punto sino la **contencion XZ**.

        Lo que el radio arregla, medido sobre el voladizo del nivel real -losa a
        y=4,0 con el borde en x=6,0, cuerpo de radio 0,5 en equilibrio sobre la
        arista-: hay **9 posiciones con contacto real** (distancia 0,5000 exacta)
        donde la consulta de punto dice «sin suelo», y con `max_drop=inf` no dice
        «sin suelo» sino que responde el suelo de abajo, con **4,0000 m de
        error**. Una respuesta equivocada, que es peor que una ausencia.

        La banda mide exactamente `radius` alrededor de cada borde. En un
        plataformas 3D los bordes son el genero entero.

        Dos casos, y los dos hacen falta:

        - **contacto**: la esfera del cuerpo toca el triangulo. Es el que rescata
          la arista, y el que la consulta de punto no puede ver.
        - **debajo**: `(x, z)` cae dentro de la huella y el suelo esta a menos de
          `window`. Es el caso clasico, el de «cuanto me queda para caer».
        """
        best_h = None
        best_t = -1
        reach = radius + SUPPORT_SKIN
        # El alcance vertical es el de la VENTANA, no el del radio: mirar el
        # techo tres metros mas arriba tiene que recoger ese triangulo.
        for t in self._candidates(x, z, y, reach, y_reach=max(reach, window)):
            if self._surface[t] != want:
                continue
            a, b, c = self._v0[t], self._v1[t], self._v2[t]

            # **La contencion XZ se mira PRIMERO, y esa es la correccion.** La
            # version anterior tomaba la rama de contacto siempre que el cuerpo
            # estuviera dentro de `reach`, y devolvia `q[1]` -- la altura del
            # punto mas cercano, desplazado horizontalmente-- **aunque el cuerpo
            # estuviera justo encima del triangulo**. Medido por la revision:
            # **1.951 de 63.099 posiciones donde los dos caminos eligen el MISMO
            # triangulo publicaban alturas distintas**, con 0,3368 m de peor
            # error. El oraculo -el plano del propio triangulo en (x, z)- daba la
            # razon al camino de numpy.
            #
            # El control de `U4` no lo veia porque sus cuatro posiciones estan
            # sobre una losa horizontal, donde las dos ramas coinciden.
            #
            # Y sale mas barato: quita 2,18 llamadas a `_closest` por frame y
            # añade 0,76 a `_inside_xz`, que cuesta x2,15 menos. Precio
            # determinista NEGATIVO.
            if _inside_xz(a, b, c, x, z):
                h = _plane_height(a, b, c, x, z)
                if h is None:
                    continue
                gap = (y - h) if not above else (h - y)
                if gap < 0.0 or gap > window:
                    continue
                if best_h is None or ((h > best_h) if not above else (h < best_h)):
                    best_h, best_t = h, t
                continue

            # Fuera de la huella: solo cuenta si el cuerpo LO TOCA. Es la rama
            # que rescata la arista del borde, y la que la consulta de punto no
            # puede ver.
            q = self._closest((x, y, z), t)
            dx, dy, dz = x - q[0], y - q[1], z - q[2]
            if dx * dx + dy * dy + dz * dz > reach * reach:
                continue
            h = q[1]
            reaches = (h <= y) if not above else (h >= y)
            if reaches and (best_h is None or ((h > best_h) if not above else (h < best_h))):
                best_h, best_t = h, t
        if best_t < 0:
            return (-math.inf if not above else math.inf), -1
        return best_h, best_t

    def closest_contact_capsule(self, x, y, z, radius: float, height: float, stats=None):
        """El contacto más cercano a una **cápsula** vertical. `(d2, tri, q…)`.

        ## El recorte por caja XZ va ANTES del test fino, y es exacto

        El eje de una cápsula vertical es **un punto en XZ**, así que descartar
        un triángulo cuya caja XZ dilatada por `radius` no lo contiene no puede
        perder un contacto. El refutador lo midió: **cero pares perdidos** en los
        cuatro emplazamientos, y corta el sobrecoste de la cápsula a la mitad.

        Es la salida (b) del diseño. La (a) —resolver la cápsula como dos
        consultas de esfera— quedó **descartada con número**: deja un hueco
        lateral de **0,200 m, el 40 % del radio**, a la altura del pecho.

        ## La prueba de cruce se conserva

        Cuesta **×1,07–1,12**, no el ×1,90 que se sospechaba. Sin ella, un
        segmento que atraviesa el triángulo devuelve la distancia a su arista más
        cercana en vez de cero: medido, **4.592 de 4.592** cruces con distancia
        errónea, y hasta **1,000000 m** de error.

        Con `height <= 2*radius` esto **es** la consulta de esfera, bit a bit.
        """
        lo, hi = capsule_segment(x, y, z, radius, height)
        best_d2 = radius * radius
        best_t = -1
        best_q = None
        # **La covariable, y sin ella el coste no tiene una respuesta.** El panel
        # midio que dos jueces dieron x2,02 y x3,83 «para lo mismo» y no se
        # contradecian: median emplazamientos distintos, y el cociente es una
        # funcion monotona de cuantas pruebas finas ejecuta la llamada -- banda
        # de x1,015 (cuerpo sin nada en rango) a x5,404-. Ninguno la publico.
        #
        # Y peor: con el conjunto de cuerpos de `S28` el test fino corre sobre
        # CERO triangulos de pared, asi que el codigo de la capsula ni se
        # ejecuta y lo que se cronometra es la maquina.
        fine = 0
        # El alcance vertical cubre la cápsula entera; el XZ, solo el radio.
        for t in self._candidates(x, z, y, radius, y_reach=height * 0.5 + radius):
            # El recorte: la caja XZ del triángulo dilatada por el radio.
            x0, z0, x1, z1 = self._bounds[t]
            if not (x0 - radius <= x <= x1 + radius and z0 - radius <= z <= z1 + radius):
                continue
            fine += 1
            d2, q = self._capsule_triangle(lo, hi, t)
            if d2 < best_d2:
                best_d2, best_t, best_q = d2, t, q
        if stats is not None:
            stats["fine_tests"] = fine
        if best_t < 0:
            return None
        return best_d2, best_t, best_q[0], best_q[1], best_q[2]

    def _capsule_triangle(self, lo, hi, t):
        """`(d2, punto del triángulo)` entre el segmento `lo..hi` y el triángulo."""
        a, b, c = self._v0[t], self._v1[t], self._v2[t]
        # Si toda la cara queda al mismo lado del segmento vertical, para
        # cada punto de la cara el extremo más próximo es el mismo. No hay
        # que recorrer las tres aristas ni comprobar el otro casquete.
        if lo[1] > hi[1]:
            lo, hi = hi, lo
        if lo[0] == hi[0] and lo[2] == hi[2] and (self._y_hi[t] <= lo[1] or self._y_lo[t] >= hi[1]):
            end = lo if self._y_hi[t] <= lo[1] else hi
            q = self._closest(end, t)
            return (end[0] - q[0]) ** 2 + (end[1] - q[1]) ** 2 + (end[2] - q[2]) ** 2, q
        # 1. Los dos casquetes contra el triángulo.
        qa = self._closest(lo, t)
        d2a = (lo[0] - qa[0]) ** 2 + (lo[1] - qa[1]) ** 2 + (lo[2] - qa[2]) ** 2
        qb = self._closest(hi, t)
        d2b = (hi[0] - qb[0]) ** 2 + (hi[1] - qb[1]) ** 2 + (hi[2] - qb[2]) ** 2
        if d2a <= d2b:
            best_d2, best_q = d2a, qa
        else:
            best_d2, best_q = d2b, qb
        # **`==` y no `is`.** `capsule_segment` construye DOS tuplas, asi que
        # `lo is hi` no era cierto nunca y el atajo estaba muerto: con
        # `height = 2*radius` la capsula degenerada pagaba igualmente la prueba
        # de cruce y los tres tests de arista. El docstring decia «es la consulta
        # de esfera, bit a bit» -- cierto para el RESULTADO, falso para el COSTE.
        # Medido por la revision: el cociente capsula(h=2r)/esfera cae de
        # **x6,4903 a x2,1197** con esta linea, y el x2,12 que queda es el
        # conjunto de candidatos mas ancho, que es legitimo.
        if lo == hi or best_d2 == 0.0:
            return best_d2, best_q

        # 2. La prueba de CRUCE. Sin ella el segmento que atraviesa la cara
        #    devuelve la distancia a una arista y nunca cero.
        nx = (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1])
        ny = (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])
        nz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        dlo = (lo[0] - a[0]) * nx + (lo[1] - a[1]) * ny + (lo[2] - a[2]) * nz
        dhi = (hi[0] - a[0]) * nx + (hi[1] - a[1]) * ny + (hi[2] - a[2]) * nz
        if dlo * dhi < 0.0:
            u = dlo / (dlo - dhi)
            cruce = (
                lo[0] + (hi[0] - lo[0]) * u,
                lo[1] + (hi[1] - lo[1]) * u,
                lo[2] + (hi[2] - lo[2]) * u,
            )
            q = self._closest(cruce, t)
            d2 = (cruce[0] - q[0]) ** 2 + (cruce[1] - q[1]) ** 2 + (cruce[2] - q[2]) ** 2
            if d2 <= 1e-18:
                return 0.0, cruce

        # 3. Las tres aristas del triángulo contra el eje.
        for e0, e1 in ((a, b), (b, c), (c, a)):
            d2 = _segment_segment_d2(lo, hi, e0, e1)
            if d2 < best_d2:
                best_d2 = d2
                best_q = _closest_on_segment(lo, hi, e0, e1)
        return best_d2, best_q

    def find_walls(self, x: float, y: float, z: float, radius: float) -> list[int]:
        """Los triangulos de clase PARED al alcance del cuerpo. **El conjunto.**

        Devuelve la lista ordenada, no «la pared mas cercana»: quedarse con una
        esconde justo lo que el criterio `S2b` busca, que es **cuales se
        perdieron**. El camino de numpy toma la misma decision y por el mismo
        motivo.

        Llegaba tarde: el subsistema 76 entrego `find_floor` y `find_ceiling` y
        **esta se quedo sin escribir sin que nadie lo declarara**. La destapo
        `U1` al montar el frame del producto, porque sin ella el brazo escalar se
        saltaba la consulta que el panel midio como dominante -- y un frame al
        que le falta la partida cara es un frame que aprueba por omision.

        ## El alcance es `radius` EXACTO, y no `radius + SUPPORT_SKIN`

        Lo fue, y estaba mal. El contrato de esta consulta lo fija el camino de
        numpy -«pares a distancia <= `radius`»- y lo valida `S2b` contra la
        fuerza bruta; anadirle la piel aqui ensancha la consulta en silencio y
        el llamante recibe paredes que no toca.

        Lo destapo **migrar el producto a este camino**, no un test: el slice
        publicaba 270 pares de pared por el camino vectorizado y 333 por este,
        un +23 %. Barrido sobre el nivel real, 8.100 posiciones: el escalar
        **inventaba 3 triangulos y no perdia ninguno**, que es la firma exacta
        de un alcance de mas. Con `radius` los dos conjuntos coinciden.

        La piel si va en `_extreme` y en el apoyo, y ahi no es incoherencia: esas
        preguntan «que sostiene al cuerpo», donde el contacto rasante cuenta.
        Esta pregunta «que toca el cuerpo», y tocar es a `radius`.
        """
        reach = radius
        fuera: list[int] = []
        for t in self._candidates(x, z, y, reach):
            if self._surface[t] != _WALL:
                continue
            q = self._closest((x, y, z), t)
            dx, dy, dz = x - q[0], y - q[1], z - q[2]
            if dx * dx + dy * dy + dz * dz <= reach * reach:
                fuera.append(t)
        fuera.sort()
        return fuera

    def find_floor(self, x: float, y: float, z: float, radius: float, *, max_drop=math.inf):
        """El suelo mas alto que el cuerpo alcanza. `(-inf, -1)` si no hay."""
        return self._extreme(x, y, z, radius, window=max_drop, want=_FLOOR, above=False)

    def find_ceiling(self, x: float, y: float, z: float, radius: float, *, max_rise=math.inf):
        """El techo mas bajo que el cuerpo alcanza. `(+inf, -1)` si no hay."""
        return self._extreme(x, y, z, radius, window=max_rise, want=_CEILING, above=True)

    def move_and_slide(
        self,
        positions,
        velocities,
        *,
        dt: float = DT,
        radius: float = BODY_RADIUS,
        substeps: int | None = None,
        passes: int = RESOLVE_PASSES,
        v_limit: float = V_MAX,
        v_max_fall: float = V_MAX_FALL,
        gravity: float = 0.0,
    ):
        """Mismo contrato que `move_and_slide`, con listas de Python.

        Acepta y devuelve listas de tuplas `(x, y, z)`. Convertir a numpy en la
        frontera anularía la ventaja: el impuesto que este camino evita es
        justamente el de crear arrays diminutos.
        """
        if substeps is None:
            substeps = substeps_for(v_limit=v_limit, radius=radius, dt=dt)
        k = substeps
        sub_dt = dt / k
        r2 = radius * radius

        out_p = []
        out_v = []
        for p0, v0 in zip(positions, velocities, strict=True):
            px, py, pz = float(p0[0]), float(p0[1]), float(p0[2])
            vx, vy, vz = float(v0[0]), float(v0[1]), float(v0[2])

            if vy < -v_max_fall:
                vy = -v_max_fall
            speed = math.sqrt(vx * vx + vy * vy + vz * vz)
            if speed > v_limit:
                scale = v_limit / speed
                vx, vy, vz = vx * scale, vy * scale, vz * scale

            for _ in range(k):
                if gravity:
                    vy += gravity * sub_dt
                    if vy < -v_max_fall:
                        vy = -v_max_fall
                px += vx * sub_dt
                py += vy * sub_dt
                pz += vz * sub_dt

                for _ in range(passes):
                    best_d2 = r2
                    best_t = -1
                    best_q = None
                    for t in self._candidates(px, pz, py, radius):
                        q = self._closest((px, py, pz), t)
                        dx, dy, dz = px - q[0], py - q[1], pz - q[2]
                        d2 = dx * dx + dy * dy + dz * dz
                        # `<` y no `<=`: con el empate se queda el de índice
                        # menor, que es el desempate declarado del módulo y lo
                        # que hace comparable este camino con el de numpy.
                        if d2 < best_d2:
                            best_d2, best_t, best_q = d2, t, q
                    if best_t < 0:
                        break

                    dist = math.sqrt(best_d2)
                    if dist > 0.0:
                        nx = (px - best_q[0]) / dist
                        ny = (py - best_q[1]) / dist
                        nz = (pz - best_q[2]) / dist
                    else:
                        nx, ny, nz = self._normal[best_t]
                    push = radius - dist
                    px += nx * push
                    py += ny * push
                    pz += nz * push

                    into = vx * nx + vy * ny + vz * nz
                    if into < 0.0:
                        vx -= nx * into
                        vy -= ny * into
                        vz -= nz * into
            out_p.append((px, py, pz))
            out_v.append((vx, vy, vz))
        return out_p, out_v


#: Holgura por encima del radio dentro de la cual un contacto todavia cuenta.
#:
#: **Vive aqui y no en `dynamic`, y es una sola constante para las dos cosas.**
#: La escribio el subsistema 66 porque «sin piel, un cuerpo apoyado deja de estar
#: soportado en cuanto la resolucion lo deja un ULP por encima de la superficie».
#: El subsistema 76 la necesita por la razon EXACTA: un cuerpo posado queda a
#: distancia `radius` **clavada** -el resolutor lo deja ahi-, asi que `d <= r` es
#: una comparacion en el filo. Medido sobre la arista del voladizo con el cuerpo
#: en equilibrio: sin piel salen **5 respuestas ciegas de 9** y el patron es
#: alterno, que es la firma de un empate decidido por el error de float; a
#: 0,999 r y a 0,98 r salen **cero**.
#:
#: Duplicarla habria dejado dos pieles que pueden divergir, y la Constitucion §1
#: llama costura a eso.
SUPPORT_SKIN = 0.02

#: Las clases de superficie, repetidas aqui como enteros para no importar
#: `mesh` desde el camino caliente. El test `test_las_clases_no_se_desincronizan`
#: ata que sigan siendo las mismas.
_FLOOR = 0
_WALL = 1
_CEILING = 2


def _plane_height(a, b, c, x: float, z: float):
    """Altura del plano del triangulo en `(x, z)`, o `None` si es vertical.

    Se usa **solo** cuando el punto cae dentro de la huella XZ, que es el caso
    clasico de «el suelo esta debajo de mi».
    """
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    if ny == 0.0:
        return None
    return a[1] - (nx * (x - a[0]) + nz * (z - a[2])) / ny


def _inside_xz(a, b, c, x: float, z: float) -> bool:
    """¿Cae `(x, z)` dentro de la proyeccion del triangulo? Signos de area."""
    d1 = (x - b[0]) * (a[2] - b[2]) - (a[0] - b[0]) * (z - b[2])
    d2 = (x - c[0]) * (b[2] - c[2]) - (b[0] - c[0]) * (z - c[2])
    d3 = (x - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (z - a[2])
    negativo = (d1 < 0.0) or (d2 < 0.0) or (d3 < 0.0)
    positivo = (d1 > 0.0) or (d2 > 0.0) or (d3 > 0.0)
    return not (negativo and positivo)


#: Altura del cuerpo de cápsula, de los pies a la coronilla. Declarada aquí
#: porque **el diseño v1 no la fijaba en ninguna parte**, y sin ella la cota
#: `h < 4r` —que decide si la versión barata de segmento-triángulo pierde
#: contactos— no se puede comprobar.
BODY_HEIGHT = 1.8


def capsule_segment(x: float, y: float, z: float, radius: float, height: float):
    """El segmento del eje de una cápsula vertical apoyada en `(x, y, z)`.

    `(x, y, z)` es el **centro**, como en el cuerpo de esfera, para que las dos
    formas se puedan comparar sin mover el ancla. El segmento va de casquete a
    casquete: `height - 2*radius` de largo.

    Con `height <= 2*radius` el segmento degenera a un punto y la cápsula **es**
    una esfera. Eso no es un error: es el caso que hace que el mismo código
    sirva para los dos cuerpos y que el criterio pueda compararlos.
    """
    medio = max(0.0, height * 0.5 - radius)
    return (x, y - medio, z), (x, y + medio, z)


def _segment_segment_d2(p1, q1, p2, q2) -> float:
    """Distancia al cuadrado entre dos segmentos. Ericson, en Python puro."""
    d1 = (q1[0] - p1[0], q1[1] - p1[1], q1[2] - p1[2])
    d2 = (q2[0] - p2[0], q2[1] - p2[1], q2[2] - p2[2])
    r = (p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2])
    a = d1[0] * d1[0] + d1[1] * d1[1] + d1[2] * d1[2]
    e = d2[0] * d2[0] + d2[1] * d2[1] + d2[2] * d2[2]
    f = d2[0] * r[0] + d2[1] * r[1] + d2[2] * r[2]
    c = d1[0] * r[0] + d1[1] * r[1] + d1[2] * r[2]
    b = d1[0] * d2[0] + d1[1] * d2[1] + d1[2] * d2[2]
    den = a * e - b * b
    s = 0.0 if den <= 1e-18 else min(1.0, max(0.0, (b * f - c * e) / den))
    t = 0.0 if e <= 1e-18 else (b * s + f) / e
    if t < 0.0:
        t = 0.0
        s = 0.0 if a <= 1e-18 else min(1.0, max(0.0, -c / a))
    elif t > 1.0:
        t = 1.0
        s = 0.0 if a <= 1e-18 else min(1.0, max(0.0, (b - c) / a))
    wx = p1[0] + d1[0] * s - (p2[0] + d2[0] * t)
    wy = p1[1] + d1[1] * s - (p2[1] + d2[1] * t)
    wz = p1[2] + d1[2] * s - (p2[2] + d2[2] * t)
    return wx * wx + wy * wy + wz * wz


def _closest_on_segment(p1, q1, p2, q2):
    """El punto del segmento `p2..q2` más cercano al segmento `p1..q1`.

    Comparte la parametrización de `_segment_segment_d2`: si divergieran, la
    distancia y el punto que la produce dejarían de corresponderse y el empuje
    de la resolución iría en la dirección equivocada.
    """
    d1 = (q1[0] - p1[0], q1[1] - p1[1], q1[2] - p1[2])
    d2 = (q2[0] - p2[0], q2[1] - p2[1], q2[2] - p2[2])
    r = (p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2])
    a = d1[0] * d1[0] + d1[1] * d1[1] + d1[2] * d1[2]
    e = d2[0] * d2[0] + d2[1] * d2[1] + d2[2] * d2[2]
    f = d2[0] * r[0] + d2[1] * r[1] + d2[2] * r[2]
    c = d1[0] * r[0] + d1[1] * r[1] + d1[2] * r[2]
    b = d1[0] * d2[0] + d1[1] * d2[1] + d1[2] * d2[2]
    den = a * e - b * b
    s = 0.0 if den <= 1e-18 else min(1.0, max(0.0, (b * f - c * e) / den))
    t = 0.0 if e <= 1e-18 else (b * s + f) / e
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return (p2[0] + d2[0] * t, p2[1] + d2[1] * t, p2[2] + d2[2] * t)
