"""Importador de glTF binario (.glb) → malla cocinada (L2).

Corre en **tiempo de importación**, no en el frame: aquí `json.loads` puede
retener el GIL 70 ms sin que a nadie le importe, porque esto es una
herramienta, no un camino de producción. Lo que sale es un `.mmesh` crudo
que el runtime abre con memmap sin decodificar nada.

Soporta el subconjunto que el motor usa hoy: POSITION, NORMAL, índices y
primitivas múltiples. Lo demás (animaciones, skins, cámaras, materiales) se
ignora con aviso, nunca con error: un modelo con animaciones debe cargar
igual, simplemente sin ellas.
"""

import json
import struct

import numpy as np

from engine.assets.errors import AssetError
from engine.assets.formats import VERTEX_FLOATS, MeshAsset
from engine.core.log import get_logger

_log = get_logger("assets.gltf")

_GLB_HEADER = struct.Struct("<4sII")  # magic, versión, longitud total
_CHUNK_HEADER = struct.Struct("<I4s")  # longitud, tipo
_GLB_MAGIC = b"glTF"
_CHUNK_JSON = b"JSON"
_CHUNK_BIN = b"BIN\x00"

# glTF 2.0: tipo de componente → dtype
_COMPONENT_TYPES = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def parse_glb(data: bytes) -> tuple[dict, memoryview]:
    """Separa el chunk JSON del binario. Sin copias del binario."""
    if len(data) < _GLB_HEADER.size:
        raise AssetError("glb truncado: no cabe la cabecera")
    magic, version, total = _GLB_HEADER.unpack_from(data, 0)
    if magic != _GLB_MAGIC:
        raise AssetError(f"no es un .glb (magic {magic!r})")
    if version != 2:
        raise AssetError(f"glTF versión {version}; solo se soporta la 2")

    view = memoryview(data)
    offset = _GLB_HEADER.size
    gltf: dict | None = None
    binary = memoryview(b"")
    while offset + _CHUNK_HEADER.size <= min(total, len(data)):
        length, kind = _CHUNK_HEADER.unpack_from(data, offset)
        start = offset + _CHUNK_HEADER.size
        end = start + length
        if end > len(data):
            raise AssetError(f"chunk {kind!r} declara {length} bytes pero el fichero se acaba")
        if kind == _CHUNK_JSON:
            gltf = json.loads(bytes(view[start:end]))
        elif kind == _CHUNK_BIN:
            binary = view[start:end]
        offset = end + (-end % 4)  # los chunks se alinean a 4 bytes
    if gltf is None:
        raise AssetError("glb sin chunk JSON")
    return gltf, binary


def read_accessor(gltf: dict, binary: memoryview, index: int) -> np.ndarray:
    """Lee un accessor a un array numpy **propio y contiguo**.

    Devuelve una copia deliberadamente: los accessors pueden venir con
    ``byteStride`` (entrelazados), y una vista con salto rompe la frontera
    de la RHI —``memoryview(...).cast('B')`` lanza TypeError y ``nbytes``
    miente sobre el tamaño real, que es justo lo que el backend usa para
    dimensionar el buffer. Como esto corre en importación, la copia es
    gratis en términos de presupuesto.
    """
    accessor = gltf["accessors"][index]
    if "sparse" in accessor:
        raise AssetError("accessors sparse no soportados en v1")
    count = accessor["count"]
    dtype = _COMPONENT_TYPES.get(accessor["componentType"])
    if dtype is None:
        raise AssetError(f"componentType desconocido: {accessor['componentType']}")
    components = _TYPE_COUNTS.get(accessor["type"])
    if components is None:
        raise AssetError(f"tipo de accessor no soportado: {accessor['type']}")

    if "bufferView" not in accessor:  # accessor "vacío": ceros por spec
        return np.zeros((count, components), dtype=dtype)

    view_desc = gltf["bufferViews"][accessor["bufferView"]]
    # Un .glb puede declarar varios buffers y el chunk BIN es solo el 0. Sin
    # esta comprobación se leía siempre del BIN y un modelo multi-buffer daba
    # geometría equivocada **sin error**, que es el peor fallo posible.
    buffer_index = view_desc.get("buffer", 0)
    if buffer_index != 0:
        raise AssetError(
            f"bufferView referencia el buffer {buffer_index}; v1 solo soporta .glb "
            f"con un único buffer embebido. Reexporta el modelo como .glb autocontenido."
        )
    if gltf.get("buffers") and gltf["buffers"][0].get("uri"):
        raise AssetError(
            "el buffer 0 tiene URI externa; v1 solo soporta .glb con el binario embebido"
        )
    base = view_desc.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    element = np.dtype(dtype).itemsize * components
    stride = view_desc.get("byteStride") or element

    if stride == element:
        flat = np.frombuffer(binary, dtype=dtype, count=count * components, offset=base)
        out = flat.reshape(count, components).copy()
    else:
        # Entrelazado: se recorre con el salto declarado y se compacta.
        raw = np.frombuffer(binary, dtype=np.uint8, count=stride * count, offset=base)
        out = raw.reshape(count, stride)[:, :element].copy().view(dtype)
        out = out.reshape(count, components)
    return np.ascontiguousarray(out)


