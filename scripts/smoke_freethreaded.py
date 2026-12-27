"""Comprueba el núcleo y sus dependencias gráficas en CPython 3.14t (ADR-0001)."""

import os
import sys
import sysconfig
import tomllib
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = ("glfw", "numpy", "wgpu")


def check_gil(stage: str) -> None:
    if sys._is_gil_enabled():
        raise RuntimeError(f"GIL activo durante {stage}")


def check_runtime() -> None:
    if sys.implementation.name != "cpython" or not (3, 14, 5) <= sys.version_info < (3, 15):
        raise RuntimeError("se requiere CPython 3.14t desde la versión 3.14.5")
    if sysconfig.get_config_var("Py_GIL_DISABLED") != 1:
        raise RuntimeError("se requiere una compilación de CPython sin GIL")
    check_gil("el arranque")
    if "gil" in sys._xoptions or (not sys.flags.ignore_environment and os.getenv("PYTHON_GIL")):
        raise RuntimeError("ejecutar con -I y sin forzar el GIL")


def check_dependencies() -> None:
    with (ROOT / "uv.lock").open("rb") as source:
        packages = tomllib.load(source)["package"]
    locked = {item["name"]: item["version"] for item in packages}
    prefix = Path(sys.prefix).resolve()
    for name in DEPENDENCIES:
        module = import_module(name)
        check_gil(f"la importación de {name}")
        actual = version(name)
        if actual != locked[name]:
            raise RuntimeError(f"{name} {actual} difiere de uv.lock ({locked[name]})")
        if not Path(module.__file__).resolve().is_relative_to(prefix):
            raise RuntimeError(f"{name} se cargó desde otro entorno. Ejecutar con -I")
        print(f"{name} {actual} cargado sin GIL")


def main() -> int:
    check_runtime()
    print(f"CPython {sys.version.split()[0]}t sin GIL al arrancar")
    check_dependencies()

    # -I excluye el PYTHONPATH del usuario. Usar el motor de este árbol.
    sys.path.insert(0, str(ROOT / "src"))
    import engine.core as core

    check_gil("la importación del núcleo")
    if not Path(core.__file__).resolve().is_relative_to(ROOT / "src"):
        raise RuntimeError("el núcleo no pertenece a este repositorio")
    app = core.Application()
    frames = 0

    def on_frame(dt: float) -> None:
        nonlocal frames
        check_gil("el frame")
        frames += 1

    app.run(on_frame, frames=1)
    check_gil("el cierre")
    if frames != 1 or app.state is not core.AppState.STOPPED:
        raise RuntimeError("el núcleo debe ejecutar un frame y detenerse")
    print("smoke free-threaded OK (GIL inactivo, un frame ejecutado y núcleo detenido)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
