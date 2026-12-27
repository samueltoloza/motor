"""Sombreado del nivel, capas compartidas y foco de UI."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import glfw
import numpy as np
import pytest

from engine.assets.images import texture_from_rgba
from engine.platform import Gamepad, GamepadButton, Input, Key
from engine.render import LevelFeature, MaterialTable, PbrParams, ShadowMap
from engine.rhi import DepthAttachment
from engine.ui import Ui, Widget, draw
from test_level_feature import _dibujar as render
from test_level_feature import _montar as mount
from test_level_feature import gfx as gfx


def graphics():
    device = MagicMock()
    device.create_texture.side_effect = lambda **kw: SimpleNamespace(**kw, destroy=lambda: None)
    return device


def test_references():
    table = MaterialTable(graphics())
    image = texture_from_rgba(np.zeros((256, 256, 4), dtype=np.uint8))
    for _ in range(8):
        table.add(image)
    table.sync()
    assert table.layer_references(0) == 8
    assert len({table.layer_of(i) for i in range(8)}) == 1
    assert table.uploads == 9
    assert table._clases[0].capacity == 1
    for index in range(8):
        table.release(index)
    assert table.layer_references(7) == 0
    slot = table.add(image)
    table.sync()
    assert table.layer_of(slot) == (0, 0)


def test_publications():
    table = MaterialTable(graphics(), budget_bytes=16)
    original = texture_from_rgba(np.zeros((4, 4, 4), dtype=np.uint8))
    other = texture_from_rgba(np.ones((4, 4, 4), dtype=np.uint8))
    publication = [original, 1]
    slot = table.add(SimpleNamespace(snapshot=lambda: publication))
    other_slot = table.add(original)
    table.sync()
    assert table.pending_uploads == 3
    publication[:] = other, 2
    table.sync()
    assert table.layer_of(slot) != table.layer_of(other_slot)
    assert table.layer_references(slot) == 1
    publication[:] = original, 3
    table.sync()
    assert table.layer_references(slot) == 2
    assert all(item.capa == table.layer_of(slot)[1] for item in table._pendientes)
    table.release(other_slot)
    assert table.layer_references(slot) == 1
    table.release(slot)
    assert table.pending_uploads == 0


def test_ui_input(monkeypatch):
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    source = Input(SimpleNamespace(_handle=None))
    ui = Ui(
        [
            Widget(x=0, y=0, ancho=100, alto=20, editable=True, max_length=3, z=1 + 1e-8),
            Widget(x=0, y=0, ancho=20, alto=20, activo=False),
            Widget(x=0, y=0, ancho=20, alto=20, comando="save", z=1),
        ]
    )
    assert ui.hit(1, 1) == ui.draw_order[-1] == 0

    def press(key):
        source._on_key(None, key, 0, glfw.PRESS, 0)
        source._on_key(None, key, 0, glfw.RELEASE, 0)

    press(Key.TAB)
    for char in "Añ字X":
        source._on_char(None, ord(char))
    press(Key.LEFT)
    press(Key.BACKSPACE)
    source._on_char(None, ord("é"))
    ui.update(source.update())
    assert ui.text(0) == "Aé字"
    overlay = MagicMock()
    draw(ui, overlay)
    assert overlay.label.call_args.args[-1] == "Aé|字"
    press(Key.TAB)
    press(Key.ENTER)
    assert ui.update(source.update()) == "save"
    buttons = np.zeros(15, dtype=bool)
    pad = Gamepad(SimpleNamespace(read=lambda slot: (buttons, np.zeros(6))))
    for expected in (0, 2):
        buttons[GamepadButton.DPAD_DOWN] = True
        pad.update()
        ui.update(source.update(), pad)
        assert ui.focus == expected
        pad.update()
        ui.update(source.update(), pad)
        assert ui.focus == expected
        buttons[:] = False
        pad.update()
    buttons[GamepadButton.A] = True
    pad.update()
    assert ui.update(source.update(), pad) == "save"
    source._on_focus(None, False)
    source._on_focus(None, True)
    press(Key.ENTER)
    assert not ui.update(source.update(), pad)
    ui.clear()
    assert ui.move_focus() == -1


@pytest.mark.gpu
@pytest.mark.window
def test_frustum(gfx):
    level, table = mount(gfx)
    try:
        matrix = np.eye(4, dtype=np.float32)
        matrix[3, 1] = 1.5
        level.set_camera(matrix)
        _, stats, _ = render(gfx, level, table)
        assert stats.draws == 1
        assert level.draw_geometry(MagicMock()) == 3
        matrix[3, 1] = 0
        matrix[3, 2] = -0.1
        level.set_camera(matrix)
        assert render(gfx, level, table)[1].draws == 0
        matrix[3, 2] = 1
        level.set_camera(matrix)
        assert render(gfx, level, table)[1].draws == 3
    finally:
        level.close()
        table.close()


def test_cached_text():
    from engine.render import TextOverlayFeature

    overlay = TextOverlayFeature(None, ancho=320, alto=240)
    ui = Ui([Widget(x=0, y=0, ancho=110, alto=20, editable=True, etiqueta="A")])
    draw(ui, overlay)
    original = overlay._inst[: overlay._n].copy()
    overlay.limpiar()
    draw(ui, overlay)
    np.testing.assert_array_equal(original, overlay._inst[: overlay._n])
    ui.move_focus()
    ui.insert("B")
    overlay.limpiar()
    draw(ui, overlay)
    assert overlay._n > len(original)
    ui.clear()
    overlay.limpiar()
    assert draw(ui, overlay) == overlay._n == 0


@pytest.mark.gpu
@pytest.mark.window
def test_level_lighting(gfx):
    shadow = ShadowMap(gfx, size=32, cascades=2, normal_bias=0)
    shadow.splits[:2] = [0.5, 2]
    shadow.view_projs[:, 3, 2] = 0.5

    def factory(*args):
        return LevelFeature(*args, shadow=shadow)

    level, table = mount(gfx, factory)
    try:

        def capture(depth):
            frame = gfx.begin_frame()
            frame.render_pass(
                colors=(), depth=DepthAttachment(texture=shadow.texture, clear_value=depth)
            ).end()
            frame.finish()
            pixels, stats, _ = render(gfx, level, table)
            assert stats.draws == 3
            return np.frombuffer(pixels, dtype=np.uint8).reshape(64, 64, 4)[:, :, :3].astype(float)

        clear = capture(1.0)
        dark = capture(0.0)
        assert clear.mean() > dark.mean() + 5
        level.set_pbr(PbrParams(), eye=(0, 0, 2))
        physical = capture(1.0)
        assert np.abs(physical - clear).mean() > 1
        level.set_environment(np.full((6, 8, 8, 3), 0.3, dtype=np.float32), size=4, env_size=8)
        assert capture(1.0).mean() > physical.mean() + 1
        assert np.count_nonzero(clear.sum(axis=2)) > 3900
    finally:
        level.close()
        table.close()


def test_collective_reload_and_empty_classes(monkeypatch):
    from engine.render import materials

    monkeypatch.setattr(materials, "MAX_LAYERS", 1)
    table = MaterialTable(graphics())

    def image(size):
        return texture_from_rgba(np.zeros((size, size, 4), dtype=np.uint8))

    state = [image(4), 1]
    for _ in range(2):
        table.add(SimpleNamespace(snapshot=lambda: state))
    table.sync()
    state[:] = image(4), 2
    table.sync()
    assert table.layer_references(1) == 2
    assert table._slots[0].asset is state[0]
    table.release(0)
    table.release(1)
    for size in (2, 8, 16, 32, 64):
        slot = table.add(image(size))
        table.sync()
        assert table.layer_of(slot)[1] == 0
        table.release(slot)


def test_far_plane():
    from engine.render.camera import perspective
    from engine.render.level import _Bounds

    vertices = np.zeros((3, 8), dtype=np.float32)
    vertices[:, 2] = -500
    bounds = _Bounds(SimpleNamespace(vertices=vertices, indices=np.arange(3)), [(0, 3, 0)])
    bounds.update(perspective(np.pi / 2, 1, 0.2, 500))
    assert bounds.visible[0]


def test_reverse_tab_within_one_poll(monkeypatch):
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    device = Input(SimpleNamespace(_handle=None))
    ui = Ui([Widget(x=0, y=0, ancho=30, alto=20)] * 3)
    ui.set_focus(1)
    device._on_key(None, Key.TAB, 0, glfw.PRESS, glfw.MOD_SHIFT)
    ui.update(device.update())
    assert ui.focus == 0
