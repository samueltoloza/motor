"""Banco del subsistema 39 de la Fase 12 — sombras de luces de punto.

Seis mapas en un atlas, y la conversion «direccion -> cara -> uv» escrita a mano.
Esa conversion es lo que este banco vigila con mas cuidado: equivocarla **no
lanza nada**, da sombras giradas 90 grados, y en una caja simetrica eso se ve
exactamente igual de bien que lo correcto.
"""

import math

import numpy as np
import pytest

from engine.light.ibl import cube_directions
from engine.render.point_shadow import (
    ATLAS_COLS,
    ATLAS_ROWS,
    FACES,
    PointShadowMap,
    atlas_offset_matrix,
    atlas_rects,
    atlas_viewports,
    cube_face_view_projs,
    direction_to_face_uv,
    face_direction,
    wgsl_point_shadow,
)

ANCHO, ALTO = 256, 256


class TestConvencionDeCaras:
    """La ida y la vuelta, contra la convencion ya verificada de `engine.light`."""

    def test_toda_direccion_del_cubo_vuelve_a_su_cara(self) -> None:
        """**El test que impide la sombra girada.**

        Se recorren los 384 texeles de un cubo generado por `cube_directions`
        —cuya convencion de caras esta verificada cara a cara en el banco del
        IBL— y se exige que `direction_to_face_uv` devuelva esa misma cara y un
        `(u, v)` que `face_direction` deshaga. Si las dos convenciones se
        separan, aqui se ve; en pantalla, no.
        """
        d = cube_directions(8)
        peor = 0.0
        for f in range(FACES):
            for y in range(8):
                for x in range(8):
                    dir_ = d[f, y, x]
                    face, u, v = direction_to_face_uv(dir_)
                    assert face == f, f"texel ({f},{y},{x}) se fue a la cara {face}"
                    peor = max(peor, float(np.abs(face_direction(face, u, v) - dir_).max()))
        assert peor < 1e-12, f"peor error de ida y vuelta: {peor}"

    def test_el_eje_dominante_decide_la_cara(self) -> None:
        """Sin huecos ni solapes: toda direccion tiene exactamente un eje mayor."""
        rng = np.random.default_rng(4)
        for _ in range(500):
            d = rng.normal(size=3)
            d /= np.linalg.norm(d)
            face, u, v = direction_to_face_uv(d)
            assert 0 <= face < FACES
            assert -1e-9 <= u <= 1 + 1e-9 and -1e-9 <= v <= 1 + 1e-9, (u, v)

    def test_el_centro_de_cada_cara_es_su_eje(self) -> None:
        ejes = [(0, 1), (0, -1), (1, 1), (1, -1), (2, 1), (2, -1)]
        for face, (eje, signo) in enumerate(ejes):
            d = face_direction(face, 0.5, 0.5)
            esperado = np.zeros(3)
            esperado[eje] = signo
            assert np.allclose(d, esperado), (face, d)


class TestMatricesDeCara:
    """Que el NDC de cada matriz caiga donde el muestreo lo busca."""

    def test_el_ndc_coincide_con_el_uv_del_muestreo(self) -> None:
        """**El otro test que impide la sombra girada**, y el complementario del
        anterior: aquel comprueba la conversion consigo misma, este la comprueba
        contra las matrices que de verdad dibujan el atlas. Con una sola de las
        dos mitades, una convencion coherente pero equivocada pasaria."""
        luz = np.array([1.5, -0.5, 2.0])
        M = cube_face_view_projs(luz, near=0.05, far=50.0, atlas=False)
        rng = np.random.default_rng(7)
        peor = 0.0
        for _ in range(400):
            d = rng.normal(size=3)
            d /= np.linalg.norm(d)
            p = luz + d * rng.uniform(0.5, 10.0)
            face, u, v = direction_to_face_uv(d)
            c = np.append(p, 1.0) @ M[face]
            ndc = c[:3] / c[3]
            peor = max(peor, abs(ndc[0] * 0.5 + 0.5 - u), abs(0.5 - ndc[1] * 0.5 - v))
        assert peor < 1e-9, f"peor desajuste NDC/uv: {peor}"

    def test_las_seis_caras_cubren_la_esfera(self) -> None:
        """Cada punto alrededor de la luz cae dentro del NDC de **una** cara.

        Es lo que un fov distinto de 90 grados rompe: con 89 queda una rendija
        en cada arista, y por esas doce rendijas es por donde una caja cerrada
        filtra la luz que C6 cuenta.
        """
        luz = np.zeros(3)
        M = cube_face_view_projs(luz, near=0.05, far=50.0, atlas=False)
        rng = np.random.default_rng(11)
        for _ in range(2000):
            d = rng.normal(size=3)
            d /= np.linalg.norm(d)
            p = d * 3.0
            dentro = 0
            for face in range(FACES):
                c = np.append(p, 1.0) @ M[face]
                if c[3] <= 0:
                    continue
                ndc = c[:3] / c[3]
                if -1.0 <= ndc[0] <= 1.0 and -1.0 <= ndc[1] <= 1.0 and 0.0 <= ndc[2] <= 1.0:
                    dentro += 1
            assert dentro >= 1, f"la direccion {d} no cae en ninguna cara"

    def test_mover_la_luz_mueve_las_matrices(self) -> None:
        """Si no, la luz alumbra desde un sitio y su sombra se proyecta desde
        otro, sin que nada falle."""
        a = cube_face_view_projs((0.0, 0.0, 0.0))
        b = cube_face_view_projs((3.0, 1.0, -2.0))
        assert not np.allclose(a, b)


