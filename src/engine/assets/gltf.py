"""Importador de glTF binario (.glb) → malla cocinada (L2).

Corre en **tiempo de importación**, no en el frame: aquí `json.loads` puede
retener el GIL 70 ms sin que a nadie le importe, porque esto es una
herramienta, no un camino de producción. Lo que sale es un `.mmesh` crudo
que el runtime abre con memmap sin decodificar nada.

Soporta el subconjunto que el motor usa hoy: POSITION, NORMAL, TEXCOORD_0,
índices y primitivas múltiples. Lo demás (animaciones, skins, cámaras) se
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

    # Un accessor no puede leer fuera de SU bufferView. Sin esta comprobación,
    # un `count` excesivo leía del bufferView vecino y devolvía geometría de
    # otro atributo **sin error ninguno**.
    fin_vista = view_desc.get("byteOffset", 0) + view_desc.get("byteLength", len(binary))
    necesarios = stride * (count - 1) + element if count else 0
    if base + necesarios > min(fin_vista, len(binary)):
        raise AssetError(
            f"accessor {index}: pide {necesarios} B desde {base} y su bufferView acaba "
            f"en {fin_vista} (binario de {len(binary)} B)"
        )

    if stride == element:
        flat = np.frombuffer(binary, dtype=dtype, count=count * components, offset=base)
        out = flat.reshape(count, components).copy()
    else:
        # Entrelazado: se recorre con el salto declarado y se compacta.
        #
        # Se leen `stride*(count-1) + element` bytes, **no `stride*count`**: el
        # último elemento no arrastra su relleno, y pedirlo de más hacía fallar
        # con `ValueError: buffer is smaller than requested size` a ficheros
        # perfectamente válidos — los que tienen el bufferView de vértices al
        # final del binario. El bump a 8 floats lo empeoró: la cola necesaria
        # pasó de 12 a 24 bytes, así que mallas entrelazadas pequeñas que
        # cargaban en 5b dejaban de cargar en 5c.
        raw = np.frombuffer(binary, dtype=np.uint8, count=necesarios, offset=base)
        filas = np.arange(count)[:, None] * stride + np.arange(element)[None, :]
        out = raw[filas].copy().view(dtype).reshape(count, components)
    return np.ascontiguousarray(out)


# Los enteros normalizados que glTF admite para TEXCOORD_0, con su divisor.
# La spec fija exactamente estos dos y ninguno más para coordenadas de textura.
_UV_NORMALIZADORES = {5121: 255.0, 5123: 65535.0}


def _read_uv(gltf: dict, binary: memoryview, attributes: dict, n: int) -> np.ndarray:
    """TEXCOORD_0 → (n, 2) float32. Sin el atributo, ceros.

    ``read_accessor`` sabía leer esto desde la Fase 5a; lo que faltaba era que
    alguien lo pidiera. Y hay una trampa con nombre: glTF permite TEXCOORD_0 en
    **entero normalizado** (u8 o u16), no solo en float. Leerlo sin dividir da
    coordenadas de hasta 65.535 en vez de 0..1, que con ``REPEAT`` no lanza nada
    —solo produce una textura repetida miles de veces, indistinguible de ruido—
    y con ``CLAMP`` deja la malla entera del color del último téxel.
    """
    if "TEXCOORD_0" not in attributes:
        return np.zeros((n, 2), dtype=np.float32)
    index = attributes["TEXCOORD_0"]
    accessor = gltf["accessors"][index]
    if accessor.get("type") != "VEC2":
        raise AssetError(f"TEXCOORD_0 de tipo {accessor.get('type')}: debe ser VEC2")
    crudo = read_accessor(gltf, binary, index)
    if len(crudo) != n:
        raise AssetError(f"TEXCOORD_0 tiene {len(crudo)} elementos y POSITION {n}")
    tipo = accessor["componentType"]
    if tipo == 5126:
        return np.ascontiguousarray(crudo, dtype=np.float32)
    divisor = _UV_NORMALIZADORES.get(tipo)
    if divisor is None:
        raise AssetError(
            f"TEXCOORD_0 con componentType {tipo}: glTF solo admite float, u8 o u16 normalizados"
        )
    return (crudo.astype(np.float32) / divisor).astype(np.float32, copy=False)


def _check_extensions(gltf: dict) -> None:
    """`extensionsRequired` significa «si no sabes esto, NO cargues».

    El motor no implementa ninguna, así que cualquiera es motivo de rechazo. Sin
    esto, un `.glb` con `KHR_draco_mesh_compression` —lo que produce
    `gltf-pipeline` por defecto y lo que descarga medio internet— trae los
    accessors de POSITION y NORMAL **sin `bufferView`**, porque la geometría vive
    en el bloque Draco. `read_accessor` caía entonces en su rama de «accessor
    vacío: ceros por spec» y el importador publicaba un `MeshAsset` con el número
    correcto de vértices, un `triangle_count` plausible y **todo a 0.0**, con el
    handle en READY, sin una sola línea de log, y escribiendo esa malla de ceros
    en la caché cocinada. Lo mismo con `KHR_mesh_quantization`, que además
    explica las posiciones a 32.767: la des-normalización que la spec exige solo
    tiene sentido con esa extensión soportada.
    """
    requeridas = gltf.get("extensionsRequired") or ()
    if requeridas:
        raise AssetError(
            f"el glb exige extensiones que v1 no implementa: {', '.join(requeridas)}. "
            f"Reexporta sin ellas (en gltf-pipeline, sin -d/--draco)."
        )


def import_glb(data: bytes) -> MeshAsset:
    """Convierte un .glb en una malla cocinada lista para el runtime."""
    gltf, binary = parse_glb(data)
    _check_extensions(gltf)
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
            uvs = _read_uv(gltf, binary, attributes, n)

            block = np.empty((n, VERTEX_FLOATS), dtype=np.float32)
            block[:, :3] = positions[:, :3]
            block[:, 3:6] = normals[:, :3]
            block[:, 6:8] = uvs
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
    ):
        if gltf.get(key):
            _log.info("el glb trae %s: ignoradas en v1", what)
    # Los materiales del glTF sí se avisan aparte, y en WARNING: la malla ya
    # trae UV, así que el modelo se ve con la geometría correcta y una textura
    # que no es la suya. Las tres formas de referenciar imagen del estándar
    # (URI externa, data: embebido y bufferView) están soportadas al 0 %, y sin
    # este aviso las tres importan sin un solo mensaje.
    if gltf.get("materials") or gltf.get("images"):
        _log.warning(
            "el glb declara %d materiales y %d imágenes: v1 NO los importa. "
            "La textura se asigna desde el código con MaterialTable.",
            len(gltf.get("materials", ())),
            len(gltf.get("images", ())),
        )
