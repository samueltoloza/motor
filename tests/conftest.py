"""Configuración de pytest.

Los tests ``gpu``/``window`` requieren adaptador o escritorio reales; se
saltan salvo que se pida explícitamente con ``--hardware`` (CI headless los
omite, la máquina de desarrollo los ejecuta).
"""

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--hardware",
        action="store_true",
        default=False,
        help="ejecuta también los tests marcados gpu/window (requieren GPU y escritorio)",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--hardware"):
        return
    skip = pytest.mark.skip(reason="requiere hardware; ejecutar con --hardware")
    for item in items:
        if "gpu" in item.keywords or "window" in item.keywords:
            item.add_marker(skip)
