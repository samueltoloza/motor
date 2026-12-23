"""Tests de topología, reparación y simplificación coplanar (`G1`–`G3`)."""

import numpy as np
import pytest

from engine.geometry import (
    GeometryError,
    Solid,
    ear_clip_2d,
    inspect_topology,
    repair_mesh,
    simplify_coplanar,
    weld_vertices,
)


def _subdivided_plane(n: int, *, z_offset: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Rejilla `n × n` quads (2n² triángulos) en el plano XY."""
    verts = [(ix / n, iy / n, z_offset) for iy in range(n + 1) for ix in range(n + 1)]
    faces = []
    stride = n + 1
    for iy in range(n):
        for ix in range(n):
            a = iy * stride + ix
            b = a + 1
            c = a + stride + 1
            d = a + stride
            faces.append((a, b, c))
            faces.append((a, c, d))
    return np.asarray(verts, dtype=np.float32), np.asarray(faces, dtype=np.uint32)


def _subdivided_cube(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Cubo unitario con cada una de sus 6 caras subdividida en `n × n` quads."""
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    axes = (
        ((1, 0, 0), (0, 1, 0), (0, 0, 1)),  # +Z
        ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),  # -Z
        ((0, 0, -1), (0, 1, 0), (1, 0, 0)),  # +X
        ((0, 0, 1), (0, 1, 0), (-1, 0, 0)),  # -X
        ((1, 0, 0), (0, 0, -1), (0, 1, 0)),  # +Y
        ((1, 0, 0), (0, 0, 1), (0, -1, 0)),  # -Y
    )
    for u, v, w in axes:
        u_a = np.asarray(u, dtype=np.float64)
        v_a = np.asarray(v, dtype=np.float64)
        w_a = np.asarray(w, dtype=np.float64)
        base = len(verts)
        for iy in range(n + 1):
            for ix in range(n + 1):
                s = ix / n - 0.5
                t = iy / n - 0.5
                p = s * u_a + t * v_a + 0.5 * w_a
                verts.append((float(p[0]), float(p[1]), float(p[2])))
        stride = n + 1
        for iy in range(n):
            for ix in range(n):
                a = base + iy * stride + ix
                b = a + 1
                c = a + stride + 1
                d = a + stride
                faces.append((a, b, c))
                faces.append((a, c, d))
    return np.asarray(verts, dtype=np.float32), np.asarray(faces, dtype=np.uint32)


