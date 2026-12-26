"""Regresiones de estabilidad. Señales de progreso y referencias independientes."""

import logging
import threading
import time

import numpy as np
import pytest
from benchmarks import fase26_estabilidad as banco
from benchmarks.fase26_estabilidad import pareja_terreno

from engine.assets import iothread
from engine.assets.iothread import IOThread
from engine.terrain import HeightCache, HeightMap


@pytest.mark.parametrize("texel", [1.0, 0.1, 0.7, 2.75])
@pytest.mark.parametrize("origen", [(0.0, 0.0), (17.0, -20.0), (-10000.0, 30000.0)])
def test_t26_ultima_celda_precisa_y_bordes_quietos(texel, origen):
    h = np.zeros((2, 1025), dtype=np.float32)
    h[:, -1] = 500
    mapa = HeightMap(h, texel, origen)
    x = origen[0] + np.array([-10.0, 0.0, 1.2, 1023.1, 1023.99997, 1024, 1026]) * texel
    z = origen[1] + np.array([0.0, 1.0, -0.01, 0.35, 0, 1.0, 2.0]) * texel
    cache = HeightCache(mapa, len(x))
    for n in (len(x), 0, 0):
        salida = cache.update(x, z)
        assert salida is cache.heights and salida.dtype == np.float32
        np.testing.assert_array_equal(salida, mapa.sample(x, z))
        assert cache.resampled == n
    h[:, -1] = 123
    cache.invalidate()
    np.testing.assert_array_equal(cache.update(x, z), mapa.sample(x, z))
    assert cache.resampled == len(x)


@pytest.mark.parametrize("texel", [0.1, 0.7])
def test_t26_fronteras_y_vecinos_representables(texel):
    rng = np.random.default_rng(104)
    mapa = HeightMap(rng.random((8, 1025)), texel)
    x = texel * np.arange(1024, dtype=np.float64)
    z = x % (0.8 * texel)
    cache = HeightCache(mapa, x.size)
    previas = None
    for coords in (x, np.nextafter(x, np.inf), np.nextafter(x, -np.inf), x):
        celdas = np.clip(np.floor(coords / texel), 0, 1023)
        cambios = x.size if previas is None else np.count_nonzero(celdas != previas)
        np.testing.assert_array_equal(cache.update(coords, z), mapa.sample(coords, z))
        assert cache.resampled == cambios
        previas = celdas


@pytest.mark.parametrize("n", [0, 1, 512])
@pytest.mark.parametrize("tipo", [np.float32, np.float64])
def test_t26_movimiento_y_memoria_reutilizada(n, tipo):
    rng = np.random.default_rng(104)
    mapa = HeightMap(rng.normal(size=(29, 41)), 0.33, (-0.7, 1.2))
    p = rng.uniform(-1, 15, (n, 2)).astype(tipo)
    cache = HeightCache(mapa, n)
    buffers = {
        id(getattr(cache, k)) for k in cache.__slots__ if isinstance(getattr(cache, k), np.ndarray)
    }
    for _ in range(50):
        p += 0.019
        x, z = p.T
        antes = p.copy()
        np.testing.assert_array_equal(cache.update(x, z), mapa.sample(x, z))
        np.testing.assert_array_equal(p, antes)
        assert buffers == {
            id(getattr(cache, k))
            for k in cache.__slots__
            if isinstance(getattr(cache, k), np.ndarray)
        }


@pytest.mark.parametrize("defecto", ["altura", "contador"])
def test_t28_el_banco_rechaza_un_solo_paso_roto(monkeypatch, defecto):
    original = HeightCache.update
    llamadas = 0

    def sabotaje(self, x, z):
        nonlocal llamadas
        v = original(self, x, z)
        llamadas += 1
        if llamadas == 46:
            if defecto == "altura":
                v.fill(0)
            else:
                self.resampled = self.count
        return v

    monkeypatch.setattr(HeightCache, "update", sabotaje)
    with pytest.raises(RuntimeError, match="paso 45"):
        pareja_terreno(0, lambda _: [], agentes=128, pasos=60)


@pytest.mark.parametrize("defecto", ["inicial", "escritura", "quieto", "reloj"])
def test_t28_el_banco_exige_escena_movil_y_tiempos_positivos(monkeypatch, defecto):
    original, crear = HeightCache.update, banco.escena

    def tocar(self, x, z):
        if defecto == "escritura":
            x[:] = 800
        alturas = original(self, x, z)
        if defecto == "inicial":
            alturas.fill(0)
        return alturas

    def escena(n):
        mapa, p, v = crear(n)
        if defecto == "quieto":
            v.fill(0)
        return mapa, p, v

    monkeypatch.setattr(banco, "escena", escena)
    monkeypatch.setattr(HeightCache, "update", tocar)
    if defecto == "reloj":
        monkeypatch.setattr(banco.time, "perf_counter_ns", lambda: 1)
    with pytest.raises(
        (RuntimeError, ValueError), match=r"primera carga|read-only|movimiento|reloj"
    ):
        pareja_terreno(0, lambda _: [], agentes=128, pasos=3)


