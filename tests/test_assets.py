"""Tests del sistema de assets (docs/design/assets-v1.md v1.1).

Muchos son regresiones de hallazgos del panel de diseño o de bugs que el
propio smoke destapó: cada uno documenta la alternativa que no funcionaba.
"""

import json
import logging
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from engine.assets import (
    AssetDatabase,
    AssetError,
    AssetServer,
    AssetState,
    DependencyCycle,
    MeshAsset,
    content_hash,
    import_glb,
    parse_glb,
    read_mesh,
    write_mesh,
)
from engine.assets.server import _WATCH_KEY

# --------------------------------------------------------------- utilidades


def make_glb(
    n_quads: int = 2,
    *,
    interleaved: bool = False,
    no_normals: bool = False,
    uv: str | None = None,
) -> bytes:
    """Genera un .glb 2.0 válido. ``interleaved`` produce byteStride > elemento,
    el caso que rompe las vistas sin copia.

    ``uv`` añade TEXCOORD_0: ``"f32"`` en coma flotante, ``"u8"``/``"u16"`` en
    entero normalizado — que la spec admite y que sin dividir da coordenadas de
    hasta 65.535 en vez de 0..1.
    """
    positions, normals, uvs, indices = [], [], [], []
    for i in range(n_quads):
        base = len(positions)
        x = i * 2.0
        positions += [(x, 0.0, 0.0), (x + 1, 0.0, 0.0), (x + 1, 1.0, 0.0), (x, 1.0, 0.0)]
        normals += [(0.0, 0.0, 1.0)] * 4
        uvs += [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]
        indices += [base, base + 1, base + 2, base, base + 2, base + 3]

    pos = np.array(positions, dtype=np.float32)
    nrm = np.array(normals, dtype=np.float32)
    idx = np.array(indices, dtype=np.uint16)

    if interleaved:
        entrelazado = np.empty((len(pos), 6), dtype=np.float32)
        entrelazado[:, :3] = pos
        entrelazado[:, 3:] = nrm
        blob = entrelazado.tobytes() + idx.tobytes()
        views = [
            {"buffer": 0, "byteOffset": 0, "byteLength": entrelazado.nbytes, "byteStride": 24},
            {"buffer": 0, "byteOffset": entrelazado.nbytes, "byteLength": idx.nbytes},
        ]
        accessors = [
            {
                "bufferView": 0,
                "byteOffset": 0,
                "componentType": 5126,
                "count": len(pos),
                "type": "VEC3",
            },
            {
                "bufferView": 0,
                "byteOffset": 12,
                "componentType": 5126,
                "count": len(nrm),
                "type": "VEC3",
            },
            {"bufferView": 1, "componentType": 5123, "count": len(idx), "type": "SCALAR"},
        ]
    else:
        blob = pos.tobytes() + nrm.tobytes() + idx.tobytes()
        views = [
            {"buffer": 0, "byteOffset": 0, "byteLength": pos.nbytes},
            {"buffer": 0, "byteOffset": pos.nbytes, "byteLength": nrm.nbytes},
            {"buffer": 0, "byteOffset": pos.nbytes + nrm.nbytes, "byteLength": idx.nbytes},
        ]
        accessors = [
            {"bufferView": 0, "componentType": 5126, "count": len(pos), "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": len(nrm), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": len(idx), "type": "SCALAR"},
        ]

    attributes = {"POSITION": 0} if no_normals else {"POSITION": 0, "NORMAL": 1}
    if uv is not None:
        crudo = np.array(uvs, dtype=np.float32)
        tipo, datos = {
            "f32": (5126, crudo),
            "u8": (5121, (crudo * 255).astype(np.uint8)),
            "u16": (5123, (crudo * 65535).astype(np.uint16)),
        }[uv]
        attributes["TEXCOORD_0"] = len(accessors)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": datos.nbytes})
        accessors.append(
            {
                "bufferView": len(views) - 1,
                "componentType": tipo,
                "count": len(datos),
                "type": "VEC2",
                "normalized": tipo != 5126,
            }
        )
        blob += datos.tobytes()

    blob += b"\x00" * (-len(blob) % 4)
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": views,
        "accessors": accessors,
        "meshes": [{"primitives": [{"attributes": attributes, "indices": 2}]}],
    }
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(js), b"JSON")
        + js
        + struct.pack("<I4s", len(blob), b"BIN\x00")
        + blob
    )


@pytest.fixture
def proyecto():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        (root / "assets").mkdir()
        yield root


# ------------------------------------------------------------------- glTF


class TestGltf:
    def test_parseo_y_geometria(self) -> None:
        mesh = import_glb(make_glb(3))
        assert len(mesh.vertices) == 12
        assert mesh.triangle_count == 6
        assert mesh.vertices.dtype == np.float32
        assert mesh.vertices.flags["C_CONTIGUOUS"], "la RHI exige contigüidad"

    def test_accessor_entrelazado(self) -> None:
        """byteStride > elemento: una vista con salto rompe la frontera de la
        RHI (``memoryview.cast`` lanza y ``nbytes`` miente), así que el
        importador debe compactar. Como corre en importación, la copia es
        gratis en términos de presupuesto."""
        mesh = import_glb(make_glb(3, interleaved=True))
        assert len(mesh.vertices) == 12
        assert mesh.vertices.flags["C_CONTIGUOUS"]
        memoryview(mesh.vertices).cast("B")  # no debe lanzar
        assert float(mesh.vertices[1, 0]) == 1.0
        assert float(mesh.vertices[0, 5]) == 1.0  # normal z

    def test_sin_normales_genera_por_defecto(self) -> None:
        mesh = import_glb(make_glb(1, no_normals=True))
        assert np.allclose(mesh.vertices[:, 4], 1.0)

    def test_texcoord_en_coma_flotante(self) -> None:
        """El atributo que ``read_accessor`` sabía leer desde 5a y que nadie
        pedía. Sin él no hay materiales: la malla llega sin coordenadas."""
        mesh = import_glb(make_glb(1, uv="f32"))
        assert mesh.vertices.shape[1] == 8
        assert np.allclose(mesh.vertices[:, 6:8], [(0, 1), (1, 1), (1, 0), (0, 0)])

    @pytest.mark.parametrize("tipo", ["u8", "u16"])
    def test_texcoord_en_entero_normalizado_se_divide(self, tipo: str) -> None:
        """La trampa con nombre: glTF admite TEXCOORD_0 en entero normalizado.

        Leerlo sin dividir da coordenadas de hasta 65.535 en vez de 0..1, y eso
        **no lanza nada**: con REPEAT sale una textura repetida miles de veces
        —indistinguible de ruido— y con CLAMP la malla entera del color del
        último téxel.
        """
        mesh = import_glb(make_glb(1, uv=tipo))
        assert mesh.vertices[:, 6:8].max() <= 1.0
        assert np.allclose(mesh.vertices[:, 6:8], [(0, 1), (1, 1), (1, 0), (0, 0)], atol=0.005)

    def test_sin_texcoord_las_uv_son_cero(self) -> None:
        mesh = import_glb(make_glb(1))
        assert np.array_equal(mesh.vertices[:, 6:8], np.zeros((4, 2), np.float32))

    def test_submallas_por_primitiva(self) -> None:
        mesh = import_glb(make_glb(2))
        assert len(mesh.submeshes) == 1
        # La submalla es un TRIPLE desde la Fase 21: el tercer campo es el
        # material, y -1 dice «esta primitiva no declara ninguno».
        assert mesh.submeshes[0] == (0, 12, -1)

    def test_fichero_invalido(self) -> None:
        with pytest.raises(AssetError, match=r"no es un \.glb"):
            parse_glb(b"esto no es un glb en absoluto")
        with pytest.raises(AssetError, match=r"truncado|cabecera"):
            parse_glb(b"glTF")


