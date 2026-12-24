"""Dispositivo de audio (L0) — la frontera, y su doble sin hardware.

`AudioDevice` es la interfaz que exige la Constitución §2 para toda entrada de
Nivel A: el resto del motor no ve `sounddevice` ni PortAudio, ve esto. El día
que el backend cambie —SDL3, miniaudio, WASAPI directo— cambia una clase.

`NullDevice` no es un mock de conveniencia: es el **brazo nulo** que el criterio
C4 exige. El suelo de plazo de esta máquina no es estacionario —el panel midió
6,0230 % de bloques perdidos en un proceso ocioso y 0,0000 % en la repetición
inmediata—, así que sin un brazo que mida el suelo de la misma corrida, el ruido
de la plataforma se le imputa entero al motor.
"""

import threading
import time
from abc import ABC, abstractmethod

import numpy as np

from engine.audio.mixer import BLOQUE, FRECUENCIA, AudioRing


class AudioDevice(ABC):
    """Consume bloques de un `AudioRing`. Nada más entra por aquí."""

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @property
    @abstractmethod
    def bloques_consumidos(self) -> int: ...

    @property
    @abstractmethod
    def underruns(self) -> int:
        """Bloques que el dispositivo pidió y no había. **Se publica siempre.**"""


class NullDevice(AudioDevice):
    """Consume al ritmo del reloj, sin hardware. Mide el plazo, no el sonido.

    El hilo se despierta cada `bloque/sr` segundos y pide un bloque. Es
    exactamente la geometría del callback real —mismo plazo, mismo consumidor— y
    corre en CI, donde no hay tarjeta de sonido.
    """

    __slots__ = ("_anillo", "_bloque", "_consumidos", "_hilo", "_parar", "_retrasos", "_sr", "_tmp")

    def __init__(self, anillo: AudioRing, *, sr: int = FRECUENCIA) -> None:
        self._anillo = anillo
        self._sr = int(sr)
        self._bloque = anillo.bloque
        self._tmp = np.zeros((self._bloque, 2), dtype=np.float32)
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        self._consumidos = 0
        self._retrasos: list[float] = []

    @property
    def plazo_s(self) -> float:
        return self._bloque / self._sr

    @property
    def bloques_consumidos(self) -> int:
        return self._consumidos

    @property
    def underruns(self) -> int:
        return self._anillo.underruns

    @property
    def retrasos_ms(self) -> np.ndarray:
        """Cuánto se pasó cada despertar del plazo. El suelo de la corrida."""
        return np.array(self._retrasos, dtype=np.float64)

    def start(self) -> None:
        if self._hilo is not None:
            raise RuntimeError("el dispositivo ya está sonando")
        self._parar.clear()
        hilo = threading.Thread(target=self._bucle, name="audio-null", daemon=True)
        hilo.start()
        self._hilo = hilo

    def stop(self) -> None:
        if self._hilo is None:
            return
        self._parar.set()
        self._hilo.join()
        self._hilo = None

    def _bucle(self) -> None:
        plazo = self.plazo_s
        siguiente = time.perf_counter() + plazo
        while not self._parar.is_set():
            ahora = time.perf_counter()
            # Espera interrumpible para no dejar un consumidor tras el cierre.
            if siguiente > ahora and self._parar.wait(siguiente - ahora):
                break
            self._retrasos.append((time.perf_counter() - siguiente) * 1e3)
            # La ruta del callback real, entera: una copia y dos enteros.
            self._anillo.pop(self._tmp)
            self._consumidos += 1
            siguiente += plazo


class SounddeviceDevice(AudioDevice):
    """El dispositivo real (PortAudio vía `sounddevice`), importado en perezoso.

    El import va dentro de `start()` **a propósito**: `engine.audio` tiene que
    poder importarse y probarse en una máquina sin tarjeta de sonido, que es la
    condición para que el criterio C4 corra en CI.

    El callback **solo copia**: `AudioRing.pop` sobre el búfer de salida. Ni
    mezcla, ni asigna, ni toca el recolector.
    """

    __slots__ = ("_anillo", "_consumidos", "_flujo", "_sr")

    def __init__(self, anillo: AudioRing, *, sr: int = FRECUENCIA) -> None:
        self._anillo = anillo
        self._sr = int(sr)
        self._flujo = None
        self._consumidos = 0

    @property
    def bloques_consumidos(self) -> int:
        return self._consumidos

    @property
    def underruns(self) -> int:
        return self._anillo.underruns

    def start(self) -> None:
        import sounddevice

        def callback(salida, marcos, tiempo, estado) -> None:
            self._anillo.pop(salida)
            self._consumidos += 1

        self._flujo = sounddevice.OutputStream(
            samplerate=self._sr,
            blocksize=self._anillo.bloque,
            channels=2,
            dtype="float32",
            callback=callback,
        )
        self._flujo.start()

    def stop(self) -> None:
        if self._flujo is not None:
            flujo = self._flujo
            self._flujo = None
            try:
                flujo.stop()
            finally:
                flujo.close()


__all__ = ["BLOQUE", "AudioDevice", "NullDevice", "SounddeviceDevice"]
