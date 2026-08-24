"""Subsistema 48b de la Fase 13 — el formato de cable.

Era un inciso del 48 y el panel lo separó: es una pieza propia, con su criterio
(C2) y su sabotaje. Aquí se decide **qué bytes salen**, no qué entidades ni con
qué frecuencia — eso es del 47 y del 48.

## `snapshot()` no puede ir al cable, y el número lo dice

`World.snapshot()` es la foto canónica de la partida y es lo correcto para
guardar en disco. Para el cable no sirve: el panel de la fase midió que su suelo
fijo son **319.200 B**, contra el kibibyte que C2 permite — **312 veces** el
umbral. Mandarlo tal cual es el sabotaje declarado de C2.

El sabotaje que declaraba el diseño v1 —`save()`— **no valía**: el panel midió
que aprueba los dos umbrales si el banco no importa `games.colonia`, con 48 B de
suelo y 20,0 B por entidad. Un sabotaje que pasa el criterio no es un sabotaje.

## El esquema no viaja, y ahí está el margen entero

Los dos extremos conocen los campos y su orden; el paquete lleva una **versión**
y se rechaza si no casan. Mandar el esquema en cada paquete costaría los nombres
de los campos por tick, que a 20 Hz y mil clientes son megabytes por segundo de
decir lo que ya se sabe.

El margen medido es estrecho y hay que escribirlo: **28,4 B por entidad** mide el
estado de la colonia, más **4 B de `NetId`** son 32,4 — sobre el umbral de 60 de
C2 quedan **11 B** de cabecera por entidad, no los 15,6 que el diseño v1 suponía.

## Columnas, no registros

Se empaqueta **campo a campo** y no entidad a entidad. Un bucle de Python sobre
20.000 entidades es el patrón cuyo techo la Constitución §4 fija en **~5.000**;
por columnas, cada campo es un `astype` y un `tobytes`, que son dos llamadas a
numpy para las 20.000.

Cuesta que el receptor no pueda leer una entidad suelta sin desempaquetar el
paquete entero. Es aceptable: un cliente aplica el paquete completo o ninguno.

## El scratch viaja con el estado

Lo impuso el hallazgo del panel que C9 mide: replicar solo el ECS deja al cliente
divergiendo **0,700023 m** en 60 frames, y con el scratch restaurado la
divergencia es **0,000000 m exactos**. La unidad de replicación es
`World + scratch declarado`, así que el bloque de scratch tiene sitio en el
formato — igual que el formato W03 lo lleva en la partida guardada.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

from engine.serial.arena import ScratchBlock

#: 'MWIR'. Distinto del `PROTOCOL_ID` del transporte a propósito: uno identifica
#: al datagrama y el otro a su contenido, y confundirlos haría que un cambio de
#: formato se leyera como un paquete de otro juego.
WIRE_MAGIC = 0x4D574952

#: Sube cuando cambia el **significado** de los bytes. El receptor rechaza lo que
#: no case: un cliente viejo aplicando un paquete nuevo no da error, da un mundo
#: con los campos corridos.
#:
#: **2** desde el subsistema 48: el paquete puede llevar bajas. Sin ellas, una
#: entidad que sale del interés de un cliente se queda en su mundo para siempre
#: —el delta solo dice lo que cambió, y lo que se fue no cambia— y el jugador ve
#: un fantasma parado que ningún error menciona.
WIRE_VERSION = 2

#: `magic, versión, flags, nº de campos, tick, nº de entidades`.
WIRE_HEADER = struct.Struct("<IHBBII")

FLAG_BASELINE = 1 << 0
FLAG_SCRATCH = 1 << 1
#: El paquete trae bajas: `u32` con cuántas, y luego sus `NetId`.
FLAG_REMOVED = 1 << 2
_REMOVED = struct.Struct("<I")

#: Códigos de tipo en el cable. **Se escriben a mano y no se derivan de numpy**:
#: derivarlos ataría el formato al orden interno de una biblioteca, y una
#: actualización de numpy cambiaría el significado de los bytes ya escritos.
DTYPE_CODES: dict[str, int] = {
    "float32": 0,
    "float16": 1,
    "int16": 2,
    "uint8": 3,
    "int32": 4,
    "uint32": 5,
    "int64": 6,
    "uint16": 7,
}
CODE_DTYPES = {v: np.dtype(k) for k, v in DTYPE_CODES.items()}

#: `longitud del nombre` para las piezas del scratch.
_TEXT = struct.Struct("<H")
#: `código de tipo, nº de dimensiones`.
_ARRAY = struct.Struct("<BB")


class WireError(RuntimeError):
    """El paquete no se puede interpretar con este esquema."""


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Un campo replicado y cómo viaja.

    `scale` cuantiza: el valor se multiplica antes de convertir y se divide al
    leer. Con `int16` y escala 100 se replican metros con **centímetro** de
    resolución en 2 B, la mitad que un `float32` — y el error que introduce está
    acotado y es declarable, al revés que el de `float16`, cuyo paso crece con la
    magnitud y a 1.000 m ya vale 0,5 m.
    """

    name: str
    dtype: str = "float32"
    #: Componentes por entidad: 1 para un escalar, 3 para una posición.
    width: int = 1
    scale: float = 1.0

    def __post_init__(self) -> None:
        if self.dtype not in DTYPE_CODES:
            raise WireError(f"{self.name}: tipo {self.dtype!r} no está en el cable")
        if self.width < 1:
            raise WireError(f"{self.name}: width={self.width}")
        if self.scale == 0.0:
            raise WireError(f"{self.name}: scale=0 borraría el campo al leerlo")

    @property
    def nbytes(self) -> int:
        """Bytes por entidad de este campo."""
        return np.dtype(self.dtype).itemsize * self.width


