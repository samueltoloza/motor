"""Skinning en GPU (subsistema 23b de la Fase 11, criterio C14).

Deforma una malla con el esqueleto que importa el subsistema 23a. El resultado
sale **en la GPU** y alimenta al pipeline instanciado sin volver a la CPU.

## Se hace en un COMPUTE, no en el vertex shader

El diseño v5 listaba como prerrequisito «el bump de layout en su propio commit»,
dando por hecho que los `JOINTS_0`/`WEIGHTS_0` viajarían como atributos de
vértice y que `VERTEX_FLOATS` subiría de 8 a 16. **No hace falta, y evitarlo es
mejor**, por tres razones medidas o ya conocidas en este proyecto:

1. El bump envenena la caché cocinada de **todas** las mallas, incluidas las que
   no se deforman —que son casi todas—. El de 6 a 8 partió la Fase 5 en dos.
2. Los tres pipelines que comparten `GEOMETRY_LAYOUTS` (escena, sombra,
   identificadores) tendrían que declarar dos atributos que solo uno usa.
3. Con el skinning en un compute_, la salida es un buffer de **los mismos 8
   floats** que el pipeline ya sabe dibujar, y además es **legible**: C14 exige
   comparar «los vértices que devuelve la GPU» contra la CPU, y un vertex shader
   no devuelve vértices a nadie.

Lo que sí se conserva del prerrequisito es la **aserción que liga los
`VERTEX_FLOATS`**: hay dos definiciones (importación y render) y tienen que
valer lo mismo. El panel de la Fase 5b metió una malla de 8 floats en un
pipeline de stride 24 y cubrió 4.096 de 4.096 píxeles **sin excepción**, solo
con otro color.

## Los pesos se normalizan AQUÍ

El importador no lo hace a propósito (subsistema 23a): C14 sabotea con «pesos
sin normalizar», y un importador que normalizara haría ese sabotaje
irreproducible. Normaliza quien construye la pose, que es este módulo, y el
fichero conserva lo que exportó el artista.

## La normal tiene su propia matriz (G1)

Se transformaba con **la misma matriz que el vértice**. Con huesos rígidos eso
es correcto, y por eso el defecto sobrevivió: todo lo que el banco animaba lo
era. Con un hueso escalado no lo es, y el límite estaba declarado aquí con un
«detectarlo es barato, así que se avisa» que **nunca se cumplió**: `_log` se
creaba y no se usaba en las 347 líneas del módulo.

Lo peor no era el error sino que **no había forma de verlo**: `skin_cpu`, que es
el oráculo del criterio C14, cometía exactamente el mismo. Medido con un hueso
`diag(1,4,1) @ Rz(30°)` y normal (0, 0.6, 0.8), GPU y oráculo coincidían a
`2,98e-8` —contra una puerta de 1e-4— y los dos estaban a **60,945°** de la
respuesta correcta. Dos implementaciones del mismo error se confirman entre sí.

Ahora `normal_matrices` deriva la inversa traspuesta en CPU, una vez por hueso y
por frame, y va a la GPU en su propio buffer. El aviso prometido existe, y se
emite donde de verdad hay que decidir algo: un hueso singular, que no tiene
inversa y cuya normal se deja sin corregir.
"""

import math

import numpy as np

from engine.assets.skeleton import INFLUENCES, normalize_weights
from engine.core.log import get_logger
from engine.render.vertex import VERTEX_FLOATS
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ComputePipelineDesc,
    ShaderStage,
)

_log = get_logger("render.skinning")

WORKGROUP = 64


