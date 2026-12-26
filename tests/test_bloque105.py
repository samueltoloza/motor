"""Cierre de fase 26. Partida manual completa y controles cruzados de los informes."""

import threading
import time
from types import SimpleNamespace

import glfw
import pytest
from benchmarks.fase26_control import FuenteContada, entrada_activa
from benchmarks.fase26_tiempo import pulsar
from games.plataformas import jugar_valle as juego
from games.plataformas.cadencia_valle import Cadencia, InformeCadencia
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import InformeManual, foto_fisica
from games.plataformas.mando_valle import MandoValle
from tests.test_bloque103 import leer, preparar_cli, simular_pintor

from engine.assets import iothread
from engine.platform import Gamepad, Input, Key
from engine.platform import GamepadButton as Boton


@pytest.fixture(scope="module")
def nivel():
    return juego.valle.cargar()


def guion():
    """Intervalos enteros de 1/120 s. La pausa y las vueltas no añaden demora."""
    yield 0, "W"
    for _ in range(119):
        yield 1, "."
        yield 7, "."
    yield 0, "B"
    yield 120, "fuera"
    yield 240, "dentro"
    yield 360, "start"
    yield 0, "soltar"
    for _ in range(4):
        yield 8, "arriba"
    yield 840, "marcar"
    yield 840, "paso"
    yield 840, "volver"
    yield 600, "P"
    for _ in range(105):
        yield 8, "arriba"


def reproducir(monkeypatch, nivel, tmp_path, *, observar, desviar=False):
    fuente = FuenteContada()
    mando = MandoValle(Gamepad(fuente))
    pintor = simular_pintor(monkeypatch, ())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Input, "_install", lambda *_: None)
    muestras = iter(guion())
    reloj = 0
    actualizar = Input.update
    arriba = Boton.DPAD_UP
    botones = {
        "arriba": (arriba,),
        "marcar": (arriba, Boton.LEFT_BUMPER),
        "paso": (arriba, Boton.X),
        "volver": (arriba, Boton.RIGHT_BUMPER),
        "start": (Boton.START,),
    }

    def acciones(e):
        nonlocal reloj
        duracion, orden = next(muestras)
        reloj += duracion
        fuente.press(*botones.get(orden, ()))
        if orden in ("W", "soltar"):
            e._on_key(None, Key.W, 0, glfw.PRESS if orden == "W" else glfw.RELEASE, 0)
        elif orden in ("B", "P"):
            pulsar(e, getattr(Key, orden))
        elif orden in ("fuera", "dentro"):
            e._on_focus(None, orden == "dentro")
            pulsar(e, Key.X if orden == "fuera" else Key.P)
        return actualizar(e)

    historico = []
    original = juego.Partida.paso

    def paso(partida, lateral, avance, salto):
        if desviar and len(historico) == 480:
            lateral = 1.0
        original(partida, lateral, avance, salto)
        historico.append(foto_fisica(partida))

    monkeypatch.setattr(juego.Partida, "paso", paso)
    monkeypatch.setattr(Input, "update", acciones)
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: reloj / 120, sleep=lambda _: None)
    )
    informe = InformeManual() if observar else None
    cadencia = (
        InformeCadencia(lambda: reloj * 1_000_000_000 // 120 + pintor.intentos)
        if observar
        else None
    )
    partida = juego.jugar(nivel, True, mando=mando, informe=informe, cadencia=cadencia)
    assert next(muestras, None) is None
    assert partida.meta_manual and partida.pasos == 585
    assert fuente.lecturas == pintor.frames_dibujados == 356
    if observar:
        foco, datos = leer(tmp_path, "manual"), leer(tmp_path)
        assert foco["resultado"] == "comprobado" and datos["resultado"] == "medido"
        for resumen in (foco, datos):
            assert resumen["salida"] == "meta"
            assert resumen["ciclos"] == 357 and resumen["dibujos"] == 356
            assert resumen["pasos_totales"] == 586 and resumen["pasos_descartados"] == 0
        assert foco["marcas_creadas"] == foco["vueltas_a_marca"] == foco["pasos_en_pausa"] == 1
        assert foco["vueltas_con_start"] == 1 and foco["pasos_en_camara_lenta"] == 109
        assert datos["normal"]["pasos_entre_dibujos"] == 476
        assert datos["lenta"]["pasos_entre_dibujos"] == 109
    return historico


def contrastar(historico, referencia):
    for paso, (actual, esperada) in enumerate(zip(historico, referencia, strict=True), 1):
        if actual != esperada:
            raise AssertionError(f"postura distinta en el paso histórico {paso}")


@pytest.mark.parametrize("observar,desviar", [(False, False), (True, False), (True, True)])
def test_t30_toda_la_partida_incluso_el_paso_deshecho(
    nivel, tmp_path, monkeypatch, observar, desviar
):
    directa = juego.SesionValle(nivel, manual=True).partida
    ruta = []
    for _ in range(585):
        directa.paso()
        ruta.append(foto_fisica(directa))
    assert directa.victoria
    historico = reproducir(monkeypatch, nivel, tmp_path, observar=observar, desviar=desviar)
    assert historico[-1] == ruta[-1]
    # La marca se toma sobre la balsa. El paso 481 se ejecuta dos veces.
    referencia = ruta[:481] + ruta[480:]
    if desviar:
        with pytest.raises(AssertionError, match=r"histórico 481$"):
            contrastar(historico, referencia)
    else:
        contrastar(historico, referencia)


def ejecutar(monkeypatch, nivel, tmp_path, eventos, huecos=()):
    preparar_cli(monkeypatch, tmp_path, nivel, ["--manual", "--informe", "--cadencia"])
    simular_pintor(monkeypatch, huecos)
    actualizar = Input.update
    ordenes = iter(eventos)
    reloj = 0

    def leer_eventos(entrada):
        nonlocal reloj
        duracion, orden = next(ordenes)
        reloj += duracion
        if orden in ("-", "+"):
            entrada._on_focus(None, orden == "+")
        elif orden != ".":
            pulsar(entrada, getattr(Key, orden))
        return actualizar(entrada)

    monkeypatch.setattr(Input, "update", leer_eventos)
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: reloj / 120, sleep=lambda _: None)
    )
    salida = juego.main()
    return salida, leer(tmp_path, "manual"), leer(tmp_path)


