"""Esqueletos y clips de animación (subsistema 23a, criterio C13).

El **tercer tipo de asset** del motor, después de `mesh` y `texture`. Lee de un
`.glb` la jerarquía de nodos, las `inverseBindMatrices`, los `JOINTS_0`/
`WEIGHTS_0` de la malla y los channels_ de animación, y los cocina a un `.mskel`.

## Por qué el importador no puede limitarse a leer accessors

Un esqueleto no es una lista de matrices: es un **árbol**. La transformación de
un hueso es la de su padre compuesta con la suya, y esa composición es la parte
que el criterio C13 sabotea a propósito («ignorar la transformación de nodo
padre desplaza los huesos hijos de forma medible»). Leer los accessors es la
parte fácil y la que no falla.

Dos consecuencias de que sea un árbol, las dos con su guarda:

1. **Los nodos tienen que venir en orden topológico** para que componer poses
   sea un solo recorrido lineal sin recursión. glTF **no lo garantiza**, así que
   el importador reordena y guarda el order. Sin reordenar, un hijo procesado
   antes que su padre compone con la matriz del frame anterior — un hueso que se
   arrastra un frame por detrás, que se diagnostica como «la animación va a
   destiempo» y no como «el orden está mal».
2. **Un ciclo en la jerarquía cuelga el recorrido.** No es hipotético: un
   exportador que escriba mal un índice de hijo lo produce, y la guarda cuesta
   una comparación por nodo.

## El convenio de rotación es el de `engine.render.transform`

`(x, y, z, w)` con `w` al final, que es el de glTF. Se eligió ese en el
subsistema 21 **precisamente por esto**: el otro convenio obligaría a permutar
en cada importación y a acordarse de hacerlo.

## Qué NO hace, declarado

- **Sin `skin.skeleton`**: la raíz del esqueleto se toma como el ancestro común
  de los joints. glTF permite declararla y casi ningún exportador la usa.
- **Interpolación LINEAR y STEP.** `CUBICSPLINE` se **rechaza** en vez de
  aproximarse con lineal: aproximarla da una animación que casi está bien, que
  es peor que una que falla.
- **Sin morph targets** y sin animación de `weights`.
"""

import itertools
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from engine.assets.formats import AssetError

_SKEL_MAGIC = b"MOTORSKL"
#: magic, versión, nodos, joints, clips, vértices con piel. Los dos últimos son
#: de la v2: cero en los dos significa «esqueleto sin animación ni piel», que es
#: un caso legítimo (un glTF con jerarquía y nada más).
_SKEL_HEADER = struct.Struct("<8sIIIII")
#: **2 desde H3.** La v1 guardaba solo la jerarquía: `import_skeleton` leía y
#: validaba los channels_ de animación y los `JOINTS_0`/`WEIGHTS_0`, y el cocinador
#: los **descartaba en la asignación** (`esqueleto, _clips, _piel = ...`). El
#: `.mskel` resultante ocupaba 616 B y `read_skeleton` devolvía 8 nodos, **0
#: clips y 0 pesos**: por el servidor de assets no había forma de llegar a
#: ellos, así que un personaje se posaba en reposo y no se animaba ni se
#: deformaba. Con el logger raíz en DEBUG durante un cocinado completo, **0
#: líneas** mencionaban el descarte.
#:
#: Subirla invalida los `.mskel` de la v1, que es exactamente lo que se quiere:
#: no tienen el dato.
SKELETON_VERSION = 2

#: Códigos de `Channel.path` e interpolación en el fichero. Se guardan como
#: enteros y no como cadenas para que un valor no admitido sea imposible de
#: escribir, en vez de detectarse al leer.
_PATHS = ("translation", "rotation", "scale")
_INTERPS = ("LINEAR", "STEP")

#: Máximo de huesos que influyen en un vértice. Es lo que fija glTF con un solo
#: set `JOINTS_0`, y subirlo significa leer `JOINTS_1` — otra fase.
INFLUENCES = 4

#: Interpolaciones admitidas. `CUBICSPLINE` no está y se rechaza a propósito.
_INTERPOLACIONES = ("LINEAR", "STEP")


