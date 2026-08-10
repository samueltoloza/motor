"""Clustering de luces — Forward+ (L2, subsistema 37 de la Fase 12).

## El problema, con el número que lo define

Hasta esta fase el fragment shader iteraba **todas** las luces activas para
**cada** píxel. El panel de diseño midió esa curva sobre la iGPU de referencia,
con un solo téxel y el bucle entero:

| luces | tiempo |
|---|---|
| 16 | 4,25 ms |
| 16.384 | 46,7 ms |
| 65.536 | 76,0 ms |

Y midió también lo que **no** era el problema: el buffer de luces es *storage* y
el dispositivo admite 2.147.483.647 B, así que 65.536 luces **compilan y
ejecutan** dando el resultado correcto. El límite de 16 que el motor tenía era
arbitrario y no salía de ningún sitio.

O sea: **el clustering no compra capacidad, compra el bucle.**

## Qué hace

Divide el frustum en una rejilla de **clústeres** —tiles en pantalla × cortes en
profundidad— y, una vez por frame en un compute, apunta qué luces tocan cada
clúster. El fragment mira solo la lista de su clúster.

```
        pantalla                         profundidad (vista lateral)
   ┌────┬────┬────┬────┐            cerca ├─┬──┬────┬───────┤ lejos
   │    │    │    │    │                  │ │  │    │       │
   ├────┼────┼────┼────┤            los cortes son LOGARÍTMICOS: un
   │    │ ●  │ ●  │    │            reparto lineal deja casi todo el
   ├────┼────┼────┼────┤            mundo en el último corte, que es
   │    │    │    │    │            donde más geometría suele haber
   └────┴────┴────┴────┘
    cada celda × cada corte = un clúster con su lista de luces
```

## Tres decisiones, con su porqué

**1. El tramo de cada clúster es FIJO, y eso cuesta memoria a cambio de no
necesitar atómicos.** El clúster `c` escribe en `[c·K, c·K+K)`, así que no hay
reserva dinámica, ni prefijo, ni un segundo pase. El precio está medido y se
publica: con `K = 16` y 1280×720 son **3,5 MB**; con `K = 64` serían 14,1 MB,
que es la razón de que el valor por omisión sea 16 y no 64.

La alternativa —reservar con un `atomicAdd` global— comprime eso a lo que de
verdad se usa, y es lo que hay que hacer **si el banco enseña que el desperdicio
importa**. No se hace ahora porque añade un contador compartido y un segundo
camino de fallo (agotar el pool global en vez de un tramo) para resolver un
problema que todavía no está medido.

**2. El corte en profundidad es logarítmico.** Con reparto lineal, un frustum de
0,1 a 1.000 mete el 99,99 % del mundo en el último corte y el clustering deja de
recortar nada. Es el fallo clásico y no da error: solo deja de comprar.

**3. Una luz que desborda su clúster se DESCARTA y se cuenta.** No se agranda el
buffer a mitad de frame ni se ignora en silencio: `overflow` es un contador
publicado. Una luz que desaparece sin avisar es un fotograma más oscuro que
nadie relaciona con la luz número 65 de ese tile.
"""

import math
from dataclasses import dataclass

from engine.light.lights import VEC4_PER_LIGHT, LightKind

#: Lado del tile en píxeles. 16×16 es el tamaño que la literatura fija y que la
#: iGPU de referencia agradece: con 8×8 hay 4× más clústeres que llenar y el
#: compute pasa a dominar; con 32×32 cada tile abarca demasiado y el recorte se
#: afloja. **No está medido en esta máquina todavía** y el banco de C4 lo barre.
TILE = 16

#: Cortes en profundidad. 16 es el punto donde el reparto logarítmico deja
#: clústeres de proporciones parecidas en un frustum típico de juego.
DEPTH_SLICES = 16

#: Techo de luces por clúster. Lo que no cabe se descarta **y se cuenta**.
#:
#: 16 y no 64: el tramo es fijo, así que este número multiplica la memoria del
#: array de índices. A 1280×720 son 3,5 MB con 16 y 14,1 MB con 64, y una escena
#: en la que 16 luces se solapan sobre el mismo tile de 16×16 píxeles es una
#: escena que ya tiene otro problema. El contador `overflow` es lo que convierte
#: esa apuesta en algo comprobable en vez de una suposición.
MAX_LIGHTS_PER_CLUSTER = 16


