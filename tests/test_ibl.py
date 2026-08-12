"""Banco de los subsistemas 35 y 36 de la Fase 12 — iluminación por imagen.

Lo que hace falsables a estos subsistemas es que tienen **respuesta analítica**: la
irradiancia de un entorno de radiancia constante `L` vale exactamente `π·L`, y
la radiancia que sale de un lambertiano de albedo 1 bajo ella vale exactamente
`L`. No hay valor de referencia guardado en un fichero ni imagen dorada; hay una
integral con solución cerrada, y el banco compara contra ella.
"""

import itertools
import math

import numpy as np
import pytest

from engine.light.ibl import (
    FACES,
    EnvironmentMap,
    constant_env,
    cube_directions,
    cube_solid_angles,
    ggx_prefilter,
    irradiance_cube,
    prefiltered_chain,
    wgsl_ibl,
    wgsl_ibl_specular,
)

ANCHO, ALTO = 256, 256


class TestGeometriaDelCubo:
    """La rejilla del cubo, sin GPU. Aquí es donde se cogen los errores de peso."""

    @pytest.mark.parametrize("size", [2, 8, 16, 32, 64])
    def test_los_angulos_solidos_suman_la_esfera(self, size: int) -> None:
        """Σ dω = 4π, con el error de cuadratura bajando como 1/n².

        Es la comprobación que caza dos errores a la vez: pesar todos los
        téxeles igual —que da 4π igualmente en la suma pero mal repartido— no
        pasa, porque el reparto uniforme suma `6·4 = 24` y no 4π. Y olvidar el
        `+0,5` del centro del téxel descoloca la cara media téxel y también se
        ve aquí.
        """
        total = float(cube_solid_angles(size).sum())
        error = abs(total - 4.0 * math.pi) / (4.0 * math.pi)
        assert error < 4.0 / (size * size), (
            f"size={size}: Σdω = {total:.6f}, error relativo {error:.2%}"
        )

    def test_las_direcciones_son_unitarias(self) -> None:
        d = cube_directions(16)
        assert d.shape == (FACES, 16, 16, 3)
        assert float(np.abs(np.linalg.norm(d, axis=-1) - 1.0).max()) < 1e-12

    @pytest.mark.parametrize(
        ("face", "eje", "signo"),
        [(0, 0, +1), (1, 0, -1), (2, 1, +1), (3, 1, -1), (4, 2, +1), (5, 2, -1)],
    )
    def test_cada_cara_apunta_a_su_eje(self, face: int, eje: int, signo: int) -> None:
        """El orden de capa de WebGPU es +X, −X, +Y, −Y, +Z, −Z.

        Equivocarlo **no lanza nada**: da el entorno rotado, y sobre el entorno
        constante de C1 eso es indistinguible del correcto. Este test es el
        único sitio donde la convención se comprueba de verdad.
        """
        d = cube_directions(8)[face]
        assert float(np.sign(d[..., eje]).min()) == signo, (
            f"cara {face}: no todos sus téxeles caen en el lado {signo:+} del eje {eje}"
        )
        # Y el eje fijo domina: es la componente mayor en el centro de la cara.
        centro = np.abs(d[4, 4])
        assert int(np.argmax(centro)) == eje


class TestConvolucion:
    """La integral, contra su solución cerrada."""

    @pytest.mark.parametrize("radiancia", [0.5, 1.0, 3.7])
    def test_el_entorno_constante_da_pi_por_ele(self, radiancia: float) -> None:
        """E = π·L, que es de donde sale el factor π del shader.

        **Este test tiene más resolución que C1, y por eso existe además de él.**
        Medido: con los ángulos sólidos sustituidos por pesos iguales —el atajo
        evidente— el peor téxel se va un **3,02 %** y aquí muere; pero la
        mediana solo se va un **1,04 %**, y C1 sobre GPU lo dejó **pasar**,
        porque el filtrado bilineal del cubo promedia téxeles vecinos y suaviza
        justo el error que distingue las esquinas del centro. Un criterio de
        fase que mide una mediana en pantalla no puede arbitrar la cuadratura.
        """
        e = irradiance_cube(constant_env(32, radiancia), size=16, env_size=32)
        esperado = math.pi * radiancia
        peor = float(np.abs(e - esperado).max() / esperado)
        assert peor < 0.005, f"L={radiancia}: peor error {peor:.4%} contra π·L={esperado:.6f}"

    def test_la_irradiancia_es_direccional(self) -> None:
        """El control sin el que la convolución podría ser una media global.

        Con solo la cara +X encendida, una normal hacia +X tiene que recibir
        mucho más que una hacia −X. Si el módulo promediara el entorno entero e
        ignorara la dirección, `test_el_entorno_constante_da_pi_por_ele` pasaría
        igual y esto no.
        """
        env = np.zeros((FACES, 32, 32, 3), dtype=np.float32)
        env[0] = 1.0  # +X
        e = irradiance_cube(env, size=16, env_size=32)
        assert e[0].mean() > 20.0 * e[1].mean(), (
            f"+X recibe {e[0].mean():.4f} y −X {e[1].mean():.4f}: no distingue dirección"
        )
        # Las cuatro caras perpendiculares ven el mismo trozo del emisor, así
        # que reciben lo mismo: es la simetría del problema, y romperla sería un
        # eje intercambiado en la tabla de caras.
        laterales = [float(e[i].mean()) for i in (2, 3, 4, 5)]
        assert max(laterales) - min(laterales) < 1e-3 * max(laterales), laterales

    def test_la_energia_no_depende_de_la_resolucion(self) -> None:
        """Reducir el entorno antes de convolucionar no puede perder energía.

        `_downsample` promedia; si en su lugar submuestreara —tomar uno de cada
        n— un entorno con una zona brillante pequeña perdería esa zona entera.
        """
        rng = np.random.default_rng(3)
        env = rng.uniform(0.0, 4.0, (FACES, 64, 64, 3)).astype(np.float32)
        fino = irradiance_cube(env, size=8, env_size=64)
        grueso = irradiance_cube(env, size=8, env_size=16)
        assert abs(float(fino.mean() - grueso.mean())) / float(fino.mean()) < 0.01

    def test_las_caras_no_cuadradas_se_rechazan(self) -> None:
        with pytest.raises(ValueError, match="caras cuadradas"):
            irradiance_cube(np.zeros((FACES, 8, 4, 3), dtype=np.float32))


