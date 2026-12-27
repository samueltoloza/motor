"""Práctica a cámara lenta y paso suelto en el Valle del Arco."""

import json
from types import SimpleNamespace

import glfw
import numpy as np
import pytest
from benchmarks.fase26_control import FuenteContada, entrada_activa
from benchmarks.fase26_tiempo import pareja_tiempo, pulsar
from games.plataformas import jugar_valle as juego
from games.plataformas import valle
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import InformeManual, foto, foto_fisica
from games.plataformas.jugar_valle import DT, SesionValle
from games.plataformas.mando_valle import MandoValle

from engine.core import GameClock
from engine.platform import Gamepad, Input, Key, Window
from engine.platform import GamepadButton as Boton
from engine.platform.input import MAX_EVENTS_PER_FRAME


@pytest.fixture(scope="module")
def nivel():
    return valle.cargar()


@pytest.fixture
def manual(nivel):
    return SesionValle(nivel, manual=True)


@pytest.fixture
def mixto(manual):
    fuente = FuenteContada()
    control = ControlManual(manual, mando=MandoValle(Gamepad(fuente)))
    entrada = entrada_activa(avance=False)
    control.avanzar(entrada.update(), 0)
    return control, entrada, fuente


@pytest.mark.parametrize("escala", [0, 0.25, 1, 2])
def test_t14_paso_explicito_del_reloj(escala):
    reloj = GameClock()
    reloj.advance(1)
    reloj.advance(0.75 * DT)
    with pytest.raises(ValueError):
        reloj.step_once()
    reloj.scale = escala
    reloj.pause()
    for i in range(1, 5):
        assert reloj.step_once() == 1
        assert reloj.paused and reloj.scale == escala
        assert reloj.sim_frame == 8 + i and reloj.wall_frame == 2 + i
        assert reloj.dropped_steps == 52
    reloj.resume()
    reloj.scale = 1
    assert reloj.advance(DT / 2) == 0


@pytest.mark.parametrize("campo", ["scale", "fixed_dt"])
def test_t14_reloj_corrupto_no_puede_avanzar_en_pausa(campo):
    reloj = GameClock(paused=True)
    setattr(reloj, campo, float("nan"))
    with pytest.raises(ValueError):
        reloj.step_once()
    assert reloj.wall_frame == reloj.sim_frame == 0


def test_t14_pausa_externa_no_hereda_salto_al_avanzar(nivel, manual):
    referencia = SesionValle(nivel, manual=True)
    referencia.avanzar(2 * DT)
    manual.avanzar(DT)
    manual.avanzar(DT / 2, salto=True)
    assert manual.salto_pendiente
    manual.reloj.pause()
    assert manual.avanzar(1, paso_unico=True) == 1
    assert not manual.salto_pendiente and foto(manual) == foto(referencia)


def test_t14_la_escala_aplica_al_intervalo_siguiente_con_fraccion_y_salto(manual):
    s = manual
    s.avanzar(DT)
    assert s.avanzar(DT / 2) == 0
    assert s.avanzar(DT, cambiar_velocidad=True) == 1
    assert s.reloj.scale == 0.25
    assert s.avanzar(DT, salto=True) == 0 and s.salto_pendiente
    assert s.avanzar(DT) == 1 and s.partida.vel[1] > 0
    assert not s.salto_pendiente
    assert [s.avanzar(DT), s.avanzar(DT, cambiar_velocidad=True)] == [0, 0]
    assert s.reloj.scale == 1 and s.avanzar(DT / 2) == 1
    assert s.partida.pasos == s.reloj.sim_frame == 4


@pytest.mark.parametrize("modo", ["lento", "pausa", "pausa_lenta"])
def test_t14_traza_hasta_meta_y_salto_en_el_paso_13(nivel, manual, modo):
    s = manual
    referencia = SesionValle(nivel, manual=True).partida
    entrada = entrada_activa()
    control = ControlManual(s)
    pausada = modo != "lento"
    if modo != "pausa":
        pulsar(entrada, Key.B)
    control.avanzar(entrada.update(), 0)
    if pausada:
        pulsar(entrada, Key.P)
        control.avanzar(entrada.update(), 100)
    for paso in range(1, 587):
        if paso == 13:
            pulsar(entrada, Key.SPACE)
        if pausada:
            pulsar(entrada, Key.X)
            assert control.avanzar(entrada.update(), 30) == 1
        else:
            for sub in range(4):
                assert control.avanzar(entrada.update(), DT) == int(sub == 3)
        referencia.paso(0, 1, paso == 13)
        assert foto_fisica(s.partida) == foto_fisica(referencia)
        assert s.reloj.sim_frame == paso and s.reloj.paused == pausada
        assert s.terminada == (paso == 586)
    assert s.reloj.wall_frame == (588 if pausada else 2345)
    assert s.reloj.dropped_steps == 0 and s.partida.meta_manual
    assert s.avanzar(1, paso_unico=True) == 0


