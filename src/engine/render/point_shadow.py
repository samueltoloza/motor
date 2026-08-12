"""Subsistema 39 de la Fase 12 — sombras de luces de punto.

Una luz de punto emite en todas direcciones, así que su mapa de sombras no es
una imagen: son seis, una por cara de un cubo centrado en la luz.

**Van a un atlas 3×2, no a un `texture_depth_cube`.** Es la misma decisión que
tomaron las cascadas y por la misma razón: un atlas se dibuja en UN pase con
`set_scissor_rect`, mientras que seis capas exigirían seis pases y abrir el
orquestador de etapas a features con varios. El precio es que la conversión
«dirección → cara → uv» hay que escribirla, en vez de que la haga el hardware.

Ese precio se paga una vez y **se comprueba**: la conversión es la inversa
exacta de `engine.light.ibl.cube_directions`, cuya convención de caras ya está
verificada cara a cara, y el banco hace el viaje de ida y vuelta. Una convención
de cubo equivocada no lanza nada — da sombras giradas 90°, que en una caja
simétrica se ven exactamente igual de bien.

La comparación es la **profundidad NDC de la cara**, no la distancia radial.
Guardar el radio exigiría escribir `@builtin(frag_depth)` desde el fragment, lo
que apaga el early-z de todo el pase de sombra; con la profundidad de cada cara
el pase sigue siendo solo-profundidad y el muestreo es idéntico al direccional.
"""

from __future__ import annotations

import numpy as np

from engine.light.ibl import _FACE_AXES
from engine.render.feature import RenderFeature
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage

#: Las seis caras, en el orden de capa de WebGPU: +X, −X, +Y, −Y, +Z, −Z. El
#: orden importa porque es el que comparte con `engine.light.ibl`, y compartirlo
#: es lo que permite verificar esta conversión contra aquella.
FACES = 6

#: El atlas: tres columnas y dos filas. 3×2 y no 6×1 porque una textura de
#: `6·size` de ancho se sale del límite de dimensión con mapas grandes.
ATLAS_COLS, ATLAS_ROWS = 3, 2

#: Sesgo en profundidad NDC. Más alto que el del direccional (0,0015) porque la
#: proyección en perspectiva reparte la precisión de forma no lineal: cerca de
#: `far` un téxel abarca mucha más profundidad, y ahí es donde una caja cerrada
#: filtra luz por las esquinas.
DEFAULT_POINT_BIAS = 0.006

#: Desplazamiento a lo largo de la normal, en unidades de mundo.
DEFAULT_POINT_NORMAL_BIAS = 0.02


def face_direction(face: int, u: float, v: float) -> np.ndarray:
    """Dirección unitaria del punto `(u, v)` ∈ [0,1]² de esa cara.

    Es exactamente la construcción de `cube_directions`, pero para un punto
    suelto: `s = 2u−1`, `t = 2v−1`, y luego la tabla de ejes. Tenerla escrita
    dos veces sería tener dos convenciones; por eso lee `_FACE_AXES`.
    """
    es, ss, et, st, ef, sf = _FACE_AXES[face]
    s, t = 2.0 * u - 1.0, 2.0 * v - 1.0
    d = np.zeros(3, dtype=np.float64)
    d[es] += ss * s
    d[et] += st * t
    d[ef] += float(sf)
    return d / np.linalg.norm(d)


def direction_to_face_uv(direction) -> tuple[int, float, float]:
    """La inversa: qué cara mira esa dirección y en qué `(u, v)` la corta.

    La cara es la del **eje dominante**, que es lo que hace que el cubo cubra
    todas las direcciones sin huecos ni solapes.
    """
    d = np.asarray(direction, dtype=np.float64).reshape(3)
    eje = int(np.argmax(np.abs(d)))
    signo = 1 if d[eje] >= 0 else -1
    for face, (es, ss, et, st, ef, sf) in enumerate(_FACE_AXES):
        if ef != eje or sf != signo:
            continue
        # Dividir por la componente del eje fijo **con su signo** deshace la
        # proyección: es lo que devuelve `s` y `t` al rango [−1, 1].
        fijo = d[ef] * sf
        s = (d[es] * ss) / fijo
        t = (d[et] * st) / fijo
        return face, (s + 1.0) * 0.5, (t + 1.0) * 0.5
    raise AssertionError(f"dirección {d} sin cara: la tabla de ejes está incompleta")


