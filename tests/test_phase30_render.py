"""Contratos de superficie, publicación de observables y recuperación tras un fallo."""

from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest

from engine.core import AppState
from engine.platform import WindowConfig
from engine.render import RenderStage
from engine.rhi import RhiFrameStats, RhiValidationError, TextureFormat
from engine.runtime import Engine

DT = 1 / 60
SIZE = (321, 187)


def make_frame():
    frame = MagicMock(backbuffer_pixels=None)
    frame.request_backbuffer_read.side_effect = lambda **kw: setattr(
        frame, "backbuffer_pixels", b"RGBA"
    )
    frame.finish.return_value = RhiFrameStats(draws=7, passes=1)
    return frame


@pytest.fixture
def device():
    window = MagicMock(framebuffer_size=SIZE, should_close=False)
    gfx = MagicMock(
        surface_size=SIZE, surface_format=TextureFormat.BGRA8_UNORM_SRGB, readback_bytes=0
    )
    gfx.resize.side_effect = lambda x, y: setattr(gfx, "surface_size", (x, y))
    gfx.create_texture.side_effect = lambda **kw: SimpleNamespace(**kw, destroy=MagicMock())
    gfx.begin_frame.side_effect = make_frame
    with (
        patch("engine.platform.Window", return_value=window),
        patch("engine.rhi.create_graphics_context", return_value=gfx),
        patch("engine.platform.Input"),
    ):
        yield window, gfx


def make_feature(stage=RenderStage.SCENE):
    feature = MagicMock(stage=stage, instances=3, tables=1)
    feature.extract.return_value = 8
    return feature


def test_update_order(device):
    window, gfx = device
    engine = Engine()
    feature = make_feature()
    engine.add_feature(feature)
    events = []

    def record(name, result=None):
        def notify(*args, **kwargs):
            events.append(name)
            return result

        return notify

    frame = make_frame()
    window.poll_events.side_effect = record("poll")
    engine.input.update.side_effect = record("input")
    feature.extract.side_effect = record("extract", 8)
    feature.render_in.side_effect = record("draw")
    gfx.begin_frame.side_effect = record("begin", frame)
    frame.finish.side_effect = record("finish", frame.finish.return_value)
    with patch.object(type(engine.schedule), "run", side_effect=record("systems")):
        engine.run(1, update=record("update"), after_frame=record("after"))
    assert events == [
        "poll",
        "input",
        "update",
        "systems",
        "begin",
        "extract",
        "draw",
        "finish",
        "after",
    ]
    stats = engine.last_frame
    assert (stats.bytes_extracted, stats.instances, stats.tables, stats.draws, stats.passes) == (
        8,
        3,
        1,
        7,
        1,
    )


def test_close_on_poll_skips_simulation(device):
    window, gfx = device
    window.poll_events.side_effect = lambda: setattr(window, "should_close", True)
    engine = Engine()
    update = MagicMock()
    engine.run(5, update=update, after_frame=update)
    update.assert_not_called()
    gfx.begin_frame.assert_not_called()
    assert not len(engine.phase_stats) and engine.last_frame.status == "closed"


def test_single_allocation_and_restore(device):
    window, gfx = device
    engine = Engine()
    depth = engine.depth
    engine.start()
    assert gfx.create_texture.call_count == 1
    engine.step(DT)
    window.framebuffer_size = (0, 187)
    engine.request_backbuffer_read()
    stats = engine.step(DT)
    assert stats.status == "suspended" and stats.render_size is None
    assert stats.surface_size == (0, 187)
    assert gfx.begin_frame.call_count == 1
    window.framebuffer_size = SIZE
    assert engine.step(DT).rendered and engine.last_backbuffer is None
    assert engine.depth is depth and gfx.create_texture.call_count == 1
    window.framebuffer_size = (512, 512)
    engine.step(DT)
    depth.destroy.assert_called_once()
    depth = engine.depth
    engine.close()
    engine.close()
    depth.destroy.assert_called_once()
    assert gfx.create_texture.call_count == 2


def test_capture_consumed_and_observations_invalidated(device):
    window, gfx = device
    engine = Engine()
    engine.start()
    gfx.begin_frame.side_effect = [make_frame(), None, make_frame(), make_frame()]
    engine.request_backbuffer_read()
    assert engine.step(DT).draws == 7
    assert engine.last_backbuffer == b"RGBA"
    signature = engine.executed_passes
    assert signature == (("scene", 1),)
    engine.request_backbuffer_read()
    assert engine.step(DT).status == "unavailable"
    assert engine.last_frame.draws == 0 and not engine.executed_passes
    assert engine.last_backbuffer is None
    engine.step(DT)
    assert engine.last_backbuffer is None and engine.executed_passes is signature
    window.poll_events.side_effect = LookupError
    engine.request_backbuffer_read()
    with pytest.raises(LookupError):
        engine.step(DT)
    assert engine.last_frame.status == "idle" and not engine.executed_passes
    window.poll_events.side_effect = None
    engine.step(DT)
    assert engine.last_backbuffer is None
    engine.close()


