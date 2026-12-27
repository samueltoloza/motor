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
    monkeypatch.setattr(glfw, "get_window_attrib", lambda _, atributo: atributo == glfw.FOCUSED)
    for nombre in _CALLBACKS:
        monkeypatch.setattr(glfw, nombre, lambda *_: None)
    return Input(_VentanaFalsa())


_CALLBACKS = (
    "set_key_callback",
    "set_char_callback",
    "set_mouse_button_callback",
    "set_cursor_pos_callback",
    "set_cursor_enter_callback",
    "set_scroll_callback",
    "set_window_focus_callback",
    "set_window_iconify_callback",
)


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

    def test_el_primer_delta_es_cero_y_no_la_posicion_absoluta(self, entrada) -> None:
        """El fallo que la revisión midió como un giro de 181° en un frame.

        ``mouse`` nacía en (0,0) y el primer delta salía siendo la posición
        ABSOLUTA del cursor. Y el callback se dispara solo con abrir la ventana
        bajo el ratón, así que el salto ocurría en cada arranque sin que nadie
        tocara nada.
        """
        entrada._on_cursor(None, 640.0, 360.0)
        s = entrada.update()
        assert s.mouse == (640.0, 360.0)
        assert s.mouse_delta == (0.0, 0.0), "la primera muestra solo fija la referencia"

        entrada._on_cursor(None, 643.0, 360.0)
        assert entrada.update().mouse_delta == (3.0, 0.0)

    def test_sin_muestra_nueva_el_delta_es_cero(self, entrada) -> None:
        """Un frame sin eventos de cursor no puede repetir el delta anterior."""
        entrada._on_cursor(None, 100.0, 50.0)
        entrada.update()
        entrada._on_cursor(None, 110.0, 45.0)
        assert entrada.update().mouse_delta == (10.0, -5.0)
        assert entrada.update().mouse_delta == (0.0, 0.0)
        assert entrada.update().mouse_delta == (0.0, 0.0)

    def test_salir_y_reentrar_el_cursor_no_produce_un_salto(self, entrada) -> None:
        """Sin invalidar la referencia al salir, reentrar por el otro lado de
        la ventana daba un delta del tamaño de la ventana: medido (860, 440),
        que la cámara traduce en 172° de giro."""
        entrada._on_cursor(None, 20.0, 20.0)
        entrada.update()
        entrada._on_cursor_enter(None, 0)  # el cursor sale
        entrada._on_cursor(None, 880.0, 460.0)  # reaparece por el otro lado
        assert entrada.update().mouse_delta == (0.0, 0.0)
        entrada._on_cursor(None, 882.0, 460.0)
        assert entrada.update().mouse_delta == (2.0, 0.0), "y sigue funcionando después"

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
    def test_una_rafaga_anomala_acota_el_trabajo_de_flancos(self, entrada) -> None:
        for _ in range(MAX_EVENTS_PER_FRAME + 40):
            _pulsa(entrada, Key.Q)
        s = entrada.update()
        assert s.dropped_events == 40
        assert s.pressed(Key.Q), "lo que sí entró se procesó"

        # El presupuesto se renueva por frame.
        _pulsa(entrada, Key.E)
        assert entrada.update().just_pressed(Key.E)

    def test_un_release_descartado_no_deja_la_tecla_pulsada_para_siempre(self, entrada) -> None:
        """El fallo que la revisión adversarial marcó ALTA.

        Cuando la comprobación del cupo iba ANTES de escribir el estado
        físico, un RELEASE descartado dejaba la tecla abajo de forma
        permanente: no hay ningún camino que reconcilie ese búfer con el
        teclado del SO, así que el personaje seguía corriendo indefinidamente.
        El test anterior solo llenaba el cupo con PRESS, que es la dirección
        inocua, y por eso pasaba con el fallo dentro.
        """
        _pulsa(entrada, Key.W)
        assert entrada.update().pressed(Key.W)

        # Ráfaga que satura el cupo y, DESPUÉS, el RELEASE real de la W.
        for _ in range(MAX_EVENTS_PER_FRAME):
            _pulsa(entrada, Key.Q)
        _suelta(entrada, Key.W)
        s = entrada.update()
        assert s.dropped_events >= 1, "el escenario exige que el RELEASE se descarte"
        assert not s.pressed(Key.W), "el estado FÍSICO no puede depender del cupo"
        assert s.axis(Key.S, Key.W) == 0.0

    def test_un_boton_de_raton_descartado_tampoco_se_queda_pulsado(self, entrada) -> None:
        entrada._on_button(None, int(MouseButton.RIGHT), glfw.PRESS, 0)
        assert entrada.update().button(MouseButton.RIGHT)
        for _ in range(MAX_EVENTS_PER_FRAME):
            _pulsa(entrada, Key.Q)
        entrada._on_button(None, int(MouseButton.RIGHT), glfw.RELEASE, 0)
        assert not entrada.update().button(MouseButton.RIGHT)

    def test_dropped_events_es_por_frame(self, entrada) -> None:
        """Vivía en el estado sin reiniciarse: un vigilante escrito como
        ``if state.dropped_events:`` quedaba disparado para siempre desde el
        primer descarte."""
        for _ in range(MAX_EVENTS_PER_FRAME + 10):
            _pulsa(entrada, Key.Q)
        assert entrada.update().dropped_events == 10
        for _ in range(3):
            assert entrada.update().dropped_events == 0