def atlas_rects() -> np.ndarray:
    """Rectángulo `(u0, v0, u1, v1)` de cada cara en el atlas. `(6, 4)`."""
    out = np.zeros((FACES, 4), dtype=np.float32)
    for i in range(FACES):
        col, row = i % ATLAS_COLS, i // ATLAS_COLS
        out[i] = (
            col / ATLAS_COLS,
            row / ATLAS_ROWS,
            (col + 1) / ATLAS_COLS,
            (row + 1) / ATLAS_ROWS,
        )
    return out


def atlas_viewports(size: int) -> np.ndarray:
    """Rectángulo en TÉXELES de cada cara: `(x, y, w, h)`. Para el scissor."""
    out = np.zeros((FACES, 4), dtype=np.int32)
    for i in range(FACES):
        col, row = i % ATLAS_COLS, i // ATLAS_COLS
        out[i] = (col * size, row * size, size, size)
    return out


def atlas_offset_matrix(face: int) -> np.ndarray:
    """Lleva el NDC [−1,1] de una cara a su celda del atlas."""
    col, row = face % ATLAS_COLS, face // ATLAS_COLS
    sx, sy = 1.0 / ATLAS_COLS, 1.0 / ATLAS_ROWS
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = sx
    m[1, 1] = sy
    m[3, 0] = -1.0 + sx + 2.0 * sx * col
    m[3, 1] = 1.0 - sy - 2.0 * sy * row
    return m


def cube_face_view_projs(
    position,
    *,
    near: float = 0.05,
    far: float = 50.0,
    atlas: bool = True,
    fov: float | None = None,
) -> np.ndarray:
    """Las seis matrices de la luz, ya con el offset de atlas. `(6, 4, 4)`.

    Cada cara es una perspectiva de **90° con aspecto 1**: seis de esas cubren
    la esfera entera sin hueco. Un grado de más o de menos deja una rendija en
    cada arista por la que la luz se escapa, y eso es exactamente lo que C6
    cuenta en téxeles.

    La base de cada cara se construye para que su NDC coincida con el `(u, v)`
    de `face_direction`: `x_ndc = s` e `y_ndc = −t`, porque la V de textura
    crece hacia abajo y el NDC hacia arriba.
    """
    from engine.render.camera import perspective

    eye = np.asarray(position, dtype=np.float64).reshape(3)
    out = np.zeros((FACES, 4, 4), dtype=np.float32)
    # `fov` existe **solo para el banco**: es el sabotaje declarado de C6.
    # Con 88° en vez de 90 las seis caras dejan de cubrir la esfera y queda una
    # rendija en cada una de las doce aristas, por las que una caja cerrada
    # filtra luz. Son finísimas: sin contar téxeles no se ven.
    proj = perspective(np.pi * 0.5 if fov is None else fov, 1.0, near, far)
    for face, (es, ss, et, st, ef, sf) in enumerate(_FACE_AXES):
        fwd = np.zeros(3)
        fwd[ef] = sf
        right = np.zeros(3)
        right[es] = ss
        up = np.zeros(3)
        up[et] = -st
        # La vista se escribe a mano en vez de con `look_to`: aquella deriva
        # `right` de `fwd × up` y aquí los tres ejes vienen dados por la tabla
        # de caras. Dejar que los derive sería aceptar el signo que salga, y el
        # signo que salga es justo lo que hay que fijar.
        view = np.eye(4, dtype=np.float32)
        view[:3, 0] = right
        view[:3, 1] = up
        view[:3, 2] = -fwd
        view[3, 0] = -np.dot(right, eye)
        view[3, 1] = -np.dot(up, eye)
        view[3, 2] = np.dot(fwd, eye)
        m = (view @ proj).astype(np.float32)
        out[face] = m @ atlas_offset_matrix(face) if atlas else m
    return out


