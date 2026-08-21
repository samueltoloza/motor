"""engine.native — la frontera del Nivel C (subsistema 16 de la Fase 11).

Es el **único** módulo del motor que importa `ctypes` y el único que sabe dónde
vive la library. Todo lo demás pide capacidades a través de aquí, y
`tests/test_layering.py` lo impone igual que impone que wgpu no escape de L0.

Lo que este módulo garantiza, y que es la mitad de la razón de existir:

- **El motor funciona sin la library.** Si no está, `available()` devuelve
  `False` y quien la pida recibe `None`. Nadie lanza, nadie se cae, y el camino
  de numpy sigue siendo la referencia (ADR-0002: el fallback en Python puro se
  mantiene como referencia y como test).
- **Un fallo de carga no se traga.** Si la library **está** pero no carga —ABI
  incompatible, dependencia ausente, arquitectura equivocada—, eso no es
  degradación: es un error de instalación, y se publica en `reason()` en vez de
  fingir que no había nada.

La distinción importa: «no hay library» es un estado normal y silencioso;
«hay library y no carga» es un fallo que alguien tiene que ver.
"""

import ctypes
import os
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
_state: dict[str, object] = {"loaded": False, "lib": None, "reason": "", "path": None}


def _plataforma() -> str:
    import sys

    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def expected_path() -> Path:
    """Dónde se busca la library. Junto al módulo que la usa."""
    return Path(__file__).resolve().parent / _NOMBRES.get(_plataforma(), "motor_native.so")


#: Política de espera de OpenMP. **`PASSIVE`, y se pone antes de cargar.**
#:
#: Con la política por omisión —espera activa— los hilos que llegan pronto a la
#: barrera **queman CPU girando** en vez de dormir. Eso hace dos daños a la vez:
#: encarece el frame y contamina el suelo intercalado con el que el motor se
#: mide, porque el suelo comparte máquina con la física.
#:
#: Medido en el panel de la Fase 18: sin `PASSIVE`, el barrido de 1/2/4/8 hilos
#: abre **×2,21** en el frame y **×2,09** en la física, contra un control nulo de
#: **×1,20**. Lo que NO está demostrado —y por eso no se escribe como logro— es
#: que `PASSIVE` iguale cuatro hilos a uno: ese efecto quedó por debajo del
#: control nulo del arnés.
#:
#: Se respeta un valor puesto desde fuera: los bancos necesitan medir el brazo
#: contrario, y un motor que pisa la variable del que mide no se puede medir.
POLITICA_DE_ESPERA = "PASSIVE"


def _politica_de_espera() -> None:
    """Fija `OMP_WAIT_POLICY` **antes** de que se cargue la biblioteca.

    El runtime de OpenMP lee la variable **al inicializarse**, y se inicializa
    con la `.dll`. Después ya no sirve de nada: dentro de un proceso no se puede
    alternar, que es también la razón por la que este frente se mide entre
    procesos y no pareado intra-proceso (excepción declarada a la §4.2).
    """
    os.environ.setdefault("OMP_WAIT_POLICY", POLITICA_DE_ESPERA)


def _cargar() -> None:
    """Intenta cargar una vez. Idempotente y con candado: el motor puede
    preguntarlo desde varios hilos durante el arranque."""
    if _state["loaded"]:
        return
    path = expected_path()
    _state["path"] = path
    if not path.exists():
        _state.update(
            loaded=True,
            lib=None,
            reason=(
                f"no hay biblioteca nativa en {path.name}: el motor usa el camino "
                f"de numpy. Constrúyela con `python scripts/build_native.py`"
            ),
        )
        return
    _politica_de_espera()
    try:
        lib = ctypes.CDLL(str(path))
    except OSError as exc:
        # La library EXISTE y no carga: eso no es degradación, es una
        # instalación rota. Se deja el reason a la vista.
        _state.update(
            loaded=True,
            lib=None,
            reason=f"la library {path.name} existe pero no carga: {exc}",
        )
        return
    _state.update(loaded=True, lib=lib, reason="ok")


def available() -> bool:
    """`True` si hay library cargada y utilizable."""
    with _candado:
        _cargar()
        return _state["lib"] is not None


def library():
    """La `CDLL` cargada, o `None`. **Solo `engine.native.*` debería llamarla.**"""
    with _candado:
        _cargar()
        return _state["lib"]


def reason() -> str:
    """Por qué no está available, para publicarlo en un informe o un log."""
    with _candado:
        _cargar()
        return str(_state["reason"])


def reset_native() -> None:
    """Olvida el estado de carga. **Solo para tests**, que necesitan simular
    una máquina sin library renombrando el artefacto (criterio C6)."""
    with _candado:
        _state.update(loaded=False, lib=None, reason="", path=None)


__all__ = [
    "POLITICA_DE_ESPERA",
    "available",
    "expected_path",
    "library",
    "reason",
    "reset_native",
]
