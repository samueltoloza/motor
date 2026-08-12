"""engine.serial — L2: guardado y carga del mundo.

Capa L2: no toca GPU ni ventana. La partida se vuelca desde `World.snapshot()`,
que es la deuda que la Fase 6 dejó nombrada y esta fase paga.
"""

from engine.serial.arena import (
    ScratchArena,
    ScratchArenaMismatch,
    block_nbytes,
)
from engine.serial.formato import (
    MAGIC,
    MAGICS_LEGIBLES,
    SaveError,
    SaveInfo,
    checksum,
    load,
    save,
)
from engine.serial.scratch import (
    ModuleScratch,
    ScratchMismatch,
    registered,
    restore_all,
    snapshot_all,
)

__all__ = [
    "MAGIC",
    "MAGICS_LEGIBLES",
    "ModuleScratch",
    "SaveError",
    "SaveInfo",
    "ScratchArena",
    "ScratchArenaMismatch",
    "ScratchMismatch",
    "block_nbytes",
    "checksum",
    "load",
    "registered",
    "restore_all",
    "save",
    "snapshot_all",
]
