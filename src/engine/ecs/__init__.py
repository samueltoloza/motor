"""engine.ecs — L2: Entity Component System de arquetipos columnar.

Diseño en docs/design/ecs-v1.md (v1.1) y ADR-0004. Capa L2: importa
engine.core (L1) y numpy (Nivel B); jamás L0.
"""

from engine.ecs.components import (
    boolean,
    component,
    entity_ref,
    f32,
    f64,
    i32,
    i64,
    tag,
    u8,
    u32,
)
from engine.ecs.entity import Entity, pack, unpack
from engine.ecs.errors import EcsStructuralError, EcsValidationError, EntityNotAlive
from engine.ecs.prefab import Prefab, Scene, SceneEntry
from engine.ecs.systems import QuerySpec, SystemPhase, SystemSpec, bind_queries, system
from engine.ecs.world import CommandBuffer, ComponentProxy, Query, World, WorldSnapshot

__all__ = [
    "CommandBuffer",
    "ComponentProxy",
    "EcsStructuralError",
    "EcsValidationError",
    "Entity",
    "EntityNotAlive",
    "Prefab",
    "Query",
    "QuerySpec",
    "Scene",
    "SceneEntry",
    "SystemPhase",
    "SystemSpec",
    "World",
    "WorldSnapshot",
    "bind_queries",
    "boolean",
    "component",
    "entity_ref",
    "f32",
    "f64",
    "i32",
    "i64",
    "pack",
    "system",
    "tag",
    "u8",
    "u32",
    "unpack",
]
