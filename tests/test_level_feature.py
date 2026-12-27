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
from engine.render.level import SIN_MATERIAL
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
        feature._default_slot = SIN_MATERIAL
        assert [feature.slot_of(i) for i in range(3)] == [0, 1, 2]

    def test_una_submalla_sin_material_no_se_pinta_con_el_material_0(self) -> None:
        """El fallo mudo que la revision adversarial midio.

        `SLOT_POR_DEFECTO = 0` venia con el comentario «el slot 0 es blanco
        mientras nadie lo registre», y esa condicion **nunca se cumple**:
        `register_gltf_materials` le da el 0 al primer material usado. Medido por
        la revision sobre una escena de tres bandas con la del medio sin
        material: salia `(204, 25, 25)`, el color del material 0, bit a bit y sin
        un solo log. Es el caso de autoria mas comun que existe.

        Ahora no se adivina: o el llamante dice con que se pinta, o se lanza.
        """
        from engine.assets.formats import MeshAsset

        malla = MeshAsset(
            vertices=np.zeros((6, 8), dtype=np.float32),
            indices=np.arange(6, dtype=np.uint32),
            submeshes=((0, 3, 0), (3, 3, -1)),
        )
        with pytest.raises(ValueError, match="no declaran material"):
            LevelFeature(None, malla, None, (0,))

        # Y con el slot declarado, la submalla sin material lo usa.
        feature = LevelFeature.__new__(LevelFeature)
        feature._submeshes = tuple(malla.submeshes)
        feature._slots = (0,)
        feature._default_slot = 7
        assert [feature.slot_of(i) for i in range(2)] == [0, 7]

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

    def test_extract_sincroniza_la_tabla_de_materiales(self, gfx) -> None:
        """El fallo mudo que la revision adversarial midio: el nivel salia NEGRO.

        `LevelFeature.extract` no llamaba a `MaterialTable.sync()`
        —`InstancedMeshFeature` si—, asi que el buffer PBR nunca se escribia, la
        GPU lo leia a ceros y `base * material_pbr[...]` daba cero. Tres draws
        emitidos, cero excepciones, cero logs, todos los pixeles a `(0,0,0)`.

        Y este banco pasaba en verde **porque el propio banco llamaba a `sync()`
        a mano** antes de abrir el frame. Ese `sync()` externo ya no esta: si la
        feature deja de sincronizar, el resto de tests de este fichero se caen.

        Lo que ata aqui es la otra mitad: que el PRIMER frame suba la tabla y el
        segundo no. Sin la primera parte el nivel sale negro; sin la segunda,
        estariamos subiendo la tabla en cada frame sin decirlo.
        """
        feature, tabla = _montar(gfx)
        _, _, primero = _dibujar(gfx, feature, tabla)
        _, _, segundo = _dibujar(gfx, feature, tabla)
        uniforme = 80
        print(
            f"{chr(10)}72 · bytes de extract: primer frame {primero} "
            f"(uniforme {uniforme} + tabla {primero - uniforme}) · segundo {segundo}"
        )
        assert primero > uniforme, (
            "el primer frame no subio la tabla de materiales: el nivel saldria negro"
        )
        assert segundo == uniforme, (
            f"el segundo frame subio {segundo} B: la tabla se esta re-subiendo por frame"
        )

    def test_no_se_sube_geometria_por_frame(self, gfx) -> None:
        """La afirmación del diseño, medida en vez de escrita.

        El nivel entero cabe en un buffer de vértices, uno de índices y dos
        streams por instancia, **los cuatro escritos en `build`**. En régimen
        permanente lo único que `extract` sube es el uniforme de cámara: 20
        floats.

        Se mide **a partir del segundo frame** a propósito. El primero sube
        además la tabla de materiales, y eso es correcto —lo ata
        `test_extract_sincroniza_la_tabla_de_materiales`—; medir el primero
        confundiría la carga inicial con una subida por frame, que es justo la
        distinción que este brazo existe para hacer.

        Es lo que separa este camino del de grupos instanciados, donde el coste
        no venía de los bytes sino de las llamadas — una `write_buffer` cuesta
        ~10 µs escriba 4 bytes o 12.
        """
        feature, tabla = _montar(gfx)
        _, _, primero = _dibujar(gfx, feature, tabla)
        _, _, subidos = _dibujar(gfx, feature, tabla)
        _, _, otra_vez = _dibujar(gfx, feature, tabla)

        print(
            f"{chr(10)}72 · bytes de extract: carga inicial {primero} · "
            f"régimen permanente {subidos} y {otra_vez}"
        )
        assert subidos == 80, f"extract subió {subidos} B y el uniforme son 80"
        assert otra_vez == subidos, "el tercer frame subió algo distinto del segundo"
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
        from engine.render.vertex import LEVEL_LAYOUT, caster_layout

        feature, _ = _montar(gfx)
        assert caster_layout(feature) is LEVEL_LAYOUT
