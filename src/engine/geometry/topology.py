"""Auditoría topológica, soldado, reparación y simplificación coplanar (L2).

Subsistema 86 de la Fase 24. Implementación 100 % propia (MIT): no copia ni
enlaza código de terceros GPL.

Todos los algoritmos de este módulo son **deterministas** y trabajan en
`float64` para las pruebas geométricas (normal, plano, área, volumen) antes de
empaquetar la salida en `float32` / `uint32` para la RHI y `CollisionMesh`.
"""

import math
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
    non_manifold_vertices: int = 0
    folded_faces: int = 0

    @property
    def is_manifold(self) -> bool:
        """¿Aristas, vértices y caras forman una superficie 2-manifold orientable?"""
        return (
            self.triangle_count > 0
            and self.non_manifold_edges == 0
            and self.non_manifold_vertices == 0
            and self.folded_faces == 0
            and self.winding_conflicts == 0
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
            "non_manifold_vertices": int(self.non_manifold_vertices),
            "folded_faces": int(self.folded_faces),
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
    isolated_vertices_removed: int = 0
    non_orientable_components: int = 0

    def to_extras(self) -> dict[str, int | bool | dict[str, int | float | bool]]:
        """Diccionario JSON-seguro para registrar la reparación en `extras`."""
        return {
            "vertices_welded": int(self.vertices_welded),
            "degenerates_removed": int(self.degenerates_removed),
            "duplicates_removed": int(self.duplicates_removed),
            "faces_flipped": int(self.faces_flipped),
            "isolated_vertices_removed": int(self.isolated_vertices_removed),
            "non_orientable_components": int(self.non_orientable_components),
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
            "watertight": bool(self.after.is_watertight),
        }


def _check_non_negative_finite(value: float, name: str) -> float:
    fval = float(value)
    if not math.isfinite(fval) or fval < 0.0:
        raise GeometryError(f"{name} debe ser finito y >= 0, no {value!r}")
    return fval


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
    else:
        if not np.issubdtype(idx.dtype, np.integer) or idx.dtype == np.bool_:
            raise GeometryError(f"faces debe tener dtype entero, no {idx.dtype}")
        if idx.ndim == 1:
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


def _cell_key_py(x: float, y: float, z: float, eps: float) -> tuple[int, int, int]:
    """Clave entera de precisión arbitraria (evita overflow `int64`)."""
    return (math.floor(x / eps), math.floor(y / eps), math.floor(z / eps))


def _weld_index_map(
    positions: np.ndarray,
    weld_eps: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Construye `(new_positions, old_to_new)` por vecindad euclídea `<= weld_eps`.

    Usa celdas de tamaño `weld_eps` con enteros de precisión arbitraria y busca
    en las 27 celdas vecinas comparando distancia euclídea real, evitando:
    - cortar pares a `< weld_eps` que caen en lados opuestos de una frontera;
    - soldar esquinas opuestas de una celda a distancia `√3 · weld_eps > weld_eps`;
    - desbordar `int64` en coordenadas grandes (`>= 9.22e12`).
    """
    eps = _check_non_negative_finite(weld_eps, "weld_eps")
    n = len(positions)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0,), dtype=np.int64)
    if eps == 0.0:
        return positions.copy(), np.arange(n, dtype=np.int64)

    eps2 = eps * eps
    buckets: dict[tuple[int, int, int], list[int]] = {}
    unique_pos: list[tuple[float, float, float]] = []
    unique_idx: list[int] = []
    old_to_new = np.empty(n, dtype=np.int64)

    neighbors = (
        (-1, -1, -1),
        (-1, -1, 0),
        (-1, -1, 1),
        (-1, 0, -1),
        (-1, 0, 0),
        (-1, 0, 1),
        (-1, 1, -1),
        (-1, 1, 0),
        (-1, 1, 1),
        (0, -1, -1),
        (0, -1, 0),
        (0, -1, 1),
        (0, 0, -1),
        (0, 0, 0),
        (0, 0, 1),
        (0, 1, -1),
        (0, 1, 0),
        (0, 1, 1),
        (1, -1, -1),
        (1, -1, 0),
        (1, -1, 1),
        (1, 0, -1),
        (1, 0, 0),
        (1, 0, 1),
        (1, 1, -1),
        (1, 1, 0),
        (1, 1, 1),
    )

    for i in range(n):
        px = float(positions[i, 0])
        py = float(positions[i, 1])
        pz = float(positions[i, 2])
        cx, cy, cz = _cell_key_py(px, py, pz, eps)
        best_id = -1
        for dx, dy, dz in neighbors:
            bucket = buckets.get((cx + dx, cy + dy, cz + dz))
            if bucket is None:
                continue
            for cand in bucket:
                ux, uy, uz = unique_pos[cand]
                ddx = px - ux
                ddy = py - uy
                ddz = pz - uz
                if ddx * ddx + ddy * ddy + ddz * ddz <= eps2 and (best_id == -1 or cand < best_id):
                    best_id = cand
        if best_id == -1:
            best_id = len(unique_idx)
            unique_idx.append(i)
            unique_pos.append((px, py, pz))
            buckets.setdefault((cx, cy, cz), []).append(best_id)
        old_to_new[i] = best_id

    return positions[unique_idx].copy(), old_to_new


def _filter_degenerates(
    positions: np.ndarray,
    faces: np.ndarray,
    area_eps: float,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Filtra triángulos degenerados y devuelve `(faces_kept, keep_mask, dropped)`."""
    tol = _check_non_negative_finite(area_eps, "area_eps")
    if len(faces) == 0:
        return faces, np.zeros((0,), dtype=bool), 0
    distinct = (
        (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])
    )
    e1 = positions[faces[:, 1]] - positions[faces[:, 0]]
    e2 = positions[faces[:, 2]] - positions[faces[:, 0]]
    areas = 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)
    keep = distinct & (areas > tol)
    dropped = int(len(faces) - int(keep.sum()))
    return faces[keep], keep, dropped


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


