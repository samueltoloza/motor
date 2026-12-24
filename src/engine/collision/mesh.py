"""Malla de colisión y clasificación por normal (L2) — subsistema 63, criterio `S1`.

Un triángulo de colisión no es un triángulo de render. Lo que importa aquí no es
su material ni sus UV: es **qué clase de superficie es**, porque de eso depende
qué consulta lo mira. Un cuerpo pregunta por su suelo, por su techo y por las
paredes que lo rodean, y son tres preguntas distintas sobre tres subconjuntos
distintos de la misma malla.

## La partición, y por qué se escribe con tres máscaras independientes

La clase sale de la componente Y de la normal: mirando hacia arriba es suelo,
hacia abajo es techo, y el resto es pared. Escribirlo es de una línea, y **la
forma de esa línea decide si el criterio que la vigila puede fallar**.

El panel de la Fase 20 lo midió sobre 202.000 normales, con 2.000 triángulos
cuya normal-Y cae **exactamente** en el umbral:

| forma | con `>` (sana) | con `>=` (saboteada) |
|---|---|---|
| `np.select` / `if-elif-else` | exhaustiva y disjunta | **exhaustiva y disjunta** |
| tres máscaras independientes | exhaustiva y disjunta | **2.000 en dos clases** |

Con `np.select` la partición es exhaustiva y disjunta **por construcción**: la
primera condición que se cumple gana y siempre hay rama final, así que el
criterio `S1` no puede suspender pase lo que pase. Es exactamente el modo de
fallo del subsistema 48 —un resultado acotado por construcción y un criterio con
rango dinámico nulo— y por eso **aquí la forma es normativa, no estilo**: cada
máscara se calcula desde `ny` sin mirar a las otras, y la partición se
**verifica**, no se supone.

`_classify` es pública a propósito, para que el banco pueda ejercitarla con su
umbral y su sabotaje sin reconstruir una malla entera.

## El umbral, y la banda donde la clasificación es frágil

`NORMAL_Y_FLOOR` es pequeño porque una pared perfectamente vertical tiene
`ny = 0` y cualquier ruido de teselación la saca de ahí: con un umbral grande,
una pared con 3° de inclinación pasaría a ser suelo y el cuerpo la subiría
andando. La malla publica **cuántos triángulos caen a menos de 1e-3 del umbral**
(`marginal_count`), que es la banda donde un cambio de última cifra reclasifica.
Sin publicarlo, «la partición es correcta» se lee como que esa banda no existe.

## Los degenerados se descartan, y se dice cuántos

Un triángulo de área nula no tiene normal. Si se deja pasar, su normal es el
vector cero, `|ny| = 0` cae por debajo del umbral y **acaba clasificado como
pared**: un candidato fantasma que nunca produce contacto y que la rejilla
indexa, consulta y descarta en todos los frames de la partida. Se retiran en la
construcción y su número se publica en `degenerate_dropped` — un dato de la
malla de entrada, no un detalle interno, porque un exportador que produzca miles
es un problema del asset y no del motor.
"""

import enum

import numpy as np

#: Umbral de la componente Y de la normal que separa suelo y techo de pared.
#:
#: Es pequeño **por seguridad de clasificación, no por precisión**: subirlo
#: convierte paredes casi verticales en suelos que se pueden subir andando, y
#: bajarlo convierte suelos casi planos en paredes contra las que el cuerpo
#: choca. La banda frágil se publica en `CollisionMesh.marginal_count`.
NORMAL_Y_FLOOR = 0.01

#: Media anchura de la banda alrededor del umbral que se declara frágil y se
#: publica. No participa en la clasificación: solo la mide.
MARGINAL_BAND = 1e-3


class SurfaceClass(enum.IntEnum):
    """Las tres clases de superficie. El orden es el del array `surface`."""

    FLOOR = 0
    WALL = 1
    CEILING = 2


class InconsistentClassification(RuntimeError):
    """La partición por normal no es exhaustiva y disjunta.

    Se lanza en la construcción con el recuento de triángulos mal clasificados.
    Es una guarda barata contra un defecto que, sin ella, sería mudo: un
    triángulo en dos clases lo ven dos consultas distintas, y un triángulo en
    ninguna es geometría que deja de existir para el motor sin que nada falle.
    """


def classify(normal_y: np.ndarray, threshold: float = NORMAL_Y_FLOOR) -> np.ndarray:
    """Tres máscaras booleanas independientes, en el orden de `SurfaceClass`.

    **No se usa `np.select` ni una cadena `if-elif-else`**, y el motivo está en
    el docstring del módulo: con esas formas la partición es exhaustiva y
    disjunta por construcción y el criterio `S1` deja de poder suspender.

    Cada máscara se calcula desde `normal_y` sin referirse a las otras. Que
    juntas cubran cada triángulo exactamente una vez es una **propiedad
    comprobable** de los tres operadores de comparación, y `CollisionMesh` la
    comprueba.
    """
    floor = normal_y > threshold
    wall = np.abs(normal_y) <= threshold
    ceiling = normal_y < -threshold
    return np.stack((floor, wall, ceiling))


