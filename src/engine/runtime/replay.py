"""Repetir órdenes de simulación en el mismo orden de ciclos del motor.

CRC32 detecta daños accidentales y diferencias de estado. Estas cintas
son datos locales de diagnóstico, sin garantías de procedencia.
"""

import math
import struct
from pathlib import Path
from zlib import crc32

_MAGIC = b"ARCORPL1"
_HEADER = struct.Struct("<8s16sHI")
_FRAME = struct.Struct("<dI")
_CHECK = struct.Struct("<I")
_MAX_BYTES = 32 * 1024 * 1024


def _interval(seconds: float) -> None:
    if not math.isfinite(seconds) or not 0 <= seconds <= 86400:
        raise ValueError("intervalo de grabación inválido")


class ReplayTape:
    """Cinta de órdenes de ancho fijo con un control del estado en cada ciclo.

    El juego define los 16 bytes de identidad, las órdenes y la serialización
    del estado comparable. Una cinta corresponde a un inicio de partida.
    Se guarda fuera del bucle. El máximo de datos en memoria es de 32 MiB.
    """

    __slots__ = ("_data", "_identity", "_playing", "_stride")

    def __init__(self, identity: bytes, command_size: int):
        if type(identity) is not bytes or len(identity) != 16:
            raise ValueError("la identidad de partida debe ocupar 16 bytes")
        if type(command_size) is not int or not 1 <= command_size <= 4096:
            raise ValueError("tamaño de orden inválido")
        self._identity = identity
        self._stride = _FRAME.size + command_size
        self._data = bytearray()
        self._playing = False

    @property
    def identity(self):
        return self._identity

    @property
    def command_size(self):
        return self._stride - _FRAME.size

    def __len__(self):
        return len(self._data) // self._stride

    def record(self, seconds: float, command: bytes, state: bytes) -> None:
        """Añadir después de simular, incluso si no hubo ningún paso."""
        if self._playing:
            raise RuntimeError("grabación durante una reproducción")
        _interval(seconds)
        if type(command) is not bytes or len(command) != self.command_size:
            raise ValueError("orden incompatible")
        if len(self._data) + self._stride > _MAX_BYTES:
            raise ValueError("grabación demasiado larga")
        self._data.extend(_FRAME.pack(seconds, crc32(state)))
        self._data.extend(command)

    def save(self, path) -> None:
        """Escribe una cinta nueva, sin sustituir otra grabación."""
        if not self:
            raise ValueError("grabación vacía")
        header = _HEADER.pack(_MAGIC, self.identity, self.command_size, len(self))
        check = crc32(self._data, crc32(header))
        with Path(path).open("xb") as output:
            output.write(header)
            output.write(self._data)
            output.write(_CHECK.pack(check))

    @classmethod
    def load(cls, path):
        """Valida el archivo completo antes de invocar al juego."""
        with Path(path).open("rb") as source:
            header = source.read(_HEADER.size)
            if len(header) != _HEADER.size:
                raise ValueError("cabecera de grabación incompleta")
            magic, identity, size, count = _HEADER.unpack(header)
            tape = cls(identity, size)
            length = count * tape._stride
            if magic != _MAGIC or not count or length > _MAX_BYTES:
                raise ValueError("formato o longitud de grabación inválidos")
            tape._data = bytearray(length)
            if source.readinto(tape._data) != length:
                raise ValueError("grabación truncada")
            check = crc32(tape._data, crc32(header))
            if source.read(_CHECK.size + 1) != _CHECK.pack(check):
                raise ValueError("grabación dañada o con datos adicionales")
        for offset in range(0, length, tape._stride):
            _interval(_FRAME.unpack_from(tape._data, offset)[0])
        return tape

    def play(self, engine, *, apply, update, observe) -> None:
        """Ejecutar en un Engine nuevo.

        apply(context, command) recibe la orden con context.wall_dt ya
        restaurado. update es el callback de simulación de Engine.run.
        observe(context, stats) termina el ciclo y devuelve los bytes de
        estado. La primera diferencia interrumpe la reproducción.
        """
        if self._playing or not self:
            raise ValueError("la cinta está vacía o en reproducción")
        offset = 0
        expected = None

        def before(context, dt):
            nonlocal expected
            context.wall_dt, expected = _FRAME.unpack_from(self._data, offset)
            command = bytes(self._data[offset + _FRAME.size : offset + self._stride])
            apply(context, command)

        def after(context, stats):
            nonlocal offset
            if crc32(observe(context, stats)) != expected:
                raise ValueError(f"estado divergente en el ciclo {offset // self._stride + 1}")
            offset += self._stride

        self._playing = True
        try:
            engine.run(frames=len(self), before_frame=before, update=update, after_frame=after)
            if offset != len(self._data):
                raise ValueError(f"reproducción interrumpida tras {offset // self._stride} ciclos")
        finally:
            self._playing = False
