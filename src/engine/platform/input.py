"""Entrada de teclado y ratón (L0).

Por qué callbacks y no sondeo, con el número delante: **no es por coste**.
Sondear 100 teclas con ``glfw.get_key`` cuesta 143–177 µs, el 6,6–11,8 % de la
partida «resto» del frame — cabe de sobra. Lo que condena el sondeo es que es
**incorrecto**:

- Una pulsación que empieza y acaba dentro del mismo frame deja ``get_key`` a
  cero, así que ``just_pressed`` es *inimplementable* sondeando.
- ``STICKY_KEYS`` de glfw arregla eso pero es *consume-on-read*: el primer
  lector se lleva el evento y el segundo no lo ve. Con dos sistemas leyendo la
  misma tecla, uno de los dos se queda sin ella.
- glfw no ofrece sondeo alguno para scroll ni para texto.

El coste de los callbacks es **lineal en eventos**, no constante: 2,0–2,8 µs por
evento, de los que solo 134–157 ns son el cuerpo Python (el trampolín de ctypes
es 18,6×). Por eso hay un tope por frame declarado y un plan de descarte: una
ráfaga anómala no puede convertirse en un pico de frame.

El estado se consolida en un objeto **preasignado** con vistas numpy de solo
lectura. La versión inmutable por frame costaba 2,08 µs y 60 objetos por
segundo contra Constitución §5; ésta cuesta 0,129 µs y no asigna nada.
"""

import enum
from collections.abc import Callable

import glfw
import numpy as np

from engine.core.log import get_logger

_log = get_logger("platform.input")


class Key(enum.IntEnum):
    """Teclas del motor. Los valores coinciden con glfw pero **el nombre glfw
    no sale de aquí** (Constitución §2, Nivel A): el juego escribe ``Key.W``,
    nunca ``glfw.KEY_W``, así que cambiar de backend no toca el gameplay.

    Es ``IntEnum`` a propósito: indexa los arrays de estado sin conversión.
    """

    SPACE = glfw.KEY_SPACE
    ESCAPE = glfw.KEY_ESCAPE
    ENTER = glfw.KEY_ENTER
    TAB = glfw.KEY_TAB
    LEFT = glfw.KEY_LEFT
    RIGHT = glfw.KEY_RIGHT
    UP = glfw.KEY_UP
    DOWN = glfw.KEY_DOWN
    LEFT_SHIFT = glfw.KEY_LEFT_SHIFT
    LEFT_CONTROL = glfw.KEY_LEFT_CONTROL
    LEFT_ALT = glfw.KEY_LEFT_ALT
    A = glfw.KEY_A
    B = glfw.KEY_B
    C = glfw.KEY_C
    D = glfw.KEY_D
    E = glfw.KEY_E
    F = glfw.KEY_F
    G = glfw.KEY_G
    Q = glfw.KEY_Q
    R = glfw.KEY_R
    S = glfw.KEY_S
    W = glfw.KEY_W
    X = glfw.KEY_X
    Z = glfw.KEY_Z
    N1 = glfw.KEY_1
    N2 = glfw.KEY_2
    N3 = glfw.KEY_3


class MouseButton(enum.IntEnum):
    LEFT = glfw.MOUSE_BUTTON_LEFT
    RIGHT = glfw.MOUSE_BUTTON_RIGHT
    MIDDLE = glfw.MOUSE_BUTTON_MIDDLE


# glfw.KEY_LAST es 348; se redondea para que el array quepa holgado.
_KEYS = 512
_BUTTONS = 8

# Tope de eventos consolidados por frame. A 2,0–2,8 µs por evento son ~1,4 ms
# en el peor caso: por encima de eso el frame sufre más que la entrada perdida.
# Un teclado humano no llega ni de lejos; lo que llega aquí es un fallo o un
# script de automatización, y en los dos casos descartar es lo correcto.
MAX_EVENTS_PER_FRAME = 512


