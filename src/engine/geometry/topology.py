"""Auditoría topológica, soldado, reparación y simplificación coplanar (L2).

Subsistema 86 de la Fase 24. Implementación 100 % propia (MIT): no copia ni
enlaza código de terceros GPL.

Todos los algoritmos de este módulo son **deterministas** y trabajan en
`float64` para las pruebas geométricas (normal, plano, área, volumen) antes de
empaquetar la salida en `float32` / `uint32` para la RHI y `CollisionMesh`.
"""

from collections import deque
from dataclasses import dataclass

import numpy as np

from engine.geometry.errors import GeometryError

#: Tolerancia por defecto al soldar vértices coincidentes.
DEFAULT_WELD_EPS = 1e-6

#: Área mínima de un triángulo válido (por debajo se considera degenerado).
DEFAULT_AREA_EPS = 1e-12

#: Tolerancia angular en `1 - dot(n1, n2)` para fusionar parches coplanares.
DEFAULT_NORMAL_TOL = 1e-4

#: Tolerancia de distancia al plano para fusionar parches coplanares.
DEFAULT_PLANE_TOL = 1e-5


@dataclass(frozen=True, slots=True)
class TopologyReport:
    """Resumen auditable de la topología de una malla triangular."""

    vertex_count: int
    welded_vertex_count: int
    duplicate_vertices: int
    triangle_count: int
    degenerate_count: int
    boundary_edges: int
    non_manifold_edges: int
    winding_conflicts: int
    connected_components: int
    euler_characteristic: int
    signed_volume: float

    @property
    def is_manifold(self) -> bool:
        """¿Todas las aristas tienen a lo sumo 2 caras y orientación coherente?"""
        return (
            self.triangle_count > 0 and self.non_manifold_edges == 0 and self.winding_conflicts == 0
        )

    @property
    def is_watertight(self) -> bool:
        """¿La malla es cerrada, manifold y sin conflictos de orientación?"""
        return self.is_manifold and self.boundary_edges == 0

    def to_dict(self) -> dict[str, int | float | bool]:
        """Serialización JSON plana compatible con `extras` de glTF."""
        return {
            "vertex_count": int(self.vertex_count),
            "welded_vertex_count": int(self.welded_vertex_count),
            "duplicate_vertices": int(self.duplicate_vertices),
            "triangle_count": int(self.triangle_count),
            "degenerate_count": int(self.degenerate_count),
            "boundary_edges": int(self.boundary_edges),
            "non_manifold_edges": int(self.non_manifold_edges),
            "winding_conflicts": int(self.winding_conflicts),
            "connected_components": int(self.connected_components),
            "euler_characteristic": int(self.euler_characteristic),
            "signed_volume": float(self.signed_volume),
            "is_manifold": bool(self.is_manifold),
            "is_watertight": bool(self.is_watertight),
        }


@dataclass(frozen=True, slots=True)
class RepairReport:
    """Resultado de ejecutar `repair_mesh` sobre una malla."""

    vertices_welded: int
    degenerates_removed: int
    duplicates_removed: int
    faces_flipped: int
    before: TopologyReport
    after: TopologyReport

    def to_extras(self) -> dict[str, int | bool | dict[str, int | float | bool]]:
        """Diccionario JSON-seguro para registrar la reparación en `extras`."""
        return {
            "vertices_welded": int(self.vertices_welded),
            "degenerates_removed": int(self.degenerates_removed),
            "duplicates_removed": int(self.duplicates_removed),
            "faces_flipped": int(self.faces_flipped),
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "watertight": bool(self.after.is_watertight),
        }


