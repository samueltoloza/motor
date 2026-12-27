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
from engine.light import Light, LightKind, LightSet, wgsl_lighting
from engine.light.clusters import ClusterGrid, wgsl_cluster_build, wgsl_clusters
from engine.light.ibl import EnvironmentMap, wgsl_ibl, wgsl_ibl_specular
from engine.render.feature import RenderFeature
from engine.render.materials import (
    MAX_SIZE_CLASSES,
    MaterialTable,
    wgsl_material_arrays,
    wgsl_material_sampling,
)
from engine.render.passes import RenderDestination
from engine.render.pbr import WGSL_BRDF, WGSL_SAMPLING, BrdfLut, PbrParams, wgsl_pbr
from engine.render.point_shadow import PointShadowMap, wgsl_point_shadow
from engine.render.shadow import ShadowMap, shadow_wgsl
from engine.render.vertex import (
    BASE_LAYOUT,
    VERTEX_FLOATS,
    InstanceLayout,
    bind_geometry,
)
from engine.rhi import (
    AddressMode,
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    ComputePipelineDesc,
    CullMode,
    DepthState,
    FilterMode,
    Frame,
    PipelineDesc,
    RenderPass,
    SamplerDesc,
    ShaderStage,
    TextureFormat,
    TextureSampleType,
    TextureUsage,
    TextureViewDesc,
    ViewDimension,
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

# El buffer de luces va detrás de los arrays de albedo, que ocupan los slots
# 3 … 3+MAX_SIZE_CLASSES-1 del grupo 0. Detrás van los tres de la sombra.
SLOT_LIGHTS = 3 + MAX_SIZE_CLASSES
SLOT_SHADOW = SLOT_LIGHTS + 1
SLOT_PBR = SLOT_SHADOW + 3
#: Los tres del clustering (Fase 12, subsistema 37). Existen SIEMPRE en el
#: layout, apagados con una rejilla de 1×1×1: un pipeline y un layout, no dos
#: caminos de shader que diverjan. Es la misma decisión que ya se tomó con la
#: sombra y con el PBR, y por la misma razón — el camino que menos se ejecuta es
#: el que se rompe sin que nadie lo note.
SLOT_CLUSTERS = SLOT_PBR + 4
#: Los dos del IBL difuso (subsistema 35): el mapa de cubo de irradiancia y su
#: muestreador. También existen siempre, apagados con un cubo **negro de 1×1**
#: en vez de con una rama: saltarse una lectura de un solo téxel con un `if` por
#: fragmento costaría más que la lectura.
#: Tres slots: irradiancia difusa, muestreador compartido y cadena especular
#: prefiltrada por rugosidad (subsistema 36). El muestreador es el mismo para
#: los dos mapas: los dos son cubos con CLAMP en las tres coordenadas, y dos
#: samplers idénticos serían dos sitios donde arreglar la misma costura.
SLOT_IBL = SLOT_CLUSTERS + 3
#: Los tres de la sombra de punto (subsistema 39): uniforme, atlas de seis caras
#: y muestreador de comparación. Como todo lo demás, existen SIEMPRE; apagados,
#: el uniforme lleva `enabled = 0` y el factor sale 1 sin leer la textura.
SLOT_POINT_SHADOW = SLOT_IBL + 3

#: El uniforme de la sombra de punto cuando no hay ninguna: todo ceros, y con
#: `enabled` (el índice 126) a cero el factor sale 1 sin leer la textura.
_POINT_SHADOW_APAGADA = np.zeros(128, dtype=np.float32)


def default_light_set() -> LightSet:
    """La luz que había antes, ahora como dato en vez de como constante WGSL.

    El shader hacía `0.25 + 0.75 * max(dot(n, normalize(vec3f(0.4, 0.85,
    0.35))), 0.0)`. Aquí eso es ambiente 0,25 y **una** direccional de
    intensidad 0,75 viajando en sentido contrario a aquel vector. La igualdad no
    es aproximada y hay un test que la fija: cambiar la iluminación de sitio no
    puede cambiar de paso lo que se ve, o la fase estaría metiendo dos cambios
    dentro de uno.
    """
    lights = LightSet(ambient=(0.25, 0.25, 0.25))
    lights.add(
        Light(
            kind=LightKind.DIRECTIONAL,
            direction=(-0.4, -0.85, -0.35),
            color=(1.0, 1.0, 1.0),
            intensity=0.75,
        )
    )
    return lights


# El WGSL se genera porque el número de clases de tamaño es un eje del shader
# (una rama del switch por clase) y de la RHI (un binding por clase) a la vez.
# Escribirlo dos veces es escribirlo mal: el día que MAX_SIZE_CLASSES suba, un
# switch corto no da error, solo materiales blancos.
def _shader(
    layout: InstanceLayout = BASE_LAYOUT,
    *,
    clustered: bool = False,
    divide_ibl_by_pi: bool = True,
    ibl_always_mip0: bool = False,
    point_faces_closed: bool = True,
    ibl_split: float | None = None,
) -> str:
    # Los bindings y el muestreo salen de `engine.render.materials`, que es donde
    # vive `MAX_SIZE_CLASSES`. Estaban copiados aquí, y en cuanto el nivel
    # (subsistema 72) necesitó muestrear igual, dos copias del `switch` habrían
    # sido dos formas de pintar el mismo material — sin que nada lance.
    bindings = wgsl_material_arrays(3)
    muestreo_material = wgsl_material_sampling()
    # La iluminación se genera desde `engine.light`, que es donde vive
    # `MAX_LIGHTS`. Antes esto era **una constante dentro de este string**
    # (`normalize(vec3f(0.4, 0.85, 0.35))`): el motor entero tenía una luz, no
    # tenía buffer de luces, y ninguna caía con la distancia.
    # **La indirección de luces visibles se emite UNA vez** (subsistema 37).
    # WGSL no admite redefinir una función, así que el modo directo y el
    # clustered no son dos caminos de shader: son el mismo shader con una de las
    # dos indirecciones. Eso es lo que hace falsable al criterio C3 — compara una
    # implementación consigo misma, no dos que deberían coincidir.
    #
    # El bloque del clúster va ANTES, porque `lighting_direct` lo llama y WGSL
    # exige declarar antes de usar.
    iluminacion = wgsl_lighting(group=0, binding=SLOT_LIGHTS, indirection=not clustered)
    if clustered:
        iluminacion = (
            wgsl_clusters(group=0, binding_offsets=SLOT_CLUSTERS, binding_list=SLOT_CLUSTERS + 1)
            + iluminacion
        )
    # Los bindings de sombra existen SIEMPRE, y con `enabled=0` el factor vale
    # 1: un pipeline y un layout, no dos caminos de shader que diverjan. El mapa
    # de relleno es de 1×1, así que el coste de tenerlo apagado es un téxel.
    sombra = shadow_wgsl(group=0, binding=SLOT_SHADOW) + wgsl_point_shadow(
        group=0, binding=SLOT_POINT_SHADOW, faces_closed=point_faces_closed
    )
    # La geometría de instancia la emite el LAYOUT, no una constante: es lo que
    # garantiza que el shader declare exactamente los streams que el pipeline
    # enlaza. Ver `engine.render.vertex.InstanceLayout`.
    geometria = layout.wgsl()
    # El PBR entra SIEMPRE en el shader, y se apaga con un uniforme. Generar
    # dos programas —uno con PBR y otro sin— sería tener dos caminos que
    # divergen, y el que menos se ejecuta es el que se rompe sin que nadie lo
    # note; es la misma razón por la que los bindings de sombra existen aunque
    # no haya mapa.
    pbr = WGSL_SAMPLING + WGSL_BRDF + wgsl_pbr(group=0, binding=SLOT_PBR)
    # `ibl_split` fuerza el reparto difuso/especular a una constante. Es el
    # sabotaje declarado de C1b: bajo entorno CONSTANTE el reparto se cancela
    # algebraicamente —`L·(1−S) + L·S = L` para cualquier S— así que C1 no
    # puede arbitrarlo, y hace falta un entorno con contraste para verlo.
    expr_split = "f0_ibl * ab_ibl.x + ab_ibl.y" if ibl_split is None else f"vec3f({ibl_split})"
    ibl = wgsl_ibl(group=0, binding=SLOT_IBL, divide_by_pi=divide_ibl_by_pi) + wgsl_ibl_specular(
        group=0, binding=SLOT_IBL + 2, always_mip0=ibl_always_mip0
    )
    return f"""
struct Camera {{
    view_proj: mat4x4f,
    // La posición del ojo. La necesita el especular: sin ella, `V` habría que
    // reconstruirlo de la matriz inversa dentro del fragment.
    eye: vec4f,
}}
@group(0) @binding(0) var<uniform> cam: Camera;
// La tabla la lee el FRAGMENT, no el vertex: los storage buffers en la etapa
// de vértice dependen de un límite del adaptador que no todos garantizan, y
// aquí no hace falta pagar ese riesgo por nada.
@group(0) @binding(1) var<storage, read> materiales: array<u32>;
@group(0) @binding(2) var muestreador: sampler;
{bindings}
{iluminacion}
{sombra}
{pbr}
{ibl}
{geometria}

struct PbrParams {{
    metallic: f32,
    roughness: f32,
    enabled: f32,
    pad: f32,
}}
@group(0) @binding({SLOT_PBR + 2}) var<uniform> pbr_params: PbrParams;
// Parámetros PBR **por material**, indexados por el mismo slot lógico que la
// tabla de `clase|capa`. La `z` dice si el material declaró los suyos; si no,
// manda el uniforme de escena. Que la escena siga siendo el respaldo es lo que
// permite que dieciséis materiales convivan sin tener que declararlos todos.
@group(0) @binding({SLOT_PBR + 3}) var<storage, read> material_pbr: array<vec4f>;
{muestreo_material}

struct VSIn {{
    @location(0) pos: vec3f,
    @location(1) normal: vec3f,
    @location(2) uv: vec2f,
{layout.wgsl_fields()}
}}
struct VSOut {{
    @builtin(position) clip: vec4f,
    @location(0) uv: vec2f,
    @location(1) world: vec3f,
    @location(2) @interpolate(flat) slot: u32,
    @location(3) normal: vec3f,
    @location(4) @interpolate(perspective, center) clip_depth: f32,
}}

@vertex
fn vs(in: VSIn) -> VSOut {{
    let iquat = {layout.expr_quat()};
    let iscale = {layout.expr_scale()};
    let world = instance_world(in.pos, in.ipos, iquat, iscale);
    var out: VSOut;
    out.clip = cam.view_proj * vec4f(world, 1.0);
    out.clip_depth = out.clip.w;
    out.uv = in.uv;
    // El sombreado se hace en el FRAGMENT desde que hay luces de punto: una
    // caída 1/d² evaluada por vértice e interpolada linealmente **no es** 1/d²,
    // y el criterio C10 mide exactamente esa diferencia.
    out.world = world;
    // La normal se rota TAMBIÉN. Rotar el vértice y no la normal deja la
    // iluminación pegada a la orientación original: el objeto gira y su brillo
    // no, que se lee como «el PBR está mal» y no como «falta rotar la normal».
    // Con la variante base esto es la identidad bit a bit — la escala 0,5 es
    // potencia de dos, así que `normalize(n / 0.5)` devuelve `n` exacto.
    out.normal = instance_normal(in.normal, iquat, iscale);
    out.slot = in.islot;
    return out;
}}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {{
    // El muestreo y el `baseColorFactor`, en `material_base_color`: **una sola
    // definición** para este shader, para el del nivel y para cualquier otro.
    // Va fuera del `if (pbr_params.enabled)` de abajo a propósito — el color de
    // un material no puede depender de si la escena tiene PBR encendido.
    var base = material_base_color(in.slot, in.uv);
    let n = normalize(in.normal);
    // La w de posición del fragmento difiere entre los adaptadores medidos.
    // Interpolar la w del vértice con perspectiva recupera la profundidad
    // de la superficie. El contrato de cluster_of pide su recíproco.
    let view_z = in.clip_depth;
    let screen = vec4f(in.clip.xyz, 1.0 / view_z);
    // Las dos sombras se multiplican: la direccional y la de punto tapan la
    // misma luz directa. Sumarlas o quedarse con la menor daría una caja
    // cerrada iluminada por la sombra que NO la tapa.
    let sombra_f = shadow_factor(in.world, n, view_z) * point_shadow_factor(in.world, n);
    if (pbr_params.enabled > 0.5) {{
        // El material manda sobre la escena, y la escena es el respaldo. Es la
        // misma instancia y el mismo draw: dos materiales con rugosidades
        // distintas se dibujan en la misma llamada, que es lo que hace que esto
        // sea una tabla y no dieciséis pases.
        // `2u * slot` porque la tabla lleva **dos** `vec4f` por material desde
        // que el color base viaja en ella: [0] es (metálico, rugoso, declarado)
        // y [1] el `baseColorFactor`, que ya se aplicó arriba.
        let declarado = material_pbr[2u * in.slot];
        let usa_material = declarado.z > 0.5;
        let metallic = select(pbr_params.metallic, declarado.x, usa_material);
        let roughness = select(pbr_params.roughness, declarado.y, usa_material);
        // Con PBR, la irradiancia de cada luz pasa por la BRDF en vez de
        // multiplicar el albedo a pelo.
        let v = normalize(cam.eye.xyz - in.world);
        // **El IBL, difuso y especular, con la energía repartida entre los dos.**
        // La feature es quien junta el mapa prefiltrado (L2, `engine.light`) con
        // la tabla `E_ss` (L3, `engine.render`): abajo no puede conocer a la
        // BRDF, y arriba tiene las dos cosas.
        //
        // `f0*A + B` es la aproximación de entorno dividido de Karis, la misma
        // tabla que ya usa el directo. Reusarla —en vez de una segunda LUT— es
        // lo que hace que el horno blanco de la Fase 10 siga arbitrando esto.
        let f0_ibl = mix(vec3f(0.04), base.rgb, metallic);
        let ab_ibl = pbr_lut(max(dot(n, v), 1e-4), roughness);
        let spec_ibl = {expr_split};
        // El difuso se lleva lo que el especular NO devuelve. Esto es lo que
        // salda la deuda que dejó declarada el subsistema 35: allí el difuso
        // repartía `(1 - metallic)` a secas porque restar el Fresnel sin tener
        // quien devolviera esa energía habría sido perderla. Ahora hay quien la
        // devuelve, y la suma vuelve a ser exacta — bajo entorno constante `L`,
        // albedo 1 y metalicidad 0, difuso y especular suman `L·(1−S) + L·S = L`
        // sea cual sea `S`. Sin esta resta, C1 medía **1,64 %** de exceso.
        let kd_ibl = (1.0 - metallic) * (vec3f(1.0) - spec_ibl);
        var color = base.rgb * (light_ambient() + kd_ibl * ibl_diffuse(n));
        color = color + ibl_prefiltered(n, v, roughness) * spec_ibl;
        // El bucle NO recorre «las luces»: recorre las que le tocan a este
        // fragmento. En modo directo la indirección es la identidad, así que
        // esto es el mismo bucle de la Fase 10 (criterio C3).
        let cuenta = visible_light_count(screen);
        for (var k: u32 = 0u; k < cuenta; k = k + 1u) {{
            let i = visible_light_index(screen, k);
            let e = light_irradiance(i, in.world, n) * sombra_f;
            let l = light_direction_to(i, in.world);
            color = color + pbr_shade(n, v, l, e, base.rgb, metallic, roughness);
        }}
        return vec4f(color, 1.0);
    }}
    // La sombra multiplica la luz DIRECTA, no el ambiente.
    // Sin PBR el IBL sigue entrando, y por el mismo sitio que el ambiente:
    // es ambiente medido en vez de ambiente declarado.
    let shade = light_ambient() + ibl_diffuse(n) + sombra_f * lighting_direct(in.world, n, screen);
    return vec4f(base.rgb * shade, 1.0);
}}
"""


SHADER = _shader()


@dataclass(slots=True, frozen=True)
class MeshData:
    """Malla estática: vértices (pos+normal+uv entrelazados) e índices."""

    vertices: np.ndarray  # (v, 8) float32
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
    # Una malla degenerada produce buffers de tamaño cero que la RHI rechaza
    # dentro del frame. `len(i) % 3 == 0` es cierto para cero índices y la
    # comprobación de rango se saltaba con `if len(i) and ...`, así que pasaba
    # entera la validación.
    if len(v) == 0 or len(i) == 0:
        raise MeshLayoutError(f"{origen}: malla degenerada ({len(v)} vértices, {len(i)} índices)")
    if v.ndim != 2 or v.shape[1] != VERTEX_FLOATS:
        raise MeshLayoutError(
            f"{origen}: vértices con forma {v.shape}, esta feature dibuja "
            f"(v, {VERTEX_FLOATS}) — posición(3) + normal(3) + uv(2)"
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


@dataclass(slots=True, frozen=True)
class MeshGroup:
    """Una malla y el tag que selecciona qué entidades la usan.

    ``tag=None`` significa «todas las entidades con el componente de posición»,
    que es el caso de una escena de una sola malla.
    """

    mesh: object  # MeshData o Handle[MeshAsset]
    tag: type | None = None


class _Grupo:
    """Estado vivo de un grupo: sus buffers, su query y su recuento.

    Cada grupo tiene **su propio stream de instancias**. Es lo que hace que
    varias mallas funcionen sin `first_instance`: un draw por malla, y cada uno
    lee su buffer desde la instancia 0. El intento que comparte un solo stream
    entre mallas dibuja la segunda con los datos de la primera.
    """

    __slots__ = (
        "capacity",
        "entidades",
        "handle",
        "ib",
        "index_count",
        "instance_vb",
        "instances",
        "material_vb",
        "mesh_version",
        "nombre",
        "pendiente",
        "query",
        "rot_vb",
        "scale_vb",
        "tables",
        "tag",
        "vb",
    )

    def __init__(self, mesh, tag: type | None, nombre: str) -> None:
        self.tag = tag
        self.nombre = nombre
        self.handle = mesh if hasattr(mesh, "snapshot") else None
        self.pendiente = None if self.handle is not None else mesh
        # Rechazar aquí lo que no es ni handle ni malla. Con `mesh=None` los
        # dos campos quedaban a None, así que la guarda de validación del
        # constructor no validaba nada, `build()` no subía nada y el grupo no
        # dibujaba **jamás** — sin excepción y sin un solo registro, ni en
        # DEBUG. Peor: con varios grupos el instrumento mentía (`draws=1` con
        # un grupo entero mudo). El caso realista es `MeshGroup(handle.get())`
        # justo tras `load()`, cuando `get()` devuelve None **por diseño**.
        if self.handle is None and not (hasattr(mesh, "vertices") and hasattr(mesh, "indices")):
            pista = (
                " — ¿es `handle.get()` antes de que el asset esté listo? Pasa el "
                "Handle, no su contenido: la feature ya espera a que llegue."
                if mesh is None
                else ""
            )
            raise MeshLayoutError(
                f"grupo {nombre}: se esperaba un Handle o una malla con "
                f".vertices/.indices, y llegó {type(mesh).__name__}{pista}"
            )
        self.vb = None
        self.ib = None
        self.index_count = 0
        self.mesh_version = -1
        self.capacity = 0
        self.instances = 0
        self.tables = 0
        self.query = None
        self.instance_vb = None
        self.material_vb = None
        self.rot_vb = None
        self.scale_vb = None
        self.entidades = None


def cube_mesh() -> MeshData:
    """Cubo unitario con normales y UV por cara: 24 vértices, 36 índices."""
    faces = [
        ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
        ((0, 0, -1), [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),
        ((1, 0, 0), [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)]),
        ((-1, 0, 0), [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)]),
        ((0, 1, 0), [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)]),
        ((0, -1, 0), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
    ]
    # Cada cara recorre la textura entera, con el origen arriba a la izquierda
    # (convenio de glTF, que es el que produce el importador).
    uv_cara = [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]
    vertices = np.zeros((24, VERTEX_FLOATS), dtype=np.float32)
    indices = np.zeros(36, dtype=np.uint32)
    for f, (normal, corners) in enumerate(faces):
        for v, corner in enumerate(corners):
            vertices[f * 4 + v, :3] = corner
            vertices[f * 4 + v, 3:6] = normal
            vertices[f * 4 + v, 6:8] = uv_cara[v]
        base = f * 4
        indices[f * 6 : f * 6 + 6] = [base, base + 1, base + 2, base, base + 2, base + 3]
    return MeshData(vertices=vertices, indices=indices)


def sphere_mesh(segments: int = 32, rings: int = 16) -> MeshData:
    """Esfera UV de radio 1, con normales y UV. **Subsistema 36b de la Fase 12.**

    Existe porque el criterio C1 —la energía del IBL difuso— se mide sobre una
    **esfera lambertiana**, y hasta esta fase el motor solo sabía generar un
    cubo: un cubo tiene seis normales y la convolución de irradiancia se juzga
    mal con seis muestras. El panel de diseño lo encontró contando: en todo
    `engine.render` había exactamente un generador de geometría.

    La normal **es la posición**, que es lo que hace útil a la esfera como banco
    de iluminación: cada téxel de su superficie mira en una dirección distinta,
    así que una sola imagen cubre el hemisferio entero de normales.

    Los polos se generan con vértices **duplicados por columna** en vez de con
    un vértice compartido. Es deliberado: un polo compartido tendría una sola
    UV para todos los meridianos y la textura se retorcería en un remolino
    alrededor de él — el artefacto clásico de las esferas UV, que además no
    lanza y se diagnostica como «la textura está mal exportada».
    """
    if segments < 3 or rings < 2:
        raise ValueError(f"esfera de {segments}x{rings}: hacen falta ≥3 segmentos y ≥2 anillos")

    # (rings+1) filas × (segments+1) columnas: la columna de más cierra la
    # costura con u=1, que es el mismo punto que u=0 pero con otra UV.
    lat = np.linspace(0.0, np.pi, rings + 1, dtype=np.float32)[:, None]
    lon = np.linspace(0.0, 2.0 * np.pi, segments + 1, dtype=np.float32)[None, :]
    sin_lat, cos_lat = np.sin(lat), np.cos(lat)

    vertices = np.zeros(((rings + 1) * (segments + 1), VERTEX_FLOATS), dtype=np.float32)
    pos = vertices[:, :3].reshape(rings + 1, segments + 1, 3)
    pos[:, :, 0] = sin_lat * np.sin(lon)
    pos[:, :, 1] = np.broadcast_to(cos_lat, (rings + 1, segments + 1))
    pos[:, :, 2] = sin_lat * np.cos(lon)
    vertices[:, 3:6] = vertices[:, :3]  # radio 1: la normal ES la posición
    uv = vertices[:, 6:8].reshape(rings + 1, segments + 1, 2)
    uv[:, :, 0] = lon / (2.0 * np.pi)
    uv[:, :, 1] = lat / np.pi

    # Dos triángulos por celda, menos en las filas polares, donde uno de los dos
    # sería degenerado: sus tres vértices caen en el mismo punto. Un triángulo
    # de área cero no se dibuja, pero sí se procesa, y contarlo en `indices`
    # falsearía el recuento que publican los bancos.
    quads = []
    for y in range(rings):
        for x in range(segments):
            a = y * (segments + 1) + x
            b = a + segments + 1
            if y != 0:
                quads.append((a, b, a + 1))
            if y != rings - 1:
                quads.append((a + 1, b, b + 1))
    indices = np.array(quads, dtype=np.uint32).reshape(-1)
    return MeshData(vertices=vertices, indices=indices)


class InstancedMeshFeature(RenderFeature):
    """Dibuja mallas una vez por entidad, con la posición leída del ECS.

    **El invariante no es «un solo draw call», es `draws` de orden O(assets) y
    no O(entidades).** Esa distinción importa: enunciarlo como «un draw» llevaba
    a fusionar mallas o a abandonar el eje en cuanto la escena tenía dos
    modelos. Un cambio de malla completo cuesta 6,581 µs medidos, o sea que
    caben 227 mallas en el presupuesto de render de 1,5 ms.

    Cada grupo de malla tiene **su propio stream de instancias**, que es lo que
    permite un draw por malla sin `first_instance` —que la RHI v1 no expone—.
    Dentro de un grupo se sigue emitiendo un solo draw para todas las tablas,
    escribiendo cada una en su tramo del buffer con el offset de
    ``write_buffer``.

    La malla **no** se modela como columna del ECS: agrupar 10⁵ instancias por
    malla cuesta 1,205 ms con 8 mallas (80 % del presupuesto) y 8,147 ms con
    128 (543 %). Se agrupa por arquetipo vía tags, que ya están en la firma.
    """

    __slots__ = (
        "_bind_group",
        "_camera",
        "_cluster_grid",
        "_cluster_indices",
        "_cluster_offsets",
        "_cluster_params",
        "_cluster_pipeline",
        "_cluster_stats",
        "_cluster_view",
        "_cluster_view_puesta",
        "_gfx",
        "_grupos",
        "_ibl",
        "_layout",
        "_layout_inst",
        "_light_buffer",
        "_material_component",
        "_materials",
        "_materials_generation",
        "_materials_own",
        "_pbr_dirty",
        "_pbr_lut",
        "_pbr_ub",
        "_pick_entities",
        "_pipeline",
        "_point_dummy",
        "_point_ub",
        "_position_component",
        "_rotation_component",
        "_scale_component",
        "_shadow_sampler",
        "_shadow_ub",
        "_ub",
        "instances",
        "lights",
        "mesh_uploads",
        "pbr",
        "point_shadow",
        "shadow",
        "tables",
    )

    def __init__(
        self,
        gfx,
        meshes,
        position_component: type,
        *,
        material_component: type | None = None,
        rotation_component: type | None = None,
        scale_component: type | None = None,
        materials: MaterialTable | None = None,
        lights: LightSet | None = None,
        shadow: ShadowMap | None = None,
        clusters: ClusterGrid | None = None,
        point_shadow: PointShadowMap | None = None,
        pick_entities: bool = False,
        _external_layout: InstanceLayout | None = None,
    ) -> None:
        """``meshes`` es una malla suelta o una secuencia de ``MeshGroup``.

        Una malla suelta —``MeshData`` estático o ``Handle`` de asset— equivale
        a un único grupo sin tag. Con handle, la malla puede **no existir
        todavía** al construir (la carga es asíncrona por diseño) y puede
        **cambiar de forma** en caliente; las dos cosas se resuelven en
        ``extract``, el único punto con un frame abierto en el que subir.

        ``material_component`` es la columna con el índice de material. Va en el
        **mismo query** que la posición, y eso no es una comodidad: el panel
        midió que con dos queries y un arquetipo sin material en medio salen
        **6 de 12 instancias con el material equivocado** y 3 entidades
        desaparecidas, de forma determinista. Sin él, todas las instancias usan
        el material 0.

        ``lights`` es el conjunto de luces que este pase evalúa. Sin él se crea
        el **equivalente exacto** de la luz constante que vivía dentro del WGSL
        —direccional, misma dirección, ambiente 0,25 y peso 0,75—: la fase
        cambia de dónde sale la luz, no cómo se ve la escena que ya existía. Es
        deliberado: si el fotograma cambiase, las comparaciones contra las
        imágenes de las Fases 5c y 6 dejarían de decir nada.

        ``rotation_component`` es la columna con el cuaternión por instancia
        —`(n,4)` float32 en ``.xyzw``, convenio `(x,y,z,w)`— y
        ``scale_component`` la de escala —`(n,3)` en ``.xyz``—. Van en el
        **mismo query** que la posición por la misma razón que el material: dos
        queries «iguales» no garantizan el mismo orden de tablas, y una rotación
        desplazada una fila no lanza — gira el objeto de al lado.

        Declarar una de las dos **cambia el pipeline entero**: el shader de
        escena, el del mapa de sombras y el del pase de identificadores se
        generan para esa variante. Sin declararlas, el motor dibuja exactamente
        lo que dibujaba antes de la Fase 11 —identidad y escala 0,5— y no paga
        un byte de ancho de banda por streams que nadie usa.
        """
        self._gfx = gfx
        self.lights = lights if lights is not None else default_light_set()
        self._light_buffer = None
        # **Clustering (subsistema 37).** Sin él, una rejilla de 1×1×1: los tres
        # bindings existen igual y el shader usa la indirección trivial. Un solo
        # layout, como con la sombra y el PBR.
        #
        # `_cluster_grid` a `None` NO significa «apagado»: significa «no se pidió
        # el camino clustered», y entonces el shader ni siquiera lo compila.
        self._cluster_grid = clusters
        self._cluster_offsets = None
        self._cluster_indices = None
        self._cluster_params = None
        self._cluster_stats = None
        self._cluster_pipeline = None
        # La matriz de VISTA, que el compute necesita para meter las luces en el
        # espacio de los clústeres. No se puede sacar de `view_proj`: invertir la
        # proyección en cada frame para recuperarla sería trabajo y pérdida de
        # precisión por no pedir un dato que el llamante ya tiene.
        self._cluster_view = np.eye(4, dtype=np.float32)
        # **Si el clustering está encendido, la identidad NO vale como vista.**
        # Agrupar con ella mete las luces en coordenadas de mundo en vez de en
        # las del clúster: el reparto sale mal y no lanza nada — la escena
        # simplemente se ilumina peor por zonas. `set_camera(view=...)` lo pone,
        # y `_despachar_clusters` comprueba que alguien lo hizo.
        self._cluster_view_puesta = False
        # **El IBL (subsistema 35).** `None` hasta que haya `gfx` con el que
        # crear el cubo negro; `set_environment` lo sustituye por el bueno.
        self._ibl = None
        # **La sombra de punto (subsistema 39).** `None` es «apagada», y el
        # uniforme se sube igual con `enabled = 0`: un layout, no dos.
        self.point_shadow = point_shadow
        # Sin sombra, un mapa de 1×1 apagado. Un solo pipeline y un solo layout:
        # dos caminos de shader según haya sombras o no serían dos programas que
        # divergen, y el que menos se ejecuta es el que se rompe sin que nadie
        # lo note.
        self.shadow = shadow if shadow is not None else ShadowMap(gfx, size=1)
        if shadow is None:
            self.shadow.enabled = False
        self._shadow_ub = None
        # El PBR nace apagado: encenderlo cambia lo que se ve, y esta fase no
        # puede cambiar de paso las imágenes contra las que se comparan las
        # Fases 5c y 6. `enable_pbr()` es explícito por eso.
        self.pbr: PbrParams | None = None
        self._pbr_lut = None
        self._pbr_ub = None
        self._pbr_dirty = True
        # Con `pick_entities`, la extracción anota además qué entidad ocupa cada
        # fila del stream de instancias. Es la MISMA iteración que escribe las
        # posiciones, y por eso la fila i del buffer y la entidad i son la misma:
        # una segunda query «igual» no garantizaría el mismo orden de tablas.
        self._pick_entities = bool(pick_entities)
        self._position_component = position_component
        self._material_component = material_component
        self._rotation_component = rotation_component
        self._scale_component = scale_component
        self._layout_inst = InstanceLayout(
            rotation=rotation_component is not None,
            scale=scale_component is not None,
        )
        self._materials = materials
        self._materials_own = materials is None
        self._materials_generation = -1
        self.instances = 0
        self.tables = 0
        self.mesh_uploads = 0
        self._camera = np.zeros(20, dtype=np.float32)

        grupos = meshes if isinstance(meshes, (list, tuple)) else [MeshGroup(mesh=meshes)]
        if _external_layout is not None:
            self._layout_inst = _external_layout
        elif not grupos:
            raise MeshLayoutError("InstancedMeshFeature sin ninguna malla")
        self._grupos: list[_Grupo] = []
        for i, g in enumerate(grupos):
            g = g if isinstance(g, MeshGroup) else MeshGroup(mesh=g)
            nombre = g.tag.__name__ if g.tag is not None else f"malla{i}"
            grupo = _Grupo(g.mesh, g.tag, nombre)
            # La malla estática se valida YA —fallar en el constructor es mejor
            # que fallar en el primer frame— pero se sube en ``build()``, porque
            # crear recursos GPU es lo que ``build()`` significa en el contrato
            # de ``RenderFeature`` y el arranque depende de ese orden.
            if grupo.pendiente is not None:
                _validar_malla(grupo.pendiente, f"malla estática {nombre}")
            self._grupos.append(grupo)

    @property
    def instance_layout(self) -> InstanceLayout:
        """La variante de instancia que esta feature enlaza. **Fija.**

        La publican el pase de sombra y el de identificadores para construir
        sus pipelines con ella. Es lo que sustituye a la constante compartida
        que los tres importaban antes de la Fase 11: enlazar cuatro buffers y
        declarar tres no es un error de validación, es una sombra proyectada
        desde una geometría sin rotar.
        """
        return self._layout_inst

    @property
    def mesh_ready(self) -> bool:
        """Cierto cuando **todos** los grupos tienen su malla subida."""
        return all(g.ib is not None for g in self._grupos)

    @property
    def groups(self) -> int:
        return len(self._grupos)

    @property
    def index_counts(self) -> tuple[int, ...]:
        """Índices subidos por grupo. Cambia cuando un asset se recarga."""
        return tuple(g.index_count for g in self._grupos)

    @property
    def instances_by_group(self) -> tuple[int, ...]:
        """Instancias extraídas por grupo en el último ``extract``.

        Es el instrumento que verifica el filtrado: si el tag no filtrara,
        todos los grupos verían todas las entidades.
        """
        return tuple(g.instances for g in self._grupos)

    def _subir_malla(self, grupo: _Grupo, mesh, version: int) -> int:
        """Crea los buffers de la malla de un grupo. Devuelve bytes escritos.

        Se crean buffers NUEVOS en vez de reescribir los existentes: el tamaño
        cambia entre versiones de un asset, y los viejos mueren por refcount en
        cuanto nadie los referencia. Ocurre antes de cualquier escritura del
        frame, así que no puede perder datos ya escritos — que fue el modo de
        fallo del redimensionado de instancias en la Fase 4.
        """
        gfx = self._gfx
        # Los dos buffers se construyen en locales y se publican en el grupo
        # SOLO cuando ambos existen: si el segundo falla, el grupo se quedaba
        # con el `vb` nuevo y el `ib` viejo — índices de una malla apuntando a
        # los vértices de otra, que es geometría incorrecta sin excepción.
        vb = gfx.create_buffer(
            data=mesh.vertices, usage=BufferUsage.VERTEX, label=f"{grupo.nombre}-vb"
        )
        ib = gfx.create_buffer(
            data=mesh.indices, usage=BufferUsage.INDEX, label=f"{grupo.nombre}-ib"
        )
        grupo.vb, grupo.ib = vb, ib
        grupo.index_count = len(mesh.indices)
        grupo.mesh_version = version
        self.mesh_uploads += 1
        return int(mesh.vertices.nbytes + mesh.indices.nbytes)

    def _sincronizar_malla(self, grupo: _Grupo) -> int:
        """Sube la malla del handle si su versión cambió. Devuelve bytes.

        Una malla inválida **no lanza aquí**. Esto corre con el frame abierto y
        `Engine.step` no envuelve `extract` en try/except, así que una excepción
        mata el proceso; y como la versión solo se consumía al final, el fallo
        se repetía en todos los frames siguientes. Se trata como *no dibujable*
        —el mismo estado que un asset que aún no ha llegado, que `render()` ya
        salta— y se **consume la versión** para no reintentar cada frame.
        """
        if grupo.handle is None:
            return 0
        mesh, version = grupo.handle.snapshot()
        if mesh is None or version == grupo.mesh_version:
            return 0
        try:
            _validar_malla(mesh, grupo.handle.source)
        except MeshLayoutError as exc:
            grupo.vb = grupo.ib = None
            grupo.index_count = 0
            grupo.mesh_version = version
            _log.error("malla no dibujable, el grupo %s no se dibuja: %s", grupo.nombre, exc)
            return 0
        escritos = self._subir_malla(grupo, mesh, version)
        _log.info(
            "malla %s subida (v%d, %d índices)", grupo.handle.source, version, len(mesh.indices)
        )
        return escritos

    def build(self, world: World, destino: RenderDestination) -> None:
        gfx = self._gfx
        if self._materials is None:
            # Sin tabla, el bind group seguiría necesitando sus recursos: una
            # vacía cuesta una textura 1×1 y un buffer de 64 B, y evita tener
            # dos caminos de render con dos formas distintas de fallar.
            self._materials = MaterialTable(gfx)
        self._ub = gfx.create_buffer(
            size=self._camera.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="camara",
        )
        # Storage y no uniform: el bucle del fragment indexa con una variable, y
        # eso en un uniform obliga al compilador a desenrollar MAX_LIGHTS ramas.
        self._light_buffer = gfx.create_buffer(
            size=self.lights.nbytes,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
            label="luces",
        )
        self._shadow_ub = gfx.create_buffer(
            size=self.shadow.params.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="sombra-params",
        )
        self._crear_clusters()
        # El cubo negro es el RESPALDO, no el valor: `set_environment` se llama
        # antes de `build` y asignar aquí sin preguntar lo pisaba. No lanzaba
        # nada — se dibujaba la escena entera con el entorno apagado, que es
        # exactamente el modo de fallo que costó el subsistema 37.
        if self._ibl is None:
            self._ibl = EnvironmentMap.black(gfx)
        self._pbr_ub = gfx.create_buffer(
            size=16,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="pbr-params",
        )
        # 128 floats, esté encendida o no: el layout no depende del estado, que
        # es lo que evita tener dos pipelines que divergen.
        self._point_ub = gfx.create_buffer(
            size=128 * 4,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="point-shadow-params",
        )
        if self.point_shadow is None:
            self._point_dummy = gfx.create_texture(
                width=1,
                height=1,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED,
                label="point-shadow-apagada",
            )
        self._shadow_sampler = gfx.create_sampler(
            SamplerDesc(
                filter=FilterMode.LINEAR,
                mip_filter=FilterMode.NEAREST,
                address_u=AddressMode.CLAMP_TO_EDGE,
                address_v=AddressMode.CLAMP_TO_EDGE,
                # El comparador del hardware: con él, el borde tiene la
                # resolución del téxel y no la del bit.
                compare=CompareFunction.LESS_EQUAL,
            )
        )
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(
                    slot=0,
                    type=BindingType.UNIFORM_BUFFER,
                    # También en FRAGMENT desde el PBR: el especular necesita la
                    # posición del ojo, que viaja en este mismo uniforme.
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
                        dimension=ViewDimension.D2_ARRAY,
                    )
                    for i in range(MAX_SIZE_CLASSES)
                ),
                Binding(
                    slot=SLOT_LIGHTS,
                    type=BindingType.STORAGE_BUFFER_RO,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_SHADOW,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_SHADOW + 1,
                    type=BindingType.TEXTURE_2D,
                    visibility=ShaderStage.FRAGMENT,
                    sample_type=TextureSampleType.DEPTH,
                ),
                Binding(
                    slot=SLOT_SHADOW + 2,
                    type=BindingType.SAMPLER_COMPARISON,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_PBR, type=BindingType.TEXTURE_2D, visibility=ShaderStage.FRAGMENT
                ),
                Binding(
                    slot=SLOT_PBR + 1, type=BindingType.SAMPLER, visibility=ShaderStage.FRAGMENT
                ),
                Binding(
                    slot=SLOT_PBR + 2,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_PBR + 3,
                    type=BindingType.STORAGE_BUFFER_RO,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_CLUSTERS,
                    type=BindingType.STORAGE_BUFFER_RO,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_CLUSTERS + 1,
                    type=BindingType.STORAGE_BUFFER_RO,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_CLUSTERS + 2,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_IBL,
                    type=BindingType.TEXTURE_2D,
                    dimension=ViewDimension.CUBE,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_IBL + 1,
                    type=BindingType.SAMPLER,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_IBL + 2,
                    type=BindingType.TEXTURE_2D,
                    dimension=ViewDimension.CUBE,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_POINT_SHADOW,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_POINT_SHADOW + 1,
                    type=BindingType.TEXTURE_2D,
                    sample_type=TextureSampleType.DEPTH,
                    visibility=ShaderStage.FRAGMENT,
                ),
                Binding(
                    slot=SLOT_POINT_SHADOW + 2,
                    type=BindingType.SAMPLER_COMPARISON,
                    visibility=ShaderStage.FRAGMENT,
                ),
            )
        )
        self._rebuild_bind_group()
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                # `SHADER` es la variante base y se conserva como constante
                # porque hay bancos que la comparan; cuando la escena declara
                # rotación o escala, el programa se genera para su layout.
                shader_wgsl=SHADER
                if self._layout_inst == BASE_LAYOUT and self._cluster_grid is None
                else _shader(self._layout_inst, clustered=self._cluster_grid is not None),
                vertex_layouts=self._layout_inst.layouts(),
                bind_layouts=(self._layout,),
                color_formats=destino.color_formats,
                depth=DepthState(),
                cull=CullMode.BACK,
                label="instanced-mesh",
            )
        )
        for grupo in self._grupos:
            if grupo.pendiente is not None:
                self._subir_malla(grupo, grupo.pendiente, 0)
                grupo.pendiente = None
            tags = (grupo.tag,) if grupo.tag is not None else ()
            componentes = (self._position_component,)
            if self._material_component is not None:
                componentes += (self._material_component,)
            # El ORDEN de estos dos importa: `extract` los lee por posición en
            # la tupla de vistas, y este es el único sitio donde se decide.
            if self._rotation_component is not None:
                componentes += (self._rotation_component,)
            if self._scale_component is not None:
                componentes += (self._scale_component,)
            grupo.query = world.query(*componentes, with_tags=tags, entities=self._pick_entities)
            self._grow(grupo, self._required_capacity(grupo))

    def _rebuild_bind_group(self) -> None:
        """(Re)crea el bind group contra los recursos VIGENTES de la tabla.

        Hace falta porque crecer un array de materiales no lo redimensiona: lo
        sustituye por otro objeto. Sin rehacer el bind group no hay error
        ninguno —el grupo sigue siendo válido— y los materiales se quedan
        congelados en la textura anterior.
        """
        materiales = self._materials
        arrays = tuple(
            (textura, TextureViewDesc(dimension=ViewDimension.D2_ARRAY))
            for textura in materiales.arrays
        )
        self._bind_group = self._gfx.create_bind_group(
            self._layout,
            (
                self._ub,
                materiales.table,
                materiales.sampler,
                *arrays,
                self._light_buffer,
                self._shadow_ub,
                (self.shadow.texture, TextureViewDesc()),
                self._shadow_sampler,
                (self._lut().texture, TextureViewDesc()),
                self._lut().sampler,
                self._pbr_ub,
                materiales.pbr_table,
                self._cluster_offsets,
                self._cluster_indices,
                self._cluster_params,
                self._ibl.irradiance,
                self._ibl.sampler,
                self._ibl.specular,
                self._point_ub,
                (
                    self.point_shadow.texture
                    if self.point_shadow is not None
                    else self._point_dummy,
                    TextureViewDesc(),
                ),
                self._shadow_sampler,
            ),
            label="instanced-mesh",
        )
        self._materials_generation = materiales.generation

    def _required_capacity(self, grupo: _Grupo) -> int:
        """Dimensionado por la CAPACITY de las tablas, no por el recuento
        vivo: así el crecimiento del buffer GPU se sincroniza con el del ECS
        (que ya crece ×2) y deja de depender de picos de spawn.

        Refresca el matching antes de sumar: un query recién creado tiene la
        lista de tablas vacía hasta su primera iteración, con lo que la
        versión anterior devolvía siempre 1 y el buffer nacía con la capacidad
        mínima, forzando un crecimiento en el primer frame (panel).
        """
        grupo.query.refresh()
        return max(sum(table.capacity for table in grupo.query.tables), 1)

    def _grow(self, grupo: _Grupo, needed: int) -> None:
        capacity = 1 << max(6, math.ceil(math.log2(needed)))
        gfx = self._gfx
        grupo.instance_vb = gfx.create_buffer(
            size=capacity * 12,
            usage=BufferUsage.VERTEX | BufferUsage.COPY_DST,
            label=f"{grupo.nombre}-instancias-pos",
        )
        # Sin componente de material no se escribe nunca: WebGPU garantiza que
        # un buffer nace a ceros, así que todas las instancias apuntan al
        # material 0 sin costar un solo `write_buffer` por frame. El stream de
        # color decorativo que había aquí antes sí costaba uno por cada
        # redimensionado, y no identificaba a ninguna entidad —el slot depende
        # del orden de tablas, que cambia con cada swap-remove—. El material lo
        # sustituye siendo dato de verdad, y el número de streams no sube.
        grupo.material_vb = gfx.create_buffer(
            size=capacity * 4,
            usage=BufferUsage.VERTEX | BufferUsage.COPY_DST,
            label=f"{grupo.nombre}-instancias-material",
        )
        # Los streams de transformación solo existen si la escena los declaró.
        # Crearlos «por si acaso» costaría 28 B por instancia y por frame —781 KB
        # a 20.000— para dibujar exactamente lo mismo.
        if self._layout_inst.rotation:
            grupo.rot_vb = gfx.create_buffer(
                size=capacity * 16,
                usage=BufferUsage.VERTEX | BufferUsage.COPY_DST,
                label=f"{grupo.nombre}-instancias-rot",
            )
        if self._layout_inst.scale:
            grupo.scale_vb = gfx.create_buffer(
                size=capacity * 12,
                usage=BufferUsage.VERTEX | BufferUsage.COPY_DST,
                label=f"{grupo.nombre}-instancias-escala",
            )
        # La tabla de entidades acompaña al buffer: es la traducción
        # «fila del stream → entidad» que el picking necesita para responder
        # con algo que el juego entienda, y crecer una sin la otra dejaría
        # identificadores apuntando a filas que ya no existen.
        entidades = np.zeros(capacity, dtype=np.int64)
        if grupo.entidades is not None:
            previas = min(len(grupo.entidades), capacity)
            entidades[:previas] = grupo.entidades[:previas]
        grupo.entidades = entidades
        grupo.capacity = capacity
        _log.debug("buffer de instancias de %s redimensionado a %d", grupo.nombre, capacity)

    @property
    def materials(self) -> MaterialTable:
        """La tabla de materiales, creada por la feature si no se le dio una."""
        return self._materials

    @property
    def environment(self) -> EnvironmentMap:
        """El mapa de irradiancia en uso. Nunca es `None`: sin entorno, es negro."""
        return self._ibl

    def set_environment(self, env, *, size: int = 16, env_size: int = 32) -> EnvironmentMap:
        """Convoluciona `env` y lo instala como iluminación de entorno difusa.

        `env` es el entorno crudo como `(6, n, n, 3)` en numpy —convención de
        caras de WebGPU—, o un `IrradianceMap` ya convolucionado si el llamante
        lo cocinó aparte. `None` apaga el IBL volviendo al cubo negro.

        La convolución cuesta ~140 ms con los tamaños por defecto y por eso esto
        **no se llama por frame**: es precocinado. Si un juego cambia de entorno
        al vuelo, lo que cambia es qué `IrradianceMap` ya cocinado instala.
        """
        if env is None:
            self._ibl = EnvironmentMap.black(self._gfx)
        elif isinstance(env, EnvironmentMap):
            self._ibl = env
        else:
            self._ibl = EnvironmentMap(self._gfx, env, size=size, env_size=env_size)
        # El bind group referencia la textura vieja, así que sin esto el cambio
        # no se ve y no falla nada: se sigue dibujando con el entorno anterior.
        # `getattr` y no `is not None`: con `__slots__`, el slot que `build`
        # todavía no ha asignado lanza `AttributeError` en vez de dar `None`, y
        # llamar a `set_environment` antes de `build` es lo normal.
        if getattr(self, "_bind_group", None) is not None:
            self._rebuild_bind_group()
        return self._ibl

    def set_pbr(self, params: PbrParams | None, *, eye=None) -> None:
        """Enciende, cambia o **apaga** el PBR. `None` vuelve al camino simple.

        Existe porque apagarlo era imposible desde fuera sin tocar
        `_pbr_dirty`: el auditor de frontera del slice lo cazó en cuanto el
        juego puso un botón para alternarlo. Un motor cuyo juego necesita
        atributos privados para una función de su HUD tiene la API incompleta,
        no el juego mal escrito.
        """
        self.pbr = params
        self._pbr_dirty = True
        if eye is not None:
            self._camera[16:19] = np.asarray(eye, dtype=np.float32)[:3]

    def enable_pbr(self, params: PbrParams, *, eye=None) -> None:
        """Enciende el PBR. Debe llamarse **antes** de `build()`.

        `eye` es la posición de la cámara, que el especular necesita. Se pide
        aquí además de en `set_camera` porque encender el PBR sin ella daría un
        especular calculado desde el origen del mundo — plausible en una escena
        centrada, incorrecto en cualquier otra.
        """
        self.pbr = params
        self._pbr_dirty = True
        if eye is not None:
            self._camera[16:19] = np.asarray(eye, dtype=np.float32)[:3]

    def _lut(self) -> BrdfLut:
        """La tabla BRDF, creada perezosamente: sin PBR no se paga.

        Aun apagado hace falta **algo** que bindear —el layout es uno solo—, y
        una tabla real de 512 KiB es más barata de razonar que una textura de
        relleno que un día se muestrea de verdad sin que nadie lo note.
        """
        if self._pbr_lut is None:
            self._pbr_lut = BrdfLut(self._gfx)
        return self._pbr_lut

    def _pbr_pack(self) -> np.ndarray:
        p = self.pbr
        if p is None:
            return np.zeros(4, dtype=np.float32)
        datos = p.pack()
        datos[2] = 1.0  # `enabled`
        return datos

    @property
    def camera(self) -> np.ndarray:
        """El uniforme de cámara ya empaquetado (matriz + ojo).

        Lo lee el pase de identificadores: dibujar la misma geometría desde otra
        cámara sería seleccionar lo que no se ve.
        """
        return self._camera

    # -- clustering de luces (subsistema 37) ---------------------------------

    def _crear_clusters(self) -> None:
        """Los recursos del clustering. **Fuera del frame**, como todo lo demás.

        Se crean SIEMPRE, también sin clustering: con una rejilla de 1×1×1 son
        8 + 4 + 32 bytes, y así el layout es uno solo. Dos layouts según haya
        clústeres o no serían dos caminos que divergen, y el que menos se
        ejecuta es el que se rompe sin que nadie lo note — la misma razón por la
        que la sombra tiene un mapa de 1×1 cuando está apagada.
        """
        gfx = self._gfx
        rejilla = self._cluster_grid or ClusterGrid(width=1, height=1, tile=1, depth_slices=1)
        # COPY_SRC además de lo obvio: sin él, la rejilla no se puede leer para
        # diagnosticar, y un clustering que reparte mal se ve como una escena
        # más oscura sin ninguna forma de mirar por qué.
        self._cluster_offsets = gfx.create_buffer(
            size=max(rejilla.count, 1) * 8,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST | BufferUsage.COPY_SRC,
            label="cluster-offsets",
        )
        self._cluster_indices = gfx.create_buffer(
            size=max(rejilla.index_capacity, 1) * 4,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST,
            label="cluster-indices",
        )
        self._cluster_params = gfx.create_buffer(
            size=32,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="cluster-params",
        )
        # Sin clustering, los offsets se dejan a cero UNA vez y no se vuelven a
        # tocar: el shader no los lee, porque su indirección es la trivial.
        gfx.write_buffer(self._cluster_offsets, np.zeros(max(rejilla.count, 1) * 2, np.uint32))
        # **Los OCHO valores, no los cuatro primeros.** El `ClusterParams` del
        # fragment es `shape: vec4u` + `depth: vec4f`, y escribir solo la forma
        # deja `near` y `log(far/near)` a CERO: el fragment divide por cero al
        # calcular su corte de profundidad y acaba leyendo un clúster
        # arbitrario. Medido: el compute repartía bien —2.857 de 3.840 clústeres
        # con luces, 13.886 asignaciones, 0 descartes— y la imagen salía
        # **entera y más oscura**, media 64,8 contra 85,4. Nada fallaba; solo
        # iluminaba mal.
        params = np.zeros(8, dtype=np.float32)
        params[0:4].view(np.uint32)[:] = [
            rejilla.tiles_x,
            rejilla.tiles_y,
            rejilla.depth_slices,
            rejilla.tile,
        ]
        params[4:8] = [
            rejilla.near,
            rejilla.far,
            math.log(rejilla.far / rejilla.near),
            0.0,
        ]
        gfx.write_buffer(self._cluster_params, params)
        if self._cluster_grid is None:
            return

        self._cluster_stats = gfx.create_buffer(
            size=16,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
            label="cluster-stats",
        )
        ro, rw = BindingType.STORAGE_BUFFER_RO, BindingType.STORAGE_BUFFER_RW
        uni = BindingType.UNIFORM_BUFFER
        layout = BindGroupLayoutDesc(
            bindings=tuple(
                Binding(slot=s, type=tipo, visibility=ShaderStage.COMPUTE)
                for s, tipo in ((0, ro), (1, rw), (2, rw), (3, uni), (4, rw), (5, uni))
            )
        )
        self._cluster_pipeline = (
            layout,
            gfx.create_compute_pipeline(
                ComputePipelineDesc(
                    shader_wgsl=wgsl_cluster_build(), bind_layouts=(layout,), label="clusters"
                )
            ),
            gfx.create_buffer(
                size=64, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="cluster-view"
            ),
            gfx.create_buffer(
                size=64,
                usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
                label="cluster-build-params",
            ),
        )

    def _despachar_clusters(self, frame: Frame) -> int:
        """Rellena la rejilla. **Una vez por frame, no una vez por píxel.**

        Devuelve los bytes escritos, como el resto de la extracción: el
        clustering cuesta ancho de banda y ese coste se publica en vez de
        esconderse dentro del total.
        """
        if self._cluster_grid is None:
            return 0
        if not self._cluster_view_puesta:
            # Lanzar y no seguir con la identidad: agrupar en coordenadas de
            # mundo no da ningún error visible, solo un reparto de luces malo
            # que se diagnostica como «el clustering no funciona» tres
            # subsistemas más allá.
            raise RuntimeError(
                "clustering encendido sin `set_camera(..., view=...)`: sin la matriz "
                "de vista las luces se agrupan en coordenadas de MUNDO y el reparto "
                "sale mal sin lanzar nada"
            )
        gfx = self._gfx
        rejilla = self._cluster_grid
        layout, pipeline, buf_view, buf_build = self._cluster_pipeline

        params = np.zeros(16, dtype=np.float32)
        params[0:4].view(np.uint32)[:] = [
            rejilla.tiles_x,
            rejilla.tiles_y,
            rejilla.depth_slices,
            rejilla.max_per_cluster,
        ]
        params[4:8] = [rejilla.near, rejilla.far, math.log(rejilla.far / rejilla.near), 0.0]
        params[8:12] = [rejilla.tan_x, rejilla.tan_y, float(rejilla.tile), 0.0]
        params[12:16] = [float(rejilla.width), float(rejilla.height), float(self.lights.count), 0.0]
        gfx.write_buffer(buf_build, params)
        gfx.write_buffer(buf_view, self._cluster_view)
        # Los contadores se ponen a cero por frame: son del frame, no de la
        # sesión. Acumularlos haría que «cuántas luces se descartaron» dejara de
        # significar nada al segundo minuto de partida.
        gfx.write_buffer(self._cluster_stats, np.zeros(4, dtype=np.uint32))

        grupo = gfx.create_bind_group(
            layout,
            (
                self._light_buffer,
                self._cluster_offsets,
                self._cluster_indices,
                buf_build,
                self._cluster_stats,
                buf_view,
            ),
            label="clusters",
        )
        cp = frame.compute_pass(label="clusters")
        cp.set_pipeline(pipeline)
        cp.set_bind_group(0, grupo)
        cp.dispatch(math.ceil(rejilla.count / 64))
        cp.end()
        return int(params.nbytes + self._cluster_view.nbytes + 16)

    @property
    def cluster_stats(self) -> tuple[int, int]:
        """`(luces descartadas, luces asignadas)` del último frame leído.

        **Es un readback y se paga**, así que no se llama por frame: existe para
        los bancos y para diagnosticar. Que las descartadas no sean cero
        significa que algún clúster desbordó su tramo, y eso es un fotograma más
        oscuro que nadie relacionaría con `max_per_cluster`.
        """
        if self._cluster_stats is None:
            return (0, 0)
        raw = np.frombuffer(self._gfx.read_buffer(self._cluster_stats), dtype=np.uint32)
        return (int(raw[0]), int(raw[1]))

    def set_camera(self, view_proj: np.ndarray, eye=None, *, view=None) -> None:
        """La matriz y, si se dan, la posición del ojo y la matriz de vista.

        `eye` es opcional para no romper a los llamantes de antes de la Fase 10;
        con PBR activo y sin ella, el especular se calcularía desde el origen.
        Por eso `enable_pbr` la exige en vez de dejarla en cero.

        `view` es la matriz de vista **sola**, y la necesita el clustering
        (subsistema 37) para meter las luces en el espacio de los clústeres. No
        se deriva de `view_proj`: invertir la proyección cada frame sería trabajo
        y pérdida de precisión por no pedir un dato que el llamante ya tiene.
        Sin ella, `enable_clusters` lanza en vez de agrupar sobre la identidad —
        que se vería como luces que se apagan por zonas de la pantalla.
        """
        self._camera[:16] = view_proj.reshape(16)
        if eye is not None:
            self._camera[16:19] = np.asarray(eye, dtype=np.float32)[:3]
        if view is not None:
            self._cluster_view[:] = np.asarray(view, dtype=np.float32).reshape(4, 4)
            self._cluster_view_puesta = True

    def extract(self, frame: Frame, *, sync_materials: bool = True) -> int:
        """Una escritura por tabla, cada una en su offset del mismo buffer.

        El dimensionado ocurre ANTES de escribir nada: crecer a mitad del
        bucle sustituía el buffer por uno nuevo y vacío, y las tablas ya
        escritas se perdían — se dibujaban con basura (crítica del panel).
        """
        gfx = self._gfx
        written = 0
        # Lo PRIMERO: las mallas pueden haber llegado o cambiado desde el frame
        # anterior, y el resto de la extracción asume buffers coherentes.
        for grupo in self._grupos:
            written += self._sincronizar_malla(grupo)
        if sync_materials:
            written += self._materials.sync()
        if self._materials.generation != self._materials_generation:
            self._rebuild_bind_group()
        gfx.write_buffer(self._ub, self._camera)
        written += self._camera.nbytes
        # Las luces se suben cada frame, enteras: son 544 B y el conjunto se
        # reconstruye por frame por diseño. Subirlas solo «cuando cambian»
        # exigiría una versión que mantener, y una luz movida que no se sube no
        # falla: ilumina desde donde estaba.
        gfx.write_buffer(self._light_buffer, self.lights.data)
        written += self.lights.nbytes
        written += self._despachar_clusters(frame)
        gfx.write_buffer(self._shadow_ub, self.shadow.pack())
        written += int(self.shadow.params.nbytes)
        # La sombra de punto se sube TAMBIÉN cuando está apagada, con `enabled`
        # a cero: el uniforme existe en el layout haya luz o no, y dejarlo sin
        # escribir lo llenaría de basura — matrices sin sentido y un `enabled`
        # que podría salir distinto de cero.
        if self.point_shadow is not None:
            gfx.write_buffer(self._point_ub, self.point_shadow.pack())
        else:
            gfx.write_buffer(self._point_ub, _POINT_SHADOW_APAGADA)
        written += _POINT_SHADOW_APAGADA.nbytes
        if self._pbr_dirty:
            # Los parámetros PBR son de escena y cambian poco: subirlos por
            # frame gastaría un `write_buffer` de 16 B para nada.
            gfx.write_buffer(self._pbr_ub, self._pbr_pack())
            self._pbr_dirty = False
            written += 16

        instancias = 0
        tablas = 0
        con_material = self._material_component is not None
        # Los desplazamientos dentro de la tupla de vistas se calculan UNA vez y
        # aquí, no dentro del bucle de tablas: son fijos desde `build()`, y
        # recalcularlos por tabla es la clase de coste que a 20.000 instancias
        # deja de ser gratis.
        d_rot = int(con_material) + 1
        d_scale = d_rot + int(self._layout_inst.rotation)
        for grupo in self._grupos:
            required = self._required_capacity(grupo)
            if required > grupo.capacity:
                self._grow(grupo, required)

            offset = 0
            grupo_tablas = 0
            # Con entidades, `query` antepone la columna de entidades a las
            # vistas de componente: todo lo demás se desplaza una posición.
            base = 1 if self._pick_entities else 0
            for vistas in grupo.query:
                column = vistas[base].xyz
                n = len(column)
                gfx.write_buffer(grupo.instance_vb, column, offset=offset * 12)
                written += column.nbytes
                if self._pick_entities:
                    grupo.entidades[offset : offset + n] = vistas[0]
                if con_material:
                    # MISMA tabla, MISMA iteración: es lo que garantiza que la
                    # fila i del stream de posiciones y la del de materiales son
                    # de la misma entidad.
                    slots = vistas[base + 1].slot
                    gfx.write_buffer(grupo.material_vb, slots, offset=offset * 4)
                    written += slots.nbytes
                # Cada stream se sube TAL CUAL sale del ECS, sin entrelazar: la
                # columna ya es contigua y `write_buffer` la toma sin copia. Es
                # la diferencia medida entre +0,032 ms y +0,134 ms a 5.000.
                if self._layout_inst.rotation:
                    quat = vistas[base + d_rot].xyzw
                    gfx.write_buffer(grupo.rot_vb, quat, offset=offset * 16)
                    written += quat.nbytes
                if self._layout_inst.scale:
                    esc = vistas[base + d_scale].xyz
                    gfx.write_buffer(grupo.scale_vb, esc, offset=offset * 12)
                    written += esc.nbytes
                offset += n
                grupo_tablas += 1
            grupo.instances = offset
            grupo.tables = grupo_tablas
            instancias += offset
            tablas += grupo_tablas
            if grupo_tablas > MAX_TABLES_PER_STREAM:
                _log.warning(
                    "%d tablas en el stream de %s (presupuesto %d): "
                    "cada write_buffer extra cuesta 12–20 µs",
                    grupo_tablas,
                    grupo.nombre,
                    MAX_TABLES_PER_STREAM,
                )
        self.instances = instancias
        self.tables = tablas
        if written > MAX_BYTES_PER_FRAME:
            _log.warning(
                "extracción de %.2f MiB supera el presupuesto de %.0f MiB por frame",
                written / 1048576,
                MAX_BYTES_PER_FRAME / 1048576,
            )
        return written

    def render(self, render_pass: RenderPass) -> None:
        """Un draw por grupo de malla. Pipeline y bind group se fijan una vez.

        Sin malla no se dibuja: con un handle, los primeros frames corren
        mientras el asset todavía viaja por el IOThread. Es el caso normal, no
        un error.
        """
        self.bind_scene(render_pass)
        self.draw_geometry(render_pass)

    def bind_scene(self, render_pass):
        """Enlaza la iluminación común antes de emitir instancias o rangos del nivel."""
        if self._materials.generation != self._materials_generation:
            self._rebuild_bind_group()
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(0, self._bind_group)

    @property
    def group_count(self) -> int:
        """Grupos de malla declarados. **Fijo desde el constructor.**

        Lo publica para que un pase que acompañe a esta geometría —el de
        identificadores del picking— pueda dimensionar sus recursos en `build()`
        en vez de en `extract()`, que es donde el recuento de instancias todavía
        es el del frame anterior.
        """
        return len(self._grupos)

    def drawable_groups(self) -> tuple:
        """Los grupos con algo que dibujar, en orden estable de registro.

        Lo expone para el pase de identificadores del picking, que necesita
        recorrer **la misma** geometría con **otro** pipeline y con un bind
        group propio por grupo (el identificador base va en un uniforme). Sin
        esto, el picking tendría que duplicar el bucle y el día que un grupo
        deje de dibujarse seguiría siendo seleccionable: un objeto invisible al
        que se puede hacer clic.
        """
        return tuple(g for g in self._grupos if g.instances and g.ib is not None)

    def draw_geometry(self, render_pass: RenderPass) -> int:
        """Emite los draws **sin fijar pipeline ni bind group**. Devuelve draws.

        Existe para el pase de sombras: proyectar la sombra de esta escena es
        dibujar exactamente esta geometría con otra matriz, y duplicar el bucle
        allí significaría que el día que un grupo deje de dibujarse aquí siga
        proyectando sombra — un objeto invisible que tapa la luz.
        """
        dibujables = self.drawable_groups()
        for grupo in dibujables:
            # El enlazado vive en `vertex.bind_geometry` desde R-a: el pase de
            # identificadores lo tenía copiado y se le habían quedado fuera los
            # dos streams de la Fase 11, así que reventaba con cualquier caster
            # que declarase rotación. Dos copias del orden de streams son cero.
            bind_geometry(render_pass, grupo)
            render_pass.draw_indexed(grupo.index_count, instances=grupo.instances)
        return len(dibujables)

    def close(self) -> None:
        """Libera la tabla de materiales **solo si es suya**.

        Una tabla que le pasó el juego puede estar compartida con otras
        features: cerrarla aquí destruiría texturas que otro sigue usando.
        """
        if self._materials_own and self._materials is not None:
            self._materials.close()
        self._materials = None