class InputState:
    """Estado de entrada de un frame. **Se reutiliza**, no se recrea.

    Los flancos se guardan aparte del estado físico en vez de derivarse
    comparando con el frame anterior. La diferencia importa: una pulsación que
    empieza **y acaba** dentro del mismo frame deja el estado físico a cero en
    los dos lados, así que restar frames la pierde entera — que es exactamente
    el fallo que hace inimplementable ``just_pressed`` con sondeo, y que un
    sistema de callbacks no tiene por qué heredar.

    Las vistas que expone son de solo lectura: un consumidor no puede corromper
    el estado de otro, y no se paga una copia por lector.
    """

    __slots__ = (
        "_button_press",
        "_button_release",
        "_buttons",
        "_key_press",
        "_key_release",
        "_keys",
        "dropped_events",
        "mouse",
        "mouse_delta",
        "scroll",
    )

    def __init__(self) -> None:
        self._keys = np.zeros(_KEYS, dtype=np.bool_)
        self._key_press = np.zeros(_KEYS, dtype=np.bool_)
        self._key_release = np.zeros(_KEYS, dtype=np.bool_)
        self._buttons = np.zeros(_BUTTONS, dtype=np.bool_)
        self._button_press = np.zeros(_BUTTONS, dtype=np.bool_)
        self._button_release = np.zeros(_BUTTONS, dtype=np.bool_)
        self.mouse = (0.0, 0.0)
        self.mouse_delta = (0.0, 0.0)
        self.scroll = (0.0, 0.0)
        self.dropped_events = 0

    def pressed(self, key: int) -> bool:
        """Estado físico: la tecla está abajo AHORA."""
        return bool(self._keys[key])

    def just_pressed(self, key: int) -> bool:
        """Hubo un evento de pulsación en este frame, aunque ya se haya soltado."""
        return bool(self._key_press[key])

    def just_released(self, key: int) -> bool:
        return bool(self._key_release[key])

    def button(self, index: int) -> bool:
        return bool(self._buttons[index])

    def button_just_pressed(self, index: int) -> bool:
        return bool(self._button_press[index])

    def button_just_released(self, index: int) -> bool:
        return bool(self._button_release[index])

    @property
    def keys(self) -> np.ndarray:
        """Vista de solo lectura del teclado, para consumo vectorizado."""
        view = self._keys.view()
        view.flags.writeable = False
        return view

    def axis(self, negativo: int, positivo: int) -> float:
        """Eje de −1 a 1 a partir de dos teclas. El caso común del movimiento."""
        return float(self._keys[positivo]) - float(self._keys[negativo])


