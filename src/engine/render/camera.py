"""Cámara y matrices de proyección (L3).

La matemática vivía duplicada en las demos. Aquí queda una vez, con la
convención declarada: **profundidad en [0, 1]** (la de WebGPU/D3D, no la de
OpenGL) y sistema de coordenadas diestro con la cámara mirando hacia −Z.

``FlyCamera`` consume un ``InputState`` y no sabe nada de glfw: el motor puede
cambiar de backend de ventana sin tocar la cámara.
"""

import math

import numpy as np

try:
    from engine.native import camera_ext as _camera_ext
except ImportError:
    _camera_ext = None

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


def orthographic(
    left: float, right: float, bottom: float, top: float, near: float, far: float
) -> np.ndarray:
    """Proyección ortográfica con profundidad en [0, 1], misma convención.

    Existe por la sombra: una luz **direccional** no tiene punto de origen, así
    que su volumen de proyección es una caja y no un tronco. Proyectarla con
    `perspective` mete un escorzo que no está en la física de la luz, y el borde
    de la sombra —que es el estadístico del criterio C6— se desplaza con él.

    Se verifica contra `perspective` en los dos extremos: `z = -near` va a 0 y
    `z = -far` va a 1, exactamente igual que allí.
    """
    if left == right or bottom == top or near == far:
        raise ValueError(
            f"caja ortográfica degenerada: x[{left},{right}] y[{bottom},{top}] z[{near},{far}]"
        )
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = 2.0 / (right - left)
    m[1, 1] = 2.0 / (top - bottom)
    m[2, 2] = 1.0 / (near - far)
    m[3, 0] = -(right + left) / (right - left)
    m[3, 1] = -(top + bottom) / (top - bottom)
    m[3, 2] = near / (near - far)
    m[3, 3] = 1.0
    return m


def look_to(eye: np.ndarray, fwd: np.ndarray, up: np.ndarray) -> np.ndarray:
    """Vista a partir de una DIRECCIÓN, no de un punto de mira.

    Es la primitiva; ``look_at`` es la envoltura. Existe porque la cámara ya
    tiene su dirección exacta y normalizada, y hacerla pasar por un punto de
    mira la destruye: ``target = eye + fwd`` y luego ``target - eye`` es una
    resta de dos float32 casi iguales. Con la cámara lejos del origen la
    cancelación es total —medido: dirección reconstruida con 22° de error a
    |eye|~1e7, y **norma exacta cero** a distancia de juego con la cámara
    mirando hacia arriba—, y de ese cero salía el NaN silencioso que dejaba la
    pantalla en negro con el motor creyendo que había dibujado.
    """
    fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
    norm = math.sqrt(fx * fx + fy * fy + fz * fz)
    if not norm:
        raise ValueError("look_to: dirección de vista nula")
    inv_norm = 1.0 / norm
    fx *= inv_norm
    fy *= inv_norm
    fz *= inv_norm
    ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
    rx = fy * uz - fz * uy
    ry = fz * ux - fx * uz
    rz = fx * uy - fy * ux
    right_norm = math.sqrt(rx * rx + ry * ry + rz * rz)
    if not right_norm:
        # Mirar exactamente a lo largo del «arriba» del mundo: la base
        # degenera. Antes se emitía NaN sin lanzar, y el NaN viajaba hasta el
        # buffer de uniforms.
        raise ValueError("look_to: la dirección de vista es paralela al vector 'arriba'")
    inv_right = 1.0 / right_norm
    rx *= inv_right
    ry *= inv_right
    rz *= inv_right
    tux = ry * fz - rz * fy
    tuy = rz * fx - rx * fz
    tuz = rx * fy - ry * fx
    ex, ey, ez = float(eye[0]), float(eye[1]), float(eye[2])
    m = np.empty((4, 4), dtype=np.float32)
    m[0, 0] = rx
    m[1, 0] = ry
    m[2, 0] = rz
    m[0, 1] = tux
    m[1, 1] = tuy
    m[2, 1] = tuz
    m[0, 2] = -fx
    m[1, 2] = -fy
    m[2, 2] = -fz
    m[0, 3] = 0.0
    m[1, 3] = 0.0
    m[2, 3] = 0.0
    m[3, 0] = -(rx * ex + ry * ey + rz * ez)
    m[3, 1] = -(tux * ex + tuy * ey + tuz * ez)
    m[3, 2] = fx * ex + fy * ey + fz * ez
    m[3, 3] = 1.0
    return m


def look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    """Vista hacia un punto. Envoltura de ``look_to``."""
    return look_to(eye, np.subtract(target, eye), up)


