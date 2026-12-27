"""Malla de navegación en Y vertical. Las caras son del suelo ya horneado."""

import heapq
import math
from dataclasses import dataclass
from itertools import pairwise

import numpy as np


def _point(value):
    result = tuple(float(v) for v in value)
    if len(result) != 3 or not all(math.isfinite(v) for v in result):
        raise ValueError("punto de navegación inválido")
    return result


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[0] - a[0])


def _midpoint(a, b):
    return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5)


@dataclass(frozen=True, slots=True)
class NavPath:
    """Corredor de caras originales y puntos recorribles sobre el suelo."""

    faces: tuple[int, ...]
    points: tuple[tuple[float, float, float], ...]

    @property
    def length(self):
        return sum(math.dist(a, b) for a, b in pairwise(self.points))


class NavMesh:
    """Grafo A* de triángulos soldados por arista. Coordenadas en metros.

    Construir una vez por superficie estática. Dos pisos pueden solaparse en XZ.
    El radio filtra anchuras de portal. Hornear el suelo con separación respecto
    a paredes y obstáculos para dar espacio al cuerpo del agente.
    """

    __slots__ = ("_bins", "_cell", "_centers", "_faces", "_large", "_links", "_radius")

    @classmethod
    def from_collision(cls, mesh, *, excluded=(), **options):
        """Conservar los índices de CollisionMesh tras filtrar los tipos de suelo."""
        triangles = np.stack((mesh.v0, mesh.v1, mesh.v2), axis=1)
        return cls(triangles, allowed=~np.isin(mesh.surface_ids, tuple(excluded)), **options)

    @classmethod
    def from_grid(cls, walkable, *, cell_size=1.0, origin=(0, 0, 0), **options):
        """Dos triángulos por celda libre de una máscara booleana [z,x]."""
        mask = np.asarray(walkable)
        if (
            mask.ndim != 2
            or mask.dtype != np.bool_
            or not math.isfinite(cell_size)
            or cell_size <= 0
        ):
            raise ValueError("se requiere una rejilla booleana con celda positiva")
        z, x = np.nonzero(mask)
        corner = np.column_stack((x, np.zeros_like(x), z))
        offsets = np.array([[[0, 0, 0], [0, 0, 1], [1, 0, 0]], [[1, 0, 0], [0, 0, 1], [1, 0, 1]]])
        # Generar primero índices enteros para soldar incluso con celdas decimales.
        triangles = (corner[:, None, None, :] + offsets).reshape(-1, 3, 3) * cell_size + _point(
            origin
        )
        return cls(triangles, cell_size=cell_size, **options)

    def __init__(self, triangles, *, max_slope=45.0, radius=0.0, cell_size=2.0, allowed=None):
        if (
            not 0 <= max_slope < 90
            or not math.isfinite(radius)
            or radius < 0
            or not math.isfinite(cell_size)
            or cell_size <= 0
        ):
            raise ValueError("pendiente, radio o tamaño de celda inválidos")
        data = np.asarray(triangles, dtype=np.float64)
        if data.ndim != 3 or data.shape[1:] != (3, 3) or not np.isfinite(data).all():
            raise ValueError("se esperan triángulos finitos (n,3,3)")
        normals = np.cross(data[:, 1] - data[:, 0], data[:, 2] - data[:, 0])
        lengths = np.linalg.norm(normals, axis=1)
        valid = (lengths > 1e-12) & (
            normals[:, 1] >= (math.cos(math.radians(max_slope)) * (1 - 1e-12)) * lengths
        )
        if allowed is not None:
            mask = np.asarray(allowed)
            if mask.dtype != np.bool_ or mask.shape != valid.shape:
                raise ValueError("máscara de caras incompatible")
            valid &= mask
        self._radius = radius
        self._cell = cell_size
        self._faces = {}
        self._centers = {}
        self._links = {}
        self._bins = {}
        self._large = []
        owners = {}
        for index, vertices in zip(
            np.flatnonzero(valid).tolist(), data[valid].tolist(), strict=True
        ):
            face = tuple(map(tuple, vertices))
            self._faces[index] = face
            self._centers[index] = tuple(sum(axis) / 3 for axis in zip(*face, strict=True))
            self._links[index] = {}
            for a, b in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
                edge = (a, b) if a < b else (b, a)
                owners.setdefault(edge, []).append(index)
            left, right = self._bounds(face, 0)
            bottom, top = self._bounds(face, 2)
            if (right - left + 1) * (top - bottom + 1) > 256:
                self._large.append(index)
            else:
                for x in range(left, right + 1):
                    for z in range(bottom, top + 1):
                        self._bins.setdefault((x, z), []).append(index)
        for (a, b), faces in owners.items():
            if len(faces) != 2 or math.hypot(a[0] - b[0], a[2] - b[2]) <= 2 * radius:
                continue
            i, j = faces
            edge_cost = math.dist(self._centers[i], self._centers[j])
            self._links[i][j] = self._links[j][i] = (edge_cost, a, b)

    def _bounds(self, face, axis):
        coords = [math.floor(v[axis] / self._cell) for v in face]
        return min(coords), max(coords)

    @property
    def face_count(self):
        return len(self._faces)

    def locate(self, point, *, tolerance=0.5, blocked=()):
        """Cara y posición proyectada más próxima en vertical, o None."""
        if not math.isfinite(tolerance) or tolerance < 0:
            raise ValueError("tolerancia de altura inválida")
        blocked = frozenset(blocked)
        point = _point(point)
        x, y, z = point
        key = (math.floor(x / self._cell), math.floor(z / self._cell))
        best = None
        for index in (*self._bins.get(key, ()), *self._large):
            if index in blocked:
                continue
            a, b, c = self._faces[index]
            area = _cross(a, b, c)
            u = _cross(point, b, c) / area
            v = _cross(a, point, c) / area
            w = 1 - u - v
            if min(u, v, w) < -1e-9:
                continue
            height = u * a[1] + v * b[1] + w * c[1]
            candidate = (abs(height - y), index, height)
            if candidate[0] <= tolerance and (best is None or candidate < best):
                best = candidate
        if best is None:
            return None
        return best[1], (x, best[2], z)

    def _straight(self, faces, start, end):
        # Solo se omiten puntos si la línea atraviesa todos los portales
        # coplanares en orden. Los cambios de pendiente conservan su cota.
        if start[1] != end[1]:
            return False
        last = 0.0
        for first, second in pairwise(faces):
            _, a, b = self._links[first][second]
            if a[1] != start[1] or b[1] != start[1]:
                return False
            side_a = _cross(start, end, a)
            side_b = _cross(start, end, b)
            if abs(side_a - side_b) < 1e-12:
                return False
            f = side_a / (side_a - side_b)
            margin = self._radius / math.dist(a, b)
            if not margin <= f <= 1 - margin:
                return False
            s = _cross(a, b, start)
            denominator = s - _cross(a, b, end)
            if abs(denominator) < 1e-12:
                return False
            t = s / denominator
            if t < last - 1e-9 or t > 1 + 1e-9:
                return False
            last = t
        return True

    def find_path(self, start, end, *, blocked=(), tolerance=0.5, smooth=True):
        """A* sobre el grafo de centroides. None indica destino inalcanzable."""
        blocked = frozenset(blocked)
        source = self.locate(start, tolerance=tolerance, blocked=blocked)
        target = self.locate(end, tolerance=tolerance, blocked=blocked)
        if source is None or target is None:
            return None
        first, start = source
        goal, end = target
        costs = {first: 0.0}
        previous = {}
        queue = [(0.0, 0.0, first)]
        while queue:
            _, cost, current = heapq.heappop(queue)
            if cost != costs[current]:
                continue
            if current == goal:
                break
            for neighbor, (distance, _, _) in self._links[current].items():
                new = cost + distance
                if neighbor in blocked or new >= costs.get(neighbor, math.inf):
                    continue
                costs[neighbor] = new
                previous[neighbor] = current
                estimate = math.dist(self._centers[neighbor], self._centers[goal])
                heapq.heappush(queue, (new + estimate, new, neighbor))
        else:
            return None
        faces = [goal]
        while faces[-1] != first:
            faces.append(previous[faces[-1]])
        faces.reverse()
        points = [start]
        if not smooth or not self._straight(faces, start, end):
            for a, b in pairwise(faces):
                _, left, right = self._links[a][b]
                points.append(_midpoint(left, right))
        points.append(end)
        return NavPath(tuple(faces), tuple(points))
