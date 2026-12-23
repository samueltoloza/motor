"""Tests de sólidos, DSL `pipe` y circuito cerrado con `engine.assets` (`G4`–`G6`, `G8`)."""

import math
import pathlib

import numpy as np
import pytest

from engine.assets import GltfMaterial, import_instances, import_scene
from engine.collision import TriangleGrid
from engine.geometry import (
    GeometryError,
    Solid,
    chamfer_polygon,
    inspect_topology,
    parse_pipe,
    validate_glb_topology,
)


class TestG4PrimitivesAndTransforms:
    def test_todas_las_primitivas_estancas_y_volumen_positivo(self) -> None:
        r, h = 0.5, 2.0
        cases = [
            (Solid.box((2.0, 3.0, 4.0)), 24.0, 1e-4),
            (Solid.ramp((2.0, 3.0, 4.0)), 12.0, 1e-4),
            (Solid.cylinder(r, h, segments=64), math.pi * r * r * h, 0.02),
            (Solid.cone(r, h, segments=64), math.pi * r * r * h / 3.0, 0.02),
            (Solid.sphere(r, rings=24, segments=48), 4.0 / 3.0 * math.pi * r**3, 0.02),
            (
                Solid.extrude(np.array([[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]]), 3.0),
                9.0,
                1e-4,
            ),
            # Polígono CW también debe orientarse correctamente.
            (
                Solid.extrude(np.array([[0, 0], [0, 2], [2, 2], [2, 0]]), 1.5),
                6.0,
                1e-4,
            ),
            # Revolución de rectángulo (cilindro) con tapas automáticas.
            (
                Solid.revolve(np.array([[0.5, 0.0], [0.5, 2.0]]), segments=64),
                math.pi * 0.5**2 * 2.0,
                0.02,
            ),
            # Revolución con polos en el eje.
            (
                Solid.revolve(np.array([[0.0, 0.0], [0.6, 0.8], [0.0, 1.6]]), segments=48),
                2.0 * (math.pi * 0.6**2 * 0.8 / 3.0),
                0.02,
            ),
        ]
        for solid, expected_vol, tol in cases:
            rep = solid.inspect()
            assert rep.is_watertight, f"primitiva no estanca: {rep}"
            assert rep.winding_conflicts == 0
            assert rep.signed_volume == pytest.approx(expected_vol, rel=tol, abs=tol)

    def test_reflexion_conserva_winding_y_volumen_positivo(self) -> None:
        cube = Solid.ramp((1.0, 2.0, 3.0)).translate(1.0, 0.5, -0.5)
        for transformed in (
            cube.scale(-1.0, 1.0, 1.0),
            cube.scale(1.0, -2.0, 1.0),
            cube.scale(-1.0, -1.0, -1.0),
            cube.scale(-1.0, -1.0, 1.0),  # det > 0: no debe invertirse
            cube.mirror("x"),
            cube.mirror("y"),
            cube.mirror("z"),
        ):
            rep = transformed.inspect()
            assert rep.is_watertight
            assert rep.winding_conflicts == 0
            assert rep.signed_volume > 0.0

        # Sabotaje: reflejar posiciones sin invertir winding produce volumen negativo.
        bad_pos = cube.positions * np.array([-1.0, 1.0, 1.0], dtype=np.float32)
        bad_rep = inspect_topology(bad_pos, cube.faces)
        assert bad_rep.signed_volume < 0.0


class TestG5SliceChamferAndSelectors:
    def test_slice_plane_axial_y_diagonal(self) -> None:
        cube = Solid.box((1.0, 1.0, 1.0))

        half_axial = cube.slice_plane((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), cap=True, cap_material=3)
        rep_axial = half_axial.inspect()
        assert rep_axial.is_watertight
        assert rep_axial.signed_volume == pytest.approx(0.5, abs=1e-4)
        assert 3 in half_axial.face_materials

        half_diag = cube.slice_plane((0.0, 0.0, 0.0), (1.0, 1.0, 0.0), cap=True, cap_material=2)
        rep_diag = half_diag.inspect()
        assert rep_diag.is_watertight
        assert rep_diag.signed_volume == pytest.approx(0.5, abs=1e-4)

        # Sabotaje: sin tapa queda abierto.
        uncapped = cube.slice_plane((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), cap=False)
        rep_open = uncapped.inspect()
        assert not rep_open.is_watertight
        assert rep_open.boundary_edges > 0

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
        # Área = 4 - 4 * (c² / 2) = 4 - 2c²; volumen = área * 2.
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
        ):
            with pytest.raises(GeometryError):
                parse_pipe(bad)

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

        # Exportar a colisión e indexar en TriangleGrid.
        col = solid.to_collision_mesh(simplify=True)
        grid = TriangleGrid(col, cell_size=1.0)
        assert grid.entries > 0
        assert grid.max_occupancy > 0

    def test_validate_glb_sobre_asset_del_repo(self) -> None:
        nivel_glb = pathlib.Path("games/plataformas/assets/nivel.glb")
        assert nivel_glb.is_file()
        reports = validate_glb_topology(nivel_glb)
        assert len(reports) >= 1
        for rep in reports.values():
            assert rep.triangle_count > 0
