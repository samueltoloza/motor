"""Subsistema 43 de la Fase 12 — partición del terreno en chunks y su malla.

La malla vive aquí, en **L2**, y no en `engine.render`. Suena raro —una malla es
cosa de dibujo— pero es la partición correcta y el panel la impuso (hallazgo
B9): generar los vértices es aritmética sobre el heightmap, y ponerla en L3
haría que `engine.physics` heredara `engine.rhi` para poder preguntar por la
geometría del suelo. Con eso, la física dejaría de medirse **headless**, que es
como la Constitución exige medirla.

Lo que sí es de L3 es subir esos vértices a un buffer y dibujarlos, y eso lo
hace `engine.render.terrain` (subsistema 43b).

## Por qué en chunks y no una malla entera

Un heightmap de 1024² son **2,1 millones de vértices** y 12,6 millones de
índices: 67 MiB de vértices que se dibujan enteros aunque se vea una esquina.
Partido en chunks de 64 téxeles, cada uno son 4.225 vértices, y el que no se ve
no se dibuja — que es la única optimización que siempre gana.

## Las normales salen del gradiente, no de los triángulos

`chunk_mesh` calcula la normal de cada vértice a partir de `HeightMap.gradient`,
o sea de la **misma** superficie bilineal que usa la física para decidir por
dónde se puede andar. Sacarla de los triángulos daría una normal distinta de la
que el criterio C11 mide: el terreno se vería iluminado como una superficie y se
caminaría como otra.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from engine.terrain.heightmap import HeightMap

#: Téxeles por lado de un chunk. 64 da 4.225 vértices por chunk —135 KiB— y
#: 16×16 chunks para un heightmap de 1024².
DEFAULT_CHUNK = 64


@dataclass(frozen=True, slots=True)
class ChunkGrid:
    """Cómo se reparte un heightmap en chunks.

    El reparto va por **intervalos**, no por téxeles: un chunk de 64 cubre 64
    celdas y necesita 65 vértices por lado, y sus bordes **comparten** vértice
    con el chunk vecino. Repartir por téxeles deja una grieta de un téxel entre
    chunks por la que se ve el fondo, y eso no lo delata ningún test de
    geometría — hay que mirarlo.
    """

    heightmap: HeightMap
    chunk: int = DEFAULT_CHUNK

    def __post_init__(self) -> None:
        if self.chunk < 1:
            raise ValueError(f"chunk={self.chunk}: al menos un téxel por chunk")

    @property
    def cells_x(self) -> int:
        """Celdas, no téxeles: una rejilla de `n` téxeles tiene `n−1` celdas."""
        return self.heightmap.cols - 1

    @property
    def cells_z(self) -> int:
        return self.heightmap.rows - 1

    @property
    def count_x(self) -> int:
        return max(1, -(-self.cells_x // self.chunk))

    @property
    def count_z(self) -> int:
        return max(1, -(-self.cells_z // self.chunk))

    @property
    def count(self) -> int:
        return self.count_x * self.count_z

    def bounds(self, cx: int, cz: int) -> tuple[int, int, int, int]:
        """Celdas `(x0, z0, x1, z1)` que cubre ese chunk, con `x1`/`z1` fuera.

        El último chunk de cada fila puede salir **más pequeño** si el heightmap
        no es múltiplo del chunk. Redondear hacia arriba y dejarlo desbordar
        indexaría fuera del mapa; recortar aquí es lo que permite que el tamaño
        del heightmap sea libre.
        """
        if not (0 <= cx < self.count_x and 0 <= cz < self.count_z):
            raise IndexError(f"chunk ({cx}, {cz}) fuera de {self.count_x}×{self.count_z}")
        x0 = cx * self.chunk
        z0 = cz * self.chunk
        return x0, z0, min(x0 + self.chunk, self.cells_x), min(z0 + self.chunk, self.cells_z)

    def world_bounds(self, cx: int, cz: int) -> tuple[float, float, float, float]:
        """Rectángulo `(x0, z0, x1, z1)` del chunk en el mundo. Para el culling."""
        x0, z0, x1, z1 = self.bounds(cx, cz)
        t = self.heightmap.texel_size
        ox, oz = self.heightmap.origin
        return (ox + x0 * t, oz + z0 * t, ox + x1 * t, oz + z1 * t)

    def height_range(self, cx: int, cz: int) -> tuple[float, float]:
        """Altura mínima y máxima del chunk. La otra mitad del volumen de culling.

        Sin ella, el volumen del chunk sería una caja plana y el culling
        descartaría chunks cuyo relieve sí entra en la vista — un trozo de
        montaña que desaparece al mirar hacia arriba.
        """
        x0, z0, x1, z1 = self.bounds(cx, cz)
        patch = self.heightmap.heights[z0 : z1 + 1, x0 : x1 + 1]
        return float(patch.min()), float(patch.max())


def chunk_mesh(grid: ChunkGrid, cx: int, cz: int) -> tuple[np.ndarray, np.ndarray]:
    """Vértices `(v, 8)` y triángulos `(i,)` de un chunk.

    El formato es el del motor: `pos3 + normal3 + uv2` entrelazados, el mismo
    que `MeshData`, para que la feature de L3 no tenga que traducir nada.
    """
    hm = grid.heightmap
    x0, z0, x1, z1 = grid.bounds(cx, cz)
    nx, nz = x1 - x0 + 1, z1 - z0 + 1
    t = hm.texel_size

    ix = np.arange(x0, x1 + 1, dtype=np.float64)
    iz = np.arange(z0, z1 + 1, dtype=np.float64)
    wx = hm.origin[0] + ix * t
    wz = hm.origin[1] + iz * t
    gx, gz = np.meshgrid(wx, wz, indexing="xy")

    cell_heights = hm.heights[z0 : z1 + 1, x0 : x1 + 1].astype(np.float64)
    dx, dz = hm.gradient(gx.ravel(), gz.ravel())
    # La normal de `y = h(x, z)` es `(−∂h/∂x, 1, −∂h/∂z)` normalizada. El signo
    # importa: con el contrario el terreno se ilumina desde abajo, que sobre un
    # relieve suave se lee como «la luz está mal puesta».
    normals = np.stack([-dx, np.ones_like(dx), -dz], axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)

    verts = np.empty((nx * nz, 8), dtype=np.float32)
    verts[:, 0] = gx.ravel()
    verts[:, 1] = cell_heights.ravel()
    verts[:, 2] = gz.ravel()
    verts[:, 3:6] = normals
    # UV en téxeles del heightmap: así una textura de detalle se repite por
    # metro de mundo y no se estira con el tamaño del chunk.
    verts[:, 6] = np.tile(ix, nz)
    verts[:, 7] = np.repeat(iz, nx)

    # Dos triángulos por celda, antihorarios vistos **desde arriba**, que es de
    # donde se mira un terreno. Al revés desaparece entero por culling y el
    # síntoma es una escena vacía, no una malla mal.
    row_ids = np.arange(nx - 1)
    col_ids = np.arange(nz - 1)
    base = (col_ids[:, None] * nx + row_ids[None, :]).ravel()
    quads = np.empty((base.size, 6), dtype=np.uint32)
    quads[:, 0] = base
    quads[:, 1] = base + nx
    quads[:, 2] = base + 1
    quads[:, 3] = base + 1
    quads[:, 4] = base + nx
    quads[:, 5] = base + nx + 1
    return verts, quads.ravel()
