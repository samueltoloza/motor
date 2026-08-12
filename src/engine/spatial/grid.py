"""Rejilla uniforme sobre el plano XZ (L2).

Vivía en `engine.ai` (L3) y bajó aquí en la Fase 7, porque `engine.physics`
también es L3 y **dos módulos de la misma capa no deben depender entre sí**. El
panel de diseño ejecutó la mudanza antes de decidirla: 6 ficheros, +14/−8 líneas,
cero tests rotos y coste de rendimiento cero medido pareado con salida
bit-idéntica. La frase «bajarla rompe imports existentes» resultó falsa: solo
tres sitios importaban `SpatialGrid`.

**Dos instancias, nunca una.** La IA y la física no comparten rejilla, y esto no
es higiene sino un modo de fallo medido: indexan cosas distintas (recursos contra
agentes), con celda distinta (~9,8 contra el diámetro de contacto) y cadencia
distinta (1 de cada 8 frames contra cada frame). Si se comparte la instancia y
los conteos coinciden por casualidad, la guarda `RhiGridDesincronizada` **no
dispara** y `nearest` devuelve el objetivo equivocado en el 91–97 % de las
consultas, con `sin_objetivo()` reportando cero. Sin excepción, sin `-1`, sin log.

El patrón que el panel de la Fase 6 añadió: el slice necesita «el recurso libre
más cercano» y el motor **no tenía ninguna estructura espacial**.

Cuatro cosas se declaran aquí porque el diseño obliga a declararlas, y las cuatro
tienen su razón medida:

1. **La estructura**: rejilla uniforme de celdas. Su mantenimiento es O(celdas),
   independiente del número de agentes.
2. **La cota de candidatos**: cada consulta mira un anillo de celdas acotado, no
   todos los recursos. Sin cota, la consulta es O(agentes × recursos).
3. **La política de reconstrucción**: el índice **no** se reconstruye entero cada
   frame — eso domina el frame. Amortizado 1 de cada N baja a 0,20–0,94× el coste
   de decidir.
4. **El fallback**: qué pasa cuando el anillo se agota sin encontrar nada. Es un
   modo de fallo real y silencioso: en el panel, una celda mal dimensionada dejó
   al **16,16 %** de los agentes sin candidato sin que nada lo dijera.

La reelección es **dirigida por evento**: un agente elige destino una vez y lo
conserva hasta llegar. En régimen permanente solo reeligen el 5–8 % por frame, y
la consulta cae al 1,2–2,3 % del frame. Recalcular por rebanada sería tirar el
trabajo de un agente que ya iba a algún sitio.
"""

import numpy as np


class RhiGridDesincronizada(RuntimeError):
    """La rejilla se consulta con un numero de objetivos distinto al indexado."""


