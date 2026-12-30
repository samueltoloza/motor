"""Documento de autoría de niveles. Las acciones son datos, nunca código ejecutable."""

import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from engine.assets import GltfMaterial
from engine.geometry.level import LevelGroup, LevelPart, compile_level
from engine.geometry.preview import encode_png, render_preview
from engine.geometry.solid import Solid

_PALETTE = (
    GltfMaterial("stone", (0.22, 0.58, 0.91, 1.0), 0.0, 0.65),
    GltfMaterial("rust", (0.94, 0.36, 0.16, 1.0), 0.0, 0.55),
)
_LIMIT = 4096
_PRIMITIVES = ("box", "column", "ramp", "cone", "sphere", "stairs", "arch", "torus")
_OPERATIONS = ("move", "resize", "rotate")
_ENTITY_KINDS = ("coin", "checkpoint", "teleporter")
_MAX_ROTATION = 36000.0


def _vector(values, *, limit=1e5):
    if (
        not isinstance(values, (tuple, list))
        or len(values) != 3
        or not all(
            type(value) in (int, float) and abs(value) <= limit and math.isfinite(value)
            for value in values
        )
    ):
        raise ValueError("se requieren tres coordenadas finitas dentro del nivel")
    return tuple(float(value) for value in values)


def _unit_float(value, name):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} debe ser un número entre 0 y 1")
    return float(value)


def _bounded_float(value, low, high, name):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} debe estar entre {low} y {high}")
    return float(value)


def _rgb(values):
    if (
        not isinstance(values, (tuple, list))
        or len(values) != 3
        or not all(
            type(value) in (int, float) and math.isfinite(value) and 0.0 <= value <= 1.0
            for value in values
        )
    ):
        raise ValueError("el color RGB requiere tres valores entre 0 y 1")
    return tuple(float(value) for value in values)


def _color(values):
    if (
        not isinstance(values, (tuple, list))
        or len(values) != 4
        or not all(
            type(value) in (int, float) and math.isfinite(value) and 0.0 <= value <= 1.0
            for value in values
        )
    ):
        raise ValueError("el color RGBA requiere cuatro valores entre 0 y 1")
    return tuple(float(value) for value in values)


def _nonneg_int(value, limit, name):
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError(f"{name} debe ser un entero entre 0 y {limit}")
    return value


@dataclass(slots=True, frozen=True)
class SceneMaterial:
    name: str
    color: tuple = (0.7, 0.72, 0.75, 1.0)
    metallic: float = 0.0
    roughness: float = 0.7

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name or len(self.name) > 64:
            raise ValueError("nombre de material inválido")
        object.__setattr__(self, "color", _color(self.color))
        object.__setattr__(self, "metallic", _unit_float(self.metallic, "metallic"))
        object.__setattr__(self, "roughness", _unit_float(self.roughness, "roughness"))

    def to_gltf(self):
        return GltfMaterial(self.name, self.color, self.metallic, self.roughness)


@dataclass(slots=True, frozen=True)
class MoverSpec:
    offset: tuple = (0.0, 0.0, 0.0)
    speed: float = 1.8

    def __post_init__(self):
        object.__setattr__(self, "offset", _vector(self.offset))
        object.__setattr__(self, "speed", _bounded_float(self.speed, 0.0, 100.0, "speed"))


@dataclass(slots=True, frozen=True)
class GameplayEntity:
    name: str
    kind: str = "coin"
    position: tuple = (0.0, 1.5, 0.0)
    radius: float = 0.8
    target: tuple = (0.0, 1.5, -4.0)

    def __post_init__(self):
        if (
            not isinstance(self.name, str)
            or not self.name
            or "/" in self.name
            or len(self.name) > 64
        ):
            raise ValueError("nombre de entidad inválido")
        if self.kind not in _ENTITY_KINDS:
            raise ValueError(f"tipo de entidad desconocido: {self.kind!r}")
        object.__setattr__(self, "position", _vector(self.position))
        object.__setattr__(self, "radius", _bounded_float(self.radius, 0.2, 20.0, "radius"))
        object.__setattr__(self, "target", _vector(self.target))


