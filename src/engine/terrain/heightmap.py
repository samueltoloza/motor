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
        "_corners",
        "_fx",
        "_fz",
        "_ix",
        "_iz",
        "_map",
        "_top",
        "_tx",
        "_tz",
        "heights",
        "resampled",
    )

    def __init__(self, heightmap: HeightMap, count: int) -> None:
        self._map = heightmap
        # float32 tambien en la salida: es lo que la bilineal produce, y
        # subirlo a float64 costaria otra copia de 32.000 por frame para
        # ganar precision que el heightmap —que es float32— no tiene.
        self.heights = np.zeros(int(count), dtype=np.float32)
        # **En float y en dos arrays sueltos**, no en un `(n, 2)` de enteros. La
        # detección recorre a TODOS los agentes cada frame, así que es ella la
        # que decide si la caché sirve, y perfilada por partes sobre 32.000:
        #
        # | operación | p50 |
        # |---|---|
        # | `floor` en float, dos arrays | **0,031 ms** |
        # | comparar dos arrays float | **0,046 ms** |
        # | `clip` + `astype(intp)` | 0,637 ms |
        # | `any(axis=1)` sobre `(n, 2)` | 0,412 ms |
        #
        # La primera versión de esta caché hacía las cuatro cosas y costaba
        # **3,70 ms** — o sea que no ahorraba nada: detectar quién cruzó salía
        # tan caro como muestrear a todos.
        #
        # `NaN` y no `-1` como valor inicial: el téxel −1 es alcanzable con
        # coordenadas negativas, y entonces esos agentes no se muestrearían
        # nunca. `NaN != NaN` es verdad, así que el primer `update` los toma a
        # todos sin ningún caso especial.
        self._ix = np.full(int(count), np.nan, dtype=np.float64)
        self._iz = np.full(int(count), np.nan, dtype=np.float64)
        # Buffers de trabajo: la detección corre cada frame sobre todos los
        # agentes, y reservar dos arrays de 32.000 por frame es basura para el
        # GC en el peor sitio posible — dentro del bucle de simulación, que es
        # justo donde la Constitución prohíbe generarla.
        self._fx = np.empty(int(count), dtype=np.float64)
        self._fz = np.empty(int(count), dtype=np.float64)
        # En float32 como las esquinas: si fueran float64, cada frame haría
        # una copia entera de 32.000 al convertirlas para interpolar.
        self._tx = np.empty(int(count), dtype=np.float32)
        self._tz = np.empty(int(count), dtype=np.float32)
        # Las CUATRO alturas del téxel en que está cada agente. Es lo que se
        # cachea, y de ahí sale la altura exacta cada frame.
        # **Cuatro arrays 1D y no uno `(4, n)`.** Indexar una fila de un
        # bidimensional con un vector de índices no escribe contiguo, y medido
        # sobre 32.000 agentes eso costaba **0,42 ms de más por frame** — más
        # que todo el resto del `update` junto.
        #
        # float32: la mitad de ancho de banda que float64, y con alturas de
        # decenas de metros resuelve 2 µm, cuatro órdenes por debajo del
        # centímetro que pide C10.
        self._corners = [np.zeros(int(count), dtype=np.float32) for _ in range(4)]
        # Dos buffers más para la interpolación, por la misma razón que los
        # otros: reservar arrays de 32.000 por frame es basura para el GC dentro
        # del bucle de simulación.
        self._top = np.empty(int(count), dtype=np.float32)
        self._bottom = np.empty(int(count), dtype=np.float32)
        self.resampled = 0

    @property
    def count(self) -> int:
        return int(self.heights.shape[0])

    def update(self, x, z) -> np.ndarray:
        """Devuelve la altura de cada agente, muestreando solo a los que cruzaron.

        `resampled` queda con cuántos se muestrearon de verdad este frame: es el
        dato que C14 exige declarar, y sin él la cadencia sería una afirmación
        en vez de una medida.
        """
        x = np.asarray(x, dtype=np.float64)
        z = np.asarray(z, dtype=np.float64)
        m = self._map
        inv = 1.0 / m.texel_size
        # Sin `clip` y sin convertir a entero: aquí solo hace falta saber **si**
        # cambió de casilla, no cuál es. El recorte al borde lo hace `sample`
        # sobre el subconjunto que cruzó, que es cuarenta veces más pequeño.
        # Todo `out=` para no reservar nada por frame.
        fx, fz = self._fx, self._fz
        np.subtract(x, m.origin[0], out=fx)
        np.multiply(fx, inv, out=fx)
        np.floor(fx, out=fx)
        np.subtract(z, m.origin[1], out=fz)
        np.multiply(fz, inv, out=fz)
        np.floor(fz, out=fz)
        # **Índices enteros y no máscara booleana.** Perfilado sobre 32.000 con
        # 1.013 cruces: indexar por máscara cuesta entre 6 y 9 veces más que por
        # índice en cada una de las cuatro operaciones, y `flatnonzero` sale más
        # barato que el propio `mask.sum()` al que sustituye.
        # Combinar las dos en una sola clave `cz·2²⁰ + cx` —para hacer una
        # comparación en vez de dos y un `or`— se probó y **empeoró**: 1,62 ms
        # contra 0,41. Queda escrito para que no se vuelva a intentar.
        idx = np.flatnonzero((fx != self._ix) | (fz != self._iz))
        self.resampled = int(idx.size)
        if self.resampled:
            # Al cruzar se traen las CUATRO esquinas del téxel nuevo. Ese es el
            # trabajo caro —cuatro accesos aleatorios a un array de 4 MiB, todos
            # fallo de caché— y es el que la cadencia evita hacer cada frame.
            # El téxel sale de `fx`/`fz`, que ya llevan el `floor`: volver a
            # llamar a `_cell` repetiría la resta y la división que acaban de
            # hacerse. Solo falta recortarlo al borde y pasarlo a entero, y eso
            # va sobre el subconjunto que cruzó — cuarenta veces más pequeño.
            cx = np.clip(fx[idx], 0, m.cols - 2).astype(np.intp)
            cz = np.clip(fz[idx], 0, m.rows - 2).astype(np.intp)
            # **El téxel que se guarda es el RECORTADO**, no el crudo. La
            # fracción se calcula restándoselo a la coordenada, así que si aquí
            # quedara el crudo, un agente fuera del mapa interpolaría con
            # fracción 0 sobre las esquinas del borde — devolvería la altura del
            # téxel anterior al último en vez de la del borde. Medido: 6,0 donde
            # `sample` da 6,2.
            flat = m.heights.reshape(-1)
            base = cz * m.cols + cx
            c0, c1, c2, c3 = self._corners
            c0[idx] = flat[base]
            c1[idx] = flat[base + 1]
            c2[idx] = flat[base + m.cols]
            c3[idx] = flat[base + m.cols + 1]
            self._ix[idx] = cx
            self._iz[idx] = cz
        # **La bilineal se hace CADA frame, y por eso la altura es exacta.** La
        # versión anterior guardaba la altura del punto donde el agente cruzó y
        # la devolvía hasta el cruce siguiente: eso daba un error de
        # `téxel × pendiente` —**20 cm medidos** con téxel de 1 m y pendiente del
        # 20 %—, o sea 20 veces el umbral de C10 y **el doble que el vecino más
        # cercano**, que es el sabotaje que el propio criterio descalifica.
        #
        # Interpolar aquí no cuesta lo que costaba muestrear: los cuatro valores
        # ya están en arrays contiguos por agente, así que esto es aritmética
        # secuencial y no un gather.
        # `fx` y `fz` ya traen el `floor`, así que la fracción sale de restarlo
        # a la coordenada en téxeles — sin volver a dividir.
        np.subtract(x, m.origin[0], out=self._tx)
        np.multiply(self._tx, inv, out=self._tx)
        # Se resta `_ix` (el téxel RECORTADO) y no `fx`: para un agente dentro
        # del mapa son el mismo número, pero para uno fuera `fx` se dispara y la
        # fracción saldría enorme, se recortaría a 1 y devolvería el borde
        # equivocado. Medido antes del arreglo: 6,0 donde `sample` da 6,2.
        np.subtract(self._tx, self._ix, out=self._tx)
        np.clip(self._tx, 0.0, 1.0, out=self._tx)
        np.subtract(z, m.origin[1], out=self._tz)
        np.multiply(self._tz, inv, out=self._tz)
        np.subtract(self._tz, self._iz, out=self._tz)
        np.clip(self._tz, 0.0, 1.0, out=self._tz)
        tx, tz = self._tx, self._tz
        h00, h10, h01, h11 = self._corners
        top, bottom = self._top, self._bottom
        np.subtract(h10, h00, out=top)
        np.multiply(top, tx, out=top)
        np.add(top, h00, out=top)
        np.subtract(h11, h01, out=bottom)
        np.multiply(bottom, tx, out=bottom)
        np.add(bottom, h01, out=bottom)
        np.subtract(bottom, top, out=bottom)
        np.multiply(bottom, tz, out=bottom)
        np.add(top, bottom, out=top)
        self.heights[:] = top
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
