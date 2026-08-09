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
from engine.assets.gltf import import_glb, parse_glb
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
    import_skeleton,
    matrices_de_piel,
    muestrear,
    normalizar_pesos,
    poses_globales,
)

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
    "Handle",
    "IOThread",
    "IoStats",
    "MeshAsset",
    "ReloadError",
    "ReloadReport",
    "SkeletonAsset",
    "SkinnedMesh",
    "TextureAsset",
    "content_hash",
    "cook_image",
    "decode_image",
    "generate_mips",
    "import_glb",
    "import_skeleton",
    "matrices_de_piel",
    "muestrear",
    "normalizar_pesos",
    "parse_glb",
    "poses_globales",
    "read_mesh",
    "read_texture_asset",
    "reload_modules",
    "resolve_system",
    "write_mesh",
    "write_texture_asset",
]
