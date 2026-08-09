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


def _firma_y_campos(carriers: tuple[object, ...]) -> tuple[frozenset, dict]:
    """Comprueba que los carriers son componentes y no se repiten.

    Repetir un componente es el error silencioso de esta API: el último gana y
    el primero desaparece sin decir nada, que sobre un prefab de doce
    componentes es imposible de ver leyendo.
    """
    vistos: dict = {}
    for carrier in carriers:
        cid = meta_of(type(carrier)).id
        if cid in vistos:
            raise EcsValidationError(
                f"prefab: el componente {meta_by_id(cid).qualified_name} está dos veces"
            )
        vistos[cid] = carrier
    return frozenset(vistos), vistos


def _difundir(valor, n: int, forma: tuple, prefab: str, campo: str):
    """El valor del molde, extendido a `n` filas.

    Es la diferencia entre un prefab y una llamada a `spawn_batch`. Un campo
    vectorial declarado como `(0., 0., 0.)` **no** es una columna de tres filas,
    pero `spawn_batch` no puede saberlo: ve algo con `__len__` de 3 y lo compara
    con `(n, 3)`. El prefab sí lo sabe, porque conoce la forma del campo.

    Un escalar sobre un campo escalar se deja pasar tal cual: `spawn_batch` ya
    lo difunde, y materializarlo aquí sería asignar `n` valores para nada.
    """
    if not forma:
        largo = getattr(valor, "__len__", None)
        return valor if largo is None else np.asarray(valor)
    objetivo = (n, *forma)
    a = np.asarray(valor)
    if a.shape == objetivo:
        return a
    try:
        # `copy()` y no la vista: `broadcast_to` devuelve solo lectura con
        # stride 0, y una columna del ECS tiene que ser escribible y contigua.
        return np.broadcast_to(a, objetivo).copy()
    except ValueError as exc:
        raise EcsValidationError(
            f"{prefab}.{campo}: forma {a.shape} no se puede difundir a {objetivo}"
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
        _firma_y_campos(self.carriers)

    @property
    def signature(self) -> frozenset:
        """El arquetipo que producirá. Conocido **sin crear nada**."""
        return _firma_y_campos(self.carriers)[0]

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
        base = dict(_firma_y_campos(self.carriers)[1])
        for carrier in carriers:
            base[meta_of(type(carrier)).id] = carrier
        return Prefab(name=self.name, carriers=tuple(base.values()))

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
        _, por_cid = _firma_y_campos(self.carriers)
        dueño: dict[str, int] = {}
        for cid in por_cid:
            for f in meta_by_id(cid).fields:
                if f.name in dueño:
                    raise EcsValidationError(
                        f"{self.name}: el campo {f.name!r} está en "
                        f"{meta_by_id(dueño[f.name]).qualified_name} y en "
                        f"{meta_by_id(cid).qualified_name}; usa un override por "
                        "componente construyendo el prefab con `with_`"
                    )
                dueño[f.name] = cid
        pendientes = set(overrides) - set(dueño)
        if pendientes:
            raise EcsValidationError(
                f"{self.name}: {sorted(pendientes)} no son campos de {list(self.component_names)}"
            )
        finales = []
        for cid, carrier in por_cid.items():
            campos = {f.name: f.shape for f in meta_by_id(cid).fields}
            cambios = {}
            for name, forma in campos.items():
                valor = overrides.get(name, getattr(carrier, name))
                cambios[name] = _difundir(valor, n, forma, self.name, name)
            finales.append(type(carrier)(**cambios) if cambios else carrier)
        return world.spawn_batch(n, *finales)


@dataclass(frozen=True, slots=True)
class SceneEntry:
    """Cuántas de un prefab, y con qué valores."""

    prefab: Prefab
    count: int = 1
    overrides: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.count <= 0:
            raise EcsValidationError(
                f"{self.prefab.name}: count={self.count}. Una entrada que no crea "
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
        vistos: list[frozenset] = []
        for e in self.entries:
            if e.prefab.signature not in vistos:
                vistos.append(e.prefab.signature)
        return tuple(vistos)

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
        salida: dict[str, np.ndarray] = {}
        for e in self.entries:
            ids = e.prefab.spawn(world, e.count, **e.overrides)
            previo = salida.get(e.prefab.name)
            salida[e.prefab.name] = ids if previo is None else np.concatenate([previo, ids])
        return salida


__all__ = ["Prefab", "Scene", "SceneEntry"]