@dataclass(slots=True, frozen=True)
class EnvironmentConfig:
    sun_azimuth: float = 47.0
    sun_elevation: float = 52.0
    sun_intensity: float = 2.4
    sky_color: tuple = (0.16, 0.29, 0.50)
    fog_density: float = 0.35

    def __post_init__(self):
        object.__setattr__(
            self,
            "sun_azimuth",
            _bounded_float(self.sun_azimuth, -180.0, 180.0, "sun_azimuth"),
        )
        object.__setattr__(
            self,
            "sun_elevation",
            _bounded_float(self.sun_elevation, 5.0, 89.0, "sun_elevation"),
        )
        object.__setattr__(
            self,
            "sun_intensity",
            _bounded_float(self.sun_intensity, 0.1, 10.0, "sun_intensity"),
        )
        object.__setattr__(self, "sky_color", _rgb(self.sky_color))
        object.__setattr__(self, "fog_density", _unit_float(self.fog_density, "fog_density"))


@dataclass(slots=True, frozen=True)
class GameplayConfig:
    spawn: tuple = (0.0, 1.5, 4.0)
    goal: tuple = (0.0, 1.0, -10.0)
    goal_radius: float = 2.0
    gravity: float = -18.0
    move_speed: float = 5.5
    jump_speed: float = 7.5
    require_all_coins: bool = False

    def __post_init__(self):
        object.__setattr__(self, "spawn", _vector(self.spawn))
        object.__setattr__(self, "goal", _vector(self.goal))
        for field_name, low, high in (
            ("goal_radius", 0.2, 100.0),
            ("gravity", -200.0, -0.1),
            ("move_speed", 0.1, 100.0),
            ("jump_speed", 0.0, 100.0),
        ):
            val = getattr(self, field_name)
            object.__setattr__(self, field_name, _bounded_float(val, low, high, field_name))
        if type(self.require_all_coins) is not bool:
            raise ValueError("require_all_coins debe ser booleano")


ARCO_PALETTE = (
    SceneMaterial("stone", (0.22, 0.58, 0.91, 1.0), 0.0, 0.65),
    SceneMaterial("rust", (0.94, 0.36, 0.16, 1.0), 0.0, 0.55),
    SceneMaterial("pradera", (0.32, 0.54, 0.17, 1.0), 0.0, 0.85),
    SceneMaterial("granito", (0.38, 0.42, 0.52, 1.0), 0.05, 0.78),
    SceneMaterial("terracota", (0.74, 0.15, 0.05, 1.0), 0.0, 0.70),
    SceneMaterial("abeto", (0.035, 0.24, 0.14, 1.0), 0.0, 0.90),
    SceneMaterial("roble", (0.32, 0.15, 0.06, 1.0), 0.0, 0.82),
    SceneMaterial("escarcha", (0.43, 0.86, 0.96, 1.0), 0.08, 0.15),
    SceneMaterial("arcilla", (0.46, 0.24, 0.12, 1.0), 0.0, 0.92),
    SceneMaterial("latón", (1.0, 0.63, 0.065, 1.0), 0.92, 0.24),
    SceneMaterial("brasas", (0.95, 0.12, 0.03, 1.0), 0.0, 0.35),
    SceneMaterial("caliza", (0.86, 0.77, 0.56, 1.0), 0.0, 0.76),
)


