"""V1–V5. Los controles negativos pasan por el mismo cargador y el mismo tick."""

import math
import subprocess
import sys
from dataclasses import replace

import numpy as np
import pytest
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, HITOS, Partida, pintor_valle, recorrido

from engine.assets import SceneEntry, decode_image, export_scene_glb
from engine.camera import FollowCamera
from engine.collision import (
    BODY_HEIGHT,
    CollisionMesh,
    DynamicMesh,
    DynamicWorld,
    ScalarCollider,
    ScalarDynamicWorld,
    SurfacePhysics,
    TriangleGrid,
    raycast,
    rigid,
)
from engine.geometry import (
    GeometryError,
    LevelGroup,
    LevelPart,
    Solid,
    compile_level,
    height_patch,
    load_level,
    path_strip,
    render_quad_preview,
)


@pytest.fixture(scope="module")
def nivel():
    return valle.cargar()


def test_v1_dos_procesos_y_asset_versionado(tmp_path):
    original = valle.DESTINO.read_bytes()
    for i in range(2):
        salida = tmp_path / f"copia{i}.glb"
        subprocess.run(
            [sys.executable, "-m", "games.plataformas.valle", "--salida", str(salida)], check=True
        )
        assert salida.read_bytes() == original
    assert valle.cocinar(semilla=26) != original


def test_v1_jerarquia_y_rotacion():
    caja = Solid.box((1.0, 2.0, 3.0))
    hijo = LevelGroup("hijo", (LevelPart("caja", caja, caja, 255, 65535),), (2, 0, 0))
    raiz = LevelGroup(
        "raiz", (hijo, replace(hijo, name="copia", offset=(4, 0, 0))), (5, 0, 0), math.pi / 2
    )
    nivel = load_level(compile_level(raiz, valle.PALETA))
    assert len(nivel.parts) == 2
    assert nivel.visual.vertices[:, :3].min(0) == pytest.approx([3.5, -1, -4.5])
    assert np.all(nivel.collision.surface_ids == 255)
    assert np.all(nivel.collision.surface_params == 65535)


def _entrada(rol, caja, **cambios):
    meta = {"id": "par", "role": rol, "source": None, "closed": True, "kind": 1, "param": 0}
    return SceneEntry(caja.to_mesh_asset(), extras={"motor": meta | cambios})


@pytest.mark.parametrize(
    "cambio",
    [
        "quitar",
        "duplicar",
        "desplazar",
        "abierto",
        "tipo",
        "rol",
        "fuente",
        "ambos",
        "clave",
        "inverso",
    ],
)
def test_v1_sabotajes_de_glb(cambio):
    caja = Solid.box()
    arte = _entrada("visual", caja)
    cuerpo = _entrada("collision", caja)
    defecto = {
        "quitar": [arte],
        "duplicar": [arte, cuerpo, cuerpo],
        "desplazar": [arte, _entrada("collision", caja.translate(10, 0, 0))],
        "abierto": [
            arte,
            _entrada("collision", Solid(caja.positions, caja.faces[1:], caja.face_materials[1:])),
        ],
        "tipo": [arte, _entrada("collision", caja, kind=256)],
        "rol": [arte, _entrada("dinamico", caja)],
        "fuente": [arte, _entrada("collision", caja, source=1)],
        "ambos": [_entrada("visual", caja, id="otro"), _entrada("collision", caja, id="otro")],
        "clave": [arte, replace(cuerpo, extras={})],
        "inverso": [
            arte,
            _entrada("collision", Solid(caja.positions, caja.faces[:, ::-1], caja.face_materials)),
        ],
    }
    with pytest.raises(GeometryError):
        load_level(export_scene_glb(defecto[cambio], materials=valle.PALETA), required={"par"})


def test_v1_terreno_y_trazado():
    suelo = height_patch([-1, 0, 1], [0, 1], [[0, 1, 2], [1, 2, 3]])
    assert np.all(suelo.to_collision_mesh(simplify=False).normal[:, 1] > 0)
    camino = path_strip([(1, 0, -4), (2, 1, -2), (1, 1, 0)], 2.0)
    assert camino.triangle_count == 4
    assert camino.positions[:, 0].max() == 3
    with pytest.raises(GeometryError):
        path_strip([(1, 0, 3), (2, 1, 1)], 2.0)
    with pytest.raises(GeometryError):
        height_patch([1, 1], [0, 1], [[0, 1], [1, 2]])


