"""Oráculo del grafo de nodos — criterio `R1` de la Fase 21.

**No importa nada de `engine.assets`.** Ni `parse_glb`, ni `read_accessor`, ni un
helper de TRS. Lee el `.glb` con `struct` y `json.loads`, compone las matrices en
**float64** y recorre el grafo con su propia pila.

El panel lo exigió así porque el `v1` decía «sin usar el importador», que no
prohibía reusar un helper compartido — y un helper de TRS compartido **cancela el
error entero**: si el importador y su referencia se equivocan igual, el criterio
mide que los dos hacen lo mismo, no que hacen lo correcto.

Todo lo de aquí está escrito para ser **obviamente correcto**, no rápido: bucles
de Python, matrices 4×4 explícitas y ninguna optimización.
"""

import json
import struct

import numpy as np

#: Tamaño en bytes de cada `componentType` de glTF que este oráculo lee.
_COMPONENTES = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
_DTYPES = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_COMPONENTES_POR_TIPO = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def leer_glb(data: bytes) -> tuple[dict, bytes]:
    """Cabecera de 12 B y los dos trozos. Escrito a mano a propósito."""
    magia, version, _total = struct.unpack_from("<4sII", data, 0)
    if magia != b"glTF" or version != 2:
        raise ValueError(f"no es un glb 2.0: magia={magia!r} version={version}")
    gltf: dict | None = None
    binario = b""
    offset = 12
    while offset < len(data):
        longitud, tipo = struct.unpack_from("<I4s", data, offset)
        trozo = data[offset + 8 : offset + 8 + longitud]
        if tipo == b"JSON":
            gltf = json.loads(trozo.decode("utf-8"))
        elif tipo == b"BIN\x00":
            binario = trozo
        offset += 8 + longitud
    if gltf is None:
        raise ValueError("el glb no trae trozo JSON")
    return gltf, binario


def accessor(gltf: dict, binario: bytes, indice: int) -> np.ndarray:
    """Lee un accessor **sin** `engine.assets.gltf.read_accessor`."""
    acc = gltf["accessors"][indice]
    comps = _COMPONENTES_POR_TIPO[acc["type"]]
    dtype = _DTYPES[acc["componentType"]]
    ancho = _COMPONENTES[acc["componentType"]] * comps
    view = gltf["bufferViews"][acc["bufferView"]]
    inicio = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    crudo = binario[inicio : inicio + acc["count"] * ancho]
    salida = np.frombuffer(crudo, dtype=dtype, count=acc["count"] * comps)
    return salida.reshape(acc["count"], comps).astype(np.float64)


def matriz_de_nodo(nodo: dict) -> np.ndarray:
    """La matriz local del nodo, en float64.

    **`matrix` manda sobre TRS.** Un nodo que traiga los dos está prohibido por la
    spec pero se exporta, y leerlo al revés desplaza la geometría más de mil
    unidades. Y `matrix` viene **column-major**: los 16 floats son columnas, así
    que hay que trasponer para el convenio de numpy.
    """
    if "matrix" in nodo:
        return np.array(nodo["matrix"], dtype=np.float64).reshape(4, 4).T

    m = np.eye(4, dtype=np.float64)
    if "scale" in nodo:
        m[:3, :3] = np.diag(np.array(nodo["scale"], dtype=np.float64))
    if "rotation" in nodo:
        x, y, z, w = (float(v) for v in nodo["rotation"])  # glTF: xyzw
        rot = np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ],
            dtype=np.float64,
        )
        m[:3, :3] = rot @ m[:3, :3]
    if "translation" in nodo:
        m[:3, 3] = np.array(nodo["translation"], dtype=np.float64)
    return m


def instancias(gltf: dict) -> list[dict]:
    """Recorre la escena y devuelve una entrada por (nodo con malla).

    Pila explícita y **visitados globales**: el JSON admite ciclos aunque la spec
    los prohíba, y un recorrido recursivo revienta a los 1.000 nodos.

    Los visitados eran por camino, **igual que en el importador**, y ése era el
    problema de fondo: un nodo alcanzable por *k* caminos se recorría *k* veces,
    así que una cadena de rombos daba 2ⁿ. Como el defecto estaba en los dos
    lados, `R1` no podía arbitrarlo jamás — un punto ciego compartido es
    exactamente lo que una referencia independiente existe para evitar, y aquí
    la referencia lo compartía.

    Global es además lo correcto por la spec: glTF exige que la jerarquía sea un
    **árbol**, y lo que instancia es varios nodos apuntando a la misma malla. En
    un árbol de verdad global y por camino coinciden, así que esto no cambia
    ninguna escena legítima.
    """
    nodes = gltf.get("nodes", [])
    escenas = gltf.get("scenes")
    if not escenas:
        return []
    raices = escenas[gltf.get("scene", 0)].get("nodes", [])

    salida: list[dict] = []
    vistos: set[int] = set()
    pila = [(int(r), np.eye(4, dtype=np.float64)) for r in reversed(raices)]
    while pila:
        indice, padre = pila.pop()
        if indice in vistos:
            continue  # ciclo o segundo padre: los dos están prohibidos
        vistos.add(indice)
        nodo = nodes[indice]
        mundo = padre @ matriz_de_nodo(nodo)
        if "mesh" in nodo:
            salida.append({"nodo": indice, "mesh": int(nodo["mesh"]), "mundo": mundo})
        pila.extend((int(hijo), mundo) for hijo in reversed(nodo.get("children", [])))
    return salida


