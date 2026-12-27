"""El slice de la Fase 20 — subsistema 69, criterio `S10`.

    uv run python -m games.plataformas --headless
    uv run python -m games.plataformas --headless --frames 600

**Este es el criterio que manda sobre los demás.** El modo de fallo mejor
documentado de este proyecto es entregar un subsistema que ningún producto
ejercita: el subsistema 48 pasó **cuatro fases en verde emitiendo 0 deltas**, con
un criterio cuyo rango dinámico era del 0,14 %. Y el diseño v1 de esta fase pedía
para `S10` que «cada subsistema tenga un llamante en el ejecutable» — que es
justo lo que el 48 tenía.

Por eso aquí cada subsistema publica un **observable con suelo distinto de cero**
y su umbral está escrito abajo, antes de correr. No basta con que el código se
llame: tiene que producir algo.

## El nivel viene del `.glb`, y con `--ventana` se ve

**Subsistema 74 de la Fase 21.** Hasta entonces el nivel se construía en Python
con `build_level()` y el importador de glTF no tocaba una línea del producto: los
subsistemas 70, 71 y 72 estaban entregados y **sin usar**. Ahora el nivel se
carga de `assets/nivel.glb`, y quien colisiona y quien dibuja usan **el mismo
`MeshAsset`** — que es la condición (c) de `R5`, no una comodidad.

Por omisión sigue corriendo **headless**, que es lo que el CI ejecuta: con la
iGPU dibujando, la contención de bus multiplica la simulación por ~4 y los siete
observables de física medirían la plataforma. Con `--ventana` se abre la ventana
y se ve el nivel con sus tres materiales.

## Ciclo de ejecución

El motor conduce la entrada, la simulación a intervalo fijo, el dibujo
y el cierre. El ejemplo aporta la ruta, la cámara y la mezcla de audio.

## Corre por el camino ESCALAR, y ésa es la razón de la Fase 22

Hasta la Fase 21 este bucle usaba `DynamicWorld` y las tres consultas
vectorizadas, y el encabezado declaraba la deuda así: «no usa `ScalarCollider`
porque `DynamicWorld` no tiene variante escalar y el nivel tiene plataforma
móvil». El subsistema 75 escribió esa variante y aquí es donde cobra sentido.

El número, medido por `U1` sobre este mismo frame —`step` con la plataforma más
las tres consultas, M=1—:

    camino de numpy (el de hasta ayer)   4,6634 suelos = 307,2 % del presupuesto
    camino ESCALAR (el de este bucle)    0,3170 suelos =  20,9 %

**El producto estaba a tres veces el presupuesto de gameplay del §4.** Con la
plataforma móvil `DynamicWorld.step` se multiplica por ×3,77, y a M=1 el impuesto
de crear arrays de un elemento domina el trabajo real. Por eso `U1` no era un
criterio de rendimiento entre otros: era el que decía si la fase servía para
algo, y hasta que este fichero cambió de camino estaba verde midiendo una réplica
del banco en vez del producto —lo levantó la revisión adversarial, no un test.

**Los observables de `S10` no cambian de definición al cambiar de camino**, y por
eso el cambio es comprobable: los mismos ocho umbrales, la misma ruta guionizada.
Lo único que cambia de forma es `find_walls`, que en el camino vectorizado
devuelve pares `(cuerpo, triángulo)` y en el escalar devuelve los triángulos de
**el** cuerpo. A M=1 es la misma cuenta; con M>1 habría que sumar por cuerpo.
"""

import math
import pathlib
import sys
import tempfile
from contextlib import ExitStack

import numpy as np

from engine.audio import FRECUENCIA, AudioRing, Mixer, NullDevice, Voice, load_wav, save_wav
from engine.camera import FollowCamera
from engine.collision import (
    BODY_HEIGHT,
    BODY_RADIUS,
    DEFAULT_FRICTION,
    DT,
    CollisionMesh,
    ScalarCollider,
    ScalarDynamicWorld,
    TriangleGrid,
    rigid,
)
from engine.render import RenderFeature
from engine.runtime import Engine
from games.plataformas.nivel import EXTENT

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Umbrales de `S10`, **escritos antes de correr**. Cada uno es el suelo distinto
#: de cero de un subsistema: por debajo, esa pieza no produjo nada y la fase no
#: puede decir que la entregó.
UMBRALES = {
    "63_64_frames_con_suelo": 400,
    "64_pares_de_pared": 40,
    "64_frames_con_techo": 60,
    "65_contactos_resueltos": 1000,
    "66_metros_transportados": 1.0,
    "67_frames_camara_acortada": 20,
    "68_bloques_con_audio": 100,
    # El nivel del slice tiene 680 triangulos. 600 deja margen a que el nivel
    # se retoque sin que el umbral haya que rederivarlo, y sigue siendo
    # imposible de alcanzar con el nivel procedimental, que da CERO: no pasa
    # por el importador.
    "74_triangulos_del_nivel_del_glb": 600,
}

