"""Subsistema 43b de la Fase 12 — dibujo del terreno.

La otra mitad de la partición que impuso el panel (hallazgo B9): los datos y la
malla son **L2** (`engine.terrain`) y esto es **L3**. Aquí solo se suben los
vértices que allí se calcularon y se dibujan los chunks que se ven.

Si la malla viviera aquí, `engine.physics` tendría que importar `engine.render`
—y con él la RHI— para preguntar por la geometría del suelo, y la física dejaría
de medirse headless. Con la iGPU dibujando, la contención de bus multiplica la
simulación por ~4: se mediría la plataforma, no el motor.

## Un buffer por chunk, y no uno para todo

Cada chunk sube su propio par de buffers. Un buffer único sería más eficiente al
enlazar, pero obligaría a subirlo entero cuando cambie un chunk —un terreno
deformable, una zona que se carga— y a mantener un mapa de offsets que hay que
recalcular cuando cualquiera cambie de tamaño. Con 16×16 chunks son 256
`set_vertex_buffer` por frame, que es del orden de lo que ya cuesta una escena
con instancias.

## El culling es por caja y no por esfera

El volumen de un chunk es una **caja**: su rectángulo en el plano y su rango real
de alturas, que `ChunkGrid.height_range` da. Con una esfera envolvente, un chunk
de montaña tendría un radio enorme y no se descartaría casi nunca; con una caja
plana —ignorando la altura— se descartarían trozos cuyo relieve sí entra en la
vista, y desaparecerían al mirar hacia arriba.
"""

from __future__ import annotations

import numpy as np

from engine.render.feature import RenderFeature
from engine.render.passes import RenderDestination, RenderStage
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    CullMode,
    DepthState,
    IndexFormat,
    PipelineDesc,
    ShaderStage,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
)
from engine.terrain.chunks import ChunkGrid, chunk_mesh

#: El mismo formato que `MeshData`: `pos3 + normal3 + uv2`, entrelazado.
_VERTEX = VertexBufferLayout(
    stride=32,
    attributes=(
        VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),
        VertexAttribute(location=1, format=VertexFormat.FLOAT32X3, offset=12),
        VertexAttribute(location=2, format=VertexFormat.FLOAT32X2, offset=24),
    ),
)

SHADER = """
struct Camara {
    view_proj: mat4x4f,
    luz: vec4f,
}
@group(0) @binding(0) var<uniform> cam: Camara;

struct VSOut {
    @builtin(position) clip: vec4f,
    @location(0) normal: vec3f,
    @location(1) uv: vec2f,
}

@vertex
fn vs(@location(0) pos: vec3f, @location(1) normal: vec3f, @location(2) uv: vec2f) -> VSOut {
    var out: VSOut;
    out.clip = cam.view_proj * vec4f(pos, 1.0);
    out.normal = normal;
    out.uv = uv;
    return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
    // La normal llega **interpolada**, así que hay que renormalizarla: entre dos
    // vértices la interpolación lineal de dos unitarios no es unitaria, y sin
    // esto el terreno sale con bandas más oscuras a mitad de cada triángulo.
    let n = normalize(in.normal);
    let difusa = max(dot(n, normalize(cam.luz.xyz)), 0.0);
    return vec4f(vec3f(0.25 + 0.75 * difusa), 1.0);
}
"""


