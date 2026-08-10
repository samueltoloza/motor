"""Banco del subsistema 38 de la Fase 12 — cascadas de sombra.

Lo que las cascadas compran es resolución donde se mira, y lo que pueden romper
es la **continuidad**: dos mapas distintos redondean el mismo punto a téxeles de
tamaños distintos, y la diferencia aparece de golpe en una línea que cruza la
pantalla. Ese es el defecto que C5 mide, y por eso el criterio no es «se ve
bien» sino un salto de luminancia acotado en niveles de 255.
"""

import math

import numpy as np
import pytest

from engine.render.cascades import (
    DEFAULT_BLEND,
    MAX_CASCADES,
    atlas_grid,
    atlas_offset_matrix,
    atlas_rects,
    atlas_viewports,
    bounding_sphere,
    cascade_splits,
    cascade_view_projs,
    frustum_corners,
)

ANCHO, ALTO = 320, 240
NEAR, FAR = 0.5, 120.0
LUZ = (-0.35, -0.86, -0.37)


class TestReparto:
    """El reparto de tramos, sin GPU."""

    def test_el_ultimo_corte_es_el_final_del_tronco(self) -> None:
        """Si no, hay un anillo lejano sin ninguna cascada que lo cubra: sombra
        que desaparece al alejarse, y ningún error."""
        for n in range(1, MAX_CASCADES + 1):
            s = cascade_splits(0.1, 100.0, n)
            assert len(s) == n
            assert abs(float(s[-1]) - 100.0) < 1e-3

    def test_los_cortes_crecen(self) -> None:
        s = cascade_splits(0.5, 120.0, 4)
        assert np.all(np.diff(s) > 0), s

    def test_la_mezcla_queda_entre_sus_dos_extremos(self) -> None:
        """La razón de ser de `lambda_`, con los números que la justifican.

        Medido con near 0,1 y far 100: el logarítmico puro pone el primer corte
        en **0,56** —un tramo que no cubre ni la primera habitación— y el
        uniforme en **25,1**, que gasta el mapa cercano en nada.
        """
        log = cascade_splits(0.1, 100.0, 4, lambda_=1.0)
        uni = cascade_splits(0.1, 100.0, 4, lambda_=0.0)
        mix = cascade_splits(0.1, 100.0, 4, lambda_=0.75)
        assert float(log[0]) < float(mix[0]) < float(uni[0])
        assert float(log[0]) < 1.0 and float(uni[0]) > 20.0

    @pytest.mark.parametrize("bad", [0, MAX_CASCADES + 1, -1])
    def test_el_numero_de_cascadas_se_valida(self, bad: int) -> None:
        with pytest.raises(ValueError, match="cascadas"):
            cascade_splits(0.1, 100.0, bad)

    def test_un_tronco_invalido_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="tronco"):
            cascade_splits(10.0, 1.0, 2)


class TestEnvolvente:
    """Las esquinas del tronco y su esfera."""

    def test_las_esquinas_cubren_el_tramo(self) -> None:
        c = frustum_corners(
            eye=(0, 0, 0),
            forward=(0, 0, -1),
            up=(0, 1, 0),
            fov_y=math.radians(60),
            aspect=1.0,
            near=1.0,
            far=10.0,
        )
        assert c.shape == (8, 3)
        # Cuatro esquinas a z = −1 y cuatro a z = −10.
        assert sorted(np.round(np.unique(c[:, 2]), 6)) == [-10.0, -1.0]
        # A 60° y aspecto 1, la media altura a distancia 1 es tan(30°).
        assert abs(float(np.abs(c[:4, 1]).max()) - math.tan(math.radians(30))) < 1e-9

    def test_la_esfera_contiene_todas_las_esquinas(self) -> None:
        c = frustum_corners(
            eye=(3, 2, 1),
            forward=(0.3, -0.2, -0.9),
            up=(0, 1, 0),
            fov_y=math.radians(50),
            aspect=1.777,
            near=2.0,
            far=30.0,
        )
        centro, radio = bounding_sphere(c)
        assert float(np.linalg.norm(c - centro, axis=1).max()) <= radio + 1e-9

    def test_la_esfera_no_depende_del_giro_de_la_camara(self) -> None:
        """**Por esto la envolvente es una esfera y no una caja ajustada.**

        La caja mínima es más apretada —más resolución— pero cambia de tamaño al
        girar la cámara, y con ella cambia el téxel: el borde de la sombra
        hierve mientras uno mira alrededor, sin que nada falle. La esfera de un
        tronco depende solo de su forma, no de hacia dónde apunta.
        """
        radios = []
        for angulo in np.linspace(0.0, 2.0 * math.pi, 16, endpoint=False):
            fwd = (math.cos(angulo), -0.3, math.sin(angulo))
            _, r = bounding_sphere(
                frustum_corners(
                    eye=(0, 5, 0),
                    forward=fwd,
                    up=(0, 1, 0),
                    fov_y=math.radians(60),
                    aspect=1.5,
                    near=1.0,
                    far=20.0,
                )
            )
            radios.append(r)
        assert (max(radios) - min(radios)) / max(radios) < 1e-9, radios

    def test_up_paralelo_a_forward_se_rechaza(self) -> None:
        with pytest.raises(ValueError, match="paralelo"):
            frustum_corners(
                eye=(0, 0, 0),
                forward=(0, 1, 0),
                up=(0, 1, 0),
                fov_y=1.0,
                aspect=1.0,
                near=1.0,
                far=2.0,
            )


