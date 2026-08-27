"""Rejilla de triángulos sobre el plano XZ (L2) — subsistema 63.

La estructura que hace que una consulta mire diez triángulos en vez de cincuenta
mil. El panel de la Fase 20 la eligió contra un BVH **midiendo**, y conviene
guardar por qué, porque el argumento del diseño v1 era otro y era falso:

| | rejilla | BVH | cociente |
|---|---|---|---|
| M=1 (lo que un personaje ejecuta) | 0,190 ms | 0,668 ms | **3,45×** |
| M=1.000 | 1,068 ms | 7,109 ms | **5,82×** |
| construcción del índice | **94,8 ms** | 1.415,0 ms | **14,9×** |

La construcción importa más de lo que parece: el nicho declarado del proyecto
(Constitución §1) es la **iteración**, y 1,4 s por recarga de nivel contra 95 ms
se nota en el bucle de trabajo, no en el frame.

El BVH pierde por una razón medida y no por una intuición: **está limitado por el
recorrido, no por los candidatos**. Multiplicar sus candidatos por 10,6 solo
multiplica su tiempo por 1,9, y le queda un suelo de ~6 ms de recorrido que no se
quita afinando. Por eso un BVH con mejor partición tampoco cerraría la brecha —
y por eso, si algún día se baja a nativo, el BVH vuelve a estar sobre la mesa.

## Inserción por caja XZ, y lo que eso hace con el anillo

Cada triángulo entra en **todas** las celdas que corta su caja XZ. Con esa
política, `find_floor` a **una sola celda es exacta**: 0 discrepancias en 40.000
consultas, verificado dos veces por jueces independientes del panel. **No hay
anillo de celdas vecinas y no debe haberlo.**

Esto tiene una consecuencia que costó descubrir: el diseño v1 declaraba como
sabotaje de su criterio central «quitar el anillo», heredándolo del raycast de la
Fase 11, donde daba 34 discrepancias por cada 1.000 rayos. Allí la rejilla
indexaba **centros de círculos** y el anillo era imprescindible; aquí no hay
anillo que quitar y el sabotaje **no podía fallar**. El sabotaje correcto —
insertar el triángulo solo en la celda de su centroide — da **517 discrepancias
por 1.000**.

**Las consultas con radio son otra cosa**, y ahí la celda suelta no basta: un
cuerpo de radio `r` puede tocar un triángulo cuya caja no toca su celda. Eso lo
resuelve `cells_of_box`, no un anillo fijo — que aguanta hasta `r/cs = 1,0` y se
rompe después (202 pares perdidos a `r/cs = 2,0`).

## El tamaño de celda es el parámetro que decide, y no se adivina

El eje que gobierna el rendimiento **no es la desigualdad de densidad de la
malla**: es `cell_size` dividido por el tamaño del detalle local. Medido, con la
celda dimensionada por la geometría exterior y las consultas en el interior
detallado, la rejilla cruza y pierde contra el BVH con solo un **10–20 % de los
triángulos concentrados** — que no es un caso construido, es un nivel con un
interior modesto.

Y la heurística obvia es la equivocada: dimensionar por la **mediana** de la
extensión del triángulo falla justo en ese rango. Se dimensiona por un
**percentil bajo** (`suggest_cell_size`), y se publica `max_occupancy` como
guarda — pasa de 23 a 118 entre malla uniforme y desigual, y predice el desastre
antes de medir un solo milisegundo.

## El límite de escala, declarado

La memoria es **O(mundo² / cs²)**: 26 MB en un mundo de 1.000 unidades con celda
de 1, y **1,57 GB con 40,6 s de construcción** en uno de 8.000. El BVH son 1,54
MB siempre. Para el nivel de un plataformas es irrelevante y se dice; el día que
apriete, la respuesta es cambiar de estructura, no afinar ésta.
"""

import numpy as np

from engine.collision.mesh import CollisionMesh

#: Percentil de la extensión XZ del triángulo con el que `suggest_cell_size`
#: dimensiona la celda. Bajo a propósito: la mediana falla en el rango 10–30 %
#: de concentración, que es el de un nivel normal.
CELL_PERCENTILE = 20.0

#: Ocupación máxima de celda por encima de la cual la rejilla ya perdió. No es
#: un límite duro: es la guarda que se publica para que la degradación se vea
#: venir sin cronometrar nada.
#: Dilatación de la caja de celda, en fracción de celda, antes de decidir si un
#: triángulo la toca. **Existe para equivocarse hacia el lado seguro**: un par
#: conservado de más cuesta un candidato; un par perdido es un contacto que el
#: motor deja de ver, y eso es corrupción silenciosa. Ver `_footprint_mask`.
_FOOTPRINT_EPS = 1e-6

