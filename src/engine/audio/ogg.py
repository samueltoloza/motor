"""Lectura progresiva Ogg Vorbis y Opus en el productor de audio."""

import io
from pathlib import Path

import numpy as np

from engine.audio.decode import SampleRateMismatch, UnsupportedAudioFormat
from engine.audio.mixer import FRECUENCIA

_CHUNK = 4096


class OggStream:
    """Fuente de PCM float32 a 48 kHz desde ruta o bytes codificados.

    El consumidor conserva la propiedad de la fuente y debe cerrarla.
    No llamar desde el callback de dispositivo. Las búsquedas hacia atrás
    fuera de caché reabren el archivo para conservar el PCM exacto.
    """

    __slots__ = (
        "_buffer",
        "_end",
        "_file",
        "_source",
        "_start",
        "channels",
        "codec",
        "frames",
        "position",
    )

    def __init__(self, source):
        self._source = source if isinstance(source, bytes) else Path(source).resolve()
        self._file = self._open()
        try:
            self.channels = self._file.channels
            self.codec = self._file.subtype
            self.frames = self._file.frames
            self._buffer = np.empty((2 * _CHUNK, self.channels), np.float32)
            self.position = self._start = self._end = 0
        except BaseException:
            self.close()
            raise

    def _open(self):
        import soundfile as sf

        source = io.BytesIO(self._source) if isinstance(self._source, bytes) else self._source
        try:
            handle = sf.SoundFile(source, mode="r")
        except sf.LibsndfileError as error:
            raise UnsupportedAudioFormat("no se pudo abrir el flujo Ogg") from error
        try:
            if (
                handle.format != "OGG"
                or handle.subtype not in ("VORBIS", "OPUS")
                or handle.channels not in (1, 2)
                or not 0 < handle.frames < 2**53
            ):
                raise UnsupportedAudioFormat("se requiere Ogg Vorbis u Opus mono o estéreo")
            if handle.samplerate != FRECUENCIA:
                raise SampleRateMismatch(
                    f"se esperaban {FRECUENCIA} Hz, llegaron {handle.samplerate}"
                )
        except BaseException:
            handle.close()
            raise
        return handle

    @property
    def cache_bytes(self):
        return self._buffer.nbytes

    def _fill(self):
        # El último paquete Opus puede quedar recortado al cruzarlo con
        # varias lecturas. Procesar la cola completa de una sola vez.
        remaining = self.frames - self._end
        count = remaining if remaining <= 2 * _CHUNK else _CHUNK
        block = self._file.read(out=self._buffer[:count], always_2d=True)
        if count == 0 or len(block) != count or not np.isfinite(block).all():
            raise UnsupportedAudioFormat("datos de audio incompletos o no finitos")
        self._start = self._end
        self._end += count

    def seek(self, frame):
        """Mover el cursor en muestras por canal. Coste lineal fuera de caché."""
        if self._file.closed or type(frame) is not int or not 0 <= frame <= self.frames:
            raise ValueError("posición de flujo inválida o flujo cerrado")
        if frame < self._start:
            handle = self._open()
            if (handle.frames, handle.channels, handle.subtype) != (
                self.frames,
                self.channels,
                self.codec,
            ):
                handle.close()
                raise UnsupportedAudioFormat("el archivo cambió al reabrirlo")
            self._file.close()
            self._file = handle
            self._start = self._end = 0
        while frame > self._end:
            self._fill()
        self.position = frame

    def read_into(self, output, *, loop=False):
        """Llenar (n, canales) o mezclar a mono (n,). Completar con ceros al final.

        Devuelve el número de muestras por canal procedentes de la fuente.
        """
        if self._file.closed:
            raise ValueError("flujo cerrado")
        if (
            not isinstance(output, np.ndarray)
            or output.dtype != np.float32
            or output.ndim not in (1, 2)
            or (output.ndim == 2 and output.shape[1] != self.channels)
            or not output.flags.writeable
        ):
            raise ValueError("se requiere destino float32 mono o con los canales de la fuente")
        written = 0
        while written < len(output):
            if self.position == self.frames:
                if not loop:
                    output[written:] = 0
                    break
                self.seek(0)
            if self.position == self._end:
                self._fill()
            count = min(len(output) - written, self._end - self.position)
            first = self.position - self._start
            source = self._buffer[first : first + count]
            dest = output[written : written + count]
            if output.ndim == 2:
                np.copyto(dest, source)
            elif self.channels == 1:
                np.copyto(dest, source[:, 0])
            else:
                np.add(source[:, 0], source[:, 1], out=dest)
                dest *= 0.5
            written += count
            self.position += count
        if loop and self.position == self.frames:
            self.seek(0)
        return written

    def close(self):
        self._file.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def load_ogg(source):
    """Decodificar un efecto corto. Para pistas largas usar OggStream."""
    with OggStream(source) as stream:
        if stream.frames * stream.channels > 16 * 1024 * 1024:
            raise ValueError("audio de más de 64 MiB de PCM, usa OggStream")
        samples = np.empty((stream.frames, stream.channels), np.float32)
        stream.read_into(samples)
        return samples
