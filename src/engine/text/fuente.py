"""Fuente de trazos y su atlas (L2).

**No sabe nada de GPU.** Entra una cadena, salen métricas; entra un tamaño de
celda, sale un `ndarray`. El `TextureFormat` lo elige L3, igual que
`engine.assets` con `COOKED_RGBA8` — es la convención vigente del motor.

## Por qué una fuente de trazos y no un TTF

La lista blanca del Nivel A está **cerrada** (Constitución §2): `wgpu-py`, `glfw`,
`numpy` y un backend de audio. **No hay freetype, ni PIL, ni fontTools**, y la
stdlib no sabe leer un TTF. Ampliarla exige enmienda constitucional.

El panel de diseño midió los cuatro caminos posibles y éste es el único que no
añade dependencia ni mete un binario opaco en el repositorio. Y el motivo para
descartar el parser TTF **no es el que el diseño creía**: el parseo hasta
contornos son ~101 líneas de `struct` que leen 397 de las 477 fuentes de
`C:\\Windows\\Fonts`. Lo caro es **teselar cuadráticas y un rasterizador de
relleno con regla de winding**, que aquí no hace falta porque los trazos no
tienen interior.

## Por qué campo de distancias y no scanline

Con distancias, **cobertura y SDF salen del mismo array**:

    cobertura = clip(0,5 + (semianchura − d)·px_por_em)
    sdf       = semianchura − d

Con scanline el SDF no es el array intermedio, y el scanline honesto —cada
segmento expandido a un cuadrilátero convexo, relleno por intervalos de fila— es
**1,6× a 2,3× más caro** en numpy. El rasterizador que regala el SDF es además el
barato, y su coste marginal es **1,03×–1,21× contra un suelo de detección de
1,40×**: indistinguible de cero, no cero.

Consecuencia: **el atlas se construye una vez y todos los cuerpos salen de él.**
"""

import itertools

import numpy as np

# Retícula de diseño, en em. El HUD es monoespaciado y el cuadrilátero de cada
# glifo es la celda de avance, así que **los quads no se solapan por
# construcción** — que es obligatorio porque la RHI no mezcla alfa y el segundo
# quad borraría la tinta antialiaseada del primero (medido: 1 px de solape mueve
# el centroide 0,18 px; 3 px lo mueven 1,61).
# 0,86 y no 0,714. El hueco entre tintas de glifos contiguos era 0,059 em, que
# a 16 px son 0,94 px: MENOS QUE EL PASO ENTRE CENTROS DE PIXEL, asi que ningun
# centro de pixel cae en el hueco y los glifos se tocan aunque el umbral sea
# perfecto. Medido: 'SIM 1.07 MS' daba 5 manchas de 9 a 16 y a 24 px, y el
# barrido de umbral (2 %, 10 %, 25 %, 50 %, 75 % del recorrido) daba 5 en las
# cinco. Con 0,86 el hueco es 0,205 em = 3,3 px a 16 px.
AVANCE = 0.86

# Origen vertical de la celda, en em desde la linea de base. La celda es
# cuadrada de lado AVANCE y tiene que CONTENER la tinta: con el origen en 0 los
# trazos de la base y de la tapa salian a media anchura, recortados por el borde.
CELDA_Y0 = -0.08
ANCHURA_TRAZO = 0.075  # en em; con suelo de 1,0 px al rasterizar

# Cuerpo mínimo, medido por el panel: por debajo de 16 px_em el conteo de
# componentes del criterio A2 **no es monótono** (9→20, 10→22, 11→12, 12→15,
# 13→11) y la legibilidad por vecino más cercano se rompe a 10 px.
PX_EM_MINIMO = 16

_X0, _X1, _X2 = 0.06, 0.35, 0.64
_Y0, _Y1, _Y2 = 0.0, 0.35, 0.70