MAX_CELL_OCCUPANCY = 30

#: Techo duro de celdas. `MAX_CELL_OCCUPANCY` guarda la dirección contraria
#: —celda demasiado gruesa— y nada guardaba ésta: la revisión midió que una malla
#: de **320 triángulos** con un 37 % de detalle fino (un remache, una junta) hacía
#: que `suggest_cell_size` pidiera una celda de 5e-4 y la rejilla reclamara
#: **23,9 GiB**. Falla ruidosamente por `MemoryError`, que es lo mejor de lo malo,
#: pero el mensaje no dice qué hacer. Con el techo, sí.
#:
#: 4 millones de celdas son ~64 MB entre `counts` y `start`: holgado para un
#: nivel y muy por debajo del punto en que la máquina se rinde.
MAX_CELLS = 4_000_000


def suggest_cell_size(mesh: CollisionMesh, *, percentile: float = CELL_PERCENTILE) -> float:
    """Tamaño de celda a partir de la geometría, por percentil bajo.

    **Nunca por la mediana ni por la media.** Con la mediana, una malla con un
    10–30 % de triángulos concentrados elige una celda dimensionada por los
    triángulos grandes del exterior y la consulta en el interior toca 24–41
    candidatos en vez de 8.
    """
    extent = np.maximum(
        mesh.bbox_xz[:, 2] - mesh.bbox_xz[:, 0], mesh.bbox_xz[:, 3] - mesh.bbox_xz[:, 1]
    )
    positive = extent[extent > 0]
    if len(positive) == 0:
        return 1.0
    return float(np.percentile(positive, percentile))