#: **Tres de estos siete observables se reescribieron tras la revisión**, porque
#: medían lo que el guion escribía y no lo que el motor hacía. La demostración
#: fue constructiva y no admite discusión:
#:
#: - `66` acumulaba `abs(offset - previo)`, o sea **la traslación que el guion le
#:   da a la plataforma**. Con `transport()` sustituido por `return positions`
#:   —transporte completamente muerto— el observable salía **idéntico bit a bit**
#:   y `S10` pasaba en verde. Ahora lo publica el motor: metros que de verdad
#:   desplazó el transporte, y valen cero si no desplaza.
#: - `65` era `k × frames`, una constante. Con el bucle de subpasos reducido a
#:   una sola iteración seguía dando 2.400. Ahora cuenta **contactos resueltos**.
#: - `68` contaba empujes al anillo, o sea ocupación contra el reloj de pared: con
#:   el decodificador devolviendo **silencio** daba 845 y pasaba. Ahora cuenta
#:   bloques **con energía**, que es lo que el decodificador produce o no.

#: Lo que el criterio N1 exige a todo lo que publica un veredicto: **declarar sus
#: puertas**. Se derivan de `UMBRALES` a propósito y no se copian a mano —copiarlas
#: dejaría dos sitios que pueden separarse, que es justo el defecto que
#: `test_el_umbral_declarado_es_el_que_el_banco_usa` existe para cazar.
#:
#: **Ninguna es de tiempo, y eso es deliberado.** Un conteo de frames con suelo o
#: de metros transportados no depende de la máquina, así que no necesita
#: denominador ni sufre la deriva térmica que obliga a `S6` a esperar a tenerla
#: quieta. `S10` mide que el producto **produzca**, no que corra rápido.
PUERTAS = {
    clave: {
        "magnitud": "distancia" if clave.endswith("transportados") else "conteo",
        "denominador": None,
        "umbral": umbral,
    }
    for clave, umbral in UMBRALES.items()
}

GRAVEDAD = -18.0
VELOCIDAD = 6.0
SALTO = 8.0

#: Rozamiento del cuerpo contra el suelo. **Hasta el subsistema 85 valia cero**,
#: y el panel de la Fase 23 midio lo que eso significaba: sobre la pendiente real
#: del cesped de la referencia -0,2 grados- el cuerpo derivaba **0,282 m en 3 s**
#: y 12,6 m en 20. No se podia estar quieto en ninguna parte del nivel.
ROZAMIENTO = DEFAULT_FRICTION

#: Recorrido guionizado. No hay input en headless, y el guion es el que hace que
#: el criterio ejerza algo: si el cuerpo se queda quieto en mitad del nivel,
#: `S10` pasa en verde sin que ninguna pieza produzca nada.
RUTA = [
    (18.0, 10.0),  # sube la rampa
    (37.0, 10.0),  # choca con la pared este
    (11.0, 11.0),  # bajo el voladizo: techo encima
    (20.0, 30.0),  # hacia la plataforma móvil
]

#: Dónde vive la plataforma y cuánto recorre.
PLATAFORMA_RECORRIDO = 3.0

#: Frames como mucho por tramo de la ruta. El guion avanza **por llegada** y
#: no repartiendo los frames a partes iguales: con el reparto fijo, el último
#: tramo eran 23 metros en 180 frames a 6 m/s y el cuerpo no llegaba nunca a
#: la plataforma — el observable del subsistema 66 salía **0,0 m** y `S10`
#: suspendía por el guion, no por el motor.
FRAMES_POR_TRAMO = 220


def _frames() -> int:
    if "--frames" not in sys.argv:
        return 1200
    i = sys.argv.index("--frames") + 1
    if i >= len(sys.argv):
        raise SystemExit("--frames necesita un número: `--frames 600`")
    return int(sys.argv[i])


def _pista_de_audio(carpeta: pathlib.Path) -> np.ndarray:
    """Genera un WAV, lo escribe y **lo vuelve a leer**.

    Escribir y leer, y no sintetizar en memoria, es lo que hace que el
    subsistema 68 tenga llamante de verdad: un array de numpy pasado a `Voice`
    ejercita el mezclador de la Fase 10, no el decodificador de ésta.
    """
    n = FRECUENCIA  # un segundo, en bucle
    t = np.arange(n, dtype=np.float32) / FRECUENCIA
    onda = (0.25 * np.sin(2 * np.pi * 220.0 * t) * np.exp(-2.0 * (t % 0.5))).astype(np.float32)
    ruta = carpeta / "paso.wav"
    save_wav(ruta, onda)
    cargada, rate = load_wav(ruta)
    assert rate == FRECUENCIA
    return cargada


