"""Recarga de código de gameplay en caliente (L2).

Esta es la promesa central del nicho (Constitución §1) y la pieza donde la
Fase 3 cobra sus dividendos: **el estado del ECS vive en columnas y la
identidad de componente está anclada al nombre cualificado**, no a la clase.
Por eso recargar un módulo no huerfana las tablas.

Lo que el panel de diseño demostró que NO funciona, y que aquí se corrige:

- «``@system`` vuelve a registrarse con su nueva función» describía un
  mecanismo inexistente. El decorador solo cuelga un atributo; el schedule
  retenía la función **vieja**.
- Peor: ``fn.__globals__`` **es** ``module.__dict__``, así que tras recargar
  corría el *cuerpo viejo con las constantes nuevas*. Reproducido cambiando
  cuerpo y constante a la vez: el resultado no era ni la versión vieja ni la
  nueva. Una recarga a medias, en silencio.

De ahí la transacción: snapshot → reload → **re-resolver por nombre** →
construir un schedule nuevo → validar → intercambiar. El intercambio es lo
último, y cualquier fallo restaura el estado anterior.
"""

import importlib
import sys
import time
from dataclasses import dataclass, field
from types import ModuleType

from engine.core.log import get_logger

_log = get_logger("assets.reload")


class ReloadError(RuntimeError):
    """La recarga no pudo completarse; el estado anterior quedó restaurado."""


@dataclass(slots=True, frozen=True)
class ReloadReport:
    modules: tuple[str, ...] = ()
    systems_resolved: int = 0
    orphan_components: tuple[str, ...] = ()
    reload_ms: float = 0.0
    rebuild_ms: float = 0.0
    total_ms: float = 0.0
    rolled_back: bool = False
    error: str = ""
    # Sistemas que el módulo recargado declara y el schedule NO tiene, y al
    # revés. La recarga reconstruye el schedule a partir de los targets de
    # **antes**, así que añadir o quitar un `@system` se ignora. Sin estos dos
    # campos eso ocurría con `ok=True`, que es la peor combinación posible:
    # el editor dice que recargó, el sistema nuevo no corre, y no hay señal.
    systems_added: tuple[str, ...] = ()
    systems_removed: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return (
            not self.rolled_back
            and not self.error
            and not self.systems_added
            and not self.systems_removed
        )

    @property
    def systems_changed(self) -> bool:
        """El conjunto de sistemas del módulo ya no es el del schedule."""
        return bool(self.systems_added or self.systems_removed)


def _snapshot(modules: tuple[ModuleType, ...]) -> dict[str, dict]:
    """Copia de los namespaces, para poder deshacer.

    ``importlib.reload`` reutiliza el mismo ``__dict__``, así que si la
    recarga falla a mitad el módulo queda con símbolos mezclados de las dos
    versiones. Esta copia es lo que permite dejarlo exactamente como estaba.
    """
    return {m.__name__: dict(m.__dict__) for m in modules}


def _restore(modules: tuple[ModuleType, ...], snapshot: dict[str, dict]) -> None:
    for module in modules:
        saved = snapshot.get(module.__name__)
        if saved is None:
            continue
        module.__dict__.clear()
        module.__dict__.update(saved)


def topological_order(modules: tuple[ModuleType, ...]) -> tuple[ModuleType, ...]:
    """Ordena los módulos por dependencias internas del propio conjunto.

    ``importlib.reload`` no es transitivo, así que recargar en orden
    arbitrario reintroduce la mezcla de versiones que la transacción existe
    para evitar: un módulo que ya se recargó puede quedarse con símbolos
    importados de otro que aún no se ha recargado.
    """
    conjunto = {m.__name__: m for m in modules}
    depende_de: dict[str, set[str]] = {}
    for nombre, modulo in conjunto.items():
        referencias = set()
        for valor in vars(modulo).values():
            origen = getattr(valor, "__module__", None)
            if origen in conjunto and origen != nombre:
                referencias.add(origen)
        depende_de[nombre] = referencias

    ordenados: list[ModuleType] = []
    visitados: set[str] = set()

    def visitar(nombre: str, cadena: tuple[str, ...]) -> None:
        if nombre in visitados:
            return
        if nombre in cadena:
            return  # ciclo de imports: se deja el orden de llegada
        for dependencia in sorted(depende_de[nombre]):
            visitar(dependencia, (*cadena, nombre))
        if nombre not in visitados:
            visitados.add(nombre)
            ordenados.append(conjunto[nombre])

    for nombre in conjunto:
        visitar(nombre, ())
    return tuple(ordenados)


