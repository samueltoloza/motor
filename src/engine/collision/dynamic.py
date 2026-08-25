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

## El lote es sobre cuerpos × instancias

Una plataforma consultada por su cuenta cuesta ~197 µs con **un solo cuerpo**:
el 20 % del listón entero de `S6`, gastado en lanzar numpy y no en trabajar.
Cuatro plataformas se comen el 65 % del presupuesto antes de mirar el mundo
estático. Agrupando las instancias que comparten malla en una sola consulta, con
candidatos verificados idénticos:

| instancias | sueltas | agrupadas | cociente |
|---|---|---|---|
| 16 | 2,0928 ms | 0,1849 ms | 11,61× |
| **64** | **7,8205** | **0,2144** | **39,81×** |

El diseño v1 proclamaba que las consultas van por lotes y luego proponía una
arquitectura donde **cada plataforma era su propio lote de tamaño uno**.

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

import numpy as np

from engine.collision.brute import closest_point_triangle
from engine.collision.grid import TriangleGrid
from engine.collision.resolve import (
    BODY_RADIUS,
    RESOLVE_PASSES,
    V_MAX,
    V_MAX_FALL,
    clamp_velocity,
    rho,
    substeps_for,
)

#: Holgura por encima del radio dentro de la cual un contacto todavía sostiene.
#: Sin piel, un cuerpo apoyado deja de estar soportado en cuanto la resolución lo
#: deja un ULP por encima de la superficie, y se cae de la plataforma en marcha.
SUPPORT_SKIN = 0.02

#: Componente Y mínima de la dirección de salida para que un contacto sostenga.
#: Una pared no transporta: empuja.
SUPPORT_NY = 0.5

#: Por debajo de esta diferencia de altura, dos soportes empatan y decide el
#: identificador. **Declararlo es la mitad de la política**: sin él, el ganador
#: lo decide el ruido de float32 y el resultado cambia entre frames idénticos.
SUPPORT_EPS_Y = 1e-4

#: Identificador de la fuente estática. Menor que cualquier plataforma, así que
#: en un empate exacto gana el mundo, que es el que no se mueve.
STATIC_SOURCE = -1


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


