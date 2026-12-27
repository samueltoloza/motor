"""Valle del Arco. Sin opciones ejecuta la ruta verificable sin GPU.

--ventana reproduce el recorrido. --manual permite jugar con WASD, espacio
para saltar y R para volver al inicio. P pausa o reanuda y Escape sale.
B alterna la cámara lenta. X avanza un paso durante la pausa voluntaria.
C marca la postura actual y Z vuelve a ella. En mando se usan LB y RB.
--manual --informe comprueba el regreso al juego tras cambiar de ventana.
--cadencia mide los intervalos entre dibujos terminados en el juego.
--interpolar suaviza el movimiento entre pasos en --ventana y --manual.
--resolucion ANCHOxALTO elige el tamaño inicial de la ventana.
--escala-render PORCENTAJE reduce la resolución interna sin cambiar la ventana.
--manual --mando habilita la palanca izquierda, la cruceta y los botones A, Start e Y.
"""

import argparse
import math
import time
from contextlib import ExitStack
from copy import copy, deepcopy
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from engine.camera import FollowCamera
from engine.collision import (
    BODY_HEIGHT,
    STATIC_SOURCE,
    ScalarCollider,
    ScalarDynamicWorld,
    SurfacePhysics,
    TriangleGrid,
    rigid,
)
from engine.core import FIXED_DT, GameClock
from engine.geometry import Solid
from engine.render import RenderFeature
from engine.runtime import Engine
from games.plataformas import replay, valle
from games.plataformas.valley_view import (
    HEAD_HEIGHT,
    HEAD_RADIUS,
    PROBE_MARGIN,
    CloseView,
    InterpolatedView,
)

DT = FIXED_DT
CAMARA_LENTA = 0.25
INCLINACION = 0.32
CELDA = 0.75
REGLAS = {
    valle.HIERBA: SurfacePhysics(0.38),
    valle.RESBALADIZO: SurfacePhysics(0.015, math.cos(math.radians(10))),
    valle.LODO: SurfacePhysics(0.85),
}
# z del hito, tipo de suelo, fuente. No hay avance por caducidad.
HITOS = (
    (18, valle.HIERBA, STATIC_SOURCE),
    (8, valle.NORMAL, -1),
    (1, valle.RESBALADIZO, -1),
    (-4, valle.LODO, -1),
    (-10, valle.NORMAL, -1),
    (-15, valle.NORMAL, 1),
    (-24, valle.NORMAL, -1),
)


