"""Mando del Valle del Arco. Fuentes reproducibles, simulación y entrada reales."""

import json
import math
import sys
from copy import deepcopy
from types import SimpleNamespace

import glfw
import pytest
from benchmarks.fase26_control import FuenteContada, entrada_activa, pareja_mando
from games.plataformas import jugar_valle as juego
from games.plataformas import valle
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import InformeManual, foto
from games.plataformas.jugar_valle import DT, SesionValle
from games.plataformas.mando_valle import MandoValle

from engine.platform import Gamepad, Input, Key
from engine.platform import GamepadAxis as Eje
from engine.platform import GamepadButton as Boton


@pytest.fixture(scope="module")
def nivel():
    return valle.cargar()


@pytest.fixture
def partida(nivel):
    fuente = FuenteContada()
    control = ControlManual(SesionValle(nivel, manual=True), mando=MandoValle(Gamepad(fuente)))
    entrada = entrada_activa(avance=False)
    return control, entrada, fuente


def pulsar(entrada, tecla):
    entrada._on_key(None, tecla, 0, glfw.PRESS, 0)
    entrada._on_key(None, tecla, 0, glfw.RELEASE, 0)


@pytest.mark.parametrize("cruceta", [True, False])
def test_t10_traza_completa_de_avance(nivel, partida, cruceta):
    control, entrada, fuente = partida
    control.avanzar(entrada.update(), 0)
    teclado = ControlManual(SesionValle(nivel, manual=True))
    w = entrada_activa()
    if cruceta:
        fuente.press(Boton.DPAD_UP)
        fuente.set_axis(Eje.LEFT_X, 1)
    else:
        fuente.set_axis(Eje.LEFT_Y, -1)
    for paso in range(1, 586):
        assert teclado.avanzar(w.update(), DT) == control.avanzar(entrada.update(), DT) == 1
        assert foto(control.sesion) == foto(teclado.sesion)
        assert fuente.lecturas == paso + 1
    assert control.sesion.partida.meta_manual and control.sesion.terminada


@pytest.mark.parametrize("mixto", [False, True])
def test_t10_salto_unico_pendiente_y_en_tanda(nivel, partida, mixto):
    control, entrada, fuente = partida
    sesion = control.sesion
    neutra = SesionValle(nivel, manual=True)
    control.avanzar(entrada.update(), DT)
    neutra.avanzar(DT, avance=0)
    fuente.press(Boton.A)
    if mixto:
        pulsar(entrada, Key.SPACE)
    assert control.avanzar(entrada.update(), DT / 2) == 0
    assert sesion.salto_pendiente
    for i in range(8):
        assert control.avanzar(entrada.update(), DT * 8) == 8
        neutra.avanzar(DT * 8, avance=0, salto=i == 0)
        assert foto(sesion) == foto(neutra)
    assert fuente.lecturas == 10 and not sesion.salto_pendiente
    assert sesion.partida.apoyo is not None


def test_t10_teclado_breve_pausa_y_reinicio_tienen_prioridad(partida):
    control, entrada, fuente = partida
    s = control.sesion
    control.avanzar(entrada.update(), DT)
    pulsar(entrada, Key.SPACE)
    control.avanzar(entrada.update(), DT)
    assert s.partida.vel[1] > 0
    fuente.press(Boton.START)
    pulsar(entrada, Key.P)
    assert control.avanzar(entrada.update(), 60) == 0 and s.reloj.paused
    assert control.avanzar(entrada.update(), 60) == 0 and s.reloj.paused
    fuente.press(Boton.Y, Boton.A)
    pulsar(entrada, Key.P)
    assert control.avanzar(entrada.update(), 60) == 0
    nueva = s.partida
    assert nueva.pasos == 0 and not s.reloj.paused and not s.salto_pendiente
    assert control.avanzar(entrada.update(), DT) == 1 and s.partida is nueva
    assert s.reloj.dropped_steps == 0