# Trazos por glifo: polilíneas en em, origen en la línea de base a la izquierda.
# 42 glifos, que es el alfabeto que el HUD del slice usa entero.
TRAZOS: dict[str, tuple[tuple[tuple[float, float], ...], ...]] = {
    " ": (),
    "0": (((_X0, _Y0), (_X2, _Y0), (_X2, _Y2), (_X0, _Y2), (_X0, _Y0)), ((_X0, _Y0), (_X2, _Y2))),
    "1": (((_X1, _Y0), (_X1, _Y2)), ((_X0, _Y2 - 0.18), (_X1, _Y2)), ((_X0, _Y0), (_X2, _Y0))),
    "2": (((_X0, _Y2), (_X2, _Y2), (_X2, _Y1), (_X0, _Y1), (_X0, _Y0), (_X2, _Y0)),),
    "3": (((_X0, _Y2), (_X2, _Y2), (_X2, _Y0), (_X0, _Y0)), ((_X0, _Y1), (_X2, _Y1))),
    "4": (((_X0, _Y2), (_X0, _Y1), (_X2, _Y1)), ((_X2, _Y2), (_X2, _Y0))),
    "5": (((_X2, _Y2), (_X0, _Y2), (_X0, _Y1), (_X2, _Y1), (_X2, _Y0), (_X0, _Y0)),),
    "6": (((_X2, _Y2), (_X0, _Y2), (_X0, _Y0), (_X2, _Y0), (_X2, _Y1), (_X0, _Y1)),),
    "7": (((_X0, _Y2), (_X2, _Y2), (_X1, _Y0)),),
    "8": (((_X0, _Y0), (_X2, _Y0), (_X2, _Y2), (_X0, _Y2), (_X0, _Y0)), ((_X0, _Y1), (_X2, _Y1))),
    "9": (((_X2, _Y1), (_X0, _Y1), (_X0, _Y2), (_X2, _Y2), (_X2, _Y0), (_X0, _Y0)),),
    "A": (
        ((_X0, _Y0), (_X1, _Y2), (_X2, _Y0)),
        ((_X0 + 0.09, _Y1 - 0.05), (_X2 - 0.09, _Y1 - 0.05)),
    ),
    # La barra central se recorria DOS VECES --ida y vuelta-- dentro de una sola
    # polilinea. El segmento duplicado contaba doble en las TRES metricas
    # analiticas (area, centroide y perfil) y disparaba A3 al 89 % del umbral
    # contra texto SANO en cuanto una etiqueta llevase esta letra. Partida en dos
    # trazos abiertos, la barra queda una sola vez.
    "B": (
        ((_X0, _Y0), (_X0, _Y2), (_X2, _Y2), (_X2, _Y1), (_X0, _Y1)),
        ((_X2, _Y1), (_X2, _Y0), (_X0, _Y0)),
    ),
    "C": (((_X2, _Y2), (_X0, _Y2), (_X0, _Y0), (_X2, _Y0)),),
    "D": (
        (
            (_X0, _Y0),
            (_X0, _Y2),
            (_X2 - 0.06, _Y2),
            (_X2, _Y2 - 0.14),
            (_X2, _Y0 + 0.14),
            (_X2 - 0.06, _Y0),
            (_X0, _Y0),
        ),
    ),
    "E": (((_X2, _Y2), (_X0, _Y2), (_X0, _Y0), (_X2, _Y0)), ((_X0, _Y1), (_X2 - 0.09, _Y1))),
    "F": (((_X2, _Y2), (_X0, _Y2), (_X0, _Y0)), ((_X0, _Y1), (_X2 - 0.09, _Y1))),
    "G": (((_X2, _Y2), (_X0, _Y2), (_X0, _Y0), (_X2, _Y0), (_X2, _Y1), (_X1, _Y1)),),
    "H": (((_X0, _Y0), (_X0, _Y2)), ((_X2, _Y0), (_X2, _Y2)), ((_X0, _Y1), (_X2, _Y1))),
    "I": (((_X1, _Y0), (_X1, _Y2)), ((_X0, _Y2), (_X2, _Y2)), ((_X0, _Y0), (_X2, _Y0))),
    "J": (((_X2, _Y2), (_X2, _Y0), (_X0, _Y0), (_X0, _Y0 + 0.18)),),
    "K": (((_X0, _Y0), (_X0, _Y2)), ((_X2, _Y2), (_X0, _Y1)), ((_X0, _Y1), (_X2, _Y0))),
    "L": (((_X0, _Y2), (_X0, _Y0), (_X2, _Y0)),),
    "M": (((_X0, _Y0), (_X0, _Y2), (_X1, _Y1), (_X2, _Y2), (_X2, _Y0)),),
    "N": (((_X0, _Y0), (_X0, _Y2), (_X2, _Y0), (_X2, _Y2)),),
    "O": (((_X0, _Y0), (_X0, _Y2), (_X2, _Y2), (_X2, _Y0), (_X0, _Y0)),),
    "P": (((_X0, _Y0), (_X0, _Y2), (_X2, _Y2), (_X2, _Y1), (_X0, _Y1)),),
    "Q": (
        ((_X0, _Y0), (_X0, _Y2), (_X2, _Y2), (_X2, _Y0), (_X0, _Y0)),
        ((_X1, _Y0 + 0.16), (_X2, _Y0)),
    ),
    "R": (((_X0, _Y0), (_X0, _Y2), (_X2, _Y2), (_X2, _Y1), (_X0, _Y1), (_X2, _Y0)),),
    # La S llevaba la MISMA geometria que el 5, byte a byte. Lo caza el chequeo
    # de colisiones, no la vista: en un HUD "5 MS" y "S MS" salian identicos.
    # Se distingue con los dos ganchos terminales, que es lo que separa una S de
    # un 5 en cualquier fuente de trazos.
    "S": (
        (
            (_X2, _Y2 - 0.12),
            (_X2, _Y2),
            (_X0, _Y2),
            (_X0, _Y1),
            (_X2, _Y1),
            (_X2, _Y0),
            (_X0, _Y0),
            (_X0, _Y0 + 0.12),
        ),
    ),
    "T": (((_X0, _Y2), (_X2, _Y2)), ((_X1, _Y2), (_X1, _Y0))),
    "U": (((_X0, _Y2), (_X0, _Y0), (_X2, _Y0), (_X2, _Y2)),),
    "V": (((_X0, _Y2), (_X1, _Y0), (_X2, _Y2)),),
    "W": (((_X0, _Y2), (_X0 + 0.08, _Y0), (_X1, _Y1), (_X2 - 0.08, _Y0), (_X2, _Y2)),),
    "X": (((_X0, _Y2), (_X2, _Y0)), ((_X0, _Y0), (_X2, _Y2))),
    "Y": (((_X0, _Y2), (_X1, _Y1), (_X2, _Y2)), ((_X1, _Y1), (_X1, _Y0))),
    "Z": (((_X0, _Y2), (_X2, _Y2), (_X0, _Y0), (_X2, _Y0)),),
    ".": (((_X1, _Y0), (_X1, _Y0 + 0.04)),),
    ",": (((_X1, _Y0 + 0.10), (_X1 - 0.06, _Y0)),),
    ":": (((_X1, _Y1 - 0.16), (_X1, _Y1 - 0.12)), ((_X1, _Y1 + 0.12), (_X1, _Y1 + 0.16))),
    "%": (
        ((_X0, _Y0), (_X2, _Y2)),
        ((_X0, _Y2 - 0.14), (_X0 + 0.13, _Y2 - 0.14)),
        ((_X2 - 0.13, _Y0 + 0.14), (_X2, _Y0 + 0.14)),
    ),
    "/": (((_X0, _Y0), (_X2, _Y2)),),
    "-": (((_X0 + 0.04, _Y1), (_X2 - 0.04, _Y1)),),
    "(": (((_X1 + 0.08, _Y2), (_X1 - 0.10, _Y1), (_X1 + 0.08, _Y0)),),
    ")": (((_X1 - 0.08, _Y2), (_X1 + 0.10, _Y1), (_X1 - 0.08, _Y0)),),
    "|": (((_X1, _Y0), (_X1, _Y2)),),
}

