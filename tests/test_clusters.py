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
