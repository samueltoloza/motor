"""Sombras proyectadas (L3) — subsistema 6 de la Fase 10.

Es el **primer usuario real de la etapa PRE-ESCENA** que abrió el subsistema 0:
un mapa de sombras es un pase de profundidad desde la luz que tiene que estar
terminado antes de que la escena empiece a dibujarse. Hasta ahora esa etapa solo
la ejercitaban los dobles de los tests.

Tres decisiones, y las tres son consecuencia de algo medido:

1. **La geometría se dibuja desde `InstancedMeshFeature.draw_geometry`**, no se
   duplica aquí. Un bucle propio significaría que el día que un grupo deje de
   dibujarse en la escena siga proyectando sombra: un objeto invisible que tapa
   la luz.
2. **Proyección ortográfica** para la direccional. Una luz sin punto de origen
   no tiene tronco de visión; proyectarla en perspectiva mete un escorzo que no
   está en la física y desplaza el borde — que es justo lo que mide el criterio.
3. **El sesgo se aplica a lo largo de la normal, no solo en profundidad.** El
   criterio C6 exige que *acné* (sesgo cero) y *despegue* (sesgo excesivo)
   separen por 2× en posición de borde, y con un sesgo puramente en z la sombra
   se despega en la dirección de la luz, que sobre una superficie casi paralela
   es un desplazamiento enorme por un sesgo pequeño.

El estadístico del criterio es la **posición del borde**, no el área: el panel
midió que con área cuatro sistemas rotos distintos separan 1,000×, o sea que no
discrimina nada.
"""

import numpy as np

from engine.ecs import World
from engine.render.camera import look_to, orthographic
from engine.render.cascades import (
    DEFAULT_BLEND,
    MAX_CASCADES,
    atlas_grid,
    atlas_rects,
    atlas_viewports,
)
from engine.render.feature import RenderFeature
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage
from engine.render.vertex import BASE_LAYOUT, InstanceLayout, caster_layout
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    CullMode,
    DepthAttachment,
    DepthState,
    Frame,
    PipelineDesc,
    RenderPass,
    ShaderStage,
    TextureFormat,
    TextureUsage,
)

#: Lado del mapa, en téxeles. 1024² en DEPTH32_FLOAT son 4 MiB.
DEFAULT_SHADOW_SIZE = 1024

#: Sesgo constante en profundidad, en unidades del espacio de luz normalizado.
#: **No es un número de gusto**: es el valor con el que el criterio C6 pasa, y
#: los dos sabotajes declarados son ponerlo a 0 (acné) y multiplicarlo por mucho
#: (sombra despegada del objeto).
DEFAULT_DEPTH_BIAS = 0.0015

#: Desplazamiento a lo largo de la normal, en unidades de mundo. ≈ un téxel del
#: mapa por omisión (8 unidades de mundo repartidas en 2.048).
#:
#: **Los dos sesgos no cuestan lo mismo, y está medido** (criterio C6, cámara
#: cenital a 1280×720, 1 px = 0,00625 unidades):
#:
#: | depth_bias | normal_bias | error de borde | moteado en zona iluminada |
#: |---|---|---|---|
#: | 0,0015 | 0,020 | **−3,124 px** | 0,00 % |
#: | 0,0015 | 0,004 | **−0,781 px** | 0,00 % |
#: | 0,0015 | 0,000 | **+0,000 px** | 0,00 % |
#: | 0,0030 | 0,000 | +0,000 px | 0,00 % |
#: | 0,0000 | 0,000 | +140,515 px | **57,63 %** (acné) |
#:
#: El sesgo de profundidad **no mueve el borde**: desplaza el punto a lo largo
#: de la dirección de la luz, y un punto movido a lo largo de la luz proyecta
#: exactamente en el mismo sitio. El de normal sí, y lo mueve **su propia
#: magnitud** (0,020 → 0,0195 unidades medidas). De ahí que el defecto sea el
#: mínimo que sirve y no «un número redondo»: cada unidad de sesgo de normal se
#: paga en posición de sombra.
#:
#: **Y lo que la campaña de mutación añadió, que no favorece**: los dos sesgos
#: son *redundantes* en todo lo que este banco mide. Cada uno por su cuenta evita
#: el acné —también sobre un plano inclinado 40°, a 5° del rasante— y solo fallan
#: los dos a cero. O sea que **ninguno de los dos valores por omisión está
#: justificado por separado**; lo que está medido es su conjunción. Ver
#: `docs/fase10-mutacion-shadow.md`.
DEFAULT_NORMAL_BIAS = 0.004