@pytest.mark.parametrize("x,y", [(0.1, 0.1), (0, 0.18), (0.15, 0.15), (0.59, 0), (1, -1), (-1, 1)])
def test_t10_palanca_analogica_y_diagonales(nivel, partida, x, y):
    control, entrada, fuente = partida
    control.avanzar(entrada.update(), 0)
    fuente.set_axis(Eje.LEFT_X, x)
    fuente.set_axis(Eje.LEFT_Y, y)
    referencia = SesionValle(nivel, manual=True)
    radio = math.hypot(x, y)
    factor = max(0, min(1, (radio - 0.18) / 0.82)) / radio
    for _ in range(30):
        control.avanzar(entrada.update(), DT)
        referencia.avanzar(DT, x * factor, -y * factor)
    assert control.sesion.partida.pos == pytest.approx(referencia.partida.pos, abs=1e-6)
    assert control.sesion.partida.vel == pytest.approx(referencia.partida.vel, abs=1e-6)


@pytest.mark.parametrize("opuestas", [True, False])
def test_t10_mezcla_por_vector_y_oposicion(partida, opuestas):
    control, entrada, fuente = partida
    control.avanzar(entrada.update(), 0)
    fuente.set_axis(Eje.LEFT_Y, -1)
    fuente.press(Boton.DPAD_DOWN)
    entrada._on_key(None, Key.D, 0, glfw.PRESS, 0)
    if opuestas:
        entrada._on_key(None, Key.A, 0, glfw.PRESS, 0)
    control.avanzar(entrada.update(), DT * 8)
    p = control.sesion.partida
    assert p.pos[2] == 21 and (p.pos[0] == 0) == opuestas


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), float("-inf")])
def test_t11_eje_invalido_exige_reposo(partida, valor):
    control, entrada, fuente = partida
    control.avanzar(entrada.update(), DT)
    fuente.set_axis(Eje.LEFT_X, valor)
    fuente.press(Boton.START, Boton.A)
    control.avanzar(entrada.update(), DT)
    fuente.set_axis(Eje.LEFT_X, 1)
    fuente.press(Boton.Y)
    control.avanzar(entrada.update(), DT)
    p = control.sesion.partida
    assert p.pasos == 3 and p.pos == (0, 0.9, 21)
    assert not control.mando.listo


def test_t11_desconexion_en_balsa_con_salto_y_reconexion_retenida(partida):
    control, entrada, fuente = partida
    s = control.sesion
    for _ in range(60):
        s.avanzar(8 * DT)
    control.avanzar(entrada.update(), 0)
    fuente.press(Boton.A)
    control.avanzar(entrada.update(), DT / 2)
    assert s.salto_pendiente and s.partida.apoyo.source == 1
    antes = foto(s)
    fuente.connected = False
    pulsar(entrada, Key.R)
    pulsar(entrada, Key.P)
    assert control.avanzar(entrada.update(), 1) == 0
    assert control.espera and s.reloj.paused and not s.salto_pendiente
    fuente.connected = True
    fuente.press(Boton.A, Boton.START, Boton.Y, Boton.DPAD_UP)
    fuente.set_axis(Eje.LEFT_X, -1)
    for _ in range(3):
        control.avanzar(entrada.update(), 10)
        assert foto(s) == antes and not control.mando.listo
    fuente.press()
    control.avanzar(entrada.update(), 1)
    assert not control.mando.listo
    fuente.set_axis(Eje.LEFT_X, 0)
    control.avanzar(entrada.update(), 1)
    assert control.mando.listo
    fuente.press(Boton.START)
    control.avanzar(entrada.update(), 10)
    assert foto(s) == antes and not s.reloj.paused
    assert control.avanzar(entrada.update(), DT / 2) == 0
    assert control.avanzar(entrada.update(), DT / 2) == 1
    assert s.reloj.dropped_steps == 0