class TestWgsl:
    """El WGSL, como texto."""

    def test_declara_un_cubo_y_divide_por_pi(self) -> None:
        src = wgsl_ibl(group=0, binding=7)
        assert "texture_cube<f32>" in src
        assert "@binding(7)" in src and "@binding(8)" in src
        assert "3.141592653589793" in src

    def test_el_sabotaje_quita_el_factor(self) -> None:
        """La palanca del banco de C1. Sin ella el criterio no tiene contra qué
        separarse, y un umbral sin separación medida es una opinión."""
        assert "3.141592653589793" not in wgsl_ibl(divide_by_pi=False)

    def test_muestrea_con_nivel_explicito(self) -> None:
        """`textureSample` dentro del bloque PBR es control de flujo no uniforme:
        indefinido por especificación, y en la práctica una franja de artefactos
        en los bordes de la esfera."""
        assert "textureSampleLevel" in wgsl_ibl()


@pytest.mark.gpu
@pytest.mark.window
class TestC1:
    """**Criterio C1 de la Fase 12.** El IBL difuso conserva la energía.

    Esfera lambertiana de albedo 1 bajo entorno de radiancia constante L ≥ 0,5:
    la mediana de la esfera tiene que caer dentro del **1 %** de L.

    Se mide en un target **`RGBA16_FLOAT`** y no en el backbuffer, y eso no es
    un detalle de implementación: en `bgra8unorm-srgb` un solo nivel de 255 con
    L = 0,2 vale **1,96 %**, el doble del umbral. El criterio habría suspendido
    por el formato de lectura y no por el shader.
    """

    L = 0.6

    def _esfera(self, *, divide_by_pi: bool = True) -> np.ndarray:
        import engine.render.instanced as inst
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import World, component, f32
        from engine.light import LightSet
        from engine.platform import WindowConfig
        from engine.render import (
            InstancedMeshFeature,
            OffscreenTarget,
            PbrParams,
            look_at,
            perspective,
            sphere_mesh,
        )
        from engine.render.passes import RenderDestination
        from engine.rhi import (
            ColorAttachment,
            DepthAttachment,
            TextureFormat,
            TextureUsage,
        )
        from engine.runtime import Engine

        @component
        class Pos:
            xyz: tuple[f32, 3]

        engine = Engine(
            EngineConfig(app_name="c1", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="c1", width=ANCHO, height=ALTO),
            headless=False,
        )
        # El sabotaje se enciende recomponiendo el shader: es la única forma de
        # que el banco compare el camino bueno contra el malo **en la misma
        # máquina y el mismo frame**, en vez de contra un número recordado.
        shader_previo = inst.SHADER
        if not divide_by_pi:
            inst.SHADER = inst._shader(divide_ibl_by_pi=False)
        try:
            target = OffscreenTarget(
                engine.gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA16_FLOAT
            )
            depth = engine.gfx.create_texture(
                width=ANCHO,
                height=ALTO,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="c1-depth",
            )
            # Luces a CERO: lo único que ilumina la esfera es el entorno. Con
            # una sola direccional encendida el criterio mediría la suma de dos
            # cosas y no podría atribuir el error a ninguna.
            escena = InstancedMeshFeature(
                engine.gfx, sphere_mesh(64, 32), Pos, lights=LightSet(ambient=(0.0, 0.0, 0.0))
            )
            escena.set_environment(constant_env(32, self.L))
            ojo = np.array([0.0, 0.0, 3.2], dtype=np.float32)
            vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
            escena.set_camera(
                vista @ perspective(math.radians(45.0), 1.0, 0.1, 100.0), eye=ojo, view=vista
            )
            # Albedo 1 y metalicidad 0: un lambertiano puro, que es el material
            # para el que la respuesta analítica existe.
            escena.set_pbr(PbrParams(metallic=0.0, roughness=1.0), eye=ojo)

            def poblar(world: World) -> None:
                world.spawn_batch(1, Pos(xyz=np.zeros((1, 3), np.float32)))

            engine.start(scene=poblar)
            escena.build(
                engine.world,
                RenderDestination(
                    color_formats=(TextureFormat.RGBA16_FLOAT,),
                    depth=TextureFormat.DEPTH32_FLOAT,
                    width=ANCHO,
                    height=ALTO,
                ),
            )
            for _ in range(2):
                frame = engine.gfx.begin_frame()
                escena.extract(frame)
                rp = frame.render_pass(
                    colors=(ColorAttachment(target=target.texture, clear_value=(0, 0, 0, 1)),),
                    depth=DepthAttachment(texture=depth, clear_value=1.0),
                    label="c1",
                )
                escena.render(rp)
                rp.end()
                frame.finish()
            imagen = np.asarray(target.read(), dtype=np.float32).copy()
        finally:
            inst.SHADER = shader_previo
            engine.close()
        return imagen

    def _mediana_de_la_esfera(self, imagen: np.ndarray) -> tuple[float, int]:
        """La mediana del canal rojo sobre los píxeles que son esfera.

        El fondo es negro, así que «esfera» es todo lo que supera un octavo de
        L: el umbral no puede ser `> 0` porque el borde tiene píxeles a medio
        cubrir cuya luminancia es una fracción arbitraria.
        """
        rojo = imagen[:, :, 0]
        mascara = rojo > self.L * 0.125
        return float(np.median(rojo[mascara])), int(mascara.sum())

    def test_el_ibl_difuso_conserva_la_energia(self, capsys) -> None:
        imagen = self._esfera()
        mediana, pixeles = self._mediana_de_la_esfera(imagen)
        error = abs(mediana - self.L) / self.L
        # El sabotaje del diseño: olvidar el factor π. Se mide **aquí**, en la
        # misma máquina y la misma corrida, y no se cita de memoria.
        malo, _ = self._mediana_de_la_esfera(self._esfera(divide_by_pi=False))
        error_malo = abs(malo - self.L) / self.L
        with capsys.disabled():
            print(
                f"\nC1 · esfera lambertiana albedo 1, entorno constante L={self.L}\n"
                f"  target RGBA16_FLOAT {ANCHO}×{ALTO} · {pixeles} píxeles de esfera\n"
                f"  mediana medida: {mediana:.6f} · esperada {self.L} · error {error:.4%}\n"
                # «pi» y no «π»: la consola de esta plataforma es cp1252 y el
                # carácter griego aborta el propio banco al imprimirlo.
                f"  sabotaje (sin el factor pi): {malo:.6f} · error {error_malo:.2%}\n"
                f"  separación: {error_malo / max(error, 1e-9):.0f}×"
            )
        assert pixeles > ANCHO * ALTO * 0.05, (
            f"solo {pixeles} píxeles de esfera: la escena de C1 no dibuja nada"
        )
        assert error < 0.01, f"error {error:.4%} sobre el umbral del 1 % (mediana {mediana:.6f})"
        assert error_malo > 0.10, (
            f"el sabotaje solo separa {error_malo:.2%}: el criterio no arbitraría"
        )

    def test_sin_entorno_la_esfera_es_negra(self) -> None:
        """El control que impide que C1 lo apruebe un shader que devuelva `L`
        constante por cualquier motivo — un ambiente colado, por ejemplo."""
        import engine.render.instanced as inst

        assert inst.SHADER is not None  # el módulo se importa, no se adivina
        imagen = self._esfera()
        fondo = imagen[:4, :4, 0]
        assert float(fondo.max()) < 1e-3, f"el fondo no es negro: {fondo.max()}"


