"""Banco del subsistema 37 de la Fase 12 — clustering de luces (Forward+).

Lo que el clustering compra está medido y **no es capacidad**: el panel de
diseño comprobó que 65.536 luces ya compilaban y ejecutaban con el camino
anterior, porque el buffer es *storage* y el dispositivo admite 2 GB. Lo que no
escalaba era **el bucle por píxel**: 4,25 ms con 16 luces contra 76,0 ms con
65.536 sobre un solo téxel.

Por eso este banco no comprueba «caben más luces». Comprueba que **cada
fragmento itera solo las suyas**, que es lo único que cambia.
"""

import math

import numpy as np
import pytest

from engine.light import Light, LightKind, LightSet, wgsl_lighting
from engine.light.clusters import ClusterGrid, wgsl_cluster_build, wgsl_clusters

ANCHO, ALTO = 320, 192
NEAR, FAR = 0.1, 100.0


class TestRejilla:
    """La forma de la rejilla, sin GPU."""

    def test_los_tiles_cubren_la_pantalla_entera(self) -> None:
        """División con TECHO. Con suelo, la franja derecha se queda sin clúster
        y sus píxeles leen el del vecino: no lanza, ilumina mal en el borde."""
        g = ClusterGrid(width=1281, height=721, tile=16)
        assert g.tiles_x * 16 >= 1281
        assert g.tiles_y * 16 >= 721

    def test_el_reparto_en_profundidad_es_logaritmico(self) -> None:
        """El fallo clásico que este test existe para impedir.

        Con reparto **lineal**, un frustum de 0,1 a 1.000 mete casi todo el mundo
        en el último corte y el clustering deja de recortar nada — sin dar
        ningún error. Se comprueba que las profundidades interesantes se
        reparten, en vez de amontonarse.
        """
        g = ClusterGrid(width=ANCHO, height=ALTO, depth_slices=16)
        cortes = [g.slice_of_depth(z, 0.1, 1000.0) for z in (0.1, 1.0, 10.0, 100.0, 1000.0)]
        assert cortes == sorted(cortes)
        assert len(set(cortes)) == 5, f"las profundidades se amontonan: {cortes}"

        # El control que lo hace un test y no una observación: el reparto lineal
        # sí amontona, y así queda escrito con su número.
        lineal = [min(int(z / 1000.0 * 16), 15) for z in (0.1, 1.0, 10.0, 100.0, 1000.0)]
        assert len(set(lineal)) == 3, lineal
        assert lineal[:3] == [0, 0, 0], "el control debería amontonar los tres primeros"

    def test_el_coste_de_memoria_se_publica(self) -> None:
        """El tramo fijo por clúster cuesta memoria, y el precio es del llamante.

        Es la decisión que el módulo declara: sin atómicos, a cambio de reservar
        el peor caso. Este test fija los dos números para que subir
        `max_per_cluster` sin mirar sea imposible.
        """
        g = ClusterGrid(width=1280, height=720)
        assert g.count == 80 * 45 * 16
        assert round(g.index_bytes / 1024 / 1024, 1) == 3.5
        gordo = ClusterGrid(width=1280, height=720, max_per_cluster=64)
        assert round(gordo.index_bytes / 1024 / 1024, 1) == 14.1

    def test_una_rejilla_imposible_se_rechaza(self) -> None:
        for kw in (
            dict(width=0, height=8),
            dict(width=8, height=8, tile=0),
            dict(width=8, height=8, depth_slices=0),
            dict(width=8, height=8, max_per_cluster=0),
        ):
            with pytest.raises(ValueError):
                ClusterGrid(**kw)