@dataclass(frozen=True, slots=True)
class WirePacket:
    """Lo que sale de `unpack`."""

    tick: int
    baseline: bool
    net_ids: np.ndarray
    columns: dict[str, np.ndarray]
    scratch: ScratchBlock | None = None
    #: `NetId` que el cliente tiene que **borrar**. Vacío en una foto completa:
    #: una baseline dice el mundo entero, así que lo que no viene, no está.
    removed: np.ndarray | None = None


def _check_range(f: FieldSpec, col: np.ndarray) -> None:
    """Lanza si un valor **no cabe** en el tipo del cable. CABLE-6.

    `astype` a un entero **envuelve en silencio**: no lanza, no avisa, no cuenta.
    Con el esquema de la colonia —`int16` con `scale=100`, o sea ±327,67 m— eso
    da, medido:

        400,00 m  →  −255,36 m      −400,00  →  +255,36      5.000  →  −242,88

    El cliente recibe una posición perfectamente formada que está a 655 metros de
    donde debería, y **nada en el sistema lo dice**. Es latente en la colonia solo
    porque su mundo es ±110 m; cualquier juego con un mundo mayor que el rango del
    campo corrompe posiciones desde el primer frame.

    Lo encontró la revisión adversarial de la Fase 19 dentro de un lote de
    hallazgos que la propia fase había cerrado sin mirar.

    **Se lanza, no se recorta.** Un valor fuera de rango es un defecto del juego
    —o un esquema mal dimensionado— y recortarlo a los límites lo haría igual de
    silencioso, solo que con otro número equivocado.
    """
    if col.dtype.kind == "f" and np.dtype(f.dtype).kind == "f":
        return  # de flotante a flotante: satura a inf, no envuelve
    info = np.iinfo(f.dtype) if np.dtype(f.dtype).kind in "iu" else None
    if info is None:
        return
    if col.size == 0:
        return
    lo = float(np.min(col))
    hi = float(np.max(col))
    if lo < info.min or hi > info.max:
        scale_note = f" (con scale={f.scale:g})" if f.scale != 1.0 else ""
        raise WireError(
            f"{f.name}: valores fuera del rango de {np.dtype(f.dtype).name}"
            f"{scale_note}: [{lo:.6g}..{hi:.6g}] contra [{info.min}..{info.max}]. "
            f"`astype` los envolvería EN SILENCIO — con int16 y scale=100, "
            f"400 m sale como −255,36 m. Amplía el tipo, baja la escala, o "
            f"recorta el mundo antes de serializar"
        )