class TestG1Topology:
    def test_cubo_con_normales_duras_es_estanco(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))
        mesh = cube.to_mesh_asset(smooth=False)
        report = inspect_topology(mesh.vertices, mesh.indices)

        assert report.vertex_count == 36
        assert report.welded_vertex_count == 8
        assert report.duplicate_vertices == 28
        assert report.triangle_count == 12
        assert report.degenerate_count == 0
        assert report.boundary_edges == 0
        assert report.non_manifold_edges == 0
        assert report.winding_conflicts == 0
        assert report.connected_components == 1
        assert report.euler_characteristic == 2
        assert report.is_manifold
        assert report.is_watertight
        assert report.signed_volume == pytest.approx(1.0, abs=1e-5)

    def test_sabotajes_topologicos(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))

        # 1. Cara faltante -> borde abierto.
        open_rep = inspect_topology(cube.positions, cube.faces[:-1])
        assert open_rep.boundary_edges == 3
        assert not open_rep.is_watertight
        assert open_rep.is_manifold

        # 2. Una cara invertida -> conflictos de winding.
        flipped = cube.faces.copy()
        flipped[0, 1], flipped[0, 2] = flipped[0, 2], flipped[0, 1]
        wind_rep = inspect_topology(cube.positions, flipped)
        assert wind_rep.winding_conflicts == 3
        assert not wind_rep.is_manifold
        assert not wind_rep.is_watertight

        # 3. Aleta extra compartiendo arista -> no-manifold.
        pos_nm = np.vstack([cube.positions, np.array([[0.0, 0.0, 2.0]], dtype=np.float32)])
        faces_nm = np.vstack([cube.faces, np.array([[0, 1, 8]], dtype=np.uint32)])
        nm_rep = inspect_topology(pos_nm, faces_nm)
        assert nm_rep.non_manifold_edges == 1
        assert not nm_rep.is_manifold
        assert not nm_rep.is_watertight

        # 4. Todo invertido -> volumen negativo.
        inv_faces = cube.faces[:, [0, 2, 1]]
        inv_rep = inspect_topology(cube.positions, inv_faces)
        assert inv_rep.is_watertight
        assert inv_rep.signed_volume == pytest.approx(-1.0, abs=1e-5)

    def test_malla_vacia_y_degenerados(self) -> None:
        empty_rep = inspect_topology(np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3)))
        assert empty_rep.triangle_count == 0
        assert not empty_rep.is_manifold
        assert not empty_rep.is_watertight

        pos = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [0, 1, 0]], dtype=np.float32)
        faces = np.array([[0, 1, 2], [0, 1, 3], [1, 1, 3]], dtype=np.uint32)
        rep = inspect_topology(pos, faces)
        assert rep.degenerate_count == 2
        assert rep.triangle_count == 1

    def test_entradas_invalidas(self) -> None:
        with pytest.raises(GeometryError):
            inspect_topology(np.array([[0.0, 1.0]]), np.zeros((0, 3)))
        with pytest.raises(GeometryError):
            inspect_topology(np.array([[0.0, 0.0, 0.0]]), np.array([[0, 0, 5]]))
        with pytest.raises(GeometryError):
            inspect_topology(np.array([[0.0, 0.0, np.nan]]), np.zeros((0, 3)))


class TestG2Repair:
    def test_repair_recupera_cubo_roto(self) -> None:
        cube = Solid.box((2.0, 3.0, 4.0))
        # Duplicamos vértices (sopa suelta), invertimos todo y dos caras extra,
        # añadimos un triángulo duplicado y uno degenerado.
        loose_pos = cube.positions[cube.faces.reshape(-1)].copy()
        loose_faces = np.arange(len(loose_pos), dtype=np.uint32).reshape(-1, 3)
        loose_faces = loose_faces[:, [0, 2, 1]]  # todo invertido
        loose_faces[0, 1], loose_faces[0, 2] = loose_faces[0, 2], loose_faces[0, 1]
        loose_faces[3, 1], loose_faces[3, 2] = loose_faces[3, 2], loose_faces[3, 1]
        # Añadir duplicado y degenerado.
        loose_faces = np.vstack(
            [loose_faces, loose_faces[1:2], np.array([[0, 0, 1]], dtype=np.uint32)]
        )

        repaired_v, repaired_f, rep = repair_mesh(loose_pos, loose_faces)

        assert not rep.before.is_watertight
        assert rep.vertices_welded == 36 - 8
        assert rep.degenerates_removed == 1
        assert rep.duplicates_removed == 1
        assert rep.faces_flipped > 0
        assert rep.after.is_watertight
        assert rep.after.triangle_count == 12
        assert rep.after.signed_volume == pytest.approx(24.0, abs=1e-4)
        assert len(repaired_v) == 8
        assert len(repaired_f) == 12

        extras = rep.to_extras()
        assert extras["watertight"] is True
        assert extras["duplicates_removed"] == 1
        assert extras["degenerates_removed"] == 1

    def test_repair_orienta_hacia_fuera_cubo_invertido(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))
        inv_faces = cube.faces[:, [0, 2, 1]].copy()

        _v_out, _f_out, rep_out = repair_mesh(cube.positions, inv_faces, orient_outward=True)
        assert rep_out.before.signed_volume == pytest.approx(-1.0, abs=1e-5)
        assert rep_out.after.is_watertight
        assert rep_out.after.signed_volume == pytest.approx(1.0, abs=1e-5)
        assert rep_out.faces_flipped == 12

        _v_raw, _f_raw, rep_raw = repair_mesh(cube.positions, inv_faces, orient_outward=False)
        assert rep_raw.after.signed_volume == pytest.approx(-1.0, abs=1e-5)
        assert rep_raw.faces_flipped == 0

    def test_weld_vertices_es_determinista(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))
        loose_pos = cube.positions[cube.faces.reshape(-1)]
        loose_faces = np.arange(len(loose_pos), dtype=np.uint32).reshape(-1, 3)
        v1, f1 = weld_vertices(loose_pos, loose_faces)
        v2, f2 = weld_vertices(loose_pos, loose_faces)
        assert np.array_equal(v1, v2)
        assert np.array_equal(f1, f2)
        assert len(v1) == 8
        assert len(f1) == 12