class SpatialGrid:
    """Rejilla uniforme sobre el plano XZ para «lo más cercano».

    Se dimensiona una vez con la extensión del mundo y el tamaño de celda. El
    tamaño de celda es un parámetro **declarado**, no adivinado: demasiado grande
    y cada consulta mira demasiados candidatos; demasiado pequeño y el anillo se
    agota antes de encontrar nada.
    """

    __slots__ = (
        "_celda",
        "_clave",
        "_counts",
        "_order",
        "_start",
        "cell_size",
        "cells_x",
        "cells_z",
        "generation",
        "n_indexed",
        "origin",
    )

    def __init__(
        self, *, origin: tuple[float, float], extent: tuple[float, float], cell_size: float
    ) -> None:
        if cell_size <= 0:
            raise ValueError(f"cell_size={cell_size}: debe ser positivo")
        if extent[0] <= 0 or extent[1] <= 0:
            raise ValueError(f"extent={extent}: debe ser positivo en las dos dimensiones")
        self.origin = (float(origin[0]), float(origin[1]))
        self.cell_size = float(cell_size)
        self.cells_x = max(int(extent[0] / cell_size), 1)
        self.cells_z = max(int(extent[1] / cell_size), 1)
        n_celdas = self.cells_x * self.cells_z
        # Cota de celdas. No existía ninguna validación, y la revisión
        # adversarial midió que el margen de la configuración enviada es 1,95×:
        # delgado. 2^31 celdas es una rejilla que nadie quiere y que rompería la
        # clave combinada antes de romper la memoria.
        if n_celdas >= 2**31:
            raise ValueError(
                f"{n_celdas} celdas: la rejilla no admite 2^31 o mas "
                f"(extent={extent}, cell_size={cell_size})"
            )
        # Rejilla por conteo: un `bincount` y un `argsort` bastan, y ambos son
        # vectorizados. Nada de listas de listas — serían objetos por celda y por
        # frame, que es justo lo que la Constitución §5 prohíbe.
        self._counts = np.zeros(n_celdas, dtype=np.int32)
        self._start = np.zeros(n_celdas + 1, dtype=np.int32)
        self._order = np.zeros(0, dtype=np.int32)
        # Buffer de claves del rebuild in-place. Crece por demanda y se
        # reutiliza: es lo que hace que el rebuild no asigne por frame en
        # régimen permanente (Fase 7, criterio F).
        self._clave = np.zeros(0, dtype=np.int64)
        # Celda de cada punto, en el orden de entrada. Se calcula igualmente
        # dentro de `rebuild`, así que guardarla es gratis — y evita que quien
        # la necesite la reconstruya recorriendo las celdas, que es O(celdas) y
        # no O(puntos).
        self._celda = np.zeros(0, dtype=np.int64)
        self.generation = 0
        self.n_indexed = 0

    @property
    def n_cells(self) -> int:
        return self.cells_x * self.cells_z

    def cell_of(self, xz: np.ndarray) -> np.ndarray:
        """Índice de celda de cada punto ``(n, 2)``. Recorta a la rejilla.

        Devuelve **int64**, y no es un detalle de tipos. Con int32, la clave
        combinada de `rebuild` (``celda*(n+1) + índice``) desborda, y la
        revisión adversarial acotó el régimen en que ese desbordamiento es
        **silencioso**: ocurre si y solo si ``n+1`` es potencia de dos, porque
        entonces ``n+1`` divide a 2³², el módulo sigue recuperando el índice y
        `orden` sale como permutación válida —así que ningún aserto de
        permutación lo caza— mientras el **agrupamiento por celda es basura**.
        Medido: `nearest` devolvió **300 de 300 respuestas erróneas con
        `sin_objetivo` = 0 y sin una sola excepción**.
        """
        cx = ((xz[:, 0] - self.origin[0]) / self.cell_size).astype(np.int64)
        cz = ((xz[:, 1] - self.origin[1]) / self.cell_size).astype(np.int64)
        np.clip(cx, 0, self.cells_x - 1, out=cx)
        np.clip(cz, 0, self.cells_z - 1, out=cz)
        return cz * self.cells_x + cx

    def rebuild(self, xz: np.ndarray) -> None:
        """Reconstruye el índice con las posiciones dadas.

        Para la IA es O(celdas + puntos) y va amortizado (1 de cada N frames).
        Para la física va **cada frame**, porque los agentes se mueven, y ahí su
        coste es 100 % aditivo: 0,33 ms a 2.000 agentes y 2,62 a 20.000, medido
        pareado. Por eso el camino es el in-place y no el obvio.

        **El agrupamiento por celda no se hace con `np.argsort(kind="stable")`.**
        El argsort estable cuesta 1,86–2,65× el argsort por defecto y devuelve un
        array nuevo por llamada. Se ordena en su lugar una clave combinada
        ``celda*(n+1) + índice``, cuyo orden ascendente es exactamente el orden
        estable por celda —dentro de una celda, el desempate es el índice— y del
        que el índice se recupera con un módulo. Medido: 1,3–2,2× más rápido y
        3,7–7,2× menos pico de asignación (153.624 → 21.309 B a n=2.000;
        374.088 → 70.813 B a n=20.000), con `_orden`, `_inicio` y `_conteo`
        **bit a bit idénticos** al camino anterior. No cambia el algoritmo:
        cambia quién reserva la memoria.
        """
        n = len(xz)
        celdas = self.cell_of(xz)
        counts = np.bincount(celdas, minlength=self.n_cells)
        self._counts[:] = counts
        np.cumsum(self._counts, out=self._start[1:])
        self._start[0] = 0
        if len(self._clave) < n:
            # Crece por demanda, nunca mengua: el objetivo es que en régimen
            # permanente esta rama no se tome ni una vez.
            self._clave = np.empty(n, dtype=np.int64)
            self._order = np.empty(n, dtype=np.int32)
        clave = self._clave[:n]
        # `n+1` y no `n`: el índice máximo es n-1, así que el factor debe ser
        # estrictamente mayor que cualquier índice para que dos celdas distintas
        # nunca solapen sus rangos de clave.
        np.multiply(celdas, n + 1, out=clave, casting="unsafe")
        clave += np.arange(n, dtype=np.int64)
        clave.sort()  # in-place: no asigna
        np.mod(clave, n + 1, out=clave)
        self._order[:n] = clave
        if len(self._celda) < n:
            self._celda = np.empty(n, dtype=np.int64)
        self._celda[:n] = celdas
        self.n_indexed = n
        self.generation += 1

    @property
    def order(self) -> np.ndarray:
        """Índices agrupados por celda. Vista, no copia: **no se escribe.**

        Es lo que `engine.physics` necesita para generar pares sin reconstruir
        nada, y por eso es público. La alternativa —que la física alcance
        `_orden`— convierte un detalle en contrato sin decirlo.
        """
        return self._order[: self.n_indexed]

    @property
    def start(self) -> np.ndarray:
        """Desplazamiento de cada celda dentro de `orden`, con centinela final."""
        return self._start

    @property
    def counts(self) -> np.ndarray:
        """Cuántos puntos hay en cada celda."""
        return self._counts

    def grouping_is_valid(self) -> bool:
        """El invariante que de verdad distingue una rejilla sana de una rota.

        **No es «`orden` es una permutación».** En el régimen silencioso del
        desbordamiento que la revisión adversarial encontró, `orden` *sí* es una
        permutación válida y el agrupamiento es basura: un aserto de permutación
        pasa. Lo que no puede pasar es que las celdas salgan desordenadas.
        """
        if self.n_indexed == 0:
            return True
        return bool(np.all(np.diff(self.cell_of_point[self.order]) >= 0))

    @property
    def cell_of_point(self) -> np.ndarray:
        """Celda de cada punto, en el orden de entrada.

        Existe para que nadie tenga que reconstruirla con
        ``np.repeat(arange(n_cells), conteo)``, que es O(celdas) y por tanto
        **independiente del número de puntos**: con celda del tamaño del
        diámetro de contacto, un mundo de 240×240 tiene 57.600 celdas contra
        2.000 agentes, y ese suelo llegó a ser la partida dominante del frame de
        física — 3,68 ms de los que la mayor parte no eran pares.
        """
        return self._celda[: self.n_indexed]

    def nearest(
        self,
        queries_xz: np.ndarray,
        targets_xz: np.ndarray,
        *,
        free: np.ndarray | None = None,
        rings: int = 1,
        out: np.ndarray | None = None,
    ) -> np.ndarray:
        """Para cada consulta, el índice del objetivo libre más cercano.

        Devuelve ``-1`` donde no se encontró nada dentro del anillo — **el
        fallback es explícito y contable**, no un cero que se confunda con el
        objetivo 0. El llamante debe mirar ese ``-1``: es el modo de fallo que
        dejó al 16 % de los agentes parados en silencio durante el panel.

        ``rings`` es la **cota de candidatos**: cuántas celdas alrededor se miran.
        """
        n = len(queries_xz)
        output = out if out is not None else np.empty(n, dtype=np.int32)
        output[:] = -1
        if n == 0 or len(targets_xz) == 0:
            return output
        # El indice guarda posiciones de OTRO array: si el numero de objetivos
        # cambio desde el ultimo `rebuild`, los indices ya no significan lo
        # mismo. Al menguar lanza un IndexError incomprensible y **al crecer
        # devuelve el objetivo equivocado en silencio**, que es peor.
        if len(targets_xz) != self.n_indexed:
            raise RhiGridDesincronizada(
                f"la rejilla indexo {self.n_indexed} objetivos y la consulta trae "
                f"{len(targets_xz)}: llama a `rebuild` antes de consultar"
            )

        # --- Nivel C: el mismo recorrido, sin materializar candidatos -------
        #
        # Es el 72,9-83,8 % de `asignar_objetivos` medido en el subsistema 19, y
        # ese sistema es el 56 % del presupuesto del frame. El envoltorio se
        # NIEGA si no puede garantizar la equivalencia (dtype, forma o stride
        # inesperados) y entonces se sigue por aquí: el camino de numpy es la
        # referencia contra la que el criterio C9 compara índice a índice.
        from engine.native import vecino as _vecino

        if _vecino.nearest(self, queries_xz, targets_xz, free=free, rings=rings, output=output):
            return output

        best = np.full(n, np.inf, dtype=np.float32)
        cx = ((queries_xz[:, 0] - self.origin[0]) / self.cell_size).astype(np.int32)
        cz = ((queries_xz[:, 1] - self.origin[1]) / self.cell_size).astype(np.int32)
        np.clip(cx, 0, self.cells_x - 1, out=cx)
        np.clip(cz, 0, self.cells_z - 1, out=cz)

        # Se recorre el vecindario celda a celda, pero **todas las consultas a la
        # vez**: el bucle es sobre las (2r+1)² celdas del anillo, no sobre los
        # agentes. Con r=1 son 9 iteraciones para cualquier número de agentes.
        for dz in range(-rings, rings + 1):
            for dx in range(-rings, rings + 1):
                vx = cx + dx
                vz = cz + dz
                inside = (vx >= 0) & (vx < self.cells_x) & (vz >= 0) & (vz < self.cells_z)
                if not inside.any():
                    continue
                cell = np.where(inside, vz * self.cells_x + vx, 0)
                start_ = self._start[cell]
                how_many = np.where(inside, self._start[cell + 1] - start_, 0)
                total = int(how_many.sum())
                if total == 0:
                    continue
                # **Todos los candidatos de esta celda, de golpe.** La versión
                # anterior iteraba por «profundidad» —en la pasada k, el k-ésimo
                # objetivo de cada celda— y eso son decenas de llamadas de numpy
                # sobre arrays diminutos, que es un impuesto de ~1 µs cada una y
                # no una optimización. Medido en el slice: 5,07 ms de sim con
                # 3.000 agentes, casi todo aquí.
                #
                # `repeat` expande cada consulta tantas veces como candidatos
                # tenga su celda, y la resta de los inicios acumulados da el
                # desplazamiento dentro de la celda. Son seis llamadas de numpy
                # por celda, sean 2 candidatos o 2.000.
                rep_rows = np.repeat(np.arange(n, dtype=np.int32), how_many)
                base = np.cumsum(how_many) - how_many
                offset_ = np.arange(total, dtype=np.int32) - np.repeat(base, how_many)
                cand = self._order[np.repeat(start_, how_many) + offset_]
                if free is not None:
                    vivos = free[cand]
                    rep_rows = rep_rows[vivos]
                    cand = cand[vivos]
                    if not len(cand):
                        continue
                dxx = targets_xz[cand, 0] - queries_xz[rep_rows, 0]
                dzz = targets_xz[cand, 1] - queries_xz[rep_rows, 1]
                dist = (dxx * dxx + dzz * dzz).astype(np.float32)
                # El mejor de cada fila **dentro de esta celda**: ordenar por
                # (fila, distancia) y quedarse con el primero de cada fila.
                order = np.lexsort((dist, rep_rows))
                filas_ord = rep_rows[order]
                primero = np.ones(len(filas_ord), dtype=bool)
                primero[1:] = filas_ord[1:] != filas_ord[:-1]
                candidatas = filas_ord[primero]
                distancias = dist[order][primero]
                elegidas = cand[order][primero]
                # …y contra lo mejor de las celdas anteriores.
                mejora = distancias < best[candidatas]
                if mejora.any():
                    destino = candidatas[mejora]
                    best[destino] = distancias[mejora]
                    output[destino] = elegidas[mejora]
        return output

    def within_radius(
        self,
        queries_xz: np.ndarray,
        targets_xz: np.ndarray,
        radius: float,
    ) -> tuple[np.ndarray, np.ndarray, int]:
        """Para cada consulta, **todos** los objetivos dentro de `radius`.

        Devuelve `(offsets, indices, candidatos)` en forma CSR: los objetivos de
        la consulta `i` son `indices[offsets[i]:offsets[i+1]]`. Y el tercero es
        cuántos candidatos hubo que mirar, que es el instrumento del desperdicio
        —ver abajo— y no un adorno.

        **Existe porque la Fase 13 la necesita y no estaba.** El panel de la
        Fase 12 lo dejó anotado en el expediente de red: `SpatialGrid` solo sabía
        responder «el más cercano, k=1», y el interés por cliente pregunta lo
        contrario. El panel de la Fase 13 midió que **sí cabe aquí**, en la
        rejilla, y no en un subsistema propio.

        El bucle va sobre las **(2r+1)² celdas del anillo**, con todas las
        consultas a la vez — igual que `nearest`. Con celda de 12 m y radio 24
        son 25 iteraciones para cualquier número de clientes; hacerlo al revés,
        un bucle por cliente, es el patrón cuyo techo la Constitución §4 fija en
        ~5.000, y aquí los clientes son el eje que se quiere escalar.

        **El desperdicio está medido y se publica.** La rejilla responde por
        celdas y el radio es un círculo, así que se miran más candidatos de los
        que entran: el panel midió **2,2×** a radio 24 y **11,3×** a radio 6.
        Ese cociente es el que dice cuándo el tamaño de celda está mal elegido, y
        por eso sale de la función en vez de quedarse dentro.
        """
        queries_xz = np.asarray(queries_xz, dtype=np.float32).reshape(-1, 2)
        targets_xz = np.asarray(targets_xz, dtype=np.float32).reshape(-1, 2)
        if len(targets_xz) != self.n_indexed:
            raise RhiGridDesincronizada(
                f"la rejilla indexo {self.n_indexed} objetivos y la consulta trae "
                f"{len(targets_xz)}: llama a `rebuild` antes de consultar"
            )
        k = len(queries_xz)
        if k == 0 or self.n_indexed == 0:
            return np.zeros(k + 1, dtype=np.int64), np.zeros(0, dtype=np.int32), 0
        if radius <= 0.0:
            raise ValueError(f"radius={radius}: un radio no positivo no ve nada")

        rings = int(np.ceil(radius / self.cell_size))
        cx = ((queries_xz[:, 0] - self.origin[0]) / self.cell_size).astype(np.int64)
        cz = ((queries_xz[:, 1] - self.origin[1]) / self.cell_size).astype(np.int64)
        np.clip(cx, 0, self.cells_x - 1, out=cx)
        np.clip(cz, 0, self.cells_z - 1, out=cz)

        r2 = np.float32(radius * radius)
        owners: list[np.ndarray] = []
        neighbours: list[np.ndarray] = []
        candidates = 0
        order = self.order
        for dz in range(-rings, rings + 1):
            for dx in range(-rings, rings + 1):
                vx, vz = cx + dx, cz + dz
                inside = (vx >= 0) & (vx < self.cells_x) & (vz >= 0) & (vz < self.cells_z)
                if not inside.any():
                    continue
                rows = np.flatnonzero(inside)
                celdas = vz[rows] * self.cells_x + vx[rows]
                run_start = self._start[celdas].astype(np.int64)
                run_len = self._counts[celdas].astype(np.int64)
                total = int(run_len.sum())
                if not total:
                    continue
                candidates += total
                # Recorrido de tramos de longitud variable **sin bucle**: se
                # repite el inicio de cada tramo y se le suma un contador que se
                # reinicia en cada uno. Es lo mismo que haría un bucle anidado y
                # cuesta dos llamadas a numpy.
                base = np.repeat(run_start, run_len)
                running = np.zeros(len(run_len) + 1, dtype=np.int64)
                np.cumsum(run_len, out=running[1:])
                offset_local = np.arange(total, dtype=np.int64) - np.repeat(running[:-1], run_len)
                cand = order[base + offset_local]
                owner = np.repeat(rows, run_len)
                delta = targets_xz[cand] - queries_xz[owner]
                inside_circle = (delta[:, 0] ** 2 + delta[:, 1] ** 2) <= r2
                if not inside_circle.any():
                    continue
                owners.append(owner[inside_circle])
                neighbours.append(cand[inside_circle])

        if not owners:
            return np.zeros(k + 1, dtype=np.int64), np.zeros(0, dtype=np.int32), candidates
        owners_flat = np.concatenate(owners)
        neighbours_flat = np.concatenate(neighbours)
        # Estable, y la razón **no** es que el inestable varíe entre corridas —
        # `quicksort` es determinista con la misma entrada, así que esa
        # explicación sería falsa y ningún test la sostendría. La razón es que
        # con estable el orden dentro de una consulta **es el del anillo de
        # celdas**, que está definido por este código; con inestable es el que
        # elija la implementación de numpy, y entonces dos máquinas con versiones
        # distintas mandarían los mismos datos en otro orden. Sobre un cable eso
        # no se ve hasta que alguien compara paquetes byte a byte.
        sort_order = np.argsort(owners_flat, kind="stable")
        owners_flat = owners_flat[sort_order]
        neighbours_flat = neighbours_flat[sort_order].astype(np.int32)
        offsets = np.zeros(k + 1, dtype=np.int64)
        np.cumsum(np.bincount(owners_flat, minlength=k), out=offsets[1:])
        return offsets, neighbours_flat, candidates


def sin_objetivo(indices: np.ndarray) -> int:
    """Cuántas consultas se quedaron sin candidato. **Instrumento del fallback.**

    Existe como función con nombre para que el juego no tenga que acordarse de
    que ``-1`` es el centinela, y para que el test del criterio pueda exigir que
    sea cero cuando hay recursos libres al alcance.
    """
    return int(np.count_nonzero(indices < 0))
