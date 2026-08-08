"""engine.serial — L2: guardado y carga del mundo.

Capa L2: no toca GPU ni ventana. La partida se vuelca desde `World.snapshot()`,
que es la deuda que la Fase 6 dejó nombrada y esta fase paga.
"""

from engine.serial.formato import (
    MAGIC,
    MAGICS_LEGIBLES,
    SaveError,
    SaveInfo,
    checksum,
    load,
    save,
)

__all__ = ["MAGIC", "MAGICS_LEGIBLES", "SaveError", "SaveInfo", "checksum", "load", "save"]
