"""El nivel importado, dibujado por submalla (L3) — subsistema 72 de la Fase 21.

La plantilla es `TerrainFeature`, **no `InstancedMeshFeature`**: un nivel no son
N objetos repetidos, es *una* geometría con K trozos que llevan materiales
distintos. Modelarlo como grupos instanciados obliga a un buffer de vértices por
material y a escribir sus streams cada frame, que es de donde salía el coste.

Con `first_index` y `first_instance` —la enmienda de la RHI de esta misma fase—
el nivel entero es **un buffer de vértices, uno de índices y dos streams por
instancia escritos una sola vez**, más K llamadas de dibujo con su rango. Medido
sobre 131.072 triángulos: **253,10 µs con 16 submallas contra 35,05** por este
camino, y 2.107,95 contra 249,00 con 128 — entre ×7,1 y ×8,5. El coste venía de
las llamadas a `write_buffer`, que cuestan ~10 µs escriban 4 bytes o 12, no de
los bytes.

## Tres cosas que aquí no se duplican, y por qué

- **`material_base_color`** sale de `engine.render.materials`. Dos copias del
  muestreo pueden divergir en el `baseColorFactor` o en la rama por defecto, y el
  síntoma sería que el nivel y los objetos se pintan con materiales distintos sin
  que nada lance.
- **`instance_world`** sale del mismo `InstanceLayout` que usa el pase de sombra.
  Calcular el mundo de otra forma aquí dejaría **la sombra proyectada desde una
  geometría distinta de la dibujada**, que es el fallo mudo que `draw_geometry`
  existe para impedir.
- **`bind_geometry`** enlaza los streams. Es la única definición desde que el
  pase de identificadores se dejó dos fuera y reventaba con cualquier caster que
  declarase rotación.

La ruta iluminada comparte los recursos y el generador WGSL de las
instancias. La ruta difusa mínima conserva el uniforme de 80 bytes para
diagnósticos. El descarte visual no elimina emisores del mapa de sombras.
"""

from __future__ import annotations

import numpy as np

from engine.render.feature import RenderFeature
from engine.render.materials import (
    MAX_SIZE_CLASSES,
    wgsl_material_arrays,
    wgsl_material_sampling,
)
from engine.render.passes import RenderDestination, RenderStage
from engine.render.vertex import LEVEL_LAYOUT, bind_geometry
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    CullMode,
    DepthState,
    PipelineDesc,
    ShaderStage,
    TextureViewDesc,
    ViewDimension,
)

#: Binding del buffer de PBR/color por material. Va detrás de las clases de
#: tamaño, igual que en `InstancedMeshFeature`, para que los dos shaders
#: numeren igual y una lectura cruzada de los dos no confunda.
SLOT_PBR_TABLE = 3 + MAX_SIZE_CLASSES

#: Marca de «esta submalla no declara material». **No es un slot.**
#:
#: Antes esto valía `0`, con el comentario «el slot 0 es blanco mientras nadie
#: lo registre». Esa condición **nunca se cumple en el camino real**:
#: `register_gltf_materials` le da el slot 0 al primer material usado, así que
#: una primitiva sin material salía pintada **con el color del material 0**, bit
#: a bit y sin un solo log. Es el caso de autoría más común que existe —un trozo
#: de nivel que en Blender se quedó sin material— y el síntoma se lee como error
#: del artista, no del importador.
SIN_MATERIAL = -1