@dataclass(slots=True, frozen=True)
class SkeletonAsset:
    """Jerarquía de huesos con su pose de reposo y sus matrices de bind_.

    `padres` es `(n,)` int32 con −1 en las raíces, y **está en orden
    topológico**: `padres[i] < i` para todo `i`. Ese invariante es lo que
    permite componer poses con un solo bucle hacia delante, y hay un test que
    lo fija porque perderlo no lanza — produce huesos con un frame de retraso.
    """

    names: tuple[str, ...]
    parents: np.ndarray  # (n,) int32
    #: TRS local de reposo: traslación (n,3), rotación (n,4) xyzw, escala (n,3).
    rest_t: np.ndarray
    rest_r: np.ndarray
    rest_s: np.ndarray
    #: Índices de nodo que son joints, en el orden del skin de glTF. Es el orden
    #: al que apuntan los `JOINTS_0` de la malla, y **no** es el de los nodos.
    joints: np.ndarray  # (j,) int32
    inverse_bind: np.ndarray  # (j,4,4) float32
    #: Tramos `[inicio, fin)` de cada nivel de profundidad. Son **contiguos**
    #: porque el orden topológico ordena por `(profundidad, índice)`, y esa
    #: contigüidad es lo que permite componer un nivel entero de una vez en vez
    #: de hueso a hueso. Se derivan de `parents`, así que no viajan en el
    #: `.mskel`: se reconstruyen al leer, una vez y no por frame.
    #:
    #: **H1.** El default `()` era una trampa en API pública: `global_poses`
    #: hacía `skel.levels or ((0, n),)`, o sea componía TODO como si fuera un
    #: solo nivel, que es exactamente no componer. Devolvía las matrices
    #: **locales** en silencio: con una cadena de tres huesos y la raíz girada
    #: 90° en Z, `[[0,0,0],[-0,10,0],[-5,10,0]]` contra
    #: `[[0,0,0],[10,0,0],[0,5,0]]` — desviación 7,07 y error de matriz 10,0.
    #:
    #: Ahora el default se **deriva** en vez de degradar. Los dos constructores
    #: del motor los pasan ya calculados y esto no les cuesta nada; quien
    #: construya un `SkeletonAsset` a mano —está en `__all__`— obtiene un
    #: esqueleto correcto en vez de uno que compone mal sin decirlo.
    levels: tuple[tuple[int, int], ...] = ()
    #: Los clips del fichero y los pesos de la malla, **si los traía** (H3).
    #: Viven en el asset y no en un `kind` aparte porque son el mismo fichero
    #: fuente y la misma lectura: un `kind='clip'` obligaría al juego a pedir
    #: tres cosas y a casarlas él, que es justo el desajuste que el subsistema
    #: 23a existe para evitar. Las anotaciones van como cadena porque las dos
    #: clases se declaran más abajo en este mismo módulo.
    clips: tuple[AnimationClip, ...] = ()
    skin: SkinnedMesh | None = None

    def __post_init__(self) -> None:
        if not self.levels and len(self.parents):
            object.__setattr__(self, "levels", _levels_from_parents(self.parents))

    @property
    def nbytes(self) -> int:
        """Lo que ocupa en memoria. El servidor de assets lo suma para publicar
        `bytes_loaded`, así que un asset sin él no es un asset del motor."""
        return int(
            self.parents.nbytes
            + self.rest_t.nbytes
            + self.rest_r.nbytes
            + self.rest_s.nbytes
            + self.joints.nbytes
            + self.inverse_bind.nbytes
            # Los clips y la piel también ocupan, y `bytes_loaded` los publica.
            + sum(c.times.nbytes + c.values.nbytes for cl in self.clips for c in cl.channels)
            + (self.skin.joints.nbytes + self.skin.weights.nbytes if self.skin else 0)
        )

    @property
    def n_nodes(self) -> int:
        return len(self.parents)

    @property
    def n_joints(self) -> int:
        return len(self.joints)


@dataclass(slots=True, frozen=True)
class Channel:
    """Un canal de animación: qué nodo, qué propiedad, y sus llaves."""

    node: int
    path: str  # "translation" | "rotation" | "scale"
    times: np.ndarray  # (k,) float32, crecientes
    values: np.ndarray  # (k, 3) o (k, 4)
    interpolation: str = "LINEAR"