def _count_folded_faces(faces: np.ndarray) -> int:
    """Número de caras duplicadas (misma terna no ordenada de vértices)."""
    seen: set[tuple[int, int, int]] = set()
    folded = 0
    for fi in range(len(faces)):
        a = int(faces[fi, 0])
        b = int(faces[fi, 1])
        c = int(faces[fi, 2])
        key = tuple(sorted((a, b, c)))
        if key in seen:
            folded += 1
        else:
            seen.add(key)  # type: ignore[arg-type]
    return folded


def _count_non_manifold_vertices(faces: np.ndarray) -> int:
    """Cuenta vértices cuyo *link* de caras incidentes no es un único abanico."""
    if len(faces) == 0:
        return 0
    vert_edges: dict[int, list[tuple[int, int]]] = {}
    for fi in range(len(faces)):
        a = int(faces[fi, 0])
        b = int(faces[fi, 1])
        c = int(faces[fi, 2])
        vert_edges.setdefault(a, []).append((b, c))
        vert_edges.setdefault(b, []).append((c, a))
        vert_edges.setdefault(c, []).append((a, b))

    bad = 0
    for link_edges in vert_edges.values():
        if len(link_edges) <= 1:
            continue
        adj: dict[int, list[int]] = {}
        for u, v in link_edges:
            adj.setdefault(u, []).append(v)
            adj.setdefault(v, []).append(u)
        # Un vértice 2-manifold tiene un único ciclo o camino simple en su link.
        start = next(iter(adj))
        visited = {start}
        stack = [start]
        while stack:
            cur = stack.pop()
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb)
                    stack.append(nb)
        if len(visited) != len(adj) or any(len(nbs) > 2 for nbs in adj.values()):
            bad += 1
    return bad


def _signed_volume(positions: np.ndarray, faces: np.ndarray) -> float:
    """Volumen con signo en `float64` (positivo si el *winding* apunta fuera)."""
    if len(faces) == 0:
        return 0.0
    origin = positions[faces[0, 0]]
    v0 = positions[faces[:, 0]] - origin
    v1 = positions[faces[:, 1]] - origin
    v2 = positions[faces[:, 2]] - origin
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