class Partida:
    """Toda la simulación, incluido el seguimiento de cámara, en un paso fijo."""

    def __init__(self, nivel):
        self.nivel = nivel
        self.rejilla = TriangleGrid(nivel.collision, cell_size=CELDA)
        self.consultas = ScalarCollider(self.rejilla)
        (balsa,) = nivel.movers
        self.origen = balsa.origin
        self.movil = TriangleGrid(balsa.collision, cell_size=CELDA)
        self.mundo = ScalarDynamicWorld(self.rejilla)
        self.mundo.add(self.movil, balsa.source, rigid(None, self.origen))
        self.pos = (0.0, BODY_HEIGHT / 2, 21.0)
        self.vel = (0.0, 0.0, 0.0)
        self.camara = FollowCamera(distance=5.0, min_distance=None, probe_margin=PROBE_MARGIN)
        self.camara.reset(self.pos)
        self.pasos = self.hitos = 0
        self.metros = self.transporte = 0.0
        self.vida = 100
        self.apoyo = None
        self.estadisticas = {}

    def copia_practica(self):
        """Duplicar sólo el estado de juego mutable, fuera de la simulación."""
        otra = copy(self)
        otra.mundo = self.mundo.fork()
        otra.camara = deepcopy(self.camara)
        otra.estadisticas = self.estadisticas.copy()
        return otra

    @property
    def victoria(self):
        return self.hitos == len(HITOS) and self.transporte > 0.05 and self.vida > 0

    @property
    def meta_manual(self):
        # Los hitos son sondas de la prueba automática. Un salto puede
        # sobrevolarlos. En modo manual cuenta llegar al patio sobre la balsa.
        return (
            self.apoyo is not None
            and self.apoyo.source == STATIC_SOURCE
            and self.apoyo.walkable
            and abs(self.pos[0]) < 2.4
            and self.pos[2] <= -23.8
            and self.transporte > 0.05
            and self.vida > 0
        )

    @property
    def perdido(self):
        return self.pos[1] < -2 or self.vida <= 0

    def paso(self, lateral=0.0, avance=1.0, salto=False):
        self.pasos += 1
        x, y, z = self.origen
        self.mundo.set_translation(1, x + 0.95 * math.sin(self.pasos * DT * 1.8), y, z)
        vx, vy, vz = self.vel
        if self.apoyo is None or self.apoyo.walkable:
            magnitud = max(1.0, math.hypot(lateral, avance))
            rapidez = 5.0
            if self.apoyo and self.apoyo.surface_id == valle.LODO:
                rapidez = 3.0
            # Sin entrada la velocidad tangencial se pierde por rozamiento.
            aceleracion = 28.0 if self.apoyo else 8.0
            if lateral or avance:
                limite = aceleracion * DT
                vx += max(-limite, min(limite, lateral * rapidez / magnitud - vx))
                vz += max(-limite, min(limite, -avance * rapidez / magnitud - vz))
            if salto and self.apoyo:
                vy = 7.0
        posiciones, velocidades = self.mundo.step(
            [self.pos],
            [(vx, vy, vz)],
            dt=DT,
            gravity=-18.0,
            height=BODY_HEIGHT,
            friction=0.3,
            surfaces=REGLAS,
            stats=self.estadisticas,
        )
        self.metros += math.dist(self.pos, posiciones[0])
        self.pos, self.vel = posiciones[0], velocidades[0]
        self.transporte += self.estadisticas["transported"]
        anterior = self.apoyo
        (self.apoyo,) = self.mundo.support_contacts
        if self.apoyo:
            tipo = self.apoyo.surface_id
            if not anterior or (anterior.source, anterior.surface_id) != (self.apoyo.source, tipo):
                if tipo == valle.DANIO:
                    self.vida -= self.apoyo.surface_param
                if tipo == valle.IMPULSO:
                    self.vel = (self.vel[0], float(self.apoyo.surface_param), self.vel[2])
            if self.hitos < len(HITOS):
                meta, suelo, fuente = HITOS[self.hitos]
                if (
                    abs(self.pos[2] - meta) < 0.2
                    and abs(self.pos[0]) < 2.4
                    and self.apoyo.source == fuente
                    and suelo == tipo
                    and self.apoyo.walkable
                ):
                    self.hitos += 1
        self.camara.update(self.pos, yaw=0.0, pitch=INCLINACION, dt=DT, grid=self.consultas)


@dataclass(frozen=True)
class MarcaPractica:
    """La copia de referencia nunca se convierte en la partida activa."""

    __slots__ = ("_partida", "escala", "pitch_history", "yaw")
    _partida: Partida
    escala: float
    pitch_history: tuple[float, float, float]
    yaw: float

    @property
    def paso(self):
        return self._partida.pasos

    def recuperar(self):
        return self._partida.copia_practica()

    def cotejar(self, activa, observar):
        """El informe puede contrastar la reserva sin activar otra copia."""
        p = self._partida
        return (
            p is not activa
            and p.mundo is not activa.mundo
            and p.camara is not activa.camara
            and p.estadisticas is not activa.estadisticas
            and p.rejilla is activa.rejilla
            and p.movil is activa.movil
            and p.consultas is activa.consultas
            and observar(p) == observar(activa)
        )