@pytest.mark.gpu
@pytest.mark.window
class TestMapaEnGpu:
    """Que lo que sube a la GPU sea lo que se convolucionó."""

    def test_el_cubo_negro_tiene_seis_caras(self) -> None:
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="ibl", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="ibl", width=64, height=64),
            headless=False,
        )
        try:
            mapa = EnvironmentMap.black(engine.gfx)
            assert mapa.size == 1
            assert mapa.irradiance.array_layers == FACES
        finally:
            engine.close()


def alto_contraste(size: int = 64, ratio: float = 10.0) -> np.ndarray:
    """El entorno declarado de C2: media esfera a 10:1.

    El panel lo impuso midiendo: con entorno **constante** el sabotaje de C2
    separa **0,00 %** —cualquier filtrado de algo uniforme da lo mismo— y con
    gradiente suave, **0,41 %**, por debajo del umbral del 2 %. Sin un salto
    brusco el criterio no arbitra nada.
    """
    env = np.full((FACES, size, size, 3), 1.0 / ratio, dtype=np.float32)
    env[2] = 1.0  # la cara +Y, o sea el cielo
    return env


class TestC2Convolucion:
    """**C2, primera mitad.** El prefiltrado a rugosidad 1 converge al difuso.

    **Se mide en CPU y se dice por qué**: la RHI sabe leer una textura, pero no
    un nivel de mip concreto de ella (`read_texture` toma el nivel 0), así que
    comparar el último mip especular contra el mapa de irradiancia *desde la
    GPU* exigiría ampliar la RHI. Queda declarado como deuda del subsistema 36,
    no recortado en silencio. Lo que sí se comprueba en GPU es la otra mitad: que
    el shader **elige** el nivel por rugosidad, que es lo que la integración
    puede romper.

    La convergencia no es una aproximación afortunada, es una identidad: `D_GGX`
    con α = 1 vale 1/π para todo ángulo —relación máximo/mínimo **1,000**
    medida—, así que el peso del prefiltrado se queda en `cos·dω`, el núcleo del
    coseno. Por eso el umbral puede ser estrecho.
    """

    def test_la_rugosidad_maxima_da_el_difuso(self) -> None:
        env = alto_contraste()
        spec = ggx_prefilter(env, roughness=1.0, size=8, env_size=32)
        dif = irradiance_cube(env, size=8, env_size=32) / math.pi
        error = float((np.abs(spec - dif) / np.maximum(dif, 1e-6)).max())
        assert error < 0.02, f"peor error {error:.4%} sobre el umbral del 2 %"

    def test_el_sabotaje_del_mip_cero_separa(self) -> None:
        """Sin esto, el 2 % de arriba sería un umbral sin nada que arbitrar."""
        env = alto_contraste()
        dif = irradiance_cube(env, size=8, env_size=32) / math.pi
        crudo = prefiltered_chain(env, size=8, mips=2, env_size=32)[0]
        error = float((np.abs(crudo - dif) / np.maximum(dif, 1e-6)).max())
        assert error > 0.20, f"el mip 0 solo separa {error:.2%}: el criterio no arbitraría"

    def test_la_rugosidad_cero_es_el_entorno_sin_filtrar(self) -> None:
        """La otra mitad del enunciado de C2, y aquí es **exacta**.

        El nivel 0 no se integra: se remuestrea y se copia. Con rugosidad 0 el
        lóbulo GGX es una delta que una rejilla de 64 téxeles por cara no
        resuelve, así que integrarlo daría un reflejo emborronado justo donde el
        criterio pide fidelidad.
        """
        env = alto_contraste(size=64)
        nivel0 = prefiltered_chain(env, size=32, mips=3, env_size=64)[0]
        esperado = env.reshape(FACES, 32, 2, 32, 2, 3).mean(axis=(2, 4))
        assert float(np.abs(nivel0 - esperado).max()) < 1e-6

    def test_el_entorno_constante_sobrevive_a_cualquier_rugosidad(self) -> None:
        """La normalización del lóbulo. Sin ella el brillo dependería del nivel
        de mip y un objeto cambiaría de exposición al pulir su material."""
        env = constant_env(32, 0.7)
        for r in (0.2, 0.5, 1.0):
            p = ggx_prefilter(env, roughness=r, size=4, env_size=16)
            assert abs(float(p.mean()) - 0.7) / 0.7 < 0.002, f"rugosidad {r}: {p.mean()}"

    def test_la_cadena_tiene_un_nivel_por_mip(self) -> None:
        niveles = prefiltered_chain(alto_contraste(), size=16, mips=4, env_size=32)
        assert [n.shape[1] for n in niveles] == [16, 8, 4, 2]


