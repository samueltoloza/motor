"""Fase 28. Ventana, profundidad, escala del valle y reproducción de la ruta."""

import math
from functools import partial
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from benchmarks import phase28_viewport as benchmark
from benchmarks.phase27_framing import clipped_heads
from benchmarks.phase27_view import Projection
from games.plataformas import jugar_valle as game
from games.plataformas import valle
from games.plataformas.cadencia_valle import InformeCadencia
from games.plataformas.informe_valle import foto
from games.plataformas.viewport import DEFAULT_SIZE, LevelSurface, vertical_fov
from tests.test_bloque103 import preparar_cli as setup_cli
from tests.test_phase27_framing import jumping_turn

from engine import platform, render, rhi
from engine.render import camera
from engine.rhi._wgpu import WgpuGraphicsContext

SIZES = (DEFAULT_SIZE, (1024, 768), (720, 720), (720, 1280), (2560, 1080), (801, 603))
DT = game.DT


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


class Device:
    def __init__(self, size=DEFAULT_SIZE):
        self.surface_size = size
        self.resizes = []
        self.textures = []
        self.fail = None

    def create_texture(self, *, width, height, **kwargs):
        if self.fail == "texture":
            raise RuntimeError("textura")
        depth = SimpleNamespace(size=(width, height), destroy=MagicMock())
        self.textures.append(depth)
        return depth

    def resize(self, width, height):
        if self.fail == "resize":
            raise RuntimeError("superficie")
        self.surface_size = (width, height)
        self.resizes.append(self.surface_size)


def test_resize_lifetime_and_zero_area():
    device = Device()
    surface = LevelSurface(device, adaptive=True)
    for size in ((0, 0), (640, 0), (0, 480)):
        assert not surface.sync(size)
        assert not surface.sync(size)
        assert surface.depth is None
    assert not device.textures and len(device.resizes) == 3
    assert surface.sync(DEFAULT_SIZE)
    first = surface.depth
    assert not surface.sync((0, 720))
    assert surface.sync(DEFAULT_SIZE) and surface.depth is first
    assert surface.sync((801, 603))
    first.destroy.assert_called_once()
    for _ in range(20):
        assert surface.sync((801, 603))
    assert len(device.textures) == 2 and len(device.resizes) == 7
    assert surface.depth.size == surface.size == device.surface_size
    assert surface.aspect == 801 / 603
    assert not surface.sync((0, 0))
    surface.close()
    surface.close()
    for texture in device.textures:
        texture.destroy.assert_called_once()


@pytest.mark.parametrize("failure", ["resize", "texture"])
def test_resize_failure_and_retry(failure):
    device = Device()
    surface = LevelSurface(device, adaptive=True)
    surface.sync(DEFAULT_SIZE)
    first = surface.depth
    device.fail = failure
    with pytest.raises(RuntimeError):
        surface.sync((609, 719))
    first.destroy.assert_not_called()
    assert surface.depth is first
    assert device.surface_size == surface.size == DEFAULT_SIZE
    assert surface.aspect == 16 / 9 and surface.fov_y == math.pi / 3
    if failure == "resize":
        device.textures[-1].destroy.assert_called_once()
    device.fail = None
    assert surface.sync((609, 719))
    assert surface.depth.size == surface.size == device.surface_size == (609, 719)
    surface.close()
    for texture in device.textures:
        texture.destroy.assert_called_once()


def test_context_commits_size_only_on_success():
    gfx = object.__new__(WgpuGraphicsContext)
    gfx._closed = False
    gfx._frame = None
    gfx._size = DEFAULT_SIZE
    gfx._canvas = MagicMock()
    for size in ((-1, 2), (4, -1), (65.5, 5), (math.nan, 2), (True, 2), (2**32, 2)):
        with pytest.raises(rhi.RhiValidationError):
            gfx.resize(*size)
        assert gfx.surface_size == DEFAULT_SIZE
    gfx._canvas.set_physical_size.assert_not_called()
    gfx._canvas.set_physical_size.side_effect = RuntimeError
    with pytest.raises(RuntimeError):
        gfx.resize(801, 601)
    assert gfx.surface_size == DEFAULT_SIZE
    gfx.resize(0, 720)
    assert gfx.surface_size == (0, 720)


def test_window_rejects_invalid_sizes_before_glfw(monkeypatch):
    from engine.platform import window as backend

    handle = object.__new__(platform.Window)
    handle._handle = object()
    resize = MagicMock()
    monkeypatch.setattr(backend.glfw, "set_window_size", resize)
    for width in (0, -1, False, 1.5, 2**31, 2**32 + 801):
        with pytest.raises(ValueError):
            platform.WindowConfig(width=width)
        with pytest.raises(ValueError):
            handle.set_size(width, 601)
    resize.assert_not_called()
    handle._handle = None
    with pytest.raises(RuntimeError):
        handle.set_size(801, 601)
    assert game.parse_resolution("00801X00603") == (801, 603)