# El pase de sombra es **solo profundidad**: sin fragment y sin targets de
# color. La RHI ya lo admite (`color_formats=()` con `depth` puesto), y no
# escribir color es la mitad del ahorro de este pase.
def wgsl_shadow(layout: InstanceLayout = BASE_LAYOUT) -> str:
    """El shader del pase, para **la variante de instancia que use la escena**.

    Recibe el layout en vez de importar una constante porque el caster y este
    pase tienen que enlazar los mismos buffers. Cuando eran dos constantes
    compartidas, añadir un stream a la escena y olvidarlo aquí no daba un error
    de validación: daba una sombra proyectada desde una geometría sin rotar.
    """
    return (
        layout.wgsl()
        + f"""
struct LightCam {{
    view_proj: mat4x4f,
}}
@group(0) @binding(0) var<uniform> luz: LightCam;

struct VSIn {{
    @location(0) pos: vec3f,
    @location(1) normal: vec3f,
    @location(2) uv: vec2f,
{layout.wgsl_fields()}
}}

@vertex
fn vs(in: VSIn) -> @builtin(position) vec4f {{
    // `instance_world` es la MISMA función que usa la escena (engine.render.vertex).
    let world = instance_world(in.pos, in.ipos, {layout.expr_quat()}, {layout.expr_scale()});
    return luz.view_proj * vec4f(world, 1.0);
}}
"""
    )


WGSL_SHADOW = wgsl_shadow()


def shadow_wgsl(*, group: int = 0, binding: int = 0) -> str:
    """El muestreo de la sombra, para el shader de escena.

    Devuelve `shadow_factor(world, normal)` ∈ [0, 1]: 1 = iluminado, 0 = en
    sombra. Usa `textureSampleCompare`, o sea el comparador del hardware, que es
    lo que hace que el borde tenga la resolución del téxel y no la del bit.
    """
    return f"""
// --- engine.render.shadow (generado por shadow_wgsl) ---
struct ShadowParams {{
    view_proj: array<mat4x4f, {MAX_CASCADES}>,
    // Rectángulo de cada cascada en el atlas: (u0, v0, u1, v1). Sin él, un
    // punto que cae fuera del cuadrante de SU cascada lee el cuadrante vecino
    // en vez de darse por iluminado, y sale una sombra fantasma con la forma
    // de otra cascada.
    rect: array<vec4f, {MAX_CASCADES}>,
    splits: vec4f,
    depth_bias: f32,
    normal_bias: f32,
    enabled: f32,
    count: f32,
    blend: f32,
    pad0: f32,
    pad1: f32,
    pad2: f32,
}}
@group({group}) @binding({binding}) var<uniform> shadow: ShadowParams;
@group({group}) @binding({binding + 1}) var shadow_map: texture_depth_2d;
@group({group}) @binding({binding + 2}) var shadow_cmp: sampler_comparison;

// Los cortes se leen con `if` y no con `splits[i]`: indexar un `vec4f` con una
// variable exige que el compilador lo baje a memoria, y con cuatro cascadas
// como tope esto es más barato y no depende de ninguna extensión.
fn shadow_split_at(i: u32) -> f32 {{
    if (i == 0u) {{ return shadow.splits.x; }}
    if (i == 1u) {{ return shadow.splits.y; }}
    if (i == 2u) {{ return shadow.splits.z; }}
    return shadow.splits.w;
}}

fn shadow_matrix_at(i: u32) -> mat4x4f {{
    if (i == 0u) {{ return shadow.view_proj[0]; }}
    if (i == 1u) {{ return shadow.view_proj[1]; }}
    if (i == 2u) {{ return shadow.view_proj[2]; }}
    return shadow.view_proj[3];
}}

fn shadow_rect_at(i: u32) -> vec4f {{
    if (i == 0u) {{ return shadow.rect[0]; }}
    if (i == 1u) {{ return shadow.rect[1]; }}
    if (i == 2u) {{ return shadow.rect[2]; }}
    return shadow.rect[3];
}}

/// La cascada cuyo tramo contiene esa profundidad de vista.
fn shadow_cascade_of(view_z: f32) -> u32 {{
    let n = u32(shadow.count);
    for (var i: u32 = 0u; i + 1u < n; i = i + 1u) {{
        if (view_z <= shadow_split_at(i)) {{
            return i;
        }}
    }}
    return n - 1u;
}}

/// Consulta una cascada concreta. 1 = iluminado.
fn shadow_sample_cascade(index: u32, world: vec3f, normal: vec3f) -> f32 {{
    // Sesgo a lo largo de la normal ANTES de proyectar: mueve el punto de
    // muestreo fuera de la superficie en vez de mover su profundidad, que es lo
    // que despega la sombra sobre superficies casi paralelas a la luz.
    let p = world + normal * shadow.normal_bias;
    let clip = shadow_matrix_at(index) * vec4f(p, 1.0);
    let ndc = clip.xyz / clip.w;
    if (ndc.z > 1.0 || ndc.z < 0.0) {{
        // Fuera del volumen de la luz: **iluminado**, no en sombra. Devolver 0
        // aquí pintaría de negro todo lo que quede detrás del mapa, que es el
        // clásico «el mundo se oscurece al alejarse» sin ningún error visible.
        return 1.0;
    }}
    let uv = vec2f(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
    let r = shadow_rect_at(index);
    if (uv.x < r.x || uv.x > r.z || uv.y < r.y || uv.y > r.w) {{
        return 1.0;
    }}
    return textureSampleCompare(shadow_map, shadow_cmp, uv, ndc.z - shadow.depth_bias);
}}

fn shadow_factor(world: vec3f, normal: vec3f, view_z: f32) -> f32 {{
    if (shadow.enabled < 0.5) {{
        return 1.0;
    }}
    let c = shadow_cascade_of(view_z);
    let f = shadow_sample_cascade(c, world, normal);
    let n = u32(shadow.count);
    if (c + 1u >= n) {{
        return f;
    }}
    // **La banda de mezcla, que es lo que mide C5.** Cerca del corte se consulta
    // también la cascada siguiente y se interpola. La costura no la produce un
    // hueco entre cascadas —no lo hay, los tramos se tocan— sino el SALTO de
    // mapa: dos mapas distintos redondean el mismo punto a téxeles distintos, y
    // esa diferencia aparece de golpe en una línea recta que cruza la pantalla.
    // Con `blend = 0` el salto vuelve, y ese es el sabotaje declarado.
    let corte = shadow_split_at(c);
    let ancho = corte * shadow.blend;
    if (ancho <= 0.0) {{
        return f;
    }}
    let t = clamp((view_z - (corte - ancho)) / ancho, 0.0, 1.0);
    if (t <= 0.0) {{
        return f;
    }}
    return mix(f, shadow_sample_cascade(c + 1u, world, normal), t);
}}
"""