@dataclass(slots=True, frozen=True)
class AnimationClip:
    name: str
    channels: tuple[Channel, ...] = field(default_factory=tuple)

    @property
    def duration(self) -> float:
        """El tiempo del último fotograma clave de cualquier channel."""
        return max((float(c.times[-1]) for c in self.channels if len(c.times)), default=0.0)


@dataclass(slots=True, frozen=True)
class SkinnedMesh:
    """Los pesos de la malla. Van aparte de `MeshAsset` a propósito.

    Meterlos dentro obligaría a subir `VERTEX_FLOATS` de 8 a 16 para **todas**
    las mallas del motor, incluidas las que no se deforman — que son casi todas.
    El coste de esa decisión ya está medido en el proyecto: el bump de 6 a 8
    envenenó la caché cocinada entera y partió la Fase 5 en dos.
    """

    joints: np.ndarray  # (v, 4) uint16
    weights: np.ndarray  # (v, 4) float32


# ── composición de poses ──────────────────────────────────────────────────


def _levels_from_parents(parents: np.ndarray) -> tuple[tuple[int, int], ...]:
    """Tramos contiguos por profundidad. Exige orden topológico y lo comprueba.

    Sin la comprobación, un esqueleto mal ordenado daría tramos que no son
    niveles y la composición por bloques usaría padres sin resolver — huesos en
    sitios plausibles, sin error.
    """
    depth = np.zeros(len(parents), dtype=np.int32)
    for i, p in enumerate(parents.tolist()):
        if p >= 0:
            if p >= i:
                raise AssetError(
                    f"nodo {i} con padre {p}: la jerarquía no está en orden topológico"
                )
            depth[i] = depth[p] + 1
    if len(depth) and np.any(np.diff(depth) < 0):
        raise AssetError("las profundidades no son crecientes: el orden no agrupa por nivel")
    cortes = [0, *(np.flatnonzero(np.diff(depth)) + 1).tolist(), len(depth)]
    return tuple((int(a), int(b)) for a, b in itertools.pairwise(cortes))


def _trs_matrix(t: np.ndarray, r: np.ndarray, s: np.ndarray) -> np.ndarray:
    """TRS → matriz 4×4 fila-mayor, vectorizado sobre la primera dimensión.

    **Fila-mayor y con la traslación en la última FILA**, que es el convenio de
    `engine.render.camera` (`v @ (vista @ proj)`). El otro convenio da una
    matriz igual de válida cuyo producto sale traspuesto, y eso no lanza: coloca
    los huesos en sitios plausibles.
    """
    n = len(t)
    out = np.zeros((n, 4, 4), dtype=np.float32)
    out[:, 3, 3] = 1.0

    # La rotación de TODOS los huesos de una vez. Antes esto era un bucle que
    # llamaba a `transform.to_matrix` hueso a hueso, y cada llamada pagaba el
    # sobrecoste de numpy sobre un array de cuatro elementos: **61 µs por
    # hueso**, o 30,73 ms para cien personajes de cinco huesos — 1,8 veces el
    # frame entero. El coste no era de Python: era de llamar a numpy 500 veces
    # para hacer 500 multiplicaciones.
    q = r / np.linalg.norm(r, axis=1, keepdims=True)
    x, y, z, w = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    rot = np.empty((n, 3, 3), dtype=np.float32)
    rot[:, 0, 0] = 1 - 2 * (y * y + z * z)
    rot[:, 0, 1] = 2 * (x * y - z * w)
    rot[:, 0, 2] = 2 * (x * z + y * w)
    rot[:, 1, 0] = 2 * (x * y + z * w)
    rot[:, 1, 1] = 1 - 2 * (x * x + z * z)
    rot[:, 1, 2] = 2 * (y * z - x * w)
    rot[:, 2, 0] = 2 * (x * z - y * w)
    rot[:, 2, 1] = 2 * (y * z + x * w)
    rot[:, 2, 2] = 1 - 2 * (x * x + y * y)
    # Escala y luego rotación, el MISMO orden que `transform.apply_trs`, y la
    # traspuesta al final igual que antes: `(R · diag(s))ᵀ`.
    out[:, :3, :3] = np.transpose(rot * s[:, :, None], (0, 2, 1))
    out[:, 3, :3] = t
    return out


