"""Cadencia medida a la salida del pintor. Oráculos de ciclos y dibujos distintos."""

import json
import sys
from types import SimpleNamespace

import pytest
from benchmarks.fase26_cadencia import pareja_cadencia
from benchmarks.fase26_control import FuenteContada, entrada_activa
from benchmarks.fase26_tiempo import pulsar
from games.plataformas import cadencia_valle as medicion
from games.plataformas import jugar_valle as juego
from games.plataformas import valle
from games.plataformas.cadencia_valle import CAPACIDAD, Cadencia, InformeCadencia
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import InformeManual, foto
from games.plataformas.jugar_valle import DT, SesionValle
from games.plataformas.mando_valle import MandoValle

from engine.platform import Gamepad, GamepadButton, Input, Key

ADAPTADOR = SimpleNamespace(name="sintético", adapter_type="CPU", backend="prueba")
DATOS = SimpleNamespace(draws=16, instances=16)


@pytest.fixture(scope="module")
def nivel():
    return valle.cargar()


class Ensayo:
    def __init__(self, nivel):
        self.s = SesionValle(nivel, manual=True)
        self.ns = 0
        self.informe = InformeCadencia(lambda: self.ns)
        self.pintor = SimpleNamespace(frames_dibujados=0, ultimo_frame=None)

    def ciclo(self, dt, *, dibujo=True, **orden):
        previa = self.s.partida
        escala = self.s.reloj.scale
        pasos = self.s.avanzar(dt, **orden)
        self.pintor.frames_dibujados += dibujo
        self.pintor.ultimo_frame = DATOS if dibujo else None
        self.ns += round(dt * 1e9)
        self.informe.registrar(self.s, self.pintor, pasos, escala, previa is not self.s.partida)
        assert not self.informe.fallo

    def resumen(self):
        return self.informe.resumen(self.s, ADAPTADOR, "escape")


@pytest.mark.parametrize("hz", [30, 60, 120, 144, 240, 360])
@pytest.mark.parametrize("escala", [1, 0.25])
def test_t22_un_segundo_de_dibujos(nivel, hz, escala):
    prueba = Ensayo(nivel)
    prueba.s.reloj.scale = escala
    prueba.ciclo(0)
    for _ in range(hz):
        prueba.ciclo(1 / hz)
    datos = prueba.resumen()
    tramo = datos["normal" if escala == 1 else "lenta"]
    pasos = int(60 * escala)
    assert datos["resultado"] == "medido" and datos["dibujos"] == hz + 1
    assert tramo["intervalos"] == hz and tramo["pasos_entre_dibujos"] == pasos
    assert tramo["sin_paso"] == max(0, hz - pasos)
    assert tramo["un_paso"] == (pasos if pasos <= hz else 0)
    assert tramo["varios_pasos"] == (0 if pasos <= hz else hz)
    assert tramo["dibujos_por_segundo"] == pytest.approx(hz)
    assert tramo["p50_ms"] == tramo["p99_ms"] == pytest.approx(1000 / hz)


def test_t22_huecos_sobrecarga_y_media_de_tasas(nivel):
    prueba = Ensayo(nivel)
    prueba.ciclo(0)
    for i, unidades in enumerate([1, 1, 120, 1, 1, 2, 2, 1, 1], 1):
        prueba.ciclo(unidades / 120, dibujo=i in (1, 4, 6, 8, 9))
    datos = prueba.resumen()
    t = datos["normal"]
    assert datos["ciclos"] == 10 and datos["dibujos"] == 6 and datos["ciclos_sin_dibujo"] == 4
    assert datos["pasos_totales"] == t["pasos_entre_dibujos"] == 13
    assert datos["pasos_descartados"] == 52
    assert (t["sin_paso"], t["un_paso"], t["varios_pasos"], t["max_pasos"]) == (1, 2, 2, 9)
    assert t["dibujos_por_segundo"] == pytest.approx(5 * 120 / 130)
    assert t["p50_ms"] == pytest.approx(25)
    assert t["p99_ms"] == pytest.approx(977)


def test_t22_p99_de_finales_no_de_inicios(nivel):
    prueba = Ensayo(nivel)
    for inicio, duracion in enumerate((1, 1, 9, 1, 9, 1)):
        prueba.ns = (inicio * 10 + duracion) * 1_000_000 - 10_000_000
        prueba.ciclo(0.01)
    t = prueba.resumen()["normal"]
    assert t["dibujos_por_segundo"] == 100
    assert t["p50_ms"] == 10 and t["p99_ms"] == 18