class ShadowMap:
    """El mapa y sus parámetros. Lo posee la feature; lo lee la escena.

    Es un objeto y no cuatro atributos sueltos porque la escena necesita las
    tres cosas a la vez —textura, matriz y sesgos— y pasarlas por separado
    permite que una se quede atrás: una matriz de un frame con la textura de
    otro es una sombra desplazada que no lanza nada.
    """

    __slots__ = (
        "blend",
        "cascades",
        "depth_bias",
        "enabled",
        "normal_bias",
        "params",
        "rects",
        "size",
        "splits",
        "texture",
        "view_projs",
        "viewports",
    )

    def __init__(
        self,
        gfx,
        *,
        size: int = DEFAULT_SHADOW_SIZE,
        depth_bias: float = DEFAULT_DEPTH_BIAS,
        normal_bias: float = DEFAULT_NORMAL_BIAS,
        cascades: int = 1,
        blend: float = DEFAULT_BLEND,
    ) -> None:
        if cascades < 1 or cascades > MAX_CASCADES:
            raise ValueError(f"cascades={cascades}: entre 1 y {MAX_CASCADES}")
        self.size = int(size)
        self.cascades = int(cascades)
        self.depth_bias = float(depth_bias)
        self.normal_bias = float(normal_bias)
        self.blend = float(blend)
        self.enabled = True
        self.view_projs = np.stack([np.eye(4, dtype=np.float32)] * MAX_CASCADES)
        self.rects = np.zeros((MAX_CASCADES, 4), dtype=np.float32)
        self.rects[: self.cascades] = atlas_rects(self.cascades)
        self.viewports = atlas_viewports(self.cascades, self.size)
        # Con una sola cascada el corte es +infinito: nunca se sale de ella, que
        # es exactamente el comportamiento de la Fase 10.
        self.splits = np.full(MAX_CASCADES, np.inf, dtype=np.float32)
        # 92 floats: 4 matrices (64), 4 rectángulos (16), los cortes (4) y los
        # dos bloques de parámetros (8).
        self.params = np.zeros(92, dtype=np.float32)
        cols, rows = atlas_grid(self.cascades)
        # **El atlas es UNA textura, no un array de capas.** Así las cascadas se
        # dibujan en un solo pase y la feature sigue declarando un pase, que es
        # lo que el orquestador de etapas sabe verificar.
        self.texture = gfx.create_texture(
            width=self.size * cols,
            height=self.size * rows,
            format=TextureFormat.DEPTH32_FLOAT,
            # COPY_SRC para poder leer el atlas y comprobar que cada cascada
            # aterrizó en SU cuadrante. Sin eso, un scissor mal puesto o una Y
            # invertida solo se ven como una sombra en otro sitio.
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            label=f"shadow-{self.size}x{self.cascades}",
        )

    @property
    def view_proj(self) -> np.ndarray:
        """La matriz de la cascada 0. Es la API de la Fase 10 y sigue viva.

        Con una sola cascada —el caso por defecto— «la matriz de la sombra» y
        «la matriz de la cascada 0» son lo mismo, y los bancos de la Fase 10 la
        asignan directamente.
        """
        return self.view_projs[0]

    @view_proj.setter
    def view_proj(self, m) -> None:
        self.view_projs[0] = np.asarray(m, dtype=np.float32).reshape(4, 4)

    def set_cascades(self, view_projs: np.ndarray, splits: np.ndarray) -> None:
        """Instala las matrices y los cortes que `cascade_view_projs` calculó."""
        n = len(view_projs)
        if n != self.cascades:
            raise ValueError(f"{n} matrices para un mapa de {self.cascades} cascadas")
        self.view_projs[:n] = view_projs
        self.splits[:n] = splits
        # Los cortes que sobran se quedan en infinito: `shadow_cascade_of` para
        # en `count`, pero un valor basura ahí sería una bomba si mañana alguien
        # sube el número de cascadas sin recalcular.
        self.splits[n:] = np.inf

    def pack(self) -> np.ndarray:
        """Empaqueta matrices, rectángulos, cortes y sesgos para el shader."""
        self.params[:64] = self.view_projs.reshape(64)
        self.params[64:80] = self.rects.reshape(16)
        # `inf` en un uniforme es legal pero se compara mal en algunos
        # controladores; un finito enorme hace exactamente lo mismo y es
        # comparable en todas partes.
        self.params[80:84] = np.where(np.isfinite(self.splits), self.splits, 3.4e38)
        self.params[84] = self.depth_bias
        self.params[85] = self.normal_bias
        self.params[86] = 1.0 if self.enabled else 0.0
        self.params[87] = float(self.cascades)
        self.params[88] = self.blend
        return self.params