@pytest.mark.parametrize("stage", ["extract", "render", "finish"])
def test_failed_frame_is_not_published(device, stage):
    _, gfx = device
    engine = Engine()
    feature = make_feature()
    engine.add_feature(feature)
    engine.start()
    first = make_frame()
    gfx.begin_frame.side_effect = [first, make_frame()]
    operation = {"extract": feature.extract, "render": feature.render_in, "finish": first.finish}[
        stage
    ]
    operation.side_effect = ValueError("prueba")
    engine.request_backbuffer_read()
    with pytest.raises(ValueError, match="prueba"):
        engine.step(DT)
    first.abort.assert_called_once()
    assert engine.last_backbuffer is None and not engine.executed_passes
    assert engine.last_frame.status == "idle" and not len(engine.phase_stats)
    operation.side_effect = None
    assert engine.step(DT).rendered and engine.last_backbuffer is None
    engine.close()


@pytest.mark.parametrize("restore", [True, False])
def test_hdr_notification_retry(device, restore):
    window, gfx = device
    window.framebuffer_size = (0, 0)
    engine = Engine(scene_hdr=True)
    source = engine.scene_target
    initial = source.texture
    post = make_feature(RenderStage.POST)
    engine.add_feature(post)
    engine.start()
    assert engine.step(DT).status == "suspended"
    window.framebuffer_size = SIZE
    assert engine.step(DT).rendered
    initial.destroy.assert_called_once()
    previous = source.texture
    window.framebuffer_size = (322, 188)
    post.resize.side_effect = ValueError
    with pytest.raises(ValueError):
        engine.step(DT)
    previous.destroy.assert_called_once()
    assert gfx.begin_frame.call_count == 1
    if restore:
        window.framebuffer_size = SIZE
    post.resize.side_effect = None
    assert engine.step(DT).rendered and engine.scene_target is source
    assert post.resize.call_args_list == [
        call(*SIZE),
        call(322, 188),
        call(*window.framebuffer_size),
    ]
    assert (source.width, source.height) == window.framebuffer_size
    engine.close()
    source.texture.destroy.assert_called_once()


def test_scaled_destination_and_overlay_order(device):
    window, _ = device
    with patch("engine.render.surface.Upscale"):
        engine = Engine(render_scale=50)
        scene, post = make_feature(), make_feature(RenderStage.POST)
        engine.add_feature(post)
        engine.add_feature(scene)
        engine.start()
        target = scene.build.call_args.args[1]
        assert (target.width, target.height) == (161, 94)
        target = post.build.call_args.args[1]
        assert (target.width, target.height) == SIZE
        order = []
        engine.surface.upscale.draw.side_effect = lambda *args: order.append("upscale")
        post.render_in.side_effect = lambda *args: order.append("overlay")
        engine.step(DT)
        assert order == ["upscale", "overlay"]
        window.framebuffer_size = (400, 300)
        engine.step(DT)
        scene.resize.assert_called_once_with(200, 150)
        post.resize.assert_called_once_with(400, 300)
        engine.close()


def test_release_failure_invalidates_hdr_binding(device):
    window, gfx = device
    engine = Engine(scene_hdr=True)
    post = make_feature(RenderStage.POST)
    engine.add_feature(post)
    engine.start()
    engine.step(DT)
    color = engine.scene_target.texture
    engine.depth.destroy.side_effect = ValueError
    window.framebuffer_size = (312, 410)
    with pytest.raises(ValueError):
        engine.step(DT)
    color.destroy.assert_called_once()
    window.framebuffer_size = SIZE
    engine.request_backbuffer_read(width=5, height=2)
    with pytest.raises(RhiValidationError):
        engine.request_backbuffer_read(width=8, height=1)
    frame = make_frame()
    gfx.begin_frame.side_effect = lambda: frame
    engine.step(DT)
    frame.request_backbuffer_read.assert_called_once_with(x=0, y=0, width=5, height=2)
    post.resize.assert_called_once_with(*SIZE)
    engine.close()