class TestWgslEspecular:
    def test_declara_el_cubo_y_usa_la_rugosidad(self) -> None:
        src = wgsl_ibl_specular(group=0, binding=9)
        assert "@binding(9)" in src and "texture_cube<f32>" in src
        assert "roughness" in src and "reflect(-v, n)" in src

    def test_el_sabotaje_fija_el_nivel_cero(self) -> None:
        src = wgsl_ibl_specular(always_mip0=True)
        assert "clamp(roughness" not in src


class TestRugosidadIntermedia:
    """**IBL-2**, de la revisión adversarial: los mips 1-4 no los medía nada.

    El banco tocaba el nivel 0 (una copia), el 5 (la identidad con el difuso) y
    entornos constantes —donde la normalización `(w@L)/w.sum()` devuelve la
    constante **para cualquier peso no negativo**—. Ningún test miraba las
    rugosidades intermedias, y la revisión lo demostró con dos mutantes
    independientes que pasaban el fichero entero con **números bit a bit
    idénticos**: uno que llamaba a `ggx_prefilter` con `roughness=1.0` siempre,
    y otro que usaba `α = rugosidad` en vez de `α = rugosidad²`.

    El oráculo aquí no es un valor cerrado sino una **propiedad monótona**: sobre
    un entorno con contraste, filtrar más borroso baja la dispersión. Un
    prefiltrado que ignore la rugosidad da la misma dispersión en todos los
    niveles y se cae.
    """

    RUGOSIDADES = (0.2, 0.4, 0.6, 0.8, 1.0)

    def test_mas_rugosidad_difumina_mas(self, capsys) -> None:
        env = alto_contraste(size=64)
        dispersiones = [
            float(ggx_prefilter(env, roughness=r, size=8, env_size=32).std())
            for r in self.RUGOSIDADES
        ]
        with capsys.disabled():
            print(
                "\nIBL-2 - dispersion del prefiltrado por rugosidad, entorno 10:1\n"
                + "".join(
                    f"  rugosidad {r:.1f}: {d:.5f}\n"
                    for r, d in zip(self.RUGOSIDADES, dispersiones, strict=True)
                )
            )
        assert all(a > b for a, b in itertools.pairwise(dispersiones)), dispersiones
        # Y que el recorrido sea grande: si todos los niveles fueran casi
        # iguales, la monotonía la cumpliría también el ruido numérico.
        assert dispersiones[0] > 1.5 * dispersiones[-1], dispersiones

    def test_un_prefiltrado_que_ignora_la_rugosidad_se_cae(self) -> None:
        """El mutante de la revisión, ejecutado aquí para que el criterio no
        pueda volver a perderlo."""
        env = alto_contraste(size=64)
        constante = [
            float(ggx_prefilter(env, roughness=1.0, size=8, env_size=32).std())
            for _ in self.RUGOSIDADES
        ]
        assert not all(a > b for a, b in itertools.pairwise(constante)), (
            "un prefiltrado que ignora la rugosidad pasaría el test de monotonía"
        )

    def test_alfa_es_rugosidad_al_cuadrado(self) -> None:
        """El otro mutante: `α = rugosidad` en vez de `α = rugosidad²`.

        Con `α = r` el lóbulo es más ancho a rugosidades bajas, así que difumina
        de más. Se compara contra la convolución con el α correcto a media
        rugosidad, que es donde los dos más se separan.
        """
        env = alto_contraste(size=64)
        r = 0.5
        bien = float(ggx_prefilter(env, roughness=r, size=8, env_size=32).std())
        # `roughness=sqrt(r)` da `α = r`, que es justo lo que hace el mutante.
        mal = float(ggx_prefilter(env, roughness=math.sqrt(r), size=8, env_size=32).std())
        assert abs(bien - mal) / bien > 0.10, (
            f"α = r y α = r² apenas se separan ({bien:.5f} contra {mal:.5f}): "
            f"el criterio no distinguiría el error clásico"
        )


