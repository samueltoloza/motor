"""Criterio C6 de la Fase 10 — sombras.

El criterio falla si (a) el **borde** de la sombra de un oclusor conocido se
desvía de la posición predicha analíticamente más de **1 px** a 1280×720, o (b)
los sabotajes de **acné** (sesgo cero) y de **despegue** (sesgo excesivo) no
separan por 2× en esa misma métrica.

**El estadístico es la posición del borde, no el área.** El panel midió que con
área cuatro sistemas rotos distintos separan 1,000×: no discrimina nada.

La escena es analítica de punta a punta. Un cubo unitario flotando sobre un
suelo plano, luz direccional viajando en (1, −1, 0)/√2, cámara ortográfica
cenital. Con esa luz, un punto `p` del oclusor proyecta sobre el suelo en
`x = p.x + p.y`, así que el borde lejano de la sombra cae en **x = 3,0 exacto**
(esquina del cubo en x = 0,5, y = 2,5). No hay ninguna imagen de referencia: hay
un número.

El borde se mide por **cruce del 50 %** con interpolación lineal entre píxeles,
que da resolución subpíxel; el fotograma se lee del target HDR, antes del tone
mapping, para que la curva no toque el contraste que define el cruce.

Números medidos en esta máquina (mapa de 2.048², 1 px = 0,00625 unidades):

| Configuración | Error de borde | Moteado en zona iluminada |
|---|---|---|
| Sana (0,0015 / 0,004) | **−0,781 px** | 0,00 % |
| **Acné** (0 / 0) | **+140,515 px** | **57,63 %** |
| **Despegue** (0,05 / 0,5) | **−80,000 px** | 0,00 % |

Separación: **180×** el acné y **102×** el despegue, contra el 2× que exige la
regla. Y el hallazgo que fijó el sesgo por omisión: el sesgo de **profundidad no
mueve el borde** (0,0015 y 0,0030 dan +0,000 px los dos) porque desplaza el punto
a lo largo de la luz, y eso no cambia dónde proyecta; el de **normal lo mueve su
propia magnitud**.
"""

import numpy as np
import pytest

from engine.ecs import World, component, f32, tag
from engine.render import (
    ShadowMap,
    ShadowMapFeature,
    light_view_proj,
    look_to,
    orthographic,
)
from engine.render.instanced import InstancedMeshFeature, MeshData, MeshGroup, cube_mesh

# -- la escena, y su verdad analítica ----------------------------------------

ANCHO, ALTO = 1280, 720
EXTENT_X = 4.0  # semiancho del volumen de cámara en X → 8 unidades de mundo
EXTENT_Y = EXTENT_X * ALTO / ANCHO  # 2,25: conserva el aspecto

#: Dirección en la que **viaja** la luz. 45° en el plano XZ=0.
LUZ = (1.0 / np.sqrt(2.0), -1.0 / np.sqrt(2.0), 0.0)

#: Centro del cubo en el mundo. Con `world = pos*0.5 + ipos`, el cubo unitario
#: va de 1,5 a 2,5 en Y y de −0,5 a 0,5 en X.
CUBO = (0.0, 2.0, 0.0)

#: El borde lejano de la sombra, en unidades de mundo. Con `-dx/dy = 1`, la
#: proyección es `x_s = p.x + p.y`, máxima en la esquina (0,5 · 2,5).
BORDE_ANALITICO = 3.0

#: Tamaño del píxel en unidades de mundo. La puerta de 1 px es esto.
PX_MUNDO = (2.0 * EXTENT_X) / ANCHO


@component
class Pos:
    xyz: tuple[f32, 3]


@tag
class Suelo: ...


@tag
class Oclusor: ...


def _plano(lado: float) -> MeshData:
    """Suelo en y=0, normal +Y. Los vértices van al doble: `pos*0.5`."""
    h = lado
    v = np.zeros((4, 8), dtype=np.float32)
    v[:, :3] = [(-h, 0, -h), (h, 0, -h), (h, 0, h), (-h, 0, h)]
    v[:, 4] = 1.0  # normal +Y
    v[:, 6:8] = [(0, 0), (1, 0), (1, 1), (0, 1)]
    # Orden antihorario visto desde arriba (+Y), que es de donde mira la cámara.
    return MeshData(vertices=v, indices=np.array([0, 2, 1, 0, 3, 2], dtype=np.uint32))