# Número de componentes conexas por glifo. **Se DECLARA y se VERIFICA contra el
# render sano; no se deriva del contorno.** Dos bancos del panel midieron lo
# contrario sobre fuentes distintas —en uno la derivación acierta 42/42, en el
# otro discrepa en 5/40 incluso a 96 px—, luego es una propiedad de la fuente
# concreta y no de la geometría. Es lo que consume el criterio A2.
COMPONENTES: dict[str, int] = {
    **{c: 1 for c in TRAZOS},
    " ": 0,
    ":": 2,
    "%": 3,
    "H": 1,
    "I": 1,
    "X": 1,
    "Y": 1,
    "A": 1,
    "E": 1,
    "F": 1,
    "T": 1,
}

_ORDEN = tuple(sorted(TRAZOS))
_INDICE = {c: i for i, c in enumerate(_ORDEN)}
SIN_GLIFO = len(_ORDEN)  # centinela para caracteres fuera de la fuente


def _segmentos(char: str) -> np.ndarray:
    """Los trazos de un glifo como `(m, 4)`: x0, y0, x1, y1 en em."""
    segs = [(p[0], p[1], q[0], q[1]) for poli in TRAZOS[char] for p, q in itertools.pairwise(poli)]
    return np.asarray(segs, dtype=np.float64).reshape(-1, 4)