@dataclass(slots=True, frozen=True)
class ClusterGrid:
    """La forma de la rejilla para una resolución. **Es dato, no recurso.**

    Vive en L2 y no toca la RHI: quien crea los buffers es la feature de L3, con
    la misma división de trabajo que ya tiene `LightSet`.
    """

    width: int
    height: int
    tile: int = TILE
    depth_slices: int = DEPTH_SLICES
    #: Luces por clúster. Es el ancho del tramo fijo de cada uno.
    max_per_cluster: int = MAX_LIGHTS_PER_CLUSTER
    #: El frustum que se divide. Van AQUÍ y no en la llamada por frame porque la
    #: rejilla no significa nada sin ellos: los mismos tiles sobre otro frustum
    #: son otros clústeres, y pasarlos por separado deja abierta la posibilidad
    #: de agrupar con un frustum y muestrear con otro — que no lanza y apaga
    #: luces por zonas.
    near: float = 0.1
    far: float = 1000.0
    #: tan(fov/2) horizontal y vertical. `ClusterGrid.from_perspective` los
    #: deriva de un fov y un aspecto, que es como los tiene el llamante.
    tan_x: float = 1.0
    tan_y: float = 1.0

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError(f"rejilla de clústeres sobre {self.width}x{self.height}")
        if self.tile < 1:
            raise ValueError(f"tile={self.tile}: el lado de un tile es al menos 1 píxel")
        if self.depth_slices < 1:
            raise ValueError(f"depth_slices={self.depth_slices}: al menos un corte")
        if self.max_per_cluster < 1:
            raise ValueError(f"max_per_cluster={self.max_per_cluster}: al menos una luz")
        if not 0.0 < self.near < self.far:
            raise ValueError(f"frustum near={self.near} far={self.far}: 0 < near < far")

    @property
    def tiles_x(self) -> int:
        # Techo, no suelo: con división hacia abajo la franja derecha de la
        # pantalla se queda sin clúster y sus píxeles leen el del vecino. No
        # lanza — ilumina mal justo en el borde, que es donde nadie mira.
        return (self.width + self.tile - 1) // self.tile

    @property
    def tiles_y(self) -> int:
        return (self.height + self.tile - 1) // self.tile

    @property
    def count(self) -> int:
        return self.tiles_x * self.tiles_y * self.depth_slices

    @property
    def index_capacity(self) -> int:
        """Entradas del array global de índices. `count × max_per_cluster`."""
        return self.count * self.max_per_cluster

    @property
    def index_bytes(self) -> int:
        """Lo que ocupa el array de índices. **Se publica**: es el precio del
        tramo fijo, y lo que decidirá si hay que pasar a reserva atómica."""
        return self.index_capacity * 4

    @classmethod
    def from_perspective(
        cls, *, width: int, height: int, fov_y: float, near: float, far: float, **kw
    ) -> ClusterGrid:
        """La rejilla de una cámara en perspectiva. `fov_y` en RADIANES.

        Existe para que el llamante no tenga que acordarse de que lo que el
        compute necesita es `tan(fov/2)` y no el fov: es la clase de conversión
        que se hace mal una vez y se diagnostica como «las luces se apagan por
        zonas de la pantalla».
        """
        tan_y = math.tan(fov_y * 0.5)
        return cls(
            width=width,
            height=height,
            near=near,
            far=far,
            tan_x=tan_y * (width / height),
            tan_y=tan_y,
            **kw,
        )

    def slice_of_depth(self, view_z: float, near: float, far: float) -> int:
        """En qué corte cae una profundidad de vista. **El oráculo del reparto.**

        Vive aquí en Python, y no solo en el WGSL, porque es la fórmula que el
        banco necesita para comprobar que el shader reparte bien sin volver a
        escribirla — que es como se esconde un error de reparto.
        """
        z = max(float(view_z), near)
        k = math.log(z / near) / math.log(far / near) * self.depth_slices
        return int(min(max(k, 0.0), self.depth_slices - 1))


