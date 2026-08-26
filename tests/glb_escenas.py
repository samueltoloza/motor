"""Constructor de `.glb` con grafo de nodos, para los criterios de la Fase 21.

**Hace falta porque no existe.** Todo el `.glb` del repositorio son
`examples/_visor/assets/cubo.glb` (12 triángulos) y `piramide.glb` (5), y
**ninguno de los dos tiene `nodes` ni `scenes`** — sus claves son `asset`,
`buffers`, `bufferViews`, `accessors` y `meshes`. Un criterio del grafo de nodos
medido sobre ellos no ejerce nada.

Sin dependencias nuevas: `json`, `struct` y numpy, que es lo que la lista blanca
del Nivel A de la Constitución §2 permite. El empaquetado sigue el patrón de
`examples/visor_glb.py`, que ya escribía `.glb` mínimos.

## Qué trae la escena, y por qué cada cosa

Cada pieza está para que un criterio pueda fallar por ella:

- **tres niveles de anidamiento** con traslación, rotación **y escala no uniforme**;
- **un nodo con `scale=(−1,1,1)`**, que invierte el orden de los triángulos: sin
  arreglarlo, un suelo autorado se clasifica como techo y **los recuentos por
  clase no cambian**;
- **un nodo `matrix`**, que manda sobre TRS y que leído en el orden equivocado
  desplaza la geometría más de mil unidades;
- **una malla usada por dos nodos** — el grafo es el mecanismo de instanciación de
  glTF, y hoy se pierde el 97,5 % de la geometría de una escena así;
- **una malla huérfana**, que hoy entra como geometría fantasma en la colisión;
- **un nodo sin malla** en medio de la cadena, que tiene que componer y no emitir;
- **un nodo marcado dinámico por `extras`**, con escala, para que el importador
  tenga que descomponer en rígida × escala;
- **una rampa** bajo la escala no uniforme, porque el suelo y la pared tienen la
  normal alineada con los ejes y ahí `M` y `M⁻ᵀ` **dan lo mismo**: sin una normal
  inclinada, el sabotaje de la normal salía 0,000 rad y el criterio no arbitraba.
"""

import json
import struct

import numpy as np

#: Escala no uniforme del nodo dinámico. `DynamicMesh` rechaza cualquier escala,
#: así que el importador tiene que hornearla en los vértices y publicar solo la
#: parte rígida.
ESCALA_DINAMICA = (1.0, 2.0, 1.0)


def _quad_horizontal(lado: float = 1.0):
    """Suelo mirando a +Y. Winding tal que `cross(v1−v0, v2−v0)` da +Y."""
    h = lado / 2.0
    pos = np.array([[-h, 0.0, -h], [-h, 0.0, h], [h, 0.0, h], [h, 0.0, -h]], dtype=np.float32)
    nrm = np.tile(np.array([0.0, 1.0, 0.0], dtype=np.float32), (4, 1))
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    return pos, nrm, idx


def _quad_rampa(lado: float = 1.0, grados: float = 45.0):
    """Una rampa: la unica geometria cuya normal **no** esta alineada con los ejes.

    Hace falta porque sin ella el sabotaje de la normal **no separa**, y se midio:
    con el suelo (0,1,0) y la pared (0,0,1) bajo una escala diagonal, `M` y `M`
    inversa traspuesta dan **exactamente la misma direccion** —la normal es un
    vector propio de la escala—, asi que el criterio salia 0,000 rad con el
    defecto puesto. El asset era el regimen donde el defecto no existe, que es el
    mismo fallo que el panel ya le encontro al `v1`.

    Con 45 grados y la escala (2, 1, 0.5) del nodo intermedio, los dos caminos se
    separan **36,87 grados**.
    """
    pos, nrm, idx = _quad_horizontal(lado)
    t = np.radians(grados)
    rot = np.array(
        [[1.0, 0.0, 0.0], [0.0, np.cos(t), -np.sin(t)], [0.0, np.sin(t), np.cos(t)]],
        dtype=np.float64,
    )
    # Rigida: gira posiciones y normales por igual, asi que el winding se conserva.
    return (
        (pos @ rot.T).astype(np.float32),
        (nrm @ rot.T).astype(np.float32),
        idx,
    )


