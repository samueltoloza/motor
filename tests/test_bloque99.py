"""Interrupciones de la partida en ventana. Eventos sintéticos sobre Input y la física real."""

import json
from types import SimpleNamespace

import glfw
import pytest
from games.plataformas import jugar_valle as juego
from games.plataformas import valle
from games.plataformas.control_valle import PRIORITARIAS, ControlManual
from games.plataformas.informe_valle import InformeManual, foto
from games.plataformas.jugar_valle import DT, SesionValle

from engine.platform import Input, Key
from engine.platform.input import MAX_EVENTS_PER_FRAME


@pytest.fixture(scope="module")
def nivel():
    return valle.cargar()


@pytest.fixture
def entrada(monkeypatch):
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    return Input(SimpleNamespace(_handle=None), priority_keys=PRIORITARIAS)


def pulsar(entrada, tecla):
    entrada._on_key(None, tecla, 0, glfw.PRESS, 0)
    entrada._on_key(None, tecla, 0, glfw.RELEASE, 0)


def enviar(entrada, eventos):
    for evento in eventos:
        if evento in ("fuera", "dentro"):
            entrada._on_focus(None, evento == "dentro")
        elif evento in ("minimizar", "restaurar"):
            entrada._on_iconify(None, evento == "minimizar")
        else:
            pulsar(entrada, evento)


@pytest.mark.parametrize(
    "serie",
    [
        [("fuera",), (), ("dentro",)],
        [("minimizar",), ("restaurar",)],
        [("fuera", "minimizar"), ("dentro",), ("restaurar",)],
        [("minimizar", "fuera"), ("restaurar",), ("dentro",)],
        [("fuera", "dentro")],
        [("minimizar", "restaurar")],
    ],
)
def test_t6_el_retorno_no_avanza_la_balsa_ni_consume_el_salto(nivel, entrada, serie):
    real = SesionValle(nivel, manual=True)
    neutra = SesionValle(nivel, manual=True)
    control = ControlManual(real)
    for sesion in (real, neutra):
        for _ in range(60):
            sesion.avanzar(8 * DT)
    assert real.partida.apoyo.source == 1
    real.avanzar(DT / 2, salto=True)
    antes = foto(real)
    for eventos in serie:
        enviar(entrada, eventos)
        enviar(entrada, (Key.P, Key.R, Key.SPACE))
        assert control.avanzar(entrada.update(), 40) == 0
        assert foto(real) == antes and real.reloj.paused and not real.salto_pendiente
    assert not control.oculta and control.espera
    pulsar(entrada, Key.R)
    assert control.avanzar(entrada.update(), 0.5) == 0
    assert foto(real) == antes
    pulsar(entrada, Key.P)
    assert control.avanzar(entrada.update(), 60) == 0
    assert foto(real) == antes and not real.reloj.paused
    assert control.avanzar(entrada.update(), DT / 2) == 0
    assert control.avanzar(entrada.update(), DT / 2) == 1
    neutra.avanzar(DT, avance=0)
    assert foto(real) == foto(neutra)


def test_t7_pausa_previa_y_caida_no_superan_la_suspension(nivel, entrada):
    sesion = SesionValle(nivel, manual=True)
    control = ControlManual(sesion)
    sesion.avanzar(DT, pausa=True)
    sesion.partida.vida = 0
    partida = sesion.partida
    for eventos in (("fuera",), ("dentro", Key.R, Key.P), (Key.R,), (Key.P,)):
        enviar(entrada, eventos)
        assert control.avanzar(entrada.update(), 30) == 0
        assert sesion.partida is partida
    assert not sesion.reloj.paused
    assert control.avanzar(entrada.update(), DT) == 0
    assert sesion.partida is not partida and sesion.partida.vida == 100


