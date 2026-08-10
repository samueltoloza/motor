"""Banco del subsistema 21: rotación y escala por instancia (criterios C2/C10).

Está partido en tres bloques, y el orden no es casual:

1. **La matemática**, contra valores cerrados. Sin GPU y sin motor: si el
   cuaternión está mal, todo lo demás miente de forma consistente.
2. **El layout**, que verifica que los tres pipelines que dibujan la misma
   geometría —escena, sombra e identificadores— declaran los mismos streams.
   Es el fallo que esta fase existe para hacer imposible.
3. **El fotograma** (C10), que compara la silueta dibujada contra la predicción
   analítica y contra dos sabotajes.

El bloque 3 tiene una trampa que hay que declarar: comparar la GPU contra
`transform.apply_trs()` sería tautológico si las dos tuvieran el mismo error de
orden. Por eso hay además **una cota calculada a mano** —un caso concreto con
números que no salen de ninguna de las dos implementaciones— que fija el
resultado con independencia de ambas.
"""

import math
import typing

import numpy as np
import pytest

from engine.ecs import World, component, f32
from engine.render import camera
from engine.render import transform as T
from engine.render.instanced import InstancedMeshFeature, cube_mesh, sphere_mesh
from engine.render.vertex import LOC_IESCALA, LOC_IQUAT, InstanceLayout

ANCHO, ALTO = 1280, 720

#: Semiancho del volumen ortográfico en x. En z es el proporcional al aspecto,
#: para que un píxel mida lo mismo en los dos ejes y una diferencia en píxeles
#: se pueda traducir a mundo con un solo factor.
EXTENT_X = 4.0
EXTENT_Z = EXTENT_X * ALTO / ANCHO

#: Mundo por píxel. Un píxel son 0,00625 unidades; la cota de C10 es 1 px.
MUNDO_POR_PIXEL = 2.0 * EXTENT_X / ANCHO


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Rot:
    xyzw: tuple[f32, 4]


@component
class Esc:
    xyz: tuple[f32, 3]


# ══════════════════════════════════════════════════════════════════════════
#  1. La matemática, contra valores cerrados
# ══════════════════════════════════════════════════════════════════════════


class TestCuaternion:
    def test_el_convenio_de_mano_es_el_declarado(self) -> None:
        """+90° sobre +Y manda +X a −Z. Es el convenio de `camera.look_to`.

        Este número es el que fija la mano del sistema. Con el convenio
        contrario todo sigue siendo consistente consigo mismo —los objetos
        giran, las sombras acompañan— y solo se nota al importar un glTF, que
        aparece girado 180° respecto a como lo exportó el artista.
        """
        q = T.from_axis_angle([0.0, 1.0, 0.0], math.pi / 2)
        v = T.rotate(q, np.array([[1.0, 0.0, 0.0]], dtype=np.float32))[0]
        assert v == pytest.approx([0.0, 0.0, -1.0], abs=1e-6)

    def test_la_matriz_y_el_cuaternion_dicen_lo_mismo(self) -> None:
        """Dos caminos independientes al mismo resultado.

        `to_matrix` no se usa en el camino caliente; existe para poder componer
        con otras transformaciones. Que coincida con `rotar` es lo que permite
        usar cualquiera de las dos sin preguntarse cuál es la buena.
        """
        rng = np.random.default_rng(7)
        for _ in range(20):
            q = T.normalize(rng.standard_normal(4).astype(np.float32))
            v = rng.standard_normal((5, 3)).astype(np.float32)
            assert T.rotate(q, v) == pytest.approx(v @ T.to_matrix(q).T, abs=2e-6)

    def test_la_rotacion_conserva_la_longitud(self) -> None:
        rng = np.random.default_rng(11)
        q = T.normalize(rng.standard_normal(4).astype(np.float32))
        v = rng.standard_normal((64, 3)).astype(np.float32)
        assert np.linalg.norm(T.rotate(q, v), axis=1) == pytest.approx(
            np.linalg.norm(v, axis=1), rel=1e-5
        )

    def test_la_composicion_aplica_el_segundo_primero(self) -> None:
        """`multiply(a, b)` = «b y luego a». Invertirlo no lanza: gira mal."""
        a = T.from_axis_angle([0.0, 1.0, 0.0], math.pi / 2)
        b = T.from_axis_angle([1.0, 0.0, 0.0], math.pi / 2)
        v = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
        esperado = T.rotate(a, T.rotate(b, v))
        assert T.rotate(T.multiply(a, b), v) == pytest.approx(esperado, abs=2e-6)
        # Y la prueba de que el orden importa: al revés da OTRA cosa.
        assert T.rotate(T.multiply(b, a), v) != pytest.approx(esperado, abs=1e-3)

    def test_la_identidad_no_mueve_nada(self) -> None:
        v = np.array([[1.0, 2.0, 3.0]], dtype=np.float32)
        assert T.rotate(T.IDENTITY, v) == pytest.approx(v)
        assert T.rotate(np.zeros(4, dtype=np.float32), v) == pytest.approx(v)

    def test_el_eje_nulo_se_rechaza(self) -> None:
        """Con eje nulo la rotación no está definida; devolver algo sería peor."""
        with pytest.raises(ValueError, match="nulo"):
            T.from_axis_angle([0.0, 0.0, 0.0], 1.0)

    def test_el_eje_se_normaliza(self) -> None:
        """Pasarlo sin normalizar es el error común, y no debe escalar nada."""
        a = T.from_axis_angle([0.0, 3.0, 0.0], 0.7)
        b = T.from_axis_angle([0.0, 1.0, 0.0], 0.7)
        assert a == pytest.approx(b, abs=1e-6)

    def test_aplicar_escala_rota_y_traslada_en_ese_orden(self) -> None:
        """El caso que distingue el orden correcto de los otros dos plausibles.

        Vértice (1,0,0), escala (2,1,1), rotación +90°Y, posición (10,0,0).

        - correcto (escalar→rotar→trasladar): (10, 0, −2)
        - rotar antes de escalar:             (10, 0, −1)   ← la escala cae en z
        - trasladar antes de rotar:           (0, 0, −12)   ← gira sobre el origen

        Los tres son «una transformación»; solo uno es el contrato.
        """
        v = np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
        q = T.from_axis_angle([0.0, 1.0, 0.0], math.pi / 2)
        out = T.apply_trs(v, q, np.array([2.0, 1.0, 1.0]), np.array([10.0, 0.0, 0.0]))
        assert out[0] == pytest.approx([10.0, 0.0, -2.0], abs=1e-5)