def global_poses(skel: SkeletonAsset, t=None, r=None, s=None) -> np.ndarray:
    """Matriz global `(n,4,4)` de cada nodo. Un solo bucle hacia delante.

    Sin `t`/`r`/`s` usa la pose de reposo. Componer con el padre es lo que este
    subsistema hace de verdad; el sabotaje declarado de C13 es saltárselo.
    """
    t = skel.rest_t if t is None else np.asarray(t, dtype=np.float32)
    r = skel.rest_r if r is None else np.asarray(r, dtype=np.float32)
    s = skel.rest_s if s is None else np.asarray(s, dtype=np.float32)
    locals_ = _trs_matrix(t, r, s)
    globals_ = np.empty_like(locals_)
    parents = skel.parents
    # POR NIVEL, no hueso a hueso. Todos los nodos de una profundidad tienen a
    # sus padres ya resueltos, así que se componen de una sola llamada. Antes
    # esto era un bucle con una matmul 4×4 por hueso: **102 µs por esqueleto de
    # cinco huesos**, o 10,17 ms para cien personajes — el coste no era la
    # multiplicación, era llamar a numpy quinientas veces.
    # Sin `or (...)`: ese fallback componía todo como un nivel, que es no
    # componer, y devolvía las locales en silencio (H1). Los niveles los deriva
    # `__post_init__`, así que aquí siempre están.
    for start, stop in skel.levels:
        if start == 0 and int(parents[0]) < 0:
            globals_[start:stop] = locals_[start:stop]
        else:
            globals_[start:stop] = locals_[start:stop] @ globals_[parents[start:stop]]
    return globals_


def global_poses_many(skel: SkeletonAsset, t, r, s) -> np.ndarray:
    """Las poses de **m personajes** que comparten jerarquía, de una vez.

    `t`/`r`/`s` son `(m, n, 3)`, `(m, n, 4)` y `(m, n, 3)`. Devuelve
    `(m, n, 4, 4)`.

    Es la respuesta al número que este subsistema no había medido: posar cien
    personajes llamando cien veces a `global_poses` cuesta **21,4 ms con 60
    huesos** —más que el frame entero— y el coste **no es la aritmética, es
    llamar a numpy**. Un esqueleto de 60 huesos tiene 16 niveles, así que cien
    personajes hacían 1.600 llamadas para multiplicar 6.000 matrices de 4×4.

    Aquí son 16 llamadas en total, las mismas que para un solo personaje: la
    dimensión de personaje viaja como eje de lote. Es exactamente la lección
    del subsistema 20 con `nearest`, aplicada donde no toca bajar a C.
    """
    t = np.asarray(t, dtype=np.float32)
    r = np.asarray(r, dtype=np.float32)
    s = np.asarray(s, dtype=np.float32)
    if t.ndim != 3 or r.ndim != 3 or s.ndim != 3:
        raise AssetError(f"se esperaba (m, n, ·) y llegó t{t.shape} r{r.shape} s{s.shape}")
    m, n = t.shape[0], t.shape[1]
    if n != skel.n_nodes:
        raise AssetError(f"{n} nodos por personaje contra {skel.n_nodes} del esqueleto")

    locals_ = _trs_matrix(t.reshape(m * n, 3), r.reshape(m * n, 4), s.reshape(m * n, 3))
    locals_ = locals_.reshape(m, n, 4, 4)
    globals_ = np.empty_like(locals_)
    parents = skel.parents
    for start, stop in skel.levels:  # sin fallback: ver H1 en `levels`
        if start == 0 and int(parents[0]) < 0:
            globals_[:, start:stop] = locals_[:, start:stop]
        else:
            # `[:, padres]` toma, para cada personaje, la global de su propio
            # padre. Indexar con el array de padres sobre el eje de nodo es lo
            # que mantiene la dimensión de lote sin un bucle por personaje.
            globals_[:, start:stop] = locals_[:, start:stop] @ globals_[:, parents[start:stop]]
    return globals_