def _camara_cenital() -> np.ndarray:
    """Ortográfica mirando hacia abajo. `x` de mundo → columna de píxel, lineal.

    El «arriba» es (0, 0, −1) y no (0, 0, +1) **a propósito**: con el segundo,
    `right = fwd × up` sale (−1, 0, 0) y la imagen queda espejada en X. La
    primera versión de este test medía la sombra en x ∈ [−2,98, −0,98] y la
    geometría la pone en [1, 3] — el mismo módulo con el signo cambiado, que es
    exactamente el aspecto que tiene una escena simétrica cuando la convención
    está invertida y nadie lo comprueba con un número.
    """
    vista = look_to(
        np.array([0.0, 10.0, 0.0], dtype=np.float32),
        np.array([0.0, -1.0, 0.0], dtype=np.float32),
        np.array([0.0, 0.0, -1.0], dtype=np.float32),
    )
    proj = orthographic(-EXTENT_X, EXTENT_X, -EXTENT_Y, EXTENT_Y, 0.01, 40.0)
    return (vista @ proj).astype(np.float32)


def _x_de_pixel(px: float) -> float:
    """Columna (con parte fraccionaria) → x de mundo. El inverso de la cámara."""
    return ((px + 0.5) / ANCHO * 2.0 - 1.0) * EXTENT_X


def _borde_por_cruce(fila: np.ndarray, *, desde: int, hasta: int) -> float:
    """Columna del cruce del 50 %, con interpolación lineal. Resolución subpíxel.

    Se busca **de derecha a izquierda** desde la zona iluminada hacia la sombra:
    el primer cruce viniendo de fuera es el borde lejano, y así un artefacto en
    el interior de la sombra no lo desplaza.
    """
    tramo = fila[desde:hasta].astype(np.float64)
    lo, hi = float(tramo.min()), float(tramo.max())
    if hi - lo < 1e-6:
        raise AssertionError("el tramo no tiene contraste: no hay borde que medir")
    norm = (tramo - lo) / (hi - lo)
    # Recorrido desde el extremo derecho (iluminado) hacia la izquierda.
    for i in range(len(norm) - 1, 0, -1):
        a, b = norm[i - 1], norm[i]
        if a < 0.5 <= b:
            t = (0.5 - a) / (b - a)
            return desde + (i - 1) + t
    raise AssertionError("no se encontró cruce del 50 % en el tramo")


def _z_de_fila(fila: float) -> float:
    """Fila (con parte fraccionaria) → z de mundo. El inverso de la cámara.

    El signo **está medido, no supuesto**: con `up = (0, 0, −1)` la fila crece
    hacia +z, y así lo confirma el test que mide un oclusor desplazado en z. La
    versión con el signo contrario da el mismo módulo, que es exactamente el
    aspecto que tiene una convención invertida en una escena simétrica.
    """
    return ((fila + 0.5) / ALTO * 2.0 - 1.0) * EXTENT_Y


def _motor(
    *,
    shadow_map: ShadowMap | None = None,
    size: int = 2048,
    cubo=CUBO,
    extent: float = EXTENT_X,
    depth: float = 40.0,
):
    """Escena completa con sombra, devuelta lista para `step`.

    `extent` y `depth` son la caja de la luz. Con los valores por omisión, la
    caja **cubre todo el suelo visible**, así que las dos guardas de
    `shadow_factor` —fuera del mapa y fuera del volumen— no se ejecutan nunca;
    encogerla es la única forma de llegar a ellas.
    """
    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.render import TonemapFeature
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="sombra-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="sombra-test", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    mapa = shadow_map if shadow_map is not None else ShadowMap(engine.gfx, size=size)
    mapa.view_proj = light_view_proj(LUZ, center=(1.0, 0.0, 0.0), extent=extent, depth=depth)
    escena = InstancedMeshFeature(
        engine.gfx,
        [
            MeshGroup(mesh=_plano(8.0), tag=Suelo),
            MeshGroup(mesh=cube_mesh(), tag=Oclusor),
        ],
        Pos,
        shadow=mapa,
    )
    escena.lights.clear()
    escena.lights.ambient = (0.1, 0.1, 0.1)
    from engine.light import Light, LightKind

    escena.lights.add(
        Light(kind=LightKind.DIRECTIONAL, direction=LUZ, color=(1.0, 1.0, 1.0), intensity=1.0)
    )
    escena.set_camera(_camara_cenital())
    engine.add_feature(ShadowMapFeature(engine.gfx, escena, mapa))
    engine.add_feature(escena)
    engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

    def poblar(world: World) -> None:
        world.spawn(Pos(xyz=(0.0, 0.0, 0.0)), Suelo())
        world.spawn(Pos(xyz=cubo), Oclusor())

    engine.start(scene=poblar)
    return engine, mapa