@dataclass(slots=True, frozen=True)
class SceneObject:
    name: str
    kind: str
    center: tuple
    size: tuple
    rotation: tuple = (0.0, 0.0, 0.0)
    material: int | None = None
    collider: bool = True
    surface: int = 0
    surface_param: int = 0
    mover: MoverSpec | None = None
    group: str = ""

    def __post_init__(self):
        if (
            not isinstance(self.name, str)
            or not self.name
            or "/" in self.name
            or len(self.name) > 64
        ):
            raise ValueError("nombre de objeto inválido")
        if self.kind not in _PRIMITIVES:
            raise ValueError("primitiva desconocida")
        object.__setattr__(self, "center", _vector(self.center))
        object.__setattr__(self, "size", _vector(self.size))
        object.__setattr__(self, "rotation", _vector(self.rotation, limit=_MAX_ROTATION))
        if min(self.size) < 0.01:
            raise ValueError("dimensiones demasiado pequeñas")
        if self.kind in ("column", "cone") and abs(self.size[0] - self.size[2]) > 1e-6:
            raise ValueError("una columna debe tener una base circular")
        default_mat = 1 if self.kind == "column" else 0
        mat = default_mat if self.material is None else _nonneg_int(self.material, 255, "material")
        object.__setattr__(self, "material", mat)
        if type(self.collider) is not bool:
            raise ValueError("collider debe ser booleano")
        object.__setattr__(self, "surface", _nonneg_int(self.surface, 5, "surface"))
        object.__setattr__(
            self, "surface_param", _nonneg_int(self.surface_param, 65535, "surface_param")
        )
        if isinstance(self.mover, dict):
            object.__setattr__(self, "mover", MoverSpec(**self.mover))
        elif self.mover is not None and not isinstance(self.mover, MoverSpec):
            raise ValueError("mover debe ser MoverSpec o None")
        if not self.collider and (self.mover is not None or self.surface or self.surface_param):
            raise ValueError("un adorno sin colisión no admite física ni movimiento")
        if not isinstance(self.group, str) or len(self.group) > 64 or "/" in self.group:
            raise ValueError("nombre de grupo inválido")

    def local_solid(self):
        mat = 0 if self.material is None else self.material
        sx, sy, sz = self.size
        if self.kind == "box":
            piece = Solid.box(self.size, material=mat)
        elif self.kind == "column":
            piece = Solid.cylinder(sx / 2.0, sy, 24, material=mat)
        elif self.kind == "ramp":
            piece = Solid.ramp(self.size, material=mat)
        elif self.kind == "cone":
            piece = Solid.cone(sx / 2.0, sy, 24, material=mat)
        elif self.kind == "sphere":
            piece = Solid.sphere(0.5, 12, 24, material=mat).scale(*self.size)
        elif self.kind == "stairs":
            steps = 6
            hy, hz = sy * 0.5, sz * 0.5
            dy, dz = sy / steps, sz / steps
            pts = [(-hy, hz), (-hy, -hz)]
            for step in range(steps):
                y_top = -hy + (step + 1) * dy
                z0 = -hz + step * dz
                z1 = -hz + (step + 1) * dz
                pts.append((y_top, z0))
                pts.append((y_top, z1))
            piece = Solid.extrude(
                np.asarray(pts, dtype=np.float64), sx, center_y=True, material=mat
            ).rotate_z(math.pi / 2)
        elif self.kind == "arch":
            hx, hy = sx * 0.5, sy * 0.5
            rx = 0.32 * sx
            y_spring = -hy + 0.45 * sy
            ry = 0.35 * sy
            pts = [(-hx, -hy), (-rx, -hy)]
            pts.extend(
                (rx * math.cos(t), y_spring + ry * math.sin(t))
                for t in np.linspace(math.pi, 0.0, 13)
            )
            pts.extend([(rx, -hy), (hx, -hy), (hx, hy), (-hx, hy)])
            piece = Solid.extrude(
                np.asarray(pts, dtype=np.float64), sz, center_y=True, material=mat
            ).rotate_x(-math.pi / 2)
        else:
            prof = [
                (
                    0.35 + 0.15 * math.cos(2.0 * math.pi * k / 12),
                    0.5 * math.sin(2.0 * math.pi * k / 12),
                )
                for k in range(12)
            ]
            prof.append(prof[0])
            piece = Solid.revolve(
                np.asarray(prof, dtype=np.float64), segments=24, material=mat
            ).scale(*self.size)
        rx, ry, rz = self.rotation
        if rx or ry or rz:
            piece = piece.rotate(math.radians(rx), math.radians(ry), math.radians(rz))
        return piece

    def solid(self):
        return self.local_solid().translate(*self.center)


