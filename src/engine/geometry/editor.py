"""Documento de autoría de niveles. Las acciones son datos, nunca código ejecutable."""

import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from engine.assets import GltfMaterial
from engine.geometry.level import LevelGroup, LevelPart, compile_level
from engine.geometry.preview import encode_png, render_preview
from engine.geometry.solid import Solid

_PALETTE = (
    GltfMaterial("stone", (0.22, 0.58, 0.91, 1.0), 0.0, 0.65),
    GltfMaterial("rust", (0.94, 0.36, 0.16, 1.0), 0.0, 0.55),
)
_LIMIT = 4096


def _vector(values):
    if (
        not isinstance(values, (tuple, list))
        or len(values) != 3
        or not all(
            type(value) in (int, float) and abs(value) <= 1e5 and math.isfinite(value)
            for value in values
        )
    ):
        raise ValueError("se requieren tres coordenadas finitas dentro del nivel")
    return tuple(float(value) for value in values)


@dataclass(slots=True, frozen=True)
class SceneObject:
    name: str
    kind: str
    center: tuple
    size: tuple

    def __post_init__(self):
        if (
            not isinstance(self.name, str)
            or not self.name
            or "/" in self.name
            or len(self.name) > 64
        ):
            raise ValueError("nombre de objeto inválido")
        if self.kind not in ("box", "column"):
            raise ValueError("primitiva desconocida")
        object.__setattr__(self, "center", _vector(self.center))
        object.__setattr__(self, "size", _vector(self.size))
        if min(self.size) < 0.01:
            raise ValueError("dimensiones demasiado pequeñas")
        if self.kind == "column" and self.size[0] != self.size[2]:
            raise ValueError("una columna debe tener una base circular")

    def solid(self):
        if self.kind == "box":
            return Solid.box(self.size, center=self.center, material=0)
        return Solid.cylinder(self.size[0] / 2, self.size[1], 16, material=1).translate(
            *self.center
        )


@dataclass(slots=True, frozen=True)
class ActionNode:
    operation: str
    target: str
    value: tuple
    next_node: int | None = None

    def __post_init__(self):
        if self.operation not in ("move", "resize") or not isinstance(self.target, str):
            raise ValueError("acción desconocida")
        if self.next_node is not None and type(self.next_node) is not int:
            raise ValueError("enlace inválido")
        object.__setattr__(self, "value", _vector(self.value))


class SceneDocument:
    """Objetos editables y grafo de acciones que comienza por el nodo cero."""

    __slots__ = ("nodes", "objects")

    def __init__(self, objects=(), nodes=()):
        self.objects = {}
        self.nodes = []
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
            else:
                item = replace(item, size=node.value)
            objects[node.target] = item
            index = node.next_node
        self.objects = objects

    def compile(self):
        parts = []
        for item in self.objects.values():
            solid = item.solid()
            parts.append(LevelPart(item.name, solid, solid))
        return compile_level(LevelGroup("level", tuple(parts)), _PALETTE)

    def preview(self):
        solid = Solid.merge(*(item.solid() for item in self.objects.values()))
        return encode_png(render_preview(solid, width=384, height=256, materials=_PALETTE))

    def save(self, path):
        self._install(self.nodes)
        contents = dict(
            version=1,
            objects=[asdict(item) for item in self.objects.values()],
            nodes=[asdict(item) for item in self.nodes],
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
            or data["version"] != 1
        ):
            raise ValueError("versión de escena desconocida")
        if (
            not isinstance(data.get("objects"), list)
            or not data["objects"]
            or not isinstance(data.get("nodes"), list)
        ):
            raise ValueError("se requiere una escena con objetos y lista de nodos")
        return cls(
            (SceneObject(**item) for item in data["objects"]),
            (ActionNode(**node) for node in data["nodes"]),
        )
