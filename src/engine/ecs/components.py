"""Componentes declarativos del ECS (L2).

Identidad por **nombre cualificado**, no por clase (requisito de hot-reload,
ADR-0006): recargar el módulo que define un componente re-registra la clase
nueva bajo el mismo ``ComponentId`` si el schema no cambió — las tablas,
queries y versiones siguen siendo válidos.

Los dtypes son alias propios (Nivel B: numpy no se filtra por la API).
"""

import numpy as np

from engine.ecs.errors import EcsValidationError

type ComponentId = int


class _DType:
    """Alias de dtype del motor. ``is_entity`` marca campos que contienen
    referencias a entidades (el serializador de Fase 5 sabrá remapearlas)."""

    __slots__ = ("is_entity", "name", "np_dtype")

    def __init__(self, name: str, np_dtype, *, is_entity: bool = False) -> None:
        self.name = name
        self.np_dtype = np.dtype(np_dtype)
        self.is_entity = is_entity

    def __repr__(self) -> str:
        return f"<dtype {self.name}>"


f32 = _DType("f32", np.float32)
f64 = _DType("f64", np.float64)
i32 = _DType("i32", np.int32)
i64 = _DType("i64", np.int64)
u32 = _DType("u32", np.uint32)
u8 = _DType("u8", np.uint8)
boolean = _DType("boolean", np.bool_)
entity_ref = _DType("entity_ref", np.int64, is_entity=True)


class FieldSpec:
    __slots__ = ("default", "dtype", "name", "shape")

    def __init__(self, name: str, dtype: _DType, shape: tuple[int, ...], default) -> None:
        self.name = name
        self.dtype = dtype
        self.shape = shape
        self.default = default

    def schema_key(self) -> tuple:
        return (self.name, self.dtype.name, self.shape)


class ComponentMeta:
    __slots__ = ("cls", "fields", "id", "is_tag", "qualified_name")

    def __init__(
        self,
        cid: ComponentId,
        qualified_name: str,
        fields: tuple[FieldSpec, ...],
        is_tag: bool,
        cls: type,
    ) -> None:
        self.id = cid
        self.qualified_name = qualified_name
        self.fields = fields
        self.is_tag = is_tag
        self.cls = cls

    def schema_key(self) -> tuple:
        return tuple(f.schema_key() for f in self.fields)


# Registro global por nombre cualificado. El id es un entero denso estable
# dentro del proceso; la recarga de un módulo reutiliza el id existente.
_registry_by_name: dict[str, ComponentMeta] = {}
_registry_by_id: dict[ComponentId, ComponentMeta] = {}
_next_id = 0


def _resolve_annotation(name: str, annotation: object) -> tuple[_DType, tuple[int, ...]]:
    if isinstance(annotation, _DType):
        return annotation, ()
    # Campos vectoriales: tuple[f32, 3] (GenericAlias evaluado por PEP 649).
    args = getattr(annotation, "__args__", None)
    origin = getattr(annotation, "__origin__", None)
    if (
        origin is tuple
        and args
        and isinstance(args[0], _DType)
        and len(args) == 2
        and isinstance(args[1], int)
        and args[1] > 0
    ):
        return args[0], (args[1],)
    raise EcsValidationError(
        f"campo {name!r}: anotación inválida {annotation!r} — usa un dtype del motor "
        f"(f32, i64, …) o tuple[dtype, k] para campos vectoriales"
    )


