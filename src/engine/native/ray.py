"""Envoltorio del raycast nativo (subsistema 22 revisado, Fase 11).

Mismo contrato que `engine.native.neighbor`: traduce vistas de numpy a punteros
con stride y **se niega cuando no puede garantizar la equivalencia**. Devolver
`False` y dejar que el llamante siga por Python es correcto; hacerse cargo a
medias sobre memoria mal interpretada es el modo de fallo que este proyecto
lleva once fases persiguiendo.
"""

import ctypes

import numpy as np

from engine.native import library

_fn = None
_tried = False


def _load():
    global _fn, _tried
    if _tried:
        return _fn
    _tried = True
    lib = library()
    if lib is None:
        return None
    fn = lib.raycast_batch
    fn.restype = None
    f32 = ctypes.POINTER(ctypes.c_float)
    i32 = ctypes.POINTER(ctypes.c_int32)
    fn.argtypes = [
        f32,
        ctypes.c_int32,
        ctypes.c_int32,  # origins + strides
        f32,
        ctypes.c_int32,
        ctypes.c_int32,  # dirs + strides
        ctypes.c_int32,  # n
        f32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,  # centers + strides + m
        f32,
        ctypes.c_float,  # radii (o NULL) y radio uniforme
        ctypes.c_float,
        ctypes.c_float,
        ctypes.c_float,  # origin x/z, cell
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,  # cells_x/z, ring
        i32,
        i32,  # start, order
        ctypes.c_float,  # max_distance
        i32,
        f32,
        i32,  # out index / t / cells
    ]
    _fn = fn
    return _fn


def available() -> bool:
    return _load() is not None


def _strides(a: np.ndarray) -> tuple[int, int] | None:
    """(stride de fila, de columna) en FLOATS, o `None` si no encaja.

    Los strides de numpy vienen en bytes y aquí tienen que ser múltiplos de 4:
    una vista con otro stride no es indexable como `float*`.
    """
    if a.dtype != np.float32 or a.ndim != 2 or a.shape[1] != 2:
        return None
    row, col = a.strides
    if row % 4 or col % 4:
        return None
    return row // 4, col // 4


def raycast_batch(
    grid,
    origins: np.ndarray,
    directions: np.ndarray,
    *,
    radii,
    centers_xz: np.ndarray,
    ring: int,
    max_distance: float,
    out_index: np.ndarray,
    out_t: np.ndarray,
    out_cells: np.ndarray,
) -> bool:
    """Rellena las tres salidas por el camino nativo. `False` si no se hizo cargo."""
    fn = _load()
    if fn is None:
        return False
    so, sd, sc = _strides(origins), _strides(directions), _strides(centers_xz)
    if so is None or sd is None or sc is None:
        return False
    if len(origins) != len(directions):
        return False
    for a, dt in ((out_index, np.int32), (out_t, np.float32), (out_cells, np.int32)):
        if a.dtype != dt or not a.flags["C_CONTIGUOUS"] or len(a) != len(origins):
            return False
    if grid._start.dtype != np.int32 or grid._order.dtype != np.int32:
        return False

    f32 = ctypes.POINTER(ctypes.c_float)
    if np.isscalar(radii):
        p_radii = ctypes.cast(None, f32)
        uniforme = float(radii)
    else:
        r = np.asarray(radii, dtype=np.float32)
        if not r.flags["C_CONTIGUOUS"] or len(r) != len(centers_xz):
            return False
        p_radii = r.ctypes.data_as(f32)
        uniforme = float(r.max()) if len(r) else 0.0

    i32 = ctypes.POINTER(ctypes.c_int32)
    fn(
        origins.ctypes.data_as(f32),
        ctypes.c_int32(so[0]),
        ctypes.c_int32(so[1]),
        directions.ctypes.data_as(f32),
        ctypes.c_int32(sd[0]),
        ctypes.c_int32(sd[1]),
        ctypes.c_int32(len(origins)),
        centers_xz.ctypes.data_as(f32),
        ctypes.c_int32(sc[0]),
        ctypes.c_int32(sc[1]),
        ctypes.c_int32(len(centers_xz)),
        p_radii,
        ctypes.c_float(uniforme),
        ctypes.c_float(grid.origin[0]),
        ctypes.c_float(grid.origin[1]),
        ctypes.c_float(grid.cell_size),
        ctypes.c_int32(grid.cells_x),
        ctypes.c_int32(grid.cells_z),
        ctypes.c_int32(int(ring)),
        grid._start.ctypes.data_as(i32),
        grid._order.ctypes.data_as(i32),
        ctypes.c_float(max_distance),
        out_index.ctypes.data_as(i32),
        out_t.ctypes.data_as(f32),
        out_cells.ctypes.data_as(i32),
    )
    return True


__all__ = ["available", "raycast_batch"]
