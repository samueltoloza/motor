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

import base64
import binascii
import json
import struct
from dataclasses import dataclass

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


#: Anidamiento máximo del chunk JSON, **comprobado antes de parsearlo**.
#:
#: `EXTRAS_MAX_DEPTH` no protegía de esto y su propio docstring nombraba el
#: ataque: «un fichero de 3 KB en una recursión que revienta el intérprete». La
#: guarda corría **después** de `json.loads`, así que el intérprete ya había
#: reventado. Medido: un `.glb` de **117 KB** con 20.000 niveles de anidamiento
#: da `RecursionError` en `parse_glb`, no `AssetError`, y ni `import_scene` ni
#: `import_glb` llegan a ver un solo `extras`.
#:
#: El número sale del fichero real: los tres `.glb` del repositorio anidan **7**
#: niveles, y los `extras` entran a profundidad 4, así que un nodo con los
#: `EXTRAS_MAX_DEPTH` permitidos llega a 12. A 32 hay ×2,7 de holgura sobre eso
#: y ×625 por debajo de lo que mata al intérprete.
JSON_MAX_DEPTH = 32


def _check_json_depth(raw: bytes) -> None:
    """Cota de anidamiento **sin parsear**: un recorrido lineal de bytes.

    Tiene que ser sin parsear, porque parsear es exactamente lo que revienta. No
    valida el JSON —de eso ya se encarga `json.loads` justo después— y por eso
    puede permitirse ser simple: solo cuenta llaves y corchetes, saltándose los
    que caen dentro de una cadena para que un `"{{{{"` en un nombre de material
    no cuente como anidamiento.
    """
    depth = 0
    in_string = False
    escaped = False
    for byte in raw:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # \
                escaped = True
            elif byte == 0x22:  # "
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x7B, 0x5B):  # { [
            depth += 1
            if depth > JSON_MAX_DEPTH:
                raise AssetError(
                    f"el chunk JSON del glb anida más de {JSON_MAX_DEPTH} niveles: "
                    f"es JSON que viene de fuera y parsearlo reventaría el intérprete "
                    f"antes de que ninguna guarda pudiera mirarlo"
                )
        elif byte in (0x7D, 0x5D):  # } ]
            depth -= 1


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
            raw_json = bytes(view[start:end])
            _check_json_depth(raw_json)
            gltf = json.loads(raw_json)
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


def _local_matrix(node: dict) -> np.ndarray:
    """Matriz local del nodo, en float64. **`matrix` manda sobre TRS.**

    Un nodo que traiga los dos está prohibido por la spec y se exporta igual;
    leerlo en el orden equivocado desplaza la geometría más de mil unidades. Y
    `matrix` viene **column-major**: los dieciséis floats son columnas.
    """
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T

    m = np.eye(4, dtype=np.float64)
    if "scale" in node:
        m[:3, :3] = np.diag(np.array(node["scale"], dtype=np.float64))
    if "rotation" in node:
        x, y, z, w = (float(v) for v in node["rotation"])  # glTF: xyzw
        rot = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ],
            dtype=np.float64,
        )
        m[:3, :3] = rot @ m[:3, :3]
    if "translation" in node:
        m[:3, 3] = np.array(node["translation"], dtype=np.float64)
    return m


def scene_instances(gltf: dict) -> list[tuple[int, int, np.ndarray]]:
    """Una entrada `(nodo, malla, matriz de mundo)` por nodo con malla.

    **Recorrido con pila explícita**, y no recursivo: el JSON admite ciclos
    aunque la spec los prohíba, y una cadena de 1.000 nodos revienta el límite de
    recursión de Python.

    Los visitados son **globales, no por camino**, y la diferencia es de orden de
    magnitud. Por camino, un nodo alcanzable por *k* caminos se recorre *k*
    veces, así que una cadena de «rombos» —cada nivel con dos hijos que apuntan
    al mismo nodo— da 2ⁿ con 3n+1 nodos. Medido antes del arreglo:

    | nodos | instancias | tiempo |
    |---|---|---|
    | 25 | 256 | 7,3 ms |
    | 37 | 4.096 | 104,8 ms |
    | 43 | **16.384** | **392,4 ms** |

    ×4 cada dos niveles: un `.glb` de **3,3 KB** colgaba el importador. No hacía
    falta malicia — basta con que un exportador emita un grafo compartido.

    El arreglo es global porque **glTF exige que la jerarquía sea un árbol**: un
    nodo tiene un padre como mucho, y lo que instancia es *varios nodos
    apuntando a la misma malla*, no un nodo con dos padres. La versión anterior
    justificaba el recorrido por camino con «un DAG legítimo sigue emitiendo sus
    dos instancias», y eso era una lectura equivocada del formato: ese DAG no es
    legítimo. Con visitados globales el recorrido es lineal, los ciclos se cortan
    igual, y un árbol de verdad se comporta exactamente como antes —en un árbol
    ningún nodo se alcanza dos veces, así que global y por camino coinciden—.

    Devuelve lista vacía si el `.glb` no trae `scenes`. Eso **no es un error**:
    los dos `.glb` del repositorio no lo traen, y hay tres consumidores.
    """
    nodes = gltf.get("nodes", [])
    scenes = gltf.get("scenes")
    if not scenes or not nodes:
        return []
        # **Los índices vienen del fichero y hay que tratarlos como tales.** Sin
        # esto, un `.glb` cuya escena apunta al nodo 7 de 1 salía por `IndexError:
        # list index out of range` — una traza que no dice ni qué fichero ni qué
        # índice, y que el llamante no puede distinguir de un fallo del motor. Los
        # tres casos están medidos: raíz fuera de rango, `children` fuera de rango y
        # `mesh` fuera de rango, los tres daban `IndexError`.
    scene_index = gltf.get("scene", 0)
    if not 0 <= scene_index < len(scenes):
        raise AssetError(
            f"el glb declara `scene` {scene_index} y solo trae {len(scenes)} escena(s)"
        )
    roots = scenes[scene_index].get("nodes", [])

    def _node_at(node_index: int, where: str) -> dict:
        if not 0 <= node_index < len(nodes):
            raise AssetError(
                f"{where} apunta al nodo {node_index} y el glb solo trae {len(nodes)} nodo(s)"
            )
        return nodes[node_index]

    for r in roots:
        _node_at(int(r), f"la escena {scene_index}")

    out: list[tuple[int, int, np.ndarray]] = []
    seen: set[int] = set()
    repetidos = 0
    stack = [(int(r), np.eye(4, dtype=np.float64)) for r in reversed(roots)]
    while stack:
        index, parent = stack.pop()
        if index in seen:
            # Segunda visita: o es un ciclo o es un nodo con dos padres. Las dos
            # cosas están prohibidas por la spec y las dos se cortan igual.
            repetidos += 1
            continue
        seen.add(index)
        node = nodes[index]
        world = parent @ _local_matrix(node)
        if "mesh" in node:
            mesh_index = int(node["mesh"])
            if not 0 <= mesh_index < len(gltf.get("meshes", [])):
                raise AssetError(
                    f"el nodo {index} apunta a la malla {mesh_index} y el glb solo trae "
                    f"{len(gltf.get('meshes', []))} malla(s)"
                )
            out.append((index, mesh_index, world))
        for child in reversed(node.get("children", ())):
            _node_at(int(child), f"`children` del nodo {index}")
        stack.extend((int(child), world) for child in reversed(node.get("children", ())))
    if repetidos:
        _log.warning(
            "%d nodo(s) del grafo se alcanzan por más de un camino: la jerarquía de glTF "
            "es un árbol y esas ramas se cortan. Para instanciar, cuelga varios nodos de "
            "la misma malla",
            repetidos,
        )
    return out