def _fotograma(engine) -> np.ndarray:
    for _ in range(2):  # el primero deja los buffers de instancia recién subidos
        engine.step(1 / 60, tick=True)
    return engine.scene_target.read().astype(np.float64)


def _borde_medido(engine) -> tuple[float, np.ndarray]:
    """Devuelve (x de mundo del borde, fila usada)."""
    img = _fotograma(engine)
    fila = img[ALTO // 2, :, 0]
    # Tramo a la derecha del cubo (que ocupa x ∈ [−0,5, 0,5]) y dentro del suelo.
    desde = int((0.7 / EXTENT_X * 0.5 + 0.5) * ANCHO)
    hasta = int((3.9 / EXTENT_X * 0.5 + 0.5) * ANCHO)
    px = _borde_por_cruce(fila, desde=desde, hasta=hasta)
    return _x_de_pixel(px), fila


class TestMatrizDeLaLuz:
    """`light_view_proj` sola, sin adaptador. CPU pura."""

    def test_normaliza_la_direccion(self) -> None:
        """La escena del criterio usa una dirección ya unitaria, así que quitar
        la normalización **no cambiaba un píxel** y la mutación sobrevivía. Con
        una dirección de módulo 2 la caja de la luz se iría al doble de lejos."""
        unitaria = light_view_proj(LUZ)
        escalada = light_view_proj(tuple(2.0 * c for c in LUZ))
        assert np.allclose(unitaria, escalada, atol=1e-5), (
            "la matriz depende del módulo de la dirección: falta normalizar"
        )

    def test_rechaza_una_direccion_nula(self) -> None:
        with pytest.raises(ValueError):
            light_view_proj((0.0, 0.0, 0.0))

    def test_la_proyeccion_es_ortografica(self) -> None:
        """La última fila `(0, 0, 0, 1)` es lo que hace que `clip.w` valga 1.

        Documenta por qué la división por `w` del muestreo **no se puede
        comprobar** con esta luz: con ortográfica es la identidad, y quitarla
        sobrevive a la campaña. El día que haya un foco, deja de serlo.
        """
        m = light_view_proj(LUZ)
        assert np.allclose(m[:, 3], [0.0, 0.0, 0.0, 1.0], atol=1e-6), (
            f"la columna de w es {m[:, 3]}: la proyección no es ortográfica"
        )


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioC6:
    def test_el_borde_cae_donde_lo_predice_la_geometria(self) -> None:
        """Cláusula (a): ≤ 1 px a 1280×720."""
        engine, _ = _motor()
        try:
            x, _ = _borde_medido(engine)
        finally:
            engine.close()
        error_px = abs(x - BORDE_ANALITICO) / PX_MUNDO
        assert error_px <= 1.0, (
            f"el borde cae en x={x:.5f} y la geometría lo pone en "
            f"{BORDE_ANALITICO}: {error_px:.3f} px"
        )

    def test_sabotaje_sesgo_cero_acne(self) -> None:
        """Sabotaje 1: sin sesgo, la superficie se auto-sombrea.

        El acné no mueve el borde «de verdad»: llena de manchas la zona
        iluminada, y el primer cruce del 50 % viniendo de fuera cae sobre una
        mancha. Que la métrica de **posición** lo cace es justo lo que el área no
        haría: un moteado uniforme cambia el área un porcentaje pequeño.
        """
        engine, _sin_usar = _motor()
        try:
            sano, _ = _borde_medido(engine)
        finally:
            engine.close()
        engine2, mapa2 = _motor()
        try:
            mapa2.depth_bias = 0.0
            mapa2.normal_bias = 0.0
            roto, _ = _borde_medido(engine2)
        finally:
            engine2.close()
        e_sano = abs(sano - BORDE_ANALITICO) / PX_MUNDO
        e_roto = abs(roto - BORDE_ANALITICO) / PX_MUNDO
        assert e_sano <= 1.0
        assert e_roto > 2.0 * max(e_sano, 1.0), (
            f"el acné desvía {e_roto:.3f} px contra {e_sano:.3f} px del sano"
        )

    def test_sabotaje_sesgo_excesivo_despegue(self) -> None:
        """Sabotaje 2: con sesgo grande la sombra se despega del objeto."""
        engine, _ = _motor()
        try:
            sano, _ = _borde_medido(engine)
        finally:
            engine.close()
        engine2, mapa2 = _motor()
        try:
            mapa2.depth_bias = 0.05
            mapa2.normal_bias = 0.5
            roto, _ = _borde_medido(engine2)
        finally:
            engine2.close()
        e_sano = abs(sano - BORDE_ANALITICO) / PX_MUNDO
        e_roto = abs(roto - BORDE_ANALITICO) / PX_MUNDO
        assert e_sano <= 1.0
        assert e_roto > 2.0 * max(e_sano, 1.0), (
            f"el despegue desvía {e_roto:.3f} px contra {e_sano:.3f} px del sano"
        )

    def test_el_pase_de_sombra_esta_en_la_secuencia_y_dibuja(self) -> None:
        """PRE-ESCENA de verdad, y con draws: `draws > 0` es lo único que separa
        «se dibujó» de «se abrió el pase y no se emitió nada»."""
        engine, _ = _motor()
        try:
            stats = engine.step(1 / 60, tick=True)
            assert engine.declared_passes == (("shadow", 0), ("scene", 1), ("post", 2))
            assert engine.executed_passes == engine.declared_passes
            sombra = next(f for f in engine.context.features if isinstance(f, ShadowMapFeature))
            assert sombra.draws == 2, "el pase de sombra tiene que dibujar suelo y oclusor"
            assert stats.draws >= 5
        finally:
            engine.close()

    def test_el_sesgo_de_normal_mueve_el_borde_su_propia_magnitud(self) -> None:
        """La cuenta que fijó `DEFAULT_NORMAL_BIAS`, ahora ejecutada.

        Estaba en un comentario del módulo y no la comprobaba nadie: el sesgo de
        normal desplaza el borde **hacia el oclusor** en su propia magnitud, y el
        de profundidad no lo mueve nada. Medido aquí (1 px = 0,00625 unidades):

        | normal_bias | error de borde |
        |---|---|
        | 0,000 | +0,000 px |
        | 0,004 | −0,781 px |
        | 0,020 | −3,124 px |

        Sin esto, invertir el signo del sesgo de normal sobrevivía a la campaña
        de mutación: mueve el borde 1,48 px, y las dos mitades caben bajo la
        puerta de 1 px del criterio.
        """
        medido = {}
        for normal_bias in (0.0, 0.004, 0.020):
            engine, mapa = _motor()
            try:
                mapa.normal_bias = normal_bias
                x, _ = _borde_medido(engine)
            finally:
                engine.close()
            medido[normal_bias] = (x - BORDE_ANALITICO) / PX_MUNDO

        assert medido[0.0] == pytest.approx(0.0, abs=0.2), (
            f"sin sesgo de normal el borde debería caer clavado y da {medido[0.0]:.3f} px"
        )
        for normal_bias in (0.004, 0.020):
            esperado = -normal_bias / PX_MUNDO
            # El desplazamiento es el del sesgo con su signo; la tolerancia de
            # 0,25 px cubre el suelo del estimador de borde (medio téxel).
            assert medido[normal_bias] == pytest.approx(esperado, abs=0.25), (
                f"con sesgo {normal_bias} el borde se mueve {medido[normal_bias]:.3f} px "
                f"y su propia magnitud son {esperado:.3f} px"
            )

    def test_el_acne_pide_los_dos_sesgos_a_cero(self) -> None:
        """**El resultado incómodo de la campaña**, escrito como test.

        Los dos sesgos por omisión son **redundantes en esta escena**: cada uno
        por su cuenta evita el acné, y solo fallan los dos a cero. Medido también
        sobre un plano inclinado 40° —la superficie casi rasante para la que el
        módulo dice que existe el sesgo de profundidad—: 30,5 % de moteado con
        los dos a cero, 0,00 % con cualquiera de los dos puesto.

        O sea que **el criterio C6 no justifica ninguno de los dos por separado**,
        solo su conjunción. Queda declarado como deuda en vez de tapado: poner
        `DEFAULT_DEPTH_BIAS` a cero no rompe nada que este banco mida.
        """
        errores = {}
        for depth_bias, normal_bias in ((0.0, 0.004), (0.0015, 0.0), (0.0, 0.0)):
            engine, mapa = _motor()
            try:
                mapa.depth_bias = depth_bias
                mapa.normal_bias = normal_bias
                x, _ = _borde_medido(engine)
            finally:
                engine.close()
            errores[depth_bias, normal_bias] = abs(x - BORDE_ANALITICO) / PX_MUNDO

        assert errores[0.0, 0.004] <= 1.0, "el sesgo de normal solo ya evita el acné"
        assert errores[0.0015, 0.0] <= 1.0, "el sesgo de profundidad solo ya evita el acné"
        assert errores[0.0, 0.0] > 100.0, (
            f"con los dos a cero el acné debería ser evidente y da {errores[0.0, 0.0]:.1f} px"
        )

    def test_la_sombra_cae_en_la_misma_z_que_su_oclusor(self) -> None:
        """La luz viaja en el plano XY: la sombra **no se mueve en z**.

        El eje U del mapa de sombra corre a lo largo de z, y la escena del
        criterio es simétrica en z: con el cubo en z = 0, espejar la U del mapa
        **no cambia un solo píxel** y la mutación sobrevivía entera. Con el cubo
        en z = 1,5 la sombra tiene que seguir ahí; espejada, se va a z = −1,5.
        """
        z_cubo = 1.5
        engine, _ = _motor(cubo=(0.0, 2.0, z_cubo))
        try:
            img = _fotograma(engine)
        finally:
            engine.close()
        # Columnas dentro de la sombra, lejos del cubo y del borde del suelo.
        desde = int((1.4 / EXTENT_X * 0.5 + 0.5) * ANCHO)
        hasta = int((2.6 / EXTENT_X * 0.5 + 0.5) * ANCHO)
        banda = img[:, desde:hasta, 0].mean(axis=1)
        umbral = 0.5 * (banda.max() + banda.min())
        filas = np.flatnonzero(banda < umbral)
        assert filas.size > 50, "no se encontró sombra en la banda: el test no mide nada"
        z_sombra = _z_de_fila(float(filas.mean()))
        assert z_sombra == pytest.approx(z_cubo, abs=0.15), (
            f"la sombra cae en z={z_sombra:.4f} y su oclusor está en z={z_cubo}"
        )

    def test_lo_que_la_luz_no_alcanza_sigue_iluminado(self) -> None:
        """Fuera del mapa se devuelve **iluminado**, no sombra.

        Es el «el mundo se oscurece al alejarse» que el módulo advierte en un
        comentario y que no comprobaba nadie: con la caja de la luz por omisión
        el suelo visible cabe entero dentro del mapa, así que la guarda **nunca
        se ejecutaba** y devolver 0 ahí sobrevivía a la campaña.

        Con la caja encogida a 1,5 unidades, el suelo lejano cae fuera y tiene
        que seguir tan iluminado como el cercano.
        """
        engine, _ = _motor(extent=1.5)
        try:
            img = _fotograma(engine)
        finally:
            engine.close()
        fila = img[ALTO // 2, :, 0]

        def brillo(x0: float, x1: float) -> float:
            desde = int((x0 / EXTENT_X * 0.5 + 0.5) * ANCHO)
            hasta = int((x1 / EXTENT_X * 0.5 + 0.5) * ANCHO)
            return float(np.median(fila[desde:hasta]))

        dentro = brillo(-0.2, 0.2)  # bajo el mapa, iluminado
        fuera = brillo(3.2, 3.9)  # más allá de la caja de la luz
        assert dentro > 0.05, "la zona de referencia no está iluminada: el test no mide nada"
        assert fuera > 0.8 * dentro, (
            f"fuera del mapa el suelo cae a {fuera:.4f} contra {dentro:.4f} de dentro: "
            f"lo que la luz no alcanza se está pintando como sombra"
        )

    def test_sin_sombra_la_zona_esta_iluminada(self) -> None:
        """Control: con el mapa apagado no hay borde que medir en ese tramo.

        Es la pareja que demuestra que el test de arriba mide la sombra y no un
        artefacto de la escena — si el borde apareciera igual con las sombras
        desactivadas, no estaría midiendo sombras.
        """
        engine, mapa = _motor()
        try:
            mapa.enabled = False
            img = _fotograma(engine)
            fila = img[ALTO // 2, :, 0]
            desde = int((0.7 / EXTENT_X * 0.5 + 0.5) * ANCHO)
            hasta = int((3.9 / EXTENT_X * 0.5 + 0.5) * ANCHO)
            tramo = fila[desde:hasta]
            contraste = float(tramo.max() - tramo.min())
            assert contraste < 0.05, (
                f"sin sombra el tramo debería ser plano y varía {contraste:.4f}"
            )
        finally:
            engine.close()
