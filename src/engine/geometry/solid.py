"""Modelo sólido inmutable, transformaciones y exportación (L2).

Subsistema 87a de la Fase 24. Implementación 100 % propia (MIT).

Cada primitiva nace estanca, con *winding* exterior (volumen con signo > 0) y
material entero por cara. Las transformaciones con determinante negativo
(`scale` con número impar de ejes negativos, `mirror`) invierten el *winding*
automáticamente para conservar la orientación hacia fuera.
"""

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from engine.assets.formats import MeshAsset
from engine.assets.gltf import SceneEntry, export_scene_glb
from engine.collision.mesh import CollisionMesh
from engine.geometry.errors import GeometryError
from engine.geometry.topology import (
    DEFAULT_NORMAL_TOL,
    DEFAULT_PLANE_TOL,
    DEFAULT_WELD_EPS,
    RepairReport,
    TopologyReport,
    _orthonormal_basis,
    _repair_mesh_with_source,
    _signed_volume,
    _simplify_coplanar_with_groups,
    _weld_index_map,
    ear_clip_2d,
    inspect_topology,
    signed_area_2d,
)

#: Límite seguro para coordenadas empaquetables en `float32`.
_MAX_FLOAT32 = 3.4e38

#: Selectores semánticos predefinidos por normal de cara.
_FACE_SELECTORS = ("all", "top", "bottom", "north", "south", "east", "west", "side")


def _finite_float(value: float, name: str, *, allow_overflow: bool = False) -> float:
    fval = float(value)
    if not math.isfinite(fval):
        raise GeometryError(f"{name} debe ser finito, no {value!r}")
    if not allow_overflow and abs(fval) > _MAX_FLOAT32:
        raise GeometryError(f"{name} desborda float32: {value!r}")
    return fval


def _positive_float(value: float, name: str) -> float:
    fval = _finite_float(value, name)
    if fval <= 0.0:
        raise GeometryError(f"{name} debe ser positivo, no {value!r}")
    return fval


def _nonzero_float(value: float, name: str) -> float:
    fval = _finite_float(value, name)
    if fval == 0.0:
        raise GeometryError(f"{name} no admite cero")
    return fval


