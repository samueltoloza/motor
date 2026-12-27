"""Ventana de escritorio sobre glfw (L0).

glfw se inicializa de forma perezosa. Linux mantiene la conexión al servidor
gráfico hasta el cierre del proceso para reabrir ventanas con la misma RHI.
La RHI presenta sin contexto OpenGL (``CLIENT_API = NO_API``).
"""

import atexit
import operator
import sys
from collections.abc import Callable
from dataclasses import dataclass

import glfw

from engine.core.log import get_logger

_log = get_logger("platform.window")
_window_count = 0
_keep_display = sys.platform.startswith("linux")
_display_ready = False


def _open_display():
    global _display_ready
    if _display_ready:
        return
    if not glfw.init():
        raise RuntimeError("glfw.init() falló")
    _display_ready = True
    if _keep_display:
        # La instancia de wgpu sobrevive a la última ventana. Reabrir X11
        # entre superficies puede dejar referencias del driver al display anterior.
        atexit.register(glfw.terminate)


def _release_display():
    global _display_ready
    if not _keep_display and _window_count == 0 and _display_ready:
        glfw.terminate()
        _display_ready = False


def _window_dimension(value: int) -> int:
    """GLFW recibe enteros con signo de 32 bits."""
    if isinstance(value, bool):
        raise ValueError("las dimensiones de la ventana deben ser enteras")
    try:
        size = operator.index(value)
    except TypeError as exc:
        raise ValueError("las dimensiones de la ventana deben ser enteras") from exc
    if not 1 <= size <= 0x7FFFFFFF:
        raise ValueError("las dimensiones de la ventana deben ser positivas y caber en int32")
    return size


@dataclass(slots=True, frozen=True)
class WindowConfig:
    """Parámetros de creación de una ventana."""

    title: str = "Motor"
    width: int = 1280
    height: int = 720
    resizable: bool = True
    vsync: bool = True
    fullscreen: bool = False

    def __post_init__(self) -> None:
        _window_dimension(self.width)
        _window_dimension(self.height)


class Window:
    """Ventana nativa sin API gráfica propia.

    El tamaño de framebuffer se cachea y se actualiza por callback: leerlo por
    frame no cruza FFI (Constitución §5).
    """

    __slots__ = ("_config", "_fb_size", "_handle", "_on_resize")

    def __init__(
        self,
        config: WindowConfig | None = None,
        *,
        on_resize: Callable[[int, int], None] | None = None,
    ) -> None:
        global _window_count
        self._config = config if config is not None else WindowConfig()
        self._on_resize = on_resize
        _open_display()
        glfw.window_hint(glfw.CLIENT_API, glfw.NO_API)
        glfw.window_hint(glfw.RESIZABLE, glfw.TRUE if self._config.resizable else glfw.FALSE)
        monitor = None
        width = self._config.width
        height = self._config.height
        if self._config.fullscreen:
            monitor = glfw.get_primary_monitor()
            if monitor is not None:
                mode = glfw.get_video_mode(monitor)
                width = int(mode.size.width)
                height = int(mode.size.height)
                glfw.window_hint(glfw.RED_BITS, int(mode.bits.red))
                glfw.window_hint(glfw.GREEN_BITS, int(mode.bits.green))
                glfw.window_hint(glfw.BLUE_BITS, int(mode.bits.blue))
                glfw.window_hint(glfw.REFRESH_RATE, int(mode.refresh_rate))
        handle = glfw.create_window(width, height, self._config.title, monitor, None)
        if not handle:
            _release_display()
            raise RuntimeError("glfw.create_window() falló")
        self._handle = handle
        _window_count += 1
        self._fb_size = glfw.get_framebuffer_size(handle)
        glfw.set_framebuffer_size_callback(handle, self._handle_resize)
        _log.debug("ventana creada %dx%d", *self._fb_size)

    def _handle_resize(self, _handle: object, width: int, height: int) -> None:
        # Notifica SIEMPRE, incluida la minimización (0x0): quien renderiza
        # necesita saber que la superficie dejó de ser presentable.
        self._fb_size = (width, height)
        if self._on_resize is not None:
            self._on_resize(width, height)

    @property
    def framebuffer_size(self) -> tuple[int, int]:
        return self._fb_size

    @property
    def on_resize(self) -> Callable[[int, int], None] | None:
        return self._on_resize

    @on_resize.setter
    def on_resize(self, callback: Callable[[int, int], None] | None) -> None:
        """Callback de redimensionado; permite cablearlo tras crear la RHI."""
        self._on_resize = callback

    @property
    def vsync(self) -> bool:
        return self._config.vsync

    @property
    def should_close(self) -> bool:
        return bool(glfw.window_should_close(self._handle))

    def request_close(self) -> None:
        glfw.set_window_should_close(self._handle, True)

    def set_title(self, title: str) -> None:
        """Actualiza el título en el hilo que gestiona la ventana."""
        glfw.set_window_title(self._handle, title)

    def set_size(self, width: int, height: int) -> None:
        """Pedir un tamaño de ventana. El callback informa los píxeles reales."""
        if self._handle is None:
            raise RuntimeError("la ventana ya está cerrada")
        glfw.set_window_size(self._handle, _window_dimension(width), _window_dimension(height))

    def poll_events(self) -> None:
        """Bombea la cola de eventos del SO. Llamar una vez por frame."""
        glfw.poll_events()

    def present_info(self) -> dict[str, object]:
        """Descriptor opaco de superficie para la RHI (solo consumo en L0)."""
        handle = self._handle
        if sys.platform == "win32":
            return {"window": int(glfw.get_win32_window(handle)), "vsync": self._config.vsync}
        if sys.platform == "darwin":
            return {
                "platform": "cocoa",
                "window": int(glfw.get_cocoa_window(handle)),
                "vsync": self._config.vsync,
            }
        if sys.platform.startswith("linux"):
            if hasattr(glfw, "get_platform") and glfw.get_platform() == glfw.PLATFORM_WAYLAND:
                return {
                    "platform": "wayland",
                    "window": int(glfw.get_wayland_window(handle)),
                    "display": int(glfw.get_wayland_display()),
                    "vsync": self._config.vsync,
                }
            return {
                "platform": "x11",
                "window": int(glfw.get_x11_window(handle)),
                "display": int(glfw.get_x11_display()),
                "vsync": self._config.vsync,
            }
        raise NotImplementedError(f"superficie no disponible en {sys.platform}")

    def destroy(self) -> None:
        global _window_count
        if self._handle is None:
            return
        glfw.destroy_window(self._handle)
        self._handle = None
        _window_count -= 1
        _release_display()

    def __enter__(self) -> Window:
        return self

    def __exit__(self, *exc: object) -> None:
        self.destroy()