def _quad_vertical(lado: float = 1.0):
    """Pared mirando a +Z."""
    h = lado / 2.0
    pos = np.array(
        [[-h, 0.0, 0.0], [h, 0.0, 0.0], [h, lado, 0.0], [-h, lado, 0.0]], dtype=np.float32
    )
    nrm = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float32), (4, 1))
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    return pos, nrm, idx


class _Blob:
    """Acumula bufferViews y accessors sobre un único buffer binario."""

    def __init__(self) -> None:
        self.datos = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def _view(self, raw: bytes) -> int:
        # glTF exige que el offset de un bufferView esté alineado al tamaño de su
        # componente. Con 4 basta para float32 y uint32.
        relleno = -len(self.datos) % 4
        self.datos.extend(b"\x00" * relleno)
        offset = len(self.datos)
        self.datos.extend(raw)
        self.views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw)})
        return len(self.views) - 1

    def vec3(self, arr: np.ndarray) -> int:
        arr = np.ascontiguousarray(arr, dtype=np.float32)
        view = self._view(arr.tobytes())
        self.accessors.append(
            {"bufferView": view, "componentType": 5126, "count": len(arr), "type": "VEC3"}
        )
        return len(self.accessors) - 1

    def escalar_u32(self, arr: np.ndarray) -> int:
        arr = np.ascontiguousarray(arr, dtype=np.uint32)
        view = self._view(arr.tobytes())
        self.accessors.append(
            {"bufferView": view, "componentType": 5125, "count": len(arr), "type": "SCALAR"}
        )
        return len(self.accessors) - 1


def empaquetar(gltf: dict, blob: bytes) -> bytes:
    """JSON + BIN en el contenedor `.glb`, con los dos trozos alineados a 4."""
    js = json.dumps(gltf).encode("utf-8")
    js += b" " * (-len(js) % 4)
    blob = bytes(blob) + b"\x00" * (-len(blob) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(js), b"JSON")
        + js
        + struct.pack("<I4s", len(blob), b"BIN\x00")
        + blob
    )


def escena_con_grafo() -> bytes:
    """La escena que los criterios del subsistema 70 ejercen.

    Siete nodos, tres mallas —una huérfana—, y las cuatro trampas que el panel
    midió metidas a propósito.
    """
    blob = _Blob()

    suelo_pos, suelo_nrm, suelo_idx = _quad_horizontal(2.0)
    pared_pos, pared_nrm, pared_idx = _quad_vertical(2.0)
    huerf_pos, huerf_nrm, huerf_idx = _quad_horizontal(50.0)
    rampa_pos, rampa_nrm, rampa_idx = _quad_rampa(2.0)

    def malla(pos, nrm, idx, nombre):
        return {
            "name": nombre,
            "primitives": [
                {
                    "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
                    "indices": blob.escalar_u32(idx),
                }
            ],
        }

    meshes = [
        malla(suelo_pos, suelo_nrm, suelo_idx, "suelo"),
        malla(pared_pos, pared_nrm, pared_idx, "pared"),
        malla(huerf_pos, huerf_nrm, huerf_idx, "huerfana"),
        malla(rampa_pos, rampa_nrm, rampa_idx, "rampa"),
    ]

    # Una matriz **column-major**, como glTF la define: traslación en 12,13,14.
    matriz = [
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        5.0,
        1.0,
        -3.0,
        1.0,
    ]

    nodes = [
        # 0 — raíz: traslación y rotación de 90° alrededor de Y (cuaternión xyzw)
        {
            "name": "raiz",
            "translation": [10.0, 0.0, -5.0],
            "rotation": [0.0, 0.7071067811865476, 0.0, 0.7071067811865476],
            "children": [1, 4, 5],
        },
        # 1 — intermedio SIN malla, con escala no uniforme
        {"name": "intermedio_sin_malla", "scale": [2.0, 1.0, 0.5], "children": [2, 3, 7]},
        # 2 — hoja con la malla del suelo
        {"name": "suelo_a", "mesh": 0, "translation": [1.0, 0.0, 0.0]},
        # 3 — la MISMA malla, otro nodo: instanciación por grafo
        {"name": "suelo_b", "mesh": 0, "translation": [-1.0, 0.5, 2.0]},
        # 4 — espejo: det(M) < 0, invierte el winding
        {"name": "espejo", "mesh": 1, "scale": [-1.0, 1.0, 1.0]},
        # 5 — nodo con `matrix`, que manda sobre TRS
        {"name": "por_matriz", "mesh": 1, "matrix": matriz},
        # 6 — dinámico, con escala: hay que descomponer en rígida x escala
        {
            "name": "plataforma",
            "mesh": 0,
            "translation": [0.0, 3.0, 0.0],
            "scale": list(ESCALA_DINAMICA),
            "extras": {"motor": {"dynamic": True}},
        },
        # 7 — la rampa, colgada del nodo de escala no uniforme: es el unico sitio
        # del asset donde `M` y su inversa traspuesta se separan.
        #
        # **Y va marcada con un tipo DISTINTO al del nodo 6, a proposito.** Con
        # un solo nodo marcado y un solo tipo, dos sabotajes de `U8` no pueden
        # separar: «devolver siempre el mismo tipo» acierta por casualidad
        # porque solo hay uno, y «perder los extras de los hijos» no tiene
        # ningun hijo marcado que perder. Este nodo es HIJO del 1, asi que cubre
        # las dos cosas. Los nodos 2, 3, 4 y 5 siguen sin `extras`, que es el
        # tercer caso que el criterio necesita.
        {
            "name": "rampa",
            "mesh": 3,
            "translation": [0.0, 0.0, -2.0],
            "extras": {"motor": {"kind": "checkpoint", "value": 5}},
        },
    ]

    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 6]}],
        "nodes": nodes,
        "meshes": meshes,
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)


