"""Tests del PluginRegistry (L1)."""

import pytest

from engine.core import PluginError, PluginInfo, PluginRegistry


class FakePlugin:
    def __init__(self, name: str, requires: tuple[str, ...] = (), log: list | None = None):
        self._info = PluginInfo(name=name, requires=requires)
        self._log = log if log is not None else []

    @property
    def info(self) -> PluginInfo:
        return self._info

    def activate(self, app: object) -> None:
        self._log.append(("on", self._info.name))

    def deactivate(self, app: object) -> None:
        self._log.append(("off", self._info.name))


class TestPluginRegistry:
    def test_orden_topologico(self) -> None:
        reg = PluginRegistry()
        reg.register(FakePlugin("render", requires=("core",)))
        reg.register(FakePlugin("core"))
        reg.register(FakePlugin("editor", requires=("render", "core")))
        assert reg.resolve_order() == ["core", "render", "editor"]

    def test_activacion_y_desactivacion_en_orden_inverso(self) -> None:
        log: list = []
        reg = PluginRegistry()
        reg.register(FakePlugin("b", requires=("a",), log=log))
        reg.register(FakePlugin("a", log=log))
        reg.activate_all(app=None)
        reg.deactivate_all(app=None)
        assert log == [("on", "a"), ("on", "b"), ("off", "b"), ("off", "a")]

    def test_dependencia_ausente(self) -> None:
        reg = PluginRegistry()
        reg.register(FakePlugin("render", requires=("no-existe",)))
        with pytest.raises(PluginError, match="dependencia ausente"):
            reg.resolve_order()

    def test_ciclo(self) -> None:
        reg = PluginRegistry()
        reg.register(FakePlugin("a", requires=("b",)))
        reg.register(FakePlugin("b", requires=("a",)))
        with pytest.raises(PluginError, match="ciclo"):
            reg.resolve_order()

    def test_duplicado(self) -> None:
        reg = PluginRegistry()
        reg.register(FakePlugin("a"))
        with pytest.raises(PluginError, match="duplicado"):
            reg.register(FakePlugin("a"))

    def test_fallo_de_activacion_hace_rollback_de_los_ya_activados(self) -> None:
        log: list = []

        class Boom(FakePlugin):
            def activate(self, app: object) -> None:
                raise RuntimeError("boom")

        reg = PluginRegistry()
        reg.register(FakePlugin("a", log=log))
        reg.register(Boom("b", requires=("a",), log=log))
        with pytest.raises(RuntimeError, match="boom"):
            reg.activate_all(app=None)
        # a se activó y fue desactivado por el rollback; nada queda colgado
        assert log == [("on", "a"), ("off", "a")]

    def test_deactivate_que_falla_no_detiene_el_apagado(self) -> None:
        log: list = []

        class BadOff(FakePlugin):
            def deactivate(self, app: object) -> None:
                raise RuntimeError("fallo de limpieza")

        reg = PluginRegistry()
        reg.register(FakePlugin("a", log=log))
        reg.register(BadOff("b", requires=("a",), log=log))
        reg.activate_all(app=None)
        reg.deactivate_all(app=None)  # no propaga
        # b falló al desactivar, pero a fue desactivado igualmente
        assert ("off", "a") in log
