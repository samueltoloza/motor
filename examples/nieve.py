"""Nevada: partículas de nieve simuladas por el ECS y dibujadas por forma.

Demo visual de lo que juntan las fases 4, 5c y 6: los copos son entidades con
columnas, el movimiento es un sistema vectorizado, el color sale de la tabla de
materiales y se emite **un draw por forma**, no por copo.

## Lo que hace que parezca nieve y no puntos cayendo

- **Turbulencia solenoidal con espectro de Kolmogorov**, no senoides por copo.
  Es el salto de realismo grande y está explicado abajo.
- **Caída modulada por la componente vertical del campo**: hay ascendencias, así
  que algunos copos se quedan suspendidos un instante en vez de bajar a ritmo fijo.
- **Viento global que respira** y **rachas** con envolvente suave: cada tantos
  segundos la nevada casi se tumba y luego vuelve la calma.
- **Cinco formas** (prisma, placa hexagonal, tetraedro, estrella de seis puntas y
  agregado), con la placa y la estrella a doble cara: son las que centellean,
  porque su normal barre la luz entera al orbitar la cámara.
- **Micro-temblor de cámara** de medio centímetro: el ojo humano nunca está
  perfectamente quieto, y sin ese ruido el brillo se lee como sintético.
- **Reciclado por módulo, no por respawn.** Cuando un copo sale de la caja
  reaparece por el lado opuesto con un `%`, que es vectorizado y no asigna nada.
  Regenerar posiciones por frame sería asignación en el hot path (Constitución §5).

## El campo de viento

La versión anterior daba a cada copo su propia senoide `sin(t·ω + φ)`. El
problema no es que sea periódica: es que **el viento dependía del copo y no del
sitio**. Dos copos vecinos hacían cosas distintas, así que no había remolinos, ni
convergencias, ni separaciones — solo N osciladores independientes.

Aquí el viento es un campo `v(x, t)` evaluado en la posición del copo, sintetizado
como suma de ondas de cizalla:

    v(x, t) = Σ_k  V_k · cos(k · x + ω_k t + φ_k),   con V_k ⟂ k

Que `V_k` sea perpendicular a `k` **no es un detalle**: hace el campo de
divergencia nula por construcción, igual que el curl noise, y eso es lo que
produce vórtices en vez de fuentes y sumideros. Sin esa condición aparecen puntos
donde los copos se acumulan y puntos de los que huyen, y se ve mal.

Las amplitudes siguen `u_k ∝ k^(-1/3)` —el espectro de Kolmogorov `E(k) ∝
k^(-5/3)`— y cada octava decorrela a su propio ritmo de volteo `ω_k ≈ k·u_k`: los
remolinos grandes duran, los pequeños hierven. Seis octavas de frecuencias
inconmensurables, sin periodo común observable.

**Por qué esto y no Perlin/Simplex/Curl clásicos:** los tres necesitan una
consulta a una tabla de gradientes, o sea un *gather* indexado por copo, y un
gather sobre decenas de miles de filas por frame no cabe en el presupuesto de un
sistema del ECS. Esta síntesis cuesta **un coseno y trece operaciones
vectoriales por octava**, todas sobre columnas contiguas y sin asignar nada. Es
la formulación espectral de la misma idea, y es como se sintetiza turbulencia
incompresible de verdad.

Medido sobre 270 frames, con 20.000 copos y sin ventana: **p50 2,97 ms de
simulación y p99 5,49**, contra 1,73 de mediana de la senoide anterior. El
realismo cuesta ~1,7× en la mediana. Con ventana, el frame entero va a p50 5,52 y
**p99 13,76 de los 16,6** disponibles: cabe, con menos margen del que la mediana
sugiere. Que la cola sea 2,5× la mediana es la escalera de GC haciendo su trabajo
(Constitución §6), y por eso el número que se publica es el p99 y no el máximo ni
el último frame.

## Lo que esta demo NO hace, y por qué

El stream de instancias de `InstancedMeshFeature` lleva hoy **posición y slot de
material, nada más**, y el vértice se escala con una constante. Así que estas
cuatro cosas **no son cambios de la demo sino del motor** (rotación y escala por
instancia en el stream, y niebla/fresnel en el shader), y no se cuelan por la
puerta de atrás de un ejemplo:

- **Rotación real por copo.** Hoy la malla no gira: gira la cámara. Un copo de
  verdad voltea sobre varios ejes y eso es la mitad del centelleo.
- **Tamaño continuo.** Hay cinco tamaños porque hay cinco mallas. Una log-normal
  de verdad exige escala por instancia.
- **Profundidad atmosférica** (`color *= exp(-d·densidad)`) y **glitter**
  (fresnel + término por instancia): el slot de material es estático por entidad,
  y la distancia cambia con la cámara. Va en el fragment shader o no va.
- **Copos cercanos desenfocados** y **acumulación en el suelo** quedan fuera de
  este pase: el primero pide post-proceso, el segundo un heightmap que se sube
  cada frame.

Ejecutar:  uv run python examples/nieve.py [n_copos]
           uv run python examples/nieve.py --headless    (para CI)
"""

