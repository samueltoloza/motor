"""Composición y carga de niveles con representaciones visual y física separadas.

La receta es jerárquica. Al cocinar se expanden las instancias. Las piezas
móviles se conservan en espacio local para aplicar su traslación en cada tick.
"""

from dataclasses import dataclass

import numpy as np

from engine.assets import (
    GltfMaterial,
    MeshAsset,
    SceneEntry,
    export_scene_glb,
    import_materials,
    import_scene,
    parse_glb,
)
from engine.assets.gltf import _merge_work
from engine.collision import CollisionMesh
from engine.geometry.errors import GeometryError
from engine.geometry.solid import Solid
from engine.geometry.topology import inspect_topology, repair_mesh


@dataclass(frozen=True, slots=True)
class LevelPart:
    """Una pieza. Sin colisión es un adorno explícito. El tipo pertenece al cuerpo."""

    name: str
    visual: Solid
    collision: Solid | None = None
    surface_id: int = 0
    param: int = 0
    source: int | None = None
    closed: bool = True


@dataclass(frozen=True, slots=True)
class LevelGroup:
    """Transformación local de un conjunto reutilizable. Giro en radianes sobre Y."""

    name: str
    children: tuple[LevelPart | LevelGroup, ...]
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw: float = 0.0


@dataclass(frozen=True, slots=True)
class MovingPart:
    source: int
    origin: tuple[float, float, float]
    visual: MeshAsset
    collision: CollisionMesh


@dataclass(frozen=True, slots=True)
class LoadedLevel:
    visual: MeshAsset
    collision: CollisionMesh
    movers: tuple[MovingPart, ...]
    materials: tuple[GltfMaterial, ...]
    parts: frozenset[str]
    decoration_triangles: int

    def preview_mesh(self) -> MeshAsset:
        """Vista de autoría con las piezas móviles en su origen y sin cuerpos físicos."""
        pieces = [self.visual]
        for mover in self.movers:
            vertices = mover.visual.vertices.copy()
            vertices[:, :3] += mover.origin
            pieces.append(
                MeshAsset(vertices, mover.visual.faces.reshape(-1), mover.visual.submeshes)
            )
        return _merge_visual(pieces)


def _integer(value, limit):
    if type(value) is not int or not 0 <= value <= limit:
        raise GeometryError(f"se esperaba un entero entre 0 y {limit}, llegó {value!r}")
    return value


def _entries(item, prefix, offset, yaw, depth):
    if depth > 48 or not isinstance(item.name, str) or not item.name or "/" in item.name:
        raise GeometryError("jerarquía demasiado profunda o nombre de pieza inválido")
    key = prefix + item.name
    if isinstance(item, LevelGroup):
        shift = np.asarray(item.offset, dtype=np.float64)
        if (
            shift.shape != (3,)
            or not np.isfinite(shift).all()
            or not np.isfinite(item.yaw)
            or not item.children
        ):
            raise GeometryError(f"grupo inválido en {key}")
        c, s = np.cos(yaw), np.sin(yaw)
        origin = offset + np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ shift
        for child in item.children:
            yield from _entries(child, key + "/", origin, yaw + item.yaw, depth + 1)
        return
    if item.collision is None and (item.source is not None or item.surface_id or item.param):
        raise GeometryError(f"un adorno no admite física en {key}")
    tag = {"id": key, "closed": item.closed, "source": item.source}
    for role, piece in (
        ("visual" if item.collision is not None else "decoration", item.visual),
        ("collision", item.collision),
    ):
        if piece is None:
            continue
        if not piece.triangle_count:
            raise GeometryError(f"malla vacía en {key}")
        meta = dict(tag, role=role)
        if role == "collision":
            meta.update(kind=_integer(item.surface_id, 255), param=_integer(item.param, 65535))
            piece = piece.with_material(0)
        if yaw:
            piece = piece.rotate_y(yaw)
        yield SceneEntry(piece.to_mesh_asset(), key + "." + role, tuple(offset), {"motor": meta})