def _caja_de_tinta() -> tuple[float, float, float, float]:
    """La caja de tinta, **derivada de los trazos**, no declarada a ojo.

    Derivarla es seguro y declararla no lo era: sale de `TRAZOS`, que son los
    datos de diseno, no del rasterizador. (`COMPONENTES` es el caso contrario y
    por eso SI va declarado: derivarlo del rasterizador haria que el criterio A2
    se verificase a si mismo.) Declarada valia (0, 0, 0,646, 0,700) y la tinta
    real ocupa 0,655 x 0,775 em: recortaba media anchura de trazo por tres lados,
    y ese recorte sesga el centroide MEDIDO, que es exactamente lo que A1 mide.

    Es una caja UNICA para todos los glifos --la fuente es de paso fijo-- y por
    tanto un superconjunto de cada uno, que es lo que la regla de asignacion de
    tinta del criterio A necesita para no robarle tinta al vecino.
    """
    w = ANCHURA_TRAZO * 0.5
    xs: list[float] = []
    ys: list[float] = []
    for char in _ORDEN:
        if not TRAZOS.get(char):
            continue
        seg = _segmentos(char)
        xs += [seg[:, 0].min() - w, seg[:, 2].min() - w, seg[:, 0].max() + w, seg[:, 2].max() + w]
        ys += [seg[:, 1].min() - w, seg[:, 3].min() - w, seg[:, 1].max() + w, seg[:, 3].max() + w]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return (x0, y0, x1 - x0, y1 - y0)


CAJA_X0, CAJA_Y0, ANCHO_CAJA, ALTO_CAJA = _caja_de_tinta()

REJILLA = 3


def _perfil_analitico(char: str, n: int = REJILLA, muestras: int = 512) -> np.ndarray:
    """Reparto de la masa del trazo en una rejilla n x n sobre la caja.

    Es lo que permite LEER un digito de la imagen sin compartir codigo con el
    rasterizador: se compara el reparto medido contra este, que sale de recorrer
    los segmentos de `TRAZOS` ponderando por longitud.

    Hace falta porque area y centroide NO bastan: `2` y `5` son rotaciones de
    180 grados una de otra, y tanto el area como el centroide son invariantes
    bajo esa rotacion --medido, 0,00 sigmas de separacion--. Con el perfil, el
    par peor separado pasa a ser 8 contra 9, a distancia L1 0,1836.
    """
    if not TRAZOS.get(char):
        return np.zeros(n * n, dtype=np.float64)
    h = np.zeros((n, n), dtype=np.float64)
    t = (np.arange(muestras, dtype=np.float64) + 0.5) / muestras
    for ax, ay, bx, by in _segmentos(char):
        px, py = ax + (bx - ax) * t, ay + (by - ay) * t
        ix = np.clip(((px - CAJA_X0) / ANCHO_CAJA * n).astype(np.int64), 0, n - 1)
        iy = np.clip(((py - CAJA_Y0) / ALTO_CAJA * n).astype(np.int64), 0, n - 1)
        np.add.at(h, (iy, ix), float(np.hypot(bx - ax, by - ay)) / muestras)
    total = h.sum()
    return (h / total).ravel() if total > 0 else h.ravel()