class CollisionMesh:
    """Triángulos de colisión en SoA, clasificados y precomputados.

    Los arrays son `float32` C-contiguos y paralelos: el triángulo `i` es
    `v0[i]`, `v1[i]`, `v2[i]`, con su `normal[i]`, su `plane_d[i]`, su caja
    `bbox_xz[i]`, su rango `y_range[i]` y su clase `surface[i]`.

    El precómputo es lo que decide el coste de las consultas. La caja XZ es lo
    que la rejilla indexa; el rango Y es lo que permite descartar una celda
    entera sin mirar sus triángulos; y el plano evita reconstruirlo por consulta.
    """

    __slots__ = (
        "_bbox_xz",
        "_degenerate_dropped",
        "_marginal_count",
        "_normal",
        "_plane_d",
        "_surface",
        "_surface_ids",
        "_surface_params",
        "_v0",
        "_v1",
        "_v2",
        "_y_range",
    )

    def __init__(
        self,
        vertices: np.ndarray,
        faces: np.ndarray,
        *,
        threshold: float = NORMAL_Y_FLOOR,
        surface_ids: np.ndarray | None = None,
        surface_params: np.ndarray | None = None,
    ) -> None:
        """Construye la malla desde posiciones e índices.

        `vertices` es `(v, 3)` o `(v, k)` con `k >= 3` —las posiciones son las
        tres primeras columnas, que es justo la forma que devuelve
        `engine.assets.formats.MeshAsset`—, y `faces` es `(t, 3)` o un plano
        de `3t` elementos.
        """
        vertices = np.ascontiguousarray(vertices, dtype=np.float32)
        if vertices.ndim != 2 or vertices.shape[1] < 3:
            raise ValueError(f"vertices debe ser (v, k>=3), no {vertices.shape}")
        positions = vertices[:, :3]

        faces = np.asarray(faces)
        if faces.ndim == 1:
            if len(faces) % 3:
                raise ValueError(f"faces plano debe ser múltiplo de 3, no {len(faces)}")
            faces = faces.reshape(-1, 3)
        if faces.ndim != 2 or faces.shape[1] != 3:
            raise ValueError(f"faces debe ser (t, 3), no {faces.shape}")

        # **Por los dos lados.** Por arriba numpy ya lanza `IndexError`; por
        # abajo, un índice negativo **envuelve en silencio** y construye un
        # triángulo plausible pero equivocado, que la clasificación acepta, la
        # rejilla indexa y las consultas devuelven. Un buffer de índices firmado
        # que desborda produce exactamente eso.
        if len(faces) and (int(faces.min()) < 0 or int(faces.max()) >= len(positions)):
            raise ValueError(
                f"índices de cara fuera de rango [0, {len(positions)}): "
                f"min={int(faces.min())}, max={int(faces.max())}. Un índice negativo "
                f"envuelve al final del buffer y produce geometría equivocada sin fallar"
            )

        v0 = positions[faces[:, 0]]
        v1 = positions[faces[:, 1]]
        v2 = positions[faces[:, 2]]

        cross = np.cross(v1 - v0, v2 - v0)
        length = np.linalg.norm(cross, axis=1)

        # Los degenerados fuera **antes** de normalizar: dividir por cero
        # produciría normales NaN, y un NaN comparado con el umbral es False en
        # las tres máscaras, así que el triángulo caería en ninguna clase y la
        # guarda lo leería como defecto de la clasificación en vez de como lo
        # que es, un defecto del asset.
        alive = length > 0.0

        def channel(values, dtype):
            if values is None:
                return np.zeros(int(alive.sum()), dtype=dtype)
            data = np.asarray(values)
            if (
                data.shape != (len(faces),)
                or data.dtype.kind not in "iu"
                or np.any(data < 0)
                or np.any(data > np.iinfo(dtype).max)
            ):
                raise ValueError(f"se necesita un entero {dtype} por triángulo original")
            return data[alive].astype(dtype, copy=False)

        self._surface_ids = channel(surface_ids, np.uint8)
        self._surface_params = channel(surface_params, np.uint16)
        self._degenerate_dropped = int((~alive).sum())
        if self._degenerate_dropped:
            v0, v1, v2 = v0[alive], v1[alive], v2[alive]
            cross, length = cross[alive], length[alive]

        self._v0 = np.ascontiguousarray(v0, dtype=np.float32)
        self._v1 = np.ascontiguousarray(v1, dtype=np.float32)
        self._v2 = np.ascontiguousarray(v2, dtype=np.float32)
        self._normal = np.ascontiguousarray(cross / length[:, None], dtype=np.float32)

        # n·x + d = 0 con d = -n·v0. La altura del plano en (x, z) sale de
        # despejar y, que es exacto mientras |ny| > 0 — garantizado para suelos
        # y techos por su propia clase.
        self._plane_d = np.ascontiguousarray(
            -np.einsum("ij,ij->i", self._normal, self._v0), dtype=np.float32
        )

        stack = np.stack((self._v0, self._v1, self._v2))
        low = stack.min(axis=0)
        high = stack.max(axis=0)
        self._bbox_xz = np.ascontiguousarray(
            np.stack((low[:, 0], low[:, 2], high[:, 0], high[:, 2]), axis=1), dtype=np.float32
        )
        self._y_range = np.ascontiguousarray(
            np.stack((low[:, 1], high[:, 1]), axis=1), dtype=np.float32
        )

        # Los arrays se publican como «vista, no copia: no se escribe», y hasta
        # la revisión eso era un comentario y no un contrato: todos salían
        # escribibles. Un `setflags` lo convierte en contrato.
        for arr in (
            self._v0,
            self._v1,
            self._v2,
            self._normal,
            self._plane_d,
            self._surface_ids,
            self._surface_params,
            self._bbox_xz,
            self._y_range,
        ):
            arr.setflags(write=False)

        masks = classify(self._normal[:, 1], threshold)
        per_triangle = masks.sum(axis=0)
        if not np.all(per_triangle == 1):
            twice = int((per_triangle > 1).sum())
            never = int((per_triangle == 0).sum())
            raise InconsistentClassification(
                f"la partición por normal no es exhaustiva y disjunta: "
                f"{twice} triángulos en dos clases, {never} en ninguna"
            )
        self._surface = np.ascontiguousarray(np.argmax(masks, axis=0).astype(np.uint8))
        self._surface.setflags(write=False)
        self._marginal_count = int(
            (np.abs(np.abs(self._normal[:, 1]) - threshold) < MARGINAL_BAND).sum()
        )

    @property
    def surface_ids(self) -> np.ndarray:
        """Tipo físico por cara útil. La normal sigue decidiendo la clase."""
        return self._surface_ids

    @property
    def surface_params(self) -> np.ndarray:
        """Parámetro opaco del juego por cara útil."""
        return self._surface_params

    @property
    def count(self) -> int:
        """Triángulos vivos, ya sin los degenerados."""
        return len(self._surface)

    @property
    def v0(self) -> np.ndarray:
        """Primer vértice de cada triángulo. Vista, no copia: **no se escribe.**"""
        return self._v0

    @property
    def v1(self) -> np.ndarray:
        """Segundo vértice de cada triángulo. Vista, no copia."""
        return self._v1

    @property
    def v2(self) -> np.ndarray:
        """Tercer vértice de cada triángulo. Vista, no copia."""
        return self._v2

    @property
    def normal(self) -> np.ndarray:
        """Normal unitaria de cada triángulo, `(t, 3)`."""
        return self._normal

    @property
    def plane_d(self) -> np.ndarray:
        """Constante del plano: `n·x + d = 0`."""
        return self._plane_d

    @property
    def bbox_xz(self) -> np.ndarray:
        """Caja del triángulo proyectada en XZ: `(min_x, min_z, max_x, max_z)`.

        Es lo que la rejilla indexa, y la política de inserción que hace exacta
        la consulta a **una sola celda**: un triángulo entra en todas las celdas
        que corta esta caja. El panel lo verificó dos veces por separado — 0
        discrepancias en 40.000 consultas a tres tamaños de celda.
        """
        return self._bbox_xz

    @property
    def y_range(self) -> np.ndarray:
        """Extensión vertical de cada triángulo: `(min_y, max_y)`."""
        return self._y_range

    @property
    def surface(self) -> np.ndarray:
        """Clase de cada triángulo, valores de `SurfaceClass`."""
        return self._surface

    @property
    def degenerate_dropped(self) -> int:
        """Triángulos de área nula retirados en la construcción.

        Dato de la malla de entrada, no detalle interno: un exportador que
        produzca miles es un problema del asset, y sin este número nadie lo ve.
        """
        return self._degenerate_dropped

    @property
    def marginal_count(self) -> int:
        """Triángulos a menos de `MARGINAL_BAND` del umbral de clasificación.

        La banda donde un cambio de última cifra reclasifica. Se publica porque
        un criterio que dice «la partición es correcta» sin decir cuántos
        triángulos viven al borde se lee como si esa banda no existiera.
        """
        return self._marginal_count

    def of_class(self, surface: SurfaceClass) -> np.ndarray:
        """Índices de los triángulos de una clase, ascendentes."""
        return np.flatnonzero(self._surface == int(surface)).astype(np.int32)
