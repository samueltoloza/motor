"""Plataformas móviles y transporte (L2) — subsistema 66, criterio `S7`.

Una plataforma es una malla con transformada propia. Consultarla **no** exige
reindexar sus triángulos: se transforma el punto de consulta a su espacio local
por la inversa de su matriz y se devuelve el resultado al mundo.

El panel de la Fase 20 lo midió, y gana por dos motivos distintos:

| triángulos | local | reinsertar | cociente |
|---|---|---|---|
| 128 | 0,1834 ms | 0,5216 ms | **2,95×** |
| 2.048 | 0,2064 | 1,3393 | **6,63×** |
| 32.768 | 0,7745 | 19,9999 | **28,31×** |

Reinsertar no pierde por la matemática: **el 93 % de su coste es reconstruir el
índice**. Y el camino local es además **2,4× más preciso a 10 km del origen**,
porque en espacio local las coordenadas no crecen (1,087e-01 contra 2,585e-01 de
error contra una referencia float64). A 100 km float32 se rompe para los dos.

## El lote por instancia: medido, prometido y NO implementado

Una plataforma consultada por su cuenta cuesta ~197 µs con **un solo cuerpo**:
el 20 % del listón entero de `S6`, gastado en lanzar numpy y no en trabajar. El
panel midió que agrupar las instancias que comparten malla en una sola consulta
da **×39,81 con 64 plataformas** (7,8205 ms → 0,2144), con candidatos idénticos.

**Aquí se consulta una vez por instancia, y hay que decirlo así.** La primera
versión de este módulo construía un `by_grid` que agrupaba las instancias y
luego iteraba el grupo llamando una vez por cada una: el agrupamiento era código
muerto y este docstring afirmaba la ganancia. Dos revisores lo cazaron por
separado —64 instancias con la misma rejilla producían 64 llamadas—, y el
`by_grid` se ha retirado en vez de dejar una estructura que hace creer lo
contrario.

Implementarlo de verdad es trabajo con su propio criterio: transformar los
cuerpos al local de cada instancia, concatenar y consultar una vez. Queda
**declarado como deuda de la fase**, con su número delante.

## El caso de dos plataformas no es de consulta: es de transporte

Y ahí no hay una respuesta correcta que descubrir, hay una **política que
declarar**. Con un cuerpo tocando dos placas, 600 frames:

| configuración | acumular | promediar | no transportar | **fuente única** |
|---|---|---|---|---|
| traslaciones opuestas | pierde el apoyo | pierde | pierde | **apoyado** |
| misma traslación | **16,7 cm** de deslizamiento | 0,000 | −20,087 m | **0,000** |
| una gira, otra traslada | **402,409 m** | **456,333 m** | sin apoyo | **3,834 m** |
| plataforma + suelo estático | monta | **4,150 m: ni una cosa ni otra** | se queda | **monta** |

Los 402 metros en diez segundos son realimentación positiva: el delta rotacional
crece con el radio, el cuerpo se aleja del eje, el delta crece más.

**La política, declarada:** manda **una sola fuente**, la del contacto de soporte
más alto; el mundo estático es una fuente más con delta cero; el empate se rompe
por identificador estable menor; y la resolución de penetración es **siempre
unificada** sobre la unión de todas las fuentes.

Lo MEDIDO es que *cualquier* política de elección única bate a *cualquier*
política de acumulación. Que «el más alto» bata a «el primero» es **hipótesis
declarada**: con esfera de radio 0,5 el contacto doble solo sobrevive mientras el
escalón entre placas es menor de ~2 mm, así que el banco no los pudo separar. El
argumento para «el más alto» es de autoría —no depender del orden en que el nivel
enumera sus plataformas—, no de medida.

## La resolución secuencial deja un rastro que nadie mide

Resolver contra una plataforma y luego contra otra, o al revés:

| inclinación | residual unificada | residual A→B | residual B→A | **diferencia de posición** |
|---|---|---|---|---|
| 0,15 rad | 0,0000 mm | 0,0000 mm | 0,0000 mm | **0,12634 m** |
| 0,35 rad | 0,0000 mm | 0,0000 mm | 0,0000 mm | **0,12231 m** |

**12,6 cm de dependencia del orden con penetración residual exactamente cero.**
Un criterio de penetración no puede verlo: la penetración está resuelta en las
tres variantes. Por eso `S7c` lleva un brazo de permutación.

## Lo que queda fuera, declarado

**Solo transformadas rígidas.** Con escala no uniforme la esfera del cuerpo deja
de ser esfera en espacio local y toda la equivalencia de este módulo se rompe. Es
supuesto declarado del panel, no hallazgo: nadie lo midió.
"""

import dataclasses
import math
from copy import copy

import numpy as np

from engine.collision.brute import closest_point_triangle
from engine.collision.grid import TriangleGrid
from engine.collision.mesh import CollisionMesh
from engine.collision.resolve import (
    BODY_RADIUS,
    RESOLVE_PASSES,
    SUPPORT_SKIN,
    V_MAX,
    V_MAX_FALL,
    ScalarCollider,
    clamp_velocity,
    rho,
    substeps_for,
)

#: Componente Y mínima de la dirección de salida para que un contacto sostenga.
#: Una pared no transporta: empuja.
#:
#: **Es el valor POR DEFECTO, no una constante del motor**, y esa distinción la
#: obligó el panel de la Fase 22. El símbolo estaba exportado en `__all__` y
#: reasignarlo **no hacía nada** —el nombre público es una copia del enlace—, así
#: que prometía un mando que no estaba conectado: la misma clase de defecto que
#: el `by_grid` muerto que la Fase 20 retiró.
#:
#: **Ahora sí lo es**, y en dos sitios que hubo que arreglar juntos. La revisión
#: de la Fase 22 levantó que el arreglo anterior dejaba la trampa puesta: había
#: un parámetro que funcionaba y una constante pública que no, y un test que
#: **consagraba** la constante rota en vez de retirarla. Un defecto con test
#: propio es un defecto permanente.
#:
#: 1. El valor por omisión se resuelve **en la llamada** (`support_ny=None`) y no
#:    en la firma, que era lo que ataba el enlace al importar el módulo.
#: 2. `engine.collision` **deja de re-exportarlo**. Un nombre re-exportado es una
#:    copia del enlace por construcción, así que esa segunda copia no se puede
#:    arreglar: sólo se puede quitar. Quien lo necesite lo lee de
#:    `engine.collision.dynamic`, que es donde vive y donde sí es un mando.
#:
#: **Lo que este número NO decide, medido:** si una pendiente te sostiene para
#: andar. Cruzar los 60° mueve el desplazamiento de un cuerpo de 4,2986 a
#: 4,4122 m en 60 frames, o sea nada. Lo que gobierna es **quién te transporta**
#: en una plataforma móvil y contra qué contacto desliza `step` la velocidad.
#: El motor no tiene regla de pendiente andable, y el juego la escribe encima
#: del ángulo que `SupportContact` publica.
SUPPORT_NY = 0.5

#: Por debajo de esta diferencia de altura, dos soportes empatan y decide el
#: identificador. **Declararlo es la mitad de la política**: sin él, el ganador
#: lo decide el ruido de float32 y el resultado cambia entre frames idénticos.
SUPPORT_EPS_Y = 1e-4

#: Umbral de la componente Y de la normal por encima del cual una pendiente es
#: **andable**: por debajo, el cuerpo resbala. `cos(30 grados)`, que es el mismo
#: que usa `mario_floor_is_steep` en la referencia.
#:
#: **Es un umbral DISTINTO de `SUPPORT_NY`, y confundirlos deja al motor sin
#: topografia.** `SUPPORT_NY` (0,5 = 60 grados) decide si el suelo te SOSTIENE;
#: este decide si te deja QUIETO. Con un solo umbral a 60 grados una cuesta de
#: 45 se anda igual que un suelo llano, y medido: el cuerpo subia 80 grados
#: andando.
WALKABLE_NY = 0.8660254

#: Coeficiente de rozamiento por omision del producto. Aguanta pendientes de
#: hasta `atan(0,30) = 16,7 grados` sin que el cuerpo se mueva solo, que es
#: donde la referencia empieza a poner cuestas resbaladizas.
DEFAULT_FRICTION = 0.30


#: Identificador de la fuente estática. Menor que cualquier plataforma, así que
#: en un empate exacto gana el mundo, que es el que no se mueve.
STATIC_SOURCE = -1


#: Cuanto puede desviarse de la vertical el eje Y de una fuente antes de que una
#: capsula deje de ser una capsula en su espacio local. Ver `_check_upright`.
_UPRIGHT_EPS = 1e-5


@dataclasses.dataclass(frozen=True, slots=True)
class SurfacePhysics:
    """Coeficiente de Coulomb y coseno del límite de pendiente andable."""

    friction: float
    walkable_ny: float = WALKABLE_NY

    def __post_init__(self) -> None:
        if not math.isfinite(self.friction) or self.friction < 0 or not 0 <= self.walkable_ny <= 1:
            raise ValueError("rozamiento finito no negativo y umbral entre 0 y 1 requeridos")


