"""Contratos de navegación, dinámica 3D, códecs, catálogos e intérpretes."""

import io
import math
import subprocess
import sys
from decimal import Decimal
from itertools import pairwise

import numpy as np
import pytest
import soundfile as sf
import wasmtime

from engine.ai import NavMesh
from engine.audio import (
    Mixer,
    OggStream,
    SampleRateMismatch,
    UnsupportedAudioFormat,
    Voice,
    load_ogg,
)
from engine.collision import CollisionMesh
from engine.i18n import Translator
from engine.physics import RigidBody, RigidWorld, add_ragdoll, axis_angle
from engine.scripting import Script, ScriptError


def test_lazy_imports():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import engine.ai,engine.audio,engine.scripting,engine.i18n,sys; "
            "assert not set(sys.modules).intersection("
            "{'soundfile','wasmtime','lupa','babel'})",
        ],
        check=True,
    )


def test_path():
    mask = np.ones((7, 8), bool)
    mask[:5, 3] = False
    mesh = NavMesh.from_grid(mask)
    start = (0.23, 0, 0.81)
    end = (7.7, 0, 0.28)
    path = mesh.find_path(start, end)
    assert path.points[0] == start and path.points[-1] == end
    assert path.length > math.dist(start, end) + 3
    for a, b in pairwise(path.points):
        for point in np.linspace(a, b, 20):
            assert mesh.locate(point) is not None
    detour = mesh.find_path(start, end, blocked=path.faces[1:3])
    assert detour and set(detour.faces).isdisjoint(path.faces[1:3])
    assert mesh.find_path(start, end, blocked=range(70, 102)) is None
    assert mesh.find_path(start, (3.5, 0, 2.5)) is None
    assert mesh.find_path(start, end) == path
    assert mesh.find_path(start, end, blocked=[path.faces[0]]) is None
    assert mesh.locate((0.2, 3, 0.2)) is None


def test_portal_slope_and_layers():
    source = CollisionMesh(
        [[0, 0, 0], [0, 0.28, 0.36], [-2, 0, 0], [2, 0, 0]],
        [[0, 2, 1], [0, 1, 3], [0, 0, 1]],
        surface_ids=[2, 3, 99],
    )
    a, b = (-0.5, 0, 0.1), (0.5, 0, 0.1)
    assert NavMesh.from_collision(source, max_slope=30).face_count == 0
    assert NavMesh.from_collision(source, excluded=[2]).face_count == 1
    assert NavMesh.from_collision(source, radius=0.2).find_path(a, b) is None
    assert NavMesh.from_collision(source, radius=0.1).find_path(a, b).faces == (0, 1)
    tri = np.array([[0, 0, 0], [0, 0, 1], [1, 0, 0]])
    mesh = NavMesh([tri, tri + np.array([0, 3, 0])])
    assert mesh.locate((0.2, 3, 0.3))[0] == 1
    assert mesh.find_path((0.2, 0, 0.3), (0.2, 3, 0.3)) is None
    with pytest.raises(ValueError):
        mesh.locate((0, math.nan, 0))


def test_straight():
    mesh = NavMesh.from_grid([[True] * 20], origin=(-8, 0, 0))
    a, b = (-7.8, 0, 0.25), (11.9, 0, 0.25)
    path = mesh.find_path(a, b)
    assert path.points == (a, b)
    assert path.length == pytest.approx(19.7)
    assert len(mesh.find_path(a, b, smooth=False).points) > 35


def test_tensor_and_momentum():
    world = RigidWorld(gravity=(0, 0, 0))
    body = world.add(RigidBody.box((4, 2, 1), mass=2, rotation=axis_angle((0, 1, 0), math.pi / 2)))
    assert body.inertia == pytest.approx((5 / 6, 17 / 6, 20 / 6))
    body.apply_impulse((0, 0, 1), (0, 1, 0))
    assert body.angular_velocity == pytest.approx((0.3, 0, 0))
    body.apply_torque((1, 2, 3))
    body.apply_force((2, 0, 0))
    world.step(0.1)
    assert body.velocity == pytest.approx((0.1, 0, 0.5))
    for _ in range(90):
        world.step(1 / 60)
    assert body.angular_momentum == pytest.approx((1.1, 0.2, 0.3), abs=1e-9)
    assert math.hypot(*body.rotation) == pytest.approx(1)
    assert body.velocity == pytest.approx((0.1, 0, 0.5))