class TestInterrupciones:
    @pytest.mark.parametrize("foco,minimizada", [(False, False), (True, True), (False, True)])
    def test_estado_inicial_sin_callback(self, monkeypatch, foco, minimizada):
        atributos = {glfw.FOCUSED: foco, glfw.ICONIFIED: minimizada}
        monkeypatch.setattr(glfw, "get_window_attrib", lambda _, atributo: atributos[atributo])
        for nombre in _CALLBACKS:
            monkeypatch.setattr(glfw, nombre, lambda *_: None)
        entrada = Input(_VentanaFalsa())
        assert entrada.state.focused == foco and entrada.state.iconified == minimizada
        estado = entrada.update()
        assert estado.focused == foco and estado.iconified == minimizada
        assert estado.interrupted
        assert entrada.update() is estado and not estado.interrupted

    @pytest.mark.parametrize("carga", [0, MAX_EVENTS_PER_FRAME])
    @pytest.mark.parametrize("prioridad", [True, False])
    def test_perdida_y_vuelta_en_un_bombeo_incluso_con_cola_llena(self, entrada, carga, prioridad):
        if prioridad:
            entrada = Input(_VentanaFalsa(), priority_keys=(Key.ESCAPE,))
        _pulsa(entrada, Key.W)
        entrada.update()
        for _ in range(carga):
            _pulsa(entrada, Key.Q)
        entrada._on_focus(None, 0)
        _suelta(entrada, Key.W)
        entrada._on_iconify(None, 1)
        entrada._on_focus(None, 1)
        entrada._on_iconify(None, 0)
        _pulsa(entrada, Key.ESCAPE)
        _suelta(entrada, Key.ESCAPE)
        estado = entrada.update()
        assert estado.focused and not estado.iconified and estado.interrupted
        assert not estado.pressed(Key.W) and not estado.pressed(Key.ESCAPE)
        assert estado.just_pressed(Key.ESCAPE) == (prioridad or not carga)
        assert estado.just_released(Key.ESCAPE) == (prioridad or not carga)
        assert estado.dropped_events == ((1 if prioridad else 3) if carga else 0)
        if not carga:
            assert estado.just_released(Key.W) and estado.just_released(Key.ESCAPE)
        entrada.update()
        assert not estado.just_pressed(Key.ESCAPE) and not estado.interrupted


class TestCicloDeVida:
    def test_fallo_de_instalacion_parcial_desconecta_los_anteriores(self, monkeypatch):
        instalados = {}

        def instalar(nombre, funcion):
            if nombre == "set_window_iconify_callback":
                raise RuntimeError("fallo provocado")
            instalados[nombre] = funcion

        monkeypatch.setattr(glfw, "get_window_attrib", lambda _, atributo: atributo == glfw.FOCUSED)
        for nombre in _CALLBACKS:
            monkeypatch.setattr(glfw, nombre, lambda _, fn, n=nombre: instalar(n, fn))
        with pytest.raises(RuntimeError, match="fallo provocado"):
            Input(_VentanaFalsa())
        assert len(instalados) == len(_CALLBACKS) - 1
        assert all(getattr(fn, "__self__", None) is None for fn in instalados.values())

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

        for nombre in _CALLBACKS:
            monkeypatch.setattr(glfw, nombre, captura(nombre))
        monkeypatch.setattr(glfw, "get_window_attrib", lambda _, atributo: atributo == glfw.FOCUSED)

        class Ventana:
            _handle = object()

        inp = Input(Ventana())
        inp.close()
        assert set(instalados) == set(_CALLBACKS)
        assert instalados, "no se registró ningún callback"
        for nombre, cb in instalados.items():
            assert cb is not None, f"{nombre} se desregistró con None: revienta en poll_events"
            cb(None, 0, 0, 0, 0)  # el callback inerte debe ser invocable

    def test_close_es_idempotente_y_aguanta_ventana_destruida(self, entrada) -> None:
        entrada.close()
        entrada.close()