def skin_matrices(skel: SkeletonAsset, globals_: np.ndarray) -> np.ndarray:
    """`(j,4,4)`: lo que el skinning multiplica por cada vértice.

    Es `inverse_bind @ global` para cada joint, y **en ese order**. Al revés da
    una matriz que también existe y que deforma la malla hacia dentro de sí
    misma; es el error clásico y no lanza.
    """
    return np.matmul(skel.inverse_bind, globals_[skel.joints]).astype(np.float32)


def sample_clip(clip: AnimationClip, skel: SkeletonAsset, tiempo: float):
    """Evalúa el clip en `tiempo`. Devuelve `(t, r, s)` locales `(n,·)`.

    Arranca de la pose de **reposo** y solo pisa lo que el clip anima: un clip
    que solo rota un brazo no debe teletransportar el resto del cuerpo al
    origen, que es lo que pasa si se parte de ceros.
    """
    t = skel.rest_t.copy()
    r = skel.rest_r.copy()
    s = skel.rest_s.copy()
    target = {"translation": t, "rotation": r, "scale": s}
    for channel in clip.channels:
        col = target.get(channel.path)
        if col is None:
            continue
        col[channel.node] = _sample_channel(channel, tiempo)
    return t, r, s


def _sample_channel(channel: Channel, tiempo: float) -> np.ndarray:
    times = channel.times
    if len(times) == 0:
        raise AssetError(f"canal de {channel.path} sin fotogramas clave")
    if len(times) == 1 or tiempo <= times[0]:
        return channel.values[0]
    if tiempo >= times[-1]:
        return channel.values[-1]
    # `side="right"` y luego −1: da el índice del fotograma ANTERIOR o igual.
    i = int(np.searchsorted(times, tiempo, side="right")) - 1
    if channel.interpolation == "STEP":
        return channel.values[i]
    t0, t1 = float(times[i]), float(times[i + 1])
    u = (tiempo - t0) / (t1 - t0)
    a, b = channel.values[i], channel.values[i + 1]
    if channel.path == "rotation":
        # Slerp, no lerp. Un lerp de cuaterniones da una rotación que **no es
        # unitaria** y que además acelera y frena a mitad de camino; con dos
        # llaves separadas 90° el error de ángulo llega a 4,7°.
        return _slerp(a, b, u)
    return (a * (1.0 - u) + b * u).astype(np.float32)


def _slerp(a: np.ndarray, b: np.ndarray, u: float) -> np.ndarray:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    cos = float(np.dot(a, b))
    if cos < 0.0:
        # `q` y `−q` son la MISMA rotación, y sin este cambio de signo la
        # interpolación se va por el camino largo: el hueso da la vuelta entera
        # para llegar a un sitio que tenía al lado.
        b = -b
        cos = -cos
    if cos > 0.9995:
        out = a + (b - a) * u  # casi paralelos: el slerp degenera
    else:
        theta = np.arccos(np.clip(cos, -1.0, 1.0))
        sin = np.sin(theta)
        out = (np.sin((1.0 - u) * theta) * a + np.sin(u * theta) * b) / sin
    return (out / np.linalg.norm(out)).astype(np.float32)


# ── importación desde glTF ────────────────────────────────────────────────


def _topological_order(raw_parents: list[int]) -> list[int]:
    """Orden en que `padres[i] < i`. Detecta ciclos en vez de colgarse."""
    n = len(raw_parents)
    depth = [-1] * n
    for i in range(n):
        chain = []
        j = i
        while j >= 0 and depth[j] < 0:
            if j in chain:
                raise AssetError(f"ciclo en la jerarquía de nodos, en el nodo {j}")
            chain.append(j)
            j = raw_parents[j]
        base = 0 if j < 0 else depth[j] + 1
        for k, node in enumerate(reversed(chain)):
            depth[node] = base + k
    # Estable por índice dentro de cada depth: dos importaciones del mismo
    # fichero tienen que dar el mismo order, o el `.mskel` deja de ser función
    # de su fuente y la caché por contenido miente.
    return sorted(range(n), key=lambda i: (depth[i], i))