def _apply(m: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Transforma puntos `(n, 3)` por una matriz 4×4."""
    return np.ascontiguousarray(
        (points.astype(np.float64) @ m[:3, :3].T + m[:3, 3]), dtype=np.float32
    )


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

    def set_transform(self, matrix: np.ndarray) -> None:
        """Mueve la plataforma. La anterior se guarda para el delta del frame."""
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


class DynamicWorld:
    """Mundo estático más plataformas, con resolución unificada y transporte.

    El estático es **una fuente más**, con delta cero. Tratarlo aparte es
    justamente lo que hace que un cuerpo a caballo entre una plataforma y el
    suelo acabe en un sitio que no es ninguno de los dos: el panel midió que
    promediar los deltas lo deja en x=4,150 cuando las dos respuestas correctas
    eran 0 y 20.
    """

    __slots__ = ("_dynamic", "_holding", "_static", "_support")

    def __init__(self, static_grid: TriangleGrid | None = None) -> None:
        self._static = static_grid
        self._dynamic: list[DynamicMesh] = []
        self._support: np.ndarray | None = None
        #: Qué fuentes sostienen a cada cuerpo, no solo la elegida. Lo usa
        #: `transport` con las políticas de acumulación, que existen **solo
        #: para que el banco pueda saborearlas**: son el sabotaje de `S7c`, y
        #: un sabotaje que el test simula por su cuenta no ataca este código.
        self._holding: dict[int, np.ndarray] = {}

    def add(self, mesh: DynamicMesh) -> None:
        if any(m.source_id == mesh.source_id for m in self._dynamic):
            raise ValueError(
                f"identificador de fuente {mesh.source_id} repetido: los empates de "
                "soporte se rompen por identificador y dos fuentes iguales lo hacen "
                "depender del orden de la lista"
            )
        self._dynamic.append(mesh)

    @property
    def support(self) -> np.ndarray | None:
        """Qué fuente sostiene a cada cuerpo. `STATIC_SOURCE` o un id, o `None`.

        Se publica porque `S7c` lo exige: sin saber qué eligió la política en
        cada frame, «el cuerpo se quedó donde estaba» no distingue una elección
        correcta de una casualidad.
        """
        return self._support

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

        by_grid: dict[int, list[DynamicMesh]] = {}
        for m in self._dynamic:
            by_grid.setdefault(id(m.grid), []).append(m)

        n = len(positions)
        for group in by_grid.values():
            for instance in group:
                c = _contacts_against(
                    instance.grid,
                    positions,
                    reach,
                    to_local=invert_rigid(instance.transform),
                    to_world=instance.transform,
                    source=instance.source_id,
                    owner=np.arange(n),
                )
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
        source = np.concatenate([np.full(len(c.rows), c.source, dtype=np.int64) for c in contacts])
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
        if not contacts:
            return support

        rows = np.concatenate([c.rows for c in contacts])
        point = np.concatenate([c.point for c in contacts])
        source = np.concatenate([np.full(len(c.rows), c.source, dtype=np.int64) for c in contacts])
        dist2 = np.concatenate([c.dist2 for c in contacts])

        out = positions[rows] - point
        dist = np.sqrt(dist2)
        with np.errstate(invalid="ignore", divide="ignore"):
            ny = np.where(dist > 0, out[:, 1] / np.where(dist > 0, dist, 1.0), 1.0)
        holds = (dist <= radius + SUPPORT_SKIN) & (ny >= SUPPORT_NY)
        self._holding = {}
        if not np.any(holds):
            return support

        rows, point, source = rows[holds], point[holds], source[holds]
        self._holding = {
            int(sid): np.isin(np.arange(n), rows[source == sid]) for sid in np.unique(source)
        }
        # Cuantizar la altura antes de ordenar es lo que hace que el empate sea
        # un empate: sin ello, dos placas coplanarias separadas por el ruido de
        # float32 eligen ganador distinto en frames idénticos.
        rank = -np.floor(point[:, 1] / SUPPORT_EPS_Y)
        order = np.lexsort((source, rank, rows))
        r = rows[order]
        first = np.empty(len(r), dtype=bool)
        first[0] = True
        np.not_equal(r[1:], r[:-1], out=first[1:])
        support[rows[order][first]] = source[order][first]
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
            if self._support is None:
                return positions
            for instance in self._dynamic:
                mine = self._support == instance.source_id
                if not np.any(mine):
                    continue
                positions[mine] = _apply(instance.delta(), positions[mine])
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
        return positions

    def resolve(
        self, positions: np.ndarray, *, radius: float = BODY_RADIUS, passes: int = RESOLVE_PASSES
    ) -> np.ndarray:
        """Saca los cuerpos de la geometría de todas las fuentes a la vez."""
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
        return positions

    def step(
        self,
        positions: np.ndarray,
        velocities: np.ndarray,
        *,
        dt: float,
        radius: float = BODY_RADIUS,
        gravity: float = 0.0,
        policy: str = "single",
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

        self.transport(p, policy=policy)
        for _ in range(k):
            if gravity:
                v[:, 1] += np.float32(gravity) * sub_dt
                np.maximum(v[:, 1], np.float32(-v_max_fall), out=v[:, 1])
            p += v * sub_dt
            self.resolve(p, radius=radius)

        contacts = self._all_contacts(p, radius + SUPPORT_SKIN)
        self._support = self._pick_support(contacts, p, radius)
        # Sin filtro de penetración: el que está **apoyado** también tiene que
        # perder la componente que entra en la superficie.
        touching = self._deepest(contacts, None)
        if touching is not None:
            rows, point, normal, dist2, _ = touching
            delta = p[rows] - point
            dist = np.sqrt(dist2)
            direction = np.where(
                (dist > 0)[:, None], delta / np.where(dist > 0, dist, 1.0)[:, None], normal
            )
            into = np.einsum("ij,ij->i", v[rows], direction)
            incoming = into < 0
            if np.any(incoming):
                idx = rows[incoming]
                v[idx] -= direction[incoming] * into[incoming, None]
        return p, v
