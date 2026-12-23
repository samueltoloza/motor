"""Tests de sólidos, DSL `pipe` y circuito cerrado (`G4`–`G6`, `G8` + regresiones)."""

import math
import pathlib

import numpy as np
import pytest

from engine.assets import GltfMaterial, import_instances, import_scene, parse_glb
from engine.collision import TriangleGrid
from engine.geometry import (
    GeometryError,
    Solid,
    chamfer_polygon,
    inspect_topology,
    parse_pipe,
    validate_glb_topology,
)


def _subdivided_cube_solid(n: int) -> Solid:
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    axes = (
        ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
        ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),
        ((0, 0, -1), (0, 1, 0), (1, 0, 0)),
        ((0, 0, 1), (0, 1, 0), (-1, 0, 0)),
        ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
        ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    )
    for u, v, w in axes:
        ua, va, wa = np.asarray(u, float), np.asarray(v, float), np.asarray(w, float)
        base = len(verts)
        for iy in range(n + 1):
            for ix in range(n + 1):
                p = (ix / n - 0.5) * ua + (iy / n - 0.5) * va + 0.5 * wa
                verts.append((float(p[0]), float(p[1]), float(p[2])))
        st = n + 1
        for iy in range(n):
            for ix in range(n):
                a = base + iy * st + ix
                faces.append((a, a + 1, a + st + 1))
                faces.append((a, a + st + 1, a + st))
    return Solid(
        np.asarray(verts, dtype=np.float32),
        np.asarray(faces, dtype=np.uint32),
        np.zeros(len(faces), dtype=np.int32),
    )


class TestG4PrimitivesAndTransforms:
    def test_todas_las_primitivas_estancas_y_volumen_positivo(self) -> None:
        r, h = 0.5, 2.0
        cases = [
            (Solid.box((2.0, 3.0, 4.0)), 24.0, 1e-4, 2),
            (Solid.ramp((2.0, 3.0, 4.0)), 12.0, 1e-4, 2),
            (Solid.cylinder(r, h, segments=64), math.pi * r * r * h, 0.02, 2),
            (Solid.cone(r, h, segments=64), math.pi * r * r * h / 3.0, 0.02, 2),
            (Solid.sphere(r, rings=24, segments=48), 4.0 / 3.0 * math.pi * r**3, 0.02, 2),
            (
                Solid.extrude(np.array([[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]]), 3.0),
                9.0,
                1e-4,
                2,
            ),
            (
                Solid.extrude(np.array([[0, 0], [0, 2], [2, 2], [2, 0]]), 1.5),
                6.0,
                1e-4,
                2,
            ),
            (
                Solid.revolve(np.array([[0.5, 0.0], [0.5, 2.0]]), segments=64),
                math.pi * 0.5**2 * 2.0,
                0.02,
                2,
            ),
            (
                Solid.revolve(np.array([[0.0, 0.0], [0.6, 0.8], [0.0, 1.6]]), segments=48),
                2.0 * (math.pi * 0.6**2 * 0.8 / 3.0),
                0.02,
                2,
            ),
            # H-B11: perfil cerrado produce tubo/toro estanco de género 1 (euler=0).
            (
                Solid.revolve(
                    np.array([[0.5, 0.0], [1.0, 0.0], [1.0, 2.0], [0.5, 2.0], [0.5, 0.0]]),
                    segments=48,
                ),
                math.pi * (1.0**2 - 0.5**2) * 2.0,
                0.03,
                0,
            ),
        ]
        for solid, expected_vol, tol, expected_euler in cases:
            rep = solid.inspect()
            assert rep.is_watertight, f"primitiva no estanca: {rep}"
            assert rep.winding_conflicts == 0
            assert rep.non_manifold_vertices == 0
            assert rep.connected_components == 1
            assert rep.euler_characteristic == expected_euler
            assert rep.signed_volume == pytest.approx(expected_vol, rel=tol, abs=tol)

    def test_reflexion_conserva_winding_y_volumen_positivo(self) -> None:
        cube = Solid.ramp((1.0, 2.0, 3.0)).translate(1.0, 0.5, -0.5)
        for transformed in (
            cube.scale(-1.0, 1.0, 1.0),
            cube.scale(1.0, -2.0, 1.0),
            cube.scale(-1.0, -1.0, -1.0),
            cube.scale(-1.0, -1.0, 1.0),
            cube.mirror("x"),
            cube.mirror("y"),
            cube.mirror("z"),
        ):
            rep = transformed.inspect()
            assert rep.is_watertight
            assert rep.winding_conflicts == 0
            assert rep.signed_volume > 0.0

        bad_pos = cube.positions * np.array([-1.0, 1.0, 1.0], dtype=np.float32)
        bad_rep = inspect_topology(bad_pos, cube.faces)
        assert bad_rep.signed_volume < 0.0

    def test_h_b4_invariantes_e_inmutabilidad(self) -> None:
        b = Solid.box((1.0, 1.0, 1.0))
        with pytest.raises(ValueError):
            b.positions[0, 0] = 99.0

        tri_pos = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
        with pytest.raises(GeometryError):
            Solid(np.array([[np.nan, 0, 0], [1, 0, 0], [0, 1, 0]]), [[0, 1, 2]], [0])
        with pytest.raises(GeometryError):
            Solid(tri_pos, np.array([[0, 1, 99]], dtype=np.uint32), np.array([0]))
        with pytest.raises(GeometryError):
            Solid(tri_pos, np.array([[0, 1, -1]], dtype=np.int32), np.array([0]))
        with pytest.raises(GeometryError):
            Solid(tri_pos, np.array([[0.5, 1.5, 2.5]]), np.array([0]))
        with pytest.raises(GeometryError):
            Solid(tri_pos, np.array([[0, 1, 2]]), np.array([1.9]))
        with pytest.raises(GeometryError):
            Solid.box((1e40, 1.0, 1.0))
        with pytest.raises(GeometryError):
            Solid.box((float("nan"), 1.0, 1.0))
        with pytest.raises(GeometryError):
            b.translate(float("inf"), 0.0, 0.0)