def test_v2_separacion_y_ruta_invariante(nivel):
    from benchmarks.fase25_valle import traza

    ligero = valle.cargar(valle.cocinar(detalle=0))
    assert ligero.visual.triangle_count < nivel.visual.triangle_count / 2
    fisicos = nivel.collision.count + nivel.movers[0].collision.count
    visibles = nivel.visual.triangle_count + nivel.movers[0].visual.triangle_count
    assert 0 < fisicos * 5 <= visibles - nivel.decoration_triangles
    for campo in ("v0", "v1", "v2", "surface_ids", "surface_params"):
        np.testing.assert_array_equal(
            getattr(nivel.collision, campo), getattr(ligero.collision, campo)
        )
    ruta, conteo = traza(nivel)
    ruta_ligera, otros = traza(ligero)
    np.testing.assert_array_equal(ruta, ruta_ligera)
    np.testing.assert_array_equal(conteo, otros)
    assert len(ruta) > 400 and conteo.max() > 0
    assert np.max(np.linalg.norm(np.diff(ruta[:, :3], axis=0), axis=1)) < 0.15
    assert np.max(np.abs(ruta[:, 1] - BODY_HEIGHT / 2)) < 0.001


def _cuadrado():
    return np.array([[-2, 0, -2], [-2, 0, 2], [2, 0, 2], [2, 0, -2]], np.float32)


def test_v6_la_cache_de_celdas_conserva_orden_y_recalcula_altura():
    puntos = np.vstack((_cuadrado(), _cuadrado() + np.array([0, 3, 0])))
    malla = CollisionMesh(puntos, [[0, 1, 2], [0, 2, 3], [4, 5, 6]])
    colision = ScalarCollider(TriangleGrid(malla, cell_size=1.0))
    assert colision._candidates(0, 0, 0, 0.5) == [0, 1]
    assert colision._candidates(0, 0, 3, 0.5) == [2]
    assert colision._candidates(0, 0, 3, 0.5, y_reach=3) == [0, 1, 2]
    assert colision._candidates(0, 0, 5, 0.5) == []


def test_v6_el_banco_distingue_esperas_de_trabajo():
    from benchmarks.fase25_valle import resumen_ventana

    # Adquirir, enviar y presentar llevan 1, 2 y 3 ms en el caso típico.
    medidas = [(9, 1, 1, 2, 3)] * 3 + [(29, 1, 1, 22, 3)]
    resumen = resumen_ventana(medidas)
    assert resumen["cpu_estimada_p99_ms"] == 5
    assert resumen["render_estimado_p99_ms"] == 4
    assert resumen["pared_p99_ms"] == pytest.approx(28.4)
    assert resumen["fps_medios"] == pytest.approx(1000 / 14)
    with pytest.raises(ValueError, match="incoherentes"):
        resumen_ventana([(2, 0.5, 1, 1, 1)])


def test_v6_el_banco_rechaza_el_adaptador_remoto_y_los_frames_vacios(monkeypatch, nivel):
    from types import SimpleNamespace

    from benchmarks import fase25_valle as banco

    adaptador = SimpleNamespace(
        name="Microsoft Remote Display Adapter", adapter_type="IntegratedGPU", backend="D3D12"
    )
    assert not banco.gpu_fisica(adaptador)
    adaptador.name = "Intel Graphics"
    assert banco.gpu_fisica(adaptador)
    adaptador.adapter_type = "CPU"
    assert not banco.gpu_fisica(adaptador)
    pintor = SimpleNamespace(
        gfx=SimpleNamespace(adapter=adaptador),
        ventana=SimpleNamespace(framebuffer_size=(1280, 720)),
        feature=SimpleNamespace(submesh_count=12),
        moviles=[SimpleNamespace(submesh_count=1), SimpleNamespace(submesh_count=3)],
        frame=lambda *_: True,
        ultimo_frame=SimpleNamespace(draws=0, instances=0),
        cerrar=lambda: None,
    )
    monkeypatch.setattr(banco, "pintor_valle", lambda *_, **__: pintor)
    assert not banco.ventana(nivel, 1, exigir_gpu=True)["rondas"]
    with pytest.raises(RuntimeError, match="dibujo"):
        banco.ventana(nivel, 1)