def _shader() -> str:
    """El WGSL del nivel. Se genera porque `MAX_SIZE_CLASSES` es un eje suyo."""
    return f"""
struct Camara {{
    view_proj: mat4x4f,
    luz: vec4f,
}}
@group(0) @binding(0) var<uniform> cam: Camara;
// La tabla la lee el FRAGMENT: los storage buffers en la etapa de vértice
// dependen de un límite del adaptador que no todos garantizan.
@group(0) @binding(1) var<storage, read> materiales: array<u32>;
@group(0) @binding(2) var muestreador: sampler;
{wgsl_material_arrays(3)}
@group(0) @binding({SLOT_PBR_TABLE}) var<storage, read> material_pbr: array<vec4f>;
{wgsl_material_sampling()}
{LEVEL_LAYOUT.wgsl()}

struct VSIn {{
    @location(0) pos: vec3f,
    @location(1) normal: vec3f,
    @location(2) uv: vec2f,
    @location(3) ipos: vec3f,
    @location(4) islot: u32,
}}
struct VSOut {{
    @builtin(position) clip: vec4f,
    @location(0) normal: vec3f,
    @location(1) uv: vec2f,
    @location(2) @interpolate(flat) slot: u32,
}}

@vertex
fn vs(in: VSIn) -> VSOut {{
    // **El mismo `instance_world` que usa el pase de sombra.** El nivel viene ya
    // en mundo desde el aplanado del grafo, así que `ipos` es cero y esto es la
    // identidad; calcularlo de otra forma aquí haría que la sombra saliera de
    // una geometría distinta de la dibujada el día que dejara de serlo.
    let world = instance_world(in.pos, in.ipos, vec4f(0.0, 0.0, 0.0, 1.0), vec3f(1.0));
    var out: VSOut;
    out.clip = cam.view_proj * vec4f(world, 1.0);
    out.normal = in.normal;
    out.uv = in.uv;
    out.slot = in.islot;
    return out;
}}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {{
    // Renormalizar: entre dos vértices la interpolación lineal de dos unitarios
    // no es unitaria, y sin esto salen bandas más oscuras a mitad de triángulo.
    let n = normalize(in.normal);
    let base = material_base_color(in.slot, in.uv);
    let difusa = max(dot(n, normalize(cam.luz.xyz)), 0.0);
    return vec4f(base.rgb * (0.25 + 0.75 * difusa), 1.0);
}}
"""


class _Geometria:
    """Lo que `bind_geometry` necesita enlazar. **No es un grupo instanciado.**

    Tiene los nombres de `_Grupo` porque `bind_geometry` es la única definición
    del orden de streams y no va a crecer una segunda firma para un caso. Los dos
    streams opcionales van a `None`: el nivel no rota ni escala, ya viene en
    mundo.
    """

    __slots__ = ("ib", "instance_vb", "material_vb", "rot_vb", "scale_vb", "vb")

    def __init__(self, vb, ib, instance_vb, material_vb) -> None:
        self.vb = vb
        self.ib = ib
        self.instance_vb = instance_vb
        self.material_vb = material_vb
        self.rot_vb = None
        self.scale_vb = None


class _Bounds:
    """Ocho esquinas por rango. Los planos se prueban en clip antes de dividir por w."""

    __slots__ = ("clip", "corners", "extreme", "flags", "mask", "tolerance", "values", "visible")

    def __init__(self, mesh, ranges):
        count = len(ranges)
        self.corners = np.ones((count, 8, 4), dtype=np.float32)
        vertices = np.asarray(mesh.vertices).reshape(-1, 8)
        indices = np.asarray(mesh.indices).ravel()
        pattern = np.array([[i & 1, i & 2, i & 4] for i in range(8)], dtype=bool)
        for index, (start, length, _) in enumerate(ranges):
            if length:
                points = vertices[indices[start : start + length], :3]
                self.corners[index, :, :3] = np.where(
                    pattern, points.max(axis=0), points.min(axis=0)
                )
        self.clip = np.empty_like(self.corners)
        self.values = np.empty((count, 8), dtype=np.float32)
        self.extreme = np.empty(count, dtype=np.float32)
        self.tolerance = np.empty_like(self.extreme)
        self.flags = np.empty(count, dtype=bool)
        self.visible = bytearray(count)
        self.mask = np.frombuffer(self.visible, dtype=bool)

    def _plane(self, values):
        np.maximum.reduce(values, axis=1, out=self.extreme)
        np.greater_equal(self.extreme, self.tolerance, out=self.flags)
        np.logical_and(self.mask, self.flags, out=self.mask)

    def update(self, matrix):
        np.matmul(self.corners, matrix.reshape(4, 4), out=self.clip)
        self.mask.fill(True)
        w = self.clip[:, :, 3]
        np.abs(w, out=self.values)
        np.maximum.reduce(self.values, axis=1, out=self.tolerance)
        self.tolerance *= -4.768372e-7
        np.minimum(self.tolerance, -1e-5, out=self.tolerance)
        for axis in range(3):
            component = self.clip[:, :, axis]
            np.subtract(w, component, out=self.values)
            self._plane(self.values)
            if axis == 2:
                self._plane(component)
            else:
                np.add(w, component, out=self.values)
                self._plane(self.values)