def wgsl_point_shadow(*, group: int = 0, binding: int = 0, faces_closed: bool = True) -> str:
    """El muestreo, para el shader de escena.

    `faces_closed=False` es el sabotaje declarado de C6: **descarta** el punto
    que cae fuera del rectángulo de su cara en vez de recortarlo al borde. Suena
    inocente y no lo es — un punto a un téxel de la arista es geometría legítima
    de esa cara, y darlo por iluminado abre una rendija en cada una de las doce
    aristas del cubo. Son finísimas: sin contar téxeles no se ven.
    """
    recorte = (
        "let uvc = clamp(uv, vec2f(r.x, r.y), vec2f(r.z, r.w));"
        if faces_closed
        else (
            "if (uv.x < r.x || uv.x > r.z || uv.y < r.y || uv.y > r.w) { return 1.0; }\n"
            "    let uvc = uv;"
        )
    )
    return f"""
// --- engine.render.point_shadow (generado por wgsl_point_shadow) ---
struct PointShadowParams {{
    view_proj: array<mat4x4f, {FACES}>,
    rect: array<vec4f, {FACES}>,
    position: vec4f,
    depth_bias: f32,
    normal_bias: f32,
    enabled: f32,
    pad: f32,
}}
@group({group}) @binding({binding}) var<uniform> point_shadow: PointShadowParams;
@group({group}) @binding({binding + 1}) var point_shadow_map: texture_depth_2d;
@group({group}) @binding({binding + 2}) var point_shadow_cmp: sampler_comparison;

/// La cara del eje dominante. Es lo que hace que el cubo cubra la esfera entera
/// sin huecos: cualquier dirección tiene exactamente un eje mayor.
fn point_shadow_face(d: vec3f) -> u32 {{
    let a = abs(d);
    if (a.x >= a.y && a.x >= a.z) {{
        return select(1u, 0u, d.x >= 0.0);
    }}
    if (a.y >= a.z) {{
        return select(3u, 2u, d.y >= 0.0);
    }}
    return select(5u, 4u, d.z >= 0.0);
}}

fn point_shadow_matrix(i: u32) -> mat4x4f {{
    switch i {{
        case 0u: {{ return point_shadow.view_proj[0]; }}
        case 1u: {{ return point_shadow.view_proj[1]; }}
        case 2u: {{ return point_shadow.view_proj[2]; }}
        case 3u: {{ return point_shadow.view_proj[3]; }}
        case 4u: {{ return point_shadow.view_proj[4]; }}
        default: {{ return point_shadow.view_proj[5]; }}
    }}
}}

fn point_shadow_rect(i: u32) -> vec4f {{
    switch i {{
        case 0u: {{ return point_shadow.rect[0]; }}
        case 1u: {{ return point_shadow.rect[1]; }}
        case 2u: {{ return point_shadow.rect[2]; }}
        case 3u: {{ return point_shadow.rect[3]; }}
        case 4u: {{ return point_shadow.rect[4]; }}
        default: {{ return point_shadow.rect[5]; }}
    }}
}}

fn point_shadow_factor(world: vec3f, normal: vec3f) -> f32 {{
    if (point_shadow.enabled < 0.5) {{
        return 1.0;
    }}
    let p = world + normal * point_shadow.normal_bias;
    let d = p - point_shadow.position.xyz;
    let face = point_shadow_face(d);
    let clip = point_shadow_matrix(face) * vec4f(p, 1.0);
    if (clip.w <= 0.0) {{
        return 1.0;
    }}
    let ndc = clip.xyz / clip.w;
    if (ndc.z > 1.0 || ndc.z < 0.0) {{
        return 1.0;
    }}
    let uv = vec2f(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
    let r = point_shadow_rect(face);
    // El clamp al rectángulo de la cara, y NO un descarte. Un punto que cae a un
    // téxel de la arista es geometría legítima de ESTA cara: descartarlo lo
    // daría por iluminado y abriría justo la rendija que C6 cuenta. Medido: con
    // el clamp, 0 téxeles se escapan de la caja cerrada; con el descarte, 703.
    {recorte}
    return textureSampleCompare(
        point_shadow_map, point_shadow_cmp, uvc, ndc.z - point_shadow.depth_bias
    );
}}
"""