def import_skeleton(
    data: bytes,
) -> tuple[SkeletonAsset, tuple[AnimationClip, ...], SkinnedMesh | None]:
    """Lee esqueleto, clips y pesos de un `.glb`. Falla si no hay skin."""
    from engine.assets.gltf import parse_glb, read_accessor

    gltf, binary = parse_glb(data)
    skins = gltf.get("skins") or []
    if not skins:
        raise AssetError("el fichero no declara ningún `skin`: no hay esqueleto que importar")
    if len(skins) > 1:
        raise AssetError(f"{len(skins)} skins: v1 importa uno solo, y no elige por su cuenta")
    skin = skins[0]
    nodos = gltf.get("nodes") or []
    n = len(nodos)

    raw_parents = [-1] * n
    for i, node in enumerate(nodos):
        for hijo in node.get("children", ()):
            if not 0 <= hijo < n:
                raise AssetError(f"el nodo {i} declara un hijo fuera de rango: {hijo}")
            if raw_parents[hijo] != -1:
                raise AssetError(f"el nodo {hijo} tiene dos padres ({raw_parents[hijo]} y {i})")
            raw_parents[hijo] = i

    order = _topological_order(raw_parents)
    new_index = {viejo: i for i, viejo in enumerate(order)}

    names, parents = [], np.empty(n, dtype=np.int32)
    t = np.zeros((n, 3), dtype=np.float32)
    r = np.zeros((n, 4), dtype=np.float32)
    r[:, 3] = 1.0
    s = np.ones((n, 3), dtype=np.float32)
    for i, viejo in enumerate(order):
        node = nodos[viejo]
        names.append(node.get("name", f"nodo{viejo}"))
        p = raw_parents[viejo]
        parents[i] = -1 if p < 0 else new_index[p]
        if "matrix" in node:
            raise AssetError(
                f"el nodo {viejo} usa `matrix` en vez de TRS; v1 no la descompone "
                "(descomponer una matriz con cizalla no tiene solución única)"
            )
        if "translation" in node:
            t[i] = np.asarray(node["translation"], dtype=np.float32)
        if "rotation" in node:
            r[i] = np.asarray(node["rotation"], dtype=np.float32)
        if "scale" in node:
            s[i] = np.asarray(node["scale"], dtype=np.float32)

    joints = np.array([new_index[j] for j in skin["joints"]], dtype=np.int32)
    if "inverseBindMatrices" in skin:
        raw = read_accessor(gltf, binary, skin["inverseBindMatrices"])
        # glTF guarda las matrices en COLUMNA-mayor; el motor trabaja en
        # fila-mayor con la traslación en la última fila. La traspuesta no es
        # cosmética: sin ella los huesos salen colocados y **girados**.
        inverse_bind = raw.reshape(-1, 4, 4).astype(np.float32).transpose(0, 2, 1).copy()
    else:
        inverse_bind = np.tile(np.eye(4, dtype=np.float32), (len(joints), 1, 1))
    if len(inverse_bind) != len(joints):
        raise AssetError(f"{len(inverse_bind)} inverseBindMatrices para {len(joints)} joints")

    skel = SkeletonAsset(
        levels=_levels_from_parents(parents),
        names=tuple(names),
        parents=parents,
        rest_t=t,
        rest_r=r,
        rest_s=s,
        joints=joints,
        inverse_bind=inverse_bind,
    )
    return skel, _read_clips(gltf, binary, new_index), _read_weights(gltf, binary)