def resolve_system(module_name: str, qualname: str):
    """Re-resuelve un sistema por nombre desde ``sys.modules``.

    Es la pieza que faltaba: sin esto el schedule seguiría llamando a la
    función vieja aunque el módulo se hubiera recargado.
    """
    module = sys.modules.get(module_name)
    if module is None:
        raise ReloadError(f"módulo no cargado: {module_name}")
    target = module
    for part in qualname.split("."):
        target = getattr(target, part, None)
        if target is None:
            raise ReloadError(f"no se encontró {qualname} en {module_name} tras recargar")
    spec = getattr(target, "__ecs_system__", None) or getattr(
        getattr(target, "__func__", None), "__ecs_system__", None
    )
    if spec is None:
        raise ReloadError(f"{module_name}.{qualname} ya no es un sistema (@system)")
    return target


def orphan_components(reloaded_modules: tuple[str, ...], world) -> tuple[str, ...]:
    """Componentes con datos vivos que ya nadie define tras la recarga.

    Renombrar o borrar un componente es una edición trivial durante la
    iteración y **pierde datos en silencio**: las entidades se quedan en el
    arquetipo viejo, sin dueño. Esto al menos lo dice en voz alta.
    """
    from engine.ecs.components import _registry_by_name, meta_by_id

    huérfanos: list[str] = []
    poblados = {cid for t in world._tables.values() if t.count for cid in t.columns}
    for name, meta in _registry_by_name.items():
        module = name.rsplit(".", 1)[0] if "." in name else ""
        if not any(module == m or module.startswith(m + ".") for m in reloaded_modules):
            continue
        if meta.id not in poblados:
            continue
        current = sys.modules.get(meta.cls.__module__)
        if current is None:
            continue
        vive = getattr(current, meta.cls.__name__, None)
        if vive is None or getattr(vive, "__ecs_meta__", None) is not meta:
            huérfanos.append(f"{name} (id {meta.id})")
    _ = meta_by_id  # el import documenta de dónde sale la identidad
    return tuple(huérfanos)


class ReloadCheckpoint:
    """Conservar símbolos y clases anteriores mientras se prueba el nuevo plan."""

    __slots__ = ("_bindings", "_modules", "_snapshot")

    def __init__(self):
        self._modules = ()
        self._snapshot = {}
        self._bindings = ()

    def capture(self, modules, snapshot, previous):
        from engine.ecs.components import snapshot_registry

        self._modules = modules
        self._snapshot = snapshot
        current = snapshot_registry()[0]
        self._bindings = tuple(
            (old, current[name])
            for name, old in previous.items()
            if name in current and current[name] is not old
        )

    def restore(self):
        from engine.ecs.components import restore_registry, snapshot_registry

        _restore(self._modules, self._snapshot)
        if self._bindings:
            # Después de arrancar puede haber tablas nuevas. Nunca reciclar sus
            # identificadores ni deshacer registros ajenos a esta recarga.
            by_name, by_id, next_id = snapshot_registry()
            for old, replacement in self._bindings:
                if by_name.get(old.qualified_name) is replacement:
                    by_name[old.qualified_name] = by_id[old.id] = old
            restore_registry((by_name, by_id, next_id))


def reload_modules(
    modules: tuple[ModuleType, ...],
    *,
    world,
    build_schedule,
    checkpoint: ReloadCheckpoint | None = None,
) -> tuple[ReloadReport, object | None]:
    """Recarga módulos y devuelve un schedule nuevo, o restaura todo.

    ``build_schedule(targets)`` recibe la lista de ``(módulo, qualname)`` ya
    re-resueltos y devuelve un ``Schedule`` construido. Se le llama **antes**
    de intercambiar nada: si lanza, el mundo no se ha tocado.
    """
    if world._iter_depth != 0 or world._current_system is not None:
        raise ReloadError("recarga solicitada durante la ejecución de un sistema")

    from engine.ecs.components import restore_registry, snapshot_registry

    modules = topological_order(modules)
    names = tuple(m.__name__ for m in modules)
    snapshot = _snapshot(modules)
    registry_state = snapshot_registry()
    t0 = time.perf_counter()
    try:
        for module in modules:
            importlib.reload(module)
        reload_ms = (time.perf_counter() - t0) * 1e3

        t1 = time.perf_counter()
        schedule = build_schedule()
        rebuild_ms = (time.perf_counter() - t1) * 1e3
    except BaseException as exc:
        _restore(modules, snapshot)
        restore_registry(registry_state)  # el __dict__ no cubre el registro global
        total = (time.perf_counter() - t0) * 1e3
        _log.error("recarga revertida: %s: %s", type(exc).__name__, exc)
        return (
            ReloadReport(
                modules=names,
                total_ms=total,
                rolled_back=True,
                error=f"{type(exc).__name__}: {exc}",
            ),
            None,
        )

    # Se comparan pares (módulo, qualname), no solo el qualname, y **solo contra
    # los módulos recargados**. Comparar un subconjunto contra el total tenía las
    # dos caras del error: recargar lo que devuelve `GameplayWatcher.changed()`
    # —el consumo natural de la API— reportaba como borrados todos los sistemas
    # de los módulos que no se recargaron; y dos sistemas homónimos en módulos
    # distintos colapsaban en una sola entrada, así que borrar uno no se
    # detectaba y **seguía corriendo** con `ok=True`. `system_targets()` ya
    # devuelve el par: la información estaba ahí sin usar.
    recargados = set(names)
    en_schedule = {(mod, qual) for mod, qual in schedule.system_targets() if mod in recargados}
    declarados = declared_systems(modules, snapshot)
    report = ReloadReport(
        modules=names,
        systems_resolved=len(schedule.system_targets()),
        orphan_components=orphan_components(names, world),
        reload_ms=reload_ms,
        rebuild_ms=rebuild_ms,
        total_ms=(time.perf_counter() - t0) * 1e3,
        systems_added=tuple(f"{m}.{q}" for m, q in sorted(declarados - en_schedule)),
        systems_removed=tuple(f"{m}.{q}" for m, q in sorted(en_schedule - declarados)),
    )
    if report.orphan_components:
        _log.warning(
            "componentes huérfanos tras recargar (entidades sin dueño): %s",
            ", ".join(report.orphan_components),
        )
    if report.systems_changed:
        # WARNING y no excepción: el resto de la recarga es válido y el mundo
        # sigue corriendo con los sistemas que había. Lo que no puede pasar es
        # que esto ocurra en silencio y `ok` diga que sí.
        _log.warning(
            "el conjunto de sistemas cambió y la recarga NO lo aplica "
            "(el schedule se reconstruye desde los sistemas de antes): "
            "nuevos sin registrar: %s | registrados que ya no existen: %s. "
            "Para aplicarlo, construye un Schedule nuevo desde el módulo y "
            "asígnalo a engine.schedule y engine.context.schedule.",
            ", ".join(report.systems_added) or "ninguno",
            ", ".join(report.systems_removed) or "ninguno",
        )
    if checkpoint is not None:
        checkpoint.capture(modules, snapshot, registry_state[0])
    return report, schedule