def _ray_triangle_hits_pos_x(
    origin: np.ndarray,
    v0: np.ndarray,
    v1: np.ndarray,
    v2: np.ndarray,
) -> bool:
    """Intersección de rayo `origin + t * (1, 0, 0)` con `t > 1e-10` (Möller–Trumbore)."""
    e1 = v1 - v0
    e2 = v2 - v0
    # dir = (1, 0, 0) -> h = dir x e2 = (0, -e2[2], e2[1])
    hx, hy, hz = 0.0, -float(e2[2]), float(e2[1])
    a = float(e1[0]) * hx + float(e1[1]) * hy + float(e1[2]) * hz
    if -1e-12 < a < 1e-12:
        return False
    f = 1.0 / a
    sx = float(origin[0] - v0[0])
    sy = float(origin[1] - v0[1])
    sz = float(origin[2] - v0[2])
    u = f * (sx * hx + sy * hy + sz * hz)
    if u < 0.0 or u > 1.0:
        return False
    qx = sy * float(e1[2]) - sz * float(e1[1])
    qy = sz * float(e1[0]) - sx * float(e1[2])
    qz = sx * float(e1[1]) - sy * float(e1[0])
    v = f * qx  # dot(dir, q) = q[0]
    if v < 0.0 or u + v > 1.0:
        return False
    t = f * (float(e2[0]) * qx + float(e2[1]) * qy + float(e2[2]) * qz)
    return t > 1e-10


def _component_nesting_parity(
    positions: np.ndarray,
    faces: np.ndarray,
    components: list[list[int]],
    closed_flags: list[bool],
) -> list[int]:
    """Calcula la paridad de anidamiento de cada componente cerrada (0 = ext, 1 = cavidad)."""
    num_comps = len(components)
    parities = [0] * num_comps
    if sum(1 for c in closed_flags if c) <= 1:
        return parities

    # AABB por componente para descartar rápido.
    comp_mins: list[np.ndarray] = []
    comp_maxs: list[np.ndarray] = []
    for comp in components:
        pts = positions[faces[comp].reshape(-1)]
        comp_mins.append(pts.min(axis=0))
        comp_maxs.append(pts.max(axis=0))

    for ci, comp in enumerate(components):
        if not closed_flags[ci]:
            continue
        # Tomamos el centroide del primer triángulo desplazado ligeramente hacia un punto interior.
        fi = comp[0]
        tri = positions[faces[fi]]
        probe = (tri[0] + tri[1] + tri[2]) / 3.0
        # Perturbación determinista mínima para no caer exactamente en aristas de otra caja.
        probe = probe + np.array([0.0, 1.37e-7, 2.91e-7], dtype=np.float64)
        depth = 0
        for cj, other_comp in enumerate(components):
            if cj == ci or not closed_flags[cj]:
                continue
            omin, omax = comp_mins[cj], comp_maxs[cj]
            if (
                probe[0] > omax[0]
                or probe[1] < omin[1]
                or probe[1] > omax[1]
                or probe[2] < omin[2]
                or probe[2] > omax[2]
            ):
                continue
            hits = 0
            for ofi in other_comp:
                if _ray_triangle_hits_pos_x(
                    probe,
                    positions[faces[ofi, 0]],
                    positions[faces[ofi, 1]],
                    positions[faces[ofi, 2]],
                ):
                    hits += 1
            if hits % 2 == 1:
                depth += 1
        parities[ci] = depth % 2
    return parities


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
    valid_faces, _mask, degenerate_count = _filter_degenerates(welded_pos, remapped_faces, area_eps)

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

    folded_faces = _count_folded_faces(valid_faces)
    non_manifold_vertices = _count_non_manifold_vertices(valid_faces)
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
        non_manifold_vertices=non_manifold_vertices,
        folded_faces=folded_faces,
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
    valid_faces, _mask, _dropped = _filter_degenerates(welded_pos, remapped, area_eps)
    return _compact_vertices(welded_pos, valid_faces)