def test_t14_descartes_y_reinicio_restauran_velocidad(manual):
    assert manual.avanzar(1, cambiar_velocidad=True) == 8
    assert manual.reloj.dropped_steps == 52
    assert manual.avanzar(1) == 8
    assert manual.reloj.dropped_steps == 59
    manual.avanzar(1, pausa=True)
    assert manual.avanzar(1, reinicio=True, paso_unico=True, cambiar_velocidad=True) == 0
    assert not manual.reloj.paused and manual.reloj.scale == 1
    assert manual.reloj.dropped_steps == 59 and manual.avanzar(DT) == 1


@pytest.mark.parametrize("orden", ["pausa", "reinicio"])
def test_t14_caer_en_paso_suelto_conserva_la_postura_hasta_una_orden(manual, orden):
    s = manual
    s.avanzar(0, cambiar_velocidad=True)
    s.avanzar(0, pausa=True)
    s.partida.pos = (100, -1.999, 100)
    assert s.avanzar(1, paso_unico=True) == 1
    assert s.partida.perdido
    antes = foto(s)
    for x in (False, True):
        assert s.avanzar(1, paso_unico=x) == 0
        assert foto(s) == antes and s.reloj.paused
    s.avanzar(1, **{orden: True})
    if orden == "pausa":
        s.avanzar(1)
    assert s.partida.pasos == 0 and not s.partida.perdido and s.reloj.scale == 1


@pytest.mark.parametrize("tecla", [Key.B, Key.X])
@pytest.mark.parametrize("origen", ["teclado", "mando", "ambos"])
def test_t15_un_flanco_sostenido_no_se_repite(mixto, tecla, origen):
    control, entrada, fuente = mixto
    s = control.sesion
    if tecla == Key.X:
        pulsar(entrada, Key.P)
        control.avanzar(entrada.update(), 0)
    if origen != "mando":
        entrada._on_key(None, tecla, 0, glfw.PRESS, 0)
    if origen != "teclado":
        fuente.press(Boton.B if tecla == Key.B else Boton.X)
    for _ in range(8):
        if origen != "mando":
            entrada._on_key(None, tecla, 0, glfw.REPEAT, 0)
        control.avanzar(entrada.update(), 0)
    assert s.reloj.scale == (0.25 if tecla == Key.B else 1)
    assert s.partida.pasos == int(tecla == Key.X)


@pytest.mark.parametrize("boton", [Boton.B, Boton.X])
def test_t15_reconectar_con_el_boton_pulsado_no_habilita_el_mando(mixto, boton):
    control, entrada, fuente = mixto
    fuente.connected = False
    control.avanzar(entrada.update(), 1)
    fuente.connected = True
    fuente.press(boton)
    control.avanzar(entrada.update(), 1)
    fuente.press(boton, Boton.START)
    control.avanzar(entrada.update(), 1)
    assert control.espera and not control.mando.listo
    fuente.press()
    control.avanzar(entrada.update(), 1)
    fuente.press(Boton.START)
    control.avanzar(entrada.update(), 1)
    assert not control.espera and control.sesion.partida.pasos == 0


def test_t15_proteccion_tiene_prioridad_incluso_desde_pausa_lenta(mixto):
    control, entrada, fuente = mixto
    for tecla in (Key.B, Key.P):
        pulsar(entrada, tecla)
        control.avanzar(entrada.update(), DT)
    s = control.sesion
    antes = foto(s)
    for activo in (False, True, True):
        entrada._on_focus(None, activo)
        for tecla in (Key.X, Key.B, Key.R, Key.SPACE):
            pulsar(entrada, tecla)
        fuente.press(Boton.X, Boton.B)
        assert control.avanzar(entrada.update(), 60) == 0
        assert foto(s) == antes and s.reloj.scale == 0.25 and control.espera
    fuente.press()
    pulsar(entrada, Key.P)
    pulsar(entrada, Key.X)
    control.avanzar(entrada.update(), 60)
    assert not control.espera and not s.reloj.paused and foto(s) == antes
    assert control.avanzar(entrada.update(), DT) == 0 and not s.salto_pendiente