def _wgsl() -> str:
    return f"""
struct Info {{ vertices: u32, pad0: u32, pad1: u32, pad2: u32 }}

@group(0) @binding(0) var<storage, read> bind_pose: array<f32>;
@group(0) @binding(1) var<storage, read> bones: array<vec4u>;
@group(0) @binding(2) var<storage, read> weights: array<vec4f>;
@group(0) @binding(3) var<storage, read> piel: array<mat4x4f>;
@group(0) @binding(4) var<storage, read_write> salida: array<f32>;
@group(0) @binding(5) var<uniform> info: Info;
// G1: las normales NO se transforman con la matriz del vertice. Este segundo
// juego es su inversa traspuesta, calculada en CPU una vez por hueso y no una
// vez por vertice — invertir una 4x4 por influencia y por vertice seria el
// mismo trabajo repetido decenas de miles de veces.
@group(0) @binding(6) var<storage, read> piel_normal: array<mat4x4f>;

const ANCHO: u32 = {VERTEX_FLOATS}u;

@compute @workgroup_size({WORKGROUP})
fn cs(@builtin(global_invocation_id) gid: vec3u) {{
    let v = gid.x;
    if (v >= info.vertices) {{ return; }}
    let base = v * ANCHO;

    let p = vec4f(bind_pose[base], bind_pose[base + 1u], bind_pose[base + 2u], 1.0);
    // La normal con w = 0: asi la parte de traslacion de la matriz no la toca.
    // Con w = 1 la normal se DESPLAZA, y una normal desplazada sigue siendo un
    // vector de tres floats — no lanza, ilumina mal.
    let n = vec4f(bind_pose[base + 3u], bind_pose[base + 4u], bind_pose[base + 5u], 0.0);

    let h = bones[v];
    let w = weights[v];
    var pp = vec4f(0.0);
    var nn = vec4f(0.0);
    // Suma de las cuatro influencias. Los pesos llegan YA normalizados desde
    // CPU; normalizarlos aqui haria irreproducible el sabotaje 1 de C14.
    for (var k: u32 = 0u; k < {INFLUENCES}u; k = k + 1u) {{
        let weight = w[k];
        if (weight == 0.0) {{ continue; }}
        let m = piel[h[k]];
        // `m * p` y NO `p * m`. WGSL lee un mat4x4f de un buffer en
        // COLUMNA-mayor, asi que la matriz que ve es la traspuesta de la que
        // subio numpy; con `p * m` el resultado sale traspuesto respecto a
        // `p @ m` de la referencia. Medido: 1,33 de error relativo contra una
        // puerta de 1e-4, y con la pose de reposo —donde todo es la identidad—
        // los dos caminos coinciden, o sea que el test del reposo NO lo caza.
        pp = pp + weight * (m * p);
        // Y la normal con la SUYA. Con `m` aqui, un hueso con escala no
        // uniforme ilumina mal sin deformar la silueta: medido con un hueso
        // diag(1,4,1) @ Rz(30) y normal (0, 0.6, 0.8), la GPU daba
        // [-0.4743, 0.8216, 0.3162] contra la correcta [-0.0921, 0.1596,
        // 0.9829] — **60,945 grados**. Y el oraculo de C14 repetia el mismo
        // error, asi que la puerta de 1e-4 la pasaban dos resultados falsos.
        nn = nn + weight * (piel_normal[h[k]] * n);
    }}

    salida[base] = pp.x;
    salida[base + 1u] = pp.y;
    salida[base + 2u] = pp.z;
    let ln = length(nn.xyz);
    let unit = select(vec3f(0.0, 0.0, 1.0), nn.xyz / ln, ln > 1e-8);
    salida[base + 3u] = unit.x;
    salida[base + 4u] = unit.y;
    salida[base + 5u] = unit.z;
    // UV intacta: el skinning deforma geometria, no parametrizacion.
    salida[base + 6u] = bind_pose[base + 6u];
    salida[base + 7u] = bind_pose[base + 7u];
}}
"""