def import_glb(data: bytes) -> MeshAsset:
    """Convierte un .glb en una malla cocinada lista para el runtime."""
    gltf, binary = parse_glb(data)
    meshes = gltf.get("meshes", ())
    if not meshes:
        raise AssetError("el glb no contiene mallas")

    _warn_unsupported(gltf)

    vertex_blocks: list[np.ndarray] = []
    index_blocks: list[np.ndarray] = []
    submeshes: list[tuple[int, int]] = []
    vertex_base = 0
    index_base = 0

    for mesh in meshes:
        for primitive in mesh.get("primitives", ()):
            mode = primitive.get("mode", 4)
            if mode != 4:  # 4 = TRIANGLES
                _log.warning("primitiva con mode=%d ignorada (solo triángulos en v1)", mode)
                continue
            attributes = primitive.get("attributes", {})
            if "POSITION" not in attributes:
                _log.warning("primitiva sin POSITION ignorada")
                continue

            positions = read_accessor(gltf, binary, attributes["POSITION"]).astype(
                np.float32, copy=False
            )
            n = len(positions)
            if n == 0:
                # Una primitiva sin vértices produce buffers de tamaño cero que
                # la RHI rechaza DENTRO del frame, con el frame ya abierto y sin
                # try/except alrededor de extract: mata el motor y lo repite en
                # cada frame siguiente. Se descarta en importación, donde el
                # fallo es recuperable y el handle acaba en FAILED.
                _log.warning("primitiva con POSITION vacío ignorada")
                continue
            if "NORMAL" in attributes:
                normals = read_accessor(gltf, binary, attributes["NORMAL"]).astype(
                    np.float32, copy=False
                )
            else:
                normals = np.zeros((n, 3), dtype=np.float32)
                normals[:, 1] = 1.0

            block = np.empty((n, VERTEX_FLOATS), dtype=np.float32)
            block[:, :3] = positions[:, :3]
            block[:, 3:] = normals[:, :3]
            vertex_blocks.append(block)

            if "indices" in primitive:
                accessor_index = primitive["indices"]
                tipo = gltf["accessors"][accessor_index].get("componentType")
                # Sin validar, un componentType con signo envolvía a uint32 y
                # los índices fuera de rango llegaban a la GPU tal cual.
                if tipo not in (5121, 5123, 5125):
                    raise AssetError(
                        f"índices con componentType {tipo}: deben ser enteros sin signo"
                    )
                indices = read_accessor(gltf, binary, accessor_index).reshape(-1)
                indices = indices.astype(np.uint32, copy=False)
                if len(indices) == 0:
                    # El bloque de vértices YA se añadió: retirarlo es
                    # imprescindible o `vertex_base` se desalinea y las
                    # primitivas siguientes referencian vértices equivocados.
                    vertex_blocks.pop()
                    _log.warning("primitiva con accessor de índices vacío ignorada")
                    continue
                if int(indices.max()) >= n:
                    raise AssetError(
                        f"índice fuera de rango: {int(indices.max())} con {n} vértices"
                    )
            else:
                indices = np.arange(n, dtype=np.uint32)
            indices = indices + np.uint32(vertex_base)
            index_blocks.append(indices)
            submeshes.append((index_base, len(indices)))
            vertex_base += n
            index_base += len(indices)

    if not vertex_blocks:
        raise AssetError("el glb no contiene primitivas de triángulos utilizables")

    return MeshAsset(
        vertices=np.concatenate(vertex_blocks),
        indices=np.concatenate(index_blocks),
        submeshes=tuple(submeshes),
    )


def _warn_unsupported(gltf: dict) -> None:
    """Un modelo con extras debe cargar igual, solo que sin ellos."""
    for key, what in (
        ("animations", "animaciones"),
        ("skins", "skins"),
        ("materials", "materiales"),
    ):
        if gltf.get(key):
            _log.info("el glb trae %s: ignoradas en Fase 5a", what)
