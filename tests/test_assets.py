"""Tests del sistema de assets (docs/design/assets-v1.md v1.1).

Muchos son regresiones de hallazgos del panel de diseño o de bugs que el
propio smoke destapó: cada uno documenta la alternativa que no funcionaba.
"""

import json
import struct
import sys
import tempfile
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
        assert mesh.submeshes[0] == (0, 12)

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
            from engine.assets.server import _Cooked

            obsoleto = _Cooked(
                asset=import_glb(make_glb(9)),  # dato distinto y reconocible
                cooked_rel=record.cooked,
                content_hash="obsoleto",
                seq=server._published_seq[handle.asset_id],
            )
            server._io._results.put(
                Result(key=handle.asset_id, value=obsoleto, error="", cancelled=False)
            )
            server.poll(budget_ms=100.0)

            assert handle.version == version_buena, "una versión nueva con dato obsoleto"
            assert handle.get() is malla_buena
            assert record.content_hash != "obsoleto", "el record se contaminó"
        finally:
            server.stop()

    def test_el_cocinado_obsoleto_se_borra_al_publicar_el_nuevo(self, tmp_path) -> None:
        """La poda solo corría en ``start()``, así que cada guardado en caliente
        dejaba un cocinado más sin techo: medido, 4,8 MB por guardado y 43,6 MB
        tras ocho ediciones de un solo asset."""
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

            vivos = len(list(cooked.iterdir()))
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