import math
import sys

import numpy as np

from engine.assets import COOKED_RGBA8, TextureAsset, generate_mips
from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.ecs import World, component, f32, system, tag, u32
from engine.platform import WindowConfig
from engine.render import (
    InstancedMeshFeature,
    MaterialTable,
    MeshData,
    MeshGroup,
    look_at,
    perspective,
)
from engine.runtime import Engine

# 20.000 y no 30.000: el campo de viento cuesta ~1,7× lo que costaba la senoide.
# Medido con ventana, 20.000 copos dan p50 5,52 ms y p99 13,76 de los 16,6; con
# 30.000 el p99 se sale. El número se pasa por línea de órdenes si se quiere
# apretar.
COPOS = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 20_000
HEADLESS = "--headless" in sys.argv
FRAMES = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 0

ALTO = 45.0  # altura de la caja de nieve
ANCHO = 70.0
DT = 1.0 / 60.0
WARMUP = 30  # frames descartados: el arranque no es régimen permanente

# Amplitud con la que la componente vertical del campo modula la caída. El valor
# no es decorativo: con 0,55 —el primer intento— la ascendencia máxima se quedaba
# en 0,9 u/s contra una caída mínima de 1,6, así que **ni un solo copo llegaba a
# suspenderse jamás**. Medido: 0,00 % en las cinco formas. A 1,15, y con el
# arrastre multiplicando también la vertical, se suspende un puñado a cada
# instante, que es lo que se buscaba.
VERTICAL = np.float32(1.15)

# Ráfagas: cada ~17 s, cuatro segundos de viento multiplicado, con envolvente de
# coseno alzado (sin saltos). El periodo se modula para que no suene a metrónomo.
RACHA_PERIODO = 17.0
RACHA_FRACCION = 4.0 / 17.0
RACHA_FACTOR = 2.8


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Copo:
    """Lo que distingue a un copo de otro, en columnas."""

    caida: f32  # velocidad terminal
    arrastre: f32  # cuánto le arrastra el aire; los pequeños siguen más al viento


@component
class Material:
    slot: u32


# Un tag por forma: el tag va en la firma del arquetipo, que es justo el eje por
# el que `InstancedMeshFeature` agrupa las mallas. Cinco tags = cinco draws.
@tag
class Prisma: ...


@tag
class Placa: ...


@tag
class Tetra: ...


@tag
class Estrella: ...


@tag
class Agregado: ...


# -- el campo de viento ------------------------------------------------------

# Seis octavas, no cuatro: con cuatro, dos copos separados 40 unidades volvían a
# correlacionar a +0,91 —el modo mayor tiene longitud de onda del tamaño de la
# caja y se re-encuentra consigo mismo—. Las dos octavas finas rompen ese eco.
N_OCTAVAS = 6
K0 = 0.09  # remolino mayor: 2π/0,09 ≈ 70 unidades, la caja entera
U0 = 1.6  # velocidad de la octava mayor, unidades/s


