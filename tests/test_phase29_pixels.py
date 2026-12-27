"""Fase 29. Encuadre, color, dibujo en ventana y cambio de tamaño."""

from functools import partial
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.phase27_view import Projection
from benchmarks.phase29_pixels import errors, reference_image, verify_capture
from games.plataformas import jugar_valle as game
from games.plataformas import valle
from games.plataformas.informe_valle import foto
from tests.test_phase27_framing import jumping_turn
from tests.test_phase28 import check_projection

from engine.rhi import TextureFormat


def test_reference_filter_and_mutations():
    y, x = np.indices((94, 161))
    pattern = np.stack(
        [(x % 2) * 255, (y % 2) * 255, (x * 17 + y * 73) % 256, (x + y) % 256], axis=2
    )
    pattern[:, 0, :3] = (0, 255, 0)
    pattern[:, -1, :3] = (255, 0, 64)
    size = (321, 187)
    rgba = TextureFormat.RGBA8_UNORM_SRGB
    bgra = TextureFormat.BGRA8_UNORM_SRGB
    expected = reference_image(pattern, rgba, size)
    np.testing.assert_array_equal(expected[93, 160], (0, 188, 152, 126))
    np.testing.assert_array_equal(expected[0, 0], pattern[0, 0])
    np.testing.assert_array_equal(expected[-1, -1], pattern[-1, -1])
    np.testing.assert_array_equal(
        reference_image(pattern[:, :, [2, 1, 0, 3]], bgra, size), expected
    )
    linear = reference_image(pattern, TextureFormat.RGBA8_UNORM, size)
    np.testing.assert_array_equal(linear[:, :, 3], expected[:, :, 3])
    for altered in (linear, expected[::-1], expected[:, :, [2, 1, 0, 3]], 255 - expected):
        assert errors(altered, expected)[0] > 30


def test_verifier_requires_consistent_extents_and_bytes():
    fmt = TextureFormat.RGBA8_UNORM
    pixels = np.zeros((2, 2, 4), np.uint8)
    source = SimpleNamespace(format=fmt, read=lambda: pixels, width=2, height=2)
    surface = SimpleNamespace(
        upscale=SimpleNamespace(source=source), size=(4, 4), render_size=(2, 2), render_scale=50
    )
    frame = SimpleNamespace(
        surface=surface,
        captura=np.zeros((4, 4, 4), np.uint8),
        gfx=SimpleNamespace(surface_format=fmt),
    )
    assert verify_capture(frame) == (0, 0, 0)
    surface.render_size = (3, 3)
    with pytest.raises(RuntimeError):
        verify_capture(frame)
    surface.render_size = (2, 2)
    frame.captura = frame.captura.astype(float)
    frame.captura[0, 0, 1] = np.nan
    with pytest.raises(ValueError):
        verify_capture(frame)


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


@pytest.mark.gpu
@pytest.mark.window
def test_scaled_source_matches_direct_scene_at_same_extent(level):
    session = jumping_turn(level, True)
    session.avanzar(game.DT / 2, 1, 0)
    native = game.pintor_valle(level, size=(321, 183))
    try:
        assert session.render(partial(native.frame, capturar=True))
        reference = native.captura.copy()
        assert np.ptp(reference[:, :, :3]) > 100
    finally:
        native.cerrar()
    scaled = game.pintor_valle(level, size=(642, 366), render_scale=50)
    try:
        assert session.render(partial(scaled.frame, capturar=True))
        source = scaled.surface.upscale.source
        pixels = source.read()
        if source.format in (TextureFormat.BGRA8_UNORM, TextureFormat.BGRA8_UNORM_SRGB):
            pixels = pixels[:, :, [2, 1, 0, 3]]
        np.testing.assert_array_equal(pixels, reference)
        verify_capture(scaled)
    finally:
        scaled.cerrar()


@pytest.mark.gpu
@pytest.mark.window
@pytest.mark.parametrize("interpolate", [False, True])
@pytest.mark.parametrize("scale", [25, 50, 75, 100])
def test_scaled_jump_and_restore(level, scale, interpolate):
    session = jumping_turn(level, interpolate)
    if interpolate:
        session.avanzar(game.DT / 2, 1, 0)
    before = foto(session)
    reference = Projection()
    session.render(reference.draw)
    renderer = game.pintor_valle(level, size=(321, 187), render_scale=scale)
    draw = partial(renderer.frame, capturar=True)
    try:
        first = None
        sizes = [(321, 187), (322, 188), (211, 301), (321, 187)]
        for index, size in enumerate(sizes):
            if index == 2:
                renderer.ventana.set_size(257, 231)
            renderer.ventana.set_size(*size)
            readings = renderer.gfx.readback_bytes
            assert session.render(draw)
            assert renderer.ventana.framebuffer_size == size
            surface = renderer.surface
            assert surface.size == renderer.gfx.surface_size == size
            width, height = size
            assert renderer.captura.shape == (height, width, 4)
            assert renderer.gfx.readback_bytes - readings == 4 * width * height
            assert surface.render_size == tuple(int(v * scale / 100 + 0.5) for v in size)
            assert (surface.depth.width, surface.depth.height) == surface.render_size
            assert renderer.ultimo_frame.creations_in_frame == 0
            assert renderer.ultimo_frame.passes == (1 if scale == 100 else 2)
            assert renderer.ultimo_frame.draws == (16 if scale == 100 else 17)
            matrices = np.stack((renderer._vp_base, *renderer._vp_moviles))
            check_projection(reference.matrices, matrices, size)
            assert foto(session) == before
            if scale == 100:
                assert surface.upscale is None
            else:
                source = surface.upscale.source
                assert (source.width, source.height) == surface.render_size
                assert source.format == renderer.gfx.surface_format
                verify_capture(renderer)
            if first is None:
                first = renderer.captura.copy()
                previous = surface.upscale
            elif scale == 50 and index == 1:
                assert surface.upscale is previous
        np.testing.assert_array_equal(renderer.captura, first)
        # Un movimiento posterior debe llegar a la pantalla sin quedarse en la textura vieja.
        session.avanzar(0, marcar=True)
        assert session.render(draw)
        saved = renderer.captura.copy()
        session.avanzar(0, pausa=True)
        for _ in range(7):
            session.avanzar(game.DT, 1, 0)
        assert session.render(draw)
        assert np.count_nonzero(saved != renderer.captura) > 100
        if scale != 100:
            verify_capture(renderer)
        session.avanzar(0, volver=True)
        assert session.render(draw)
        np.testing.assert_array_equal(renderer.captura, saved)
        readings = renderer.gfx.readback_bytes
        depth = renderer.surface.depth
        upscale = renderer.surface.upscale
        for _ in range(3):
            assert session.render(renderer.frame)
            assert renderer.surface.depth is depth and renderer.surface.upscale is upscale
            assert renderer.ultimo_frame.creations_in_frame == 0
            assert renderer.captura is None
        assert renderer.gfx.readback_bytes == readings
    finally:
        renderer.cerrar()