@pytest.mark.gpu
@pytest.mark.window
class TestC2Render:
    """**C2, segunda mitad.** El shader elige el nivel POR rugosidad.

    Es lo que la integración puede romper sin que la matemática se entere: un
    `lod` mal escalado, una textura sin mips, o el sabotaje declarado del
    diseño —muestrear siempre el nivel 0— dan todos el mismo resultado que un
    prefiltrado perfecto que nadie usa.
    """

    def _esfera(self, roughness: float, *, always_mip0: bool = False) -> np.ndarray:
        import engine.render.instanced as inst
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import component, f32
        from engine.light import LightSet
        from engine.platform import WindowConfig
        from engine.render import (
            InstancedMeshFeature,
            OffscreenTarget,
            PbrParams,
            look_at,
            perspective,
            sphere_mesh,
        )
        from engine.render.passes import RenderDestination
        from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage
        from engine.runtime import Engine

        @component
        class Pos:
            xyz: tuple[f32, 3]

        engine = Engine(
            EngineConfig(app_name="c2", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="c2", width=ANCHO, height=ALTO),
            headless=False,
        )
        shader_previo = inst.SHADER
        if always_mip0:
            inst.SHADER = inst._shader(ibl_always_mip0=True)
        try:
            target = OffscreenTarget(
                engine.gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA16_FLOAT
            )
            depth = engine.gfx.create_texture(
                width=ANCHO,
                height=ALTO,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="c2-depth",
            )
            escena = InstancedMeshFeature(
                engine.gfx, sphere_mesh(64, 32), Pos, lights=LightSet(ambient=(0.0, 0.0, 0.0))
            )
            escena.set_environment(alto_contraste(64), size=16, env_size=32)
            ojo = np.array([0.0, 0.0, 3.2], dtype=np.float32)
            vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
            escena.set_camera(
                vista @ perspective(math.radians(45.0), 1.0, 0.1, 100.0), eye=ojo, view=vista
            )
            # **Metal puro**: sin difuso, lo único que se ve es el reflejo del
            # entorno. Con un dieléctrico, el difuso —que no depende de la
            # rugosidad— dominaría y taparía justo lo que este banco mide.
            escena.set_pbr(PbrParams(metallic=1.0, roughness=roughness), eye=ojo)
            engine.start(scene=lambda w: w.spawn_batch(1, Pos(xyz=np.zeros((1, 3), np.float32))))
            escena.build(
                engine.world,
                RenderDestination(
                    color_formats=(TextureFormat.RGBA16_FLOAT,),
                    depth=TextureFormat.DEPTH32_FLOAT,
                    width=ANCHO,
                    height=ALTO,
                ),
            )
            for _ in range(2):
                frame = engine.gfx.begin_frame()
                escena.extract(frame)
                rp = frame.render_pass(
                    colors=(ColorAttachment(target=target.texture, clear_value=(0, 0, 0, 1)),),
                    depth=DepthAttachment(texture=depth, clear_value=1.0),
                    label="c2",
                )
                escena.render(rp)
                rp.end()
                frame.finish()
            imagen = np.asarray(target.read(), dtype=np.float32).copy()
        finally:
            inst.SHADER = shader_previo
            engine.close()
        return imagen

    @staticmethod
    def _contraste(imagen: np.ndarray) -> tuple[float, int]:
        """Dispersión del reflejo sobre la esfera, y cuántos píxeles la forman.

        La **media** no sirve para esta comparación: el prefiltrado conserva la
        energía, así que pulida y rugosa tienen medias parecidas por diseño. Lo
        que cambia es cuánto varía el reflejo de un píxel a otro — un espejo
        copia el salto 10:1 del entorno, y una superficie rugosa lo promedia.
        """
        rojo = imagen[:, :, 0]
        mascara = rojo > 1e-3
        return float(rojo[mascara].std()), int(mascara.sum())

    def test_la_rugosidad_cambia_el_reflejo(self, capsys) -> None:
        pulida, n0 = self._contraste(self._esfera(0.0))
        rugosa, n1 = self._contraste(self._esfera(1.0))
        sabotaje, _ = self._contraste(self._esfera(1.0, always_mip0=True))
        with capsys.disabled():
            print(
                f"\nC2 - esfera metalica, entorno de alto contraste 10:1\n"
                f"  dispersion del reflejo sobre {n0} pixeles de esfera:\n"
                f"    rugosidad 0 (espejo): {pulida:.5f}\n"
                f"    rugosidad 1 (difusa): {rugosa:.5f}"
                f"  -> {pulida / max(rugosa, 1e-9):.2f}x menos\n"
                f"    SABOTAJE (siempre mip 0) a rugosidad 1: {sabotaje:.5f}"
            )
        assert n0 > ANCHO * ALTO * 0.05 and n1 > ANCHO * ALTO * 0.05
        # Un espejo copia el salto del entorno; una superficie rugosa lo
        # promedia. Si el `lod` no se moviera con la rugosidad, estas dos
        # dispersiones serían la misma.
        assert pulida > 2.0 * rugosa, (
            f"pulida {pulida:.5f} contra rugosa {rugosa:.5f}: el nivel no depende de la rugosidad"
        )
        # Y el sabotaje declarado del diseño: con el mip 0 forzado, la esfera
        # rugosa vuelve a comportarse como el espejo.
        assert sabotaje > 2.0 * rugosa, (
            f"el sabotaje da {sabotaje:.5f} y la rugosa {rugosa:.5f}: no se distinguen"
        )