def _normal_matrix(world: np.ndarray) -> np.ndarray:
    """La inversa traspuesta, que es la que transforma normales.

    Con `M` a secas, una escala no uniforme las tuerce: el panel de la Fase 21
    midió hasta **86,72°** de separación y un **22,04 %** de normales cambiando
    de clase de superficie — o sea suelos que pasan a pared sin que nada falle.

    Si la matriz es singular —un nodo con escala 0 en un eje, que un artista
    produce sin querer— se devuelve la identidad y se avisa, en vez de dejar que
    `LinAlgError` **mate la importación del nivel entero**.
    """
    try:
        return np.linalg.inv(world[:3, :3]).T
    except np.linalg.LinAlgError:
        _log.warning(
            "nodo con transformada singular (escala 0 en algún eje): sus normales "
            "se dejan sin transformar"
        )
        return np.eye(3, dtype=np.float64)


def _read_primitive(gltf: dict, binary: memoryview, primitive: dict):
    """Una primitiva en **espacio local**: `(bloque (n,8), índices)` o `None`.

    Extraído del cuerpo de `import_glb` para que el aplanado pueda leer la misma
    primitiva **una vez por nodo que la referencia** — el grafo de nodos es el
    mecanismo de instanciación de glTF, y antes de esto una malla usada por
    cuarenta nodos entraba una sola vez: el 97,5 % de la geometría de la escena
    se perdía.
    """
    mode = primitive.get("mode", 4)
    if mode != 4:  # 4 = TRIANGLES
        _log.warning("primitiva con mode=%d ignorada (solo triángulos en v1)", mode)
        return None
    attributes = primitive.get("attributes", {})
    if "POSITION" not in attributes:
        _log.warning("primitiva sin POSITION ignorada")
        return None

    positions = read_accessor(gltf, binary, attributes["POSITION"]).astype(np.float32, copy=False)
    n = len(positions)
    if n == 0:
        # Una primitiva sin vértices produce buffers de tamaño cero que la RHI
        # rechaza DENTRO del frame, con el frame ya abierto y sin try/except
        # alrededor de extract: mata el motor y lo repite en cada frame
        # siguiente. Se descarta en importación, donde el fallo es recuperable.
        _log.warning("primitiva con POSITION vacío ignorada")
        return None

    if "NORMAL" in attributes:
        normals = read_accessor(gltf, binary, attributes["NORMAL"]).astype(np.float32, copy=False)
    else:
        normals = np.zeros((n, 3), dtype=np.float32)
        normals[:, 1] = 1.0
    uvs = _read_uv(gltf, binary, attributes, n)

    block = np.empty((n, VERTEX_FLOATS), dtype=np.float32)
    block[:, :3] = positions[:, :3]
    block[:, 3:6] = normals[:, :3]
    block[:, 6:8] = uvs

    if "indices" in primitive:
        accessor_index = primitive["indices"]
        tipo = gltf["accessors"][accessor_index].get("componentType")
        # Sin validar, un componentType con signo envolvía a uint32 y los índices
        # fuera de rango llegaban a la GPU tal cual.
        if tipo not in (5121, 5123, 5125):
            raise AssetError(f"índices con componentType {tipo}: deben ser enteros sin signo")
        indices = (
            read_accessor(gltf, binary, accessor_index).reshape(-1).astype(np.uint32, copy=False)
        )
        if len(indices) == 0:
            _log.warning("primitiva con accessor de índices vacío ignorada")
            return None
        if int(indices.max()) >= n:
            raise AssetError(f"índice fuera de rango: {int(indices.max())} con {n} vértices")
    else:
        indices = np.arange(n, dtype=np.uint32)
    return block, indices


