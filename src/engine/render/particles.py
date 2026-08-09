"""Partículas que viven en la GPU y no vuelven (subsistema 24, criterio C15).

100.000 partículas con emisión, integración y dibujo **indirecto**, y **cero
bytes de readback por frame**. Ese último número es el criterio entero, y no es
purismo: el proyecto midió en la Fase 10 que encadenar lecturas bloqueantes
dentro del bucle de frame vacía el anillo de audio (18 de 296 bloques perdidos).
Un sistema de partículas que pregunte a la GPU «¿cuántas quedan vivas?» hace
exactamente eso, una vez por frame, para siempre.

## Cómo se evita preguntar

El recuento de alive **nunca sale de la GPU**. Cada frame:

```
compute «reiniciar»  (1 hilo)   → pone a cero el contador de instancias
compute «simular»    (N hilos)  → integra, mata, y las vivas se apuntan
                                  en la lista de dibujo con un atomicAdd
                                  sobre ESE MISMO contador
render  «dibujar»               → draw_indirect lee el contador como
                                  `instance_count`
```

El contador vive en el buffer de argumentos indirectos. La CPU lo escribe cero
veces y lo lee cero veces; lo único que sube por frame son 48 B de uniformes
—`dt`, cuántas to_emit, la cámara— que es tráfico CPU→GPU y no readback.

Los dos dispatches van en el mismo pase y en ese order **a propósito**: WebGPU
garantiza que un dispatch termina antes de que empiece el siguiente dentro de un
pase, y eso es lo que hace que el reinicio no compita con el `atomicAdd`. Con un
solo dispatch que reiniciara «desde el hilo 0» habría carrera, y una carrera
aquí no revienta: pierde partículas de forma intermitente.

## La emisión no usa lista de libres

Se emite con un **cursor circular** sobre el pozo: la partícula `cursor+i` se
revive tenga la vida que tenga. Es una decisión con coste declarado — emitir por
encima de la capacidad **pisa partículas alive** en vez de fallar — y se toma
así porque una lista de libres en GPU necesita un `atomicSub` con guarda de
vaciado, y esa guarda es un punto de fallo que solo se ejerce bajo saturación,
que es justo cuando nadie está mirando. El cursor no tiene estados: siempre
funciona igual, y su modo de fallo (partículas cortadas) es **visible**.

## Qué NO hace, dicho aquí y no en una nota al pie

- **No hay ordenación por depth.** Las partículas se dibujan en el orden
  en que el `atomicAdd` las apuntó, que no es determinista entre frames. Con
  mezcla aditiva eso da igual —la suma es conmutativa— y con mezcla alfa daría
  artefactos. Por eso el material por omisión es **aditivo**, y una partícula
  con alfa es trabajo de otra fase, no un parámetro que alguien pueda poner sin
  enterarse.
- **No hay colisión ni fuerzas por partícula**: gravedad constante y nada más.
- **El pozo es fijo.** Crecerlo es recrear los buffers, y eso no se hace por
  frame.
"""

import math

import numpy as np

from engine.core.log import get_logger
from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.render.passes import RenderDestination
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BlendMode,
    BufferUsage,
    ComputePipelineDesc,
    DepthState,
    Frame,
    PipelineDesc,
    RenderPass,
    ShaderStage,
)

_log = get_logger("render.particles")

#: Hilos por grupo del kernel de simulación. 64 es el tamaño que el subsistema 1
#: ya midió en esta máquina; cambiarlo aquí sin medir sería elegir un número.
WORKGROUP = 64

#: Bloque de `draw_indirect` **no indexado**: cuatro `u32`. El indexado son
#: cinco, y escribir uno donde se espera el otro no lanza — son bytes.
ARGS_BYTES = 16

#: Capacidad por omisión. Es la escala que fija C15.
CAPACITY = 100_000


