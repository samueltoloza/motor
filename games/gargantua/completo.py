"""El slice completo de Gargantua: los once subsistemas de la Fase 10 juntos.

La Constitución §8 dice que un subsistema nuevo lo pide el slice. Esto es el
slice pidiéndolos **todos a la vez**, que es la única forma de que las costuras
entre ellos se vean: cada uno pasó su criterio por separado, y un criterio
aislado no dice nada sobre qué pasa cuando el pase de sombras, el de
identificadores y el del raymarcher comparten frame con un target HDR.

| Subsistema | Cómo lo pide esta escena |
|---|---|
| 0 pases y destino | tres pases PRE-ESCENA, escena en HDR y POST sobre el backbuffer |
| 1 compute | la reducción del picking, que resuelve el clic sin traerse el buffer |
| 2 picking | señalar un cuerpo con el ratón |
| 3 UI | los botones del HUD, resueltos en CPU con z declarado |
| 4 audio | un tono panoramizado según el azimut del cuerpo seleccionado |
| 5 guardado | guardar y cargar las órbitas, con checksum |
| 6 sombras | los cuerpos proyectan sombra sobre sus vecinos |
| 7 PBR | seis acabados distintos —del hierro pulido al polvo— en un solo draw |
| 8 post/HDR | el tone mapping, **una sola vez**, al final |
| 9 raymarcher | el agujero negro, de fondo |
| 10 iluminación | la direccional del disco y una de punto en el agujero |

Este fichero es **escena y composición**: sigue sin tener una línea de WGSL, de
creación de pipeline ni de apertura de pase, que es lo que mide el criterio C9.
"""

import threading

import numpy as np

from engine.assets import COOKED_RGBA8, TextureAsset, generate_mips
from engine.audio import AudioRing, Mixer, NullDevice, Voice, tono
from engine.ecs import World, component, f32, tag, u32
from engine.light import Light, LightKind
from engine.picking import PickingFeature
from engine.render import (
    InstancedMeshFeature,
    MaterialTable,
    MeshGroup,
    PbrParams,
    RenderStage,
    ShadowMap,
    ShadowMapFeature,
    TextOverlayFeature,
    TonemapFeature,
    cube_mesh,
    light_view_proj,
    look_at,
    perspective,
)
from engine.render.raymarch import WGSL_FS, RaymarchBlit, RaymarchFeature, SchwarzschildUniform
from engine.rhi import TextureFormat
from engine.serial import checksum, load, save
from engine.ui import Ui, Widget
from engine.ui import draw as dibujar_ui


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Orbita:
    #: radio, velocidad angular, fase, altura
    datos: tuple[f32, 4]


@component
class Mat:
    slot: u32


@tag
class Asteroide: ...


@tag
class Luna: ...


#: Dirección en la que **viaja** la luz del disco hacia los cuerpos.
LUZ = (-0.35, -0.85, -0.40)

#: Un color por material. Es también el referente visual contra el que el
#: picking se puede contrastar sin preguntarle al propio picking.
PALETA = (
    (220, 90, 60),
    (90, 200, 220),
    (230, 210, 120),
    (150, 230, 140),
    (200, 140, 230),
    (240, 240, 240),
)


#: Acabado de cada material, **uno por color de la paleta**. Es lo que la deuda
#: #2 de la fase impedía: hasta ahora la metalicidad y la rugosidad eran de
#: escena, así que los seis materiales tenían que ser el mismo metal. Van del
#: metal pulido al polvo mate, y los seis se dibujan en **un solo draw**.
ACABADOS = (
    PbrParams(metallic=1.0, roughness=0.15),  # hierro pulido
    PbrParams(metallic=1.0, roughness=0.45),  # metal batido
    PbrParams(metallic=0.8, roughness=0.30),  # dorado
    PbrParams(metallic=0.0, roughness=0.85),  # roca
    PbrParams(metallic=0.2, roughness=0.60),  # mineral
    PbrParams(metallic=0.0, roughness=1.00),  # polvo
)


def _material_plano(color):
    rgba = np.zeros((8, 8, 4), dtype=np.uint8)
    rgba[:, :, :3] = color
    rgba[:, :, 3] = 255
    niveles = generate_mips(rgba)
    return TextureAsset(
        width=8,
        height=8,
        format=COOKED_RGBA8,
        levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
    )