# ----------------------------------------------------------- formato crudo


class TestFormatoCocinado:
    def test_ida_y_vuelta(self, proyecto: Path) -> None:
        original = import_glb(make_glb(4))
        destino = proyecto / "malla.mmesh"
        write_mesh(destino, original)
        leida = read_mesh(destino, mmap=False)
        assert np.array_equal(leida.vertices, original.vertices)
        assert np.array_equal(leida.indices, original.indices)
        assert leida.submeshes == original.submeshes

    def test_memmap_da_arrays_contiguos(self, proyecto: Path) -> None:
        """El contrato que hace posible subir a GPU sin copia extra."""
        destino = proyecto / "malla.mmesh"
        write_mesh(destino, import_glb(make_glb(8)))
        leida = read_mesh(destino, mmap=True)
        assert leida.vertices.flags["C_CONTIGUOUS"]
        assert leida.vertices.dtype == np.float32
        assert leida.indices.dtype == np.uint32
        memoryview(leida.vertices)
        del leida  # libera el mapeo: en Windows bloquea el borrado

    def test_rechaza_cabecera_ajena(self, proyecto: Path) -> None:
        destino = proyecto / "falso.mmesh"
        destino.write_bytes(b"OTRACOSA" + b"\x00" * 64)
        with pytest.raises(AssetError, match=r"no es un \.mmesh"):
            read_mesh(destino, mmap=False)

    def test_rechaza_truncado(self, proyecto: Path) -> None:
        destino = proyecto / "corto.mmesh"
        write_mesh(destino, import_glb(make_glb(2)))
        datos = destino.read_bytes()
        destino.write_bytes(datos[: len(datos) // 2])
        with pytest.raises(AssetError, match="truncado"):
            read_mesh(destino, mmap=True)

    def test_vertices_con_forma_incorrecta(self, proyecto: Path) -> None:
        malo = MeshAsset(
            vertices=np.zeros((4, 3), dtype=np.float32),
            indices=np.zeros(6, dtype=np.uint32),
        )
        with pytest.raises(AssetError, match="se esperaba"):
            write_mesh(proyecto / "malo.mmesh", malo)


# ------------------------------------------------------------ base de datos


class TestDatabase:
    def test_uuid_estable_al_mover(self, proyecto: Path) -> None:
        """El .meta viaja con el asset: mover no rompe referencias."""
        origen = proyecto / "assets" / "a.glb"
        origen.write_bytes(make_glb(1))
        db = AssetDatabase(proyecto)
        uuid_original = db.register(origen, "mesh").asset_id

        (proyecto / "otro").mkdir()
        destino = proyecto / "otro" / "renombrado.glb"
        origen.rename(destino)
        (proyecto / "assets" / "a.glb.meta").rename(proyecto / "otro" / "renombrado.glb.meta")

        db2 = AssetDatabase(proyecto)
        assert db2.register(destino, "mesh").asset_id == uuid_original

    def test_invalidacion_por_hash_no_por_mtime(self, proyecto: Path) -> None:
        """El mtime PIERDE cambios (medido: 159 de 200 escrituras consecutivas
        comparten st_mtime_ns). El hash es la verdad."""
        ruta = proyecto / "assets" / "a.glb"
        ruta.write_bytes(make_glb(1))
        db = AssetDatabase(proyecto)
        record = db.register(ruta, "mesh")
        cocinado = proyecto / "c.mmesh"
        write_mesh(cocinado, import_glb(ruta.read_bytes()))
        db.mark_cooked(record, cocinado)
        assert not db.needs_cook(record)

        ruta.write_bytes(make_glb(5))
        import os

        os.utime(ruta, ns=(record.mtime_ns, record.mtime_ns))  # mtime idéntico
        assert db.needs_cook(record), "el contenido cambió aunque el mtime no"

    def test_grafo_inverso_y_transitivo(self, proyecto: Path) -> None:
        db = AssetDatabase(proyecto)
        ids = []
        for nombre in ("a", "b", "c"):
            ruta = proyecto / "assets" / f"{nombre}.glb"
            ruta.write_bytes(make_glb(1))
            ids.append(db.register(ruta, "mesh").asset_id)
        db.set_dependencies(ids[1], (ids[0],))  # b depende de a
        db.set_dependencies(ids[2], (ids[1],))  # c depende de b
        assert db.dependents_of(ids[0]) == frozenset({ids[1], ids[2]})

    def test_ciclo_es_error(self, proyecto: Path) -> None:
        db = AssetDatabase(proyecto)
        ids = []
        for nombre in ("a", "b"):
            ruta = proyecto / "assets" / f"{nombre}.glb"
            ruta.write_bytes(make_glb(1))
            ids.append(db.register(ruta, "mesh").asset_id)
        db.set_dependencies(ids[1], (ids[0],))
        with pytest.raises(DependencyCycle):
            db.set_dependencies(ids[0], (ids[1],))

    def test_persistencia(self, proyecto: Path) -> None:
        ruta = proyecto / "assets" / "a.glb"
        ruta.write_bytes(make_glb(1))
        db = AssetDatabase(proyecto)
        asset_id = db.register(ruta, "mesh").asset_id
        db.save()
        otra = AssetDatabase(proyecto)
        assert otra.load() == 1
        assert asset_id in otra

    def test_hash_de_contenido(self, proyecto: Path) -> None:
        ruta = proyecto / "x.bin"
        ruta.write_bytes(b"hola")
        primero = content_hash(ruta)
        ruta.write_bytes(b"hola")
        assert content_hash(ruta) == primero
        ruta.write_bytes(b"adios")
        assert content_hash(ruta) != primero


# ------------------------------------------------------- servidor e IOThread


class TestAssetServer:
    def test_carga_completa(self, proyecto: Path) -> None:
        (proyecto / "assets" / "m.glb").write_bytes(make_glb(3))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            assert handle.state is AssetState.LOADING, "load() no debe bloquear"
            assert server.wait_until_ready(handle), handle.error
            malla, version = handle.snapshot()
            assert version == 1
            assert malla.triangle_count == 6
            assert (proyecto / ".motor" / "cooked").is_dir()
        finally:
            server.stop()

    def test_fichero_corrupto_no_cuelga_a_los_sanos(self, proyecto: Path) -> None:
        """El TaskGroup con semántica de hermanos colgaba 5 de 5 handles,
        incluidas las cargas sanas (reproducido por el panel)."""
        (proyecto / "assets" / "bueno.glb").write_bytes(make_glb(2))
        (proyecto / "assets" / "roto.glb").write_bytes(b"basura")
        server = AssetServer(proyecto)
        server.start()
        try:
            bueno = server.load("assets/bueno.glb")
            roto = server.load("assets/roto.glb")
            for _ in range(200):
                server.poll(budget_ms=10.0)
                if bueno.state is not AssetState.LOADING and roto.state is not AssetState.LOADING:
                    break
                time.sleep(0.005)
            assert bueno.state is AssetState.READY
            assert roto.state is AssetState.FAILED
            assert "glb" in roto.error
        finally:
            server.stop()

    @pytest.mark.parametrize("primero_sano", [True, False])
    def test_t27_un_diagnostico_lento_no_retiene_la_malla_sana(
        self, proyecto: Path, monkeypatch, primero_sano
    ) -> None:
        from engine.assets import iothread
        from engine.assets import server as carga

        (proyecto / "assets" / "bueno.glb").write_bytes(make_glb(2))
        (proyecto / "assets" / "roto.glb").write_bytes(b"basura")
        escribiendo = threading.Event()
        leida = threading.Event()
        liberar = threading.Event()
        trazas = []

        class RegistroLento(logging.Handler):
            def emit(self, record):
                trazas.append(record.exc_info)
                escribiendo.set()
                liberar.wait(5)

        logger = logging.Logger("prueba", logging.ERROR)
        logger.addHandler(RegistroLento())
        monkeypatch.setattr(iothread, "_log", logger)
        leer = carga.read_mesh

        def esperar_diagnostico(*args, **kwargs):
            malla = leer(*args, **kwargs)
            assert escribiendo.wait(3)
            leida.set()
            return malla

        monkeypatch.setattr(carga, "read_mesh", esperar_diagnostico)
        server = AssetServer(proyecto)
        server.start()
        try:
            orden = ("bueno", "roto") if primero_sano else ("roto", "bueno")
            handles = {k: server.load(f"assets/{k}.glb") for k in orden}
            server.poll(budget_ms=10)
            assert escribiendo.wait(3) and leida.wait(3)
            bueno, roto = handles["bueno"], handles["roto"]
            for _ in range(200):
                server.poll(budget_ms=10)
                if bueno.ready and roto.state is AssetState.FAILED:
                    break
                time.sleep(0.005)
            assert bueno.ready and bueno.snapshot()[0].triangle_count == 4
            assert roto.state is AssetState.FAILED and "glb" in roto.error
            assert server.stats().diagnostics_dropped == 0
            assert len(trazas) == 1
            assert trazas[0][0] is AssetError and trazas[0][2] is not None
        finally:
            liberar.set()
            server.stop()

    def test_t32_reintentar_el_mismo_handle_tras_cerrar_sin_poll(self, proyecto):
        (proyecto / "assets/m.glb").write_bytes(make_glb(2))
        servidor = AssetServer(proyecto)
        servidor.start()
        try:
            h = servidor.load("assets/m.glb")
        finally:
            servidor.stop()
        assert h.state is AssetState.CANCELLED and not servidor._pending
        servidor.start()
        try:
            assert h is servidor.load("assets/m.glb")
            assert servidor.wait_until_ready(h)
            assert h.version == 1 and h.snapshot()[0].triangle_count == 4
        finally:
            servidor.stop()

    def test_t32_reanudar_vigilancia_sin_exigir_otro_guardado(self, proyecto):
        archivo = proyecto / "assets/m.glb"
        archivo.write_bytes(make_glb(1))
        servidor = AssetServer(proyecto)
        servidor.start()
        try:
            h = servidor.load("assets/m.glb")
            assert servidor.wait_until_ready(h)
            servidor.watch(h)
            archivo.write_bytes(make_glb(2))
            cambio = content_hash(archivo)
            for _ in range(2):
                servidor._on_watch_result(h.asset_id, cambio)
            assert servidor.stats().reloads == 1
        finally:
            servidor.stop()
        assert h.state is AssetState.CANCELLED and h.version == 1
        servidor.start()
        try:
            for _ in range(200):
                servidor.poll()
                if h.version == 2:
                    break
                time.sleep(0.005)
            assert h.ready and h.version == 2
            assert h.snapshot()[0].triangle_count == 4 and servidor.stats().reloads == 2
        finally:
            servidor.stop()

    def test_t32_al_cerrar_publica_lo_terminado_y_no_recarga(self, proyecto):
        from engine.assets.iothread import Result

        (proyecto / "assets/m.glb").write_bytes(make_glb(2))
        servidor = AssetServer(proyecto)
        servidor.start()
        try:
            h = servidor.load("assets/m.glb")
            servidor._io.pump()
            for _ in range(200):
                if servidor._io.stats().completed:
                    break
                time.sleep(0.005)
            assert servidor._io.stats().completed == 1
            servidor.watch(h)
            servidor._watch_seen[h.asset_id] = ("nuevo", 1)
            servidor._watch_scan_inflight = True
            servidor._io._results.put(Result(_WATCH_KEY, ([(h.asset_id, (1, 1), "nuevo")], [])))
        finally:
            servidor.stop()
        assert h.ready and h.version == 1
        assert not servidor._watch_scan_inflight and not servidor._pending
        assert servidor.stats().reloads == servidor.stats().rejected == 0

    @pytest.mark.parametrize("aceptada", [False, True])
    def test_t32_recarga_independiente_del_registro_compartido(
        self, proyecto, monkeypatch, aceptada
    ):
        from engine.assets import iothread, server

        retenido, liberar, agotado = threading.Event(), threading.Event(), threading.Event()

        class Lento(logging.Handler):
            def emit(self, record):
                if record.levelno >= logging.ERROR:
                    retenido.set()
                    if not liberar.wait(4):
                        agotado.set()

        comun = logging.Logger("prueba", logging.INFO)
        comun.addHandler(Lento())
        monkeypatch.setattr(iothread, "_log", comun)
        monkeypatch.setattr(server, "_log", comun, raising=False)
        (proyecto / "assets/m.glb").write_bytes(make_glb(2))
        servidor = AssetServer(proyecto, max_queue=1)
        servidor.start()
        try:
            h = servidor.load("assets/m.glb")
            assert servidor.wait_until_ready(h)
            servidor.watch(h)
            assert servidor._io.submit("mal", lambda: 1 / 0)
            servidor._io.pump()
            assert retenido.wait(2)
            if not aceptada:
                assert servidor._io.submit("ocupada", lambda: 1)
                monkeypatch.setattr(iothread.IOThread, "pump", lambda self: None)
            servidor._watch_seen[h.asset_id] = ("nuevo", 1)
            servidor._io._results.put(
                iothread.Result(_WATCH_KEY, ([(h.asset_id, (1, 1), "nuevo")], []))
            )
            servidor.poll(budget_ms=10)
            assert not agotado.is_set()
            assert servidor.stats().reloads == int(aceptada)
            assert servidor.stats().rejected == int(not aceptada)
        finally:
            liberar.set()
            servidor.stop()

    def test_hot_reload_de_asset(self, proyecto: Path) -> None:
        ruta = proyecto / "assets" / "m.glb"
        ruta.write_bytes(make_glb(2))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            assert server.wait_until_ready(handle)
            _, v1 = handle.snapshot()
            server.watch(handle)

            ruta.write_bytes(make_glb(6))
            for _ in range(300):
                server.poll(budget_ms=10.0)
                nueva, v2 = handle.snapshot()
                if v2 > v1:
                    break
                time.sleep(0.005)
            assert v2 > v1, "el vigilante no detectó el cambio"
            assert nueva.triangle_count == 12
            assert server.stats().reloads >= 1
        finally:
            server.stop()

    def test_cola_llena_rechaza_sin_bloquear(self, proyecto: Path) -> None:
        """La invariante «load() no bloquea» manda sobre la contrapresión."""
        for i in range(6):
            (proyecto / "assets" / f"m{i}.glb").write_bytes(make_glb(1))
        server = AssetServer(proyecto, max_queue=2)
        server.start()
        try:
            estados = [server.load(f"assets/m{i}.glb").state for i in range(6)]
            assert AssetState.REJECTED in estados
            assert server.stats().rejected >= 1
        finally:
            server.stop()

    def test_cocinado_se_reutiliza_entre_sesiones(self, proyecto: Path) -> None:
        (proyecto / "assets" / "m.glb").write_bytes(make_glb(3))
        primero = AssetServer(proyecto)
        primero.start()
        try:
            assert primero.wait_until_ready(primero.load("assets/m.glb"))
        finally:
            primero.stop()
        cocinados = list((proyecto / ".motor" / "cooked").glob("*.mmesh"))
        assert len(cocinados) == 1
        marca = cocinados[0].stat().st_mtime_ns

        segundo = AssetServer(proyecto)
        segundo.start()
        try:
            assert segundo.wait_until_ready(segundo.load("assets/m.glb"))
        finally:
            segundo.stop()
        assert cocinados[0].stat().st_mtime_ns == marca, "no debió re-cocinar"


# ------------------------------------------------------- recarga de código

_GAMEPLAY_V1 = """
from engine.ecs import component, f32, system

FACTOR = 1.0

@component
class Pos:
    x: f32

@system(queries=[dict(comps=(Pos,), write=(Pos,))], reads=(Pos,), writes=(Pos,))
def mover(ctx):
    for (p,) in ctx.queries[0]:
        p.x += FACTOR
"""

_GAMEPLAY_V2 = """
from engine.ecs import component, f32, system

FACTOR = 10.0

@component
class Pos:
    x: f32

@system(queries=[dict(comps=(Pos,), write=(Pos,))], reads=(Pos,), writes=(Pos,))
def mover(ctx):
    for (p,) in ctx.queries[0]:
        p.x += FACTOR * 2
"""

_GAMEPLAY_ROTO = """
from engine.ecs import component, f32, system
esto( no es python
"""


@pytest.fixture
def gameplay(proyecto: Path):
    """Módulo de gameplay temporal, importable y recargable."""
    nombre = f"gameplay_test_{int(time.time() * 1e6) % 10**9}"
    ruta = proyecto / f"{nombre}.py"
    ruta.write_text(_GAMEPLAY_V1, encoding="utf-8")
    sys.path.insert(0, str(proyecto))
    modulo = __import__(nombre)
    try:
        yield modulo, ruta
    finally:
        sys.path.remove(str(proyecto))
        sys.modules.pop(nombre, None)


class TestRecargaDeCodigo:
    def _motor(self, modulo):
        from engine.core import EngineConfig, RunMode
        from engine.runtime import Engine

        engine = Engine(EngineConfig(app_name="t", mode=RunMode.DEV), headless=True)
        engine.add_system(modulo.mover)
        engine.start(scene=lambda w: w.spawn_batch(3, modulo.Pos(x=0.0)))
        return engine

    def test_cuerpo_y_constante_a_la_vez(self, gameplay) -> None:
        """El caso exacto que el panel reprodujo: el diseño original daba
        «cuerpo viejo con constante nueva», ni v1 ni v2."""
        modulo, ruta = gameplay
        engine = self._motor(modulo)
        try:
            entidad = int(next(iter(engine.world._tables.values())).entities[0])
            engine.step(1 / 60)
            assert engine.world.get(entidad, modulo.Pos).x == 1.0

            ruta.write_text(_GAMEPLAY_V2, encoding="utf-8")
            informe = engine.reload_gameplay(modulo)
            assert informe.ok, informe.error

            antes = engine.world.get(entidad, modulo.Pos).x
            engine.step(1 / 60)
            delta = engine.world.get(entidad, modulo.Pos).x - antes
            assert delta == 20.0, f"recarga a medias: delta {delta} (mezcla daría 10.0)"
        finally:
            engine.close()

    def test_el_estado_del_mundo_sobrevive(self, gameplay) -> None:
        modulo, ruta = gameplay
        engine = self._motor(modulo)
        try:
            for _ in range(5):
                engine.step(1 / 60)
            antes = {
                int(e): float(engine.world.get(int(e), modulo.Pos).x)
                for t in engine.world._tables.values()
                for e in t.entities[: t.count]
            }
            ruta.write_text(_GAMEPLAY_V2, encoding="utf-8")
            assert engine.reload_gameplay(modulo).ok
            despues = {
                int(e): float(engine.world.get(int(e), modulo.Pos).x)
                for t in engine.world._tables.values()
                for e in t.entities[: t.count]
            }
            assert antes == despues, "el estado debe ser idéntico entidad a entidad"
        finally:
            engine.close()

    def test_modulo_roto_se_revierte(self, gameplay) -> None:
        """Un typo no puede matar el juego."""
        modulo, ruta = gameplay
        engine = self._motor(modulo)
        try:
            engine.step(1 / 60)
            ruta.write_text(_GAMEPLAY_ROTO, encoding="utf-8")
            informe = engine.reload_gameplay(modulo)
            assert not informe.ok
            assert informe.rolled_back
            entidad = int(next(iter(engine.world._tables.values())).entities[0])
            antes = engine.world.get(entidad, modulo.Pos).x
            engine.step(1 / 60)  # el motor sigue vivo con la versión buena
            assert engine.world.get(entidad, modulo.Pos).x - antes == 1.0
        finally:
            engine.close()

    def test_cuarentena_revierte_un_sistema_que_revienta(self, gameplay) -> None:
        """Un `build()` correcto no garantiza que el CUERPO no reviente. La
        cuarentena retiene el schedule anterior unos frames por si acaso."""
        modulo, ruta = gameplay
        engine = self._motor(modulo)
        try:
            engine.step(1 / 60)
            ruta.write_text(
                _GAMEPLAY_V1.replace(
                    "p.x += FACTOR", "raise ZeroDivisionError('revienta en runtime')"
                ),
                encoding="utf-8",
            )
            informe = engine.reload_gameplay(modulo)
            assert informe.ok, "build() no puede detectar un fallo de runtime"

            entidad = int(next(iter(engine.world._tables.values())).entities[0])
            antes = engine.world.get(entidad, modulo.Pos).x
            engine.step(1 / 60)  # revienta y la cuarentena revierte
            engine.step(1 / 60)  # y el motor sigue vivo con la versión buena
            assert engine.world.get(entidad, modulo.Pos).x - antes == 1.0
        finally:
            engine.close()

    def test_rechaza_sistemas_no_recargables(self, gameplay) -> None:
        """Un método ligado se re-resolvería al objeto equivocado en silencio."""
        from engine.assets import ReloadError
        from engine.core import EngineConfig, RunMode
        from engine.ecs import system
        from engine.runtime import Engine

        modulo, _ = gameplay

        class Feature:
            @system(reads=(modulo.Pos,))
            def tick(self, ctx) -> None: ...

        engine = Engine(EngineConfig(app_name="t", mode=RunMode.DEV), headless=True)
        engine.add_system(modulo.mover)
        engine.add_system(Feature().tick)
        engine.start(scene=lambda w: w.spawn_batch(2, modulo.Pos(x=0.0)))
        try:
            with pytest.raises(ReloadError, match="no recargables"):
                engine.reload_gameplay(modulo)
        finally:
            engine.close()

    def test_recarga_prohibida_en_modo_perf(self, gameplay) -> None:
        from engine.assets import ReloadError
        from engine.core import EngineConfig, RunMode
        from engine.runtime import Engine

        modulo, _ = gameplay
        engine = Engine(EngineConfig(app_name="t", mode=RunMode.PERF), headless=True)
        engine.add_system(modulo.mover)
        engine.start(scene=lambda w: w.spawn_batch(2, modulo.Pos(x=0.0)))
        try:
            with pytest.raises(ReloadError, match="DEV"):
                engine.reload_gameplay(modulo)
        finally:
            engine.close()


class TestDeudaCocinadoYVigilante:
    """Regresiones de los tres hallazgos bloqueantes del panel de Fase 5b."""

    def test_subir_la_version_del_cocinador_no_envenena_la_cache(
        self, tmp_path, monkeypatch
    ) -> None:
        """El fallo: la clave del cocinado llevaba solo el hash del FUENTE.

        Al subir ``MESH_VERSION`` el `.glb` no cambia, así que no se re-cocina
        y ``read_mesh`` rechaza el fichero viejo. El panel midió 3 de 3
        arranques en FAILED, permanente: ni la poda lo borraba (seguía
        referenciado) ni servía borrar la base de datos.
        """
        from engine.assets import formats
        from engine.assets import server as srv

        (tmp_path / "assets").mkdir()
        (tmp_path / "assets" / "m.glb").write_bytes(make_glb(3))

        primero = AssetServer(tmp_path)
        primero.start()
        try:
            primero.wait_until_ready(primero.load("assets/m.glb"))
        finally:
            primero.stop()

        monkeypatch.setattr(formats, "MESH_VERSION", formats.MESH_VERSION + 1)
        monkeypatch.setattr(srv, "MESH_VERSION", srv.MESH_VERSION + 1)

        for intento in range(3):  # el panel reprodujo el fallo 3/3
            segundo = AssetServer(tmp_path)
            segundo.start()
            try:
                handle = segundo.load("assets/m.glb")
                segundo.wait_until_ready(handle)
                assert handle.state is AssetState.READY, (
                    f"arranque {intento + 1} tras subir la versión del cocinador: "
                    f"{handle.state.name}"
                )
            finally:
                segundo.stop()

    def test_cocinado_mas_ancho_se_rechaza_en_vez_de_leerse_mal(self, tmp_path) -> None:
        """El fallo silencioso: la comprobación de truncamiento solo detecta el
        fichero CORTO. Un cocinado más ancho leído con el layout viejo devolvía
        vértices e índices incorrectos con un ``triangle_count`` plausible, sin
        excepción y sin aviso, en los cuatro tamaños que probó el panel."""
        from engine.assets import formats

        destino = tmp_path / "ancho.mmesh"
        ancho, n_v = formats.VERTEX_FLOATS + 2, 64
        vertices = np.arange(n_v * ancho, dtype=np.float32).reshape(n_v, ancho)
        indices = np.arange(96, dtype=np.uint32)
        with destino.open("wb") as out:
            out.write(
                formats._MESH_HEADER.pack(
                    formats._MESH_MAGIC, formats.MESH_VERSION, ancho, n_v, len(indices), 0
                )
            )
            out.write(vertices.tobytes())
            out.write(indices.tobytes())

        with pytest.raises(AssetError, match="floats por vértice"):
            read_mesh(destino)

    def test_la_poda_borra_cocinados_de_cualquier_sufijo(self, tmp_path) -> None:
        """``glob("*.mmesh")`` no podaba el cocinado de ningún otro tipo de
        asset: el panel llevó `.motor/cooked` a 134 MB con cinco ediciones de
        una sola textura."""
        from engine.assets.server import COOKED_DIR

        cooked = tmp_path / COOKED_DIR
        cooked.mkdir(parents=True)
        huerfanos = [cooked / "viejo.mtex", cooked / "otro.mmesh", cooked / "a medias.tmp"]
        for p in huerfanos:
            p.write_bytes(b"basura")

        server = AssetServer(tmp_path)
        server.start()
        try:
            assert not [p for p in huerfanos if p.exists()], "quedaron cocinados sin referencia"
        finally:
            server.stop()

    def test_un_submit_rechazado_no_mata_el_vigilante(self, tmp_path) -> None:
        """El fallo que la revisión adversarial marcó ALTA.

        ``_check_changes`` ponía la bandera de «barrido en vuelo» y luego
        ignoraba el booleano de ``submit``. Con la cola llena el trabajo no se
        encolaba, pero la bandera solo se limpia al recibir el resultado — que
        ya nunca llegaba. Un rechazo transitorio de un tick dejaba el hot
        reload muerto para el resto del proceso, sin excepción y sin log.
        """
        from engine.assets import server as srv
        from engine.assets.iothread import IOThread

        class _RechazaBarridos(IOThread):
            """Simula la cola llena justo cuando el vigilante quiere barrer."""

            def submit(self, key, work, *, priority=100):
                if key == srv._WATCH_KEY and self.rechazar:
                    self.rechazos += 1
                    return False
                return super().submit(key, work, priority=priority)

        (tmp_path / "assets").mkdir()
        fuente = tmp_path / "assets" / "m.glb"
        fuente.write_bytes(make_glb(2))

        server = AssetServer(tmp_path)
        io = _RechazaBarridos()
        io.rechazar = True
        io.rechazos = 0
        server._io = io
        server.start()
        try:
            handle = server.load("assets/m.glb")
            server.wait_until_ready(handle)
            server.watch(handle)

            for _ in range(srv.WATCH_SCAN_PERIOD_POLLS * 2 + 2):
                server.poll(budget_ms=1.0)
            assert io.rechazos, "el escenario exige que al menos un barrido se rechace"
            assert not server._watch_scan_inflight, "la bandera quedó atascada"

            # Y el vigilante sigue vivo: sin rechazos, la recarga llega.
            io.rechazar = False
            version = handle.version
            fuente.write_bytes(make_glb(6))
            for _ in range(600):
                server.poll(budget_ms=5.0)
                if handle.version > version:
                    break
                time.sleep(0.002)
            assert handle.version > version, "el hot reload quedó muerto tras el rechazo"
        finally:
            server.stop()

    def test_un_fichero_bloqueado_no_ciega_al_resto(self, tmp_path, monkeypatch) -> None:
        """El hash estaba FUERA del try, así que un PermissionError en un solo
        asset —el lock que muchos exportadores ponen mientras escriben— abortaba
        el barrido entero y ningún otro asset se comprobaba."""
        from engine.assets import server as srv

        (tmp_path / "assets").mkdir()
        sano = tmp_path / "assets" / "sano.glb"
        bloqueado = tmp_path / "assets" / "bloqueado.glb"
        sano.write_bytes(make_glb(2))
        bloqueado.write_bytes(make_glb(2))

        real_hash = srv.content_hash

        def hash_con_lock(path):
            if Path(path).name == "bloqueado.glb":
                raise PermissionError(32, "el proceso no puede acceder al fichero")
            return real_hash(path)

        monkeypatch.setattr(srv, "content_hash", hash_con_lock)

        server = AssetServer(tmp_path)
        server.start()
        try:
            h_sano = server.load("assets/sano.glb")
            h_malo = server.load("assets/bloqueado.glb")
            server.wait_until_ready(h_sano)
            server.wait_until_ready(h_malo)
            server.watch(h_sano)
            server.watch(h_malo)

            version = h_sano.version
            sano.write_bytes(make_glb(7))
            for _ in range(600):
                server.poll(budget_ms=5.0)
                if h_sano.version > version:
                    break
                time.sleep(0.002)
            assert h_sano.version > version, (
                "el asset sano no se recargó: el bloqueo del otro cegó el barrido"
            )
        finally:
            server.stop()

    def test_un_resultado_obsoleto_no_publica_dato_viejo_con_version_nueva(self, tmp_path) -> None:
        """Dos guardados encadenados lanzan dos cocinados a la vez; el IOThread
        usa varios workers y el handle publicaba en orden de TERMINACIÓN, así
        que el trabajo lento de la versión anterior ganaba la versión más alta
        con el dato viejo. El consumidor compara ``version`` para decidir si
        re-subir, así que no tenía forma de distinguirlo."""
        (tmp_path / "assets").mkdir()
        (tmp_path / "assets" / "m.glb").write_bytes(make_glb(2))

        server = AssetServer(tmp_path)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            server.wait_until_ready(handle)
            record = server._db.get(handle.asset_id)
            version_buena = handle.version
            malla_buena = handle.get()

            # Inyecta un resultado con una secuencia YA publicada: es
            # exactamente lo que produce el cocinado lento de la versión
            # anterior al terminar tarde.
            from engine.assets.iothread import Result
            from engine.assets.server import _clave, _Cooked

            # La clave del COCINADO, no la del asset: desde el subsistema 23a un
            # mismo fuente produce varios cocinados y las secuencias van por
            # cada uno. Con la clave del asset, este resultado no lo recogería
            # ningún handle y el test pasaría sin ejercitar la guarda.
            clave = _clave(handle.asset_id, "mesh")
            obsoleto = _Cooked(
                asset=import_glb(make_glb(9)),  # dato distinto y reconocible
                cooked_rel=record.cooked,
                content_hash="obsoleto",
                seq=server._published_seq[clave],
            )
            server._io._results.put(Result(key=clave, value=obsoleto, error="", cancelled=False))
            server.poll(budget_ms=100.0)

            assert handle.version == version_buena, "una versión nueva con dato obsoleto"
            assert handle.get() is malla_buena
            assert record.content_hash != "obsoleto", "el record se contaminó"
        finally:
            server.stop()

    def test_el_cocinado_obsoleto_se_acaba_borrando(self, tmp_path) -> None:
        """La poda solo corría en ``start()``, así que cada guardado en caliente
        dejaba un cocinado más sin techo: medido, 4,8 MB por guardado y 43,6 MB
        tras ocho ediciones de un solo asset.

        El borrado es **diferido al barrido**, no inmediato al publicar. La
        revisión adversarial de 5c demostró por qué: con un consumidor real
        sujetando el asset publicado —una `MaterialTable`, o cualquiera que
        guarde lo que le dio `snapshot()`— el `unlink` inmediato falla en
        Windows 5 de 5 veces, y como se tragaba el `OSError` la basura se
        quedaba para siempre. Lo que se exige aquí es la propiedad que importa:
        que **acabe** borrándose dentro de la sesión, sin esperar al reinicio.
        """
        from engine.assets.server import COOKED_DIR

        (tmp_path / "assets").mkdir()
        fuente = tmp_path / "assets" / "m.glb"
        fuente.write_bytes(make_glb(2))
        cooked = tmp_path / COOKED_DIR

        server = AssetServer(tmp_path)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            server.wait_until_ready(handle)
            server.watch(handle)
            tras_carga = len(list(cooked.iterdir()))

            for n in (4, 6, 8):
                version = handle.version
                fuente.write_bytes(make_glb(n))
                for _ in range(600):
                    server.poll(budget_ms=5.0)
                    if handle.version > version:
                        break
                    time.sleep(0.002)
                assert handle.version > version, f"no recargó con {n} quads"

            # El barrido corre cada WATCH_SCAN_PERIOD_POLLS sondeos y es quien
            # reintenta los borrados: se bombea hasta que converge.
            for _ in range(600):
                vivos = len(list(cooked.iterdir()))
                if vivos <= tras_carga:
                    break
                server.poll(budget_ms=5.0)
                time.sleep(0.002)
            assert vivos <= tras_carga, (
                f"{vivos} cocinados tras 3 recargas (había {tras_carga}): crece sin techo"
            )
        finally:
            server.stop()

    def test_el_hilo_del_frame_no_hace_syscalls_de_fichero(self, tmp_path, monkeypatch) -> None:
        """El invariante que sustituye a cualquier medición de tiempo.

        ``os.stat`` cuesta 53,7 µs de mediana en Windows (p99 90), así que
        barrer los vigilados en el hilo del frame hacía ``poll()`` lineal en el
        número de assets de la escena: con 8 ya se rompía el presupuesto de
        0,5 ms en la mediana. El barrido vive en el IOThread, y esto lo fija.
        """
        import os as _os
        import threading

        from engine.assets import server as srv

        principal = threading.get_ident()
        culpables: list[str] = []
        stat_real = _os.stat

        def stat_espia(path, *a, **kw):
            if threading.get_ident() == principal:
                culpables.append(str(path))
            return stat_real(path, *a, **kw)

        (tmp_path / "assets").mkdir()
        server = AssetServer(tmp_path)
        server.start()
        try:
            for i in range(8):
                (tmp_path / "assets" / f"m{i}.glb").write_bytes(make_glb(2 + i))
                handle = server.load(f"assets/m{i}.glb")
                server.wait_until_ready(handle)
                server.watch(handle)

            monkeypatch.setattr(srv.os, "stat", stat_espia)
            for _ in range(srv.WATCH_SCAN_PERIOD_POLLS * 4):
                server.poll(budget_ms=0.5)
                time.sleep(0.002)

            assert not culpables, f"{len(culpables)} stat() en el hilo del frame: {culpables[:3]}"
        finally:
            server.stop()


# ---------------------------- regresiones de la revisión adversarial de 5c


class TestRegresionesAdversariales5c:
    """Un test por defecto confirmado. Cada uno falla con el código anterior."""

    def test_extensiones_requeridas_no_producen_una_malla_de_ceros(self) -> None:
        """**Defecto 5, alto.** `extensionsRequired` no se miraba en ningún sitio.

        Un `.glb` con `KHR_draco_mesh_compression` —lo que produce
        `gltf-pipeline` por defecto— trae los accessors sin `bufferView` porque
        la geometría vive en el bloque Draco. `read_accessor` caía en su rama de
        «ceros por spec» y el importador publicaba una malla con el número
        correcto de vértices, `triangle_count` plausible y **todo a 0.0**, con el
        handle en READY, sin un solo log, y escribiendo esa malla en la caché.
        """
        crudo = json.loads(_json_de(make_glb(2)))
        crudo["extensionsRequired"] = ["KHR_draco_mesh_compression"]
        with pytest.raises(AssetError, match=r"Draco|extensiones"):
            import_glb(_con_json(make_glb(2), crudo))

    def test_un_accessor_no_puede_leer_del_buffer_view_vecino(self) -> None:
        """**Defecto 7, segunda mitad.** `read_accessor` no respetaba
        `byteLength`: un `count` excesivo leía del bufferView siguiente y
        devolvía geometría de otro atributo **sin error ninguno**."""
        crudo = json.loads(_json_de(make_glb(2)))
        crudo["accessors"][0]["count"] = 64  # el bufferView solo tiene 8 vértices
        with pytest.raises(AssetError, match="bufferView"):
            import_glb(_con_json(make_glb(2), crudo))

    def test_un_glb_entrelazado_al_final_del_binario_carga(self) -> None:
        """**Defecto 7.** `np.frombuffer(count=stride*count)` pedía el relleno
        del último elemento, que no existe.

        Solo se ve cuando el bufferView entrelazado es **el último del binario**:
        con cualquier cosa detrás —los índices, en el generador de estos tests—
        la sobre-lectura cae en bytes que existen y el fallo se esconde. Por eso
        `test_accessor_entrelazado` nunca lo cogió.

        Fallaba con un `ValueError` de numpy que no nombraba ni el atributo ni el
        fichero. Es deuda de 5a, pero **el bump a 8 floats la empeoró**: la cola
        necesaria pasó de 12 a 24 bytes, así que mallas entrelazadas pequeñas que
        cargaban en 5b dejaron de cargar en 5c.
        """
        mesh = import_glb(_glb_entrelazado_al_final())
        assert len(mesh.vertices) == 4
        assert mesh.vertices.shape[1] == 8
        assert float(mesh.vertices[1, 0]) == 1.0
        assert float(mesh.vertices[0, 5]) == 1.0  # la normal z, leída entera

    def test_el_tipo_de_asset_sigue_al_sufijo_y_no_al_persistido(self, proyecto) -> None:
        """**Defecto 6.** `kind` solo se usaba al **construir** el registro, y se
        persiste. Un `.glb` renombrado a `.png` con su `.meta` conservaba
        `kind='mesh'` y `load()` devolvía **READY con un MeshAsset**: quien pidió
        una textura por el sufijo se llevaba una malla, sin un aviso."""
        origen = proyecto / "assets" / "cubo.glb"
        origen.write_bytes(make_glb(1))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/cubo.glb")
            assert server.wait_until_ready(handle)
            asset_id = handle.asset_id
            server.stop()

            # Renombrado a .png, con su .meta: es el mismo asset para la base de
            # datos, pero el sufijo dice ahora que es una textura.
            destino = proyecto / "assets" / "cubo.png"
            origen.rename(destino)
            (proyecto / "assets" / "cubo.glb.meta").rename(proyecto / "assets" / "cubo.png.meta")

            server = AssetServer(proyecto)
            server.start()
            handle = server.load("assets/cubo.png")
            server.wait_until_ready(handle)
            assert server.database.get(asset_id).kind == "texture", (
                "el tipo se quedó en el persistido y se cocinó con el cocinador equivocado"
            )
            # Y como un .glb no es un PNG, el asset falla RUIDOSAMENTE en vez de
            # entregar una malla a quien pidió una textura.
            assert handle.state is AssetState.FAILED
        finally:
            server.stop()

    def test_un_compress_no_reconocido_no_se_ignora(self, proyecto) -> None:
        """**Defecto 12.** `== "bc1"` convertía cualquier otro valor en «no
        comprimir»: un typo dejaba la compresión apagada con 8× más téxeles y el
        único síntoma era la memoria."""
        fuente = proyecto / "assets" / "t.tga"
        fuente.write_bytes(_tga_liso(8, (10, 20, 30)))
        (proyecto / "assets" / "t.tga.meta").write_text(
            json.dumps(
                {"id": "11111111-2222-3333-4444-555555555555", "options": {"compress": "bc7"}}
            ),
            encoding="utf-8",
        )
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/t.tga")
            server.wait_until_ready(handle)
            assert handle.state is AssetState.FAILED
            assert "compress" in (handle.error or ""), handle.error
        finally:
            server.stop()

    def test_una_recarga_rechazada_por_cola_llena_no_se_pierde(self, proyecto, monkeypatch) -> None:
        """**Defecto 4, alto.** `_on_watch_result` daba por visto el contenido
        nuevo **antes** de saber si el trabajo se encoló. Con la cola llena, el
        vigilante no volvía a reportar ese hash nunca: la edición se perdía sin
        excepción y sin log, y el handle se quedaba con el dato viejo."""
        fuente = proyecto / "assets" / "m.glb"
        fuente.write_bytes(make_glb(1))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            assert server.wait_until_ready(handle)
            server.watch(handle)
            version = handle.version

            # La cola rechaza mientras dure: es lo que hace un cambio de rama de
            # git que toca más assets vigilados que `max_queue` (medido: 44 de
            # 300 ediciones perdidas con el valor por defecto).
            fuente.write_bytes(make_glb(4))
            real = type(server._io).submit
            monkeypatch.setattr(
                type(server._io),
                "submit",
                lambda self, key, work, **k: (
                    False if key != _WATCH_KEY else real(self, key, work, **k)
                ),
            )
            for _ in range(40):
                server.poll(budget_ms=5.0)
                time.sleep(0.002)
            monkeypatch.undo()

            # El vigilante NO puede haber dado por visto ese contenido.
            for _ in range(600):
                server.poll(budget_ms=5.0)
                if handle.version > version:
                    break
                time.sleep(0.002)
            assert handle.version > version, "la edición se perdió: el vigilante la dio por vista"
        finally:
            server.stop()


def _json_de(glb: bytes) -> bytes:
    largo = struct.unpack_from("<I", glb, 12)[0]
    return glb[20 : 20 + largo]


def _con_json(glb: bytes, crudo: dict) -> bytes:
    """Reconstruye un .glb con otro chunk JSON, manteniendo el binario."""
    largo = struct.unpack_from("<I", glb, 12)[0]
    binario = glb[20 + largo :]
    js = json.dumps(crudo).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + len(binario)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(js), b"JSON")
        + js
        + binario
    )