def normal_matrices(matrices: np.ndarray) -> np.ndarray:
    """`(j,4,4)` de piel → `(j,4,4)` para transformar **normales**.

    La inversa traspuesta de la parte lineal. Con huesos rígidos —rotación y
    traslación— sale igual que la de entrada, y por eso el defecto **G1** vivió
    once fases: todo lo que el banco animaba era rígido. En cuanto un nodo del
    glTF lleva escala, la matriz del vértice gira la normal a otro sitio.

    Un hueso singular (escala 0 en un eje: un miembro colapsado, que es un dato
    que llega) no tiene inversa. Ahí se devuelve la parte lineal tal cual y se
    **avisa**, que es lo que el docstring del módulo lleva prometiendo desde que
    `_log` se creó: la alternativa era un `LinAlgError` en mitad del frame.
    """
    m = np.asarray(matrices, dtype=np.float32)
    if m.ndim != 3 or m.shape[1:] != (4, 4):
        raise ValueError(f"matrices {m.shape}, se esperaba (j, 4, 4)")
    out = np.zeros_like(m)
    out[:, 3, 3] = 1.0
    lineal = m[:, :3, :3].astype(np.float64)
    det = np.linalg.det(lineal)
    bueno = np.abs(det) > 1e-12
    if not bueno.all():
        malos = np.flatnonzero(~bueno).tolist()
        _log.warning(
            "huesos con matriz singular (det≈0), sus normales se dejan sin corregir: %s", malos
        )
        out[~bueno, :3, :3] = m[~bueno, :3, :3]
    if bueno.any():
        # `inv(L).T` en fila-mayor, que es el convenio del motor: el vértice va
        # como fila (`p @ M`), así que la normal va con `n @ inv(M)ᵀ`.
        out[bueno, :3, :3] = np.linalg.inv(lineal[bueno]).transpose(0, 2, 1).astype(np.float32)
    return out


def skin_cpu(
    bind_pose: np.ndarray,
    bones: np.ndarray,
    weights: np.ndarray,
    matrices: np.ndarray,
) -> np.ndarray:
    """La referencia de C14: el mismo skinning, en CPU y vectorizado.

    Vive en el motor y no en el test por la misma razón que `analytic_fall` y
    que `raycast_brute_force`: un oráculo que solo existe dentro de su propio
    test es un oráculo que nadie puede contradecir.

    Los pesos llegan **ya normalizados**, igual que a la GPU. Normalizar aquí y
    no allí —o al revés— haría que la comparación midiera la normalización en
    vez del skinning.
    """
    v = np.asarray(bind_pose, dtype=np.float32)
    if v.ndim != 2 or v.shape[1] != VERTEX_FLOATS:
        raise ValueError(f"bind_pose {v.shape}, se esperaba (v, {VERTEX_FLOATS})")
    output = v.copy()
    pos = np.concatenate([v[:, :3], np.ones((len(v), 1), dtype=np.float32)], axis=1)
    nor = np.concatenate([v[:, 3:6], np.zeros((len(v), 1), dtype=np.float32)], axis=1)
    acc_p = np.zeros((len(v), 4), dtype=np.float32)
    acc_n = np.zeros((len(v), 4), dtype=np.float32)
    # **G1.** El oráculo usaba la matriz del vértice también para la normal, o
    # sea el mismo error que la GPU, así que la puerta de 1e-4 de C14 la pasaban
    # dos resultados igualmente falsos con `max|diff| = 2,98e-8` entre ellos. Un
    # oráculo que comparte el error de lo que juzga no es un oráculo.
    normales = normal_matrices(matrices)
    for k in range(INFLUENCES):
        w = weights[:, k : k + 1]
        m = matrices[bones[:, k]]  # (v,4,4)
        # `p @ m` con p como vector FILA, igual que el WGSL: el motor trabaja
        # en fila-mayor. Con `m @ p` saldría la traspuesta, que también es una
        # transformación y coloca los vértices en otro sitio plausible.
        acc_p += w * np.einsum("vi,vij->vj", pos, m)
        acc_n += w * np.einsum("vi,vij->vj", nor, normales[bones[:, k]])
    output[:, :3] = acc_p[:, :3]
    norm = np.linalg.norm(acc_n[:, :3], axis=1, keepdims=True)
    output[:, 3:6] = np.divide(
        acc_n[:, :3], norm, out=np.zeros_like(acc_n[:, :3]), where=norm > 1e-8
    )
    return output