def wgsl_clusters(*, group: int = 0, binding_offsets: int, binding_list: int) -> str:
    """El WGSL que **sustituye la indirección directa** de `engine.light`.

    **WGSL no admite redefinir una función**, así que esto no «sobrescribe» la
    indirección trivial: la sustituye. El llamante emite una de las dos —
    `wgsl_lighting(indirection=False)` más esto, o `wgsl_lighting()` a secas— y
    el resto del shader es idéntico en los dos casos.

    Esa identidad es lo que hace falsable al criterio C3: «el mismo píxel con 16
    luces» no compara dos implementaciones que deberían coincidir, compara **una
    sola implementación con la indirección puesta y quitada**.

    Va ANTES de `wgsl_lighting` en la concatenación, porque `lighting_direct`
    la llama y WGSL exige declarar antes de usar.
    """
    return f"""
// --- engine.light.clusters (generado por wgsl_clusters) ---
// offsets[c] = (offset en el array de índices, cuántas luces, 0, 0)
@group({group}) @binding({binding_offsets}) var<storage, read> cluster_offsets: array<vec2u>;
@group({group}) @binding({binding_list}) var<storage, read> cluster_indices: array<u32>;

struct ClusterParams {{
    // (tiles_x, tiles_y, cortes, lado del tile en píxeles)
    shape: vec4u,
    // (near, far, log(far/near), 0)
    depth: vec4f,
}}
@group({group}) @binding({binding_list + 1}) var<uniform> cluster_params: ClusterParams;

fn cluster_of(frag: vec4f) -> u32 {{
    let tile = cluster_params.shape.w;
    let tx = min(u32(frag.x) / tile, cluster_params.shape.x - 1u);
    let ty = min(u32(frag.y) / tile, cluster_params.shape.y - 1u);
    // **`frag.w` es 1/w_clip, no w.** En el fragment, `@builtin(position)` llega
    // ya dividido por w, y su componente w es el RECÍPROCO — no la profundidad
    // de vista. Tomarlo como profundidad manda casi todos los píxeles al primer
    // corte y el fragmento acaba iluminado por las luces de otro sitio.
    //
    // El banco lo midió antes de que llegara a ninguna imagen: mismo número de
    // píxeles no negros (13.842 en los dos caminos) y media de 85,4 contra
    // 64,8. O sea, la escena se veía **entera y más oscura**, que es
    // exactamente el modo de fallo que no se diagnostica mirando.
    let near = cluster_params.depth.x;
    let z = max(1.0 / frag.w, near);
    let k = log(z / near) / cluster_params.depth.z * f32(cluster_params.shape.z);
    let tz = min(u32(max(k, 0.0)), cluster_params.shape.z - 1u);
    return (tz * cluster_params.shape.y + ty) * cluster_params.shape.x + tx;
}}

fn visible_light_count(frag: vec4f) -> u32 {{
    return cluster_offsets[cluster_of(frag)].y;
}}

fn visible_light_index(frag: vec4f, k: u32) -> u32 {{
    return cluster_indices[cluster_offsets[cluster_of(frag)].x + k];
}}
"""