def _nivel_del_glb():
    """El nivel, **importado del `.glb`**. Subsistema 74 de la Fase 21.

    Devuelve el `MeshAsset` entero, y quien colisiona y quien dibuja usan **el
    mismo objeto**. Eso no es comodidad: es la condición (c) de `R5`. Dos cargas
    del mismo fichero producen dos mallas iguales hoy y divergentes el día que
    una de las dos rutas transforme algo, y el sintoma seria que se choca contra
    una geometria que no es la que se ve.

    Si el `.glb` no está, se dice qué hacer en vez de caer al camino de Python:
    volver a `build_level()` en silencio dejaría el observable del 74 en pie
    —hay triángulos, hay nivel— con el importador entero sin ejercer.
    """
    import dataclasses

    from engine.assets import import_instances, import_materials, import_scene, parse_glb
    from games.plataformas.cocinar_nivel import DESTINO, MARCA_MOTOR

    if not DESTINO.exists():
        raise SystemExit(
            f"falta {DESTINO}. Cocínalo con:\n"
            f"    .venv\\Scripts\\python.exe -m games.plataformas.cocinar_nivel"
        )
    datos = DESTINO.read_bytes()
    gltf, binario = parse_glb(datos)

    # **El nodo marcado NO entra en el nivel estatico**, y esa separacion es el
    # subsistema 79. Fundirlo con el resto produce geometria fantasma: una copia
    # inmovil de la plataforma clavada donde estaba al cocinar. No es
    # hipotetico: al regenerar el asset con el nodo dentro y sin tocar este
    # consumidor, dos observables del 66 se cayeron -- el cuerpo se apoyaba en
    # la copia estatica y el transporte se quedaba sin sobre que actuar.
    #
    # Que un nodo sea «dinamico» lo decide el JUEGO. El motor solo trae la marca.
    nodos = import_scene(datos)
    estaticos = [n for n in nodos if not n.marked(MARCA_MOTOR)]
    dinamicos = [n for n in nodos if n.marked(MARCA_MOTOR)]
    malla = import_instances(datos, estaticos)
    # En espacio LOCAL: su transformada la coloca, y hornear la posicion en los
    # vertices obligaria a reindexarla cada vez que se mueve.
    moviles = [
        (
            import_instances(datos, [dataclasses.replace(n, world=np.eye(4))]),
            tuple(float(c) for c in n.world[:3, 3]),
            n.extras[MARCA_MOTOR],
        )
        for n in dinamicos
    ]
    return malla, gltf, binario, import_materials(gltf), moviles


