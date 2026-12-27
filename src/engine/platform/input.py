"""Entrada de teclado y ratón (L0).

Por qué callbacks y no sondeo, con el número delante: **no es por coste**.
Sondear 100 teclas con ``glfw.get_key`` y ventana real cuesta 83–96 µs (mediana
de 5 corridas de ``benchmarks/s8_input.py``), el ~6 % de la partida «resto» del
frame — cabe de sobra. Lo que condena el sondeo es que es **incorrecto**:

- Una pulsación que empieza y acaba dentro del mismo frame deja ``get_key`` a
  cero, así que ``just_pressed`` es *inimplementable* sondeando.
- ``STICKY_KEYS`` de glfw arregla eso pero es *consume-on-read*: el primer
  lector se lleva el evento y el segundo no lo ve. Con dos sistemas leyendo la
  misma tecla, uno de los dos se queda sin ella.
- glfw no ofrece sondeo alguno para scroll ni para texto.

El coste de los callbacks es **lineal en eventos**, no constante: medido a
través del trampolín real de pyGLFW son 4,17 µs por evento, de los que el
trampolín solo es el 89 % y el cuerpo Python el resto.

Hay un tope por frame, pero **conviene saber qué compra y qué no**: el `if` del
cupo vive DENTRO del callback, o sea después del trampolín, así que descartar un
evento solo ahorra **0,314 µs de 4,68 (el 6,7 %)** y el coste del frame sigue
creciendo con los eventos del SO aunque el tope esté saturado — 4.096 eventos
cuestan 12,5 ms de los que 9,93 son eventos ya descartados. Lo único que el tope
acota de verdad es el trabajo de escritura en los búferes de flanco. Lo que sí
es innegociable es que **el estado físico se escribe siempre**, fuera del cupo.

El estado se consolida en un objeto **preasignado** con vistas numpy de solo
lectura. La versión inmutable por frame costaba 2,08 µs y 60 objetos por
segundo contra Constitución §5; ésta cuesta 0,129 µs y no asigna nada.
"""

import enum
from contextlib import ExitStack

import glfw
import numpy as np

from engine.core.log import get_logger

_log = get_logger("platform.input")


def _ignore_event(*_args):
    pass