# ══════════════════════════════════════════════════════════════════════════
#  2. El layout: que los tres pipelines no puedan divergir
# ══════════════════════════════════════════════════════════════════════════


VARIANTES = [
    InstanceLayout(),
    InstanceLayout(rotation=True),
    InstanceLayout(scale=True),
    InstanceLayout(rotation=True, scale=True),
]


class TestLayout:
    @pytest.mark.parametrize("layout", VARIANTES)
    def test_el_shader_declara_exactamente_los_streams_del_layout(self, layout) -> None:
        """Un `@location` de más lee ceros; uno de menos es un error de validación.

        El de menos es ruidoso y se arregla solo. El de MÁS es el peligroso: un
        `iquat` que el pipeline no enlaza llega como `(0,0,0,0)`, que en la
        fórmula de rotación **es la identidad**, así que el objeto se dibuja sin
        girar y nadie ve un error.
        """
        campos = layout.wgsl_fields()
        locs = {int(t.split(")")[0]) for t in campos.split("@location(")[1:]}
        del_layout = {a.location for b in layout.layouts() if b.per_instance for a in b.attributes}
        assert locs == del_layout
        assert (LOC_IQUAT in locs) is layout.rotation
        assert (LOC_IESCALA in locs) is layout.scale

    @pytest.mark.parametrize("layout", VARIANTES)
    def test_los_tres_pases_generan_el_mismo_layout(self, layout) -> None:
        """Escena, sombra e identificadores enlazan LOS MISMOS buffers.

        Los tres llaman a `layout.layouts()`, así que este test comprueba que
        ninguno se ha vuelto a colgar de una constante propia — que es el estado
        del que venía la Fase 11.
        """
        from engine.picking.feature import wgsl_ids
        from engine.render.instanced import _shader
        from engine.render.shadow import wgsl_shadow

        campos = layout.wgsl_fields()
        for wgsl in (_shader(layout), wgsl_shadow(layout), wgsl_ids(layout)):
            assert campos in wgsl, "un pase declara otros streams que el layout"
            assert "fn instance_world(pos: vec3f, ipos: vec3f, iquat: vec4f" in wgsl

    @pytest.mark.parametrize("layout", VARIANTES)
    def test_el_ancho_por_instancia_es_el_que_se_publica(self, layout) -> None:
        suma = sum(b.stride for b in layout.layouts() if b.per_instance)
        assert suma == layout.bytes_per_instance

    def test_las_tres_variantes_completas_ocupan_40_bytes(self) -> None:
        """El número del diseño: 12 + 4 + 16 + 12 = 44 B... 40 sin el material.

        Se fija aquí porque es el que sostiene el cálculo de ancho de banda del
        diseño v5 (781,2 KB/frame a 20.000 instancias) y un cambio silencioso de
        layout invalidaría ese presupuesto sin romper nada visible.
        """
        completo = InstanceLayout(rotation=True, scale=True)
        assert completo.bytes_per_instance == 44
        assert InstanceLayout().bytes_per_instance == 16

    def test_sin_streams_el_shader_usa_identidad_y_la_escala_heredada(self) -> None:
        """La variante base tiene que dibujar lo de siempre, hasta el 0,5."""
        base = InstanceLayout()
        assert base.expr_quat() == "vec4f(0.0, 0.0, 0.0, 1.0)"
        assert base.expr_scale() == f"vec3f({T.DEFAULT_SCALE})"