class TestWgsl:
    """La indirección: una sola implementación, con y sin clustering."""

    def test_solo_se_emite_una_indireccion(self) -> None:
        """**WGSL no admite redefinir una función.** El modo directo y el
        clustered no son dos caminos: son el mismo shader con una de las dos
        indirecciones. Eso es lo que hace falsable a C3."""
        directo = wgsl_lighting()
        sin = wgsl_lighting(indirection=False)
        clustered = wgsl_clusters(binding_offsets=20, binding_list=21)

        assert directo.count("fn visible_light_count") == 1
        assert sin.count("fn visible_light_count") == 0
        assert clustered.count("fn visible_light_count") == 1
        # El shader completo, en los dos modos, define la función exactamente
        # una vez. Si alguna combinación la definiera dos, naga lo rechazaría.
        assert (clustered + sin).count("fn visible_light_count") == 1

    def test_el_resto_del_shader_es_identico_en_los_dos_modos(self) -> None:
        """Lo que hace que C3 compare una implementación consigo misma."""
        con = wgsl_lighting()
        sin = wgsl_lighting(indirection=False)
        for fn in ("light_irradiance", "light_direction_to", "lighting_direct", "light_ambient"):
            cuerpo_con = con.split(f"fn {fn}(")[1].split("\n}")[0]
            cuerpo_sin = sin.split(f"fn {fn}(")[1].split("\n}")[0]
            assert cuerpo_con == cuerpo_sin, f"{fn} difiere entre modos"


