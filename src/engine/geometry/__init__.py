"""engine.geometry — L2: sólidos, DSL declarativo, topología y preview sin GPU.

Capa L2: solo stdlib, `numpy`, `engine.core`, `engine.assets` y
`engine.collision`. Nunca importa L0 ni `engine.render` / `engine.runtime`.
"""

from engine.geometry.editor import (
    ARCO_PALETTE,
    ActionNode,
    EnvironmentConfig,
    GameplayConfig,
    GameplayEntity,
    MoverSpec,
    SceneDocument,
    SceneMaterial,
    SceneObject,
)
from engine.geometry.errors import GeometryError
from engine.geometry.level import (
    LevelGroup,
    LevelPart,
    LoadedLevel,
    MovingPart,
    compile_level,
    height_patch,
    load_level,
    path_strip,
)
from engine.geometry.pipe import DEFAULT_MAX_OPS, parse_pipe
from engine.geometry.preview import encode_png, render_preview, render_quad_preview
from engine.geometry.solid import Solid, chamfer_polygon
from engine.geometry.topology import (
    DEFAULT_AREA_EPS,
    DEFAULT_NORMAL_TOL,
    DEFAULT_PLANE_TOL,
    DEFAULT_WELD_EPS,
    RepairReport,
    TopologyReport,
    ear_clip_2d,
    inspect_topology,
    repair_mesh,
    signed_area_2d,
    simplify_coplanar,
    weld_vertices,
)
from engine.geometry.validate import validate_glb_topology

__all__ = [
    "ARCO_PALETTE",
    "DEFAULT_AREA_EPS",
    "DEFAULT_MAX_OPS",
    "DEFAULT_NORMAL_TOL",
    "DEFAULT_PLANE_TOL",
    "DEFAULT_WELD_EPS",
    "ActionNode",
    "EnvironmentConfig",
    "GameplayConfig",
    "GameplayEntity",
    "GeometryError",
    "LevelGroup",
    "LevelPart",
    "LoadedLevel",
    "MoverSpec",
    "MovingPart",
    "RepairReport",
    "SceneDocument",
    "SceneMaterial",
    "SceneObject",
    "Solid",
    "TopologyReport",
    "chamfer_polygon",
    "compile_level",
    "ear_clip_2d",
    "encode_png",
    "height_patch",
    "inspect_topology",
    "load_level",
    "parse_pipe",
    "path_strip",
    "render_preview",
    "render_quad_preview",
    "repair_mesh",
    "signed_area_2d",
    "simplify_coplanar",
    "validate_glb_topology",
    "weld_vertices",
]
