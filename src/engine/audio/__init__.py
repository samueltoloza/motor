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

from engine.audio.decode import (
    INT16_SCALE,
    SampleRateMismatch,
    UnsupportedAudioFormat,
    load_wav,
    save_wav,
    to_mono,
)
from engine.audio.device import AudioDevice, NullDevice, SounddeviceDevice
from engine.audio.listener import (
    D0,
    Listener,
    gain_by_distance,
    gains_by_distance,
)
from engine.audio.mixer import BLOQUE, FRECUENCIA, PROFUNDIDAD, AudioRing, Mixer, Voice, tono
from engine.audio.ogg import OggStream, load_ogg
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
    "INT16_SCALE",
    "PROFUNDIDAD",
    "AudioDevice",
    "AudioRing",
    "Listener",
    "Mixer",
    "NullDevice",
    "OggStream",
    "SampleRateMismatch",
    "SounddeviceDevice",
    "UnsupportedAudioFormat",
    "Voice",
    "azimut_de_bloque",
    "azimut_de_ganancias",
    "gain_by_distance",
    "gains_by_distance",
    "ganancias",
    "ganancias_lineales",
    "load_ogg",
    "load_wav",
    "potencia_db",
    "save_wav",
    "to_mono",
    "tono",
]