@pytest.mark.parametrize("carga", [0, MAX_EVENTS_PER_FRAME])
def test_t7_no_se_hereda_una_direccion_hasta_soltarla(nivel, entrada, carga):
    sesion = SesionValle(nivel, manual=True)
    control = ControlManual(sesion)
    enviar(entrada, ("fuera", "dentro"))
    entrada._on_key(None, Key.W, 0, glfw.PRESS, 0)
    control.avanzar(entrada.update(), 1)
    for _ in range(carga // 2):
        pulsar(entrada, Key.Q)
    pulsar(entrada, Key.P)
    control.avanzar(entrada.update(), 1)
    assert not control.espera
    entrada._on_key(None, Key.D, 0, glfw.PRESS, 0)
    control.avanzar(entrada.update(), 4 * DT)
    assert sesion.partida.pos[0] > 0
    assert sesion.partida.pos[2] == pytest.approx(21)
    for _ in range(carga // 2):
        pulsar(entrada, Key.Q)
    entrada._on_key(None, Key.W, 0, glfw.RELEASE, 0)
    entrada._on_key(None, Key.W, 0, glfw.PRESS, 0)
    control.avanzar(entrada.update(), DT)
    assert sesion.partida.pos[2] < 21


def simular(nivel, entrada, serie):
    sesion = SesionValle(nivel, manual=True)
    control = ControlManual(sesion)
    informe = InformeManual()
    for eventos in serie:
        omitido = eventos is None
        enviar(entrada, eventos or ())
        estado = entrada.update()
        informe.antes(sesion, estado)
        control.avanzar(estado, DT)
        informe.despues(sesion, not omitido and not control.oculta)
    return informe, sesion


IDA = [(), ("fuera",), (), ("dentro",), (Key.P,)]


@pytest.mark.parametrize(
    "serie",
    [
        [(), (Key.P,), (Key.P,), ()],
        [("fuera",), ("dentro",), (Key.P,), ()],
        IDA[:-1],
        IDA,
        [(), ("fuera",), ("dentro", Key.P), ()],
        [*IDA, None],
        [*IDA, (Key.R,), ()],
        [*IDA, (), ("fuera",)],
        [*IDA, (), ("fuera",), ("dentro",)],
    ],
)
def test_t8_no_acredita_una_vuelta_incompleta(nivel, entrada, serie):
    informe, _ = simular(nivel, entrada, serie)
    assert informe.resultado == "incompleto"


def test_t8_descubre_deriva_en_el_tramo_congelado(nivel, entrada):
    informe, sesion = simular(nivel, entrada, IDA[:-1])
    sesion.partida.vida -= 1
    pulsar(entrada, Key.P)
    estado = entrada.update()
    informe.antes(sesion, estado)
    sesion.avanzar(DT, pausa=True)
    informe.despues(sesion, True)
    assert informe.resultado == "fallo"


@pytest.mark.parametrize("campo", ["forward", "up"])
def test_t8_descubre_cambio_de_orientacion(nivel, entrada, campo):
    informe, sesion = simular(nivel, entrada, IDA[:-1])
    getattr(sesion.partida.camara, campo)[:] = 0
    pulsar(entrada, Key.P)
    estado = entrada.update()
    informe.antes(sesion, estado)
    sesion.avanzar(DT, pausa=True)
    informe.despues(sesion, True)
    assert informe.resultado == "fallo"


def test_t8_una_comprobacion_anterior_no_encubre_otra_tras_reinicio(nivel, entrada):
    serie = [*IDA, (), (Key.R,), ("fuera",), ("dentro",), (Key.P,)]
    informe, _ = simular(nivel, entrada, serie)
    assert informe.interrupciones == 2 and informe.completadas == 1
    assert informe.resultado == "incompleto"


def test_t8_iniciar_inactivo_exige_otra_vuelta_completa(nivel, entrada):
    informe, _ = simular(nivel, entrada, [*IDA[1:], *IDA, ()])
    assert informe.inicio_inactivo and informe.interrupciones == 2
    assert informe.resultado == "comprobado" and informe.completadas == 1


def test_t8_descubre_alteracion_temporal_en_pausa(nivel, entrada):
    informe, sesion = simular(nivel, entrada, IDA[:-1])
    informe.antes(sesion, entrada.update())
    sesion.partida.vida -= 1
    informe.despues(sesion, True)
    sesion.partida.vida += 1
    assert informe.resultado == "fallo"


@pytest.mark.parametrize("nuevos", [0, 1, 2])
def test_t8_no_acredita_dibujos_vacios_o_repetidos(nivel, entrada, nuevos):
    informe, sesion = simular(nivel, entrada, IDA)
    informe.antes(sesion, entrada.update())
    sesion.avanzar(DT)
    pintor = SimpleNamespace(
        frames_dibujados=informe.dibujos + nuevos,
        ultimo_frame=SimpleNamespace(draws=0, instances=0),
    )
    informe.comprobar_dibujo(sesion, pintor)
    assert informe.resultado == ("incompleto" if nuevos == 0 else "fallo")


@pytest.mark.parametrize("cierre", [True, False])
def test_t8_interrupcion_en_el_ultimo_bombeo(monkeypatch, nivel, tmp_path, cierre):
    monkeypatch.chdir(tmp_path)
    entradas = []
    ciclos = iter([*IDA, (), ("fuera", Key.ESCAPE)])

    def bombear():
        eventos = next(ciclos)
        enviar(entradas[0], eventos)
        ventana.should_close = cierre and Key.ESCAPE in eventos

    ventana = SimpleNamespace(
        _handle=None, poll_events=bombear, should_close=False, set_title=lambda _: None
    )

    def dibujar(*args, **kwargs):
        pintor.frames_dibujados += 1
        return True

    pintor = SimpleNamespace(
        frame=dibujar,
        ventana=ventana,
        ultimo_frame=SimpleNamespace(draws=16, instances=16),
        cerrar=lambda: None,
        frames_dibujados=0,
        gfx=SimpleNamespace(
            adapter=SimpleNamespace(name="simulado", adapter_type="CPU", backend="prueba")
        ),
    )
    reloj = iter(i * DT for i in range(14))
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: next(reloj), sleep=lambda _: None)
    )
    monkeypatch.setattr(juego, "pintor_valle", lambda _: pintor)
    monkeypatch.setattr(Input, "_install", lambda self, _: entradas.append(self))
    informe = InformeManual()
    p = juego.jugar(nivel, True, informe=informe)
    assert p.pasos == 2 and pintor.frames_dibujados == 4
    assert informe.resultado == "incompleto" and informe.interrupciones == 2


