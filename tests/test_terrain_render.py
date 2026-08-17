"""Banco de los subsistemas 43b y 43c de la Fase 12.

- **43b**: la malla por chunks (L2) y la feature que la dibuja (L3).
- **43c**: el heightmap como cuarto tipo cocinado.

La partición entre L2 y L3 la impuso el panel (hallazgo B9) y no es de estilo:
si la malla viviera en `engine.render`, `engine.physics` tendría que importar la
RHI para preguntar por la geometría del suelo y la física dejaría de medirse
headless.
"""

import math
import tempfile
from pathlib import Path

import numpy as np
import pytest

from engine.assets.heightmaps import (
    HEIGHTMAP_VERSION,
    heightmap_bounds,
    import_r16,
    read_heightmap,
    write_heightmap,
)
from engine.terrain import ChunkGrid, HeightMap, chunk_mesh, ramp


class TestChunkGrid:
    """El reparto en chunks, que va por celdas y no por téxeles."""

    def test_una_rejilla_de_n_texeles_tiene_n_menos_uno_celdas(self) -> None:
        g = ChunkGrid(ramp(129, 129, slope=0.1), chunk=64)
        assert (g.cells_x, g.cells_z) == (128, 128)
        assert (g.count_x, g.count_z, g.count) == (2, 2, 4)

    def test_el_ultimo_chunk_se_recorta(self) -> None:
        """Con un heightmap que no es múltiplo del chunk, el último sale más
        pequeño. Redondear hacia arriba y dejarlo desbordar indexaría fuera."""
        g = ChunkGrid(ramp(100, 100, slope=0.1), chunk=64)
        assert g.count_x == 2
        assert g.bounds(1, 0) == (64, 0, 99, 64)

    def test_un_chunk_fuera_de_rango_lanza(self) -> None:
        g = ChunkGrid(ramp(65, 65, slope=0.1), chunk=64)
        with pytest.raises(IndexError, match="fuera de"):
            g.bounds(5, 0)

    def test_el_rango_de_alturas_es_el_del_chunk(self) -> None:
        """Es la mitad vertical del volumen de culling. Sin ella el volumen
        sería una caja plana y se descartarían chunks cuyo relieve sí entra en
        la vista — un trozo de montaña que desaparece al mirar hacia arriba."""
        g = ChunkGrid(ramp(65, 65, slope=0.2, texel_size=1.0), chunk=64)
        lo, hi = g.height_range(0, 0)
        assert lo == pytest.approx(0.0)
        assert hi == pytest.approx(64 * 0.2, abs=1e-4)

    def test_el_rectangulo_en_el_mundo_usa_texel_y_origen(self) -> None:
        hm = HeightMap(ramp(65, 65, slope=0.1).heights, texel_size=2.0, origin=(10.0, -5.0))
        g = ChunkGrid(hm, chunk=64)
        assert g.world_bounds(0, 0) == (10.0, -5.0, 10.0 + 128.0, -5.0 + 128.0)