def chamfer_polygon(points_2d: np.ndarray, amount: float) -> np.ndarray:
    """Achaflana cada esquina de un polígono simple 2D.

    Acota el recorte a `< 0.45 * min_edge` para evitar que dos chaflanes
    adyacentes se crucen sobre la misma arista.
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
    amt = _positive_float(amount, "amount")

    edges = np.roll(pts, -1, axis=0) - pts
    lengths = np.linalg.norm(edges, axis=1)
    min_len = float(lengths.min())
    if min_len <= 1e-12:
        raise GeometryError("el polígono contiene una arista de longitud nula")

    d = min(amt, 0.45 * min_len)
    out: list[np.ndarray] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]
        v_in = p_prev - p_curr
        v_out = p_next - p_curr
        v_in = v_in / float(np.linalg.norm(v_in))
        v_out = v_out / float(np.linalg.norm(v_out))
        out.append(p_curr + v_in * d)
        out.append(p_curr + v_out * d)
    return np.asarray(out, dtype=np.float64)


def _rotation_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    """Matriz de rotación 3×3 (orden Rz @ Ry @ Rx)."""
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
    my = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    mz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return mz @ my @ mx


def _chain_plane_loops(edges: list[tuple[int, int]]) -> list[list[int]]:
    """Encadena aristas dirigidas `(u, v)` en ciclos cerrados simples."""
    if not edges:
        return []
    outgoing: dict[int, list[int]] = {}
    for u, v in edges:
        if u == v:
            continue
        outgoing.setdefault(u, []).append(v)

    for vs in outgoing.values():
        vs.sort()

    loops: list[list[int]] = []
    while outgoing:
        start = min(outgoing)
        loop = [start]
        cur = start
        while True:
            nxt_list = outgoing.get(cur)
            if not nxt_list:
                raise GeometryError("el corte por plano produjo un contorno abierto")
            nxt = nxt_list.pop(0)
            if not nxt_list:
                del outgoing[cur]
            if nxt == start:
                break
            loop.append(nxt)
            cur = nxt
            if len(loop) > 100_000:
                raise GeometryError("el encadenado del contorno de corte no converge")
        if len(loop) >= 3:
            loops.append(loop)
    return loops


def _point_in_polygon_2d(px: float, py: float, poly: np.ndarray) -> bool:
    """Test de punto en polígono 2D por rayo `+X`."""
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = float(poly[i, 0]), float(poly[i, 1])
        x2, y2 = float(poly[(i + 1) % n, 0]), float(poly[(i + 1) % n, 1])
        if (y1 > py) != (y2 > py):
            x_int = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_int:
                inside = not inside
    return inside


def _bridge_hole_into_outer(
    outer_ids: list[int],
    outer_pts: np.ndarray,
    hole_ids: list[int],
    hole_pts: np.ndarray,
) -> tuple[list[int], np.ndarray]:
    """Conecta un hueco (CW) dentro de un contorno exterior (CCW) por puente visible."""
    # Vértice más a la derecha del hueco (garantiza visibilidad hacia +X).
    hm_idx = int(np.argmax(hole_pts[:, 0]))
    mx, my = float(hole_pts[hm_idx, 0]), float(hole_pts[hm_idx, 1])

    best_x = float("inf")
    best_edge = -1
    best_ix = mx
    n_out = len(outer_pts)
    for i in range(n_out):
        j = (i + 1) % n_out
        ax, ay = float(outer_pts[i, 0]), float(outer_pts[i, 1])
        bx, by = float(outer_pts[j, 0]), float(outer_pts[j, 1])
        if (ay <= my <= by) or (by <= my <= ay):
            if abs(by - ay) <= 1e-15:
                continue
            t = (my - ay) / (by - ay)
            ix = ax + t * (bx - ax)
            if ix >= mx - 1e-12 and ix < best_x:
                best_x = ix
                best_edge = i
                best_ix = ix

    if best_edge == -1:
        # Respaldo: vértice exterior más cercano al punto M.
        dists = (outer_pts[:, 0] - mx) ** 2 + (outer_pts[:, 1] - my) ** 2
        attach_idx = int(np.argmin(dists))
    else:
        j = (best_edge + 1) % n_out
        cand = best_edge if outer_pts[best_edge, 0] >= outer_pts[j, 0] else j
        px, py = float(outer_pts[cand, 0]), float(outer_pts[cand, 1])
        # Comprobar si hay vértices cóncavos del exterior dentro del triángulo (M, I, P).
        tri_min_x = min(mx, best_ix, px) - 1e-12
        tri_max_x = max(mx, best_ix, px) + 1e-12
        tri_min_y = min(my, py) - 1e-12
        tri_max_y = max(my, py) + 1e-12
        best_angle = float("inf")
        best_dist = float("inf")
        attach_idx = cand

        def _sign(x0: float, y0: float, x1: float, y1: float, x2: float, y2: float) -> float:
            return (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)

        for k in range(n_out):
            if k == cand:
                continue
            qx, qy = float(outer_pts[k, 0]), float(outer_pts[k, 1])
            if qx < tri_min_x or qx > tri_max_x or qy < tri_min_y or qy > tri_max_y:
                continue
            s1 = _sign(mx, my, best_ix, my, qx, qy)
            s2 = _sign(best_ix, my, px, py, qx, qy)
            s3 = _sign(px, py, mx, my, qx, qy)
            has_neg = (s1 < -1e-12) or (s2 < -1e-12) or (s3 < -1e-12)
            has_pos = (s1 > 1e-12) or (s2 > 1e-12) or (s3 > 1e-12)
            if not (has_neg and has_pos):
                ang = abs(math.atan2(qy - my, qx - mx))
                dist = (qx - mx) ** 2 + (qy - my) ** 2
                if ang < best_angle - 1e-12 or (
                    abs(ang - best_angle) <= 1e-12 and dist < best_dist
                ):
                    best_angle = ang
                    best_dist = dist
                    attach_idx = k

    # Reconstruir polígono único: exterior[0..attach], hueco[hm..hm], exterior[attach..n]
    rot_hole_ids = hole_ids[hm_idx:] + hole_ids[:hm_idx] + [hole_ids[hm_idx]]
    rot_hole_pts = np.vstack([hole_pts[hm_idx:], hole_pts[:hm_idx], hole_pts[hm_idx : hm_idx + 1]])
    new_ids = (
        outer_ids[: attach_idx + 1]
        + rot_hole_ids
        + [outer_ids[attach_idx]]
        + outer_ids[attach_idx + 1 :]
    )
    new_pts = np.vstack(
        [
            outer_pts[: attach_idx + 1],
            rot_hole_pts,
            outer_pts[attach_idx : attach_idx + 1],
            outer_pts[attach_idx + 1 :],
        ]
    )
    return new_ids, new_pts


def _triangulate_loops_with_holes(
    loops: list[list[int]],
    pos_list: list[np.ndarray],
    orig: np.ndarray,
    u_axis: np.ndarray,
    v_axis: np.ndarray,
) -> list[tuple[int, int, int]]:
    """Triangula contornos 2D en el plano de corte respetando huecos anidados."""
    loop_pts: list[np.ndarray] = []
    areas: list[float] = []
    for loop in loops:
        pts_2d = np.array(
            [
                [
                    float(np.dot(pos_list[idx] - orig, u_axis)),
                    float(np.dot(pos_list[idx] - orig, v_axis)),
                ]
                for idx in loop
            ],
            dtype=np.float64,
        )
        loop_pts.append(pts_2d)
        areas.append(signed_area_2d(pts_2d))

    outers = [i for i, a in enumerate(areas) if a > 1e-12]
    holes = [i for i, a in enumerate(areas) if a < -1e-12]
    outer_holes: dict[int, list[int]] = {oi: [] for oi in outers}

    for hi in holes:
        hx, hy = float(loop_pts[hi][0, 0]), float(loop_pts[hi][0, 1])
        best_outer = -1
        best_area = float("inf")
        for oi in outers:
            if _point_in_polygon_2d(hx, hy, loop_pts[oi]) and areas[oi] < best_area:
                best_area = areas[oi]
                best_outer = oi
        if best_outer != -1:
            outer_holes[best_outer].append(hi)

    result_tris: list[tuple[int, int, int]] = []
    for oi in outers:
        cur_ids = list(loops[oi])
        cur_pts = loop_pts[oi]
        attached = outer_holes[oi]
        if attached:
            # Procesar huecos de derecha a izquierda para evitar cruces de puentes.
            attached.sort(key=lambda hi: float(loop_pts[hi][:, 0].max()), reverse=True)
            for hi in attached:
                cur_ids, cur_pts = _bridge_hole_into_outer(
                    cur_ids, cur_pts, loops[hi], loop_pts[hi]
                )
        # Cuando hay puentes, los vértices del puente son coincidentes (aristas tocándose).
        tris_2d = ear_clip_2d(cur_pts, check_simple=not attached)
        result_tris.extend(
            (cur_ids[int(t[0])], cur_ids[int(t[1])], cur_ids[int(t[2])]) for t in tris_2d
        )
    return result_tris


def _uv_planar(positions: np.ndarray, normals: np.ndarray, uv_scale: float) -> np.ndarray:
    """Proyección UV planar según el eje dominante de la normal."""
    scale = _positive_float(uv_scale, "uv_scale")
    dominant = np.argmax(np.abs(normals), axis=1)
    u = np.where(dominant == 0, positions[:, 2], positions[:, 0])
    v = np.where(dominant == 1, positions[:, 2], positions[:, 1])
    return np.stack([u, v], axis=1).astype(np.float32) / float(scale)


@dataclass(frozen=True, slots=True)
class Solid:
    """Malla sólida inmutable con material entero por cara."""

    positions: np.ndarray
    faces: np.ndarray
    face_materials: np.ndarray

    def __post_init__(self) -> None:
        raw_pos = np.asarray(self.positions)
        if raw_pos.ndim != 2 or raw_pos.shape[1] != 3:
            raise GeometryError(f"positions debe ser (V, 3), no {raw_pos.shape}")
        if raw_pos.dtype == np.bool_:
            raise GeometryError("positions no admite dtype bool")
        pos64 = raw_pos.astype(np.float64, copy=False)
        if not np.all(np.isfinite(pos64)):
            raise GeometryError("positions contiene valores no finitos (NaN o Inf)")
        pos = np.ascontiguousarray(pos64, dtype=np.float32)
        if not np.all(np.isfinite(pos)):
            raise GeometryError("positions desborda el rango de float32")

        raw_faces = np.asarray(self.faces)
        if raw_faces.ndim != 2 or raw_faces.shape[1] != 3:
            raise GeometryError(f"faces debe ser (T, 3), no {raw_faces.shape}")
        if raw_faces.size > 0:
            if not np.issubdtype(raw_faces.dtype, np.integer) or raw_faces.dtype == np.bool_:
                raise GeometryError(f"faces debe tener dtype entero, no {raw_faces.dtype}")
            if int(raw_faces.min()) < 0 or int(raw_faces.max()) >= len(pos):
                raise GeometryError(
                    f"faces fuera de rango: [{int(raw_faces.min())}, {int(raw_faces.max())}] "
                    f"para {len(pos)} vértices"
                )
        faces = np.ascontiguousarray(raw_faces, dtype=np.uint32)

        raw_mats = np.asarray(self.face_materials)
        if raw_mats.ndim != 1 or len(raw_mats) != len(faces):
            raise GeometryError(
                f"face_materials debe tener longitud {len(faces)}, no {raw_mats.shape}"
            )
        if raw_mats.size > 0:
            if not np.issubdtype(raw_mats.dtype, np.integer) or raw_mats.dtype == np.bool_:
                raise GeometryError(f"face_materials debe tener dtype entero, no {raw_mats.dtype}")
            if int(raw_mats.min()) < -2_147_483_648 or int(raw_mats.max()) > 2_147_483_647:
                raise GeometryError("face_materials desborda int32")
        mats = np.ascontiguousarray(raw_mats, dtype=np.int32)

        pos.setflags(write=False)
        faces.setflags(write=False)
        mats.setflags(write=False)
        object.__setattr__(self, "positions", pos)
        object.__setattr__(self, "faces", faces)
        object.__setattr__(self, "face_materials", mats)

    @property
    def triangle_count(self) -> int:
        return len(self.faces)

    # ------------------------------------------------------------ primitivas

    @classmethod
    def empty(cls) -> Solid:
        return cls(
            positions=np.zeros((0, 3), dtype=np.float32),
            faces=np.zeros((0, 3), dtype=np.uint32),
            face_materials=np.zeros((0,), dtype=np.int32),
        )

    @classmethod
    def box(
        cls,
        size: tuple[float, float, float] = (1.0, 1.0, 1.0),
        center: tuple[float, float, float] = (0.0, 0.0, 0.0),
        *,
        material: int = 0,
    ) -> Solid:
        """Caja alineada a los ejes, estanca y centrada en `center`."""
        sx = _positive_float(size[0], "size[0]")
        sy = _positive_float(size[1], "size[1]")
        sz = _positive_float(size[2], "size[2]")
        hx, hy, hz = 0.5 * sx, 0.5 * sy, 0.5 * sz
        cx = _finite_float(center[0], "center[0]")
        cy = _finite_float(center[1], "center[1]")
        cz = _finite_float(center[2], "center[2]")
        pos = np.array(
            [
                [cx - hx, cy - hy, cz - hz],  # 0
                [cx + hx, cy - hy, cz - hz],  # 1
                [cx + hx, cy + hy, cz - hz],  # 2
                [cx - hx, cy + hy, cz - hz],  # 3
                [cx - hx, cy - hy, cz + hz],  # 4
                [cx + hx, cy - hy, cz + hz],  # 5
                [cx + hx, cy + hy, cz + hz],  # 6
                [cx - hx, cy + hy, cz + hz],  # 7
            ],
            dtype=np.float64,
        )
        faces = np.array(
            [
                [0, 2, 1],
                [0, 3, 2],  # -Z
                [4, 5, 6],
                [4, 6, 7],  # +Z
                [0, 4, 7],
                [0, 7, 3],  # -X
                [1, 2, 6],
                [1, 6, 5],  # +X
                [0, 1, 5],
                [0, 5, 4],  # -Y
                [3, 7, 6],
                [3, 6, 2],  # +Y
            ],
            dtype=np.uint32,
        )
        mats = np.full(len(faces), int(material), dtype=np.int32)
        return cls(pos, faces, mats)

    @classmethod
    def ramp(
        cls,
        size: tuple[float, float, float] = (1.0, 1.0, 1.0),
        center: tuple[float, float, float] = (0.0, 0.0, 0.0),
        *,
        material: int = 0,
    ) -> Solid:
        """Cuña triangular (rampa que sube hacia `+Z`)."""
        sx = _positive_float(size[0], "size[0]")
        sy = _positive_float(size[1], "size[1]")
        sz = _positive_float(size[2], "size[2]")
        hx, hy, hz = 0.5 * sx, 0.5 * sy, 0.5 * sz
        cx = _finite_float(center[0], "center[0]")
        cy = _finite_float(center[1], "center[1]")
        cz = _finite_float(center[2], "center[2]")
        pos = np.array(
            [
                [cx - hx, cy - hy, cz - hz],  # 0: baja -X -Z
                [cx + hx, cy - hy, cz - hz],  # 1: baja +X -Z
                [cx + hx, cy - hy, cz + hz],  # 2: baja +X +Z
                [cx - hx, cy - hy, cz + hz],  # 3: baja -X +Z
                [cx - hx, cy + hy, cz + hz],  # 4: alta -X +Z
                [cx + hx, cy + hy, cz + hz],  # 5: alta +X +Z
            ],
            dtype=np.float64,
        )
        faces = np.array(
            [
                [0, 1, 2],
                [0, 2, 3],  # base -Y
                [3, 2, 5],
                [3, 5, 4],  # respaldo +Z
                [0, 4, 5],
                [0, 5, 1],  # plano inclinado
                [0, 3, 4],  # lateral -X
                [1, 5, 2],  # lateral +X
            ],
            dtype=np.uint32,
        )
        mats = np.full(len(faces), int(material), dtype=np.int32)
        return cls(pos, faces, mats)

    @classmethod
    def cylinder(
        cls,
        radius: float = 0.5,
        height: float = 1.0,
        segments: int = 24,
        center: tuple[float, float, float] = (0.0, 0.0, 0.0),
        *,
        material: int = 0,
    ) -> Solid:
        """Cilindro vertical centrado en `center`."""
        r = _positive_float(radius, "radius")
        h = _positive_float(height, "height")
        seg = int(segments)
        if seg < 3:
            raise GeometryError(f"cylinder requiere segments>=3, recibido {segments}")
        cx = _finite_float(center[0], "center[0]")
        cy = _finite_float(center[1], "center[1]")
        cz = _finite_float(center[2], "center[2]")
        hy = 0.5 * h
        verts: list[tuple[float, float, float]] = []
        for i in range(seg):
            ang = 2.0 * math.pi * i / seg
            x = cx + r * math.cos(ang)
            z = cz + r * math.sin(ang)
            verts.append((x, cy - hy, z))
        for i in range(seg):
            ang = 2.0 * math.pi * i / seg
            x = cx + r * math.cos(ang)
            z = cz + r * math.sin(ang)
            verts.append((x, cy + hy, z))
        bottom_c = len(verts)
        verts.append((cx, cy - hy, cz))
        top_c = len(verts)
        verts.append((cx, cy + hy, cz))

        faces: list[tuple[int, int, int]] = []
        for i in range(seg):
            j = (i + 1) % seg
            b0, b1 = i, j
            t0, t1 = seg + i, seg + j
            faces.append((b0, t0, t1))
            faces.append((b0, t1, b1))
            faces.append((bottom_c, b0, b1))
            faces.append((top_c, t1, t0))
        return cls(
            np.asarray(verts, dtype=np.float64),
            np.asarray(faces, dtype=np.uint32),
            np.full(len(faces), int(material), dtype=np.int32),
        )

    @classmethod
    def cone(
        cls,
        radius: float = 0.5,
        height: float = 1.0,
        segments: int = 24,
        center: tuple[float, float, float] = (0.0, 0.0, 0.0),
        *,
        material: int = 0,
    ) -> Solid:
        """Cono vertical centrado en `center` con ápice en `+Y`."""
        r = _positive_float(radius, "radius")
        h = _positive_float(height, "height")
        seg = int(segments)
        if seg < 3:
            raise GeometryError(f"cone requiere segments>=3, recibido {segments}")
        cx = _finite_float(center[0], "center[0]")
        cy = _finite_float(center[1], "center[1]")
        cz = _finite_float(center[2], "center[2]")
        hy = 0.5 * h
        verts: list[tuple[float, float, float]] = []
        for i in range(seg):
            ang = 2.0 * math.pi * i / seg
            verts.append((cx + r * math.cos(ang), cy - hy, cz + r * math.sin(ang)))
        base_c = len(verts)
        verts.append((cx, cy - hy, cz))
        apex = len(verts)
        verts.append((cx, cy + hy, cz))

        faces: list[tuple[int, int, int]] = []
        for i in range(seg):
            j = (i + 1) % seg
            faces.append((i, apex, j))
            faces.append((base_c, i, j))
        return cls(
            np.asarray(verts, dtype=np.float64),
            np.asarray(faces, dtype=np.uint32),
            np.full(len(faces), int(material), dtype=np.int32),
        )

    @classmethod
    def sphere(
        cls,
        radius: float = 0.5,
        rings: int = 12,
        segments: int = 24,
        center: tuple[float, float, float] = (0.0, 0.0, 0.0),
        *,
        material: int = 0,
    ) -> Solid:
        """Esfera UV estanca con polos compartidos (sin duplicados)."""
        r = _positive_float(radius, "radius")
        nr = int(rings)
        ns = int(segments)
        if nr < 2 or ns < 3:
            raise GeometryError(
                f"sphere requiere rings>=2 y segments>=3 (recibido {rings}, {segments})"
            )
        cx = _finite_float(center[0], "center[0]")
        cy = _finite_float(center[1], "center[1]")
        cz = _finite_float(center[2], "center[2]")
        verts: list[tuple[float, float, float]] = [(cx, cy - r, cz)]  # polo sur 0
        for ir in range(1, nr):
            phi = -0.5 * math.pi + math.pi * ir / nr
            cp = math.cos(phi)
            sp = math.sin(phi)
            for iseg in range(ns):
                theta = 2.0 * math.pi * iseg / ns
                verts.append(
                    (cx + r * cp * math.cos(theta), cy + r * sp, cz + r * cp * math.sin(theta))
                )
        north = len(verts)
        verts.append((cx, cy + r, cz))

        faces: list[tuple[int, int, int]] = []
        for iseg in range(ns):
            j = (iseg + 1) % ns
            faces.append((0, 1 + iseg, 1 + j))
        for ir in range(nr - 2):
            r0 = 1 + ir * ns
            r1 = 1 + (ir + 1) * ns
            for iseg in range(ns):
                j = (iseg + 1) % ns
                faces.append((r0 + iseg, r1 + iseg, r1 + j))
                faces.append((r0 + iseg, r1 + j, r0 + j))
        top_ring = 1 + (nr - 2) * ns
        for iseg in range(ns):
            j = (iseg + 1) % ns
            faces.append((top_ring + iseg, north, top_ring + j))

        return cls(
            np.asarray(verts, dtype=np.float64),
            np.asarray(faces, dtype=np.uint32),
            np.full(len(faces), int(material), dtype=np.int32),
        )

    @classmethod
    def extrude(
        cls,
        polygon_2d: np.ndarray,
        height: float,
        *,
        center_y: bool = False,
        material: int = 0,
    ) -> Solid:
        """Extruye un polígono simple 2D `(x, z)` a lo largo del eje Y."""
        h = _positive_float(height, "height")
        pts = np.asarray(polygon_2d, dtype=np.float64)
        if pts.ndim != 2 or pts.shape[1] != 2:
            raise GeometryError(f"polygon_2d debe ser (N, 2), no {pts.shape}")
        if not np.all(np.isfinite(pts)):
            raise GeometryError("polygon_2d contiene valores no finitos (NaN o Inf)")
        if len(pts) > 1 and np.allclose(pts[0], pts[-1], rtol=0.0, atol=1e-12):
            pts = pts[:-1]
        if len(pts) < 3:
            raise GeometryError("extrude requiere un polígono de al menos 3 vértices")
        area = signed_area_2d(pts)
        if abs(area) <= 1e-15:
            raise GeometryError("el polígono de extrude es degenerado")
        if area < 0.0:
            pts = pts[::-1].copy()

        n = len(pts)
        y0 = -0.5 * h if center_y else 0.0
        y1 = 0.5 * h if center_y else h
        verts = np.empty((2 * n, 3), dtype=np.float64)
        verts[:n, 0] = pts[:, 0]
        verts[:n, 1] = y0
        verts[:n, 2] = pts[:, 1]
        verts[n:, 0] = pts[:, 0]
        verts[n:, 1] = y1
        verts[n:, 2] = pts[:, 1]

        cap_tris = ear_clip_2d(pts)
        faces: list[tuple[int, int, int]] = []
        for t in cap_tris:
            a, b, c = int(t[0]), int(t[1]), int(t[2])
            faces.append((a, b, c))
            faces.append((n + a, n + c, n + b))
        for i in range(n):
            j = (i + 1) % n
            faces.append((i, n + i, n + j))
            faces.append((i, n + j, j))

        faces_arr = np.asarray(faces, dtype=np.int64)
        if _signed_volume(verts, faces_arr) < 0.0:
            faces_arr[:, [1, 2]] = faces_arr[:, [2, 1]]
        return cls(
            verts,
            faces_arr.astype(np.uint32),
            np.full(len(faces_arr), int(material), dtype=np.int32),
        )

    @classmethod
    def revolve(
        cls,
        profile_2d: np.ndarray,
        segments: int = 24,
        *,
        material: int = 0,
    ) -> Solid:
        """Revoluciona un perfil `(r, y)` alrededor del eje Y.

        Si el perfil está abierto añade tapas automáticas donde `r > 0`. Si el
        perfil está cerrado (`prof[0] == prof[-1]`) cierra el lazo sin tapas
        para producir un sólido de género 1 (p. ej. un toro o tubo estanco).
        """
        seg = int(segments)
        if seg < 3:
            raise GeometryError(f"segments de revolve debe ser >= 3, no {segments}")
        prof = np.asarray(profile_2d, dtype=np.float64)
        if prof.ndim != 2 or prof.shape[1] != 2 or len(prof) < 2:
            raise GeometryError(f"profile_2d debe ser (N>=2, 2), no {prof.shape}")
        if not np.all(np.isfinite(prof)):
            raise GeometryError("profile_2d contiene valores no finitos (NaN o Inf)")
        if float(prof[:, 0].min()) < -1e-9:
            raise GeometryError("profile_2d no admite radios negativos")

        is_closed = len(prof) >= 3 and bool(np.allclose(prof[0], prof[-1], rtol=0.0, atol=1e-9))
        work_prof = prof[:-1] if is_closed else prof
        if is_closed and len(work_prof) < 3:
            raise GeometryError("un perfil cerrado de revolve requiere al menos 3 puntos distintos")

        verts: list[tuple[float, float, float]] = []
        ring_verts: list[list[int]] = []
        for r_raw, y_raw in work_prof:
            r = max(0.0, float(r_raw))
            y = float(y_raw)
            if r <= 1e-9:
                idx = len(verts)
                verts.append((0.0, y, 0.0))
                ring_verts.append([idx])
            else:
                ring: list[int] = []
                for s in range(seg):
                    ang = 2.0 * math.pi * s / seg
                    ring.append(len(verts))
                    verts.append((r * math.cos(ang), y, r * math.sin(ang)))
                ring_verts.append(ring)

        faces: list[tuple[int, int, int]] = []
        # Solo añadir tapas si el perfil es abierto.
        if not is_closed and len(ring_verts[0]) > 1:
            c0 = len(verts)
            verts.append((0.0, float(work_prof[0, 1]), 0.0))
            r0 = ring_verts[0]
            for s in range(seg):
                t = (s + 1) % seg
                faces.append((c0, r0[s], r0[t]))

        pair_count = len(ring_verts) if is_closed else len(ring_verts) - 1
        for i in range(pair_count):
            ra = ring_verts[i]
            rb = ring_verts[(i + 1) % len(ring_verts)]
            if len(ra) == 1 and len(rb) == 1:
                continue
            if len(ra) == 1:
                pole = ra[0]
                for s in range(seg):
                    t = (s + 1) % seg
                    faces.append((pole, rb[s], rb[t]))
            elif len(rb) == 1:
                pole = rb[0]
                for s in range(seg):
                    t = (s + 1) % seg
                    faces.append((ra[s], pole, ra[t]))
            else:
                for s in range(seg):
                    t = (s + 1) % seg
                    faces.append((ra[s], rb[s], rb[t]))
                    faces.append((ra[s], rb[t], ra[t]))

        if not is_closed and len(ring_verts[-1]) > 1:
            c1 = len(verts)
            verts.append((0.0, float(work_prof[-1, 1]), 0.0))
            rl = ring_verts[-1]
            for s in range(seg):
                t = (s + 1) % seg
                faces.append((c1, rl[t], rl[s]))

        if not faces:
            raise GeometryError("profile_2d degenerado: no generó ningún triángulo")
        verts_arr = np.asarray(verts, dtype=np.float64)
        faces_arr = np.asarray(faces, dtype=np.int64)
        if _signed_volume(verts_arr, faces_arr) < 0.0:
            faces_arr[:, [1, 2]] = faces_arr[:, [2, 1]]
        return cls(
            verts_arr,
            faces_arr.astype(np.uint32),
            np.full(len(faces_arr), int(material), dtype=np.int32),
        )

    # ------------------------------------------------------- transformaciones

    def translate(self, dx: float, dy: float, dz: float) -> Solid:
        offset = np.array(
            [
                _finite_float(dx, "dx"),
                _finite_float(dy, "dy"),
                _finite_float(dz, "dz"),
            ],
            dtype=np.float64,
        )
        return Solid(
            self.positions.astype(np.float64) + offset,
            self.faces.copy(),
            self.face_materials.copy(),
        )

    def rotate_x(self, rad: float) -> Solid:
        return self.rotate(rad, 0.0, 0.0)

    def rotate_y(self, rad: float) -> Solid:
        return self.rotate(0.0, rad, 0.0)

    def rotate_z(self, rad: float) -> Solid:
        return self.rotate(0.0, 0.0, rad)

    def rotate(self, rx: float, ry: float, rz: float) -> Solid:
        rot = _rotation_matrix(
            _finite_float(rx, "rx", allow_overflow=True),
            _finite_float(ry, "ry", allow_overflow=True),
            _finite_float(rz, "rz", allow_overflow=True),
        )
        pos = self.positions.astype(np.float64) @ rot.T
        return Solid(pos, self.faces.copy(), self.face_materials.copy())

    def scale(
        self,
        sx: float,
        sy: float | None = None,
        sz: float | None = None,
    ) -> Solid:
        fx = _nonzero_float(sx, "sx")
        fy = fx if sy is None else _nonzero_float(sy, "sy")
        fz = fx if sz is None else _nonzero_float(sz, "sz")
        factors = np.array([fx, fy, fz], dtype=np.float64)
        pos = self.positions.astype(np.float64) * factors
        faces = self.faces.copy()
        if fx * fy * fz < 0.0:
            faces = faces[:, [0, 2, 1]].copy()
        return Solid(pos, faces, self.face_materials.copy())

    def mirror(self, axis: str) -> Solid:
        key = axis.lower()
        if key == "x":
            return self.scale(-1.0, 1.0, 1.0)
        if key == "y":
            return self.scale(1.0, -1.0, 1.0)
        if key == "z":
            return self.scale(1.0, 1.0, -1.0)
        raise GeometryError(f"axis debe ser 'x', 'y' o 'z', no {axis!r}")

    def with_material(self, material: int) -> Solid:
        return Solid(
            self.positions.copy(),
            self.faces.copy(),
            np.full(len(self.faces), int(material), dtype=np.int32),
        )

    @classmethod
    def merge(cls, *solids: Solid) -> Solid:
        non_empty = [s for s in solids if len(s.faces) > 0]
        if not non_empty:
            return cls.empty()
        pos_blocks: list[np.ndarray] = []
        face_blocks: list[np.ndarray] = []
        mat_blocks: list[np.ndarray] = []
        offset = 0
        for s in non_empty:
            pos_blocks.append(s.positions)
            face_blocks.append(s.faces + np.uint32(offset))
            mat_blocks.append(s.face_materials)
            offset += len(s.positions)
        return cls(
            np.concatenate(pos_blocks),
            np.concatenate(face_blocks),
            np.concatenate(mat_blocks),
        )

    def union(self, other: Solid) -> Solid:
        """Combina dos sólidos en una única escena sólida."""
        return Solid.merge(self, other)

    def array(self, count: int, offset: tuple[float, float, float]) -> Solid:
        """Repite el sólido `count` veces con desplazamiento constante."""
        n = int(count)
        if n < 1:
            raise GeometryError(f"count de array debe ser >= 1, no {count}")
        dx = _finite_float(offset[0], "offset[0]")
        dy = _finite_float(offset[1], "offset[1]")
        dz = _finite_float(offset[2], "offset[2]")
        return Solid.merge(*(self.translate(i * dx, i * dy, i * dz) for i in range(n)))

    def radial_array(self, count: int, radius: float = 0.0, axis: str = "y") -> Solid:
        """Repite el sólido `count` veces alrededor de un eje."""
        n = int(count)
        if n < 1:
            raise GeometryError(f"count de radial_array debe ser >= 1, no {count}")
        r = _finite_float(radius, "radius")
        key = axis.lower()
        if key not in ("x", "y", "z"):
            raise GeometryError(f"axis debe ser 'x', 'y' o 'z', no {axis!r}")
        copies: list[Solid] = []
        for i in range(n):
            ang = 2.0 * math.pi * i / n
            if key == "y":
                c = self.translate(r, 0.0, 0.0).rotate_y(ang)
            elif key == "x":
                c = self.translate(0.0, r, 0.0).rotate_x(ang)
            else:
                c = self.translate(r, 0.0, 0.0).rotate_z(ang)
            copies.append(c)
        return Solid.merge(*copies)

    # ------------------------------------------------------------ corte plano

    def slice_plane(
        self,
        origin: tuple[float, float, float],
        normal: tuple[float, float, float],
        *,
        cap: bool = True,
        cap_material: int | None = None,
    ) -> Solid:
        """Corta el sólido conservando el semiespacio `dot(p - origin, normal) <= 0`."""
        orig = np.array(
            [
                _finite_float(origin[0], "origin[0]"),
                _finite_float(origin[1], "origin[1]"),
                _finite_float(origin[2], "origin[2]"),
            ],
            dtype=np.float64,
        )
        n_raw = np.array(
            [
                _finite_float(normal[0], "normal[0]", allow_overflow=True),
                _finite_float(normal[1], "normal[1]", allow_overflow=True),
                _finite_float(normal[2], "normal[2]", allow_overflow=True),
            ],
            dtype=np.float64,
        )
        norm = float(np.linalg.norm(n_raw))
        if not math.isfinite(norm) or norm <= 1e-12:
            raise GeometryError("normal de slice_plane nula o no finita")
        unit_n = n_raw / norm
        if len(self.faces) == 0:
            return Solid.empty()

        welded_pos, old_to_new = _weld_index_map(
            self.positions.astype(np.float64), DEFAULT_WELD_EPS
        )
        pos_list: list[np.ndarray] = [welded_pos[i].copy() for i in range(len(welded_pos))]
        eps_w = DEFAULT_WELD_EPS
        eps_w2 = eps_w * eps_w
        buckets: dict[tuple[int, int, int], list[int]] = {}
        neighbors = tuple(
            (dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
        )

        def _cell_key(p: np.ndarray) -> tuple[int, int, int]:
            return (
                math.floor(float(p[0]) / eps_w),
                math.floor(float(p[1]) / eps_w),
                math.floor(float(p[2]) / eps_w),
            )

        for i, p in enumerate(pos_list):
            buckets.setdefault(_cell_key(p), []).append(i)

        def _get_or_add(p: np.ndarray) -> int:
            px, py, pz = float(p[0]), float(p[1]), float(p[2])
            cx, cy, cz = _cell_key(p)
            best_id = -1
            for dx, dy, dz in neighbors:
                bucket = buckets.get((cx + dx, cy + dy, cz + dz))
                if bucket is None:
                    continue
                for cand in bucket:
                    cp = pos_list[cand]
                    ddx = px - float(cp[0])
                    ddy = py - float(cp[1])
                    ddz = pz - float(cp[2])
                    if ddx * ddx + ddy * ddy + ddz * ddz <= eps_w2 and (
                        best_id == -1 or cand < best_id
                    ):
                        best_id = cand
            if best_id == -1:
                best_id = len(pos_list)
                pos_list.append(p.copy())
                buckets.setdefault((cx, cy, cz), []).append(best_id)
            return best_id

        def _intersect(ia: int, ib: int, da: float, db: float) -> int:
            t = da / (da - db)
            p = pos_list[ia] + t * (pos_list[ib] - pos_list[ia])
            p = p - float(np.dot(p - orig, unit_n)) * unit_n
            return _get_or_add(p)

        eps = 1e-6
        out_faces: list[tuple[int, int, int]] = []
        out_mats: list[int] = []
        has_interior_volume = False

        remapped = old_to_new[self.faces]
        for fi in range(len(remapped)):
            tri = [int(remapped[fi, 0]), int(remapped[fi, 1]), int(remapped[fi, 2])]
            mat = int(self.face_materials[fi])
            dists = [float(np.dot(pos_list[idx] - orig, unit_n)) for idx in tri]

            # Triángulos totalmente sobre el plano de corte: conservar si miran +unit_n,
            # descartar si miran -unit_n (cuando el sólido queda al otro lado).
            if max(abs(d) for d in dists) <= eps:
                n_tri = np.cross(
                    pos_list[tri[1]] - pos_list[tri[0]],
                    pos_list[tri[2]] - pos_list[tri[0]],
                )
                if float(np.dot(n_tri, unit_n)) > 0.0:
                    out_faces.append((tri[0], tri[1], tri[2]))
                    out_mats.append(mat)
                continue

            # Recorte tipo Sutherland–Hodgman contra un solo plano.
            poly: list[int] = []
            for k in range(3):
                ia, ib = tri[k], tri[(k + 1) % 3]
                da, db = dists[k], dists[(k + 1) % 3]
                in_a = da <= eps
                in_b = db <= eps
                if in_a and in_b:
                    poly.append(ib)
                elif in_a and not in_b:
                    if abs(da) > eps:
                        poly.append(_intersect(ia, ib, da, db))
                elif not in_a and in_b:
                    if abs(db) > eps:
                        poly.append(_intersect(ia, ib, da, db))
                    poly.append(ib)

            clean: list[int] = []
            for idx in poly:
                if not clean or clean[-1] != idx:
                    clean.append(idx)
            if len(clean) >= 2 and clean[0] == clean[-1]:
                clean.pop()
            if len(clean) < 3:
                continue

            if min(dists) < -eps:
                has_interior_volume = True

            for k in range(1, len(clean) - 1):
                ia, ib, ic = clean[0], clean[k], clean[k + 1]
                if ia == ib or ib == ic or ic == ia:
                    continue
                area = 0.5 * float(
                    np.linalg.norm(
                        np.cross(pos_list[ib] - pos_list[ia], pos_list[ic] - pos_list[ia])
                    )
                )
                if area <= 1e-12:
                    continue
                out_faces.append((ia, ib, ic))
                out_mats.append(mat)

        # Si solo quedaron caras coplanares sin nada por debajo del plano, no emitir lámina plana.
        if not out_faces or not has_interior_volume:
            return Solid.empty()

        if cap:
            directed: Counter[tuple[int, int]] = Counter()
            for a, b, c in out_faces:
                directed[(a, b)] += 1
                directed[(b, c)] += 1
                directed[(c, a)] += 1
            cap_edges: list[tuple[int, int]] = []
            for u, v in sorted(directed):
                net = directed[(u, v)] - directed.get((v, u), 0)
                if net > 0:
                    du = abs(float(np.dot(pos_list[u] - orig, unit_n)))
                    dv = abs(float(np.dot(pos_list[v] - orig, unit_n)))
                    if du <= 1e-4 and dv <= 1e-4:
                        cap_edges.extend([(v, u)] * net)

            loops = _chain_plane_loops(cap_edges)
            if loops:
                u_axis, v_axis = _orthonormal_basis(unit_n)
                if cap_material is not None:
                    c_mat = int(cap_material)
                else:
                    c_mat = Counter(out_mats).most_common(1)[0][0]
                cap_tris = _triangulate_loops_with_holes(loops, pos_list, orig, u_axis, v_axis)
                for ia, ib, ic in cap_tris:
                    n_tri = np.cross(
                        pos_list[ib] - pos_list[ia],
                        pos_list[ic] - pos_list[ia],
                    )
                    if float(np.dot(n_tri, unit_n)) < 0.0:
                        ib, ic = ic, ib
                    out_faces.append((ia, ib, ic))
                    out_mats.append(c_mat)

        pos_arr = np.asarray(pos_list, dtype=np.float64)
        used_map: dict[int, int] = {}
        new_pos: list[np.ndarray] = []
        new_faces: list[tuple[int, int, int]] = []
        for a, b, c in out_faces:
            row: list[int] = []
            for idx in (a, b, c):
                mapped = used_map.get(idx)
                if mapped is None:
                    mapped = len(new_pos)
                    used_map[idx] = mapped
                    new_pos.append(pos_arr[idx])
                row.append(mapped)
            new_faces.append((row[0], row[1], row[2]))

        return Solid(
            np.asarray(new_pos, dtype=np.float64),
            np.asarray(new_faces, dtype=np.uint32),
            np.asarray(out_mats, dtype=np.int32),
        )

    # ------------------------------------------------- selectores semánticos

    def _face_centroids_normals(self) -> tuple[np.ndarray, np.ndarray]:
        if len(self.faces) == 0:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.float64)
        pos = self.positions.astype(np.float64)
        v0 = pos[self.faces[:, 0]]
        v1 = pos[self.faces[:, 1]]
        v2 = pos[self.faces[:, 2]]
        centroids = (v0 + v1 + v2) / 3.0
        cross = np.cross(v1 - v0, v2 - v0)
        norms = np.linalg.norm(cross, axis=1, keepdims=True)
        normals = np.divide(cross, norms, out=np.zeros_like(cross), where=norms > 0.0)
        return centroids, normals

    def select_faces(
        self,
        selector: str | Callable[[np.ndarray, np.ndarray], np.ndarray],
    ) -> np.ndarray:
        """Devuelve una máscara booleana `(T,)` para un selector semántico."""
        centroids, normals = self._face_centroids_normals()
        if callable(selector):
            mask = np.asarray(selector(centroids, normals), dtype=bool)
            if mask.shape != (len(self.faces),):
                raise GeometryError(
                    f"el selector callable debe devolver forma ({len(self.faces)},), "
                    f"no {mask.shape}"
                )
            return mask
        key = selector.lower()
        if key == "all":
            return np.ones(len(self.faces), dtype=bool)
        if key == "top":
            return normals[:, 1] > 0.7
        if key == "bottom":
            return normals[:, 1] < -0.7
        if key == "north":
            return normals[:, 2] < -0.7
        if key == "south":
            return normals[:, 2] > 0.7
        if key == "east":
            return normals[:, 0] > 0.7
        if key == "west":
            return normals[:, 0] < -0.7
        if key == "side":
            return np.abs(normals[:, 1]) <= 0.7
        raise GeometryError(f"selector desconocido {selector!r}; válidos: {_FACE_SELECTORS}")

    def paint(
        self,
        selector: str | Callable[[np.ndarray, np.ndarray], np.ndarray],
        material: int,
    ) -> Solid:
        """Asigna `material` a las caras que cumplan `selector`."""
        mask = self.select_faces(selector)
        mats = self.face_materials.copy()
        mats[mask] = int(material)
        return Solid(self.positions.copy(), self.faces.copy(), mats)

    # ------------------------------------------ auditoría / simplificación

    def inspect(
        self,
        *,
        weld_eps: float = DEFAULT_WELD_EPS,
    ) -> TopologyReport:
        return inspect_topology(self.positions, self.faces, weld_eps=weld_eps)

    def repair(
        self,
        *,
        weld_eps: float = DEFAULT_WELD_EPS,
        orient_outward: bool = True,
    ) -> tuple[Solid, RepairReport]:
        verts, faces, source_ids, report = _repair_mesh_with_source(
            self.positions,
            self.faces,
            weld_eps=weld_eps,
            orient_outward=orient_outward,
        )
        mats = (
            self.face_materials[source_ids].copy()
            if len(source_ids) > 0
            else np.zeros((0,), dtype=np.int32)
        )
        return Solid(verts, faces, mats), report

    def simplify_coplanar(
        self,
        *,
        normal_tol: float = DEFAULT_NORMAL_TOL,
        plane_tol: float = DEFAULT_PLANE_TOL,
        weld_eps: float = DEFAULT_WELD_EPS,
    ) -> Solid:
        """Simplifica parches coplanares preservando materiales y sin *T-junctions*."""
        if len(self.faces) == 0:
            return Solid.empty()
        v_s, f_s, m_s = _simplify_coplanar_with_groups(
            self.positions,
            self.faces,
            groups=self.face_materials,
            normal_tol=normal_tol,
            plane_tol=plane_tol,
            weld_eps=weld_eps,
        )
        return Solid(v_s, f_s, m_s)

    # ------------------------------------------------ integración con Motor

    def to_mesh_asset(self, *, smooth: bool = False, uv_scale: float = 1.0) -> MeshAsset:
        """Convierte el sólido en `MeshAsset` con submallas agrupadas por material."""
        scale = _positive_float(uv_scale, "uv_scale")
        if len(self.faces) == 0:
            return MeshAsset(
                np.zeros((0, 8), dtype=np.float32),
                np.zeros((0,), dtype=np.uint32),
                (),
            )

        vertex_blocks: list[np.ndarray] = []
        index_blocks: list[np.ndarray] = []
        submeshes: list[tuple[int, int, int]] = []
        vertex_base = 0
        index_base = 0

        pos64 = self.positions.astype(np.float64)
        for mat_id in np.unique(self.face_materials):
            sub_faces = self.faces[self.face_materials == mat_id]
            if not smooth:
                flat_idx = sub_faces.reshape(-1)
                verts_pos = pos64[flat_idx].astype(np.float32)
                e1 = pos64[sub_faces[:, 1]] - pos64[sub_faces[:, 0]]
                e2 = pos64[sub_faces[:, 2]] - pos64[sub_faces[:, 0]]
                c = np.cross(e1, e2)
                ln = np.linalg.norm(c, axis=1, keepdims=True)
                fn = np.divide(c, ln, out=np.zeros_like(c), where=ln > 0.0)
                verts_nrm = np.repeat(fn, 3, axis=0).astype(np.float32)
                verts_uv = _uv_planar(verts_pos, verts_nrm, scale)
                block = np.concatenate([verts_pos, verts_nrm, verts_uv], axis=1)
                local_idx = np.arange(len(verts_pos), dtype=np.uint32)
            else:
                used = np.unique(sub_faces)
                remap = np.empty(len(pos64), dtype=np.uint32)
                remap[used] = np.arange(len(used), dtype=np.uint32)
                local_faces = remap[sub_faces]
                verts_pos = pos64[used].astype(np.float32)
                e1 = pos64[sub_faces[:, 1]] - pos64[sub_faces[:, 0]]
                e2 = pos64[sub_faces[:, 2]] - pos64[sub_faces[:, 0]]
                fn_weighted = np.cross(e1, e2)
                acc = np.zeros((len(used), 3), dtype=np.float64)
                np.add.at(acc, local_faces[:, 0], fn_weighted)
                np.add.at(acc, local_faces[:, 1], fn_weighted)
                np.add.at(acc, local_faces[:, 2], fn_weighted)
                ln = np.linalg.norm(acc, axis=1, keepdims=True)
                verts_nrm = np.divide(acc, ln, out=np.zeros_like(acc), where=ln > 0.0).astype(
                    np.float32
                )
                verts_uv = _uv_planar(verts_pos, verts_nrm, scale)
                block = np.concatenate([verts_pos, verts_nrm, verts_uv], axis=1)
                local_idx = local_faces.reshape(-1)

            vertex_blocks.append(block)
            index_blocks.append(local_idx + np.uint32(vertex_base))
            submeshes.append((index_base, len(local_idx), int(mat_id)))
            vertex_base += len(block)
            index_base += len(local_idx)

        return MeshAsset(
            np.ascontiguousarray(np.concatenate(vertex_blocks), dtype=np.float32),
            np.ascontiguousarray(np.concatenate(index_blocks), dtype=np.uint32),
            tuple(submeshes),
        )

    def to_collision_mesh(self, *, simplify: bool = True) -> CollisionMesh:
        """Exporta el sólido a `engine.collision.CollisionMesh`."""
        target = self.simplify_coplanar() if simplify else self
        return CollisionMesh(target.positions, target.faces)

    def to_glb(
        self,
        *,
        materials=(),
        name: str = "solid",
        smooth: bool = False,
        uv_scale: float = 1.0,
        include_report: bool = True,
        extras: dict | None = None,
    ) -> bytes:
        """Serializa el sólido a `.glb` válido glTF 2.0 usando `export_scene_glb`."""
        if len(self.faces) == 0:
            raise GeometryError("no se puede exportar a .glb un sólido vacío")
        mats_tuple = tuple(materials)
        used_mats = np.unique(self.face_materials)
        if mats_tuple:
            bad = [int(m) for m in used_mats if int(m) < 0 or int(m) >= len(mats_tuple)]
            if bad:
                raise GeometryError(
                    f"material(es) fuera de rango {bad} para {len(mats_tuple)} material(es)"
                )

        mesh = self.to_mesh_asset(smooth=smooth, uv_scale=uv_scale)
        if not mats_tuple:
            # Sin paleta declarada, emitir submallas con material -1 (glTF 2.0 válido).
            mesh = MeshAsset(
                mesh.vertices,
                mesh.indices,
                tuple((first, count, -1) for first, count, _m in mesh.submeshes),
            )
        node_extras = dict(extras) if extras is not None else {}
        if include_report:
            node_extras["motor_geometry"] = self.inspect().to_dict()
        entry = SceneEntry(mesh=mesh, name=name, extras=node_extras or None)
        return export_scene_glb([entry], materials=mats_tuple)