class TestAtlas:
    """La rejilla del atlas y su matriz de colocación."""

    @pytest.mark.parametrize(
        ("n", "esperado"), [(1, (1, 1)), (2, (2, 1)), (3, (2, 2)), (4, (2, 2))]
    )
    def test_la_rejilla(self, n: int, esperado: tuple[int, int]) -> None:
        assert atlas_grid(n) == esperado

    def test_los_rectangulos_no_se_solapan_y_cubren_el_atlas(self) -> None:
        r = atlas_rects(4)
        assert r.shape == (4, 4)
        area = float(((r[:, 2] - r[:, 0]) * (r[:, 3] - r[:, 1])).sum())
        assert abs(area - 1.0) < 1e-6, f"los cuadrantes cubren {area:.4f} del atlas"

    def test_una_cascada_ocupa_el_atlas_entero(self) -> None:
        """El camino de la Fase 10 tiene que quedar bit a bit como estaba: un
        mapa, sin offset y sin recorte."""
        assert np.allclose(atlas_rects(1), [[0.0, 0.0, 1.0, 1.0]])
        assert np.allclose(atlas_offset_matrix(0, 1), np.eye(4))

    def test_los_viewports_van_en_texeles(self) -> None:
        v = atlas_viewports(4, 512)
        assert v.tolist() == [
            [0, 0, 512, 512],
            [512, 0, 512, 512],
            [0, 512, 512, 512],
            [512, 512, 512, 512],
        ]

    @pytest.mark.parametrize("i", [0, 1, 2, 3])
    def test_cada_cascada_aterriza_en_su_cuadrante(self, i: int) -> None:
        """**El test de la Y**, que es donde esto se rompe en silencio.

        El NDC crece hacia arriba y la V de textura hacia abajo. Invertirlo no
        da ningún error: da la cascada lejana leyendo el mapa de la cercana, que
        sobre una escena plana se ve como una sombra correcta con el borde en
        otro sitio.
        """
        m = atlas_offset_matrix(i, 4)
        rect = atlas_rects(4)[i]
        # Las cuatro esquinas del NDC de la cascada, más su centro.
        for ndc in ((0, 0), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            p = np.array([ndc[0], ndc[1], 0.0, 1.0], dtype=np.float32) @ m
            u, v = p[0] * 0.5 + 0.5, 0.5 - p[1] * 0.5
            assert rect[0] - 1e-6 <= u <= rect[2] + 1e-6, (i, ndc, u)
            assert rect[1] - 1e-6 <= v <= rect[3] + 1e-6, (i, ndc, v)


class TestMatricesDeCascada:
    def test_devuelve_una_matriz_por_cascada_y_sus_cortes(self) -> None:
        mats, splits = cascade_view_projs(
            LUZ,
            eye=(0, 2, 10),
            forward=(0, -0.15, -1),
            up=(0, 1, 0),
            fov_y=math.radians(60),
            aspect=ANCHO / ALTO,
            near=NEAR,
            far=FAR,
            count=4,
        )
        assert mats.shape == (4, 4, 4) and splits.shape == (4,)
        assert np.all(np.isfinite(mats))

    def test_las_cascadas_lejanas_cubren_mas_mundo(self) -> None:
        """El control que distingue «hay cuatro matrices» de «hay cuatro
        cascadas». Si todas cubrieran lo mismo, el reparto no serviría de nada y
        la imagen saldría idéntica a la de una sola."""
        radios = []
        inicio = NEAR
        for corte in cascade_splits(NEAR, FAR, 4):
            _, r = bounding_sphere(
                frustum_corners(
                    eye=(0, 2, 10),
                    forward=(0, -0.15, -1),
                    up=(0, 1, 0),
                    fov_y=math.radians(60),
                    aspect=ANCHO / ALTO,
                    near=inicio,
                    far=float(corte),
                )
            )
            radios.append(r)
            inicio = float(corte)
        assert np.all(np.diff(radios) > 0), radios
        assert radios[-1] > 4.0 * radios[0], radios


class TestWgsl:
    """El WGSL de sombra, como texto."""

    def test_declara_las_cuatro_matrices_y_los_cortes(self) -> None:
        from engine.render.shadow import shadow_wgsl

        src = shadow_wgsl()
        assert f"array<mat4x4f, {MAX_CASCADES}>" in src
        assert "splits: vec4f" in src
        assert "shadow_cascade_of" in src

    def test_la_banda_de_mezcla_esta_en_el_shader(self) -> None:
        """Sin `mix` entre cascadas no hay transición, y C5 no tendría nada que
        medir salvo el propio ruido."""
        from engine.render.shadow import shadow_wgsl

        src = shadow_wgsl()
        assert "shadow.blend" in src and "mix(f, shadow_sample_cascade" in src

    def test_recorta_el_muestreo_al_cuadrante(self) -> None:
        """Sin esto, un punto fuera del cuadrante de su cascada lee el vecino."""
        from engine.render.shadow import shadow_wgsl

        assert "shadow_rect_at" in shadow_wgsl()


class TestEmpaquetado:
    """`ShadowMap.pack`, sin GPU: la aritmética del uniforme."""

    class _GfxFalso:
        """Lo mínimo que `ShadowMap` toca. No hay GPU en esta clase."""

        def create_texture(self, **kw):
            return kw

    def test_una_cascada_deja_el_uniforme_como_la_fase_10(self) -> None:
        from engine.render.shadow import ShadowMap

        m = ShadowMap(self._GfxFalso(), size=64)
        m.view_proj = np.arange(16, dtype=np.float32).reshape(4, 4)
        p = m.pack()
        assert np.allclose(p[:16], np.arange(16))
        assert np.allclose(p[64:68], [0.0, 0.0, 1.0, 1.0])  # el atlas entero
        assert p[87] == 1.0  # count
        assert p[80] > 1e30  # el corte de la única cascada: infinito práctico

    def test_los_cortes_sobrantes_no_quedan_a_cero(self) -> None:
        """Un cero ahí mandaría todo a la última cascada el día que alguien suba
        el número sin recalcular. Es una bomba silenciosa, no un error."""
        from engine.render.shadow import ShadowMap

        m = ShadowMap(self._GfxFalso(), size=64, cascades=2)
        m.set_cascades(
            np.stack([np.eye(4, dtype=np.float32)] * 2), np.array([5.0, 50.0], np.float32)
        )
        p = m.pack()
        assert p[80] == 5.0 and p[81] == 50.0
        assert p[82] > 1e30 and p[83] > 1e30

    def test_el_numero_de_matrices_tiene_que_cuadrar(self) -> None:
        from engine.render.shadow import ShadowMap

        m = ShadowMap(self._GfxFalso(), size=64, cascades=3)
        with pytest.raises(ValueError, match="matrices"):
            m.set_cascades(
                np.stack([np.eye(4, dtype=np.float32)] * 2), np.array([1.0, 2.0], np.float32)
            )

    def test_el_atlas_crece_con_las_cascadas(self) -> None:
        from engine.render.shadow import ShadowMap

        assert ShadowMap(self._GfxFalso(), size=512, cascades=1).texture["width"] == 512
        assert ShadowMap(self._GfxFalso(), size=512, cascades=2).texture["width"] == 1024
        assert ShadowMap(self._GfxFalso(), size=512, cascades=2).texture["height"] == 512
        assert ShadowMap(self._GfxFalso(), size=512, cascades=4).texture["height"] == 1024

    def test_blend_por_omision_no_es_cero(self) -> None:
        """A 0 hay costura. Que el defecto sea 0 sería enviar el sabotaje."""
        assert DEFAULT_BLEND > 0.0


# --- Escena de GPU compartida por los bancos de integración -------------------

from engine.ecs import component, f32, tag  # noqa: E402


@component
class Pos:
    xyz: tuple[f32, 3]


@tag
class Suelo:
    pass


@tag
class Oclusor:
    pass


def _plano(lado: float):
    """Suelo en y=0, normal +Y. El winding es antihorario visto desde ARRIBA.

    Al revés no da error: el suelo desaparece por culling y la escena queda con
    los oclusores flotando sobre negro, que es exactamente lo que le pasó a la
    primera versión de este banco — y sin suelo no hay superficie continua sobre
    la que medir una costura.
    """
    from engine.render import MeshData

    v = np.zeros((4, 8), dtype=np.float32)
    v[:, :3] = [(-lado, 0, -lado), (lado, 0, -lado), (lado, 0, lado), (-lado, 0, lado)]
    v[:, 4] = 1.0
    v[:, 6:8] = [(0, 0), (1, 0), (1, 1), (0, 1)]
    return MeshData(vertices=v, indices=np.array([0, 2, 1, 0, 3, 2], dtype=np.uint32))


OJO = np.array([0.0, 2.5, 14.0], dtype=np.float32)
FWD = np.array([0.0, -0.16, -1.0], dtype=np.float32)
UP = np.array([0.0, 1.0, 0.0], dtype=np.float32)
FOV = math.radians(55.0)


def _escena(*, cascades: int, blend: float, size: int = 512):
    """Suelo grande con oclusores repartidos en profundidad y en anchura.

    Repartidos en las DOS direcciones a propósito: con los oclusores solo en el
    eje central, la frontera entre cascadas cruza pantalla por una zona sin
    sombra, y una costura en el borde de sombra no tendría dónde aparecer.
    """
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.ecs import World
    from engine.light import Light, LightKind
    from engine.platform import WindowConfig
    from engine.render import (
        InstancedMeshFeature,
        MeshGroup,
        ShadowMap,
        ShadowMapFeature,
        TonemapFeature,
        cube_mesh,
        look_to,
        perspective,
    )
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="c5", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="c5", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    mapa = ShadowMap(engine.gfx, size=size, cascades=cascades, blend=blend)
    mats, splits = cascade_view_projs(
        LUZ,
        eye=OJO,
        forward=FWD,
        up=UP,
        fov_y=FOV,
        aspect=ANCHO / ALTO,
        near=NEAR,
        far=FAR,
        count=cascades,
    )
    mapa.set_cascades(mats, splits)
    escena = InstancedMeshFeature(
        engine.gfx,
        [MeshGroup(mesh=_plano(90.0), tag=Suelo), MeshGroup(mesh=cube_mesh(), tag=Oclusor)],
        Pos,
        shadow=mapa,
    )
    escena.lights.clear()
    escena.lights.ambient = (0.05, 0.05, 0.05)
    escena.lights.add(
        Light(kind=LightKind.DIRECTIONAL, direction=LUZ, color=(1.0, 1.0, 1.0), intensity=1.0)
    )
    vista = look_to(OJO, FWD, UP)
    escena.set_camera(vista @ perspective(FOV, ANCHO / ALTO, NEAR, FAR), eye=OJO, view=vista)
    engine.add_feature(ShadowMapFeature(engine.gfx, escena, mapa))
    engine.add_feature(escena)
    engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

    def poblar(world: World) -> None:
        world.spawn(Pos(xyz=(0.0, 0.0, 0.0)), Suelo())
        for z in (8.0, 2.0, -6.0, -18.0, -34.0, -55.0, -80.0):
            for x in (-24.0, -12.0, -4.0, 0.0, 4.0, 12.0, 24.0):
                world.spawn(Pos(xyz=(x, 1.0, z)), Oclusor())

    engine.start(scene=poblar)
    for _ in range(3):
        engine.step(1 / 60, tick=True)
    return engine, mapa


@pytest.mark.gpu
@pytest.mark.window
class TestAtlasEnGpu:
    """Que cada cascada se dibuje en SU cuadrante. Es la decisión del atlas."""

    @pytest.mark.skip(
        reason="la RHI no lee texturas de profundidad: wgpu-py 0.31 no expone el "
        "aspecto depth-only. DEUDA DECLARADA del subsistema 38 — el atlas se "
        "verifica hoy por su efecto en la imagen y no leyendo sus cuadrantes."
    )
    def test_las_cuatro_cascadas_ocupan_sus_cuadrantes(self) -> None:
        """Lo que este test comprobaría si se pudiera leer el atlas.

        Que cada cuadrante tenga geometría escrita y que no todos tengan la
        misma ocupación: si el offset de atlas no se aplicara, las cuatro
        cascadas dibujarían encima y tres cuadrantes quedarían vacíos; si
        faltara el scissor, la ocupación saldría idéntica en todos.

        Se deja escrito y saltado, no borrado: un banco que no se puede correr
        hoy pero dice qué mediría es una deuda; borrarlo es fingir que la
        verificación no hacía falta.
        """

    def test_cuatro_cascadas_no_dan_la_imagen_de_una(self) -> None:
        """El control que separa «hay cuatro matrices» de «hay cuatro cascadas».

        Si las cascadas no llegaran al shader —uniforme mal empaquetado, cortes a
        cero, `count` sin escribir— la imagen saldría idéntica a la de una sola
        cascada y todo lo demás de este fichero seguiría en verde.
        """
        e1, _ = _escena(cascades=1, blend=0.0)
        try:
            una = e1.scene_target.read().astype(np.float64)
        finally:
            e1.close()
        e4, _ = _escena(cascades=4, blend=DEFAULT_BLEND)
        try:
            cuatro = e4.scene_target.read().astype(np.float64)
        finally:
            e4.close()
        distintos = int((np.abs(una - cuatro).max(axis=2) > 1e-6).sum())
        assert distintos > 100, f"solo {distintos} píxeles cambian: las cascadas no llegan"


# --- C5: la costura entre cascadas -------------------------------------------

C5_ANCHO, C5_ALTO = 320, 240
C5_NEAR, C5_FAR = 0.5, 200.0
C5_LUZ = (-0.30, -0.35, -0.89)  # rasante: maximiza el error de profundidad por texel
C5_OJO = np.array([0.0, 12.0, 0.0], dtype=np.float32)
C5_FWD = np.array([0.0, -0.5736, -0.8192], dtype=np.float32)
C5_FOV = math.radians(55.0)
C5_MAPA = 256


def _filas_de_frontera(cortes) -> list[int]:
    """Fila de pantalla donde el suelo alcanza cada corte de cascada.

    Se recorre **de abajo arriba**: en una camara que mira al suelo, la fila 0
    es lo mas LEJANO. Al reves, la busqueda encuentra siempre la fila 0 y las
    tres fronteras salen en el mismo sitio, que fue literalmente el primer
    resultado de este banco antes de mirarlo con cuidado.
    """
    f = C5_FWD / np.linalg.norm(C5_FWD)
    r = np.cross(f, np.array([0.0, 1.0, 0.0]))
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    half_tan = math.tan(C5_FOV * 0.5)
    filas = []
    for corte in cortes:
        for y in range(C5_ALTO - 1, -1, -1):
            d = f + u * ((1.0 - 2.0 * (y + 0.5) / C5_ALTO) * half_tan)
            if d[1] >= -1e-6:
                continue
            p = C5_OJO + d * (-C5_OJO[1] / d[1])
            if float(np.dot(p - C5_OJO, f)) >= corte:
                filas.append(y)
                break
    return filas


def _suelo_con_cascadas(*, blend: float, depth_fixed=None) -> np.ndarray:
    """Un suelo plano y NADA mas, bajo luz rasante y cuatro cascadas.

    Sin oclusores a proposito: C5 mide sobre **superficie plana continua**, y un
    borde de sombra dentro del encuadre daria saltos de luminancia legitimos que
    tapan el que se busca. Con solo el suelo, cualquier salto es artefacto.
    """
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.light import Light, LightKind
    from engine.platform import WindowConfig
    from engine.render import (
        InstancedMeshFeature,
        MeshGroup,
        ShadowMap,
        ShadowMapFeature,
        TonemapFeature,
        look_to,
        perspective,
    )
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="c5", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="c5", width=C5_ANCHO, height=C5_ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    try:
        mapa = ShadowMap(engine.gfx, size=C5_MAPA, cascades=4, blend=blend, normal_bias=0.0)
        mats, splits = cascade_view_projs(
            C5_LUZ,
            eye=C5_OJO,
            forward=C5_FWD,
            up=(0.0, 1.0, 0.0),
            fov_y=C5_FOV,
            aspect=C5_ANCHO / C5_ALTO,
            near=C5_NEAR,
            far=C5_FAR,
            count=4,
            depth_fixed=depth_fixed,
        )
        mapa.set_cascades(mats, splits)
        escena = InstancedMeshFeature(
            engine.gfx, [MeshGroup(mesh=_plano(200.0), tag=Suelo)], Pos, shadow=mapa
        )
        escena.lights.clear()
        escena.lights.ambient = (0.0, 0.0, 0.0)
        escena.lights.add(
            Light(kind=LightKind.DIRECTIONAL, direction=C5_LUZ, color=(1, 1, 1), intensity=1.0)
        )
        vista = look_to(C5_OJO, C5_FWD, np.array([0.0, 1.0, 0.0], dtype=np.float32))
        escena.set_camera(
            vista @ perspective(C5_FOV, C5_ANCHO / C5_ALTO, C5_NEAR, C5_FAR),
            eye=C5_OJO,
            view=vista,
        )
        engine.add_feature(ShadowMapFeature(engine.gfx, escena, mapa))
        engine.add_feature(escena)
        engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))
        engine.start(scene=lambda w: w.spawn(Pos(xyz=(0.0, 0.0, 0.0)), Suelo()))
        for _ in range(3):
            engine.step(1 / 60, tick=True)
        return engine.scene_target.read().astype(np.float64)
    finally:
        engine.close()