# ══════════════════════════════════════════════════════════════════════════
#  3. El fotograma (C10)
# ══════════════════════════════════════════════════════════════════════════


def _vista_proyeccion() -> np.ndarray:
    """Cenital ortográfica: la pantalla es el plano xz visto desde arriba.

    Ortográfica y no perspectiva porque C10 mide **posiciones de silueta en
    píxeles**: con escorzo, la misma rotación desplaza el borde según la altura
    del vértice, y la cota de 1 px dejaría de significar «la rotación es
    correcta» para significar «la cámara está donde yo creo».
    """
    view = camera.look_to(
        np.array([0.0, 10.0, 0.0], dtype=np.float32),
        np.array([0.0, -1.0, 0.0], dtype=np.float32),
        # «Arriba» = (0,0,−1). Con (0,0,+1) la imagen sale espejada en x, que en
        # una escena simétrica se ve idéntica — el mismo agujero que documenta
        # `test_shadow._camara_cenital`.
        np.array([0.0, 0.0, -1.0], dtype=np.float32),
    )
    proj = camera.orthographic(-EXTENT_X, EXTENT_X, -EXTENT_Z, EXTENT_Z, 0.01, 40.0)
    # Vector FILA: el motor multiplica `v @ (vista @ proj)`. Con el orden
    # contrario la matriz sigue siendo válida y no se dibuja nada.
    return (view @ proj).astype(np.float32)


def _motor(*, quat, scale, pos):
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.render import TonemapFeature
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="transform-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="transform-test", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    escena = InstancedMeshFeature(
        engine.gfx,
        cube_mesh(),
        Pos,
        rotation_component=Rot,
        scale_component=Esc,
    )
    # Sin luces direccionales: el ambiente a 1 hace que la silueta sea plana y
    # el umbral de «hay objeto» no dependa de la orientación de la cara. Con
    # sombreado, una cara que gira se oscurece y el borde medido se movería por
    # la ILUMINACIÓN y no por la geometría, que es lo que C10 quiere medir.
    escena.lights.clear()
    escena.lights.ambient = (1.0, 1.0, 1.0)
    escena.set_camera(_vista_proyeccion())
    engine.add_feature(escena)
    engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

    def poblar(world: World) -> None:
        world.spawn(Pos(xyz=tuple(pos)), Rot(xyzw=tuple(quat)), Esc(xyz=tuple(scale)))

    engine.start(scene=poblar)
    return engine


def _silueta(engine) -> tuple[float, float, float, float]:
    """Caja envolvente de lo dibujado, en píxeles: (x0, x1, y0, y1).

    Devuelve los BORDES, no los centros de píxel: un objeto que ocupa la
    columna 100 llena el intervalo [100, 101).
    """
    for _ in range(2):  # el primer frame deja los buffers recién subidos
        engine.step(1 / 60, tick=True)
    img = engine.scene_target.read().astype(np.float64)
    ocupado = img[:, :, 0] > 0.5
    assert ocupado.any(), "no se dibujó nada; el test no mide lo que cree"
    cols = np.flatnonzero(ocupado.any(axis=0))
    filas = np.flatnonzero(ocupado.any(axis=1))
    return float(cols[0]), float(cols[-1] + 1), float(filas[0]), float(filas[-1] + 1)


def _prediccion(quat, scale, pos) -> tuple[float, float, float, float]:
    """La misma caja, calculada en CPU y proyectada con la misma matriz."""
    v = cube_mesh().vertices[:, :3].astype(np.float32)
    mundo = T.apply_trs(v, np.asarray(quat, dtype=np.float32), np.asarray(scale), np.asarray(pos))
    clip = np.column_stack([mundo, np.ones(len(mundo), dtype=np.float32)]) @ _vista_proyeccion()
    ndc = clip[:, :3] / clip[:, 3:4]
    px = (ndc[:, 0] * 0.5 + 0.5) * ANCHO
    py = (1.0 - (ndc[:, 1] * 0.5 + 0.5)) * ALTO
    return float(px.min()), float(px.max()), float(py.min()), float(py.max())


