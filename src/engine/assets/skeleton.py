"""Esqueletos y clips de animación (subsistema 23a, criterio C13).

El **tercer tipo de asset** del motor, después de `mesh` y `texture`. Lee de un
`.glb` la jerarquía de nodos, las `inverseBindMatrices`, los `JOINTS_0`/
`WEIGHTS_0` de la malla y los canales de animación, y los cocina a un `.mskel`.

## Por qué el importador no puede limitarse a leer accessors

Un esqueleto no es una lista de matrices: es un **árbol**. La transformación de
un hueso es la de su padre compuesta con la suya, y esa composición es la parte
que el criterio C13 sabotea a propósito («ignorar la transformación de nodo
padre desplaza los huesos hijos de forma medible»). Leer los accessors es la
parte fácil y la que no falla.

Dos consecuencias de que sea un árbol, las dos con su guarda:

1. **Los nodos tienen que venir en orden topológico** para que componer poses
   sea un solo recorrido lineal sin recursión. glTF **no lo garantiza**, así que
   el importador reordena y guarda el orden. Sin reordenar, un hijo procesado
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

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from engine.assets.formats import AssetError

_SKEL_MAGIC = b"MOTORSKL"
_SKEL_HEADER = struct.Struct("<8sIII")  # magic, versión, nodos, joints
SKELETON_VERSION = 1

#: Máximo de huesos que influyen en un vértice. Es lo que fija glTF con un solo
#: set `JOINTS_0`, y subirlo significa leer `JOINTS_1` — otra fase.
INFLUENCIAS = 4

#: Interpolaciones admitidas. `CUBICSPLINE` no está y se rechaza a propósito.
_INTERPOLACIONES = ("LINEAR", "STEP")


@dataclass(slots=True, frozen=True)
class SkeletonAsset:
    """Jerarquía de huesos con su pose de reposo y sus matrices de bind.

    `padres` es `(n,)` int32 con −1 en las raíces, y **está en orden
    topológico**: `padres[i] < i` para todo `i`. Ese invariante es lo que
    permite componer poses con un solo bucle hacia delante, y hay un test que
    lo fija porque perderlo no lanza — produce huesos con un frame de retraso.
    """

    nombres: tuple[str, ...]
    padres: np.ndarray  # (n,) int32
    #: TRS local de reposo: traslación (n,3), rotación (n,4) xyzw, escala (n,3).
    reposo_t: np.ndarray
    reposo_r: np.ndarray
    reposo_s: np.ndarray
    #: Índices de nodo que son joints, en el orden del skin de glTF. Es el orden
    #: al que apuntan los `JOINTS_0` de la malla, y **no** es el de los nodos.
    joints: np.ndarray  # (j,) int32
    inverse_bind: np.ndarray  # (j,4,4) float32

    @property
    def nbytes(self) -> int:
        """Lo que ocupa en memoria. El servidor de assets lo suma para publicar
        `bytes_loaded`, así que un asset sin él no es un asset del motor."""
        return int(
            self.padres.nbytes
            + self.reposo_t.nbytes
            + self.reposo_r.nbytes
            + self.reposo_s.nbytes
            + self.joints.nbytes
            + self.inverse_bind.nbytes
        )

    @property
    def n_nodos(self) -> int:
        return len(self.padres)

    @property
    def n_joints(self) -> int:
        return len(self.joints)


@dataclass(slots=True, frozen=True)
class Canal:
    """Un canal de animación: qué nodo, qué propiedad, y sus llaves."""

    nodo: int
    ruta: str  # "translation" | "rotation" | "scale"
    tiempos: np.ndarray  # (k,) float32, crecientes
    valores: np.ndarray  # (k, 3) o (k, 4)
    interpolacion: str = "LINEAR"


@dataclass(slots=True, frozen=True)
class AnimationClip:
    nombre: str
    canales: tuple[Canal, ...] = field(default_factory=tuple)

    @property
    def duracion(self) -> float:
        """El tiempo del último fotograma clave de cualquier canal."""
        return max((float(c.tiempos[-1]) for c in self.canales if len(c.tiempos)), default=0.0)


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


def _matriz_trs(t: np.ndarray, r: np.ndarray, s: np.ndarray) -> np.ndarray:
    """TRS → matriz 4×4 fila-mayor, vectorizado sobre la primera dimensión.

    **Fila-mayor y con la traslación en la última FILA**, que es el convenio de
    `engine.render.camera` (`v @ (vista @ proj)`). El otro convenio da una
    matriz igual de válida cuyo producto sale traspuesto, y eso no lanza: coloca
    los huesos en sitios plausibles.
    """
    from engine.render.transform import a_matriz

    n = len(t)
    out = np.zeros((n, 4, 4), dtype=np.float32)
    out[:, 3, 3] = 1.0
    for i in range(n):
        # Escala y luego rotación, el MISMO orden que `transform.aplicar`.
        out[i, :3, :3] = (a_matriz(r[i]) * s[i][:, None]).T
    out[:, 3, :3] = t
    return out


def poses_globales(skel: SkeletonAsset, t=None, r=None, s=None) -> np.ndarray:
    """Matriz global `(n,4,4)` de cada nodo. Un solo bucle hacia delante.

    Sin `t`/`r`/`s` usa la pose de reposo. Componer con el padre es lo que este
    subsistema hace de verdad; el sabotaje declarado de C13 es saltárselo.
    """
    t = skel.reposo_t if t is None else np.asarray(t, dtype=np.float32)
    r = skel.reposo_r if r is None else np.asarray(r, dtype=np.float32)
    s = skel.reposo_s if s is None else np.asarray(s, dtype=np.float32)
    locales = _matriz_trs(t, r, s)
    globales = np.empty_like(locales)
    padres = skel.padres
    for i in range(len(padres)):
        p = int(padres[i])
        # `p < i` está garantizado por el orden topológico, así que `globales[p]`
        # ya está resuelta. Es la razón de ser de ese invariante.
        globales[i] = locales[i] if p < 0 else locales[i] @ globales[p]
    return globales


def matrices_de_piel(skel: SkeletonAsset, globales: np.ndarray) -> np.ndarray:
    """`(j,4,4)`: lo que el skinning multiplica por cada vértice.

    Es `inverse_bind @ global` para cada joint, y **en ese orden**. Al revés da
    una matriz que también existe y que deforma la malla hacia dentro de sí
    misma; es el error clásico y no lanza.
    """
    return np.matmul(skel.inverse_bind, globales[skel.joints]).astype(np.float32)


def muestrear(clip: AnimationClip, skel: SkeletonAsset, tiempo: float):
    """Evalúa el clip en `tiempo`. Devuelve `(t, r, s)` locales `(n,·)`.

    Arranca de la pose de **reposo** y solo pisa lo que el clip anima: un clip
    que solo rota un brazo no debe teletransportar el resto del cuerpo al
    origen, que es lo que pasa si se parte de ceros.
    """
    t = skel.reposo_t.copy()
    r = skel.reposo_r.copy()
    s = skel.reposo_s.copy()
    destino = {"translation": t, "rotation": r, "scale": s}
    for canal in clip.canales:
        col = destino.get(canal.ruta)
        if col is None:
            continue
        col[canal.nodo] = _muestrear_canal(canal, tiempo)
    return t, r, s


def _muestrear_canal(canal: Canal, tiempo: float) -> np.ndarray:
    tiempos = canal.tiempos
    if len(tiempos) == 0:
        raise AssetError(f"canal de {canal.ruta} sin fotogramas clave")
    if len(tiempos) == 1 or tiempo <= tiempos[0]:
        return canal.valores[0]
    if tiempo >= tiempos[-1]:
        return canal.valores[-1]
    # `side="right"` y luego −1: da el índice del fotograma ANTERIOR o igual.
    i = int(np.searchsorted(tiempos, tiempo, side="right")) - 1
    if canal.interpolacion == "STEP":
        return canal.valores[i]
    t0, t1 = float(tiempos[i]), float(tiempos[i + 1])
    u = (tiempo - t0) / (t1 - t0)
    a, b = canal.valores[i], canal.valores[i + 1]
    if canal.ruta == "rotation":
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


def _orden_topologico(padres_crudos: list[int]) -> list[int]:
    """Orden en que `padres[i] < i`. Detecta ciclos en vez de colgarse."""
    n = len(padres_crudos)
    profundidad = [-1] * n
    for i in range(n):
        cadena = []
        j = i
        while j >= 0 and profundidad[j] < 0:
            if j in cadena:
                raise AssetError(f"ciclo en la jerarquía de nodos, en el nodo {j}")
            cadena.append(j)
            j = padres_crudos[j]
        base = 0 if j < 0 else profundidad[j] + 1
        for k, nodo in enumerate(reversed(cadena)):
            profundidad[nodo] = base + k
    # Estable por índice dentro de cada profundidad: dos importaciones del mismo
    # fichero tienen que dar el mismo orden, o el `.mskel` deja de ser función
    # de su fuente y la caché por contenido miente.
    return sorted(range(n), key=lambda i: (profundidad[i], i))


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

    padres_crudos = [-1] * n
    for i, nodo in enumerate(nodos):
        for hijo in nodo.get("children", ()):
            if not 0 <= hijo < n:
                raise AssetError(f"el nodo {i} declara un hijo fuera de rango: {hijo}")
            if padres_crudos[hijo] != -1:
                raise AssetError(f"el nodo {hijo} tiene dos padres ({padres_crudos[hijo]} y {i})")
            padres_crudos[hijo] = i

    orden = _orden_topologico(padres_crudos)
    nuevo = {viejo: i for i, viejo in enumerate(orden)}

    nombres, padres = [], np.empty(n, dtype=np.int32)
    t = np.zeros((n, 3), dtype=np.float32)
    r = np.zeros((n, 4), dtype=np.float32)
    r[:, 3] = 1.0
    s = np.ones((n, 3), dtype=np.float32)
    for i, viejo in enumerate(orden):
        nodo = nodos[viejo]
        nombres.append(nodo.get("name", f"nodo{viejo}"))
        p = padres_crudos[viejo]
        padres[i] = -1 if p < 0 else nuevo[p]
        if "matrix" in nodo:
            raise AssetError(
                f"el nodo {viejo} usa `matrix` en vez de TRS; v1 no la descompone "
                "(descomponer una matriz con cizalla no tiene solución única)"
            )
        if "translation" in nodo:
            t[i] = np.asarray(nodo["translation"], dtype=np.float32)
        if "rotation" in nodo:
            r[i] = np.asarray(nodo["rotation"], dtype=np.float32)
        if "scale" in nodo:
            s[i] = np.asarray(nodo["scale"], dtype=np.float32)

    joints = np.array([nuevo[j] for j in skin["joints"]], dtype=np.int32)
    if "inverseBindMatrices" in skin:
        crudas = read_accessor(gltf, binary, skin["inverseBindMatrices"])
        # glTF guarda las matrices en COLUMNA-mayor; el motor trabaja en
        # fila-mayor con la traslación en la última fila. La traspuesta no es
        # cosmética: sin ella los huesos salen colocados y **girados**.
        inverse_bind = crudas.reshape(-1, 4, 4).astype(np.float32).transpose(0, 2, 1).copy()
    else:
        inverse_bind = np.tile(np.eye(4, dtype=np.float32), (len(joints), 1, 1))
    if len(inverse_bind) != len(joints):
        raise AssetError(f"{len(inverse_bind)} inverseBindMatrices para {len(joints)} joints")

    skel = SkeletonAsset(
        nombres=tuple(nombres),
        padres=padres,
        reposo_t=t,
        reposo_r=r,
        reposo_s=s,
        joints=joints,
        inverse_bind=inverse_bind,
    )
    return skel, _leer_clips(gltf, binary, nuevo), _leer_pesos(gltf, binary)


def _leer_clips(gltf: dict, binary, nuevo: dict[int, int]) -> tuple[AnimationClip, ...]:
    clips = []
    for k, anim in enumerate(gltf.get("animations") or ()):
        muestreadores = anim.get("samplers") or []
        canales = []
        for ch in anim.get("channels") or ():
            destino = ch.get("target") or {}
            ruta = destino.get("path")
            if ruta == "weights":
                continue  # morph targets: declarado fuera de alcance
            nodo = destino.get("node")
            if nodo is None:
                continue  # canal sin destino: la spec lo permite y no anima nada
            m = muestreadores[ch["sampler"]]
            interp = m.get("interpolation", "LINEAR")
            if interp not in _INTERPOLACIONES:
                raise AssetError(
                    f"interpolación {interp} no soportada; aproximarla con LINEAR daría "
                    "una animación que casi está bien, que es peor que una que falla"
                )
            from engine.assets.gltf import read_accessor

            tiempos = read_accessor(gltf, binary, m["input"]).reshape(-1).astype(np.float32)
            valores = read_accessor(gltf, binary, m["output"]).astype(np.float32)
            if len(tiempos) != len(valores):
                raise AssetError(
                    f"canal de {ruta}: {len(tiempos)} tiempos contra {len(valores)} valores"
                )
            if len(tiempos) > 1 and not np.all(np.diff(tiempos) > 0):
                raise AssetError(f"canal de {ruta}: los tiempos no son estrictamente crecientes")
            canales.append(
                Canal(
                    nodo=nuevo[nodo],
                    ruta=ruta,
                    tiempos=tiempos,
                    valores=valores,
                    interpolacion=interp,
                )
            )
        clips.append(AnimationClip(nombre=anim.get("name", f"clip{k}"), canales=tuple(canales)))
    return tuple(clips)


def _leer_pesos(gltf: dict, binary) -> SkinnedMesh | None:
    from engine.assets.gltf import read_accessor

    for malla in gltf.get("meshes") or ():
        for prim in malla.get("primitives") or ():
            attrs = prim.get("attributes") or {}
            if "JOINTS_0" not in attrs or "WEIGHTS_0" not in attrs:
                continue
            j = read_accessor(gltf, binary, attrs["JOINTS_0"]).astype(np.uint16)
            w = read_accessor(gltf, binary, attrs["WEIGHTS_0"]).astype(np.float32)
            if j.shape != w.shape or j.shape[1] != INFLUENCIAS:
                raise AssetError(f"JOINTS_0 {j.shape} y WEIGHTS_0 {w.shape}: se esperaba (v, 4)")
            return SkinnedMesh(joints=np.ascontiguousarray(j), weights=np.ascontiguousarray(w))
    return None


def normalizar_pesos(pesos: np.ndarray) -> np.ndarray:
    """Cada fila suma 1. **No se hace en la importación**, y es deliberado.

    C14 sabotea con «pesos sin normalizar», y un importador que normalice por su
    cuenta haría ese sabotaje irreproducible: el defecto quedaría tapado por el
    importador en vez de detectado por el criterio. Normaliza quien construye la
    pose, y el fichero conserva lo que el artista exportó.
    """
    pesos = np.asarray(pesos, dtype=np.float32)
    suma = pesos.sum(axis=1, keepdims=True)
    return np.divide(pesos, suma, out=np.zeros_like(pesos), where=suma > 1e-8)


# ── formato cocinado ──────────────────────────────────────────────────────


def write_skeleton(path: Path, skel: SkeletonAsset) -> int:
    """Escribe un `.mskel`. Los nombres van al final, en UTF-8 con longitud."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    nombres = b"".join(
        len(b).to_bytes(2, "little") + b for b in (n.encode("utf-8") for n in skel.nombres)
    )
    with tmp.open("wb") as out:
        out.write(_SKEL_HEADER.pack(_SKEL_MAGIC, SKELETON_VERSION, skel.n_nodos, skel.n_joints))
        for a in (
            skel.padres,
            skel.reposo_t,
            skel.reposo_r,
            skel.reposo_s,
            skel.joints,
            skel.inverse_bind,
        ):
            out.write(np.ascontiguousarray(a).tobytes())
        out.write(nombres)
    tmp.replace(path)
    return path.stat().st_size


