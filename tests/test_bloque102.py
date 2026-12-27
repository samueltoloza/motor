"""Marca de práctica. Comprobar tanto la imagen recuperada como la continuación."""

import json
from copy import copy
from types import SimpleNamespace

import numpy as np
import pytest
from benchmarks.fase26_control import FuenteContada, entrada_activa
from benchmarks.fase26_marca import pareja_marca
from benchmarks.fase26_tiempo import pulsar
from games.plataformas import jugar_valle as juego
from games.plataformas import valle
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import InformeManual, foto, foto_fisica
from games.plataformas.jugar_valle import DT, MarcaPractica, SesionValle
from games.plataformas.mando_valle import MandoValle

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


def recorrer(sesion, n):
    for _ in range(n // 8):
        assert sesion.avanzar(8 * DT) == 8
    if n % 8:
        assert sesion.avanzar((n % 8) * DT) == n % 8


@pytest.mark.parametrize("paso", [0, 40, 250, 320, 480])
def test_t18_dos_vueltas_y_traza_completa_hasta_la_meta(nivel, manual, paso):
    s = manual
    directa = SesionValle(nivel, manual=True).partida
    for i in range(paso):
        salto = paso == 40 and i == 12
        s.avanzar(DT, salto=salto)
        directa.paso(salto=salto)
    if paso == 40:
        assert s.partida.apoyo is None and s.partida.vel[1] < 0
    if paso in (250, 320):
        assert s.partida.apoyo.surface_id == (valle.RESBALADIZO if paso == 250 else valle.LODO)
    if paso == 480:
        assert s.partida.apoyo.source == 1 and s.partida.mundo.support == [1]
    original = s.partida
    antes = foto_fisica(directa)
    assert s.avanzar(10, marcar=True) == 0
    assert s.marca.paso == paso and s.reloj.paused and foto_fisica(s.partida) == antes
    for lateral in (1, -1):
        for _ in range(8):
            s.avanzar(0, lateral=lateral, avance=0, paso_unico=True)
        assert foto_fisica(s.partida) != antes
        vieja = s.partida
        assert s.avanzar(15, volver=True) == 0
        p = s.partida
        assert p is not vieja and foto_fisica(p) == antes
        assert p.rejilla is original.rejilla and p.movil is original.movil
        assert p.consultas is original.consultas
        assert p.mundo is not vieja.mundo and p.estadisticas is not vieja.estadisticas
        assert not np.shares_memory(p.camara.eye, vieja.camara.eye)
        assert s.reloj.paused and s.reloj.sim_frame == paso and not s.salto_pendiente
    s.avanzar(0, pausa=True)
    final = 586 if paso == 40 else 585
    for _ in range(paso, final):
        directa.paso()
        assert s.avanzar(DT) == 1
        assert foto_fisica(s.partida) == foto_fisica(directa)
    assert s.partida.meta_manual and s.terminada and s.reloj.dropped_steps == 0


@pytest.mark.parametrize("x", [-3.8, 3.8])
def test_t18_no_se_aplica_dos_veces_el_efecto_de_una_placa(manual, x):
    s = manual
    s.partida.pos = (x, 1.02, 15.0)
    s.avanzar(DT, avance=0)
    assert s.partida.apoyo.surface_id == (valle.DANIO if x < 0 else valle.IMPULSO)
    s.avanzar(0, marcar=True)
    s.avanzar(0, avance=0, paso_unico=True)
    esperado = foto(s)
    assert s.partida.vida == (90 if x < 0 else 100)
    if x > 0:
        assert s.partida.vel[1] == pytest.approx(8.7)
    for _ in range(3):
        s.avanzar(1, volver=True)
        s.avanzar(0, avance=0, paso_unico=True)
        assert foto(s) == esperado


def test_t18_fuentes_independientes_incluso_con_movimiento_sin_consumir(manual):
    recorrer(manual, 480)
    mundo = manual.partida.mundo
    x, y, z = mundo.source_origin(1)
    mundo.set_translation(1, x + 0.1, y, z)
    copia = mundo.fork()
    assert copia.support is not mundo.support and copia.support_contacts == mundo.support_contacts
    mundo.set_translation(1, x + 0.3, y, z)
    copia.set_translation(1, x + 0.2, y, z)
    assert copia.source_origin(1) == (x + 0.2, y, z)
    assert mundo.source_origin(1) == (x + 0.3, y, z)
    for rama, transporte in ((copia, 0.2), (mundo, 0.3)):
        datos = {}
        rama.step(
            [manual.partida.pos],
            [manual.partida.vel],
            dt=DT,
            gravity=-18.0,
            height=juego.BODY_HEIGHT,
            stats=datos,
        )
        assert datos["transported"] == pytest.approx(transporte)
    copia.support[0] = -1
    assert mundo.support == [1]


def test_t19_escala_salto_y_contadores_al_volver(manual):
    s = manual
    s.avanzar(DT, cambiar_velocidad=True)
    s.avanzar(2 * DT, salto=True)
    assert s.salto_pendiente
    s.avanzar(30, marcar=True, salto=True)
    assert not s.salto_pendiente and s.marca.escala == 0.25
    s.avanzar(1, pausa=True)
    s.avanzar(1, cambiar_velocidad=True)
    assert s.reloj.scale == 1 and s.reloj.dropped_steps == 7
    s.avanzar(0, salto=True)
    s.avanzar(60, volver=True, salto=True)
    assert s.reloj.wall_frame == 7 and s.reloj.sim_frame == 1
    assert s.reloj.scale == 0.25 and s.reloj.paused and not s.salto_pendiente
    s.avanzar(20, pausa=True)
    assert s.avanzar(3 * DT) == 0 and s.avanzar(DT) == 1
    assert s.reloj.dropped_steps == 7 and s.partida.pos[1] == pytest.approx(0.9)


@pytest.mark.parametrize("orden", ["marcar", "volver"])
def test_t19_intervalo_invalido_no_cambia_la_marca(manual, orden):
    manual.avanzar(DT, marcar=True)
    marca = manual.marca
    manual.avanzar(DT, paso_unico=True)
    previa = foto(manual)
    with pytest.raises(ValueError):
        manual.avanzar(float("nan"), **{orden: True})
    assert manual.marca is marca and foto(manual) == previa


@pytest.mark.parametrize("tipo", ["activa", "pausada", "reiniciada"])
def test_t19_una_caida_no_borra_ni_sobrescribe_la_marca(manual, tipo):
    s = manual
    recorrer(s, 40)
    antes = foto(s)
    s.avanzar(0, marcar=True)
    if tipo != "pausada":
        s.avanzar(0, pausa=True)
    s.partida.vida = 0
    if tipo == "reiniciada":
        s.avanzar(DT, marcar=True)
        assert s.partida.pasos == 0
    if tipo == "pausada":
        s.avanzar(1, marcar=True)
        assert s.partida.vida == 0
    s.avanzar(DT, volver=True)
    assert foto(s) == antes and s.reloj.paused
    s.avanzar(DT, reinicio=True, volver=True)
    assert s.marca is None and not s.reloj.paused
    assert s.avanzar(DT, volver=True) == 1


def test_t19_sustituir_marca_y_resolver_ordenes_simultaneas(manual):
    s = manual
    s.avanzar(1, pausa=True, marcar=True)
    assert s.reloj.paused and s.marca is None
    s.avanzar(1, marcar=True, volver=True, paso_unico=True)
    assert s.marca.paso == 0
    s.avanzar(1, paso_unico=True)
    s.avanzar(1, marcar=True, cambiar_velocidad=True, paso_unico=True)
    assert s.marca.paso == 1 and s.reloj.scale == 1
    s.avanzar(1, paso_unico=True)
    s.avanzar(1, marcar=True, volver=True, paso_unico=True)
    assert s.marca.paso == 1 and s.partida.pasos == 1


@pytest.mark.parametrize("mando", [True, False])
def test_t19_flanco_unico_teclado_saturado_y_mando_retenido(mixto, mando):
    control, entrada, fuente = mixto
    s = control.sesion
    for tecla, boton in ((Key.C, Boton.LEFT_BUMPER), (Key.Z, Boton.RIGHT_BUMPER)):
        if mando:
            fuente.press(boton)
        else:
            for _ in range(MAX_EVENTS_PER_FRAME // 2):
                pulsar(entrada, Key.Q)
            pulsar(entrada, tecla)
        control.avanzar(entrada.update(), 1)
        assert s.marca.paso == s.partida.pasos == 0 and s.reloj.paused
        pulsar(entrada, Key.X)
        control.avanzar(entrada.update(), 1)
        control.avanzar(entrada.update(), 1)
        assert s.partida.pasos == 1 and s.marca.paso == 0
    fuente.press(Boton.Y)
    control.avanzar(entrada.update(), DT)
    assert s.marca is None


@pytest.mark.parametrize("boton", [Boton.LEFT_BUMPER, Boton.RIGHT_BUMPER])
@pytest.mark.parametrize("interrupcion", ["foco", "minimizar", "desconexion"])
def test_t19_seguridad_y_reconexion_exigen_orden_nueva(mixto, boton, interrupcion):
    control, entrada, fuente = mixto
    s = control.sesion
    pulsar(entrada, Key.C)
    control.avanzar(entrada.update(), DT)
    pulsar(entrada, Key.X)
    control.avanzar(entrada.update(), DT)
    marca = s.marca
    antes = foto(s)
    for i in range(3):
        if interrupcion == "desconexion":
            fuente.connected = i != 0
        elif interrupcion == "foco":
            entrada._on_focus(None, i != 0)
        else:
            entrada._on_iconify(None, i == 0)
        fuente.press(boton)
        pulsar(entrada, Key.C)
        pulsar(entrada, Key.Z)
        control.avanzar(entrada.update(), 1)
        assert control.espera and foto(s) == antes and s.marca is marca
    fuente.press(boton, Boton.START)
    control.avanzar(entrada.update(), 1)
    assert control.espera and not control.mando.listo
    fuente.press()
    control.avanzar(entrada.update(), DT)
    fuente.press(Boton.START, boton)
    control.avanzar(entrada.update(), 1)
    assert not control.espera and foto(s) == antes and s.marca is marca


def test_t19_automatico_ignora_marca_y_vuelta(nivel):
    s = SesionValle(nivel, manual=False)
    assert s.avanzar(DT, marcar=True, volver=True) == 1 and s.marca is None


@pytest.mark.parametrize("mando", [False, True])
def test_t20_historial_con_reinicio_automatico_y_vuelta(mixto, mando):
    control, entrada, fuente = mixto
    s = control.sesion
    informe = InformeManual()
    for i in range(11):
        if i in (3, 8):
            if mando:
                fuente.press(Boton.LEFT_BUMPER if i == 3 else Boton.RIGHT_BUMPER)
            else:
                pulsar(entrada, Key.C if i == 3 else Key.Z)
        else:
            fuente.press()
        if i in (4, 9):
            pulsar(entrada, Key.X)
        if i == 5:
            pulsar(entrada, Key.P)
        if i == 6:
            s.partida.vida = 0
        if i == 10:
            pulsar(entrada, Key.R)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(s, True)
    assert informe.pasos == 6 and informe.pasos_sueltos == 2
    assert informe.reinicios == 2 and informe.marcas == informe.retornos == 1
    assert informe.resultado == "incompleto" and s.marca is None


@pytest.mark.gpu
@pytest.mark.window
def test_t20_imagen_y_contadores_al_repetir_salto_en_ventana(nivel, monkeypatch, tmp_path):
    from engine.runtime import Engine

    monkeypatch.chdir(tmp_path)
    eventos = [
        (),
        (Key.C,),
        (Key.X, Key.SPACE),
        (Key.Z,),
        (Key.X, Key.SPACE),
        (Key.Z,),
        (Key.P,),
        (),
        (False,),
        (True,),
        (Key.P,),
        (),
        (Key.ESCAPE,),
    ]
    ciclo = -1
    capturas = {}
    titulos = {}
    actualizar = Input.update
    draw_step = Engine.step
    titular = Window.set_title

    def muestra(entrada):
        nonlocal ciclo
        ciclo += 1
        for evento in eventos[ciclo]:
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
        capture = 1 <= ciclo + 1 <= 5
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
        juego, "time", SimpleNamespace(perf_counter=lambda: (ciclo + 1) * DT, sleep=lambda _: None)
    )
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    monkeypatch.setattr(Input, "update", muestra)
    monkeypatch.setattr(Window, "set_title", titulo)
    monkeypatch.setattr(Engine, "step", frame)
    p = juego.jugar(nivel, True, informe=InformeManual())
    assert p.pasos == 3
    assert "Marca 1" in titulos[1] and "Paso 2" in titulos[2]
    assert titulos[1] == titulos[3] == titulos[5] and "Z para" not in titulos[8]
    assert np.count_nonzero(capturas[1] != capturas[2]) > 0
    for i in (3, 5):
        np.testing.assert_array_equal(capturas[1], capturas[i])
    np.testing.assert_array_equal(capturas[2], capturas[4])
    (archivo,) = (tmp_path / "build").glob("fase26-manual-*.json")
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    assert datos["resultado"] == "comprobado"
    assert datos["marcas_creadas"] == datos["paso_marcado"] == 1
    assert datos["vueltas_a_marca"] == datos["pasos_en_pausa"] == 2
    assert datos["ciclos"] == 12 and datos["dibujos"] == 11
    assert datos["pasos_totales"] == 5 and datos["reinicios"] == datos["pasos_descartados"] == 0


def test_t20_vuelta_ficticia_al_paso_cero(mixto, monkeypatch):
    control, entrada, _ = mixto
    informe = InformeManual()
    for tecla in (Key.C, Key.P, None):
        if tecla is not None:
            pulsar(entrada, tecla)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(control.sesion, True)
    original = MandoValle.leer

    def inyectar(self, estado):
        original(self, estado)
        self.volver = True

    monkeypatch.setattr(MandoValle, "leer", inyectar)
    control.avanzar(entrada.update(), DT, informe=informe)
    informe.despues(control.sesion, True)
    assert informe.resultado == "fallo"


@pytest.mark.parametrize("delta", [-2, 9])
def test_t20_avance_manipulado(manual, delta):
    manual.avanzar(3 * DT)
    informe = InformeManual()
    informe.antes(manual, entrada_activa().update())
    manual.avanzar(0)
    manual.partida.pasos += delta
    manual.reloj.restore(manual.partida.pasos)
    informe.despues(manual, True)
    assert informe.resultado == "fallo" and informe.pasos == 0


@pytest.mark.parametrize("defecto", ["alias", "metros", "soporte", "camara"])
def test_t20_marca_corrompida(manual, monkeypatch, defecto):
    recorrer(manual, 480)
    control, entrada = ControlManual(manual), entrada_activa()
    informe = InformeManual()
    original = juego.Partida.copia_practica

    def corromper(self):
        p = original(self)
        if defecto == "metros":
            p.metros += 1
        elif defecto == "soporte":
            p.mundo.support[0] = -1
        else:
            p.camara.reset(p.pos)
        return p

    if defecto == "alias":
        monkeypatch.setattr(MarcaPractica, "recuperar", lambda self: self._partida)
    else:
        monkeypatch.setattr(juego.Partida, "copia_practica", corromper)
    for tecla in (Key.C, Key.X, Key.Z) if defecto == "alias" else (Key.C,):
        pulsar(entrada, tecla)
        control.avanzar(entrada.update(), DT, informe=informe)
        informe.despues(manual, True)
    assert informe.resultado == "fallo"


@pytest.mark.parametrize("tecla", [Key.C, Key.Z])
@pytest.mark.parametrize(
    "defecto",
    [
        "soporte",
        "camara",
        "metros",
        "ignorar",
        "consultas",
        "contacto",
        "contadores",
        "estadisticas",
    ],
)
def test_t21_el_banco_exige_continuacion_exacta(nivel, monkeypatch, defecto, tecla):
    original = MarcaPractica.recuperar

    def sabotaje(self):
        p = original(self)
        if defecto == "soporte":
            p.mundo.support[0] = -1
        if defecto == "camara":
            p.camara.reset(p.pos)
        if defecto == "metros":
            p.metros += 1
        if defecto == "consultas":
            p.consultas = copy(p.consultas)
        if defecto == "contacto":
            p.mundo._support_contact = None
        if defecto == "contadores":
            p.camara._frames = 0
        if defecto == "estadisticas":
            p.estadisticas.clear()
        return p

    if defecto == "ignorar":
        leer = ControlManual.avanzar

        def omitir(self, estado, dt):
            estado._key_press[Key.Z] = False
            return leer(self, estado, dt)

        monkeypatch.setattr(ControlManual, "avanzar", omitir)
    else:
        monkeypatch.setattr(MarcaPractica, "recuperar", sabotaje)
    with pytest.raises(RuntimeError, match=r"estado incorrecto|geometría"):
        pareja_marca(nivel, tecla, 0, lambda _: [], muestras=1)
