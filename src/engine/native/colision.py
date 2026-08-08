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

Lee las columnas del ECS **con stride**, sin copiarlas: `pos` es un `(n,3)` y el
kernel indexa `px[i*3]` y `pz[i*3+2]`. La primera versión del banco copiaba las
dos columnas con `ascontiguousarray` y eso costaba **4,4 ms de los 7,81
medidos** — más que el kernel entero.
"""

import ctypes

import numpy as np

from engine.native import biblioteca

#: Hilos por omisión. **4 y no 8**, medido en S19b: con ocho hilos lógicos el
#: kernel empeora (1,43× contra 1,67× con cuatro) porque está limitado por
#: memoria y el hyperthreading no aporta ancho de banda.
HILOS_POR_OMISION = 4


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


class ColisionNativa:
    """Un resolutor nativo con su scratch preasignado.

    No asigna **nada** por frame: los cuatro arrays de la rejilla y el pool de
    acumuladores por hilo se reservan al construir y se reutilizan. Es la otra
    mitad del argumento de esta vía —la primera es no materializar la lista de
    pares— y lo que la Constitución §5 exige de cualquier ruta caliente.
    """

    __slots__ = (
        "_acc_pool",
        "_celda_de",
        "_cursor",
        "_fn",
        "_fn_mt",
        "_inicio",
        "_orden",
        "capacidad",
        "cells_x",
        "cells_z",
        "hilos",
    )

    def __init__(
        self, *, capacidad: int, cells_x: int, cells_z: int, hilos: int = HILOS_POR_OMISION
    ) -> None:
        lib = biblioteca()
        if lib is None:  # pragma: no cover - lo cubre la guarda del llamante
            raise RuntimeError("no hay biblioteca nativa; usa el camino de numpy")
        if hilos < 1:
            raise ValueError(f"hilos={hilos}: al menos uno")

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

        self.capacidad = int(capacidad)
        self.cells_x = int(cells_x)
        self.cells_z = int(cells_z)
        self.hilos = int(hilos)
        n_celdas = self.cells_x * self.cells_z
        self._cursor = np.zeros(n_celdas, dtype=np.int32)
        self._inicio = np.zeros(n_celdas + 1, dtype=np.int32)
        self._orden = np.zeros(self.capacidad, dtype=np.int32)
        self._celda_de = np.zeros(self.capacidad, dtype=np.int32)
        # n × hilos × 2 floats: el precio de no usar candados ni atómicos. Con
        # 20.000 agentes y 4 hilos son 640 KB.
        self._acc_pool = np.zeros(self.capacidad * self.hilos * 2, dtype=np.float32)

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
        if not pos.flags["C_CONTIGUOUS"]:
            # Sin contigüidad el stride no es 3 y el kernel leería basura. Es
            # mejor negarse que devolver un resultado plausible.
            raise ValueError("pos no es C-contiguo: el kernel lee con stride 3")
        n = len(pos)
        if n > self.capacidad:
            raise ValueError(f"{n} agentes sobre una capacidad de {self.capacidad}")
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
        columna_z = ctypes.cast(
            ctypes.addressof(base.contents) + 2 * ctypes.sizeof(ctypes.c_float),
            ctypes.POINTER(ctypes.c_float),
        )
        comunes = (
            base,
            columna_z,
            ctypes.c_int32(3),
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
            self._ptr(self._inicio, ctypes.c_int32),
            self._ptr(self._orden, ctypes.c_int32),
            self._ptr(self._celda_de, ctypes.c_int32),
        )
        if self.hilos == 1:
            mitad = self.capacidad
            self._fn(
                *comunes,
                *rejilla,
                self._ptr(self._acc_pool),
                self._ptr(self._acc_pool[mitad:]),
                ctypes.byref(st),
            )
        else:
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


__all__ = ["HILOS_POR_OMISION", "ColisionNativa"]