class TestChunkMesh:
    """La malla de un chunk: forma, normales y bordes."""

    def test_la_forma_es_la_esperada(self) -> None:
        g = ChunkGrid(ramp(129, 129, slope=0.15), chunk=64)
        v, i = chunk_mesh(g, 0, 0)
        assert v.shape == (65 * 65, 8), "un chunk de 64 celdas necesita 65 vértices por lado"
        assert i.size == 64 * 64 * 2 * 3
        assert v.dtype == np.float32 and i.dtype == np.uint32

    def test_las_normales_salen_del_gradiente(self) -> None:
        """Y no de los triángulos. Sobre una rampa de pendiente `s`, la normal
        exacta es `(−s, 1, 0)/‖·‖`, la misma superficie que la física usa para
        decidir por dónde se puede andar."""
        s = 0.2
        g = ChunkGrid(ramp(65, 65, slope=s, texel_size=1.0), chunk=64)
        v, _ = chunk_mesh(g, 0, 0)
        normales = v[:, 3:6]
        assert float(np.abs(np.linalg.norm(normales, axis=1) - 1.0).max()) < 1e-6
        esperada = np.array([-s, 1.0, 0.0]) / math.hypot(s, 1.0)
        assert np.abs(normales - esperada).max() < 1e-5

    def test_los_chunks_vecinos_comparten_el_borde(self) -> None:
        """Repartir por téxeles en vez de por celdas deja una grieta de un téxel
        entre chunks por la que se ve el fondo, y eso no lo delata ningún test
        de geometría: hay que mirarlo."""
        g = ChunkGrid(ramp(129, 129, slope=0.15, texel_size=1.0), chunk=64)
        a, _ = chunk_mesh(g, 0, 0)
        b, _ = chunk_mesh(g, 1, 0)
        borde_a = a[a[:, 0] == 64.0]
        borde_b = b[b[:, 0] == 64.0]
        assert len(borde_a) == 65 and len(borde_b) == 65
        assert np.allclose(np.sort(borde_a[:, 2]), np.sort(borde_b[:, 2]))
        assert np.allclose(np.sort(borde_a[:, 1]), np.sort(borde_b[:, 1]))

    def test_la_altura_del_vertice_es_la_del_heightmap(self) -> None:
        rng = np.random.default_rng(5)
        hm = HeightMap(rng.uniform(0.0, 20.0, (33, 33)).astype(np.float32), texel_size=1.5)
        g = ChunkGrid(hm, chunk=32)
        v, _ = chunk_mesh(g, 0, 0)
        assert np.abs(v[:, 1] - hm.sample(v[:, 0], v[:, 2]).astype(np.float32)).max() < 1e-4

    def test_los_triangulos_miran_hacia_arriba(self) -> None:
        """Antihorarios vistos desde arriba. Con el winding al revés el terreno
        desaparece entero por culling, y el síntoma es una escena vacía — no una
        malla mal dibujada."""
        g = ChunkGrid(ramp(9, 9, slope=0.1, texel_size=1.0), chunk=8)
        v, i = chunk_mesh(g, 0, 0)
        tris = i.reshape(-1, 3)[:20]
        for a, b, c in tris:
            p0, p1, p2 = v[a, :3], v[b, :3], v[c, :3]
            normal = np.cross(p1 - p0, p2 - p0)
            assert normal[1] > 0.0, "un triángulo mira hacia abajo"