def _niveles_en_frontera(img: np.ndarray) -> tuple[float, float]:
    """Salto de luminancia en las fronteras y el ruido del resto, en niveles/255.

    El perfil es la **media por fila**: promediar las 320 columnas hunde el
    moteado del acne —que es aleatorio— y deja el escalon sistematico, que es lo
    que una costura es. Medir pixel a pixel mediria el moteado.
    """
    perfil = img[:, :, 0].mean(axis=1)
    saltos = np.abs(np.diff(perfil))
    filas = _filas_de_frontera(cascade_splits(C5_NEAR, C5_FAR, 4))
    cerca = set()
    for f in filas:
        cerca.update(k for k in range(f - 2, f + 2) if 0 <= k < len(saltos))
    resto = [s for k, s in enumerate(saltos) if k not in cerca]
    en_frontera = max((saltos[k] for k in cerca), default=0.0)
    return float(en_frontera) * 255.0, float(np.percentile(resto, 99)) * 255.0


@pytest.mark.gpu
@pytest.mark.window
class TestC5:
    """**Criterio C5 de la Fase 12.** Las cascadas no tienen costura.

    Salto de luminancia <= **2 niveles de 255** en la frontera, sobre superficie
    plana continua, con el ruido del propio camino sano publicado.

    **Por que la escena es esta y no otra, medido.** La primera version —suelo
    con oclusores y el mapa de 1024— daba **0,0 niveles con banda de mezcla y
    0,0 sin ella**: los dos brazos en cero, o sea un criterio que aprobaria
    igual un sistema roto. La causa no era el banco: es que esta implementacion
    **es inmune al acne diferencial por construccion**. El sesgo se aplica en el
    espacio normalizado de la caja de luz, y como la caja mide `2*radio*margen`
    mientras el texel mide `2*radio/size`, su cociente vale `1/(size*margen)`
    —**independiente del radio**—, asi que las cuatro cascadas tienen el mismo
    sesgo efectivo y no hay escalon que ver.

    Lo que hace medible al criterio es **romper esa invariante**: con la caja de
    profundidad fija, el sesgo efectivo va de 2,767e-04 a 3,615e-03 entre la
    primera cascada y la cuarta —13x—, la lejana cria acne mientras la cercana
    esta limpia, y la frontera se convierte en un escalon. Ese es el sabotaje.
    """

    UMBRAL = 2.0

    def test_el_camino_sano_no_tiene_costura(self, capsys) -> None:
        frontera, ruido = _niveles_en_frontera(_suelo_con_cascadas(blend=DEFAULT_BLEND))
        with capsys.disabled():
            print(
                f"\nC5 - suelo plano, 4 cascadas, mapa {C5_MAPA}, luz rasante\n"
                f"  salto en la frontera: {frontera:.3f} niveles de 255 (umbral {self.UMBRAL})\n"
                f"  ruido del propio camino sano (p99 fuera de la frontera): {ruido:.3f} niveles"
            )
        assert frontera <= self.UMBRAL, f"{frontera:.3f} niveles en la frontera"

    def test_romper_la_invariante_sin_mezcla_si_deja_costura(self, capsys) -> None:
        """El sabotaje, sin el cual el umbral de 2 niveles no arbitraria nada."""
        roto, _ = _niveles_en_frontera(_suelo_con_cascadas(blend=0.0, depth_fixed=400.0))
        sano, _ = _niveles_en_frontera(_suelo_con_cascadas(blend=DEFAULT_BLEND))
        with capsys.disabled():
            print(
                f"\nC5/sabotaje - caja de profundidad FIJA y sin banda de mezcla\n"
                f"  salto en la frontera: {roto:.3f} niveles (camino sano: {sano:.3f})\n"
                f"  separacion: {roto / max(sano, 1e-9):.1f}x"
            )
        assert roto > self.UMBRAL, f"el sabotaje solo llega a {roto:.3f} niveles: C5 no arbitraria"
        assert roto > 5.0 * sano, f"sabotaje {roto:.3f} contra sano {sano:.3f}"

    def test_la_mezcla_reparte_el_escalon(self, capsys) -> None:
        """Con costura que quitar, la banda la reparte. Es lo que `blend` compra,
        y sin este test el parametro podria estar muerto sin que nadie lo note."""
        con, _ = _niveles_en_frontera(_suelo_con_cascadas(blend=DEFAULT_BLEND, depth_fixed=400.0))
        sin, _ = _niveles_en_frontera(_suelo_con_cascadas(blend=0.0, depth_fixed=400.0))
        with capsys.disabled():
            print(
                f"\nC5/mezcla - sobre la invariante rota: con banda {con:.3f} niveles, "
                f"sin banda {sin:.3f} -> la reduce {sin / max(con, 1e-9):.1f}x"
            )
        assert con < sin, f"la banda de mezcla no reduce el escalon ({con:.3f} vs {sin:.3f})"