class TestG5SliceChamferAndSelectors:
    def test_slice_plane_axial_y_diagonal(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))

        half_axial = cube.slice_plane((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), cap=True, cap_material=3)
        rep_axial = half_axial.inspect()
        assert rep_axial.is_watertight
        assert rep_axial.euler_characteristic == 2
        assert rep_axial.signed_volume == pytest.approx(0.5, abs=1e-4)
        assert 3 in half_axial.face_materials

        half_diag = cube.slice_plane((0.0, 0.0, 0.0), (1.0, 1.0, 0.0), cap=True, cap_material=2)
        rep_diag = half_diag.inspect()
        assert rep_diag.is_watertight
        assert rep_diag.signed_volume == pytest.approx(0.5, abs=1e-4)

        uncapped = cube.slice_plane((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), cap=False)
        rep_open = uncapped.inspect()
        assert not rep_open.is_watertight
        assert rep_open.boundary_edges > 0

    def test_h_b1_slice_plane_tubo_hueco_conserva_hueco(self) -> None:
        tube = Solid.revolve(
            np.array([[0.5, 0.0], [1.0, 0.0], [1.0, 2.0], [0.5, 2.0], [0.5, 0.0]]),
            segments=32,
        )
        rep_before = tube.inspect()
        assert rep_before.is_watertight
        assert rep_before.euler_characteristic == 0

        cut = tube.slice_plane((0.0, 1.0, 0.0), (0.0, 1.0, 0.0), cap=True, cap_material=9)
        rep_after = cut.inspect()
        assert rep_after.is_watertight
        assert rep_after.winding_conflicts == 0
        assert rep_after.euler_characteristic == 0
        assert rep_after.signed_volume == pytest.approx(0.5 * rep_before.signed_volume, rel=0.01)

    def test_h_b5_slice_coplanar_no_emite_lamina_y_valida_no_finitos(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))
        empty_slice = cube.slice_plane((0.0, -0.5, 0.0), (0.0, 1.0, 0.0), cap=True, cap_material=7)
        assert empty_slice.triangle_count == 0
        with pytest.raises(GeometryError):
            cube.slice_plane((float("nan"), 0.0, 0.0), (0.0, 1.0, 0.0))
        with pytest.raises(GeometryError):
            cube.slice_plane((0.0, 0.0, 0.0), (0.0, float("inf"), 0.0))

        # H-B5: cap_material=None elige el material de las caras supervivientes.
        c1 = Solid.box((1.0, 1.0, 1.0), center=(0.0, -10.0, 0.0), material=7)
        c2 = Solid.box((1.0, 1.0, 1.0), center=(0.0, 10.0, 0.0), material=3)
        cut = Solid.merge(c1, c2).slice_plane((0.0, 10.0, 0.0), (0.0, -1.0, 0.0))
        assert set(cut.face_materials.tolist()) == {3}

        # H-B5 (frontera 0.5 * DEFAULT_WELD_EPS sobre u_shape fusionado).
        from engine.geometry import DEFAULT_WELD_EPS

        u_shape = Solid.merge(
            Solid.box((3.0, 1.0, 1.0), center=(0.0, -0.5, 0.0)),
            Solid.box((1.0, 1.0, 1.0), center=(-1.0, 0.5, 0.0)),
            Solid.box((1.0, 1.0, 1.0), center=(1.0, 0.5, 0.0)),
        )
        u_cut = u_shape.slice_plane((0.0, 0.0, 0.5 * DEFAULT_WELD_EPS), (0.0, 0.0, 1.0), cap=True)
        u_rep = u_cut.inspect()
        assert u_rep.boundary_edges == 0
        assert u_rep.signed_volume == pytest.approx(2.5, abs=1e-3)

    def test_h_b2_y_h_b3_repair_y_simplify_multimaterial(self) -> None:
        # H-B3: Solid.repair preserva materiales por cara aunque la cara 0 sea degenerada.
        base = Solid.box((1.0, 1.0, 1.0)).paint("top", 2).paint("bottom", 4)
        deg_face = np.array([[0, 0, 1]], dtype=np.uint32)
        with_deg = Solid(
            base.positions,
            np.vstack([deg_face, base.faces]),
            np.concatenate([np.array([99], dtype=np.int32), base.face_materials]),
        )
        repaired, rep = with_deg.repair()
        assert rep.degenerates_removed == 1
        assert rep.after.is_watertight
        assert set(repaired.face_materials.tolist()) == {0, 2, 4}

        # H-B2: Solid.simplify_coplanar multi-material mantiene estanqueidad (cero grietas).
        sub = _subdivided_cube_solid(4)
        _, normals = sub._face_centroids_normals()
        centroids, _ = sub._face_centroids_normals()
        mats = sub.face_materials.copy()
        patch_mask = (normals[:, 1] > 0.7) & (np.abs(centroids[:, 0]) < 0.25)
        mats[patch_mask] = 1
        mm_solid = Solid(sub.positions, sub.faces, mats)
        assert mm_solid.inspect().is_watertight
        simp = mm_solid.simplify_coplanar()
        rep_s = simp.inspect()
        assert rep_s.is_watertight
        assert rep_s.boundary_edges == 0
        assert set(simp.face_materials.tolist()) == {0, 1}
        assert rep_s.signed_volume == pytest.approx(1.0, abs=1e-5)

    def test_slice_plane_extremos(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))
        all_in = cube.slice_plane((0.0, 10.0, 0.0), (0.0, 1.0, 0.0))
        assert all_in.inspect().signed_volume == pytest.approx(1.0, abs=1e-4)
        all_out = cube.slice_plane((0.0, -10.0, 0.0), (0.0, 1.0, 0.0))
        assert all_out.triangle_count == 0

    def test_chamfer_polygon_volumen_exacto(self) -> None:
        square = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
        c = 0.25
        chamfered = chamfer_polygon(square, c)
        assert len(chamfered) == 8
        solid = Solid.extrude(chamfered, 2.0)
        rep = solid.inspect()
        assert rep.is_watertight
        expected = (4.0 - 2.0 * c * c) * 2.0
        assert rep.signed_volume == pytest.approx(expected, abs=1e-4)

    def test_select_faces_y_paint(self) -> None:
        cube = Solid.box((2.0, 2.0, 2.0))
        assert int(cube.select_faces("top").sum()) == 2
        assert int(cube.select_faces("bottom").sum()) == 2
        assert int(cube.select_faces("side").sum()) == 8
        assert int(cube.select_faces("north").sum()) == 2
        assert int(cube.select_faces("south").sum()) == 2
        assert int(cube.select_faces("east").sum()) == 2
        assert int(cube.select_faces("west").sum()) == 2

        painted = cube.paint("top", 5).paint("bottom", 2)
        assert int(np.sum(painted.face_materials == 5)) == 2
        assert int(np.sum(painted.face_materials == 2)) == 2
        assert int(np.sum(painted.face_materials == 0)) == 8

        with pytest.raises(GeometryError):
            cube.select_faces("diagonal_inexistente")