@pytest.mark.parametrize("intervalo", [-1, float("nan"), float("inf")])
def test_t6_no_admite_tiempo_invalido_ni_en_segundo_plano(nivel, entrada, intervalo):
    control = ControlManual(SesionValle(nivel, manual=True))
    enviar(entrada, ("fuera",))
    with pytest.raises(ValueError):
        control.avanzar(entrada.update(), intervalo)
    assert not control.oculta and control.sesion.reloj.wall_frame == 0


def test_t9_el_banco_exige_un_paso_por_muestra(nivel):
    from benchmarks.fase26_control import actual, pareja

    def alternar(entrada, control, informe):
        i = control.sesion.reloj.wall_frame
        control.avanzar(entrada.update(), DT if not i else (0 if i % 2 else DT * 2))

    with pytest.raises(RuntimeError, match="paso"):
        pareja(nivel, (actual, alternar), 0, lambda _: [1.0])


def test_t9_el_banco_descubre_un_informe_incoherente(nivel, monkeypatch):
    from benchmarks.fase26_control import actual, observado, pareja

    original = InformeManual.despues
    monkeypatch.setattr(InformeManual, "despues", lambda self, s, _: original(self, s, False))
    with pytest.raises(RuntimeError, match="informe"):
        pareja(nivel, (actual, observado), 0, lambda _: [1.0])


def test_t8_suma_los_pasos_de_toda_la_sesion(nivel, entrada):
    informe, sesion = simular(nivel, entrada, [*IDA, (), (Key.R,), (), None, *IDA, ()])
    assert informe.resultado == "comprobado"
    assert informe.completadas == informe.interrupciones == 2
    assert informe.pasos == 6 and sesion.partida.pasos == 4
    assert informe.reinicios == 1
    assert informe.ocultos == 4 and informe.dibujos_ocultos == 0
    assert informe.dibujos == informe.ciclos - 5


@pytest.mark.parametrize("manual", [False, True])
def test_t7_salida_y_prioridad_de_la_interrupcion_en_el_juego(monkeypatch, nivel, manual):
    from engine.platform.input import MAX_EVENTS_PER_FRAME

    entradas = []
    ciclos = iter([(), ("fuera",), ("dentro",), (Key.P,), (), ("salir",)])
    dibujos = []

    def bombear():
        eventos = next(ciclos)
        if eventos == ("salir",):
            for _ in range(MAX_EVENTS_PER_FRAME):
                entradas[0]._on_key(None, Key.Q, 0, glfw.PRESS, 0)
            enviar(entradas[0], ("fuera", Key.ESCAPE))
        else:
            enviar(entradas[0], eventos)

    def dibujar(*args, **kwargs):
        dibujos.append(args[1])
        return True

    ventana = SimpleNamespace(
        _handle=None, poll_events=bombear, should_close=False, set_title=lambda _: None
    )
    pintor = SimpleNamespace(
        frame=dibujar,
        ventana=ventana,
        ultimo_frame=object(),
        cerrar=lambda: None,
        frames_dibujados=0,
    )
    reloj = iter(i * DT for i in range(10))
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: next(reloj), sleep=lambda _: None)
    )
    monkeypatch.setattr(juego, "pintor_valle", lambda _: pintor)
    monkeypatch.setattr(Input, "_install", lambda self, _: entradas.append(self))
    p = juego.jugar(nivel, manual)
    assert p.pasos == (2 if manual else 3)
    assert len(dibujos) == (4 if manual else 5)


@pytest.mark.gpu
@pytest.mark.window
def test_t8_informe_de_ventana_real_con_eventos_controlados(nivel, monkeypatch, tmp_path):
    # La superficie y el dibujo son reales. Sólo se inyectan el teclado,
    # el cambio de actividad de la ventana y los intervalos de simulación.
    monkeypatch.chdir(tmp_path)
    ciclos = iter([*IDA, (), (Key.ESCAPE,)])
    consolidar = Input.update

    def muestra(entrada):
        enviar(entrada, next(ciclos))
        return consolidar(entrada)

    reloj = iter(i * DT for i in range(16))
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: next(reloj), sleep=lambda _: None)
    )
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    monkeypatch.setattr(Input, "update", muestra)
    p = juego.jugar(nivel, True, informe=InformeManual())
    assert p.pasos == 2
    (archivo,) = (tmp_path / "build").glob("fase26-manual-*.json")
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    assert datos["resultado"] == "comprobado" and datos["salida"] == "escape"
    assert datos["ciclos"] == 6 and datos["dibujos"] == 4
    assert datos["ciclos_en_segundo_plano"] == 2 and datos["dibujos_en_segundo_plano"] == 0
    assert datos["comprobaciones_completas"] == 1 and datos["pasos_descartados"] == 0
    assert datos["pasos_totales"] == 2 and datos["adaptador"]