@dataclasses.dataclass(frozen=True, slots=True)
class SupportContact:
    """El contacto que sostiene a un cuerpo. **Una definición, no cuatro.**

    El panel de la Fase 22 midió que el motor tenía cuatro nociones de apoyo
    distintas y que el juego usaba la peor:

    - `find_floor` — punto, contención XZ, y devuelve FLOOR **hasta 89,43°**.
    - `DynamicWorld.support` — geométrica y correcta, pero publicaba solo el
      identificador de la fuente y **nunca el ángulo**.
    - `_deepest_contact` — geométrica pura, sin clase ni ángulo.
    - `abs(v[1]) < 0.6` en el slice — el que de verdad decidía si se podía
      saltar, y que dice «apoyado» **en el vértice del salto** y durante 9
      frames de caída por un voladizo.

    El motor **ya calculaba** este contacto y lo tiraba. Esto lo publica.

    `normal` es la **dirección de salida** normalizada, que para un contacto que
    sostiene apunta hacia arriba; es la misma que `step` usa para deslizar la
    velocidad, no una normal de triángulo recalculada aparte.
    """

    source: int
    normal: tuple[float, float, float]
    point: tuple[float, float, float]
    distance: float
    triangle: int = -1
    surface_id: int = 0
    surface_param: int = 0
    walkable_ny: float = WALKABLE_NY
    friction: float = 0.0

    @property
    def slope_deg(self) -> float:
        """Inclinación de la superficie de apoyo, en grados desde la horizontal."""
        return math.degrees(math.acos(max(-1.0, min(1.0, self.normal[1]))))

    @property
    def walkable(self) -> bool:
        """Si esta pendiente deja al cuerpo **quieto** o lo hace resbalar.

        ## Por qué el umbral lo pone ahora el motor, y en la Fase 22 no

        El docstring de `slope_deg` decía «el motor la reporta; el umbral de lo
        andable lo pone el juego», y eso era coherente mientras el motor no
        tuviera física de pendiente. Con el rozamiento del subsistema 85 la
        tiene: `_apply_friction` **necesita** saber dónde deja de agarrar, y si
        el juego tuviera su propio umbral habría **dos fuentes de verdad** — el
        motor frenando con una y el juego decidiendo con otra.

        La referencia lo resuelve igual: `mario_floor_is_steep` vive en el motor
        (`src/game/mario.c`) y las acciones lo **leen**. Lo que sigue siendo del
        juego es qué hacer con la respuesta.

        Ojo a la diferencia con `SUPPORT_NY`, que decide si el suelo te
        **sostiene**: por encima de 60° no hay ni contacto de apoyo. Este otro
        decide, entre los que te sostienen, cuáles te dejan quieto.
        """
        return self.normal[1] >= self.walkable_ny

    @property
    def is_static(self) -> bool:
        return self.source == STATIC_SOURCE


def rigid(rotation: np.ndarray | None = None, translation=(0.0, 0.0, 0.0)) -> np.ndarray:
    """Matriz 4×4 rígida a partir de una rotación y una traslación."""
    m = np.eye(4, dtype=np.float64)
    if rotation is not None:
        m[:3, :3] = rotation
    m[:3, 3] = translation
    return m


def rotation_y(angle: float) -> np.ndarray:
    """Rotación alrededor del eje vertical. El caso normativo del banco."""
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def invert_rigid(m: np.ndarray) -> np.ndarray:
    """Inversa de una transformada rígida, analítica.

    `[R|t]⁻¹ = [Rᵀ | −Rᵀt]`. Se hace así y no con `np.linalg.inv` porque es
    exacta para una rígida, cuesta una fracción, y **no puede degenerar**: una
    inversa numérica de una matriz casi singular produciría una consulta en un
    espacio local deformado sin que nada fallara.
    """
    out = np.eye(4, dtype=np.float64)
    r_t = m[:3, :3].T
    out[:3, :3] = r_t
    out[:3, 3] = -r_t @ m[:3, 3]
    return out


class NotRigid(ValueError):
    """La transformada no es rígida y este módulo solo sabe invertir rígidas."""


def _require_rigid(m: np.ndarray | None, *, tolerance: float = 1e-6) -> None:
    """Comprueba `R·Rᵀ ≈ I`. Barato, y fuera del camino caliente.

    El módulo declaraba «solo transformadas rígidas» como **supuesto sin medir**.
    La revisión lo midió: con una escala de 2× en X, `m @ invert_rigid(m)` no es
    la identidad y la ida y vuelta de un punto a 3 m deja **6 m de error** — con
    todo el módulo devolviendo números plausibles y sin una sola queja. Un
    supuesto declarado sin guarda es un corruptor esperando a que alguien escale
    una plataforma en el editor.

    Las rígidas con reflexión (det = −1) **se admiten**: se invierten bien, y
    rechazarlas sería más estricto que el problema.
    """
    if m is None:
        return
    m = np.asarray(m, dtype=np.float64)
    if m.shape != (4, 4):
        raise NotRigid(f"la transformada debe ser 4x4, no {m.shape}")
    if not np.isfinite(m).all() or not np.array_equal(m[3], (0, 0, 0, 1)):
        raise NotRigid("la matriz debe ser finita y afín")
    r = m[:3, :3]
    residuo = float(np.max(np.abs(r @ r.T - np.eye(3))))
    if residuo > tolerance:
        raise NotRigid(
            f"la transformada no es rigida: |R·Rt - I| = {residuo:.3e} > {tolerance:.0e}. "
            f"Con escala, la esfera del cuerpo deja de ser esfera en espacio local y "
            f"toda la equivalencia local-mundo de este modulo se rompe en silencio"
        )


