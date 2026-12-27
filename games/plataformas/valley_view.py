"""Postura visual del valle. Solo el pintor consume la interpolación."""

import math

import numpy as np

from engine.collision import SegmentSweep
from games.plataformas.viewport import HALF_WIDTH as BASE_HALF_WIDTH

HEAD_HEIGHT = 0.56
HEAD_RADIUS = 0.34
PROBE_MARGIN = 1.0
READY_PITCH = math.radians(30.0)
FRAME_LIMIT = math.radians(29.75)
HEAD_OFFSET = math.radians(15.0)
HEAD_LIMIT = math.radians(26.0)
HEAD_EDGE = math.radians(29.0)
CLOSE_PITCH = math.radians(62.0)
PITCH_STEP = math.radians(4.0)
THREE_STEP_LIMIT = math.radians(29.5)
SIDE_RADIUS = HEAD_RADIUS + 0.02
HALF_WIDTH = math.atan(BASE_HALF_WIDTH)
SIDE_SIN = math.sin(HALF_WIDTH)
SIDE_COS = math.cos(HALF_WIDTH)
YAW_LIMIT = math.radians(20.0)


def _side_yaw(x, y, z):
    """Giro mínimo hacia el personaje cuando la cabeza rebasa un lado."""
    # Límite lateral de la esfera al centrarla verticalmente. Se reservan
    # dos centímetros porque la vista no siempre alcanza esa inclinación.
    tangent = math.sqrt(max(0.0, x * x + y * y + z * z - SIDE_RADIUS * SIDE_RADIUS))
    limit = SIDE_SIN * tangent - SIDE_COS * SIDE_RADIUS
    if abs(x) <= limit or x == 0.0:
        return 0.0
    angle = math.atan2(abs(x), z) - math.asin(max(0.0, limit) / math.hypot(x, z))
    return math.copysign(min(YAW_LIMIT, angle), x)


class CloseView:
    """Orientación visual por paso de juego. El pintor solo lee su historial."""

    __slots__ = (
        "_normal",
        "_older",
        "_previous",
        "_previous_yaw",
        "eye",
        "forward",
        "pitch",
        "up",
        "yaw",
    )

    def __init__(self, pitch):
        self._normal = pitch
        self.forward = [0.0, 0.0, -1.0]
        self.reset()

    def reset(self, history=None, yaw=0.0):
        self._previous_yaw = self.yaw = yaw
        if history is None:
            self._older = self._previous = self.pitch = self._normal
        else:
            self._older, self._previous, self.pitch = history

    @property
    def history(self):
        """Copiar las tres inclinaciones por valor solo al guardar una marca."""
        return self._older, self._previous, self.pitch

    def advance(self, camera, player):
        hit = camera.obstacle_distance
        self._previous_yaw = self.yaw
        self.yaw = 0.0
        if not math.isfinite(hit):
            if self.pitch == self._normal and self._older == self._previous == self._normal:
                return
            pitch = max(self._normal, self.pitch - PITCH_STEP)
        else:
            # El brazo apunta hacia -Z. Al saltar junto a una pared puede
            # faltar espacio lateral incluso con la altura bien encuadrada.
            x, y, z = map(float, camera.eye)
            x = player[0] - x
            y -= player[1] + HEAD_HEIGHT
            z -= player[2]
            self.yaw = _side_yaw(x, y, z)
            if self.yaw:
                z = z * math.cos(self.yaw) + x * math.sin(self.yaw)
            head = math.atan2(y, z)
            # Reservar espacio para la esfera entera, también al recuperar
            # la vista. Con el ojo dentro de la esfera solo cabe centrarla.
            radius = math.asin(HEAD_RADIUS / max(HEAD_RADIUS, math.hypot(y, z)))
            span = max(0.0, min(HEAD_LIMIT, FRAME_LIMIT - radius))
            # Preparación progresiva en la mitad exterior del margen.
            gap = max(0.0, hit - camera.nominal_distance)
            weight = max(0.0, min(1.0, 2.0 * (1.0 - gap / PROBE_MARGIN)))
            goal = max(READY_PITCH, head - HEAD_OFFSET)
            goal = self._normal + (goal - self._normal) * weight
            pitch = min(self.pitch + PITCH_STEP, max(self.pitch - PITCH_STEP, goal))
            pitch = min(head + span, max(head - span, pitch))
            # Un dibujo a 24 Hz puede consumir tres pasos. Proteger también
            # los intervalos de uno o dos si se acaba de invertir el giro.
            floor = min(self._older, self._previous, self.pitch)
            pitch = min(pitch, floor + THREE_STEP_LIMIT)
            pitch = max(head - HEAD_EDGE, pitch)
            pitch = min(CLOSE_PITCH, max(self._normal, pitch))
        self._older = self._previous
        self._previous = self.pitch
        self.pitch = pitch

    def prepare(self, camera, weight=1.0):
        pitch = self.pitch
        yaw = self.yaw
        if weight != 1.0:
            pitch = self._previous + (pitch - self._previous) * weight
            yaw = self._previous_yaw + (yaw - self._previous_yaw) * weight
        if pitch == self._normal and yaw == 0.0:
            return camera
        self.eye = camera.eye
        self.up = camera.up
        horizontal = math.cos(pitch)
        self.forward[0] = horizontal * math.sin(yaw)
        self.forward[1] = -math.sin(pitch)
        self.forward[2] = -horizontal * math.cos(yaw)
        return self


def _blend(output, previous, current, weight):
    for i in (0, 1, 2):
        output[i] = previous[i] + (current[i] - previous[i]) * weight


class InterpolatedView:
    """Interfaz de cámara del pintor y dos orígenes en el mismo instante."""

    __slots__ = (
        "_distance",
        "_eye",
        "_player",
        "_raft",
        "_sweep",
        "_target",
        "distance",
        "eye",
        "forward",
        "positions",
        "up",
    )

    def __init__(self):
        self._eye = np.empty(3, dtype=np.float64)
        self._target = np.empty_like(self._eye)
        self._sweep = SegmentSweep()
        self.eye = np.empty_like(self._eye)
        self._raft = [0.0] * 3
        self.positions = ([0.0] * 3, [0.0] * 3)
        self.clear()

    @property
    def ready(self):
        return self._player is not None

    def clear(self):
        self._player = None

    def save_previous(self, state):
        # La posición del personaje es una tupla inmutable.
        self._player = state.pos
        state.mundo.write_source_origin(1, self._raft)
        self._distance = state.camara.distance
        np.copyto(self._eye, state.camara.eye)
        np.copyto(self._target, state.camara.target)

    def check_visibility(self, state):
        """Descartar toda la pareja si hay riesgo de atravesar una cara estática."""
        camera = state.camara
        if self._sweep.intersects(
            state.consultas, self._target, self._eye, camera.target, camera.eye
        ):
            self.clear()

    def prepare(self, state, weight):
        # El brazo físico mantiene su dirección. La sesión
        # ya verificó la pareja, incluso si se dibuja varias veces sin avanzar.
        self.forward = state.camara.forward
        self.up = state.camara.up
        self.distance = self._distance + (state.camara.distance - self._distance) * weight
        np.subtract(state.camara.eye, self._eye, out=self.eye)
        np.multiply(self.eye, weight, out=self.eye)
        np.add(self.eye, self._eye, out=self.eye)
        raft = self.positions[0]
        state.mundo.write_source_origin(1, raft)
        _blend(raft, self._raft, raft, weight)
        _blend(self.positions[1], self._player, state.pos, weight)
