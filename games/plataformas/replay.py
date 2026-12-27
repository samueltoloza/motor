"""Órdenes efectivas del Valle y comparación de la simulación en cada ciclo."""

import math
import struct
from zlib import crc32

from engine.runtime import Engine, ReplayTape

_ID = struct.Struct("<8sII")
_RULES = b"VALLEY01"
_COMMAND = struct.Struct("<ddH")
_INTERRUPT = 128
_WAIT = 256
_RESUME = 512


def _identity(level_bytes, manual):
    return _ID.pack(_RULES, crc32(level_bytes), int(manual))


def load_recording(path, level_bytes):
    tape = ReplayTape.load(path)
    _, _, mode = _ID.unpack(tape.identity)
    if (
        mode not in (0, 1)
        or tape.identity != _identity(level_bytes, mode)
        or tape.command_size != _COMMAND.size
    ):
        raise ValueError("grabación incompatible con las reglas o el nivel")
    return tape, bool(mode)


def snapshot(session, steps):
    """Estado tras finish_interval, con coordenadas cuantizadas a 1e-5."""
    player = session.partida
    clock = session.reloj
    support = player.apoyo
    camera = player.camara
    contact = (
        (*support.normal, *support.point, support.distance, support.friction, support.walkable_ny)
        if support
        else (0.0,) * 9
    )
    values = (
        *player.pos,
        *player.vel,
        player.metros,
        player.transporte,
        *player.mundo.source_origin(1),
        *camera.eye,
        *camera.target,
        camera.distance,
        *camera.forward,
        *camera.up,
        *camera.focus,
        *contact,
    )
    return struct.pack(
        "<8q5i4?3d36q",
        clock.wall_frame,
        clock.sim_frame,
        clock.dropped_steps,
        steps,
        player.pasos,
        player.hitos,
        player.vida,
        session.marca.paso if session.marca else -1,
        support.source if support else -1,
        support.surface_id if support else -1,
        support.triangle if support else -1,
        support.surface_param if support else 0,
        player.mundo.support[0] if player.mundo.support else -1,
        bool(support and support.walkable),
        session.salto_pendiente,
        clock.paused,
        session.terminada,
        clock.scale,
        clock.interpolation_fraction,
        session.marca.escala if session.marca else 0,
        *(round(float(value) * 100000) for value in values),
    )


class ValleyRecorder:
    """Una orden por ciclo, incluso si se pausa antes de leer la dirección."""

    __slots__ = ("pending", "tape")

    def __init__(self, level_bytes, manual):
        self.tape = ReplayTape(_identity(level_bytes, manual), _COMMAND.size)
        self.pending = None

    def controls(self, lateral, forward, jump, pause, restart, speed, single, mark, restore):
        flags = (jump, pause, restart, speed, single, mark, restore)
        mask = sum(1 << bit for bit, active in enumerate(flags) if active)
        self.pending = _COMMAND.pack(lateral, forward, mask)

    def interrupt(self):
        self.pending = _COMMAND.pack(0, 0, _INTERRUPT)

    def wait(self, resume):
        self.pending = _COMMAND.pack(0, 0, _RESUME if resume else _WAIT)

    def finish(self, session, context, stats):
        if self.pending is None:
            raise RuntimeError("ciclo sin orden")
        self.tape.record(context.wall_dt, self.pending, snapshot(session, stats.simulation_steps))
        self.pending = None


def play(session, tape):
    def apply(context, command):
        lateral, forward, mask = _COMMAND.unpack(command)
        # La zona muerta radial produce componentes de 1,0643 en una diagonal completa.
        # La normalización del movimiento corresponde a la simulación.
        if not all(math.isfinite(value) and abs(value) <= 1.1 for value in (lateral, forward)):
            raise ValueError("dirección inválida")
        if mask == _INTERRUPT:
            session.interrupt()
        elif mask in (_WAIT, _RESUME):
            if mask == _RESUME:
                session.reloj.resume()
            session.idle()
        elif mask < _INTERRUPT:
            session.avanzar(
                context.wall_dt,
                lateral,
                forward,
                bool(mask & 1),
                pausa=bool(mask & 2),
                reinicio=bool(mask & 4),
                cambiar_velocidad=bool(mask & 8),
                paso_unico=bool(mask & 16),
                marcar=bool(mask & 32),
                volver=bool(mask & 64),
            )
        else:
            raise ValueError("orden de repetición desconocida")

    def observe(context, stats):
        session.finish_interval()
        return snapshot(session, stats.simulation_steps)

    engine = Engine(headless=True, game_clock=session.reloj)
    tape.play(engine, apply=apply, update=session.update, observe=observe)
    return session.partida


def run_route(session, limit=1200):
    """Ejercitar el mismo camino de grabación sin dispositivo gráfico."""

    def before(context, dt):
        session.avanzar(dt)

    def after(context, stats):
        session.finish_interval()
        if session.recorder is not None:
            session.recorder.finish(session, context, stats)

    engine = Engine(headless=True, game_clock=session.reloj)
    engine.run(
        frames=limit,
        fixed_dt=session.reloj.fixed_dt,
        before_frame=before,
        update=session.update,
        after_frame=after,
    )
    return session.partida
