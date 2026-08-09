"""Criterio C2 de la Fase 10 — picking.

El criterio falla si (a) sobre **≥500 clics aleatorios** la entidad devuelta no
es la que ocupa ese píxel en el fotograma leído; (b) la tasa de desajuste es
> 0; o (c) no se publica el coste ON/OFF del pase de identificadores.

**El referente es el fotograma de COLOR, leído aparte del buffer de
identificadores.** Si los dos salieran del mismo pase, el criterio se
verificaría a sí mismo — la trampa que la Fase 8 pagó dos veces. Aquí cada
entidad lleva un material distinto, el color de la escena dice *quién* ocupa el
píxel, y el identificador tiene que estar de acuerdo con eso.

Los tres sabotajes que el diseño declara:

  (i)   desplazamiento de un píxel;
  (ii)  buffer del frame anterior;
  (iii) el pase se ejecuta y no escribe — `draws > 0` con el buffer a cero, que
        es la lección literal del criterio B de la Fase 9.

Números medidos en esta máquina (512×512, 16 cubos en **dos** grupos de malla,
42.436 píxeles con identificador de 262.144):

| Medida | Valor |
|---|---|
| Clics comprobados / desajustes | **512 / 0** |
| Coste del pase, encode de CPU (delta p50) | **+0,106 ms** [+0,060 … +0,167] |
| Coste del pase en GPU (delta p50) | **+0,024 ms** [+0,022 … +0,027] |

Los corchetes son el rango de tres corridas. El delta de GPU es estable —tres
corridas dentro de 0,005 ms—; el de CPU se mueve un factor 2,8, que es la
dispersión de esta máquina midiendo décimas de milisegundo y no una propiedad
del pase.

Dos trampas de instrumento que costaron una corrida cada una y quedan escritas
donde se cometieron: medir el coste con el reloj de pared de `step` daba 16,59
contra 16,51 ms —eso es el vsync, no el pase—, y atribuir las muestras de GPU
por orden de llegada en vez de por `frame_index` daba un delta **negativo** de
−0,0212 ms, o sea el pase encendido costando menos que apagado.
"""

import numpy as np
import pytest

from engine.ecs import World, component, f32, tag, u32
from engine.picking import VACIO, PickingFeature

ANCHO, ALTO = 512, 512
CLICS = 512  # ≥ 500, y PAR para el pareado del coste
FILAS, COLUMNAS = 4, 4  # 16 cubos, uno por material


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Mat:
    slot: u32


# **Dos grupos de malla, y no uno.** Con un solo grupo el identificador base
# vale siempre 0, así que `resolve()` sin el desplazamiento del grupo devuelve
# lo mismo que con él: la mutación pasaba sin fallar. Es el mismo agujero que el
# criterio C1 tuvo con un tamaño múltiplo del workgroup.
@tag
class Izquierda: ...


@tag
class Derecha: ...


def _colores() -> np.ndarray:
    """16 colores separados, uno por entidad. Son la verdad del referente."""
    base = np.array(
        [
            (230, 30, 30),
            (30, 230, 30),
            (30, 30, 230),
            (230, 230, 30),
            (230, 30, 230),
            (30, 230, 230),
            (250, 140, 20),
            (140, 20, 250),
            (20, 250, 140),
            (250, 20, 140),
            (140, 250, 20),
            (20, 140, 250),
            (200, 200, 200),
            (120, 120, 120),
            (250, 250, 60),
            (60, 250, 250),
        ],
        dtype=np.uint8,
    )
    return base[: FILAS * COLUMNAS]


