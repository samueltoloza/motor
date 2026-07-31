"""Entrada de teclado y ratón (docs/design/textures-v1.md §5).

Los callbacks se invocan directamente: probar la consolidación no necesita un
humano pulsando teclas, y lo que hay que fijar es justo la lógica que separa
esta implementación de un sondeo.
"""

import glfw
import pytest

from engine.platform import Input, Key, MouseButton
from engine.platform.input import MAX_EVENTS_PER_FRAME


class _VentanaFalsa:
    """Suficiente para instalar callbacks sin abrir una ventana real."""

    _handle = None


@pytest.fixture
def entrada(monkeypatch):
    for nombre in (
        "set_key_callback",
        "set_mouse_button_callback",
        "set_cursor_pos_callback",
        "set_scroll_callback",
        "set_window_focus_callback",
    ):
        monkeypatch.setattr(glfw, nombre, lambda *_: None)
    return Input(_VentanaFalsa())


def _pulsa(inp: Input, key: int) -> None:
    inp._on_key(None, int(key), 0, glfw.PRESS, 0)


def _suelta(inp: Input, key: int) -> None:
    inp._on_key(None, int(key), 0, glfw.RELEASE, 0)


class TestFlancos:
    def test_pulsacion_sostenida(self, entrada) -> None:
        _pulsa(entrada, Key.W)
        s = entrada.update()
        assert s.pressed(Key.W) and s.just_pressed(Key.W)

        s = entrada.update()  # frame siguiente, sin eventos nuevos
        assert s.pressed(Key.W), "el estado físico persiste"
        assert not s.just_pressed(Key.W), "el flanco dura un solo frame"

        _suelta(entrada, Key.W)
        s = entrada.update()
        assert not s.pressed(Key.W)
        assert s.just_released(Key.W)

    def test_pulsacion_que_empieza_y_acaba_en_el_mismo_frame(self, entrada) -> None:
        """El caso que hace inimplementable ``just_pressed`` con sondeo.

        Con ``glfw.get_key`` la tecla vale 0 en los dos frames, así que la
        pulsación desaparece entera. Derivar el flanco restando frames tiene el
        mismo problema; por eso los flancos se guardan aparte del estado.
        """
        _pulsa(entrada, Key.SPACE)
        _suelta(entrada, Key.SPACE)
        s = entrada.update()
        assert not s.pressed(Key.SPACE), "físicamente ya está arriba"
        assert s.just_pressed(Key.SPACE), "pero la pulsación OCURRIÓ y no puede perderse"
        assert s.just_released(Key.SPACE)

    def test_el_autorrepetido_no_es_un_flanco(self, entrada) -> None:
        _pulsa(entrada, Key.A)
        entrada.update()
        entrada._on_key(None, int(Key.A), 0, glfw.REPEAT, 0)
        s = entrada.update()
        assert s.pressed(Key.A)
        assert not s.just_pressed(Key.A), "REPEAT no es una pulsación nueva"

    def test_tecla_desconocida_no_revienta(self, entrada) -> None:
        entrada._on_key(None, glfw.KEY_UNKNOWN, 0, glfw.PRESS, 0)  # es -1
        entrada._on_key(None, 99999, 0, glfw.PRESS, 0)
        entrada.update()  # no debe lanzar ni corromper nada


class TestEjesYRaton:
    def test_axis(self, entrada) -> None:
        s = entrada.update()
        assert s.axis(Key.A, Key.D) == 0.0
        _pulsa(entrada, Key.D)
        assert entrada.update().axis(Key.A, Key.D) == 1.0
        _pulsa(entrada, Key.A)
        assert entrada.update().axis(Key.A, Key.D) == 0.0, "las dos a la vez se cancelan"
        _suelta(entrada, Key.D)
        assert entrada.update().axis(Key.A, Key.D) == -1.0

    def test_delta_de_raton_es_relativo_al_frame_anterior(self, entrada) -> None:
        entrada._on_cursor(None, 100.0, 50.0)
        entrada.update()  # primer frame: absorbe la posición inicial
        entrada._on_cursor(None, 110.0, 45.0)
        s = entrada.update()
        assert s.mouse == (110.0, 45.0)
        assert s.mouse_delta == (10.0, -5.0)
        s = entrada.update()
        assert s.mouse_delta == (0.0, 0.0), "sin movimiento no hay delta"

    def test_scroll_acumula_dentro_del_frame_y_se_limpia(self, entrada) -> None:
        entrada._on_scroll(None, 0.0, 1.0)
        entrada._on_scroll(None, 0.0, 2.0)
        assert entrada.update().scroll == (0.0, 3.0)
        assert entrada.update().scroll == (0.0, 0.0)

    def test_botones(self, entrada) -> None:
        entrada._on_button(None, int(MouseButton.LEFT), glfw.PRESS, 0)
        s = entrada.update()
        assert s.button(MouseButton.LEFT) and s.button_just_pressed(MouseButton.LEFT)
        entrada._on_button(None, int(MouseButton.LEFT), glfw.RELEASE, 0)
        s = entrada.update()
        assert not s.button(MouseButton.LEFT)
        assert s.button_just_released(MouseButton.LEFT)


class TestTopeDeEventos:
    def test_una_rafaga_anomala_se_descarta_en_vez_de_hundir_el_frame(self, entrada) -> None:
        """El coste de los callbacks es LINEAL en eventos (2,0–2,8 µs cada
        uno), no constante. Sin tope, una ráfaga se convierte en un pico de
        frame; con él, se convierte en un contador que el motor puede vigilar.
        """
        for _ in range(MAX_EVENTS_PER_FRAME + 40):
            _pulsa(entrada, Key.Q)
        s = entrada.update()
        assert s.dropped_events == 40
        assert s.pressed(Key.Q), "lo que sí entró se procesó"

        # El presupuesto se renueva por frame.
        _pulsa(entrada, Key.E)
        assert entrada.update().just_pressed(Key.E)


class TestCicloDeVida:
    def test_close_no_desregistra_con_None(self, monkeypatch) -> None:
        """Regresión de una trampa de pyGLFW 2.10.2.

        ``glfw.set_key_callback(win, None)`` **no** desregistra: instala un
        trampolín que envuelve el entero 0, y el siguiente evento lanza
        ``TypeError: 'int' object is not callable`` dentro de ``poll_events``.
        Revienta justo al recargar en caliente la capa que registró los
        callbacks, que es la promesa central de este motor.
        """
        instalados: dict[str, object] = {}

        def captura(nombre):
            def fn(_win, cb):
                instalados[nombre] = cb

            return fn

        for nombre in (
            "set_key_callback",
            "set_mouse_button_callback",
            "set_cursor_pos_callback",
            "set_scroll_callback",
            "set_window_focus_callback",
        ):
            monkeypatch.setattr(glfw, nombre, captura(nombre))

        class Ventana:
            _handle = object()

        inp = Input(Ventana())
        inp.close()
        assert instalados, "no se registró ningún callback"
        for nombre, cb in instalados.items():
            assert cb is not None, f"{nombre} se desregistró con None: revienta en poll_events"
            cb(None, 0, 0, 0, 0)  # el callback inerte debe ser invocable

    def test_close_es_idempotente_y_aguanta_ventana_destruida(self, entrada) -> None:
        entrada.close()
        entrada.close()