class _Pintor(RenderFeature):
    """Escena del ejemplo. El valle interactivo también puede dirigirla desde fuera."""

    def __init__(
        self,
        malla,
        gltf: dict,
        binario,
        materiales,
        *,
        extras=(),
        vsync=True,
        size=None,
        render_scale=100,
        runtime=None,
    ) -> None:
        # Si falla la creación de una tubería, la ventana y las piezas ya
        # abiertas deben liberarse aunque el juego nunca reciba el pintor.
        with ExitStack() as recursos:
            self.montar(
                recursos,
                malla,
                gltf,
                binario,
                materiales,
                extras,
                vsync,
                size,
                render_scale,
                runtime,
            )
            self._recursos = recursos.pop_all()

    def montar(
        self,
        recursos,
        malla,
        gltf,
        binario,
        materiales,
        extras,
        vsync,
        size=None,
        render_scale=100,
        runtime=None,
    ):
        #: La malla que le dieron. Se guarda para que `R5` pueda comprobar que
        #: es **el mismo objeto** que usa la colision, y no una copia igual.
        self.malla = malla
        from engine.platform import Window, WindowConfig
        from engine.render import (
            LevelFeature,
            MaterialTable,
            RenderDestination,
            load_gltf_textures,
            register_gltf_materials,
        )
        from engine.rhi import create_graphics_context
        from games.plataformas.viewport import DEFAULT_SIZE, LevelSurface

        if runtime is None:
            width, height = DEFAULT_SIZE if size is None else size
            self.ventana = Window(
                WindowConfig(
                    title="Motor - Valle del Arco" if extras else "Motor - plataformas",
                    width=width,
                    height=height,
                    resizable=True,
                    vsync=vsync,
                )
            )
            recursos.enter_context(self.ventana)
            self.gfx = recursos.enter_context(create_graphics_context(self.ventana))
        else:
            self.ventana = runtime.window
            self.gfx = runtime.gfx

        self.tabla = MaterialTable(self.gfx)
        recursos.callback(self.tabla.close)
        # Las texturas salen del `.glb` por el camino del 71. Este nivel no trae
        # ninguna —sus materiales son color base a secas—, así que la llamada
        # devuelve `None` por material y se registran igual: un material sin
        # textura se ve de su color desde esta fase, que es justo lo que antes no
        # pasaba —salía blanco y lo que separaba los colores era la iluminación.
        usados = tuple(dict.fromkeys(i for pieza in (malla, *extras) for i in pieza.materials_used))
        texturas = load_gltf_textures(gltf, binario, materiales, used=usados)
        slots = register_gltf_materials(self.tabla, materiales, used=usados, textures=texturas)
        self.feature = LevelFeature(self.gfx, malla, self.tabla, slots)
        self.feature.frustum_culling = False
        recursos.callback(self.feature.close)
        if runtime is None:
            self.feature.build(None, RenderDestination.of_color(self.gfx.surface_format))
        self.moviles = []
        for extra in extras:
            pieza = LevelFeature(self.gfx, extra, self.tabla, slots)
            pieza.frustum_culling = False
            recursos.callback(pieza.close)
            if runtime is None:
                pieza.build(None, RenderDestination.of_color(self.gfx.surface_format))
            self.moviles.append(pieza)
        self.captura = None
        if runtime is None:
            self.surface = LevelSurface(self.gfx, adaptive=bool(extras), render_scale=render_scale)
            recursos.callback(self.surface.close)
            self.surface.sync(self.ventana.framebuffer_size)
        else:
            self.surface = runtime.surface
        self.frames_dibujados = 0
        self.ultimo_frame = None
        self._traslacion = np.eye(4, dtype=np.float32)
        self._vp_base = np.zeros(16, dtype=np.float32)
        self._vp_base_view = memoryview(self._vp_base)
        self._vp_moviles = tuple(np.zeros(16, dtype=np.float32) for _ in self.moviles)
        self._vp_moviles_views = tuple(memoryview(m) for m in self._vp_moviles)

    def build(self, world, destination):
        self.feature.build(world, destination)
        for part in self.moviles:
            part.build(world, destination)

    def extract(self, frame):
        written = self.feature.extract(frame)
        for part in self.moviles:
            written += part.extract(frame, sync_materials=False)
        return written

    def render(self, render_pass):
        self.feature.render(render_pass)
        for part in self.moviles:
            part.render(render_pass)

    def close(self):
        self.cerrar()

    def set_camera(self, camera):
        from engine.render import fill_follow_view_proj_batch

        fill_follow_view_proj_batch(camera, self.surface.aspect, self._vp_base_view, (), ())
        self.feature.set_camera(self._vp_base)

    def prepare_view(self, camera, positions):
        from engine.render import fill_follow_view_proj_batch

        fill_follow_view_proj_batch(
            camera,
            self.surface.aspect,
            self._vp_base_view,
            positions,
            self._vp_moviles_views,
            fov_y=self.surface.fov_y,
        )
        self.feature.set_camera(self._vp_base)
        for part, matrix in zip(self.moviles, self._vp_moviles, strict=True):
            part.set_camera(matrix)

    def frame(self, camara, posiciones=(), *, capturar=False, sondear=True) -> bool:
        """Dibuja. Si el juego ya bombeó antes de leer la entrada, omite el sondeo."""
        from engine.rhi import ColorAttachment, DepthAttachment

        self.ultimo_frame = None
        self.captura = None
        if sondear:
            self.ventana.poll_events()
        if self.ventana.should_close:
            return False
        if not self.surface.sync(self.ventana.framebuffer_size):
            return True
        self.prepare_view(camara, posiciones)
        # La tabla la sincroniza `LevelFeature.extract`, dentro del frame. Aqui
        # se llamaba a mano, y eso tapaba que la feature NO lo hacia: el nivel
        # salia negro y los bancos pasaban porque el banco hacia el montaje.
        frame = self.gfx.begin_frame()
        if frame is None:
            # La superficie no esta lista -minimizada, redimensionando-. No es
            # un error: se salta el frame y la simulacion sigue.
            return True
        self.extract(frame)
        upscale = self.surface.upscale
        target = frame.backbuffer if upscale is None else upscale.source.texture
        rp = frame.render_pass(
            colors=(ColorAttachment(target=target, clear_value=(0.05, 0.07, 0.1, 1.0)),),
            depth=DepthAttachment(texture=self.surface.depth),
            label="slice-nivel",
        )
        self.render(rp)
        rp.end()
        if upscale is not None:
            # Adquirir la pantalla solo al presentar la escena ya dibujada.
            display = frame.render_pass(
                colors=(ColorAttachment(target=frame.backbuffer),),
                label="valley-upscale",
            )
            upscale.draw(display)
            display.end()
        if capturar:
            width, height = self.surface.size
            frame.request_backbuffer_read(width=width, height=height)
        self.ultimo_frame = frame.finish()
        if capturar:
            self.captura = np.frombuffer(frame.backbuffer_pixels, dtype=np.uint8).reshape(
                height, width, 4
            )
        self.frames_dibujados += 1
        return True

    def cerrar(self) -> None:
        self._recursos.close()