def test_v6_trasladar_conserva_rotacion_e_inversa():
    malla = CollisionMesh(_cuadrado(), [[0, 1, 2]])
    rejilla = TriangleGrid(malla, cell_size=1.0)
    mundo = ScalarDynamicWorld()
    pose = [0, 0, 1, 0, 1, 0, -1, 0, 0, 0, 0, 0]
    mundo.add(rejilla, 1, pose)
    pose[0] = 7
    mundo.set_translation(1, 10, 0, 0)
    with pytest.raises(ValueError):
        mundo.set_translation(1, np.inf, 0, 0)
    with pytest.raises(KeyError):
        mundo.set_translation(2, 1, 0, 0)
    assert mundo.source_origin(1) == (10, 0, 0)
    # El triángulo local z >= x pasa a x + z >= 10 tras el giro y la traslación.
    mundo.step([(11, 0.5, 1), (9, 0.5, -1)], [(0, 0, 0)] * 2, dt=DT, gravity=-18)
    dentro, fuera = mundo.support_contacts
    assert dentro is not None and dentro.source == 1 and fuera is None


def test_v6_la_camara_invalida_el_brazo_al_girar():
    camara = FollowCamera()
    for yaw, pitch in [(0, 0), (1, 0), (1, 0.5), (1, 0.5), (0, 0)]:
        camara.update((0, 0, 0), yaw, pitch, dt=DT, grid=None)
        referencia = FollowCamera()
        referencia.update((0, 0, 0), yaw, pitch, dt=DT, grid=None)
        np.testing.assert_array_equal(camara.eye, referencia.eye)
        np.testing.assert_array_equal(camara.forward, referencia.forward)
        camara.forward[:] = 0


def test_v6_la_clave_de_camara_no_referencia_el_angulo_mutable():
    camara = FollowCamera()
    yaw = np.array(0.0)
    camara.update((0, 0, 0), yaw, 0, dt=DT, grid=None)
    yaw[...] = math.pi / 2
    camara.update((0, 0, 0), yaw, 0, dt=DT, grid=None)
    assert camara.forward == pytest.approx((-1, 0, 0))


@pytest.mark.parametrize("al_agregar", [True, False])
def test_v6_el_mundo_toma_una_copia_de_la_pose(al_agregar):
    rejilla = TriangleGrid(CollisionMesh(_cuadrado(), [[0, 1, 2], [0, 2, 3]]), cell_size=1)
    mundo = ScalarDynamicWorld()
    tx = np.array(0.0)
    pose = [1, 0, 0, 0, 1, 0, 0, 0, 1, tx, 0, 0]
    mundo.add(rejilla, 1, pose if al_agregar else None)
    if not al_agregar:
        mundo.set_transform(1, pose)
    tx[...] = 10
    assert mundo.source_origin(1) == (0, 0, 0)


def test_v6_el_transporte_parte_del_ultimo_paso_consumido():
    rejilla = TriangleGrid(CollisionMesh(_cuadrado(), [[0, 1, 2], [0, 2, 3]]), cell_size=1)
    mundo = ScalarDynamicWorld()
    mundo.add(rejilla, 1)
    p, v = mundo.step([(0, 0.5, 0)], [(0, 0, 0)], dt=DT)
    mundo.set_translation(1, 1, 0, 0)
    mundo.set_translation(1, 2, 0, 0)
    p, v = mundo.step(p, v, dt=DT)
    assert p[0][0] == pytest.approx(2.0)
    p, _ = mundo.step(p, v, dt=DT)
    assert p[0][0] == pytest.approx(2.0)


@pytest.mark.parametrize("movil", [True, False])
@pytest.mark.parametrize("escalar", [True, False])
def test_v3_una_cara_descartada_y_dos_empatadas(movil, escalar):
    malla = CollisionMesh(
        _cuadrado(),
        [[0, 0, 0], [0, 1, 2], [0, 2, 3]],
        surface_ids=[9, 3, 4],
        surface_params=[987, 63, 120],
    )
    assert malla.degenerate_dropped == 1 and not malla.surface_ids.flags.writeable
    rejilla = TriangleGrid(malla, cell_size=1.0)
    mundo = (ScalarDynamicWorld if escalar else DynamicWorld)(None if movil else rejilla)
    if movil:
        if escalar:
            mundo.add(rejilla, 7, rigid())
        else:
            mundo.add(DynamicMesh(rejilla, source_id=7, transform=rigid()))
    p = np.array([[0.0, 0.5, 0.0], [1.0, 0.5, -1.0]], dtype=np.float32)
    mundo.step(p, np.zeros_like(p), dt=DT, gravity=-18)
    a, b = mundo.support_contacts
    assert a.source == b.source == (7 if movil else -1)
    assert (a.triangle, a.surface_id, a.surface_param) == (0, 3, 63)
    assert (b.triangle, b.surface_id, b.surface_param) == (1, 4, 120)


