"""Selección por identificador (L3) — subsistema 2 de la Fase 10.

Un pase PRE-ESCENA dibuja la misma geometría que la escena escribiendo un
**identificador entero por píxel** en un target `R32_UINT`, y una reducción de
compute devuelve 8 bytes con el identificador bajo el cursor. La alternativa
—traerse el buffer entero— cuesta 3,39 ms medidos contra 1,84 del camino de
compute (criterio C1).

Tres decisiones que el criterio C2 obliga a tomar y a escribir:

1. **El identificador se resuelve a entidad por la tabla que llenó la propia
   extracción**, no por una segunda query «igual». Dos queries con la misma
   firma no garantizan el mismo orden de tablas, y un desajuste ahí devuelve
   *otra* entidad — la que ocupa esa fila, que existe y es plausible.
2. **El pase escribe SIEMPRE, aunque no haya nada seleccionable.** Un pase que
   se salta y un buffer a cero se leen igual desde CPU, y ese es el sabotaje
   (iii) del criterio: `draws > 0` con el buffer vacío.
3. **El identificador 0 es «nada»**, así que el primero útil es el 1. Sin ese
   desplazamiento, la entidad de la fila 0 sería indistinguible del fondo.
"""

import numpy as np

from engine.compute import PickReduction
from engine.ecs import World
from engine.render.feature import RenderFeature
from engine.render.passes import DeclaredPass, RenderDestination, RenderStage
from engine.render.vertex import BASE_LAYOUT, InstanceLayout, bind_geometry, caster_layout
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ColorAttachment,
    CompareFunction,
    CullMode,
    DepthAttachment,
    DepthState,
    Frame,
    PipelineDesc,
    RenderPass,
    ShaderStage,
    TextureFormat,
    TextureUsage,
    TextureViewDesc,
)

#: Identificador reservado para «aquí no hay nada».
VACIO = 0

#: Frames que tarda una consulta asíncrona en madurar (subsistema 30).
#: Dos y no uno: con uno, el `read_buffer` cae en el frame inmediatamente
#: posterior al submit y la GPU puede no haber terminado, así que la lectura
#: **espera** — que es exactamente lo que este camino existe para no hacer.
LATENCIA_FRAMES = 2

#: Ranuras del anillo. Tienen que dar para `consultas por frame × latencia`:
#: con 5 por frame y 2 de latencia hacen falta 10, y 16 deja margen. Con menos,
#: las de más esperan en la cola —nunca se pierden ni se pisan— pero la latencia
#: crece sin fondo si el ritmo de entrada supera al de salida. Medido con 4
#: ranuras y una sola por frame: **121,5 frames de latencia**.
RANURAS = 16


def wgsl_ids(layout: InstanceLayout = BASE_LAYOUT) -> str:
    """El pase de identificadores, para la variante de instancia de la escena.

    El identificador tiene que salir de la geometría **dibujada**: si este pase
    ignorase la rotación, el clic acertaría donde el objeto estaba antes de
    girar. Por eso el layout llega de fuera y no de una constante.
    """
    return (
        layout.wgsl()
        + f"""
struct Camera {{
    view_proj: mat4x4f,
}}
struct Ident {{
    base: u32,
    pad0: u32,
    pad1: u32,
    pad2: u32,
}}
@group(0) @binding(0) var<uniform> cam: Camera;
@group(0) @binding(1) var<uniform> ident: Ident;

struct VSIn {{
    @location(0) pos: vec3f,
    @location(1) normal: vec3f,
    @location(2) uv: vec2f,
{layout.wgsl_fields()}
}}
struct VSOut {{
    @builtin(position) clip: vec4f,
    @location(0) @interpolate(flat) id: u32,
}}

@vertex
fn vs(in: VSIn, @builtin(instance_index) inst: u32) -> VSOut {{
    var out: VSOut;
    let world = instance_world(in.pos, in.ipos, {layout.expr_quat()}, {layout.expr_scale()});
    out.clip = cam.view_proj * vec4f(world, 1.0);
    // +1 porque el 0 significa «nada». `base` desplaza cada grupo a su tramo,
    // así que el identificador es único en toda la escena y no solo dentro del
    // draw — que es lo que `instance_index` da por sí solo.
    out.id = ident.base + inst + 1u;
    return out;
}}

@fragment
fn fs(in: VSOut) -> @location(0) u32 {{
    return in.id;
}}
"""
    )


