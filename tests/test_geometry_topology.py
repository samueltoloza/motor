"""Tests de topología, reparación y simplificación coplanar (`G1`–`G3` + regresiones)."""

import numpy as np
import pytest

from engine.geometry import (
    GeometryError,
    Solid,
    ear_clip_2d,
    inspect_topology,
    repair_mesh,
    signed_area_2d,
    simplify_coplanar,
    weld_vertices,
)
from engine.geometry.topology import _weld_index_map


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


def _triangle_area_sum(pos: np.ndarray, faces: np.ndarray) -> float:
    return float(
        np.sum(
            0.5
            * np.linalg.norm(
                np.cross(pos[faces[:, 1]] - pos[faces[:, 0]], pos[faces[:, 2]] - pos[faces[:, 0]]),
                axis=1,
            )
        )
    )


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
        assert report.non_manifold_vertices == 0
        assert report.folded_faces == 0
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

    def test_h_a5_pinch_vertex_y_h_a3_triangulo_doblado(self) -> None:
        # Dos cajas compartiendo exactamente una esquina (pinch vertex).
        b1 = Solid.box((1.0, 1.0, 1.0), center=(0.5, 0.5, 0.5))
        b2 = Solid.box((1.0, 1.0, 1.0), center=(-0.5, -0.5, -0.5))
        merged = Solid.merge(b1, b2)
        rep = merged.inspect()
        assert rep.non_manifold_vertices == 1
        assert not rep.is_manifold
        assert not rep.is_watertight

        # Triángulo doblado (0,1,2) + (0,2,1).
        dt_pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
        dt_faces = np.array([[0, 1, 2], [0, 2, 1]], dtype=np.uint32)
        dt_rep = inspect_topology(dt_pos, dt_faces)
        assert dt_rep.folded_faces == 1
        assert not dt_rep.is_manifold
        assert not dt_rep.is_watertight

    def test_h_a4_weld_fronteras_diagonales_y_overflow(self) -> None:
        eps = 1e-6
        # Pares a distancia 2e-15 cruzando 0.5 * eps deben soldarse.
        seam = np.array([[0.5 * eps - 1e-15, 0.0, 0.0], [0.5 * eps + 1e-15, 0.0, 0.0]])
        w_seam, m_seam = _weld_index_map(seam, eps)
        assert len(w_seam) == 1
        assert m_seam.tolist() == [0, 0]

        # Diagonal a 1.6974 * eps > eps NO debe soldarse.
        diag = np.array([[-0.49 * eps, -0.49 * eps, -0.49 * eps], [0.49 * eps] * 3])
        w_diag, m_diag = _weld_index_map(diag, eps)
        assert len(w_diag) == 2
        assert m_diag.tolist() == [0, 1]

        # Coordenadas enormes (antes desbordaban int64) no deben colapsar.
        huge = np.array([[1e13, 0.0, 0.0], [1e15, 0.0, 0.0], [9e18, 0.0, 0.0]])
        w_huge, m_huge = _weld_index_map(huge, eps)
        assert len(w_huge) == 3
        assert m_huge.tolist() == [0, 1, 2]

        # weld_eps inválido (NaN, Inf, negativo).
        for bad_eps in (-1.0, float("nan"), float("inf")):
            with pytest.raises(GeometryError):
                _weld_index_map(seam, bad_eps)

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

    def test_entradas_invalidas_y_h_a11(self) -> None:
        with pytest.raises(GeometryError):
            inspect_topology(np.array([[0.0, 1.0]]), np.zeros((0, 3)))
        with pytest.raises(GeometryError):
            inspect_topology(np.array([[0.0, 0.0, 0.0]]), np.array([[0, 0, 5]]))
        with pytest.raises(GeometryError):
            inspect_topology(np.array([[0.0, 0.0, np.nan]]), np.zeros((0, 3)))
        # Faces flotantes y area_eps negativo deben lanzar GeometryError.
        tri_pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
        with pytest.raises(GeometryError):
            inspect_topology(tri_pos, np.array([[0.9, 1.9, 2.9]]))
        with pytest.raises(GeometryError):
            inspect_topology(tri_pos, np.array([[0, 1, 2]]), area_eps=-1.0)