def test_t11_el_teclado_permite_seguir_sin_mando(partida):
    control, entrada, fuente = partida
    fuente.connected = False
    control.avanzar(entrada.update(), DT)
    fuente.connected = True
    fuente.press(Boton.START, Boton.Y)
    control.avanzar(entrada.update(), DT)
    assert control.sesion.partida.pasos == 2
    fuente.connected = False
    control.avanzar(entrada.update(), 1)
    assert control.espera
    pulsar(entrada, Key.P)
    control.avanzar(entrada.update(), 1)
    assert not control.espera
    entrada._on_key(None, Key.W, 0, glfw.PRESS, 0)
    control.avanzar(entrada.update(), DT)
    assert control.sesion.partida.pos[2] < 21


@pytest.mark.parametrize("rapida", [False, True])
def test_t11_foco_requiere_reposo_y_no_hereda_palanca(partida, rapida):
    control, entrada, fuente = partida
    control.avanzar(entrada.update(), DT)
    fuente.press(Boton.START, Boton.Y, Boton.A)
    entrada._on_focus(None, 0)
    if not rapida:
        control.avanzar(entrada.update(), 1)
        assert fuente.lecturas == 1
    entrada._on_focus(None, 1)
    control.avanzar(entrada.update(), 2)
    control.avanzar(entrada.update(), 3)
    assert control.espera and not control.mando.listo
    fuente.press()
    control.avanzar(entrada.update(), DT)
    fuente.set_axis(Eje.LEFT_Y, -1)
    fuente.press(Boton.START)
    control.avanzar(entrada.update(), 4)
    assert not control.espera
    fuente.press()
    control.avanzar(entrada.update(), DT * 8)
    assert control.sesion.partida.pos == (0, 0.9, 21)
    fuente.set_axis(Eje.LEFT_Y, 0)
    control.avanzar(entrada.update(), DT)
    fuente.set_axis(Eje.LEFT_Y, -1)
    control.avanzar(entrada.update(), DT)
    assert control.sesion.partida.pos[2] < 21


def test_t12_desconexion_sola_no_demuestra_foco(partida):
    control, entrada, fuente = partida
    informe = InformeManual()
    for i in range(6):
        fuente.connected = i != 1
        if i == 3:
            fuente.press(Boton.START)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, True)
    assert informe.desconexiones == 1
    assert informe.interrupciones == informe.completadas_start == 0
    assert informe.resultado == "incompleto"


@pytest.mark.parametrize("teclado", [False, True])
def test_t12_prueba_de_mando_necesita_start_sin_p(partida, teclado):
    control, entrada, fuente = partida
    informe = InformeManual()
    for i in range(5):
        if i in (1, 2):
            entrada._on_focus(None, i == 2)
        if i == 3:
            fuente.press(Boton.START)
            if teclado:
                pulsar(entrada, Key.P)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, not control.oculta)
    assert informe.completadas == 1 and informe.completadas_start == (not teclado)
    assert informe.resultado == ("incompleto" if teclado else "comprobado")


def pintor_simulado():
    def frame(*_, **kwargs):
        assert not kwargs["sondear"]
        pintor.frames_dibujados += 1
        return True

    ventana = SimpleNamespace(
        _handle=None, poll_events=lambda: None, should_close=False, set_title=lambda _: None
    )
    pintor = SimpleNamespace(
        frame=frame,
        ventana=ventana,
        ultimo_frame=SimpleNamespace(draws=16, instances=16),
        cerrar=lambda: None,
        frames_dibujados=0,
        gfx=SimpleNamespace(
            adapter=SimpleNamespace(name="simulado", adapter_type="CPU", backend="prueba")
        ),
    )
    return pintor