class SesionValle:
    """Una muestra de entrada y de tiempo por dibujo, de cero a ocho pasos físicos."""

    def __init__(self, nivel, *, manual, interpolate=False, driven=False):
        self.nivel = nivel
        self.manual = manual
        self.reloj = GameClock()
        self.driven = driven
        self.recorder = None
        self.speed_change = False
        self.drop_count = 0
        self.lateral = self.forward = 0.0
        self._framing = CloseView(INCLINACION)
        self.view = InterpolatedView() if interpolate else None
        self.reiniciar()

    def reset_view_history(self):
        """Mostrar el estado físico hasta tener un nuevo par de pasos consecutivos."""
        if self.view is not None:
            self.view.clear()

    def render(self, draw):
        """Entregar al pintor la cámara y los dos orígenes del mismo instante."""
        state = self.partida
        view = self.view
        if view is not None and view.ready:
            if not self.reloj.paused and self._view_resume == self.reloj.resume_count:
                weight = self.reloj.interpolation_fraction
                view.prepare(state, weight)
                return draw(self._framing.prepare(view, weight), view.positions)
            # El anfitrión puede pausar y reanudar sin un dibujo intermedio.
            view.clear()
        return draw(self._framing.prepare(state.camara), (state.mundo.source_origin(1), state.pos))

    def reiniciar(self, *, conservar_marca=False):
        self.reset_view_history()
        self._framing.reset()
        if not conservar_marca:
            self.marca = None
        self.partida = p = Partida(self.nivel)
        # El primer dibujo puede llegar antes del primer paso, incluso en pausa.
        p.camara.update(p.pos, yaw=0.0, pitch=INCLINACION, dt=0.0, grid=p.consultas)
        self.reloj.resume()
        self._view_resume = self.reloj.resume_count
        self.reloj.scale = 1.0
        self.reloj.restore(0)
        self.salto_pendiente = False
        self.terminada = False

    def interrupt(self):
        if self.recorder is not None:
            self.recorder.interrupt()
        self.salto_pendiente = False
        self.reset_view_history()
        self.reloj.pause()
        self.idle()

    def idle(self):
        if not self.driven:
            self.reloj.advance(0.0)

    def avanzar(
        self,
        intervalo,
        lateral=0.0,
        avance=1.0,
        salto=False,
        *,
        pausa=False,
        reinicio=False,
        cambiar_velocidad=False,
        paso_unico=False,
        marcar=False,
        volver=False,
    ):
        """Entrega un flanco al primer paso y devuelve cuántos se ejecutaron."""
        if not math.isfinite(intervalo) or intervalo < 0:
            raise ValueError("el intervalo de la sesión debe ser finito y no negativo")
        if self.recorder is not None:
            self.recorder.controls(
                lateral,
                avance,
                salto,
                pausa,
                reinicio,
                cambiar_velocidad,
                paso_unico,
                marcar,
                volver,
            )
        p = self.partida
        reloj = self.reloj
        if self.terminada:
            return 0
        retorno = self.manual and volver and self.marca is not None and not pausa
        if self.manual and (reinicio or (p.perdido and not reloj.paused and not retorno)):
            self.reiniciar(conservar_marca=not reinicio)
            self.idle()
            return 0
        if pausa:
            self.reset_view_history()
            self.salto_pendiente = False
            if reloj.paused:
                reloj.resume()
            else:
                reloj.pause()
            # El intervalo anterior al cambio de estado no pertenece al nuevo.
            self.idle()
            return 0

        if retorno or (self.manual and marcar and not p.perdido):
            self.reset_view_history()
            if retorno:
                self.partida = self.marca.recuperar()
                self._framing.reset(self.marca.pitch_history, self.marca.yaw)
                reloj.restore(self.partida.pasos)
                reloj.scale = self.marca.escala
            else:
                self.marca = MarcaPractica(
                    p.copia_practica(), reloj.scale, self._framing.history, self._framing.yaw
                )
            self.salto_pendiente = False
            reloj.pause()
            self.idle()
            return 0

        self.drop_count = reloj.dropped_steps
        self.lateral = lateral
        self.forward = avance
        single = self.manual and reloj.paused and paso_unico and not p.perdido
        if single:
            self.salto_pendiente = salto
        elif self.manual and not reloj.paused:
            self.salto_pendiente |= salto
            self.speed_change = cambiar_velocidad
        if self.driven:
            if single:
                reloj.request_step()
            return 0
        pasos = reloj.step_once() if single else reloj.advance(intervalo)
        self.finish_interval()
        if self.view is not None and (reloj.paused or reloj.dropped_steps != self.drop_count):
            self.view.clear()
        for i in range(pasos):
            if self.simulate(i + 1 == pasos):
                reloj.restore(p.pasos)
                return i + 1
        return pasos

    def finish_interval(self):
        if self.speed_change:
            self.reloj.scale = CAMARA_LENTA if self.reloj.scale == 1.0 else 1.0
            self.speed_change = False

    def simulate(self, last):
        state = self.partida
        view = self.view
        if view is not None and last:
            if self.reloj.paused or self.reloj.dropped_steps != self.drop_count:
                view.clear()
                view = None
            else:
                view.save_previous(state)
        if self.manual:
            state.paso(self.lateral, self.forward, self.salto_pendiente)
            self.salto_pendiente = False
            self.terminada = state.meta_manual
        else:
            state.paso()
            self.terminada = state.victoria or state.perdido or state.pasos >= 1200
        self._framing.advance(state.camara, state.pos)
        if self.terminada or (self.manual and state.perdido):
            self.reset_view_history()
            return True
        if view is not None and last:
            self._view_resume = self.reloj.resume_count
            view.check_visibility(state)
        return False

    def update(self, context, dt):
        if self.simulate(self.reloj.remaining_steps == 1):
            context.end_batch = True
            if self.terminada:
                context.app.request_stop()


