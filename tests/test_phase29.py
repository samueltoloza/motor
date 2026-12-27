"""Fase 29. Resolución interna, recuperación de fallos, opciones y cadencia."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
from benchmarks.phase29_scale import collect_samples, summary
from games.plataformas import jugar_valle as game
from games.plataformas import valle
from games.plataformas.cadencia_valle import InformeCadencia
from games.plataformas.viewport import LevelSurface, scaled_extent
from tests.test_bloque103 import preparar_cli as setup_cli

from engine.render import OffscreenTarget, Upscale
from engine.rhi import TextureFormat, TextureViewDesc
from engine.rhi._wgpu import WgpuGraphicsContext, WgpuTexture, _destino

SIZE = (801, 603)
FMT = TextureFormat.BGRA8_UNORM_SRGB


@pytest.fixture(scope="module")
def level():
    return valle.cargar()


def test_round_half_up_and_nonempty_extents():
    for length in range(1, 8193):
        for scale in range(25, 101):
            whole, remainder = divmod(length * scale, 100)
            assert scaled_extent(length, scale) == max(1, whole + (remainder >= 50))


def test_physical_sizes_are_immutable_integers():
    gfx = device()
    surface = LevelSurface(gfx, adaptive=True, render_scale=50)
    size = [np.uint16(4096), np.uint8(250)]
    assert surface.sync(size)
    assert surface.render_size == (2048, 125)
    size[:] = [306, 512]
    assert surface.size == (4096, 250)
    assert surface.sync(size)
    assert surface.render_size == (153, 256)
    for value in (306.0, float("nan"), False, -1, 2**32):
        with pytest.raises(ValueError):
            surface.sync((value, 512))
    assert gfx.surface_size == surface.size == (306, 512)
    assert len(gfx.textures) == 4
    surface.close()


def test_reject_noninteger_100_before_opening_window(level, monkeypatch):
    factory = MagicMock()
    monkeypatch.setattr(game, "pintor_valle", factory)
    for value in (100.0, 100 + 0j, np.float32(100), np.int64(100)):
        with pytest.raises(ValueError):
            game.jugar(level, True, render_scale=value)
    factory.assert_not_called()


def test_invalid_statistics_and_repeated_gpu_samples():
    summary(np.ones((2, 3))).encode("cp1252")
    for bad in (float("nan"), float("inf"), -1.0, 0.0):
        with pytest.raises(ValueError):
            summary(np.array([[1.0, 1.0], [1.0, bad]]))
    clock = SimpleNamespace(frame_index=7, ms={})
    gfx = SimpleNamespace(drain_gpu_timings=lambda: (clock,))
    samples = {}
    for bad in (float("nan"), float("inf"), -1.0):
        clock.ms["valley-upscale"] = bad
        with pytest.raises(RuntimeError):
            collect_samples(gfx, {7}, samples)
    clock.ms["valley-upscale"] = 0.5
    collect_samples(gfx, {7}, samples)
    assert samples == {7: 0.5}
    with pytest.raises(RuntimeError):
        collect_samples(gfx, {7}, samples)


@pytest.mark.parametrize("index", [0, 1])
def test_native_view_failure_releases_allocated_textures(index):
    gfx = object.__new__(WgpuGraphicsContext)
    gfx._frame = None
    gfx._closed = False
    gfx._surface_format = FMT
    gfx._device = MagicMock()
    textures = [MagicMock(), MagicMock()]
    textures[index].create_view.side_effect = RuntimeError("view")
    gfx._device.create_texture.side_effect = textures
    surface = LevelSurface(gfx, adaptive=True, render_scale=50)
    with pytest.raises(RuntimeError, match="view"):
        surface.sync(SIZE)
    surface.close()
    assert gfx._device.create_texture.call_count == index + 1
    for texture in textures[: index + 1]:
        texture.destroy.assert_called_once()


@pytest.mark.parametrize("scale", [24, 101, 50.5, True, None, "25"])
def test_invalid_render_scale(scale):
    with pytest.raises(ValueError):
        LevelSurface(None, adaptive=True, render_scale=scale)


@pytest.mark.parametrize(
    "scale", ["0", "24", "101", "50.0", "25%", "-100", "5_0", "１00", "9" * 5000]
)
def test_cli_rejects_invalid_percentages(scale, level, monkeypatch, tmp_path):
    setup_cli(monkeypatch, tmp_path, level, ["--ventana", "--escala-render", scale])
    with pytest.raises(SystemExit) as exc:
        game.main()
    assert exc.value.code == 2


def test_headless_rejects_explicit_render_scale(level, monkeypatch, tmp_path):
    setup_cli(monkeypatch, tmp_path, level, ["--escala-render", "100"])
    with pytest.raises(SystemExit) as exc:
        game.main()
    assert exc.value.code == 2


@pytest.mark.parametrize("mode", ["--ventana", "--manual"])
def test_cli_passes_render_scale(mode, level, monkeypatch, tmp_path):
    setup_cli(
        monkeypatch,
        tmp_path,
        level,
        [mode, "--escala-render", "050", "--resolucion", "801x603", "--interpolar"],
    )
    renderer = MagicMock()
    renderer.ventana.should_close = True
    factory = MagicMock(return_value=renderer)
    monkeypatch.setattr(game, "pintor_valle", factory)
    assert game.main() == (0 if mode == "--manual" else 1)
    factory.assert_called_once_with(level, size=SIZE, render_scale=50)
    renderer.cerrar.assert_called_once()


def device():
    gfx = MagicMock()
    gfx.surface_format = FMT
    gfx.surface_size = SIZE
    gfx.textures = []
    gfx.failure = None

    def create_texture(**kwargs):
        label = "depth" if kwargs["format"].is_depth else "color"
        if gfx.failure == label:
            raise RuntimeError(label)
        texture = SimpleNamespace(**kwargs, destroy=MagicMock())
        gfx.textures.append(texture)
        return texture

    def resize(width, height):
        if gfx.failure == "resize":
            raise RuntimeError("resize")
        gfx.surface_size = (width, height)

    def bind(layout, entries, **kwargs):
        if gfx.failure == "binding":
            raise RuntimeError("binding")
        return entries[0][0]

    gfx.create_texture.side_effect = create_texture
    gfx.resize.side_effect = resize
    gfx.create_bind_group.side_effect = bind
    return gfx


def bound_texture(upscale):
    render_pass = MagicMock()
    upscale.draw(render_pass)
    return render_pass.set_bind_group.call_args.args[1]


def test_failed_rebind_is_atomic_and_independent():
    gfx = device()
    first = OffscreenTarget(gfx, width=320, height=180, format=FMT)
    second = OffscreenTarget(gfx, width=401, height=302, format=FMT)
    original = Upscale(gfx, first, color_format=FMT)
    gfx.failure = "binding"
    with pytest.raises(RuntimeError, match="binding"):
        original.rebind_source(second)
    assert original.source is first and bound_texture(original) is first.texture
    gfx.failure = None
    candidate = original.with_source(second)
    assert bound_texture(candidate) is second.texture
    assert bound_texture(original) is first.texture
    original.rebind_source(second)
    candidate.rebind_source(first)
    assert bound_texture(original) is second.texture
    assert bound_texture(candidate) is first.texture
    gfx.create_pipeline.assert_called_once()
    gfx.create_sampler.assert_called_once()


@pytest.mark.parametrize("failure", ["depth", "color", "binding", "resize"])
@pytest.mark.parametrize("initial", [True, False])
def test_failed_resize_preserves_valid_state_and_retry(failure, initial):
    gfx = device()
    surface = LevelSurface(gfx, adaptive=True, render_scale=50)
    if not initial:
        assert surface.sync(SIZE)
    old_depth = surface.depth
    old_pass = surface.upscale
    old_size = surface.size
    old_angle = surface.fov_y
    old_count = len(gfx.textures)
    gfx.failure = failure
    with pytest.raises(RuntimeError, match=failure):
        surface.sync((305, 515))
    assert gfx.surface_size == SIZE
    assert surface.depth is old_depth and surface.upscale is old_pass
    assert surface.size == old_size and surface.fov_y == old_angle
    for texture in gfx.textures[old_count:]:
        texture.destroy.assert_called_once()
    if not initial:
        assert bound_texture(old_pass) is old_pass.source.texture
        for texture in gfx.textures[:old_count]:
            texture.destroy.assert_not_called()
    gfx.failure = None
    assert surface.sync((305, 515))
    assert surface.render_size == (153, 258)
    assert bound_texture(surface.upscale) is surface.upscale.source.texture
    surface.close()
    surface.close()
    for texture in gfx.textures:
        texture.destroy.assert_called_once()


def test_scaled_resize_cadence_and_release(level):
    gfx = device()
    surface = LevelSurface(gfx, adaptive=True, render_scale=50)
    renderer = SimpleNamespace(surface=surface, frames_dibujados=0)
    session = game.SesionValle(level, manual=True, interpolate=True)
    timeline = iter(range(10, 100, 10))
    report = InformeCadencia(lambda: next(timeline))
    sizes = (SIZE, (802, 604), (0, 0), (802, 604), SIZE, (803, 605), SIZE)
    for index, size in enumerate(sizes):
        assert session.avanzar(game.DT) == 1
        renderer.ultimo_frame = None
        if surface.sync(size):
            assert surface.sync(size)
            renderer.frames_dibujados += 1
            renderer.ultimo_frame = SimpleNamespace(draws=17, instances=17)
            assert surface.aspect == size[0] / size[1]
            if index == 0:
                first = surface.upscale
            if index < 5:
                assert surface.upscale is first
            assert bound_texture(surface.upscale) is surface.upscale.source.texture
        report.registrar(session, renderer, 1, 1.0, False)
    result = report.resumen(session, gfx.adapter, "cierre")
    assert result["resultado"] == "medido"
    assert result["escala_render_pct"] == 50
    assert result["escena_inicial_px"] == result["escena_final_px"] == (401, 302)
    assert result["cambios_de_tamano"] == 4 and result["cambios_de_escena_px"] == 2
    assert report.normal.intervalos == 5 and report.normal.max_pasos == 2
    assert len(gfx.textures) == 6
    gfx.create_pipeline.assert_called_once()
    gfx.create_sampler.assert_called_once()
    assert gfx.create_bind_group.call_count == 3
    assert not surface.sync((0, 1))
    surface.close()
    surface.close()
    for texture in gfx.textures:
        texture.destroy.assert_called_once()


def test_minimum_extent_close_even_when_depth_raises():
    gfx = device()
    surface = LevelSurface(gfx, adaptive=True, render_scale=25)
    assert surface.sync((1, 1))
    assert surface.render_size == (1, 1)
    surface.depth.destroy.side_effect = RuntimeError("depth")
    with pytest.raises(RuntimeError):
        surface.close()
    surface.close()
    for texture in gfx.textures:
        texture.destroy.assert_called_once()


@pytest.mark.parametrize("fmt", [FMT, TextureFormat.DEPTH32_FLOAT])
def test_single_level_reuses_native_view(fmt):
    native = MagicMock()
    texture = WgpuTexture(native, 401, 302, fmt)
    assert texture.view_of() is texture.view
    assert texture.view_of(_destino(texture)[1]) is texture.view
    native.create_view.assert_called_once_with()
    for mips, layers in ((1, 2), (2, 1)):
        native = MagicMock()
        native.create_view.side_effect = [object(), object()]
        texture = WgpuTexture(native, 401, 302, fmt, mips=mips, layers=layers)
        attachment = texture.view_of(_destino(texture)[1])
        assert attachment is not texture.view
        assert attachment is texture.view_of(
            TextureViewDesc(mip_level_count=1, array_layer_count=1)
        )
        assert native.create_view.call_count == 2