def _read_clips(gltf: dict, binary, new_index: dict[int, int]) -> tuple[AnimationClip, ...]:
    clips = []
    for k, anim in enumerate(gltf.get("animations") or ()):
        samplers = anim.get("samplers") or []
        channels = []
        for ch in anim.get("channels") or ():
            target = ch.get("target") or {}
            path = target.get("path")
            if path == "weights":
                continue  # morph targets: declarado fuera de alcance
            node = target.get("node")
            if node is None:
                continue  # canal sin target: la spec lo permite y no anima nada
            m = samplers[ch["sampler"]]
            interp = m.get("interpolation", "LINEAR")
            if interp not in _INTERPOLACIONES:
                raise AssetError(
                    f"interpolación {interp} no soportada; aproximarla con LINEAR daría "
                    "una animación que casi está bien, que es peor que una que falla"
                )
            from engine.assets.gltf import read_accessor

            times = read_accessor(gltf, binary, m["input"]).reshape(-1).astype(np.float32)
            values = read_accessor(gltf, binary, m["output"]).astype(np.float32)
            if len(times) != len(values):
                raise AssetError(
                    f"canal de {path}: {len(times)} tiempos contra {len(values)} valores"
                )
            if len(times) > 1 and not np.all(np.diff(times) > 0):
                raise AssetError(f"canal de {path}: los tiempos no son estrictamente crecientes")
            channels.append(
                Channel(
                    node=new_index[node],
                    path=path,
                    times=times,
                    values=values,
                    interpolation=interp,
                )
            )
        clips.append(AnimationClip(name=anim.get("name", f"clip{k}"), channels=tuple(channels)))
    return tuple(clips)


def _read_weights(gltf: dict, binary) -> SkinnedMesh | None:
    from engine.assets.gltf import read_accessor

    for malla in gltf.get("meshes") or ():
        for prim in malla.get("primitives") or ():
            attrs = prim.get("attributes") or {}
            if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                continue
            j = read_accessor(gltf, binary, attrs["JOINTS_0"]).astype(np.uint16)
            w = read_accessor(gltf, binary, attrs["WEIGHTS_0"]).astype(np.float32)
            if j.shape != w.shape or j.shape[1] != INFLUENCES:
                raise AssetError(f"JOINTS_0 {j.shape} y WEIGHTS_0 {w.shape}: se esperaba (v, 4)")
            return SkinnedMesh(joints=np.ascontiguousarray(j), weights=np.ascontiguousarray(w))
    return None


def normalize_weights(weights: np.ndarray) -> np.ndarray:
    """Cada fila suma 1. **No se hace en la importación**, y es deliberado.

    C14 sabotea con «pesos sin normalizar», y un importador que normalice por su
    cuenta haría ese sabotaje irreproducible: el defecto quedaría tapado por el
    importador en vez de detectado por el criterio. Normaliza quien construye la
    pose, y el fichero conserva lo que el artista exportó.
    """
    weights = np.asarray(weights, dtype=np.float32)
    total = weights.sum(axis=1, keepdims=True)
    return np.divide(weights, total, out=np.zeros_like(weights), where=total > 1e-8)


# ── formato cocinado ──────────────────────────────────────────────────────


def _string(s: str) -> bytes:
    b = s.encode("utf-8")
    return len(b).to_bytes(2, "little") + b


def write_skeleton(
    path: Path,
    skel: SkeletonAsset,
    clips: tuple[AnimationClip, ...] | list[AnimationClip] | None = None,
    skin: SkinnedMesh | None = None,
) -> int:
    """Escribe un `.mskel`. Los nombres van al final, en UTF-8 con longitud.

    **H3.** `clips` y `skin` son de la v2. Si no se pasan se toman del propio
    asset, para que `write_skeleton(p, read_skeleton(p))` sea la identidad; el
    cocinador los pasa explícitos porque los tiene sueltos del importador.

    Antes esto solo escribía la jerarquía y el cocinador tiraba lo demás en la
    asignación. La vía cerrada **sí lanzaba** en la frontera de la API
    (`load(kind='clip')` → `AssetError`), pero el descarte en sí era 100 %
    silencioso: 616 B de `.mskel` con 0 clips y 0 pesos, y ni una línea de log.
    """
    clips = tuple(skel.clips if clips is None else clips)
    skin = skel.skin if skin is None else skin
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    n_piel = 0 if skin is None else len(skin.joints)
    with tmp.open("wb") as out:
        out.write(
            _SKEL_HEADER.pack(
                _SKEL_MAGIC, SKELETON_VERSION, skel.n_nodes, skel.n_joints, len(clips), n_piel
            )
        )
        for a in (
            skel.parents,
            skel.rest_t,
            skel.rest_r,
            skel.rest_s,
            skel.joints,
            skel.inverse_bind,
        ):
            out.write(np.ascontiguousarray(a).tobytes())
        out.write(b"".join(_string(x) for x in skel.names))
        if skin is not None:
            out.write(np.ascontiguousarray(skin.joints, dtype=np.uint16).tobytes())
            out.write(np.ascontiguousarray(skin.weights, dtype=np.float32).tobytes())
        for clip in clips:
            out.write(_string(clip.name))
            out.write(len(clip.channels).to_bytes(4, "little"))
            for ch in clip.channels:
                values_ = np.ascontiguousarray(ch.values, dtype=np.float32)
                # `path` e interpolación como CÓDIGO y no como cadena: así una
                # variante no admitida es imposible de escribir en vez de
                # detectarse al leer, cuando ya no se sabe de dónde salió.
                out.write(
                    struct.pack(
                        "<iBBIB",
                        int(ch.node),
                        _PATHS.index(ch.path),
                        _INTERPS.index(ch.interpolation),
                        len(ch.times),
                        values_.shape[1],
                    )
                )
                out.write(np.ascontiguousarray(ch.times, dtype=np.float32).tobytes())
                out.write(values_.tobytes())
    tmp.replace(path)
    return path.stat().st_size


