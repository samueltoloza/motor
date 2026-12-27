"""engine.assets — L2: identidad, cocinado, carga sin bloquear y hot reload.

Diseño en docs/design/assets-v1.md (v1.1). Capa L2: importa engine.core (L1)
y numpy; jamás L0 — los assets son datos de CPU, y subirlos a la GPU es
trabajo de L3.

El eje del módulo: **el runtime no decodifica nada**. Cocinar (parsear glTF,
reordenar, compactar) ocurre en tiempo de importación, donde retener el GIL
no le importa a nadie; el runtime solo abre formatos crudos con memmap.
"""

from engine.assets.database import AssetDatabase, AssetId, AssetRecord, content_hash
from engine.assets.errors import AssetError, AssetNotFound, DependencyCycle
from engine.assets.formats import MeshAsset, read_mesh, write_mesh
from engine.assets.gltf import (
    GltfMaterial,
    SceneEntry,
    SceneNode,
    export_glb,
    export_scene_glb,
    import_glb,
    import_instances,
    import_materials,
    import_scene,
    parse_glb,
    read_node_extras,
)
from engine.assets.handle import AssetState, Handle
from engine.assets.images import (
    COOKED_BC1,
    COOKED_RGBA8,
    TextureAsset,
    cook_image,
    decode_image,
    generate_mips,
    read_texture_asset,
    write_texture_asset,
)
from engine.assets.iothread import IoStats, IOThread
from engine.assets.reload import (
    GameplayWatcher,
    ReloadError,
    ReloadReport,
    reload_modules,
    resolve_system,
)
from engine.assets.server import AssetServer, AssetStats
from engine.assets.skeleton import (
    AnimationClip,
    SkeletonAsset,
    SkinnedMesh,
    global_poses,
    import_skeleton,
    normalize_weights,
    sample_clip,
    skin_matrices,
)
from engine.assets.stream import SceneStream, write_scene

__all__ = [
    "COOKED_BC1",
    "COOKED_RGBA8",
    "AnimationClip",
    "AssetDatabase",
    "AssetError",
    "AssetId",
    "AssetNotFound",
    "AssetRecord",
    "AssetServer",
    "AssetState",
    "AssetStats",
    "DependencyCycle",
    "GameplayWatcher",
    "GltfMaterial",
    "Handle",
    "IOThread",
    "IoStats",
    "MeshAsset",
    "ReloadError",
    "ReloadReport",
    "SceneEntry",
    "SceneNode",
    "SceneStream",
    "SkeletonAsset",
    "SkinnedMesh",
    "TextureAsset",
    "content_hash",
    "cook_image",
    "decode_image",
    "export_glb",
    "export_scene_glb",
    "generate_mips",
    "global_poses",
    "import_glb",
    "import_instances",
    "import_materials",
    "import_scene",
    "import_skeleton",
    "normalize_weights",
    "parse_glb",
    "read_mesh",
    "read_node_extras",
    "read_texture_asset",
    "reload_modules",
    "resolve_system",
    "sample_clip",
    "skin_matrices",
    "write_mesh",
    "write_scene",
    "write_texture_asset",
]