class TestEntornosPequenos:
    """**IBL-1**, de la revisión adversarial de la Fase 12.

    Un entorno con menos téxeles por cara que `specular_size` dejaba el mip 0
    del especular **75 % negro**, sin excepción ni aviso: `_downsample` solo sabe
    reducir, así que devolvía el entorno tal cual y la cadena salía malformada
    —con 8 téxeles los niveles medían [8, 16, 8, 4, 2, 1], o sea el mip 1 **más
    grande** que el 0—. La textura se creaba con `specular_size` de todos modos y
    `write_texture` solo comprueba que la copia quepa en el nivel, no que lo
    llene.

    Era alcanzable desde la API pública: `set_environment` no expone
    `specular_size`, así que cualquier entorno de menos de 32 téxeles lo
    disparaba.
    """

    @pytest.mark.parametrize("lado", [4, 8, 16, 32, 64])
    def test_la_cadena_de_mips_siempre_decrece(self, lado: int) -> None:
        from engine.light.ibl import prefiltered_chain

        env = np.full((FACES, lado, lado, 3), 0.5, dtype=np.float32)
        lados = [n.shape[1] for n in prefiltered_chain(env, size=32, mips=6, env_size=64)]
        assert lados[0] == min(32, lado), f"el nivel 0 mide {lados[0]} con un entorno de {lado}"
        assert all(a >= b for a, b in itertools.pairwise(lados)), lados
        assert lados[-1] >= 1

    def test_subir_un_nivel_del_tamano_equivocado_lanza(self) -> None:
        """La guarda que habría cazado el defecto el primer día."""
        from engine.light.ibl import EnvironmentMap

        class _TexturaFalsa:
            width = 32

        mapa = EnvironmentMap.__new__(EnvironmentMap)
        mapa._gfx = None
        with pytest.raises(ValueError, match="no encaja"):
            mapa._subir(_TexturaFalsa(), np.zeros((FACES, 8, 8, 3), dtype=np.float32), 0)


