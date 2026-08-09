"""Prefabs y escenas (subsistema 25 de la Fase 11).

La otra mitad del 25, después de `World.clear()` y el reciclado de índices. Un
**prefab** es la descripción de una entidad; una **escena**, una lista ordenada
de cuántas de cada una hay que crear.

## Qué compra esto sobre llamar a `spawn_batch`

Tres cosas, y ninguna es azúcar:

1. **Valida al declarar, no al crear.** Un campo mal escrito en un prefab falla
   cuando se construye el prefab —al importar el módulo de la escena— y no en
   mitad del primer frame de una partida. `spawn_batch` ya valida, pero lo hace
   cada vez y sobre datos que a esas alturas vienen de sitios distintos.
2. **La escena es DATO.** Se puede recorrer, contar, comparar y volcar sin
   ejecutarla. Una escena que es una función no se puede inspeccionar sin
   correrla, y correr es justo lo que no se quiere hacer para validar.
3. **Carga sobre un mundo limpio, por omisión.** Cargar una escena sobre otra
   sin vaciar es el error que el subsistema 25 existe para hacer imposible, y
   dejarlo a que el llamante se acuerde de `clear()` es dejarlo abierto.

## Los prefabs NO son entidades con padre

No hay jerarquía, ni prefabs que hereden de otros, ni instancias que recuerden
de qué prefab salieron. Se declara aquí en vez de dejarlo sentado: una jerarquía
de prefabs necesita resolución de solapes —qué gana cuando el hijo y el padre
declaran el mismo componente— y esa decisión no se puede tomar bien sin un juego
que la pida. La composición que sí existe es **plana**: `con(...)` devuelve un
prefab nuevo con componentes añadidos o sustituidos, y el resultado es un
prefab normal sin memoria de su origen.
"""

from dataclasses import dataclass, field

import numpy as np

from engine.ecs.components import meta_by_id, meta_of
from engine.ecs.errors import EcsValidationError


def _signature_and_carriers(carriers: tuple[object, ...]) -> tuple[frozenset, dict]:
    """Comprueba que los carriers son componentes y no se repiten.

    Repetir un componente es el error silencioso de esta API: el último gana y
    el primero desaparece sin decir nada, que sobre un prefab de doce
    componentes es imposible de ver leyendo.
    """
    seen: dict = {}
    for carrier in carriers:
        cid = meta_of(type(carrier)).id
        if cid in seen:
            raise EcsValidationError(
                f"prefab: el componente {meta_by_id(cid).qualified_name} está dos veces"
            )
        seen[cid] = carrier
    return frozenset(seen), seen


def _broadcast(value, n: int, shape_: tuple, prefab_name: str, field_name: str):
    """El valor del molde, extendido a `n` filas.

    Es la diferencia entre un prefab y una llamada a `spawn_batch`. Un campo
    vectorial declarado como `(0., 0., 0.)` **no** es una columna de tres filas,
    pero `spawn_batch` no puede saberlo: ve algo con `__len__` de 3 y lo compara
    con `(n, 3)`. El prefab sí lo sabe, porque conoce la forma del campo.

    Un escalar sobre un campo escalar se deja pasar tal cual: `spawn_batch` ya
    lo difunde, y materializarlo aquí sería asignar `n` valores para nada.
    """
    if not shape_:
        largo = getattr(value, "__len__", None)
        return value if largo is None else np.asarray(value)
    target_shape = (n, *shape_)
    a = np.asarray(value)
    if a.shape == target_shape:
        return a
    try:
        # `copy()` y no la vista: `broadcast_to` devuelve solo lectura con
        # stride 0, y una columna del ECS tiene que ser escribible y contigua.
        return np.broadcast_to(a, target_shape).copy()
    except ValueError as exc:
        raise EcsValidationError(
            f"{prefab_name}.{field_name}: forma {a.shape} no se puede difundir a {target_shape}"
        ) from exc