@pytest.mark.parametrize(
    "real", [False, pytest.param(True, marks=[pytest.mark.window, pytest.mark.gpu])]
)
def test_t12_desde_el_comando_hasta_el_informe(monkeypatch, nivel, tmp_path, real):
    monkeypatch.chdir(tmp_path)
    if not real:
        monkeypatch.setattr(juego, "pintor_valle", lambda _: pintor_simulado())
    tiempos = iter(i * DT for i in range(18))
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: next(tiempos), sleep=lambda _: None)
    )
    monkeypatch.setattr(juego.valle, "cargar", lambda: nivel)
    monkeypatch.setattr(sys, "argv", ["valle", "--manual", "--mando", "--informe"])
    originales = Input.update
    ciclos = iter(["inicio", "arriba", "fuera", "espera", "vuelta", "start", "avance", "escape"])
    lecturas = []
    presentes = []

    def bombear(entrada):
        nonlocal ciclo
        ciclo = next(ciclos)
        if ciclo in ("fuera", "vuelta"):
            entrada._on_focus(None, ciclo == "vuelta")
        elif ciclo == "escape":
            pulsar(entrada, Key.ESCAPE)
        return originales(entrada)

    def leer(slot):
        assert slot == 0
        lecturas.append(ciclo)
        botones = [0] * 15
        botones[Boton.START] = int(ciclo == "start")
        ejes = [0.0] * 6
        ejes[Eje.LEFT_Y] = -1.0 if ciclo in ("arriba", "avance") else 0.0
        return SimpleNamespace(buttons=botones, axes=ejes)

    ciclo = ""
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    monkeypatch.setattr(Input, "update", bombear)
    monkeypatch.setattr(glfw, "joystick_is_gamepad", lambda slot: presentes.append(slot) is None)
    monkeypatch.setattr(glfw, "get_gamepad_state", leer)
    assert juego.main() == 0
    assert lecturas == ["inicio", "arriba", "vuelta", "start", "avance"]
    assert presentes == [0] * 5
    (archivo,) = (tmp_path / "build").glob("fase26-manual-*.json")
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    assert datos["resultado"] == "comprobado" and datos["mando_habilitado"]
    assert datos["vueltas_con_start"] == datos["interrupciones"] == 1
    assert datos["muestras_con_mando_conectado"] == datos["dibujos"] == 5
    assert datos["ciclos_en_segundo_plano"] == 2 and datos["pasos_totales"] == 3
    assert datos["dibujos_en_segundo_plano"] == datos["desconexiones_de_mando"] == 0


@pytest.mark.parametrize("manual", [True, False])
def test_t12_sin_opcion_no_consulta_joystick(nivel, monkeypatch, manual):
    def prohibido(*_):
        pytest.fail("el modo anterior no consulta el mando")

    monkeypatch.setattr(glfw, "joystick_is_gamepad", prohibido)
    pintor = pintor_simulado()
    monkeypatch.setattr(juego, "pintor_valle", lambda _: pintor)
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    monkeypatch.setattr(
        pintor.ventana,
        "poll_events",
        lambda: setattr(pintor.ventana, "should_close", pintor.frames_dibujados == 2),
    )
    juego.jugar(nivel, manual)
    assert pintor.frames_dibujados == 2


def test_t12_mando_sin_manual_no_abre_ventana(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["valle", "--mando"])
    with pytest.raises(SystemExit) as salida:
        juego.main()
    assert salida.value.code == 2


@pytest.mark.parametrize("transicion", ["pausa", "reinicio", "caida"])
def test_t10_mantener_avance_en_transiciones_voluntarias(nivel, partida, transicion):
    control, entrada, fuente = partida
    control.avanzar(entrada.update(), 0)
    fuente.set_axis(Eje.LEFT_Y, -1)
    teclado = ControlManual(SesionValle(nivel, manual=True))
    w = entrada_activa()
    for ciclo in range(21):
        if ciclo == 9 and transicion == "caida":
            teclado.sesion.partida.vida = control.sesion.partida.vida = 0
        elif ciclo == 9 and transicion == "reinicio":
            pulsar(w, Key.R)
            fuente.press(Boton.Y)
        elif ciclo in (9, 11) and transicion == "pausa":
            pulsar(w, Key.P)
            fuente.press(Boton.START)
        else:
            fuente.press()
        teclado.avanzar(w.update(), DT)
        control.avanzar(entrada.update(), DT)
        assert foto(control.sesion) == foto(teclado.sesion)