def orbitar(world: World, dt: float) -> None:
    """Los cuerpos giran alrededor del agujero. Vectorizado y determinista.

    Determinista **a propósito**: es lo que hace comparable el subcriterio
    conductual del guardado —cargar y simular N frames tiene que dar el mismo
    checksum que simular N frames—. Una regla con estado de módulo lo rompería,
    que es exactamente lo que el panel reprodujo con el slice de la colonia.
    """
    for vistas in world.query(Pos, Orbita, write=(Pos, Orbita)):
        pos, orbita = vistas
        d = orbita.datos
        d[:, 2] += d[:, 1] * np.float32(dt)
        pos.xyz[:, 0] = d[:, 0] * np.cos(d[:, 2])
        pos.xyz[:, 1] = d[:, 3]
        pos.xyz[:, 2] = d[:, 0] * np.sin(d[:, 2])


class _ProductorAudio:
    """Un único escritor del anillo. La voz lee el azimut una vez por bloque.

    El dibujo puede tardar más que la reserva completa de audio. El productor
    despierta a medio plazo y repone sólo los huecos que observó. El mezclador
    y su vista de salida pertenecen a este hilo mientras esté activo.
    """

    def __init__(self, anillo, mezclador, plazo):
        self.anillo = anillo
        self.mezclador = mezclador
        self.intervalo = plazo / 2
        self.parar = threading.Event()
        self.hilo = None
        self.error = None

    def rellenar(self):
        for _ in range(self.anillo.profundidad - self.anillo.pendientes):
            if not self.anillo.push(self.mezclador.mezclar()):
                raise RuntimeError("otro productor escribió en el anillo de audio")

    def producir(self):
        try:
            while not self.parar.wait(self.intervalo):
                self.rellenar()
        except Exception as error:
            self.error = error

    def comprobar(self):
        if self.error is not None:
            raise RuntimeError("falló la mezcla de audio") from self.error

    def arrancar(self):
        if self.hilo is not None:
            raise RuntimeError("el productor de audio ya está activo")
        self.error = None
        self.parar.clear()
        self.rellenar()
        hilo = threading.Thread(target=self.producir, name="audio-mezcla", daemon=True)
        hilo.start()
        self.hilo = hilo

    def cerrar(self):
        if self.hilo is not None:
            self.parar.set()
            self.hilo.join()
            self.hilo = None
            self.comprobar()


