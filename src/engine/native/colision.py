"""Envoltorio del kernel de colisión nativo (subsistema 17 de la Fase 11).

Es la **misma física** que `engine.physics.collision`, no una parecida — y esa
palabra es la mitad del subsistema. Lo verificado antes de promoverlo aquí:

- mismo medio vecindario `(1,0), (-1,1), (0,1), (1,1)` más la celda propia en
  triangular, o sea cada par visitado exactamente una vez;
- **Jacobi**, no Gauss-Seidel: los empujes se acumulan y se aplican al terminar
  la pasada;
- la rejilla se construye **una vez por llamada**, como hace numpy al expandir
  la lista de pares una vez para las tres pasadas;
- validado con una transcripción en Python puro **antes de compilar nada**: 608
  pares resueltos los dos caminos y desviación máxima de posición de
  **1,19 × 10⁻⁷**, un ulp de float32.

Y lo que **no** hace, dicho aquí porque cambia el comportamiento observable:

- **No aplica la cota de pares.** El camino de numpy la necesita porque
  materializa la lista; este no materializa nada, así que no hay qué acotar. En
  los frames en que la cota habría saltado, los dos caminos divergen: numpy
  difiere agentes y este los resuelve todos. `cota_alcanzada` sale siempre
  `False` y eso es honesto, no un descuido.
- **No resuelve estáticos.** Esa parte sigue en numpy.

Lee las columnas del ECS **con stride**, sin copiarlas: el kernel recibe el paso
de fila y un puntero propio para `pz`. La primera versión del banco copiaba las
dos columnas con `ascontiguousarray` y eso costaba **4,4 ms de los 7,81
medidos** — más que el kernel entero.

El paso se lee de `pos.strides` y no se supone 3, que es la corrección de **N2**
(Fase 11): el envoltorio exigía C-contiguo, el llamante lo esquivaba copiando y
la copia se perdía al volver. Una vista `(n,4)[:, :3]` —la forma natural de un
componente del ECS con relleno— se resuelve ahora en su sitio y sin copia.
"""

import ctypes

import numpy as np

from engine.native import library

#: Hilos por omisión. **4 y no 8**, medido en S19b: con ocho hilos lógicos el
#: kernel empeora (1,43× contra 1,67× con cuatro) porque está limitado por
#: memoria y el hyperthreading no aporta ancho de banda.
HILOS_POR_OMISION = 4

#: Cota dura de hilos. **N3.** *Era* el tamaño de los dos arrays de estadísticas
#: por hilo que `colision_resolver_mt` reservaba en la PILA. Desde la Fase 18 esos
#: arrays son de `LANES` y **ese desbordamiento ya no existe**; la cota que hoy
#: significa algo es `lanes()`, contra la que el constructor recorta. Esto se
#: conserva como validación de entrada del símbolo exportado, que sigue siendo
#: llamable por ctypes desde fuera del motor. El histórico: `hilos` solo se
#: validaba con `hilos < 1`. Medido con n=400: hasta 64 los contadores son
#: constantes (candidatos=463, resueltos=392); con **65** salía
#: `resueltos=-4545820873877094008`, con 80 `458384229924211`, y con 256 una
#: violación de acceso. Las posiciones quedaban bit a bit idénticas —`max|delta|
#: = 0`— así que el daño se confinaba a los contadores y no se veía en la escena.
#:
#: El número tiene que ser el mismo que `MAX_HILOS` en `colision.c`. El kernel
#: recorta por su cuenta además de esto, porque quien lo llame por ctypes desde
#: fuera del motor no pasa por aquí.
MAX_THREADS = 64


def lanes() -> int:
    """Carriles de acumulación del kernel, **leídos de la biblioteca**.

    No es una copia de la constante de `colision.c`: la constante se pregunta.
    Dos fuentes para el mismo número es un sitio donde el pool se queda corto sin
    que nadie lo note, y el pool corto no revienta — escribe fuera y corrompe.

    Los carriles son **fijos y distintos del número de hilos**. Ahí estaba el
    defecto que la Fase 18 midió: con un carril por hilo, qué carril recibía cada
    par lo decidía el reparto, y la suma en float32 no es asociativa.
    """
    lib = library()
    if lib is None:  # pragma: no cover - lo cubre la guarda del llamante
        raise RuntimeError("no hay biblioteca nativa; usa el camino de numpy")
    fn = lib.collision_lanes
    fn.restype = ctypes.c_int32
    fn.argtypes = []
    return int(fn())


class _Stats(ctypes.Structure):
    _fields_ = [
        ("penetracion_max", ctypes.c_double),
        ("desplazamiento_max", ctypes.c_double),
        ("resueltos", ctypes.c_int64),
        ("coincidentes", ctypes.c_int64),
        ("candidatos", ctypes.c_int64),
        ("pasadas", ctypes.c_int32),
    ]


