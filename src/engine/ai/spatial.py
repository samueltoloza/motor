"""Consulta espacial de objetivo (L3).

El patrón que el panel de diseño añadió: el slice necesita «el recurso libre más
cercano» y el motor **no tenía ninguna estructura espacial**.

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
        "_conteo",
        "_inicio",
        "_orden",
        "cell_size",
        "cells_x",
        "cells_z",
        "generation",
        "n_indexados",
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
        # Rejilla por conteo: un `bincount` y un `argsort` bastan, y ambos son
        # vectorizados. Nada de listas de listas — serían objetos por celda y por
        # frame, que es justo lo que la Constitución §5 prohíbe.
        self._conteo = np.zeros(n_celdas, dtype=np.int32)
        self._inicio = np.zeros(n_celdas + 1, dtype=np.int32)
        self._orden = np.zeros(0, dtype=np.int32)
        self.generation = 0
        self.n_indexados = 0

    @property
    def n_cells(self) -> int:
        return self.cells_x * self.cells_z

    def cell_of(self, xz: np.ndarray) -> np.ndarray:
        """Índice de celda de cada punto ``(n, 2)``. Recorta a la rejilla."""
        cx = ((xz[:, 0] - self.origin[0]) / self.cell_size).astype(np.int32)
        cz = ((xz[:, 1] - self.origin[1]) / self.cell_size).astype(np.int32)
        np.clip(cx, 0, self.cells_x - 1, out=cx)
        np.clip(cz, 0, self.cells_z - 1, out=cz)
        return cz * self.cells_x + cx

    def rebuild(self, xz: np.ndarray) -> None:
        """Reconstruye el índice con las posiciones dadas. **Fuera del frame o
        amortizado**: es O(celdas + puntos), no O(agentes)."""
        celdas = self.cell_of(xz)
        conteo = np.bincount(celdas, minlength=self.n_cells).astype(np.int32)
        self._conteo[:] = conteo
        np.cumsum(conteo, out=self._inicio[1:])
        self._inicio[0] = 0
        # `argsort` estable agrupa los índices por celda en un solo array.
        self._orden = np.argsort(celdas, kind="stable").astype(np.int32)
        self.n_indexados = len(xz)
        self.generation += 1

    def nearest(
        self,
        consultas_xz: np.ndarray,
        objetivos_xz: np.ndarray,
        *,
        libre: np.ndarray | None = None,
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
        n = len(consultas_xz)
        salida = out if out is not None else np.empty(n, dtype=np.int32)
        salida[:] = -1
        if n == 0 or len(objetivos_xz) == 0:
            return salida
        # El indice guarda posiciones de OTRO array: si el numero de objetivos
        # cambio desde el ultimo `rebuild`, los indices ya no significan lo
        # mismo. Al menguar lanza un IndexError incomprensible y **al crecer
        # devuelve el objetivo equivocado en silencio**, que es peor.
        if len(objetivos_xz) != self.n_indexados:
            raise RhiGridDesincronizada(
                f"la rejilla indexo {self.n_indexados} objetivos y la consulta trae "
                f"{len(objetivos_xz)}: llama a `rebuild` antes de consultar"
            )

        mejor = np.full(n, np.inf, dtype=np.float32)
        cx = ((consultas_xz[:, 0] - self.origin[0]) / self.cell_size).astype(np.int32)
        cz = ((consultas_xz[:, 1] - self.origin[1]) / self.cell_size).astype(np.int32)
        np.clip(cx, 0, self.cells_x - 1, out=cx)
        np.clip(cz, 0, self.cells_z - 1, out=cz)

        # Se recorre el vecindario celda a celda, pero **todas las consultas a la
        # vez**: el bucle es sobre las (2r+1)² celdas del anillo, no sobre los
        # agentes. Con r=1 son 9 iteraciones para cualquier número de agentes.
        for dz in range(-rings, rings + 1):
            for dx in range(-rings, rings + 1):
                vx = cx + dx
                vz = cz + dz
                dentro = (vx >= 0) & (vx < self.cells_x) & (vz >= 0) & (vz < self.cells_z)
                if not dentro.any():
                    continue
                celda = np.where(dentro, vz * self.cells_x + vx, 0)
                ini = self._inicio[celda]
                cuantos = np.where(dentro, self._inicio[celda + 1] - ini, 0)
                total = int(cuantos.sum())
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
                filas_rep = np.repeat(np.arange(n, dtype=np.int32), cuantos)
                base = np.cumsum(cuantos) - cuantos
                desplazamiento = np.arange(total, dtype=np.int32) - np.repeat(base, cuantos)
                cand = self._orden[np.repeat(ini, cuantos) + desplazamiento]
                if libre is not None:
                    vivos = libre[cand]
                    filas_rep = filas_rep[vivos]
                    cand = cand[vivos]
                    if not len(cand):
                        continue
                dxx = objetivos_xz[cand, 0] - consultas_xz[filas_rep, 0]
                dzz = objetivos_xz[cand, 1] - consultas_xz[filas_rep, 1]
                dist = (dxx * dxx + dzz * dzz).astype(np.float32)
                # El mejor de cada fila **dentro de esta celda**: ordenar por
                # (fila, distancia) y quedarse con el primero de cada fila.
                orden = np.lexsort((dist, filas_rep))
                filas_ord = filas_rep[orden]
                primero = np.ones(len(filas_ord), dtype=bool)
                primero[1:] = filas_ord[1:] != filas_ord[:-1]
                candidatas = filas_ord[primero]
                distancias = dist[orden][primero]
                elegidas = cand[orden][primero]
                # …y contra lo mejor de las celdas anteriores.
                mejora = distancias < mejor[candidatas]
                if mejora.any():
                    destino = candidatas[mejora]
                    mejor[destino] = distancias[mejora]
                    salida[destino] = elegidas[mejora]
        return salida


def sin_objetivo(indices: np.ndarray) -> int:
    """Cuántas consultas se quedaron sin candidato. **Instrumento del fallback.**

    Existe como función con nombre para que el juego no tenga que acordarse de
    que ``-1`` es el centinela, y para que el test del criterio pueda exigir que
    sea cero cuando hay recursos libres al alcance.
    """
    return int(np.count_nonzero(indices < 0))