class TerrainFeature(RenderFeature):
    """Dibuja el terreno por chunks. Etapa SCENE.

    `drawn` y `culled` quedan con lo que pasó en el último frame. Son
    contadores y no comentarios porque el culling es exactamente el tipo de
    cosa que se rompe en silencio: si algún día deja de descartar, el terreno
    sigue viéndose igual y solo el reloj lo nota.
    """

    stage = RenderStage.SCENE
    pass_label = "terrain"

    __slots__ = (
        "_bind",
        "_camera",
        "_chunks",
        "_corners",
        "_gfx",
        "_grid",
        "_layout",
        "_pipeline",
        "_ub",
        "culled",
        "drawn",
        "light",
    )

    def __init__(self, gfx, grid: ChunkGrid) -> None:
        self._gfx = gfx
        self._grid = grid
        self._chunks: list[dict] = []
        # `(n_chunks * 8, 4)`: las ocho esquinas de cada caja, en homogéneas y
        # armadas UNA vez en `build`. Ver `visible_chunks`.
        self._corners = np.zeros((0, 4), dtype=np.float32)
        self._pipeline = None
        self._bind = None
        self._layout = None
        self._ub = None
        # 16 de la matriz + 4 de la luz.
        self._camera = np.zeros(20, dtype=np.float32)
        self._camera[:16] = np.eye(4, dtype=np.float32).reshape(16)
        self.light = (0.35, 0.86, 0.37)
        self.drawn = 0
        self.culled = 0

    @property
    def grid(self) -> ChunkGrid:
        return self._grid

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def set_camera(self, view_proj) -> None:
        self._camera[:16] = np.asarray(view_proj, dtype=np.float32).reshape(16)

    def build(self, world, destination: RenderDestination) -> None:
        gfx = self._gfx
        self._ub = gfx.create_buffer(
            size=self._camera.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="terrain-cam",
        )
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(
                    slot=0,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.VERTEX | ShaderStage.FRAGMENT,
                ),
            )
        )
        self._bind = gfx.create_bind_group(self._layout, (self._ub,), label="terrain-cam")
        for cz in range(self._grid.count_z):
            for cx in range(self._grid.count_x):
                vertex_data, index_data = chunk_mesh(self._grid, cx, cz)
                self._chunks.append(
                    {
                        "vb": gfx.create_buffer(
                            data=vertex_data, usage=BufferUsage.VERTEX, label=f"terrain-v{cx}-{cz}"
                        ),
                        "ib": gfx.create_buffer(
                            data=index_data, usage=BufferUsage.INDEX, label=f"terrain-i{cx}-{cz}"
                        ),
                        "count": int(index_data.size),
                        "bounds": self._grid.world_bounds(cx, cz),
                        "height": self._grid.height_range(cx, cz),
                    }
                )
        # Las esquinas no cambian nunca —la caja de un chunk es su rectángulo y
        # su rango de alturas, los dos fijos— así que se arman aquí y no por
        # frame. Ver `visible_chunks`.
        corners = np.empty((len(self._chunks), 8, 4), dtype=np.float32)
        for i, ch in enumerate(self._chunks):
            x0, z0, x1, z1 = ch["bounds"]
            y0, y1 = ch["height"]
            corners[i] = [[x, y, z, 1.0] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        self._corners = corners.reshape(-1, 4)
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=SHADER,
                vertex_layouts=(_VERTEX,),
                bind_layouts=(self._layout,),
                color_formats=destination.color_formats,
                depth=DepthState(compare=CompareFunction.LESS, write=True),
                # BACK: los triángulos van antihorarios vistos desde arriba, que
                # es de donde se mira un terreno. Con el winding al revés
                # desaparece entero y el síntoma es una escena vacía.
                cull=CullMode.BACK,
                label="terrain",
            )
        )

    def extract(self, frame) -> int:
        self._camera[16:19] = np.asarray(self.light, dtype=np.float32)
        self._gfx.write_buffer(self._ub, self._camera)
        return int(self._camera.nbytes)

    def visible_chunks(self) -> list[int]:
        """Índices de los chunks que la cámara ve, por su caja envolvente.

        Se prueban las **ocho esquinas** contra el volumen de recorte. Con solo
        el centro, un chunk cuyo centro cae fuera pero cuyo borde entra se
        descarta y aparece un agujero al mirar de lado.

        **De una sola multiplicación de matrices, no de un bucle de Python.**
        Esto corre por frame y antes armaba un array de 8×4 por chunk: con 16×16
        chunks son 256 llamadas a `np.array` con una lista por comprensión
        dentro, y el culling —que existe para ahorrar tiempo— costaba más que
        dibujarlo todo. Las esquinas se arman una vez en `build`, y aquí solo
        queda una `(n·8, 4) @ (4, 4)` y seis comparaciones vectorizadas.
        """
        n = len(self._chunks)
        if n == 0:
            return []
        vp = self._camera[:16].reshape(4, 4)
        clip = (self._corners @ vp).reshape(n, 8, 4)
        w = np.abs(clip[:, :, 3])
        x, y, z = clip[:, :, 0], clip[:, :, 1], clip[:, :, 2]
        # Un chunk se descarta solo si TODAS sus esquinas caen del mismo lado de
        # un plano. Descartar cuando alguna cae fuera recortaría todo lo que
        # asome por el borde de la pantalla.
        fuera = (
            (x < -w).all(axis=1)
            | (x > w).all(axis=1)
            | (y < -w).all(axis=1)
            | (y > w).all(axis=1)
            | (z < 0.0).all(axis=1)
            | (z > w).all(axis=1)
        )
        return np.flatnonzero(~fuera).tolist()

    def render(self, render_pass) -> None:
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(0, self._bind)
        visible = self.visible_chunks()
        self.drawn = len(visible)
        self.culled = len(self._chunks) - self.drawn
        for i in visible:
            ch = self._chunks[i]
            render_pass.set_vertex_buffer(0, ch["vb"])
            render_pass.set_index_buffer(ch["ib"], IndexFormat.UINT32)
            render_pass.draw_indexed(ch["count"])