def escena_sin_grafo() -> bytes:
    """Un `.glb` **sin `nodes` ni `scenes`**, como los dos del repositorio.

    Es el respaldo que el subsistema 70 tiene que conservar: `cubo.glb` y
    `piramide.glb` no traen grafo, y los usan el visor, un test y un banco. Un
    importador que exija `scenes` rompe los tres.
    """
    blob = _Blob()
    pos, nrm, idx = _quad_horizontal(2.0)
    gltf = {
        "asset": {"version": "2.0"},
        "meshes": [
            {
                "primitives": [
                    {
                        "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
                        "indices": blob.escalar_u32(idx),
                    }
                ]
            }
        ],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)


def escena_con_ciclo() -> bytes:
    """Dos nodos que se referencian entre sí. El JSON lo admite; la spec no.

    Un recorrido recursivo ingenuo cuelga o revienta la pila. Con pila explícita
    y un conjunto de visitados, se detecta y se corta.
    """
    blob = _Blob()
    pos, nrm, idx = _quad_horizontal(1.0)
    prim = {
        "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
        "indices": blob.escalar_u32(idx),
    }
    gltf = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {"name": "a", "mesh": 0, "children": [1]},
            {"name": "b", "children": [0]},
        ],
        "meshes": [{"primitives": [prim]}],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)


def escena_singular() -> bytes:
    """Un nodo con escala 0 en un eje: `M` es singular y `M⁻ᵀ` no existe.

    Sin guarda, `np.linalg.inv` lanza `LinAlgError` y **mata la importación del
    nivel entero** por un objeto que un artista aplastó sin querer.
    """
    blob = _Blob()
    pos, nrm, idx = _quad_horizontal(1.0)
    prim = {
        "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
        "indices": blob.escalar_u32(idx),
    }
    gltf = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "aplastado", "mesh": 0, "scale": [1.0, 0.0, 1.0]}],
        "meshes": [{"primitives": [prim]}],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)


#: Los tres colores base del asset de `R2`. **Ninguno es blanco ni gris**: si
#: los tres fueran tonos del mismo canal, un shader que se dejara el color base
#: y pintara por iluminación podría dar tres valores distintos igualmente.
COLORES_R2 = (
    (0.80, 0.10, 0.10, 1.00),
    (0.10, 0.70, 0.20, 1.00),
    (0.15, 0.20, 0.90, 0.50),
)


