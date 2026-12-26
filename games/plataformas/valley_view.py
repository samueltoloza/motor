"""Postura visual del valle. Solo el pintor consume la interpolación."""

import numpy as np

from engine.collision import SegmentSweep


def _blend(output, previous, current, weight):
    for i in (0, 1, 2):
        output[i] = previous[i] + (current[i] - previous[i]) * weight


class InterpolatedView:
    """Interfaz de cámara del pintor y dos orígenes en el mismo instante."""

    __slots__ = (
        "_eye",
        "_player",
        "_raft",
        "_sweep",
        "_target",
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
        # El valle mantiene constantes el rumbo y la inclinación. La sesión
        # ya verificó la pareja, incluso si se dibuja varias veces sin avanzar.
        self.forward = state.camara.forward
        self.up = state.camara.up
        np.subtract(state.camara.eye, self._eye, out=self.eye)
        np.multiply(self.eye, weight, out=self.eye)
        np.add(self.eye, self._eye, out=self.eye)
        raft = self.positions[0]
        state.mundo.write_source_origin(1, raft)
        _blend(raft, self._raft, raft, weight)
        _blend(self.positions[1], self._player, state.pos, weight)
