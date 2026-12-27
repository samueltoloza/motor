"""Superficie de escena y recursos asociados a su resolución. Capa de render."""

import operator

from engine.render.feature import RenderFeature
from engine.render.fullscreen import OffscreenTarget, Upscale
from engine.render.passes import RenderStage
from engine.rhi import TextureFormat, TextureUsage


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


def _release(depth, color):
    try:
        if depth is not None:
            depth.destroy()
    finally:
        if color is not None:
            color.destroy()


class RenderSurface:
    """Coordina resolución física, color opcional y profundidad antes del frame.

    El dueño debe cerrar esta superficie antes de cerrar el dispositivo.
    La textura HDR conserva la identidad del destino que observa el POST.
    """

    __slots__ = (
        "_closed",
        "_gfx",
        "_hdr",
        "_scale",
        "aspect",
        "depth",
        "render_size",
        "scene_target",
        "size",
        "upscale",
    )

    def __init__(self, gfx, *, render_scale=100, scene_hdr=False):
        self._gfx = gfx
        self._scale = validate_render_scale(render_scale)
        if scene_hdr and render_scale != 100:
            raise ValueError("la escala reducida requiere una escena sin HDR")
        self._hdr = scene_hdr
        self._closed = False
        self.size = self.render_size = None
        self.upscale = self.scene_target = self.depth = None
        self.aspect = 1.0

    @property
    def scene_hdr(self):
        return self._hdr

    @property
    def render_scale(self):
        return self._scale

    def sync(self, size):
        """Aplicar el último tamaño físico. Los ejes nulos suspenden la presentación."""
        if self._closed:
            raise RuntimeError("la superficie ya está cerrada")
        if size is self.size and size is not None:
            return 0 not in size
        size = _physical_size(size)
        if size == self.size:
            return 0 not in size
        width, height = size
        if not width or not height:
            # El destino HDR debe existir para componer POST aun al iniciar minimizado.
            if self._hdr and self.scene_target is None:
                self.scene_target = OffscreenTarget(
                    self._gfx,
                    width=1,
                    height=1,
                    format=TextureFormat.RGBA16_FLOAT,
                    label="scene-hdr",
                )
            self._gfx.resize(width, height)
            self.size = size
            return False

        render_size = size
        if self._scale < 100:
            render_size = scaled_extent(width, self._scale), scaled_extent(height, self._scale)
        previous = color = None
        if render_size != self.render_size:
            previous = self.depth
            if self.scene_target is not None:
                color = self.scene_target.texture
            self._replace(size, render_size)
        elif self._gfx.surface_size != size:
            self._gfx.resize(width, height)
        self.size = size
        self.render_size = render_size
        self.aspect = width / height
        _release(previous, color)
        return True

    def _replace(self, size, render_size):
        """Preparar ambos destinos y el enlace antes de publicar el conjunto."""
        gfx = self._gfx
        width, height = render_size
        depth = gfx.create_texture(
            width=width,
            height=height,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="scene-depth",
        )
        source = upscale = None
        try:
            if self._hdr or self._scale < 100:
                source = OffscreenTarget(
                    gfx,
                    width=width,
                    height=height,
                    format=TextureFormat.RGBA16_FLOAT if self._hdr else gfx.surface_format,
                    label="scene-hdr" if self._hdr else "scene-color",
                )
                if not self._hdr:
                    if self.upscale is None:
                        upscale = Upscale(gfx, source, color_format=gfx.surface_format)
                    else:
                        upscale = self.upscale.with_source(source)
            if gfx.surface_size != size:
                gfx.resize(*size)
        except BaseException:
            _release(depth, source.texture if source is not None else None)
            raise

        if self._hdr and self.scene_target is not None:
            self.scene_target.texture = source.texture
            self.scene_target.width = width
            self.scene_target.height = height
        else:
            self.scene_target = source
        self.depth = depth
        self.upscale = upscale

    def close(self):
        self._closed = True
        depth = self.depth
        color = self.scene_target.texture if self.scene_target is not None else None
        self.depth = self.upscale = self.scene_target = None
        self.render_size = self.size = None
        _release(depth, color)


class SurfaceUpscale(RenderFeature):
    """Primera operación POST de una escena reducida. Permite superponer una interfaz."""

    stage = RenderStage.POST
    __slots__ = ("surface",)

    def __init__(self, surface):
        self.surface = surface

    def build(self, world, destination):
        """La superficie posee y prepara los recursos antes de dibujar."""

    def extract(self, frame):
        return 0

    def render(self, render_pass):
        self.surface.upscale.draw(render_pass)