def _deduplicate_faces_cancel_opposite(
    faces: np.ndarray,
    source_ids: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Elimina duplicados y cancela pares idénticos de orientación opuesta."""
    groups: dict[tuple[int, int, int], list[tuple[int, int]]] = {}
    for fi in range(len(faces)):
        a = int(faces[fi, 0])
        b = int(faces[fi, 1])
        c = int(faces[fi, 2])
        # Determinar la paridad de la permutación que ordena (a, b, c).
        arr = [a, b, c]
        swaps = 0
        if arr[0] > arr[1]:
            arr[0], arr[1] = arr[1], arr[0]
            swaps += 1
        if arr[1] > arr[2]:
            arr[1], arr[2] = arr[2], arr[1]
            swaps += 1
        if arr[0] > arr[1]:
            arr[0], arr[1] = arr[1], arr[0]
            swaps += 1
        sign = 1 if (swaps % 2 == 0) else -1
        key = (arr[0], arr[1], arr[2])
        groups.setdefault(key, []).append((fi, sign))

    keep_rows: list[int] = []
    removed = 0
    for items in groups.values():
        pos_items = [fi for fi, s in items if s > 0]
        neg_items = [fi for fi, s in items if s < 0]
        pairs = min(len(pos_items), len(neg_items))
        removed += 2 * pairs
        rem_pos = pos_items[pairs:]
        rem_neg = neg_items[pairs:]
        rem = rem_pos if rem_pos else rem_neg
        if rem:
            keep_rows.append(rem[0])
            removed += len(rem) - 1

    keep_rows.sort()
    if not keep_rows:
        return (
            np.zeros((0, 3), dtype=np.int64),
            np.zeros((0,), dtype=np.int64),
            removed,
        )
    return faces[keep_rows].copy(), source_ids[keep_rows].copy(), removed


def _repair_mesh_with_source(
    positions: np.ndarray,
    faces_in: np.ndarray,
    *,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
    orient_outward: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, RepairReport]:
    """Implementación de `repair_mesh` que además devuelve índices de cara fuente."""
    raw_pos, raw_faces = _normalize_positions_faces(positions, faces_in)
    before = inspect_topology(raw_pos, raw_faces, weld_eps=weld_eps, area_eps=area_eps)

    welded_pos, old_to_new = _weld_index_map(raw_pos, weld_eps)
    vertices_welded = len(raw_pos) - len(welded_pos)
    remapped = old_to_new[raw_faces] if len(raw_faces) > 0 else raw_faces
    valid_faces, keep_mask, degenerates_removed = _filter_degenerates(
        welded_pos, remapped, area_eps
    )
    source_ids = np.nonzero(keep_mask)[0].astype(np.int64)

    faces, source_ids, duplicates_removed = _deduplicate_faces_cancel_opposite(
        valid_faces, source_ids
    )

    edge_map = _build_edge_map(faces)
    manifold_adj: list[list[tuple[int, bool]]] = [[] for _ in range(len(faces))]
    for incident in edge_map.values():
        if len(incident) == 2:
            f0, d0 = incident[0]
            f1, d1 = incident[1]
            same_dir = d0 == d1
            manifold_adj[f0].append((f1, same_dir))
            manifold_adj[f1].append((f0, same_dir))

    # BFS por componente manifold; detecta componentes no orientables y no las empeora.
    flip_state: list[int] = [0] * len(faces)
    faces_flipped = 0
    non_orientable_components = 0
    for start in range(len(faces)):
        if flip_state[start] != 0:
            continue
        comp_nodes: list[int] = [start]
        flip_state[start] = 1
        queue = deque([start])
        orientable = True
        while queue:
            cur = queue.popleft()
            cur_s = flip_state[cur]
            for nb, same_dir in manifold_adj[cur]:
                needed = -cur_s if same_dir else cur_s
                if flip_state[nb] == 0:
                    flip_state[nb] = needed
                    comp_nodes.append(nb)
                    queue.append(nb)
                elif flip_state[nb] != needed:
                    orientable = False
        if not orientable:
            non_orientable_components += 1
            continue
        for fi in comp_nodes:
            if flip_state[fi] == -1:
                faces[fi, 1], faces[fi, 2] = faces[fi, 2], faces[fi, 1]
                faces_flipped += 1

    # Orientar componentes cerradas manifold según paridad de anidamiento.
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
        parities = _component_nesting_parity(welded_pos, faces, components, closed_comp)
        for ci, comp in enumerate(components):
            if not closed_comp[ci]:
                continue
            comp_faces = faces[comp]
            vol = _signed_volume(welded_pos, comp_faces)
            # Paridad par (exterior): volumen > 0. Impar (cavidad): volumen < 0.
            want_flip = (parities[ci] == 0 and vol < 0.0) or (parities[ci] == 1 and vol > 0.0)
            if want_flip:
                for fi in comp:
                    faces[fi, 1], faces[fi, 2] = faces[fi, 2], faces[fi, 1]
                    faces_flipped += 1

    out_verts, out_faces = _compact_vertices(welded_pos, faces)
    isolated_removed = len(welded_pos) - len(out_verts)

    # Consistencia post-empaquetado `float32`: si la cuantización a float32
    # colapsó algún vértice o triángulo, filtrar y re-soldar de nuevo.
    if len(out_faces) > 0:
        p32 = out_verts.astype(np.float64)
        w32, map32 = _weld_index_map(p32, weld_eps)
        f32 = map32[out_faces.astype(np.int64)]
        f32_valid, keep32, deg32 = _filter_degenerates(w32, f32, area_eps)
        if deg32 > 0 or len(w32) < len(out_verts):
            vertices_welded += len(out_verts) - len(w32)
            degenerates_removed += deg32
            source_ids = source_ids[keep32]
            out_verts, out_faces = _compact_vertices(w32, f32_valid)

    after = inspect_topology(out_verts, out_faces, weld_eps=weld_eps, area_eps=area_eps)
    report = RepairReport(
        vertices_welded=vertices_welded,
        degenerates_removed=degenerates_removed,
        duplicates_removed=duplicates_removed,
        faces_flipped=faces_flipped,
        before=before,
        after=after,
        isolated_vertices_removed=isolated_removed,
        non_orientable_components=non_orientable_components,
    )
    return out_verts, out_faces, source_ids, report


def repair_mesh(
    positions: np.ndarray,
    faces_in: np.ndarray,
    *,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
    orient_outward: bool = True,
) -> tuple[np.ndarray, np.ndarray, RepairReport]:
    """Repara una malla: suelda, quita degenerados/duplicados y reorienta."""
    out_verts, out_faces, _src, report = _repair_mesh_with_source(
        positions,
        faces_in,
        weld_eps=weld_eps,
        area_eps=area_eps,
        orient_outward=orient_outward,
    )
    return out_verts, out_faces, report


def _cross_2d(o: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    return float((a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]))


def _segments_intersect_2d(
    a1: np.ndarray,
    a2: np.ndarray,
    b1: np.ndarray,
    b2: np.ndarray,
    eps: float = 1e-12,
) -> bool:
    """¿Los segmentos cerrados `(a1, a2)` y `(b1, b2)` se intersectan?"""
    # Descarte rápido por AABB.
    if (
        max(float(a1[0]), float(a2[0])) < min(float(b1[0]), float(b2[0])) - eps
        or max(float(b1[0]), float(b2[0])) < min(float(a1[0]), float(a2[0])) - eps
        or max(float(a1[1]), float(a2[1])) < min(float(b1[1]), float(b2[1])) - eps
        or max(float(b1[1]), float(b2[1])) < min(float(a1[1]), float(a2[1])) - eps
    ):
        return False

    o1 = _cross_2d(a1, a2, b1)
    o2 = _cross_2d(a1, a2, b2)
    o3 = _cross_2d(b1, b2, a1)
    o4 = _cross_2d(b1, b2, a2)

    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and (
        (o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)
    ):
        return True

    def _on_seg(p: np.ndarray, q: np.ndarray, r: np.ndarray) -> bool:
        return (
            min(float(p[0]), float(r[0])) - eps
            <= float(q[0])
            <= max(float(p[0]), float(r[0])) + eps
            and min(float(p[1]), float(r[1])) - eps
            <= float(q[1])
            <= max(float(p[1]), float(r[1])) + eps
        )

    return (
        (abs(o1) <= eps and _on_seg(a1, b1, a2))
        or (abs(o2) <= eps and _on_seg(a1, b2, a2))
        or (abs(o3) <= eps and _on_seg(b1, a1, b2))
        or (abs(o4) <= eps and _on_seg(b1, a2, b2))
    )


def _check_simple_polygon_2d(pts: np.ndarray) -> None:
    """Rechaza polígonos 2D con aristas no adyacentes intersectándose."""
    n = len(pts)
    if n <= 3:
        return
    for i in range(n):
        a1 = pts[i]
        a2 = pts[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # aristas adyacentes en el cierre
            b1 = pts[j]
            b2 = pts[(j + 1) % n]
            if _segments_intersect_2d(a1, a2, b1, b2):
                raise GeometryError("el polígono 2D es auto-intersectante")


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
    shifted = pts - pts[0]
    x = shifted[:, 0]
    y = shifted[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def ear_clip_2d(points_2d: np.ndarray, *, check_simple: bool = True) -> np.ndarray:
    """Triangula un polígono simple 2D por *ear clipping* determinista.

    Devuelve `(T, 3) uint32` con índices al array `points_2d` original y
    *winding* CCW en el plano 2D.
    """
    pts = np.asarray(points_2d, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 2:
        raise GeometryError(f"points_2d debe ser (N, 2), no {pts.shape}")
    if not np.all(np.isfinite(pts)):
        raise GeometryError("points_2d contiene valores no finitos (NaN o Inf)")
    if len(pts) > 1 and np.allclose(pts[0], pts[-1], rtol=0.0, atol=1e-12):
        pts = pts[:-1]
    n = len(pts)
    if n < 3:
        raise GeometryError(f"un polígono requiere al menos 3 vértices, no {n}")

    # Centrar para evitar cancelación numérica en coordenadas grandes.
    pts = pts - pts.mean(axis=0)
    area = signed_area_2d(pts)
    if abs(area) <= 1e-15:
        raise GeometryError("el polígono 2D es degenerado (área nula)")

    if check_simple:
        _check_simple_polygon_2d(pts)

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
                    pj = pts[idx]
                    if not check_simple and (
                        (abs(pj[0] - a[0]) <= 1e-12 and abs(pj[1] - a[1]) <= 1e-12)
                        or (abs(pj[0] - b[0]) <= 1e-12 and abs(pj[1] - b[1]) <= 1e-12)
                        or (abs(pj[0] - c[0]) <= 1e-12 and abs(pj[1] - c[1]) <= 1e-12)
                    ):
                        # Vértice coincidente del puente exterior↔hueco: no bloquea la oreja.
                        continue
                    if _point_in_triangle_2d(pj, a, b, c, eps=pass_eps):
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

    last_cross = _cross_2d(pts[ring[0]], pts[ring[1]], pts[ring[2]])
    if last_cross <= 0.0:
        raise GeometryError("el último triángulo de ear_clip_2d no es CCW")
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
    pinned: set[int] | None = None,
    tol: float = 1e-6,
) -> tuple[list[int], np.ndarray]:
    """Elimina vértices colineales no anclados (`pinned`) que avanzan rectos."""
    kept_idx = list(range(len(loop)))
    changed = True
    while changed and len(kept_idx) > 3:
        changed = False
        m = len(kept_idx)
        for i in range(m):
            vid = loop[kept_idx[i]]
            if pinned is not None and vid in pinned:
                continue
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


def _extract_patch_loop(
    faces: np.ndarray,
    patch: list[int],
) -> list[int] | None:
    """Extrae el único ciclo simple de borde de un parche, o `None` si no es simple."""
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
            return None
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
        return None
    return loop


def _simplify_coplanar_with_groups(
    positions: np.ndarray,
    faces_in: np.ndarray,
    *,
    groups: np.ndarray | None = None,
    normal_tol: float = DEFAULT_NORMAL_TOL,
    plane_tol: float = DEFAULT_PLANE_TOL,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Simplifica regiones coplanares preservando costuras y evitando *T-junctions*.

    Ancla cualquier vértice de borde compartido con otro parche no simplificado
    o donde las aristas de borde colineales no coinciden exactamente en ambos
    lados, de modo que nunca se abre una grieta ni se introduce una *T-junction*.
    """
    raw_pos, raw_faces = _normalize_positions_faces(positions, faces_in)
    if groups is not None and len(groups) != len(raw_faces):
        raise GeometryError(f"groups debe tener longitud {len(raw_faces)}, no {len(groups)}")

    welded_pos, old_to_new = _weld_index_map(raw_pos, weld_eps)
    remapped = old_to_new[raw_faces] if len(raw_faces) > 0 else raw_faces
    faces, keep_mask, _dropped = _filter_degenerates(welded_pos, remapped, area_eps)
    kept_groups = (
        np.asarray(groups, dtype=np.int32)[keep_mask]
        if groups is not None
        else np.zeros(len(faces), dtype=np.int32)
    )
    if len(faces) == 0:
        return (
            np.zeros((0, 3), dtype=np.float32),
            np.zeros((0, 3), dtype=np.uint32),
            np.zeros((0,), dtype=np.int32),
        )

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
    patches: list[list[int]] = []
    patch_normals: list[np.ndarray] = []
    patch_groups: list[int] = []
    face_to_patch = [-1] * len(faces)
    vertex_plane_tol = max(plane_tol * 4.0, 1e-6)

    for start in range(len(faces)):
        if visited[start]:
            continue
        pid = len(patches)
        patch_n = normals[start]
        patch_d = float(plane_ds[start])
        pg = int(kept_groups[start])
        patch: list[int] = [start]
        visited[start] = True
        face_to_patch[start] = pid
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            for nb in adj[cur]:
                if visited[nb]:
                    continue
                if int(kept_groups[nb]) != pg:
                    continue
                if float(np.dot(patch_n, normals[nb])) < 1.0 - normal_tol:
                    continue
                if abs(patch_d - float(plane_ds[nb])) > plane_tol:
                    continue
                pts_nb = welded_pos[faces[nb]]
                if float(np.max(np.abs(pts_nb @ patch_n - patch_d))) > vertex_plane_tol:
                    continue
                visited[nb] = True
                face_to_patch[nb] = pid
                patch.append(nb)
                queue.append(nb)
        patches.append(patch)
        patch_normals.append(patch_n)
        patch_groups.append(pg)

    # Identificar parches con ciclo de borde simple y qué parches tocan cada vértice.
    patch_loops: list[list[int] | None] = [
        _extract_patch_loop(faces, p) if len(p) > 1 else None for p in patches
    ]
    patch_bases: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None] = [None] * len(
        patches
    )
    loop_pos: list[dict[int, int]] = [{} for _ in patches]
    for pid, loop in enumerate(patch_loops):
        if loop is None:
            continue
        u_axis, v_axis = _orthonormal_basis(patch_normals[pid])
        origin = welded_pos[loop[0]]
        rel = welded_pos[loop] - origin
        pts_2d = np.stack([rel @ u_axis, rel @ v_axis], axis=1)
        patch_bases[pid] = (u_axis, v_axis, origin, pts_2d)
        loop_pos[pid] = {vid: idx for idx, vid in enumerate(loop)}

    def _is_collinear_in_patch(pid: int, vid: int, tol: float = 1e-6) -> bool:
        loop = patch_loops[pid]
        basis = patch_bases[pid]
        if loop is None or basis is None:
            return False
        idx = loop_pos[pid].get(vid)
        if idx is None:
            return False
        pts_2d = basis[3]
        m = len(loop)
        p_prev = pts_2d[(idx - 1) % m]
        p_curr = pts_2d[idx]
        p_next = pts_2d[(idx + 1) % m]
        d1 = p_curr - p_prev
        d2 = p_next - p_curr
        l1 = float(np.linalg.norm(d1))
        l2 = float(np.linalg.norm(d2))
        if l1 <= 1e-12 or l2 <= 1e-12:
            return True
        cross = abs(float(d1[0] * d2[1] - d1[1] * d2[0]))
        dot = float(d1[0] * d2[0] + d1[1] * d2[1])
        return cross <= tol * l1 * l2 and dot > 0.0

    vert_patches: dict[int, set[int]] = {}
    for pid, p in enumerate(patches):
        for fi in p:
            for vid in faces[fi]:
                vert_patches.setdefault(int(vid), set()).add(pid)

    # Un vértice de costura puede eliminarse únicamente si pertenece a
    # exactamente 2 parches simples y es colineal en AMBOS sobre la misma arista
    # compartida (así ambos sustituyen (u, v)-(v, w) por (u, w) sin T-junction).
    pinned: set[int] = set()
    for vid, pids in vert_patches.items():
        if len(pids) == 1:
            pid = next(iter(pids))
            if patch_loops[pid] is None:
                pinned.add(vid)
        elif len(pids) == 2:
            p0, p1 = sorted(pids)
            l0, l1 = patch_loops[p0], patch_loops[p1]
            if l0 is None or l1 is None:
                pinned.add(vid)
                continue
            i0 = loop_pos[p0].get(vid)
            i1 = loop_pos[p1].get(vid)
            if i0 is None or i1 is None:
                pinned.add(vid)
                continue
            # Vecinos en el borde deben coincidir en orden inverso (misma costura).
            same_seam = (
                l0[(i0 - 1) % len(l0)] == l1[(i1 + 1) % len(l1)]
                and l0[(i0 + 1) % len(l0)] == l1[(i1 - 1) % len(l1)]
            )
            if not (
                same_seam and _is_collinear_in_patch(p0, vid) and _is_collinear_in_patch(p1, vid)
            ):
                pinned.add(vid)
        else:
            pinned.add(vid)

    # Punto fijo: si un parche aborta su simplificación, sus vértices de borde
    # quedan anclados y se re-evalúan sus vecinos para no abrir grietas.
    active = [loop is not None for loop in patch_loops]
    results: list[list[tuple[int, int, int]] | None] = [None] * len(patches)
    while True:
        changed = False
        for pid, patch in enumerate(patches):
            if not active[pid]:
                results[pid] = None
                continue
            loop = patch_loops[pid]
            assert loop is not None
            cand = _try_simplify_patch(
                welded_pos, faces, patch, loop, patch_normals[pid], areas, pinned
            )
            if cand is None:
                active[pid] = False
                results[pid] = None
                for vid in loop:
                    if vid not in pinned:
                        pinned.add(vid)
                        changed = True
            else:
                results[pid] = cand
        if not changed:
            break

    out_faces: list[tuple[int, int, int]] = []
    out_groups: list[int] = []
    for pid, patch in enumerate(patches):
        pg = patch_groups[pid]
        simplified = results[pid]
        if simplified is None:
            for fi in patch:
                f = faces[fi]
                out_faces.append((int(f[0]), int(f[1]), int(f[2])))
                out_groups.append(pg)
        else:
            out_faces.extend(simplified)
            out_groups.extend([pg] * len(simplified))

    out_arr = np.asarray(out_faces, dtype=np.int64)
    out_v, out_f = _compact_vertices(welded_pos, out_arr)
    return out_v, out_f, np.asarray(out_groups, dtype=np.int32)