def _wgsl_simulation() -> str:
    """Los dos kernels. Se generan para que `WORKGROUP` exista una sola vez.

    Escrito a mano en dos sitios, el día que alguien cambie el tamaño de grupo
    en Python y no en el WGSL, el dispatch lanza menos hilos de los que el
    shader asume y las últimas partículas dejan de simularse — sin error.
    """
    return f"""
struct Args {{
    vertex_count: u32,
    instance_count: atomic<u32>,
    first_vertex: u32,
    first_instance: u32,
}}

struct Sim {{
    dt: f32,
    gravity: f32,
    a_emitir: u32,
    cursor: u32,
    origin: vec4f,
    initial_life: f32,
    velocidad: f32,
    capacity: u32,
    seed: u32,
}}

@group(0) @binding(0) var<storage, read_write> args: Args;
@group(0) @binding(1) var<storage, read_write> pos: array<vec4f>;
@group(0) @binding(2) var<storage, read_write> vel: array<vec4f>;
@group(0) @binding(3) var<storage, read_write> alive: array<u32>;
@group(0) @binding(4) var<uniform> sim: Sim;

// Hash entero. No es un generador de calidad y no hace falta que lo sea: lo
// que se le pide es que dos partículas emitidas en el mismo frame salgan en
// direcciones distintas, no que pase pruebas estadísticas.
fn hash(x0: u32) -> u32 {{
    var x = x0;
    x = x ^ (x >> 16u);
    x = x * 0x7feb352du;
    x = x ^ (x >> 15u);
    x = x * 0x846ca68bu;
    return x ^ (x >> 16u);
}}

fn aleatorio(s: u32) -> f32 {{
    return f32(hash(s) & 0xffffffu) / 16777215.0;
}}

@compute @workgroup_size(1)
fn reiniciar() {{
    // El contador a cero ANTES de que nadie sume. Va en su propio dispatch
    // porque WebGPU ordena los dispatches de un pase, y hacerlo «desde el hilo
    // 0» del kernel grande seria una carrera: no revienta, pierde particulas.
    atomicStore(&args.instance_count, 0u);
    args.vertex_count = 6u;
    args.first_vertex = 0u;
    args.first_instance = 0u;
}}

@compute @workgroup_size({WORKGROUP})
fn simulate(@builtin(global_invocation_id) gid: vec3u) {{
    let i = gid.x;
    if (i >= sim.capacity) {{ return; }}

    var p = pos[i];
    var v = vel[i];

    // ¿A esta le toca nacer? El cursor es circular sobre el pozo; la resta
    // modular evita la rama de «el rango da la vuelta».
    let from_cursor = (i + sim.capacity - sim.cursor) % sim.capacity;
    if (from_cursor < sim.a_emitir) {{
        let s = sim.seed + i * 747796405u;
        let theta = aleatorio(s) * 6.2831853;
        let alto = aleatorio(s + 1u) * 2.0 - 1.0;
        let r = sqrt(max(0.0, 1.0 - alto * alto));
        v = vec4f(
            cos(theta) * r * sim.velocidad,
            alto * sim.velocidad,
            sin(theta) * r * sim.velocidad,
            0.0
        );
        p = vec4f(sim.origin.xyz, sim.initial_life);
    }}

    if (p.w <= 0.0) {{ return; }}  // muerta y no le tocaba nacer

    // Verlet de velocidad, el MISMO integrador que engine.physics.motion: para
    // aceleracion constante es exacto, y tener dos integradores distintos en el
    // motor seria tener dos fisicas.
    let a = vec3f(0.0, sim.gravity, 0.0);
    p = vec4f(
        p.xyz + v.xyz * sim.dt + a * (0.5 * sim.dt * sim.dt),
        p.w - sim.dt
    );
    v = vec4f(v.xyz + a * sim.dt, v.w);
    pos[i] = p;
    vel[i] = v;

    if (p.w > 0.0) {{
        // Aqui es donde el recuento se decide SIN la CPU: el indice que
        // devuelve el atomicAdd es la ranura de esta particula en la lista de
        // dibujo, y el valor final del contador es `instance_count`.
        let slot = atomicAdd(&args.instance_count, 1u);
        alive[slot] = i;
    }}
}}
"""


