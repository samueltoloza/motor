"""Verificación del paquete, transporte autenticado, escenas y editor."""

import time
from dataclasses import replace

import numpy as np
import pytest

from engine.assets import AssetError, SceneStream, write_scene
from engine.geometry import SceneDocument, load_level
from engine.net import (
    Client,
    DeltaEncoder,
    FieldSpec,
    LocalLink,
    RouteCookies,
    SecureLink,
    Server,
    WireSchema,
)
from engine.net.udp import UdpLink
from engine.ui.editor import LevelEditor, example_scene, run_window


def test_scene(tmp_path):
    path = tmp_path / "world.zones"
    data = example_scene().compile()
    assert write_scene(path, (data for _ in range(3))) == 3
    zones = []
    with SceneStream(path) as reader:
        while not reader.done:
            assert 0 < reader.advance(257, lambda i, zone: zones.append((i, zone))) <= 257
        assert reader.bytes_read == path.stat().st_size
        assert reader.advance(1, None) == 0
    assert zones == list(enumerate([data] * 3))
    assert len(load_level(zones[0][1]).parts) == 2
    with SceneStream(path, max_zone=32) as reader, pytest.raises(AssetError):
        reader.advance(128, None)
    clean = path.read_bytes()
    for broken in (clean[:7], clean[:-1], clean + b"!", bytes(16)):
        path.write_bytes(broken)
        with SceneStream(path) as reader, pytest.raises(AssetError):
            reader.advance(len(clean) + 1, lambda *_: None)


def test_document(tmp_path):
    editor = LevelEditor(tmp_path / "level.json")
    editor.execute("save")
    editor.execute("open")
    before = editor.document.preview()
    editor.execute("run")
    assert editor.document.objects["Pilar"].center == (0.0, 1.5, 0.0)
    assert editor.document.preview() != before
    editor.execute("export")
    assert len(load_level((tmp_path / "level.glb").read_bytes()).parts) == 2
    editor.execute("box")
    editor.execute("move")
    editor.execute("save")
    document = SceneDocument.load(editor.path)
    assert len(document.objects) == 3
    assert document.nodes == editor.document.nodes
    with pytest.raises(ValueError):
        document.connect(1, 0)
    assert document.nodes[1].next_node is None
    with pytest.raises(ValueError):
        document.remove("Pilar")
    index = document.action("resize", "Base", (-1, 0, 0))
    document.connect(1, index)
    old = document.objects.copy()
    with pytest.raises(ValueError):
        document.run()
    assert document.objects == old


@pytest.mark.window
@pytest.mark.gpu
def test_editor_window(tmp_path):
    run_window(LevelEditor(tmp_path / "level.json"), frames=3)


def test_cookie():
    now = [30.0]
    cookies = RouteCookies(clock=lambda: now[0])
    token = cookies.issue(("127.0.0.1", 10))
    assert cookies.valid(("127.0.0.1", 10), token)
    assert not cookies.valid(("127.0.0.1", 11), token)
    now[0] = 90.0
    assert not cookies.valid(("127.0.0.1", 10), token)


def test_secure_session():
    raw = LocalLink()
    key = SecureLink.new_key()
    host = SecureLink(raw, {"client": key}, server=True)
    remote = SecureLink(raw, {"server": key}, server=False)
    schema = WireSchema([FieldSpec("pos", "float32", width=3)])
    encoder = DeltaEncoder(schema)
    ids = np.arange(1, 201, dtype=np.uint32)
    positions = np.arange(600, dtype=np.float32).reshape(200, 3)
    results = []

    def state(session, tick):
        return encoder.encode(ids, {"pos": positions}, tick=tick, acked_tick=session.acked_tick)

    server = Server(object(), step=lambda dt: None, link=host, state_for=state)
    try:
        client = Client(
            object(),
            link=remote,
            schema=schema,
            spawn=lambda n: np.arange(n, dtype=np.uint64),
            despawn=lambda _: None,
            write=lambda entities, fields: results.append(fields["pos"].copy()),
        )
        for packet in client.connection.send(b""):
            remote.send(client.address, server.address, packet)
        raw.pump(0)
        assert server.session("client") is None
        for _ in range(4):
            raw.pump(0)
        assert client.connection.connection_id
        for packet in client.connection.send(b""):
            remote.send(client.address, server.address, packet)
        raw.pump(0)
        server.step_once()
        raw.pump(1)
        assert raw.stats.handler_errors == 0
        assert client.stats.applied == 1
        np.testing.assert_array_equal(results[0], positions)
    finally:
        server.close()