class WireSchema:
    """Los campos que se replican, en orden, y su versión.

    El orden **es** el formato: intercambiar dos campos del mismo tamaño no da
    ningún error y da un mundo con los valores cruzados. Por eso la versión sube
    cuando el esquema cambia, y el receptor la comprueba.
    """

    __slots__ = ("fields", "version")

    def __init__(self, fields, *, version: int = WIRE_VERSION) -> None:
        self.fields = tuple(fields)
        if not self.fields:
            raise WireError("un esquema sin campos no replica nada")
        names = [f.name for f in self.fields]
        if len(set(names)) != len(names):
            raise WireError(f"campos repetidos en el esquema: {names}")
        if len(self.fields) > 255:
            raise WireError(f"{len(self.fields)} campos: el contador es de un byte")
        self.version = int(version)

    @property
    def bytes_per_entity(self) -> int:
        """Lo que cuesta una entidad, `NetId` incluido. Es el numerador de C2."""
        return 4 + sum(f.nbytes for f in self.fields)

    @property
    def fixed_overhead(self) -> int:
        """Bytes de un paquete sin entidades ni scratch. El suelo que C2 acota."""
        return WIRE_HEADER.size

    # -- salida ------------------------------------------------------------

    def pack(
        self,
        net_ids: np.ndarray,
        columns: dict[str, np.ndarray],
        *,
        tick: int = 0,
        baseline: bool = False,
        scratch: ScratchBlock | None = None,
        removed: np.ndarray | None = None,
    ) -> bytes:
        """Empaqueta un estado. Por columnas, no por entidad."""
        ids = np.ascontiguousarray(net_ids, dtype=np.uint32)
        n = int(ids.size)
        bajas = None if removed is None else np.ascontiguousarray(removed, dtype=np.uint32)
        if baseline and bajas is not None and bajas.size:
            raise WireError(
                "una foto completa con bajas: la baseline dice el mundo entero, "
                "así que lo que no viene ya no está. Mandar bajas además abre la "
                "pregunta de qué pasa si se contradicen"
            )
        missing = [f.name for f in self.fields if f.name not in columns]
        if missing:
            raise WireError(
                f"el esquema declara {missing} y no vienen en las columnas: mandar "
                f"el paquete sin ellos dejaría al receptor con los campos corridos"
            )
        flags = (
            (FLAG_BASELINE if baseline else 0)
            | (FLAG_SCRATCH if scratch else 0)
            | (FLAG_REMOVED if bajas is not None and bajas.size else 0)
        )
        parts = [
            WIRE_HEADER.pack(WIRE_MAGIC, self.version, flags, len(self.fields), tick, n),
            ids.tobytes(),
        ]
        for f in self.fields:
            col = np.asarray(columns[f.name])
            expected = (n,) if f.width == 1 else (n, f.width)
            if col.shape != expected:
                raise WireError(
                    f"{f.name}: forma {col.shape}, se esperaba {expected} para {n} entidades"
                )
            if f.scale != 1.0:
                col = col * f.scale
            _check_range(f, col)
            parts.append(np.ascontiguousarray(col.astype(f.dtype, copy=False)).tobytes())
        if flags & FLAG_REMOVED:
            parts.append(_REMOVED.pack(int(bajas.size)))
            parts.append(bajas.tobytes())
        if scratch:
            parts.append(_pack_scratch(scratch))
        return b"".join(parts)

    # -- entrada -----------------------------------------------------------

    def unpack(self, data: bytes) -> WirePacket:
        """Deshace un paquete. Lanza si no casa con este esquema."""
        if len(data) < WIRE_HEADER.size:
            raise WireError(f"{len(data)} B no llegan ni a la cabecera de {WIRE_HEADER.size}")
        magic, version, flags, n_fields, tick, n = WIRE_HEADER.unpack_from(data, 0)
        if magic != WIRE_MAGIC:
            raise WireError(f"magic {magic:#010x}: esto no es un paquete de estado")
        if version != self.version:
            raise WireError(
                f"versión {version} contra {self.version} declarada. Aplicarlo daría "
                f"un mundo con los campos corridos y sin ningún error"
            )
        if n_fields != len(self.fields):
            raise WireError(f"{n_fields} campos en el paquete y {len(self.fields)} en el esquema")
        offset = WIRE_HEADER.size
        ids = np.frombuffer(data, dtype=np.uint32, count=n, offset=offset).copy()
        offset += n * 4
        columns: dict[str, np.ndarray] = {}
        for f in self.fields:
            count = n * f.width
            col = np.frombuffer(data, dtype=np.dtype(f.dtype), count=count, offset=offset)
            offset += count * np.dtype(f.dtype).itemsize
            col = col.reshape(n) if f.width == 1 else col.reshape(n, f.width)
            if f.scale != 1.0:
                col = col.astype(np.float32) / f.scale
            else:
                col = col.copy()
            columns[f.name] = col
        removed = None
        if flags & FLAG_REMOVED:
            (n_removed,) = _REMOVED.unpack_from(data, offset)
            offset += _REMOVED.size
            removed = np.frombuffer(data, dtype=np.uint32, count=n_removed, offset=offset).copy()
            offset += n_removed * 4
        scratch = None
        if flags & FLAG_SCRATCH:
            scratch, offset = _unpack_scratch(data, offset)
        if offset != len(data):
            raise WireError(
                f"sobran {len(data) - offset} B tras leer el paquete: el esquema y "
                f"el emisor no están diciendo lo mismo"
            )
        return WirePacket(
            tick=tick,
            baseline=bool(flags & FLAG_BASELINE),
            net_ids=ids,
            columns=columns,
            scratch=scratch,
            removed=removed,
        )