class PointShadowMap:
    """El atlas de seis caras y sus parámetros. Lo posee la feature.

    **Una luz de punto con sombra por escena**, y es una limitación declarada:
    el bucle de luces del shader de escena no sabe cuál de sus luces proyecta,
    así que el factor multiplica la directa entera. Con dos luces con sombra
    haría falta un índice por luz en el buffer de `engine.light`, que es cambio
    de otro subsistema. Con una —el caso de C6 y el de casi cualquier interior—
    es exacto.
    """

    __slots__ = (
        "_far",
        "_fov",
        "_near",
        "depth_bias",
        "enabled",
        "normal_bias",
        "params",
        "position",
        "rects",
        "size",
        "texture",
        "view_projs",
        "viewports",
    )

    def __init__(
        self,
        gfx,
        *,
        size: int = 512,
        near: float = 0.05,
        far: float = 50.0,
        depth_bias: float = DEFAULT_POINT_BIAS,
        normal_bias: float = DEFAULT_POINT_NORMAL_BIAS,
        fov: float | None = None,
    ) -> None:
        from engine.rhi import TextureFormat, TextureUsage

        self.size = int(size)
        self.depth_bias = float(depth_bias)
        self.normal_bias = float(normal_bias)
        self.enabled = True
        self.position = np.zeros(3, dtype=np.float32)
        self._fov = fov
        self._near = float(near)
        self._far = float(far)
        self.view_projs = cube_face_view_projs((0.0, 0.0, 0.0), near=near, far=far, fov=fov)
        self.rects = atlas_rects()
        self.viewports = atlas_viewports(self.size)
        # 128 floats: 6 matrices (96), 6 rectángulos (24), la posición (4) y los
        # cuatro parámetros.
        self.params = np.zeros(128, dtype=np.float32)
        self.texture = gfx.create_texture(
            width=self.size * ATLAS_COLS,
            height=self.size * ATLAS_ROWS,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED,
            label=f"point-shadow-{self.size}",
        )

    def set_position(
        self, position, *, near: float | None = None, far: float | None = None
    ) -> None:
        """Mueve la luz y recalcula sus seis matrices.

        Recalcularlas es obligatorio y no una optimización pendiente: las
        matrices llevan la posición dentro, y mover la luz sin tocarlas deja el
        cubo de sombra donde estaba — la luz alumbra desde un sitio y su sombra
        se proyecta desde otro, sin que nada falle.

        `near` y `far` por defecto son **los del constructor**, no los de la
        firma. Con valores fijos aquí, una luz construida con `far=200` volvía a
        50 en cuanto se movía: todo lo que estuviera más lejos salía del volumen
        de sombra y dejaba de proyectar, y el síntoma —sombras que desaparecen
        al mover la luz— apunta a la posición, que es lo único que se tocó.
        """
        self.position[:] = np.asarray(position, dtype=np.float32).reshape(3)
        if near is not None:
            self._near = float(near)
        if far is not None:
            self._far = float(far)
        self.view_projs = cube_face_view_projs(
            self.position, near=self._near, far=self._far, fov=self._fov
        )

    def pack(self) -> np.ndarray:
        self.params[:96] = self.view_projs.reshape(96)
        self.params[96:120] = self.rects.reshape(24)
        self.params[120:123] = self.position
        self.params[124] = self.depth_bias
        self.params[125] = self.normal_bias
        self.params[126] = 1.0 if self.enabled else 0.0
        return self.params