@dataclass(frozen=True, slots=True)
class GltfMaterial:
    """Un material del glTF, en los términos que `MaterialTable` entiende.

    Solo lo que el motor sabe usar hoy. `emissiveFactor`, `normalTexture`,
    `occlusionTexture` y las extensiones quedan fuera **y se avisan**: importar
    la mitad de un material en silencio es peor que no importarlo, porque el
    modelo se ve casi bien y nadie sabe cuánto es «casi».
    """

    name: str
    #: `baseColorFactor`, ya recortado a [0, 1]. Blanco si el material no lo trae.
    base_color: tuple[float, float, float, float]
    metallic: float
    roughness: float
    #: Índice en `images` del glTF, o **−1** si el material no tiene textura de
    #: color base. Un material sin textura es legítimo, y con el color base
    #: llegando al shader ya se ve de su color en vez de blanco.
    base_color_image: int = -1


def import_materials(gltf: dict) -> tuple[GltfMaterial, ...]:
    """Los materiales del glTF, **en su orden y con su numeración**.

    No se renumeran ni se compactan los que nadie usa: el índice que devuelve
    esta lista es el mismo que `MeshAsset.submeshes` guarda por submalla, y
    renumerar aquí desalinearía las dos cosas sin un solo mensaje.

    Los valores por defecto son los de glTF 2.0, que **no** son los del motor:
    `metallicFactor` y `roughnessFactor` valen **1,0** si faltan, no 0. Un
    material sin declarar metalicidad es metal rugoso, no plástico pulido.
    """
    out: list[GltfMaterial] = []
    for i, material in enumerate(gltf.get("materials", ())):
        pbr = material.get("pbrMetallicRoughness", {})
        factor = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])
        if len(factor) != 4:
            raise AssetError(
                f"material {i}: baseColorFactor con {len(factor)} componentes, deben ser 4"
            )
        textura = pbr.get("baseColorTexture")
        imagen = -1
        if textura is not None:
            index = int(textura.get("index", -1))
            texturas = gltf.get("textures", ())
            if not 0 <= index < len(texturas):
                raise AssetError(f"material {i}: baseColorTexture apunta a la textura {index}")
            if textura.get("texCoord", 0) != 0:
                # El vértice del motor lleva **un** juego de UV. Cargar el
                # material con el segundo UV pintaría con coordenadas del
                # primero: mismo aspecto que una textura mal mapeada.
                _log.warning(
                    "material %d: usa TEXCOORD_%d y el motor solo lleva el 0",
                    i,
                    textura["texCoord"],
                )
            imagen = int(texturas[index].get("source", -1))
        for key in ("normalTexture", "occlusionTexture", "emissiveTexture"):
            if key in material:
                _log.info("material %d: %s ignorada (fuera del subconjunto)", i, key)
        out.append(
            GltfMaterial(
                name=str(material.get("name", f"material_{i}")),
                base_color=tuple(min(1.0, max(0.0, float(v))) for v in factor),
                metallic=float(pbr.get("metallicFactor", 1.0)),
                roughness=float(pbr.get("roughnessFactor", 1.0)),
                base_color_image=imagen,
            )
        )
    return tuple(out)


def read_image_bytes(gltf: dict, binary: memoryview, image_index: int) -> bytes:
    """Los bytes crudos de una imagen del glTF, por `bufferView` o `data:`.

    **El JPEG se rechaza por `mimeType`, antes de mirar los bytes.** Sin esto,
    un JPEG embebido llega a `decode_image`, que no tiene firma que consultar
    para TGA y saca «TGA de tipo 255»: un mensaje que manda a revisar el
    fichero equivocado. Y el JPEG es lo que un exportador de glTF produce por
    defecto.
    """
    imagenes = gltf.get("images", ())
    if not 0 <= image_index < len(imagenes):
        raise AssetError(f"imagen {image_index} fuera de rango: hay {len(imagenes)}")
    imagen = imagenes[image_index]
    mime = imagen.get("mimeType", "")
    if mime == "image/jpeg":
        raise AssetError(
            f"imagen {image_index} ({imagen.get('name', 'sin nombre')}) es JPEG y este motor "
            "decodifica PNG y TGA sin comprimir. Reexporta las texturas a PNG."
        )

    if "bufferView" in imagen:
        # **Las tres guardas que `read_accessor` tiene y ésta no tenía.** Están
        # en el mismo fichero, en la función de al lado, y la primera es el
        # defecto que aquel docstring llama «el peor fallo posible».
        view_index = int(imagen["bufferView"])
        buffer_views = gltf.get("bufferViews", ())
        if not 0 <= view_index < len(buffer_views):
            # Negativo indexaba desde el final y devolvía **otra imagen** sin un
            # solo error; fuera de rango salía un `IndexError` pelado que ni
            # nombra el fichero.
            raise AssetError(
                f"imagen {image_index}: bufferView {view_index} fuera de rango "
                f"(hay {len(buffer_views)})"
            )
        vista = buffer_views[view_index]

        buffer_index = vista.get("buffer", 0)
        if buffer_index != 0:
            # Se leía del chunk BIN igualmente y devolvía bytes que **no son la
            # imagen**, sin error. Es el mismo fallo mudo que `read_accessor`
            # bloquea para la geometría.
            raise AssetError(
                f"imagen {image_index}: su bufferView referencia el buffer {buffer_index}; "
                f"v1 solo soporta .glb con un único buffer embebido. Reexporta el modelo "
                f"como .glb autocontenido."
            )

        start = vista.get("byteOffset", 0)
        largo = int(vista["byteLength"])
        if start < 0 or start + largo > len(binary):
            # El rebanado de Python recorta en silencio: pedir 10⁶ B devolvía los
            # 196 que había y nadie se enteraba de que la imagen venía truncada.
            raise AssetError(
                f"imagen {image_index}: su bufferView pide {largo} B desde {start} y el "
                f"binario tiene {len(binary)} B"
            )
        return bytes(binary[start : start + largo])

    uri = imagen.get("uri")
    if uri is None:
        raise AssetError(f"imagen {image_index} sin bufferView ni uri")
    if not uri.startswith("data:"):
        # Un `.glb` con URI externa depende de ficheros que el `.glb` no lleva,
        # y este importador recibe **bytes**, no una ruta: no tiene desde dónde
        # resolverla. Se dice, en vez de intentarlo y fallar al abrir.
        raise AssetError(
            f"imagen {image_index} referencia el fichero externo «{uri}»: este importador solo "
            "lee imágenes embebidas (bufferView o data:). Reexporta el glb con las texturas dentro."
        )
    cabecera, _, payload = uri.partition(",")
    if "image/jpeg" in cabecera:
        raise AssetError(
            f"imagen {image_index} es un data: JPEG y este motor decodifica PNG y TGA. "
            "Reexporta las texturas a PNG."
        )
    if not cabecera.endswith(";base64"):
        raise AssetError(f"imagen {image_index}: data: sin base64 no soportado ({cabecera!r})")
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        # Salía un `binascii.Error` crudo, que atraviesa la frontera de
        # `AssetError` y llega al llamante como un fallo de librería en vez de
        # como un asset malo. `validate=True` además rechaza la basura en vez de
        # ignorarla en silencio.
        raise AssetError(f"imagen {image_index}: el data: no es base64 válido ({exc})") from exc