def _wgsl_draw() -> str:
    """Quad billboard por partícula. Seis vértices, sin buffer de vértices.

    El quad se genera del `vertex_index` en vez de leerse de un buffer porque
    subir 100.000 quads de geometría idéntica sería 2,4 MiB por frame para
    dibujar lo mismo.
    """
    return """
struct Camera {
    view_proj: mat4x4f,
    eye: vec4f,
    derecha: vec4f,
    arriba: vec4f,
}
@group(0) @binding(0) var<uniform> cam: Camera;
@group(0) @binding(1) var<storage, read> pos: array<vec4f>;
@group(0) @binding(2) var<storage, read> alive: array<u32>;
@group(0) @binding(3) var<uniform> style: vec4f;  // tamaño, r, g, b

struct VSOut {
    @builtin(position) clip: vec4f,
    @location(0) uv: vec2f,
    @location(1) vida: f32,
}

@vertex
fn vs(@builtin(vertex_index) vi: u32, @builtin(instance_index) ii: u32) -> VSOut {
    var esquinas = array<vec2f, 6>(
        vec2f(-1.0, -1.0), vec2f(1.0, -1.0), vec2f(-1.0, 1.0),
        vec2f(-1.0, 1.0), vec2f(1.0, -1.0), vec2f(1.0, 1.0)
    );
    let e = esquinas[vi];
    let p = pos[alive[ii]];
    // Billboard con los ejes de la CAMARA, no con la matriz completa: rotar el
    // quad en espacio de mundo lo dejaria de canto cuando la camara mira desde
    // arriba, que es justo la vista con la que este motor mide todo lo demas.
    let mundo = p.xyz + (cam.derecha.xyz * e.x + cam.arriba.xyz * e.y) * style.x;
    var out: VSOut;
    out.clip = cam.view_proj * vec4f(mundo, 1.0);
    out.uv = e;
    out.vida = p.w;
    return out;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
    let d = dot(in.uv, in.uv);
    if (d > 1.0) { discard; }
    // Caida suave hacia el borde y con la vida. Sin esto, una particula es un
    // cuadrado duro y el sistema parece roto aunque este bien.
    let alfa = (1.0 - d) * clamp(in.vida, 0.0, 1.0);
    return vec4f(style.yzw * alfa, alfa);
}
"""


