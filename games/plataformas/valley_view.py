"""Postura visual del valle. Solo el pintor consume la interpolación."""

import math

import numpy as np

from engine.camera import CLOSE_FRACTION
from engine.collision import SegmentSweep

HEAD_HEIGHT = 0.56
HEAD_OFFSET = math.radians(15.0)
HEAD_LIMIT = math.radians(26.0)
HEAD_EDGE = math.radians(29.0)
CLOSE_PITCH = math.radians(60.0)
PITCH_STEP = math.radians(4.0)
THREE_STEP_LIMIT = math.radians(29.5)


class CloseView:
    """Inclinación visual por paso de juego. El pintor solo lee su historial."""

    __slots__ = ("_normal", "_older", "_previous", "eye", "forward", "pitch", "up")

    def __init__(self, pitch):
        self._normal = pitch
        self.forward = [0.0, 0.0, -1.0]
        self.reset()

    def reset(self, history=None):
        if history is None:
            self._older = self._previous = self.pitch = self._normal
        else:
            self._older, self._previous, self.pitch = history

    @property
    def history(self):
        """Copiar los tres ángulos por valor solo al guardar una marca."""
        return self._older, self._previous, self.pitch

    def advance(self, camera, player):
        if camera.distance >= camera.nominal_distance:
            if self.pitch == self._normal and self._older == self._previous == self._normal:
                return
            pitch = max(self._normal, self.pitch - PITCH_STEP)
        else:
            # El rumbo del valle es -Z. El límite vertical de la imagen
            # depende de Y y de Z, no de la distancia oblicua al personaje.
            _, y, z = map(float, camera.eye)
            head = math.atan2(y - player[1] - HEAD_HEIGHT, z - player[2])
            goal = self._normal
            if camera.distance < camera.nominal_distance * CLOSE_FRACTION:
                goal = min(CLOSE_PITCH, max(self._normal, head - HEAD_OFFSET))
            pitch = min(self.pitch + PITCH_STEP, max(self.pitch - PITCH_STEP, goal))
            # Proteger el encuadre con cualquier acortamiento del brazo.
            pitch = min(head + HEAD_LIMIT, max(head - HEAD_LIMIT, pitch))
            # Un dibujo a 24 Hz puede consumir tres pasos. En una entrada
            # brusca ceder hasta tres grados de margen, reservando uno.
            pitch = min(pitch, self._older + THREE_STEP_LIMIT)
            pitch = max(head - HEAD_EDGE, pitch)
            pitch = min(CLOSE_PITCH, max(self._normal, pitch))
        self._older = self._previous
        self._previous = self.pitch
        self.pitch = pitch

    def prepare(self, camera, weight=1.0):
        pitch = self.pitch
        if weight != 1.0:
            pitch = self._previous + (pitch - self._previous) * weight
        if pitch == self._normal:
            return camera
        self.eye = camera.eye
        self.up = camera.up
        self.forward[1] = -math.sin(pitch)
        self.forward[2] = -math.cos(pitch)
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