def _place(block: np.ndarray, indices: np.ndarray, world: np.ndarray):
    """Lleva una primitiva local a mundo. Devuelve `(bloque, índices)` nuevos.

    Tres cosas, y las tres las midió el panel:

    1. Las **posiciones** por `M`.
    2. Las **normales** por `M⁻ᵀ`, no por `M`.
    3. Y si `det(M) < 0` —un nodo con espejo—, **el orden de los índices se
       invierte**. `CollisionMesh` clasifica suelo, pared y techo por la
       orientación de los triángulos, no por la normal del asset, así que sin
       esto un suelo autorado con espejo se clasifica como **techo**: medido, 4
       de 4. Y lo que lo hace peligroso es que **los recuentos por clase salen
       idénticos** —24 suelos, 48 paredes, 24 techos con el defecto y sin él—,
       así que ningún criterio que cuente clases lo ve. El que sí lo ve es la
       coherencia entre la normal geométrica y la del vértice: **12 de 96**.
    """
    linear = world[:3, :3]
    out = block.copy()
    out[:, :3] = (block[:, :3].astype(np.float64) @ linear.T + world[:3, 3]).astype(np.float32)

    normals = block[:, 3:6].astype(np.float64) @ _normal_matrix(world).T
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    out[:, 3:6] = np.where(length > 0, normals / np.where(length > 0, length, 1.0), 0.0)

    if np.linalg.det(linear) < 0:
        indices = indices.reshape(-1, 3)[:, ::-1].reshape(-1)
    return out, np.ascontiguousarray(indices)


def import_glb(data: bytes) -> MeshAsset:
    """Convierte un .glb en una malla cocinada lista para el runtime.

    **Aplana el grafo de nodos** (subsistema 70 de la Fase 21): la geometría sale
    en espacio de mundo, que es lo que `CollisionMesh` necesita —no acepta
    transformada— y lo que evita que colisión y render la apliquen cada uno por
    su lado.

    Antes de esto, `import_glb` recorría `meshes` directamente y **una escena con
    nodos llegaba apilada en el origen y sin escala ni rotación**: 96 de 96
    vértices mal, con la caja de la escena 126 veces mayor que la importada.

    **Si el `.glb` no trae `scenes`, se conserva el comportamiento de antes.** No
    es un caso raro: los dos `.glb` del repositorio no lo traen y tienen tres
    consumidores.
    """
    gltf, binary = parse_glb(data)
    _check_extensions(gltf)
    meshes = gltf.get("meshes", ())
    if not meshes:
        raise AssetError("el glb no contiene mallas")

    _warn_unsupported(gltf)

    instances = scene_instances(gltf)
    # **La decisión es «¿hay grafo?», no «¿hay instancias?».**
    #
    # Decidir con `if instances:` confundía dos cosas distintas: un `.glb` SIN
    # `scenes` —el respaldo legítimo de `cubo.glb` y `piramide.glb`— y un `.glb`
    # CON escena que no emite ninguna instancia. En el segundo caso caía al
    # respaldo y cargaba **la biblioteca de mallas entera, en espacio local y con
    # las huérfanas dentro**: exactamente la geometría fantasma que este bloque
    # existe para impedir, entrando por la puerta de al lado.
    #
    # Lo encontró un fuzz diferencial de 300 escenas contra la referencia: 2
    # divergencias, las dos por esto. Y el caso realista no es raro — un `.glb`
    # cuya escena raíz solo cuelga luces y cámaras y tiene las mallas fuera del
    # grafo cae aquí.
    tiene_grafo = bool(gltf.get("scenes"))
    if tiene_grafo:
        trabajo = [(mesh_index, world) for _node, mesh_index, world in instances]
        usadas = {m for _n, m, _w in instances}
        huerfanas = len(meshes) - len(usadas)
        if huerfanas:
            # Recorrer `meshes` metía las no referenciadas como geometría
            # fantasma: colisión contra algo que la escena no contiene.
            _log.info("%d malla(s) del glb no las referencia ningún nodo: fuera", huerfanas)
        if not instances:
            # Una escena sin geometría es válida y no es un error, pero saldría
            # un `AssetError` genérico más abajo. Se dice qué pasó.
            _log.warning(
                "la escena %d del glb no referencia ninguna malla: %d malla(s) del "
                "fichero quedan fuera porque el grafo no las cuelga",
                gltf.get("scene", 0),
                len(meshes),
            )
    else:
        trabajo = [(i, None) for i in range(len(meshes))]

    return _merge_work(gltf, binary, trabajo)