@dataclass(slots=True, frozen=True)
class ActionNode:
    operation: str
    target: str
    value: tuple
    next_node: int | None = None

    def __post_init__(self):
        if self.operation not in _OPERATIONS or not isinstance(self.target, str):
            raise ValueError("acción desconocida")
        if self.next_node is not None and type(self.next_node) is not int:
            raise ValueError("enlace inválido")
        object.__setattr__(self, "value", _vector(self.value))


class SceneDocument:
    """Objetos editables, materiales PBR, entidades de juego, entorno y grafo."""

    __slots__ = ("entities", "environment", "gameplay", "materials", "nodes", "objects")

    def __init__(
        self,
        objects=(),
        nodes=(),
        *,
        materials=None,
        gameplay=None,
        entities=(),
        environment=None,
    ):
        self.objects = {}
        self.nodes = []
        if materials is None:
            self.materials = list(ARCO_PALETTE)
        else:
            parsed_mats = [
                SceneMaterial(**item) if isinstance(item, dict) else item for item in materials
            ]
            if not parsed_mats or len(parsed_mats) > 256:
                raise ValueError("la paleta requiere entre 1 y 256 materiales")
            self.materials = parsed_mats
        if gameplay is None:
            self.gameplay = GameplayConfig()
        elif isinstance(gameplay, dict):
            self.gameplay = GameplayConfig(**gameplay)
        elif isinstance(gameplay, GameplayConfig):
            self.gameplay = gameplay
        else:
            raise ValueError("configuración de juego inválida")
        if environment is None:
            self.environment = EnvironmentConfig()
        elif isinstance(environment, dict):
            self.environment = EnvironmentConfig(**environment)
        elif isinstance(environment, EnvironmentConfig):
            self.environment = environment
        else:
            raise ValueError("configuración de entorno inválida")
        parsed_entities = [
            GameplayEntity(**item) if isinstance(item, dict) else item for item in entities
        ]
        if len(parsed_entities) > _LIMIT:
            raise ValueError("demasiadas entidades de juego")
        seen_entities = set()
        for entity in parsed_entities:
            if not isinstance(entity, GameplayEntity):
                raise ValueError("entidad de juego inválida")
            if entity.name in seen_entities:
                raise ValueError(f"entidad duplicada: {entity.name!r}")
            seen_entities.add(entity.name)
        self.entities = parsed_entities
        for item in objects:
            self.add(item)
        self._install(list(nodes))

    def add(self, item):
        if item.name in self.objects or len(self.objects) >= _LIMIT:
            raise ValueError("objeto repetido o límite excedido")
        self.objects[item.name] = item

    def remove(self, name):
        if any(node.target == name for node in self.nodes):
            raise ValueError("objeto usado en el grafo")
        del self.objects[name]

    def _install(self, nodes):
        if len(nodes) > _LIMIT:
            raise ValueError("demasiadas acciones")
        done = set()
        for index in range(len(nodes)):
            path = set()
            while index is not None and index not in done:
                if not 0 <= index < len(nodes) or index in path:
                    raise ValueError("enlace inexistente o ciclo")
                path.add(index)
                node = nodes[index]
                if node.target not in self.objects:
                    raise ValueError("objeto inexistente")
                index = node.next_node
            done.update(path)
        self.nodes = nodes

    def action(self, operation, target, value):
        self._install([*self.nodes, ActionNode(operation, target, value)])
        return len(self.nodes) - 1

    def connect(self, start, end):
        if not 0 <= start < len(self.nodes):
            raise ValueError("origen inexistente")
        nodes = self.nodes.copy()
        nodes[start] = replace(nodes[start], next_node=end)
        self._install(nodes)

    def run(self):
        self._install(self.nodes)
        objects = self.objects.copy()
        index = 0 if self.nodes else None
        while index is not None:
            node = self.nodes[index]
            item = objects[node.target]
            if node.operation == "move":
                center = tuple(a + b for a, b in zip(item.center, node.value, strict=True))
                item = replace(item, center=center)
            elif node.operation == "rotate":
                rotation = tuple(a + b for a, b in zip(item.rotation, node.value, strict=True))
                item = replace(item, rotation=rotation)
            else:
                item = replace(item, size=node.value)
            objects[node.target] = item
            index = node.next_node
        self.objects = objects

    def mover_bindings(self):
        """Asigna IDs de fuente física secuenciales (1..N) a cada pieza móvil."""
        bindings = {}
        source = 1
        for item in self.objects.values():
            if item.mover is not None:
                bindings[source] = (item.name, item.mover)
                source += 1
        return bindings

    def _gltf_palette(self):
        return tuple(mat.to_gltf() for mat in self.materials)

    def compile(self):
        if not self.objects:
            raise ValueError("la escena no contiene objetos")
        palette = self._gltf_palette()
        children = []
        static_colliders = 0
        next_source = 1
        for item in self.objects.values():
            if item.material >= len(palette):
                raise ValueError(f"material fuera de rango en '{item.name}': {item.material}")
            if item.mover is not None:
                local = item.local_solid()
                source = next_source
                next_source += 1
                part = LevelPart(
                    item.name,
                    local,
                    local,
                    surface_id=item.surface,
                    param=item.surface_param,
                    source=source,
                )
                children.append(LevelGroup(f"mover_{source}", (part,), offset=item.center))
            elif item.collider:
                solid = item.solid()
                static_colliders += 1
                children.append(
                    LevelPart(
                        item.name,
                        solid,
                        solid,
                        surface_id=item.surface,
                        param=item.surface_param,
                    )
                )
            else:
                children.append(LevelPart(item.name, item.solid(), None))
        if not static_colliders:
            raise ValueError("se requiere al menos un objeto estático con colisión")
        return compile_level(LevelGroup("level", tuple(children)), palette)

    def preview(self):
        solid = Solid.merge(*(item.solid() for item in self.objects.values()))
        return encode_png(
            render_preview(solid, width=384, height=256, materials=self._gltf_palette())
        )

    def save(self, path):
        self._install(self.nodes)
        contents = dict(
            version=1,
            objects=[asdict(item) for item in self.objects.values()],
            nodes=[asdict(item) for item in self.nodes],
            materials=[asdict(mat) for mat in self.materials],
            gameplay=asdict(self.gameplay),
            entities=[asdict(entity) for entity in self.entities],
            environment=asdict(self.environment),
        )
        Path(path).write_text(json.dumps(contents, ensure_ascii=False, indent=2), encoding="utf8")

    @classmethod
    def load(cls, path):
        source = Path(path)
        if source.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("documento de autoría demasiado grande")
        data = json.loads(source.read_text(encoding="utf8"))
        if (
            not isinstance(data, dict)
            or type(data.get("version")) is not int
            or data["version"] not in (1, 2)
        ):
            raise ValueError("versión de escena desconocida")
        if (
            not isinstance(data.get("objects"), list)
            or not data["objects"]
            or not isinstance(data.get("nodes"), list)
        ):
            raise ValueError("se requiere una escena con objetos y lista de nodos")
        materials = data.get("materials")
        gameplay = data.get("gameplay")
        entities = data.get("entities") or ()
        environment = data.get("environment")
        return cls(
            (SceneObject(**item) for item in data["objects"]),
            (ActionNode(**node) for node in data["nodes"]),
            materials=materials,
            gameplay=gameplay,
            entities=entities,
            environment=environment,
        )