def _octavas(semilla: int = 7):
    """Seis ondas de cizalla con espectro de Kolmogorov.

    Devuelve columnas `(k, V, ω, φ)`. `V ⟂ k` por construcción —es lo que hace
    el campo de divergencia nula— y `|V| ∝ |k|^(-1/3)`, que es `E(k) ∝ k^(-5/3)`
    escrito en velocidades.
    """
    rng = np.random.default_rng(semilla)
    filas = []
    for i in range(N_OCTAVAS):
        kmag = K0 * (2.0**i)
        k = rng.normal(size=3)
        k *= kmag / np.linalg.norm(k)
        # V ⟂ k: cualquier vector no paralelo sirve como semilla del producto
        # vectorial. El aire se mueve perpendicular al número de onda, que es la
        # definición de modo solenoidal.
        v = np.cross(k, rng.normal(size=3))
        u = U0 * (kmag / K0) ** (-1.0 / 3.0)
        v *= u / np.linalg.norm(v)
        # Volteo del remolino: los grandes duran, los pequeños hierven.
        omega = kmag * u * 0.9
        filas.append(
            (k.astype(np.float32), v.astype(np.float32), float(omega), rng.uniform(0, 6.28))
        )
    return filas


OCTAVAS = _octavas()

# Buffers preasignados: el sistema no asigna nada por frame (Constitución §5).
_arg = np.empty(COPOS, dtype=np.float32)
_tmp = np.empty(COPOS, dtype=np.float32)
_wx = np.empty(COPOS, dtype=np.float32)
_wy = np.empty(COPOS, dtype=np.float32)
_wz = np.empty(COPOS, dtype=np.float32)
_reloj = np.zeros(2, dtype=np.float64)  # [0] tiempo, [1] fase de racha


def _viento_global(t: float) -> tuple[float, float, float]:
    """Deriva lenta de toda la tormenta, más el factor de racha.

    Frecuencias inconmensurables a propósito: con dos que compartan periodo, la
    tormenta vuelve a la misma postura cada pocos minutos y se nota.
    """
    gx = 0.95 * math.sin(t * 0.037) + 0.55 * math.sin(t * 0.0113 + 1.7)
    gz = 0.95 * math.cos(t * 0.029) + 0.55 * math.sin(t * 0.0091 + 0.4)
    fase = _reloj[1] % 1.0
    if fase < RACHA_FRACCION:
        # Coseno alzado: entra y sale sin escalón. Un escalón de viento se ve
        # como un tirón de toda la nevada a la vez, que es exactamente lo que no
        # hace una racha real.
        envolvente = 0.5 - 0.5 * math.cos(2.0 * math.pi * fase / RACHA_FRACCION)
    else:
        envolvente = 0.0
    return gx, gz, 1.0 + (RACHA_FACTOR - 1.0) * envolvente