def import_instances(data: bytes, instances) -> MeshAsset:
    """Funde **solo** las instancias dadas en un `MeshAsset` de mundo.

    `import_glb` funde la escena entera, y eso es lo correcto mientras todo el
    `.glb` sea geometría estática. Desde el subsistema 79 no lo es: una escena
    puede traer nodos que el juego quiere **por separado** —una plataforma
    móvil, que necesita su malla en espacio local y su transformada aparte— y
    fundirlos con el nivel produce geometría fantasma: una copia inmóvil de la
    plataforma clavada donde estaba al cocinar.

    Ese defecto no es hipotético. Al regenerar el asset del slice con el nodo
    dinámico dentro y **sin** tocar el consumidor, dos observables del
    subsistema 66 se cayeron: el cuerpo se apoyaba en la copia estática y el
    transporte dejaba de tener sobre qué actuar.

    **Qué nodos son especiales es del juego**, no del motor: aquí solo se recibe
    la lista. `SceneNode.world` decide dónde va cada uno, así que pasar un nodo
    con la identidad lo trae en espacio local.
    """
    gltf, binary = parse_glb(data)
    # Igual que en `import_scene`: esta puerta también aceptaba un `.glb` con
    # Draco y devolvía un `MeshAsset` con el número de vértices correcto y todo
    # a 0.0. Ver el docstring de `_check_extensions`.
    _check_extensions(gltf)
    trabajo = [(node.mesh, node.world) for node in instances]
    if not trabajo:
        raise AssetError("no se dio ninguna instancia que fundir")
    return _merge_work(gltf, binary, trabajo)


def _merge_work(gltf: dict, binary, trabajo) -> MeshAsset:
    """El fundido: una malla de mundo desde `(índice de malla, transformada)`."""
    meshes = gltf.get("meshes", [])
    vertex_blocks: list[np.ndarray] = []
    index_blocks: list[np.ndarray] = []
    submeshes: list[tuple[int, int, int]] = []
    vertex_base = 0
    index_base = 0

    for mesh_index, world in trabajo:
        # `import_instances` recibe los nodos del **llamante**, no del recorrido
        # del grafo, así que aquí el índice puede venir de un `SceneNode` que el
        # juego construyó a mano. Se comprueba en las dos puertas.
        if not 0 <= mesh_index < len(meshes):
            raise AssetError(
                f"se pidió fundir la malla {mesh_index} y el glb solo trae {len(meshes)} malla(s)"
            )
            # Primitivas que comparten los MISMOS accessors de atributo comparten
            # bloque de vértices. Es lo que exporta cualquier herramienta real —un
            # nivel de Blender con dieciséis materiales son dieciséis primitivas
            # sobre un solo POSITION— y sin esta caché el importador leía el bloque
            # entero una vez por primitiva: **×16 los vértices del nivel**, con la
            # geometría correcta y la memoria multiplicada, que es la clase de fallo
            # que no se ve hasta que no cabe.
            #
            # La caché se vacía por trabajo porque la transformada de mundo es
            # constante dentro de uno: dos nodos que instancian la misma malla la
            # colocan en sitios distintos y **no** pueden compartir bloque.
        block_cache: dict[tuple, tuple[int, int]] = {}
        for primitive in meshes[mesh_index].get("primitives", ()):
            attrs = primitive.get("attributes", {})
            key = (
                attrs.get("POSITION"),
                attrs.get("NORMAL"),
                attrs.get("TEXCOORD_0"),
            )
            leido = _read_primitive(gltf, binary, primitive)
            if leido is None:
                continue
            block, indices = leido
            if world is not None:
                block, indices = _place(block, indices, world)

            shared = block_cache.get(key) if key[0] is not None else None
            if shared is not None:
                shared_base, _largo = shared
                index_blocks.append(indices + np.uint32(shared_base))
                submeshes.append((index_base, len(indices), int(primitive.get("material", -1))))
                index_base += len(indices)
                continue

            block_cache[key] = (vertex_base, len(block))
            vertex_blocks.append(block)
            index_blocks.append(indices + np.uint32(vertex_base))
            # `material` es el índice en `materials` del glTF, **tal cual**, sin
            # renumerar: dos primitivas que comparten material tienen que salir
            # con el mismo número, y ése es justo el sentido que el mapeo
            # identidad no distingue. Renumerar por orden de aparición lo
            # rompería sin decir nada.
            submeshes.append((index_base, len(indices), int(primitive.get("material", -1))))
            vertex_base += len(block)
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
            # Los materiales **ya se importan** desde la Fase 21: `import_materials`
            # devuelve el color base, la metalicidad y la rugosidad, y `submeshes` dice
            # qué material usa cada primitiva. El aviso de antes decía «v1 NO los
            # importa» y decirlo ahora sería mentir en el log.
            #
            # Lo que sigue fuera es la **URI externa**: `read_image_bytes` lee
            # `bufferView` y `data:`, y un `.glb` que apunte a un `.png` de al lado no
            # se puede resolver desde bytes sueltos. Se avisa aquí porque el modelo
            # carga igual, solo que con esa textura sin resolver.
    externas = [
        i
        for i, imagen in enumerate(gltf.get("images", ()))
        if "uri" in imagen and not str(imagen["uri"]).startswith("data:")
    ]
    if externas:
        _log.warning(
            "%d imagen(es) del glb referencian ficheros externos %s: sin resolver. "
            "Reexporta el glb con las texturas embebidas.",
            len(externas),
            externas,
        )

        #: `componentType` de glTF para los tipos que el exportador escribe.


