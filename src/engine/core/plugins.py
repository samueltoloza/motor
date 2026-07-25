"""Registro de plugins (L1).

Todo L3+ del motor es un plugin (Arquitectura §3). Esta v1 resuelve lo
esencial: identidad, dependencias y orden de activación determinista. Los
puntos de extensión ricos (sistemas ECS, importers) llegarán con sus capas.
"""

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from engine.core.log import get_logger

_log = get_logger("plugins")


class PluginError(RuntimeError):
    """Dependencia ausente, ciclo o registro duplicado."""


@dataclass(slots=True, frozen=True)
class PluginInfo:
    """Identidad declarativa de un plugin."""

    name: str
    version: str = "0.0.0"
    requires: tuple[str, ...] = field(default_factory=tuple)


@runtime_checkable
class Plugin(Protocol):
    """Contrato mínimo de un plugin del motor."""

    @property
    def info(self) -> PluginInfo: ...

    def activate(self, app: object) -> None:
        """Llamado en orden topológico durante el arranque."""
        ...

    def deactivate(self, app: object) -> None:
        """Llamado en orden inverso durante el apagado."""
        ...


class PluginRegistry:
    """Registra plugins y los activa en orden topológico por dependencias."""

    __slots__ = ("_activation_order", "_plugins")

    def __init__(self) -> None:
        self._plugins: dict[str, Plugin] = {}
        self._activation_order: list[str] = []

    def register(self, plugin: Plugin) -> None:
        name = plugin.info.name
        if name in self._plugins:
            raise PluginError(f"plugin duplicado: {name!r}")
        self._plugins[name] = plugin

    def __contains__(self, name: str) -> bool:
        return name in self._plugins

    def __len__(self) -> int:
        return len(self._plugins)

    def resolve_order(self) -> list[str]:
        """Orden topológico determinista (DFS estable por nombre de registro)."""
        resolved: list[str] = []
        state: dict[str, int] = {}  # 1 = en pila, 2 = resuelto

        def visit(name: str, chain: tuple[str, ...]) -> None:
            mark = state.get(name)
            if mark == 2:
                return
            if mark == 1:
                cycle = " → ".join((*chain, name))
                raise PluginError(f"ciclo de dependencias: {cycle}")
            plugin = self._plugins.get(name)
            if plugin is None:
                raise PluginError(f"dependencia ausente: {name!r} (requerida por {chain[-1]!r})")
            state[name] = 1
            for dep in plugin.info.requires:
                visit(dep, (*chain, name))
            state[name] = 2
            resolved.append(name)

        for name in self._plugins:
            visit(name, ())
        return resolved

    def activate_all(self, app: object) -> None:
        """Activa en orden topológico. Si un plugin falla, desactiva en orden
        inverso los ya activados (rollback) y re-lanza la excepción original:
        nunca quedan plugins activados sin registro."""
        order = self.resolve_order()
        activated: list[str] = []
        try:
            for name in order:
                _log.debug("activando plugin %s", name)
                self._plugins[name].activate(app)
                activated.append(name)
        except BaseException:
            self._activation_order = activated
            self.deactivate_all(app)
            raise
        self._activation_order = activated

    def deactivate_all(self, app: object) -> None:
        """Desactiva en orden inverso. Un ``deactivate`` que falla se registra
        y NO detiene el apagado de los demás: la limpieza es best-effort por
        contrato — un plugin roto no debe poder filtrar los recursos del resto
        ni enmascarar la excepción que originó el apagado."""
        for name in reversed(self._activation_order):
            _log.debug("desactivando plugin %s", name)
            try:
                self._plugins[name].deactivate(app)
            except Exception:
                _log.exception("fallo desactivando el plugin %s; continúo con el resto", name)
        self._activation_order = []