def test_t22_memoria_acotada_tasa_global_y_percentiles_recientes():
    t = Cadencia()
    direccion = t.tiempos.buffer_info()
    for ms in [100, 10]:
        for _ in range(CAPACIDAD):
            t.agregar(ms * 1_000_000, 1)
    assert t.tiempos.buffer_info() == direccion
    datos = t.resumen()
    assert datos["intervalos"] == 2 * CAPACIDAD
    assert datos["intervalos_percentiles"] == datos["fuera_de_percentiles"] == CAPACIDAD
    assert datos["p99_ms"] == datos["p50_ms"] == 10
    assert datos["dibujos_por_segundo"] == pytest.approx(2 / 0.11)


@pytest.mark.parametrize(
    "ordenes",
    [
        [{"reinicio": True}],
        [{"pausa": True}, {"pausa": True}],
        [{"marcar": True}, {"paso_unico": True}, {"volver": True}, {"pausa": True}],
        [{"cambiar_velocidad": True}, {"cambiar_velocidad": True}],
    ],
)
def test_t23_transiciones_sin_superficie_rompen_referencia(nivel, ordenes):
    prueba = Ensayo(nivel)
    prueba.ciclo(DT)
    for orden in ordenes:
        prueba.ciclo(4 * DT, dibujo=False, **orden)
    prueba.ciclo(DT)
    datos = prueba.resumen()
    assert datos["resultado"] == "sin_datos"
    for nombre in ("normal", "lenta"):
        t = datos[nombre]
        assert (
            t["intervalos"] == 0 and t["dibujos_por_segundo"] is t["p50_ms"] is t["p99_ms"] is None
        )


def test_t23_huecos_normales_conservan_mas_de_ocho_pasos(nivel):
    prueba = Ensayo(nivel)
    for i, dt in enumerate([1, 8, 8, 1]):
        prueba.ciclo(dt * DT, dibujo=i in (0, 3))
    assert prueba.resumen()["normal"]["max_pasos"] == 17


def test_t23_b_marca_pausa_reinicio_foco_y_desconexion(nivel):
    s = SesionValle(nivel, manual=True)
    fuente = FuenteContada()
    control = ControlManual(s, mando=MandoValle(Gamepad(fuente)))
    entrada = entrada_activa(avance=False)
    foco = InformeManual()
    pintor = SimpleNamespace(frames_dibujados=0, ultimo_frame=DATOS)
    ticks = 0
    medicion = InformeCadencia(lambda: round(ticks * DT * 1e9))
    duraciones = (
        1,
        1,
        4,
        1,
        3,
        4,
        1,
        60,
        60,
        60,
        60,
        60,
        1,
        120,
        60,
        60,
        1,
        120,
        60,
        60,
        1,
        60,
        1,
        60,
        1,
    )
    for a, dt in zip("..B..B.CXXZP.-+A.dnP.R.F.", duraciones, strict=True):
        fuente.press()
        if a in "BCXZPR":
            pulsar(entrada, getattr(Key, a))
        if a == "A":
            fuente.press(GamepadButton.START)
        if a in "-+":
            entrada._on_focus(None, a == "+")
        if a in "dn":
            fuente.connected = a == "n"
        if a == "F":
            s.partida.vida = 0
        ticks += dt
        previa, escala = s.partida, s.reloj.scale
        pasos = control.avanzar(entrada.update(), dt * DT, informe=foco)
        pintor.frames_dibujados += not control.oculta
        antes = foto(s)
        medicion.registrar(s, pintor, pasos, escala, previa is not s.partida, control.oculta)
        assert foto(s) == antes
        foco.comprobar_dibujo(s, pintor)
    d = medicion.resumen(s, ADAPTADOR, "escape")
    assert foco.resultado == "comprobado" and d["resultado"] == "medido"
    assert d["pasos_totales"] == foco.pasos == 16 and d["paso_final"] == 1
    assert d["ciclos"] == 25 and d["dibujos"] == 24 and d["dibujos_en_pausa"] == 7
    assert d["normal"]["intervalos"] == 8 and d["normal"]["pasos_entre_dibujos"] == 11
    assert d["lenta"]["intervalos"] == 3 and d["lenta"]["pasos_entre_dibujos"] == 2
    assert d["normal"]["segundos"] == pytest.approx(11 * DT)
    assert d["lenta"]["segundos"] == pytest.approx(8 * DT)


