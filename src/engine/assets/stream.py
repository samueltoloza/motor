"""Archivo secuencial de zonas. Cada registro puede ser un nivel GLB independiente."""

import os
import struct
import tempfile
from pathlib import Path

from engine.assets.errors import AssetError

_MAGIC = b"ARCOZON1"
_LENGTH = struct.Struct("<I")
MAX_ZONE = 32 * 1024 * 1024


def write_scene(path, zones):
    """Publicar un iterador de registros binarios sin reunirlos en memoria."""
    target = Path(path)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(_MAGIC)
            count = 0
            for zone in zones:
                with memoryview(zone).cast("B") as data:
                    if not 0 < len(data) <= MAX_ZONE:
                        raise AssetError("tamaño de zona fuera de rango")
                    handle.write(_LENGTH.pack(len(data)))
                    handle.write(data)
                count += 1
            handle.write(_LENGTH.pack(0))
            handle.close()
            os.replace(temporary, target)
            return count
        finally:
            handle.close()
            temporary.unlink(missing_ok=True)


class SceneStream:
    """Lee por presupuesto, incluso con zonas mayores que el presupuesto de un frame.

    El receptor toma posesión de cada bytes completo. Puede instalar, descartar
    o sustituir una zona. La retención del receptor se presupuesta por separado.
    """

    __slots__ = (
        "_active",
        "_buffer",
        "_file",
        "_limit",
        "_state",
        "_target",
        "bytes_read",
        "done",
        "loaded",
    )

    def __init__(self, path, *, max_zone=MAX_ZONE):
        if type(max_zone) is not int or not 1 <= max_zone <= MAX_ZONE:
            raise ValueError("límite de zona inválido")
        self._file = open(path, "rb", buffering=0)  # noqa: SIM115 - propiedad del lector
        self._limit = max_zone
        self._buffer = bytearray()
        self._target = len(_MAGIC)
        self._state = "magic"
        self._active = False
        self.done = False
        self.bytes_read = self.loaded = 0

    def advance(self, budget, receive):
        """Devuelve bytes leídos, incluyendo cabeceras. Cierra en fin o fallo."""
        if type(budget) is not int or budget <= 0:
            raise ValueError("el presupuesto debe ser positivo")
        if self._active:
            raise RuntimeError("lectura reentrante")
        if self.done:
            return 0
        if self._file.closed:
            raise ValueError("lector cerrado")
        self._active = True
        used = 0
        try:
            while used < budget and not self.done:
                size = min(self._target - len(self._buffer), budget - used, 65536)
                data = self._file.read(size)
                if not data:
                    raise AssetError("escena truncada")
                used += len(data)
                self.bytes_read += len(data)
                self._buffer.extend(data)
                if len(self._buffer) != self._target:
                    continue
                if self._state == "magic":
                    if self._buffer != _MAGIC:
                        raise AssetError("formato de escena desconocido")
                elif self._state == "length":
                    length = _LENGTH.unpack(self._buffer)[0]
                    if length > self._limit:
                        raise AssetError("zona mayor que el límite de memoria")
                    if length == 0:
                        if self.bytes_read != os.fstat(self._file.fileno()).st_size:
                            raise AssetError("datos tras el final de escena")
                        self.done = True
                        self.close()
                        break
                    self._state = "data"
                    self._target = length
                    self._buffer.clear()
                    continue
                else:
                    receive(self.loaded, bytes(self._buffer))
                    self.loaded += 1
                self._state = "length"
                self._target = _LENGTH.size
                self._buffer.clear()
            return used
        except BaseException:
            self.close()
            raise
        finally:
            self._active = False

    def close(self):
        self._buffer.clear()
        self._file.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