def escena_con_materiales() -> bytes:
    """Cuatro primitivas y tres materiales, con **dos primitivas compartiendo**.

    Es la forma que `R2` necesita, y las dos partes importan:

    - **Cuatro primitivas y tres materiales** hacen que «un slot por submalla»
      —el mapeo identidad— dé un reparto distinto del correcto. Con tantos
      materiales como primitivas, la identidad pasa sin haber leído el asset.
    - **Dos primitivas comparten el material 1**, que es la dirección del
      criterio que casi nunca se escribe: no basta con que dos materiales
      distintos no compartan slot; dos iguales tienen que compartirlo.

    El cuarto material del JSON **no lo usa ninguna primitiva**: `materials_used`
    tiene que devolver tres, no cuatro. Una tabla dimensionada por
    `len(gltf["materials"])` reserva un slot que nadie pide.
    """
    blob = _Blob()

    def primitiva(pos, nrm, idx, material):
        return {
            "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
            "indices": blob.escalar_u32(idx),
            "material": material,
        }

    suelo = _quad_horizontal(2.0)
    pared = _quad_vertical(2.0)
    rampa = _quad_rampa(2.0)

    # Cuatro primitivas en UNA malla: el 72 dibuja por rango de índice dentro
    # del mismo buffer, y repartirlas en cuatro mallas escondería justo eso.
    primitivas = [
        primitiva(*suelo, 0),
        primitiva(*pared, 1),
        primitiva(*rampa, 1),  # <- comparte material con la anterior
        primitiva(*_quad_horizontal(3.0), 2),
    ]

    def material(nombre, color, metallic, roughness):
        return {
            "name": nombre,
            "pbrMetallicRoughness": {
                "baseColorFactor": list(color),
                "metallicFactor": metallic,
                "roughnessFactor": roughness,
            },
        }

    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "todo", "mesh": 0}],
        "meshes": [{"name": "nivel", "primitives": primitivas}],
        "materials": [
            material("ladrillo", COLORES_R2[0], 0.0, 0.85),
            material("hierba", COLORES_R2[1], 0.0, 0.60),
            material("agua", COLORES_R2[2], 0.10, 0.05),
            material("nadie_lo_usa", (0.5, 0.5, 0.5, 1.0), 1.0, 1.0),
        ],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)


def _png_solido(lado: int, color: tuple) -> bytes:
    """Un PNG RGBA de un solo color. Escrito a mano: no hay codificador en L2.

    El motor decodifica PNG y TGA; escribir uno es la única forma de meter una
    imagen de verdad en un `.glb` de prueba sin añadir dependencias.
    """
    import zlib

    def trozo(tipo: bytes, cuerpo: bytes) -> bytes:
        return (
            struct.pack(">I", len(cuerpo))
            + tipo
            + cuerpo
            + struct.pack(">I", zlib.crc32(tipo + cuerpo))
        )

    fila = bytes([0]) + bytes(color) * lado  # 0 = filtro «ninguno»
    return (
        b"\x89PNG\r\n\x1a\n"
        + trozo(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0))
        + trozo(b"IDAT", zlib.compress(fila * lado))
        + trozo(b"IEND", b"")
    )


def _con_texturas(imagenes: list[dict], blob: _Blob) -> dict:
    """Arma el JSON de una escena de un quad con un material por imagen."""
    pos, nrm, idx = _quad_horizontal(2.0)
    primitivas = [
        {
            "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
            "indices": blob.escalar_u32(idx),
            "material": i,
        }
        for i in range(len(imagenes))
    ]
    return {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": primitivas}],
        "images": imagenes,
        "samplers": [{}],
        "textures": [{"source": i, "sampler": 0} for i in range(len(imagenes))],
        "materials": [
            {
                "name": f"m{i}",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                    "baseColorTexture": {"index": i},
                },
            }
            for i in range(len(imagenes))
        ],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }


def escena_con_texturas(lados=(8, 4, 16, 32, 2)) -> bytes:
    """Un `.glb` con imágenes embebidas por **bufferView** y por **`data:`**.

    Las dos formas embebidas van a la vez porque el estándar admite las dos y
    los exportadores usan las dos: el `.glb` de Blender embebe por `bufferView`
    y el `.gltf` de muchas herramientas web por `data:`. Soportar una y no la
    otra falla en la mitad de los ficheros del mundo.

    Por defecto trae **cinco tamaños distintos** y `MAX_SIZE_CLASSES` son cuatro,
    así que la política de reescalado tiene que actuar. Con un solo tamaño la
    política nunca se ejecuta y el criterio no ejerce nada.
    """
    import base64

    blob = _Blob()
    imagenes: list[dict] = []
    for i, lado in enumerate(lados):
        color = (255 - i * 30, 20 + i * 40, 90, 255)
        png = _png_solido(lado, color)
        if i % 2 == 0:
            # bufferView: los bytes van dentro del binario del glb.
            relleno = -len(blob.datos) % 4
            blob.datos.extend(b"\x00" * relleno)
            inicio = len(blob.datos)
            blob.datos.extend(png)
            blob.views.append({"buffer": 0, "byteOffset": inicio, "byteLength": len(png)})
            imagenes.append(
                {"name": f"img{i}", "mimeType": "image/png", "bufferView": len(blob.views) - 1}
            )
        else:
            uri = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            imagenes.append({"name": f"img{i}", "mimeType": "image/png", "uri": uri})

    return empaquetar(_con_texturas(imagenes, blob), blob.datos)


def escena_con_jpeg() -> bytes:
    """Un material cuya imagen dice `image/jpeg`, que este motor no decodifica.

    Sin rechazo por `mimeType`, los bytes llegan a `decode_image`, que no tiene
    firma que consultar para TGA y saca «TGA de tipo 255»: un mensaje que manda a
    revisar el fichero equivocado. Y el JPEG es lo que un exportador de glTF
    produce por defecto.
    """
    blob = _Blob()
    falso = b"\xff\xd8\xff\xe0" + b"\x00" * 60  # cabecera JFIF y basura
    relleno = -len(blob.datos) % 4
    blob.datos.extend(b"\x00" * relleno)
    inicio = len(blob.datos)
    blob.datos.extend(falso)
    blob.views.append({"buffer": 0, "byteOffset": inicio, "byteLength": len(falso)})
    imagenes = [{"name": "foto", "mimeType": "image/jpeg", "bufferView": len(blob.views) - 1}]
    return empaquetar(_con_texturas(imagenes, blob), blob.datos)


def escena_con_uri_externa() -> bytes:
    """Un `.glb` que apunta a un `.png` de al lado. No se puede resolver.

    El importador recibe **bytes**, no una ruta, así que no tiene desde dónde
    resolver la referencia. Se dice en vez de intentarlo y fallar al abrir.
    """
    blob = _Blob()
    imagenes = [{"name": "fuera", "uri": "texturas/ladrillo.png"}]
    return empaquetar(_con_texturas(imagenes, blob), blob.datos)


#: La dirección de luz por defecto de `LevelFeature`. Las bandas llevan la
#: normal apuntando **a la luz** para que el factor difuso valga exactamente 1,0
#: y el color del framebuffer sea el `baseColorFactor` sin más: así el banco
#: compara contra el JSON en vez de replicar la fórmula de sombreado, que es
#: como un banco acaba midiendo su propia copia del shader.
LUZ_DEL_NIVEL = (0.35, 0.86, 0.37)


def escena_bandas(colores=COLORES_R2) -> bytes:
    """Tres bandas horizontales, una primitiva y un material cada una.

    Están en coordenadas de recorte directamente —x e y en [−1, 1], z = 0— para
    que con una `view_proj` identidad cada banda caiga en un tercio conocido de
    la pantalla. Sin eso, comprobar «cada submalla con su material» obligaría a
    montar una cámara, y un fallo de cámara se leería como fallo de material.

    El winding es antihorario visto desde la cámara porque `LevelFeature` dibuja
    con `cull=BACK`: al revés, el nivel desaparece entero.
    """
    blob = _Blob()
    normal = np.array(LUZ_DEL_NIVEL, dtype=np.float64)
    normal = (normal / np.linalg.norm(normal)).astype(np.float32)

    primitivas = []
    for i in range(len(colores)):
        y0 = -1.0 + i * (2.0 / len(colores))
        y1 = -1.0 + (i + 1) * (2.0 / len(colores))
        pos = np.array(
            [[-1.0, y0, 0.0], [1.0, y0, 0.0], [1.0, y1, 0.0], [-1.0, y1, 0.0]],
            dtype=np.float32,
        )
        primitivas.append(
            {
                "attributes": {
                    "POSITION": blob.vec3(pos),
                    "NORMAL": blob.vec3(np.tile(normal, (4, 1))),
                },
                "indices": blob.escalar_u32(np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)),
                "material": i,
            }
        )

    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"name": "bandas", "primitives": primitivas}],
        "materials": [
            {
                "name": f"banda{i}",
                "pbrMetallicRoughness": {
                    "baseColorFactor": list(color),
                    "metallicFactor": 0.0,
                    "roughnessFactor": 1.0,
                },
            }
            for i, color in enumerate(colores)
        ],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)