@pytest.mark.gpu
@pytest.mark.window
class TestReparto:
    """**El criterio real: el compute reparte las luces donde toca.**

    Se compara contra el oráculo de Python (`slice_of_depth`), que vive en el
    módulo y no en el test **precisamente** para que el banco no reescriba la
    fórmula que juzga — que es como se esconde un error de reparto.
    """

    def _ejecutar(self, grid: ClusterGrid, luces: LightSet, view: np.ndarray):
        """Corre el compute y devuelve (offsets, indices, stats)."""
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

        engine = Engine(
            EngineConfig(app_name="clusters", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="clusters", width=64, height=64),
            headless=False,
        )
        try:
            engine.start(scene=lambda w: None)
            gfx = engine.gfx
            ro = BindingType.STORAGE_BUFFER_RO
            rw = BindingType.STORAGE_BUFFER_RW
            uni = BindingType.UNIFORM_BUFFER
            layout = BindGroupLayoutDesc(
                bindings=tuple(
                    Binding(slot=s, type=t, visibility=ShaderStage.COMPUTE)
                    for s, t in ((0, ro), (1, rw), (2, rw), (3, uni), (4, rw), (5, uni))
                )
            )
            pipe = gfx.create_compute_pipeline(
                ComputePipelineDesc(
                    shader_wgsl=wgsl_cluster_build(), bind_layouts=(layout,), label="clusters"
                )
            )
            buf_luces = gfx.create_buffer(
                data=luces.data, usage=BufferUsage.STORAGE | BufferUsage.COPY_DST, label="luces"
            )
            offsets = gfx.create_buffer(
                size=grid.count * 8,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="offsets",
            )
            indices = gfx.create_buffer(
                size=grid.index_capacity * 4,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="indices",
            )
            # tan(fov/2) para la reconstrucción del frustum en el compute.
            fov, aspecto = math.radians(60.0), ANCHO / ALTO
            tan_y = math.tan(fov / 2)
            params = np.zeros(16, dtype=np.float32)
            params[0:4].view(np.uint32)[:] = [
                grid.tiles_x,
                grid.tiles_y,
                grid.depth_slices,
                grid.max_per_cluster,
            ]
            params[4:8] = [NEAR, FAR, math.log(FAR / NEAR), 0.0]
            params[8:12] = [tan_y * aspecto, tan_y, grid.tile, 0.0]
            params[12:16] = [ANCHO, ALTO, luces.count, 0.0]
            buf_params = gfx.create_buffer(
                data=params, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="params"
            )
            stats = gfx.create_buffer(
                size=16,
                usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                label="stats",
            )
            gfx.write_buffer(stats, np.zeros(4, dtype=np.uint32))
            buf_view = gfx.create_buffer(
                data=np.ascontiguousarray(view, dtype=np.float32),
                usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
                label="view",
            )
            grupo = gfx.create_bind_group(
                layout,
                (buf_luces, offsets, indices, buf_params, stats, buf_view),
                label="clusters",
            )
            frame = gfx.begin_frame()
            cp = frame.compute_pass(label="clusters")
            cp.set_pipeline(pipe)
            cp.set_bind_group(0, grupo)
            cp.dispatch(math.ceil(grid.count / 64))
            cp.end()
            frame.finish()
            return (
                np.frombuffer(gfx.read_buffer(offsets), dtype=np.uint32).reshape(-1, 2).copy(),
                np.frombuffer(gfx.read_buffer(indices), dtype=np.uint32).copy(),
                np.frombuffer(gfx.read_buffer(stats), dtype=np.uint32).copy(),
            )
        finally:
            engine.close()

    def test_una_direccional_llega_a_todos_los_clusteres(self) -> None:
        """Sin posición no hay recorte posible, y fingirlo apagaría el sol."""
        grid = ClusterGrid(width=ANCHO, height=ALTO, tile=32, depth_slices=4)
        luces = LightSet()
        luces.add(Light(kind=LightKind.DIRECTIONAL, direction=(0.0, -1.0, 0.0)))
        offsets, _idx, stats = self._ejecutar(grid, luces, np.eye(4, dtype=np.float32))

        assert int(offsets[:, 1].min()) == 1, "hay clústeres sin la direccional"
        assert int(stats[0]) == 0, f"{stats[0]} luces descartadas y solo hay una"

    def test_una_luz_con_corte_no_llega_a_todos(self) -> None:
        """El punto entero del clustering: **recortar**.

        Una puntual de radio pequeño delante de la cámara tiene que tocar unos
        pocos clústeres. Si tocara todos, el clustering no estaría comprando
        nada — y el fotograma se vería idéntico, que es lo que hace este fallo
        tan fácil de no ver.
        """
        grid = ClusterGrid(width=ANCHO, height=ALTO, tile=32, depth_slices=8)
        luces = LightSet()
        luces.add(Light(position=(0.0, 0.0, -5.0), range=1.0, intensity=10.0))
        offsets, _idx, stats = self._ejecutar(grid, luces, np.eye(4, dtype=np.float32))

        con_luz = int((offsets[:, 1] > 0).sum())
        assert con_luz > 0, "la luz no llegó a ningún clúster"
        assert con_luz < grid.count * 0.5, (
            f"la luz toca {con_luz} de {grid.count} clústeres: no se está recortando nada"
        )
        assert int(stats[0]) == 0

    def test_una_luz_alcanza_los_clusteres_que_toca_su_RADIO(self) -> None:
        """**El test que faltaba, y lo supe porque el mutante sobrevivió.**

        La primera versión de este banco comprobaba que una luz recortada tocaba
        «más de cero y menos de la mitad» de los clústeres. Con eso, cambiar la
        prueba de intersección por la ingenua —«¿el centro de la luz cae dentro
        del clúster?»— **pasaba el banco entero**: el centro cae en un clúster,
        que es más de cero y menos de la mitad.

        Y esa prueba ingenua está mal de una forma concreta: una luz de radio 20
        cuyo centro está fuera de un clúster **lo ilumina igual**. El artefacto
        es una rejilla de luces que se apagan en los tiles vecinos al suyo —
        visible, y dificilísimo de atribuir.

        Aquí se fija lo que distingue las dos: una luz de radio grande tiene que
        tocar **muchos** clústeres, no uno.
        """
        grid = ClusterGrid(width=ANCHO, height=ALTO, tile=32, depth_slices=8)
        luces = LightSet()
        # Radio 3 a 5 unidades: abarca varios tiles y deja fuera la mayoría.
        # El 3 está elegido con el número delante — con radio 8 la luz alcanza
        # 360 de 480 clústeres (75 %) y el criterio deja de medir el recorte.
        luces.add(Light(position=(0.0, 0.0, -5.0), range=3.0, intensity=10.0))
        offsets, _idx, _stats = self._ejecutar(grid, luces, np.eye(4, dtype=np.float32))
        con_luz = int((offsets[:, 1] > 0).sum())

        assert con_luz >= 12, (
            f"la luz de radio 3 solo alcanza {con_luz} clústeres. Con la prueba "
            "ingenua del centro dentro de la caja, alcanzaría exactamente 1"
        )
        # Y sigue recortando: si tocara todos, no compraría nada.
        assert con_luz < grid.count * 0.75, f"{con_luz} de {grid.count}: no recorta"

    def test_el_radio_manda_sobre_el_numero_de_clusteres(self) -> None:
        """El control del anterior: doblar el radio alcanza más clústeres.

        Sin esta comparación, `>= 12` sería un número mágico que cualquier
        implementación generosa cumpliría — incluida una que metiera la luz en
        todos los clústeres, que es el fallo contrario.
        """
        grid = ClusterGrid(width=ANCHO, height=ALTO, tile=32, depth_slices=8)
        alcances = []
        for radio in (1.0, 4.0):
            luces = LightSet()
            luces.add(Light(position=(0.0, 0.0, -5.0), range=radio, intensity=10.0))
            offsets, _i, _s = self._ejecutar(grid, luces, np.eye(4, dtype=np.float32))
            alcances.append(int((offsets[:, 1] > 0).sum()))
        assert alcances[1] > alcances[0] * 1.5, (
            f"radio 1 alcanza {alcances[0]} y radio 4 alcanza {alcances[1]}: "
            "el radio no está mandando"
        )

    def test_el_desbordamiento_se_cuenta_en_vez_de_callarse(self) -> None:
        """Más luces que sitio en un clúster. Se descartan **y se publican**."""
        grid = ClusterGrid(width=ANCHO, height=ALTO, tile=32, depth_slices=4, max_per_cluster=2)
        luces = LightSet(capacity=8)
        for _ in range(8):
            luces.add(Light(kind=LightKind.DIRECTIONAL, direction=(0.0, -1.0, 0.0)))
        offsets, _idx, stats = self._ejecutar(grid, luces, np.eye(4, dtype=np.float32))

        assert int(offsets[:, 1].max()) == 2, "el tramo fijo no está acotando"
        assert int(stats[0]) == grid.count * 6, (
            f"descartadas {stats[0]}, esperadas {grid.count * 6}: el contador miente"
        )

    def test_los_indices_apuntan_a_luces_reales(self) -> None:
        """Un índice fuera de rango leería basura y la pintaría como color."""
        grid = ClusterGrid(width=ANCHO, height=ALTO, tile=32, depth_slices=4)
        luces = LightSet()
        for k in range(4):
            luces.add(Light(kind=LightKind.DIRECTIONAL, direction=(0.0, -1.0, float(k) - 2.0)))
        offsets, idx, _stats = self._ejecutar(grid, luces, np.eye(4, dtype=np.float32))

        for c in range(0, grid.count, max(1, grid.count // 50)):
            base, cuantas = int(offsets[c, 0]), int(offsets[c, 1])
            assert base + cuantas <= grid.index_capacity
            visibles = idx[base : base + cuantas]
            assert np.all(visibles < luces.count), f"clúster {c} apunta fuera: {visibles}"


@pytest.mark.gpu
@pytest.mark.window
class TestC3:
    """**Criterio C3 de la Fase 12.** Forward+ da el mismo píxel que el forward.

    El panel midió que este criterio tiene margen infinito: dos corridas
    idénticas del pase de escena dan **0 bytes distintos de 1.228.800**, así que
    el umbral de «1 nivel de 255» no lo come el ruido.

    Y hay una razón de fondo por la que se espera identidad exacta y no
    parecido: el modo directo y el clustered **no son dos implementaciones**.
    Son el mismo shader con una de las dos indirecciones, y si el clúster
    contiene todas las luces, el bucle recorre exactamente lo mismo en el mismo
    orden. Cualquier diferencia sería un fallo del reparto, no redondeo.
    """

    def _fotograma(self, clusters, *, pbr=False):
        import math as _m

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import World, component, f32
        from engine.platform import WindowConfig
        from engine.render import (
            InstancedMeshFeature,
            OffscreenTarget,
            cube_mesh,
            look_at,
            perspective,
        )
        from engine.render.passes import RenderDestination
        from engine.rhi import (
            ColorAttachment,
            DepthAttachment,
            TextureFormat,
            TextureUsage,
        )

        @component
        class Pos:
            xyz: tuple[f32, 3]

        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="c3", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="c3", width=ANCHO, height=ALTO),
            headless=False,
        )
        try:
            target = OffscreenTarget(
                engine.gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA8_UNORM
            )
            # La feature de escena dibuja SIEMPRE con profundidad —su pipeline
            # se construye con `DepthState()` sin mirar el destino—, así que el
            # pase tiene que traer la suya o wgpu rechaza el `set_pipeline`.
            depth = engine.gfx.create_texture(
                width=ANCHO,
                height=ALTO,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="c3-depth",
            )
            escena = InstancedMeshFeature(
                engine.gfx,
                cube_mesh(),
                Pos,
                clusters=clusters,
            )
            escena.lights.clear()
            escena.lights.ambient = (0.02, 0.02, 0.03)
            rng = np.random.default_rng(5)
            for _ in range(16):
                escena.lights.add(
                    Light(
                        position=tuple(rng.uniform(-4, 4, 3).astype(float)),
                        color=tuple(rng.uniform(0.4, 1.0, 3).astype(float)),
                        intensity=6.0,
                        range=6.0,
                    )
                )
            ojo = np.array([0.0, 2.0, 9.0], dtype=np.float32)
            vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
            proy = perspective(_m.radians(60.0), ANCHO / ALTO, NEAR, FAR)
            escena.set_camera(vista @ proy, eye=ojo, view=vista)
            if pbr:
                from engine.render.pbr import PbrParams

                escena.enable_pbr(PbrParams(), eye=ojo)

            def poblar(world: World) -> None:
                rejilla = np.stack(
                    np.meshgrid(
                        np.linspace(-3, 3, 4), np.linspace(-2, 2, 3), np.linspace(-2, 2, 3)
                    ),
                    axis=-1,
                ).reshape(-1, 3)
                world.spawn_batch(len(rejilla), Pos(xyz=rejilla.astype(np.float32)))

            engine.start(scene=poblar)
            # **La feature se construye a mano y NO se registra en el Engine.**
            # `add_feature` la construiría con el destino de escena del motor,
            # que sí tiene profundidad, y el pipeline quedaría atado a ella: el
            # pase de este banco no la tiene y wgpu rechaza el `set_pipeline`
            # con «Incompatible depth-stencil attachment format».
            escena.build(
                engine.world,
                RenderDestination(
                    color_formats=(TextureFormat.RGBA8_UNORM,),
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
                    label="c3",
                )
                escena.render(rp)
                rp.end()
                frame.finish()
            imagen = target.read().copy()
            descartadas = escena.cluster_stats[0]
        finally:
            engine.close()
        return imagen, descartadas

    @pytest.mark.parametrize("pbr", [False, True])
    def test_el_clustering_da_el_mismo_pixel_que_el_forward(self, pbr) -> None:
        """C3, con las 16 luces que el camino viejo podía expresar."""
        grid = ClusterGrid.from_perspective(
            width=ANCHO, height=ALTO, fov_y=math.radians(60.0), near=NEAR, far=FAR
        )
        directo, _ = self._fotograma(None, pbr=pbr)
        clustered, descartadas = self._fotograma(grid, pbr=pbr)

        assert descartadas == 0, f"{descartadas} luces descartadas: el tramo se quedó corto"
        assert directo.shape == clustered.shape
        # `read()` devuelve **uint8 en [0, 255]**, no float en [0, 1]: hay que
        # pasar a un entero con signo antes de restar, o la diferencia da la
        # vuelta y un 250 se lee como 6.
        a = directo[:, :, :3].astype(np.int16)
        b = clustered[:, :, :3].astype(np.int16)
        assert np.count_nonzero(a.max(axis=2) > 25) > ANCHO * ALTO * 0.02
        peor = int(np.abs(a - b).max())
        distintos = int((np.abs(a - b) > 1).sum())
        assert peor <= 1, f"peor diferencia {peor} niveles de 255 ({distintos} componentes > 1)"

    def test_el_fotograma_no_esta_vacio(self) -> None:
        """El control sin el que C3 lo pasaría una pantalla negra.

        Dos imágenes negras coinciden dentro de 1 nivel perfectamente, así que
        sin este test el criterio lo aprobaría un clustering que apagara todo.
        """
        directo, _ = self._fotograma(None)
        iluminados = int((directo[:, :, :3].max(axis=2) > 25).sum())
        assert iluminados > ANCHO * ALTO * 0.02, (
            f"solo {iluminados} píxeles iluminados: la escena de C3 no ilumina nada"
        )


@pytest.mark.gpu
@pytest.mark.window
class TestC4:
    """**Criterio C4 de la Fase 12.** El coste crece con las luces VISIBLES.

    256 luces de las que 8 tocan la vista deben costar **≤ 1,3×** lo que 8
    declaradas. Lo que hace falsable a este criterio no es el umbral: es el
    **método**. El arrastre entre dos procesos idénticos es **1,38×** —más que
    el umbral entero—, así que medir un brazo por proceso mediría el arranque
    de la máquina, no el clustering. Con A/B **intercalado dentro de un
    proceso** el suelo de repetibilidad baja a **0,34 %**.

    Las dos guardas del final no son adorno. Sin `timestamp_overflow == 0`, un
    pase que desborda las ranuras se ejecuta **sin medirse** y el brazo caro
    sale barato; sin `timings_dropped == 0`, el profiler descarta muestras y la
    mediana se calcula sobre lo que quedó.

    Y la guarda de píxel es la que impide la trampa evidente: un clustering que
    descartara las 248 luces lejanas *y también* parte de las 8 cercanas sería
    rapidísimo y pasaría el umbral. Se exige que los dos brazos den el **mismo
    fotograma**.
    """

    RONDAS = 100  # PAR, con inversión de orden: 100 frames por brazo
    VISIBLES = 8
    LEJANAS = 248

    def _luces(self, cuantas_lejanas: int) -> LightSet:
        """Las 8 de siempre, más `cuantas_lejanas` fuera del frustum.

        Las lejanas van a **x = 400 en adelante**, con rango 6: a esa distancia
        no tocan ni un clúster de la vista, que empieza en el origen. Si un día
        el reparto las metiera igual, la guarda de asignaciones lo dice.
        """
        rng = np.random.default_rng(11)
        luces = LightSet(capacity=self.VISIBLES + self.LEJANAS)
        luces.ambient = (0.02, 0.02, 0.03)
        for _ in range(self.VISIBLES):
            luces.add(
                Light(
                    position=tuple(rng.uniform(-3, 3, 3).astype(float)),
                    color=tuple(rng.uniform(0.4, 1.0, 3).astype(float)),
                    intensity=6.0,
                    range=6.0,
                )
            )
        for i in range(cuantas_lejanas):
            luces.add(
                Light(
                    position=(400.0 + 10.0 * i, 0.0, 0.0),
                    color=(1.0, 1.0, 1.0),
                    intensity=6.0,
                    range=6.0,
                )
            )
        return luces

    @pytest.mark.xfail(
        reason="C4 NO se supera cuando se mide el coste COMPLETO. El compute de "
        "clustering recorre todas las luces declaradas para repartirlas, así que "
        "su coste crece con las 256 aunque solo 8 se vean: medido 6,467x contra "
        "1,027x del pase de escena, y 2,110x en total frente a un umbral de 1,3x. "
        "El criterio pasaba porque medía solo el pase que no puede fallar. "
        "ARREGLARLO NO ES ALCANCE NUEVO, y la razón anterior lo afirmaba sin "
        "haberlo medido: la revisión de la Fase 12 rehecha en la 16 (CLU-N1) "
        "prototipó el descarte por frustum en ~40 líneas de WGSL y midió 0,9919x "
        "en el frame completo —misma imagen, 0 niveles de diferencia; mismo "
        "reparto, 7.663 asignaciones y 0 clústeres distintos— con un coste del "
        "pase extra de +0,0227 ms/frame. Lo que sí hay que decidir antes de "
        "aplicarlo: la compactación por atomicAdd NO conserva el orden y el "
        "motor de hoy sí, así que el arreglo cambia la política de desbordamiento "
        "por clúster, que hoy es «gana el índice menor» y no está escrita.",
        # **strict=True desde la Fase 16** (CLU-N8). Con `False`, el día que
        # alguien arregle C4 la batería sigue verde y esta razón se queda
        # escrita como verdad — que es exactamente lo que acaba de pasar durante
        # cuatro fases con la frase «exige alcance nuevo». El margen medido lo
        # permite: 2,11–2,24x contra un umbral de 1,3x es un 62 % de holgura, muy
        # lejos de un aprobado por deriva térmica.
        strict=True,
    )
    def test_el_coste_lo_marcan_las_luces_visibles(self, capsys) -> None:
        import math as _m

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.ecs import World, component, f32
        from engine.platform import WindowConfig
        from engine.render import (
            InstancedMeshFeature,
            OffscreenTarget,
            cube_mesh,
            look_at,
            perspective,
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

        rejilla = ClusterGrid.from_perspective(
            width=ANCHO, height=ALTO, fov_y=math.radians(60.0), near=NEAR, far=FAR
        )
        engine = Engine(
            EngineConfig(app_name="c4", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="c4", width=ANCHO, height=ALTO),
            headless=False,
        )
        try:
            gfx = engine.gfx
            target = OffscreenTarget(
                gfx, width=ANCHO, height=ALTO, format=TextureFormat.RGBA8_UNORM
            )
            depth = gfx.create_texture(
                width=ANCHO,
                height=ALTO,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="c4-depth",
            )
            ojo = np.array([0.0, 2.0, 9.0], dtype=np.float32)
            vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
            proy = perspective(_m.radians(60.0), ANCHO / ALTO, NEAR, FAR)

            # Los dos brazos son features **separadas** con la misma escena y la
            # misma rejilla. Cambiar las luces de una sola entre frames obligaría
            # a recrear su buffer, y ese coste caería sobre un brazo y no sobre
            # el otro.
            brazos = {}
            for nombre, lejanas in (("muchas", self.LEJANAS), ("pocas", 0)):
                f = InstancedMeshFeature(
                    gfx, cube_mesh(), Pos, lights=self._luces(lejanas), clusters=rejilla
                )
                f.set_camera(vista @ proy, eye=ojo, view=vista)
                brazos[nombre] = f

            def poblar(world: World) -> None:
                malla = np.stack(
                    np.meshgrid(
                        np.linspace(-3, 3, 4), np.linspace(-2, 2, 3), np.linspace(-2, 2, 3)
                    ),
                    axis=-1,
                ).reshape(-1, 3)
                world.spawn_batch(len(malla), Pos(xyz=malla.astype(np.float32)))

            engine.start(scene=poblar)
            destino = RenderDestination(
                color_formats=(TextureFormat.RGBA8_UNORM,),
                depth=TextureFormat.DEPTH32_FLOAT,
                width=ANCHO,
                height=ALTO,
            )
            for f in brazos.values():
                f.build(engine.world, destino)

            def dibujar(nombre: str) -> int:
                f = brazos[nombre]
                frame = gfx.begin_frame()
                f.extract(frame)
                rp = frame.render_pass(
                    colors=(ColorAttachment(target=target.texture, clear_value=(0, 0, 0, 1)),),
                    depth=DepthAttachment(texture=depth, clear_value=1.0),
                    label="c4-escena",
                )
                f.render(rp)
                rp.end()
                stats = frame.finish()
                return stats.frame_index

            for _ in range(8):  # calentar los dos caminos, no solo uno
                dibujar("muchas")
                dibujar("pocas")
            gfx.drain_gpu_timings()
            desbordes_antes = gfx.gpu_timestamp_overflow
            perdidas_antes = gfx.gpu_timings_dropped

            de_quien: dict[int, str] = {}
            for ronda in range(self.RONDAS):
                orden = ("muchas", "pocas") if ronda % 2 == 0 else ("pocas", "muchas")
                for nombre in orden:
                    de_quien[dibujar(nombre)] = nombre

            ms: dict[str, list[float]] = {"muchas": [], "pocas": []}
            solo_escena: dict[str, list[float]] = {"muchas": [], "pocas": []}
            solo_compute: dict[str, list[float]] = {"muchas": [], "pocas": []}
            # Atribución por `frame_index`, nunca por orden de llegada: el
            # profiler resuelve con 1–3 frames de latencia y emparejar a ciegas
            # mezcla los brazos. Lección heredada del banco de picking, donde el
            # primer intento publicó un delta NEGATIVO.
            # **Los DOS pases, no solo el de escena.** El compute de clustering
            # recorre todas las luces DECLARADAS para decidir cuáles tocan cada
            # clúster, así que su coste crece con las 256 aunque solo 8 se vean —
            # y es justo el pase que C4 dejaba fuera. Medido por separado:
            # escena 1,027× y clustering **6,467×**, o sea que el criterio medía
            # la mitad que no puede fallar.
            for muestra in gfx.drain_gpu_timings():
                quien = de_quien.get(muestra.frame_index)
                if quien is None:
                    continue
                escena_ms = muestra.ms.get("c4-escena")
                compute_ms = muestra.ms.get("clusters")
                if escena_ms is None:
                    continue
                ms[quien].append(escena_ms + (compute_ms or 0.0))
                solo_escena[quien].append(escena_ms)
                if compute_ms is not None:
                    solo_compute[quien].append(compute_ms)

            desbordes = gfx.gpu_timestamp_overflow - desbordes_antes
            perdidas = gfx.gpu_timings_dropped - perdidas_antes
            asignadas = {
                nombre: int(
                    np.frombuffer(gfx.read_buffer(f._cluster_offsets), dtype=np.uint32)
                    .reshape(-1, 2)[:, 1]
                    .sum()
                )
                for nombre, f in brazos.items()
            }
            imagenes = {}
            for nombre in ("muchas", "pocas"):
                dibujar(nombre)
                imagenes[nombre] = target.read().copy()
            descartadas = {n: f.cluster_stats[0] for n, f in brazos.items()}
        finally:
            engine.close()

        assert len(ms["muchas"]) >= 90 and len(ms["pocas"]) >= 90, (
            f"muestras insuficientes: {len(ms['muchas'])} / {len(ms['pocas'])}"
        )
        p50 = {k: float(np.median(v)) for k, v in ms.items()}
        p90 = {k: float(np.percentile(v, 90)) for k, v in ms.items()}
        razon = p50["muchas"] / p50["pocas"]
        p50_escena = {k: float(np.median(v)) for k, v in solo_escena.items()}
        p50_compute = {k: float(np.median(v)) if v else 0.0 for k, v in solo_compute.items()}
        with capsys.disabled():
            print(
                f"\nC4 · pase 'c4-escena' en GPU, A/B intercalado, {self.RONDAS} frames/brazo\n"
                f"  256 luces (8 visibles): p50 {p50['muchas']:.4f} ms "
                f"· p90 {p90['muchas']:.4f} ms · n={len(ms['muchas'])}\n"
                f"    8 luces declaradas : p50 {p50['pocas']:.4f} ms "
                f"· p90 {p90['pocas']:.4f} ms · n={len(ms['pocas'])}\n"
                f"  razón p50 del COSTE TOTAL: {razon:.4f}× (umbral 1,3×)\n"
                f"    desglose — escena: {p50_escena['muchas']:.4f} / "
                f"{p50_escena['pocas']:.4f} = "
                f"{p50_escena['muchas'] / max(p50_escena['pocas'], 1e-9):.4f}×\n"
                f"    desglose — clustering: {p50_compute['muchas']:.4f} / "
                f"{p50_compute['pocas']:.4f} = "
                f"{p50_compute['muchas'] / max(p50_compute['pocas'], 1e-9):.4f}×\n"
                f"  asignaciones a clústeres: {asignadas} · descartadas: {descartadas}\n"
                f"  timestamp_overflow: {desbordes} · timings_dropped: {perdidas}"
            )
        assert desbordes == 0, f"{desbordes} pases se ejecutaron sin medirse"
        assert perdidas == 0, f"{perdidas} muestras del profiler descartadas"
        assert descartadas["muchas"] == 0 and descartadas["pocas"] == 0
        # Las 248 lejanas no pueden tocar ningún clúster: si tocaran, el brazo
        # caro estaría iterándolas y el criterio mediría otra cosa.
        assert asignadas["muchas"] == asignadas["pocas"], f"el reparto no las filtró: {asignadas}"
        a = imagenes["muchas"][:, :, :3].astype(np.int16)
        b = imagenes["pocas"][:, :, :3].astype(np.int16)
        assert int(np.abs(a - b).max()) <= 1, (
            "los brazos no dibujan lo mismo: el barato se ahorra luz de verdad"
        )
        assert razon <= 1.3, f"razón {razon:.4f}× sobre el umbral de 1,3×"
