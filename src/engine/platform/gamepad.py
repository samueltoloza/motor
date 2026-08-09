"""Mando y mapeo de acciones (subsistema 26 de la Fase 11, criterio C18).

Dos piezas que van juntas: leer un mando, y que **la misma acción** salga igual
venga del teclado o de él.

## El mando es SONDEO, y eso limita el criterio

En glfw el único callback de mando es el de conexión y desconexión: el estado de
botones y ejes hay que **preguntarlo cada frame**. `engine.platform.input` está
construido sobre la tesis contraria —los flancos de teclado se anotan en el
callback, no se derivan comparando frames— y el docstring de `InputState` dice
por qué: una pulsación que empieza y acaba dentro del mismo frame deja el estado
físico a cero en los dos lados, así que restar frames la pierde entera.

Con el mando **esa pulsación no se puede recuperar**, y prometerlo sería
inventar. Por eso C18 declara su dominio: la equivalencia teclado/mando vale
para **pulsaciones que abarcan al menos un frame**. El sub-frame no es cumplible
sondeando y se dice, en vez de dejar que alguien lo descubra.

## La fuente es inyectable, y la limitación se publica

`Gamepad` lee de una `FuenteDeMando`. La de producción habla con glfw; los
bancos usan un doble. **Con el doble no se ejerce código de glfw**, así que lo
que los tests verifican es el mapeo y los flancos, no el driver. Es una
limitación publicada, no cobertura: este proyecto no tiene un mando en CI.
"""

import enum
from dataclasses import dataclass, field

import numpy as np


#: Botones, en el orden del mapeo estándar de glfw. Los nombres son los de la
#: disposición física de un mando de Xbox porque es el que glfw normaliza.
class GamepadButton(enum.IntEnum):
    A = 0
    B = 1
    X = 2
    Y = 3
    LEFT_BUMPER = 4
    RIGHT_BUMPER = 5
    BACK = 6
    START = 7
    GUIDE = 8
    LEFT_THUMB = 9
    RIGHT_THUMB = 10
    DPAD_UP = 11
    DPAD_RIGHT = 12
    DPAD_DOWN = 13
    DPAD_LEFT = 14


class GamepadAxis(enum.IntEnum):
    LEFT_X = 0
    LEFT_Y = 1
    RIGHT_X = 2
    RIGHT_Y = 3
    LEFT_TRIGGER = 4
    RIGHT_TRIGGER = 5


_BUTTONS = len(GamepadButton)
_AXES = len(GamepadAxis)

#: Zona muerta radial de los sticks. Un stick en reposo no da cero: da ruido de
#: ±0,05 largo, y sin zona muerta un personaje camina solo. Se aplica **radial y
#: no por eje**, porque por eje la diagonal se recorta en cuadrado y el
#: movimiento se engancha a los ejes cerca del centro.
ZONA_MUERTA = 0.18

#: A partir de qué valor un eje cuenta como «pulsado» al usarlo como botón.
#: Es más alto que la zona muerta a propósito: entre las dos hay una franja
#: donde el eje ya vale para moverse pero todavía no dispara una acción, y sin
#: esa franja un roce del stick activa la acción.
UMBRAL_EJE = 0.5


class FuenteDeMando:
    """De dónde salen los datos del mando. La implementa glfw o un doble."""

    def leer(self, ranura: int) -> tuple[np.ndarray, np.ndarray] | None:
        """`(botones (15,) bool, ejes (6,) float32)` o `None` si no hay mando."""
        raise NotImplementedError


class FuenteGlfw(FuenteDeMando):
    """La de producción. Import perezoso: `engine.platform` corre sin ventana."""

    __slots__ = ("_axes", "_buttons")

    def __init__(self) -> None:
        self._buttons = np.zeros(_BUTTONS, dtype=np.bool_)
        self._axes = np.zeros(_AXES, dtype=np.float32)

    def leer(self, ranura: int) -> tuple[np.ndarray, np.ndarray] | None:
        import glfw

        if not glfw.joystick_is_gamepad(ranura):
            return None
        estado = glfw.get_gamepad_state(ranura)
        if estado is None:
            return None
        # Se copia a los arrays propios en vez de devolver los de glfw: son
        # búferes que glfw reutiliza, y guardarse una referencia daría el estado
        # del frame siguiente al leerla.
        for b in GamepadButton:
            self._buttons[b] = bool(estado.buttons[int(b)])
        for a in GamepadAxis:
            self._axes[a] = float(estado.axes[int(a)])
        return self._buttons, self._axes