def declared_systems(
    modules: tuple[ModuleType, ...], snapshot: dict[str, dict] | None = None
) -> set[tuple[str, str]]:
    """Los ``@system`` que estos módulos declaran **en su fuente actual**.

    Se mira el atributo que cuelga el decorador, no el nombre: una función
    renombrada es un sistema distinto, y una que pierde el decorador deja de
    serlo. Solo cuentan las funciones **definidas** en el módulo — una importada
    de otro sitio no es suya y contarla produciría falsos «añadidos».

    Con ``snapshot`` (el namespace de antes de recargar) se filtran además los
    **fantasmas**, y esto no es una sutileza: ``importlib.reload`` re-ejecuta el
    módulo sobre el mismo ``__dict__``, así que **un sistema borrado del fuente
    no desaparece del módulo** — sigue ahí, se re-resuelve por nombre sin error y
    **sigue ejecutándose con su cuerpo viejo**. Verificado: tras borrar `frenar`
    del fuente y recargar, `hasattr(modulo, "frenar")` es True.

    La identidad los distingue con precisión: una definición que el nuevo fuente
    ejecuta produce un objeto función **nuevo**, y una que ya no está conserva el
    objeto **idéntico** al de antes. Medido: `mover is antes_mover` → False,
    `frenar is antes_frenar` → True.
    """
    declarados: set[tuple[str, str]] = set()
    for module in modules:
        previo = (snapshot or {}).get(module.__name__, {})
        for nombre, obj in vars(module).items():
            if getattr(obj, "__ecs_system__", None) is None:
                continue
            if getattr(obj, "__module__", None) != module.__name__:
                continue
            if previo.get(nombre) is obj:
                continue  # fantasma: el fuente nuevo ya no lo define
            declarados.add((module.__name__, getattr(obj, "__qualname__", nombre)))
    return declarados


@dataclass(slots=True)
class GameplayWatcher:
    """Vigila los ``.py`` de gameplay por hash de contenido.

    Por hash y no por mtime, por la misma razón que los assets: el mtime
    pierde cambios (medido).
    """

    modules: tuple[ModuleType, ...] = ()
    _hashes: dict[str, str] = field(default_factory=dict)

    def prime(self) -> None:
        for name, digest in self._current().items():
            self._hashes[name] = digest

    def _current(self) -> dict[str, str]:
        from hashlib import blake2b
        from pathlib import Path

        out: dict[str, str] = {}
        for module in self.modules:
            path = getattr(module, "__file__", None)
            if not path:
                continue
            file = Path(path)
            if not file.is_file():
                continue
            out[module.__name__] = blake2b(file.read_bytes(), digest_size=8).hexdigest()
        return out

    def changed(self) -> tuple[ModuleType, ...]:
        """Módulos cuyo contenido cambió desde el último aviso."""
        current = self._current()
        cambiados = [
            m for m in self.modules if current.get(m.__name__) != self._hashes.get(m.__name__)
        ]
        self._hashes.update(current)
        return tuple(cambiados)