# -- el bloque de scratch --------------------------------------------------


def _pack_text(text: str) -> bytes:
    raw = text.encode("utf8")
    return _TEXT.pack(len(raw)) + raw


def _pack_scratch(block: ScratchBlock) -> bytes:
    parts = [_TEXT.pack(len(block))]
    # **Ordenado por nombre**, no por orden de inserción: dos servidores con los
    # mismos módulos cargados en otro orden producirían bytes distintos para el
    # mismo estado, y eso rompe cualquier comparación byte a byte.
    for module in sorted(block):
        pieces = block[module]
        parts.append(_pack_text(module))
        parts.append(_TEXT.pack(len(pieces)))
        for name in sorted(pieces):
            arr = np.ascontiguousarray(pieces[name])
            code = DTYPE_CODES.get(arr.dtype.name)
            if code is None:
                raise WireError(
                    f"{module}.{name}: tipo {arr.dtype.name} no está en el cable. "
                    f"El scratch se declara con tipos que se puedan mandar"
                )
            parts.append(_pack_text(name))
            parts.append(_ARRAY.pack(code, arr.ndim))
            parts.append(np.asarray(arr.shape, dtype=np.uint32).tobytes())
            parts.append(arr.tobytes())
    return b"".join(parts)


def _unpack_text(data: bytes, offset: int) -> tuple[str, int]:
    (length,) = _TEXT.unpack_from(data, offset)
    offset += _TEXT.size
    return data[offset : offset + length].decode("utf8"), offset + length


def _unpack_scratch(data: bytes, offset: int) -> tuple[ScratchBlock, int]:
    (n_modules,) = _TEXT.unpack_from(data, offset)
    offset += _TEXT.size
    block: ScratchBlock = {}
    for _ in range(n_modules):
        module, offset = _unpack_text(data, offset)
        (n_pieces,) = _TEXT.unpack_from(data, offset)
        offset += _TEXT.size
        pieces: dict[str, np.ndarray] = {}
        for _ in range(n_pieces):
            name, offset = _unpack_text(data, offset)
            code, ndim = _ARRAY.unpack_from(data, offset)
            offset += _ARRAY.size
            shape = np.frombuffer(data, dtype=np.uint32, count=ndim, offset=offset)
            offset += ndim * 4
            dtype = CODE_DTYPES.get(code)
            if dtype is None:
                raise WireError(f"{module}.{name}: código de tipo {code} desconocido")
            count = int(np.prod(shape)) if ndim else 1
            arr = np.frombuffer(data, dtype=dtype, count=count, offset=offset).copy()
            offset += count * dtype.itemsize
            pieces[name] = arr.reshape(tuple(int(s) for s in shape))
        block[module] = pieces
    return block, offset