class LevelFeature(RenderFeature):
    """Dibuja un nivel importado, una llamada por submalla. Etapa SCENE.

    ``mesh`` es el ``MeshAsset`` que sale de `import_glb`: vértices ya en mundo y
    submallas ``(primer índice, cantidad, material)``. ``slots`` traduce el
    material del glTF al slot de la tabla, y es lo que devuelve
    `register_gltf_materials` — un material que ninguna primitiva pide sale con
    −1 y no llega hasta aquí.

    `draws` y `uploaded_bytes` quedan con lo del último frame. Son contadores y
    no comentarios: la afirmación de que aquí no se escribe nada por frame vale
    lo que valga poder medirla.
    """

    stage = RenderStage.SCENE
    pass_label = "level"

    __slots__ = (
        "_bind",
        "_bounds",
        "_camera",
        "_default_slot",
        "_geometry",
        "_gfx",
        "_last_light",
        "_layout",
        "_light_buf",
        "_materials",
        "_materials_generation",
        "_mesh",
        "_pipeline",
        "_slots",
        "_submeshes",
        "_ub",
        "draws",
        "frustum_culling",
        "light",
        "lighting",
        "uploaded_bytes",
    )

    def __init__(
        self,
        gfx,
        mesh,
        materials,
        slots=(),
        *,
        default_slot=None,
        lit=False,
        lights=None,
        shadow=None,
        frustum_culling=True,
    ) -> None:
        self._gfx = gfx
        self._default_slot = SIN_MATERIAL if default_slot is None else int(default_slot)
        self._mesh = mesh
        self._materials = materials
        self._slots = tuple(int(s) for s in slots)
        self._submeshes = tuple(mesh.submeshes)
        if not self._submeshes:
            # Sin submallas no hay nada que dibujar por rango, y una malla
            # importada siempre trae al menos una. Llegar aquí con cero significa
            # que quien construye pasó un `MeshAsset` armado a mano.
            raise ValueError("el MeshAsset no trae submallas: no hay rangos que dibujar")

        # **Ninguna submalla puede quedarse sin slot en silencio.** Pintarla con
        # el material 0 —lo que pasaba antes— produce una superficie con el
        # material de al lado, que se lee como fallo del asset. Si el `.glb`
        # trae primitivas sin material, quien construye tiene que decir con qué
        # se pintan: el material por defecto de glTF es blanco, y este objeto no
        # puede registrarlo porque la tabla no es suya.
        if self._default_slot < 0:
            sin_resolver = [
                i for i in range(len(self._submeshes)) if self.slot_of(i) == SIN_MATERIAL
            ]
            if sin_resolver:
                raise ValueError(
                    f"las submallas {sin_resolver} no declaran material y no se dio "
                    f"`default_slot`. glTF dice que su material es blanco (1,1,1,1); "
                    f"registra uno en la MaterialTable y pásalo, o el nivel saldría "
                    f"pintado con el material 0 sin que nada lo diga"
                )
        self.frustum_culling = frustum_culling
        self._bounds = None
        self.lighting = None
        if lit or lights is not None or shadow is not None:
            from engine.render.instanced import InstancedMeshFeature

            self.lighting = InstancedMeshFeature(
                gfx,
                (),
                None,
                materials=materials,
                lights=lights,
                shadow=shadow,
                _external_layout=LEVEL_LAYOUT,
            )
        self._pipeline = None
        self._bind = None
        self._layout = None
        self._ub = None
        self._geometry = None
        self._materials_generation = -1
        # 16 de la matriz + 4 de la luz, igual que el terreno.
        self._camera = np.zeros(20, dtype=np.float32)
        self._camera[:16] = np.eye(4, dtype=np.float32).reshape(16)
        self.light = (0.35, 0.86, 0.37)
        self._last_light = None
        self._light_buf = np.zeros(3, dtype=np.float32)
        self.draws = 0
        self.uploaded_bytes = 0

    @property
    def instance_layout(self):
        """El layout que este caster enlaza. Lo pide el pase de sombra.

        Sin esta property, `caster_layout` lanza — y lanzar es lo correcto: el
        default mudo que había antes construía el pipeline de sombra con la
        variante base y proyectaba la sombra de otra escena.
        """
        return LEVEL_LAYOUT

    @property
    def submesh_count(self) -> int:
        return len(self._submeshes)

    @property
    def triangle_count(self) -> int:
        return len(self._mesh.indices) // 3

    def slot_of(self, submesh: int) -> int:
        """El slot de material de una submalla. Observable, no comentario.

        Si la submalla no resuelve a un slot devuelve `SIN_MATERIAL`, y quien
        construye la feature ya se encontró el error: `__init__` no deja pasar
        una submalla sin resolver salvo que le hayan dicho con qué pintarla.
        """
        material = self._submeshes[submesh][2]
        if material < 0 or material >= len(self._slots) or self._slots[material] < 0:
            return self._default_slot
        return self._slots[material]

    def set_camera(self, view_proj, eye=None) -> None:
        if (
            isinstance(view_proj, np.ndarray)
            and view_proj.dtype == np.float32
            and view_proj.size == 16
            and view_proj.flags.c_contiguous
        ):
            self._camera[:16] = view_proj.ravel()
        else:
            self._camera[:16] = np.asarray(view_proj, dtype=np.float32).reshape(16)

        if self.lighting is not None:
            self.lighting.set_camera(self._camera[:16], eye=eye)

    def set_pbr(self, params, *, eye=None):
        if self.lighting is None:
            raise ValueError("crea el nivel con lit=True para usar PBR")
        self.lighting.set_pbr(params, eye=eye)

    def set_environment(self, environment, **options):
        if self.lighting is None:
            raise ValueError("crea el nivel con lit=True para usar IBL")
        return self.lighting.set_environment(environment, **options)

    def build(self, world, destination: RenderDestination) -> None:
        gfx = self._gfx
        self._bounds = _Bounds(self._mesh, self._submeshes)
        if self.lighting is None:
            self._ub = gfx.create_buffer(
                size=self._camera.nbytes,
                usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
                label="level-cam",
            )
        else:
            self.lighting.set_camera(self._camera[:16])
            self.lighting.build(world, destination)

        vertices = np.ascontiguousarray(self._mesh.vertices, dtype=np.float32)
        index_data = np.ascontiguousarray(self._mesh.indices, dtype=np.uint32)
        # **Los dos streams por instancia se escriben AQUÍ y no se vuelven a
        # tocar.** Una entrada por submalla: la posición es cero porque el nivel
        # ya viene en mundo, y el slot es el material que le toca. Es lo que
        # permite que `extract` no escriba más que el uniforme.
        posiciones = np.zeros((len(self._submeshes), 3), dtype=np.float32)
        slots = np.array([self.slot_of(i) for i in range(len(self._submeshes))], dtype=np.uint32)

        self._geometry = _Geometria(
            vb=gfx.create_buffer(data=vertices, usage=BufferUsage.VERTEX, label="level-v"),
            ib=gfx.create_buffer(data=index_data, usage=BufferUsage.INDEX, label="level-i"),
            instance_vb=gfx.create_buffer(
                data=posiciones, usage=BufferUsage.VERTEX, label="level-ipos"
            ),
            material_vb=gfx.create_buffer(
                data=slots, usage=BufferUsage.VERTEX, label="level-islot"
            ),
        )

        if self.lighting is not None:
            return
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(
                    slot=0,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.VERTEX | ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=1, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.FRAGMENT
                ),
                Binding(slot=2, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT),
                *(
                    Binding(
                        slot=3 + i,
                        type=BindingType.TEXTURE_2D,
                        visibility=ShaderStage.FRAGMENT,
                        # `D2_ARRAY` en el binding **y** en la vista del grupo.
                        # No hay `TEXTURE_2D_ARRAY` en `BindingType`: la
                        # dimensión es un campo aparte, y declararla en un solo
                        # sitio da un desajuste de layout al crear el pipeline.
                        dimension=ViewDimension.D2_ARRAY,
                    )
                    for i in range(MAX_SIZE_CLASSES)
                ),
                Binding(
                    slot=SLOT_PBR_TABLE,
                    type=BindingType.STORAGE_BUFFER_RO,
                    visibility=ShaderStage.FRAGMENT,
                ),
            )
        )
        self._rebuild_bind_group()
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=_shader(),
                vertex_layouts=LEVEL_LAYOUT.layouts(),
                bind_layouts=(self._layout,),
                color_formats=destination.color_formats,
                depth=DepthState(compare=CompareFunction.LESS, write=True),
                # BACK: el aplanado del grafo ya invirtió el winding de lo que
                # venía espejado, así que la orientación del asset es la buena.
                # Con el culling al revés el nivel desaparece entero, y el
                # síntoma es una escena vacía en vez de un fallo.
                cull=CullMode.BACK,
                label="level",
            )
        )

    def _rebuild_bind_group(self) -> None:
        """Rehace el grupo cuando la tabla de materiales cambia de textura.

        Crecer un array de materiales no lo redimensiona: lo **sustituye** por
        otro objeto. Sin rehacer el grupo no hay error ninguno —el grupo sigue
        siendo válido— y los materiales se quedan congelados en la textura
        anterior.
        """
        materiales = self._materials
        arrays = tuple(
            (textura, TextureViewDesc(dimension=ViewDimension.D2_ARRAY))
            for textura in materiales.arrays
        )
        self._bind = self._gfx.create_bind_group(
            self._layout,
            (self._ub, materiales.table, materiales.sampler, *arrays, materiales.pbr_table),
            label="level",
        )
        self._materials_generation = materiales.generation

    def extract(self, frame, *, sync_materials: bool = True) -> int:
        """El uniforme y **la tabla de materiales**. La geometría, nunca.

        `self._materials.sync()` estaba sin llamar, y el nivel salía **negro**:
        tres draws emitidos, cero excepciones, cero logs, todos los píxeles a
        `(0,0,0)`. Sin sincronizar, el buffer PBR nunca se escribe, la GPU lo lee
        a ceros y `base * material_pbr[...]` da cero.

        Peor que el fallo: **los tres consumidores lo llamaban a mano** —el slice
        y los dos bancos—, así que los criterios pasaban en verde porque el banco
        hacía el paso de montaje que le tocaba al motor. Es el defecto del
        observable que escribe el banco, aplicado al montaje.

        Y va **aquí**, no antes de `begin_frame`, porque el presupuesto de subida
        troceada de `MaterialTable` está pensado por frame: llamarlo fuera deja
        `MAX_UPLOAD_BYTES_PER_FRAME` sin gobernar nada.

        Los streams por instancia siguen escribiéndose solo en `build`. Devolver
        los bytes es lo que hace falsable esa afirmación: si algún día esto
        empieza a subir la geometría por frame, el número lo dice antes que el
        reloj. En régimen permanente `sync()` devuelve 0 y esto son los 80 B del
        uniforme.
        """
        if self.lighting is not None:
            self.uploaded_bytes = self.lighting.extract(frame, sync_materials=sync_materials)
            return self.uploaded_bytes
        light = self.light
        if light != self._last_light:
            self._light_buf[0] = light[0]
            self._light_buf[1] = light[1]
            self._light_buf[2] = light[2]
            self._last_light = tuple(light) if not isinstance(light, tuple) else light
        self._camera[16:19] = self._light_buf
        self._gfx.write_buffer(self._ub, self._camera)
        synced = int(self._materials.sync()) if sync_materials else 0
        self.uploaded_bytes = int(self._camera.nbytes) + synced
        return self.uploaded_bytes

    def draw_geometry(self, render_pass) -> int:
        """Enlaza y emite **un draw por submalla**, con su rango. Devuelve draws.

        **La única definición del dibujo del nivel**, y la comparte con el pase
        de sombras. Duplicar el bucle allí significaría que el día que una
        submalla deje de dibujarse aquí siga proyectando sombra — geometría
        invisible que tapa la luz.

        `first_instance` es el número de submalla, y ahí está el punto entero del
        subsistema: el slot de material viaja **por instancia**, así que apuntar
        cada draw a su entrada del stream es lo que permite que K materiales
        salgan de un solo buffer de vértices.
        """
        return self._draw_ranges(render_pass, None)

    def _draw_ranges(self, render_pass, visible):
        bind_geometry(render_pass, self._geometry)
        emitted = 0
        for i, (first, count, _material) in enumerate(self._submeshes):
            if visible is None or visible[i]:
                render_pass.draw_indexed(count, instances=1, first_index=first, first_instance=i)
                emitted += 1
        return emitted

    def render(self, render_pass) -> None:
        if self.lighting is None:
            if self._materials.generation != self._materials_generation:
                self._rebuild_bind_group()
            render_pass.set_pipeline(self._pipeline)
            render_pass.set_bind_group(0, self._bind)
        else:
            self.lighting.bind_scene(render_pass)
        if self.frustum_culling:
            self._bounds.update(self._camera[:16])
            if not self._bounds.mask.all():
                self.draws = self._draw_ranges(render_pass, self._bounds.visible)
                return
        self.draws = self.draw_geometry(render_pass)

    def close(self) -> None:
        """No cierra la tabla de materiales: se la pasó quien la construyó.

        Cerrarla aquí destruiría texturas que otra feature puede seguir usando.
        La misma regla que `InstancedMeshFeature`, y por la misma razón.
        """
        self._geometry = None
        self._bounds = None
        if self.lighting is not None:
            self.lighting.close()


__all__ = ["SIN_MATERIAL", "SLOT_PBR_TABLE", "LevelFeature"]