class Slice:
    """La escena completa. Compone; no dibuja y no calcula física de render."""

    __slots__ = (
        "anillo",
        "audio",
        "blit",
        "cuerpos",
        "hud",
        "malla",
        "mezclador",
        "particulas",
        "picking",
        "productor",
        "raymarch",
        "seleccion",
        "skin",
        "sombra",
        "tiempo",
        "tonemap",
        "ui",
        "uniforme",
        "voz",
    )

    def __init__(
        self,
        engine,
        *,
        ancho: int,
        alto: int,
        fraccion: float = 0.6,
        particulas: int = 0,
        skinning: bool = False,
    ) -> None:
        """`particulas` y `skinning` son las dos cargas de GPU de la Fase 11.

        Nacen APAGADAS. El slice de la Fase 10 tiene imágenes de referencia y
        criterios medidos contra ese fotograma; encenderlas por omisión los
        invalidaría todos de una vez. Las enciende el banco de C16, que es quien
        quiere medirlas, y el juego con `--particulas N`.
        """
        gfx = engine.gfx
        self.tiempo = 0.0
        self.seleccion: int | None = None
        self.cuerpos: list[int] = []

        # --- 9 y 0: el raymarcher, pase PRE-ESCENA propio, en HDR -----------
        # HDR y no sRGB8: su salida es radiancia lineal y el tone mapping va
        # UNA vez, al final. Escribirla en 8 bits y volver a mapearla sería la
        # doble curva que el criterio C8 castiga.
        self.uniforme = SchwarzschildUniform(exposicion=1.0)
        self.raymarch = RaymarchFeature(
            gfx,
            fragment_wgsl=WGSL_FS,
            uniform=self.uniforme.datos,
            width=ancho,
            height=alto,
            fraction=fraccion,
            format=TextureFormat.RGBA16_FLOAT,
            label="gargantua",
        )
        self.blit = RaymarchBlit(gfx, self.raymarch)

        # --- 10 y 7: luces y materiales -------------------------------------
        materiales = MaterialTable(gfx)
        for slot, (color, acabado) in enumerate(zip(PALETA, ACABADOS, strict=True)):
            materiales.add(_material_plano(color))
            materiales.set_pbr(slot, acabado)
        self.malla = InstancedMeshFeature(
            gfx,
            [MeshGroup(mesh=cube_mesh(), tag=Asteroide), MeshGroup(mesh=cube_mesh(), tag=Luna)],
            Pos,
            material_component=Mat,
            materials=materiales,
            pick_entities=True,
        )
        self.malla.lights.clear()
        self.malla.lights.ambient = (0.05, 0.05, 0.07)
        self.malla.lights.add(
            Light(
                kind=LightKind.DIRECTIONAL,
                direction=LUZ,
                color=(1.0, 0.94, 0.85),
                intensity=3.0,
            )
        )
        # Una luz de punto en el propio agujero. Es la que hace visible la ley
        # del inverso del cuadrado con los cuerpos orbitando a distintos radios:
        # sin ella, el criterio C10 sería cierto y no se vería en ningún sitio.
        self.malla.lights.add(
            Light(
                kind=LightKind.POINT,
                position=(0.0, 0.0, 0.0),
                color=(1.0, 0.6, 0.3),
                intensity=120.0,
            )
        )

        # --- 6: sombras ------------------------------------------------------
        mapa = ShadowMap(gfx, size=1024)
        mapa.view_proj = light_view_proj(LUZ, extent=14.0, depth=80.0)
        self.malla.shadow = mapa
        self.sombra = ShadowMapFeature(gfx, self.malla, mapa)

        # --- 2 y 1: picking con su reducción de compute ----------------------
        self.picking = PickingFeature(gfx, self.malla, width=ancho, height=alto)

        # --- 8: el tone mapping, y solo aquí ---------------------------------
        self.tonemap = TonemapFeature(gfx, engine.scene_target, exposure=0.9, white=6.0)

        # --- 3: la interfaz --------------------------------------------------
        self.hud = TextOverlayFeature(gfx, ancho=ancho, alto=alto, px_em=18)
        # POST y no ESCENA: el HUD va **después** de la curva, no a través de
        # ella. Un texto tonemapeado cambia de color con la exposición.
        self.hud.stage = RenderStage.POST
        self.ui = Ui(
            [
                Widget(x=12, y=12, ancho=120, alto=34, comando="pausa", etiqueta="PAUSA"),
                Widget(x=140, y=12, ancho=150, alto=34, comando="sombras", etiqueta="SOMBRAS"),
                Widget(x=298, y=12, ancho=120, alto=34, comando="pbr", etiqueta="PBR"),
                Widget(x=426, y=12, ancho=140, alto=34, comando="guardar", etiqueta="GUARDAR"),
            ]
        )

        # --- 4: audio --------------------------------------------------------
        self.anillo = AudioRing()
        self.mezclador = Mixer()
        self.voz = self.mezclador.add(Voice(tono(220.0, 2048), azimut=0.0, ganancia=0.25))
        self.audio = NullDevice(self.anillo)
        self.productor = _ProductorAudio(self.anillo, self.mezclador, self.audio.plazo_s)

        # El orden de REGISTRO ya no decide la etapa —eso lo hace el subsistema
        # 0—, pero sí el orden **dentro** de ella: el blit pinta el fondo y las
        # mallas van encima.
        # --- Fase 11: las dos cargas nuevas de GPU (subsistemas 23b y 24) ---
        self.particulas = None
        self.skin = None
        if particulas > 0:
            from engine.render import ParticleFeature

            self.particulas = ParticleFeature(
                gfx,
                capacity=particulas,
                emission_per_second=particulas / 2.0,
                initial_life=2.0,
                origin=(0.0, 0.0, 0.0),
                size=0.08,
            )
        if skinning:
            self.skin = _armar_skinning(gfx)

        # El orden de REGISTRO ya no decide la etapa —eso lo hace el subsistema
        # 0—, pero sí el orden **dentro** de ella: el blit pinta el fondo y las
        # mallas van encima.
        registrables = [
            self.picking,
            self.sombra,
            self.raymarch,
            self.blit,
            self.malla,
        ]
        if self.skin is not None:
            registrables.append(self.skin)
        # Las partículas van DESPUÉS de la malla y ANTES del tonemap: son
        # aditivas y sin escritura de profundidad, así que se suman sobre la
        # escena ya resuelta y el tone mapping las trata como parte de la
        # radiancia — que es lo que son.
        if self.particulas is not None:
            registrables.append(self.particulas)
        registrables += [self.tonemap, self.hud]
        for feature in registrables:
            engine.add_feature(feature)

    # -- mundo ---------------------------------------------------------------

    def poblar(self, world: World, *, n: int = 12) -> None:
        rng = np.random.default_rng(11)
        for i in range(n):
            radio = 6.0 + 1.6 * (i % 5)
            velocidad = 0.55 / float(np.sqrt(radio))  # kepleriano de juguete
            fase = float(rng.uniform(0.0, 2.0 * np.pi))
            altura = float(rng.uniform(-2.0, 2.0))
            etiqueta = Luna() if i % 4 == 0 else Asteroide()
            self.cuerpos.append(
                int(
                    world.spawn(
                        Pos(xyz=(radio, altura, 0.0)),
                        Orbita(datos=(radio, velocidad, fase, altura)),
                        Mat(slot=i % len(PALETA)),
                        etiqueta,
                    )
                )
            )

    # -- frame ---------------------------------------------------------------

    def avanzar(self, engine, dt: float) -> None:
        """Todo lo que ocurre **antes** del `step`: simulación, cámara, HUD, audio.

        Los uniformes se suben en `extract()`, así que colocar la cámara después
        del `step` dibujaría el frame con la del anterior.
        """
        self.tiempo += dt
        orbitar(engine.world, dt)
        self.uniforme.avanzar(dt)
        objetivo = self.raymarch.target
        self.uniforme.actualizar(objetivo.width / max(objetivo.height, 1), distancia=34.0)

        ojo = np.array(
            [26.0 * np.cos(self.tiempo * 0.08), 9.0, 26.0 * np.sin(self.tiempo * 0.08)],
            dtype=np.float32,
        )
        vista = look_at(ojo, np.zeros(3, np.float32), np.array([0, 1, 0], np.float32))
        aspecto = self.raymarch.width / max(self.raymarch.height, 1)
        vp = vista @ perspective(0.9, aspecto, 0.1, 400.0)
        self.malla.set_camera(vp, eye=ojo)
        if self.particulas is not None:
            self.particulas.dt = dt
            # Los ejes de billboard salen de la matriz de VISTA, no de la
            # completa: la de proyección mete el escorzo, y un quad orientado
            # con escorzo se estira al alejarse de la cámara.
            self.particulas.set_camera(vp, ojo, vista[:3, 0], vista[:3, 1])

        self.paso_audio(engine, ojo)
        self.paso_hud()

    def paso_audio(self, engine, ojo) -> None:
        """El azimut de la voz sigue al cuerpo seleccionado.

        Se calcula contra la base de la cámara y **se queda en el arco frontal**:
        con dos canales no hay más que un grado de libertad, y prometer el
        círculo completo sería prometer lo que el bus no transporta (ADR-0007).
        """
        azimut = 0.0
        if self.seleccion is not None:
            position = self.posicion_de(engine.world, self.seleccion)
            if position is not None:
                frente = -ojo / max(float(np.linalg.norm(ojo)), 1e-6)
                right = np.cross(np.array([0.0, 1.0, 0.0], dtype=np.float32), frente)
                right /= max(float(np.linalg.norm(right)), 1e-6)
                relativo = position - ojo
                relativo /= max(float(np.linalg.norm(relativo)), 1e-6)
                azimut = float(
                    np.degrees(np.arcsin(np.clip(float(np.dot(relativo, right)), -1.0, 1.0)))
                )
        self.productor.comprobar()
        self.voz.azimut = azimut

    @staticmethod
    def posicion_de(world: World, entidad: int):
        for vistas in world.query(Pos, entities=True):
            entidades, pos = vistas
            fila = np.nonzero(entidades == entidad)[0]
            if len(fila):
                return np.array(pos.xyz[int(fila[0])], dtype=np.float32)
        return None

    def paso_hud(self) -> None:
        self.hud.limpiar()
        dibujar_ui(self.ui, self.hud)
        seleccion = "NINGUNA" if self.seleccion is None else str(self.seleccion)
        lineas = (
            f"CUERPOS {len(self.cuerpos)}  LUCES {self.malla.lights.count}",
            f"SELECCION {seleccion}  AZIMUT {self.voz.azimut:+.1f}",
            f"UNDERRUNS {self.audio.underruns}  BLOQUES {self.mezclador.bloques_mezclados}",
            f"SOMBRA {'ON' if self.malla.shadow.enabled else 'OFF'}  "
            f"PBR {'ON' if self.malla.pbr is not None else 'OFF'}",
        )
        for i, linea in enumerate(lineas):
            self.hud.label(12.0, 90.0 + i * 26.0, linea)

    # -- interacción ---------------------------------------------------------

    def clic(self, engine, x: float, y: float) -> str:
        """Un clic: primero la interfaz y, solo si no la toca, el mundo.

        Ese orden es la enmienda E2 del panel hecha código: los widgets se
        resuelven en CPU contra su propia lista, y el picking sirve para señalar
        el MUNDO. Si el clic cae en un botón, el mundo no se entera.
        """
        comando = self.ui.click(x, y, self.despacho(engine))
        if comando:
            return comando
        self.seleccion = self.picking.pick(int(x), int(y))
        return "seleccion"

    def despacho(self, engine) -> dict:
        def alternar_sombras() -> None:
            self.malla.shadow.enabled = not self.malla.shadow.enabled

        def alternar_pbr() -> None:
            # Los parámetros de escena siguen existiendo como **respaldo** de
            # los materiales que no declaran el suyo; aquí los declaran los seis
            # (ver `ACABADOS`), así que esto enciende y apaga el camino PBR.
            encendido = self.malla.pbr is not None
            self.malla.set_pbr(None if encendido else PbrParams(metallic=0.9, roughness=0.35))

        return {
            "pausa": lambda: None,
            "sombras": alternar_sombras,
            "pbr": alternar_pbr,
            "guardar": lambda: self.guardar(engine.world, "partida.mw"),
        }

    # -- 5: guardado ---------------------------------------------------------

    @staticmethod
    def guardar(world: World, path) -> str:
        save(world, path)
        return checksum(world)

    @staticmethod
    def cargar(world: World, path) -> str:
        load(world, path)
        return checksum(world)

    def arrancar_audio(self) -> None:
        """Ceba el anillo y abre el flujo. **Después de `engine.start()`.**

        Arrancarlo antes cuenta como *underruns* todo el arranque del motor
        —compilar pipelines, generar la tabla BRDF (36,2 ms medidos)— con el
        productor todavía sin existir. Medido: el slice publicaba un 7,77 % de
        bloques perdidos que **eran el arranque**, no el frame loop.
        """
        self.productor.arrancar()
        try:
            self.audio.start()
        except BaseException:
            self.cerrar()
            raise

    def cerrar(self) -> None:
        try:
            self.audio.stop()
        finally:
            self.productor.cerrar()


