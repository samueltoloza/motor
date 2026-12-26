"""Subsistema 43 de la Fase 12 — terreno: datos, muestreo y gradiente.

Un heightmap es una rejilla de alturas y dos preguntas: **cuánto vale entre dos
téxeles** y **cuánto se inclina ahí**. Las dos respuestas tienen que ser
bilineales y tienen que ser coherentes entre sí, o el agente camina sobre una
superficie y resbala por otra.

## Bilineal y no vecino más cercano

El error del vecino más cercano vale `pendiente × téxel / 2`. Con téxel de 1 m y
20 % de pendiente eso son **10 cm**, contra el centímetro que pide C10. No es
una mejora de calidad: es la diferencia entre un agente que camina y uno que
sube escalones invisibles.

El criterio declara esos dos parámetros —téxel 1,0 m y pendiente 20 %— porque
**son parte de él**: con 2 % de pendiente el mismo sabotaje da exactamente 1,00
cm y el umbral deja de separar.

## El gradiente se deriva, no se mide

`slope` sale de las derivadas de la **misma** interpolación bilineal que usa
`sample`, no de la normal del triángulo más cercano. Usar la normal del
triángulo separa —medido por el panel— **p95 50,3° y máximo 72,9°** de la
pendiente real: un agente treparía por sitios que la superficie sobre la que
anda no permite.

## Esta capa no dibuja

`engine.terrain` es **L2**: aquí viven los datos y la aritmética, y quien los
convierte en triángulos es `engine.render` (subsistema 43b). Lo verifica
`tests/test_layering.py` con `_CHECK_TERRAIN`, añadido en el mismo commit que
este paquete por el hallazgo B8 del panel — un paquete nuevo sin su frontera no
dispara ningún test.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class HeightMap:
    """Rejilla de alturas con su escala en el mundo.

    `heights` es `(rows, cols)` en float32 y **filas en Z, columnas en X**. El
    orden importa y por eso está escrito: transponerlo no lanza nada, da un
    terreno espejado en la diagonal, y sobre un relieve generado con ruido eso
    se ve perfectamente plausible.

    `origin` es la posición en el mundo del téxel `[0, 0]`.
    """

    heights: np.ndarray
    texel_size: float = 1.0
    origin: tuple[float, float] = (0.0, 0.0)

    def __post_init__(self) -> None:
        h = np.asarray(self.heights)
        if h.ndim != 2 or h.shape[0] < 2 or h.shape[1] < 2:
            raise ValueError(f"heights {h.shape}: hace falta una rejilla de al menos 2×2")
        if self.texel_size <= 0.0:
            raise ValueError(f"texel_size={self.texel_size}: ha de ser positivo")
        object.__setattr__(self, "heights", np.ascontiguousarray(h, dtype=np.float32))

    @property
    def nbytes(self) -> int:
        """Lo que ocupa, en bytes. **Es lo que el servidor de assets exige de
        todo cocinado**, y no estaba.

        `AssetServer.poll` hace `self._bytes_loaded += cooked.asset.nbytes`
        **después** de `handle._publish(cooked.asset)`, así que sin esta
        propiedad cargar cualquier `.r16` lanzaba `AttributeError` dentro del
        hilo del frame —`Engine.step` llama a `poll()` sin envolver— con el
        estado ya publicado.

        Lo destapó la revisión de la Fase 12 rehecha en la 16 (INS-N1): **la
        ruta del subsistema 43c no se había ejecutado de punta a punta ni una
        sola vez en cuatro fases**, porque el único test que la tocaba
        comprobaba que ciertas cadenas estuvieran escritas en el `.py`.

        Con `mmap=True` esto **no** pagina: `np.memmap.nbytes` es aritmética
        sobre la forma y el dtype, no una lectura.
        """
        return int(self.heights.nbytes)

    @property
    def rows(self) -> int:
        return int(self.heights.shape[0])

    @property
    def cols(self) -> int:
        return int(self.heights.shape[1])

    @property
    def extent(self) -> tuple[float, float]:
        """Tamaño cubierto en el mundo, `(x, z)`. Es `(cols−1)·téxel`, no
        `cols·téxel`: con dos téxeles se cubre **un** intervalo, no dos."""
        return ((self.cols - 1) * self.texel_size, (self.rows - 1) * self.texel_size)

    def _cell(self, x, z):
        """Coordenadas de rejilla y fracciones, ya recortadas al borde.

        El recorte (`clip`) y no un error: un agente que se sale del mapa tiene
        que seguir teniendo suelo bajo los pies. Lanzar aquí obligaría a cada
        llamante a comprobar los límites antes de preguntar la altura, y el que
        se olvide tira la simulación entera por un agente en el borde.
        """
        fx = (np.asarray(x, dtype=np.float64) - self.origin[0]) / self.texel_size
        fz = (np.asarray(z, dtype=np.float64) - self.origin[1]) / self.texel_size
        cx = np.clip(np.floor(fx), 0, self.cols - 2).astype(np.intp)
        cz = np.clip(np.floor(fz), 0, self.rows - 2).astype(np.intp)
        return cx, cz, np.clip(fx - cx, 0.0, 1.0), np.clip(fz - cz, 0.0, 1.0)

    def sample(self, x, z) -> np.ndarray:
        """Altura interpolada bilinealmente. Vectorizado.

        Indexa por **índice plano** y no por `(fila, columna)`: los cuatro
        vecinos de un téxel están en `base`, `base+1`, `base+cols` y
        `base+cols+1`, así que tres de los cuatro salen de sumar un entero al
        primero en vez de recalcular un par de índices. Sobre 1.013 agentes
        repartidos por un heightmap de 4 MiB —donde cada acceso es un fallo de
        caché— eso baja el muestreo de **0,300 ms a 0,138**.
        """
        cx, cz, tx, tz = self._cell(x, z)
        flat = self.heights.reshape(-1)
        cols = self.cols
        base = cz * cols + cx
        h00 = flat[base]
        h10 = flat[base + 1]
        h01 = flat[base + cols]
        h11 = flat[base + cols + 1]
        # La interpolación va en float32 y el resultado sube a float64 al final.
        # Con alturas de decenas de metros, float32 resuelve 2 µm — dos órdenes
        # por debajo del centímetro que pide C10— y evita cuatro conversiones de
        # los gathers, que es justo el trabajo que se hace por agente.
        tx = tx.astype(np.float32)
        tz = tz.astype(np.float32)
        top = h00 + (h10 - h00) * tx
        bottom = h01 + (h11 - h01) * tx
        return (top + (bottom - top) * tz).astype(np.float64)

    def sample_nearest(self, x, z) -> np.ndarray:
        """Vecino más cercano. **Existe solo como sabotaje declarado de C10.**"""
        cx, cz, tx, tz = self._cell(x, z)
        return self.heights[cz + (tz >= 0.5), cx + (tx >= 0.5)].astype(np.float64)

    def gradient(self, x, z) -> tuple[np.ndarray, np.ndarray]:
        """`(∂h/∂x, ∂h/∂z)` de la **misma** bilineal que usa `sample`.

        Derivar la interpolación en vez de mirar la normal de un triángulo es lo
        que hace que la pendiente que se calcula sea la de la superficie sobre
        la que el agente camina. Con la normal del triángulo las dos difieren
        —medido— **p95 50,3° y máximo 72,9°**.
        """
        cx, cz, tx, tz = self._cell(x, z)
        h = self.heights
        h00 = h[cz, cx].astype(np.float64)
        h10 = h[cz, cx + 1].astype(np.float64)
        h01 = h[cz + 1, cx].astype(np.float64)
        h11 = h[cz + 1, cx + 1].astype(np.float64)
        dx = ((h10 - h00) * (1.0 - tz) + (h11 - h01) * tz) / self.texel_size
        dz = ((h01 - h00) * (1.0 - tx) + (h11 - h10) * tx) / self.texel_size
        return dx, dz

    def slope(self, x, z) -> np.ndarray:
        """Ángulo de la pendiente en radianes, en [0, π/2)."""
        dx, dz = self.gradient(x, z)
        return np.arctan(np.hypot(dx, dz))

    def texel_of(self, x, z) -> np.ndarray:
        """Índice de téxel `(n, 2)` como `(cz, cx)`. Lo usa la caché de altura
        para saber **cuándo** hay que volver a muestrear."""
        cx, cz, _, _ = self._cell(x, z)
        return np.stack([np.atleast_1d(cz), np.atleast_1d(cx)], axis=-1)


def ramp(rows: int, cols: int, *, slope: float, texel_size: float = 1.0) -> HeightMap:
    """Rampa de pendiente constante en X. El terreno declarado de C10 y C11.

    `slope` es la tangente del ángulo —una pendiente del 20 % es `0,20`—, que es
    como la declaran los dos criterios.
    """
    x = np.arange(cols, dtype=np.float32) * texel_size * float(slope)
    return HeightMap(np.tile(x, (rows, 1)), texel_size=texel_size)


def _cache_axis(values, origin, texel_size, size, coords, cells, fractions):
    """Una transformación en doble precisión y una sola conversión al final."""
    np.copyto(coords, np.asarray(values, dtype=np.float64))
    if origin != 0.0:
        np.subtract(coords, origin, out=coords)
    if texel_size != 1.0:
        # Dividir como HeightMap._cell. Multiplicar por el inverso redondeado
        # puede elegir el otro lado de una frontera exacta.
        np.divide(coords, texel_size, out=coords)
    if coords.min(initial=0.0) < 0.0 or coords.max(initial=0.0) >= size - 1:
        # El último vértice usa la última celda con fracción uno.
        np.clip(coords, 0, size - 1, out=coords)
        np.floor(coords, out=cells)
        np.minimum(cells, size - 2, out=cells)
    else:
        np.floor(coords, out=cells)
    # Redondear antes de restar perdió 15,53 mm en la prueba de borde.
    np.subtract(coords, cells, out=coords)
    np.copyto(fractions, coords)


class HeightCache:
    """Altura por agente, con el **téxel** cacheado y la bilineal cada frame.

    Es la respuesta al bloqueante B7 del panel, y la respuesta es no hacer el
    trabajo. Medido en esta máquina, con 32.000 agentes sobre un heightmap de
    1024²:

    | qué | p50 |
    |---|---|
    | muestrear los 32.000 cada frame | **6,53 ms** |
    | agentes que cruzan téxel a 1,5 m/s | 1.014 (3,17 %) |
    | traer las cuatro esquinas de solo esos | **0,103 ms** |

    Lo que se cachea es **el téxel**, no la altura. La bilineal se evalúa cada
    frame sobre los cuatro valores ya cacheados, así que el resultado es
    **idéntico** a `HeightMap.sample` —bit a bit— y no una aproximación que
    envejece. Cachear la altura costaba `téxel × pendiente` de error: 20 cm
    medidos, el doble que el sabotaje que C10 descalifica.

    El presupuesto de simulación entero son 3 ms y la física ya gasta 2. La
    primera fila es el **218 %** de ese presupuesto; la tercera, el 3 %.

    Por qué funciona: el terreno no cambia y un agente a velocidad de marcha
    tarda **40 frames** en cruzar un téxel de 1 m. Preguntar su altura cada
    frame es preguntar 39 veces algo que ya se sabía.

    **La Constitución fija este orden** —primero se evita, luego se vectoriza, y
    solo entonces se escribe en C—, y por eso este subsistema no lleva kernel
    nativo: el trabajo que ahorra no hay que acelerarlo.
    """

    __slots__ = (
        "_bottom",
        "_cell_x",
        "_cell_z",
        "_changed",
        "_coords",
        "_corners",
        "_ix",
        "_iz",
        "_map",
        "_moved_z",
        "_tx",
        "_tz",
        "heights",
        "resampled",
    )

    def __init__(self, heightmap: HeightMap, count: int) -> None:
        self._map = heightmap
        n = int(count)
        self.heights = np.zeros(n, dtype=np.float32)
        # NaN fuerza la primera carga incluso fuera del mapa. Las dos parejas
        # de índices se intercambian después de traer las esquinas modificadas.
        self._ix = np.full(n, np.nan)
        self._iz = np.full(n, np.nan)
        self._cell_x = np.empty(n)
        self._cell_z = np.empty(n)
        self._coords = np.empty(n)
        self._changed = np.empty(n, dtype=np.bool_)
        self._moved_z = np.empty(n, dtype=np.bool_)
        self._tx = np.empty(n, dtype=np.float32)
        self._tz = np.empty(n, dtype=np.float32)
        # Cuatro vectores contiguos para interpolar sin leer el mapa de nuevo.
        self._corners = [np.zeros(n, dtype=np.float32) for _ in range(4)]
        self._bottom = np.empty(n, dtype=np.float32)
        self.resampled = 0

    @property
    def count(self) -> int:
        return int(self.heights.shape[0])

    def update(self, x, z) -> np.ndarray:
        """Interpola cada paso y sólo recarga las esquinas al cambiar de celda.

        `resampled` cuenta celdas recargadas por agente, incluido el primer
        muestreo tras invalidar. La salida se reutiliza en la llamada siguiente.
        """
        m = self._map
        cx, cz = self._cell_x, self._cell_z
        tx, tz = self._tx, self._tz
        _cache_axis(x, m.origin[0], m.texel_size, m.cols, self._coords, cx, tx)
        _cache_axis(z, m.origin[1], m.texel_size, m.rows, self._coords, cz, tz)
        # Comparar las celdas ya recortadas evita recargar en los bordes.
        changed = self._changed
        np.not_equal(cx, self._ix, out=changed)
        np.not_equal(cz, self._iz, out=self._moved_z)
        np.logical_or(changed, self._moved_z, out=changed)
        idx = np.flatnonzero(changed)
        self.resampled = int(idx.size)
        h00, h10, h01, h11 = self._corners
        if self.resampled:
            flat = m.heights.reshape(-1)
            base = cz[idx].astype(np.intp) * m.cols + cx[idx].astype(np.intp)
            h00[idx] = flat[base]
            h10[idx] = flat[base + 1]
            base += m.cols
            h01[idx] = flat[base]
            h11[idx] = flat[base + 1]
        self._cell_x, self._ix = self._ix, cx
        self._cell_z, self._iz = self._iz, cz

        top, bottom = self.heights, self._bottom
        np.subtract(h10, h00, out=top)
        np.multiply(top, tx, out=top)
        np.add(top, h00, out=top)
        np.subtract(h11, h01, out=bottom)
        np.multiply(bottom, tx, out=bottom)
        np.add(bottom, h01, out=bottom)
        np.subtract(bottom, top, out=bottom)
        np.multiply(bottom, tz, out=bottom)
        np.add(top, bottom, out=top)
        return self.heights

    def invalidate(self) -> None:
        """Fuerza el re-muestreo de todos en el siguiente `update`.

        Hace falta si el heightmap cambia bajo la caché — un terreno deformable,
        una carga de zona. Sin esto, los agentes se quedarían con la altura del
        terreno anterior hasta cruzar de téxel, que es un error que aparece
        minutos después de la causa.
        """
        self._ix[:] = np.nan
        self._iz[:] = np.nan
        for c in self._corners:
            c[:] = 0.0


def triangle_slope(heightmap: HeightMap, x, z) -> np.ndarray:
    """Pendiente por la normal del **triángulo**, no del gradiente bilineal.

    **Existe solo como sabotaje declarado de C11.** El diseño lo nombra como el
    error a batir, y el panel midió que separa p95 50,3° y máximo 72,9° de la
    pendiente real. El problema es que sobre una **rampa** —el único terreno con
    el que C11 se medía— las dos coinciden **exactamente**: la superficie es
    plana, así que su gradiente es constante y cada triángulo tiene esa misma
    normal. Medido: 0,000° de separación sobre rampa contra p95 29,98° y máximo
    68,63° sobre relieve con ruido.

    De ahí que C11 necesite un terreno no lineal: con rampas el criterio no
    puede distinguir la implementación correcta de la que descalifica.
    """
    cx, cz, tx, tz = heightmap._cell(x, z)
    h = heightmap.heights
    t = heightmap.texel_size
    h00 = h[cz, cx].astype(np.float64)
    h10 = h[cz, cx + 1].astype(np.float64)
    h01 = h[cz + 1, cx].astype(np.float64)
    h11 = h[cz + 1, cx + 1].astype(np.float64)
    # Cada celda son dos triángulos partidos por la diagonal; la normal es la
    # del triángulo en que cae el punto, y por eso es **discontinua** en la
    # diagonal — que es justo lo que la hace mala para decidir por dónde se anda.
    bajo = tx + tz < 1.0
    dx = np.where(bajo, h10 - h00, h11 - h01) / t
    dz = np.where(bajo, h01 - h00, h11 - h10) / t
    return np.arctan(np.hypot(dx, dz))
