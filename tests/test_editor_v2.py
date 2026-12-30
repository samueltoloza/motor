"""Pruebas de compatibilidad y nuevas capacidades de `arco-editor` v0.2."""

import json
import math
import subprocess
import sys

import numpy as np
import pytest
from games.plataformas.jugar_escena import EscenaActiva

from engine.geometry import (
    ARCO_PALETTE,
    ActionNode,
    GameplayConfig,
    MoverSpec,
    SceneDocument,
    SceneMaterial,
    SceneObject,
    Solid,
    load_level,
)


def test_v1_minimal_backward_compat(tmp_path):
    path = tmp_path / "v1_min.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "objects": [
                    {"name": "Suelo", "kind": "box", "center": [0, 0, 0], "size": [6, 1, 6]},
                    {"name": "Col", "kind": "column", "center": [1, 1.5, 0], "size": [1, 2, 1]},
                ],
                "nodes": [],
            }
        ),
        encoding="utf8",
    )
    doc = SceneDocument.load(path)
    assert len(doc.materials) == len(ARCO_PALETTE)
    assert doc.gameplay == GameplayConfig()
    assert doc.objects["Suelo"].collider is True
    assert doc.objects["Suelo"].rotation == (0.0, 0.0, 0.0)
    assert doc.objects["Suelo"].material == 0
    assert doc.objects["Col"].material == 1
    level = load_level(doc.compile())
    assert len(level.parts) == 2
    assert level.decoration_triangles == 0


def test_all_five_primitives_compile_and_rotate(tmp_path):
    doc = SceneDocument()
    doc.add(SceneObject("Caja", "box", (0, 0, 0), (8, 1, 8), rotation=(0, 15, 0)))
    doc.add(SceneObject("Cilindro", "column", (-2, 1.5, 0), (1.2, 2.0, 1.2), rotation=(5, 25, 0)))
    doc.add(SceneObject("Rampa", "ramp", (2, 1.0, 0), (2.5, 1.5, 3.0), rotation=(0, 180, 0)))
    doc.add(SceneObject("Cono", "cone", (-2, 3.2, 0), (1.6, 1.8, 1.6), rotation=(0, 45, 10)))
    doc.add(SceneObject("Esfera", "sphere", (2, 2.5, 2), (1.4, 1.0, 1.4), rotation=(15, 30, 5)))

    # Verificar paridad exacta de rotación ZYX con `Solid.rotate`.
    ramp_obj = doc.objects["Rampa"]
    expected = (
        Solid.ramp(ramp_obj.size, material=0)
        .rotate(0.0, math.radians(180.0), 0.0)
        .translate(*ramp_obj.center)
    )
    np.testing.assert_allclose(ramp_obj.solid().positions, expected.positions, atol=1e-5)

    path = tmp_path / "prims.json"
    doc.save(path)
    loaded_doc = SceneDocument.load(path)
    level = load_level(loaded_doc.compile())
    assert len(level.parts) == 5

    # Conos no circulares deben rechazarse con el mismo contrato que columnas.
    with pytest.raises(ValueError, match="base circular"):
        SceneObject("ConoMalo", "cone", (0, 0, 0), (1.0, 2.0, 1.5))


def test_materials_decorations_surfaces_and_movers(tmp_path):
    mats = [
        SceneMaterial("piedra", (0.4, 0.45, 0.5, 1.0), 0.05, 0.7),
        SceneMaterial("oro", (1.0, 0.7, 0.1, 1.0), 0.9, 0.25),
    ]
    doc = SceneDocument(materials=mats)
    doc.add(SceneObject("Base", "box", (0, 0, 0), (10, 1, 10), material=0, surface=2))
    doc.add(
        SceneObject(
            "Trampolin", "box", (-2, 0.7, 0), (2, 0.4, 2), material=1, surface=5, surface_param=11
        )
    )
    doc.add(
        SceneObject(
            "Brasas", "box", (2, 0.6, 0), (2, 0.2, 2), material=1, surface=4, surface_param=20
        )
    )
    doc.add(SceneObject("Adorno", "sphere", (0, 3, 0), (1, 1, 1), material=1, collider=False))
    doc.add(
        SceneObject(
            "Plataforma",
            "box",
            (0, 1.0, -7.0),
            (3, 0.5, 3),
            material=0,
            mover=MoverSpec((2.5, 0.0, 0.0), 1.6),
        )
    )

    with pytest.raises(ValueError, match="adorno"):
        SceneObject("Malo", "box", (0, 0, 0), (1, 1, 1), collider=False, surface=4)
    with pytest.raises(ValueError, match="adorno"):
        SceneObject("Malo2", "box", (0, 0, 0), (1, 1, 1), collider=False, mover=MoverSpec())

    bindings = doc.mover_bindings()
    assert list(bindings.keys()) == [1]
    assert bindings[1][0] == "Plataforma"

    path = tmp_path / "full.json"
    doc.save(path)
    back = SceneDocument.load(path)
    assert len(back.materials) == 2
    level = load_level(back.compile())
    assert len(level.movers) == 1
    assert level.movers[0].source == 1
    assert level.decoration_triangles > 0


def test_rotate_action_node_and_atomic_run():
    doc = SceneDocument()
    doc.add(SceneObject("Base", "box", (0, 0, 0), (4, 1, 4)))
    doc.add(SceneObject("Rampa", "ramp", (0, 1, 0), (2, 1, 2), rotation=(0, 10, 0)))
    idx = doc.action("rotate", "Rampa", (0, 90, 0))
    assert isinstance(doc.nodes[idx], ActionNode)
    doc.run()
    assert doc.objects["Rampa"].rotation == (0.0, 100.0, 0.0)

    # Un fallo en el grafo no debe mutar `objects`.
    bad = doc.action("resize", "Base", (-1, 1, 1))
    doc.connect(idx, bad)
    snapshot = doc.objects.copy()
    with pytest.raises(ValueError):
        doc.run()
    assert doc.objects == snapshot


def test_jugar_escena_headless_reaches_goal(tmp_path):
    gameplay = GameplayConfig(
        spawn=(0.0, 1.4, 3.0),
        goal=(0.0, 1.0, -3.0),
        goal_radius=1.6,
        gravity=-18.0,
        move_speed=6.0,
        jump_speed=7.5,
    )
    doc = SceneDocument(gameplay=gameplay)
    doc.add(SceneObject("Pista", "box", (0, -0.5, 0), (6, 1, 12)))
    doc.add(
        SceneObject(
            "Movil",
            "box",
            (0, 2.0, -8),
            (3, 0.4, 3),
            mover=MoverSpec((2.0, 0.0, 0.0), 1.5),
        )
    )
    path = tmp_path / "jugable.json"
    doc.save(path)

    escena = EscenaActiva(SceneDocument.load(path))
    for _ in range(180):
        escena.paso(lateral=0.0, avance=1.0, salto=False)
        if escena.victoria or escena.perdido:
            break
    assert escena.victoria is True
    assert escena.perdido is False

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "games.plataformas.jugar_escena",
            "--archivo",
            str(path),
            "--headless",
            "--pasos",
            "20",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "pasos=20" in proc.stdout
