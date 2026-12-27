"""Tamaño físico, profundidad y proyección del juego de plataformas."""

import math

DEFAULT_SIZE = (1280, 720)
BASE_ASPECT = DEFAULT_SIZE[0] / DEFAULT_SIZE[1]
BASE_FOV_Y = math.radians(60.0)
HALF_WIDTH = math.tan(BASE_FOV_Y / 2) * BASE_ASPECT


def vertical_fov(aspect: float) -> float:
    """Ampliar la vista en el eje que gana espacio, sin estirar la imagen."""
    if aspect >= BASE_ASPECT:
        return BASE_FOV_Y
    return 2 * math.atan(HALF_WIDTH / aspect)


class LevelSurface:
    """Sincronizar una vez por cambio real, antes de pedir la imagen de pantalla."""

    __slots__ = ("_adaptive", "_depth_size", "_gfx", "aspect", "depth", "fov_y", "size")

    def __init__(self, gfx, *, adaptive):
        self._gfx = gfx
        self._adaptive = adaptive
        self._depth_size = None
        self.depth = None
        self.size = None
        self.aspect = BASE_ASPECT
        self.fov_y = BASE_FOV_Y

    def sync(self, size):
        if size == self.size:
            return 0 not in size
        width, height = size
        if width < 0 or height < 0:
            raise ValueError("dimensiones negativas de la superficie")
        if not width or not height:
            # Mantener la última profundidad para una restauración al mismo tamaño.
            self._gfx.resize(width, height)
            self.size = size
            return False

        aspect = width / height
        fov_y = vertical_fov(aspect) if self._adaptive else BASE_FOV_Y
        previous = self.depth
        candidate = previous
        if size != self._depth_size:
            from engine.rhi import TextureFormat, TextureUsage

            candidate = self._gfx.create_texture(
                width=width,
                height=height,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="slice-depth",
            )
        try:
            if self._gfx.surface_size != size:
                self._gfx.resize(width, height)
        except BaseException:
            if candidate is not previous:
                candidate.destroy()
            raise

        self.size = self._depth_size = size
        self.depth = candidate
        self.aspect = aspect
        self.fov_y = fov_y
        if previous is not None and previous is not candidate:
            previous.destroy()
        return True

    def close(self):
        if self.depth is not None:
            depth = self.depth
            self.depth = None
            self._depth_size = self.size = None
            depth.destroy()