def simular_pintor(monkeypatch, sin_superficie, *, cerrar=False):
    ventana = SimpleNamespace(
        _handle=None, poll_events=lambda: None, should_close=cerrar, set_title=lambda _: None
    )
    pintor = SimpleNamespace(
        ventana=ventana,
        ultimo_frame=None,
        frames_dibujados=0,
        intentos=0,
        cerrar=lambda: None,
        gfx=SimpleNamespace(adapter=ADAPTADOR),
    )

    def dibujar(*_, sondear):
        assert not sondear
        pintor.intentos += 1
        disponible = pintor.intentos not in sin_superficie
        pintor.frames_dibujados += disponible
        pintor.ultimo_frame = DATOS if disponible else None
        return True

    pintor.frame = dibujar
    monkeypatch.setattr(juego, "pintor_valle", lambda _: pintor)
    return pintor


def preparar_cli(monkeypatch, tmp_path, nivel, argumentos):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    monkeypatch.setattr(juego.valle, "cargar", lambda: nivel)
    monkeypatch.setattr(sys, "argv", ["valle", *argumentos])


def leer(tmp_path, nombre="cadencia"):
    (archivo,) = (tmp_path / "build").glob(f"fase26-{nombre}-*.json")
    return json.loads(archivo.read_text(encoding="utf-8"))


@pytest.mark.parametrize("sin_superficie,ultimo", [((), 585), ((74,), 584), (range(1, 75), None)])
def test_t24_victoria_con_y_sin_dibujo_final(nivel, tmp_path, monkeypatch, sin_superficie, ultimo):
    preparar_cli(monkeypatch, tmp_path, nivel, ["--ventana", "--cadencia"])
    pintor = simular_pintor(monkeypatch, sin_superficie)
    ciclo = 0

    def bombear():
        nonlocal ciclo
        ciclo += 1

    pintor.ventana.poll_events = bombear
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: ciclo * 8 * DT, sleep=lambda _: None)
    )
    observador = InformeCadencia(lambda: pintor.intentos * 100_000_000)
    monkeypatch.setattr(medicion, "InformeCadencia", lambda: observador)
    assert juego.main() == 0
    datos = leer(tmp_path)
    n = 74 - len(sin_superficie)
    assert datos["salida"] == "victoria" and datos["dibujos"] == n
    assert datos["paso_final"] == 585 and datos["ultimo_paso_dibujado"] == ultimo
    assert datos["resultado"] == ("medido" if n else "sin_datos")
    assert datos["normal"]["intervalos"] == max(0, n - 1)
    assert datos["normal"]["dibujos_por_segundo"] == (10 if n else None)


@pytest.mark.parametrize(
    "real", [False, pytest.param(True, marks=[pytest.mark.gpu, pytest.mark.window])]
)
def test_t24_convivencia_con_informe_de_ventana(nivel, tmp_path, monkeypatch, real, capsys):
    preparar_cli(monkeypatch, tmp_path, nivel, ["--manual", "--cadencia", "--informe"])
    if not real:
        simular_pintor(monkeypatch, {5})
    actualizar = Input.update
    eventos = iter([".", ".", "-", "+", "P", ".", ".", ".", "escape"])
    ciclo = 0

    def actualizar_ventana(entrada):
        nonlocal ciclo
        ciclo += 1
        orden = next(eventos)
        if orden in "-+":
            entrada._on_focus(None, orden == "+")
        if orden in ("P", "escape"):
            pulsar(entrada, Key.P if orden == "P" else Key.ESCAPE)
        return actualizar(entrada)

    monkeypatch.setattr(Input, "update", actualizar_ventana)
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: ciclo * DT, sleep=lambda _: None)
    )
    assert juego.main() == 0
    foco = leer(tmp_path, "manual")
    datos = leer(tmp_path)
    assert datos["salida"] == "escape" and datos["modo"] == "manual"
    assert datos["resultado"] == "medido" and foco["resultado"] == "comprobado"
    assert datos["dibujos"] == foco["dibujos"] == (7 if real else 6)
    assert datos["dibujos_en_pausa"] == 1
    assert datos["ciclos"] == 8 and datos["pasos_totales"] == foco["pasos_totales"] == 5
    assert datos["normal"]["intervalos"] == (4 if real else 3)
    assert datos["normal"]["varios_pasos"] == int(not real)
    assert datos["normal"]["pasos_entre_dibujos"] == 4
    assert "dibujos/s" in capsys.readouterr().out


