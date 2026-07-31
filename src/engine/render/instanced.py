"""Render instanciado alimentado por columnas del ECS (L3).

La pieza que valida el contrato de columnas de Fase 3: una columna de campo
vectorial ``(n, 3)`` float32 C-contigua es exactamente el layout de un vertex
buffer por instancia, así que la extracción es un ``write_buffer`` por tabla
y nada más.
"""

import math
from dataclasses import dataclass

import numpy as np

from engine.core.log import get_logger
from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    CullMode,
    DepthState,
    Frame,
    IndexFormat,
    PipelineDesc,
    RenderPass,
    ShaderStage,
    TextureFormat,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
)

_log = get_logger("render.instanced")

# Presupuestos declarados en docs/design/frame-v1.md §2, con su medición.
MAX_BYTES_PER_FRAME = 2 * 1024 * 1024  # 73 µs/MiB medidos → ~0,15 ms
MAX_TABLES_PER_STREAM = 8  # cada write_buffer extra cuesta 12–20 µs medidos

# El layout de vértice que ESTA feature sabe dibujar. Estaba escondido en un
# `stride=24` escrito a mano, y esa opacidad tenía consecuencias: el panel de
# 5b metió una malla de 8 floats por vértice en el pipeline de stride 24 y
# cubrió 4.096 de 4.096 píxeles **sin excepción y sin aviso**, solo con un
# color distinto. Ahora la constante es explícita y `_validar_malla` la exige.
VERTEX_FLOATS = 6  # posición(3) + normal(3)
VERTEX_STRIDE = VERTEX_FLOATS * 4

SHADER = """
struct Camera {
    view_proj: mat4x4f,
}
@group(0) @binding(0) var<uniform> cam: Camera;

struct VSIn {
    @location(0) pos: vec3f,
    @location(1) normal: vec3f,
    @location(2) ipos: vec3f,
    @location(3) icol: vec4f,
}
struct VSOut {
    @builtin(position) clip: vec4f,
    @location(0) col: vec3f,
}

@vertex
fn vs(in: VSIn) -> VSOut {
    let world = in.pos * 0.5 + in.ipos;
    let light = normalize(vec3f(0.4, 0.85, 0.35));
    let shade = 0.25 + 0.75 * max(dot(in.normal, light), 0.0);
    var out: VSOut;
    out.clip = cam.view_proj * vec4f(world, 1.0);
    out.col = in.icol.rgb * shade;
    return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
    return vec4f(in.col, 1.0);
}
"""


@dataclass(slots=True, frozen=True)
class MeshData:
    """Malla estática: vértices (pos+normal entrelazados) e índices."""

    vertices: np.ndarray  # (v, 6) float32
    indices: np.ndarray  # (i,) uint32


class MeshLayoutError(ValueError):
    """La malla no encaja en el pipeline de esta feature."""


def _validar_malla(mesh, origen: str) -> None:
    """Comprueba que la malla es dibujable ANTES de subirla.

    Sin esto, una malla con otro layout no falla: se interpreta con el stride
    equivocado y dibuja geometría incorrecta en silencio. Un asset recargado en
    caliente puede cambiar de forma entre dos versiones, así que la validación
    va en el camino de subida, no solo en el arranque.
    """
    v, i = mesh.vertices, mesh.indices
    if v.ndim != 2 or v.shape[1] != VERTEX_FLOATS:
        raise MeshLayoutError(
            f"{origen}: vértices con forma {v.shape}, esta feature dibuja "
            f"(v, {VERTEX_FLOATS}) — posición(3) + normal(3)"
        )
    if v.dtype != np.float32:
        raise MeshLayoutError(f"{origen}: vértices {v.dtype}, se esperaba float32")
    if i.dtype != np.uint32:
        raise MeshLayoutError(f"{origen}: índices {i.dtype}, se esperaba uint32")
    if not v.flags["C_CONTIGUOUS"] or not i.flags["C_CONTIGUOUS"]:
        raise MeshLayoutError(f"{origen}: los arrays deben ser C-contiguos para subir sin copia")
    if len(i) % 3:
        raise MeshLayoutError(f"{origen}: {len(i)} índices no son triángulos completos")
    if len(i) and int(i.max()) >= len(v):
        raise MeshLayoutError(
            f"{origen}: índice {int(i.max())} fuera de rango para {len(v)} vértices"
        )


def cube_mesh() -> MeshData:
    """Cubo unitario con normales por cara: 24 vértices, 36 índices."""
    faces = [
        ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
        ((0, 0, -1), [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),
        ((1, 0, 0), [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)]),
        ((-1, 0, 0), [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)]),
        ((0, 1, 0), [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)]),
        ((0, -1, 0), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
    ]
    vertices = np.zeros((24, 6), dtype=np.float32)
    indices = np.zeros(36, dtype=np.uint32)
    for f, (normal, corners) in enumerate(faces):
        for v, corner in enumerate(corners):
            vertices[f * 4 + v, :3] = corner
            vertices[f * 4 + v, 3:] = normal
        base = f * 4
        indices[f * 6 : f * 6 + 6] = [base, base + 1, base + 2, base, base + 2, base + 3]
    return MeshData(vertices=vertices, indices=indices)