class FuenteDoble(FuenteDeMando):
    """El doble de los bancos. Se le escribe el estado y lo devuelve.

    Existe porque este proyecto no tiene un mando en CI. Lo que se verifica con
    él es el mapeo y los flancos; el driver de glfw **no se ejerce**, y eso está
    declarado en el docstring del módulo y en el informe.
    """

    __slots__ = ("axes", "buttons", "conectado")

    def __init__(self) -> None:
        self.buttons = np.zeros(_BUTTONS, dtype=np.bool_)
        self.axes = np.zeros(_AXES, dtype=np.float32)
        self.conectado = True

    def pulsar(self, *botones: GamepadButton) -> None:
        self.buttons[:] = False
        for b in botones:
            self.buttons[int(b)] = True

    def eje(self, cual: GamepadAxis, valor: float) -> None:
        self.axes[int(cual)] = np.float32(valor)

    def leer(self, ranura: int):
        return (self.buttons, self.axes) if self.conectado else None


class Gamepad:
    """El estado del mando de un frame, con flancos derivados por comparación.

    Los flancos se derivan aquí y **no** se anotan en un callback, porque glfw
    no ofrece uno. Es la diferencia declarada con el teclado, y el motivo de
    que C18 acote su dominio a pulsaciones de al menos un frame.
    """

    __slots__ = (
        "_anterior",
        "_fuente",
        "axes",
        "buttons",
        "conectado",
        "press",
        "ranura",
        "release",
    )

    def __init__(self, fuente: FuenteDeMando | None = None, *, ranura: int = 0) -> None:
        self._fuente = fuente if fuente is not None else FuenteGlfw()
        self.ranura = int(ranura)
        self.buttons = np.zeros(_BUTTONS, dtype=np.bool_)
        self.axes = np.zeros(_AXES, dtype=np.float32)
        self._anterior = np.zeros(_BUTTONS, dtype=np.bool_)
        self.press = np.zeros(_BUTTONS, dtype=np.bool_)
        self.release = np.zeros(_BUTTONS, dtype=np.bool_)
        self.conectado = False

    def update(self) -> None:
        """Sondea. Sin asignar: todo se escribe sobre arrays preasignados."""
        self._anterior[:] = self.buttons
        leido = self._fuente.leer(self.ranura)
        if leido is None:
            # Desconectado: todo a cero, y los flancos de SOLTAR se emiten. Sin
            # esto, una acción que estaba pulsada al desenchufar el mando se
            # queda pulsada para siempre y el personaje corre solo.
            self.conectado = False
            self.buttons[:] = False
            self.axes[:] = 0.0
        else:
            self.conectado = True
            botones, ejes = leido
            self.buttons[:] = botones
            self.axes[:] = ejes
            _zona_muerta(self.axes)
        np.logical_and(self.buttons, ~self._anterior, out=self.press)
        np.logical_and(~self.buttons, self._anterior, out=self.release)

    def stick(self, x: GamepadAxis, y: GamepadAxis) -> tuple[float, float]:
        """Los dos ejes de un stick, ya con la zona muerta radial aplicada."""
        return float(self.axes[int(x)]), float(self.axes[int(y)])


def _zona_muerta(axes: np.ndarray) -> None:
    """Radial sobre cada stick, in situ. Los gatillos no la llevan.

    Un gatillo en reposo sí da cero —es un potenciómetro con tope— y aplicarle
    zona muerta le quitaría el primer 18 % de recorrido, que es donde vive la
    aceleración suave de un coche.
    """
    for ex, ey in (
        (GamepadAxis.LEFT_X, GamepadAxis.LEFT_Y),
        (GamepadAxis.RIGHT_X, GamepadAxis.RIGHT_Y),
    ):
        x, y = float(axes[int(ex)]), float(axes[int(ey)])
        magnitud = (x * x + y * y) ** 0.5
        if magnitud < ZONA_MUERTA:
            axes[int(ex)] = axes[int(ey)] = 0.0
        elif magnitud > 0.0:
            # Reescalado para que el borde de la zona muerta sea 0 y el tope
            # siga siendo 1: sin él, el stick salta de 0 a 0,18 al arrancar.
            escala = (magnitud - ZONA_MUERTA) / (1.0 - ZONA_MUERTA) / magnitud
            axes[int(ex)] = np.float32(x * escala)
            axes[int(ey)] = np.float32(y * escala)