class TriangleGrid:
    """Índice uniforme de triángulos por su caja XZ.

    Se construye una vez por malla estática. Los triángulos no se mueven: las
    plataformas móviles llevan su propia malla con transformada propia
    (subsistema 66) y consultan en espacio local, que cuesta O(1) por plataforma
    contra O(T) de reindexar — el 93 % del coste de reinsertar es reconstruir
    este índice.
    """

    __slots__ = (
        "_cell_size",
        "_cells_x",
        "_cells_z",
        "_counts",
        "_max_occupancy",
        "_mesh",
        "_min_x",
        "_min_z",
        "_order",
        "_start",
        "_y_high",
        "_y_low",
    )

    def __init__(self, mesh: CollisionMesh, *, cell_size: float | None = None) -> None:
        if cell_size is None:
            cell_size = suggest_cell_size(mesh)
        if not (cell_size > 0.0):
            raise ValueError(f"cell_size debe ser positivo, no {cell_size}")
        self._mesh = mesh
        self._cell_size = float(cell_size)

        bbox = mesh.bbox_xz
        if mesh.count == 0:
            self._min_x = self._min_z = 0.0
            self._cells_x = self._cells_z = 1
            self._order = np.empty(0, dtype=np.int32)
            self._start = np.zeros(2, dtype=np.int64)
            self._counts = np.zeros(1, dtype=np.int64)
            self._y_low = np.full(1, np.inf, dtype=np.float32)
            self._y_high = np.full(1, -np.inf, dtype=np.float32)
            self._max_occupancy = 0
            return

        self._min_x = float(bbox[:, 0].min())
        self._min_z = float(bbox[:, 1].min())
        max_x = float(bbox[:, 2].max())
        max_z = float(bbox[:, 3].max())
        self._cells_x = max(1, int(np.floor((max_x - self._min_x) / self._cell_size)) + 1)
        self._cells_z = max(1, int(np.floor((max_z - self._min_z) / self._cell_size)) + 1)

        if self._cells_x * self._cells_z > MAX_CELLS:
            sugerido = np.sqrt(
                (max_x - self._min_x + 1.0) * (max_z - self._min_z + 1.0) / MAX_CELLS
            )
            raise ValueError(
                f"la celda {self._cell_size:.6g} pide "
                f"{self._cells_x * self._cells_z:.3e} celdas sobre un mundo de "
                f"{max_x - self._min_x:.1f}x{max_z - self._min_z:.1f}, por encima del "
                f"techo de {MAX_CELLS:.0e}. Con esta malla haría falta cell_size >= "
                f"{sugerido:.6g}, o un índice que no sea una rejilla uniforme"
            )

        cx0, cz0, cx1, cz1 = self._cell_span(bbox)
        span_x = (cx1 - cx0 + 1).astype(np.int64)
        span_z = (cz1 - cz0 + 1).astype(np.int64)
        per_tri = span_x * span_z

        # La expansión uno-a-muchos que `SpatialGrid` no puede hacer: allí cada
        # elemento aporta **una** entrada y `bincount` basta. Aquí un triángulo
        # aporta entre 1 y cientos, y el par (celda, triángulo) se materializa
        # con repeat/cumsum antes de agrupar.
        total = int(per_tri.sum())
        tri = np.repeat(np.arange(mesh.count, dtype=np.int64), per_tri)
        base = np.repeat(np.cumsum(per_tri) - per_tri, per_tri)
        offset = np.arange(total, dtype=np.int64) - base
        width = np.repeat(span_x, per_tri)
        cell = (np.repeat(cz0, per_tri) + offset // width) * self._cells_x + (
            np.repeat(cx0, per_tri) + offset % width
        )

        # **Aquí se recorta por HUELLA, no por caja.** Ver `_footprint_mask`.
        n_cells = self._cells_x * self._cells_z
        keep = self._footprint_mask(cell, tri)
        cell, tri = cell[keep], tri[keep]

        self._counts = np.bincount(cell, minlength=n_cells).astype(np.int64)
        self._start = np.zeros(n_cells + 1, dtype=np.int64)
        np.cumsum(self._counts, out=self._start[1:])

        # Mismo truco que `SpatialGrid.rebuild`: una clave combinada ordenada en
        # su lugar en vez de un argsort estable, que cuesta 1,86–2,65× y asigna
        # un array nuevo por llamada. Dentro de una celda el desempate es el
        # índice del triángulo, que es justo el orden que queremos.
        key = cell * (mesh.count + 1) + tri
        key.sort()
        self._order = (key % (mesh.count + 1)).astype(np.int32)

        # Rango Y por celda, para descartar una celda entera sin mirar dentro.
        # `reduceat` sobre los inicios en vez de `minimum.at`, que es un orden de
        # magnitud más lento; las celdas vacías se rellenan después porque
        # `reduceat` sobre un segmento vacío devuelve el elemento del inicio.
        y_range = mesh.y_range[self._order]
        self._y_low = np.full(n_cells, np.inf, dtype=np.float32)
        self._y_high = np.full(n_cells, -np.inf, dtype=np.float32)
        nonempty = np.flatnonzero(self._counts > 0)
        if len(nonempty):
            starts = self._start[nonempty]
            self._y_low[nonempty] = np.minimum.reduceat(y_range[:, 0], starts)
            self._y_high[nonempty] = np.maximum.reduceat(y_range[:, 1], starts)
        self._max_occupancy = int(self._counts.max())

    def _footprint_mask(self, cell: np.ndarray, tri: np.ndarray) -> np.ndarray:
        """Qué pares `(celda, triángulo)` sobreviven: los que se **tocan** de verdad.

        ## Por qué existe, con el número

        La expansión de arriba mete cada triángulo en todas las celdas que corta
        su **caja XZ**. El docstring de esta clase promete la huella, y la caja
        no es la huella: la caja XZ mediana de un triángulo de la referencia mide
        entre **2,00 y 3,63 veces** el área real del triángulo.

        Eso no es un desperdicio de memoria, es un **suelo de ocupación que
        ninguna celda baja**. Con `cell_size -> 0` la ocupación converge al
        número máximo de cajas que cubren un mismo punto, y ese número no depende
        de la celda. Medido sobre la colisión real de la referencia:

            nivel            suelo por CAJA   por huella EXACTA   ganancia
            castle_grounds         16                 5            x3,20
            bob                    38                 6            x6,33
            castle_inside          25                 6            x4,17
            bbh                    30                12            x2,50

        En `bob` y `bbh` el suelo por caja está en o por encima de
        `MAX_CELL_OCCUPANCY`, así que **ninguna parametrización de rejilla
        uniforme podía cumplirlo**. La causa era la política de inserción, no la
        geometría, y por eso el arreglo es esto y no un BVH.

        ## Es CONSERVADOR, y esa palabra es el contrato

        Sólo se quitan pares donde el triángulo **no toca** la caja de la celda.
        Un par que se quede de más cuesta un candidato; un par que se pierda es
        un contacto que el motor deja de ver, y eso sería una corrupción
        silenciosa. Por eso la caja se dilata `_FOOTPRINT_EPS` antes de decidir:
        ante la duda, se conserva.

        ## El mecanismo: SAT 2D, tres ejes

        Los dos ejes de la caja no dicen nada aquí —la expansión por caja ya
        garantiza el solape en X y en Z—, así que sólo quedan las **tres normales
        de las aristas** del triángulo. Para cada una se proyecta el triángulo y
        la caja y se mira si los intervalos se cortan.
        """
        if len(cell) == 0:
            return np.ones(0, dtype=bool)
        mesh = self._mesh
        cs = self._cell_size
        half = 0.5 * cs + _FOOTPRINT_EPS * cs

        cx = (cell % self._cells_x).astype(np.float64)
        cz = (cell // self._cells_x).astype(np.float64)
        center_x = self._min_x + (cx + 0.5) * cs
        center_z = self._min_z + (cz + 0.5) * cs

        ax = mesh.v0[tri, 0].astype(np.float64)
        az = mesh.v0[tri, 2].astype(np.float64)
        bx = mesh.v1[tri, 0].astype(np.float64)
        bz = mesh.v1[tri, 2].astype(np.float64)
        gx = mesh.v2[tri, 0].astype(np.float64)
        gz = mesh.v2[tri, 2].astype(np.float64)

        keep = np.ones(len(cell), dtype=bool)
        for (p0x, p0z), (p1x, p1z) in (
            ((ax, az), (bx, bz)),
            ((bx, bz), (gx, gz)),
            ((gx, gz), (ax, az)),
        ):
            # Normal de la arista en XZ. Si la arista es degenerada en XZ -- un
            # triangulo visto de canto-- la normal sale cero y el eje no separa
            # nada: `radius` y las tres proyecciones valen 0, el intervalo se
            # corta consigo mismo y el par se conserva. Que es lo correcto.
            nx = -(p1z - p0z)
            nz = p1x - p0x
            radius = half * (np.abs(nx) + np.abs(nz))
            centro = nx * center_x + nz * center_z
            pa = nx * ax + nz * az
            pb = nx * bx + nz * bz
            pc = nx * gx + nz * gz
            lo = np.minimum(np.minimum(pa, pb), pc)
            hi = np.maximum(np.maximum(pa, pb), pc)
            keep &= (lo <= centro + radius) & (hi >= centro - radius)
        return keep

    def _cell_span(self, bbox: np.ndarray):
        """Rango de celdas `(cx0, cz0, cx1, cz1)` que cubre cada caja XZ."""
        cx0 = np.floor((bbox[:, 0] - self._min_x) / self._cell_size).astype(np.int64)
        cz0 = np.floor((bbox[:, 1] - self._min_z) / self._cell_size).astype(np.int64)
        cx1 = np.floor((bbox[:, 2] - self._min_x) / self._cell_size).astype(np.int64)
        cz1 = np.floor((bbox[:, 3] - self._min_z) / self._cell_size).astype(np.int64)
        np.clip(cx0, 0, self._cells_x - 1, out=cx0)
        np.clip(cx1, 0, self._cells_x - 1, out=cx1)
        np.clip(cz0, 0, self._cells_z - 1, out=cz0)
        np.clip(cz1, 0, self._cells_z - 1, out=cz1)
        return cx0, cz0, cx1, cz1

    @property
    def mesh(self) -> CollisionMesh:
        """La malla indexada."""
        return self._mesh

    @property
    def cell_size(self) -> float:
        """Lado de la celda. Parámetro **declarado**, no adivinado."""
        return self._cell_size

    @property
    def shape(self) -> tuple[int, int]:
        """Celdas en X y en Z."""
        return self._cells_x, self._cells_z

    @property
    def entries(self) -> int:
        """Pares (celda, triángulo). Es la memoria del índice y su dilatación.

        Con inserción por caja, un triángulo aporta entre 2,5 y 186 entradas
        según el tamaño de celda: es la razón exacta por la que `SpatialGrid`,
        que indexa un elemento en una celda, no servía aquí.
        """
        return len(self._order)

    @property
    def max_occupancy(self) -> int:
        """Triángulos en la celda más llena. **La guarda de la celda.**

        Por encima de `MAX_CELL_OCCUPANCY` la rejilla ya perdió contra un BVH, y
        este número lo dice sin cronometrar: pasa de 23 a 118 entre una malla
        uniforme y una con el 90 % de los triángulos concentrados.
        """
        return self._max_occupancy

    @property
    def origin(self) -> tuple[float, float]:
        """Esquina mínima en XZ desde la que se cuentan las celdas."""
        return self._min_x, self._min_z

    @property
    def order(self) -> np.ndarray:
        """Triángulos agrupados por celda. Vista, no copia: **no se escribe.**

        Es público por el mismo motivo por el que lo es en
        `engine.spatial.grid.SpatialGrid`: `ScalarCollider` lo necesita para
        construir su copia en listas de Python, y que alcanzara `_order`
        convertiría un detalle interno en contrato sin decirlo.
        """
        return self._order

    @property
    def start(self) -> np.ndarray:
        """Desplazamiento de cada celda dentro de `order`, con centinela final."""
        return self._start

    @property
    def counts(self) -> np.ndarray:
        """Cuántos triángulos hay en cada celda."""
        return self._counts

    def cell_of_point(self, x: np.ndarray, z: np.ndarray) -> np.ndarray:
        """Celda de cada punto, recortada al borde de la rejilla.

        Recortar es correcto y no pierde nada: fuera de la caja de la malla no
        hay triángulo cuya proyección contenga al punto, así que el test exacto
        descarta igual. Lo que evita es una rama especial por punto fuera.
        """
        cx = np.floor((x - self._min_x) / self._cell_size).astype(np.int64)
        cz = np.floor((z - self._min_z) / self._cell_size).astype(np.int64)
        np.clip(cx, 0, self._cells_x - 1, out=cx)
        np.clip(cz, 0, self._cells_z - 1, out=cz)
        return cz * self._cells_x + cx

    def candidates_at(self, x: np.ndarray, z: np.ndarray):
        """Pares `(punto, triángulo)` de la celda de cada punto. Arrays planos.

        La forma plana es deliberada: una matriz `puntos × triángulos` no cabe
        —10.000 × 43.808 son 438 millones de elementos— y además desperdicia el
        trabajo, porque cada punto tiene su propio puñado de candidatos.
        """
        cell = self.cell_of_point(x, z)
        return self._expand(cell, np.arange(len(cell), dtype=np.int64))

    def candidates_in_box(self, x: np.ndarray, z: np.ndarray, radius: float):
        """Igual, pero cubriendo la caja del cuerpo dilatada por su radio.

        **Ésta es la recolección de las consultas con radio, y no un anillo
        fijo.** Medido en el panel, con la celda suelta se pierden pares desde
        `r/cs = 0,10`; con anillo 3×3 se aguanta hasta `r/cs = 1,0` y se rompe
        después (44 pares perdidos a 1,5; 202 a 2,0); con la caja dilatada, cero
        en todo el barrido — y encima toca menos celdas (2,1 candidatos por
        cuerpo contra 4,3) y cuesta ×1,803 menos.

        **La dilatación va aquí y no en la inserción.** Dilatar al construir es
        ×1,68 más rápido y correcto para **exactamente un radio**: una rejilla
        construida con margen 0,5 y consultada con radio 2,0 pierde 85 pares en
        silencio. Es el modo de fallo que `engine.physics.collision` ya
        documentó a base de sufrirlo, y el ×1,68 no lo compra.
        """
        # `radius` admite escalar **o un valor por punto**. Lo segundo existe
        # porque `raycast` necesita la caja de *su* segmento y no la del más
        # largo del lote: con un radio común, un rayo largo dilataba la caja de
        # todos y multiplicaba los candidatos por 88.
        radius = np.asarray(radius, dtype=np.float32)
        box = np.stack((x - radius, z - radius, x + radius, z + radius), axis=1)
        cx0, cz0, cx1, cz1 = self._cell_span(box)
        span_x = cx1 - cx0 + 1
        span_z = cz1 - cz0 + 1
        per_point = span_x * span_z

        total = int(per_point.sum())
        point = np.repeat(np.arange(len(x), dtype=np.int64), per_point)
        base = np.repeat(np.cumsum(per_point) - per_point, per_point)
        offset = np.arange(total, dtype=np.int64) - base
        width = np.repeat(span_x, per_point)
        cell = (np.repeat(cz0, per_point) + offset // width) * self._cells_x + (
            np.repeat(cx0, per_point) + offset % width
        )
        return self._expand(cell, point)

    def _expand(self, cell: np.ndarray, owner: np.ndarray):
        """De (celda, dueño) a los pares (dueño, triángulo) de esas celdas."""
        counts = self._counts[cell]
        total = int(counts.sum())
        if total == 0:
            empty_i = np.empty(0, dtype=np.int64)
            return empty_i, np.empty(0, dtype=np.int32)
        repeated = np.repeat(owner, counts)
        base = np.repeat(np.cumsum(counts) - counts, counts)
        offset = np.arange(total, dtype=np.int64) - base
        tri = self._order[np.repeat(self._start[cell], counts) + offset]
        return repeated, tri

    def y_bounds_of(self, cell: np.ndarray):
        """Rango vertical de cada celda. `(+inf, -inf)` si está vacía."""
        return self._y_low[cell], self._y_high[cell]