class ParticleFeature(RenderFeature):
    """Sistema de partículas GPU-driven. Etapa SCENE, mezcla aditiva.

    Publica `readback_bytes`, que es el estadístico de C15 y **tiene que valer
    cero**. Existe como contador y no como comentario porque el sabotaje del
    criterio es precisamente traerse el recuento: si algún día alguien lo hace,
    el número lo dice sin que nadie tenga que acordarse de mirar el código.
    """

    __slots__ = (
        "_args",
        "_bind_dibujo",
        "_bind_sim",
        "_camara",
        "_camara_ub",
        "_capacidad",
        "_estilo",
        "_estilo_ub",
        "_gfx",
        "_gotas",
        "_layout_dibujo",
        "_layout_sim",
        "_pipe_dibujo",
        "_pipe_reiniciar",
        "_pipe_simular",
        "_pos",
        "_readback_base",
        "_sim_ub",
        "_uniformes",
        "_vel",
        "_vivas",
        "cursor",
        "dt",
        "emission_per_second",
        "gravity",
        "initial_life",
        "initial_speed",
        "origin",
    )

    def __init__(
        self,
        gfx,
        *,
        capacity: int = CAPACITY,
        emission_per_second: float = 20_000.0,
        initial_life: float = 2.0,
        initial_speed: float = 4.0,
        gravity: float = -9.80665,
        origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
        size: float = 0.05,
        color: tuple[float, float, float] = (1.0, 0.6, 0.2),
    ) -> None:
        if capacity < WORKGROUP:
            raise ValueError(f"capacity={capacity}: al menos {WORKGROUP}")
        self._gfx = gfx
        self._capacidad = int(capacity)
        self.emission_per_second = float(emission_per_second)
        self.initial_life = float(initial_life)
        self.initial_speed = float(initial_speed)
        self.gravity = float(gravity)
        self.origin = origin
        self.cursor = 0
        #: Resto de emisión acumulado, en partículas. Sin él, `int(tasa · dt)`
        #: trunca **cada frame** y toda tasa por debajo de los fps emite CERO
        #: para siempre: medido, 30/s a 60 fps daba 0 partículas en 60 frames y
        #: 1.000/s perdía el 4 % del caudal. En float de Python, no float32: es
        #: una suma acumulada y perder dígitos aquí es reinventar el defecto.
        self._gotas = 0.0
        #: Paso de simulación del frame. Lo pone el juego antes de `step`.
        self.dt = 1.0 / 60.0
        #: Lo que el adaptador ya había leído antes de existir esta feature: el
        #: arranque del motor sí hace readbacks (cargar assets), y C15 prohíbe el
        #: readback **por frame**, no leer nunca. `readback_bytes` resta esto.
        self._readback_base = int(getattr(gfx, "readback_bytes", 0))
        self._estilo = np.array([size, color[0], color[1], color[2]], dtype=np.float32)
        # 12 floats: dt, gravedad, a_emitir(u32 vista como f32), cursor,
        # origin(4), vida, velocidad, capacidad, seed. Se arma como bytes
        # porque mezcla f32 y u32 en el mismo bloque.
        self._uniformes = np.zeros(12, dtype=np.uint32)
        self._camara = np.zeros(28, dtype=np.float32)
        self._args = None
        self._pos = None
        self._vel = None
        self._vivas = None
        self._sim_ub = None
        self._estilo_ub = None
        self._layout_sim = None
        self._layout_dibujo = None
        self._bind_sim = None
        self._bind_dibujo = None
        self._pipe_reiniciar = None
        self._pipe_simular = None
        self._pipe_dibujo = None

    @property
    def capacity(self) -> int:
        return self._capacidad

    def set_camera(self, view_proj: np.ndarray, eye, right, up) -> None:
        """La matriz y los tres vectores que el billboard necesita.

        `derecha` y `arriba` son los ejes de la cámara en mundo. Se pasan en vez
        de derivarse de la matriz porque invertir una `view_proj` por frame en
        el shader cuesta más que subir 32 B, y hacerlo en CPU obligaría a que
        esta feature supiese cómo la construyó quien la puso.
        """
        self._camara[:16] = np.asarray(view_proj, dtype=np.float32).reshape(16)
        self._camara[16:19] = np.asarray(eye, dtype=np.float32)[:3]
        self._camara[20:23] = np.asarray(right, dtype=np.float32)[:3]
        self._camara[24:27] = np.asarray(up, dtype=np.float32)[:3]

    def build(self, world: World, destination: RenderDestination) -> None:
        gfx = self._gfx
        n = self._capacidad
        self._args = gfx.create_buffer(
            size=ARGS_BYTES,
            # Los tres usos a la vez, y los tres hacen falta: INDIRECT para que
            # `draw_indirect` lo acepte, STORAGE para que el compute lo escriba,
            # COPY_DST para poder dejarlo en un estado conocido al construir.
            # Cuatro usos. COPY_SRC no es para el camino de frame —que no lee
            # nada— sino para que `alive_reading_gpu()` pueda existir: el
            # sabotaje de C15 tiene que ser *ejecutable* para ser verificable.
            usage=(
                BufferUsage.INDIRECT
                | BufferUsage.STORAGE
                | BufferUsage.COPY_DST
                | BufferUsage.COPY_SRC
            ),
            label="particulas-args",
        )
        gfx.write_buffer(self._args, np.array([6, 0, 0, 0], dtype=np.uint32))
        self._pos = gfx.create_buffer(
            size=n * 16,
            # COPY_SRC por lo mismo: el banco comprueba que la integración
            # ocurre mirando las posiciones, y sin poder leerlas «se simuló» y
            # «se emitió» son indistinguibles.
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST | BufferUsage.COPY_SRC,
            label="particulas-pos",
        )
        self._vel = gfx.create_buffer(
            size=n * 16, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="particulas-vel"
        )
        # Todas nacen MUERTAS (vida 0 en la w). Un pozo que naciera vivo pintaría
        # 100.000 partículas en el origen durante el primer frame, y eso se lee
        # como «el sistema explota al arrancar».
        gfx.write_buffer(self._pos, np.zeros((n, 4), dtype=np.float32))
        gfx.write_buffer(self._vel, np.zeros((n, 4), dtype=np.float32))
        self._vivas = gfx.create_buffer(
            size=n * 4, usage=BufferUsage.STORAGE, label="particulas-vivas"
        )
        self._sim_ub = gfx.create_buffer(
            size=48, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="particulas-sim"
        )
        self._estilo_ub = gfx.create_buffer(
            size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="particulas-estilo"
        )
        gfx.write_buffer(self._estilo_ub, self._estilo)
        self._layout_sim = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
                Binding(slot=1, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
                Binding(slot=2, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
                Binding(slot=3, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
                Binding(slot=4, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.COMPUTE),
            )
        )
        self._bind_sim = gfx.create_bind_group(
            self._layout_sim,
            (self._args, self._pos, self._vel, self._vivas, self._sim_ub),
            label="particulas-sim",
        )
        wgsl = _wgsl_simulation()
        self._pipe_reiniciar = gfx.create_compute_pipeline(
            ComputePipelineDesc(
                shader_wgsl=wgsl,
                bind_layouts=(self._layout_sim,),
                entry="reiniciar",
                label="particulas-reiniciar",
            )
        )
        self._pipe_simular = gfx.create_compute_pipeline(
            ComputePipelineDesc(
                shader_wgsl=wgsl,
                bind_layouts=(self._layout_sim,),
                entry="simulate",
                label="particulas-simular",
            )
        )
        self._layout_dibujo = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
                Binding(slot=1, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.VERTEX),
                Binding(slot=2, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.VERTEX),
                Binding(
                    slot=3,
                    type=BindingType.UNIFORM_BUFFER,
                    visibility=ShaderStage.VERTEX | ShaderStage.FRAGMENT,
                ),
            )
        )
        cam_ub = gfx.create_buffer(
            size=self._camara.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="particulas-cam",
        )
        self._bind_dibujo = gfx.create_bind_group(
            self._layout_dibujo,
            (cam_ub, self._pos, self._vivas, self._estilo_ub),
            label="particulas-dibujo",
        )
        self._camara_ub = cam_ub
        self._pipe_dibujo = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=_wgsl_draw(),
                vertex_layouts=(),
                bind_layouts=(self._layout_dibujo,),
                color_formats=destination.color_formats,
                # Profundidad SIN escritura: una partícula no debe ocluir a otra
                # —no están ordenadas— pero sí la debe ocluir la geometría
                # sólida. Escribir profundidad aquí haría que el resultado
                # dependiera del orden del `atomicAdd`, que cambia por frame.
                depth=DepthState(write=False) if destination.depth is not None else None,
                blend=BlendMode.ADDITIVE,
                label="particulas",
            )
        )

    def simulate(self, compute_pass, dt: float) -> None:
        """Los dos dispatches, en order. Lo llama quien orqueste el pase.

        No lo hace `extract` porque un pase de compute no es un pase de render y
        el contrato de `RenderFeature` solo abre el segundo. Quien componga la
        escena decide dónde va este compute — antes de la escena, siempre.
        """
        to_emit = self._prepare(dt)
        compute_pass.set_pipeline(self._pipe_reiniciar)
        compute_pass.set_bind_group(0, self._bind_sim)
        compute_pass.dispatch(1)
        compute_pass.set_pipeline(self._pipe_simular)
        compute_pass.set_bind_group(0, self._bind_sim)
        # División con TECHO. Hacia abajo deja el último trozo sin simular, que
        # es el sabotaje declarado del subsistema 1 y aquí se traduce en un
        # puñado de partículas congeladas en el aire.
        compute_pass.dispatch(math.ceil(self._capacidad / WORKGROUP))
        self.cursor = (self.cursor + to_emit) % self._capacidad

    def _prepare(self, dt: float) -> int:
        """Escribe el uniforme de simulación. Devuelve cuántas se emiten."""
        # **G3.** El resto se acumula, no se tira. `int(tasa · dt)` sin
        # acumulador trunca cada frame, y como el truncado es una función del
        # frame y no del tiempo, el error no se compensa nunca: toda tasa por
        # debajo de los fps emite CERO **para siempre**, y las de encima pierden
        # caudal. Medido leyendo el contador de la GPU tras 60 frames: 59/s → 0,
        # 30/s → 0, 100/s a 144 fps → 0, 1.000/s → 960 (4 % perdido). El banco no
        # lo veía porque usaba 600/s a 1/60, que da 10,0 exacto: el único
        # régimen en que el defecto es invisible.
        self._gotas += self.emission_per_second * dt
        entero = int(self._gotas)
        # El resto se descuenta SIEMPRE, también cuando el recorte por capacidad
        # se come la diferencia. Guardarse una deuda que no cabe la hace crecer
        # sin techo y luego revienta en un frame suelto.
        self._gotas -= entero
        to_emit = min(entero, self._capacidad)
        u = self._uniformes
        u[0:2] = np.array([dt, self.gravity], dtype=np.float32).view(np.uint32)
        u[2] = to_emit
        u[3] = self.cursor
        u[4:7] = np.asarray(self.origin, dtype=np.float32).view(np.uint32)
        u[7] = 0
        u[8:10] = np.array([self.initial_life, self.initial_speed], dtype=np.float32).view(
            np.uint32
        )
        u[10] = self._capacidad
        # La semilla avanza con el cursor y no con un reloj: dos corridas de la
        # misma escena tienen que dar las mismas partículas, o el motor deja de
        # ser reproducible por culpa de un adorno.
        u[11] = (self.cursor * 2654435761) & 0xFFFFFFFF
        self._gfx.write_buffer(self._sim_ub, u)
        return to_emit

    def extract(self, frame: Frame) -> int:
        """Sube la cámara **y corre la simulación**, en su propio pase.

        El compute vive aquí y no fuera porque `extract` es el único punto del
        contrato de `RenderFeature` con un frame abierto y **antes** de que
        empiece a dibujarse nada. Sacarlo a un paso manual obligaría a cada
        juego a acordarse de llamarlo en el orden correcto, y un frame que
        dibuja antes de simular no falla: dibuja el estado anterior.
        """
        self._gfx.write_buffer(self._camara_ub, self._camara)
        cp = frame.compute_pass(label="particulas-sim")
        self.simulate(cp, self.dt)
        cp.end()
        return int(self._camara.nbytes)

    def render(self, render_pass: RenderPass) -> None:
        """Un solo `draw_indirect`. La CPU no sabe cuántas partículas salen."""
        render_pass.set_pipeline(self._pipe_dibujo)
        render_pass.set_bind_group(0, self._bind_dibujo)
        render_pass.draw_indirect(self._args)

    @property
    def readback_bytes(self) -> int:
        """Bytes traídos de la GPU desde que existe esta feature. **El criterio.**

        Sale del contador de la RHI (**X2**) menos el que hubiera al construirse,
        para que mida lo de esta escena y no lo del arranque del motor —que sí
        lee, y con razón: C15 prohíbe el readback **por frame**, no cargar un
        asset—. Si el adaptador no lo publica —un doble de test—, vale 0.
        """
        return int(getattr(self._gfx, "readback_bytes", 0)) - self._readback_base

    def alive_reading_gpu(self) -> int:
        """**Solo para tests y bancos.** Lee el contador. NO llamar por frame.

        Existe porque C15 necesita comprobar que el sistema simula de verdad, y
        eso no se puede verificar sin mirar el número alguna vez. Se cuenta a
        propósito: si aparece en un camino de frame, el contador del criterio
        deja de valer cero y el sabotaje se delata solo.

        **X2.** Ya no se suma aquí: lo cuenta `read_buffer` en la RHI. Contarlo
        en este método era contar **llamadas a este método**, así que cualquier
        otro readback quedaba fuera del criterio — medido, un `read_buffer` de
        16 B metido en `extract` dejaba `readback_bytes = 0` con la suite en
        verde y un +86 % de coste. `readback_bytes` sigue publicándose aquí
        porque es donde C15 lo lee, pero ahora es una **vista del contador de la
        RHI** y no un apunte propio.
        """
        datos = self._gfx.read_buffer(self._args, size=ARGS_BYTES)
        return int(np.frombuffer(datos, dtype=np.uint32)[1])


__all__ = ["ARGS_BYTES", "CAPACITY", "WORKGROUP", "ParticleFeature"]