def _glb_entrelazado_al_final() -> bytes:
    """Un .glb válido cuyo bufferView entrelazado es el ÚLTIMO del binario.

    Es la disposición que destapa la sobre-lectura: el accessor de NORMAL empieza
    12 bytes dentro del stride, así que pedir `stride*count` se sale por 24 bytes
    y no hay nada detrás que lo tape.
    """
    pos = np.array(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)], dtype=np.float32
    )
    nrm = np.tile(np.array([(0.0, 0.0, 1.0)], dtype=np.float32), (4, 1))
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
    entrelazado = np.empty((4, 6), dtype=np.float32)
    entrelazado[:, :3] = pos
    entrelazado[:, 3:] = nrm
    blob = idx.tobytes() + entrelazado.tobytes()  # los vértices, AL FINAL
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": idx.nbytes},
            {
                "buffer": 0,
                "byteOffset": idx.nbytes,
                "byteLength": entrelazado.nbytes,
                "byteStride": 24,
            },
        ],
        "accessors": [
            {"bufferView": 1, "byteOffset": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 1, "byteOffset": 12, "componentType": 5126, "count": 4, "type": "VEC3"},
            {"bufferView": 0, "componentType": 5123, "count": len(idx), "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2}]}],
    }
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(js), b"JSON")
        + js
        + struct.pack("<I4s", len(blob), b"BIN\x00")
        + blob
    )