@pytest.mark.parametrize("valores", [[256], [-1], [True], [0.5], [0, 1]])
def test_v3_canales_invalidos(valores):
    with pytest.raises(ValueError):
        CollisionMesh(_cuadrado(), [[0, 1, 2]], surface_ids=valores)


def test_v3_el_umbral_del_apoyo_es_el_de_la_fisica():
    vertices = _cuadrado() * 30.0
    vertices[:, 1] = vertices[:, 0] * math.tan(math.radians(15))

    def deslizar(tipo):
        malla = CollisionMesh(vertices, [[0, 1, 2], [0, 2, 3]], surface_ids=[tipo, tipo])
        mundo = ScalarDynamicWorld(TriangleGrid(malla, cell_size=4.0))
        p, v = [(0.0, 1.0, 0.0)], [(0.0, 0.0, 0.0)]
        reglas = {1: SurfacePhysics(0.5, math.cos(math.radians(10))), 2: SurfacePhysics(0.5)}
        for _ in range(120):
            p, v = mundo.step(p, v, dt=DT, gravity=-18.0, height=BODY_HEIGHT, surfaces=reglas)
        return abs(p[0][0]), mundo.support_contacts[0].walkable, malla.surface

    hielo, a, clase = deslizar(1)
    suelo, b, otra = deslizar(2)
    assert hielo > 5 and suelo < 0.2 and not a and b
    np.testing.assert_array_equal(clase, otra)


def test_v4_hitos_y_puente(nivel):
    p = recorrido(nivel)
    assert p.victoria and p.hitos == len(HITOS) and p.transporte > 0.5 and p.metros > 44
    receta = valle.receta(detalle=0)
    rota = replace(receta, children=tuple(x for x in receta.children if x.name != "puente"))
    datos = compile_level(rota, valle.PALETA)
    with pytest.raises(GeometryError, match="puente"):
        valle.cargar(datos)
    # Saltar sólo la comprobación de inventario. Es el hueco el que detiene la ruta.
    caida = recorrido(load_level(datos))
    assert caida.perdido and not caida.victoria and caida.pos[2] > 3.0


def test_v4_balsa_sin_copia_estatica(nivel):
    p = Partida(nivel)
    p.pos = (0.0, 0.9, -15.0)
    p.mundo.set_transform(1, rigid(None, (10.0, 0.0, -15.0)))
    p.mundo.step([p.pos], [p.vel], dt=DT, gravity=-18.0, height=BODY_HEIGHT)
    assert p.mundo.support_contacts == (None,)


def test_v4_entrada_manual_y_efectos(nivel):
    p = Partida(nivel)
    p.paso(0, 0)
    p.paso(1, 0, True)
    assert p.vel[0] > 0 and p.vel[1] > 0
    p = Partida(nivel)
    p.pos = (-3.8, 1.02, 15)
    for _ in range(20):
        p.paso(0, 0)
    assert p.vida == 90
    p = Partida(nivel)
    p.pos = (3.8, 1.02, 15)
    p.paso(0, 0)
    assert p.vel[1] == 9


def test_v5_preview(nivel):
    escena = nivel.preview_mesh()
    assert (
        escena.triangle_count == nivel.visual.triangle_count + nivel.movers[0].visual.triangle_count
    )
    png = render_quad_preview(escena, size=192, materials=nivel.materials)
    assert png.startswith(b"\x89PNG")
    assert decode_image(png).shape[:2] == (192, 192)


def test_revision_inventario_no_admite_adorno_en_vez_de_puente():
    raiz = valle.receta(detalle=0)
    partes = tuple(replace(x, collision=None) if x.name == "puente" else x for x in raiz.children)
    datos = compile_level(replace(raiz, children=partes), valle.PALETA)
    with pytest.raises(GeometryError, match="puente"):
        valle.cargar(datos)


def test_revision_geometria_que_no_cabe_en_float32():
    cubo = Solid.box()
    with pytest.raises(GeometryError):
        path_strip([(1e8, 0, 0), (1e8, 0, 1)], 1)
    movil = LevelGroup("grupo", (LevelPart("b", cubo, cubo, source=1),), (1e40, 0, 0))
    with pytest.raises(GeometryError):
        compile_level(LevelGroup("g", (LevelPart("a", cubo, cubo), movil)), valle.PALETA)


