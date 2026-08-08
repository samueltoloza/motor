"""engine.native — la frontera del Nivel C (subsistema 16 de la Fase 11).

Es el **único** módulo del motor que importa `ctypes` y el único que sabe dónde
vive la biblioteca. Todo lo demás pide capacidades a través de aquí, y
`tests/test_layering.py` lo impone igual que impone que wgpu no escape de L0.

Lo que este módulo garantiza, y que es la mitad de la razón de existir:

- **El motor funciona sin la biblioteca.** Si no está, `disponible()` devuelve
  `False` y quien la pida recibe `None`. Nadie lanza, nadie se cae, y el camino
  de numpy sigue siendo la referencia (ADR-0002: el fallback en Python puro se
  mantiene como referencia y como test).
- **Un fallo de carga no se traga.** Si la biblioteca **está** pero no carga —ABI
  incompatible, dependencia ausente, arquitectura equivocada—, eso no es
  degradación: es un error de instalación, y se publica en `motivo()` en vez de
  fingir que no había nada.

La distinción importa: «no hay biblioteca» es un estado normal y silencioso;
«hay biblioteca y no carga» es un fallo que alguien tiene que ver.
"""

import ctypes
import threading
from pathlib import Path

#: Nombre del artefacto por plataforma. Hoy solo Windows tiene construcción
#: (`scripts/build_native.py`); el resto degrada a numpy sin ruido.
_NOMBRES = {
    "win32": "motor_native.dll",
    "linux": "libmotor_native.so",
    "darwin": "libmotor_native.dylib",
}

_candado = threading.Lock()
_estado: dict[str, object] = {"cargado": False, "lib": None, "motivo": "", "ruta": None}


def _plataforma() -> str:
    import sys

    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def ruta_esperada() -> Path:
    """Dónde se busca la biblioteca. Junto al módulo que la usa."""
    return Path(__file__).resolve().parent / _NOMBRES.get(_plataforma(), "motor_native.so")


def _cargar() -> None:
    """Intenta cargar una vez. Idempotente y con candado: el motor puede
    preguntarlo desde varios hilos durante el arranque."""
    if _estado["cargado"]:
        return
    ruta = ruta_esperada()
    _estado["ruta"] = ruta
    if not ruta.exists():
        _estado.update(
            cargado=True,
            lib=None,
            motivo=(
                f"no hay biblioteca nativa en {ruta.name}: el motor usa el camino "
                f"de numpy. Constrúyela con `python scripts/build_native.py`"
            ),
        )
        return
    try:
        lib = ctypes.CDLL(str(ruta))
    except OSError as exc:
        # La biblioteca EXISTE y no carga: eso no es degradación, es una
        # instalación rota. Se deja el motivo a la vista.
        _estado.update(
            cargado=True,
            lib=None,
            motivo=f"la biblioteca {ruta.name} existe pero no carga: {exc}",
        )
        return
    _estado.update(cargado=True, lib=lib, motivo="ok")


def disponible() -> bool:
    """`True` si hay biblioteca cargada y utilizable."""
    with _candado:
        _cargar()
        return _estado["lib"] is not None


def biblioteca():
    """La `CDLL` cargada, o `None`. **Solo `engine.native.*` debería llamarla.**"""
    with _candado:
        _cargar()
        return _estado["lib"]


def motivo() -> str:
    """Por qué no está disponible, para publicarlo en un informe o un log."""
    with _candado:
        _cargar()
        return str(_estado["motivo"])


def reiniciar() -> None:
    """Olvida el estado de carga. **Solo para tests**, que necesitan simular
    una máquina sin biblioteca renombrando el artefacto (criterio C6)."""
    with _candado:
        _estado.update(cargado=False, lib=None, motivo="", ruta=None)


__all__ = ["biblioteca", "disponible", "motivo", "reiniciar", "ruta_esperada"]