def compile_level(root: LevelGroup, materials: tuple[GltfMaterial, ...]) -> bytes:
    """Valida también lo recargado antes de devolver los bytes para publicar."""
    entries = list(_entries(root, "", np.zeros(3), 0.0, 0))
    data = export_scene_glb(entries, materials=materials)
    load_level(data, required={e.extras["motor"]["id"] for e in entries})
    return data


def _merge_visual(meshes):
    """Reagrupar por material evita un draw por cada pieza repetida."""
    vertices = []
    blocks = {}
    base = 0
    for mesh in meshes:
        vertices.append(mesh.vertices)
        for start, count, slot in mesh.submeshes:
            faces = mesh.faces[start // 3 : (start + count) // 3]
            blocks.setdefault(slot, []).append(faces + base)
        base += len(mesh.vertices)
    ranges = []
    parts = []
    first = 0
    for slot, chunks in blocks.items():
        block = np.concatenate(chunks).reshape(-1)
        ranges.append((first, len(block), slot))
        parts.append(block)
        first += len(block)
    return MeshAsset(np.concatenate(vertices), np.concatenate(parts), tuple(ranges))


def _physical(items):
    positions, faces, kinds, params = [], [], [], []
    base = 0
    for mesh, tag in items:
        positions.append(mesh.vertices[:, :3])
        faces.append(mesh.faces + base)
        base += len(mesh.vertices)
        kinds.append(np.full(mesh.triangle_count, _integer(tag.get("kind"), 255), np.uint8))
        params.append(np.full(mesh.triangle_count, _integer(tag.get("param"), 65535), np.uint16))
    result = CollisionMesh(
        np.concatenate(positions),
        np.concatenate(faces),
        surface_ids=np.concatenate(kinds),
        surface_params=np.concatenate(params),
    )
    if result.degenerate_dropped:
        raise GeometryError("triángulos degenerados en el cuerpo físico")
    return result


def _bounds(mesh):
    points = mesh.vertices[mesh.faces.ravel(), :3]
    return np.stack((points.min(0), points.max(0)))


def load_level(data: bytes, *, required=(), required_bodies=None) -> LoadedLevel:
    """Lee un GLB de nivel. El inventario independiente detecta pares eliminados."""
    gltf, binary = parse_glb(data)
    materials = import_materials(gltf)
    pairs = {}
    for node in import_scene(data):
        tag = (node.extras or {}).get("motor")
        if not isinstance(tag, dict):
            raise GeometryError("falta la marca de nivel")
        role, key = tag.get("role"), tag.get("id")
        if role not in ("visual", "collision", "decoration") or not isinstance(key, str) or not key:
            raise GeometryError("rol o identificador de pieza inválido")
        if type(tag.get("closed")) is not bool or "source" not in tag:
            raise GeometryError(f"metadatos incompletos en {key}")
        source = tag["source"]
        if source is not None:
            _integer(source, 2**31 - 1)
        roles = pairs.setdefault(key, {})
        if role in roles:
            raise GeometryError(f"rol repetido en {key}")
        matrix = node.world
        if (
            not np.isfinite(matrix).all()
            or np.max(np.abs(matrix[:3, 3])) > float(np.finfo(np.float32).max)
            or not np.array_equal(matrix[:3, :3], np.eye(3))
            or not np.array_equal(matrix[3], [0, 0, 0, 1])
        ):
            raise GeometryError(f"se esperaba sólo traslación en {key}")
        mesh = _merge_work(gltf, binary, [(node.mesh, matrix if source is None else np.eye(4))])
        if (
            not mesh.triangle_count
            or not np.isfinite(mesh.vertices).all()
            or any(slot < 0 or slot >= len(materials) for _, _, slot in mesh.submeshes)
        ):
            raise GeometryError(f"malla o material inválido en {key}")
        if tag["closed"]:
            report = inspect_topology(mesh.vertices, mesh.faces)
            if not report.is_watertight or report.degenerate_count or report.signed_volume <= 0:
                raise GeometryError(f"sólido abierto o invertido en {key}")
            if report.connected_components > 1:
                # La suma de volúmenes oculta una pieza pequeña invertida.
                # Se respeta la paridad de las cavidades sin cambiar el GLB.
                _, _, audit = repair_mesh(mesh.vertices[:, :3], mesh.faces, orient_outward=True)
                if audit.faces_flipped:
                    raise GeometryError(f"componente invertida en {key}")
        roles[role] = mesh, tag, tuple(float(x) for x in matrix[:3, 3])
    missing = set(required).difference(pairs)
    if missing:
        raise GeometryError(f"faltan piezas {sorted(missing)}")
    for key, expected in (required_bodies or {}).items():
        body = pairs.get(key, {}).get("collision")
        if body is None or body[1]["source"] != expected:
            raise GeometryError(f"falta el cuerpo físico o la fuente prevista en {key}")
    visual, physical, movers = [], [], []
    sources = set()
    decoration = 0
    for key, roles in pairs.items():
        if roles.keys() == {"decoration"}:
            mesh, tag, _ = roles["decoration"]
            if tag["source"] is not None:
                raise GeometryError(f"adorno móvil sin cuerpo en {key}")
            visual.append(mesh)
            decoration += mesh.triangle_count
            continue
        if roles.keys() != {"collision", "visual"}:
            raise GeometryError(f"pareja incompleta en {key}")
        art, info, origin = roles["visual"]
        body, tag, anchor = roles["collision"]
        source = tag["source"]
        if (
            info["source"] != source
            or info["closed"] != tag["closed"]
            or origin != anchor
            or not np.allclose(_bounds(art), _bounds(body), atol=0.001, rtol=0)
        ):
            raise GeometryError(f"representaciones desalineadas en {key}")
        if source is None:
            visual.append(art)
            physical.append((body, tag))
        else:
            if source in sources:
                raise GeometryError(f"fuente móvil repetida en {key}")
            sources.add(source)
            movers.append(MovingPart(source, origin, art, _physical([(body, tag)])))
    if not physical:
        raise GeometryError("nivel sin colisión estática")
    return LoadedLevel(
        _merge_visual(visual),
        _physical(physical),
        tuple(movers),
        materials,
        frozenset(pairs),
        decoration,
    )


def height_patch(x, z, heights, *, material=0) -> Solid:
    """Superficie abierta con alturas [z,x] y normales ascendentes en ejes crecientes."""
    x, z, y = (np.asarray(a, dtype=np.float32) for a in (x, z, heights))
    if (
        x.ndim != 1
        or z.ndim != 1
        or min(len(x), len(z)) < 2
        or y.shape != (len(z), len(x))
        or np.any(np.diff(x) <= 0)
        or np.any(np.diff(z) <= 0)
    ):
        raise GeometryError("se necesitan ejes crecientes y una altura por vértice")
    xx, zz = np.meshgrid(x, z)
    positions = np.stack((xx, y, zz), axis=-1).reshape(-1, 3)
    grid = np.arange(y.size, dtype=np.uint32).reshape(y.shape)
    a, b, c, d = grid[:-1, :-1], grid[1:, :-1], grid[1:, 1:], grid[:-1, 1:]
    faces = np.stack((a, b, c, a, c, d), axis=-1).reshape(-1, 3)
    return Solid(positions, faces, np.full(len(faces), material))


def path_strip(points, width: float, *, material=0) -> Solid:
    """Cinta abierta de ancho constante en X, recorrida en sentido Z creciente."""
    line = np.asarray(points, dtype=np.float64)
    if (
        line.ndim != 2
        or line.shape[1] != 3
        or len(line) < 2
        or np.any(np.diff(line[:, 2]) <= 0)
        or not np.isfinite(width)
        or width <= 0
    ):
        raise GeometryError("trayectoria inválida o ancho no positivo")
    strip = height_patch(
        [-width / 2, width / 2], line[:, 2], np.repeat(line[:, 1:2], 2, axis=1), material=material
    )
    positions = strip.positions.copy()
    positions[:, 0] += np.repeat(line[:, 0], 2)
    if np.any(positions[::2, 0] >= positions[1::2, 0]):
        raise GeometryError("el ancho del camino se pierde en precisión simple")
    return Solid(positions, strip.faces, strip.face_materials)
