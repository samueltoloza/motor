"""Assets → GPU: la unión que la Fase 5b entrega (docs/design/textures-v1.md §0).

Hasta 5a el pipeline de assets terminaba en memoria y la feature de render
dibujaba una malla generada por código. Estos tests fijan el circuito cerrado:
un `.glb` de disco, cocinado, cargado y **verificado por píxeles** en pantalla.
"""

import re
import tempfile
from pathlib import Path

import numpy as np
import pytest
from tests.test_assets import make_glb

from engine.assets import AssetServer, import_glb
from engine.ecs import World, component, f32, tag
from engine.render import InstancedMeshFeature, MeshGroup, RenderDestination
from engine.render.instanced import MeshData, MeshLayoutError
from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage

SIZE = 64


@component
class Pos:
    xyz: tuple[f32, 3]  # campo vectorial: (n,3) C-contiguo = layout de GPU


@tag
class Izquierda: ...


@tag
class Derecha: ...


def _glb_sin_indices() -> bytes:
    """Un .glb con un accessor de índices de count=0. glTF 2.0 lo declara
    inválido (minimum: 1), pero nada impide fabricarlo y el motor debe
    rechazarlo en importación en vez de morir en el frame."""
    import json
    import struct

    pos = np.zeros((3, 3), dtype=np.float32)
    blob = pos.tobytes()
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": pos.nbytes}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 0, "componentType": 5125, "count": 0, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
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


def _quad_mesh(lado: float) -> MeshData:
    """Quad en el plano XY con la esquina en el origen, normal hacia +Z."""
    v = np.zeros((4, 8), dtype=np.float32)
    v[:, :3] = [(0, 0, 0), (lado, 0, 0), (lado, lado, 0), (0, lado, 0)]
    v[:, 5] = 1.0
    v[:, 6:8] = [(0, 1), (1, 1), (1, 0), (0, 0)]
    return MeshData(vertices=v, indices=np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32))


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-render-assets", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


@pytest.fixture
def proyecto():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        (root / "assets").mkdir()
        yield root


def _pixel(data: memoryview, x: int, y: int) -> tuple[int, int, int]:
    base = (y * SIZE + x) * 4
    return tuple(data[base : base + 3].tolist())


def _dibuja(gfx, feature, world: World) -> tuple[memoryview, object]:
    """Un frame completo contra un target offscreen. Devuelve píxeles y stats."""
    color = gfx.create_texture(
        width=SIZE,
        height=SIZE,
        format=TextureFormat.RGBA8_UNORM,
        usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        label="target",
    )
    depth = gfx.create_texture(
        width=SIZE,
        height=SIZE,
        format=TextureFormat.DEPTH32_FLOAT,
        usage=TextureUsage.RENDER_TARGET,
        label="depth",
    )
    frame = gfx.begin_frame()
    feature.extract(frame)
    render_pass = frame.render_pass(
        colors=(ColorAttachment(target=color),),
        depth=DepthAttachment(texture=depth),
        label="malla",
    )
    feature.render(render_pass)
    render_pass.end()
    stats = frame.finish()
    return gfx.read_texture(color), stats


def _mundo(n: int = 1) -> World:
    world = World()
    world.spawn_batch(n, Pos(xyz=np.zeros((n, 3), dtype=np.float32)))
    return world