class PointShadowFeature(RenderFeature):
    """Dibuja la profundidad de la escena desde la luz, seis veces. PRE-ESCENA.

    Un solo pase con seis `set_scissor_rect`, igual que las cascadas. El scissor
    no es opcional: la matriz de cada cara la coloca en su celda del atlas, pero
    lo que se sale de la celda en NDC no desaparece — cae encima de OTRA cara, y
    una caja cerrada empieza a filtrar luz por donde la cara vecina no tapa.
    """

    stage = RenderStage.PRE_SCENE
    pass_label = "point-shadow"

    __slots__ = ("_bind_groups", "_caster", "_gfx", "_layout", "_pipeline", "_ubs", "draws", "map")

    def __init__(self, gfx, caster, shadow_map: PointShadowMap) -> None:
        self._gfx = gfx
        self._caster = caster
        self.map = shadow_map
        self._pipeline = None
        self._bind_groups = ()
        self._layout = None
        self._ubs = ()
        self.draws = 0

    def own_destination(self, width: int, height: int) -> RenderDestination:
        from engine.rhi import TextureFormat

        return RenderDestination(
            color_formats=(),
            depth=TextureFormat.DEPTH32_FLOAT,
            width=self.map.size * ATLAS_COLS,
            height=self.map.size * ATLAS_ROWS,
        )

    def build(self, world, destination: RenderDestination) -> None:
        from engine.render.shadow import wgsl_shadow
        from engine.render.vertex import caster_layout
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
        )

        gfx = self._gfx
        if destination.color_formats:
            raise ValueError("el pase de sombra no escribe color; su destino no debe declararlo")
        # Un buffer por cara: las seis se dibujan en el MISMO pase, así que sus
        # matrices tienen que coexistir. Uno solo reescrito entre draws daría a
        # las seis la última, y el atlas saldría con seis copias de una cara.
        self._ubs = [
            gfx.create_buffer(
                size=64,
                usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
                label=f"point-shadow-cam-{i}",
            )
            for i in range(FACES)
        ]
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        self._bind_groups = [
            gfx.create_bind_group(self._layout, (ub,), label=f"point-shadow-cam-{i}")
            for i, ub in enumerate(self._ubs)
        ]
        # El mismo shader que el direccional: un pase de profundidad no sabe qué
        # clase de luz lo abrió, solo qué matriz le dieron.
        layout = caster_layout(self._caster)
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=wgsl_shadow(layout),
                vertex_layouts=layout.layouts(),
                bind_layouts=(self._layout,),
                color_formats=(),
                depth=DepthState(compare=CompareFunction.LESS, write=True),
                cull=CullMode.NONE,
                label="point-shadow",
            )
        )

    def pass_target(self, frame):
        from engine.rhi import DepthAttachment

        return DeclaredPass(
            label=self.pass_label,
            depth=DepthAttachment(texture=self.map.texture, clear_value=1.0),
        )

    def extract(self, frame) -> int:
        for i, ub in enumerate(self._ubs):
            self._gfx.write_buffer(ub, self.map.view_projs[i].reshape(16))
        return 64 * FACES

    def render(self, render_pass) -> None:
        render_pass.set_pipeline(self._pipeline)
        self.draws = 0
        for i, bind_group in enumerate(self._bind_groups):
            x, y, w, h = (int(v) for v in self.map.viewports[i])
            render_pass.set_scissor_rect(x, y, w, h)
            render_pass.set_bind_group(0, bind_group)
            self.draws += self._caster.draw_geometry(render_pass)