def test_sat_and_sphere():
    world = RigidWorld()
    rotation = axis_angle((0, 1, 0), -math.pi / 4)
    world.add(RigidBody.box((4, 0.5, 0.2), rotation=rotation, mass=0))
    body = world.add(RigidBody.box((4, 0.5, 0.2), position=(-0.2, 0, 0.2), rotation=rotation))
    assert not world.detect()
    body.position = (-0.1, 0, 0.1)
    assert len(world.detect()) >= 2
    world.remove(body)
    ball = world.add(RigidBody.sphere(0.2, position=(0, 0.4, 0)))
    assert world.detect()[0].depth == pytest.approx(0.05)
    ball.position = (0, 0, 0)
    assert world.detect()[0].depth == pytest.approx(0.3)


@pytest.mark.parametrize("native", [False, None])
def test_impacts_and_stack(native):
    world = RigidWorld(native=native, gravity=(0, 0, 0))
    a = world.add(RigidBody.sphere(0.5, position=(-0.5, 0, 0), velocity=(1, 0, 0), restitution=1))
    b = world.add(RigidBody.sphere(0.5, position=(0.5, 0, 0), velocity=(-1, 0, 0), restitution=1))
    world.step(1 / 60)
    assert (a.velocity[0], b.velocity[0]) == pytest.approx((-1, 1))
    world = RigidWorld(native=native)
    world.add_plane()
    lower = world.add(RigidBody.box((1, 1, 1), position=(0, 0.5, 0)))
    upper = world.add(RigidBody.box((1, 1, 1), position=(0, 2, 0)))
    for _ in range(160):
        world.step(1 / 60)
    assert (lower.position[1], upper.position[1]) == pytest.approx((0.5, 1.5), abs=0.01)
    assert math.hypot(*upper.velocity) < 0.03


def test_chain():
    w = RigidWorld()
    anchor = w.add(RigidBody.sphere(0.1, mass=0, position=(0, 2, 0)))
    bob = w.add(RigidBody.sphere(0.2, position=(1, 2, 0)))
    joint = w.distance(anchor, bob)
    for _ in range(120):
        w.step(1 / 60)
    assert joint.error < 0.01
    assert anchor.position == (0, 2, 0)
    w.remove(anchor)
    assert not w.joints
    with pytest.raises(ValueError):
        w.add(bob)
    with pytest.raises(ValueError):
        w.step(float("nan"))


def test_articulated_reference():
    def figure(native):
        w = RigidWorld(native=native)
        w.add_plane()
        parts = add_ragdoll(w, (0, 0.4, 0))
        parts["torso"].apply_impulse((12, 0, 9))
        return w

    reference = figure(False)
    actual = figure(None)
    for _ in range(120):
        reference.step(1 / 60)
        actual.step(1 / 60)
        for left, right in zip(reference.bodies, actual.bodies, strict=True):
            assert left.position == pytest.approx(right.position, abs=1e-9, rel=0)
            assert left.rotation == pytest.approx(right.rotation, abs=1e-9, rel=0)
    assert len(actual.joints) == 10
    assert max(joint.error for joint in actual.joints) < 0.025


def encoded(codec, frames, channels=1, rate=48000):
    buffer = io.BytesIO()
    # Ruido de prueba determinista, sin pistas musicales ni archivos externos.
    data = np.random.default_rng(37).normal(0, 0.1, (frames, channels))
    sf.write(buffer, data, rate, format="OGG", subtype=codec)
    return buffer.getvalue()