def test_t10_una_copia_del_mando_conserva_los_ejes():
    fuente = FuenteContada()
    fuente.set_axis(Eje.LEFT_X, 0.59)
    original = Gamepad(fuente)
    duplicado = deepcopy(original)
    duplicado.axes = duplicado.axes.copy()
    duplicado.update()
    assert duplicado.stick(Eje.LEFT_X, Eje.LEFT_Y) == pytest.approx((0.5, 0))
    assert original.stick(Eje.LEFT_X, Eje.LEFT_Y) == (0, 0)


def test_t12_pausa_ficticia_no_acredita_start(partida, monkeypatch):
    control, entrada, fuente = partida
    informe = InformeManual()
    fuente.connected = False
    original = MandoValle.leer

    def fingir(self, estado):
        original(self, estado)
        self.pausa = fuente.lecturas == 3

    monkeypatch.setattr(MandoValle, "leer", fingir)
    for i in range(5):
        if i in (1, 2):
            entrada._on_focus(None, i == 2)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, not control.oculta)
    assert informe.muestras_conectado == 0
    assert informe.resultado == "fallo" and informe.completadas_start == 0


def test_t12_segunda_pausa_antes_del_paso_no_acredita_start(partida):
    control, entrada, fuente = partida
    informe = InformeManual()
    for i in range(7):
        if i in (1, 2):
            entrada._on_focus(None, i == 2)
        if i == 3:
            fuente.press(Boton.START)
        if i in (4, 5):
            pulsar(entrada, Key.P)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, not control.oculta)
    assert informe.resultado == "incompleto" and informe.completadas_start == 0


def test_t13_el_banco_rechaza_un_salto_de_teclado_encubierto(nivel, monkeypatch):
    original = ControlManual.avanzar

    def suplir(self, estado, dt, **kw):
        if self.mando is not None and self.sesion.partida.pasos == 12:
            self.mando.dispositivo._source.press()
            estado._key_press[Key.SPACE] = estado._key_release[Key.SPACE] = True
        return original(self, estado, dt, **kw)

    monkeypatch.setattr(ControlManual, "avanzar", suplir)
    with pytest.raises(RuntimeError, match=r"teclado.*paso 13"):
        pareja_mando(nivel, 0, lambda _: [])


def test_t13_el_banco_no_acepta_dos_pasos_por_pareja_de_ciclos(nivel, monkeypatch):
    original = SesionValle.avanzar
    llamadas = {}

    def alternar(self, dt, *args, **kwargs):
        if dt:
            llamadas[self] = i = llamadas.get(self, 0) + 1
            if i > 20:
                dt = 0 if i % 2 else 2 * DT
        return original(self, dt, *args, **kwargs)

    monkeypatch.setattr(SesionValle, "avanzar", alternar)
    with pytest.raises(RuntimeError, match="paso 21"):
        pareja_mando(nivel, 0, lambda _: [])


def test_t13_el_banco_requiere_lectura_en_cada_ciclo(nivel, monkeypatch):
    original = MandoValle.leer

    def doble(self, estado):
        original(self, estado)
        original(self, estado)

    monkeypatch.setattr(MandoValle, "leer", doble)
    with pytest.raises(RuntimeError, match="lectura"):
        pareja_mando(nivel, 0, lambda _: [])


def test_t13_el_banco_exige_alterar_el_avance(nivel, monkeypatch):
    original = MandoValle.leer

    def forzar_avance(self, estado):
        original(self, estado)
        self.avance = 1.0

    monkeypatch.setattr(MandoValle, "leer", forzar_avance)
    with pytest.raises(RuntimeError, match="trayectoria incorrecta en el paso 12"):
        pareja_mando(nivel, 0, lambda _: [])