def test_t15_prioridad_y_salto_con_cupo_saturado(mixto):
    control, entrada, _ = mixto
    for teclas in [(Key.B,), (Key.X, Key.P), (Key.SPACE, Key.X, Key.B)]:
        for _ in range(MAX_EVENTS_PER_FRAME // 2):
            pulsar(entrada, Key.Q)
        for tecla in teclas:
            pulsar(entrada, tecla)
        control.avanzar(entrada.update(), DT)
    s = control.sesion
    assert s.reloj.paused and s.reloj.scale == 0.25
    assert s.partida.pasos == 2 and s.partida.vel[1] > 0
    assert s.reloj.dropped_steps == 0


def test_t15_salto_ajeno_al_paso_no_se_almacena(mixto):
    control, entrada, _ = mixto
    for tecla in (Key.X, Key.P, Key.SPACE, Key.X):
        pulsar(entrada, tecla)
        control.avanzar(entrada.update(), DT)
    assert control.sesion.partida.pasos == 2
    assert control.sesion.partida.vel[1] == 0
    assert not control.sesion.salto_pendiente


def test_t15_el_automatico_no_admite_ordenes_de_practica(nivel):
    s = SesionValle(nivel, manual=False)
    assert s.avanzar(DT, cambiar_velocidad=True) == 1 and s.reloj.scale == 1
    s.avanzar(DT, pausa=True)
    assert s.avanzar(1, paso_unico=True) == 0 and s.partida.pasos == 1


def test_t16_el_monitor_descubre_deriva_de_escala_en_suspension(mixto):
    control, entrada, _ = mixto
    informe = InformeManual()
    entrada._on_focus(None, 0)
    control.avanzar(entrada.update(), 1, informe=informe)
    informe.despues(control.sesion, False)
    control.sesion.reloj.scale = 0.25
    control.avanzar(entrada.update(), 1, informe=informe)
    informe.despues(control.sesion, False)
    assert informe.resultado == "fallo"


def test_t16_el_mando_puede_inspeccionar_un_salto_y_seguir_a_un_cuarto(mixto):
    control, entrada, fuente = mixto
    informe = InformeManual()
    s = control.sesion
    for botones in ((Boton.B,), (Boton.START,), (Boton.X, Boton.A), (), (Boton.START,)):
        fuente.press(*botones)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(s, True)
    assert not s.reloj.paused and s.reloj.scale == 0.25
    assert s.partida.pasos == 2 and s.partida.vel[1] > 0
    fuente.press()
    for _ in range(4):
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(s, True)
    assert s.partida.pasos == informe.pasos == 3
    assert informe.pasos_sueltos == informe.pasos_lentos == informe.cambios_velocidad == 1
    assert informe.resultado == "incompleto"  # Aún no se ha cambiado de ventana.


@pytest.mark.parametrize("hz", [30, 60, 120, 144])
def test_t14_escalas_mixtas_con_referencia_entera(hz):
    reloj = GameClock()
    cuartos = 0
    for i in range(hz * 10):
        escala = 1 if i % 4 else 4
        reloj.scale = escala / 4
        reloj.advance(1 / hz)
        cuartos += escala
        assert reloj.sim_frame == (cuartos * 60) // (4 * hz)
        assert reloj.dropped_steps == 0


def test_t16_pasos_en_pausa_no_acreditan_avance_visible(mixto):
    control, entrada, fuente = mixto
    informe = InformeManual()
    for i in range(6):
        if i == 0:
            pulsar(entrada, Key.P)
        if i == 1:
            pulsar(entrada, Key.X)
        if i in (2, 3):
            entrada._on_focus(None, i == 3)
        if i == 4:
            fuente.press(Boton.START)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, not control.oculta)
    assert informe.pasos_sueltos == 1 and informe.pasos == 2
    assert informe.resultado == "incompleto"


@pytest.mark.parametrize("boton", [Boton.B, Boton.X])
def test_t16_el_monitor_contrasta_la_orden_ficticia_con_el_dispositivo(mixto, monkeypatch, boton):
    control, entrada, _ = mixto
    informe = InformeManual()
    if boton == Boton.X:
        pulsar(entrada, Key.P)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, True)
    original = MandoValle.leer

    def sabotaje(self, estado):
        original(self, estado)
        self.cambiar_velocidad = boton == Boton.B
        self.paso_unico = boton == Boton.X

    monkeypatch.setattr(MandoValle, "leer", sabotaje)
    control.avanzar(entrada.update(), DT, informe=informe)
    informe.despues(control.sesion, True)
    assert informe.resultado == "fallo"