class TestG6Pipe:
    def test_parse_pipe_determinista(self) -> None:
        script = """
        # Plataforma modular con rampa y columnas
        base = box(4, 1, 4) | move(0, 0.5, 0) | paint("top", 1)
        pilar = cylinder(0.25, 2.0, 12) | move(0, 2.0, 0) | material(2)
        pilares = pilar | radial(4, 1.4)
        base + pilares + (ramp(1, 1, 2) | rotate_y(90) | move(3, 0.5, 0) | material(3))
        """
        s1 = parse_pipe(script)
        s2 = parse_pipe(script)
        assert np.array_equal(s1.positions, s2.positions)
        assert np.array_equal(s1.faces, s2.faces)
        assert np.array_equal(s1.face_materials, s2.face_materials)
        rep = s1.inspect()
        assert rep.is_watertight
        assert rep.connected_components == 6
        assert set(s1.face_materials.tolist()) == {0, 1, 2, 3}

    def test_parse_pipe_seguridad_y_limites(self) -> None:
        for bad in (
            "",
            '__import__("os")',
            "eval(1)",
            "box(1) | borrar_disco()",
            "desconocida",
            "box(1, 2, 3, 4)",
            'box(1) | paint("top", "no_entero")',
            "box(1) | mirror(w)",
            "x =",
            "box(1e40)",
            "box(1) | rotate_x(1e400)",
            "box(1) | material(3000000000)",
            "cylinder(1, 1, 1e30)",
            "sphere(1, 500, 500)",
            "box(1) | array(100, 1, 0, 0) | array(200, 0, 1, 0)",
            "(" * 100 + "box(1)" + ")" * 100,
        ):
            with pytest.raises(GeometryError):
                parse_pipe(bad)

        # H-B10: `#` dentro de comillas no se trunca como comentario.
        with pytest.raises(GeometryError, match="selector desconocido"):
            parse_pipe('box(1) | paint("top#1", 1)')

        # H-B8: explosión exponencial `a = a + a`.
        bomb = "\n".join(["a = box(1)"] + ["a = a + a"] * 20)
        with pytest.raises(GeometryError, match="max_triangles"):
            parse_pipe(bomb)

        with pytest.raises(GeometryError):
            parse_pipe("box(1) | move(1, 0, 0) | move(1, 0, 0)", max_ops=2)