class Key(enum.IntEnum):
    """Teclas del motor. Los valores coinciden con glfw pero **el nombre glfw
    no sale de aquí** (Constitución §2, Nivel A): el juego escribe ``Key.W``,
    nunca ``glfw.KEY_W``, así que cambiar de backend no toca el gameplay.

    Es ``IntEnum`` a propósito: indexa los arrays de estado sin conversión.
    """

    SPACE = glfw.KEY_SPACE
    ESCAPE = glfw.KEY_ESCAPE
    BACKSPACE = glfw.KEY_BACKSPACE
    DELETE = glfw.KEY_DELETE
    HOME = glfw.KEY_HOME
    END = glfw.KEY_END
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
    P = glfw.KEY_P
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
_EDIT_KEYS = frozenset(
    (
        Key.BACKSPACE,
        Key.DELETE,
        Key.HOME,
        Key.END,
        Key.LEFT,
        Key.RIGHT,
        Key.UP,
        Key.DOWN,
        Key.TAB,
        Key.ENTER,
    )
)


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

    REVERSE_TAB = -(_KEYS + 1)

    __slots__ = (
        "_button_press",
        "_button_release",
        "_buttons",
        "_key_press",
        "_key_release",
        "_keys",
        "dropped_events",
        "edit_count",
        "edit_events",
        "focused",
        "iconified",
        "interrupted",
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
        # Valores positivos Unicode y negativos para teclas de edición.
        self.edit_events = [0] * MAX_EVENTS_PER_FRAME
        self.edit_count = 0
        self.focused = True
        self.iconified = False
        # Dura una lectura, incluso si la ventana ya recuperó el foco.
        self.interrupted = False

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
        "_dropped",
        "_edit_count",
        "_edit_events",
        "_events",
        "_focused",
        "_hooks",
        "_iconified",
        "_interrupted",
        "_key_press_raw",
        "_key_release_raw",
        "_keys_raw",
        "_mouse",
        "_muestra_nueva",
        "_priority_keys",
        "_ref_valida",
        "_scroll",
        "_vistas",
        "_window",
        "state",
    )

    def __init__(self, window, *, priority_keys=()) -> None:
        """Las teclas prioritarias conservan sus flancos aun con el cupo agotado."""
        self._window = window
        self._edit_events = [0] * MAX_EVENTS_PER_FRAME
        self._edit_count = 0
        self._priority_keys = frozenset(priority_keys)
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
        self._dropped = 0
        self._muestra_nueva = False
        self._ref_valida = False
        self._hooks = None
        self._focused = True
        self._iconified = False
        self._interrupted = False
        self._install(window._handle)

    # -- callbacks: nada de asignar, nada de interpretar --------------------

    def _record_edit(self, code):
        if self._edit_count >= MAX_EVENTS_PER_FRAME:
            self._dropped += 1
            return
        self._edit_events[self._edit_count] = code
        self._edit_count += 1

    def _on_char(self, _window, code):
        if 0 < code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF:
            self._record_edit(code)

    def _on_key(self, _win, key: int, _scancode: int, action: int, _mods: int) -> None:
        if key < 0 or key >= _KEYS:
            return  # GLFW_KEY_UNKNOWN es -1
        if (
            action == glfw.REPEAT
            and key in _EDIT_KEYS
            and key not in (glfw.KEY_TAB, glfw.KEY_ENTER)
        ):
            self._record_edit(-key)
        if action == glfw.REPEAT:
            return  # el autorrepetido no cambia el estado físico ni es flanco
        # El estado FÍSICO se escribe SIEMPRE, antes de mirar el cupo. Cuando
        # el cupo iba primero, un RELEASE descartado dejaba la tecla pulsada
        # **para siempre**: no existe ningún camino que reconcilie este búfer
        # con el teclado del SO, así que el personaje seguía corriendo
        # indefinidamente. El tope existe para acotar trabajo, no para
        # corromper estado, y el reordenamiento cuesta cero.
        self._keys_raw[key] = action
        if self._events >= MAX_EVENTS_PER_FRAME:
            if key not in self._priority_keys:
                self._dropped += 1
                return
        else:
            self._events += 1
        if action == glfw.PRESS:
            self._key_press_raw[key] = 1
            if key in _EDIT_KEYS:
                if key == glfw.KEY_TAB and (
                    _mods & glfw.MOD_SHIFT or self._keys_raw[Key.LEFT_SHIFT]
                ):
                    self._record_edit(InputState.REVERSE_TAB)
                else:
                    self._record_edit(-key)
        else:
            self._key_release_raw[key] = 1

    def _on_button(self, _win, button: int, action: int, _mods: int) -> None:
        if button < 0 or button >= _BUTTONS:
            return
        self._buttons_raw[button] = action  # estado físico primero (ver _on_key)
        if self._events >= MAX_EVENTS_PER_FRAME:
            self._dropped += 1
            return
        self._events += 1
        if action == glfw.PRESS:
            self._button_press_raw[button] = 1
        else:
            self._button_release_raw[button] = 1

    def _on_cursor(self, _win, x: float, y: float) -> None:
        self._mouse[0] = x
        self._mouse[1] = y
        self._muestra_nueva = True

    def _on_cursor_enter(self, _win, entered: int) -> None:
        """Al salir el cursor, la referencia de posición deja de valer.

        Sin esto, reentrar el cursor por el otro lado de la ventana produce un
        delta del tamaño de la ventana — medido: (860, 440), que la cámara
        traduce en un giro de 172°.
        """
        if not entered:
            self._ref_valida = False

    def _on_scroll(self, _win, dx: float, dy: float) -> None:
        self._scroll[0] += dx
        self._scroll[1] += dy

    def _on_focus(self, _win, focused: int) -> None:
        """El foco llega antes de los RELEASE sintéticos. Conservar ambos."""
        self._focused = bool(focused)
        if not focused:
            self._interrupted = True
            _log.debug("ventana sin foco: glfw sintetiza los RELEASE pendientes")

    def _on_iconify(self, _win, iconified: int) -> None:
        self._iconified = bool(iconified)
        if iconified:
            self._interrupted = True

    def _install(self, handle) -> None:
        self._focused = bool(glfw.get_window_attrib(handle, glfw.FOCUSED))
        self._iconified = bool(glfw.get_window_attrib(handle, glfw.ICONIFIED))
        self._interrupted = not self._focused or self._iconified
        self.state.focused = self._focused
        self.state.iconified = self._iconified
        self.state.interrupted = self._interrupted
        # Si falla un registro posterior, desconectar también los anteriores.
        with ExitStack() as hooks:
            for register, callback in (
                (glfw.set_key_callback, self._on_key),
                (glfw.set_char_callback, self._on_char),
                (glfw.set_mouse_button_callback, self._on_button),
                (glfw.set_cursor_pos_callback, self._on_cursor),
                (glfw.set_cursor_enter_callback, self._on_cursor_enter),
                (glfw.set_scroll_callback, self._on_scroll),
                (glfw.set_window_focus_callback, self._on_focus),
                (glfw.set_window_iconify_callback, self._on_iconify),
            ):
                register(handle, callback)
                hooks.callback(register, handle, _ignore_event)
            self._hooks = hooks.pop_all()

    # -- consolidación: una vez por frame, en el hilo del frame -------------

    def update(self) -> InputState:
        """Convierte lo anotado en el estado del frame. Sin asignar memoria.

        Las ufuncs escriben con ``out=`` sobre arrays preasignados y los
        búferes de flanco se limpian in situ: ni una asignación en el camino.
        """
        s = self.state
        s.focused = self._focused
        s.iconified = self._iconified
        s.interrupted = self._interrupted
        self._interrupted = False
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

        # El delta necesita DOS condiciones, y ninguna basta sola. Sin la
        # primera, un frame sin muestras repite el delta anterior. Sin la
        # segunda, el primer delta de la sesión es la posición ABSOLUTA del
        # cursor —medido: (640, 360), que la cámara convierte en un giro de
        # 181° en un frame— y el salto reaparece cada vez que el cursor sale y
        # vuelve a entrar en la ventana.
        if self._muestra_nueva:
            x, y = self._mouse
            if self._ref_valida:
                px, py = s.mouse
                s.mouse_delta = (x - px, y - py)
            else:
                s.mouse_delta = (0.0, 0.0)
                self._ref_valida = True
            s.mouse = (x, y)
            self._muestra_nueva = False
        else:
            s.mouse_delta = (0.0, 0.0)

        s.scroll = (self._scroll[0], self._scroll[1])
        self._scroll[0] = self._scroll[1] = 0.0
        # dropped_events es POR FRAME, como todo lo demás de InputState. Vivía
        # en el estado y no se reiniciaba nunca, así que un vigilante escrito
        # como `if state.dropped_events:` quedaba disparado para siempre desde
        # el primer descarte. El trasvase va aquí y no un `= 0` en update():
        # los callbacks corren en poll_events(), que en Engine.step es ANTERIOR,
        # así que poner a cero a secas borraría justo lo que se acaba de contar.
        s.edit_count = (
            self._edit_count if s.focused and not s.interrupted and not s.iconified else 0
        )
        s.edit_events, self._edit_events = self._edit_events, s.edit_events
        self._edit_count = 0
        s.dropped_events = self._dropped
        self._dropped = 0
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
        if self._hooks is not None and self._window._handle is not None:
            self._hooks.close()
        self._hooks = None