@system(
    queries=[dict(comps=(Pos, Copo), write=(Pos,))],
    reads=(Pos, Copo),
    writes=(Pos,),
)
def caer(ctx) -> None:
    """Turbulencia, caída y reciclado. Sobre columnas, sin bucle por copo."""
    _reloj[0] += ctx.dt
    t = float(_reloj[0])
    # El periodo de racha se modula, así que la fase se integra en vez de salir
    # de un módulo sobre `t`: un `%` con periodo variable daría saltos.
    _reloj[1] += ctx.dt / (RACHA_PERIODO + 6.0 * math.sin(t * 0.013))
    gx, gz, racha = _viento_global(t)
    dt = np.float32(ctx.dt)

    for pos, copo in ctx.queries[0]:
        n = len(copo.caida)
        xyz = pos.xyz
        arg, tmp = _arg[:n], _tmp[:n]
        wx, wy, wz = _wx[:n], _wy[:n], _wz[:n]

        # v(x,t) = Σ V_k cos(k·x + ω_k t + φ_k). Trece operaciones por octava,
        # todas con `out=`: ni una asignación.
        wx[:] = np.float32(gx * racha)
        wy[:] = np.float32(0.0)
        wz[:] = np.float32(gz * racha)
        for k, v, omega, fase in OCTAVAS:
            np.multiply(xyz[:, 0], k[0], out=arg)
            np.multiply(xyz[:, 1], k[1], out=tmp)
            np.add(arg, tmp, out=arg)
            np.multiply(xyz[:, 2], k[2], out=tmp)
            np.add(arg, tmp, out=arg)
            np.add(arg, np.float32(omega * t + fase), out=arg)
            np.cos(arg, out=arg)
            np.multiply(arg, np.float32(v[0] * racha), out=tmp)
            np.add(wx, tmp, out=wx)
            np.multiply(arg, v[1], out=tmp)
            np.add(wy, tmp, out=wy)
            np.multiply(arg, np.float32(v[2] * racha), out=tmp)
            np.add(wz, tmp, out=wz)

        # Los copos pequeños tienen menos inercia y siguen más al aire. El
        # arrastre va a las TRES componentes, no solo a las horizontales: es
        # justo lo que hace que un prisma diminuto se quede colgado en una
        # ascendencia mientras un agregado la atraviesa sin enterarse.
        np.multiply(wx, copo.arrastre, out=wx)
        np.multiply(wy, copo.arrastre, out=wy)
        np.multiply(wz, copo.arrastre, out=wz)

        np.multiply(wx, dt, out=tmp)
        xyz[:, 0] += tmp
        np.multiply(wz, dt, out=tmp)
        xyz[:, 2] += tmp

        # Caída modulada: terminal menos la ascendencia local. Como el campo es
        # de divergencia nula, subidas y bajadas se compensan y la nevada no
        # deriva en vertical.
        np.multiply(wy, VERTICAL, out=tmp)
        np.subtract(tmp, copo.caida, out=tmp)
        np.multiply(tmp, dt, out=tmp)
        xyz[:, 1] += tmp

        # Reciclado por módulo: el copo que sale por un lado entra por el otro.
        # `%` sobre la columna entera es vectorizado y no asigna; un respawn con
        # posiciones nuevas sí asignaría, cada frame.
        np.add(xyz[:, 1], np.float32(ALTO * 0.5), out=tmp)
        np.mod(tmp, np.float32(ALTO), out=tmp)
        np.subtract(tmp, np.float32(ALTO * 0.5), out=xyz[:, 1])
        for eje in (0, 2):
            np.add(xyz[:, eje], np.float32(ANCHO * 0.5), out=tmp)
            np.mod(tmp, np.float32(ANCHO), out=tmp)
            np.subtract(tmp, np.float32(ANCHO * 0.5), out=xyz[:, eje])


# -- las cinco formas --------------------------------------------------------


def _soup(v: np.ndarray, caras) -> MeshData:
    """Triángulos sueltos con normal por cara.

    Plano, no suavizado: es justo lo que se quiere aquí. Con normal por cara
    cada triángulo coge la luz distinta y el copo centellea al voltear; con
    normal promediada se vuelve una bolita mate.
    """
    vertices = np.zeros((len(caras) * 3, 8), dtype=np.float32)
    uv = ((0.5, 0.5), (0.0, 1.0), (1.0, 1.0))
    for c, (a, b, d) in enumerate(caras):
        tri = v[[a, b, d]]
        normal = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        normal /= max(float(np.linalg.norm(normal)), 1e-6)
        for j in range(3):
            vertices[c * 3 + j, :3] = tri[j]
            vertices[c * 3 + j, 3:6] = normal
            vertices[c * 3 + j, 6:8] = uv[j]
    return MeshData(vertices=vertices, indices=np.arange(len(caras) * 3, dtype=np.uint32))


def _tetraedro(s: float) -> MeshData:
    v = np.array(
        [[0.0, s, 0.0], [-s, -s * 0.5, s], [s, -s * 0.5, s], [0.0, -s * 0.5, -s]],
        dtype=np.float32,
    )
    return _soup(v, [(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)])


def _octaedro(s: float) -> MeshData:
    v = np.array(
        [[s, 0, 0], [-s, 0, 0], [0, s, 0], [0, -s, 0], [0, 0, s], [0, 0, -s]], dtype=np.float32
    )
    caras = [
        (0, 2, 4),
        (2, 1, 4),
        (1, 3, 4),
        (3, 0, 4),
        (2, 0, 5),
        (1, 2, 5),
        (3, 1, 5),
        (0, 3, 5),
    ]
    return _soup(v, caras)


def _prisma(s: float) -> MeshData:
    """Columna hexagonal: la forma real de la nieve a bajas temperaturas."""
    a, h = s * 0.55, s * 1.7
    rim = [(a * math.cos(i * math.pi / 3), a * math.sin(i * math.pi / 3)) for i in range(6)]
    v = np.array(
        [[x, h, z] for x, z in rim] + [[x, -h, z] for x, z in rim] + [[0, h, 0], [0, -h, 0]],
        dtype=np.float32,
    )
    caras = []
    for i in range(6):
        j = (i + 1) % 6
        caras += [(12, i, j), (13, j + 6, i + 6), (i, i + 6, j), (j, i + 6, j + 6)]
    return _soup(v, caras)


