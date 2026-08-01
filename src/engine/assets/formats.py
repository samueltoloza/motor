"""Formatos cocinados: crudos y memmapeables (L2).

El eje del diseño corregido (docs/design/assets-v1.md §1): el runtime **no
decodifica nada**. Los formatos C que decodifican (`json.loads`,
`zlib.decompress`) retienen el GIL de forma atómica —medido: 68–71 ms para
el JSON de una escena glTF realista— y eso congela el hilo principal por
mucho que se haga en otro hilo.

Así que el cocinado escribe arrays crudos en el layout exacto que la RHI
espera, y cargarlos es ``np.memmap`` más rebanar: 1,6 ms para 16 MB, sin
decodificar un solo byte. Deliberadamente **sin comprimir**: comprimir
ahorraría ~20 % de disco a cambio de 68 ms de GIL.
"""

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from engine.assets.errors import AssetError

# Cabecera de tamaño fijo, struct precompilado (Constitución §5).
#   magic(8) version(u32) vertex_floats(u32) n_vertices(u32) n_indices(u32)
#   n_submeshes(u32)
#
# ``vertex_floats`` está en la cabecera porque sin él un cocinado MÁS ANCHO
# leído con un ``VERTEX_FLOATS`` menor **no daba error**: la comprobación de
# truncamiento solo detecta el fichero corto, así que en la dirección
# contraria se devolvían vértices e índices incorrectos con un
# ``triangle_count`` plausible (hallazgo del panel de 5b). El layout del
# cocinado es parte de su contrato y viaja con él.
_MESH_MAGIC = b"MOTORMSH"
_MESH_HEADER = struct.Struct("<8sIIIII")
_SUBMESH = struct.Struct("<II")  # primer índice, cantidad
MESH_VERSION = 3

# posición(3) + normal(3) + uv(2). **Este bump es la costura entre 5b y 5c**:
# el panel de diseño demostró que hacer el arreglo de la caché cocinada y el
# cambio que la envenena en el mismo commit es como se pierden los
# diagnósticos, así que la protección (versión del cocinador en la clave, y la
# comprobación de abajo) entró en 5b y el cambio entra aquí. Sin UV no hay
# materiales: es el atributo que `import_glb` ignoraba aunque `read_accessor`
# supiera leerlo.
VERTEX_FLOATS = 8


@dataclass(slots=True, frozen=True)
class MeshAsset:
    """Malla lista para subir a GPU, sin transformaciones pendientes.

    ``vertices`` es (v, 8) float32 C-contiguo e ``indices`` es (i,) uint32:
    exactamente lo que consume ``engine.render.MeshData``. Si el cocinado
    tuviera que reordenar algo en el runtime, el diseño habría fallado.
    """

    vertices: np.ndarray
    indices: np.ndarray
    submeshes: tuple[tuple[int, int], ...] = ()

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3

    @property
    def nbytes(self) -> int:
        return self.vertices.nbytes + self.indices.nbytes


def write_mesh(path: Path, mesh: MeshAsset) -> int:
    """Escribe un `.mmesh`. Devuelve los bytes escritos."""
    vertices = np.ascontiguousarray(mesh.vertices, dtype=np.float32)
    indices = np.ascontiguousarray(mesh.indices, dtype=np.uint32)
    if vertices.ndim != 2 or vertices.shape[1] != VERTEX_FLOATS:
        raise AssetError(f"vértices con forma {vertices.shape}, se esperaba (v, {VERTEX_FLOATS})")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as out:
        out.write(
            _MESH_HEADER.pack(
                _MESH_MAGIC,
                MESH_VERSION,
                VERTEX_FLOATS,
                len(vertices),
                len(indices),
                len(mesh.submeshes),
            )
        )
        for first, count in mesh.submeshes:
            out.write(_SUBMESH.pack(first, count))
        out.write(vertices.tobytes())
        out.write(indices.tobytes())
    tmp.replace(path)
    return path.stat().st_size


def read_mesh(path: Path, *, mmap: bool = True) -> MeshAsset:
    """Lee un `.mmesh` sin decodificar nada.

    Con ``mmap`` el sistema operativo pagina bajo demanda y la lectura es
    prácticamente gratis (1,6 ms para 16 MB frente a 16,6 con ``fromfile``).
    Los arrays devueltos son vistas de solo lectura sobre el mapeo.
    """
    with path.open("rb") as handle:
        header = handle.read(_MESH_HEADER.size)
        if len(header) < _MESH_HEADER.size:
            raise AssetError(f"{path.name}: cabecera truncada")
        magic, version, vertex_floats, n_vertices, n_indices, n_submeshes = _MESH_HEADER.unpack(
            header
        )
        if magic != _MESH_MAGIC:
            raise AssetError(f"{path.name}: no es un .mmesh (magic {magic!r})")
        if version != MESH_VERSION:
            raise AssetError(f"{path.name}: versión {version}, esperada {MESH_VERSION}")
        if vertex_floats != VERTEX_FLOATS:
            # Se rechaza en vez de reinterpretar: el stride del pipeline es
            # fijo, así que un layout distinto no es adaptable, solo detectable.
            raise AssetError(
                f"{path.name}: cocinado con {vertex_floats} floats por vértice, "
                f"este motor espera {VERTEX_FLOATS}. Borra .motor/cooked para re-cocinar."
            )
        submesh_bytes = handle.read(_SUBMESH.size * n_submeshes)
        submeshes = tuple(
            _SUBMESH.unpack_from(submesh_bytes, i * _SUBMESH.size) for i in range(n_submeshes)
        )

    offset = _MESH_HEADER.size + _SUBMESH.size * n_submeshes
    vertex_bytes = n_vertices * VERTEX_FLOATS * 4
    if mmap:
        base = np.memmap(path, dtype=np.uint8, mode="r")
        expected = offset + vertex_bytes + n_indices * 4
        if base.nbytes < expected:
            raise AssetError(f"{path.name}: truncado ({base.nbytes} < {expected} bytes)")
        vertices = (
            base[offset : offset + vertex_bytes].view(np.float32).reshape(n_vertices, VERTEX_FLOATS)
        )
        indices = base[offset + vertex_bytes : expected].view(np.uint32)
    else:
        raw = path.read_bytes()
        vertices = np.frombuffer(raw, np.float32, n_vertices * VERTEX_FLOATS, offset).reshape(
            n_vertices, VERTEX_FLOATS
        )
        indices = np.frombuffer(raw, np.uint32, n_indices, offset + vertex_bytes)
    return MeshAsset(vertices=vertices, indices=indices, submeshes=submeshes)