class TestG8RoundTrip:
    def test_circuito_cerrado_glb_extras_y_colision(self) -> None:
        solid = parse_pipe('box(3, 1, 3) | paint("top", 1) | slice(0, 0.4, 0, 0.2, 1, 0, 2)')
        mats = (
            GltfMaterial(name="base", base_color=(0.6, 0.6, 0.6, 1.0), metallic=0.0, roughness=0.8),
            GltfMaterial(name="top", base_color=(0.3, 0.7, 0.3, 1.0), metallic=0.0, roughness=0.8),
            GltfMaterial(name="cap", base_color=(0.8, 0.5, 0.2, 1.0), metallic=0.0, roughness=0.7),
        )
        glb = solid.to_glb(materials=mats, name="pieza")

        nodes = import_scene(glb)
        assert len(nodes) == 1
        assert nodes[0].extras is not None
        assert "motor_geometry" in nodes[0].extras
        meta = nodes[0].extras["motor_geometry"]
        assert meta["is_watertight"] is True

        mesh = import_instances(glb, nodes)
        assert len(mesh.submeshes) >= 2

        reports = validate_glb_topology(glb)
        assert "pieza" in reports
        assert reports["pieza"].is_watertight
        assert reports["pieza"].signed_volume == pytest.approx(
            solid.inspect().signed_volume, abs=1e-4
        )

        col = solid.to_collision_mesh(simplify=True)
        grid = TriangleGrid(col, cell_size=1.0)
        assert grid.entries > 0
        assert grid.max_occupancy > 0

    def test_h_b6_to_glb_valido_sin_materiales_y_guardas(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))
        glb_no_mat = cube.to_glb()
        gltf_json, _bin = parse_glb(glb_no_mat)
        assert "materials" not in gltf_json
        assert "material" not in gltf_json["meshes"][0]["primitives"][0]

        with pytest.raises(GeometryError):
            Solid.empty().to_glb()
        m0 = GltfMaterial(name="m0", base_color=(1, 1, 1, 1), metallic=0.0, roughness=0.5)
        with pytest.raises(GeometryError):
            Solid.box((1, 1, 1), material=5).to_glb(materials=(m0,))

    def test_h_b7_validate_glb_sin_colision_de_nombres(self) -> None:
        from engine.assets import SceneEntry, export_scene_glb

        closed = Solid.box((1.0, 1.0, 1.0)).to_mesh_asset()
        open_box = Solid.box((1.0, 1.0, 1.0))
        open_mesh = Solid(
            open_box.positions, open_box.faces[:-2], np.zeros(10, dtype=np.int32)
        ).to_mesh_asset()
        glb = export_scene_glb(
            [
                SceneEntry(mesh=closed, name="a"),
                SceneEntry(mesh=open_mesh, name="a_2"),
                SceneEntry(mesh=closed, name="a"),
            ]
        )
        reports = validate_glb_topology(glb)
        assert len(reports) == 3
        assert reports["a"].is_watertight
        assert not reports["a_2"].is_watertight
        assert reports["a_1"].is_watertight

    def test_validate_glb_sobre_asset_del_repo(self) -> None:
        nivel_glb = pathlib.Path("games/plataformas/assets/nivel.glb")
        assert nivel_glb.is_file()
        reports = validate_glb_topology(nivel_glb)
        assert len(reports) >= 1
        for rep in reports.values():
            assert rep.triangle_count > 0