def _placa(s: float, puntas: int = 6, alterna: float = 1.0) -> MeshData:
    """Plato hexagonal (`alterna=1`) o estrella de seis puntas (`alterna<1`).

    A doble cara a propósito: el pipeline descarta caras traseras, y una placa
    de una cara desaparece la mitad del tiempo. Con las dos, su normal barre la
    luz entera al orbitar la cámara — es la forma que más centellea de las cinco.
    """
    n = puntas * 2 if alterna < 1.0 else puntas
    rim = []
    for i in range(n):
        r = s if (alterna >= 1.0 or i % 2 == 0) else s * alterna
        ang = 2.0 * math.pi * i / n
        rim.append((r * math.cos(ang), r * math.sin(ang)))
    grosor = s * 0.14
    v = np.array(
        [[x, grosor, z] for x, z in rim]
        + [[x, -grosor, z] for x, z in rim]
        + [[0.0, grosor, 0.0], [0.0, -grosor, 0.0]],
        dtype=np.float32,
    )
    centro_sup, centro_inf = 2 * n, 2 * n + 1
    caras = []
    for i in range(n):
        j = (i + 1) % n
        caras.append((centro_sup, i, j))
        caras.append((centro_inf, j + n, i + n))  # winding invertido: la otra cara
    return _soup(v, caras)


def _agregado(s: float) -> MeshData:
    """Dos cristales pegados: lo que pasa de verdad cuando dos copos chocan."""
    a = _tetraedro(s * 0.8).vertices.copy()
    b = _octaedro(s * 0.7).vertices.copy()
    b[:, 0] += s * 0.55
    b[:, 1] -= s * 0.35
    unido = np.concatenate([a, b])
    return MeshData(vertices=unido, indices=np.arange(len(unido), dtype=np.uint32))


# Forma, tag, tamaño, peso de población y tono. La población sigue el espíritu
# log-normal: los cristales pequeños son la mayoría abrumadora y los agregados
# grandes son raros. El tono va correlacionado con el tamaño porque los copos
# pequeños son los que más lejos se leen.
FORMAS = (
    (_prisma, Prisma, 0.075, 0.34, 0),
    (_placa, Placa, 0.105, 0.26, 0),
    (_tetraedro, Tetra, 0.140, 0.20, 1),
    (lambda s: _placa(s, alterna=0.42), Estrella, 0.185, 0.13, 2),
    (_agregado, Agregado, 0.250, 0.07, 2),
)