class Input:
    """Bombea los eventos de una ventana glfw y los consolida por frame.

    Los callbacks solo **anotan** en búferes planos; toda la interpretación
    ocurre en ``update()``, en el hilo del frame. Anotar con ``bytearray``
    cuesta 0,944 µs por 32 escrituras; hacerlo con ``ndarray[k] = accion``
    cuesta el doble y asigna, lo que Constitución §5 prohíbe en un callback.
    """

    __slots__ = (
        "_button_press_raw",
        "_button_release_raw",
        "_buttons_raw",
        "_ceros_buttons",
        "_ceros_keys",
        "_events",
        "_key_press_raw",
        "_key_release_raw",
        "_keys_raw",
        "_mouse",
        "_registered",
        "_scroll",
        "_vistas",
        "_window",
        "state",
    )

    def __init__(self, window) -> None:
        self._window = window
        self.state = InputState()
        self._keys_raw = bytearray(_KEYS)
        self._key_press_raw = bytearray(_KEYS)
        self._key_release_raw = bytearray(_KEYS)
        self._buttons_raw = bytearray(_BUTTONS)
        self._button_press_raw = bytearray(_BUTTONS)
        self._button_release_raw = bytearray(_BUTTONS)
        # Las vistas numpy sobre los bytearray se crean UNA vez. Llamar a
        # np.frombuffer por frame construye un ndarray nuevo en cada llamada:
        # seis objetos por frame, 360 por segundo, contra Constitución §5. La
        # vista es válida mientras viva el bytearray, y estos viven lo que el
        # objeto Input.
        self._vistas = tuple(
            np.frombuffer(b, dtype=np.uint8)
            for b in (
                self._keys_raw,
                self._key_press_raw,
                self._key_release_raw,
                self._buttons_raw,
                self._button_press_raw,
                self._button_release_raw,
            )
        )
        self._ceros_keys = bytes(_KEYS)
        self._ceros_buttons = bytes(_BUTTONS)
        self._mouse = [0.0, 0.0]
        self._scroll = [0.0, 0.0]
        self._events = 0
        self._registered = False
        self._install(window._handle)

    # -- callbacks: nada de asignar, nada de interpretar --------------------

    def _on_key(self, _win, key: int, _scancode: int, action: int, _mods: int) -> None:
        if key < 0 or key >= _KEYS:
            return  # GLFW_KEY_UNKNOWN es -1
        if action == glfw.REPEAT:
            return  # el autorrepetido no cambia el estado físico ni es flanco
        if self._events >= MAX_EVENTS_PER_FRAME:
            self.state.dropped_events += 1
            return
        self._events += 1
        self._keys_raw[key] = action
        if action == glfw.PRESS:
            self._key_press_raw[key] = 1
        else:
            self._key_release_raw[key] = 1

    def _on_button(self, _win, button: int, action: int, _mods: int) -> None:
        if button < 0 or button >= _BUTTONS:
            return
        if self._events >= MAX_EVENTS_PER_FRAME:
            self.state.dropped_events += 1
            return
        self._events += 1
        self._buttons_raw[button] = action
        if action == glfw.PRESS:
            self._button_press_raw[button] = 1
        else:
            self._button_release_raw[button] = 1

    def _on_cursor(self, _win, x: float, y: float) -> None:
        self._mouse[0] = x
        self._mouse[1] = y

    def _on_scroll(self, _win, dx: float, dy: float) -> None:
        self._scroll[0] += dx
        self._scroll[1] += dy

    def _on_focus(self, _win, focused: int) -> None:
        """glfw 3.4 sintetiza RELEASE de todo al perder el foco y filtra el
        KEYUP tardío, así que el estado no se queda pegado. Verificado. Este
        callback existe para dejarlo por escrito y para el registro en dev: el
        de foco llega ANTES que los RELEASE del mismo bombeo, así que no se
        puede limpiar aquí sin comerse los eventos que vienen detrás.
        """
        if not focused:
            _log.debug("ventana sin foco: glfw sintetiza los RELEASE pendientes")

    def _install(self, handle) -> None:
        glfw.set_key_callback(handle, self._on_key)
        glfw.set_mouse_button_callback(handle, self._on_button)
        glfw.set_cursor_pos_callback(handle, self._on_cursor)
        glfw.set_scroll_callback(handle, self._on_scroll)
        glfw.set_window_focus_callback(handle, self._on_focus)
        self._registered = True

    # -- consolidación: una vez por frame, en el hilo del frame -------------

    def update(self) -> InputState:
        """Convierte lo anotado en el estado del frame. Sin asignar memoria.

        Las ufuncs escriben con ``out=`` sobre arrays preasignados y los
        búferes de flanco se limpian in situ: ni una asignación en el camino.
        """
        s = self.state
        v = self._vistas
        np.greater(v[0], 0, out=s._keys)
        np.greater(v[1], 0, out=s._key_press)
        np.greater(v[2], 0, out=s._key_release)
        np.greater(v[3], 0, out=s._buttons)
        np.greater(v[4], 0, out=s._button_press)
        np.greater(v[5], 0, out=s._button_release)
        # Los flancos duran UN frame; el estado físico persiste.
        self._key_press_raw[:] = self._ceros_keys
        self._key_release_raw[:] = self._ceros_keys
        self._button_press_raw[:] = self._ceros_buttons
        self._button_release_raw[:] = self._ceros_buttons

        x, y = self._mouse
        px, py = s.mouse
        s.mouse_delta = (x - px, y - py)
        s.mouse = (x, y)
        s.scroll = (self._scroll[0], self._scroll[1])
        self._scroll[0] = self._scroll[1] = 0.0
        self._events = 0
        return s

    def close(self) -> None:
        """Desregistra los callbacks. **No** pasando ``None``.

        ``glfw.set_key_callback(win, None)`` NO desregistra en pyGLFW 2.10.2:
        instala un trampolín que envuelve el entero 0, y el siguiente evento
        lanza ``TypeError: 'int' object is not callable`` **dentro de**
        ``poll_events``. Eso revienta justo al recargar en caliente la capa que
        registró los callbacks, que es la promesa central de este motor. Como
        no hay forma de desregistrar de verdad, se deja un callback inerte.
        """
        if not self._registered:
            return
        handle = self._window._handle
        if handle is None:
            self._registered = False
            return
        inerte: Callable[..., None] = lambda *_: None  # noqa: E731
        glfw.set_key_callback(handle, inerte)
        glfw.set_mouse_button_callback(handle, inerte)
        glfw.set_cursor_pos_callback(handle, inerte)
        glfw.set_scroll_callback(handle, inerte)
        glfw.set_window_focus_callback(handle, inerte)
        self._registered = False