_ARGS_COMUNES = [
    ctypes.POINTER(ctypes.c_float),  # px
    ctypes.POINTER(ctypes.c_float),  # pz
    ctypes.c_int32,  # stride, en floats
    ctypes.c_int32,  # n
    ctypes.c_float,  # origin_x
    ctypes.c_float,  # origin_z
    ctypes.c_float,  # celda
    ctypes.c_int32,  # cells_x
    ctypes.c_int32,  # cells_z
    ctypes.c_float,  # diametro
    ctypes.c_int32,  # pasadas
]


class NativeCollision:
    """Un resolutor nativo con su scratch preasignado.

    No asigna **nada** por frame: los cuatro arrays de la rejilla y el pool de
    acumuladores por hilo se reservan al construir y se reutilizan. Es la otra
    mitad del argumento de esta vía —la primera es no materializar la lista de
    pares— y lo que la Constitución §5 exige de cualquier ruta caliente.
    """

    __slots__ = (
        "_acc_pool",
        "_cell_of",
        "_cursor",
        "_fn",
        "_fn_mt",
        "_order",
        "_start",
        "capacity",
        "cells_x",
        "cells_z",
        "hilos",
        "hilos_pedidos",
        "lanes",
    )

    def __init__(
        self, *, capacity: int, cells_x: int, cells_z: int, hilos: int = HILOS_POR_OMISION
    ) -> None:
        lib = library()
        if lib is None:  # pragma: no cover - lo cubre la guarda del llamante
            raise RuntimeError("no hay biblioteca nativa; usa el camino de numpy")
        if hilos < 1:
            raise ValueError(f"hilos={hilos}: al menos uno")
        if hilos > MAX_THREADS:
            raise ValueError(
                f"hilos={hilos} sobre un máximo de {MAX_THREADS}: el kernel reserva "
                "sus estadísticas por hilo en la pila. Por encima escribía fuera y "
                "publicaba contadores basura sin tocar las posiciones (N3)"
            )

        self._fn = lib.colision_resolver
        self._fn.restype = None
        self._fn.argtypes = [
            *_ARGS_COMUNES,
            ctypes.POINTER(ctypes.c_int32),  # cursor
            ctypes.POINTER(ctypes.c_int32),  # inicio
            ctypes.POINTER(ctypes.c_int32),  # orden
            ctypes.POINTER(ctypes.c_int32),  # celda_de
            ctypes.POINTER(ctypes.c_float),  # acc_x
            ctypes.POINTER(ctypes.c_float),  # acc_z
            ctypes.POINTER(_Stats),
        ]
        self._fn_mt = lib.colision_resolver_mt
        self._fn_mt.restype = None
        self._fn_mt.argtypes = [
            *_ARGS_COMUNES,
            ctypes.c_int32,  # hilos
            ctypes.POINTER(ctypes.c_int32),  # cursor
            ctypes.POINTER(ctypes.c_int32),  # inicio
            ctypes.POINTER(ctypes.c_int32),  # orden
            ctypes.POINTER(ctypes.c_int32),  # celda_de
            ctypes.POINTER(ctypes.c_float),  # acc_pool
            ctypes.POINTER(_Stats),
        ]

        self.capacity = int(capacity)
        self.cells_x = int(cells_x)
        self.cells_z = int(cells_z)
        # **Recortado a los carriles, y dicho en vez de aceptado en silencio.**
        # El kernel paraleliza sobre `LANES` iteraciones, así que los hilos por
        # encima de ese número no reciben trabajo — y no salen gratis: medido en
        # la revisión adversarial de la Fase 18, pedir 32 hilos es **×1,60 más
        # lento** que pedir 8 en escena densa (3,6004 contra 2,2498 ms) con la
        # misma física. Antes se guardaba `hilos=32` sin más y el llamante se
        # quedaba creyendo que los usaba.
        #
        # Se recorta y no se rechaza porque `hilos` es una sugerencia de
        # rendimiento, igual que hace el kernel con `MAX_HILOS`. Lo que se pidió
        # queda en `hilos_pedidos` para que un informe pueda publicar la
        # diferencia en vez de esconderla.
        self.lanes = lanes()
        self.hilos_pedidos = int(hilos)
        self.hilos = min(int(hilos), self.lanes)
        n_celdas = self.cells_x * self.cells_z
        self._cursor = np.zeros(n_celdas, dtype=np.int32)
        self._start = np.zeros(n_celdas + 1, dtype=np.int32)
        self._order = np.zeros(self.capacity, dtype=np.int32)
        self._cell_of = np.zeros(self.capacity, dtype=np.int32)
        # n × CARRILES × 2 floats: el precio de no usar candados ni atómicos.
        # **Ya no sigue al número de hilos**, y por eso el resultado tampoco: con
        # 20.000 agentes son 1,28 MB con cualquier reparto, contra los 640 KB que
        # costaba con cuatro hilos. En tiempo, a escala
        # normativa el sobrecoste **no se distingue del control nulo** (0,9784
        # contra 1,0460); a n=100.000 sí, ×1,2153.
        self._acc_pool = np.zeros(self.capacity * self.lanes * 2, dtype=np.float32)

    @staticmethod
    def _ptr(a, tipo=ctypes.c_float):
        return a.ctypes.data_as(ctypes.POINTER(tipo))

    def resolver(
        self, pos: np.ndarray, *, origin, cell_size: float, diametro: float, pasadas: int
    ) -> dict:
        """Resuelve en el sitio sobre `pos`, que es el `(n,3)` del ECS.

        Devuelve las estadísticas como diccionario para no atar la interfaz de
        `engine.physics` a una estructura de `ctypes`.
        """
        if pos.dtype != np.float32:
            raise TypeError(f"pos es {pos.dtype}, se esperaba float32")
        if pos.ndim != 2 or pos.shape[1] != 3:
            raise ValueError(f"pos tiene forma {pos.shape}, se esperaba (n, 3)")
        # **N2.** Antes esto exigía C-contiguo, y `_step_nativo` desactivaba la
        # exigencia copiando: el kernel resolvía sobre la copia, la copia se
        # descartaba al volver y el agente NO se movía, con los contadores
        # publicando el trabajo del camino bueno. Medido con n=800 sobre una
        # vista `(n,4)[:, :3]`: numpy movía 800 agentes y el nativo **0**, con
        # `resueltos=8781` idéntico en los dos.
        #
        # Y la exigencia sobraba de raíz: el kernel toma `stride` como parámetro
        # y `pz` como puntero aparte, justo para leer columnas del ECS sin
        # copiarlas (ver la cabecera: copiarlas costaba 4,4 ms de los 7,81). Lo
        # único que clavaba el 3 era este envoltorio.
        row_stride, col_stride = pos.strides
        item = pos.itemsize
        if row_stride % item or col_stride % item or row_stride < 0 or col_stride < 0:
            # Lo que de verdad no se puede leer sí se niega: strides que no son
            # múltiplo del elemento (una vista de un dtype estructurado) o
            # negativos (`pos[::-1]`), que el recorrido del kernel no contempla.
            raise ValueError(
                f"pos tiene strides {pos.strides}, que el kernel no sabe recorrer: "
                "pásale una vista con paso positivo y múltiplo de 4 bytes"
            )
        n = len(pos)
        if n > self.capacity:
            raise ValueError(f"{n} agentes sobre una capacidad de {self.capacity}")
        if n == 0:
            return {
                "penetracion_max": 0.0,
                "desplazamiento_max": 0.0,
                "resueltos": 0,
                "coincidentes": 0,
                "candidatos": 0,
                "pasadas": 0,
            }

        st = _Stats()
        base = pos.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        # `pz` es la columna 2: dos pasos de COLUMNA desde el origen. En un
        # `(n,3)` contiguo son los 2 floats de siempre y en un `(n,4)[:, :3]`
        # también, porque entre esas dos vistas lo que cambia es el paso de fila.
        columna_z = ctypes.cast(
            ctypes.addressof(base.contents) + 2 * col_stride,
            ctypes.POINTER(ctypes.c_float),
        )
        comunes = (
            base,
            columna_z,
            ctypes.c_int32(row_stride // item),
            ctypes.c_int32(n),
            ctypes.c_float(origin[0]),
            ctypes.c_float(origin[1]),
            ctypes.c_float(cell_size),
            ctypes.c_int32(self.cells_x),
            ctypes.c_int32(self.cells_z),
            ctypes.c_float(diametro),
            ctypes.c_int32(int(pasadas)),
        )
        rejilla = (
            self._ptr(self._cursor, ctypes.c_int32),
            self._ptr(self._start, ctypes.c_int32),
            self._ptr(self._order, ctypes.c_int32),
            self._ptr(self._cell_of, ctypes.c_int32),
        )
        # **Siempre el kernel multihilo, también con un hilo.** Antes `hilos=1`
        # se desviaba al kernel escalar, que suma en un solo acumulador y en
        # orden de fila: otra agrupación de sumandos, o sea otro último bit. Con
        # el desvío puesto, «un hilo» y «cuatro hilos» eran dos matemáticas
        # distintas y el motor no podía prometer una repetición fiel.
        #
        # El escalar sigue exportado y sigue siendo la implementación de
        # referencia de C3 —se compara con tolerancia, no bit a bit—, y hay un
        # test que lo ejerce para que no quede muerto.
        self._fn_mt(
            *comunes,
            ctypes.c_int32(self.hilos),
            *rejilla,
            self._ptr(self._acc_pool),
            ctypes.byref(st),
        )
        return {
            "penetracion_max": float(st.penetracion_max),
            "desplazamiento_max": float(st.desplazamiento_max),
            "resueltos": int(st.resueltos),
            "coincidentes": int(st.coincidentes),
            "candidatos": int(st.candidatos),
            "pasadas": int(st.pasadas),
        }


__all__ = ["HILOS_POR_OMISION", "MAX_THREADS", "NativeCollision", "lanes"]
