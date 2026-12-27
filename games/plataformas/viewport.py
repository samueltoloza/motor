"""Tamaño físico, resolución interna y proyección del juego de plataformas."""

import math

from engine.render import RenderSurface, scaled_extent, validate_render_scale

__all__ = ["LevelSurface", "scaled_extent", "validate_render_scale", "vertical_fov"]

DEFAULT_SIZE = (1280, 720)
BASE_ASPECT = DEFAULT_SIZE[0] / DEFAULT_SIZE[1]
BASE_FOV_Y = math.radians(60.0)
HALF_WIDTH = math.tan(BASE_FOV_Y / 2) * BASE_ASPECT


def vertical_fov(aspect: float) -> float:
    """Ampliar la vista en el eje que gana espacio, sin estirar la imagen."""
    if aspect >= BASE_ASPECT:
        return BASE_FOV_Y
    return 2 * math.atan(HALF_WIDTH / aspect)


class LevelSurface(RenderSurface):
    """La política de encuadre pertenece al juego. El motor administra los destinos."""

    __slots__ = ("_adaptive", "fov_y")

    def __init__(self, gfx, *, adaptive, render_scale=100):
        super().__init__(gfx, render_scale=render_scale)
        self._adaptive = adaptive
        self.aspect = BASE_ASPECT
        self.fov_y = BASE_FOV_Y

    def sync(self, size):
        previous = self.size
        try:
            return super().sync(size)
        finally:
            if self.size is not previous and self._adaptive and self.size and 0 not in self.size:
                self.fov_y = vertical_fov(self.aspect)