class FlyCamera:
    """Cámara libre: WASD para moverse, ratón derecho pulsado para mirar.

    El estado vive en arrays preasignados y el movimiento escribe con ``out=``:
    ``update()`` **no crea arrays temporales**. Quedan los pocos bytes de los
    ``float`` de Python de la aritmética escalar — «cero asignaciones» literal
    es inalcanzable en CPython, y decirlo sería otra docstring que miente.

    ``pitch`` es una property que **acota al escribir**. Acotar solo dentro de
    ``update()`` dejaba fuera el constructor y la asignación directa desde el
    juego, y un cabeceo de ±90° exactos degenera la base de la cámara: la
    matriz de vista salía llena de NaN, sin excepción, y la pantalla se quedaba
    negra con `draws=1` y el motor creyendo que había dibujado.
    """

    __slots__ = (
        "_eye",
        "_fwd",
        "_pitch",
        "_right",
        "_tmp",
        "_up",
        "fov_y",
        "look_button",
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
        self._tmp = np.zeros(3, dtype=np.float32)
        self._up = np.array((0.0, 1.0, 0.0), dtype=np.float32)
        self.yaw = yaw
        self._pitch = 0.0
        self.pitch = pitch  # pasa por el setter: acota
        self.speed = speed
        self.sensitivity = sensitivity
        self.fov_y = fov_y
        self.look_button = look_button
        self._recalcular_base()

    @property
    def pitch(self) -> float:
        return self._pitch

    @pitch.setter
    def pitch(self, valor: float) -> None:
        self._pitch = max(-_MAX_PITCH, min(_MAX_PITCH, float(valor)))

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
            # sitio donde se lee el ratón. El acotado lo hace el setter.
            self.pitch = self._pitch - dy * self.sensitivity
        self._recalcular_base()

        avance = state.axis(Key.S, Key.W)
        lateral = state.axis(Key.A, Key.D)
        vertical = state.axis(Key.Q, Key.E)
        if avance or lateral or vertical:
            paso = self.speed * dt * (4.0 if state.pressed(Key.LEFT_SHIFT) else 1.0)
            # Con `out=` sobre un temporal preasignado. La versión con
            # expresión —`self._eye += (fwd*a + right*l) * paso`— creaba cuatro
            # ndarray por llamada, o sea 240 por segundo, mientras la docstring
            # afirmaba lo contrario.
            tmp = self._tmp
            np.multiply(self._fwd, avance * paso, out=tmp)
            np.add(self._eye, tmp, out=self._eye)
            np.multiply(self._right, lateral * paso, out=tmp)
            np.add(self._eye, tmp, out=self._eye)
            self._eye[1] += vertical * paso

    def view_proj(self, aspect: float, *, near: float = 0.1, far: float = 500.0) -> np.ndarray:
        # `look_to` con la dirección exacta que ya tenemos: pasarla por un
        # punto de mira la destruía por cancelación en float32 (ver `look_to`).
        return look_to(self._eye, self._fwd, self._up) @ perspective(self.fov_y, aspect, near, far)


#: Campo de visión vertical del compositor de la cámara de seguimiento. El mismo
#: que `FlyCamera` usa por omisión: dos cámaras del mismo motor con encuadres
#: distintos por defecto se lee como un fallo de una de las dos.
FOLLOW_FOV_Y = math.radians(60.0)


def follow_view_proj(
    camera, aspect: float, *, fov_y: float = FOLLOW_FOV_Y, near: float = 0.1, far: float = 500.0
) -> np.ndarray:
    """`view · proj` de una `FollowCamera`. Subsistema 73 de la Fase 21.

    Vive **aquí y no en `engine.camera`** por capas: `engine.camera` es L3 y no
    puede importar `engine.render` sin arrastrarse la RHI detrás, y eso lo ata
    `test_layering` desde la Fase 20. Por eso `FollowCamera` devuelve puntos y la
    matriz la compone quien ya tiene derecho a conocer la proyección.

    Usa `camera.forward` —la dirección exacta que la cámara ya calculó— en vez de
    `look_at(eye, target, up)`. No es por un fallo del régimen de juego: medido,
    reconstruir la dirección restando `target - eye` en float32 cuesta **0,02°**
    a escala de nivel (1e3–1e4 unidades), que es nada. Se degrada a 0,86° a 1e6 y
    a 9,52° a 1e7. Se hace así porque la resta **no hace falta** y `FlyCamera` ya
    compone igual: dos formas de armar la misma matriz en el mismo módulo es lo
    que acaba divergiendo.

    Lanza si la cámara mira a lo largo del «arriba» del mundo —`look_to` lo
    detecta— en vez de emitir NaN. Un NaN aquí viaja hasta el buffer de uniforms
    y deja la pantalla negra con el motor creyendo que dibujó.
    """
    if aspect <= 0.0:
        raise ValueError(
            f"aspect={aspect}: una relación de aspecto no positiva da una matriz sin inversa"
        )
    return look_to(camera.eye, camera.forward, camera.up) @ perspective(fov_y, aspect, near, far)


def fill_follow_view_proj_batch(
    camera,
    aspect: float,
    base_out,
    offsets=(),
    translated_outs=(),
    *,
    fov_y: float = FOLLOW_FOV_Y,
    near: float = 0.1,
    far: float = 500.0,
) -> None:
    """Rellena ``base_out`` y sus copias trasladadas sin asignar matrices.

    Usa la extensión nativa `engine.native.camera_ext` (`METH_FASTCALL`) si está
    compilada, o cae en aritmética escalar `math` equivalente. Las dos rutas
    proyectan cada origen relativo al ojo en doble precisión y redondean
    al escribir los buffers float32.
    """
    eye = camera.eye
    fwd = camera.forward
    up = camera.up
    ex, ey, ez = float(eye[0]), float(eye[1]), float(eye[2])
    fx, fy, fz = float(fwd[0]), float(fwd[1]), float(fwd[2])
    ux, uy, uz = float(up[0]), float(up[1]), float(up[2])
    fov_y = float(fov_y)
    aspect = float(aspect)
    near = float(near)
    far = float(far)
    if _camera_ext is not None:
        _camera_ext.fill_follow_vp_batch(
            ex,
            ey,
            ez,
            fx,
            fy,
            fz,
            ux,
            uy,
            uz,
            fov_y,
            aspect,
            near,
            far,
            base_out,
            offsets,
            translated_outs,
        )
        return
    if aspect <= 0.0:
        raise ValueError(
            f"aspect={aspect}: una relación de aspecto no positiva da una matriz sin inversa"
        )
    if len(offsets) != len(translated_outs):
        raise ValueError("offsets y translated_outs deben tener la misma longitud")
    norm = math.sqrt(fx * fx + fy * fy + fz * fz)
    if not norm:
        raise ValueError("look_to: dirección de vista nula")
    # Normalizar antes del cruce puede separar dos vectores paralelos por redondeo.
    rx = fy * uz - fz * uy
    ry = fz * ux - fx * uz
    rz = fx * uy - fy * ux
    right_norm = math.sqrt(rx * rx + ry * ry + rz * rz)
    if not right_norm:
        raise ValueError("look_to: la dirección de vista es paralela al vector 'arriba'")
    inv_norm = 1.0 / norm
    fx *= inv_norm
    fy *= inv_norm
    fz *= inv_norm
    inv_right = 1.0 / right_norm
    rx *= inv_right
    ry *= inv_right
    rz *= inv_right
    tux = ry * fz - rz * fy
    tuy = rz * fx - rx * fz
    tuz = rx * fy - ry * fx
    f = 1.0 / math.tan(fov_y * 0.5)
    px = f / aspect
    py = f
    pz = far / (near - far)
    pw = near * far / (near - far)
    tx = -(rx * ex + ry * ey + rz * ez)
    ty = -(tux * ex + tuy * ey + tuz * ez)
    tz = fx * ex + fy * ey + fz * ez
    m00 = rx * px
    m01 = tux * py
    m02 = -fx * pz
    m03 = fx
    m10 = ry * px
    m11 = tuy * py
    m12 = -fy * pz
    m13 = fy
    m20 = rz * px
    m21 = tuz * py
    m22 = -fz * pz
    m23 = fz
    m30 = tx * px
    m31 = ty * py
    m32 = tz * pz + pw
    m33 = -tz
    base_out[0] = m00
    base_out[1] = m01
    base_out[2] = m02
    base_out[3] = m03
    base_out[4] = m10
    base_out[5] = m11
    base_out[6] = m12
    base_out[7] = m13
    base_out[8] = m20
    base_out[9] = m21
    base_out[10] = m22
    base_out[11] = m23
    base_out[12] = m30
    base_out[13] = m31
    base_out[14] = m32
    base_out[15] = m33
    for (ox, oy, oz), dst in zip(offsets, translated_outs, strict=True):
        dst[0] = m00
        dst[1] = m01
        dst[2] = m02
        dst[3] = m03
        dst[4] = m10
        dst[5] = m11
        dst[6] = m12
        dst[7] = m13
        dst[8] = m20
        dst[9] = m21
        dst[10] = m22
        dst[11] = m23
        # Un escalar de NumPy puede reducir la resta a float32 si se convierte después.
        x = float(ox) - ex
        y = float(oy) - ey
        z = float(oz) - ez
        depth = x * fx + y * fy + z * fz
        dst[12] = (x * rx + y * ry + z * rz) * px
        dst[13] = (x * tux + y * tuy + z * tuz) * py
        dst[14] = -depth * pz + pw
        dst[15] = depth