def test_secure_datagrams():
    class RecordingLink(LocalLink):
        def send(self, source, target, datagram, *, tick=0):
            sent.append(datagram)
            return super().send(source, target, datagram, tick=tick)

    sent = []
    now = [0.0]
    raw = RecordingLink()
    key = SecureLink.new_key()
    host = SecureLink(raw, {"a": key}, server=True, clock=lambda: now[0])
    remote = SecureLink(raw, {"b": key}, server=False, clock=lambda: now[0])
    received = []
    host.bind("b", lambda _, message: received.append(message))
    remote.bind("a", lambda *_: None)
    payload = b"datos de partida privados" * 40
    remote.send("a", "b", payload)
    raw.pump(0)
    raw.pump(0)
    packet = sent[-1]
    assert payload not in packet
    raw.pump(0)
    assert received == [payload]
    raw.send("a", "b", packet)
    raw.send("a", "b", b"sin canal")
    raw.pump(0)
    assert host.rejected == 2
    now[0] = 65.0
    remote.send("a", "b", b"nuevo")
    for _ in range(4):
        raw.pump(0)
    assert received == [payload, b"nuevo"]


def test_udp():
    with UdpLink() as a, UdpLink() as b:
        key = SecureLink.new_key()
        host = SecureLink(a, {b.address: key}, server=True)
        client = SecureLink(b, {a.address: key}, server=False)
        messages = []
        host.bind(a.address, lambda source, message: host.send(a.address, source, message))
        client.bind(b.address, lambda source, message: messages.append(message))
        payload = b"X" * 1200
        client.send(b.address, a.address, payload)
        deadline = time.monotonic() + 3
        while not messages and time.monotonic() < deadline:
            host.pump()
            client.pump()
            time.sleep(0.001)
        assert messages == [payload]


def test_reused_buffer(tmp_path):
    def zones():
        data = bytearray(b"ab")
        yield data
        data.append(3)
        yield data

    path = tmp_path / "zones"
    assert write_scene(path, zones()) == 2
    received = []
    with SceneStream(path) as reader:
        reader.advance(256, lambda _, data: received.append(data))
    assert received == [b"ab", b"ab\x03"]


def test_editor_roundtrip(tmp_path):
    with pytest.raises(ValueError):
        LevelEditor(tmp_path / "save.GLB")
    editor = LevelEditor(tmp_path / "save.json")
    before = editor.document
    value = (12345.6789, -12.3456789, 0)
    before.objects["Base"] = replace(before.objects["Base"], center=value)
    editor.refresh_controls()
    editor.execute("place")
    assert before.objects["Base"].center == value
    with pytest.raises(ValueError):
        replace(before.objects["Base"], center=(10**400, 0, 0))
    editor.path.write_text('{"version":1,"objects":[],"nodes":[]}', encoding="utf8")
    with pytest.raises(ValueError):
        editor.execute("open")
    assert editor.document is before


def test_shared_clock():
    raw = LocalLink(latency_ticks=2)
    key = SecureLink.new_key()
    host = SecureLink(raw, {"a": key}, server=True)
    remote = SecureLink(raw, {"b": key}, server=False)
    received = []
    host.bind("b", lambda *_: received.append(raw.current_tick))
    remote.bind("a", lambda *_: None)
    remote.send("a", "b", b"X", tick=50)
    for tick in range(50, 57):
        host.pump(tick)
        remote.pump(tick)
    assert received == [56]