@pytest.mark.parametrize("lenta", [False, True])
@pytest.mark.parametrize("huecos", [(), (2,), (6,), (2, 6)])
def test_t31_la_postura_se_ve_en_el_ciclo_siguiente(nivel, tmp_path, monkeypatch, lenta, huecos):
    paso = 8 if lenta else 2
    eventos = [
        (0, "B" if lenta else "."),
        (paso, "."),
        (1, "."),
        (120, "-"),
        (120, "+"),
        (120, "P"),
        (paso, "."),
        (1, "."),
        (1, "ESCAPE"),
    ]
    salida, foco, cadencia = ejecutar(monkeypatch, nivel, tmp_path, eventos, huecos)
    assert salida == 0 and foco["resultado"] == "comprobado"
    assert cadencia["resultado"] == "medido" and cadencia["pasos_totales"] == 2
    assert foco["dibujos"] == cadencia["dibujos"] == 7 - len(huecos)
    tramo = cadencia["lenta" if lenta else "normal"]
    assert tramo["pasos_entre_dibujos"] == 2 and tramo["intervalos"] == 4 - len(huecos)


@pytest.mark.parametrize("barrera", ["P", "R", "C", "-"])
def test_t31_un_avance_oculto_no_cruza_otra_transicion(nivel, tmp_path, monkeypatch, barrera):
    eventos = [
        (2, "."),
        (120, "-"),
        (120, "+"),
        (120, "P"),
        (2, "."),
        (1, barrera),
        (1, "."),
        (1, "ESCAPE"),
    ]
    salida, foco, _ = ejecutar(monkeypatch, nivel, tmp_path, eventos, (4,))
    assert salida == 2 and foco["resultado"] == "incompleto"
    assert foco["comprobaciones_completas"] == 0


@pytest.mark.parametrize(
    "defecto",
    [
        "pausa",
        "cierre",
        "pasos",
        "categorias",
        "ausente",
        "nan",
        "clase",
        "maximo",
        "total",
        "muestra",
    ],
)
def test_t31_la_cli_publica_el_fallo_en_json(nivel, tmp_path, monkeypatch, defecto):
    if defecto == "cierre":
        anterior = InformeManual.comprobar_dibujo

        def comprobar(self, s, p):
            if p.frames_dibujados != 8:
                anterior(self, s, p)

        monkeypatch.setattr(InformeManual, "comprobar_dibujo", comprobar)
    elif defecto == "pausa":
        avanzar = juego.SesionValle.avanzar

        def ignorar(self, *args, **kwargs):
            kwargs["pausa"] = False
            return avanzar(self, *args, **kwargs)

        monkeypatch.setattr(juego.SesionValle, "avanzar", ignorar)
    elif defecto in ("pasos", "categorias", "clase", "maximo", "total", "muestra"):
        agregar = Cadencia.agregar

        def alterar(self, ns, pasos):
            agregar(self, ns, pasos + int(defecto == "pasos"))
            if defecto == "categorias":
                self.un_paso += 1
            if defecto == "clase" and pasos == 1:
                self.un_paso -= 1
                self.sin_paso += 1
            if defecto == "maximo":
                self.max_pasos = 0
            if defecto == "total":
                self.total_ns = 0
            if defecto == "muestra":
                self.tiempos[self.intervalos - 1] = float("nan")

        monkeypatch.setattr(Cadencia, "agregar", alterar)
    else:
        from games.plataformas import cadencia_valle

        tiempos = iter([1, 2, 3, 4, 5, 6, 7, None if defecto == "ausente" else float("nan")])
        monkeypatch.setattr(
            cadencia_valle, "InformeCadencia", lambda: InformeCadencia(lambda: next(tiempos))
        )
    eventos = [(2, v) for v in (".", "-", "+", "P", ".", "P", ".", "P", ".", "ESCAPE")]
    salida, foco, datos = ejecutar(monkeypatch, nivel, tmp_path, eventos)
    assert salida == 1
    informe = foco if defecto in ("pausa", "cierre") else datos
    assert informe["resultado"] == "fallo"