def _escena():
    """Rejilla de cubos, cada uno con su color. Devuelve motor y features."""
    import numpy as np

    from engine.core import EngineConfig, GcPolicy, RunMode
    from engine.platform import WindowConfig
    from engine.render import MaterialTable, look_at, orthographic
    from engine.render.instanced import InstancedMeshFeature, cube_mesh
    from engine.runtime import Engine

    engine = Engine(
        EngineConfig(app_name="picking-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="picking-test", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    from engine.assets.images import COOKED_RGBA8, TextureAsset, generate_mips

    materiales = MaterialTable(engine.gfx)
    for color in _colores():
        rgba = np.zeros((8, 8, 4), dtype=np.uint8)
        rgba[:, :, :3] = color
        rgba[:, :, 3] = 255
        niveles = generate_mips(rgba)
        materiales.add(
            TextureAsset(
                width=8,
                height=8,
                format=COOKED_RGBA8,
                levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
            )
        )
    from engine.render.instanced import MeshGroup

    escena = InstancedMeshFeature(
        engine.gfx,
        [
            MeshGroup(mesh=cube_mesh(), tag=Izquierda),
            MeshGroup(mesh=cube_mesh(), tag=Derecha),
        ],
        Pos,
        material_component=Mat,
        materials=materiales,
        pick_entities=True,
    )
    # Sin luz direccional: el color plano ES el identificador visual. Con
    # sombreado, dos materiales vecinos podrían dar el mismo píxel en una cara
    # oscura, y el referente dejaría de ser inyectivo.
    escena.lights.clear()
    escena.lights.ambient = (1.0, 1.0, 1.0)
    ojo = np.array([0.0, 0.0, 12.0], dtype=np.float32)
    vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
    proj = orthographic(-5.0, 5.0, -5.0, 5.0, 0.1, 40.0)
    escena.set_camera(vista @ proj, eye=ojo)

    picking = PickingFeature(engine.gfx, escena, width=ANCHO, height=ALTO)
    engine.add_feature(picking)
    engine.add_feature(escena)
    from engine.render import TonemapFeature

    engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

    entidades: list[int] = []

    def poblar(world: World) -> None:
        k = 0
        for fila in range(FILAS):
            for col in range(COLUMNAS):
                x = (col - (COLUMNAS - 1) / 2) * 2.2
                y = (fila - (FILAS - 1) / 2) * 2.2
                lado = Izquierda() if col < COLUMNAS // 2 else Derecha()
                entidades.append(int(world.spawn(Pos(xyz=(x, y, 0.0)), Mat(slot=k), lado)))
                k += 1

    engine.start(scene=poblar)
    return engine, escena, picking, entidades


def _referente_por_color(color_hdr: np.ndarray) -> np.ndarray:
    """Fotograma de color → índice de material por píxel, o −1 si es fondo.

    Se resuelve por **vecino más próximo** entre los 16 colores conocidos, no
    por igualdad exacta: el camino HDR y el muestreo de la textura mueven los
    valores unas milésimas, y exigir igualdad exacta mediría el redondeo.
    """
    paleta = _colores().astype(np.float64) / 255.0
    pix = color_hdr[:, :, :3].astype(np.float64)
    fondo = pix.sum(axis=2) < 0.05
    d = np.linalg.norm(pix[:, :, None, :] - paleta[None, None, :, :], axis=3)
    indices = np.argmin(d, axis=2)
    indices[fondo] = -1
    # Un píxel de borde puede caer entre dos colores: se descarta como
    # ambiguo en vez de imputárselo al picking.
    minimos = np.min(d, axis=2)
    indices[(minimos > 0.15) & ~fondo] = -2
    return indices


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioC2:
    def test_quinientos_clics_sin_un_solo_desajuste(self) -> None:
        """Cláusulas (a) y (b): la tasa de desajuste tiene que ser 0."""
        engine, _escena_f, picking, entidades = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            color = engine.scene_target.read().astype(np.float64)
            ids = picking.read_ids()
            referente = _referente_por_color(color)
            por_entidad = {e: i for i, e in enumerate(entidades)}

            rng = np.random.default_rng(11)
            comprobados = 0
            desajustes = 0
            intentos = 0
            sobre_entidad = 0
            while comprobados < CLICS and intentos < CLICS * 20:
                intentos += 1
                x = int(rng.integers(0, ANCHO))
                y = int(rng.integers(0, ALTO))
                esperado = int(referente[y, x])
                if esperado == -2:
                    continue  # píxel ambiguo de borde: no se le imputa a nadie
                entidad = picking.resolve(int(ids[y, x]))
                comprobados += 1
                if esperado == -1:
                    if entidad is not None:
                        desajustes += 1
                else:
                    sobre_entidad += 1
                    if entidad is None or por_entidad.get(entidad) != esperado:
                        desajustes += 1
        finally:
            engine.close()
        assert comprobados >= 500, f"solo se comprobaron {comprobados} clics"
        assert desajustes == 0, f"{desajustes} desajustes de {comprobados} clics"
        # Los dos números por separado, porque no miden lo mismo y publicar solo
        # el total se lee como 512 comprobaciones de identidad. La escena cubre
        # el 16,19 % de la pantalla, así que de los 512 clics **80 caen sobre una
        # entidad** y 432 sobre el fondo. Los de fondo no son de relleno —ahí es
        # donde aparecería un identificador fantasma— pero comprobar identidad y
        # comprobar ausencia son dos criterios (hallazgo 20 de la revisión).
        print(
            f"\nC2: {comprobados} clics comprobados = {sobre_entidad} sobre entidad "
            f"+ {comprobados - sobre_entidad} sobre fondo, {desajustes} desajustes"
        )
        assert sobre_entidad >= 50, (
            f"solo {sobre_entidad} de {comprobados} clics tocaron una entidad: el "
            f"criterio de identidad se apoya en muy pocos"
        )

    def test_un_clic_fuera_de_la_ventana_es_vacio(self) -> None:
        """Fuera es VACÍO, no «el objeto del borde».

        El kernel acota con `min(x, ancho-1)`, así que sin guarda un clic en
        x=256, en x=756 y en x=1.000.000 sobre una textura de 256 devolvían
        **los tres exactamente lo mismo**: el objeto de la última columna. La API
        no podía distinguir «fuera de la ventana» de «sobre ese objeto», y el
        otro camino que el criterio C2 compara —`read_ids()`— lanza `IndexError`
        justo ahí (hallazgo 16 de la revisión).
        """
        from engine.picking import VACIO

        engine, _escena_f, picking, _entidades = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            dentro = picking.pick_id(ANCHO - 1, ALTO // 2)
            for x, y in ((ANCHO, ALTO // 2), (ANCHO + 500, ALTO // 2), (-1, 0), (0, ALTO)):
                assert picking.pick_id(x, y) == (VACIO, 0), f"({x}, {y}) no dio VACÍO"
                assert picking.pick(x, y) is None
            # Control: el borde válido sigue respondiendo lo que respondía.
            assert picking.pick_id(ANCHO - 1, ALTO // 2) == dentro
        finally:
            engine.close()

    def test_el_primer_frame_ya_escribe_identificadores(self) -> None:
        """**Sin calentamiento.** Un solo `step` y el picking tiene que funcionar.

        La revisión adversarial encontró que no: el `Engine` extrae en orden de
        REGISTRO y dibuja en orden de ETAPA, así que el picking —PRE-ESCENA,
        registrado antes que la malla— leía en `extract()` los recuentos de
        instancias del frame anterior. Medido entonces: **0 téxeles de 65.536**
        con ocho cuerpos en pantalla, y en el frame de un spawn, el 4,05 % del
        búfer resolviendo a *otra entidad viva y plausible*.

        Todos los tests de este fichero calentaban con dos steps, así que
        ninguno lo veía. Este mira el primero.
        """
        engine, _e, picking, entidades = _escena()
        try:
            engine.step(1 / 60, tick=True)
            ids = picking.read_ids()
            no_vacios = int(np.count_nonzero(ids))
            rangos = [(base, n) for base, n, _ in picking._rangos]
            assert picking.draws == 2, "el pase no dibujó los dos grupos en el primer frame"
            assert no_vacios > 1000, f"el primer frame escribió {no_vacios} téxeles"
            assert rangos and all(n > 0 for _b, n in rangos), f"rangos vacíos: {rangos}"
            # Y lo que importa: los identificadores resuelven a entidades reales.
            ys, xs = np.nonzero(ids)
            k = len(xs) // 2
            assert picking.resolve(int(ids[ys[k], xs[k]])) in entidades
        finally:
            engine.close()

    def test_los_bases_siguen_a_las_instancias_del_frame_en_curso(self) -> None:
        """Los rangos declarados tienen que coincidir con lo que se dibujó.

        Es la invariante que el defecto rompía: los bases salían de un recuento
        y los draws de otro, así que dos entidades distintas compartían
        identificador sin que nada lo dijera.
        """
        engine, escena, picking, _ent = _escena()
        try:
            for _ in range(3):
                engine.step(1 / 60, tick=True)
                declarados = [(b, n) for b, n, _ in picking._rangos]
                vigentes = [g.instances for g in escena.drawable_groups()]
                assert [n for _b, n in declarados] == vigentes, (
                    f"los rangos dicen {declarados} y se dibujaron {vigentes}"
                )
                base = 0
                for b, n in declarados:
                    assert b == base
                    base += n
        finally:
            engine.close()

    def test_sabotaje_desplazamiento_de_un_pixel(self) -> None:
        """Sabotaje (i). Un píxel de más y el criterio tiene que caerse."""
        engine, _escena_f, picking, entidades = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            color = engine.scene_target.read().astype(np.float64)
            ids = picking.read_ids()
            referente = _referente_por_color(color)
            por_entidad = {e: i for i, e in enumerate(entidades)}

            rng = np.random.default_rng(11)

            def tasa(desplazamiento: int) -> float:
                mal = total = 0
                r = np.random.default_rng(rng.integers(0, 2**31))
                for _ in range(CLICS):
                    x = int(r.integers(1, ANCHO - 1))
                    y = int(r.integers(1, ALTO - 1))
                    esperado = int(referente[y, x])
                    if esperado == -2:
                        continue
                    entidad = picking.resolve(int(ids[y, x + desplazamiento]))
                    total += 1
                    obtenido = por_entidad.get(entidad, -1) if entidad is not None else -1
                    if obtenido != esperado:
                        mal += 1
                return mal / max(total, 1)

            sana = tasa(0)
            rota = tasa(1)
        finally:
            engine.close()
        assert sana == 0.0
        assert rota > 0.0, "desplazar un píxel no cambió nada: el referente no discrimina"

    def test_sabotaje_buffer_del_frame_anterior(self) -> None:
        """Sabotaje (ii). El buffer de identificadores del frame anterior.

        Se mueve la escena un paso y se compara el fotograma nuevo contra los
        identificadores viejos: si el pase no limpiara y no volviera a dibujar,
        los dos coincidirían y el criterio no vería nada.
        """
        engine, escena, picking, entidades = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            ids_viejos = picking.read_ids().copy()

            # Se desplaza la cámara: el contenido cambia de sitio en pantalla.
            from engine.render import look_at, orthographic

            ojo = np.array([2.0, 0.0, 12.0], dtype=np.float32)
            objetivo = np.array([2.0, 0.0, 0.0], np.float32)
            vista = look_at(ojo, objetivo, np.array([0, 1, 0], np.float32))
            escena.set_camera(vista @ orthographic(-5.0, 5.0, -5.0, 5.0, 0.1, 40.0), eye=ojo)
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            color = engine.scene_target.read().astype(np.float64)
            ids_nuevos = picking.read_ids()
            referente = _referente_por_color(color)
            por_entidad = {e: i for i, e in enumerate(entidades)}

            def tasa(ids: np.ndarray) -> float:
                rng = np.random.default_rng(23)
                mal = total = 0
                for _ in range(CLICS):
                    x = int(rng.integers(0, ANCHO))
                    y = int(rng.integers(0, ALTO))
                    esperado = int(referente[y, x])
                    if esperado == -2:
                        continue
                    entidad = picking.resolve(int(ids[y, x]))
                    total += 1
                    obtenido = por_entidad.get(entidad, -1) if entidad is not None else -1
                    if obtenido != esperado:
                        mal += 1
                return mal / max(total, 1)

            sana = tasa(ids_nuevos)
            rota = tasa(ids_viejos)
        finally:
            engine.close()
        assert sana == 0.0
        assert rota > 0.1, f"el buffer viejo solo falla el {rota * 100:.2f} % de las veces"

    def test_sabotaje_el_pase_corre_y_no_escribe(self) -> None:
        """Sabotaje (iii). `draws > 0` no basta: hay que mirar el contenido.

        Con el pase desactivado, el pase **se abre igual** —se limpia el
        target— así que la única diferencia observable es que el buffer está a
        cero y `draws` vale 0. Un criterio que solo mirase que el pase existe
        aprobaría las dos situaciones.
        """
        engine, _e, picking, _ent = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            ids_ok = picking.read_ids()
            draws_ok = picking.draws
            no_vacios_ok = int(np.count_nonzero(ids_ok))

            picking.enabled = False
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            ids_mudo = picking.read_ids()
            draws_mudo = picking.draws
        finally:
            engine.close()
        assert draws_ok > 0 and no_vacios_ok > 1000, "el pase sano tiene que escribir de verdad"
        assert draws_mudo == 0
        assert int(np.count_nonzero(ids_mudo)) == 0, (
            "el pase mudo dejó identificadores: no se está limpiando el target"
        )

    def test_coste_on_off_del_pase(self) -> None:
        """Cláusula (c): el coste con y sin el pase, pareado y con inversión.

        **La partida es el `encode` de CPU, no el reloj de pared.** El primer
        intento midió `engine.step` con perf_counter y dio 16,59 contra 16,51 ms:
        eso es el vsync, no el pase — la lección de la Fase 2 escrita otra vez.
        El coste de GPU se publica aparte, del propio profiler por etiqueta.
        """
        engine, _e, picking, _ent = _escena()
        rondas = 20  # PAR (regla 1 de §5 del diseño)
        cpu_on: list[float] = []
        cpu_off: list[float] = []
        gpu_on: list[float] = []
        gpu_off: list[float] = []
        try:
            for _ in range(6):
                engine.step(1 / 60, tick=True)  # calentar
            engine.gfx.drain_gpu_timings()
            brazo_de_frame: dict[int, bool] = {}
            for ronda in range(rondas):
                orden = (True, False) if ronda % 2 == 0 else (False, True)
                for encendido in orden:
                    picking.enabled = encendido
                    stats = engine.step(1 / 60, tick=True)
                    (cpu_on if encendido else cpu_off).append(stats.render_cpu_ms)
                    brazo_de_frame[engine.gfx.last_frame_stats.frame_index] = encendido
            # **La muestra de GPU se atribuye por `frame_index`, no por orden de
            # llegada.** El profiler resuelve con 1–3 frames de latencia, así que
            # drenarlo dentro del bucle y apuntar la muestra al brazo en curso
            # mezcla los dos: el primer intento publicó un delta NEGATIVO de
            # −0,0212 ms, o sea el pase encendido costando menos que apagado.
            for muestra in engine.gfx.drain_gpu_timings():
                ms = muestra.ms.get("picking")
                brazo = brazo_de_frame.get(muestra.frame_index)
                if ms is not None and brazo is not None:
                    (gpu_on if brazo else gpu_off).append(ms)
        finally:
            engine.close()
        p50_on = float(np.median(cpu_on))
        p50_off = float(np.median(cpu_off))
        g_on = float(np.median(gpu_on)) if gpu_on else float("nan")
        g_off = float(np.median(gpu_off)) if gpu_off else float("nan")
        print(
            "\ncoste del pase de identificadores (encode CPU, p50): "
            f"ON {p50_on:.4f} ms · OFF {p50_off:.4f} ms · delta {p50_on - p50_off:+.4f} ms\n"
            f"coste en GPU del pase 'picking' (p50): ON {g_on:.4f} ms · OFF {g_off:.4f} ms "
            f"· delta {g_on - g_off:+.4f} ms · {rondas} rondas (par, con inversión de orden)"
        )
        assert len(cpu_on) == len(cpu_off) == rondas
        # El pase se ABRE en los dos brazos (se limpia el target), así que la
        # diferencia que se publica es la del dibujo, que es lo que se puede
        # apagar. Ambos brazos tienen que haber medido algo en GPU.
        assert gpu_on and gpu_off, "el profiler no devolvió el pase: el número no es publicable"


@pytest.mark.window
@pytest.mark.gpu
class TestConsultaPorCursor:
    def test_el_kernel_devuelve_lo_mismo_que_el_buffer(self) -> None:
        """El camino de compute (8 bytes) contra el buffer entero.

        Son dos caminos distintos hacia el mismo dato: si el kernel leyera otro
        téxel —el sabotaje (i) trasladado al compute— aquí se vería.
        """
        engine, _e, picking, _ent = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            ids = picking.read_ids()
            rng = np.random.default_rng(5)
            for _ in range(24):
                x = int(rng.integers(0, ANCHO))
                y = int(rng.integers(0, ALTO))
                ident, encontrados = picking.pick_id(x, y, radio=1)
                assert ident == int(ids[y, x]), f"en ({x}, {y}): kernel {ident}, buffer {ids[y, x]}"
                if ident != VACIO:
                    assert encontrados >= 1
        finally:
            engine.close()

    def test_pick_devuelve_la_entidad_del_juego(self) -> None:
        engine, _e, picking, entidades = _escena()
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            ids = picking.read_ids()
            ys, xs = np.nonzero(ids)
            assert len(xs) > 0, "no hay nada seleccionable"
            i = len(xs) // 2
            entidad = picking.pick(int(xs[i]), int(ys[i]))
            assert entidad in entidades
        finally:
            engine.close()


@component
class Rot:
    xyzw: tuple[f32, 4]


@component
class Esc:
    xyz: tuple[f32, 3]


@pytest.mark.gpu
@pytest.mark.window
class TestRaYT3:
    """**R-a y T3.** El pase de identificadores con un caster de la Fase 11.

    R-a: `render` enlazaba a mano los tres primeros buffers mientras su pipeline
    se construye con el layout del caster. Con un caster que declare rotación o
    escala, eso es `GPUValidationError: Currently set RenderPipeline with
    'picking' label requires vertex buffer 3 to be set` **en el primer frame**,
    con `rot_vb` y `scale_vb` existiendo. El pase de sombra no lo sufría porque
    llama a `draw_geometry`, que sí los enlaza los cinco.

    Y no había ni un test: los cuatro casters del árbol son de la variante base,
    o sea que el subsistema 21 y el 30 nunca se han visto la cara.
    """

    def _motor(self, *, rotacion: bool, escala: bool):
        import math

        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.render import TonemapFeature, look_at, orthographic
        from engine.render import transform as T
        from engine.render.instanced import InstancedMeshFeature, cube_mesh
        from engine.runtime import Engine

        engine = Engine(
            EngineConfig(app_name="picking-rot", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="picking-rot", width=ANCHO, height=ALTO),
            headless=False,
            scene_hdr=True,
            scene_clear=(0.0, 0.0, 0.0, 1.0),
        )
        escena = InstancedMeshFeature(
            engine.gfx,
            cube_mesh(),
            Pos,
            rotation_component=Rot if rotacion else None,
            scale_component=Esc if escala else None,
            pick_entities=True,
        )
        escena.lights.clear()
        escena.lights.ambient = (1.0, 1.0, 1.0)
        ojo = np.array([0.0, 0.0, 12.0], dtype=np.float32)
        vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
        escena.set_camera(vista @ orthographic(-5.0, 5.0, -5.0, 5.0, 0.1, 40.0), eye=ojo)
        picking = PickingFeature(engine.gfx, escena, width=ANCHO, height=ALTO)
        engine.add_feature(picking)
        engine.add_feature(escena)
        engine.add_feature(TonemapFeature(engine.gfx, engine.scene_target))

        quat = tuple(T.from_axis_angle([0.0, 0.0, 1.0], math.radians(30.0))[0])

        def poblar(world: World) -> None:
            extra = {}
            if rotacion:
                extra["rot"] = Rot(xyzw=quat)
            if escala:
                extra["esc"] = Esc(xyz=(2.0, 2.0, 2.0))
            world.spawn(Pos(xyz=(0.0, 0.0, 0.0)), *extra.values())

        engine.start(scene=poblar)
        return engine, picking

    @pytest.mark.parametrize(("rotacion", "escala"), [(True, False), (False, True), (True, True)])
    def test_el_pase_de_picking_dibuja_con_streams_de_la_fase_11(self, rotacion, escala) -> None:
        """El defecto era una excepción, así que el test es «no revienta y pinta»."""
        engine, picking = self._motor(rotacion=rotacion, escala=escala)
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            ident, texeles = picking.pick_id(ANCHO // 2, ALTO // 2, radio=1)
        finally:
            engine.close()
        assert picking.draws == 1
        assert ident != VACIO, "el pase se abrió y no escribió un solo identificador"
        assert texeles > 0

    def test_el_identificador_sigue_a_la_geometria_que_se_dibuja(self) -> None:
        """Que no reviente no basta: el clic tiene que acertar donde el objeto
        **está**, no donde estaría sin la escala.

        Con escala 2 el cubo llega a x≈±1,0 en mundo (la escala por omisión del
        motor es 0,5); sin ella, a ±0,5. En una ortográfica de semiancho 5 sobre
        512 px eso son 51,2 px contra 25,6: se mira un punto entre los dos.
        """
        engine, picking = self._motor(rotacion=False, escala=True)
        try:
            for _ in range(2):
                engine.step(1 / 60, tick=True)
            # x = 0,75 en mundo → dentro con escala 2, fuera sin ella.
            px = int(ANCHO * (0.75 / 5.0 * 0.5 + 0.5))
            ident, _t = picking.pick_id(px, ALTO // 2, radio=1)
        finally:
            engine.close()
        assert ident != VACIO, (
            "el identificador no llega a x=0,75: el pase dibuja la geometría SIN escalar"
        )

    def test_un_caster_sin_layout_declarado_se_niega_a_construir(self) -> None:
        """**T3.** El `getattr(..., BASE_LAYOUT)` era un fallback mudo.

        Medido: forzando `BASE_LAYOUT` en los dos pases, la suite entera pasa
        (953 tests) y el borde de una sombra se va **39,6 px** contra una puerta
        de 1 px. Se borra en vez de cubrirse; esto fija que quede borrado.
        """
        from engine.render.vertex import caster_layout

        class _SinLayout:
            def drawable_groups(self):
                return []

        with pytest.raises(TypeError, match="instance_layout"):
            caster_layout(_SinLayout())
