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
from engine.render.feature import RenderFeature
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage
from engine.render.vertex import LAYOUT_BASE, InstanceLayout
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
def wgsl_shadow(layout: InstanceLayout = LAYOUT_BASE) -> str:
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
{layout.wgsl_campos()}
}}

@vertex
fn vs(in: VSIn) -> @builtin(position) vec4f {{
    // `instance_world` es la MISMA función que usa la escena (engine.render.vertex).
    let world = instance_world(in.pos, in.ipos, {layout.expr_quat()}, {layout.expr_escala()});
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
    view_proj: mat4x4f,
    depth_bias: f32,
    normal_bias: f32,
    enabled: f32,
    pad: f32,
}}
@group({group}) @binding({binding}) var<uniform> shadow: ShadowParams;
@group({group}) @binding({binding + 1}) var shadow_map: texture_depth_2d;
@group({group}) @binding({binding + 2}) var shadow_cmp: sampler_comparison;

fn shadow_factor(world: vec3f, normal: vec3f) -> f32 {{
    if (shadow.enabled < 0.5) {{
        return 1.0;
    }}
    // Sesgo a lo largo de la normal ANTES de proyectar: mueve el punto de
    // muestreo fuera de la superficie en vez de mover su profundidad, que es lo
    // que despega la sombra sobre superficies casi paralelas a la luz.
    let p = world + normal * shadow.normal_bias;
    let clip = shadow.view_proj * vec4f(p, 1.0);
    let ndc = clip.xyz / clip.w;
    if (ndc.z > 1.0 || ndc.z < 0.0) {{
        // Fuera del volumen de la luz: **iluminado**, no en sombra. Devolver 0
        // aquí pintaría de negro todo lo que quede detrás del mapa, que es el
        // clásico «el mundo se oscurece al alejarse» sin ningún error visible.
        return 1.0;
    }}
    let uv = vec2f(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {{
        return 1.0;
    }}
    return textureSampleCompare(shadow_map, shadow_cmp, uv, ndc.z - shadow.depth_bias);
}}
"""


class ShadowMap:
    """El mapa y sus parámetros. Lo posee la feature; lo lee la escena.

    Es un objeto y no cuatro atributos sueltos porque la escena necesita las
    tres cosas a la vez —textura, matriz y sesgos— y pasarlas por separado
    permite que una se quede atrás: una matriz de un frame con la textura de
    otro es una sombra desplazada que no lanza nada.
    """

    __slots__ = ("depth_bias", "enabled", "normal_bias", "params", "size", "texture", "view_proj")

    def __init__(
        self,
        gfx,
        *,
        size: int = DEFAULT_SHADOW_SIZE,
        depth_bias: float = DEFAULT_DEPTH_BIAS,
        normal_bias: float = DEFAULT_NORMAL_BIAS,
    ) -> None:
        self.size = int(size)
        self.depth_bias = float(depth_bias)
        self.normal_bias = float(normal_bias)
        self.enabled = True
        self.view_proj = np.eye(4, dtype=np.float32)
        # 20 floats: la matriz (16) más los tres parámetros y su relleno.
        self.params = np.zeros(20, dtype=np.float32)
        self.texture = gfx.create_texture(
            width=self.size,
            height=self.size,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED,
            label=f"shadow-{self.size}",
        )

    def pack(self) -> np.ndarray:
        """Empaqueta matriz y sesgos en el buffer que lee el shader de escena."""
        self.params[:16] = self.view_proj.reshape(16)
        self.params[16] = self.depth_bias
        self.params[17] = self.normal_bias
        self.params[18] = 1.0 if self.enabled else 0.0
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
    arriba = (0.0, 1.0, 0.0) if abs(d[1]) < 0.99 else (0.0, 0.0, 1.0)
    vista = look_to(ojo.astype(np.float32), d.astype(np.float32), np.asarray(arriba, np.float32))
    proj = orthographic(-extent, extent, -extent, extent, 0.01, depth)
    return (vista @ proj).astype(np.float32)


class ShadowMapFeature(RenderFeature):
    """Dibuja la profundidad de la escena desde la luz. Etapa PRE-ESCENA."""

    stage = RenderStage.PRE_SCENE
    pass_label = "shadow"

    __slots__ = ("_bind_group", "_caster", "_gfx", "_layout", "_pipeline", "_ub", "draws", "map")

    def __init__(self, gfx, caster, shadow_map: ShadowMap) -> None:
        self._gfx = gfx
        self._caster = caster
        self.map = shadow_map
        self._pipeline = None
        self._bind_group = None
        self._layout = None
        self._ub = None
        self.draws = 0

    def own_destination(self, width: int, height: int) -> RenderDestination:
        # Sin color: el pase escribe profundidad y nada más. El tamaño es el del
        # mapa, no el del framebuffer — de ahí que el destino lo declare la
        # feature y no lo invente el Engine.
        return RenderDestination(
            color_formats=(),
            depth=TextureFormat.DEPTH32_FLOAT,
            width=self.map.size,
            height=self.map.size,
        )

    def build(self, world: World, destination: RenderDestination) -> None:
        gfx = self._gfx
        if destination.color_formats:
            raise ValueError("el pase de sombra no escribe color; su destino no debe declararlo")
        self._ub = gfx.create_buffer(
            size=64,  # una mat4x4f
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="shadow-cam",
        )
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        self._bind_group = gfx.create_bind_group(self._layout, (self._ub,), label="shadow-cam")
        # El layout sale del CASTER, no de una constante: es la geometría que él
        # va a enlazar en `draw_geometry`, y declarar otra aquí sería declarar
        # una sombra de otra escena.
        layout = getattr(self._caster, "instance_layout", LAYOUT_BASE)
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
        self._gfx.write_buffer(self._ub, self.map.view_proj.reshape(16))
        return 64

    def render(self, render_pass: RenderPass) -> None:
        render_pass.set_pipeline(self._pipeline)
        render_pass.set_bind_group(0, self._bind_group)
        self.draws = self._caster.draw_geometry(render_pass)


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