def _area_de_trazo(char: str) -> float:
    """Area del trazo del glifo, en em cuadrados. **Geometria cerrada.**

    Es la suma de las longitudes de los segmentos de `TRAZOS`. No toca el campo
    de distancias, asi que sirve de referente independiente para la tercera
    clausula del criterio A --la masa de tinta--, que existe porque las dos
    primeras tienen un punto ciego demostrado: `0` y `O` difieren en una
    diagonal entera y sus centroides COINCIDEN exactamente en (0,35, 0,35) por
    simetria, asi que A1 daba cociente 1,00x en los tres cuerpos, y como ambos
    son de una pieza A2 tampoco los distingue. Por longitud se separan 3,47
    contra 2,56 em, un 36 %.
    """
    if not TRAZOS.get(char):
        return 0.0
    w = ANCHURA_TRAZO
    area = 0.0
    for poli in TRAZOS[char]:
        p = np.asarray(poli, dtype=np.float64)
        largo = float(np.hypot(*(p[1:] - p[:-1]).T).sum())
        # Rectangulo del trazo MAS los dos casquetes de extremo, que juntos
        # suman un disco. Sin los casquetes la referencia es pesima para trazos
        # cortos: el punto `.` mide 0,04 em de largo y sus extremos aportan mas
        # area que el trazo, asi que su cociente salia 2,5 veces el del resto y
        # SATURABA el maximo de A3 --nulo 1,49 y ciego al glifo cambiado, porque
        # el peor glifo era el mismo en el caso sano y en el corrupto--.
        area += largo * w + np.pi * (w * 0.5) ** 2
    return float(area)


# Las dos invariantes del rediseno, comprobadas al importar en vez de confiadas a
# un comentario. Las dos estaban rotas antes y ninguna dio un error: la primera
# se veia como trazos finos y la segunda como manchas fusionadas.
assert CELDA_Y0 <= CAJA_Y0 and CAJA_Y0 + ALTO_CAJA <= CELDA_Y0 + AVANCE, (
    f"la celda [{CELDA_Y0}, {CELDA_Y0 + AVANCE}] no contiene la tinta "
    f"[{CAJA_Y0}, {CAJA_Y0 + ALTO_CAJA}]: los trazos del borde saldran recortados"
)
assert (AVANCE - ANCHO_CAJA) * PX_EM_MINIMO >= 2.0, (
    f"hueco entre glifos {(AVANCE - ANCHO_CAJA) * PX_EM_MINIMO:.2f} px a "
    f"{PX_EM_MINIMO} px/em: por debajo de 2 px las manchas conexas se fusionan"
)


def _centroide_analitico(char: str) -> tuple[float, float]:
    """Centroide del trazo: media de los puntos medios ponderada por longitud.

    **Es geometría cerrada sobre los datos de diseño**, y es lo que el criterio
    A1 usa como referente. `pluma + avance/2` **no vale y no es cuestión de
    umbral**: el panel lo midió sobre 12 cadenas del HUD a tres tamaños y con las
    dos reglas de asignación posibles — cociente p50 0,56–0,99, **0 de 36 casos**
    alcanzan el 2×, y en la mitad de las rondas **el texto corrupto puntúa mejor
    que el correcto**. La causa es estructural: el centroide depende de la FORMA
    del glifo y `avance/2` no sabe nada de ella.
    """
    s = _segmentos(char)
    if len(s) == 0:
        return (AVANCE * 0.5, CAJA_Y0 + ALTO_CAJA * 0.5)
    medios = np.column_stack(((s[:, 0] + s[:, 2]) * 0.5, (s[:, 1] + s[:, 3]) * 0.5))
    largos = np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1])
    total = largos.sum()
    if total <= 0.0:
        return (float(medios[:, 0].mean()), float(medios[:, 1].mean()))
    return (
        (medios[:, 0] * largos).sum() / total,
        (medios[:, 1] * largos).sum() / total,
    )