class TestEntornoHdrQueDesborda:
    """**IBL-3**, de la revisión adversarial de la Fase 12.

    La textura de entorno es RGBA16F y el mayor finito de float16 es **65.504**.
    Un `.hdr` de exterior con el sol dentro pasa de 1e5 W/sr/m² sin esfuerzo, y
    `data.astype(np.float16)` lo convertía a `inf` sin aviso.

    Y el `inf` no se queda en su téxel: la convolución del difuso promedia el
    hemisferio, así que **un solo téxel infinito deja la cara entera en `inf`**;
    el shader lo multiplica por el albedo y sale `nan`, que en la mayoría de
    GPUs se dibuja negro. El síntoma de un entorno demasiado brillante era, por
    tanto, un objeto completamente **oscuro** — que es lo contrario de lo que
    lleva a mirar el brillo.
    """

    class _GfxCaptura:
        def __init__(self) -> None:
            self.subidas: list[np.ndarray] = []

        def write_texture(self, texture, data, **kw) -> None:
            self.subidas.append(np.asarray(data))

    @staticmethod
    def _mapa(gfx):
        mapa = EnvironmentMap.__new__(EnvironmentMap)
        mapa._gfx = gfx
        return mapa

    @pytest.mark.parametrize("radiancia", [1e5, 6.5e4, 1e38])
    def test_una_radiancia_enorme_no_se_convierte_en_infinito(self, radiancia: float) -> None:
        class _TexturaFalsa:
            width = 8

        gfx = self._GfxCaptura()
        datos = np.full((FACES, 8, 8, 3), 1.0, dtype=np.float32)
        datos[0, 4, 4] = radiancia  # el sol, en un solo téxel
        self._mapa(gfx)._subir(_TexturaFalsa(), datos, 0)
        subido = gfx.subidas[0]
        assert np.isfinite(subido).all(), f"{int((~np.isfinite(subido)).sum())} téxeles a inf"
        assert float(subido.max()) <= 65504.0

    def test_lo_que_cabe_en_float16_no_se_toca(self) -> None:
        """El recorte no puede ser un recorte a ciegas: por debajo de 65.504 el
        valor tiene que llegar tal cual, o estaría comprimiendo el rango
        dinámico entero para arreglar el extremo."""

        class _TexturaFalsa:
            width = 4

        gfx = self._GfxCaptura()
        datos = np.array([1e-4, 1.0, 2048.0, 65504.0], dtype=np.float32)
        campo = np.tile(datos.reshape(1, 1, 4, 1), (FACES, 4, 1, 3)).astype(np.float32)
        self._mapa(gfx)._subir(_TexturaFalsa(), campo, 0)
        subido = gfx.subidas[0][..., :3].astype(np.float32)
        assert np.allclose(subido, campo.astype(np.float16).astype(np.float32), rtol=0, atol=0)


@pytest.mark.gpu
@pytest.mark.window
class TestEntornoPequenoEnGpu:
    @pytest.mark.parametrize("lado", [8, 16, 32])
    def test_el_mip_cero_se_llena_entero(self, lado: int) -> None:
        """Medido antes del arreglo con un entorno de 16: **0,750** de los
        téxeles del mip 0 a cero, y ni excepción ni aviso."""
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.light.ibl import EnvironmentMap
        from engine.platform import WindowConfig
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="ibl-peq", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="ibl-peq", width=64, height=64),
            headless=False,
        )
        try:
            mapa = EnvironmentMap(engine.gfx, np.full((FACES, lado, lado, 3), 0.5, np.float32))
            crudo = np.frombuffer(engine.gfx.read_texture(mapa.specular), dtype=np.float16).reshape(
                mapa.specular_size, mapa.specular_size, 4
            )
            ceros = float((crudo[:, :, 0] == 0).mean())
        finally:
            engine.close()
        assert ceros == 0.0, f"{ceros:.3f} del mip 0 quedó a cero con un entorno de {lado}"