def read_skeleton(path: Path) -> SkeletonAsset:
    raw_ = path.read_bytes()
    magic, version, n, j, n_clips, n_piel = _SKEL_HEADER.unpack_from(raw_, 0)
    if magic != _SKEL_MAGIC:
        raise AssetError(f"{path.name} no es un .mskel (magic {magic!r})")
    if version != SKELETON_VERSION:
        raise AssetError(
            f"{path.name} es versión {version} y este motor lee la {SKELETON_VERSION}. "
            "Borra .motor/cooked para re-cocinar."
        )
    off = _SKEL_HEADER.size

    def read(dtype, shape_):
        nonlocal off
        count_ = int(np.prod(shape_))
        a = np.frombuffer(raw_, dtype, count_, off).reshape(shape_).copy()
        off += a.nbytes
        return a

    parents = read(np.int32, (n,))
    t = read(np.float32, (n, 3))
    r = read(np.float32, (n, 4))
    s = read(np.float32, (n, 3))
    joints = read(np.int32, (j,))
    inverse_bind = read(np.float32, (j, 4, 4))

    def read_string() -> str:
        nonlocal off
        length_ = int.from_bytes(raw_[off : off + 2], "little")
        off += 2
        texto = raw_[off : off + length_].decode("utf-8")
        off += length_
        return texto

    names = [read_string() for _ in range(n)]

    skin = None
    if n_piel:
        skin = SkinnedMesh(
            joints=read(np.uint16, (n_piel, INFLUENCES)),
            weights=read(np.float32, (n_piel, INFLUENCES)),
        )
    clips = []
    for _ in range(n_clips):
        name_ = read_string()
        n_ch = int.from_bytes(raw_[off : off + 4], "little")
        off += 4
        channels_ = []
        for _ in range(n_ch):
            node, path_c, interp_c, k, comps = struct.unpack_from("<iBBIB", raw_, off)
            off += struct.calcsize("<iBBIB")
            channels_.append(
                Channel(
                    node=int(node),
                    path=_PATHS[path_c],
                    interpolation=_INTERPS[interp_c],
                    times=read(np.float32, (k,)),
                    values=read(np.float32, (k, comps)),
                )
            )
        clips.append(AnimationClip(name=name_, channels=tuple(channels_)))

    return SkeletonAsset(
        levels=_levels_from_parents(parents),
        names=tuple(names),
        parents=parents,
        rest_t=t,
        rest_r=r,
        rest_s=s,
        joints=joints,
        inverse_bind=inverse_bind,
        clips=tuple(clips),
        skin=skin,
    )


__all__ = [
    "INFLUENCES",
    "SKELETON_VERSION",
    "AnimationClip",
    "Channel",
    "SkeletonAsset",
    "SkinnedMesh",
    "global_poses",
    "import_skeleton",
    "normalize_weights",
    "read_skeleton",
    "sample_clip",
    "skin_matrices",
    "write_skeleton",
]