def test_revision_una_componente_invertida_y_una_cara_degenerada():
    a = Solid.box((2, 2, 2))
    b = Solid.box(center=(3, 0, 0))
    c = Solid(b.positions, b.faces[:, ::-1], b.face_materials)
    degenerado = Solid(a.positions, np.vstack((a.faces, [[0, 0, 0]])), np.zeros(13, np.int32))
    for invalido in (Solid.merge(a, c), degenerado):
        with pytest.raises(GeometryError):
            compile_level(LevelGroup("g", (LevelPart("p", invalido, invalido),)), valle.PALETA)
    # Una cavidad sí debe estar invertida.
    interior = c.translate(-3, 0, 0)
    bueno = Solid.merge(a, interior)
    compile_level(LevelGroup("g", (LevelPart("p", bueno, bueno),)), valle.PALETA)


def test_revision_friccion_rechazada_antes_de_transporte():
    rejilla = TriangleGrid(CollisionMesh(_cuadrado(), [[0, 1, 2], [0, 2, 3]]), cell_size=1)
    mundo = ScalarDynamicWorld()
    mundo.add(rejilla, 3, rigid())
    p, v = mundo.step([(0, 0.5, 0)], [(0, 0, 0)], dt=DT)
    mundo.set_transform(3, rigid(None, (1.0, 0.0, 0.0)))
    for mu in (math.nan, -1.0, math.inf):
        with pytest.raises(ValueError):
            mundo.step(p, v, dt=DT, friction=mu, surfaces={5: SurfacePhysics(0.2)})
    p, _ = mundo.step(p, v, dt=DT)
    assert p[0][0] == pytest.approx(1.0)


def test_revision_borde_de_material():
    malla = CollisionMesh(_cuadrado(), [[0, 1, 2], [0, 2, 3]], surface_ids=[3, 4])
    g = TriangleGrid(malla, cell_size=2.0)
    for clase in (ScalarDynamicWorld, DynamicWorld):
        w = clase(g)
        p = np.array([[x, 0.5, 0] for x in (0.0, 0.0001, 0.0002, 0.001)], dtype=np.float32)
        w.step(p, p * 0, dt=DT)
        assert [a.surface_id for a in w.support_contacts] == [3, 4, 4, 4]


def test_revision_rayo_en_diagonal_compartida():
    malla = CollisionMesh(_cuadrado(), [[0, 1, 2], [0, 2, 3]])
    escalar = ScalarCollider(TriangleGrid(malla, cell_size=2.0))
    origen = (0.6638095738385938, 1.0, -0.9117397838423833)
    direccion = (-0.7127818346506745, -0.6377220024058017, 0.29198065661881306)
    assert escalar.ray_distance(origen, direccion, 20.0) == pytest.approx(-1 / direccion[1])
    assert math.isinf(escalar.ray_distance((2.00001, 1, 0), (0, -1, 0), 20.0))
    with pytest.raises(ValueError):
        escalar.ray_distance(origen, (0, 0, 0), 20.0)


def test_revision_rayo_contra_referencia(nivel):
    azar = np.random.default_rng(25)
    o = azar.uniform([-10, 0.5, -26], [10, 7, 20], (512, 3)).astype(np.float32)
    d = azar.normal(size=o.shape).astype(np.float32)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    g = TriangleGrid(nivel.collision, cell_size=1.5)
    escalar = ScalarCollider(g)
    reales = [escalar.ray_distance(x, v, 6.0) for x, v in zip(o, d, strict=True)]
    esperadas, _ = raycast(g, o, d, 6.0)
    np.testing.assert_allclose(reales, esperadas, rtol=1e-5, atol=1e-5)


def test_revision_salto_en_modo_manual(nivel):
    partida = Partida(nivel)
    for i in range(720):
        partida.paso(salto=i == 24)
        if partida.meta_manual:
            break
    assert partida.meta_manual and not partida.victoria


@pytest.mark.gpu
@pytest.mark.window
def test_v5_balsa_visible_a_dos_posiciones(nivel):
    camara = FollowCamera(distance=6.0)
    foco = (0.0, 0.0, -15.0)
    camara.reset(foco)
    camara.update(foco, yaw=0.0, pitch=1.0, dt=DT, grid=None)
    p = pintor_valle(nivel)
    try:

        def captura(x):
            assert p.frame(camara, ((x, 0.0, -15.0), (0.0, -50.0, 0.0)), capturar=True)
            return p.captura.copy()

        fondo = captura(100.0)
        izquierda = np.any(captura(-1.0) != fondo, axis=2)
        derecha = np.any(captura(1.0) != fondo, axis=2)
        assert min(izquierda.sum(), derecha.sum()) > 1000
        assert np.where(izquierda)[1].mean() + 10 < np.where(derecha)[1].mean()
    finally:
        p.cerrar()
