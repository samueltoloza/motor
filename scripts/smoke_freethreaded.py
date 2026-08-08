"""Smoke del build free-threaded (ADR-0001: se valida desde el día 1, no bloquea).

ALCANCE LIMITADO Y DECLARADO: el build free-threaded más nuevo que uv ofrece hoy
es 3.14.3t, una versión que la Constitución §3 **prohíbe** como base (su GC
incremental fue revertido en 3.14.5). Por eso este smoke valida únicamente
**compatibilidad de ecosistema** —que los wheels cargan y que el GIL sigue
desactivado— y NO dice nada del comportamiento del GC ni de los presupuestos.
Cuando exista un 3.14.5t o superior, elevar a aserción dura.
"""

import sys


def main() -> int:
    assert not sys._is_gil_enabled(), "el build free-threaded arrancó con GIL activo"
    if sys.version_info[:3] < (3, 14, 5):
        print(
            f"AVISO: {sys.version.split()[0]}t está prohibida por Constitución §3 "
            f"(GC incremental revertido en 3.14.5). Este smoke solo valida "
            f"compatibilidad de ecosistema, no comportamiento de GC."
        )

    # El stack completo debe importar sin reactivar el GIL.
    import glfw  # noqa: F401
    import numpy  # noqa: F401
    import wgpu  # noqa: F401

    assert not sys._is_gil_enabled(), "una dependencia reactivó el GIL al importarse"

    import engine.core as core

    app = core.Application()
    app.request_stop()
    app.run(lambda dt: None)
    print("smoke free-threaded OK (GIL off tras importar numpy/glfw/wgpu, core funcional)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
