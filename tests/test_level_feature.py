"""El nivel dibujado por submalla — subsistema 72 de la Fase 21.

Lo que este banco tiene que separar no es «se dibujó algo»: es que **cada
submalla salga con su material** desde un solo buffer de vértices. Dibujar la
malla entera de un tirón —lo único que la RHI sabía hacer antes de la enmienda de
esta fase— también pinta la pantalla, y la pinta de un color: el slot de material
viaja por instancia, así que sin `first_instance` las tres bandas comparten el
material de la instancia 0. Ese control está ejecutado abajo.

La escena está en coordenadas de recorte y con la normal apuntando a la luz, así
que el factor difuso vale exactamente 1,0 y el píxel **es** el `baseColorFactor`.
Es deliberado: un banco que replicara la fórmula de sombreado para predecir el
color estaría midiendo su propia copia del shader.
"""

import numpy as np
import pytest

from engine.assets.gltf import import_glb, import_materials, parse_glb
from engine.render import LevelFeature, MaterialTable, RenderDestination
from engine.render.materials import register_gltf_materials
from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage
from glb_escenas import COLORES_R2, escena_bandas

SIZE = 64
#: Centro de cada banda en la textura, con la Y de textura hacia abajo: la banda
#: 0 va abajo del todo porque su `y` de recorte es la más negativa.
FILAS = (53, 32, 10)


def _pixel(data, x: int, y: int) -> tuple:
    base = (y * SIZE + x) * 4
    return tuple(data[base : base + 4].tolist())


#: Tolerancia por canal. **1 no basta**: 0,10 × 255 = 25,5, y ahí el redondeo de
#: la GPU y el de Python no coinciden —25 contra 26—, así que una igualdad exacta
#: suspende con el camino correcto. 2 sigue estando muy por debajo de lo que
#: separa dos de estos colores, que es 153 en el peor par.
TOLERANCIA_CANAL = 2


def _esperado(color) -> tuple:
    """El píxel que corresponde a un `baseColorFactor`, sin replicar el shader.

    El difuso vale 1,0 por construcción de la escena, así que el canal es el
    factor escalado a 8 bits y nada más.
    """
    return tuple(round(c * 255) for c in color[:3])


def _coincide(visto, esperado) -> bool:
    return all(abs(a - b) <= TOLERANCIA_CANAL for a, b in zip(visto, esperado, strict=True))


def _montar(gfx, feature_cls=LevelFeature):
    data = escena_bandas()
    gltf, _ = parse_glb(data)
    mesh = import_glb(data)
    materiales = import_materials(gltf)
    tabla = MaterialTable(gfx)
    slots = register_gltf_materials(tabla, materiales, used=mesh.materials_used)
    feature = feature_cls(gfx, mesh, tabla, slots)
    feature.build(None, RenderDestination.of_color(TextureFormat.RGBA8_UNORM))
    feature.set_camera(np.eye(4, dtype=np.float32))
    return feature, tabla


def _dibujar(gfx, feature, tabla):
    color = gfx.create_texture(
        width=SIZE,
        height=SIZE,
        format=TextureFormat.RGBA8_UNORM,
        usage=TextureUsage.RENDER_TARGET | TextureUsage.COPY_SRC,
        label="level-target",
    )
    depth = gfx.create_texture(
        width=SIZE,
        height=SIZE,
        format=TextureFormat.DEPTH32_FLOAT,
        usage=TextureUsage.RENDER_TARGET,
        label="level-depth",
    )
    tabla.sync()
    frame = gfx.begin_frame()
    assert frame is not None
    subidos = feature.extract(frame)
    render_pass = frame.render_pass(
        colors=(ColorAttachment(target=color, clear_value=(0.0, 0.0, 0.0, 1.0)),),
        depth=DepthAttachment(texture=depth),
        label="level",
    )
    feature.render(render_pass)
    render_pass.end()
    stats = frame.finish()
    return gfx.read_texture(color), stats, subidos


class TestSinHardware:
    """El reparto de slots y las guardas: lógica pura, y el CI la ejerce siempre."""

    def test_cada_submalla_conoce_su_slot(self) -> None:
        data = escena_bandas()
        mesh = import_glb(data)

        class _TablaFalsa:
            def __init__(self):
                self.n = 0

            def add(self, texture=None):
                self.n += 1
                return self.n - 1

            def set_base_color(self, slot, rgba=None): ...
            def set_pbr(self, slot, params=None): ...

        gltf, _ = parse_glb(data)
        tabla = _TablaFalsa()
        slots = register_gltf_materials(tabla, import_materials(gltf), used=mesh.materials_used)
        feature = LevelFeature.__new__(LevelFeature)
        feature._submeshes = tuple(mesh.submeshes)
        feature._slots = slots
        assert [feature.slot_of(i) for i in range(3)] == [0, 1, 2]

    def test_una_malla_sin_submallas_no_se_construye(self) -> None:
        """Sin submallas no hay rangos que dibujar, y el silencio sería peor.

        Un `MeshAsset` armado a mano sin submallas produciría una feature que
        dibuja cero y no falla — una pantalla negra sin explicación.
        """
        from engine.assets.formats import MeshAsset

        vacia = MeshAsset(
            vertices=np.zeros((3, 8), dtype=np.float32),
            indices=np.arange(3, dtype=np.uint32),
        )
        with pytest.raises(ValueError, match="submallas"):
            LevelFeature(None, vacia, None)


