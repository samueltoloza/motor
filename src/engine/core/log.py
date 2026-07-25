"""Logging del motor (L1) — capa fina sobre la stdlib.

Todo logger del motor cuelga del namespace ``motor`` para que una aplicación
anfitriona pueda silenciarlo o redirigirlo con una sola línea (coherente con
el contrato «huésped educado» del ADR-0006).
"""

import logging

_ROOT = "motor"
_FORMAT = "%(asctime)s.%(msecs)03d %(levelname)-7s %(name)s · %(message)s"
_DATE_FORMAT = "%H:%M:%S"


def get_logger(name: str) -> logging.Logger:
    """Logger bajo el namespace del motor: ``get_logger("rhi")`` → ``motor.rhi``."""
    return logging.getLogger(f"{_ROOT}.{name}" if name else _ROOT)


def configure_logging(level: int = logging.INFO) -> None:
    """Configura la salida por consola del namespace del motor.

    Idempotente. Solo toca el logger ``motor``, jamás el root del proceso.
    """
    root = logging.getLogger(_ROOT)
    root.setLevel(level)
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_FORMAT, _DATE_FORMAT))
        root.addHandler(handler)
        root.propagate = False