def simplify_coplanar(
    positions: np.ndarray,
    faces_in: np.ndarray,
    *,
    normal_tol: float = DEFAULT_NORMAL_TOL,
    plane_tol: float = DEFAULT_PLANE_TOL,
    weld_eps: float = DEFAULT_WELD_EPS,
    area_eps: float = DEFAULT_AREA_EPS,
) -> tuple[np.ndarray, np.ndarray]:
    """Simplifica regiones coplanares exactas en menos triángulos sin *T-junctions*.

    **Guarda de exactitud:** solo reemplaza un parche cuando su borde forma un
    único ciclo cerrado simple (sin huecos ni vértices de pellizco), ancla los
    vértices de costura compartidos con otros parches y exige error relativo de
    área 3D `<= 1e-4`.
    """
    out_v, out_f, _out_g = _simplify_coplanar_with_groups(
        positions,
        faces_in,
        groups=None,
        normal_tol=normal_tol,
        plane_tol=plane_tol,
        weld_eps=weld_eps,
        area_eps=area_eps,
    )
    return out_v, out_f


def _try_simplify_patch(
    positions: np.ndarray,
    faces: np.ndarray,
    patch: list[int],
    loop: list[int],
    patch_n: np.ndarray,
    areas: np.ndarray,
    pinned: set[int],
) -> list[tuple[int, int, int]] | None:
    """Intenta simplificar un parche coplanar manteniendo anclados `pinned`."""
    u_axis, v_axis = _orthonormal_basis(patch_n)
    origin = positions[loop[0]]
    rel = positions[loop] - origin
    pts_2d = np.stack([rel @ u_axis, rel @ v_axis], axis=1)

    kept_loop, kept_2d = _remove_collinear_2d(loop, pts_2d, pinned=pinned)
    if len(kept_loop) < 3:
        return None

    # No emitir reemplazo si no reduce el número de triángulos.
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

    # Tolerancia estrictamente relativa.
    if old_area <= 0.0 or abs(new_area - old_area) > 1e-4 * old_area:
        return None
    return candidate
