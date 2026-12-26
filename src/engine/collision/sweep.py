"""Barrido conservador de un segmento cuyos extremos se mueven en línea recta."""

import math

from engine.collision.resolve import ScalarCollider

# El segmento inicial es 0–1 y el final 2–3. Los tres últimos puntos forman
# el triángulo candidato. Cada eje de separación se comprueba en ambos sentidos.
_HULL_EDGES = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))
_HULL_FACES = ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))
_TRIANGLE_EDGES = ((4, 5), (5, 6), (6, 4))
_MARGIN = 1e-6


def _project(point, x, y, z):
    return point[0] * x + point[1] * y + point[2] * z


def _separates(points, x, y, z):
    """Comparar intervalos sin normalizar el eje. Un eje nulo nunca separa."""
    a = _project(points[0], x, y, z)
    b = _project(points[1], x, y, z)
    c = _project(points[2], x, y, z)
    d = _project(points[3], x, y, z)
    p = _project(points[4], x, y, z)
    q = _project(points[5], x, y, z)
    r = _project(points[6], x, y, z)
    margin = _MARGIN * math.sqrt(x * x + y * y + z * z)
    return max(a, b, c, d) + margin < min(p, q, r) or max(p, q, r) + margin < min(a, b, c, d)


def _cross_separates(points, x, y, z, start, end):
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    dz = end[2] - start[2]
    return _separates(points, y * dz - z * dy, z * dx - x * dz, x * dy - y * dx)


def _overlaps(points):
    """Ejes separadores entre la envolvente de cuatro puntos y una cara."""
    a, b, c = points[4], points[5], points[6]
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    if _separates(points, nx, ny, nz):
        return False
    for i, j, k in _HULL_FACES:
        a, b = points[i], points[j]
        if _cross_separates(points, b[0] - a[0], b[1] - a[1], b[2] - a[2], a, points[k]):
            return False
    # Cuando las figuras son coplanares también hacen falta los ejes de
    # separación dentro del plano, perpendiculares a sus respectivas aristas.
    for i, j in _TRIANGLE_EDGES:
        if _cross_separates(points, nx, ny, nz, points[i], points[j]):
            return False
    for i, j in _HULL_EDGES:
        a, b = points[i], points[j]
        if _cross_separates(points, nx, ny, nz, a, b):
            return False
        x, y, z = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        for u, v in _TRIANGLE_EDGES:
            if _cross_separates(points, x, y, z, points[u], points[v]):
                return False
    return True


class SegmentSweep:
    """Consulta reutilizable de la envolvente de dos segmentos contra la malla.

    Un punto sobre el segmento interpolado es una combinación convexa de
    los cuatro extremos. Descartar la pareja completa si la envolvente toca
    una cara protege también cruces breves entre dos instantes de dibujo.
    La envolvente puede incluir puntos extra cuando cambia la orientación.
    """

    __slots__ = ("_points",)

    def __init__(self):
        self._points = [[0.0] * 3 for _ in range(7)]

    def intersects(self, collider: ScalarCollider, start, end, next_start, next_end) -> bool:
        """Comprueba todas las fracciones, con contacto incluido y caras a dos lados."""
        points = self._points
        a, b, c, d = points[0], points[1], points[2], points[3]
        a[0], a[1], a[2] = map(float, start)
        b[0], b[1], b[2] = map(float, end)
        c[0], c[1], c[2] = map(float, next_start)
        d[0], d[1], d[2] = map(float, next_end)
        for i in (0, 1, 2):
            if not (
                math.isfinite(a[i])
                and math.isfinite(b[i])
                and math.isfinite(c[i])
                and math.isfinite(d[i])
            ):
                raise ValueError("el barrido requiere cuatro puntos finitos")
        x0 = min(a[0], b[0], c[0], d[0]) - _MARGIN
        x1 = max(a[0], b[0], c[0], d[0]) + _MARGIN
        y0 = min(a[1], b[1], c[1], d[1]) - _MARGIN
        y1 = max(a[1], b[1], c[1], d[1]) + _MARGIN
        z0 = min(a[2], b[2], c[2], d[2]) - _MARGIN
        z1 = max(a[2], b[2], c[2], d[2]) + _MARGIN
        candidates = collider._candidates(
            (x0 + x1) * 0.5,
            (z0 + z1) * 0.5,
            (y0 + y1) * 0.5,
            (x1 - x0) * 0.5,
            (y1 - y0) * 0.5,
            z_reach=(z1 - z0) * 0.5,
        )
        for index in candidates:
            left, back, right, front = collider._bounds[index]
            if right < x0 or left > x1 or front < z0 or back > z1:
                continue
            points[4] = collider._v0[index]
            points[5] = collider._v1[index]
            points[6] = collider._v2[index]
            if _overlaps(points):
                return True
        return False