@dataclass(frozen=True, slots=True)
class Prefab:
    """La descripción de una entidad. **Inmutable y validada al construir.**

    `carriers` son instancias de componente con valores escalares: son el
    molde, no los datos de una instancia concreta. Los valores por instancia
    llegan en `spawn(..., **overrides)`.
    """

    name: str
    carriers: tuple[object, ...] = ()

    def __post_init__(self) -> None:
        if not self.name:
            raise EcsValidationError("un prefab sin nombre no se puede diagnosticar")
        if not self.carriers:
            raise EcsValidationError(
                f"prefab {self.name!r} sin componentes: crearía entidades vacías, "
                "que no aparecen en ningún query y no se pueden distinguir de un fallo"
            )
        _signature_and_carriers(self.carriers)

    @property
    def signature(self) -> frozenset:
        """El arquetipo que producirá. Conocido **sin crear nada**."""
        return _signature_and_carriers(self.carriers)[0]

    @property
    def component_names(self) -> tuple[str, ...]:
        return tuple(sorted(meta_by_id(cid).qualified_name for cid in self.signature))

    def with_(self, *carriers: object) -> Prefab:
        """Un prefab nuevo con esos componentes añadidos o **sustituidos**.

        Composición plana: el resultado no recuerda de dónde salió. Sustituir y
        no fusionar es deliberado — fusionar campo a campo obligaría a decidir
        qué pasa con los que el nuevo no menciona, y esa decisión es la que
        convierte una utilidad en un sistema de herencia.
        """
        merged = dict(_signature_and_carriers(self.carriers)[1])
        for carrier in carriers:
            merged[meta_of(type(carrier)).id] = carrier
        return Prefab(name=self.name, carriers=tuple(merged.values()))

    def spawn(self, world, n: int = 1, **overrides) -> np.ndarray:
        """Crea `n` entidades. Devuelve los Entity `(n,)`.

        `overrides` va por **campo**, no por componente: `spawn(w, 3, xyz=...)`.
        Se resuelve contra los campos de los componentes del prefab, y un campo
        que no exista o que exista en dos componentes a la vez es un error —el
        segundo caso porque «el que salga primero» no es una regla, es una
        casualidad del orden de declaración.
        """
        if n <= 0:
            raise EcsValidationError(f"{self.name}: n inválido {n}")
        _, by_cid = _signature_and_carriers(self.carriers)
        owner: dict[str, int] = {}
        for cid in by_cid:
            for f in meta_by_id(cid).fields:
                if f.name in owner:
                    raise EcsValidationError(
                        f"{self.name}: el campo {f.name!r} está en "
                        f"{meta_by_id(owner[f.name]).qualified_name} y en "
                        f"{meta_by_id(cid).qualified_name}; usa un override por "
                        "componente construyendo el prefab con `with_`"
                    )
                owner[f.name] = cid
        unknown = set(overrides) - set(owner)
        if unknown:
            raise EcsValidationError(
                f"{self.name}: {sorted(unknown)} no son campos de {list(self.component_names)}"
            )
        final = []
        for cid, carrier in by_cid.items():
            fields_ = {f.name: f.shape for f in meta_by_id(cid).fields}
            changes = {}
            for name, shape_ in fields_.items():
                value = overrides.get(name, getattr(carrier, name))
                changes[name] = _broadcast(value, n, shape_, self.name, name)
            final.append(type(carrier)(**changes) if changes else carrier)
        return world.spawn_batch(n, *final)


@dataclass(frozen=True, slots=True)
class SceneEntry:
    """Cuántas de un prefab, y con qué valores."""

    prefab_name: Prefab
    count: int = 1
    overrides: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.count <= 0:
            raise EcsValidationError(
                f"{self.prefab_name.name}: count={self.count}. Una entrada que no crea "
                "nada es casi siempre una escena a medio editar, no una intención"
            )


@dataclass(frozen=True, slots=True)
class Scene:
    """Una escena: entradas en orden. **Dato, no función.**

    El orden importa y se conserva: los identificadores que devuelve `load` van
    en él, y un juego que guarde referencias por posición depende de eso.
    """

    name: str
    entries: tuple[SceneEntry, ...] = ()

    @property
    def entity_count(self) -> int:
        """Cuántas entidades creará. **Sin crearlas**, que es el punto."""
        return sum(e.count for e in self.entries)

    @property
    def signatures(self) -> tuple[frozenset, ...]:
        """Los arquetipos que tocará, en orden y sin repetir."""
        seen: list[frozenset] = []
        for e in self.entries:
            if e.prefab_name.signature not in seen:
                seen.append(e.prefab_name.signature)
        return tuple(seen)

    def load(self, world, *, clear: bool = True) -> dict[str, np.ndarray]:
        """Carga la escena. Devuelve los Entity por nombre de prefab.

        `clear=True` por omisión: cargar una escena sobre otra sin vaciar es el
        error que este subsistema existe para hacer imposible, y dejarlo a que
        el llamante se acuerde es dejarlo abierto. Se puede pedir `False`
        explícitamente para componer dos escenas a propósito.

        Dos entradas del mismo prefab **se concatenan** bajo su nombre en vez de
        pisarse. Pisarse sería perder entidades vivas del diccionario de vuelta
        sin que nada fallase.
        """
        if clear:
            world.clear()
        out: dict[str, np.ndarray] = {}
        for e in self.entries:
            ids = e.prefab_name.spawn(world, e.count, **e.overrides)
            previous = out.get(e.prefab_name.name)
            out[e.prefab_name.name] = ids if previous is None else np.concatenate([previous, ids])
        return out


__all__ = ["Prefab", "Scene", "SceneEntry"]