def recorrido(nivel, *, observar=None, limite=1200):
    partida = Partida(nivel)

    def update(context, dt):
        partida.paso()
        if observar is not None:
            observar(partida)
        if partida.perdido or partida.victoria:
            context.app.request_stop()

    if limite > 0:
        Engine(headless=True, game_clock=GameClock()).run(frames=limite, fixed_dt=DT, update=update)
    return partida


class ValleyScene(RenderFeature):
    """El dueño del pintor ya construyó sus piezas y las libera al cerrar la entrada."""

    def __init__(self, session, renderer):
        self.session = session
        self.renderer = renderer

    def build(self, world, destination):
        # Las capturas aisladas conservan todos los rangos para los bancos.
        self.renderer.feature.frustum_culling = True
        for part in self.renderer.moviles:
            part.frustum_culling = True

    def extract(self, frame):
        self.session.render(self.renderer.prepare_view)
        return self.renderer.extract(frame)

    def render(self, render_pass):
        self.renderer.render(render_pass)

    def close(self):
        pass


def pintor_valle(nivel, *, vsync=True, size=None, render_scale=100):
    from games.plataformas.__main__ import _Pintor
    from games.plataformas.viewport import validate_render_scale

    validate_render_scale(render_scale)

    personaje = Solid.merge(
        Solid.cylinder(0.35, 1.1, 12, material=valle.TEJA),
        Solid.sphere(HEAD_RADIUS, center=(0, HEAD_HEIGHT, 0), material=valle.CAL),
        Solid.box((0.45, 0.52, 0.18), (0, 0.12, 0.33), material=valle.TRONCO),
    )
    return _Pintor(
        nivel.visual,
        {},
        b"",
        nivel.materials,
        extras=(nivel.movers[0].visual, personaje.to_mesh_asset()),
        vsync=vsync,
        size=size,
        render_scale=render_scale,
    )


def titulo_valle(sesion, control, mando):
    """Se actualiza sólo en transiciones o pasos de inspección."""
    titulo = "Motor - Valle del Arco"
    if sesion.reloj.scale == CAMARA_LENTA:
        titulo += " | Cámara lenta 0,25x"
    if sesion.marca is not None:
        titulo += f" | Marca {sesion.marca.paso}"
        if control is not None and not control.espera:
            titulo += " (Z o RB para volver)" if mando is not None else " (Z para volver)"
    if sesion.reloj.paused:
        seguir = "P o Start" if mando is not None else "P"
        titulo += f" | Pausa ({seguir} para seguir)"
        if control is not None and not control.espera:
            if sesion.partida.perdido:
                titulo += " | R para reiniciar"
            else:
                titulo += f" | Paso {sesion.partida.pasos} (X para avanzar)"
    return titulo


