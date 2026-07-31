"""Cámara y matrices de proyección (L3).

La matemática vivía duplicada en las demos. Aquí queda una vez, con la
convención declarada: **profundidad en [0, 1]** (la de WebGPU/D3D, no la de
OpenGL) y sistema de coordenadas diestro con la cámara mirando hacia −Z.

``FlyCamera`` consume un ``InputState`` y no sabe nada de glfw: el motor puede
cambiar de backend de ventana sin tocar la cámara.
"""

import math

import numpy as np

# Límite del cabeceo. Justo por debajo de 90°: en 90° exactos el vector de
# avance se alinea con el «arriba» del mundo, el producto vectorial que da el
# «derecha» se anula y la base de la cámara degenera.
_MAX_PITCH = math.radians(89.0)


def perspective(fov_y: float, aspect: float, near: float, far: float) -> np.ndarray:
    """Proyección en perspectiva con profundidad en [0, 1]."""
    f = 1.0 / math.tan(fov_y / 2)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = far / (near - far)
    m[2, 3] = -1.0
    m[3, 2] = near * far / (near - far)
    return m


def look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    fwd = target - eye
    fwd = fwd / np.linalg.norm(fwd)
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right)
    true_up = np.cross(right, fwd)
    m = np.eye(4, dtype=np.float32)
    m[:3, 0] = right
    m[:3, 1] = true_up
    m[:3, 2] = -fwd
    m[3, 0] = -np.dot(right, eye)
    m[3, 1] = -np.dot(true_up, eye)
    m[3, 2] = np.dot(fwd, eye)
    return m


class FlyCamera:
    """Cámara libre: WASD para moverse, ratón derecho pulsado para mirar.

    Todo el estado vive en arrays preasignados y las operaciones escriben con
    ``out=``: actualizar la cámara no asigna memoria (Constitución §5), aunque
    ocurra una vez por frame y no en un bucle por entidad.
    """

    __slots__ = (
        "_eye",
        "_fwd",
        "_right",
        "_target",
        "_up",
        "fov_y",
        "look_button",
        "pitch",
        "sensitivity",
        "speed",
        "yaw",
    )

    def __init__(
        self,
        position: tuple[float, float, float] = (0.0, 0.0, 5.0),
        *,
        yaw: float = 0.0,
        pitch: float = 0.0,
        speed: float = 8.0,
        sensitivity: float = 0.0035,
        fov_y: float = math.radians(60.0),
        look_button: int = 1,  # MouseButton.RIGHT
    ) -> None:
        self._eye = np.array(position, dtype=np.float32)
        self._fwd = np.zeros(3, dtype=np.float32)
        self._right = np.zeros(3, dtype=np.float32)
        self._target = np.zeros(3, dtype=np.float32)
        self._up = np.array((0.0, 1.0, 0.0), dtype=np.float32)
        self.yaw = yaw
        self.pitch = pitch
        self.speed = speed
        self.sensitivity = sensitivity
        self.fov_y = fov_y
        self.look_button = look_button
        self._recalcular_base()

    @property
    def position(self) -> np.ndarray:
        vista = self._eye.view()
        vista.flags.writeable = False
        return vista

    def _recalcular_base(self) -> None:
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        self._fwd[0] = cp * sy
        self._fwd[1] = sp
        self._fwd[2] = -cp * cy
        # «Derecha» solo depende del guiñado: derivarlo del avance completo
        # inclinaría el horizonte al cabecear.
        self._right[0] = cy
        self._right[1] = 0.0
        self._right[2] = sy

    def update(self, state, dt: float) -> None:
        """Aplica un frame de entrada. ``state`` es un ``InputState``."""
        from engine.platform.input import Key

        if state.button(self.look_button):
            dx, dy = state.mouse_delta
            self.yaw += dx * self.sensitivity
            # Cabecear hacia arriba con el ratón hacia arriba: en pantalla la Y
            # crece hacia abajo, así que el signo se invierte aquí y no en el
            # sitio donde se lee el ratón.
            self.pitch = max(-_MAX_PITCH, min(_MAX_PITCH, self.pitch - dy * self.sensitivity))
        self._recalcular_base()

        avance = state.axis(Key.S, Key.W)
        lateral = state.axis(Key.A, Key.D)
        vertical = state.axis(Key.Q, Key.E)
        if avance or lateral or vertical:
            paso = self.speed * dt * (4.0 if state.pressed(Key.LEFT_SHIFT) else 1.0)
            self._eye += (self._fwd * avance + self._right * lateral) * paso
            self._eye[1] += vertical * paso

    def view_proj(self, aspect: float, *, near: float = 0.1, far: float = 500.0) -> np.ndarray:
        np.add(self._eye, self._fwd, out=self._target)
        return look_at(self._eye, self._target, self._up) @ perspective(
            self.fov_y, aspect, near, far
        )