_FLOAT32 = 5126
_UINT32 = 5125


def export_glb(mesh: MeshAsset, *, materials=(), name: str = "mesh") -> bytes:
    """Escribe un `.glb` desde un `MeshAsset`. **El inverso de `import_glb`.**

    Existe porque no existía y hacían falta seis: el repositorio tenía cinco
    sitios escribiendo bytes de `.glb` a mano —el visor, cuatro ficheros de test—
    y el cocinado del nivel del slice iba a ser el sexto. Cinco copias de un
    formato binario son cinco sitios donde el offset se puede escribir mal.

    Cada submalla sale como una **primitiva** con su material, todas compartiendo
    los mismos accessors de posición, normal y UV: es como exporta cualquier
    herramienta real, y es lo que hace que el `.glb` ejercite de verdad el camino
    de submallas del subsistema 72 en vez de un caso de una sola primitiva.

    ``materials`` son `GltfMaterial`, y su índice es el que las submallas ya
    llevan. Un material que ninguna submalla pida se escribe igual: el `.glb` es
    un fichero, no una tabla de la GPU, y quitarlo aquí renumeraría los demás.
    """
    return export_scene_glb([SceneEntry(mesh=mesh, name=name)], materials=materials)


@dataclass(frozen=True, slots=True)
class SceneEntry:
    """Una malla de la escena a exportar, con su nodo.

    `extras` viaja al nodo **sin interpretar**: es lo que permite marcar una
    plataforma como dinámica desde la herramienta que la autora, sin que el
    motor sepa qué significa «dinámica».
    """

    mesh: MeshAsset
    name: str = "mesh"
    translation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    extras: dict | None = None


