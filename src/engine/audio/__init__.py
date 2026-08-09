"""engine.audio — audio espacial (subsistema 4 de la Fase 10).

Tres piezas y una frontera:

- `panning` (L2) — la ley de panorama y su decodificador, teoría cerrada y sin
  dependencias. Es contra esto contra lo que mide el criterio C4.
- `mixer` (L2) — voces, mezcla vectorizada y el anillo de bloques.
- `device` (L0) — `AudioDevice` y sus dos implementaciones: el `NullDevice`, que
  es el **brazo nulo** del criterio, y `SounddeviceDevice`, que es el hardware.

Importar este paquete **no importa `sounddevice`**: el backend entra al abrir el
flujo. Es lo que permite medir el audio en una máquina sin tarjeta.
"""

from engine.audio.device import AudioDevice, NullDevice, SounddeviceDevice
from engine.audio.listener import (
    D0,
    Listener,
    ganancia_por_distancia,
    ganancias_por_distancia,
)
from engine.audio.mixer import BLOQUE, FRECUENCIA, PROFUNDIDAD, AudioRing, Mixer, Voice, tono
from engine.audio.panning import (
    AZIMUT_MAX,
    AZIMUT_MIN,
    azimut_de_bloque,
    azimut_de_ganancias,
    ganancias,
    ganancias_lineales,
    potencia_db,
)

__all__ = [
    "AZIMUT_MAX",
    "AZIMUT_MIN",
    "BLOQUE",
    "D0",
    "FRECUENCIA",
    "PROFUNDIDAD",
    "AudioDevice",
    "AudioRing",
    "Listener",
    "Mixer",
    "NullDevice",
    "SounddeviceDevice",
    "Voice",
    "azimut_de_bloque",
    "azimut_de_ganancias",
    "ganancia_por_distancia",
    "ganancias",
    "ganancias_lineales",
    "ganancias_por_distancia",
    "potencia_db",
    "tono",
]