def _textura_copo(color: tuple[int, int, int], lado: int = 8) -> TextureAsset:
    """Textura lisa con un punto de brillo: basta a este tamaño en pantalla."""
    rgba = np.zeros((lado, lado, 4), dtype=np.uint8)
    rgba[..., :3] = color
    rgba[lado // 2 - 1 : lado // 2 + 1, lado // 2 - 1 : lado // 2 + 1, :3] = 255
    rgba[..., 3] = 255
    niveles = generate_mips(rgba)
    return TextureAsset(
        width=lado,
        height=lado,
        format=COOKED_RGBA8,
        levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
    )


def escena(world: World) -> None:
    rng = np.random.default_rng(19)
    pesos = np.array([f[3] for f in FORMAS], dtype=np.float64)
    pesos /= pesos.sum()
    reparto = rng.multinomial(COPOS, pesos)
    for (_, etiqueta, tamano, _, tono), n in zip(FORMAS, reparto, strict=True):
        if n == 0:
            continue
        pos = np.empty((n, 3), dtype=np.float32)
        pos[:, 0] = rng.uniform(-ANCHO / 2, ANCHO / 2, n)
        pos[:, 1] = rng.uniform(-ALTO / 2, ALTO / 2, n)
        pos[:, 2] = rng.uniform(-ANCHO / 2, ANCHO / 2, n)
        # Velocidad terminal creciente con el tamaño, y arrastre decreciente: un
        # agregado grande cae recto y un prisma diminuto va donde le lleve el
        # aire. Esa correlación es toda la profundidad de la escena.
        escala = tamano / 0.075
        world.spawn_batch(
            n,
            Pos(xyz=pos),
            Copo(
                caida=(1.6 * escala**0.55 + rng.random(n) * 0.8).astype(np.float32),
                arrastre=(1.25 / escala**0.45 * (0.85 + rng.random(n) * 0.3)).astype(np.float32),
            ),
            Material(slot=np.full(n, tono, dtype=np.uint32)),
            etiqueta(),
        )


def main() -> None:
    configure_logging()
    engine = Engine(
        EngineConfig(app_name="nevada", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=None
        if HEADLESS
        else WindowConfig(title=f"Nevada — {COPOS:,} copos", width=1280, height=720),
        headless=HEADLESS,
    )
    engine.add_system(caer)

    feature = None
    if not HEADLESS:
        materiales = MaterialTable(engine.gfx)
        # Tres tonos: los copos pequeños, más azulados; los grandes, blancos.
        for color in ((186, 204, 232), (222, 232, 246), (252, 253, 255)):
            materiales.add(_textura_copo(color))
        feature = InstancedMeshFeature(
            engine.gfx,
            [
                MeshGroup(mesh=fabrica(tamano), tag=etiqueta)
                for fabrica, etiqueta, tamano, _, _ in FORMAS
            ],
            Pos,
            material_component=Material,
            materials=materiales,
        )
        engine.add_feature(feature)

    engine.start(scene=escena)
    up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    centro = np.zeros(3, dtype=np.float32)
    ojo = np.zeros(3, dtype=np.float32)
    # Se acumula la corrida entera en vez de publicar `engine.last_frame`. El
    # último frame es justo aquel en el que se cierra la ventana, y el bombeo del
    # evento de cierre se lleva ~150 ms: medido en una corrida de 59.449 frames,
    # la demo imprimía «= 154,077 ms» con las partes sumando 3,17. Publicar la
    # última muestra de una corrida es publicar su frame menos representativo.
    muestras: list[tuple[float, float, float, float]] = []
    try:
        i = 0
        while True:
            if engine.window is not None and engine.window.should_close:
                break
            if FRAMES and i >= FRAMES:
                break
            if feature is not None:
                t = i * DT
                w, h = engine.window.framebuffer_size
                # La cámara orbita despacio: es lo que hace que los copos
                # centelleen al cambiarles la cara que da a la luz.
                radio = ANCHO * 0.62
                # Micro-temblor de medio centímetro. Frecuencias altas e
                # inconmensurables: a esta amplitud no se percibe como
                # movimiento, se percibe como que el brillo está vivo.
                ojo[0] = radio * math.cos(t * 0.08) + 0.005 * math.sin(t * 7.3)
                ojo[1] = 6.0 + 0.005 * math.sin(t * 5.1 + 1.3)
                ojo[2] = radio * math.sin(t * 0.08) + 0.005 * math.sin(t * 6.7 + 2.9)
                vista = look_at(ojo, centro, up)
                proj = perspective(math.radians(58.0), max(w, 1) / max(h, 1), 0.5, 300.0)
                feature.set_camera(vista @ proj)
            s = engine.step(DT, tick=True)
            if i >= WARMUP:
                muestras.append((s.sim_ms, s.extract_ms, s.render_cpu_ms, s.python_total_ms))
            i += 1
    finally:
        engine.close()
    if not muestras:
        print(f"nevada · {COPOS:,} copos · sin muestras (menos de {WARMUP} frames)")
        return
    col = np.array(muestras, dtype=np.float64)
    p50 = np.median(col, axis=0)
    p99 = np.percentile(col, 99, axis=0)
    print(
        f"nevada · {COPOS:,} copos · {len(FORMAS)} formas · {len(muestras)} frames "
        f"(+{WARMUP} de warmup, descartados)\n"
        f"  p50  sim {p50[0]:.3f} + extract {p50[1]:.3f} + render {p50[2]:.3f} "
        f"= {p50[3]:.3f} ms\n"
        f"  p99  sim {p99[0]:.3f} + extract {p99[1]:.3f} + render {p99[2]:.3f} "
        f"= {p99[3]:.3f} ms   (presupuesto de frame: 16,6)"
    )


if __name__ == "__main__":
    main()
