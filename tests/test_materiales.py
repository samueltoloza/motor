"""Materiales de punta a punta: los criterios de salida de la Fase 5c.

El criterio viejo era ``draws == 1`` a secas, y el panel demostró que no medía
nada: pasaba con cero código de la fase, pasaba con los 16 materiales
**iguales** y pasaba con **cero instancias en pantalla**. El de verdad exige las
dos mitades — un draw **y** dieciséis colores distintos leídos del render
target—, y es lo que fija ``test_dieciseis_materiales_un_draw``.
"""

import struct
import tempfile
import zlib
from pathlib import Path

import numpy as np
import pytest

from engine.assets import AssetServer
from engine.ecs import World, component, f32, u32
from engine.render import InstancedMeshFeature, MaterialError, MaterialTable
from engine.render.instanced import MeshData
from engine.render.materials import MAX_SIZE_CLASSES, SIN_RESOLVER
from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage

SIZE = 128
N = 16


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Mat:
    slot: u32


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-materiales", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


@pytest.fixture
def proyecto():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        (root / "assets").mkdir()
        yield root


# ------------------------------------------------------------- utilidades


def tga_liso(lado: int, color: tuple[int, int, int]) -> bytes:
    """TGA sin comprimir de un solo color. Es el formato de ITERACIÓN.

    La cabecera son 18 bytes exactos: id(1) tipo de mapa(1) tipo(1),
    especificación de mapa de color(5), origen x/y(4), ancho/alto(4), bits(1),
    descriptor(1). El bit 5 del descriptor declara el origen arriba.
    """
    cabecera = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, lado, lado, 24, 0x20)
    assert len(cabecera) == 18
    r, g, b = color
    return cabecera + bytes([b, g, r]) * (lado * lado)


def png_liso(lado: int, color: tuple[int, int, int]) -> bytes:
    """PNG RGBA de un solo color, filtro None. El formato de ENTREGA."""

    def trozo(tipo: bytes, cuerpo: bytes) -> bytes:
        return (
            struct.pack(">I", len(cuerpo))
            + tipo
            + cuerpo
            + struct.pack(">I", zlib.crc32(tipo + cuerpo))
        )

    fila = bytes([0]) + bytes([*color, 255]) * lado
    return (
        b"\x89PNG\r\n\x1a\n"
        + trozo(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0))
        + trozo(b"IDAT", zlib.compress(fila * lado))
        + trozo(b"IEND", b"")
    )


def quad_uv() -> MeshData:
    """Quad unitario en el origen que recorre la textura entera.

    La normal apunta **a la luz del shader**, y eso no es decorativo: con una
    normal cualquiera el sombreado escala el albedo (con (0,0,1) sale ×0,512
    exacto) y cada comparación de color tendría que replicar la fórmula de
    iluminación. Con ``dot == 1`` el factor es 1,0 y lo que se lee del render
    target es el material, no el material por una constante que el test tendría
    que saberse.
    """
    v = np.zeros((4, 8), dtype=np.float32)
    v[:, :3] = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    luz = np.array([0.4, 0.85, 0.35], dtype=np.float32)
    v[:, 3:6] = luz / np.linalg.norm(luz)
    v[:, 6:8] = [(0, 1), (1, 1), (1, 0), (0, 0)]
    return MeshData(vertices=v, indices=np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32))


def _dibuja(gfx, feature, veces: int = 1):
    """Un frame completo contra un target offscreen. Devuelve píxeles y stats.

    ``veces`` existe porque la subida de texturas está **troceada por
    presupuesto**: una textura grande tarda varios frames en llegar entera, que
    es exactamente lo que la fase quiere que ocurra.
    """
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
    stats = None
    for _ in range(veces):
        frame = gfx.begin_frame()
        feature.extract(frame)
        render_pass = frame.render_pass(
            colors=(ColorAttachment(target=color),),
            depth=DepthAttachment(texture=depth),
            label="materiales",
        )
        feature.render(render_pass)
        render_pass.end()
        stats = frame.finish()
    return gfx.read_texture(color), stats


def _pixel(data, x: int, y: int) -> tuple[int, int, int]:
    base = (y * SIZE + x) * 4
    return tuple(data[base : base + 3].tolist())