@pytest.mark.parametrize("fallo", ["reloj", "reinicio"])
def test_t16_un_paso_no_puede_contar_dos_ciclos_ni_reiniciar(mixto, fallo):
    control, entrada, _ = mixto
    informe = InformeManual()
    for tecla in (Key.P, Key.X):
        pulsar(entrada, tecla)
        control.avanzar(entrada.update(), DT, informe=informe)
        if tecla == Key.X:
            if fallo == "reloj":
                control.sesion.reloj.wall_frame += 1
            else:
                control.sesion.reiniciar()
        informe.despues(control.sesion, True)
    assert informe.resultado == "fallo"


@pytest.mark.gpu
@pytest.mark.window
def test_t16_ventana_real_titulos_imagen_y_json(nivel, monkeypatch, tmp_path):
    from engine.runtime import Engine

    monkeypatch.chdir(tmp_path)
    eventos = iter(
        [
            (Key.B,),
            (),
            (Key.P,),
            (Key.SPACE, Key.X),
            (),
            (Key.P,),
            (),
            (Key.P,),
            (False,),
            (True,),
            (Key.P,),
            (Key.B,),
            (Key.ESCAPE,),
        ]
    )
    ciclo = -1
    titulos = {}
    capturas = {}
    actualizar = Input.update
    draw_step = Engine.step
    titular = Window.set_title

    def muestra(entrada):
        nonlocal ciclo
        ciclo += 1
        for evento in next(eventos):
            if isinstance(evento, bool):
                entrada._on_focus(None, evento)
            else:
                pulsar(entrada, evento)
        return actualizar(entrada)

    def titulo(ventana, texto):
        titulos[ciclo] = texto
        titular(ventana, texto)

    def frame(runtime, *args, **kwargs):
        # La entrada actualiza el índice dentro de step.
        capture = ciclo + 1 in (2, 3, 4)
        if capture:
            width, height = runtime.surface.size
            runtime.request_backbuffer_read(width=width, height=height)
        stats = draw_step(runtime, *args, **kwargs)
        if capture:
            assert stats.rendered
            capturas[ciclo] = np.frombuffer(runtime.last_backbuffer, dtype=np.uint8).reshape(
                height, width, 4
            )
        return stats

    monkeypatch.setattr(
        juego,
        "time",
        SimpleNamespace(perf_counter=lambda: (ciclo + 1) * 4 * DT, sleep=lambda _: None),
    )
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    monkeypatch.setattr(Input, "update", muestra)
    monkeypatch.setattr(Window, "set_title", titulo)
    monkeypatch.setattr(Engine, "step", frame)
    p = juego.jugar(nivel, True, informe=InformeManual())
    assert p.pasos == 8
    assert "0,25x" in titulos[0] and "Paso 5" in titulos[2] and "Paso 6" in titulos[3]
    assert "X para" in titulos[7] and "X para" not in titulos[8] and "Pausa" in titulos[8]
    assert "0,25x" in titulos[10] and "0,25x" not in titulos[11]
    assert np.count_nonzero(capturas[2] != capturas[3]) > 0
    np.testing.assert_array_equal(capturas[3], capturas[4])
    (archivo,) = (tmp_path / "build").glob("fase26-manual-*.json")
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    assert datos["resultado"] == "comprobado"
    assert datos["pasos_totales"] == 8 and datos["pasos_descartados"] == 0
    assert datos["pasos_en_pausa"] == 1 and datos["pasos_en_camara_lenta"] == 3
    assert datos["cambios_de_velocidad"] == 2 and datos["escala_final"] == 1
    assert datos["dibujos"] == 11 and datos["ciclos"] == 12


@pytest.mark.parametrize("pausa", [False, True])
def test_t17_banco_rechaza_avanzar_sin_orden_o_sin_tiempo(nivel, monkeypatch, pausa):
    original = ControlManual.avanzar

    def forzar(self, estado, dt):
        if self.sesion.reloj.paused:
            estado._key_press[Key.X] = True
        if self.sesion.reloj.scale == 0.25:
            dt = 4 * DT
        return original(self, estado, dt)

    monkeypatch.setattr(ControlManual, "avanzar", forzar)
    with pytest.raises(RuntimeError, match="paso 0"):
        pareja_tiempo(nivel, pausa, 0, lambda _: [])


@pytest.mark.parametrize("pausa", [False, True])
def test_t17_banco_detecta_orden_ignorada(nivel, monkeypatch, pausa):
    original = ControlManual.avanzar

    def sabotaje(self, estado, dt):
        estado._key_press[Key.X if pausa else Key.B] = False
        return original(self, estado, dt)

    monkeypatch.setattr(ControlManual, "avanzar", sabotaje)
    with pytest.raises(RuntimeError, match=r"muestra 1|paso 0"):
        pareja_tiempo(nivel, pausa, 0, lambda _: [])