@pytest.fixture(scope="module")
def gfx():
    from engine.platform import Window, WindowConfig
    from engine.rhi import create_graphics_context

    with (
        Window(WindowConfig(title="test-level", width=320, height=240)) as window,
        create_graphics_context(window) as ctx,
    ):
        yield ctx


@pytest.mark.gpu
@pytest.mark.window
class TestEnLaGpu:
    def test_tres_submallas_tres_materiales_un_buffer(self, gfx) -> None:
        feature, tabla = _montar(gfx)
        data, stats, _ = _dibujar(gfx, feature, tabla)

        vistos = [_pixel(data, SIZE // 2, fila)[:3] for fila in FILAS]
        esperados = [_esperado(c) for c in COLORES_R2]
        print(
            f"{chr(10)}72 · submallas {feature.submesh_count} · draws {stats.draws} · "
            f"vistos {vistos} · esperados {esperados}"
        )
        assert stats.draws == 3, f"tres submallas tienen que ser tres draws, salieron {stats.draws}"
        for i, (visto, esperado) in enumerate(zip(vistos, esperados, strict=True)):
            assert _coincide(visto, esperado), f"banda {i}: salió {visto} y se esperaba {esperado}"
        # Y que sean tres colores DISTINTOS: tres aciertos contra los esperados
        # ya lo implican, pero sin esto una escena de tres materiales iguales
        # pasaría el bucle de arriba sin ejercer nada.
        assert len(set(vistos)) == 3, f"solo {len(set(vistos))} colores distintos: {vistos}"

    def test_sin_first_instance_las_tres_bandas_comparten_material(self, gfx) -> None:
        """El control ejecutado que justifica que el subsistema exista.

        Dibujar la malla entera de un tirón es lo único que la RHI sabía hacer
        antes de la enmienda. Pinta las tres bandas —la geometría es la misma—
        pero con el material de la instancia 0, porque el slot viaja **por
        instancia**. Sin este control, «tres colores» podría venir de cualquier
        cosa que pinte tres colores.
        """

        class _DeUnTiron(LevelFeature):
            def draw_geometry(self, render_pass) -> int:
                from engine.render.vertex import bind_geometry

                bind_geometry(render_pass, self._geometry)
                render_pass.draw_indexed(len(self._mesh.indices), instances=1)
                return 1

        feature, tabla = _montar(gfx, _DeUnTiron)
        data, stats, _ = _dibujar(gfx, feature, tabla)

        vistos = [_pixel(data, SIZE // 2, fila)[:3] for fila in FILAS]
        print(f"{chr(10)}72 control · de un tirón: draws {stats.draws} · vistos {vistos}")
        assert stats.draws == 1
        assert len(set(vistos)) == 1, (
            f"el control ya no separa: de un tirón salieron {len(set(vistos))} colores"
        )
        assert _coincide(vistos[0], _esperado(COLORES_R2[0])), (
            f"y el color que comparten es el de la instancia 0: {vistos[0]}"
        )

    def test_todos_al_slot_cero_da_un_color(self, gfx) -> None:
        """El otro sabotaje: el reparto correcto de rangos, mal el de slots."""

        class _TodoAlCero(LevelFeature):
            def slot_of(self, submesh: int) -> int:
                return 0

        feature, tabla = _montar(gfx, _TodoAlCero)
        data, stats, _ = _dibujar(gfx, feature, tabla)

        vistos = [_pixel(data, SIZE // 2, fila)[:3] for fila in FILAS]
        print(f"{chr(10)}72 sabotaje · todo al slot 0: draws {stats.draws} · vistos {vistos}")
        assert stats.draws == 3, "los rangos siguen siendo tres: el sabotaje es solo del slot"
        assert len(set(vistos)) == 1, f"el sabotaje no separó: {vistos}"

    def test_no_se_sube_geometria_por_frame(self, gfx) -> None:
        """La afirmación del diseño, medida en vez de escrita.

        El nivel entero cabe en un buffer de vértices, uno de índices y dos
        streams por instancia, **los cuatro escritos en `build`**. Lo único que
        `extract` puede subir es el uniforme de cámara: 20 floats.

        Es lo que separa este camino del de grupos instanciados, donde el coste
        no venía de los bytes sino de las llamadas — una `write_buffer` cuesta
        ~10 µs escriba 4 bytes o 12.
        """
        feature, tabla = _montar(gfx)
        _, _, subidos = _dibujar(gfx, feature, tabla)
        _, _, otra_vez = _dibujar(gfx, feature, tabla)

        print(f"{chr(10)}72 · bytes subidos por frame: {subidos} y {otra_vez}")
        assert subidos == 80, f"extract subió {subidos} B y el uniforme son 80"
        assert otra_vez == subidos, "el segundo frame subió algo distinto del primero"
        # Y que la geometría del nivel es mucho mayor que eso, o el criterio no
        # ejerce nada: 12 vértices de 32 B más 18 índices.
        assert feature._mesh.vertices.nbytes + feature._mesh.indices.nbytes > 4 * subidos

    def test_el_layout_del_caster_esta_declarado(self, gfx) -> None:
        """Sin `instance_layout`, el pase de sombra no puede construirse.

        Y ése es el comportamiento correcto: el default mudo que hubo antes
        construía el pipeline de sombra con la variante base, enlazaba tres
        streams donde la geometría tenía cinco, y la sombra salía de otra escena
        — 39,6 px de error contra una puerta de 1 px, sin que el banco lo viera.
        """
        from engine.render.vertex import BASE_LAYOUT, caster_layout

        feature, _ = _montar(gfx)
        assert caster_layout(feature) is BASE_LAYOUT