def _centro_de(k: int) -> tuple[int, int]:
    """Centro en píxeles del quad k de la rejilla 4×4 que monta la escena."""
    x = -1.0 + 0.5 * (k % 4)
    y = -1.0 + 0.5 * (k // 4)
    return int((x + 0.25 + 1.0) / 2 * SIZE), int((1.0 - (y + 0.25)) / 2 * SIZE)


def _rejilla(world: World, n: int = N) -> None:
    """n entidades en rejilla, cada una con su índice de material."""
    for k in range(n):
        world.spawn(
            Pos(xyz=np.array([-1.0 + 0.5 * (k % 4), -1.0 + 0.5 * (k // 4), 0.0], np.float32)),
            Mat(slot=k),
        )


def _color_de(k: int) -> tuple[int, int, int]:
    """16 colores separados de sobra para que el filtrado no los confunda."""
    return (16 * k + 8, 250 - 15 * k, 40 + 3 * k)


def _es(leido: tuple[int, int, int], esperado: tuple[int, int, int]) -> bool:
    """Igualdad de color con ±2 de holgura: el muestreo bilineal y el redondeo
    a 8 bits no devuelven el téxel exacto, y exigir identidad convertiría el
    test en un detector de ruido en vez de un detector de materiales."""
    return all(abs(a - b) <= 2 for a, b in zip(leido, esperado, strict=True))


# --------------------------------------------------------- criterio 1


@pytest.mark.gpu
@pytest.mark.window
class TestCriterioDieciseisMateriales:
    def test_dieciseis_materiales_un_draw_y_dieciseis_colores(self, gfx) -> None:
        """**Criterio 1 de la fase, con sus dos mitades.**

        La segunda —dieciséis colores distintos leídos del render target— es la
        que el criterio viejo no tenía, y sin ella el test pasa con dieciséis
        materiales idénticos.
        """
        world = World()
        _rejilla(world)
        materiales = MaterialTable(gfx)
        for k in range(N):
            arr = np.zeros((8, 8, 4), dtype=np.uint8)
            arr[..., :3] = _color_de(k)
            arr[..., 3] = 255
            materiales.add(_asset_en_memoria(arr))
        feature = InstancedMeshFeature(
            gfx, quad_uv(), Pos, material_component=Mat, materials=materiales
        )
        feature.build(world, TextureFormat.RGBA8_UNORM)
        feature.set_camera(np.eye(4, dtype=np.float32))
        data, stats = _dibuja(gfx, feature, veces=2)

        assert stats.draws == 1, "16 materiales tienen que costar UN draw, no 16"
        assert stats.instances == N
        vistos = {_pixel(data, *_centro_de(k)) for k in range(N)}
        assert len(vistos) == N, f"solo {len(vistos)} colores distintos de {N}"
        # Y cada uno el SUYO: 16 colores distintos también saldrían de una
        # permutación, que sería un fallo de indexación con cara de éxito.
        for k in range(N):
            leido = _pixel(data, *_centro_de(k))
            esperado = _color_de(k)
            assert _es(leido, esperado), f"material {k}: {leido} en vez de {esperado}"

    def test_una_entidad_sin_material_no_desplaza_a_las_demas(self, gfx) -> None:
        """El fallo determinista que el panel midió con dos queries: un
        arquetipo sin material en medio dejaba **6 de 12 instancias con el
        material equivocado** y 3 entidades desaparecidas.

        Con un solo query, las entidades sin la columna sencillamente no casan,
        y las que sí la llevan conservan su material.
        """
        world = World()
        _rejilla(world, 8)
        world.spawn(Pos(xyz=np.zeros(3, np.float32)))  # sin Mat: rompe el arquetipo
        _rejilla_extra = [
            world.spawn(
                Pos(xyz=np.array([-1.0 + 0.5 * (k % 4), -1.0 + 0.5 * (k // 4), 0.0], np.float32)),
                Mat(slot=k),
            )
            for k in range(8, N)
        ]
        assert len(_rejilla_extra) == 8

        materiales = MaterialTable(gfx)
        for k in range(N):
            arr = np.zeros((8, 8, 4), dtype=np.uint8)
            arr[..., :3] = _color_de(k)
            arr[..., 3] = 255
            materiales.add(_asset_en_memoria(arr))
        feature = InstancedMeshFeature(
            gfx, quad_uv(), Pos, material_component=Mat, materials=materiales
        )
        feature.build(world, TextureFormat.RGBA8_UNORM)
        feature.set_camera(np.eye(4, dtype=np.float32))
        data, stats = _dibuja(gfx, feature, veces=2)

        assert stats.instances == N, "la entidad sin material no puede colarse ni faltar otras"
        for k in range(N):
            leido = _pixel(data, *_centro_de(k))
            esperado = _color_de(k)
            assert _es(leido, esperado), f"material {k}: {leido} en vez de {esperado}"


def _asset_en_memoria(rgba: np.ndarray):
    """TextureAsset sin pasar por disco, para los tests que miden el render."""
    from engine.assets.images import COOKED_RGBA8, TextureAsset, generate_mips

    niveles = generate_mips(rgba)
    return TextureAsset(
        width=rgba.shape[1],
        height=rgba.shape[0],
        format=COOKED_RGBA8,
        levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
    )


# --------------------------------------------------------- criterio 2


@pytest.mark.gpu
@pytest.mark.window
class TestCriterioRecargaEnCaliente:
    @pytest.mark.parametrize(
        ("nombre", "hacer"),
        [("tga", tga_liso), ("png", png_liso)],
    )
    def test_recarga_de_textura_punta_a_punta(self, gfx, proyecto: Path, nombre, hacer) -> None:
        """**Criterio 2**: el circuito entero, con el formato declarado.

        Fuente en disco → cocinado a `.mtex` con su cadena de mipmaps → memmap →
        capa de la textura array → píxeles. Y luego otra vez, con el fichero
        cambiado, sin reiniciar nada.
        """
        fuente = proyecto / "assets" / f"albedo.{nombre}"
        fuente.write_bytes(hacer(16, (200, 30, 40)))
        server = AssetServer(proyecto)
        server.start()
        try:
            handle = server.load(f"assets/albedo.{nombre}")
            assert server.wait_until_ready(handle), handle.error
            assert server._db.get(handle.asset_id).kind == "texture", "el tipo sale del sufijo"

            world = World()
            world.spawn(Pos(xyz=np.array([-0.5, -0.5, 0.0], np.float32)), Mat(slot=0))
            materiales = MaterialTable(gfx)
            materiales.add(handle)
            feature = InstancedMeshFeature(
                gfx, quad_uv(), Pos, material_component=Mat, materials=materiales
            )
            feature.build(world, TextureFormat.RGBA8_UNORM)
            feature.set_camera(np.eye(4, dtype=np.float32))
            data, _ = _dibuja(gfx, feature, veces=2)
            antes = _pixel(data, SIZE // 2 - 8, SIZE // 2 + 8)
            assert _es(antes, (200, 30, 40)), antes

            fuente.write_bytes(hacer(16, (20, 220, 60)))
            _recarga(server, handle)
            data, _ = _dibuja(gfx, feature, veces=2)
            despues = _pixel(data, SIZE // 2 - 8, SIZE // 2 + 8)
            assert _es(despues, (20, 220, 60)), f"la recarga no llegó a los píxeles: {despues}"
        finally:
            server.stop()

    def test_una_recarga_del_mismo_tamano_no_consume_capas(self, gfx, proyecto: Path) -> None:
        """Cinco guardados no pueden comerse el array entero.

        Con 4 capas iniciales, dar capa nueva en cada recarga obligaba a crecer
        —y a re-subir todo— cada dos guardados, que es el ritmo normal de
        alguien iterando sobre una textura.
        """
        fuente = proyecto / "assets" / "t.tga"
        fuente.write_bytes(tga_liso(8, (10, 10, 10)))
        server = AssetServer(proyecto)
        server.start()
        materiales = MaterialTable(gfx)
        try:
            handle = server.load("assets/t.tga")
            assert server.wait_until_ready(handle)
            slot = materiales.add(handle)
            materiales.sync()
            clase, capa = materiales.layer_of(slot)
            for i in range(5):
                fuente.write_bytes(tga_liso(8, (10 * i + 20, 10, 10)))
                _recarga(server, handle)
                materiales.sync()
            assert materiales.layer_of(slot) == (clase, capa), "cada recarga se comió una capa"
        finally:
            server.stop()
            materiales.close()


def _recarga(server: AssetServer, handle) -> None:
    """Re-cocina el asset sin esperar al vigilante (que tiene antirrebote)."""
    record = server._db.get(handle.asset_id)
    record.content_hash = ""
    server._submit(record, handle, priority=0)
    server.wait_until_ready(handle)


# --------------------------------------- clases de tamaño y presupuesto


@pytest.mark.gpu
@pytest.mark.window
class TestClasesDeTamano:
    def test_dos_tamanos_conviven_en_un_solo_draw(self, gfx) -> None:
        """La razón de ser de las clases: reescalar todo a un tamaño común costó
        512,6 MiB de RSS contra 129,9 con un array por clase (3,94×).

        Que convivan **sin costar un draw más** es lo que hace la opción viable:
        son bindings distintos del mismo bind group, no pipelines distintos.
        """
        world = World()
        _rejilla(world, 2)
        materiales = MaterialTable(gfx)
        for lado, color in ((8, (240, 20, 20)), (16, (20, 20, 240))):
            arr = np.zeros((lado, lado, 4), dtype=np.uint8)
            arr[..., :3] = color
            arr[..., 3] = 255
            materiales.add(_asset_en_memoria(arr))
        feature = InstancedMeshFeature(
            gfx, quad_uv(), Pos, material_component=Mat, materials=materiales
        )
        feature.build(world, TextureFormat.RGBA8_UNORM)
        feature.set_camera(np.eye(4, dtype=np.float32))
        data, stats = _dibuja(gfx, feature, veces=2)

        assert materiales.layer_of(0)[0] != materiales.layer_of(1)[0], "deberían ser dos clases"
        assert stats.draws == 1, "dos clases de tamaño no pueden costar dos draws"
        assert _es(_pixel(data, *_centro_de(0)), (240, 20, 20))
        assert _es(_pixel(data, *_centro_de(1)), (20, 20, 240))

    def test_quedarse_sin_clases_no_mata_el_frame(self, gfx, caplog) -> None:
        """Con el frame abierto, un ``raise`` mata el proceso: ``Engine.step``
        no envuelve ``extract`` en try/except. El material se queda sin capa,
        se dibuja blanco y el error se registra **una vez**, no cada frame."""
        materiales = MaterialTable(gfx)
        for i in range(MAX_SIZE_CLASSES):
            lado = 4 << i
            arr = np.zeros((lado, lado, 4), dtype=np.uint8)
            arr[..., 3] = 255
            materiales.add(_asset_en_memoria(arr))
        sobrante = materiales.add(_asset_en_memoria(np.zeros((2, 2, 4), dtype=np.uint8)))
        with caplog.at_level("ERROR"):
            materiales.sync()
            materiales.sync()
        assert materiales.layer_of(sobrante) == (-1, -1)
        assert materiales._tabla_cpu[sobrante] == SIN_RESOLVER
        errores = [r for r in caplog.records if "sin capa" in r.getMessage()]
        assert len(errores) == 1, f"el fallo se repite cada frame: {len(errores)} registros"
        assert "clases de tamaño" in errores[0].getMessage()
        materiales.close()

    def test_crecer_una_clase_conserva_los_materiales_ya_subidos(self, gfx) -> None:
        """Una textura array no se redimensiona: crecer la SUSTITUYE por otra,
        y la nueva nace vacía. Sin re-subir, los materiales anteriores se
        quedan en negro; sin rehacer el bind group, congelados en la vieja.
        Ninguna de las dos cosas da error."""
        world = World()
        _rejilla(world, 8)
        materiales = MaterialTable(gfx)
        for k in range(8):  # 8 > INITIAL_LAYERS: fuerza dos crecidas
            arr = np.zeros((8, 8, 4), dtype=np.uint8)
            arr[..., :3] = _color_de(k)
            arr[..., 3] = 255
            materiales.add(_asset_en_memoria(arr))
        feature = InstancedMeshFeature(
            gfx, quad_uv(), Pos, material_component=Mat, materials=materiales
        )
        feature.build(world, TextureFormat.RGBA8_UNORM)
        feature.set_camera(np.eye(4, dtype=np.float32))
        data, stats = _dibuja(gfx, feature, veces=3)

        assert stats.draws == 1
        for k in range(8):
            leido = _pixel(data, *_centro_de(k))
            esperado = _color_de(k)
            assert _es(leido, esperado), (
                f"material {k} perdido al crecer la clase: {leido} en vez de {esperado}"
            )

    def test_la_subida_se_trocea_por_presupuesto(self, gfx) -> None:
        """Una 2048² RGBA8 cuesta 4,6 ms dentro de un frame real contra 1,5 ms
        de presupuesto de render: subirla de una vez es saltarse el frame.

        Con presupuesto pequeño la textura tarda varios frames, y el instrumento
        que lo demuestra es que quedan subidas pendientes tras el primero.
        """
        materiales = MaterialTable(gfx, budget_bytes=512)
        arr = np.zeros((32, 32, 4), dtype=np.uint8)
        arr[..., :3] = (10, 200, 10)
        arr[..., 3] = 255
        materiales.add(_asset_en_memoria(arr))
        escritos = materiales.sync()
        assert materiales.pending_uploads > 0, "la subida no se troceó: cabía entera"
        assert escritos <= 512 + materiales.table.size, escritos
        for _ in range(64):
            if not materiales.pending_uploads:
                break
            materiales.sync()
        assert materiales.pending_uploads == 0, "la subida troceada no terminó nunca"
        materiales.close()


@pytest.mark.gpu
@pytest.mark.window
class TestTablaDeMateriales:
    def test_un_material_sin_asset_queda_sin_resolver(self, gfx) -> None:
        materiales = MaterialTable(gfx)
        slot = materiales.add()
        assert materiales.layer_of(slot) == (-1, -1)
        assert materiales._tabla_cpu[slot] == SIN_RESOLVER
        materiales.close()

    def test_rechaza_lo_que_no_es_handle_ni_asset(self, gfx) -> None:
        materiales = MaterialTable(gfx)
        with pytest.raises(MaterialError, match="llegó str"):
            materiales.add("assets/albedo.png")
        materiales.close()