#: Lado de celda de la rejilla del nivel, en metros.
CELDA_DEL_NIVEL = 1.5


def construir_mundo() -> dict:
    """El mundo estatico del slice: **una sola malla** para colision y render.

    Existe como funcion, y no en linea dentro de `correr()`, para que `R5` pueda
    medir **lo que el producto arma** en vez de una replica del banco. Un
    criterio que reconstruyera el par por su cuenta comprobaria que dos cargas
    del mismo fichero coinciden -que coinciden siempre- en vez de que el slice
    use la misma.

    La identidad del objeto es la condicion (c) de `R5`: dos cargas producen
    mallas iguales hoy y divergentes el dia que una de las dos rutas transforme
    algo, y el sintoma seria chocarse contra una geometria que no es la que se
    ve.
    """
    malla, gltf, binario, materiales, moviles = _nivel_del_glb()
    grid = TriangleGrid(CollisionMesh(malla.vertices, malla.indices), cell_size=CELDA_DEL_NIVEL)
    return {
        "malla": malla,
        "grid": grid,
        "gltf": gltf,
        "binario": binario,
        "materiales": materiales,
        "moviles": moviles,
    }


def correr(frames: int, *, verbose: bool = True, dibujar: bool = False, inspector=None) -> dict:
    """Ejecuta el slice y devuelve los observables de `S10`.

    `inspector` es un gancho de una sola llamada que recibe lo que el slice
    **acaba de cablear**: la malla, la rejilla de colisión y el pintor. Existe
    para `R5`, y no es comodidad de test.

    El brazo (c) de `R5` dice que la colisión y el render tienen que usar **el
    mismo objeto**. La primera versión lo comprobaba construyendo el pintor
    dentro del banco con `_Pintor(mundo["malla"], ...)`, o sea verificando que
    `__init__` guarda su argumento. La revisión adversarial mutó este `correr()`
    para que el render recargara el `.glb` por su cuenta —literalmente lo que (c)
    prohíbe— y el banco salió **verde con `--hardware`**, con el producto
    corriendo 1.200 frames y el defecto dentro. El cableado vive aquí, así que el
    criterio tiene que mirar aquí.
    """
    mundo_del_nivel = construir_mundo()
    malla_del_nivel = mundo_del_nivel["malla"]
    with ExitStack() as resources:
        runtime = Engine(headless=not dibujar, scene_clear=(0.05, 0.07, 0.1, 1.0))
        resources.callback(runtime.close)
        pintor = (
            _Pintor(
                malla_del_nivel,
                mundo_del_nivel["gltf"],
                mundo_del_nivel["binario"],
                mundo_del_nivel["materiales"],
                runtime=runtime,
            )
            if dibujar
            else None
        )
        if pintor is not None:
            runtime.add_feature(pintor)
        mundo_estatico = mundo_del_nivel["grid"]
        if inspector is not None:
            # **La malla que se reporta es la de `construir_mundo()`, no la local.**
            #
            # La primera versión pasaba `malla_del_nivel`, y eso volvía el brazo (c)
            # tautológico otra vez: una mutación que reasigne esa variable antes de
            # construir el pintor mueve las DOS puntas de la comparación a la vez.
            # Comprobado sembrándola — el criterio salió verde con la mutación
            # cargada y los seis tests corridos.
            #
            # `mundo_del_nivel["malla"]` es la que alimentó la rejilla de colisión, y
            # un defecto en el camino de render no la puede tocar. Ésa es la punta
            # fija contra la que (c) tiene sentido.
            inspector(
                {
                    "malla": mundo_del_nivel["malla"],
                    "grid": mundo_estatico,
                    "pintor": pintor,
                    "engine": runtime,
                }
            )
        # **La plataforma sale del `.glb`, no de `build_platform()`.** Es el
        # subsistema 79: hasta la Fase 22 el cocinado la aplanaba, asi que habia que
        # construirla en Python al lado de un nivel que si venia del fichero.
        #
        # **Y su POSICION tambien sale del `.glb`.** Hasta la revision no salia: el
        # bucle escribia `PLATAFORMA_CENTRO`, una constante de Python, encima de la
        # transformada en cada frame, asi que la del fichero solo vivia el frame
        # cero. Medido: desplazar el nodo dinamico **24 m** en el `.glb` no movia
        # NINGUNO de los siete observables de fisica. Es el modo de fallo del
        # subsistema 48 -- codigo con llamante y sin efecto-- con la forma de un
        # dato cocinado que el producto ignora.
        #
        # **Y se consumen TODAS**, no `moviles[0]`. Coger la primera y callar las
        # demas es un recorte silencioso: quien anadiera una segunda plataforma al
        # `.glb` la veria dibujada por el importador y atravesable por el motor, sin
        # un mensaje. Hoy el nivel trae una; el bucle no depende de eso.
        mundo = ScalarDynamicWorld(mundo_estatico)
        plataformas = []
        for malla_movil, centro_movil, marca in mundo_del_nivel["moviles"]:
            grid = TriangleGrid(
                CollisionMesh(malla_movil.vertices, malla_movil.indices), cell_size=1.25
            )
            fuente = int(marca["source_id"])
            casa = tuple(float(c) for c in centro_movil)
            mundo.add(grid, source_id=fuente, transform=rigid(None, casa))
            plataformas.append((fuente, casa))
        if not plataformas:
            raise SystemExit(
                "el .glb no trae ningun nodo marcado como dinamico: sin plataforma "
                "movil el observable 66 sale 0,0 y el slice no ejerce el transporte"
            )

        consultas = ScalarCollider(mundo_estatico)
        # La casa de la plataforma que el guion persigue, y donde esta AHORA. El
        # camino vectorizado guardaba un `DynamicMesh` y el guion leia
        # `plataforma.transform[0, 3]`; el escalar no expone la matriz porque guarda
        # doce floats, asi que el llamante lleva la cuenta de lo que el mismo
        # escribe. Se actualiza junto al `set_transform` para que el guion siga
        # leyendo la posicion del frame ANTERIOR, como antes.
        _fuente_perseguida, casa_perseguida = plataformas[0]
        plataforma_x = casa_perseguida[0]

        camara = FollowCamera(distance=6.0)
        p = [(6.0, 1.0, 10.0)]
        v = [(0.0, 0.0, 0.0)]
        camara.reset(p[0])

        with tempfile.TemporaryDirectory() as tmp:
            onda = _pista_de_audio(pathlib.Path(tmp))
        anillo = AudioRing()
        dispositivo = NullDevice(anillo)
        mezclador = Mixer()
        voz = Voice(onda, azimut=0.0, bucle=True)
        mezclador.add(voz)

        obs = {k: 0 for k in UMBRALES}
        obs["66_metros_transportados"] = 0.0
        stats_mov: dict = {}
        tramo = 0
        frames_en_tramo = 0
        suelo_min, suelo_max = float("inf"), float("-inf")
        # Metros que el cuerpo recorre de verdad, sumados frame a frame desde su
        # posicion. No es `frames x velocidad`: eso lo escribe el guion y saldria
        # igual con el cuerpo clavado contra una pared.
        metros_recorridos = 0.0
        posicion_previa = p[0]

        # Cebar el anillo antes de abrir el flujo: sin esto los primeros underruns
        # miden el arranque y no el motor. Medido en la Fase 10: 4 de 225 bloques.
        while anillo.push(mezclador.mezclar()):
            pass

        completed = 0

        def update(context, dt):
            nonlocal p, v, tramo, frames_en_tramo, plataforma_x
            nonlocal metros_recorridos, posicion_previa, suelo_min, suelo_max
            frame = context.app.clock.frame_index - 1
            t = frame * dt

            # --- guion de movimiento -------------------------------------
            # El último objetivo **persigue a la plataforma**: es una diana que
            # se mueve, y apuntar a donde estaba es no subirse nunca.
            if tramo >= len(RUTA):
                destino = (plataforma_x, casa_perseguida[2])
            else:
                destino = RUTA[tramo]
            px, py, pz = p[0]
            vx, vy, vz = v[0]
            hacia_x, hacia_z = destino[0] - px, destino[1] - pz
            dist = math.hypot(hacia_x, hacia_z)
            if dist > 0.3:
                vx, vz = hacia_x / dist * VELOCIDAD, hacia_z / dist * VELOCIDAD
            else:
                vx = vz = 0.0
            frames_en_tramo += 1
            if tramo < len(RUTA) and (dist < 1.2 or frames_en_tramo >= FRAMES_POR_TRAMO):
                tramo += 1
                frames_en_tramo = 0
            # Saltar: a intervalos, y **al pie de la plataforma**. Lo segundo no
            # es un truco del banco, es lo que haría un jugador: caminar hacia
            # una plataforma elevada choca con su canto, y el cuerpo se quedaba a
            # y=0,5 con el subsistema 66 publicando 0,0 m transportados. El motor
            # ya sostenía y transportaba bien —soltado encima, el cuerpo se apoya
            # a y=1,400 y viaja con ella—; lo que faltaba era subirse.
            # **Apoyado lo dice el MOTOR, no la velocidad vertical.** Era
            # `abs(vy) < 0.6`, y el encabezado de `U5` la nombra como la peor de
            # las cuatro nociones de apoyo que el motor tenia: dice «apoyado» en
            # el **vertice del salto**, donde el cuerpo esta en el aire con la
            # vertical a cero. El subsistema 77 publica el contacto de apoyo con
            # su fuente y su pendiente, y `U5` decia que hay una sola definicion
            # y que es alcanzable -- mientras el producto usaba otra.
            #
            # Se lee el contacto del frame ANTERIOR, que es el que hay antes de
            # integrar: `step` lo recalcula al final de cada frame. En el frame
            # cero aun no hay ninguno -y el cuerpo arranca en el aire a y=1,0,
            # asi que «no apoyado» es la respuesta correcta, no un apano-.
            contactos = mundo.support_contacts
            apoyo = contactos[0] if contactos else None
            # **Y tiene que ser una pendiente ANDABLE.** El motor publica
            # `walkable` desde el subsistema 85: por encima de 30 grados el
            # cuerpo resbala, y saltar desde una ladera de la que estas
            # resbalando no es estar apoyado. El umbral lo pone el motor porque
            # su rozamiento lo necesita; que hacer con la respuesta es del juego.
            apoyado = apoyo is not None and apoyo.walkable
            al_pie = tramo >= len(RUTA) and dist < 3.5 and py < casa_perseguida[1]
            if apoyado and (frame % 45 == 0 or al_pie):
                vy = SALTO
            v = [(vx, vy, vz)]

            # --- la plataforma va y viene --------------------------------
            # Cada plataforma se mueve alrededor de **su** casa, la que el
            # `.glb` le da. Antes el bucle escribia `PLATAFORMA_CENTRO` encima y
            # la del fichero moria en el frame cero.
            offset = PLATAFORMA_RECORRIDO * math.sin(t * 0.7)
            for fuente, casa in plataformas:
                mundo.set_transform(fuente, rigid(None, (casa[0] + offset, casa[1], casa[2])))
            plataforma_x = casa_perseguida[0] + offset

            # **El cuerpo es una CAPSULA, y hasta aqui no lo era.** El
            # subsistema 80 de la Fase 22 entrego `closest_contact_capsule` y el
            # panel de la 23 midio que tenia **cero llamantes en `games/`**: el
            # producto simulaba una esfera de 1,0 m de diametro. Es el patron
            # del subsistema 48 -- codigo con criterio y sin producto.
            p, v = mundo.step(
                p,
                v,
                dt=dt,
                gravity=GRAVEDAD,
                height=BODY_HEIGHT,
                friction=ROZAMIENTO,
                stats=stats_mov,
            )
            obs["65_contactos_resueltos"] += stats_mov.get("contacts_resolved", 0)
            obs["66_metros_transportados"] += stats_mov.get("transported", 0.0)

            # --- consultas del cuerpo ------------------------------------
            px, py, pz = p[0]
            altura, indice = consultas.find_floor(px, py, pz, BODY_RADIUS, max_drop=4.0)
            if indice >= 0:
                obs["63_64_frames_con_suelo"] += 1
                # El rango de alturas visitadas distingue «recorrió el nivel» de
                # «anduvo por un plano»: sin él, un guion que se quedara en la
                # zona llana produciría los mismos 1.191 frames con suelo sin
                # haber ejercido ni la rampa ni el voladizo.
                suelo_min = min(suelo_min, altura)
                suelo_max = max(suelo_max, altura)
            _techo, techo_i = consultas.find_ceiling(px, py, pz, BODY_RADIUS, max_rise=6.0)
            if techo_i >= 0:
                obs["64_frames_con_techo"] += 1
            # A M=1 esto son los triangulos de pared del unico cuerpo, que es la
            # misma cuenta que los pares `(cuerpo, triangulo)` del vectorizado.
            obs["64_pares_de_pared"] += len(consultas.find_walls(px, py, pz, BODY_RADIUS))

            metros_recorridos += math.dist(p[0], posicion_previa)
            posicion_previa = p[0]

            # --- cámara ---------------------------------------------------
            camara.update(p[0], yaw=t * 0.35, pitch=0.3, dt=dt, grid=mundo_estatico)

            if pintor is not None:
                pintor.set_camera(camara)
            if not all(math.isfinite(c) for c in p[0]):
                raise SystemExit(f"frame {frame}: la posición dejó de ser finita ({p})")

        def after_frame(context, stats):
            nonlocal completed
            completed += 1
            if stats.rendered:
                pintor.frames_dibujados += 1

            # --- audio ----------------------------------------------------
            # **Energía, no empujes.** Contar `push` con hueco medía ocupación
            # del anillo contra el reloj de pared, y pasaba con el decodificador
            # devolviendo silencio.
            bloque = mezclador.mezclar()
            if float(np.abs(bloque).sum()) > 0.0:
                obs["68_bloques_con_audio"] += 1
            anillo.push(bloque)

        resources.callback(dispositivo.stop)
        dispositivo.start()
        runtime.run(frames, update=update, after_frame=after_frame, fixed_dt=DT)

    obs["_frames_dibujados"] = pintor.frames_dibujados if pintor is not None else 0
    obs["67_frames_camara_acortada"] = camara.shortened_frames
    obs["_frames"] = completed
    obs["_posicion_final"] = tuple(float(c) for c in p[0])
    # **Donde acabo la plataforma, y lo dice el MOTOR.** No `casa[0] + offset`,
    # que es lo que este bucle escribio: un observable que el guion calcula no
    # puede distinguir «la plataforma esta donde el `.glb` dice» de «el guion
    # cree que esta ahi». Lo destapo un mutante -- cablear la plataforma a la
    # constante sobrevivia al criterio `U9`, porque la casa seguia moviendo
    # otros observables por la via del guion que la persigue.
    obs["_plataformas"] = tuple(mundo.source_origin(fuente) for fuente, _casa in plataformas)
    obs["_bloques_consumidos"] = dispositivo.bloques_consumidos
    obs["_underruns"] = anillo.underruns
    obs["_camara_pegada"] = camara.close_frames
    obs["_relieve_recorrido"] = (suelo_max - suelo_min) if suelo_max > suelo_min else 0.0
    obs["_metros_recorridos"] = metros_recorridos
    # **El observable del 74.** Vale cero si el nivel se construye en Python,
    # que es lo que pasaba hasta esta fase: sale de contar los triangulos del
    # `MeshAsset` que el importador devolvio, no de `build_level()`.
    obs["74_triangulos_del_nivel_del_glb"] = malla_del_nivel.triangle_count
    obs["_submallas_del_nivel"] = len(malla_del_nivel.submeshes)
    obs["_materiales_del_nivel"] = len(malla_del_nivel.materials_used)
    obs["_dentro_del_recinto"] = bool(
        -BODY_RADIUS <= p[0][0] <= EXTENT + BODY_RADIUS
        and -BODY_RADIUS <= p[0][2] <= EXTENT + BODY_RADIUS
    )

    if verbose:
        _publicar(obs)
    return obs