@pytest.mark.parametrize(
    "opciones,codigo", [(["--ventana"], 1), (["--manual"], 0), (["--manual", "--informe"], 2)]
)
def test_t24_cierre_inmediato_no_inventa_datos(nivel, tmp_path, monkeypatch, opciones, codigo):
    preparar_cli(monkeypatch, tmp_path, nivel, [*opciones, "--cadencia"])
    simular_pintor(monkeypatch, (), cerrar=True)
    assert juego.main() == codigo
    datos = leer(tmp_path)
    assert datos["salida"] == "cierre" and datos["resultado"] == "sin_datos"
    assert datos["ciclos"] == datos["dibujos"] == datos["pasos_totales"] == 0


def test_t24_sin_ventana_rechaza_cadencia(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["valle", "--cadencia"])
    with pytest.raises(SystemExit) as salida:
        juego.main()
    assert salida.value.code == 2


@pytest.mark.parametrize("defecto", ["doble", "vacio", "pasos", "tiempo", "oculto"])
def test_t24_detecta_incoherencias(nivel, defecto):
    e = Ensayo(nivel)
    e.ciclo(DT)
    e.pintor.frames_dibujados += 2 if defecto == "doble" else 1
    if defecto == "vacio":
        e.pintor.ultimo_frame = None
    if defecto != "tiempo":
        e.ns += 1000
    e.s.avanzar(DT)
    e.informe.registrar(
        e.s, e.pintor, 2 if defecto == "pasos" else 1, 1, False, defecto == "oculto"
    )
    assert e.resumen()["resultado"] == "fallo"


@pytest.mark.parametrize("defecto", ["reloj", "escala", "escala_posterior"])
def test_t24_tiempos_y_escala_incoherentes(nivel, defecto):
    e = Ensayo(nivel)
    finales = [10, 20, 15, 31, 41] if defecto == "reloj" else [10, 20, 30, 40, 50]
    for i, fin in enumerate(finales, 1):
        e.ns = fin
        pasos = e.s.avanzar(
            DT, pausa=i in (3, 4), cambiar_velocidad=defecto == "escala_posterior" and i == 2
        )
        e.pintor.frames_dibujados += 1
        e.pintor.ultimo_frame = DATOS
        e.informe.registrar(
            e.s, e.pintor, pasos, 0.5 if defecto == "escala" else e.s.reloj.scale, False
        )
    assert e.resumen()["resultado"] == "fallo"


@pytest.mark.parametrize("defecto", ["sin_contar", "ultimo_ciclo"])
def test_t24_un_dibujo_visible_no_puede_perderse(nivel, defecto):
    e = Ensayo(nivel)
    e.ciclo(DT)
    e.ciclo(DT)
    e.s.avanzar(DT)
    if defecto == "sin_contar":
        e.informe.registrar(e.s, e.pintor, 1, 1, False)
    assert e.resumen()["resultado"] == "fallo"


@pytest.mark.parametrize("defecto", ["apagado", "omitir", "un_paso", "constante", "unidades"])
def test_t25_el_banco_detecta_un_observador_roto(nivel, monkeypatch, defecto):
    original = InformeCadencia.registrar

    def sabotaje(self, sesion, pintor, *args):
        if defecto == "apagado" or (defecto == "omitir" and not pintor.ultimo_frame):
            return
        original(self, sesion, pintor, *args)

    monkeypatch.setattr(InformeCadencia, "registrar", sabotaje)
    if defecto in ("constante", "unidades"):
        guardar = Cadencia.agregar

        def falsear(self, ns, pasos):
            guardar(self, 1_000_000 if defecto == "constante" else ns * 1000, pasos)

        monkeypatch.setattr(Cadencia, "agregar", falsear)
    if defecto == "un_paso":
        agregar = Cadencia.agregar
        monkeypatch.setattr(
            Cadencia, "agregar", lambda self, ns, pasos: agregar(self, ns, min(1, pasos))
        )
    with pytest.raises(RuntimeError, match="cadencia incoherente"):
        pareja_cadencia(nivel, 0, lambda _: [])