def _tga_liso(lado: int, color: tuple[int, int, int]) -> bytes:
    cabecera = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, lado, lado, 24, 0x20)
    r, g, b = color
    return cabecera + bytes([b, g, r]) * (lado * lado)


_GAMEPLAY_V3_CON_SISTEMA_NUEVO = """
from engine.ecs import component, f32, system

FACTOR = 1.0

@component
class Pos:
    x: f32

@system(queries=[dict(comps=(Pos,), write=(Pos,))], reads=(Pos,), writes=(Pos,))
def mover(ctx):
    for (p,) in ctx.queries[0]:
        p.x += FACTOR

@system(queries=[dict(comps=(Pos,), write=(Pos,))], reads=(Pos,), writes=(Pos,))
def frenar(ctx):
    for (p,) in ctx.queries[0]:
        p.x -= 0.5
"""


class TestDefectosDescubiertosPorElPanelDeFase6:
    """Los tres defectos del motor que el panel de diseño de Fase 6 destapó.

    Ninguno lo encontró un test: los tres estaban en código que los tests
    ejercitaban a diario, y salieron de intentar escribir un juego contra el
    motor desde fuera.
    """

    def _motor(self, modulo):
        from engine.core import EngineConfig, RunMode
        from engine.runtime import Engine

        engine = Engine(EngineConfig(app_name="t", mode=RunMode.DEV), headless=True)
        engine.add_system(modulo.mover)
        engine.start(scene=lambda w: w.spawn_batch(3, modulo.Pos(x=0.0)))
        return engine

    def test_anadir_un_sistema_en_caliente_no_se_reporta_como_ok(self, gameplay) -> None:
        """`reload_gameplay` reconstruye el schedule desde `system_targets()`
        —la foto de ANTES— así que un `@system` nuevo se ignora.

        Eso es una limitación defendible; lo que no lo era es que el informe
        dijera `ok=True` mientras el sistema nuevo no corría. La promesa del
        nicho es «hot reload total del gameplay» (Constitución §1) y el usuario
        no tenía forma de enterarse.
        """
        modulo, ruta = gameplay
        engine = self._motor(modulo)
        try:
            entidad = int(next(iter(engine.world._tables.values())).entities[0])
            engine.step(1 / 60)

            ruta.write_text(_GAMEPLAY_V3_CON_SISTEMA_NUEVO, encoding="utf-8")
            informe = engine.reload_gameplay(modulo)

            # El nombre va cualificado con su módulo: comparar solo el qualname
            # hacía colapsar dos sistemas homónimos de módulos distintos, y
            # entonces borrar uno de ellos no se detectaba.
            assert [x.rsplit(".", 1)[-1] for x in informe.systems_added] == ["frenar"], (
                informe.systems_added
            )
            assert all("." in x for x in informe.systems_added), informe.systems_added
            assert informe.systems_changed
            assert not informe.ok, "decía ok=True con un sistema declarado que no corre"
            assert not informe.rolled_back, "la recarga en sí es válida: no se revierte"

            # Y el sistema nuevo, efectivamente, NO corre: +1.0 y no +0.5.
            antes = engine.world.get(entidad, modulo.Pos).x
            engine.step(1 / 60)
            assert engine.world.get(entidad, modulo.Pos).x - antes == 1.0
        finally:
            engine.close()

    def test_quitar_un_sistema_del_fuente_se_detecta_aunque_sobreviva(self, gameplay) -> None:
        """La otra mitad del defecto, y resultó **peor** de lo que parecía.

        `importlib.reload` re-ejecuta el módulo sobre el mismo `__dict__`, así
        que un `@system` borrado del fuente **no desaparece del módulo**: se
        re-resuelve por nombre sin error y **sigue ejecutándose con su cuerpo
        viejo**. Ni lanzaba ni se revertía: el sistema que el programador acaba
        de borrar seguía corriendo.

        Se detecta por identidad: una definición que el fuente nuevo ejecuta
        produce un objeto función nuevo; una que ya no está conserva el objeto
        idéntico.
        """
        import importlib

        from engine.core import EngineConfig, RunMode
        from engine.runtime import Engine

        modulo, ruta = gameplay
        ruta.write_text(_GAMEPLAY_V3_CON_SISTEMA_NUEVO, encoding="utf-8")
        importlib.reload(modulo)
        engine = Engine(EngineConfig(app_name="t", mode=RunMode.DEV), headless=True)
        engine.add_system(modulo.mover)
        engine.add_system(modulo.frenar)
        engine.start(scene=lambda w: w.spawn_batch(3, modulo.Pos(x=0.0)))
        try:
            ruta.write_text(_GAMEPLAY_V1, encoding="utf-8")
            informe = engine.reload_gameplay(modulo)
            assert [x.rsplit(".", 1)[-1] for x in informe.systems_removed] == ["frenar"], (
                informe.systems_removed
            )
            assert not informe.ok, "el sistema borrado sigue corriendo y decía ok=True"
            # El fantasma sigue en el módulo: eso es cosa de importlib y no se
            # puede evitar. Lo que sí se puede es no callarlo.
            assert hasattr(modulo, "frenar")
        finally:
            engine.close()

    def test_una_recarga_normal_sigue_diciendo_ok(self, gameplay) -> None:
        """La guarda nueva no puede convertir en fallo lo que funciona: cambiar
        el cuerpo y las constantes de un sistema existente es el caso normal."""
        modulo, ruta = gameplay
        engine = self._motor(modulo)
        try:
            ruta.write_text(_GAMEPLAY_V2, encoding="utf-8")
            informe = engine.reload_gameplay(modulo)
            assert informe.ok, (informe.error, informe.systems_added, informe.systems_removed)
            assert not informe.systems_changed
        finally:
            engine.close()

    def test_step_puede_avanzar_el_reloj_de_frames(self, gameplay) -> None:
        """`step()` LEE `clock.frame_index` pero solo `tick()` lo avanza.

        Quien pilota el bucle a mano llamando solo a `step()` deja el índice
        clavado en 0, y un sistema que trocee trabajo por `ctx.frame` **no
        trocea nada** — con su instrumento de latencia dando PASA porque todos
        los agentes «decidieron en el frame 0».
        """
        modulo, _ = gameplay
        engine = self._motor(modulo)
        try:
            for _ in range(5):
                engine.step(1 / 60)
            assert engine.app.clock.frame_index == 0, "el comportamiento histórico cambió"

            for _ in range(5):
                engine.step(1 / 60, tick=True)
            assert engine.app.clock.frame_index == 5
        finally:
            engine.close()

    def test_el_paquete_raiz_declara_que_no_exporta_nada(self) -> None:
        """El criterio 4 de la fase se apoya en los `__all__`, y el paquete raíz
        no tenía ninguno: un auditor que exija «exportado en un __all__» habría
        declarado que `engine` no exporta nada **por accidente**. Ahora lo
        declara a propósito."""
        import engine

        assert engine.__all__ == ["__version__"]