def _register(
    qualified_name: str, fields: tuple[FieldSpec, ...], is_tag: bool, cls: type
) -> ComponentMeta:
    global _next_id
    existing = _registry_by_name.get(qualified_name)
    if existing is not None:
        new_key = tuple(f.schema_key() for f in fields)
        if existing.schema_key() != new_key or existing.is_tag != is_tag:
            raise EcsValidationError(
                f"re-registro de {qualified_name!r} con schema distinto: "
                f"{existing.schema_key()} → {new_key}. La migración de schema en "
                f"caliente no está soportada en v1."
            )
        # Hot-reload: misma identidad, clase nueva. Los datos sobreviven.
        meta = ComponentMeta(existing.id, qualified_name, fields, is_tag, cls)
        _registry_by_name[qualified_name] = meta
        _registry_by_id[existing.id] = meta
        return meta
    meta = ComponentMeta(_next_id, qualified_name, fields, is_tag, cls)
    _next_id += 1
    _registry_by_name[qualified_name] = meta
    _registry_by_id[meta.id] = meta
    return meta


def snapshot_registry() -> tuple[dict, dict, int]:
    """Copia del registro global, para poder deshacer una recarga fallida.

    Ejecutar el cuerpo de un módulo registra componentes en estas tablas
    globales, y restaurar solo el ``__dict__`` del módulo no las deshace: un
    componente registrado durante una recarga abortada quedaba en el registro
    para siempre, con su id consumido.
    """
    return dict(_registry_by_name), dict(_registry_by_id), _next_id


def restore_registry(state: tuple[dict, dict, int]) -> None:
    """Restaura el registro global tal como estaba antes de la recarga."""
    global _next_id
    by_name, by_id, next_id = state
    _registry_by_name.clear()
    _registry_by_name.update(by_name)
    _registry_by_id.clear()
    _registry_by_id.update(by_id)
    _next_id = next_id


def meta_of(component: type) -> ComponentMeta:
    meta = getattr(component, "__ecs_meta__", None)
    if meta is None:
        raise EcsValidationError(f"{component!r} no es un componente (@component/@tag)")
    return meta


def meta_by_id(cid: ComponentId) -> ComponentMeta:
    return _registry_by_id[cid]


def component(cls: type) -> type:
    """Declara un componente con columnas: cada campo anotado es una columna.

    La clase decorada actúa como portador de valores para spawn (ruta fría);
    el estado real vive en las tablas del mundo.
    """
    annotations = getattr(cls, "__annotations__", {})
    if not annotations:
        raise EcsValidationError(
            f"@component {cls.__qualname__}: sin campos anotados (¿querías @tag?)"
        )
    fields = []
    for name, annotation in annotations.items():
        dtype, shape = _resolve_annotation(name, annotation)
        default = getattr(cls, name, None)
        fields.append(FieldSpec(name, dtype, shape, default))
    qualified = f"{cls.__module__}.{cls.__qualname__}"
    meta = _register(qualified, tuple(fields), False, cls)
    field_names = tuple(f.name for f in fields)

    def __init__(self, **values: object) -> None:
        unknown = set(values) - set(field_names)
        if unknown:
            raise EcsValidationError(
                f"{type(self).__name__}: campos desconocidos {sorted(unknown)}"
            )
        for spec in type(self).__ecs_meta__.fields:
            if spec.name in values:
                setattr(self, spec.name, values[spec.name])
            elif spec.default is not None:
                setattr(self, spec.name, spec.default)
            else:
                raise EcsValidationError(
                    f"{type(self).__name__}: falta el campo {spec.name!r} (sin default)"
                )

    cls.__init__ = __init__
    cls.__ecs_meta__ = meta
    return cls


def tag(cls: type) -> type:
    """Declara un componente sin datos: vive en la firma del arquetipo.

    ``add``/``remove`` de un tag ES una mudanza de arquetipo (enmienda a
    ADR-0004): apto para estados de baja frecuencia, no para churn por frame.
    """
    annotations = getattr(cls, "__annotations__", {})
    if annotations:
        raise EcsValidationError(
            f"@tag {cls.__qualname__}: los tags no llevan campos (usa @component)"
        )
    qualified = f"{cls.__module__}.{cls.__qualname__}"
    meta = _register(qualified, (), True, cls)
    cls.__ecs_meta__ = meta
    return cls