@pytest.mark.parametrize("case", ["stale", "view", "present", "map"])
def test_single_presentation_and_no_partial_capture(case):
    from engine.rhi._wgpu import WgpuFrame, WgpuGraphicsContext

    context = object.__new__(WgpuGraphicsContext)
    context._device = MagicMock()
    context._canvas = canvas = MagicMock()
    context._queue = MagicMock()
    context._size = SIZE
    context._frame_index = 0
    frame = context._frame = WgpuFrame(context)
    if case == "stale":
        frame.abort()
        with pytest.raises(RhiValidationError):
            _ = frame.backbuffer
        with pytest.raises(RhiValidationError):
            frame.compute_pass()
        canvas.get_current_texture.assert_not_called()
        return
    if case == "view":
        canvas.get_current_texture.return_value.create_view.side_effect = RuntimeError
    if case == "present":
        canvas.present.side_effect = RuntimeError
    if case == "map":
        frame._ts_labels.append("scene")
        context._ts_query_set = MagicMock()
        context._ts_resolve_buffer = MagicMock()
        buffer = MagicMock()
        buffer.map_async.side_effect = RuntimeError
        context._ts_staging = [dict(state="free", buffer=buffer)]
    with (
        patch.object(WgpuGraphicsContext, "_read_backbuffer", return_value=b"RGBA"),
        pytest.raises(RuntimeError),
    ):
        frame.request_backbuffer_read(width=1, height=1)
        frame.finish()
    frame.abort()
    canvas.get_current_texture.assert_called_once()
    canvas.present.assert_called_once()
    assert frame.backbuffer_pixels is None and context._frame is None


@pytest.mark.parametrize(
    "options",
    [{"render_scale": 100.0}, {"render_scale": 24}, {"render_scale": 50, "scene_hdr": True}],
)
def test_bad_configuration_precedes_window(options):
    with patch("engine.platform.Window") as window, pytest.raises(ValueError):
        Engine(**options)
    window.assert_not_called()


def test_startup_cleanup(device):
    window, gfx = device
    with (
        patch("engine.rhi.create_graphics_context", side_effect=LookupError),
        pytest.raises(LookupError),
    ):
        Engine()
    window.destroy.assert_called_once()
    engine = Engine(scene_hdr=True)
    depth = engine.depth
    with pytest.raises(RuntimeError, match="POST"):
        engine.run(1)
    assert engine.app.state is AppState.STOPPED
    depth.destroy.assert_called_once()
    gfx.close.assert_called_once()
    assert window.destroy.call_count == 2


@pytest.mark.window
@pytest.mark.gpu
@pytest.mark.parametrize("scale,hdr", [(100, False), (50, False), (100, True)])
def test_real_physical_output_and_recovery(scale, hdr):
    from tests.test_pases import _BlitPost

    engine = Engine(
        window_config=WindowConfig(width=321, height=187, vsync=False),
        scene_clear=(1.0, 0.0, 0.0, 1.0),
        render_scale=scale,
        scene_hdr=hdr,
    )
    try:
        source = engine.scene_target
        if hdr:
            engine.add_feature(_BlitPost(engine.gfx, source))
        engine.start()
        engine.request_backbuffer_read()
        stats = engine.step(DT, tick=True)
        assert stats.surface_size == SIZE
        assert stats.render_size == ((161, 94) if scale == 50 else SIZE)
        assert stats.readback_bytes == 321 * 187 * 4
        assert engine.last_backbuffer == bytes((255, 0, 0, 255)) * (321 * 187)
        post = hdr or scale != 100
        assert (stats.passes, stats.draws) == (1 + int(post), int(post))
        assert engine.executed_passes == engine.declared_passes
        depth = engine.depth
        engine.window.set_size(322, 188)
        stats = engine.step(DT, tick=True)
        assert stats.surface_size == (322, 188)
        assert (engine.depth is depth) == (scale == 50)
        assert stats.readback_bytes == stats.creations_in_frame == 0
        engine.request_backbuffer_read(x=-1, width=1, height=1)
        with pytest.raises(RhiValidationError):
            engine.step(DT)
        assert not engine.executed_passes and engine.last_backbuffer is None
        engine.window.set_size(257, 231)
        engine.window.set_size(211, 301)
        engine.request_backbuffer_read(width=1, height=1)
        stats = engine.step(DT)
        assert stats.surface_size == (211, 301)
        assert stats.rendered and stats.readback_bytes == 4
        assert engine.last_backbuffer == bytes((255, 0, 0, 255))
        if hdr:
            assert engine.scene_target is source
        stale = engine.gfx.begin_frame()
        stale.abort()
        current = engine.gfx.begin_frame()
        stale.abort()
        with pytest.raises(RhiValidationError):
            stale.finish()
        current.finish()
    finally:
        engine.close()