def read_skeleton(path: Path) -> SkeletonAsset:
    crudo = path.read_bytes()
    magic, version, n, j = _SKEL_HEADER.unpack_from(crudo, 0)
    if magic != _SKEL_MAGIC:
        raise AssetError(f"{path.name} no es un .mskel (magic {magic!r})")
    if version != SKELETON_VERSION:
        raise AssetError(
            f"{path.name} es versión {version} y este motor lee la {SKELETON_VERSION}. "
            "Borra .motor/cooked para re-cocinar."
        )
    off = _SKEL_HEADER.size

    def leer(dtype, forma):
        nonlocal off
        cuantos = int(np.prod(forma))
        a = np.frombuffer(crudo, dtype, cuantos, off).reshape(forma).copy()
        off += a.nbytes
        return a

    padres = leer(np.int32, (n,))
    t = leer(np.float32, (n, 3))
    r = leer(np.float32, (n, 4))
    s = leer(np.float32, (n, 3))
    joints = leer(np.int32, (j,))
    inverse_bind = leer(np.float32, (j, 4, 4))
    nombres = []
    for _ in range(n):
        largo = int.from_bytes(crudo[off : off + 2], "little")
        off += 2
        nombres.append(crudo[off : off + largo].decode("utf-8"))
        off += largo
    return SkeletonAsset(
        nombres=tuple(nombres),
        padres=padres,
        reposo_t=t,
        reposo_r=r,
        reposo_s=s,
        joints=joints,
        inverse_bind=inverse_bind,
    )


__all__ = [
    "INFLUENCIAS",
    "SKELETON_VERSION",
    "AnimationClip",
    "Canal",
    "SkeletonAsset",
    "SkinnedMesh",
    "import_skeleton",
    "matrices_de_piel",
    "muestrear",
    "normalizar_pesos",
    "poses_globales",
    "read_skeleton",
    "write_skeleton",
]
