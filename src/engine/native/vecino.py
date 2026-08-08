"""Envoltorio de la consulta `nearest` nativa (subsistema 20 de la Fase 11).

Traduce las **vistas** de numpy que usa el motor a punteros con stride, sin
copiar nada: `pos.xyz[:, ::2]` es un `(n,3)` recortado a dos columnas, y
copiarlo para «simplificar» costaría más que el kernel entero — medido en el
spike de colisión, donde ese tipo de copia eran 4,4 ms de los 7,81.

La responsabilidad de este módulo es **negarse cuando no puede garantizar la
equivalencia**. Si el dtype, la forma o el stride no son los que el kernel
asume, devuelve `False` y el llamante sigue por numpy: un resultado plausible
sobre memoria mal interpretada es el modo de fallo que este proyecto lleva once
fases persiguiendo.
"""

import ctypes

import numpy as np

from engine.native import biblioteca

_fn = None
_intentado = False


def _cargar():
    global _fn, _intentado
    if _intentado:
        return _fn
    _intentado = True
    lib = biblioteca()
    if lib is None:
        return None
    fn = lib.nearest_libre
    fn.restype = None
    fn.argtypes = [
        ctypes.POINTER(ctypes.c_float),  # consultas
        ctypes.c_int32,  # stride de fila
        ctypes.c_int32,  # stride de columna
        ctypes.c_int32,  # n
        ctypes.POINTER(ctypes.c_float),  # objetivos
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,  # m
        ctypes.POINTER(ctypes.c_uint8),  # libre (o NULL)
        ctypes.c_float,  # origin_x
        ctypes.c_float,  # origin_z
        ctypes.c_float,  # celda
        ctypes.c_int32,  # cells_x
        ctypes.c_int32,  # cells_z
        ctypes.c_int32,  # rings
        ctypes.POINTER(ctypes.c_int32),  # inicio
        ctypes.POINTER(ctypes.c_int32),  # orden
        ctypes.POINTER(ctypes.c_int32),  # salida
    ]
    _fn = fn
    return _fn


def disponible() -> bool:
    return _cargar() is not None


def _strides(a: np.ndarray) -> tuple[int, int] | None:
    """(stride de fila, stride de columna) en FLOATS, o `None` si no encaja.

    Los strides de numpy vienen en bytes y aquí tienen que ser múltiplos de 4:
    una vista con un stride que no lo sea no es indexable como `float*`.
    """
    if a.dtype != np.float32 or a.ndim != 2 or a.shape[1] != 2:
        return None
    fila, col = a.strides
    if fila % 4 or col % 4:
        return None
    return fila // 4, col // 4


def nearest(
    grid,
    consultas_xz: np.ndarray,
    objetivos_xz: np.ndarray,
    *,
    libre: np.ndarray | None,
    rings: int,
    salida: np.ndarray,
) -> bool:
    """Rellena `salida` por el camino nativo. `False` si no pudo hacerse cargo.

    Devolver `False` en vez de lanzar es deliberado: el llamante tiene un camino
    de numpy que es la referencia, y caer a él es correcto. Lo que no es
    correcto es hacerse cargo a medias.
    """
    fn = _cargar()
    if fn is None:
        return False
    sc = _strides(consultas_xz)
    so = _strides(objetivos_xz)
    if sc is None or so is None:
        return False
    if salida.dtype != np.int32 or not salida.flags["C_CONTIGUOUS"]:
        return False
    if libre is not None:
        if libre.dtype != np.bool_ or not libre.flags["C_CONTIGUOUS"]:
            return False
        if len(libre) != len(objetivos_xz):
            return False
    if grid._inicio.dtype != np.int32 or grid._orden.dtype != np.int32:
        return False

    p_libre = (
        libre.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
        if libre is not None
        else ctypes.cast(None, ctypes.POINTER(ctypes.c_uint8))
    )
    fn(
        consultas_xz.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        ctypes.c_int32(sc[0]),
        ctypes.c_int32(sc[1]),
        ctypes.c_int32(len(consultas_xz)),
        objetivos_xz.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
        ctypes.c_int32(so[0]),
        ctypes.c_int32(so[1]),
        ctypes.c_int32(len(objetivos_xz)),
        p_libre,
        ctypes.c_float(grid.origin[0]),
        ctypes.c_float(grid.origin[1]),
        ctypes.c_float(grid.cell_size),
        ctypes.c_int32(grid.cells_x),
        ctypes.c_int32(grid.cells_z),
        ctypes.c_int32(int(rings)),
        grid._inicio.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        grid._orden.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        salida.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
    )
    return True


__all__ = ["disponible", "nearest"]