def _normalize_positions_faces(
    vertices: np.ndarray,
    faces_in: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Valida y extrae `(V, 3) float64` y `(T, 3) int64`."""
    verts = np.asarray(vertices, dtype=np.float64)
    if verts.size == 0:
        verts = np.zeros((0, 3), dtype=np.float64)
    elif verts.ndim != 2 or verts.shape[1] < 3:
        raise GeometryError(f"vertices debe ser (V, k>=3), no {verts.shape}")
    else:
        verts = np.ascontiguousarray(verts[:, :3], dtype=np.float64)

    if not np.all(np.isfinite(verts)):
        raise GeometryError("vertices contiene valores no finitos (NaN o Inf)")

    idx = np.asarray(faces_in)
    if idx.size == 0:
        faces = np.zeros((0, 3), dtype=np.int64)
    elif idx.ndim == 1:
        if len(idx) % 3 != 0:
            raise GeometryError(f"faces plano debe ser múltiplo de 3, no {len(idx)}")
        faces = np.ascontiguousarray(idx.reshape(-1, 3), dtype=np.int64)
    elif idx.ndim == 2 and idx.shape[1] == 3:
        faces = np.ascontiguousarray(idx, dtype=np.int64)
    else:
        raise GeometryError(f"faces debe ser (T, 3) o (3T,), no {idx.shape}")

    if len(faces) > 0 and (int(faces.min()) < 0 or int(faces.max()) >= len(verts)):
        raise GeometryError(
            f"faces fuera de rango: [{int(faces.min())}, {int(faces.max())}] "
            f"para {len(verts)} vértices"
        )

    return verts, faces


def _weld_index_map(
    positions: np.ndarray,
    weld_eps: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Construye `(new_positions, old_to_new)` de forma determinista."""
    if weld_eps < 0.0:
        raise GeometryError(f"weld_eps debe ser >= 0, no {weld_eps}")
    n = len(positions)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.int64)
    if weld_eps == 0.0:
        return positions.copy(), np.arange(n, dtype=np.int64)

    quantized = np.rint(positions / weld_eps).astype(np.int64)
    mapping: dict[tuple[int, int, int], int] = {}
    old_to_new = np.empty(n, dtype=np.int64)
    unique_idx: list[int] = []
    for i in range(n):
        key = (int(quantized[i, 0]), int(quantized[i, 1]), int(quantized[i, 2]))
        found = mapping.get(key)
        if found is None:
            found = len(unique_idx)
            mapping[key] = found
            unique_idx.append(i)
        old_to_new[i] = found
    return positions[unique_idx].copy(), old_to_new


def _filter_degenerates(
    positions: np.ndarray,
    faces: np.ndarray,
    area_eps: float,
) -> tuple[np.ndarray, int]:
    """Filtra triángulos con índices repetidos o área <= `area_eps`."""
    if len(faces) == 0:
        return faces, 0
    distinct = (
        (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])
    )
    e1 = positions[faces[:, 1]] - positions[faces[:, 0]]
    e2 = positions[faces[:, 2]] - positions[faces[:, 0]]
    areas = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    keep = distinct & (areas > area_eps)
    dropped = int(len(faces) - int(keep.sum()))
    return faces[keep], dropped