def fallo_glb():
    raise ValueError("GLB inválido")


def recoger(io):
    for _ in range(200):
        resultado = io.next_result()
        if resultado is not None:
            return resultado
        time.sleep(0.005)
    pytest.fail("el resultado no llegó mientras el registro estaba detenido")


class RetenerRegistro(logging.Handler):
    def __init__(self):
        super().__init__()
        self.inicio = threading.Event()
        self.liberar = threading.Event()
        self.claves = []

    def emit(self, record):
        if record.levelno >= logging.ERROR:
            self.claves.append(record.args[0])
            self.inicio.set()
            self.liberar.wait(5)


@pytest.fixture
def registro(monkeypatch):
    espera = RetenerRegistro()
    logger = logging.Logger("registro", logging.INFO)
    logger.addHandler(espera)
    monkeypatch.setattr(iothread, "_log", logger)
    yield espera
    espera.liberar.set()


def test_t27_saturar_el_log_no_pierde_resultados(registro):
    io = IOThread(max_queue=2)
    io.start()
    try:
        for i in range(6):
            assert io.submit(str(i), fallo_glb)
            io.pump()
            resultado = recoger(io)
            assert resultado.key == str(i) and "ValueError" in resultado.error
            assert registro.inicio.wait(2)
        assert io.submit("sano", lambda: 42)
        io.pump()
        assert recoger(io).value == 42
        stats = io.stats()
        assert stats.failed == 6 and stats.completed == 1 and stats.inflight == stats.rejected == 0
        assert stats.diagnostics_dropped == 3
    finally:
        registro.liberar.set()
        io.stop()
    assert registro.claves == ["0", "1", "2"]


def test_t27_cierre_con_el_manejador_ocupado_y_reinicio(registro):
    io = IOThread()
    io.start()
    assert io.submit("roto", fallo_glb)
    io.pump()
    cerrado = threading.Event()

    def cerrar():
        io.stop(timeout=0.025)
        cerrado.set()

    hilo = threading.Thread(target=cerrar)
    try:
        assert registro.inicio.wait(2)
        assert recoger(io).error
        escritor = io._diagnostics._thread
        hilo.start()
        assert cerrado.wait(1), "el cierre espera el mismo bloqueo del manejador"
        assert not io.running and io._thread is None
    finally:
        registro.liberar.set()
        if hilo.ident is not None:
            hilo.join(3)
        io.stop()
    escritor.join(2)
    assert not escritor.is_alive()
    io.start()
    try:
        assert io.submit("otra", fallo_glb)
        io.pump()
        assert recoger(io).error
    finally:
        io.stop()
    assert registro.claves == ["roto", "otra"]


def test_t27_fallo_del_manejador_no_interrumpe_las_cargas(registro, monkeypatch):
    def romper(record):
        raise RuntimeError("el destino rechazó la traza")

    monkeypatch.setattr(registro, "emit", romper)
    io = IOThread()
    io.start()
    try:
        for i in range(3):
            assert io.submit(str(i), fallo_glb)
            io.pump()
            assert "GLB inválido" in recoger(io).error
        assert io.submit("ok", lambda: 7)
        io.pump()
        assert recoger(io).value == 7
    finally:
        io.stop()
    assert io.stats().diagnostics_dropped == io.stats().failed == 3


@pytest.mark.parametrize("lento", [True, False])
def test_t27_formatear_la_excepcion_no_bloquea_ni_pierde_resultados(registro, lento):
    inicio, continuar = threading.Event(), threading.Event()
    registro.liberar.set()

    class ErrorDelImportador(Exception):
        def __str__(self):
            inicio.set()
            if lento:
                continuar.wait(5)
                return "fallo aplazado"
            raise ValueError("fallo de conversión")

    def fallar():
        raise ErrorDelImportador()

    io = IOThread()
    io.start()
    try:
        assert io.submit("roto", fallar)
        io.pump()
        assert inicio.wait(2)
        assert io.submit("sano", lambda: 7)
        io.pump()
        primero = recoger(io)
        if lento:
            assert primero.key == "sano"
        continuar.set()
        segundo = recoger(io)
        resultados = {r.key: r for r in (primero, segundo)}
        assert resultados["sano"].value == 7
        mensaje = "fallo aplazado" if lento else "mensaje no disponible"
        assert resultados["roto"].error == f"ErrorDelImportador: {mensaje}"
        assert io.stats().failed == io.stats().completed == 1
    finally:
        continuar.set()
        io.stop()
    assert registro.claves == ["roto"]