class TestG2Repair:
    def test_repair_recupera_cubo_roto(self) -> None:
        cube = Solid.box((2.0, 3.0, 4.0))
        loose_pos = cube.positions[cube.faces.reshape(-1)].copy()
        loose_faces = np.arange(len(loose_pos), dtype=np.uint32).reshape(-1, 3)
        loose_faces = loose_faces[:, [0, 2, 1]]
        loose_faces[0, 1], loose_faces[0, 2] = loose_faces[0, 2], loose_faces[0, 1]
        loose_faces[3, 1], loose_faces[3, 2] = loose_faces[3, 2], loose_faces[3, 1]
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
        assert rep.after.euler_characteristic == 2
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

    def test_h_a2_cavidad_interna_conserva_volumen(self) -> None:
        outer = Solid.box((4.0, 4.0, 4.0))
        inner = Solid.box((2.0, 2.0, 2.0))
        hollow_pos = np.vstack([outer.positions, inner.positions])
        hollow_faces = np.vstack([outer.faces, inner.faces[:, [0, 2, 1]] + len(outer.positions)])
        _v, _f, rep = repair_mesh(hollow_pos, hollow_faces, orient_outward=True)
        assert rep.before.signed_volume == pytest.approx(56.0, abs=1e-4)
        assert rep.after.is_watertight
        assert rep.after.signed_volume == pytest.approx(56.0, abs=1e-4)
        assert rep.faces_flipped == 0

    def test_h_a3_cubos_pegados_cancelan_pared_interna(self) -> None:
        b1 = Solid.box((1.0, 1.0, 1.0), center=(0.0, 0.0, 0.0))
        b2 = Solid.box((1.0, 1.0, 1.0), center=(1.0, 0.0, 0.0))
        pos = np.vstack([b1.positions, b2.positions])
        faces = np.vstack([b1.faces, b2.faces + len(b1.positions)])
        _v, _f, rep = repair_mesh(pos, faces)
        assert rep.after.is_watertight
        assert rep.after.non_manifold_edges == 0
        assert rep.after.folded_faces == 0
        assert rep.after.signed_volume == pytest.approx(2.0, abs=1e-4)
        assert rep.duplicates_removed == 4

    def test_h_a9_no_orientable_no_empeora(self) -> None:
        # Botella de Klein topológica (malla 5×5 manifold, euler=0, bnd=0, nm=0).
        ku, kv = 5, 5
        verts = np.array(
            [
                (
                    (2.0 + np.cos(2 * np.pi * j / kv)) * np.cos(2 * np.pi * i / ku),
                    (2.0 + np.cos(2 * np.pi * j / kv)) * np.sin(2 * np.pi * i / ku),
                    np.sin(2 * np.pi * j / kv) + 0.07 * i,
                )
                for i in range(ku)
                for j in range(kv)
            ],
            dtype=np.float32,
        )
        faces = []
        for i in range(ku):
            for j in range(kv):
                i1 = (i + 1) % ku
                j1 = (j + 1) % kv
                j1_next = (kv - j1) % kv if i == ku - 1 else j1
                j_next = (kv - j) % kv if i == ku - 1 else j
                a = i * kv + j
                b = i1 * kv + j_next
                c = i1 * kv + j1_next
                d = i * kv + j1
                faces.append((a, b, c))
                faces.append((a, c, d))
        _v, _f, rep = repair_mesh(verts, np.asarray(faces, dtype=np.uint32))
        assert rep.non_orientable_components == 1
        assert rep.after.winding_conflicts <= rep.before.winding_conflicts

    def test_h_a10_aislados_y_consistencia_float32(self) -> None:
        iso_pos = np.vstack(
            [
                np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32),
                np.array([[10, i, 0] for i in range(50)], dtype=np.float32),
            ]
        )
        _v, _f, rep_iso = repair_mesh(iso_pos, np.array([[0, 1, 2]], dtype=np.uint32))
        assert rep_iso.isolated_vertices_removed == 50
        assert rep_iso.after.vertex_count == 3

        f64_pos = np.array([[100.0, 0.0, 0.0], [100.0 + 2e-6, 0.0, 0.0], [100.0, 1.0, 0.0]])
        out_v, out_f, rep_32 = repair_mesh(f64_pos, np.array([[0, 1, 2]], dtype=np.uint32))
        assert rep_32.after.degenerate_count == 0
        assert rep_32.after.duplicate_vertices == 0
        assert len(out_v) == 0 and len(out_f) == 0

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
        assert len(faces) == 768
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
        rep = inspect_topology(simp_v, simp_f)
        assert len(simp_f) == 2
        assert len(simp_v) == 4
        assert rep.is_manifold
        assert rep.boundary_edges == 4
        assert _triangle_area_sum(simp_v, simp_f) == pytest.approx(1.0, abs=1e-6)

    def test_h_a1_no_abre_grietas_ni_t_junctions(self) -> None:
        # Cubo 2×2 con el centro de +Y abombado +0.1: sigue estanco tras simplificar.
        pos, faces = _subdivided_cube(2)
        mask_top_center = (
            np.isclose(pos[:, 1], 0.5) & np.isclose(pos[:, 0], 0.0) & np.isclose(pos[:, 2], 0.0)
        )
        pos[mask_top_center, 1] = 0.6
        before = inspect_topology(pos, faces)
        assert before.is_watertight

        simp_v, simp_f = simplify_coplanar(pos, faces)
        after = inspect_topology(simp_v, simp_f)
        assert after.is_watertight
        assert after.boundary_edges == 0
        assert after.signed_volume == pytest.approx(before.signed_volume, abs=1e-5)

        # D1: dos parches coplanares simples con costura parcial [1, 3] en y=1.
        d1_pos = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
                [3, 0, 0],
                [4, 0, 0],
                [0, 1, 0],
                [1, 1, 0],
                [3, 1, 0],
                [4, 1, 0],
                [1, 2, 0.02],
                [3, 2, 0.02],
            ],
            dtype=np.float64,
        )
        d1_faces = np.array(
            [
                [0, 1, 5],
                [0, 5, 4],
                [1, 2, 6],
                [1, 6, 5],
                [2, 3, 7],
                [2, 7, 6],
                [5, 6, 9],
                [5, 9, 8],
            ],
            dtype=np.uint32,
        )
        d1_sv, d1_sf = simplify_coplanar(d1_pos, d1_faces)
        d1_rep = inspect_topology(d1_sv, d1_sf)
        assert d1_rep.connected_components == 1

    def test_h_a8_guarda_area_relativa_estricta(self) -> None:
        # Tira estrecha donde un error absoluto 1e-4 sería 31 % relativo.
        p_thin = np.array(
            [
                [0.0, 0.0, 0.0],
                [5.0, 0.0, 0.0],
                [10.0, 0.0, 0.0],
                [10.0, 5e-6, 0.0],
                [5.0, 2.6e-6, 0.0],
                [0.0, 5e-6, 0.0],
            ],
            dtype=np.float64,
        )
        f_thin = np.array([[0, 1, 4], [0, 4, 5], [1, 2, 3], [1, 3, 4]], dtype=np.uint32)
        area_before = _triangle_area_sum(p_thin, f_thin)
        simp_v, simp_f = simplify_coplanar(p_thin, f_thin)
        area_after = _triangle_area_sum(simp_v.astype(np.float64), simp_f)
        assert abs(area_after - area_before) <= 1e-4 * area_before

    def test_parche_con_hueco_interno_NO_se_tapa(self) -> None:
        pos, faces = _subdivided_plane(3)
        kept = []
        for fi, (a, b, c) in enumerate(faces):
            centroid = (pos[a] + pos[b] + pos[c]) / 3.0
            if (1.0 / 3.0) < centroid[0] < (2.0 / 3.0) and (1.0 / 3.0) < centroid[1] < (2.0 / 3.0):
                continue
            kept.append(fi)
        ring_faces = faces[kept]
        area_before = _triangle_area_sum(pos, ring_faces)
        simp_v, simp_f = simplify_coplanar(pos, ring_faces)
        rep = inspect_topology(simp_v, simp_f)
        assert len(simp_f) == 16
        assert rep.boundary_edges == 16
        assert _triangle_area_sum(simp_v, simp_f) == pytest.approx(area_before, abs=1e-6)
        assert _triangle_area_sum(simp_v, simp_f) == pytest.approx(8.0 / 9.0, abs=1e-5)

    def test_ear_clip_concavo_y_regresiones_h_a6_h_a7(self) -> None:
        # Polígono en forma de L (área con signo CCW = 3.0, cada triángulo positivo).
        poly = np.array([[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]], dtype=np.float64)
        tris = ear_clip_2d(poly)
        assert len(tris) == 4
        signed_areas = [
            0.5
            * float(
                (poly[b, 0] - poly[a, 0]) * (poly[c, 1] - poly[a, 1])
                - (poly[b, 1] - poly[a, 1]) * (poly[c, 0] - poly[a, 0])
            )
            for a, b, c in tris
        ]
        assert all(a > 0.0 for a in signed_areas)
        assert sum(signed_areas) == pytest.approx(3.0, abs=1e-9)

        # Auto-intersectantes y no finitos deben rechazarse.
        for bad in (
            np.array([[0, 0], [3, 3], [3, 0], [0, 2]], dtype=np.float64),
            np.array([[0, 0], [1, 0], [np.nan, 0.5], [0, 1]], dtype=np.float64),
            np.array([[0, 0], [1, 0], [np.inf, 1], [0, 1]], dtype=np.float64),
        ):
            with pytest.raises(GeometryError):
                ear_clip_2d(bad)

        # Coordenadas grandes (H-A7): no mutilar ni cancelar área.
        for off in (1e5, 1e8):
            sq = np.array(
                [[off, off], [off + 1, off], [off + 1, off + 1], [off, off + 1]],
                dtype=np.float64,
            )
            assert signed_area_2d(sq) == pytest.approx(1.0, abs=1e-6)
            sq_tris = ear_clip_2d(sq)
            assert len(sq_tris) == 2