@pytest.mark.gpu
@pytest.mark.window
class TestGlbEnPantalla:
    def test_un_glb_de_disco_llega_a_los_pixeles(self, gfx, proyecto: Path) -> None:
        """Criterio 1 de la fase. El `.glb` recorre el circuito entero: se
        registra, se cocina a `.mmesh`, se carga con memmap, la feature lo sube
        y el resultado se lee del render target."""
        (proyecto / "assets" / "quad.glb").write_bytes(make_glb(1))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/quad.glb")
            assert server.wait_until_ready(handle), handle.error

            world = _mundo()
            feature = InstancedMeshFeature(gfx, handle, Pos)
            feature.build(world, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
            feature.set_camera(np.eye(4, dtype=np.float32))
            data, stats = _dibuja(gfx, feature, world)

            assert feature.mesh_ready, "la malla del asset nunca se subió"
            assert stats.draws == 1
            assert stats.instances == 1

            # El quad va de (0,0,0) a (1,1,0); el shader lo escala por 0,5, así
            # que cubre NDC x∈[0, 0.5], y∈[0, 0.5]. Con y de textura hacia
            # abajo eso es el cuadrante que empieza en el centro y sube.
            dentro = _pixel(data, SIZE // 2 + 8, SIZE // 2 - 8)
            assert dentro != (0, 0, 0), "el quad del .glb no pintó nada"
            # Y fuera de su silueta sigue estando el clear: verifica geometría,
            # no solo que «algo» se dibujó.
            assert _pixel(data, SIZE // 2 - 8, SIZE // 2 - 8) == (0, 0, 0)
            assert _pixel(data, SIZE // 2 + 8, SIZE // 2 + 8) == (0, 0, 0)
        finally:
            server.stop()

    def test_la_recarga_en_caliente_cambia_la_geometria_dibujada(self, gfx, proyecto: Path) -> None:
        """La feature debe recrear sus buffers cuando el asset se recarga.

        Antes de 5b, ``version``, ``snapshot`` y ``Handle`` aparecían **cero
        veces** en `src/engine/render/`: un asset recargado se publicaba y la
        pantalla seguía enseñando la malla vieja para siempre.
        """
        fuente = proyecto / "assets" / "m.glb"
        fuente.write_bytes(make_glb(1))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            assert server.wait_until_ready(handle)

            world = _mundo()
            feature = InstancedMeshFeature(gfx, handle, Pos)
            feature.build(world, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
            feature.set_camera(np.eye(4, dtype=np.float32))
            _dibuja(gfx, feature, world)
            (indices_v1,) = feature.index_counts
            subidas_v1 = feature.mesh_uploads
            assert indices_v1 == 6

            # Cuatro quads en vez de uno: la malla cambia de tamaño, que es el
            # caso que obliga a crear buffers nuevos en vez de reescribir.
            fuente.write_bytes(make_glb(4))
            _recarga(server, handle)

            _dibuja(gfx, feature, world)
            assert feature.mesh_uploads == subidas_v1 + 1, "la feature ignoró la nueva versión"
            assert feature.index_counts == (4 * indices_v1,)
        finally:
            server.stop()

    def test_una_malla_con_otro_layout_se_rechaza(self, gfx) -> None:
        """El fallo silencioso que midió el panel: una malla con otro número de
        floats por vértice cubría 4.096 de 4.096 píxeles sin excepción ni
        aviso, solo con un color distinto.

        Es el mismo test de 5b con los papeles cambiados: entonces la ancha era
        la de 8 y la buena la de 6, y **este commit invierte justo eso**. Que la
        guarda siga sujetando con el bump hecho es la razón de que el bump y la
        guarda fueran en fases distintas.
        """
        estrecha = MeshData(
            vertices=np.zeros((4, 6), dtype=np.float32),
            indices=np.zeros(6, dtype=np.uint32),
        )
        with pytest.raises(MeshLayoutError, match="posición"):
            InstancedMeshFeature(gfx, estrecha, Pos)

    def test_una_malla_degenerada_no_mata_el_motor(self, gfx, proyecto: Path) -> None:
        """El fallo que la revisión marcó MEDIA pero total cuando ocurre.

        ``_validar_malla`` dejaba pasar cero índices, la RHI rechazaba el
        buffer de tamaño cero DENTRO de ``extract`` —y ``Engine.step`` no
        envuelve ``extract`` en try/except—, y como la versión solo se
        consumía al final, el fallo se repetía en cada frame siguiente: el
        motor quedaba muerto de forma irrecuperable y persistente.
        """
        (proyecto / "assets" / "m.glb").write_bytes(make_glb(1))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/m.glb")
            assert server.wait_until_ready(handle)
            world = _mundo()
            feature = InstancedMeshFeature(gfx, handle, Pos)
            feature.build(world, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
            feature.set_camera(np.eye(4, dtype=np.float32))
            _dibuja(gfx, feature, world)
            assert feature.mesh_ready

            # Publica una malla degenerada como haría una recarga.
            handle._publish(
                MeshData(
                    vertices=np.zeros((4, 8), dtype=np.float32),
                    indices=np.zeros(0, dtype=np.uint32),
                )
            )
            for _ in range(3):  # no puede repetirse frame tras frame
                data, stats = _dibuja(gfx, feature, world)
            assert stats.draws == 0, "un grupo no dibujable no puede emitir draws"
            assert not feature.mesh_ready
            assert _pixel(data, SIZE // 2 + 8, SIZE // 2 - 8) == (0, 0, 0)

            # Y se recupera con la versión siguiente buena.
            handle._publish(import_glb(make_glb(1)))
            _, stats = _dibuja(gfx, feature, world)
            assert stats.draws == 1
        finally:
            server.stop()

    def test_un_glb_con_primitiva_degenerada_no_produce_malla_degenerada(self) -> None:
        """Se descarta en importación, donde el fallo es recuperable."""
        from engine.assets import AssetError

        with pytest.raises(AssetError):
            import_glb(_glb_sin_indices())

    def test_mesh_no_malla_se_rechaza_nombrando_la_causa(self, gfx) -> None:
        """``MeshGroup(mesh=None)`` atravesaba constructor, build, extract y
        render sin excepción y sin un solo registro: el grupo no dibujaba nunca
        y, con varios grupos, ``draws`` mentía."""
        with pytest.raises(MeshLayoutError, match=re.escape("handle.get()")):
            InstancedMeshFeature(gfx, None, Pos)
        with pytest.raises(MeshLayoutError, match="llegó str"):
            InstancedMeshFeature(gfx, [MeshGroup(mesh="assets/m.glb", tag=Izquierda)], Pos)

    def test_sin_malla_todavia_no_dibuja_pero_no_revienta(self, gfx, proyecto: Path) -> None:
        """Los primeros frames corren mientras el asset viaja por el IOThread:
        es el caso normal de una carga asíncrona, no un error."""
        (proyecto / "assets" / "tarde.glb").write_bytes(make_glb(1))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load("assets/tarde.glb")  # sin wait_until_ready
            world = _mundo()
            feature = InstancedMeshFeature(gfx, handle, Pos)
            feature.build(world, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
            feature.set_camera(np.eye(4, dtype=np.float32))
            data, stats = _dibuja(gfx, feature, world)
            assert not feature.mesh_ready
            assert stats.draws == 0
            assert _pixel(data, SIZE // 2, SIZE // 2) == (0, 0, 0)
        finally:
            server.stop()


@pytest.mark.gpu
@pytest.mark.window
class TestVariasMallas:
    """Criterio 2 de la fase: `draws ≤ nº de mallas` y cada instancia en su sitio.

    El eje del motor no es «un solo draw call» sino «``draws`` de orden
    O(assets), no O(entidades)». Un cambio de malla cuesta 6,581 µs medidos:
    caben 227 mallas en el presupuesto de render. Lo que NO cabe es agrupar por
    columna del ECS (1,205 ms con 8 mallas), así que se agrupa por arquetipo.
    """

    def test_dos_mallas_dibujan_cada_una_en_su_sitio(self, gfx) -> None:
        world = World()
        # Izquierda con la malla A, derecha con la B. Los tags están en la
        # firma del arquetipo, así que esto ES agrupar por arquetipo.
        world.spawn_batch(1, Pos(xyz=np.array([[-0.5, 0.0, 0.0]], np.float32)), Izquierda())
        world.spawn_batch(1, Pos(xyz=np.array([[0.25, 0.0, 0.0]], np.float32)), Derecha())

        feature = InstancedMeshFeature(
            gfx,
            [
                MeshGroup(mesh=_quad_mesh(0.5), tag=Izquierda),
                MeshGroup(mesh=_quad_mesh(0.25), tag=Derecha),
            ],
            Pos,
        )
        feature.build(world, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
        feature.set_camera(np.eye(4, dtype=np.float32))
        data, stats = _dibuja(gfx, feature, world)

        assert feature.groups == 2
        assert stats.draws == 2, "un draw por malla, no uno por entidad"
        assert stats.instances == 2
        # Cada grupo ve SOLO sus entidades: si el filtro por tag fallara,
        # ambos dibujarían las dos y los recuentos serían 2 y 2.
        assert feature.instances_by_group == (1, 1)

        # La malla A (lado 0,5 escalado a 0,25) ocupa NDC x∈[-0.5,-0.25];
        # la B (lado 0,25 → 0,125) ocupa x∈[0.25, 0.375]. Y ambas y∈[0, ·].
        assert _pixel(data, 20, 28) != (0, 0, 0), "la malla izquierda no pintó"
        assert _pixel(data, 42, 30) != (0, 0, 0), "la malla derecha no pintó"
        # Entre las dos siluetas sigue el clear: no se solapan ni se estiran.
        assert _pixel(data, 32, 30) == (0, 0, 0)
        # Y los bordes de cada silueta, para fijar que cada malla tiene su
        # TAMAÑO y no solo su sitio: el stream de color decorativo que
        # distinguía los grupos en 5b ha muerto con la llegada de los
        # materiales, y sin él «pintó algo» ya no basta. La izquierda ocupa
        # píxeles x∈[16, 24) y la derecha x∈[40, 44).
        assert _pixel(data, 17, 28) != (0, 0, 0), "la izquierda no llega a su borde"
        assert _pixel(data, 14, 28) == (0, 0, 0), "la izquierda se sale de su silueta"
        assert _pixel(data, 47, 30) == (0, 0, 0), "la derecha se estira de más"

    def test_un_grupo_sin_entidades_no_emite_draw(self, gfx) -> None:
        """Un grupo vacío no puede costar un draw ni dibujar basura."""
        world = World()
        world.spawn_batch(2, Pos(xyz=np.zeros((2, 3), np.float32)), Izquierda())

        feature = InstancedMeshFeature(
            gfx,
            [
                MeshGroup(mesh=_quad_mesh(0.5), tag=Izquierda),
                MeshGroup(mesh=_quad_mesh(0.5), tag=Derecha),  # nadie lo lleva
            ],
            Pos,
        )
        feature.build(world, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
        feature.set_camera(np.eye(4, dtype=np.float32))
        _, stats = _dibuja(gfx, feature, world)
        assert stats.draws == 1
        assert stats.instances == 2


def _recarga(server: AssetServer, handle) -> object:
    """Re-cocina el asset y devuelve la malla nueva (sin esperar al vigilante)."""
    record = server._db.get(handle.asset_id)
    record.content_hash = ""
    server._submit(record, handle, priority=0)
    server.wait_until_ready(handle)
    return handle.get()