def jugar(
    nivel,
    manual,
    *,
    informe=None,
    mando=None,
    cadencia=None,
    interpolate=False,
    size=None,
    render_scale=100,
    recorder=None,
):
    from engine.platform import Input, Key
    from games.plataformas.control_valle import PRIORITARIAS, ControlManual
    from games.plataformas.viewport import validate_render_scale

    validate_render_scale(render_scale)
    if cadencia is not None:
        cadencia.render_scale = render_scale
    sesion = SesionValle(nivel, manual=manual, interpolate=interpolate, driven=True)
    sesion.recorder = recorder
    control = ControlManual(sesion, mando=mando) if manual else None
    salida = "cierre"
    with ExitStack() as recursos:
        if render_scale != 100:
            pintor = pintor_valle(nivel, size=size, render_scale=render_scale)
        else:
            pintor = pintor_valle(nivel) if size is None else pintor_valle(nivel, size=size)
        recursos.callback(pintor.cerrar)
        draw = partial(pintor.frame, sondear=False)
        if informe is not None or cadencia is not None:
            adaptador = pintor.gfx.adapter
        if informe is not None:
            informe.con_mando = mando is not None
        ventana = pintor.ventana
        entrada = Input(ventana, priority_keys=PRIORITARIAS if manual else (Key.ESCAPE,))
        recursos.callback(entrada.close)
        surface = getattr(pintor, "surface", None)
        graphics = pintor.gfx if surface is not None else None
        runtime = Engine(
            game_clock=sesion.reloj,
            borrowed_display=(ventana, entrada, graphics, surface),
            scene_clear=(0.05, 0.07, 0.1, 1.0),
        )
        recursos.callback(runtime.close)
        if surface is not None:
            runtime.add_feature(ValleyScene(sesion, pintor))
        if not ventana.should_close:
            runtime.start()
        anterior = time.perf_counter()
        pausada = espera = False
        escala = 1.0
        marca_previa = previa = None

        def before_frame(context, dt):
            nonlocal salida, anterior, pausada, escala, marca_previa, espera, previa
            estado = context.input_state
            if estado.pressed(Key.ESCAPE) or estado.just_pressed(Key.ESCAPE):
                salida = "escape"
                if informe is not None:
                    informe.registrar_ventana(sesion, estado)
                context.cancel_frame = True
                return
            ahora = time.perf_counter()
            intervalo = ahora - anterior
            anterior = ahora
            pausada = sesion.reloj.paused
            escala = sesion.reloj.scale
            marca_previa = sesion.marca
            espera = control is not None and control.espera
            previa = sesion.partida
            if control is not None:
                control.avanzar(estado, intervalo, informe=informe)
            else:
                sesion.avanzar(intervalo, pausa=estado.just_pressed(Key.P))
            context.wall_dt = intervalo
            context.render_enabled = control is None or not control.oculta
            if sesion.partida is not previa:
                context.wall_dt = 0.0
                anterior = time.perf_counter()

        def after_frame(context, stats):
            nonlocal salida
            sesion.finish_interval()
            if recorder is not None:
                recorder.finish(sesion, context, stats)
            partida = sesion.partida
            pasos = stats.simulation_steps
            if (
                pausada != sesion.reloj.paused
                or escala != sesion.reloj.scale
                or marca_previa is not sesion.marca
                or (partida is not previa and sesion.reloj.paused)
                or (control is not None and espera != control.espera)
                or (sesion.reloj.paused and pasos)
            ):
                ventana.set_title(titulo_valle(sesion, control, mando))
            oculta = not context.render_enabled
            abierta = True
            if surface is not None:
                pintor.ultimo_frame = graphics.last_frame_stats if stats.rendered else None
                if stats.rendered:
                    pintor.frames_dibujados += 1
                    if cadencia is not None:
                        cadencia.record_cost(
                            stats.python_total_ms, pintor.ultimo_frame.submit_wait_ms
                        )
            elif not oculta:
                abierta = sesion.render(draw)
            if cadencia is not None:
                cadencia.registrar(sesion, pintor, pasos, escala, partida is not previa, oculta)
            if informe is not None:
                informe.comprobar_dibujo(sesion, pintor)
            if oculta:
                time.sleep(0.05)
            elif not abierta:
                context.app.request_stop()
            elif manual and partida.meta_manual:
                salida = "meta"
                print("¡Llegaste al patio del Valle del Arco!")
            elif pintor.ultimo_frame is None or sesion.reloj.paused:
                time.sleep(max(0.0, DT - (time.perf_counter() - anterior)))

        if not ventana.should_close:
            runtime.run(before_frame=before_frame, update=sesion.update, after_frame=after_frame)
        if informe is not None and ventana.should_close and salida == "cierre":
            informe.registrar_ventana(sesion, entrada.update())
    # Contrastar el cierre antes de escribir los dos informes. No queda
    # otro ciclo en el que se pueda detectar una última lectura perdida.
    if informe is not None:
        if informe.ciclos != sesion.reloj.wall_frame or informe.dibujos != pintor.frames_dibujados:
            informe.fallo = True
        if cadencia is not None and informe.pasos != cadencia.pasos:
            informe.fallo = cadencia.fallo = True
        informe.guardar(sesion, adaptador, salida)
    if cadencia is not None:
        if cadencia.dibujos != pintor.frames_dibujados:
            cadencia.fallo = True
        if not manual and sesion.terminada:
            if sesion.partida.victoria:
                salida = "victoria"
            elif sesion.partida.perdido:
                salida = "caida"
            else:
                salida = "limite"
        cadencia.guardar(sesion, adaptador, salida)
    print(
        f"Reloj del valle, {sesion.reloj.wall_frame} ciclos de ventana, "
        f"{pintor.frames_dibujados} dibujos, "
        f"{sesion.reloj.dropped_steps} pasos descartados por demora"
    )
    return sesion.partida