def test_t31_ignorar_start_no_acredita_una_pausa(nivel, monkeypatch):
    fuente = FuenteContada()
    entrada = entrada_activa()
    sesion = juego.SesionValle(nivel, manual=True)
    control = ControlManual(sesion, mando=MandoValle(Gamepad(fuente)))
    informe = InformeManual()
    original = MandoValle.leer

    def sin_pausa(mando, estado):
        original(mando, estado)
        mando.pausa = False

    monkeypatch.setattr(MandoValle, "leer", sin_pausa)
    for botones in ((), (Boton.START,)):
        fuente.press(*botones)
        control.avanzar(entrada.update(), juego.DT, informe=informe)
        informe.despues(sesion, True)
    assert informe.resultado == "fallo"


@pytest.mark.parametrize("avisar", [False, True])
def test_t32_cancelacion_antes_de_la_primera_instruccion(avisar, monkeypatch):
    io = iothread.IOThread(max_queue=3)
    dentro, liberar = threading.Event(), threading.Event()
    ejecutadas = []
    io.start()
    try:
        loop = io._loop
        enviar = loop.call_soon_threadsafe

        def parar(callback, *args, **kwargs):
            handle = enviar(callback, *args, **kwargs)
            if callback == loop.stop:
                liberar.set()
            return handle

        monkeypatch.setattr(loop, "call_soon_threadsafe", parar)
        enviar(lambda: (dentro.set(), liberar.wait(3)))
        assert dentro.wait(2)
        for clave in ("a", "b", "a"):
            assert io.submit(clave, lambda: ejecutadas.append(1))
        assert not io.submit("llena", lambda: None)
        if avisar:
            io.pump()
        # El lote y stop ya están listos al entrar en la misma vuelta del bucle.
        io.stop()
    finally:
        liberar.set()
        io.stop()
    resultados = list(iter(io.next_result, None))
    assert sorted(r.key for r in resultados if r.cancelled) == ["a", "a", "b"]
    assert len(resultados) == io.stats().cancelled == 3
    assert io.stats().inflight == io.stats().queue_depth == 0
    io.start()
    try:
        hecho = threading.Event()
        assert io.submit("nueva", hecho.set)
        io.pump()
        assert hecho.wait(2)
    finally:
        io.stop()
    assert not ejecutadas and io.next_result().key == "nueva" and io.next_result() is None


def test_t32_cierre_ocupado_permite_volver_a_esperar(monkeypatch):
    io = iothread.IOThread()
    dentro, liberar = threading.Event(), threading.Event()
    monkeypatch.setattr(
        iothread._log, "warning", lambda *_: pytest.fail("aviso síncrono al cerrar")
    )
    io.start()
    try:
        io._loop.call_soon_threadsafe(lambda: (dentro.set(), liberar.wait(3)))
        assert dentro.wait(2)
        io.stop(timeout=0.0)
        assert io.stats().stop_timeouts == 1
        with pytest.raises(RuntimeError, match="anterior"):
            io.start()
    finally:
        liberar.set()
        io.stop()
    assert io._thread is None and io.stats().stop_timeouts == 1


def test_t32_si_falta_un_hilo_solo_se_pierde_el_diagnostico(monkeypatch):
    original = threading.Thread.start

    def limitar(hilo):
        if hilo.name == "motor-io-log":
            raise RuntimeError("sin hilos disponibles")
        return original(hilo)

    monkeypatch.setattr(threading.Thread, "start", limitar)
    io = iothread.IOThread()
    io.start()
    try:
        assert io.submit("mal", lambda: 1 / 0) and io.submit("bien", lambda: 7)
        io.pump()
        for _ in range(200):
            if io.stats().diagnostics_dropped and io.stats().completed:
                break
            time.sleep(0.005)
    finally:
        io.stop()
    resultados = {r.key: r for r in iter(io.next_result, None)}
    assert resultados["bien"].value == 7 and "ZeroDivisionError" in resultados["mal"].error
    assert io.stats().failed == io.stats().diagnostics_dropped == 1