class TestCostePorFrameDelCulling:
    """**T2**, de la revisión adversarial de la Fase 12.

    `visible_chunks()` corre **por frame** y armaba un `np.array` de 8×4 por
    chunk, con una lista por comprensión dentro. Con 16×16 chunks son 256
    llamadas a `np.array` para hacer 256 multiplicaciones de 8×4 por 4×4: el
    culling —que existe para ahorrar tiempo— costaba más que dibujarlo todo.
    Medido en su día: **2,1804 ms por frame** contra **0,0810** vectorizado.
    Medido **pareado en el mismo proceso**, que es como se juzga desde que el
    panel de la Fase 13 derribó el umbral absoluto: **15,7651 contra 0,2567 ms,
    o sea 61,41×**. Los dos absolutos suben con la temperatura; el cociente no.

    Las esquinas no cambian nunca, así que se arman una vez en `build` y aquí
    solo queda una matriz `(n·8, 4)` y seis comparaciones vectorizadas.
    """

    CHUNKS = 256
    #: **Cociente pareado, no un absoluto en milisegundos.** El umbral era 0,15
    #: ms y el panel de la Fase 13 enseñó por qué eso no es un criterio: medido
    #: sobre el mismo código, el culling vectorizado da 0,0810 · 0,1009 · 0,1642
    #: ms según lo caliente que esté el portátil, o sea que el veredicto lo
    #: decidía la temperatura y no el motor. La Constitución §4.2 ya prescribe la
    #: forma correcta —dos magnitudes medidas en el mismo proceso, alternando
    #: muestra a muestra— y es la que se usa aquí.
    UMBRAL_RAZON = 5.0
    #: El absoluto se publica **al lado y como informativo**, nunca como puerta.
    REFERENCIA_MS = 0.15

    class _GfxFalso:
        """Lo mínimo que `TerrainFeature.build` toca. No dibuja nada: esto mide
        el coste de CPU del culling, y con la iGPU dibujando se mediría la
        contención de bus en vez del motor."""

        def create_buffer(self, **kw):
            return kw

        def create_bind_group(self, layout, buffers, label=None):
            return (layout, buffers)

        def create_pipeline(self, desc):
            return desc

        def write_buffer(self, buffer, data) -> None:
            pass

    def _feature(self):
        from engine.render.passes import RenderDestination
        from engine.render.terrain import TerrainFeature
        from engine.rhi import TextureFormat

        # 257 téxeles en chunks de 16 celdas dan 16×16 = 256 chunks, que es la
        # cuenta que importa: el coste del culling va con el número de chunks y
        # no con el de téxeles.
        grid = ChunkGrid(ramp(257, 257, slope=0.15, texel_size=1.0), chunk=16)
        assert grid.count == self.CHUNKS, grid.count
        feature = TerrainFeature(self._GfxFalso(), grid)
        feature.build(
            None,
            RenderDestination(
                color_formats=(TextureFormat.RGBA8_UNORM,),
                depth=TextureFormat.DEPTH32_FLOAT,
                width=1280,
                height=720,
            ),
        )
        return feature

    @staticmethod
    def _culling_chunk_a_chunk(feature) -> list[int]:
        """La implementación que había: un `np.array` de 8×4 por chunk y por
        frame. Vive en el banco y no en el módulo porque es el sabotaje, y un
        sabotaje que viviera en producción acabaría llamándose por accidente."""
        vp = feature._camera[:16].reshape(4, 4)
        fuera = set()
        for i, ch in enumerate(feature._chunks):
            x0, z0, x1, z1 = ch["bounds"]
            y0, y1 = ch["height"]
            corners = np.array(
                [[x, y, z, 1.0] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)],
                dtype=np.float32,
            )
            clip = corners @ vp
            w = np.abs(clip[:, 3])
            if (
                np.all(clip[:, 0] < -w)
                or np.all(clip[:, 0] > w)
                or np.all(clip[:, 1] < -w)
                or np.all(clip[:, 1] > w)
                or np.all(clip[:, 2] < 0.0)
                or np.all(clip[:, 2] > w)
            ):
                fuera.add(i)
        return [i for i in range(len(feature._chunks)) if i not in fuera]

    def test_el_culling_vectorizado_gana_al_de_chunk_en_chunk(self, capsys) -> None:
        """**Pareado, no absoluto.** Las dos implementaciones en el mismo
        proceso, alternando muestra a muestra e invirtiendo el orden intra-par,
        que es lo que la Constitución §4.2 exige para todo overhead.

        El umbral era 0,15 ms de absoluto y el panel de la Fase 13 enseñó por
        qué eso no arbitra: sobre este mismo código el vectorizado mide 0,0810
        · 0,1009 · 0,1642 ms según el estado térmico, así que el veredicto lo
        decidía la temperatura del portátil.
        """
        import time

        from engine.render import look_at, perspective

        feature = self._feature()
        ojo = np.array([128.0, 60.0, 320.0], dtype=np.float32)
        vista = look_at(
            ojo, np.array([128.0, 10.0, 128.0], np.float32), np.array([0, 1, 0], np.float32)
        )
        feature.set_camera(vista @ perspective(math.radians(55.0), 16 / 9, 0.5, 600.0))

        for _ in range(20):  # rodaje: la primera pasada paga la caché de numpy
            feature.visible_chunks()
            self._culling_chunk_a_chunk(feature)

        rapido, lento = [], []
        for i in range(60):
            if i % 2 == 0:  # orden invertido intra-par, muestra a muestra
                t0 = time.perf_counter()
                visibles = feature.visible_chunks()
                rapido.append((time.perf_counter() - t0) * 1000.0)
                t0 = time.perf_counter()
                self._culling_chunk_a_chunk(feature)
                lento.append((time.perf_counter() - t0) * 1000.0)
            else:
                t0 = time.perf_counter()
                self._culling_chunk_a_chunk(feature)
                lento.append((time.perf_counter() - t0) * 1000.0)
                t0 = time.perf_counter()
                visibles = feature.visible_chunks()
                rapido.append((time.perf_counter() - t0) * 1000.0)

        p50_rapido, p50_lento = float(np.median(rapido)), float(np.median(lento))
        razon = p50_lento / p50_rapido
        with capsys.disabled():
            print(
                f"\nT2 - culling de {self.CHUNKS} chunks, pareado en el mismo proceso\n"
                f"  vectorizado  p50 {p50_rapido:.4f} ms · p99 "
                f"{np.percentile(rapido, 99):.4f}\n"
                f"  chunk a chunk p50 {p50_lento:.4f} ms · p99 "
                f"{np.percentile(lento, 99):.4f}\n"
                f"  RAZON {razon:.2f}x (umbral {self.UMBRAL_RAZON}x)  ·  "
                f"absoluto informativo: {p50_rapido:.4f} ms contra "
                f"{self.REFERENCIA_MS} ms de referencia\n"
                f"  visibles {len(visibles)} de {self.CHUNKS}"
            )
        # Que descarte algo: un culling que no descarta nada mediría el camino
        # barato y el cociente no diría nada del real.
        assert 0 < len(visibles) < self.CHUNKS
        assert razon > self.UMBRAL_RAZON, (
            f"el vectorizado solo gana {razon:.2f}× al bucle: o se rompió, o el "
            f"bucle nunca fue el problema"
        )

    def test_vectorizar_no_cambia_lo_que_descarta(self) -> None:
        """El mismo veredicto que el bucle de una en una, chunk a chunk. Un
        culling más rápido que descarte de más deja agujeros en el terreno, y
        eso no lo delata ningún reloj."""
        from engine.render import look_at, perspective

        feature = self._feature()
        for objetivo in (
            (128.0, 10.0, 128.0),  # de frente
            (0.0, 0.0, 0.0),  # a una esquina
            (128.0, 900.0, 900.0),  # al cielo: no entra ninguno
        ):
            vista = look_at(
                np.array([128.0, 60.0, 320.0], np.float32),
                np.array(objetivo, np.float32),
                np.array([0, 1, 0], np.float32),
            )
            feature.set_camera(vista @ perspective(math.radians(55.0), 16 / 9, 0.5, 600.0))
            vp = np.asarray(feature._camera[:16], dtype=np.float32).reshape(4, 4)
            uno_a_uno = []
            for i in range(feature.chunk_count):
                clip = feature._corners[i * 8 : i * 8 + 8] @ vp
                w = np.abs(clip[:, 3])
                if not (
                    np.all(clip[:, 0] < -w)
                    or np.all(clip[:, 0] > w)
                    or np.all(clip[:, 1] < -w)
                    or np.all(clip[:, 1] > w)
                    or np.all(clip[:, 2] < 0.0)
                    or np.all(clip[:, 2] > w)
                ):
                    uno_a_uno.append(i)
            assert feature.visible_chunks() == uno_a_uno, objetivo