def test_painter_size_and_cadence(level, monkeypatch):
    window, gfx, frame = MagicMock(), MagicMock(), MagicMock()
    window.framebuffer_size = DEFAULT_SIZE
    window.__enter__.return_value = window
    window.should_close = False
    gfx.__enter__.return_value = gfx
    gfx.surface_format = rhi.TextureFormat.RGBA8_UNORM
    device = Device()
    gfx.surface_size = DEFAULT_SIZE
    gfx.create_texture.side_effect = device.create_texture

    def resize(width, height):
        device.resize(width, height)
        gfx.surface_size = device.surface_size

    gfx.resize.side_effect = resize
    gfx.begin_frame.return_value = frame
    frame.finish.return_value = SimpleNamespace(draws=16, instances=16)

    def capture(width, height):
        frame.backbuffer_pixels = bytes(width * height * 4)

    frame.request_backbuffer_read.side_effect = capture
    monkeypatch.setattr(platform, "Window", lambda config: window)
    monkeypatch.setattr(rhi, "create_graphics_context", lambda window: gfx)
    for name in ("MaterialTable", "load_gltf_textures", "register_gltf_materials", "LevelFeature"):
        monkeypatch.setattr(render, name, MagicMock())
    renderer = game.pintor_valle(level)
    clock = iter(range(10, 100, 10))
    report = InformeCadencia(lambda: next(clock))
    session = game.SesionValle(level, manual=True, interpolate=True)
    reference = game.SesionValle(level, manual=True)
    draw = partial(renderer.frame, capturar=True, sondear=False)
    sizes = (DEFAULT_SIZE, (801, 601), (0, 0), (801, 601), (640, 720), (640, 720))
    try:
        for size in sizes:
            window.framebuffer_size = size
            assert session.avanzar(DT) == reference.avanzar(DT) == 1
            assert session.render(draw)
            assert foto(session) == foto(reference)
            if 0 in size:
                assert renderer.captura is None and renderer.ultimo_frame is None
            else:
                assert renderer.captura.shape == (size[1], size[0], 4)
                assert renderer.surface.depth.size == size
            assert gfx.surface_size == size
            report.registrar(session, renderer, 1, 1.0, False)
        assert not report.fallo and report.ciclos == 6 and report.dibujos == 5
        assert report.first_size == DEFAULT_SIZE and report.last_size == (640, 720)
        assert report.size_changes == 2 and report.normal.max_pasos == 2
        assert gfx.begin_frame.call_count == 5 and len(device.textures) == 3
        gfx.begin_frame.return_value = None
        assert session.render(draw)
        assert renderer.captura is None and renderer.ultimo_frame is None
        assert renderer.frames_dibujados == 5
        window.should_close = True
        assert not session.render(draw)
    finally:
        renderer.cerrar()
    for texture in device.textures:
        texture.destroy.assert_called_once()


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--manual", "--resolucion", "0x480"],
        ["--ventana", "--resolucion", "800"],
        ["--manual", "--resolucion", "600x-1"],
        ["--manual", "--resolucion", "9000x2"],
        ["--manual", "--resolucion", "7x2x3"],
    ],
)
def test_invalid_size_options(args, monkeypatch, tmp_path, level):
    setup_cli(monkeypatch, tmp_path, level, args or ["--resolucion", "640x480"])
    with pytest.raises(SystemExit) as error:
        game.main()
    assert error.value.code == 2


@pytest.mark.parametrize("manual", [False, True])
def test_cli_passes_size_and_mode(manual, monkeypatch, tmp_path, level):
    args = ["--manual" if manual else "--ventana", "--interpolar", "--resolucion", "801X603"]
    setup_cli(monkeypatch, tmp_path, level, args)
    renderer = MagicMock()
    renderer.ventana.should_close = True
    factory = MagicMock(return_value=renderer)
    monkeypatch.setattr(game, "pintor_valle", factory)
    # El cierre inmediato termina la partida manual. La ruta automática
    # informa que no llegó a la meta si la ventana se cerró en el paso cero.
    assert game.main() == (0 if manual else 1)
    factory.assert_called_once_with(level, size=(801, 603))
    renderer.cerrar.assert_called_once()


def check_projection(reference, matrices, size):
    width, height = size
    ratio = width / height
    baseline = reference.reshape(3, 4, 4).astype(float)
    baseline[:, :, 0] *= min(1, (16 / 9) / ratio)
    baseline[:, :, 1] *= min(1, ratio / (16 / 9))
    actual = matrices.reshape(3, 4, 4).astype(float)
    np.testing.assert_allclose(actual, baseline, atol=3e-6, rtol=2e-7)
    for matrix in actual:
        scale = width * np.linalg.norm(matrix[:3, 0]) / (height * np.linalg.norm(matrix[:3, 1]))
        assert scale == pytest.approx(1.0, abs=3e-7)
    assert not clipped_heads(actual[2]).any()