class SkinningCompute:
    """Deforma una malla en GPU. Un dispatch por frame, sin readback.

    El buffer de salida tiene el layout de vértice del motor, así que se enlaza
    tal cual como buffer de vértices: el skinning no cambia lo que el pipeline
    de escena sabe dibujar.
    """

    __slots__ = (
        "_bind",
        "_bind_pose",
        "_gfx",
        "_huesos",
        "_info",
        "_layout",
        "_matrices",
        "_matrices_normal",
        "_pesos",
        "_pipeline",
        "_vertices",
        "output",
    )

    def __init__(self, gfx, bind_pose: np.ndarray, skin, n_joints: int) -> None:
        """`piel` es el `SkinnedMesh` del importador. Los pesos se normalizan."""
        v = np.ascontiguousarray(bind_pose, dtype=np.float32)
        if v.ndim != 2 or v.shape[1] != VERTEX_FLOATS:
            raise ValueError(f"bind_pose {v.shape}, se esperaba (v, {VERTEX_FLOATS})")
        if len(skin.joints) != len(v):
            raise ValueError(f"{len(skin.joints)} pesos para {len(v)} vértices")
        if int(skin.joints.max(initial=0)) >= n_joints:
            raise ValueError(
                f"la malla referencia el hueso {int(skin.joints.max())} y el "
                f"esqueleto tiene {n_joints}: no son del mismo asset"
            )
        self._gfx = gfx
        self._vertices = len(v)
        self.output = None

        # `vec4u` en WGSL exige u32; los JOINTS_0 vienen en u16 desde glTF.
        bones = np.ascontiguousarray(skin.joints, dtype=np.uint32)
        weights = np.ascontiguousarray(normalize_weights(skin.weights), dtype=np.float32)

        self._bind_pose = gfx.create_buffer(
            size=v.nbytes, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="skin-bind"
        )
        gfx.write_buffer(self._bind_pose, v)
        self._huesos = gfx.create_buffer(
            size=bones.nbytes, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="skin-h"
        )
        gfx.write_buffer(self._huesos, bones)
        self._pesos = gfx.create_buffer(
            size=weights.nbytes, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="skin-w"
        )
        gfx.write_buffer(self._pesos, weights)
        self._matrices = gfx.create_buffer(
            size=n_joints * 64, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="skin-m"
        )
        self._matrices_normal = gfx.create_buffer(
            size=n_joints * 64, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="skin-mn"
        )
        self.output = gfx.create_buffer(
            size=v.nbytes,
            # VERTEX para dibujarla, COPY_SRC para que C14 pueda leerla: sin lo
            # segundo, «los vértices que devuelve la GPU» no los devuelve nadie.
            usage=BufferUsage.STORAGE | BufferUsage.VERTEX | BufferUsage.COPY_SRC,
            label="skin-salida",
        )
        self._info = gfx.create_buffer(
            size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="skin-info"
        )
        gfx.write_buffer(self._info, np.array([self._vertices, 0, 0, 0], dtype=np.uint32))

        ro = BindingType.STORAGE_BUFFER_RO
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=ro, visibility=ShaderStage.COMPUTE),
                Binding(slot=1, type=ro, visibility=ShaderStage.COMPUTE),
                Binding(slot=2, type=ro, visibility=ShaderStage.COMPUTE),
                Binding(slot=3, type=ro, visibility=ShaderStage.COMPUTE),
                Binding(slot=4, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
                Binding(slot=5, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.COMPUTE),
                Binding(slot=6, type=ro, visibility=ShaderStage.COMPUTE),
            )
        )
        self._bind = gfx.create_bind_group(
            self._layout,
            (
                self._bind_pose,
                self._huesos,
                self._pesos,
                self._matrices,
                self.output,
                self._info,
                self._matrices_normal,
            ),
            label="skin",
        )
        self._pipeline = gfx.create_compute_pipeline(
            ComputePipelineDesc(shader_wgsl=_wgsl(), bind_layouts=(self._layout,), label="skin")
        )

    @property
    def vertices(self) -> int:
        return self._vertices

    def set_pose(self, matrices: np.ndarray) -> int:
        """Sube las matrices de piel del frame. Devuelve bytes escritos.

        Sube **dos** juegos: el de los vértices y su inversa traspuesta para las
        normales (**G1**). El segundo cuesta `j` inversas 3×3 por frame, que con
        los esqueletos que este motor mueve son microsegundos, y evita invertir
        una matriz por influencia y por vértice dentro del shader.
        """
        m = np.ascontiguousarray(matrices, dtype=np.float32)
        if m.ndim != 3 or m.shape[1:] != (4, 4):
            raise ValueError(f"matrices {m.shape}, se esperaba (j, 4, 4)")
        self._gfx.write_buffer(self._matrices, m)
        n = np.ascontiguousarray(normal_matrices(m), dtype=np.float32)
        self._gfx.write_buffer(self._matrices_normal, n)
        return int(m.nbytes + n.nbytes)

    def dispatch(self, compute_pass) -> None:
        compute_pass.set_pipeline(self._pipeline)
        compute_pass.set_bind_group(0, self._bind)
        # División con TECHO: hacia abajo deja los últimos vértices con la pose
        # de reposo mientras el resto se deforma, que se ve como una malla rota
        # por un borde y no como un error de dispatch.
        compute_pass.dispatch(math.ceil(self._vertices / WORKGROUP))

    def read(self) -> np.ndarray:
        """**Solo para tests y bancos.** Readback bloqueante del resultado."""
        crudo = self._gfx.read_buffer(self.output, size=self._vertices * VERTEX_FLOATS * 4)
        return np.frombuffer(crudo, dtype=np.float32).reshape(self._vertices, VERTEX_FLOATS)