class TestG3SimplifyCoplanar:
    def test_cubo_subdividido_colapsa_a_12_triangulos(self) -> None:
        pos, faces = _subdivided_cube(8)
        assert len(faces) == 6 * 8 * 8 * 2  # 768
        before = inspect_topology(pos, faces)
        assert before.is_watertight
        assert before.signed_volume == pytest.approx(1.0, abs=1e-5)

        simp_v, simp_f = simplify_coplanar(pos, faces)
        after = inspect_topology(simp_v, simp_f)
        assert len(simp_f) == 12
        assert len(simp_v) == 8
        assert after.is_watertight
        assert after.signed_volume == pytest.approx(1.0, abs=1e-5)

    def test_rejilla_10x10_colapsa_a_2_triangulos(self) -> None:
        pos, faces = _subdivided_plane(10)
        assert len(faces) == 200
        simp_v, simp_f = simplify_coplanar(pos, faces)
        assert len(simp_f) == 2
        assert len(simp_v) == 4

    def test_parche_con_hueco_interno_NO_se_tapa(self) -> None:
        pos, faces = _subdivided_plane(3)
        # Quitamos el quad central (2 triángulos) -> anillo con hueco de área 1/9.
        kept = []
        for fi, (a, b, c) in enumerate(faces):
            centroid = (pos[a] + pos[b] + pos[c]) / 3.0
            if (1.0 / 3.0) < centroid[0] < (2.0 / 3.0) and (1.0 / 3.0) < centroid[1] < (2.0 / 3.0):
                continue
            kept.append(fi)
        ring_faces = faces[kept]
        assert len(ring_faces) == 16

        area_before = float(
            np.sum(
                0.5
                * np.linalg.norm(
                    np.cross(
                        pos[ring_faces[:, 1]] - pos[ring_faces[:, 0]],
                        pos[ring_faces[:, 2]] - pos[ring_faces[:, 0]],
                    ),
                    axis=1,
                )
            )
        )
        simp_v, simp_f = simplify_coplanar(pos, ring_faces)
        area_after = float(
            np.sum(
                0.5
                * np.linalg.norm(
                    np.cross(
                        simp_v[simp_f[:, 1]] - simp_v[simp_f[:, 0]],
                        simp_v[simp_f[:, 2]] - simp_v[simp_f[:, 0]],
                    ),
                    axis=1,
                )
            )
        )
        assert len(simp_f) == 16
        assert area_after == pytest.approx(area_before, abs=1e-6)
        assert area_after == pytest.approx(8.0 / 9.0, abs=1e-5)

    def test_ear_clip_concavo(self) -> None:
        # Polígono en forma de L (área = 3.0).
        poly = np.array([[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]], dtype=np.float64)
        tris = ear_clip_2d(poly)
        assert len(tris) == 4
        area = sum(
            0.5
            * abs(
                float(
                    (poly[b, 0] - poly[a, 0]) * (poly[c, 1] - poly[a, 1])
                    - (poly[b, 1] - poly[a, 1]) * (poly[c, 0] - poly[a, 0])
                )
            )
            for a, b, c in tris
        )
        assert area == pytest.approx(3.0, abs=1e-9)