@pytest.mark.parametrize("interpolate", [False, True])
def test_route_projection_and_camera_parity(level, interpolate, monkeypatch):
    session = game.SesionValle(level, manual=False, interpolate=interpolate)
    reference, adjusted = Projection(), Projection()
    native = camera._camera_ext
    for step in range(1, 586):
        assert session.avanzar((1.37 if step == 1 else 1) * DT) == 1
        before = foto(session)
        pose, origins = session.render(lambda view, positions: (view, positions))
        reference.draw(pose, origins)
        size = SIZES[step % len(SIZES)]
        aspect = size[0] / size[1]
        fov = vertical_fov(aspect)
        camera.fill_follow_view_proj_batch(
            pose, aspect, adjusted.base, origins, adjusted.moving, fov_y=fov
        )
        check_projection(reference.matrices, adjusted.matrices, size)
        if native is not None:
            expected = adjusted.matrices.copy()
            monkeypatch.setattr(camera, "_camera_ext", None)
            camera.fill_follow_view_proj_batch(
                pose, aspect, adjusted.base, origins, adjusted.moving, fov_y=fov
            )
            np.testing.assert_array_equal(adjusted.matrices, expected)
            monkeypatch.setattr(camera, "_camera_ext", native)
        assert foto(session) == before
    assert session.terminada and session.partida.victoria and session.partida.hitos == 7
    assert session.partida.pasos == 585


def test_audit_detects_fixed_vertical_field(level, monkeypatch):
    sizes = (DEFAULT_SIZE, (720, 1280))
    starts = range(444, 445)
    count, _, _ = benchmark.audit(level, starts, sizes)
    assert count == 10800
    monkeypatch.setattr(benchmark, "vertical_fov", lambda aspect: math.pi / 3)
    with pytest.raises(RuntimeError, match=r"recorte|proyección alterada"):
        benchmark.audit(level, starts, sizes)


@pytest.mark.parametrize("value", [math.nan, -1000.0])
def test_audit_rejects_corruption_shared_by_all_sizes(level, monkeypatch, value):
    original = benchmark.fill_follow_view_proj_batch

    def corrupt(pose, aspect, base, origins, moving, **kwargs):
        original(pose, aspect, base, origins, moving, **kwargs)
        moving[0][14] = value

    monkeypatch.setattr(benchmark, "fill_follow_view_proj_batch", corrupt)
    with pytest.raises(RuntimeError, match=r"matriz no finita|proyección alterada"):
        benchmark.audit(level, range(444, 445), (DEFAULT_SIZE, (720, 1280)))


@pytest.mark.gpu
@pytest.mark.window
@pytest.mark.parametrize("interpolate", [False, True])
def test_live_resize_jump_and_restore(level, interpolate):
    session = jumping_turn(level, interpolate)
    if interpolate:
        session.avanzar(DT / 2, 1, 0)
    before = foto(session)
    reference = Projection()
    session.render(reference.draw)
    renderer = game.pintor_valle(level, size=(641, 359))
    draw = partial(renderer.frame, capturar=True)
    try:
        first = None
        for size in (
            (641, 359),
            (801, 603),
            (640, 480),
            (301, 501),
            (491, 491),
            (997, 401),
            (641, 359),
        ):
            window = renderer.ventana
            if size == (801, 603):
                window.set_size(777, 555)
            window.set_size(*size)
            for _ in range(20):
                window.poll_events()
                if window.framebuffer_size == size:
                    break
            assert session.render(draw)
            w, h = window.framebuffer_size
            assert (w, h) == size
            assert renderer.captura.shape == (h, w, 4)
            assert renderer.gfx.surface_size == renderer.surface.size == (w, h)
            assert (renderer.surface.depth.width, renderer.surface.depth.height) == (w, h)
            assert renderer.ultimo_frame.draws == 16
            assert renderer.ultimo_frame.creations_in_frame == 0
            matrices = np.stack((renderer._vp_base, *renderer._vp_moviles))
            check_projection(reference.matrices, matrices, (w, h))
            assert foto(session) == before
            if first is None:
                first = renderer.captura.copy()
        assert first.shape == (359, 641, 4)
        np.testing.assert_array_equal(first, renderer.captura)
        read = renderer.gfx.readback_bytes
        depth = renderer.surface.depth
        assert session.render(renderer.frame)
        assert renderer.surface.depth is depth
        assert renderer.captura is None and renderer.gfx.readback_bytes == read
    finally:
        renderer.cerrar()