class TestInvarianteDelSesgo:
    """La propiedad que hace innecesaria la costura. Sin GPU, y es barata."""

    def _sesgo_efectivo(self, *, depth_fixed=None) -> list[float]:
        """`texel_mundo / profundidad_de_caja` por cascada."""
        out, start = [], C5_NEAR
        for corte in cascade_splits(C5_NEAR, C5_FAR, 4):
            _, radio = bounding_sphere(
                frustum_corners(
                    eye=C5_OJO,
                    forward=C5_FWD,
                    up=(0.0, 1.0, 0.0),
                    fov_y=C5_FOV,
                    aspect=C5_ANCHO / C5_ALTO,
                    near=start,
                    far=float(corte),
                )
            )
            texel = 2.0 * radio / C5_MAPA
            out.append(texel / (depth_fixed if depth_fixed else radio * 2.0 * 4.0))
            start = float(corte)
        return out

    def test_el_sesgo_efectivo_es_el_mismo_en_las_cuatro(self) -> None:
        """**Esta es la razon de fondo de que C5 pase**, y se comprueba aqui
        porque en CPU cuesta microsegundos y en pantalla cuesta un fotograma.

        Medido: 9,766e-04 en las cuatro cascadas, identico.
        """
        s = self._sesgo_efectivo()
        assert (max(s) - min(s)) / max(s) < 1e-9, s

    def test_con_profundidad_fija_deja_de_serlo(self) -> None:
        """El control: si esto tambien saliera invariante, el sabotaje de C5 no
        estaria saboteando nada y los dos brazos medirian lo mismo."""
        s = self._sesgo_efectivo(depth_fixed=400.0)
        assert max(s) / min(s) > 10.0, s