def parse_resolution(value):
    """Validar el tamaño de apertura antes de crear la ventana y el dispositivo."""
    width, _, height = value.lower().partition("x")
    if not (value.isascii() and width.isdecimal() and height.isdecimal()):
        raise argparse.ArgumentTypeError("se espera ANCHOxALTO, por ejemplo 1366x768")
    width, height = width.lstrip("0") or "0", height.lstrip("0") or "0"
    if (
        len(width) > 4
        or len(height) > 4
        or not (1 <= int(width) <= 8192 and 1 <= int(height) <= 8192)
    ):
        raise argparse.ArgumentTypeError("cada dimensión inicial debe estar entre 1 y 8192")
    return int(width), int(height)


def parse_render_scale(value):
    from games.plataformas.viewport import validate_render_scale

    if value.isascii() and value.isdecimal():
        digits = value.lstrip("0")
        if 1 <= len(digits) <= 3:
            try:
                return validate_render_scale(int(digits))
            except ValueError as error:
                raise argparse.ArgumentTypeError(str(error)) from error
    raise argparse.ArgumentTypeError("se espera un porcentaje entero de 25 a 100")


def main():
    parser = argparse.ArgumentParser(
        description="Valle del Arco",
        epilog="En manual, B alterna la cámara lenta y X avanza un paso en pausa. "
        "C marca la postura y Z vuelve a ella. En mando se usan LB y RB.",
    )
    parser.add_argument("--ventana", action="store_true")
    parser.add_argument("--manual", action="store_true")
    parser.add_argument(
        "--escala-render",
        dest="render_scale",
        type=parse_render_scale,
        metavar="PORCENTAJE",
        help="porcentaje de cada eje de la escena, de 25 a 100 (por defecto 100)",
    )
    parser.add_argument(
        "--resolucion",
        dest="size",
        type=parse_resolution,
        metavar="ANCHOxALTO",
        help="tamaño inicial de la ventana (por defecto 1280x720)",
    )
    parser.add_argument(
        "--mando", action="store_true", help="usar también el primer mando en modo manual"
    )
    parser.add_argument(
        "--informe", action="store_true", help="comprobar interrupciones en modo manual"
    )
    parser.add_argument(
        "--cadencia", action="store_true", help="medir los dibujos en --ventana o --manual"
    )
    parser.add_argument(
        "--interpolar",
        dest="interpolate",
        action="store_true",
        help="suavizar el dibujo con un paso de retraso",
    )
    recording = parser.add_mutually_exclusive_group()
    recording.add_argument(
        "--grabar",
        dest="record",
        type=Path,
        metavar="ARCHIVO",
        help="guardar la partida sin reemplazar otra cinta",
    )
    recording.add_argument(
        "--reproducir",
        dest="play",
        type=Path,
        metavar="ARCHIVO",
        help="repetir y verificar la simulación sin ventana",
    )
    args = parser.parse_args()
    if args.play and (args.manual or args.ventana):
        parser.error("--reproducir se ejecuta sin ventana ni entrada manual")
    if args.record and (args.record.exists() or not args.record.parent.is_dir()):
        parser.error("elige un archivo nuevo en una carpeta existente")
    if args.render_scale is not None and not (args.ventana or args.manual):
        parser.error("--escala-render requiere --ventana o --manual")
    if args.size is not None and not (args.ventana or args.manual):
        parser.error("--resolucion requiere --ventana o --manual")
    if args.interpolate and not (args.ventana or args.manual):
        parser.error("--interpolar requiere --ventana o --manual")
    cadencia = None
    if args.cadencia:
        if not (args.manual or args.ventana):
            parser.error("--cadencia requiere --ventana o --manual")
        from games.plataformas.cadencia_valle import InformeCadencia

        cadencia = InformeCadencia()
    mando = None
    if args.mando:
        if not args.manual:
            parser.error("--mando requiere --manual")
        from engine.platform import Gamepad
        from games.plataformas.mando_valle import MandoValle

        mando = MandoValle(Gamepad())
    informe = None
    if args.informe:
        if not args.manual:
            parser.error("--informe requiere --manual")
        from games.plataformas.informe_valle import InformeManual

        informe = InformeManual()
    recorder = None
    if args.record or args.play:
        level_bytes = valle.DESTINO.read_bytes()
        nivel = valle.cargar(level_bytes)
        if args.record:
            recorder = replay.ValleyRecorder(level_bytes, args.manual)
    else:
        nivel = valle.cargar()
    if args.play:
        try:
            tape, manual = replay.load_recording(args.play, level_bytes)
            session = SesionValle(nivel, manual=manual, driven=True)
            partida = replay.play(session, tape)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Repetición verificada en {len(tape)} ciclos")
    elif args.ventana or args.manual:
        partida = jugar(
            nivel,
            args.manual,
            informe=informe,
            mando=mando,
            cadencia=cadencia,
            interpolate=args.interpolate,
            size=args.size,
            render_scale=args.render_scale if args.render_scale is not None else 100,
            recorder=recorder,
        )
    elif recorder is not None:
        session = SesionValle(nivel, manual=False, driven=True)
        session.recorder = recorder
        partida = replay.run_route(session)
    else:
        partida = recorrido(nivel)
    if recorder is not None:
        try:
            recorder.tape.save(args.record)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Grabación de {len(recorder.tape)} ciclos en {args.record}")
    etiqueta = "Sondas de la ruta automática" if args.manual or (args.play and manual) else "Hitos"
    print(
        f"{etiqueta} {partida.hitos}/{len(HITOS)} en {partida.pasos} pasos, "
        f"distancia {partida.metros:.3f} m, transporte {partida.transporte:.3f} m, "
        f"vida {partida.vida}, posición final {partida.pos}"
    )
    if cadencia is not None and cadencia.fallo:
        return 1
    if informe is not None:
        return {"comprobado": 0, "incompleto": 2, "fallo": 1}[informe.resultado]
    return 0 if partida.victoria or args.manual or args.play else 1


if __name__ == "__main__":
    raise SystemExit(main())