def export_scene_glb(entries, *, materials=()) -> bytes:
    """Escribe un `.glb` con **varios nodos**, cada uno con su malla.

    ## Por qué existe

    `export_glb` estaba **cableado a un solo nodo** y no sabía emitir
    transformadas ni `extras`. El panel de la Fase 22 lo midió, y es lo que
    impedía el subsistema 79: un nodo marcado como dinámico no puede salir del
    cocinado con su malla propia si el fichero no sabe representarlo.

    `export_glb` delega aquí con una sola entrada, así que **hay una sola
    implementación del formato**. Cinco copias de un escritor binario son cinco
    sitios donde el offset se puede escribir mal, y ése fue el argumento para
    escribir `export_glb` en la Fase 21.

    Todas las mallas comparten **un buffer**; cada una trae sus accessors.
    """
    entries = list(entries)
    if not entries:
        raise AssetError("una escena sin mallas no es un `.glb` válido")

    binary_data = bytearray()
    buffer_views: list[dict] = []
    accessors: list[dict] = []
    meshes_out: list[dict] = []
    nodes_out: list[dict] = []

    def _add_view(raw: bytes, *, target_hint: int | None = None) -> int:
        # glTF alinea el offset de un bufferView al tamaño de su componente; con
        # 4 basta para float32 y uint32.
        binary_data.extend(b"\x00" * (-len(binary_data) % 4))
        entry = {"buffer": 0, "byteOffset": len(binary_data), "byteLength": len(raw)}
        if target_hint is not None:
            entry["target"] = target_hint
        binary_data.extend(raw)
        buffer_views.append(entry)
        return len(buffer_views) - 1

    for entry in entries:
        mesh = entry.mesh
        vertices = np.ascontiguousarray(mesh.vertices, dtype=np.float32)
        indices = np.ascontiguousarray(mesh.indices, dtype=np.uint32)
        if vertices.ndim != 2 or vertices.shape[1] != VERTEX_FLOATS:
            raise AssetError(
                f"vértices con forma {vertices.shape}, se esperaba (v, {VERTEX_FLOATS})"
            )

        positions_out = np.ascontiguousarray(vertices[:, 0:3])
        normals_out = np.ascontiguousarray(vertices[:, 3:6])
        uvs = np.ascontiguousarray(vertices[:, 6:8])

        view_pos = _add_view(positions_out.tobytes(), target_hint=34962)  # ARRAY_BUFFER
        view_nrm = _add_view(normals_out.tobytes(), target_hint=34962)
        view_uv = _add_view(uvs.tobytes(), target_hint=34962)
        view_idx = _add_view(indices.tobytes(), target_hint=34963)  # ELEMENT_ARRAY_BUFFER

        base = len(accessors)
        accessors.extend(
            [
                {
                    "bufferView": view_pos,
                    "componentType": _FLOAT32,
                    "count": len(vertices),
                    "type": "VEC3",
                    # `min`/`max` son **obligatorios** en POSITION por la spec, y
                    # no son decorativos: un visor los usa para encuadrar sin
                    # leer el binario.
                    "min": [float(v) for v in positions_out.min(axis=0)],
                    "max": [float(v) for v in positions_out.max(axis=0)],
                },
                {
                    "bufferView": view_nrm,
                    "componentType": _FLOAT32,
                    "count": len(vertices),
                    "type": "VEC3",
                },
                {
                    "bufferView": view_uv,
                    "componentType": _FLOAT32,
                    "count": len(vertices),
                    "type": "VEC2",
                },
            ]
        )

        submesh_list = mesh.submeshes or ((0, len(indices), -1),)
        primitives = _emit_primitives(accessors, submesh_list, view_idx, base)

        node: dict = {"name": entry.name, "mesh": len(meshes_out)}
        # La traslación solo se escribe si existe: un `.glb` de una sola malla
        # tiene que salir igual que antes de que esta función supiera de nodos.
        if any(entry.translation):
            node["translation"] = [float(c) for c in entry.translation]
        if entry.extras is not None:
            # **Validar al ESCRIBIR, y no sólo al leer.** Dos de las cuatro
            # guardas de `_check_extras` —clave no textual y tipo no
            # representable— son **inalcanzables desde un `.glb`**: `json.loads`
            # no puede producir una clave que no sea `str` ni un valor que no
            # sea JSON. Medido: un `.glb` con `extras` sólo puede disparar las
            # otras dos. Aquí sí llegan, porque lo que entra es un `dict` de
            # Python que escribió el juego, y un `set` o una clave de tupla
            # producían un `TypeError` del fondo de `json.dumps` en vez de un
            # mensaje que diga qué nodo y qué clave.
            if not isinstance(entry.extras, dict):
                raise AssetError(
                    f"los `extras` de «{entry.name}» son {type(entry.extras).__name__} y no un mapa"
                )
            _check_extras(entry.extras, 1, f"la entrada «{entry.name}»")
            node["extras"] = entry.extras
        nodes_out.append(node)
        meshes_out.append({"name": entry.name, "primitives": primitives})

    gltf: dict = {
        "asset": {"version": "2.0", "generator": "motor/engine.assets.gltf.export_glb"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes_out)))}],
        "nodes": nodes_out,
        "meshes": meshes_out,
        "buffers": [{"byteLength": len(binary_data)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    return _finish_glb(gltf, binary_data, materials)


def _emit_primitives(accessors: list[dict], submesh_list, view_idx: int, base: int):
    """Una primitiva por submalla, todas compartiendo POSITION/NORMAL/TEXCOORD.

    `base` es el índice del primer accessor de **esta** malla: con varias mallas
    en el mismo fichero, los índices de atributo ya no son 0, 1 y 2.
    """
    primitives: list[dict] = []
    for first, count, material in submesh_list:
        accessors.append(
            {
                "bufferView": view_idx,
                # En BYTES desde el principio del bufferView, no en elementos.
                "byteOffset": int(first) * 4,
                "componentType": _UINT32,
                "count": int(count),
                "type": "SCALAR",
            }
        )
        prim: dict = {
            "attributes": {"POSITION": base, "NORMAL": base + 1, "TEXCOORD_0": base + 2},
            "indices": len(accessors) - 1,
            "mode": 4,
        }
        if material >= 0:
            prim["material"] = int(material)
        primitives.append(prim)
    return primitives


def _finish_glb(gltf: dict, binary_data, materials) -> bytes:
    """Serializa el contenedor. Los materiales y el empaquetado, en un sitio."""
    if materials:
        gltf["materials"] = [
            {
                "name": m.name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [float(c) for c in m.base_color],
                    "metallicFactor": float(m.metallic),
                    "roughnessFactor": float(m.roughness),
                },
            }
            for m in materials
        ]

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * (-len(json_bytes) % 4)
    blob = bytes(binary_data) + b"\x00" * (-len(binary_data) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(blob)
    return (
        struct.pack("<4sII", _GLB_MAGIC, 2, total)
        + struct.pack("<I4s", len(json_bytes), _CHUNK_JSON)
        + json_bytes
        + struct.pack("<I4s", len(blob), _CHUNK_BIN)
        + blob
    )

    #: Profundidad máxima admitida en los `extras` de un nodo, **como política de lo
    #: que el motor acepta transportar** — no como defensa del intérprete.
    #:
    #: Esa distinción es un arreglo, no una precisión: esta constante decía proteger
    #: de «un fichero de 3 KB en una recursión que revienta el intérprete» y **no
    #: protegía de nada de eso**, porque corría después de `json.loads`. Medido: un
    #: `.glb` de 117 KB con 20.000 niveles daba `RecursionError` dentro de
    #: `parse_glb`, sin que esta guarda llegara a mirarlo. De la recursión se ocupa
    #: ahora `JSON_MAX_DEPTH`, que cuenta bytes antes de parsear.
    #:
    #: Lo que esta cota sí hace es acotar lo que un nodo puede llevar colgado, que es
    #: una decisión de alcance del motor y sigue valiendo.


EXTRAS_MAX_DEPTH = 8

#: Los tipos que un valor de `extras` puede tener. El motor **transporta** la
#: semántica, no la interpreta, así que solo exige que sea representable.
_EXTRAS_SCALARS = (str, int, float, bool, type(None))


def _check_extras(value, depth: int, path: str):
    """Valida un valor de `extras`, recursivamente y con cota de profundidad.

    **La cota cuenta CONTENEDORES, no saltos de recursión.** La primera versión
    la comprobaba también sobre el escalar del fondo, así que `EXTRAS_MAX_DEPTH`
    niveles de diccionario fallaban y solo pasaban `MAX − 1`: la constante decía
    una cosa y la guarda hacía otra. Lo destapó el brazo del criterio que exige
    que la frontera esté **donde dice**, y no un nivel más adentro.
    """
    hondo = depth > EXTRAS_MAX_DEPTH
    if isinstance(value, dict):
        if hondo:
            raise AssetError(
                f"`extras` en {path} anida más de {EXTRAS_MAX_DEPTH} niveles: es JSON "
                f"que viene de fuera y sin cota no hay forma de acotar el coste"
            )
        for key, sub in value.items():
            if not isinstance(key, str):
                raise AssetError(f"`extras` en {path} tiene una clave no textual: {key!r}")
            _check_extras(sub, depth + 1, f"{path}.{key}")
        return
    if isinstance(value, list):
        if hondo:
            raise AssetError(
                f"`extras` en {path} anida más de {EXTRAS_MAX_DEPTH} niveles: es JSON "
                f"que viene de fuera y sin cota no hay forma de acotar el coste"
            )
        for i, sub in enumerate(value):
            _check_extras(sub, depth + 1, f"{path}[{i}]")
        return
    if not isinstance(value, _EXTRAS_SCALARS):
        raise AssetError(
            f"`extras` en {path} tiene un valor de tipo {type(value).__name__}, que "
            f"no es representable en JSON"
        )


def read_node_extras(node: dict, index: int = -1):
    """Los `extras` de un nodo, validados. `None` si no los trae.

    **El motor transporta la semántica; no la interpreta.** Qué significa
    «moneda» es del juego: un motor que sepa qué es una moneda es un motor con
    un juego dentro, y esa frontera es la que decide el alcance de la Fase 22.

    Las cuatro guardas salen del precedente de `read_image_bytes`, en este mismo
    fichero: la revisión de la Fase 21 encontró que le faltaban cuatro, y la
    primera era literalmente el defecto que su propio docstring llamaba «el peor
    fallo posible».
    """
    if "extras" not in node:
        return None
    extras = node["extras"]
    donde = f"el nodo {index}" if index >= 0 else "un nodo"
    if not isinstance(extras, dict):
        raise AssetError(
            f"`extras` de {donde} es {type(extras).__name__} y no un objeto: el "
            f"formato admite cualquier JSON ahí, pero este motor exige un mapa"
        )
    _check_extras(extras, 1, donde)
    return extras


@dataclass(frozen=True, slots=True)
class SceneNode:
    """Una instancia de la escena con su semántica declarada.

    `extras` viaja **sin interpretar**. `world` es la matriz de mundo que
    `scene_instances` ya calculaba: esta estructura no la recalcula.
    """

    node: int
    mesh: int
    world: np.ndarray
    extras: dict | None

    def marked(self, key: str) -> bool:
        """¿Trae este nodo la marca `key` en el espacio del motor?"""
        return bool(self.extras) and key in self.extras


def import_scene(data: bytes) -> tuple[SceneNode, ...]:
    """Las instancias de la escena, **con sus `extras`**.

    ## Por qué es una función nueva y no un `import_glb` con otro retorno

    `import_glb` devuelve un `MeshAsset` de tres campos —vértices, índices,
    submallas— sin ningún sitio por nodo, y tiene **una treintena de llamantes
    enumerados** entre producción, bancos y batería. Cambiar su retorno para
    colar la semántica los rompe todos, y el panel de la Fase 22 lo midió antes
    de que nadie lo intentara.

    ## Y por qué la instancia no cambia de forma

    `scene_instances` ya devuelve el **índice de nodo**, así que los `extras` se
    resuelven con el `gltf` que el llamante tiene delante. Meter un cuarto
    elemento en su tupla rompería **seis sitios de desempaquetado** —dos en
    producción y cuatro en la batería— a cambio de nada.
    """
    gltf, _binary = parse_glb(data)
    # **La comprobación de extensiones va aquí también, y faltaba.** Sólo la
    # hacía `import_glb`. Medido: un `.glb` que exige `KHR_draco_mesh_compression`
    # entraba por esta puerta **sin una queja** y salía con sus nodos, porque los
    # accessors sin `bufferView` caen en la rama de «ceros por spec». Es el
    # fallo que el docstring de `_check_extensions` llama el peor posible,
    # entrando por la puerta de al lado.
    _check_extensions(gltf)
    nodes = gltf.get("nodes", [])
    instancias = scene_instances(gltf)

    # **Un `.glb` sin `scenes` no se pierde.** `import_glb` lleva su respaldo
    # desde siempre —carga la biblioteca de mallas en espacio local— y esta
    # función no lo tenía: devolvía la tupla vacía. No es un caso de laboratorio,
    # es el caso por omisión del repositorio: `cubo.glb` y `piramide.glb` **no
    # traen `scenes`**, así que quien migrara un consumidor de `import_glb` a
    # esta función se quedaba sin geometría y sin un solo mensaje.
    if not instancias and not gltf.get("scenes"):
        return tuple(
            SceneNode(node=-1, mesh=i, world=np.eye(4), extras=None)
            for i in range(len(gltf.get("meshes", [])))
        )

    fuera = []
    for node_index, mesh_index, world in instancias:
        node = nodes[node_index] if 0 <= node_index < len(nodes) else {}
        fuera.append(
            SceneNode(
                node=node_index,
                mesh=mesh_index,
                world=world,
                extras=read_node_extras(node, node_index),
            )
        )
    return tuple(fuera)