def escena_con_materiales_compartidos() -> bytes:
    """Cuatro primitivas y tres materiales, **compartiendo los accessors**.

    Es la forma que exporta cualquier herramienta real —y la que `export_glb`
    produce— y **la que `escena_con_materiales` NO tiene**: allí cada primitiva
    lleva sus propios accessors, así que la caché de bloque de vértices del
    importador no acierta ni una vez.

    Eso no es un detalle. La revisión adversarial sembró el bug clásico de esa
    caché —que la rama de acierto se lleve el material de la primitiva cacheada—
    y salió **el nivel entero pintado del material del suelo, el 16,02 % de los
    píxeles**, con los 1.868 tests del repositorio en verde. El defecto vive
    exactamente en el camino que carga el juego y en ninguno que el criterio
    ejerciera.

    Se construye con `export_glb` a propósito: replicar a mano el reparto de
    accessors sería inventarse una forma en vez de usar la que el motor emite.
    """
    import numpy as np

    from engine.assets import GltfMaterial, MeshAsset, export_glb

    quads = 4
    vertices = np.zeros((quads * 4, 8), dtype=np.float32)
    indices = np.zeros(quads * 6, dtype=np.uint32)
    submallas = []
    materiales_por_quad = (0, 1, 1, 2)  # la 1 y la 2 COMPARTEN material
    for k, material in enumerate(materiales_por_quad):
        pos, nrm, idx = _quad_horizontal(2.0)
        vertices[k * 4 : (k + 1) * 4, 0:3] = pos + np.array([k * 3.0, 0.0, 0.0], np.float32)
        vertices[k * 4 : (k + 1) * 4, 3:6] = nrm
        indices[k * 6 : (k + 1) * 6] = idx + k * 4
        submallas.append((k * 6, 6, material))

    malla = MeshAsset(vertices=vertices, indices=indices, submeshes=tuple(submallas))
    materiales = tuple(
        GltfMaterial(name=f"m{i}", base_color=c, metallic=0.0, roughness=1.0)
        for i, c in enumerate(COLORES_R2)
    )
    return export_glb(malla, materials=materiales, name="compartiendo-accessors")


def escena_con_rombos(niveles: int = 14) -> bytes:
    """Cadena de «rombos»: cada nivel, dos hijos que apuntan al MISMO nodo.

    Con `3n+1` nodos, un recorrido de visitados **por camino** emite `2ⁿ`
    instancias. Medido antes del arreglo: 43 nodos daban **16.384 instancias en
    392,4 ms**, y ×4 cada dos niveles — un `.glb` de 3,3 KB colgaba el
    importador, sin malicia ninguna.

    glTF exige que la jerarquía sea un árbol, así que este fichero está
    malformado; lo que el criterio comprueba no es que se importe «bien», sino
    que **no explote** y que lo diga.
    """
    blob = _Blob()
    pos, nrm, idx = _quad_horizontal(1.0)
    prim = {
        "attributes": {"POSITION": blob.vec3(pos), "NORMAL": blob.vec3(nrm)},
        "indices": blob.escalar_u32(idx),
    }
    nodes: list[dict] = []
    i = 0
    for _ in range(niveles):
        nodes.append({"children": [i + 1, i + 2]})
        nodes.append({"children": [i + 3]})
        nodes.append({"children": [i + 3]})  # <- el mismo nodo que el hermano
        i += 3
    nodes.append({"name": "hoja", "mesh": 0})

    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": [{"primitives": [prim]}],
        "buffers": [{"byteLength": len(blob.datos)}],
        "bufferViews": blob.views,
        "accessors": blob.accessors,
    }
    return empaquetar(gltf, blob.datos)