def _armar_skinning(gfx):
    """Un esqueleto sintético de tres niveles, montado como feature.

    Se construye **aquí y a mano** en vez de importarlo de un `.glb`: el slice
    no tiene todavía un personaje entre sus assets, y traérselo del banco de
    tests haría que el juego dependiera de `tests/` — que es exactamente la
    frontera que `test_slice` audita.

    Es deuda declarada, y acotada: lo que C16 necesita medir es **la carga de
    GPU del skinning**, que no depende de qué malla se deforme. Lo que falta es
    un personaje de verdad en la escena, y eso es contenido, no motor.
    """
    import numpy as np

    from engine.assets import SkeletonAsset, SkinnedMesh, global_poses, skin_matrices
    from engine.render import VERTEX_FLOATS, SkinningCompute, SkinningFeature

    n = 3
    skel = SkeletonAsset(
        names=("raiz", "medio", "punta"),
        parents=np.array([-1, 0, 1], dtype=np.int32),
        rest_t=np.array([[0, 0, 0], [1, 0, 0], [1, 0, 0]], dtype=np.float32),
        rest_r=np.tile(np.array([0, 0, 0, 1], dtype=np.float32), (n, 1)),
        rest_s=np.ones((n, 3), dtype=np.float32),
        joints=np.arange(n, dtype=np.int32),
        inverse_bind=np.tile(np.eye(4, dtype=np.float32), (n, 1, 1)),
    )
    v = 64
    bind = np.zeros((v, VERTEX_FLOATS), dtype=np.float32)
    bind[:, 0] = np.linspace(0.0, 2.0, v, dtype=np.float32)
    bind[:, 5] = 1.0
    skin = SkinnedMesh(
        joints=np.tile(np.arange(4, dtype=np.uint16) % n, (v, 1)),
        weights=np.tile(np.array([0.6, 0.4, 0.0, 0.0], dtype=np.float32), (v, 1)),
    )
    compute = SkinningCompute(gfx, bind, skin, skel.n_joints)
    return SkinningFeature(compute, skin_matrices(skel, global_poses(skel)))


def armar_slice(engine, *, ancho: int, alto: int, **kwargs) -> Slice:
    """Compone el slice. El audio se arranca aparte, tras `engine.start()`."""
    return Slice(engine, ancho=ancho, alto=alto, **kwargs)


__all__ = [
    "LUZ",
    "PALETA",
    "Asteroide",
    "Luna",
    "Mat",
    "Orbita",
    "Pos",
    "Slice",
    "armar_slice",
    "orbitar",
]