def _compact_vertices(
    positions: np.ndarray,
    faces: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Elimina vértices sin referenciar conservando el orden de aparición."""
    if len(faces) == 0:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32)
    flat = faces.reshape(-1)
    mapping: dict[int, int] = {}
    used_old: list[int] = []
    remapped = np.empty(len(flat), dtype=np.uint32)
    for k in range(len(flat)):
        old = int(flat[k])
        new = mapping.get(old)
        if new is None:
            new = len(used_old)
            mapping[old] = new
            used_old.append(old)
        remapped[k] = new
    return (
        np.ascontiguousarray(positions[used_old], dtype=np.float32),
        np.ascontiguousarray(remapped.reshape(-1, 3), dtype=np.uint32),
    )


def _build_edge_map(faces: np.ndarray) -> dict[tuple[int, int], list[tuple[int, int]]]:
    """Mapa de arista no dirigida `(min, max)` → `[(cara, +1|-1), ...]`."""
    edge_map: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for fi in range(len(faces)):
        a = int(faces[fi, 0])
        b = int(faces[fi, 1])
        c = int(faces[fi, 2])
        for u, v in ((a, b), (b, c), (c, a)):
            if u < v:
                key = (u, v)
                direction = 1
            else:
                key = (v, u)
                direction = -1
            lst = edge_map.get(key)
            if lst is None:
                edge_map[key] = [(fi, direction)]
            else:
                lst.append((fi, direction))
    return edge_map


def _signed_volume(positions: np.ndarray, faces: np.ndarray) -> float:
    """Volumen con signo en `float64` (positivo si el *winding* apunta fuera)."""
    if len(faces) == 0:
        return 0.0
    v0 = positions[faces[:, 0]]
    v1 = positions[faces[:, 1]]
    v2 = positions[faces[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


def _connected_components(
    num_faces: int,
    edge_map: dict[tuple[int, int], list[tuple[int, int]]],
) -> list[list[int]]:
    """Componentes conexas de caras unidas por cualquier arista compartida."""
    if num_faces == 0:
        return []
    adj: list[list[int]] = [[] for _ in range(num_faces)]
    for incident in edge_map.values():
        if len(incident) > 1:
            base = incident[0][0]
            for other, _d in incident[1:]:
                if other != base:
                    adj[base].append(other)
                    adj[other].append(base)
    visited = [False] * num_faces
    components: list[list[int]] = []
    for start in range(num_faces):
        if visited[start]:
            continue
        comp: list[int] = []
        queue = deque([start])
        visited[start] = True
        while queue:
            cur = queue.popleft()
            comp.append(cur)
            for nb in adj[cur]:
                if not visited[nb]:
                    visited[nb] = True
                    queue.append(nb)
        components.append(comp)
    return components


def inspect_topology(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
) -> TopologyReport:
    """Audita la topología de una malla triangular sin modificarla."""
    raw_pos, raw_faces = _normalize_positions_faces(vertices, faces)
    welded_pos, old_to_new = _weld_index_map(raw_pos, weld_eps)
    remapped_faces = old_to_new[raw_faces] if len(raw_faces) > 0 else raw_faces
    valid_faces, degenerate_count = _filter_degenerates(welded_pos, remapped_faces, area_eps)

    edge_map = _build_edge_map(valid_faces)
    boundary_edges = 0
    non_manifold_edges = 0
    winding_conflicts = 0
    for incident in edge_map.values():
        count = len(incident)
        if count == 1:
            boundary_edges += 1
        elif count > 2:
            non_manifold_edges += 1
        elif incident[0][1] == incident[1][1]:
            winding_conflicts += 1

    components = _connected_components(len(valid_faces), edge_map)
    used_vertices = len(np.unique(valid_faces)) if len(valid_faces) > 0 else 0
    euler = used_vertices - len(edge_map) + len(valid_faces)
    volume = _signed_volume(welded_pos, valid_faces)

    return TopologyReport(
        vertex_count=len(raw_pos),
        welded_vertex_count=len(welded_pos),
        duplicate_vertices=len(raw_pos) - len(welded_pos),
        triangle_count=len(valid_faces),
        degenerate_count=degenerate_count,
        boundary_edges=boundary_edges,
        non_manifold_edges=non_manifold_edges,
        winding_conflicts=winding_conflicts,
        connected_components=len(components),
        euler_characteristic=euler,
        signed_volume=volume,
    )


def weld_vertices(
    positions: np.ndarray,
    faces: np.ndarray,
    *,
    eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
) -> tuple[np.ndarray, np.ndarray]:
    """Suelda vértices coincidentes, elimina degenerados y compacta."""
    raw_pos, raw_faces = _normalize_positions_faces(positions, faces)
    welded_pos, old_to_new = _weld_index_map(raw_pos, eps)
    remapped = old_to_new[raw_faces] if len(raw_faces) > 0 else raw_faces
    valid_faces, _dropped = _filter_degenerates(welded_pos, remapped, area_eps)
    return _compact_vertices(welded_pos, valid_faces)


def repair_mesh(
    positions: np.ndarray,
    faces_in: np.ndarray,
    *,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
    orient_outward: bool = True,
) -> tuple[np.ndarray, np.ndarray, RepairReport]:
    """Repara una malla: suelda, quita degenerados/duplicados y reorienta."""
    raw_pos, raw_faces = _normalize_positions_faces(positions, faces_in)
    before = inspect_topology(raw_pos, raw_faces, weld_eps=weld_eps, area_eps=area_eps)

    welded_pos, old_to_new = _weld_index_map(raw_pos, weld_eps)
    vertices_welded = len(raw_pos) - len(welded_pos)
    remapped = old_to_new[raw_faces] if len(raw_faces) > 0 else raw_faces
    valid_faces, degenerates_removed = _filter_degenerates(welded_pos, remapped, area_eps)

    # Eliminar caras duplicadas (misma terna no ordenada de vértices).
    seen_faces: set[tuple[int, int, int]] = set()
    unique_rows: list[int] = []
    duplicates_removed = 0
    for fi in range(len(valid_faces)):
        a = int(valid_faces[fi, 0])
        b = int(valid_faces[fi, 1])
        c = int(valid_faces[fi, 2])
        key = tuple(sorted((a, b, c)))
        if key in seen_faces:
            duplicates_removed += 1
        else:
            seen_faces.add(key)  # type: ignore[arg-type]
            unique_rows.append(fi)
    faces = valid_faces[unique_rows].copy() if unique_rows else np.zeros((0, 3), dtype=np.int64)

    edge_map = _build_edge_map(faces)
    # Adyacencia únicamente sobre aristas manifold (exactamente 2 caras).
    manifold_adj: list[list[tuple[int, bool]]] = [[] for _ in range(len(faces))]
    for incident in edge_map.values():
        if len(incident) == 2:
            f0, d0 = incident[0]
            f1, d1 = incident[1]
            same_dir = d0 == d1
            manifold_adj[f0].append((f1, same_dir))
            manifold_adj[f1].append((f0, same_dir))

    # BFS para propagar orientación coherente dentro de cada componente.
    flip_state: list[int] = [0] * len(faces)  # 0 = sin visitar, +1 = igual, -1 = invertida
    faces_flipped = 0
    for start in range(len(faces)):
        if flip_state[start] != 0:
            continue
        flip_state[start] = 1
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            cur_s = flip_state[cur]
            for nb, same_dir in manifold_adj[cur]:
                needed = -cur_s if same_dir else cur_s
                if flip_state[nb] == 0:
                    flip_state[nb] = needed
                    queue.append(nb)

    for fi, s in enumerate(flip_state):
        if s == -1:
            faces[fi, 1], faces[fi, 2] = faces[fi, 2], faces[fi, 1]
            faces_flipped += 1

    # Orientar componentes cerradas y manifold hacia fuera (volumen > 0).
    if orient_outward and len(faces) > 0:
        edge_map = _build_edge_map(faces)
        components = _connected_components(len(faces), edge_map)
        face_to_comp = [0] * len(faces)
        for ci, comp in enumerate(components):
            for fi in comp:
                face_to_comp[fi] = ci
        closed_comp = [True] * len(components)
        for incident in edge_map.values():
            if len(incident) != 2 or incident[0][1] == incident[1][1]:
                for fi, _d in incident:
                    closed_comp[face_to_comp[fi]] = False
        for ci, comp in enumerate(components):
            if not closed_comp[ci]:
                continue
            comp_faces = faces[comp]
            if _signed_volume(welded_pos, comp_faces) < 0.0:
                for fi in comp:
                    faces[fi, 1], faces[fi, 2] = faces[fi, 2], faces[fi, 1]
                    faces_flipped += 1

    out_verts, out_faces = _compact_vertices(welded_pos, faces)
    after = inspect_topology(out_verts, out_faces, weld_eps=weld_eps, area_eps=area_eps)
    report = RepairReport(
        vertices_welded=vertices_welded,
        degenerates_removed=degenerates_removed,
        duplicates_removed=duplicates_removed,
        faces_flipped=faces_flipped,
        before=before,
        after=after,
    )
    return out_verts, out_faces, report


def _cross_2d(o: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    return float((a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]))


def _point_in_triangle_2d(
    p: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    c: np.ndarray,
    eps: float = 1e-12,
) -> bool:
    c1 = _cross_2d(a, b, p)
    c2 = _cross_2d(b, c, p)
    c3 = _cross_2d(c, a, p)
    return c1 >= -eps and c2 >= -eps and c3 >= -eps


def signed_area_2d(points_2d: np.ndarray) -> float:
    """Área con signo de un polígono 2D (positiva si es CCW)."""
    pts = np.asarray(points_2d, dtype=np.float64)
    if len(pts) < 3:
        return 0.0
    x = pts[:, 0]
    y = pts[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def ear_clip_2d(points_2d: np.ndarray) -> np.ndarray:
    """Triangula un polígono simple 2D por *ear clipping* determinista.

    Devuelve `(T, 3) uint32` con índices al array `points_2d` original y
    *winding* CCW en el plano 2D.
    """
    pts = np.asarray(points_2d, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 2:
        raise GeometryError(f"points_2d debe ser (N, 2), no {pts.shape}")
    if len(pts) > 1 and np.allclose(pts[0], pts[-1], atol=1e-12):
        pts = pts[:-1]
    n = len(pts)
    if n < 3:
        raise GeometryError(f"un polígono requiere al menos 3 vértices, no {n}")

    area = signed_area_2d(pts)
    if abs(area) <= 1e-15:
        raise GeometryError("el polígono 2D es degenerado (área nula)")

    ring = list(range(n)) if area > 0.0 else list(reversed(range(n)))
    triangles: list[tuple[int, int, int]] = []

    while len(ring) > 3:
        m = len(ring)
        clipped = False
        for pass_eps in (1e-12, 0.0):
            for i in range(m):
                i_prev = ring[(i - 1) % m]
                i_curr = ring[i]
                i_next = ring[(i + 1) % m]
                a = pts[i_prev]
                b = pts[i_curr]
                c = pts[i_next]
                if _cross_2d(a, b, c) <= pass_eps:
                    continue
                is_ear = True
                for j in range(m):
                    idx = ring[j]
                    if idx in (i_prev, i_curr, i_next):
                        continue
                    if _point_in_triangle_2d(pts[idx], a, b, c, eps=pass_eps):
                        is_ear = False
                        break
                if is_ear:
                    triangles.append((i_prev, i_curr, i_next))
                    del ring[i]
                    clipped = True
                    break
            if clipped:
                break
        if not clipped:
            raise GeometryError(
                "ear_clip_2d no encontró ninguna oreja válida "
                "(polígono auto-intersectante o degenerado)"
            )

    triangles.append((ring[0], ring[1], ring[2]))
    return np.asarray(triangles, dtype=np.uint32)


def _orthonormal_basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Construye `(u, v)` ortonormales tales que `u × v = normal`."""
    n = np.asarray(normal, dtype=np.float64)
    norm = float(np.linalg.norm(n))
    if norm == 0.0:
        raise GeometryError("no se puede construir una base sobre una normal nula")
    n = n / norm
    ref = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(ref, n)
    u /= float(np.linalg.norm(u))
    v = np.cross(n, u)
    return u, v


def _remove_collinear_2d(
    loop: list[int],
    pts_2d: np.ndarray,
    *,
    tol: float = 1e-6,
) -> tuple[list[int], np.ndarray]:
    """Elimina vértices colineales consecutivos que avanzan en la misma dirección."""
    kept_idx = list(range(len(loop)))
    changed = True
    while changed and len(kept_idx) > 3:
        changed = False
        m = len(kept_idx)
        for i in range(m):
            p_prev = pts_2d[kept_idx[(i - 1) % m]]
            p_curr = pts_2d[kept_idx[i]]
            p_next = pts_2d[kept_idx[(i + 1) % m]]
            d1 = p_curr - p_prev
            d2 = p_next - p_curr
            l1 = float(np.linalg.norm(d1))
            l2 = float(np.linalg.norm(d2))
            if l1 <= 1e-12 or l2 <= 1e-12:
                del kept_idx[i]
                changed = True
                break
            cross = abs(float(d1[0] * d2[1] - d1[1] * d2[0]))
            dot = float(d1[0] * d2[0] + d1[1] * d2[1])
            if cross <= tol * l1 * l2 and dot > 0.0:
                del kept_idx[i]
                changed = True
                break
    return [loop[k] for k in kept_idx], pts_2d[kept_idx]


def simplify_coplanar(
    positions: np.ndarray,
    faces_in: np.ndarray,
    *,
    normal_tol: float = DEFAULT_NORMAL_TOL,
    plane_tol: float = DEFAULT_PLANE_TOL,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
) -> tuple[np.ndarray, np.ndarray]:
    """Simplifica regiones coplanares exactas en menos triángulos.

    **Guarda de exactitud:** solo reemplaza un parche cuando su borde forma un
    único ciclo cerrado simple (sin huecos ni vértices de pellizco) y el área
    3D tras re-triangular coincide con la original. En cualquier otro caso
    conserva los triángulos originales intactos.
    """
    raw_pos, raw_faces = _normalize_positions_faces(positions, faces_in)
    welded_pos, old_to_new = _weld_index_map(raw_pos, weld_eps)
    remapped = old_to_new[raw_faces] if len(raw_faces) > 0 else raw_faces
    faces, _dropped = _filter_degenerates(welded_pos, remapped, area_eps)
    if len(faces) == 0:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32)

    v0 = welded_pos[faces[:, 0]]
    v1 = welded_pos[faces[:, 1]]
    v2 = welded_pos[faces[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    double_areas = np.linalg.norm(cross, axis=1)
    normals = cross / double_areas[:, None]
    areas = 0.5 * double_areas
    plane_ds = np.einsum("ij,ij->i", normals, v0)

    edge_map = _build_edge_map(faces)
    adj: list[list[int]] = [[] for _ in range(len(faces))]
    for incident in edge_map.values():
        if len(incident) == 2 and incident[0][1] != incident[1][1]:
            f0 = incident[0][0]
            f1 = incident[1][0]
            adj[f0].append(f1)
            adj[f1].append(f0)

    visited = [False] * len(faces)
    out_faces: list[tuple[int, int, int]] = []
    vertex_plane_tol = max(plane_tol * 4.0, 1e-6)

    for start in range(len(faces)):
        if visited[start]:
            continue
        patch_n = normals[start]
        patch_d = float(plane_ds[start])
        patch: list[int] = [start]
        visited[start] = True
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            for nb in adj[cur]:
                if visited[nb]:
                    continue
                if float(np.dot(patch_n, normals[nb])) < 1.0 - normal_tol:
                    continue
                if abs(patch_d - float(plane_ds[nb])) > plane_tol:
                    continue
                pts_nb = welded_pos[faces[nb]]
                if float(np.max(np.abs(pts_nb @ patch_n - patch_d))) > vertex_plane_tol:
                    continue
                visited[nb] = True
                patch.append(nb)
                queue.append(nb)

        if len(patch) == 1:
            f = faces[patch[0]]
            out_faces.append((int(f[0]), int(f[1]), int(f[2])))
            continue

        simplified = _try_simplify_patch(welded_pos, faces, patch, patch_n, areas)
        if simplified is None:
            for fi in patch:
                f = faces[fi]
                out_faces.append((int(f[0]), int(f[1]), int(f[2])))
        else:
            out_faces.extend(simplified)

    out_arr = np.asarray(out_faces, dtype=np.int64)
    return _compact_vertices(welded_pos, out_arr)


def _try_simplify_patch(
    positions: np.ndarray,
    faces: np.ndarray,
    patch: list[int],
    patch_n: np.ndarray,
    areas: np.ndarray,
) -> list[tuple[int, int, int]] | None:
    """Intenta simplificar un parche coplanar a un único ciclo simple."""
    directed_edges: dict[tuple[int, int], int] = {}
    for fi in patch:
        a = int(faces[fi, 0])
        b = int(faces[fi, 1])
        c = int(faces[fi, 2])
        for u, v in ((a, b), (b, c), (c, a)):
            directed_edges[(u, v)] = directed_edges.get((u, v), 0) + 1

    boundary: list[tuple[int, int]] = []
    for (u, v), count in directed_edges.items():
        if count > 1:
            return None
        if (v, u) not in directed_edges:
            boundary.append((u, v))

    if len(boundary) < 3:
        return None

    outgoing: dict[int, int] = {}
    indegree: dict[int, int] = {}
    for u, v in boundary:
        if u in outgoing:
            return None  # vértice de pellizco / borde no simple
        outgoing[u] = v
        indegree[v] = indegree.get(v, 0) + 1
        if indegree[v] > 1:
            return None

    if len(outgoing) != len(indegree) or set(outgoing) != set(indegree):
        return None

    start_v = min(outgoing)
    loop: list[int] = [start_v]
    cur = outgoing[start_v]
    while cur != start_v:
        loop.append(cur)
        cur = outgoing[cur]
        if len(loop) > len(outgoing):
            return None

    if len(loop) != len(outgoing):
        # Hay al menos dos ciclos (p. ej. hueco interno): no tocar el parche.
        return None

    u_axis, v_axis = _orthonormal_basis(patch_n)
    origin = positions[loop[0]]
    rel = positions[loop] - origin
    pts_2d = np.stack([rel @ u_axis, rel @ v_axis], axis=1)

    kept_loop, kept_2d = _remove_collinear_2d(loop, pts_2d)
    if len(kept_loop) < 3:
        return None

    # No empeorar ni igualar innecesariamente si no hubo reducción real.
    if len(kept_loop) - 2 >= len(patch):
        return None

    try:
        local_tris = ear_clip_2d(kept_2d)
    except GeometryError:
        return None

    old_area = float(np.sum(areas[patch]))
    candidate: list[tuple[int, int, int]] = []
    new_area = 0.0
    for t in local_tris:
        ia = kept_loop[int(t[0])]
        ib = kept_loop[int(t[1])]
        ic = kept_loop[int(t[2])]
        c = np.cross(positions[ib] - positions[ia], positions[ic] - positions[ia])
        norm = float(np.linalg.norm(c))
        if norm <= 1e-12:
            return None
        if float(np.dot(c / norm, patch_n)) <= 0.5:
            return None
        new_area += 0.5 * norm
        candidate.append((ia, ib, ic))

    if abs(new_area - old_area) > 1e-4 * max(1.0, old_area):
        return None
    return candidate