class Fuente:
    """Trazos, métricas y atlas. Sin GPU, sin assets, sin dependencias nuevas."""

    __slots__ = (
        "anchura_trazo",
        "areas",
        "avance",
        "caja",
        "celda_y0",
        "centroides",
        "componentes",
        "n_glifos",
        "orden",
        "perfiles",
        "sin_tinta",
    )

    def __init__(self) -> None:
        self.orden = _ORDEN
        self.n_glifos = len(_ORDEN)
        self.avance = AVANCE
        self.celda_y0 = CELDA_Y0
        self.anchura_trazo = ANCHURA_TRAZO
        self.areas = {c: _area_de_trazo(c) for c in _ORDEN}
        # Indices de los glifos que no pintan nada (el espacio). Quien compone
        # los tiene que saltar: emitir un quad vacio gasta relleno y, peor,
        # descuadra el observable del criterio B, que compara instancias contra
        # glifos NO VACIOS.
        self.perfiles = {}
        self.sin_tinta = np.asarray(
            [k for k, c in enumerate(_ORDEN) if not TRAZOS.get(c)], dtype=np.int32
        )
        # Caja del glifo, en em, relativa a la pluma. **Es la regla de asignación
        # de tinta a glifo del criterio A1**, y no es un detalle: con la banda
        # [pluma, pluma+avance) el suelo del nulo es 3,06–6,16 px y el criterio
        # caza 5 de 12; con la caja, 0,70–0,78 px y caza 12 de 12 con margen de
        # 7,8× a 16,2×. Las cajas de glifos contiguos no se solapan (0,646 em
        # contra 0,714 de avance).
        self.caja = (CAJA_X0, CAJA_Y0, ANCHO_CAJA, ALTO_CAJA)
        self.centroides = np.array([_centroide_analitico(c) for c in _ORDEN], dtype=np.float64)
        self.componentes = np.array([COMPONENTES[c] for c in _ORDEN], dtype=np.int32)

    def indices(self, texto: str) -> np.ndarray:
        """Índices de glifo de una cadena. Fuera de la fuente → `SIN_GLIFO`."""
        return np.array([_INDICE.get(c, SIN_GLIFO) for c in texto], dtype=np.int32)

    def componentes_de(self, texto: str) -> int:
        """Suma de componentes declaradas. Es el referente del criterio A2.

        Contar «glifos no vacíos» **lo falla un render perfecto** en cuanto la
        cadena lleva `:` o `%`, que es exactamente lo que un HUD lleva: medido,
        6 de 6 cadenas a 16, 24, 32 y 48 px.
        """
        return int(sum(COMPONENTES.get(c, 0) for c in texto))

    def centroide_de(self, texto: str) -> np.ndarray:
        """Centroide esperado de cada glifo con tinta, en em desde el origen."""
        salida = []
        for i, c in enumerate(texto):
            if COMPONENTES.get(c, 0) == 0:
                continue
            cx, cy = _centroide_analitico(c)
            salida.append((i * AVANCE + cx, cy))
        return np.asarray(salida, dtype=np.float64).reshape(-1, 2)

    def perfil_de(self, texto: str, rejilla: int = REJILLA) -> np.ndarray:
        """Reparto de masa de cada glifo no vacio, `(glifos, rejilla**2)`."""
        tabla = self.perfiles.get(rejilla)
        if tabla is None:
            tabla = {c: _perfil_analitico(c, rejilla) for c in _ORDEN}
            self.perfiles[rejilla] = tabla
        return np.asarray([tabla[c] for c in texto if c != " "], dtype=np.float64)

    def area_de(self, texto: str) -> np.ndarray:
        """Area de trazo de cada glifo no vacio de la cadena, en em cuadrados."""
        return np.asarray([self.areas[c] for c in texto if c != " "], dtype=np.float64)

    # -- atlas ---------------------------------------------------------------

    def construir_atlas(self, celda_px: int, *, columnas: int = 8, rango_em: float = 0.14) -> dict:
        """Atlas de campo de distancias con signo. **Se construye UNA vez.**

        Devuelve un `ndarray` uint8 y sus datos de disposición. No nombra
        `TextureFormat` a propósito: ese enum vive en L0 y quien lo elige es la
        feature de L3.

        `rango_em` es la banda de distancia que el byte codifica. Fuera de ella
        satura, que es lo correcto: solo importa el entorno del borde.
        """
        if celda_px < 4:
            raise ValueError(f"celda_px={celda_px}: demasiado pequeña para rasterizar")
        filas = (self.n_glifos + columnas - 1) // columnas
        alto, ancho = filas * celda_px, columnas * celda_px
        atlas = np.zeros((alto, ancho), dtype=np.uint8)

        # Muestreo en el CENTRO del píxel, en coordenadas em de la celda.
        t = (np.arange(celda_px, dtype=np.float64) + 0.5) / celda_px
        ex = t * AVANCE
        ey = CELDA_Y0 + (1.0 - t) * AVANCE  # y hacia arriba; la fila 0 es la alta
        gx, gy = np.meshgrid(ex, ey)
        px = gx.ravel()
        py = gy.ravel()

        for k, char in enumerate(_ORDEN):
            s = _segmentos(char)
            if len(s) == 0:
                d = np.full(px.shape, rango_em * 4.0)
            else:
                d = _distancia_a_segmentos(px, py, s)
            sdf = (ANCHURA_TRAZO * 0.5) - d
            byte = np.clip(0.5 + sdf / (2.0 * rango_em), 0.0, 1.0) * 255.0
            r, c = divmod(k, columnas)
            atlas[r * celda_px : (r + 1) * celda_px, c * celda_px : (c + 1) * celda_px] = (
                byte.reshape(celda_px, celda_px).astype(np.uint8)
            )
        return {
            "atlas": atlas,
            "celda_px": celda_px,
            "columnas": columnas,
            "filas": filas,
            "rango_em": rango_em,
            "n_glifos": self.n_glifos,
        }

    def rasterizar(self, texto: str, px_em: int, *, margen: int = 2) -> np.ndarray:
        """Cobertura de una cadena, en CPU. Para tests y para el arnés.

        Es el mismo camino de distancias que el atlas, así que **no sirve como
        verificador del criterio A**: compartiría código con lo verificado, que
        es exactamente la trampa que la Fase 8 pagó dos veces.
        """
        n = len(texto)
        ancho = round(n * AVANCE * px_em) + 2 * margen
        alto = round(AVANCE * px_em) + 2 * margen  # la celda, no la caja
        img = np.zeros((alto, ancho), dtype=np.float64)
        xs = (np.arange(ancho, dtype=np.float64) + 0.5 - margen) / px_em
        ys = CELDA_Y0 + AVANCE - (np.arange(alto, dtype=np.float64) + 0.5 - margen) / px_em
        gx, gy = np.meshgrid(xs, ys)
        # Anchura de trazo con suelo de 1,0 px: sin él, a 8 px seis glifos
        # (E F H I L T) nunca alcanzan cobertura 0,5 (máximo medido 0,459).
        semi = max(ANCHURA_TRAZO * 0.5, 0.5 / px_em)
        for i, c in enumerate(texto):
            s = _segmentos(c) if c in TRAZOS else np.zeros((0, 4))
            if len(s) == 0:
                continue
            s = s.copy()
            s[:, 0] += i * AVANCE
            s[:, 2] += i * AVANCE
            d = _distancia_a_segmentos(gx.ravel(), gy.ravel(), s).reshape(alto, ancho)
            np.maximum(img, np.clip(0.5 + (semi - d) * px_em, 0.0, 1.0), out=img)
        return img


def _distancia_a_segmentos(px: np.ndarray, py: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """Distancia mínima de cada punto a cualquier segmento. Vectorizado."""
    ax, ay, bx, by = segs[:, 0], segs[:, 1], segs[:, 2], segs[:, 3]
    vx, vy = bx - ax, by - ay
    largo2 = vx * vx + vy * vy
    largo2 = np.where(largo2 > 1e-18, largo2, 1e-18)
    wx = px[:, None] - ax[None, :]
    wy = py[:, None] - ay[None, :]
    t = np.clip((wx * vx[None, :] + wy * vy[None, :]) / largo2[None, :], 0.0, 1.0)
    dx = wx - t * vx[None, :]
    dy = wy - t * vy[None, :]
    return np.sqrt(dx * dx + dy * dy).min(axis=1)
