"""Fase 28. Lecturas compactas en los bordes de texturas y superficies."""

from types import SimpleNamespace

import numpy as np
import pytest

from engine.rhi import (
    ColorAttachment,
    RhiValidationError,
    TextureFormat,
    TextureUsage,
    create_graphics_context,
)
from engine.rhi._wgpu import WgpuFrame, WgpuGraphicsContext


class PixelQueue:
    """Simular la entrega por filas sin depender de una GPU."""

    def __init__(self, pixels):
        self.pixels = pixels
        self.calls = 0

    def read_texture(self, source, layout, size):
        self.calls += 1
        x, y, layer = source["origin"]
        width, height, layers = size
        assert layer == 0 and layers == 1
        assert layout["offset"] == 0
        assert layout["bytes_per_row"] == width * self.pixels.shape[2]
        assert x + width <= source["texture"].width
        return self.pixels[y : y + height, x : x + width].tobytes()


def pixel_context(width, fmt):
    pixels = np.random.default_rng(28).integers(
        0, 256, (5, width, fmt.bytes_per_block), dtype=np.uint8
    )
    texture = SimpleNamespace(width=width, height=5, format=fmt, _usage=TextureUsage.COPY_SRC)
    texture.native = SimpleNamespace(width=width)
    gfx = object.__new__(WgpuGraphicsContext)
    gfx._size = (width, 5)
    gfx._format = fmt.value
    gfx._closed = False
    gfx._queue = PixelQueue(pixels)
    gfx._canvas = SimpleNamespace(get_current_texture=lambda: texture.native)
    gfx.readback_bytes = 0
    return gfx, texture, pixels


@pytest.mark.parametrize(
    "fmt", [TextureFormat.RGBA8_UNORM, TextureFormat.RGBA16_FLOAT, TextureFormat.RGBA32_FLOAT]
)
def test_every_width_at_right_edge(fmt):
    gfx, texture, pixels = pixel_context(4096, fmt)
    expected = 0
    for width in range(1, 4097):
        texture.width = texture.native.width = width
        for x in (0, width - 1, width // 3):
            result = gfx.read_texture_region(texture, x=x, y=1, width=width - x, height=3)
            assert result == pixels[1:4, x:width].tobytes()
            expected += 3 * (width - x) * fmt.bytes_per_block
    assert gfx.readback_bytes == expected


@pytest.mark.parametrize("fmt", [TextureFormat.RGBA8_UNORM, TextureFormat.BGRA8_UNORM_SRGB])
def test_backbuffer_channels_and_accounting(fmt):
    gfx, _, pixels = pixel_context(4096, fmt)
    bgra = fmt == TextureFormat.BGRA8_UNORM_SRGB
    expected = 0
    for width in (1, 17, 63, 64, 65, 100, 321, 800, 1366, 1370, 1440, 4095, 4096):
        gfx._size = (width, 5)
        gfx._canvas.get_current_texture().width = width
        for x in (0, width // 2, width - 1):
            result = gfx._read_backbuffer((x, 1, width - x, 3))
            region = pixels[1:4, x:width]
            assert result == (region[:, :, [2, 1, 0, 3]] if bgra else region).tobytes()
            expected += region.nbytes
    assert gfx.readback_bytes == expected


def test_invalid_reads_never_reach_queue():
    gfx, texture, _ = pixel_context(65, TextureFormat.RGBA8_UNORM)
    frame = object.__new__(WgpuFrame)
    gfx._frame = frame
    frame._ctx = gfx
    frame._backbuffer_request = frame._surface_view = None
    for x, y, width, height in (
        (-1, 1, 1, 1),
        (64, 1, 2, 1),
        (0, 4, 1, 2),
        (0, 0, -1, 1),
        (0, 0, 1, -1),
        (0.5, 0, 1, 1),
        (0, 0, 0.0, 1),
        (0, 0, 1, False),
        (0, 0, np.array([0, 0]), 1),
    ):
        with pytest.raises(RhiValidationError):
            gfx.read_texture_region(texture, x=x, y=y, width=width, height=height)
        with pytest.raises(RhiValidationError):
            frame.request_backbuffer_read(x=x, y=y, width=width, height=height)
    with pytest.raises(RhiValidationError):
        gfx.read_texture_region(texture, x=0, y=0, width=0, height=1)
    texture._usage = TextureUsage.RENDER_TARGET
    with pytest.raises(RhiValidationError, match="COPY_SRC"):
        gfx.read_texture_region(texture, x=0, y=0, width=1, height=1)
    assert frame._surface_view is None and frame._backbuffer_request is None
    assert gfx.readback_bytes == gfx._queue.calls == 0


@pytest.mark.window
@pytest.mark.gpu
def test_real_odd_surface_and_texture():
    from engine.platform import Window, WindowConfig

    with (
        Window(WindowConfig(width=321, height=187)) as window,
        create_graphics_context(window) as gfx,
    ):
        w, h = gfx.surface_size
        texture = gfx.create_texture(
            width=1366,
            height=5,
            format=TextureFormat.R32_UINT,
            usage=TextureUsage.COPY_SRC | TextureUsage.COPY_DST,
        )
        try:
            pixels = np.arange(1366 * 5, dtype=np.uint32).reshape(5, 1366)
            gfx.write_texture(texture, pixels)
            before = gfx.readback_bytes
            for x, width in ((0, 1366), (1301, 65), (1365, 1), (19, 725)):
                result = gfx.read_texture_region(texture, x=x, y=1, width=width, height=3)
                assert result == pixels[1:4, x : x + width].tobytes()
                before += 3 * width * 4
                assert gfx.readback_bytes == before
            for width in (w, 65, 1):
                frame = gfx.begin_frame()
                render_pass = frame.render_pass(
                    colors=(ColorAttachment(target=frame.backbuffer, clear_value=(1, 0, 0, 1)),)
                )
                render_pass.end()
                with pytest.raises(RhiValidationError, match="frame abierto"):
                    gfx.resize(w + 1, h)
                assert gfx.surface_size == (w, h)
                frame.request_backbuffer_read(x=w - width, width=width)
                frame.finish()
                assert frame.backbuffer_pixels == bytes((255, 0, 0, 255)) * (width * h)
                before += width * h * 4
                assert gfx.readback_bytes == before
        finally:
            texture.destroy()