@pytest.mark.parametrize("codec", ["VORBIS", "OPUS"])
@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("count", [512, 1031, 8193, 48001, 140001])
def test_stream(codec, channels, count, tmp_path):
    raw = encoded(codec, count, channels)
    path = tmp_path / "effects.ogg"
    path.write_bytes(raw)
    expected = sf.read(io.BytesIO(raw), always_2d=True, dtype="float32")[0]
    np.testing.assert_array_equal(load_ogg(raw), expected)
    with OggStream(path) as stream:
        assert stream.frames == count and stream.cache_bytes <= 65536
        out = np.full((math.ceil(count / 256) * 256, channels), np.nan, dtype=np.float32)
        for start in range(0, len(out), 256):
            assert stream.read_into(out[start : start + 256]) == min(256, count - start)
        np.testing.assert_array_equal(out[:count], expected)
        assert np.all(out[count:] == 0)
        stream.seek(count // 2)
        stream.read_into(out[:64])
        np.testing.assert_array_equal(out[:64], expected[count // 2 : count // 2 + 64])
        stream.seek(count - 3)
        stream.read_into(out[:64], loop=True)
        np.testing.assert_array_equal(out[:64], np.concatenate((expected[-3:], expected[:61])))
    with pytest.raises(ValueError):
        stream.read_into(out)


@pytest.mark.parametrize("codec", ["VORBIS", "OPUS"])
def test_stream_mixer(codec):
    raw = encoded(codec, 1031, 2)
    with OggStream(raw) as stream:
        left = Mixer()
        right = Mixer()
        voice = left.add(Voice.from_stream(stream))
        right.add(Voice(load_ogg(raw).mean(axis=1), bucle=False))
        for _ in range(6):
            np.testing.assert_allclose(left.mezclar(), right.mezclar(), atol=1e-7)
        assert not voice.viva
    with pytest.raises(SampleRateMismatch):
        OggStream(encoded("VORBIS", 1024, rate=44100))
    with pytest.raises(UnsupportedAudioFormat):
        OggStream(b"incompleto")


def test_catalogs(tmp_path):
    t = Translator("en")
    t.install("en", {"score": {"one": "one", "other": "{count} points"}, "name": "{who}"})
    path = tmp_path / "es.json"
    path.write_text('{"name":"¡Hola, {who}!"}', encoding="utf8")
    t.load("es", path)
    t.select("es-MX")
    assert t.text("name", who="Inés") == "¡Hola, Inés!"
    t.install("es_MX", {"name": "¡Qué tal, {who}!"})
    assert t.text("name", who="Inés") == "¡Qué tal, Inés!"
    t.select("ru")
    assert t.text("score", count=21) == "21 points"
    t.install("ru", {"n": {"one": "one", "few": "few", "other": "other"}})
    assert [t.text("n", count=n) for n in (1, Decimal("1.0"), 22)] == ["one", "other", "few"]
    t.select("ar-EG")
    forms = ("zero", "one", "two", "few", "many", "other")
    t.install("ar", {"n": dict(zip(forms, forms, strict=True))})
    assert tuple(t.text("n", count=n) for n in [0, 1, 2, 3, 11, 100]) == forms
    assert t.text("missing") == "missing"
    t.strict = True
    with pytest.raises(KeyError):
        t.text("missing")


def test_catalog_reload():
    t = Translator("de")
    t.install("de", {"n": "{count}"})
    for invalid in ({"n": "{obj.value}"}, {"n": {"one": "n"}}, {"n": 12}):
        with pytest.raises(ValueError):
            t.install("de", invalid)
    assert t.text("n", count=1234) == "1.234"


LUA = "local total=0; function step(n) total=total+n; return total end"
WAT = """(module (global $sum (mut f64) (f64.const 0))
(func (export "step") (param f64)(result f64)
 global.get $sum local.get 0 f64.add global.set $sum global.get $sum))"""


@pytest.mark.parametrize("suffix", [".lua", ".wasm", ".wat"])
def test_module(tmp_path, suffix):
    source = {".lua": LUA.encode(), ".wat": WAT.encode(), ".wasm": bytes(wasmtime.wat2wasm(WAT))}
    path = tmp_path / ("module" + suffix)
    path.write_bytes(source[suffix])
    with Script.load(path) as a, Script.load(path) as b:
        assert a.call("step", 2.5) == 2.5
        assert a.call("step", 1.25) == 3.75
        assert b.call("step", 1.25) == 1.25
        with pytest.raises(ScriptError):
            b.call("missing")
        with pytest.raises(ScriptError):
            a.call("step", math.nan)
    with pytest.raises(ScriptError):
        a.call("step", 2)


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("lua", "function step() while true do end end"),
        ("wasm", '(module(func(export "step")(result i32)(loop br 0) i32.const 1))'),
    ],
)
def test_fuel(language, source):
    with Script(language, source, fuel=500) as module, pytest.raises(ScriptError):
        module.call("step")


def test_limits():
    with pytest.raises(ScriptError):
        Script("wasm", '(module (import "host" "tick" (func)))')
    with pytest.raises(ScriptError):
        Script("wasm", "(module (memory 2))", memory=65536)
    with pytest.raises(ScriptError):
        Script("lua", "while true do end", fuel=500)
    with (
        Script(
            "lua",
            "function step() local t={} for i=1,100000 do t[i]=i end return 1 end",
            memory=65536,
            fuel=2000000,
        ) as module,
        pytest.raises(ScriptError),
    ):
        module.call("step")
    with Script(
        "lua", "function step() assert(not os and not io and not python); return 1 end"
    ) as module:
        assert module.call("step") == 1


def test_decimal_cells():
    line = NavMesh.from_grid(np.ones((1, 10), bool), cell_size=0.1)
    for index in range(10):
        assert line.find_path((0.05, 0, 0.05), (0.05 + index * 0.1, 0, 0.05)) is not None
    assert NavMesh([[(0, 0, 0), (0, 0, 1), (1, 1, 0)]], max_slope=45).face_count == 1
    assert NavMesh.from_grid([[True]]).locate((0.9, 0, 0.9), blocked=iter((1,))) is None


def test_free_rotation():
    world = RigidWorld(gravity=(0, 0, 0))
    body = world.add(RigidBody.box((4, 2, 1), mass=2, angular_velocity=(2, 3, 4)))

    def energy():
        return 0.5 * math.sumprod(body.angular_velocity, body.angular_momentum)

    initial = energy()
    for _ in range(600):
        world.step(1 / 60)
    assert energy() == pytest.approx(initial, rel=1e-9)


@pytest.mark.parametrize("native", [False, None])
def test_diagonal_and_pivot(native):
    world = RigidWorld(native=native)
    ground = world.add_plane()
    ball = world.add(
        RigidBody.sphere(0.5, position=(0, 0.5, 0), velocity=(10, 0, 10), friction=0.75)
    )
    world.step(1 / 60)
    assert ball.velocity[0] == pytest.approx(ball.velocity[2])
    assert 9 < ball.velocity[0] < 10
    world.remove(ball)
    ball = world.add(RigidBody.sphere(0.5, position=(0, 0.4, 0)))
    joint = world.pivot(ground, ball, ball.position)
    for _ in range(10):
        world.step(1 / 60)
    assert not world.contacts and joint.error < 0.0001


def test_voice_seek():
    raw = encoded("OPUS", 512)
    with OggStream(raw) as stream:
        voice = Voice.from_stream(stream, loop=True)
        voice.leer(512)
        assert voice.posicion == stream.position == 0
        voice.bucle = False
        first = voice.leer(512).copy()
        assert not voice.viva
        voice.seek(0)
        assert voice.viva
        np.testing.assert_array_equal(first, voice.leer(512))


def test_visible_decimals():
    t = Translator("ru")
    assert t.number(Decimal("1.0")) == "1,0"
    assert "".join(t.number(10**30).split()) == str(10**30)
    assert "".join(t.number(1e32).split()) == str(10**32)


def test_lua_signature():
    with Script("lua", "function step(n) return n, n end") as module, pytest.raises(ScriptError):
        module.call("step", 1)
    with Script("lua", LUA) as module:
        with pytest.raises(ScriptError):
            module.call("step", 1, 2)
        assert module.call("step", 3) == 3


def test_rigid_extension():
    try:
        from engine.native import rigid_ext
    except ImportError:
        with pytest.raises(RuntimeError):
            RigidWorld(native=True)
    else:
        assert rigid_ext.solve((), (), (), 1, 1 / 60) == ()
        with pytest.raises(ValueError):
            rigid_ext.solve((), (), ((0, 1, (0, 1, 0), (0, 0, 0), 0.1),), 1, 1 / 60)
