"""Tamaño físico, resolución interna y proyección del juego de plataformas."""

import math
import operator

DEFAULT_SIZE = (1280, 720)
BASE_ASPECT = DEFAULT_SIZE[0] / DEFAULT_SIZE[1]
BASE_FOV_Y = math.radians(60.0)
HALF_WIDTH = math.tan(BASE_FOV_Y / 2) * BASE_ASPECT


def vertical_fov(aspect: float) -> float:
    """Ampliar la vista en el eje que gana espacio, sin estirar la imagen."""
    if aspect >= BASE_ASPECT:
        return BASE_FOV_Y
    return 2 * math.atan(HALF_WIDTH / aspect)


def validate_render_scale(value: int) -> int:
    if not isinstance(value, int) or not 25 <= value <= 100:
        raise ValueError("la escala de dibujo debe ser un entero entre 25 y 100")
    return value


def scaled_extent(length: int, scale: int) -> int:
    """Eje de una superficie visible, con las mitades hacia arriba."""
    return max(1, (operator.index(length) * operator.index(scale) + 50) // 100)


def _physical_size(size):
    width, height = size
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("se esperan dimensiones enteras")
    try:
        width, height = operator.index(width), operator.index(height)
    except TypeError as error:
        raise ValueError("se esperan dimensiones enteras") from error
    if not (0 <= width <= 0xFFFFFFFF and 0 <= height <= 0xFFFFFFFF):
        raise ValueError("dimensiones de superficie fuera de rango")
    if type(size) is tuple and size[0] is width and size[1] is height:
        return size
    return width, height


def _release(depth, source):
    try:
        if depth is not None:
            depth.destroy()
    finally:
        if source is not None:
            source.texture.destroy()


def _prepare_targets(gfx, size, render_size, scale, current):
    """Preparar el conjunto completo antes de publicar un cambio de tamaño."""
    from engine.rhi import TextureFormat, TextureUsage

    width, height = render_size
    depth = gfx.create_texture(
        width=width,
        height=height,
        format=TextureFormat.DEPTH32_FLOAT,
        usage=TextureUsage.RENDER_TARGET,
        label="slice-depth",
    )
    source = upscale = None
    try:
        if scale < 100:
            from engine.render import OffscreenTarget, Upscale

            source = OffscreenTarget(
                gfx, width=width, height=height, format=gfx.surface_format, label="valley-color"
            )
            if current is None:
                upscale = Upscale(gfx, source, color_format=gfx.surface_format)
            else:
                upscale = current.with_source(source)
        if gfx.surface_size != size:
            gfx.resize(*size)
        return depth, upscale
    except BaseException:
        _release(depth, source)
        raise


class LevelSurface:
    """Sincronizar una vez por cambio real, antes de pedir la imagen de pantalla."""

    __slots__ = (
        "_adaptive",
        "_gfx",
        "_scale",
        "aspect",
        "depth",
        "fov_y",
        "render_size",
        "size",
        "upscale",
    )

    def __init__(self, gfx, *, adaptive, render_scale=100):
        self._gfx = gfx
        self._adaptive = adaptive
        self._scale = validate_render_scale(render_scale)
        self.render_size = self.size = None
        self.upscale = self.depth = None
        self.aspect = BASE_ASPECT
        self.fov_y = BASE_FOV_Y

    @property
    def render_scale(self):
        return self._scale

    def sync(self, size):
        # La ventana conserva la misma tupla hasta el próximo evento.
        if size is self.size and size is not None:
            return 0 not in size
        size = _physical_size(size)
        if size == self.size:
            return 0 not in size
        width, height = size
        if not width or not height:
            # Conservar los recursos hasta restaurar o cerrar la ventana.
            self._gfx.resize(width, height)
            self.size = size
            return False

        # El redondeo de la escena nunca debe afectar al encuadre físico.
        aspect = width / height
        fov_y = vertical_fov(aspect) if self._adaptive else BASE_FOV_Y
        render_size = size
        if self._scale < 100:
            render_size = scaled_extent(width, self._scale), scaled_extent(height, self._scale)

        previous = old_source = None
        if render_size != self.render_size:
            previous = self.depth
            old_source = self.upscale.source if self.upscale is not None else None
            self.depth, self.upscale = _prepare_targets(
                self._gfx, size, render_size, self._scale, self.upscale
            )
        elif self._gfx.surface_size != size:
            self._gfx.resize(width, height)
        self.size = size
        self.render_size = render_size
        self.aspect = aspect
        self.fov_y = fov_y
        _release(previous, old_source)
        return True

    def close(self):
        depth = self.depth
        source = self.upscale.source if self.upscale is not None else None
        self.depth = self.upscale = None
        self.render_size = self.size = None
        _release(depth, source)