def geometria_en_mundo(data: bytes) -> dict:
    """Posiciones, normales e índices de la escena entera, ya en mundo.

    Devuelve también el determinante por instancia, que es lo que decide si el
    orden de los triángulos hay que invertirlo.
    """
    gltf, binario = leer_glb(data)
    posiciones: list[np.ndarray] = []
    normales: list[np.ndarray] = []
    triangulos: list[np.ndarray] = []
    detalle: list[dict] = []
    base = 0

    for inst in instancias(gltf):
        mundo = inst["mundo"]
        det = float(np.linalg.det(mundo[:3, :3]))
        # La inversa traspuesta para las normales. Con `M` a secas, una escala no
        # uniforme las tuerce: el panel midió hasta 86,72° y un 22,04 % de
        # normales cambiando de clase de superficie.
        normal_m = np.linalg.inv(mundo[:3, :3]).T

        for prim in gltf["meshes"][inst["mesh"]]["primitives"]:
            pos = accessor(gltf, binario, prim["attributes"]["POSITION"])
            nrm = accessor(gltf, binario, prim["attributes"]["NORMAL"])
            idx = accessor(gltf, binario, prim["indices"]).reshape(-1).astype(np.int64)

            pos_mundo = pos @ mundo[:3, :3].T + mundo[:3, 3]
            nrm_mundo = nrm @ normal_m.T
            largo = np.linalg.norm(nrm_mundo, axis=1, keepdims=True)
            nrm_mundo = np.where(largo > 0, nrm_mundo / np.where(largo > 0, largo, 1.0), 0.0)

            tris = idx.reshape(-1, 3)
            if det < 0:
                # El espejo invierte la orientación. Sin darle la vuelta al
                # triángulo, un suelo autorado se clasifica como techo — y los
                # recuentos por clase salen idénticos, así que nada lo delata.
                tris = tris[:, ::-1]

            posiciones.append(pos_mundo)
            normales.append(nrm_mundo)
            triangulos.append(tris + base)
            detalle.append(
                {"nodo": inst["nodo"], "mesh": inst["mesh"], "det": det, "vertices": len(pos)}
            )
            base += len(pos)

    if not posiciones:
        vacio = np.zeros((0, 3), dtype=np.float64)
        return {
            "posiciones": vacio,
            "normales": vacio,
            "triangulos": vacio.astype(np.int64),
            "instancias": [],
        }
    return {
        "posiciones": np.concatenate(posiciones),
        "normales": np.concatenate(normales),
        "triangulos": np.concatenate(triangulos),
        "instancias": detalle,
    }


def materiales_por_primitiva(gltf: dict) -> list[int]:
    """El material de cada primitiva, **leído del JSON**, en orden de aplanado.

    Es lo que `R2` no tenía. Sus tres brazos sacaban el reparto y la referencia
    del mismo `mesh.submeshes`, así que se reducían a «`slots` es inyectiva» —una
    propiedad de `register_gltf_materials` a solas— y ninguna línea leía
    `primitive["material"]` del fichero. La revisión adversarial intercambió dos
    materiales dentro del importador y el banco salió **verde, 37 de 37**.

    El orden replica el del aplanado: una entrada por (instancia × primitiva),
    con el mismo respaldo cuando el `.glb` no trae `scenes`.
    """
    mallas = gltf.get("meshes", [])
    if gltf.get("scenes"):
        trabajo = [inst["mesh"] for inst in instancias(gltf)]
    else:
        trabajo = list(range(len(mallas)))

    salida: list[int] = []
    for indice in trabajo:
        for prim in mallas[indice].get("primitives", ()):
            if prim.get("mode", 4) != 4:
                continue  # el importador descarta lo que no son triángulos
            salida.append(int(prim.get("material", -1)))
    return salida


def colores_de_materiales(gltf: dict) -> list[tuple]:
    """El `baseColorFactor` de cada material, **del JSON**, con su valor por defecto.

    glTF 2.0 dice que un material sin `baseColorFactor` es blanco. Escrito aquí
    a mano y no importado de `engine.assets`: si la referencia usara el mismo
    lector que lo juzgado, los dos se equivocarían igual.
    """
    salida: list[tuple] = []
    for material in gltf.get("materials", ()):
        pbr = material.get("pbrMetallicRoughness", {})
        factor = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])
        salida.append(tuple(float(v) for v in factor))
    return salida