# ── mapeo de acciones ─────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Binding:
    """De dónde puede venir una acción. Exactamente **una** fuente.

    Se valida al construir porque un binding con dos fuentes puestas no falla:
    gana la que el `if` mire primero, y eso convierte un error de configuración
    en un comportamiento que depende del orden del código.
    """

    key: int | None = None
    mouse_button: int | None = None
    pad_button: GamepadButton | None = None
    pad_axis: GamepadAxis | None = None
    #: Signo del eje que cuenta. `-1` para «stick hacia arriba» en los ejes que
    #: glfw entrega invertidos.
    axis_sign: float = 1.0

    def __post_init__(self) -> None:
        puestas = sum(
            x is not None for x in (self.key, self.mouse_button, self.pad_button, self.pad_axis)
        )
        if puestas != 1:
            raise ValueError(
                f"un binding declara exactamente una fuente y este declara {puestas}: "
                "con dos, gana la que el código mire primero"
            )


@dataclass(slots=True)
class ActionMap:
    """Nombre de acción → de dónde puede venir. **Remapeable en caliente.**

    Es la pieza que hace verificable a C18: el gameplay pregunta por la acción
    y no por la tecla, así que cambiar el binding cambia el comportamiento sin
    tocar el juego. El sabotaje declarado del criterio es justo lo contrario —
    leer la tecla directamente— y entonces el remapeo no tiene efecto.
    """

    bindings: dict[str, tuple[Binding, ...]] = field(default_factory=dict)
    _pressed: dict[str, bool] = field(default_factory=dict, repr=False)
    _press: dict[str, bool] = field(default_factory=dict, repr=False)
    _release: dict[str, bool] = field(default_factory=dict, repr=False)
    _value: dict[str, float] = field(default_factory=dict, repr=False)

    def bind(self, action: str, *bindings: Binding) -> None:
        """Declara (o **sustituye**) las fuentes de una acción."""
        if not action:
            raise ValueError("una acción sin nombre no se puede pedir")
        if not bindings:
            raise ValueError(
                f"{action!r} sin bindings: quedaría siempre a falso, que es "
                "indistinguible de que el jugador no la pulse"
            )
        self.bindings[action] = tuple(bindings)
        self._pressed.setdefault(action, False)
        self._press[action] = False
        self._release[action] = False
        self._value[action] = 0.0

    def update(self, state, pad: Gamepad | None = None) -> None:
        """Resuelve todas las acciones del frame. `state` es un `InputState`.

        Los flancos de una acción se calculan **sobre la acción resuelta**, no
        sobre cada fuente. Con dos fuentes ligadas a la misma acción y las dos
        pulsadas, sumar sus flancos daría dos `just_pressed` para una sola
        acción — y un menú que avanza dos casillas de un botonazo es el fallo.
        """
        for action, bindings in self.bindings.items():
            valor = 0.0
            activo = False
            for b in bindings:
                if b.key is not None:
                    if state.pressed(b.key):
                        activo = True
                        valor = max(valor, 1.0)
                elif b.mouse_button is not None:
                    if state.button(b.mouse_button):
                        activo = True
                        valor = max(valor, 1.0)
                elif pad is not None and pad.conectado:
                    if b.pad_button is not None:
                        if bool(pad.buttons[int(b.pad_button)]):
                            activo = True
                            valor = max(valor, 1.0)
                    else:
                        crudo = float(pad.axes[int(b.pad_axis)]) * b.axis_sign
                        if crudo > 0.0:
                            valor = max(valor, crudo)
                        if crudo >= UMBRAL_EJE:
                            activo = True
            antes = self._pressed[action]
            self._pressed[action] = activo
            self._press[action] = activo and not antes
            self._release[action] = antes and not activo
            self._value[action] = valor if activo or valor > 0.0 else 0.0

    def _get(self, tabla: dict, action: str):
        if action not in self.bindings:
            raise KeyError(
                f"acción {action!r} no declarada; hay {sorted(self.bindings)}. "
                "Preguntar por una acción que nadie ligó devolvería falso para "
                "siempre, que es el fallo más caro de diagnosticar de esta API"
            )
        return tabla[action]

    def pressed(self, action: str) -> bool:
        return self._get(self._pressed, action)

    def just_pressed(self, action: str) -> bool:
        return self._get(self._press, action)

    def just_released(self, action: str) -> bool:
        return self._get(self._release, action)

    def value(self, action: str) -> float:
        """0..1. Un botón da 0 o 1; un eje, su magnitud ya con zona muerta."""
        return self._get(self._value, action)

    def axis(self, negativa: str, positiva: str) -> float:
        """`value(positiva) − value(negativa)`, para pares tipo izquierda/derecha."""
        return self.value(positiva) - self.value(negativa)


__all__ = [
    "UMBRAL_EJE",
    "ZONA_MUERTA",
    "ActionMap",
    "Binding",
    "FuenteDeMando",
    "FuenteDoble",
    "FuenteGlfw",
    "Gamepad",
    "GamepadAxis",
    "GamepadButton",
]