class TestC15Cocinado:
    """**43c.** El heightmap como cuarto tipo cocinado.

    El panel contó que añadir un tipo toca **seis puntos** de `server.py`, y
    aquí están enumerados para que el séptimo no tenga que buscarlos otra vez.
    """

    def test_los_seis_puntos_de_server_estan_puestos(self) -> None:
        """**Este test no puede detectar ningún fallo de comportamiento, y se
        deja escrito que no puede.**

        Las cuatro últimas comprobaciones leen el **texto fuente** de
        `server.py`. La revisión de la Fase 12 rehecha en la 16 (INS-N2) midió
        lo que eso vale: poniendo un `raise RuntimeError` como primera sentencia
        de la rama de heightmap, **176 tests de los 7 ficheros que tocan
        `AssetServer` pasaban con la rama lanzando**. Quien comprueba la ruta es
        `test_un_r16_entra_por_el_servidor_y_sale_como_HeightMap`.
        """
        from engine.assets import server

        # (1) sufijo fuente → tipo, (2) tipo → sufijo cocinado
        assert server._KIND_POR_SUFIJO[".r16"] == "heightmap"
        assert server._SUFIJO_COCINADO["heightmap"] == ".mheight"
        # (3) versión del cocinador, que entra en la clave del cocinado
        assert server._version_cocinador("heightmap") == HEIGHTMAP_VERSION
        # (4) y (5): las ramas que cocinan y leen; (6) la anotación del tipo
        fuente = Path(server.__file__).read_text(encoding="utf8")
        assert 'elif kind == "heightmap":' in fuente
        assert "write_heightmap(cooked_path" in fuente
        assert "read_heightmap(cooked_path)" in fuente
        assert "| HeightMap" in fuente

    def test_un_r16_entra_por_el_servidor_y_sale_como_HeightMap(self, tmp_path) -> None:
        """**La ruta de punta a punta del 43c, que nunca se había ejecutado.**

        INS-N1: `AssetServer.poll` hace `self._bytes_loaded += cooked.asset.nbytes`
        **después** de publicar, y `HeightMap` no tenía `nbytes`. Cargar
        cualquier `.r16` por el servidor lanzaba `AttributeError` dentro del
        hilo del frame —`Engine.step` llama a `poll()` sin envolver— con el
        estado ya publicado y `_pending` ya descartado.

        Cuatro fases sin ejecutarse, porque el único test que tocaba la ruta
        comprobaba que unas cadenas estuvieran escritas en un `.py`.

        La escala viaja en el `.meta` a propósito: un `.r16` no la lleva dentro,
        y sus 65.535 niveles pueden ser 100 m o 4.000.
        """
        import json

        from engine.assets import AssetServer, AssetState
        from engine.terrain import HeightMap

        (tmp_path / "assets").mkdir()
        lado = 64
        rng = np.random.default_rng(11)
        crudo = rng.integers(0, 65536, (lado, lado), dtype="<u2")
        (tmp_path / "assets" / "valle.r16").write_bytes(crudo.tobytes())
        (tmp_path / "assets" / "valle.r16.meta").write_text(
            json.dumps(
                {
                    "id": "abcd1234-0000-4000-8000-000000000001",
                    "options": {"texel_size": 2.0, "height_scale": 100.0},
                }
            ),
            encoding="utf8",
        )

        server = AssetServer(tmp_path)
        server.start()
        try:
            handle = server.load("assets/valle.r16")
            assert server.wait_until_ready(handle), handle.error
            mapa, version = handle.snapshot()
        finally:
            server.stop()

        assert handle.state is AssetState.READY, handle.error
        assert isinstance(mapa, HeightMap) and version == 1
        assert (mapa.rows, mapa.cols) == (lado, lado)
        assert mapa.texel_size == 2.0
        # La escala del `.meta` llegó hasta el final: sin ella el terreno sale
        # plausible y equivocado, que es lo que el importador dice evitar.
        assert float(mapa.heights.min()) >= 0.0 and float(mapa.heights.max()) <= 100.0
        assert float(mapa.heights.max()) > 90.0, "la escala del .meta no llegó"
        # Y el contador que reventaba: es lo que INS-N1 rompía.
        assert mapa.nbytes == lado * lado * 4
        assert server.stats().bytes_loaded >= mapa.nbytes

    def test_un_r16_se_lee_y_se_escala(self) -> None:
        rng = np.random.default_rng(5)
        crudo = rng.integers(0, 65536, (64, 64), dtype="<u2").tobytes()
        alturas, texel = import_r16(crudo, texel_size=2.0, height_scale=100.0)
        assert alturas.shape == (64, 64) and alturas.dtype == np.float32
        assert texel == 2.0
        assert float(alturas.min()) >= 0.0 and float(alturas.max()) <= 100.0

    def test_un_r16_que_no_es_cuadrado_se_rechaza(self) -> None:
        """El formato no lleva sus dimensiones dentro. Un lado mal deducido no
        da error al muestrear: da un terreno cizallado en diagonal."""
        from engine.assets.formats import AssetError

        with pytest.raises(AssetError, match="cuadrado"):
            import_r16(np.zeros(50, dtype="<u2").tobytes())

    def test_un_r16_vacio_se_rechaza(self) -> None:
        from engine.assets.formats import AssetError

        with pytest.raises(AssetError, match="vacío"):
            import_r16(b"")

    def test_el_cocinado_va_y_vuelve(self) -> None:
        rng = np.random.default_rng(7)
        alturas = rng.uniform(0.0, 40.0, (48, 48)).astype(np.float32)
        destino = Path(tempfile.mkdtemp()) / "t.mheight"
        escritos = write_heightmap(destino, alturas, texel_size=1.5)
        # Cabecera de 32 B más las alturas en float32.
        assert escritos == 32 + 48 * 48 * 4
        hm = read_heightmap(destino)
        assert (hm.rows, hm.cols) == (48, 48)
        assert hm.texel_size == pytest.approx(1.5)
        assert np.allclose(hm.heights, alturas)

    def test_los_limites_se_leen_solo_de_la_cabecera(self) -> None:
        """Existe para decidir si un heightmap entra en la vista sin paginar sus
        64 MiB: la cabecera responde lo mismo que recorrer el mapa."""
        alturas = np.linspace(-3.0, 17.0, 32 * 32, dtype=np.float32).reshape(32, 32)
        destino = Path(tempfile.mkdtemp()) / "t.mheight"
        write_heightmap(destino, alturas, texel_size=1.0)
        lo, hi = heightmap_bounds(destino)
        assert lo == pytest.approx(-3.0, abs=1e-5)
        assert hi == pytest.approx(17.0, abs=1e-5)

    def test_el_mmap_no_pagina_el_fichero_entero(self, monkeypatch) -> None:
        """`read_heightmap` hacía `path.read_bytes()` y LUEGO memmapeaba.

        O sea que `mmap=True` pagaba los 64 MiB que el `mmap` existía para no
        pagar, y encima los dejaba duplicados en memoria: el parámetro no hacía
        nada y nada fallaba. Se comprueba prohibiendo la lectura completa — si
        vuelve, el test revienta con `AssertionError` en vez de seguir en
        silencio."""
        alturas = np.linspace(0.0, 9.0, 64 * 64, dtype=np.float32).reshape(64, 64)
        destino = Path(tempfile.mkdtemp()) / "t.mheight"
        write_heightmap(destino, alturas, texel_size=1.0)

        def prohibido(self):
            raise AssertionError("read_bytes: el mmap no puede leer el fichero entero")

        monkeypatch.setattr(Path, "read_bytes", prohibido)
        hm = read_heightmap(destino, mmap=True)
        assert (hm.rows, hm.cols) == (64, 64)
        assert np.allclose(hm.heights, alturas)
        # Y sigue siendo un mapeo, no una copia: perder eso convertiría el
        # `mmap=True` en un `read` con otro nombre.
        base = hm.heights if isinstance(hm.heights, np.memmap) else hm.heights.base
        assert isinstance(base, np.memmap), f"heights es {type(hm.heights).__name__}, no un memmap"

    def test_un_fichero_ajeno_se_rechaza(self) -> None:
        from engine.assets.formats import AssetError

        destino = Path(tempfile.mkdtemp()) / "falso.mheight"
        destino.write_bytes(b"NOSOYUNO" + bytes(64))
        with pytest.raises(AssetError, match=r"no es un \.mheight"):
            read_heightmap(destino)

    def test_un_cocinado_truncado_se_rechaza(self) -> None:
        """Un cocinado interrumpido deja cabecera válida y datos a medias: se
        leería sin error y el terreno saldría cortado."""
        from engine.assets.formats import AssetError

        alturas = np.zeros((16, 16), dtype=np.float32)
        destino = Path(tempfile.mkdtemp()) / "t.mheight"
        write_heightmap(destino, alturas, texel_size=1.0)
        datos = destino.read_bytes()
        destino.write_bytes(datos[: len(datos) // 2])
        with pytest.raises(AssetError, match="se esperaban"):
            read_heightmap(destino)


@pytest.mark.gpu
@pytest.mark.window
class TestTerrainFeature:
    """**43b.** La feature de L3: que dibuje y que descarte lo que no se ve."""

    ANCHO, ALTO = 320, 240

    def _escena(self, mirando_al_terreno: bool):
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.render import OffscreenTarget, look_at, perspective
        from engine.render.passes import RenderDestination
        from engine.render.terrain import TerrainFeature
        from engine.rhi import ColorAttachment, DepthAttachment, TextureFormat, TextureUsage
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="terr", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="terr", width=self.ANCHO, height=self.ALTO),
            headless=False,
        )
        try:
            hm = ramp(129, 129, slope=0.15, texel_size=1.0)
            feature = TerrainFeature(engine.gfx, ChunkGrid(hm, chunk=64))
            ojo = np.array([64.0, 40.0, 140.0], dtype=np.float32)
            objetivo = (
                np.array([64.0, 5.0, 64.0], dtype=np.float32)
                if mirando_al_terreno
                # Mirando al cielo en la dirección contraria: ningún chunk entra.
                else np.array([64.0, 400.0, 900.0], dtype=np.float32)
            )
            vista = look_at(ojo, objetivo, np.array([0, 1, 0], dtype=np.float32))
            feature.set_camera(
                vista @ perspective(math.radians(55.0), self.ANCHO / self.ALTO, 0.5, 400.0)
            )
            target = OffscreenTarget(
                engine.gfx, width=self.ANCHO, height=self.ALTO, format=TextureFormat.RGBA8_UNORM
            )
            depth = engine.gfx.create_texture(
                width=self.ANCHO,
                height=self.ALTO,
                format=TextureFormat.DEPTH32_FLOAT,
                usage=TextureUsage.RENDER_TARGET,
                label="terr-depth",
            )
            engine.start(scene=lambda w: None)
            feature.build(
                engine.world,
                RenderDestination(
                    color_formats=(TextureFormat.RGBA8_UNORM,),
                    depth=TextureFormat.DEPTH32_FLOAT,
                    width=self.ANCHO,
                    height=self.ALTO,
                ),
            )
            for _ in range(2):
                frame = engine.gfx.begin_frame()
                feature.extract(frame)
                rp = frame.render_pass(
                    colors=(ColorAttachment(target=target.texture, clear_value=(0, 0, 0, 1)),),
                    depth=DepthAttachment(texture=depth, clear_value=1.0),
                    label="terrain",
                )
                feature.render(rp)
                rp.end()
                frame.finish()
            return np.asarray(target.read()).copy(), feature.drawn, feature.culled
        finally:
            engine.close()

    def test_el_terreno_se_dibuja(self, capsys) -> None:
        imagen, dibujados, descartados = self._escena(True)
        pintados = int((imagen[:, :, :3].max(axis=2) > 10).sum())
        with capsys.disabled():
            print(
                f"\n43b - terreno de 128x128 celdas en chunks de 64\n"
                f"  chunks dibujados {dibujados} · descartados {descartados}\n"
                f"  pixeles pintados {pintados} de {self.ANCHO * self.ALTO}\n"
                f"  rango de gris {imagen[:, :, 0].min()} .. {imagen[:, :, 0].max()}"
            )
        assert dibujados == 4 and descartados == 0
        assert pintados > self.ANCHO * self.ALTO * 0.25
        # Sombreado real y no un plano de color: la rampa recibe la luz con un
        # ángulo distinto en cada sitio.
        assert int(imagen[:, :, 0].max()) - int(imagen[:, :, 0].min()) > 50

    def test_lo_que_no_se_ve_no_se_dibuja(self, capsys) -> None:
        """El culling es lo que se rompe en silencio: si deja de descartar, el
        terreno sigue viéndose igual y solo el reloj lo nota."""
        imagen, dibujados, descartados = self._escena(False)
        pintados = int((imagen[:, :, :3].max(axis=2) > 10).sum())
        with capsys.disabled():
            print(
                f"\n43b/culling - camara mirando al cielo\n"
                f"  chunks dibujados {dibujados} · descartados {descartados}\n"
                f"  pixeles pintados {pintados}"
            )
        assert descartados == 4, "el culling no descartó nada mirando al cielo"
        assert pintados == 0