def wgsl_cluster_build(*, workgroup: int = 64) -> str:
    """El compute que llena la rejilla. **Una vez por frame, no por píxel.**

    Un hilo por clúster. Cada uno reconstruye su propia caja en espacio de vista
    y prueba las luces contra ella.

    ## Por qué la prueba es esfera-contra-caja y no al revés

    Probar «¿el centro de la luz cae en el clúster?» es lo intuitivo y está mal:
    una luz de radio 20 que esté *fuera* del clúster lo ilumina igual. La prueba
    correcta es la **distancia de la esfera a la caja**, que es exactamente
    `‖max(0, min − c, c − max)‖ ≤ r`. Con la prueba ingenua, las luces se
    apagarían en los tiles vecinos al suyo — un artefacto en rejilla, visible y
    muy difícil de atribuir.

    ## Y por qué una luz sin `range` va a todos los clústeres

    `range = 0` significa «sin corte»: la ley `1/d²` no se anula nunca. Meterla
    en un radio inventado sería falsear el criterio C10 de la Fase 10, que se
    mide precisamente con `range = 0`. Las direccionales, por lo mismo, entran en
    todos: no tienen posición.
    """
    return f"""
// --- engine.light.clusters (compute, generado por wgsl_cluster_build) ---
struct BuildParams {{
    shape: vec4u,        // (tiles_x, tiles_y, cortes, luces por clúster)
    depth: vec4f,        // (near, far, log(far/near), 0)
    // Reconstrucción del rayo de un tile: tan(fov/2)·aspect y tan(fov/2).
    frustum: vec4f,      // (tan_x, tan_y, tile en píxeles, 0)
    viewport: vec4f,     // (ancho, alto, luces activas, 0)
}}

@group(0) @binding(0) var<storage, read> lights: array<vec4f>;
@group(0) @binding(1) var<storage, read_write> cluster_offsets: array<vec2u>;
@group(0) @binding(2) var<storage, read_write> cluster_indices: array<u32>;
@group(0) @binding(3) var<uniform> params: BuildParams;
@group(0) @binding(4) var<storage, read_write> stats: array<atomic<u32>>;
@group(0) @binding(5) var<uniform> view: mat4x4f;

const KIND_DIRECTIONAL: f32 = {float(LightKind.DIRECTIONAL)};

/// Caja del clúster en espacio de VISTA. Es lo que se prueba contra las luces.
fn cluster_bounds(cx: u32, cy: u32, cz: u32) -> array<vec3f, 2> {{
    let tile = params.frustum.z;
    let inv_w = 1.0 / params.viewport.x;
    let inv_h = 1.0 / params.viewport.y;
    // Bordes del tile en coordenadas normalizadas [-1, 1].
    let x0 = (f32(cx) * tile * inv_w) * 2.0 - 1.0;
    let x1 = (f32(cx + 1u) * tile * inv_w) * 2.0 - 1.0;
    // La Y de pantalla crece hacia abajo y la de vista hacia arriba.
    let y1 = 1.0 - (f32(cy) * tile * inv_h) * 2.0;
    let y0 = 1.0 - (f32(cy + 1u) * tile * inv_h) * 2.0;

    let near = params.depth.x;
    let z0 = near * exp(params.depth.z * f32(cz) / f32(params.shape.z));
    let z1 = near * exp(params.depth.z * f32(cz + 1u) / f32(params.shape.z));

    // Las cuatro esquinas del tile a las dos profundidades. Se toman los dos
    // extremos porque el tile se ENSANCHA con la distancia: quedarse con el
    // plano cercano deja fuera media caja.
    let ax = vec2f(x0, x1) * params.frustum.x;
    let ay = vec2f(y0, y1) * params.frustum.y;
    let lo = vec3f(min(ax.x * z0, ax.x * z1), min(ay.x * z0, ay.x * z1), z0);
    let hi = vec3f(max(ax.y * z0, ax.y * z1), max(ay.y * z0, ay.y * z1), z1);
    return array<vec3f, 2>(lo, hi);
}}

@compute @workgroup_size({workgroup})
fn cs(@builtin(global_invocation_id) gid: vec3u) {{
    let c = gid.x;
    let total = params.shape.x * params.shape.y * params.shape.z;
    if (c >= total) {{ return; }}

    let cx = c % params.shape.x;
    let cy = (c / params.shape.x) % params.shape.y;
    let cz = c / (params.shape.x * params.shape.y);
    let caja = cluster_bounds(cx, cy, cz);

    let por_cluster = params.shape.w;
    let base = c * por_cluster;
    var escritas: u32 = 0u;
    let activas = u32(params.viewport.z);

    for (var i: u32 = 0u; i < activas; i = i + 1u) {{
        let v0 = lights[(i + 1u) * {VEC4_PER_LIGHT}u];
        let v1 = lights[(i + 1u) * {VEC4_PER_LIGHT}u + 1u];
        var toca = true;
        // Direccional o sin corte declarado: alcanza a todo el frustum. No se
        // le inventa un radio, porque `range = 0` es «la ley 1/d² sin corte» y
        // acotarla aquí falsearía el criterio C10.
        if (v0.w != KIND_DIRECTIONAL && v1.w > 0.0) {{
            let pv = (view * vec4f(v0.xyz, 1.0)).xyz;
            // La cámara de este motor mira hacia **−Z** (convenio de
            // `camera.look_to`), así que lo que está delante tiene z NEGATIVA en
            // espacio de vista. La caja del clúster se construye con
            // profundidad positiva —near..far— porque es lo que `frag.w` da en
            // el fragment, así que aquí se niega la z para que los dos estén en
            // el mismo espacio. Sin esta línea la luz cae siempre detrás de
            // todos los clústeres y **no ilumina nada**, que es exactamente lo
            // que midió el banco: 0 de 384 clústeres.
            let p = vec3f(pv.x, pv.y, -pv.z);
            // Distancia de la esfera a la caja. Probar si el CENTRO cae dentro
            // apagaría la luz en los tiles vecinos: artefacto en rejilla.
            let d = max(vec3f(0.0), max(caja[0] - p, p - caja[1]));
            toca = dot(d, d) <= v1.w * v1.w;
        }}
        if (toca) {{
            if (escritas < por_cluster) {{
                cluster_indices[base + escritas] = i;
                escritas = escritas + 1u;
            }} else {{
                // Se DESCARTA y se cuenta. Una luz que desaparece en silencio es
                // un fotograma más oscuro que nadie relaciona con este tile.
                atomicAdd(&stats[0], 1u);
            }}
        }}
    }}
    cluster_offsets[c] = vec2u(base, escritas);
    atomicAdd(&stats[1], escritas);
}}
"""


__all__ = [
    "DEPTH_SLICES",
    "MAX_LIGHTS_PER_CLUSTER",
    "TILE",
    "ClusterGrid",
    "wgsl_cluster_build",
    "wgsl_clusters",
]