def _apply(m: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Transforma puntos `(n, 3)` por una matriz 4×4."""
    return np.ascontiguousarray(
        (points.astype(np.float64) @ m[:3, :3].T + m[:3, 3]), dtype=np.float32
    )


def _direccion_de(positions: np.ndarray, contacto):
    """De `(rows, point, normal, dist2, source)` a `(rows, dirección unitaria)`.

    La dirección de salida es `(p − q)/|p − q|`, y la normal del triángulo solo
    cuando el centro cae exactamente sobre la superficie y aquella es indefinida.
    """
    if contacto is None:
        return None
    rows, point, normal, dist2, _ = contacto
    delta = positions[rows] - point
    dist = np.sqrt(dist2)
    seguro = dist > 0
    direction = np.where(seguro[:, None], delta / np.where(seguro, dist, 1.0)[:, None], normal)
    return rows, direction.astype(np.float32)


class DynamicMesh:
    """Una malla indexada con su transformada propia y su delta del frame.

    El índice se construye **una vez**, en espacio local, y no se vuelve a tocar
    aunque la plataforma recorra el nivel entero. Lo que cambia es la matriz.
    """

    __slots__ = ("_grid", "_previous", "_source_id", "_transform")

    def __init__(self, grid: TriangleGrid, source_id: int, transform: np.ndarray | None = None):
        if source_id < 0:
            raise ValueError(
                f"el identificador {source_id} choca con STATIC_SOURCE: los empates "
                "de soporte se rompen por identificador y el mundo estático tiene el menor"
            )
        self._grid = grid
        self._source_id = int(source_id)
        _require_rigid(transform)
        self._transform = (
            np.eye(4, dtype=np.float64)
            if transform is None
            else np.array(transform, dtype=np.float64)
        )
        self._previous = self._transform.copy()

    @property
    def grid(self) -> TriangleGrid:
        return self._grid

    @property
    def source_id(self) -> int:
        return self._source_id

    @property
    def transform(self) -> np.ndarray:
        return self._transform

    @classmethod
    def bake_affine(cls, grid: TriangleGrid, source_id: int, matrix):
        """Hornear escala y cizalla una vez. Los movimientos siguientes son rígidos."""
        affine = np.asarray(matrix, dtype=np.float64)
        if (
            affine.shape != (4, 4)
            or not np.isfinite(affine).all()
            or not np.array_equal(affine[3], (0, 0, 0, 1))
        ):
            raise ValueError("se requiere una matriz afín finita")
        linear = affine[:3, :3]
        if np.linalg.matrix_rank(linear) != 3:
            raise ValueError("transformación singular")
        mesh = grid.mesh
        vertices = np.stack((mesh.v0, mesh.v1, mesh.v2), axis=1).reshape(-1, 3)
        vertices = (vertices @ linear.T).astype(np.float32)
        if not np.isfinite(vertices).all():
            raise ValueError("vértices fuera de rango")
        faces = np.arange(len(vertices)).reshape(-1, 3)
        if np.linalg.slogdet(linear)[0] < 0:
            faces = faces[:, ::-1]
        with np.errstate(over="ignore", invalid="ignore", under="ignore", divide="ignore"):
            baked = CollisionMesh(
                vertices, faces, surface_ids=mesh.surface_ids, surface_params=mesh.surface_params
            )
        lengths = np.linalg.norm(baked.normal.astype(np.float64), axis=1)
        if not np.allclose(lengths, 1, rtol=1e-6, atol=0):
            raise ValueError("escala fuera del rango de las normales de la malla")
        if baked.count != mesh.count:
            raise ValueError("la transformación colapsa triángulos")
        return cls(TriangleGrid(baked), source_id, rigid(translation=affine[:3, 3]))

    def set_transform(self, matrix: np.ndarray) -> None:
        """Mueve la plataforma. La anterior se guarda para el delta del frame."""
        _require_rigid(matrix)
        self._previous = self._transform
        self._transform = np.array(matrix, dtype=np.float64)

    def delta(self) -> np.ndarray:
        """`T_nueva · T_anterior⁻¹`: la rígida que lleva del frame pasado a éste.

        **Ésta es la operación del transporte, y no integrar `v + ω×r`.** Las dos
        coinciden en el límite de paso cero y difieren en un frame real: el panel
        midió que integrar por Euler deja **6,82 cm** de deriva a 1,5 m del eje y
        **10,22 cm** a 1,9 m, contra 0,013 mm de la transformada. Es el sabotaje
        2 de `S7a`, y es el error que una implementación honesta comete.
        """
        return self._transform @ invert_rigid(self._previous)

    def consume_delta(self) -> None:
        """Cierra el frame: el delta ya aplicado deja de existir.

        **Sin esto el delta es pegajoso**, y lo encontraron dos revisores por
        separado: `_previous` solo se movía en `set_transform`, pero `step`
        transporta *cada* frame. Un juego que solo llame `set_transform` cuando
        la plataforma se mueve de verdad —un ascensor que para, una plataforma
        en el extremo de su recorrido, una dormida por LOD— seguía aplicando el
        último delta indefinidamente: **un metro de movimiento se convertía en
        cinco** en cinco frames, sin excepción y sin contador.

        El slice no lo vio porque llama `set_transform` los 1.200 frames, y los
        bancos de `S7` tampoco porque mueven la plataforma en todos.
        """
        self._previous = self._transform


class _Contacts:
    """Contactos de un cuerpo contra una fuente, en espacio de mundo."""

    __slots__ = ("dist2", "normal", "point", "rows", "source", "tri")

    def __init__(self, rows, tri, point, normal, dist2, source):
        self.rows = rows
        self.tri = tri
        self.point = point
        self.normal = normal
        self.dist2 = dist2
        self.source = source


def _contacts_against(
    grid: TriangleGrid,
    world_points: np.ndarray,
    reach: float,
    *,
    to_local: np.ndarray | None,
    to_world: np.ndarray | None,
    source: int,
    owner: np.ndarray | None = None,
):
    """Contactos de los puntos contra una malla, devueltos en mundo.

    Si hay transformada, la consulta se hace en local —donde el índice vive— y
    solo el resultado vuelve al mundo. La normal se transforma por la rotación,
    que para una rígida es su propia inversa traspuesta.

    **`reach` es el alcance del soporte, no el radio del cuerpo**, y la
    diferencia costó cinco criterios en rojo. Un cuerpo posado sobre una placa
    está a distancia exactamente `radius`, así que un filtro `dist < radius` lo
    descarta: no hay contacto, no hay soporte, y **el cuerpo no viaja con la
    plataforma**. La piel de `SUPPORT_SKIN` existe justamente para incluir al
    que está apoyado sin penetrar, y aplicarla después de este filtro es
    aplicarla a un conjunto del que ya se había caído. Quien resuelve penetración
    vuelve a filtrar por `radius`; quien decide el soporte, no.
    """
    local = world_points if to_local is None else _apply(to_local, world_points)
    mesh = grid.mesh
    pairs, tri = grid.candidates_in_box(local[:, 0], local[:, 2], reach)
    if len(tri) == 0:
        return None

    y = local[pairs, 1]
    near = (mesh.y_range[tri, 0] - reach <= y) & (mesh.y_range[tri, 1] + reach >= y)
    pairs, tri = pairs[near], tri[near]
    if len(tri) == 0:
        return None

    q_local = closest_point_triangle(local[pairs], mesh.v0[tri], mesh.v1[tri], mesh.v2[tri])
    delta_local = local[pairs] - q_local
    dist2 = np.einsum("ij,ij->i", delta_local, delta_local)
    hit = dist2 <= np.float32(reach) ** 2
    if not np.any(hit):
        return None
    pairs, tri, q_local, dist2 = pairs[hit], tri[hit], q_local[hit], dist2[hit]

    if to_world is None:
        q_world = q_local
        n_world = mesh.normal[tri]
    else:
        q_world = _apply(to_world, q_local)
        n_world = np.ascontiguousarray(
            mesh.normal[tri].astype(np.float64) @ to_world[:3, :3].T, dtype=np.float32
        )
    rows = pairs if owner is None else owner[pairs]
    return _Contacts(rows, tri, q_world, n_world, dist2, source)


# Límite de posiciones locales. Un cuerpo conserva el orden de sus candidatos.
_BATCH_POINTS = 16384


def _instance_contacts(grid, instances, positions, reach):
    """Una consulta para el producto instancias por cuerpos, en orden de instancia."""
    count = len(positions)
    transforms = np.stack([item.transform for item in instances])
    rotations = transforms[:, :3, :3]
    offsets = transforms[:, :3, 3]
    # El mismo orden aritmético que invert_rigid y _apply, incluidos los
    # intermedios dobles para las traslaciones grandes.
    translations = -rotations.transpose(0, 2, 1) @ offsets[:, :, None]
    local = (positions.astype(np.float64) @ rotations + translations.transpose(0, 2, 1)).astype(
        np.float32
    )
    contacts = _contacts_against(
        grid, local.reshape(-1, 3), reach, to_local=None, to_world=None, source=STATIC_SOURCE
    )
    if contacts is None:
        return None
    owner, contacts.rows = np.divmod(contacts.rows, count)
    ids = np.fromiter((item.source_id for item in instances), dtype=np.int64, count=len(instances))
    contacts.source = ids[owner]
    matrices = rotations[owner]
    contacts.point = ((matrices @ contacts.point[:, :, None])[:, :, 0] + offsets[owner]).astype(
        np.float32
    )
    contacts.normal = (matrices @ contacts.normal[:, :, None])[:, :, 0].astype(np.float32)
    return contacts


class DynamicWorld:
    """Mundo estático más plataformas, con resolución unificada y transporte.

    El estático es **una fuente más**, con delta cero. Tratarlo aparte es
    justamente lo que hace que un cuerpo a caballo entre una plataforma y el
    suelo acabe en un sitio que no es ninguno de los dos: el panel midió que
    promediar los deltas lo deja en x=4,150 cuando las dos respuestas correctas
    eran 0 y 20.
    """

    __slots__ = (
        "_dynamic",
        "_groups",
        "_holding",
        "_static",
        "_support",
        "_support_contact",
        "_support_ny",
        "_transported",
    )

    def __init__(
        self,
        static_grid: TriangleGrid | None = None,
        *,
        support_ny: float | None = None,
    ) -> None:
        #: El mando. **Se resuelve aqui y no en la firma**, y eso es el arreglo:
        #: `support_ny: float = SUPPORT_NY` ata el valor al importar el modulo,
        #: asi que reasignar la constante despues no hacia nada y `SUPPORT_NY`
        #: era un mando pintado. Con `None` por omision, quien reasigne
        #: `engine.collision.dynamic.SUPPORT_NY` cambia el comportamiento de
        #: verdad, que es lo unico que justifica que la constante sea publica.
        self._support_ny = SUPPORT_NY if support_ny is None else float(support_ny)
        self._static = static_grid
        self._dynamic: list[DynamicMesh] = []
        self._groups: dict[TriangleGrid, list[DynamicMesh]] = {}
        self._support: np.ndarray | None = None
        #: Qué fuentes sostienen a cada cuerpo, no solo la elegida. Lo usa
        #: `transport` con las políticas de acumulación, que existen **solo
        #: para que el banco pueda saborearlas**: son el sabotaje de `S7c`, y
        #: un sabotaje que el test simula por su cuenta no ataca este código.
        self._holding: dict[int, np.ndarray] = {}
        self._support_contact: tuple[np.ndarray, ...] | None = None
        self._transported = 0.0

    def add(self, mesh: DynamicMesh) -> None:
        if any(m.source_id == mesh.source_id for m in self._dynamic):
            raise ValueError(
                f"identificador de fuente {mesh.source_id} repetido: los empates de "
                "soporte se rompen por identificador y dos fuentes iguales lo hacen "
                "depender del orden de la lista"
            )
        self._dynamic.append(mesh)
        self._groups.setdefault(mesh.grid, []).append(mesh)

    @property
    def support(self) -> np.ndarray | None:
        """Qué fuente sostiene a cada cuerpo. `STATIC_SOURCE` o un id, o `None`.

        Se publica porque `S7c` lo exige: sin saber qué eligió la política en
        cada frame, «el cuerpo se quedó donde estaba» no distingue una elección
        correcta de una casualidad.
        """
        return self._support

    @property
    def support_contacts(self) -> tuple[SupportContact | None, ...]:
        """El contacto de apoyo de cada cuerpo, o `None` si no lo sostiene nada.

        **Lo que el motor ya calculaba y tiraba.** `support` publica el
        identificador de la fuente y nunca el angulo, asi que un juego que
        quiera saber si la superficie bajo los pies es andable no tenia de donde
        sacarlo: el panel de la Fase 22 midio que el slice acabo decidiendolo con
        `abs(v[1]) < 0.6`, que dice «apoyado» en el vertice del salto.

        Se construye **bajo demanda** y no en `step`: un frame que no pregunte no
        paga los objetos. Fuera del camino caliente a proposito.
        """
        n = 0 if self._support is None else len(self._support)
        fuera: list[SupportContact | None] = [None] * n
        if self._support_contact is None:
            return tuple(fuera)
        rows, direccion, point, dist, source, triangles = self._support_contact
        grids = {obj.source_id: obj.grid for obj in self._dynamic}
        grids[STATIC_SOURCE] = self._static
        for i in range(len(rows)):
            row = int(rows[i])
            mesh = grids[int(source[i])].mesh
            tri = int(triangles[i])
            fuera[row] = SupportContact(
                source=int(source[i]),
                triangle=tri,
                surface_id=int(mesh.surface_ids[tri]),
                surface_param=int(mesh.surface_params[tri]),
                normal=(float(direccion[i][0]), float(direccion[i][1]), float(direccion[i][2])),
                point=(float(point[i][0]), float(point[i][1]), float(point[i][2])),
                distance=float(dist[i]),
            )
        return tuple(fuera)

    def _all_contacts(self, positions: np.ndarray, reach: float) -> list[_Contacts]:
        """Contactos contra todas las fuentes, agrupando por malla compartida.

        Las instancias que comparten `TriangleGrid` se consultan **en una sola
        llamada**: los cuerpos de todas ellas van al mismo lote. Es lo que
        convierte 7,82 ms en 0,214 ms con 64 plataformas — el coste era lanzar
        numpy, no trabajar.
        """
        found: list[_Contacts] = []
        if self._static is not None:
            c = _contacts_against(
                self._static,
                positions,
                reach,
                to_local=None,
                to_world=None,
                source=STATIC_SOURCE,
            )
            if c is not None:
                found.append(c)

        if not len(positions):
            return found
        limit = max(1, _BATCH_POINTS // len(positions))
        for grid, group in self._groups.items():
            for start in range(0, len(group), limit):
                if len(group) - start == 1 or limit == 1:
                    instance = group[start]
                    c = _contacts_against(
                        grid,
                        positions,
                        reach,
                        to_local=invert_rigid(instance.transform),
                        to_world=instance.transform,
                        source=instance.source_id,
                    )
                else:
                    batch = group if len(group) <= limit else group[start : start + limit]
                    c = _instance_contacts(grid, batch, positions, reach)
                if c is not None:
                    found.append(c)
        return found

    def _deepest(self, contacts: list[_Contacts], radius: float | None):
        """El contacto más cercano por cuerpo, **entre todas las fuentes**.

        Unificado y no secuencial: resolver fuente a fuente deja 12,6 cm de
        dependencia del orden con penetración residual cero.

        `radius` filtra a los que de verdad penetran, y es lo que quiere el
        empuje: mover a un cuerpo que no penetra lo despegaría de la superficie
        sobre la que descansa. `None` no filtra, y es lo que quiere el
        **deslizamiento de la velocidad**.

        La diferencia no es cosmética. Con el filtro puesto en los dos sitios, un
        cuerpo posado —que tras resolver está exactamente a `radius` y por tanto
        no penetra— no perdía nunca su componente vertical: la posición se veía
        quieta mientras la velocidad acumulaba gravedad sin cota, **−98 m/s a los
        diez segundos**, hasta que un frame la penetración era mayor que el paso
        y el cuerpo atravesaba el suelo. Medido al escribir el módulo.
        """
        if not contacts:
            return None
        rows = np.concatenate([c.rows for c in contacts])
        dist2 = np.concatenate([c.dist2 for c in contacts])
        point = np.concatenate([c.point for c in contacts])
        normal = np.concatenate([c.normal for c in contacts])
        source = np.concatenate([np.broadcast_to(c.source, c.rows.shape) for c in contacts])
        tri = np.concatenate([c.tri for c in contacts])

        if radius is not None:
            inside = dist2 < np.float32(radius) ** 2
            if not np.any(inside):
                return None
            rows, dist2, point = rows[inside], dist2[inside], point[inside]
            normal, source, tri = normal[inside], source[inside], tri[inside]

        order = np.lexsort((tri, source, dist2, rows))
        r = rows[order]
        first = np.empty(len(r), dtype=bool)
        first[0] = True
        np.not_equal(r[1:], r[:-1], out=first[1:])
        sel = order[first]
        return rows[sel], point[sel], normal[sel], dist2[sel], source[sel]

    def _pick_support(self, contacts: list[_Contacts], positions: np.ndarray, radius: float):
        """La fuente que sostiene a cada cuerpo: contacto más alto que sostenga.

        Un contacto sostiene si está dentro de `radius + SUPPORT_SKIN` y su
        dirección de salida apunta suficientemente hacia arriba. Entre los que
        sostienen gana el de **punto de contacto más alto**; empate por debajo de
        `SUPPORT_EPS_Y`, gana el identificador menor.
        """
        n = len(positions)
        support = np.full(n, STATIC_SOURCE - 1, dtype=np.int64)  # centinela: nadie
        # **Se limpia lo primero.** Salir antes de vaciarlo dejaba `_holding` con
        # los datos del frame anterior, y entonces `transport` con las políticas
        # de acumulación seguía moviendo a un cuerpo que ya no tocaba nada:
        # 10 m de desplazamiento espurio, medido. Esas políticas son el brazo de
        # sabotaje de `S7c`, así que arrastrar estado obsoleto hacía que el
        # criterio comparase contra una alternativa rota por otro motivo.
        self._holding = {}
        self._support_contact = None
        if not contacts:
            return support

        rows = np.concatenate([c.rows for c in contacts])
        point = np.concatenate([c.point for c in contacts])
        source = np.concatenate([np.broadcast_to(c.source, c.rows.shape) for c in contacts])
        dist2 = np.concatenate([c.dist2 for c in contacts])

        out = positions[rows] - point
        dist = np.sqrt(dist2)
        with np.errstate(invalid="ignore", divide="ignore"):
            ny = np.where(dist > 0, out[:, 1] / np.where(dist > 0, dist, 1.0), 1.0)
        holds = (dist <= radius + SUPPORT_SKIN) & (ny >= self._support_ny)
        if not np.any(holds):
            return support
        out = out.astype(np.float32)

        rows, point, source = rows[holds], point[holds], source[holds]
        out_h = out[holds]
        dist_h = dist[holds]
        self._holding = {
            int(sid): np.isin(np.arange(n), rows[source == sid]) for sid in np.unique(source)
        }
        # Cuantizar la altura antes de ordenar es lo que hace que el empate sea
        # un empate: sin ello, dos placas coplanarias separadas por el ruido de
        # float32 eligen ganador distinto en frames idénticos.
        rank = -np.floor(point[:, 1] / SUPPORT_EPS_Y)
        # **La distancia entra en el desempate, y entra desde la Fase 22.** Sin
        # ella, dos contactos de la MISMA fuente a la MISMA altura empataban en
        # las tres claves y el ganador lo decidia el orden del array. Sobre una
        # plataforma en marcha eso elegia el contacto de ARISTA de un triangulo
        # en vez del de CARA del vecino: medido, el punto publicado caia en la
        # diagonal del quad -0,016668 m por delante del cuerpo, medio frame de
        # plataforma- con distancia 0,500555 en vez de 0,500000, y el angulo de
        # apoyo salia **2,6991 grados sobre suelo perfectamente plano**.
        #
        # Un juego que lea `slope_deg` para decidir si una pendiente se anda
        # creeria estar en una rampa estando en el suelo. Lo encontro el camino
        # escalar del subsistema 75 al discrepar del vectorizado: es lo que un
        # criterio diferencial existe para cazar, y ningun criterio de posicion
        # podia verlo -- la posicion sale identica.
        triangles = np.concatenate([c.tri for c in contacts])[holds]
        # La raíz en float32 puede empatar una cara y su arista a 0,2 mm
        # del cambio de material. Conservar la distancia cuadrada en doble.
        offsets = positions[rows].astype(np.float64) - point
        distance_key = np.einsum("ij,ij->i", offsets, offsets)
        order = np.lexsort((triangles, source, distance_key, rank, rows))
        r = rows[order]
        first = np.empty(len(r), dtype=bool)
        first[0] = True
        np.not_equal(r[1:], r[:-1], out=first[1:])
        sel = order[first]
        support[rows[sel]] = source[sel]
        # **El contacto que sostiene se guarda**, y no solo su identificador.
        # Sin él, `step` solo podía deslizar la velocidad contra el contacto más
        # *cercano*, que no siempre es el que sostiene: un cuerpo posado y pegado
        # a una pared conservaba −30 m/s para siempre, con la posición idéntica
        # a la del caso sano. Invisible para `S5` y `S7`, que miden penetración y
        # deriva; el disparador era el **orden de teselación de la malla**.
        with np.errstate(invalid="ignore", divide="ignore"):
            seguro = dist_h[sel] > 0
            direccion = np.where(
                seguro[:, None],
                out_h[sel] / np.where(seguro, dist_h[sel], 1.0)[:, None],
                0.0,
            )
        self._support_contact = (
            rows[sel],
            direccion.astype(np.float32),
            point[sel].astype(np.float32),
            dist_h[sel].astype(np.float32),
            source[sel],
            triangles[sel],
        )
        return support

    def transport(self, positions: np.ndarray, *, policy: str = "single") -> np.ndarray:
        """Aplica el delta rígido de la fuente que sostiene a cada cuerpo.

        **Una sola fuente por cuerpo**, y es la política declarada del §3.5 del
        diseño. Las otras dos existen aquí, y solo aquí, porque son el sabotaje
        de `S7c`: un sabotaje que el banco simula por su cuenta no ataca este
        código, y entonces certifica el test en vez del motor.

        - `"single"`: el delta de la fuente elegida por `_pick_support`.
        - `"sum"`: la suma de los desplazamientos de **todas** las que sostienen.
        - `"mean"`: su media.

        Acumular manda al cuerpo cientos de metros cuando una plataforma gira y
        otra traslada, por realimentación positiva: el delta rotacional crece
        con la distancia al eje, el cuerpo se aleja, el delta crece más.
        Promediar es todavía peor en el caso de plataforma más suelo estático,
        porque promedia dos respuestas correctas y produce una tercera que no lo
        es.
        """
        if policy == "single":
            movido = 0.0
            if self._support is not None and len(self._support) == len(positions):
                for instance in self._dynamic:
                    mine = self._support == instance.source_id
                    if not np.any(mine):
                        continue
                    antes = positions[mine]
                    despues = _apply(instance.delta(), antes)
                    movido += float(np.abs(despues - antes).sum())
                    positions[mine] = despues
            self._transported = movido
            self._consume_deltas()
            return positions

        if policy not in ("sum", "mean"):
            raise ValueError(f"política de transporte desconocida: {policy!r}")

        shift = np.zeros_like(positions)
        count = np.zeros(len(positions), dtype=np.int32)
        for instance in self._dynamic:
            mine = self._holding.get(instance.source_id)
            if mine is None or not np.any(mine):
                continue
            shift[mine] += _apply(instance.delta(), positions[mine]) - positions[mine]
            count[mine] += 1
        if policy == "mean":
            divisor = np.maximum(count, 1)[:, None]
            shift /= divisor
        positions += shift
        self._consume_deltas()
        return positions

    def _consume_deltas(self) -> None:
        """Cierra el frame para todas las plataformas. Ver `DynamicMesh.consume_delta`.

        Se llama **al terminar de transportar**, no al mover: un delta que ya se
        aplicó deja de existir, y un frame en el que nadie llamó `set_transform`
        tiene que producir delta identidad.
        """
        for instance in self._dynamic:
            instance.consume_delta()

    def resolve(
        self,
        positions: np.ndarray,
        *,
        radius: float = BODY_RADIUS,
        passes: int = RESOLVE_PASSES,
        count: bool = False,
    ):
        """Saca los cuerpos de la geometría de todas las fuentes a la vez.

        Con `count=True` devuelve **cuántos contactos resolvió** en vez del array.
        Ese número es el observable honesto del subsistema: vale cero si nadie
        penetró y baja si el resolvedor deja de trabajar, al contrario que
        `k × frames`, que es una constante que el banco escribe.
        """
        resueltos = 0
        for _ in range(passes):
            contacts = self._all_contacts(positions, radius + SUPPORT_SKIN)
            deepest = self._deepest(contacts, radius)
            if deepest is None:
                break
            rows, point, normal, dist2, _ = deepest
            delta = positions[rows] - point
            dist = np.sqrt(dist2)
            degenerate = dist <= 0.0
            direction = np.empty_like(delta)
            safe = ~degenerate
            direction[safe] = delta[safe] / dist[safe, None]
            direction[degenerate] = normal[degenerate]
            positions[rows] += direction * (np.float32(radius) - dist)[:, None]
            resueltos += len(rows)
        return resueltos if count else positions

    def step(
        self,
        positions: np.ndarray,
        velocities: np.ndarray,
        *,
        dt: float,
        radius: float = BODY_RADIUS,
        gravity: float = 0.0,
        policy: str = "single",
        transport: bool = True,
        passes: int = RESOLVE_PASSES,
        substeps: int | None = None,
        v_limit: float = V_MAX,
        v_max_fall: float = V_MAX_FALL,
        stats: dict | None = None,
    ):
        """Un frame: transportar, integrar en subpasos, resolver y recalcular.

        El orden importa. El transporte va **primero y una sola vez**, con el
        soporte del frame anterior: un cuerpo tiene que viajar con la plataforma
        antes de que la gravedad lo empuje contra ella, o pasaría el frame entero
        cayendo hacia un sitio del que la plataforma ya se fue. Y va una vez
        porque el delta que `DynamicMesh.delta()` publica es el del **frame**, no
        el de un subpaso: aplicarlo k veces movería la plataforma k veces.

        **La integración es la del subsistema 65**, con su `clamp_velocity` y sus
        subpasos acotados por ρ. Escribir aquí una integración propia era la
        costura fácil de dejar —y la que la Constitución §1 prohíbe—: dos módulos
        con dos ideas distintas de cuándo un cuerpo atraviesa una pared, y `S4`
        midiendo solo una de ellas.
        """
        p = np.array(positions, dtype=np.float32, copy=True)
        v = clamp_velocity(velocities, v_limit=v_limit, v_max_fall=v_max_fall)
        k = (
            substeps
            if substeps is not None
            else substeps_for(v_limit=v_limit, radius=radius, dt=dt)
        )
        sub_dt = np.float32(dt / k)

        if stats is not None:
            stats["substeps"] = k
            stats["rho"] = rho(k, v_limit=v_limit, radius=radius, dt=dt)

            # `transport=False` deja el transporte en manos del llamante y **sigue
            # consumiendo los deltas**, que es lo que impide que se reapliquen. Existe
            # para que un banco pueda sustituir el transporte por una versión
            # saboteada sin que el frame lo aplique **dos veces**: los sabotajes de
            # `S7a` hacían justo eso —1.201 llamadas a `transport` en 600 frames— y
            # publicaban 357,6 y 408,6 cm donde el sabotaje honesto da 287,67 y 13,0.
            # Un sabotaje que separa por transportar doble no mide lo que dice medir.
        if transport:
            self.transport(p, policy=policy)
        else:
            self._consume_deltas()
        resueltos = 0
        for _ in range(k):
            if gravity:
                v[:, 1] += np.float32(gravity) * sub_dt
                np.maximum(v[:, 1], np.float32(-v_max_fall), out=v[:, 1])
            p += v * sub_dt
            resueltos += self.resolve(p, radius=radius, passes=passes, count=True)

        if stats is not None:
            # **Observables del motor, no del guion.** `S10` medía «metros que el
            # guion movió la plataforma» y «k × frames», que son números que el
            # banco escribe: con el transporte **muerto** el primero salía
            # idéntico bit a bit, y con el bucle de subpasos reducido a una
            # iteración el segundo tampoco se movía. Éstos los produce el motor
            # y valen cero si el motor no hace nada.
            stats["transported"] = self._transported
            stats["contacts_resolved"] = resueltos

        contacts = self._all_contacts(p, radius + SUPPORT_SKIN)
        self._support = self._pick_support(contacts, p, radius)

        # **Dos deslizamientos, y el segundo no es redundante.** El primero va
        # contra el contacto más cercano; el segundo, contra el que *sostiene*.
        # Con solo el primero, un cuerpo posado y pegado a una pared no perdía
        # nunca su componente vertical —la pared estaba más cerca que el suelo—
        # y acumulaba gravedad hasta el tope de `V_MAX_FALL`: **−30 m/s con la
        # posición idéntica a la del caso sano**, invisible para todo criterio de
        # penetración o de deriva. Lo decidía el orden de teselación de la malla,
        # y con plataformas era peor, porque el desempate compara `source` antes
        # que el triángulo y el mundo estático gana siempre: una pared le robaba
        # el deslizamiento a la plataforma que sostenía.
        self._slide(_direccion_de(p, self._deepest(contacts, None)), v)
        self._slide(self._support_contact, v)
        return p, v

    @staticmethod
    def _slide(contacto, v: np.ndarray) -> None:
        """Retira de la velocidad la componente que **entra** en la superficie.

        Solo la entrante: quitarla siempre frenaría a un cuerpo que ya se está
        separando, que es como se pierde el impulso al saltar pegado a un muro.
        """
        if contacto is None:
            return
            # Indexado y no desempaquetado: aqui llegan DOS formas -la de
            # `_direccion_de`, de dos elementos, y la del contacto de soporte, que
            # desde la Fase 22 lleva ademas punto, distancia y fuente para poder
            # publicarse-. Desempaquetar ataria este metodo a una de las dos.
        rows, direction = contacto[0], contacto[1]
        if len(rows) == 0:
            return
        into = np.einsum("ij,ij->i", v[rows], direction)
        incoming = into < 0
        if np.any(incoming):
            idx = rows[incoming]
            v[idx] -= direction[incoming] * into[incoming, None]

            # --- el camino escalar con plataformas moviles (subsistema 75) ---------------
            #
            # **El algebra de la rigida se reescribe en Python puro sobre 12 floats**, y no
            # es una preferencia de estilo: el panel de la Fase 22 midio que consumir
            # `DynamicMesh` tal cual -`.delta()`, `invert_rigid`, matrices 4x4 de numpy- le
            # cuesta al camino escalar el **273,6 % de su propio presupuesto con cuatro
            # plataformas** y el **1041 % con dieciseis**. El objeto que existe para no tocar
            # numpy lo tocaria antes de mirar un triangulo.
            #
            # Con el paquete rigido en Python puro se mide **x3,2 a favor** frente a numpy, y
            # el paso completo sale a x1,27 sobre el estatico.
            #
            # La representacion es `(r00,r01,r02, r10,r11,r12, r20,r21,r22, tx,ty,tz)`.


def _rigid12(matrix) -> tuple[float, ...]:
    """De una 4x4 a los doce floats. **Fuera del camino caliente**, a proposito.

    Solo corre cuando la plataforma cambia de sitio, no cada frame por cuerpo.
    """
    m = np.asarray(matrix, dtype=np.float64)
    _require_rigid(m)
    return (
        float(m[0, 0]),
        float(m[0, 1]),
        float(m[0, 2]),
        float(m[1, 0]),
        float(m[1, 1]),
        float(m[1, 2]),
        float(m[2, 0]),
        float(m[2, 1]),
        float(m[2, 2]),
        float(m[0, 3]),
        float(m[1, 3]),
        float(m[2, 3]),
    )


def _inv12(t):
    """Inversa de una rigida: `[R|t]` a `[R^T | -R^T t]`. Exacta, no numerica."""
    a, b, c, d, e, f, g, h, i, tx, ty, tz = t
    return (
        a,
        d,
        g,
        b,
        e,
        h,
        c,
        f,
        i,
        -(a * tx + d * ty + g * tz),
        -(b * tx + e * ty + h * tz),
        -(c * tx + f * ty + i * tz),
    )


def _mul12(u, v):
    """Composicion `u . v`."""
    a, b, c, d, e, f, g, h, i, tx, ty, tz = u
    p0, p1, p2, p3, p4, p5, p6, p7, p8, sx, sy, sz = v
    return (
        a * p0 + b * p3 + c * p6,
        a * p1 + b * p4 + c * p7,
        a * p2 + b * p5 + c * p8,
        d * p0 + e * p3 + f * p6,
        d * p1 + e * p4 + f * p7,
        d * p2 + e * p5 + f * p8,
        g * p0 + h * p3 + i * p6,
        g * p1 + h * p4 + i * p7,
        g * p2 + h * p5 + i * p8,
        a * sx + b * sy + c * sz + tx,
        d * sx + e * sy + f * sz + ty,
        g * sx + h * sy + i * sz + tz,
    )


def _point12(t, x, y, z):
    a, b, c, d, e, f, g, h, i, tx, ty, tz = t
    return (a * x + b * y + c * z + tx, d * x + e * y + f * z + ty, g * x + h * y + i * z + tz)


def _dir12(t, x, y, z):
    """Una direccion no lleva traslacion: solo la parte rotacional."""
    a, b, c, d, e, f, g, h, i, _tx, _ty, _tz = t
    return (a * x + b * y + c * z, d * x + e * y + f * z, g * x + h * y + i * z)


class _ScalarSource:
    """Una fuente del mundo escalar: su malla en local y su rigida del frame."""

    __slots__ = ("collider", "inverse", "last_update", "previous", "source_id", "transform")

    def __init__(self, collider: ScalarCollider, source_id: int, transform) -> None:
        self.collider = collider
        self.source_id = source_id
        self.transform = self.previous = tuple(map(float, transform))
        self.inverse = _inv12(self.transform)
        self.last_update = -1

    def move(self, transform, step):
        """Fija la inversa por pose y conserva el origen del transporte."""
        inverse = _inv12(transform)
        # Varias correcciones antes del paso comparten la misma pose inicial.
        if self.last_update != step:
            self.previous = self.transform
            self.last_update = step
        self.transform, self.inverse = transform, inverse


class ScalarDynamicWorld:
    """Mundo estatico mas plataformas, **en Python puro**. Subsistema 75.

    Es a `DynamicWorld` lo que `ScalarCollider` es a `move_and_slide`: el mismo
    contrato por el camino que no lanza numpy. Y aqui esa diferencia no es una
    optimizacion, es el presupuesto: el panel de la Fase 22 midio el frame real
    del producto -`step` con plataforma movil mas las tres consultas- en el
    **153,1 % del presupuesto de gameplay**, con `DynamicWorld.step` llevandose
    el 76,9 %. Con el camino escalar el frame baja al **33,0 %**.

    ## El contrato que se reproduce, y que cuesta 3,3 cm ignorar

    El transporte va **primero, una sola vez, y con el soporte del frame
    ANTERIOR**. Un escalar ingenuo que transporte desde el frame 1 diverge del
    vectorizado **3,3 cm -un frame de delta exacto-**, y el panel midio que eso
    no es ruido de float: ninguna tolerancia honesta lo cubre, porque es una
    diferencia de contrato disfrazada de tolerancia.

    ## Que NO cruza el camino caliente

    Ningun `ndarray`. Las posiciones y las velocidades son listas de tuplas, las
    rigidas son doce floats, y la conversion desde numpy solo ocurre en
    `set_transform`, que corre cuando la plataforma se mueve y no por cuerpo.
    """

    __slots__ = (
        "_dynamic",
        "_static",
        "_step_index",
        "_support",
        "_support_contact",
        "_support_ny",
        "_transported",
    )

    def __init__(
        self,
        static_grid: TriangleGrid | None = None,
        *,
        support_ny: float | None = None,
    ) -> None:
        self._static = None if static_grid is None else ScalarCollider(static_grid)
        self._dynamic: list[_ScalarSource] = []
        self._step_index = 0
        self._support: list[int] | None = None
        self._support_contact: list[SupportContact | None] | None = None
        # Igual que en el vectorizado: resuelto en la llamada, no en la firma.
        self._support_ny = SUPPORT_NY if support_ny is None else float(support_ny)
        self._transported = 0.0

    def fork(self) -> ScalarDynamicWorld:
        """Copia la simulación sin reconstruir sus índices de colisión.

        Las consultas comparten la geometría y su caché de celdas. Cada
        fuente conserva por separado la pose actual, la anterior y el
        ciclo del último movimiento. Los contactos son inmutables.
        """
        world = copy(self)
        world._dynamic = [copy(source) for source in self._dynamic]
        if self._support is not None:
            world._support = self._support.copy()
        if self._support_contact is not None:
            world._support_contact = self._support_contact.copy()
        return world

    def add(self, grid: TriangleGrid, source_id: int, transform=None) -> None:
        if source_id < 0:
            raise ValueError(
                f"el identificador {source_id} choca con STATIC_SOURCE: los empates "
                "de soporte se rompen por identificador y el estatico tiene el menor"
            )
        if any(s.source_id == source_id for s in self._dynamic):
            raise ValueError(f"identificador de fuente {source_id} repetido")
        rigid12 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
        if transform is not None:
            rigid12 = transform if len(transform) == 12 else _rigid12(transform)
        self._dynamic.append(_ScalarSource(ScalarCollider(grid), int(source_id), rigid12))

    def set_transform(self, source_id: int, matrix) -> None:
        """Mueve la plataforma. **Fuera del camino caliente**: la conversion de
        la 4x4 de numpy a los doce floats ocurre aqui y no por cuerpo y frame."""
        for source in self._dynamic:
            if source.source_id == source_id:
                pose = tuple(map(float, matrix)) if len(matrix) == 12 else _rigid12(matrix)
                source.move(pose, self._step_index)
                return
        raise KeyError(f"no hay ninguna fuente con identificador {source_id}")

    def set_translation(self, source_id: int, x: float, y: float, z: float) -> None:
        """Mueve el origen, conservando la rotación ya validada de la plataforma."""
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise ValueError("la traslación de la plataforma debe ser finita")
        for source in self._dynamic:
            if source.source_id == source_id:
                source.move((*source.transform[:9], float(x), float(y), float(z)), self._step_index)
                return
        raise KeyError(f"no hay ninguna fuente con identificador {source_id}")

    def source_origin(self, source_id: int) -> tuple[float, float, float]:
        """Donde esta el origen de una fuente **segun el motor**. `(x, y, z)`.

        Existe porque sin el no habia forma de preguntarselo. El bucle del
        producto llevaba su propia cuenta en Python de donde habia puesto la
        plataforma, y un criterio que leyera esa cuenta estaria leyendo lo que el
        guion escribe -- el defecto catalogado del observable escrito por el
        banco, que ya costo la Fase 20 entera con el transporte muerto
        publicando su observable identico bit a bit.

        Lo destapo un mutante: cablear la plataforma a la constante en vez de a
        su casa del `.glb` **sobrevivia** al criterio `U9`, porque el guion
        seguia persiguiendo la casa y eso movia observables por otra via. El
        criterio detectaba que el dato afectaba a algo, no que la plataforma
        estuviera donde el fichero dice.
        """
        transform = self._source_transform(source_id)
        return (transform[9], transform[10], transform[11])

    def write_source_origin(self, source_id: int, output: list[float]) -> None:
        """Escribe el origen en tres posiciones reutilizables del llamador."""
        if len(output) < 3:
            raise ValueError("el destino del origen debe tener al menos tres componentes")
        transform = self._source_transform(source_id)
        output[0] = transform[9]
        output[1] = transform[10]
        output[2] = transform[11]

    def _source_transform(self, source_id: int):
        for source in self._dynamic:
            if source.source_id == source_id:
                return source.transform
        raise KeyError(f"no hay ninguna fuente con identificador {source_id}")

    @property
    def support(self) -> list[int] | None:
        """Que fuente sostiene a cada cuerpo. Mismo contrato que el vectorizado."""
        return self._support

    @property
    def support_contacts(self) -> tuple[SupportContact | None, ...]:
        """El contacto de apoyo de cada cuerpo. Ver `SupportContact`."""
        if self._support_contact is None:
            return ()
        return tuple(self._support_contact)

    def _closest_over_sources(self, px, py, pz, radius):
        """El contacto mas cercano **entre todas las fuentes**, en mundo.

        Unificado y no secuencial, igual que el vectorizado: resolver fuente a
        fuente deja 12,6 cm de dependencia del orden con penetracion residual
        cero, y eso ningun criterio de penetracion puede verlo.
        """
        best = None
        if self._static is not None:
            found = self._static.closest_contact(px, py, pz, radius)
            if found is not None:
                d2, tri, qx, qy, qz = found
                best = (d2, STATIC_SOURCE, tri, qx, qy, qz, self._static)
        for source in self._dynamic:
            inverse = source.inverse
            lx, ly, lz = _point12(inverse, px, py, pz)
            found = source.collider.closest_contact(lx, ly, lz, radius)
            if found is None:
                continue
            _d2_local, tri, qlx, qly, qlz = found
            qx, qy, qz = _point12(source.transform, qlx, qly, qlz)
            dx, dy, dz = px - qx, py - qy, pz - qz
            d2 = dx * dx + dy * dy + dz * dz
            # El desempate es el del modulo: distancia, luego fuente, luego
            # triangulo. El estatico tiene el identificador menor y gana el
            # empate exacto, que es lo que declara `STATIC_SOURCE`.
            if best is None or (d2, source.source_id, tri) < (best[0], best[1], best[2]):
                best = (d2, source.source_id, tri, qx, qy, qz, source)
        return best

    def _closest_over_sources_capsule(self, px, py, pz, radius, height):
        """Como `_closest_over_sources`, pero el cuerpo es una **capsula**.

        Devuelve la misma tupla, y ademas **el punto del EJE que produce la
        distancia**: para una esfera el empuje sale del centro, para una capsula
        sale del eje, y confundirlos empuja en la direccion equivocada en cuanto
        el contacto no esta a la altura del centro.

        Ese punto no hay que pedirselo a la consulta: dado `q`, el punto del eje
        mas cercano a `q` **es** el que produce la distancia, porque si otro
        estuviera mas cerca el par no seria el minimo. Asi la consulta conserva
        su contrato -del que cuelgan `U6` y `U7`- y esto se resuelve con una
        proyeccion sobre un segmento vertical, que son tres restas.
        """
        medio = max(0.0, height * 0.5 - radius)
        best = None
        if self._static is not None:
            found = self._static.closest_contact_capsule(px, py, pz, radius, height)
            if found is not None:
                d2, tri, qx, qy, qz = found
                best = (d2, STATIC_SOURCE, tri, qx, qy, qz, self._static)
        for source in self._dynamic:
            inverse = source.inverse
            lx, ly, lz = _point12(inverse, px, py, pz)
            found = source.collider.closest_contact_capsule(lx, ly, lz, radius, height)
            if found is None:
                continue
            _d2_local, tri, qlx, qly, qlz = found
            qx, qy, qz = _point12(source.transform, qlx, qly, qlz)
            sy = min(max(qy, py - medio), py + medio)
            dx, dy, dz = px - qx, sy - qy, pz - qz
            d2 = dx * dx + dy * dy + dz * dz
            if best is None or (d2, source.source_id, tri) < (best[0], best[1], best[2]):
                best = (d2, source.source_id, tri, qx, qy, qz, source)
        return best

    def _exit_direction_capsule(self, contact, px, py, pz, height, radius):
        """La direccion de salida de una **capsula**: del eje al contacto.

        Es `_exit_direction` con el origen movido del centro al punto del eje.
        Con `height <= 2*radius` el eje degenera a un punto y esto **es**
        `_exit_direction`, bit a bit.
        """
        _d2, _source_id, tri, qx, qy, qz, owner = contact
        medio = max(0.0, height * 0.5 - radius)
        sy = min(max(qy, py - medio), py + medio)
        dx, dy, dz = px - qx, sy - qy, pz - qz
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist > 0.0:
            return dx / dist, dy / dist, dz / dist, dist
        if owner is self._static or isinstance(owner, ScalarCollider):
            nx, ny, nz = owner.triangle_normals[tri]
        else:
            nx, ny, nz = _dir12(owner.transform, *owner.collider.triangle_normals[tri])
        return nx, ny, nz, 0.0

    def _check_upright(self, height: float) -> None:
        """Una capsula vertical en mundo tiene que serlo tambien en local.

        **Fuera del camino caliente**: se llama una vez por `step` y recorre las
        fuentes, que son unidades. `closest_contact_capsule` supone el eje
        vertical, asi que una fuente cuya rotacion incline la Y convertiria la
        capsula en otra cosa **sin que nada lo dijera** -- y eso es la clase de
        fallo mudo que este proyecto tiene catalogada como la peor.

        Una rotacion en Y (`rotation_y`) pasa: gira la capsula sobre su propio
        eje, que para un cuerpo de revolucion no la mueve.
        """
        if height <= 0.0 or not self._dynamic:
            return
        for source in self._dynamic:
            t = source.transform
            # La columna Y de la rigida de doce floats: (t[1], t[4], t[7]).
            if (
                abs(t[4] - 1.0) > _UPRIGHT_EPS
                or abs(t[1]) > _UPRIGHT_EPS
                or abs(t[7]) > _UPRIGHT_EPS
            ):
                raise NotRigid(
                    f"la fuente {source.source_id} inclina el eje Y "
                    f"({t[1]:.4f}, {t[4]:.4f}, {t[7]:.4f}) y el cuerpo es una capsula "
                    f"vertical: en espacio local dejaria de serlo. Solo se admiten "
                    f"traslacion y rotacion en Y mientras el cuerpo sea capsula"
                )

    def _exit_direction(self, contact, px, py, pz):
        """`(p - q)/|p - q|`, y la normal del triangulo solo si el centro cae
        exactamente encima y aquella es indefinida."""
        d2, _source_id, tri, qx, qy, qz, owner = contact
        dist = math.sqrt(d2)
        if dist > 0.0:
            return (px - qx) / dist, (py - qy) / dist, (pz - qz) / dist, dist
        if owner is self._static or isinstance(owner, ScalarCollider):
            nx, ny, nz = owner.triangle_normals[tri]
        else:
            nx, ny, nz = _dir12(owner.transform, *owner.collider.triangle_normals[tri])
        return nx, ny, nz, 0.0

    def _transport(self, points: list[list[float]]) -> None:
        """Aplica el delta rigido de la fuente que sostiene a cada cuerpo.

        **Con el soporte del frame ANTERIOR**, que es el contrato del
        vectorizado. Transportar desde el soporte del frame actual diverge
        3,3 cm -un frame de delta exacto- y ninguna tolerancia lo cubre.
        """
        moved = 0.0
        support = self._support
        if support is not None and len(support) == len(points):
            for source in self._dynamic:
                delta = _mul12(source.transform, _inv12(source.previous))
                for row, owner in enumerate(support):
                    if owner != source.source_id:
                        continue
                    px, py, pz = points[row]
                    nx, ny, nz = _point12(delta, px, py, pz)
                    moved += abs(nx - px) + abs(ny - py) + abs(nz - pz)
                    points[row][0], points[row][1], points[row][2] = nx, ny, nz
        self._transported = moved
        self._consume()

    def _consume(self) -> None:
        """Cierra el frame: el delta ya aplicado deja de existir.

        Sin esto el delta es **pegajoso** y se reaplica cada frame mientras la
        plataforma no se mueva. Es el mismo defecto que dos revisores cazaron
        por separado en el camino vectorizado.
        """
        for source in self._dynamic:
            source.previous = source.transform

    def _pick_support(
        self, points, radius, medio_eje=0.0, *, surfaces=None, friction=0.0, walkable_ny=WALKABLE_NY
    ):
        """La fuente que sostiene a cada cuerpo, y su contacto.

        Con `medio_eje > 0` el cuerpo es una **capsula** y el apoyo se busca
        desde el centro del **casquete inferior**, no desde el centro del cuerpo.
        No es un ajuste: con `BODY_HEIGHT = 1.8` y `BODY_RADIUS = 0.5` el fondo
        de la capsula esta a 0,9 m del centro y el de la esfera a 0,5, asi que
        buscar el apoyo desde el centro lo situaria **0,4 m demasiado arriba** y
        el cuerpo flotaria o se hundiria segun el terreno.

        Sostiene el contacto dentro de `radius + SUPPORT_SKIN` cuya direccion de
        salida apunta suficientemente hacia arriba. Entre los que sostienen gana
        el de **punto de contacto mas alto**; empate por debajo de
        `SUPPORT_EPS_Y`, gana el identificador menor.
        """
        reach = radius + SUPPORT_SKIN
        support: list[int] = []
        contacts: list[SupportContact | None] = []
        for px, py_centro, pz in points:
            py = py_centro - medio_eje
            best = None
            for source_id, owner in self._iter_sources():
                # **TODOS los contactos de la fuente, no el mas cercano.** Pedir
                # uno y descartar la fuente si aquel no sostenia era la raiz de
                # tres hallazgos graves de la revision: con tres contactos
                # empatados a 0,5 -dos de suelo, uno de pared- llegaba la pared,
                # el cuerpo se quedaba «sin apoyo» PARA SIEMPRE con la posicion
                # identica a la del vectorizado, y de ahi salian tambien los
                # 48,5 grados de discrepancia en `slope_deg` y los 3,7e-02 m de
                # deriva de trayectoria. Ver `ScalarCollider.contacts_within`.
                for found in self._contacts_from(owner, source_id, px, py, pz, reach):
                    dist, dx, dy, dz, qx, qy, qz, tri = found
                    if dy < self._support_ny:
                        continue
                        # Cuantizar la altura antes de comparar es lo que hace que el
                        # empate sea un empate: sin ello dos placas coplanarias
                        # separadas por el ruido de float eligen ganador distinto en
                        # frames identicos.
                        #
                        # La DISTANCIA entra entre la altura y la fuente, igual que
                        # en el `lexsort` del camino vectorizado: sin ella dos
                        # contactos de la misma fuente a la misma altura empataban en
                        # todas las claves y decidia el orden de recorrido.
                    rank = -math.floor(qy / SUPPORT_EPS_Y)
                    key = (rank, dist, source_id, tri)
                    if best is None or key < best[0]:
                        collider = owner if source_id == STATIC_SOURCE else owner.collider
                        best = (key, source_id, (dx, dy, dz), (qx, qy, qz), dist, collider, tri)
            if best is None:
                support.append(STATIC_SOURCE - 1)
                contacts.append(None)
            else:
                _key, source_id, normal, point, dist, collider, tri = best
                kind = collider.surface_ids[tri]
                rule = surfaces.get(kind) if surfaces else None
                support.append(source_id)
                contacts.append(
                    SupportContact(
                        source=source_id,
                        normal=normal,
                        point=point,
                        distance=dist,
                        triangle=tri,
                        surface_id=kind,
                        surface_param=collider.surface_params[tri],
                        walkable_ny=walkable_ny if rule is None else rule.walkable_ny,
                        friction=friction if rule is None else rule.friction,
                    )
                )
        self._support = support
        self._support_contact = contacts

    def _iter_sources(self):
        if self._static is not None:
            yield STATIC_SOURCE, self._static
        for source in self._dynamic:
            yield source.source_id, source

    def _contacts_from(self, owner, source_id, px, py, pz, reach):
        """**Todos** los contactos de una fuente contra un punto, en mundo.

        Devuelve `[(dist, nx, ny, nz, qx, qy, qz, tri)]`. La direccion es la de
        salida `(p - q)/|p - q|`, y la normal del triangulo solo cuando el punto
        cae exactamente encima y aquella es indefinida.
        """
        fuera = []
        if source_id == STATIC_SOURCE:
            crudos = owner.contacts_within(px, py, pz, reach)
            normals = owner.triangle_normals
            local = None
        else:
            inverse = owner.inverse
            lx, ly, lz = _point12(inverse, px, py, pz)
            crudos = owner.collider.contacts_within(lx, ly, lz, reach)
            normals = None
            local = owner
        for d2, tri, qx, qy, qz in crudos:
            if local is not None:
                qx, qy, qz = _point12(local.transform, qx, qy, qz)
                dx, dy, dz = px - qx, py - qy, pz - qz
                d2 = dx * dx + dy * dy + dz * dz
            dist = math.sqrt(d2)
            if dist > reach:
                continue
            if dist > 0.0:
                fuera.append(
                    (dist, (px - qx) / dist, (py - qy) / dist, (pz - qz) / dist, qx, qy, qz, tri)
                )
            elif normals is not None:
                nx, ny, nz = normals[tri]
                fuera.append((0.0, nx, ny, nz, qx, qy, qz, tri))
            else:
                nx, ny, nz = _dir12(local.transform, *local.collider.triangle_normals[tri])
                fuera.append((0.0, nx, ny, nz, qx, qy, qz, tri))
        return fuera

    def step(
        self,
        positions,
        velocities,
        *,
        dt: float,
        radius: float = BODY_RADIUS,
        gravity: float = 0.0,
        transport: bool = True,
        passes: int = RESOLVE_PASSES,
        substeps: int | None = None,
        v_limit: float = V_MAX,
        v_max_fall: float = V_MAX_FALL,
        height: float | None = None,
        friction: float = 0.0,
        walkable_ny: float = WALKABLE_NY,
        surfaces: dict[int, SurfacePhysics] | None = None,
        stats: dict | None = None,
    ):
        """Un frame: transportar, integrar en subpasos, resolver y recalcular.

        **Mismo orden que `DynamicWorld.step`, y el orden es el contrato.** El
        transporte va primero y una sola vez -el delta que se aplica es el del
        frame, no el de un subpaso, asi que aplicarlo k veces moveria la
        plataforma k veces-.

        Acepta y devuelve listas de tuplas `(x, y, z)`: convertir a numpy en la
        frontera anularia la ventaja entera, porque el impuesto que este camino
        evita es justamente el de crear arrays diminutos.
        """
        if not math.isfinite(friction) or friction < 0 or not 0 <= walkable_ny <= 1:
            raise ValueError("rozamiento o umbral de pendiente inválido")
        if surfaces is not None and any(
            type(key) is not int or not 0 <= key <= 255 or not isinstance(rule, SurfacePhysics)
            for key, rule in surfaces.items()
        ):
            raise ValueError("se esperaba una regla física por identificador de 8 bits")
        k = (
            substeps
            if substeps is not None
            else substeps_for(v_limit=v_limit, radius=radius, dt=dt)
        )
        sub_dt = dt / k

        # **`height=None` es esfera, y ese valor por omision es deliberado.** El
        # camino vectorizado no tiene capsula, asi que cambiar el valor por
        # omision haria que `U3` comparase dos cuerpos distintos y su
        # equivalencia dejaria de significar nada. Quien quiera capsula la pide.
        capsula = height is not None and height > 2.0 * radius
        medio_eje = (height * 0.5 - radius) if capsula else 0.0
        self._check_upright(height if capsula else 0.0)

        points = []
        speeds = []
        for p0, v0 in zip(positions, velocities, strict=True):
            px, py, pz = float(p0[0]), float(p0[1]), float(p0[2])
            vx, vy, vz = float(v0[0]), float(v0[1]), float(v0[2])
            if vy < -v_max_fall:
                vy = -v_max_fall
            speed = math.sqrt(vx * vx + vy * vy + vz * vz)
            if speed > v_limit:
                scale = v_limit / speed
                vx, vy, vz = vx * scale, vy * scale, vz * scale
            points.append([px, py, pz])
            speeds.append([vx, vy, vz])

        if transport:
            self._transport(points)
        else:
            # `transport=False` deja el transporte al llamante y **sigue
            # consumiendo los deltas**: es lo que impide que un banco que
            # sustituya el transporte por una version saboteada lo aplique dos
            # veces. Un sabotaje que separa por transportar doble no mide lo que
            # dice medir.
            self._consume()
        self._step_index += 1

        resolved = 0
        for _ in range(k):
            for row in range(len(points)):
                point = points[row]
                speed = speeds[row]
                if gravity:
                    speed[1] += gravity * sub_dt
                    if speed[1] < -v_max_fall:
                        speed[1] = -v_max_fall
                point[0] += speed[0] * sub_dt
                point[1] += speed[1] * sub_dt
                point[2] += speed[2] * sub_dt

                for _ in range(passes):
                    if capsula:
                        contact = self._closest_over_sources_capsule(
                            point[0], point[1], point[2], radius, height
                        )
                    else:
                        contact = self._closest_over_sources(point[0], point[1], point[2], radius)
                    if contact is None:
                        break
                    if capsula:
                        nx, ny, nz, dist = self._exit_direction_capsule(
                            contact, point[0], point[1], point[2], height, radius
                        )
                    else:
                        nx, ny, nz, dist = self._exit_direction(
                            contact, point[0], point[1], point[2]
                        )
                    push = radius - dist
                    point[0] += nx * push
                    point[1] += ny * push
                    point[2] += nz * push
                    resolved += 1

                    # **La velocidad NO se toca dentro del bucle de subpasos**, y eso es el
                    # contrato, no una preferencia. `DynamicWorld.step` solo mueve la
                    # POSICION durante los subpasos y desliza dos veces al final; la primera
                    # version de este metodo retiraba la componente entrante en cada pasada
                    # de resolucion de cada subpaso, con los dos docstrings afirmando «mismo
                    # orden, y el orden es el contrato».
                    #
                    # La revision lo midio: **318 de 62.720 posiciones diferian tras UN SOLO
                    # frame**, peor 1,2426e-02 m, y quitar el deslizamiento en bucle bajaba
                    # ese caso a 2,07e-06 -- un factor de 6.000. Ademas `contacts_resolved`,
                    # el observable «honesto» que la fase publica, salia 278 contra 445.
        self._pick_support(
            points, radius, medio_eje, surfaces=surfaces, friction=friction, walkable_ny=walkable_ny
        )

        # **Primer deslizamiento: contra el contacto mas CERCANO.** Sin filtro de
        # penetracion -- el vectorizado pasa `radius=None` a `_deepest` por el
        # mismo motivo: un cuerpo posado esta exactamente a `radius` y no
        # penetra, pero tiene que seguir perdiendo la componente que entra, o
        # acumula gravedad sin cota.
        reach = radius + SUPPORT_SKIN
        for row, point in enumerate(points):
            contact = self._closest_over_sources(point[0], point[1], point[2], reach)
            if contact is None:
                continue
            nx, ny, nz, _dist = self._exit_direction(contact, point[0], point[1], point[2])
            speed = speeds[row]
            into = speed[0] * nx + speed[1] * ny + speed[2] * nz
            if into < 0.0:
                speed[0] -= nx * into
                speed[1] -= ny * into
                speed[2] -= nz * into

                # **El segundo deslizamiento, contra el contacto que SOSTIENE.** Sin el,
                # un cuerpo posado y pegado a una pared no pierde nunca su componente
                # vertical -la pared esta mas cerca que el suelo- y acumula gravedad
                # hasta el tope: -30 m/s con la posicion identica a la del caso sano.
        for row, contact in enumerate(self._support_contact or ()):
            if contact is None:
                continue
            speed = speeds[row]
            nx, ny, nz = contact.normal
            into = speed[0] * nx + speed[1] * ny + speed[2] * nz
            if into < 0.0:
                speed[0] -= nx * into
                speed[1] -= ny * into
                speed[2] -= nz * into

                # **El rozamiento, y va DESPUES de los dos deslizamientos.** Antes, la
                # componente que el deslizamiento va a quitar entraria en el modulo
                # tangencial y el rozamiento frenaria de mas.
        if friction > 0.0 or surfaces:
            self._apply_friction(speeds, gravity, dt)

        if stats is not None:
            stats["substeps"] = k
            stats["transported"] = self._transported
            stats["contacts_resolved"] = resolved

        return [tuple(p) for p in points], [tuple(v) for v in speeds]

    def _apply_friction(self, speeds, gravity, dt) -> None:
        """Rozamiento de Coulomb sobre el contacto de apoyo.

        ## Por qué Coulomb y no una caída exponencial

        Porque una exponencial **nunca para**: deja una velocidad residual que
        con el tiempo mueve al cuerpo, y lo que hace falta aquí es que un cuerpo
        soltado sobre el césped se quede donde está. Medido antes de esto, con
        rozamiento cero: una pendiente de **0,2 grados** —la del césped real de
        la referencia— desplaza el cuerpo **0,282 m en 3 s** y 12,6 m en 20.

        Coulomb tiene un umbral: si la fuerza tangencial no supera `mu` por la
        carga normal, el cuerpo **no se mueve**. Con `mu = 0,30` el rozamiento
        aguanta pendientes hasta `atan(0,30) = 16,7 grados`, que es donde la
        referencia empieza a poner cuestas resbaladizas.

        ## Y sobre pendiente empinada NO se aplica

        Es lo que convierte una ladera en una ladera. La referencia lo decide con
        `mario_floor_is_steep`, que compara la normal contra `cos(30 grados)` —un
        umbral **distinto** del que decide si hay apoyo—, y por debajo de él
        Mario resbala. `SUPPORT_NY` decide si el suelo te sostiene; `walkable_ny`
        decide si te deja quieto. Confundirlos fue lo que dejó al motor sin
        topografía: con un solo umbral a 60 grados, una cuesta de 45 se anda
        igual que un suelo llano.

        El apoyo elegido ya trae la regla de su tipo o los valores del mundo
        si la tabla no define ese tipo. El juego consulta el mismo umbral.
        """
        load = abs(gravity)
        for row, contact in enumerate(self._support_contact or ()):
            if contact is None:
                continue
            nx, ny, nz = contact.normal
            if not contact.walkable or not contact.friction:
                continue
            speed = speeds[row]
            # La tangencial es lo que queda tras quitar la normal. Los dos
            # deslizamientos de arriba ya dejaron la entrante a cero, asi que
            # esto es la componente que de verdad desliza sobre el plano.
            vn = speed[0] * nx + speed[1] * ny + speed[2] * nz
            tx = speed[0] - nx * vn
            ty = speed[1] - ny * vn
            tz = speed[2] - nz * vn
            mag = math.sqrt(tx * tx + ty * ty + tz * tz)
            if mag <= 0.0:
                continue
                # `mu * carga_normal * dt`: lo maximo que el rozamiento puede quitar
                # en un frame. La carga es `|g| * ny` -- en una cuesta el cuerpo pesa
                # menos contra el plano, y por eso resbala antes.
            delta = contact.friction * load * ny * dt
            scale = 0.0 if mag <= delta else (mag - delta) / mag
            speed[0] = tx * scale + nx * vn
            speed[1] = ty * scale + ny * vn
            speed[2] = tz * scale + nz * vn