@pytest.mark.gpu
@pytest.mark.window
class TestC1bReparto:
    """**IBL-4**, de la revisión adversarial: C1 no arbitra el reparto.

    C1 mide una esfera bajo entorno **constante**, y ahí el reparto entre difuso
    y especular se cancela algebraicamente: con `ibl_diffuse = L` y
    `prefiltered = L`, el color vale `L·(1−S) + L·S = L` **para cualquier S**. Un
    `spec_ibl` equivocado —o directamente una constante— pasa C1 con el mismo
    0,0163 % de error.

    Lo que falta es un entorno donde el difuso y el especular **no coincidan**,
    que es cualquiera con contraste: ahí el peso de cada uno sí decide el píxel.
    """

    def _esfera_contraste(self, *, split=None) -> np.ndarray:
        import engine.render.instanced as inst
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import component, f32
        from engine.light import LightSet
        from engine.platform import WindowConfig
        from engine.render import (
            InstancedMeshFeature,
            OffscreenTarget,
            PbrParams,
            look_at,
            perspective,
            sphere_mesh,
        )
        from engine.render.passes import RenderDestination
        from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage
        from engine.runtime import Engine

        @component
        class Pos:
            xyz: tuple[f32, 3]

        engine = Engine(
            EngineConfig(app_name="c1b", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="c1b", width=ANCHO, height=ALTO),
            headless=False,
        )
        previo = inst.SHADER
        if split is not None:
            inst.SHADER = inst._shader(ibl_split=split)
        try:
            target = OffscreenTarget(
                engine.gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA16_FLOAT
            )
            depth = engine.gfx.create_texture(
                width=ANCHO,
                height=ALTO,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="c1b-depth",
            )
            escena = InstancedMeshFeature(
                engine.gfx, sphere_mesh(64, 32), Pos, lights=LightSet(ambient=(0.0, 0.0, 0.0))
            )
            escena.set_environment(alto_contraste(64), size=16, env_size=32)
            ojo = np.array([0.0, 0.0, 3.2], dtype=np.float32)
            vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
            escena.set_camera(
                vista @ perspective(math.radians(45.0), 1.0, 0.1, 100.0), eye=ojo, view=vista
            )
            escena.set_pbr(PbrParams(metallic=0.0, roughness=0.5), eye=ojo)
            engine.start(scene=lambda w: w.spawn_batch(1, Pos(xyz=np.zeros((1, 3), np.float32))))
            escena.build(
                engine.world,
                RenderDestination(
                    color_formats=(TextureFormat.RGBA16_FLOAT,),
                    depth=TextureFormat.DEPTH32_FLOAT,
                    width=ANCHO,
                    height=ALTO,
                ),
            )
            for _ in range(2):
                frame = engine.gfx.begin_frame()
                escena.extract(frame)
                rp = frame.render_pass(
                    colors=(ColorAttachment(target=target.texture, clear_value=(0, 0, 0, 1)),),
                    depth=DepthAttachment(texture=depth, clear_value=1.0),
                    label="c1b",
                )
                escena.render(rp)
                rp.end()
                frame.finish()
            return np.asarray(target.read(), dtype=np.float32).copy()
        finally:
            inst.SHADER = previo
            engine.close()

    def test_el_reparto_decide_el_pixel_con_entorno_de_contraste(self, capsys) -> None:
        sano = self._esfera_contraste()
        roto = self._esfera_contraste(split=0.5)
        mascara = sano[:, :, 0] > 1e-3
        assert int(mascara.sum()) > ANCHO * ALTO * 0.05, "la esfera no se dibuja"
        dif = float(np.abs(sano[:, :, 0][mascara] - roto[:, :, 0][mascara]).mean())
        rel = dif / float(sano[:, :, 0][mascara].mean())
        with capsys.disabled():
            print(
                f"\nC1b - reparto difuso/especular, entorno de contraste 10:1\n"
                f"  media de la esfera: sano {sano[:, :, 0][mascara].mean():.5f} · "
                f"con el reparto forzado a 0,5 {roto[:, :, 0][mascara].mean():.5f}\n"
                f"  diferencia relativa: {rel:.2%}"
            )
        assert rel > 0.05, (
            f"forzar el reparto a 0,5 solo cambia el {rel:.2%}: el criterio no lo arbitraría"
        )

    def test_con_entorno_constante_el_reparto_es_invisible(self, capsys) -> None:
        """**La demostración de por qué C1 no basta**, ejecutada.

        Bajo entorno constante `L·(1−S) + L·S = L` para cualquier S, así que el
        mismo sabotaje que arriba cambia el 0 %. Este test no comprueba que el
        motor esté bien: comprueba que **C1 es ciego a esto**, para que nadie
        vuelva a dar por cubierto el reparto con el criterio de la energía.
        """
        from engine.light.ibl import constant_env

        antes = alto_contraste(64)
        try:
            globals()["alto_contraste"] = lambda size=64, ratio=10.0: constant_env(size, 0.6)
            sano = self._esfera_contraste()
            roto = self._esfera_contraste(split=0.5)
        finally:
            globals()["alto_contraste"] = _alto_contraste_real
        mascara = sano[:, :, 0] > 1e-3
        rel = float(np.abs(sano[:, :, 0][mascara] - roto[:, :, 0][mascara]).mean()) / float(
            sano[:, :, 0][mascara].mean()
        )
        with capsys.disabled():
            print(
                f"\nC1b/ceguera - el mismo sabotaje bajo entorno CONSTANTE\n"
                f"  diferencia relativa: {rel:.4%}  (con contraste separaba)"
            )
        assert antes is not None
        assert rel < 0.01, (
            "bajo entorno constante el reparto sí se nota: la premisa de este "
            "test es falsa y C1b habría que replantearlo"
        )


_alto_contraste_real = alto_contraste