class SkinningFeature:
    """`SkinningCompute` como feature: despacha en `extract`, no dibuja.

    Existe para que el slice pueda tener skinning sin que el juego se acuerde
    de llamar al compute en el sitio correcto del frame. No hereda de
    `RenderFeature` porque no dibuja nada: su salida la consume el pipeline de
    escena, que ya es otra feature.
    """

    from engine.render.passes import RenderStage as _Etapa

    #: SCENE y no PRE_SCENE, aunque el trabajo ocurra antes de dibujar nada.
    #: La etapa dice **dónde se llama a `render`**, y esta feature no dibuja: su
    #: compute se abre en `extract`, que el Engine ejecuta para TODAS las
    #: features antes de empezar cualquier pase de render. Declararla PRE_SCENE
    #: obligaría a darle un destino propio que no necesita, y el arranque lo
    #: dice con claridad: «declara etapa PRE_SCENE y no declara destino propio».
    stage = _Etapa.SCENE
    pass_label = "skin"

    __slots__ = ("_matrices", "skin")

    def __init__(self, skin: SkinningCompute, matrices: np.ndarray) -> None:
        self.skin = skin
        self._matrices = np.ascontiguousarray(matrices, dtype=np.float32)

    def set_pose(self, matrices: np.ndarray) -> None:
        self._matrices = np.ascontiguousarray(matrices, dtype=np.float32)

    def build(self, world, destination) -> None:
        return None

    def own_destination(self, width: int, height: int):
        return None

    def pass_target(self, frame):
        # Ningún pase de RENDER propio: el trabajo es un compute que se abre en
        # `extract`. Devolver un pase vacío haría que el Engine lo contase como
        # dibujo y `draws = 0` se leería como «la etapa no hizo nada».
        return None

    def extract(self, frame) -> int:
        escritos = self.skin.set_pose(self._matrices)
        cp = frame.compute_pass(label="skin")
        self.skin.dispatch(cp)
        cp.end()
        return escritos

    def render(self, render_pass) -> None:
        return None

    def render_in(self, render_pass, stage) -> None:
        return None

    def resize(self, width: int, height: int) -> None:
        return None

    def close(self) -> None:
        return None


__all__ = ["WORKGROUP", "SkinningCompute", "SkinningFeature", "normal_matrices", "skin_cpu"]
