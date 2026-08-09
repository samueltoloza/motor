"""engine.platform — L0: ventana e input de escritorio (backend glfw).

Frontera de plataforma (Constitución §2, Nivel A). Ningún tipo de glfw sale
de este paquete: el resto del motor ve ``Window``/``WindowConfig`` propios.
"""

from engine.platform.gamepad import (
    ActionMap,
    Binding,
    FakeGamepadSource,
    Gamepad,
    GamepadAxis,
    GamepadButton,
    GamepadSource,
)
from engine.platform.input import Input, InputState, Key, MouseButton
from engine.platform.window import Window, WindowConfig

__all__ = [
    "ActionMap",
    "Binding",
    "FakeGamepadSource",
    "Gamepad",
    "GamepadAxis",
    "GamepadButton",
    "GamepadSource",
    "Input",
    "InputState",
    "Key",
    "MouseButton",
    "Window",
    "WindowConfig",
]