class TestAtlasDePunto:
    def test_las_seis_celdas_cubren_el_atlas_sin_solaparse(self) -> None:
        r = atlas_rects()
        assert r.shape == (FACES, 4)
        area = float(((r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])).sum())
        assert abs(area - 1.0) < 1e-6, f"las celdas cubren {area:.4f}"

    def test_los_viewports_van_en_texeles(self) -> None:
        v = atlas_viewports(128)
        assert v.shape == (FACES, 4)
        assert v[0].tolist() == [0, 0, 128, 128]
        assert v[5].tolist() == [2 * 128, 128, 128, 128]

    @pytest.mark.parametrize("face", list(range(FACES)))
    def test_cada_cara_aterriza_en_su_celda(self, face: int) -> None:
        m = atlas_offset_matrix(face)
        rect = atlas_rects()[face]
        for ndc in ((0, 0), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            p = np.array([ndc[0], ndc[1], 0.0, 1.0], dtype=np.float32) @ m
            u, v = p[0] * 0.5 + 0.5, 0.5 - p[1] * 0.5
            assert rect[0] - 1e-6 <= u <= rect[2] + 1e-6, (face, ndc, u)
            assert rect[1] - 1e-6 <= v <= rect[3] + 1e-6, (face, ndc, v)


class TestEmpaquetado:
    class _GfxFalso:
        def create_texture(self, **kw):
            return kw

    def test_el_atlas_es_tres_por_dos(self) -> None:
        m = PointShadowMap(self._GfxFalso(), size=256)
        assert m.texture["width"] == 256 * ATLAS_COLS
        assert m.texture["height"] == 256 * ATLAS_ROWS

    def test_pack_lleva_matrices_rectangulos_y_posicion(self) -> None:
        m = PointShadowMap(self._GfxFalso(), size=64)
        m.set_position((1.0, 2.0, 3.0))
        p = m.pack()
        assert p.shape == (128,)
        assert np.allclose(p[:96], m.view_projs.reshape(96))
        assert np.allclose(p[96:120], m.rects.reshape(24))
        assert np.allclose(p[120:123], [1.0, 2.0, 3.0])
        assert p[126] == 1.0

    def test_mover_la_luz_conserva_su_near_y_su_far(self) -> None:
        """`set_position` tenía `far=50.0` fijo en la firma, así que una luz
        construida con `far=200` volvía a 50 en cuanto se movía: todo lo que
        estuviera más lejos salía del volumen de sombra y dejaba de proyectar.

        Se comprueba contra el punto, no contra las matrices: a 150 m de la luz
        con `far=200` hay que quedar DENTRO del volumen, y con 50 fuera."""
        m = PointShadowMap(self._GfxFalso(), size=64, near=0.5, far=200.0)
        m.set_position((0.0, 0.0, 0.0))
        assert np.allclose(m.view_projs, cube_face_view_projs((0.0, 0.0, 0.0), near=0.5, far=200.0))
        # Un punto a 150 m sobre +X: cae en la cara 0 y su z de recorte ha de
        # estar en [0, 1]. Con far=50 sale por encima de 1 y se recorta.
        c = np.array([150.0, 0.0, 0.0, 1.0], dtype=np.float64) @ m.view_projs[0]
        assert c[3] > 0.0 and 0.0 <= c[2] / c[3] <= 1.0, f"z_ndc={c[2] / c[3]:.4f}"

    def test_mover_la_luz_admite_cambiar_el_far(self) -> None:
        m = PointShadowMap(self._GfxFalso(), size=64, near=0.5, far=200.0)
        m.set_position((0.0, 0.0, 0.0), far=30.0)
        assert np.allclose(m.view_projs, cube_face_view_projs((0.0, 0.0, 0.0), near=0.5, far=30.0))
        # Y el cambio PERSISTE: el siguiente movimiento no vuelve a 200.
        m.set_position((1.0, 0.0, 0.0))
        assert np.allclose(m.view_projs, cube_face_view_projs((1.0, 0.0, 0.0), near=0.5, far=30.0))

    def test_apagarla_se_ve_en_el_uniforme(self) -> None:
        m = PointShadowMap(self._GfxFalso(), size=64)
        m.enabled = False
        assert m.pack()[126] == 0.0


class TestWgsl:
    def test_declara_las_seis_matrices_y_el_comparador(self) -> None:
        src = wgsl_point_shadow(group=0, binding=21)
        assert f"array<mat4x4f, {FACES}>" in src
        assert "@binding(21)" in src and "@binding(23)" in src
        assert "sampler_comparison" in src
        assert "point_shadow_face" in src

    def test_el_sabotaje_cambia_el_recorte_por_un_descarte(self) -> None:
        """Sin palanca, C6 no tendria contra que separarse."""
        assert "clamp(uv" in wgsl_point_shadow(faces_closed=True)
        assert "clamp(uv" not in wgsl_point_shadow(faces_closed=False)
        assert "return 1.0; }" in wgsl_point_shadow(faces_closed=False)

    def test_recorta_al_rectangulo_en_vez_de_descartar(self) -> None:
        """Un punto a un texel de la arista es geometria legitima de ESA cara:
        descartarlo lo daria por iluminado y abriria la rendija que C6 cuenta."""
        assert "clamp(uv" in wgsl_point_shadow()


# --- C6: la caja cerrada -----------------------------------------------------

from engine.ecs import component, f32, tag  # noqa: E402


@component
class Pos:
    xyz: tuple[f32, 3]


@tag
class Caja:
    pass


@tag
class Pared:
    pass


def _caja_cerrada(lado: float):
    """Un cubo con las normales hacia DENTRO: seis paredes que encierran la luz.

    Las normales invertidas importan por el culling: el pase de sombra dibuja
    con `CullMode.NONE`, asi que la caja tapa igual, pero la escena si las usa
    para iluminar. Con las normales hacia fuera, las paredes vistas desde fuera
    darian `N.L < 0` y saldrian negras **aunque la sombra fallara**, que es el
    banco eligiendo el caso donde su propio defecto es invisible.
    """
    from engine.render import MeshData

    h = lado * 0.5
    verts, idx = [], []
    caras = (
        ((1, 0, 0), (0, 0, 1), (0, 1, 0)),
        ((-1, 0, 0), (0, 0, -1), (0, 1, 0)),
        ((0, 1, 0), (1, 0, 0), (0, 0, 1)),
        ((0, -1, 0), (1, 0, 0), (0, 0, -1)),
        ((0, 0, 1), (-1, 0, 0), (0, 1, 0)),
        ((0, 0, -1), (1, 0, 0), (0, 1, 0)),
    )
    for n, a, b in caras:
        n_a, a_a, b_a = (np.array(v, dtype=np.float64) for v in (n, a, b))
        base = len(verts)
        for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = n_a * h + a_a * (sa * h) + b_a * (sb * h)
            # La normal apunta hacia el centro: es una habitacion, no un objeto.
            verts.append([*p, *(-n_a), (sa + 1) * 0.5, (sb + 1) * 0.5])
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return MeshData(
        vertices=np.asarray(verts, dtype=np.float32),
        indices=np.asarray(idx, dtype=np.uint32),
    )


def _pared_fuera(lado: float):
    """Un plano grande FUERA de la caja, que es donde se cuenta la fuga.

    Sin el, «fuera de la caja» no tiene geometria y la fuga no tendria donde
    verse: la imagen saldria negra pasara lo que pasara, y C6 lo aprobaria todo.
    """
    from engine.render import MeshData

    v = np.zeros((4, 8), dtype=np.float32)
    v[:, :3] = [(-lado, 0, -lado), (lado, 0, -lado), (lado, 0, lado), (-lado, 0, lado)]
    v[:, 4] = 1.0
    v[:, 6:8] = [(0, 0), (1, 0), (1, 1), (0, 1)]
    return MeshData(vertices=v, indices=np.array([0, 2, 1, 0, 3, 2], dtype=np.uint32))


def _escena_c6(*, con_sombra: bool, fov=None, faces_closed: bool = True) -> np.ndarray:
    """Luz dentro de una caja cerrada, camara fuera mirando el suelo de alrededor."""
    import engine.render.instanced as inst
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.light import Light, LightKind
    from engine.platform import WindowConfig
    from engine.render import (
        InstancedMeshFeature,
        MeshGroup,
        PointShadowFeature,
        PointShadowMap,
        TonemapFeature,
        look_to,
        perspective,
    )
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="c6", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="c6", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    shader_previo = inst.SHADER
    if not faces_closed:
        inst.SHADER = inst._shader(point_faces_closed=False)
    try:
        mapa = (
            PointShadowMap(engine.gfx, size=512, near=0.05, far=40.0, fov=fov)
            if con_sombra
            else None
        )
        if mapa is not None:
            mapa.set_position((0.0, 1.0, 0.0), near=0.05, far=40.0)
        escena = InstancedMeshFeature(
            engine.gfx,
            [
                MeshGroup(mesh=_caja_cerrada(4.0), tag=Caja),
                MeshGroup(mesh=_pared_fuera(40.0), tag=Pared),
            ],
            Pos,
            point_shadow=mapa,
        )
        escena.lights.clear()
        escena.lights.ambient = (0.0, 0.0, 0.0)
        # UNA luz de punto, dentro de la caja, con alcance de sobra para salir.
        escena.lights.add(
            Light(
                kind=LightKind.POINT,
                position=(0.0, 1.0, 0.0),
                color=(1.0, 1.0, 1.0),
                intensity=60.0,
                range=40.0,
            )
        )
        ojo = np.array([9.0, 7.0, 9.0], dtype=np.float32)
        fwd = -ojo / np.linalg.norm(ojo)
        vista = look_to(ojo, fwd, np.array([0.0, 1.0, 0.0], dtype=np.float32))
        escena.set_camera(
            vista @ perspective(math.radians(55.0), ANCHO / ALTO, 0.1, 100.0), eye=ojo, view=vista
        )
        if mapa is not None:
            engine.add_feature(PointShadowFeature(engine.gfx, escena, mapa))
        engine.add_feature(escena)
        engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

        def poblar(world) -> None:
            world.spawn(Pos(xyz=(0.0, 1.0, 0.0)), Caja())
            world.spawn(Pos(xyz=(0.0, -1.2, 0.0)), Pared())

        engine.start(scene=poblar)
        for _ in range(3):
            engine.step(1 / 60, tick=True)
        return engine.scene_target.read().astype(np.float64)
    finally:
        inst.SHADER = shader_previo
        engine.close()


def _texeles_fuera(img: np.ndarray, umbral_niveles: float = 2.0) -> int:
    """Cuantos texeles del suelo de alrededor superan el umbral, en niveles/255.

    Se mide sobre el suelo EXTERIOR, no sobre la caja: la caja por dentro esta
    iluminada por definicion, y contarla mediria lo contrario de lo que C6 pide.
    La caja ocupa el centro de la imagen; se excluye con un margen generoso.
    """
    r = img[:, :, 0]
    mascara = np.ones(r.shape, dtype=bool)
    mascara[40:216, 40:216] = False
    return int((r[mascara] * 255.0 > umbral_niveles).sum())


def _luz_dentro(img: np.ndarray) -> float:
    """Luminancia media DENTRO de la caja, en niveles de 255.

    Es la mitad que a C6 le faltaba. El criterio contaba téxeles iluminados
    **fuera** de la caja, así que una implementación que devolviera «todo en
    sombra» daba cero y lo pasaba: la revisión adversarial lo demostró
    sustituyendo `textureSampleCompare` por `0.0` —conservando struct, bindings,
    las seis matrices y el recorte— y **los dos tests seguían verdes**.

    Medido: el camino sano ilumina el interior a **15,4 niveles** y el mutante
    ciego a **0,0**.
    """
    return float(img[100:156, 100:156, 0].mean() * 255.0)


@pytest.mark.gpu
@pytest.mark.window
class TestC6:
    """**Criterio C6 de la Fase 12.** Las sombras de punto cierran.

    Una luz dentro de una caja cerrada ilumina **<= 4 texeles** por encima de 2
    niveles de 255 fuera de ella. El umbral no es «ni un solo texel» y el diseno
    dice por que: el sesgo de sombra filtra siempre algo en HDR, asi que el cero
    absoluto seria infalsable en el camino sano.
    """

    UMBRAL_TEXELES = 4
    #: Luminancia mínima dentro de la caja, en niveles de 255. **Es la guarda
    #: contra una sombra que lo apaga todo**: sin ella, «no sale luz fuera» lo
    #: cumple igual de bien una caja bien cerrada que un shader que devuelve
    #: negro. Medido: sano 15,4 niveles, mutante ciego 0,0.
    UMBRAL_DENTRO = 5.0

    def test_la_caja_cerrada_no_deja_salir_la_luz(self, capsys) -> None:
        imagen = _escena_c6(con_sombra=True)
        con = _texeles_fuera(imagen)
        dentro = _luz_dentro(imagen)
        sin = _texeles_fuera(_escena_c6(con_sombra=False))
        with capsys.disabled():
            print(
                f"\nC6 - luz de punto dentro de una caja cerrada, atlas 3x2 de 512\n"
                f"  texeles fuera por encima de 2 niveles: {con} (umbral {self.UMBRAL_TEXELES})\n"
                f"  luz DENTRO de la caja: {dentro:.3f} niveles (minimo {self.UMBRAL_DENTRO})\n"
                f"  control SIN sombra de punto: {sin} texeles"
            )
        # El control primero: si sin sombra tampoco se ilumina nada, la escena
        # no esta midiendo nada y el criterio lo pasaria un motor apagado.
        assert sin > 1000, f"sin sombra solo se iluminan {sin} texeles: la escena no arbitra"
        # **La guarda de falso-negro, antes que el recuento.** Un shader que
        # apague la luz entera pasa el recuento de fuera con un cero perfecto.
        assert dentro >= self.UMBRAL_DENTRO, (
            f"la caja esta a {dentro:.3f} niveles por dentro: la sombra no cierra, apaga"
        )
        assert con <= self.UMBRAL_TEXELES, f"{con} texeles iluminados fuera de la caja"

    def test_la_rendija_se_abre_al_quitar_el_recorte(self, capsys) -> None:
        """**El sabotaje declarado, y los tres numeros que dicen por que.**

        Hicieron falta tres intentos, y los tres estan medidos porque juntos
        explican que es lo que cierra la caja:

        | sabotaje | texeles fuera |
        |---|---|
        | recortar medio texel cada cara | **0** |
        | fov de 80 grados, con recorte  | **0** |
        | fov de 88 grados, SIN recorte  | **390** |

        O sea: lo que cierra la caja es el `clamp` al rectangulo de la cara, no
        que las caras midan exactamente 90 grados. Con recorte, el sistema
        aguanta incluso un fov de 80; sin recorte y con las caras desajustadas,
        se abre una rendija en cada una de las doce aristas.

        Un sabotaje que no separa no es un sabotaje, asi que los dos primeros no
        se quedan como test — se quedan como el motivo de que el tercero sea
        este.
        """
        roto = _texeles_fuera(
            _escena_c6(con_sombra=True, fov=math.radians(88.0), faces_closed=False)
        )
        sano = _texeles_fuera(_escena_c6(con_sombra=True))
        con_recorte = _texeles_fuera(_escena_c6(con_sombra=True, fov=math.radians(80.0)))
        with capsys.disabled():
            print(
                f"\nC6/sabotaje - fov 88 y descartar en vez de recortar: "
                f"{roto} texeles fuera\n"
                f"  camino sano: {sano} texeles\n"
                f"  control: fov 80 CON recorte: {con_recorte} texeles "
                f"(el recorte aguanta solo)"
            )
        assert roto > self.UMBRAL_TEXELES, (
            f"el sabotaje solo deja escapar {roto} texeles: C6 no arbitraria"
        )
        assert con_recorte <= self.UMBRAL_TEXELES, (
            "con recorte y fov 80 deberia seguir cerrada: es lo que demuestra "
            "que el recorte es la defensa"
        )