def _publicar(obs: dict) -> None:
    print(f"\nslice de plataformas · {obs['_frames']} frames")
    print(f"  posición final {obs['_posicion_final']} · dentro {obs['_dentro_del_recinto']}")
    print("  observables de S10 (valor / umbral):")
    ancho = max(len(k) for k in UMBRALES)
    for clave, umbral in UMBRALES.items():
        valor = obs[clave]
        marca = "OK " if valor >= umbral else "BAJO"
        print(f"    {marca} {clave:<{ancho}}  {valor!s:>10} / {umbral}")
    print(
        f"  informativos: bloques consumidos {obs['_bloques_consumidos']} · "
        f"underruns {obs['_underruns']} · cámara pegada {obs['_camara_pegada']} frames · "
        f"relieve recorrido {obs['_relieve_recorrido']:.2f} m"
    )
    print(
        f"  el nivel: {obs['_submallas_del_nivel']} submallas - "
        f"{obs['_materiales_del_nivel']} materiales - "
        f"{obs['_metros_recorridos']:.1f} m recorridos por el cuerpo"
    )
    if obs["_frames_dibujados"]:
        print(f"  ventana: {obs['_frames_dibujados']} frames dibujados")


def main() -> int:
    # `--ventana` dibuja; por omision el slice sigue corriendo headless, que es
    # lo que el CI ejecuta y lo que los siete observables de fisica necesitan:
    # con la iGPU dibujando, la contencion de bus multiplica la simulacion.
    obs = correr(_frames(), dibujar="--ventana" in sys.argv)
    faltan = [k for k, umbral in UMBRALES.items() if obs[k] < umbral]
    if faltan:
        print(f"\nS10 NO SUPERADO: {len(faltan)} observables por debajo de su umbral: {faltan}")
        return 1
    print("\nS10 superado: los seis subsistemas produjeron por encima de su suelo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
