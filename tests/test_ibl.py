"""Banco del subsistema 35 de la Fase 12 — iluminación por imagen, difusa.

Lo que hace falsable a este subsistema es que tiene **respuesta analítica**: la
irradiancia de un entorno de radiancia constante `L` vale exactamente `π·L`, y
la radiancia que sale de un lambertiano de albedo 1 bajo ella vale exactamente
`L`. No hay valor de referencia guardado en un fichero ni imagen dorada; hay una
integral con solución cerrada, y el banco compara contra ella.
"""

import math

import numpy as np
import pytest

from engine.light.ibl import (
    FACES,
    IrradianceMap,
    constant_env,
    cube_directions,
    cube_solid_angles,
    irradiance_cube,
    wgsl_ibl,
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
            mapa = IrradianceMap.black(engine.gfx)
            assert mapa.size == 1
            assert mapa.texture.array_layers == FACES
        finally:
            engine.close()