WGSL_IDS = wgsl_ids()


class PickingFeature(RenderFeature):
    """Pase de identificadores + consulta por cursor. Etapa PRE-ESCENA."""

    stage = RenderStage.PRE_SCENE
    pass_label = "picking"

    __slots__ = (
        "_async_frame",
        "_bind_groups",
        "_cam_ub",
        "_caster",
        "_datos",
        "_depth",
        "_free_slots",
        "_gfx",
        "_id_ubs",
        "_in_flight",
        "_layout",
        "_next_ticket",
        "_pick",
        "_pick_bind",
        "_pick_out",
        "_pipeline",
        "_queued",
        "_rangos",
        "_ready",
        "_slots",
        "alto",
        "ancho",
        "draws",
        "enabled",
        "texture",
    )

    def __init__(self, gfx, caster, *, width: int, height: int) -> None:
        self._gfx = gfx
        self._caster = caster
        self.ancho = int(width)
        self.alto = int(height)
        self.enabled = True
        self.draws = 0
        self._rangos: list[tuple[int, int, object]] = []
        # Anillo del camino asíncrono (subsistema 30).
        self._slots: list[tuple[object, object, object]] = []
        self._free_slots: list[int] = []
        self._in_flight: list[tuple[int, int, int]] = []
        self._queued: list[tuple[int, int, int, int]] = []
        self._ready: list[tuple[int, int, int]] = []
        self._next_ticket = 0
        self._async_frame = 0
        self._datos = np.zeros(4, dtype=np.uint32)
        self._bind_groups: list = []
        self._id_ubs: list = []
        self._pipeline = None
        self._layout = None
        self._cam_ub = None
        self._pick = None
        self._pick_out = None
        self._pick_bind = None
        self.texture = None
        self._depth = None

    # -- construcción ------------------------------------------------------

    def own_destination(self, width: int, height: int) -> RenderDestination:
        return RenderDestination(
            color_formats=(TextureFormat.R32_UINT,),
            depth=TextureFormat.DEPTH32_FLOAT,
            width=self.ancho,
            height=self.alto,
        )

    def build(self, world: World, destination: RenderDestination) -> None:
        gfx = self._gfx
        self._crear_targets()
        self._cam_ub = gfx.create_buffer(
            size=80, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="picking-cam"
        )
        self._layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
                Binding(slot=1, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        # Igual que el pase de sombra: la variante la manda el caster, porque es
        # su geometría la que se enlaza en `draw_geometry`.
        layout = caster_layout(self._caster)
        self._pipeline = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=wgsl_ids(layout),
                vertex_layouts=layout.layouts(),
                bind_layouts=(self._layout,),
                color_formats=destination.color_formats,
                depth=DepthState(compare=CompareFunction.LESS, write=True),
                cull=CullMode.BACK,
                label="picking",
            )
        )
        # El compute que reduce la ventana a 8 bytes. Es el consumidor que la
        # Constitución §8 exige para justificar el subsistema 1.
        # Un uniforme y un bind group por grupo de malla, dimensionados con el
        # número de grupos, que es fijo desde el constructor de la malla. Antes
        # se creaban en `extract()` a partir de `drawable_groups()`, que el
        # primer frame está vacío: de ahí la ceguera del primer frame.
        for i in range(self._caster.group_count):
            ub = gfx.create_buffer(
                size=16,
                usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
                label=f"picking-id-{i}",
            )
            self._id_ubs.append(ub)
            self._bind_groups.append(
                gfx.create_bind_group(self._layout, (self._cam_ub, ub), label="picking")
            )
        self._pick = PickReduction(gfx)
        self._pick_out = gfx.create_buffer(
            size=16,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
            label="picking-out",
        )
        self._rebind_pick()

    def _crear_targets(self) -> None:
        gfx = self._gfx
        self.texture = gfx.create_texture(
            width=self.ancho,
            height=self.alto,
            format=TextureFormat.R32_UINT,
            usage=TextureUsage.RENDER_TARGET | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            label="picking-ids",
        )
        self._depth = gfx.create_texture(
            width=self.ancho,
            height=self.alto,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="picking-depth",
        )

    def _rebind_pick(self) -> None:
        self._pick_bind = self._gfx.create_bind_group(
            self._pick.layout,
            ((self.texture, TextureViewDesc()), self._pick.uniform, self._pick_out),
            label="picking-reduce",
        )
        # El anillo del camino asíncrono se reconstruye con la textura vigente,
        # igual que el bind bloqueante: al redimensionar, un bind group que
        # apunte a la textura anterior lee píxeles de una ventana que ya no
        # existe — y no lanza, devuelve identificadores de otro tamaño.
        if not self._slots:
            self._slots = [
                (
                    self._gfx.create_buffer(
                        size=16,
                        usage=BufferUsage.STORAGE | BufferUsage.COPY_SRC | BufferUsage.COPY_DST,
                        label=f"picking-async-{i}",
                    ),
                    # UN UNIFORME POR RANURA. Con el uniforme compartido de
                    # `PickReduction`, las N consultas de un frame se pisaban
                    # dentro del mismo pase y todas respondían por la última:
                    # 2 de 4 mal sobre el slice, en los dos órdenes, con un
                    # identificador vivo y plausible de otra pregunta.
                    self._pick.new_params_buffer(),
                    None,
                )
                for i in range(RANURAS)
            ]
            self._free_slots = list(range(RANURAS))
        self._slots = [
            (
                buf,
                params,
                self._gfx.create_bind_group(
                    self._pick.layout,
                    ((self.texture, TextureViewDesc()), params, buf),
                    label="picking-async",
                ),
            )
            for buf, params, _ in self._slots
        ]

    def resize(self, width: int, height: int) -> None:
        if (width, height) == (self.ancho, self.alto) or width < 1 or height < 1:
            return
        self.ancho, self.alto = int(width), int(height)
        self._crear_targets()
        self._rebind_pick()

    # -- frame -------------------------------------------------------------

    def extract(self, frame: Frame) -> int:
        """Sube la cámara. **Los identificadores base NO se calculan aquí.**

        Y esa es la corrección de un defecto crítico. El `Engine` recorre las
        features en orden de **registro** para extraer, y en orden de **etapa**
        para dibujar. Esta feature es PRE-ESCENA y se registra antes que la
        malla, así que en `extract()` los recuentos de instancias todavía son
        los del frame anterior: `grupo.instances` no lo actualiza nadie hasta
        que la malla extrae.

        Medido: en el primer frame de una escena de 8 cuerpos, el pase escribía
        **0 téxeles de 65.536** —ceguera total del picking durante un frame— y
        en el frame en que aparecen entidades nuevas, el **4,05 %** del búfer
        resolvía a *otra entidad, viva y plausible*. Sin excepción y sin
        contador que subiera.

        Los bases se escriben ahora en `render()`, que ocurre después de **todas**
        las extracciones por construcción del bucle del frame. Así el orden de
        registro deja de importar.
        """
        self._gfx.write_buffer(self._cam_ub, self._caster.camera)
        # Las consultas asíncronas se lanzan y se cosechan aquí: `extract` es el
        # único punto del contrato con un frame abierto y anterior a cualquier
        # dibujo, así que el kernel lee la textura de identificadores del frame
        # ANTERIOR — que es lo correcto y lo que hace que la latencia sea de
        # frames y no de sincronizaciones.
        self._pump_picks(frame)
        return 80

    def pass_target(self, frame: Frame) -> DeclaredPass:
        return DeclaredPass(
            label=self.pass_label,
            # Se limpia a VACÍO cada frame: sin limpiar, el sabotaje (ii) —leer
            # el buffer del frame anterior— sería invisible porque el contenido
            # viejo sigue siendo plausible.
            colors=(ColorAttachment(target=self.texture, clear_value=(0.0, 0.0, 0.0, 0.0)),),
            depth=DepthAttachment(texture=self._depth, clear_value=1.0),
        )

    def render(self, render_pass: RenderPass) -> None:
        """Escribe los bases con los recuentos VIGENTES y dibuja.

        `write_buffer` va a la cola, y la cola se vacía antes del command buffer
        del frame: aunque el pase ya esté grabándose, cada grupo lee su valor
        final. Cada grupo tiene su propio uniforme, así que no hay dos
        escrituras compitiendo por el mismo destino.

        **R-a.** Este bucle enlazaba los buffers a mano y solo los tres primeros,
        mientras el pipeline se construye con el layout del caster. Con un caster
        que declare rotación o escala eso es un `GPUValidationError` en el primer
        frame («requires vertex buffer 3 to be set»), con los buffers existiendo:
        el pase de picking no arrancaba. Ahora enlaza `bind_geometry`, la misma
        función que usa `draw_geometry`, y el orden de streams vive en un sitio.
        """
        self.draws = 0
        self._rangos = []
        if not self.enabled:
            # Apagado, el pase se abre y se limpia igual: así el coste ON/OFF
            # que el criterio pide comparar es el del DIBUJO, no el del pase.
            return
        gfx = self._gfx
        render_pass.set_pipeline(self._pipeline)
        base = 0
        for i, grupo in enumerate(self._caster.drawable_groups()):
            self._datos[0] = base
            gfx.write_buffer(self._id_ubs[i], self._datos)
            render_pass.set_bind_group(0, self._bind_groups[i])
            bind_geometry(render_pass, grupo)
            render_pass.draw_indexed(grupo.index_count, instances=grupo.instances)
            self._rangos.append((base, grupo.instances, grupo))
            base += grupo.instances
            self.draws += 1

    # -- consulta ----------------------------------------------------------

    def pick_id(self, x: int, y: int, *, radio: int = 1) -> tuple[int, int]:
        """Identificador bajo `(x, y)` y téxeles no vacíos de la ventana.

        **Bloqueante**: abre su propio frame, lanza el kernel y lee 8 bytes.
        Es la latencia aceptada y se declara: un clic ocurre por definición
        dentro del frame loop, y el camino asíncrono con anillo queda como deuda
        del subsistema (el panel lo pidió como enmienda E4 y aquí se entrega la
        mitad: región y compute sí, asincronía no).
        """
        # Fuera de la textura es VACÍO, no «lo que haya en el borde». El kernel
        # acota con `min(params.x, dims.x-1u)`, así que sin esta guarda un clic
        # en x=256, x=756 o x=1.000.000 sobre una textura de 256 devolvía **los
        # tres exactamente el mismo objeto**: el del borde. La API no podía
        # distinguir «fuera de la ventana» de «sobre ese objeto», y los dos
        # caminos que compara el criterio C2 discrepaban justo ahí —`read_ids()`
        # lanza `IndexError` en el mismo punto— (hallazgo 16 de la revisión).
        if not (0 <= x < self.ancho and 0 <= y < self.alto):
            return VACIO, 0
        self._pick.apuntar(x, y, radio=radio)
        frame = self._gfx.begin_frame()
        if frame is None:
            return VACIO, 0
        cp = frame.compute_pass(label="picking-reduce")
        self._pick.dispatch(cp, self._pick_bind)
        cp.end()
        frame.finish()
        return self._pick.leer(self._pick_out)

    # -- camino asíncrono (subsistema 30 de la Fase 11) --------------------

    def request_pick(self, x: int, y: int, *, radio: int = 1) -> int:
        """Encola una consulta. Devuelve un ticket; **no bloquea ni lee nada**.

        El camino bloqueante (`pick_id`) abre su propio frame y lee 8 bytes con
        `read_buffer`, que sincroniza con la GPU. El coste no es la
        transferencia: es la espera. El slice de la Fase 10 lo midió encadenando
        consultas en un frame — **18 de 296 bloques de audio perdidos, 6,1 %**,
        contra 6 de 379 (1,6 %) con una sola.

        Aquí la consulta se **apunta** y el kernel se lanza en el pase de
        compute del frame normal; el resultado se recoge `LATENCIA_FRAMES`
        frames después con `poll_picks()`. La CPU no espera a nadie.

        El ticket permite casar respuesta con pregunta: con varias consultas en
        vuelo, devolver solo el identificador obligaría al juego a suponer el
        orden, y el orden de llegada **no** es el de emisión cuando una consulta
        cae en un frame que se abandona.
        """
        if not (0 <= x < self.ancho and 0 <= y < self.alto):
            # Fuera de la ventana es VACÍO, igual que en el camino bloqueante, y
            # se resuelve YA: encolarlo gastaría una ranura del anillo para
            # devolver lo que ya se sabe.
            self._next_ticket += 1
            self._ready.append((self._next_ticket, VACIO, 0))
            return self._next_ticket
        self._next_ticket += 1
        self._queued.append((self._next_ticket, int(x), int(y), int(radio)))
        return self._next_ticket

    def poll_picks(self) -> list[tuple[int, int, int]]:
        """Las consultas resueltas: `(ticket, identificador, no_vacíos)`.

        Se llama una vez por frame. Devuelve **lo que hay**, que puede ser nada
        —la latencia es real— y nunca bloquea.
        """
        listos = self._ready
        self._ready = []
        return listos

    @property
    def picks_in_flight(self) -> int:
        """Consultas pedidas y no resueltas. Es el instrumento de la latencia:
        sin él, «no bloquea» y «no hace nada» son indistinguibles."""
        return len(self._queued) + len(self._in_flight)

    def _pump_picks(self, frame) -> None:
        """Lanza las consultas pendientes y cosecha las maduras. Desde `extract`.

        El orden importa: **primero se cosecha y luego se lanza**. Al revés, una
        consulta lanzada en este frame se leería en este mismo frame —antes del
        submit— y `read_buffer` devolvería el resultado de la anterior, que es
        plausible y de otra pregunta.
        """
        self._async_frame += 1
        now = self._async_frame
        # PRIMERO cosechar. Al revés, una consulta lanzada en este frame se
        # leería antes del submit y `read_buffer` devolvería el resultado de la
        # anterior: plausible y de otra pregunta.
        still_flying = []
        for ticket, born, slot in self._in_flight:
            if now - born >= LATENCIA_FRAMES:
                buf, _params, _bind = self._slots[slot]
                ident, no_vacios = self._pick.leer(buf)
                self._ready.append((ticket, ident, no_vacios))
                self._free_slots.append(slot)
            else:
                still_flying.append((ticket, born, slot))
        self._in_flight = still_flying
        # TODAS las que quepan, en UN solo pase. Cada consulta tiene su propia
        # ranura —buffer y bind group— así que varios dispatches en el mismo
        # pase escriben en destinos distintos y no se pisan.
        #
        # La primera versión lanzaba UNA por frame, y eso no era una decisión
        # conservadora: era una cola sin fondo. Con cinco consultas por frame y
        # un lanzamiento por frame, la latencia medida fue de **121,5 frames** y
        # subiendo — dos segundos para responder a un clic. Lo dijo el banco S26,
        # no la lectura.
        if not self._queued or not self._free_slots:
            return
        cp = frame.compute_pass(label="picking-async")
        while self._queued and self._free_slots:
            ticket, x, y, radio = self._queued.pop(0)
            slot = self._free_slots.pop()
            _buf, params, bind = self._slots[slot]
            # Cada consulta escribe en el uniforme DE SU RANURA. Reescribir uno
            # compartido no funciona y está medido: las escrituras de cola se
            # aplican antes del command buffer, así que los N dispatch leerían
            # el último punto y todos responderían por la última pregunta.
            self._pick.apuntar(x, y, radio=radio, target=params)
            self._pick.dispatch(cp, bind)
            self._in_flight.append((ticket, now, slot))
        cp.end()

    def resolve(self, ident: int):
        """Identificador → entidad. `None` si es VACÍO o no cae en ningún tramo.

        La traducción usa la tabla que llenó **la propia extracción**, que es lo
        que garantiza que la fila i del stream y la entidad i son la misma.
        """
        if ident == VACIO:
            return None
        for base, n, grupo in self._rangos:
            indice = ident - 1 - base
            if 0 <= indice < n:
                if grupo.entidades is None:
                    raise RuntimeError(
                        "el pase de escena no anota entidades: construye "
                        "InstancedMeshFeature con pick_entities=True"
                    )
                return int(grupo.entidades[indice])
        return None

    def pick(self, x: int, y: int, *, radio: int = 1):
        """Lo que usa el juego: la entidad bajo el cursor, o `None`."""
        ident, _ = self.pick_id(x, y, radio=radio)
        return self.resolve(ident)

    def read_ids(self) -> np.ndarray:
        """El buffer completo, `(alto, ancho)` uint32. **Solo para criterios.**"""
        crudo = self._gfx.read_texture(self.texture)
        return np.frombuffer(crudo, dtype=np.uint32).reshape(self.alto, self.ancho)


__all__ = ["VACIO", "WGSL_IDS", "PickingFeature"]