class InstancedMeshFeature(RenderFeature):
    """Dibuja una malla una vez por entidad, con la posición leída del ECS.

    Emite **un solo** ``draw_indexed`` para todas las tablas: la RHI v1 no
    expone ``offset`` en ``set_vertex_buffer`` ni ``first_instance`` en
    ``draw_indexed``, así que un draw por tabla dibujaría todas con los datos
    de la primera (hallazgo bloqueante del panel). Como ``write_buffer`` sí
    acepta offset, cada tabla escribe en su tramo del mismo buffer.
    """

    __slots__ = (
        "_bind_group",
        "_camera",
        "_capacity",
        "_color_buffer",
        "_gfx",
        "_handle",
        "_ib",
        "_index_count",
        "_instance_vb",
        "_layout",
        "_mesh_version",
        "_pendiente",
        "_pipeline",
        "_position_component",
        "_query",
        "_ub",
        "_vb",
        "instances",
        "mesh_uploads",
        "tables",
    )

    def __init__(self, gfx, mesh, position_component: type) -> None:
        """``mesh`` es un ``MeshData`` estático o un ``Handle`` de asset.

        Con handle la malla puede **no existir todavía** al construir (la carga
        es asíncrona por diseño) y puede **cambiar de forma** en caliente. Las
        dos cosas se resuelven en ``extract``, que es el único punto donde
        existe un frame abierto en el que subir.
        """
        self._gfx = gfx
        self._position_component = position_component
        self._capacity = 0
        self._index_count = 0
        self._mesh_version = -1
        self._vb = None
        self._ib = None
        self.instances = 0
        self.tables = 0
        self.mesh_uploads = 0
        self._camera = np.zeros(16, dtype=np.float32)
        self._handle = mesh if hasattr(mesh, "snapshot") else None
        # La malla estática se valida YA —fallar en el constructor es mejor que
        # fallar en el primer frame— pero se sube en ``build()``, porque crear
        # recursos GPU es lo que ``build()`` significa en el contrato de
        # ``RenderFeature`` y el arranque depende de ese orden.
        self._pendiente = None if self._handle is not None else mesh
        if self._pendiente is not None:
            _validar_malla(self._pendiente, "malla estática")

    @property
    def mesh_ready(self) -> bool:
        return self._ib is not None

    def _subir_malla(self, mesh, version: int) -> int:
        """Crea los buffers de la malla. Devuelve los bytes escritos.

        Se crean buffers NUEVOS en vez de reescribir los existentes: el tamaño
        cambia entre versiones de un asset, y los viejos mueren por refcount en
        cuanto nadie los referencia. Ocurre antes de cualquier escritura del
        frame, así que no puede perder datos ya escritos — que fue el modo de
        fallo del redimensionado de instancias en la Fase 4.
        """
        gfx = self._gfx
        self._vb = gfx.create_buffer(data=mesh.vertices, usage=BufferUsage.VERTEX, label="malla-vb")
        self._ib = gfx.create_buffer(data=mesh.indices, usage=BufferUsage.INDEX, label="malla-ib")
        self._index_count = len(mesh.indices)
        self._mesh_version = version
        self.mesh_uploads += 1
        return int(mesh.vertices.nbytes + mesh.indices.nbytes)

    def _sincronizar_malla(self) -> int:
        """Sube la malla del handle si su versión cambió. Devuelve bytes."""
        if self._handle is None:
            return 0
        mesh, version = self._handle.snapshot()
        if mesh is None or version == self._mesh_version:
            return 0
        _validar_malla(mesh, self._handle.source)
        escritos = self._subir_malla(mesh, version)
        _log.info(
            "malla %s subida (v%d, %d índices)", self._handle.source, version, len(mesh.indices)
        )
        return escritos

    def build(self, world: World, color_format: TextureFormat) -> None:
        gfx = self._gfx
        self._ub = gfx.create_buffer(
            size=self._camera.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="camara",
        )
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        self._bind_group = gfx.create_bind_group(self._layout, (self._ub,))
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=SHADER,
                vertex_layouts=(
                    VertexBufferLayout(
                        stride=VERTEX_STRIDE,
                        attributes=(
                            VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),
                            VertexAttribute(location=1, format=VertexFormat.FLOAT32X3, offset=12),
                        ),
                    ),
                    VertexBufferLayout(
                        stride=12,
                        per_instance=True,
                        attributes=(
                            VertexAttribute(location=2, format=VertexFormat.FLOAT32X3, offset=0),
                        ),
                    ),
                    VertexBufferLayout(
                        stride=4,
                        per_instance=True,
                        attributes=(
                            VertexAttribute(location=3, format=VertexFormat.UNORM8X4, offset=0),
                        ),
                    ),
                ),
                bind_layouts=(self._layout,),
                color_formats=(color_format,),
                depth=DepthState(),
                cull=CullMode.BACK,
                label="instanced-mesh",
            )
        )
        if self._pendiente is not None:
            self._subir_malla(self._pendiente, 0)
            self._pendiente = None
        self._query = world.query(self._position_component)
        self._grow(self._required_capacity())
        self._upload_colors()  # bytes de carga inicial: fuera del frame

    def _required_capacity(self) -> int:
        """Dimensionado por la CAPACIDAD de las tablas, no por el recuento
        vivo: así el crecimiento del buffer GPU se sincroniza con el del ECS
        (que ya crece ×2) y deja de depender de picos de spawn.

        Refresca el matching antes de sumar: un query recién creado tiene la
        lista de tablas vacía hasta su primera iteración, con lo que la
        versión anterior devolvía siempre 1 y el buffer nacía con la capacidad
        mínima, forzando un crecimiento en el primer frame (panel).
        """
        self._query.refresh()
        return max(sum(table.capacity for table in self._query.tables), 1)

    def _grow(self, needed: int) -> None:
        capacity = 1 << max(6, math.ceil(math.log2(needed)))
        gfx = self._gfx
        self._instance_vb = gfx.create_buffer(
            size=capacity * 12,
            usage=BufferUsage.VERTEX | BufferUsage.COPY_DST,
            label="instancias-pos",
        )
        self._color_buffer = gfx.create_buffer(
            size=capacity * 4,
            usage=BufferUsage.VERTEX | BufferUsage.COPY_DST,
            label="instancias-color",
        )
        self._capacity = capacity
        _log.debug("buffer de instancias redimensionado a %d", capacity)

    def _upload_colors(self) -> int:
        """Colores decorativos por SLOT del stream, subidos al crecer.

        Deliberadamente decorativos: el slot depende del orden de tablas y de
        la fila, y ambos cambian con los swap-remove, así que un color no
        identifica a una entidad. Para color estable por entidad hay que
        extraerlo como columna, igual que las posiciones (deuda declarada).
        Devuelve los bytes escritos para que entren en el presupuesto.
        """
        rng = np.random.default_rng(11)
        colors = rng.integers(70, 255, (self._capacity, 4), dtype=np.uint8)
        colors[:, 3] = 255
        self._gfx.write_buffer(self._color_buffer, colors)
        return colors.nbytes

    def set_camera(self, view_proj: np.ndarray) -> None:
        self._camera[:] = view_proj.reshape(16)

    def extract(self, frame: Frame) -> int:
        """Una escritura por tabla, cada una en su offset del mismo buffer.

        El dimensionado ocurre ANTES de escribir nada: crecer a mitad del
        bucle sustituía el buffer por uno nuevo y vacío, y las tablas ya
        escritas se perdían — se dibujaban con basura (crítica del panel).
        """
        gfx = self._gfx
        # Lo PRIMERO: la malla puede haber llegado o cambiado desde el frame
        # anterior, y el resto de la extracción asume buffers coherentes.
        written = self._sincronizar_malla()
        gfx.write_buffer(self._ub, self._camera)
        written += self._camera.nbytes

        required = self._required_capacity()
        if required > self._capacity:
            self._grow(required)
            written += self._upload_colors()

        offset = 0
        tables = 0
        for (positions,) in self._query:
            column = positions.xyz
            n = len(column)
            gfx.write_buffer(self._instance_vb, column, offset=offset * 12)
            written += column.nbytes
            offset += n
            tables += 1
        self.instances = offset
        self.tables = tables
        if written > MAX_BYTES_PER_FRAME:
            _log.warning(
                "extracción de %.2f MiB supera el presupuesto de %.0f MiB por frame",
                written / 1048576,
                MAX_BYTES_PER_FRAME / 1048576,
            )
        if tables > MAX_TABLES_PER_STREAM:
            _log.warning(
                "%d tablas en el stream de instancias (presupuesto %d): "
                "cada write_buffer extra cuesta 12–20 µs",
                tables,
                MAX_TABLES_PER_STREAM,
            )
        return written

    def render(self, render_pass: RenderPass) -> None:
        # Sin malla no se dibuja: con un handle, los primeros frames corren
        # mientras el asset todavía viaja por el IOThread. Es el caso normal,
        # no un error.
        if not self.instances or self._ib is None:
            return
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(0, self._bind_group)
        render_pass.set_vertex_buffer(0, self._vb)
        render_pass.set_vertex_buffer(1, self._instance_vb)
        render_pass.set_vertex_buffer(2, self._color_buffer)
        render_pass.set_index_buffer(self._ib, IndexFormat.UINT32)
        render_pass.draw_indexed(self._index_count, instances=self.instances)