def light_view_proj(direction, *, center=(0.0, 0.0, 0.0), extent: float = 8.0, depth: float = 40.0):
    """Matriz de la luz direccional: `look_to` desde fuera + caja ortográfica.

    ``direction`` es hacia dónde **viaja** la luz, la misma convención que
    `engine.light`. Que las dos convenciones coincidan no es cosmético: si aquí
    fuera la contraria, la sombra saldría al otro lado del objeto y en una
    escena simétrica eso se ve exactamente igual de bien.
    """
    d = np.asarray(direction, dtype=np.float64)
    norma = float(np.linalg.norm(d))
    if not norma:
        raise ValueError("light_view_proj: dirección de luz nula")
    d = d / norma
    centro = np.asarray(center, dtype=np.float64)
    ojo = centro - d * (depth * 0.5)
    up = (0.0, 1.0, 0.0) if abs(d[1]) < 0.99 else (0.0, 0.0, 1.0)
    vista = look_to(ojo.astype(np.float32), d.astype(np.float32), np.asarray(up, np.float32))
    proj = orthographic(-extent, extent, -extent, extent, 0.01, depth)
    return (vista @ proj).astype(np.float32)


class ShadowMapFeature(RenderFeature):
    """Dibuja la profundidad de la escena desde la luz. Etapa PRE-ESCENA."""

    stage = RenderStage.PRE_SCENE
    pass_label = "shadow"

    __slots__ = ("_bind_groups", "_caster", "_gfx", "_layout", "_pipeline", "_ubs", "draws", "map")

    def __init__(self, gfx, caster, shadow_map: ShadowMap) -> None:
        self._gfx = gfx
        self._caster = caster
        self.map = shadow_map
        self._pipeline = None
        self._bind_groups = ()
        self._layout = None
        self._ubs = ()
        self.draws = 0

    def own_destination(self, width: int, height: int) -> RenderDestination:
        # Sin color: el pase escribe profundidad y nada más. El tamaño es el del
        # ATLAS, no el del framebuffer ni el de una cascada — de ahí que el
        # destino lo declare la feature y no lo invente el Engine.
        cols, rows = atlas_grid(self.map.cascades)
        return RenderDestination(
            color_formats=(),
            depth=TextureFormat.DEPTH32_FLOAT,
            width=self.map.size * cols,
            height=self.map.size * rows,
        )

    def build(self, world: World, destination: RenderDestination) -> None:
        gfx = self._gfx
        if destination.color_formats:
            raise ValueError("el pase de sombra no escribe color; su destino no debe declararlo")
        # **Un buffer por cascada, no uno con offsets dinámicos.** Cada cascada
        # se dibuja con su propia matriz dentro del MISMO pase, así que sus
        # uniformes tienen que coexistir; un solo buffer reescrito entre draws
        # daría a todas la última matriz, y el atlas saldría con cuatro copias
        # del mismo tramo sin que nada falle.
        self._ubs = [
            gfx.create_buffer(
                size=64,  # una mat4x4f
                usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
                label=f"shadow-cam-{i}",
            )
            for i in range(self.map.cascades)
        ]
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        self._bind_groups = [
            gfx.create_bind_group(self._layout, (ub,), label=f"shadow-cam-{i}")
            for i, ub in enumerate(self._ubs)
        ]
        # El layout sale del CASTER, no de una constante: es la geometría que él
        # va a enlazar en `draw_geometry`, y declarar otra aquí sería declarar
        # una sombra de otra escena.
        layout = caster_layout(self._caster)
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=wgsl_shadow(layout),
                vertex_layouts=layout.layouts(),
                bind_layouts=(self._layout,),
                color_formats=(),
                depth=DepthState(compare=CompareFunction.LESS, write=True),
                # NONE, y es una decisión con coste. Culling FRONT haría
                # desaparecer el acné de auto-sombreado sin depender del sesgo
                # —tentador—, pero deja fuera del mapa la geometría de una sola
                # cara (un suelo, una pared, una hoja), que dejaría de proyectar
                # sombra. Y de paso volvería **irreproducible** el sabotaje de
                # acné que el criterio C6 exige: un diseño que no puede fallar su
                # propio test no está verificado, solo está callado.
                cull=CullMode.NONE,
                label="shadow",
            )
        )

    def pass_target(self, frame: Frame) -> DeclaredPass:
        return DeclaredPass(
            label=self.pass_label, depth=DepthAttachment(texture=self.map.texture, clear_value=1.0)
        )

    def extract(self, frame: Frame) -> int:
        for i, ub in enumerate(self._ubs):
            self._gfx.write_buffer(ub, self.map.view_projs[i].reshape(16))
        return 64 * len(self._ubs)

    def render(self, render_pass: RenderPass) -> None:
        render_pass.set_pipeline(self._pipeline)
        self.draws = 0
        for i, bind_group in enumerate(self._bind_groups):
            # **El scissor no es opcional.** La matriz de la cascada la coloca
            # en su cuadrante, pero lo que se sale del cuadrante en NDC no
            # desaparece: cae dentro del atlas, o sea encima de OTRA cascada. Sin
            # este recorte la cascada lejana pisa el mapa de la cercana y la
            # sombra aparece donde no toca, sin que nada falle.
            x, y, w, h = (int(v) for v in self.map.viewports[i])
            render_pass.set_scissor_rect(x, y, w, h)
            render_pass.set_bind_group(0, bind_group)
            self.draws += self._caster.draw_geometry(render_pass)


__all__ = [
    "DEFAULT_DEPTH_BIAS",
    "DEFAULT_NORMAL_BIAS",
    "DEFAULT_SHADOW_SIZE",
    "WGSL_SHADOW",
    "ShadowMap",
    "ShadowMapFeature",
    "light_view_proj",
    "shadow_wgsl",
    "wgsl_shadow",
]