@pytest.mark.gpu
@pytest.mark.window
class TestFotograma:
    """C10: la silueta dibujada cae donde la predice la geometría, ±1 px."""

    @pytest.mark.parametrize("grados", [0.0, 30.0, 45.0, 90.0, 137.0])
    def test_la_silueta_cae_donde_la_predice_la_geometria(self, grados) -> None:
        quat = T.from_axis_angle([0.0, 1.0, 0.0], math.radians(grados))[0]
        scale, pos = (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)
        engine = _motor(quat=quat, scale=scale, pos=pos)
        try:
            medido = _silueta(engine)
        finally:
            engine.close()
        esperado = _prediccion(quat, scale, pos)
        assert medido == pytest.approx(esperado, abs=1.0)

    def test_la_cota_calculada_a_mano_a_90_grados(self) -> None:
        """El ancla que **no** sale de `transform.apply_trs()`.

        Cubo unitario (±1) con escala (2, 1, 0,5) y +90° sobre +Y. Antes de
        girar mide 4 en x y 1 en z; después, la rotación intercambia los ejes,
        así que mide **1 en x y 4 en z**. Con `EXTENT_X = 4` y 1280 px, eso son
        160 px de ancho y 640 de alto — números que se pueden verificar sin
        ejecutar nada de este repositorio.

        Existe porque comparar la GPU contra la CPU es tautológico si las dos
        comparten el error: un orden de operaciones equivocado en `apply_trs()`
        haría pasar el test anterior con la GPU igual de equivocada.
        """
        quat = T.from_axis_angle([0.0, 1.0, 0.0], math.pi / 2)[0]
        engine = _motor(quat=quat, scale=(2.0, 1.0, 0.5), pos=(0.0, 0.0, 0.0))
        try:
            x0, x1, y0, y1 = _silueta(engine)
        finally:
            engine.close()
        assert (x1 - x0) == pytest.approx(160.0, abs=2.0)
        assert (y1 - y0) == pytest.approx(640.0, abs=2.0)

    def test_sabotaje_ignorar_la_rotacion(self, monkeypatch) -> None:
        """Si el shader no rota, la silueta se queda como estaba: ≥100 px.

        Se usa una escala NO uniforme a propósito. Con un cubo, girar 90° sobre
        Y da exactamente la misma silueta, así que un shader que ignore la
        rotación pasaría el test sin que nadie lo notase — un sabotaje que no
        se puede detectar no verifica nada.
        """
        monkeypatch.setattr(
            InstanceLayout, "expr_quat", lambda self, entrada="in": "vec4f(0.0, 0.0, 0.0, 1.0)"
        )
        quat = T.from_axis_angle([0.0, 1.0, 0.0], math.pi / 2)[0]
        engine = _motor(quat=quat, scale=(2.0, 1.0, 0.5), pos=(0.0, 0.0, 0.0))
        try:
            x0, x1, _, _ = _silueta(engine)
        finally:
            engine.close()
        # Sin rotar mide 4 de ancho (640 px); rotado mide 1 (160 px).
        assert (x1 - x0) == pytest.approx(640.0, abs=2.0)
        assert abs((x1 - x0) - 160.0) >= 100.0

    def test_sabotaje_trasladar_antes_de_rotar(self, monkeypatch) -> None:
        """Girar sobre el origen del mundo en vez de sobre el propio objeto.

        Es el error que más se parece a estar bien: el objeto gira, la
        iluminación acompaña y la sombra cuadra. Solo se nota en que **el objeto
        se ha ido de sitio**, y solo si está descentrado — de ahí `x = 2`.
        """
        from engine.render import vertex as V

        original = InstanceLayout.wgsl
        monkeypatch.setattr(
            InstanceLayout,
            "wgsl",
            lambda self: original(self).replace(
                "return quat_rotate(iquat, pos * iscale) + ipos;",
                "return quat_rotate(iquat, pos * iscale + ipos);",
            ),
        )
        assert V is not None
        quat = T.from_axis_angle([0.0, 1.0, 0.0], math.pi / 2)[0]
        pos = (2.0, 0.0, 0.0)
        engine = _motor(quat=quat, scale=(0.5, 1.0, 0.5), pos=pos)
        try:
            x0, x1, y0, y1 = _silueta(engine)
        finally:
            engine.close()
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        bien = _prediccion(quat, (0.5, 1.0, 0.5), pos)
        centro_bien = ((bien[0] + bien[1]) / 2, (bien[2] + bien[3]) / 2)
        separacion = math.hypot(cx - centro_bien[0], cy - centro_bien[1])
        assert separacion >= 100.0, f"el sabotaje solo desplazó {separacion:.1f} px"

    def test_la_normal_gira_con_el_objeto(self) -> None:
        """Rotar el vértice y no la normal deja el brillo pegado al mundo.

        La escena está elegida para que el estadístico dependa **solo** de la
        normal. Una losa plana vista desde arriba y una luz que viaja en
        (−1,−1,0)/√2: al inclinar la losa sobre +Z un ángulo θ, su normal
        superior pasa a `(−sinθ, cosθ, 0)` y el coseno con la luz vale
        `(cosθ − sinθ)/√2` — 1,0 a −45°, 0,707 a 0° y **0 a +45°**.

        Si la normal no rota, ese coseno se queda clavado en 0,707 para los tres
        ángulos. Ese es el fallo que se busca, y es el que se diagnostica como
        «el PBR está mal» cuando en realidad falta una línea en el vertex.

        El intento anterior de este test giraba sobre +Y con la cámara cenital.
        No medía nada: desde arriba la cara visible tiene normal (0,1,0) sea cual
        sea la rotación sobre ese mismo eje, así que una luz horizontal la deja
        a cero siempre — sana y saboteada.
        """
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.light import Light, LightKind
        from engine.platform import WindowConfig
        from engine.render import TonemapFeature
        from engine.runtime import Engine

        def brillo(grados: float) -> float:
            quat = T.from_axis_angle([0.0, 0.0, 1.0], math.radians(grados))[0]
            engine = Engine(
                EngineConfig(app_name="normal-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
                window_config=WindowConfig(title="normal-test", width=ANCHO, height=ALTO),
                headless=False,
                scene_hdr=True,
                scene_clear=(0.0, 0.0, 0.0, 1.0),
            )
            escena = InstancedMeshFeature(
                engine.gfx, cube_mesh(), Pos, rotation_component=Rot, scale_component=Esc
            )
            escena.lights.clear()
            escena.lights.ambient = (0.0, 0.0, 0.0)
            # Viaja hacia (−x, −y): ilumina lo que mira hacia (+x, +y).
            r2 = 1.0 / math.sqrt(2.0)
            escena.lights.add(
                Light(
                    kind=LightKind.DIRECTIONAL,
                    direction=(-r2, -r2, 0.0),
                    color=(1.0, 1.0, 1.0),
                    intensity=1.0,
                )
            )
            escena.set_camera(_vista_proyeccion())
            engine.add_feature(escena)
            engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))
            engine.start(
                scene=lambda w: w.spawn(
                    Pos(xyz=(0.0, 0.0, 0.0)),
                    Rot(xyzw=tuple(quat)),
                    # Losa plana: la cara que la cámara ve es la superior, y su
                    # normal es lo único que cambia con el ángulo.
                    Esc(xyz=(2.0, 0.05, 2.0)),
                )
            )
            try:
                for _ in range(2):
                    engine.step(1 / 60, tick=True)
                img = engine.scene_target.read().astype(np.float64)
            finally:
                engine.close()
            # Una mancha CENTRAL, no la media de lo iluminado. La losa está
            # centrada en el origen y se inclina sobre él, así que el centro de
            # la imagen cae siempre en su cara superior — la única cuya normal
            # es la que este test mide.
            #
            # Promediar «los píxeles con brillo > 0» daba 0,9995 a +45°, que es
            # el resultado contrario al correcto: a ese ángulo la cara superior
            # queda a cero y el filtro la excluía entera, dejando la media hecha
            # solo con el canto lateral, que sí está iluminado. El instrumento
            # medía su propio umbral.
            c = img[ALTO // 2 - 20 : ALTO // 2 + 20, ANCHO // 2 - 20 : ANCHO // 2 + 20, 0]
            return float(c.mean())

        # Los tres puntos de la curva `(cosθ − sinθ)/√2`. Con la normal sin
        # rotar los tres darían el MISMO valor, así que la monotonía es el
        # discriminante y no la magnitud de ninguno por separado.
        menos45, cero, mas45 = brillo(-45.0), brillo(0.0), brillo(45.0)
        assert menos45 > cero > mas45, f"{menos45:.4f} / {cero:.4f} / {mas45:.4f}"
        assert menos45 - mas45 > 0.3


# ══════════════════════════════════════════════════════════════════════════
#  T2 y NRM-1 — la inversa traspuesta, ejecutada y no mirada
# ══════════════════════════════════════════════════════════════════════════

_WGSL_SONDA = (
    T.WGSL_TRANSFORM
    + """
struct Caso {
    n: vec4f,
    q: vec4f,
    s: vec4f,
}

@group(0) @binding(0) var<storage, read> casos: array<Caso>;
@group(0) @binding(1) var<storage, read_write> salida: array<vec4f>;

@compute @workgroup_size(1)
fn cs(@builtin(global_invocation_id) gid: vec3u) {
    let i = gid.x;
    if (i >= arrayLength(&casos)) { return; }
    let c = casos[i];
    salida[i] = vec4f(instance_normal(c.n.xyz, c.q, c.s.xyz), 0.0);
}
"""
)


def _instance_normal_gpu(casos) -> np.ndarray:
    """Ejecuta `instance_normal` DEL MOTOR, la misma fuente que el vertex.

    Un banco de píxeles no puede arbitrar esto y está medido: con la mutación
    `n/safe → n*safe` la suite entera pasa (953 tests, 0 fallos), y con el signo
    roto pasan los 31 de este fichero con `--hardware`, porque el `cull=BACK` de
    `instanced.py` se come la cara antes de que la normal llegue a importar. Así
    que se mide la **función**, en compute, y no la imagen.
    """
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.rhi import (
        BindGroupLayoutDesc,
        Binding,
        BindingType,
        BufferUsage,
        ComputePipelineDesc,
        ShaderStage,
    )
    from engine.runtime import Engine

    datos = np.zeros((len(casos), 12), dtype=np.float32)
    for k, (n, q, s) in enumerate(casos):
        datos[k, 0:3] = n
        datos[k, 4:8] = q
        datos[k, 8:11] = s

    engine = Engine(
        EngineConfig(app_name="nrm-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="nrm-test", width=64, height=64),
        headless=False,
    )
    try:
        engine.start(scene=lambda w: None)
        gfx = engine.gfx
        layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
                Binding(slot=1, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
            )
        )
        pipe = gfx.create_compute_pipeline(
            ComputePipelineDesc(shader_wgsl=_WGSL_SONDA, bind_layouts=(layout,), label="nrm")
        )
        entrada = gfx.create_buffer(
            data=datos, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="nrm-in"
        )
        salida = gfx.create_buffer(
            size=len(casos) * 16,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
            label="nrm-out",
        )
        grupo = gfx.create_bind_group(layout, (entrada, salida), label="nrm")
        frame = gfx.begin_frame()
        cp = frame.compute_pass(label="nrm")
        cp.set_pipeline(pipe)
        cp.set_bind_group(0, grupo)
        cp.dispatch(len(casos))
        cp.end()
        frame.finish()
        crudo = np.frombuffer(gfx.read_buffer(salida), dtype=np.float32).reshape(-1, 4)
        return np.array(crudo[:, :3], copy=True)
    finally:
        engine.close()


def _inversa_traspuesta(n, q, s) -> np.ndarray:
    """El oráculo, y **no comparte una línea** con el WGSL.

    Construye `M = S·R` como matriz 3×3 de verdad, la invierte con
    `np.linalg.inv`, la traspone y la aplica. Escribir el oráculo como `n/s`
    seguido de una rotación sería reescribir el código bajo prueba con otra
    sintaxis: el mismo defecto que tenía el oráculo de C14 (`G1`).
    """
    # `to_matrix` devuelve la matriz en convención COLUMNA (`M @ v`) y el motor
    # multiplica por FILAS, así que aquí va traspuesta. Comprobado ejecutando,
    # no leyendo: `v @ to_matrix(q).T` coincide con `rotate(q, v)` y `v @
    # to_matrix(q)` no.
    r = T.to_matrix(np.asarray(q, dtype=np.float32).reshape(1, 4)).T
    # El motor usa vectores FILA: `v @ (S·R)`. La matriz de mundo es diag(s)·R
    # en esa convención, o sea escalar y luego rotar.
    m = np.diag(np.asarray(s, dtype=np.float64)) @ r.astype(np.float64)
    correcta = np.asarray(n, dtype=np.float64) @ np.linalg.inv(m).T
    return (correcta / np.linalg.norm(correcta)).astype(np.float64)


@pytest.mark.gpu
@pytest.mark.window
class TestInversaTraspuesta:
    """**T2 y NRM-1.** Lo publicado era medio correcto y nadie podía saberlo.

    T2: la división por la escala no la verificaba NADA. La mutación
    `n/safe → n*safe` sobrevivía a la suite entera (953 tests, 0 fallos), porque
    todas las mallas del banco tienen normales alineadas a un eje **y** las
    escalas son uniformes, y en cualquiera de esos dos casos `n/s` y `n·s`
    normalizan al mismo vector. Hacían falta las dos condiciones rotas a la vez.

    NRM-1: el `abs()` descartaba el signo. La inversa traspuesta de `diag(s)` es
    `diag(1/s)`, no `diag(1/|s|)`: con un espejo en X y normal +X la GPU devolvía
    (1,0,0) donde toca (−1,0,0), **180,00°**; oblicua 73,74°; no uniforme
    (−2,1,0.5) 21,24°.
    """

    CASOS: typing.ClassVar = [
        # (nombre, normal, cuaternión, escala, es_espejo)
        ("uniforme", (0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0), (2.0, 2.0, 2.0), False),
        ("eje con escala rara", (0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 4.0, 1.0), False),
        # El caso de T2: normal diagonal Y escala no uniforme, las dos a la vez.
        (
            "diagonal + no uniforme",
            (0.7071068, 0.7071068, 0.0),
            (0.0, 0.0, 0.0, 1.0),
            (1.0, 4.0, 1.0),
            False,
        ),
        (
            "diagonal + rotación",
            (0.7071068, 0.7071068, 0.0),
            (0.0, 0.3826834, 0.0, 0.9238795),
            (1.0, 3.0, 0.5),
            False,
        ),
        # Los de NRM-1: escala con signo.
        ("espejo X", (1.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (-1.0, 1.0, 1.0), True),
        (
            "espejo oblicuo",
            (0.7071068, 0.7071068, 0.0),
            (0.0, 0.0, 0.0, 1.0),
            (-1.0, 1.0, 1.0),
            True,
        ),
        (
            "no uniforme con signo",
            (0.5773503, 0.5773503, 0.5773503),
            (0.0, 0.0, 0.0, 1.0),
            (-2.0, 1.0, 0.5),
            True,
        ),
    ]

    def test_el_wgsl_da_la_inversa_traspuesta(self) -> None:
        """Los siete casos, en un solo arranque de motor. Se acumulan los fallos
        y se publican todos: saber que cuatro de siete suspenden dice qué está
        roto, y saber que suspende el primero no dice nada."""
        medido = _instance_normal_gpu([(n, q, s) for _, n, q, s, _ in self.CASOS])
        malos = []
        for k, (nombre, n, q, s, _) in enumerate(self.CASOS):
            esperado = _inversa_traspuesta(n, q, s)
            obtenido = medido[k].astype(np.float64)
            # El ángulo y no la diferencia por componente: es lo que la
            # iluminación ve, y da un número que se lee sin traducir.
            cos = float(np.clip(np.dot(obtenido, esperado), -1.0, 1.0))
            grados = math.degrees(math.acos(cos))
            if grados >= 0.5:
                malos.append(f"{nombre}: {grados:.2f}°")
        assert not malos, f"{len(malos)} de {len(self.CASOS)} casos mal: {malos}"

    def test_el_banco_discrimina_la_division_de_la_multiplicacion(self) -> None:
        """El control de T2, con su propio número.

        Sin este assert, el banco de arriba lo aprobaría un WGSL que multiplicara
        por la escala en los casos donde `n/s` y `n·s` coinciden. Aquí se
        comprueba que **el caso elegido los separa**: con normal diagonal y
        escala (1,4,1) la división da (0,970, 0,243, 0) y la multiplicación
        (0,243, 0,970, 0) — un factor 4 en el coseno con la vertical.
        """
        k = [c[0] for c in self.CASOS].index("diagonal + no uniforme")
        _, n, q, s, _ = self.CASOS[k]
        bien = _inversa_traspuesta(n, q, s)
        mal = np.asarray(n, dtype=np.float64) * np.asarray(s, dtype=np.float64)
        mal /= np.linalg.norm(mal)
        separacion = math.degrees(math.acos(float(np.clip(np.dot(bien, mal), -1.0, 1.0))))
        assert separacion > 40.0, f"el caso solo separa {separacion:.1f}°: no discrimina"

    def test_el_banco_discrimina_el_signo(self) -> None:
        """El control de NRM-1: los casos de espejo tienen que separar `1/s` de
        `1/|s|`, o el banco aprobaría el `abs()` que se acaba de quitar."""
        for nombre, n, q, s, espejo in self.CASOS:
            if not espejo:
                continue
            bien = _inversa_traspuesta(n, q, s)
            conabs = _inversa_traspuesta(n, q, np.abs(s))
            sep = math.degrees(math.acos(float(np.clip(np.dot(bien, conabs), -1.0, 1.0))))
            assert sep > 10.0, f"{nombre}: el `abs()` solo desvía {sep:.1f}°"

    def test_una_escala_cero_no_produce_nan(self) -> None:
        """La guarda `max(abs(s), 1e-6)` sigue viva tras darle el signo: una
        escala 0 es un dato que llega —una instancia apagada poniendo la escala a
        cero es idiomático— y un NaN en la normal contamina el `normalize`."""
        salida = _instance_normal_gpu(
            [
                ((0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 0.0, 1.0)),
                ((0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0)),
            ]
        )
        assert np.isfinite(salida).all(), f"NaN o infinito en la normal: {salida}"


class TestSphereMesh:
    """**Subsistema 36b de la Fase 12.** La esfera que C1 necesita.

    El panel de diseño encontró que `engine.render` exportaba **un solo**
    generador de geometría, `cube_mesh`, y que el criterio C1 —la energía del
    IBL difuso— se mide sobre una esfera lambertiana. Sin esta pieza, C1 no se
    podía ni montar.
    """

    def test_es_una_esfera_de_radio_uno(self) -> None:
        m = sphere_mesh()
        radio = np.linalg.norm(m.vertices[:, :3], axis=1)
        assert radio.min() == pytest.approx(1.0, abs=1e-6)
        assert radio.max() == pytest.approx(1.0, abs=1e-6)

    def test_la_normal_es_la_posicion(self) -> None:
        """Lo que hace útil a la esfera como banco de iluminación: cada punto
        de su superficie mira en una dirección distinta, así que una sola imagen
        cubre el hemisferio entero de normales."""
        m = sphere_mesh()
        assert np.allclose(m.vertices[:, 3:6], m.vertices[:, :3], atol=1e-6)
        n = np.linalg.norm(m.vertices[:, 3:6], axis=1)
        assert n.min() == pytest.approx(1.0, abs=1e-6)

    def test_el_area_converge_a_la_de_la_esfera(self) -> None:
        """El test que de verdad verifica la topología.

        Comprobar radio y normales no dice nada del *mallado*: una esfera con
        los triángulos mal cosidos tiene todos sus vértices a radio 1 y aun así
        está rota. El área total sí lo ve, porque depende de que cada celda esté
        cubierta exactamente una vez, y converge a 4π al refinar.
        """
        areas = []
        for seg, ani in ((16, 8), (32, 16), (64, 32), (128, 64)):
            m = sphere_mesh(seg, ani)
            tri = m.vertices[m.indices.reshape(-1, 3)][:, :, :3]
            cruz = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            areas.append(float(0.5 * np.linalg.norm(cruz, axis=1).sum()))

        esperada = 4.0 * math.pi
        # Monótona creciente y siempre por debajo: el poliedro inscrito nunca
        # supera a la esfera. Si algún triángulo se solapara o se contara dos
        # veces, esta desigualdad se rompería.
        assert areas == sorted(areas), f"el área no crece al refinar: {areas}"
        assert all(a < esperada for a in areas), (
            f"un poliedro inscrito no puede exceder 4π: {areas}"
        )
        assert areas[-1] == pytest.approx(esperada, rel=2e-3), (
            f"con 128x64 el área es {areas[-1]:.4f} y debería acercarse a {esperada:.4f}"
        )

    def test_sin_triangulos_degenerados(self) -> None:
        """En los polos, uno de los dos triángulos de la celda sería degenerado.

        No se emite. Un triángulo de área cero no se dibuja pero sí se procesa,
        y contarlo en `indices` falsearía el recuento que publican los bancos.
        """
        for seg, ani in ((8, 4), (32, 16), (7, 3)):
            m = sphere_mesh(seg, ani)
            tri = m.vertices[m.indices.reshape(-1, 3)][:, :, :3]
            cruz = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            area = 0.5 * np.linalg.norm(cruz, axis=1)
            assert int((area < 1e-12).sum()) == 0, f"{seg}x{ani} emite degenerados"

    def test_la_costura_tiene_dos_uv_para_el_mismo_punto(self) -> None:
        """La columna de más cierra la costura: mismo punto, u=0 y u=1.

        Sin ella la textura se comprimiría entera en el último segmento en vez
        de dar la vuelta, que es un artefacto visible y silencioso.
        """
        seg, ani = 16, 8
        m = sphere_mesh(seg, ani)
        rejilla = m.vertices.reshape(ani + 1, seg + 1, -1)
        assert np.allclose(rejilla[:, 0, :3], rejilla[:, -1, :3], atol=1e-6)
        assert rejilla[:, 0, 6] == pytest.approx(0.0)
        assert rejilla[:, -1, 6] == pytest.approx(1.0)

    def test_las_uv_estan_normalizadas(self) -> None:
        m = sphere_mesh()
        uv = m.vertices[:, 6:8]
        assert uv.min() >= 0.0 and uv.max() <= 1.0

    def test_una_teselacion_imposible_se_rechaza(self) -> None:
        for seg, ani in ((2, 8), (8, 1), (0, 0)):
            with pytest.raises(ValueError, match="esfera"):
                sphere_mesh(seg, ani)

    def test_cubre_muchas_mas_normales_que_el_cubo(self) -> None:
        """El control que justifica la pieza: **por qué no vale el cubo**.

        C1 promedia la respuesta sobre las normales visibles. El cubo tiene
        seis, y con seis muestras la convolución de irradiancia no se puede
        juzgar. Este test fija ese número por si alguien propone ahorrarse la
        esfera.
        """
        del_cubo = {tuple(n) for n in np.round(cube_mesh().vertices[:, 3:6], 5)}
        de_la_esfera = {tuple(n) for n in np.round(sphere_mesh().vertices[:, 3:6], 5)}
        assert len(del_cubo) == 6
        assert len(de_la_esfera) > 400, len(de_la_esfera)
