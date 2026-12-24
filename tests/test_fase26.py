"""Tiempo de simulación, controles y cierre del Valle del Arco."""

import math
from dataclasses import replace
from types import SimpleNamespace

import glfw
import numpy as np
import pytest
from games.plataformas import jugar_valle as juego
from games.plataformas import valle
from games.plataformas.jugar_valle import DT, HITOS, Partida, SesionValle, recorrido

from engine.core import MAX_STEPS, GameClock
from engine.geometry import compile_level, load_level
from engine.platform import Input, Key


@pytest.fixture(scope="module")
def nivel():
    return valle.cargar()


def estado(p):
    apoyo = p.apoyo
    return (
        p.pasos,
        p.pos,
        p.vel,
        p.vida,
        p.hitos,
        p.transporte,
        p.mundo.source_origin(1),
        tuple(p.camara.eye),
        tuple(p.camara.target),
        tuple(p.camara.forward),
        None if apoyo is None else (apoyo.source, apoyo.triangle, apoyo.surface_id),
    )


def test_t1_los_prefijos_del_reloj_corresponden_al_tiempo_transcurrido():
    for hz in range(8, 361):
        reloj = GameClock()
        for i in range(1, 10 * hz + 1):
            reloj.advance(1 / hz)
            assert reloj.sim_frame == (60 * i) // hz, (hz, i)
        assert reloj.dropped_steps == 0
    reloj = GameClock()
    assert reloj.advance(DT * (1 - 1e-7)) == 0
    assert reloj.advance(DT * 1e-7) == 1


@pytest.mark.parametrize("campo", ["wall_dt", "scale", "fixed_dt"])
@pytest.mark.parametrize("valor", [math.nan, math.inf, -1.0])
def test_t1_el_error_no_envenena_el_reloj(campo, valor):
    reloj = GameClock()
    reloj.advance(DT / 2)
    if campo != "wall_dt":
        setattr(reloj, campo, valor)
    with pytest.raises(ValueError):
        reloj.advance(valor if campo == "wall_dt" else DT)
    assert (reloj.wall_frame, reloj.sim_frame, reloj.dropped_steps) == (1, 0, 0)
    reloj.scale, reloj.fixed_dt = 1.0, DT
    assert reloj.advance(DT / 2) == 1


def test_t1_desbordamiento_sin_efectos():
    reloj = GameClock(scale=1e308)
    with pytest.raises(ValueError):
        reloj.advance(10)
    reloj.scale = 1
    assert reloj.advance(DT) == reloj.wall_frame == 1


def test_t1_la_escala_de_numpy_no_reduce_la_precision_del_acumulador():
    reloj = GameClock(scale=np.float32(1))
    assert sum(reloj.advance(1 / 144) for _ in range(1440)) == 600
    reloj = GameClock()
    muestras = np.array([DT, DT * 2, 0.025, 0.025], dtype=np.float32)
    assert sum(reloj.advance(dt) for dt in muestras) == 6


@pytest.mark.parametrize("accion", ["pausa", "reinicio"])
def test_t3_intervalo_invalido_no_modifica_la_sesion(nivel, accion):
    sesion = SesionValle(nivel, manual=True)
    sesion.avanzar(DT)
    anterior = estado(sesion.partida)
    with pytest.raises(ValueError):
        sesion.avanzar(math.nan, **{accion: True})
    assert not sesion.reloj.paused and sesion.reloj.wall_frame == 1
    assert estado(sesion.partida) == anterior


@pytest.fixture(scope="module")
def referencia(nivel):
    traza = []
    p = recorrido(nivel, observar=lambda partida: traza.append(estado(partida)))
    assert p.pasos == 585 and p.victoria and p.hitos == len(HITOS)
    return traza


@pytest.mark.parametrize("hz", [15, 24, 30, 60, 120, 144])
def test_t1_cada_paso_coincide_con_la_ruta_sin_ventana(nivel, referencia, hz):
    sesion = SesionValle(nivel, manual=False)
    traza = []
    paso = sesion.partida.paso

    def observar():
        paso()
        traza.append(estado(sesion.partida))

    sesion.partida.paso = observar
    dibujos = math.ceil(len(referencia) * hz / 60)
    for i in range(1, dibujos + 1):
        sesion.avanzar(1 / hz)
        assert sesion.partida.pasos == min(len(referencia), i * 60 // hz)
    assert sesion.reloj.wall_frame == dibujos
    assert sesion.terminada and sesion.reloj.sim_frame == 585
    assert sesion.reloj.dropped_steps == 0
    assert sesion.avanzar(DT) == 0
    assert traza == referencia
    if hz == 30:
        # El control anterior ejecutaba un solo paso por cada dibujo.
        antiguo = recorrido(nivel, limite=dibujos)
        assert not antiguo.victoria and antiguo.pasos == 293


def test_t2_salto_pendiente_se_entrega_una_vez_incluso_si_aterriza(nivel):
    sesion = SesionValle(nivel, manual=True)
    sesion.avanzar(DT, avance=0)
    assert sesion.avanzar(DT / 2, avance=0, salto=True) == 0
    assert sesion.avanzar(DT / 2, avance=0) == 1
    assert sesion.partida.vel[1] > 0
    for _ in range(42):
        sesion.avanzar(DT, avance=0)
    assert sesion.partida.apoyo is None and sesion.partida.vel[1] < 0
    assert sesion.avanzar(8 * DT, avance=0, salto=True) == 8
    assert sesion.partida.apoyo is not None and sesion.partida.vel[1] == 0


def test_t3_pausa_reanudacion_y_reinicio_sin_deuda(nivel):
    sesion = SesionValle(nivel, manual=True)
    inicial = estado(sesion.partida)
    assert np.linalg.norm(sesion.partida.camara.eye - sesion.partida.pos) > 1
    assert sesion.partida.camara.target[2] == 21
    sesion.avanzar(DT)
    sesion.avanzar(DT / 2, salto=True)
    congelada = estado(sesion.partida)
    for alternar in (True, False, False, True):
        assert sesion.avanzar(30, pausa=alternar, salto=True) == 0
        assert estado(sesion.partida) == congelada
    assert not sesion.reloj.paused
    assert sesion.avanzar(DT / 2) == 0
    assert sesion.avanzar(DT / 2) == 1
    directo = Partida(nivel)
    directo.paso()
    directo.paso()
    assert estado(sesion.partida) == estado(directo)
    sesion.avanzar(DT, pausa=True)
    assert sesion.avanzar(10, pausa=True, reinicio=True, salto=True) == 0
    assert estado(sesion.partida) == inicial
    assert not sesion.reloj.paused and not sesion.salto_pendiente
    assert sesion.reloj.sim_frame == sesion.reloj.dropped_steps == 0
    assert sesion.reloj.wall_frame == 10


def test_t4_acota_una_demora_y_no_la_cobra_dos_veces(nivel):
    sesion = SesionValle(nivel, manual=True)
    assert sesion.avanzar(1, lateral=-1, avance=0) == MAX_STEPS == 8
    directo = Partida(nivel)
    for _ in range(8):
        directo.paso(-1, 0)
    assert estado(sesion.partida) == estado(directo)
    assert sesion.avanzar(0) == 0
    assert sesion.avanzar(DT) == 1
    assert sesion.reloj.dropped_steps == 52
    assert sesion.reloj.sim_frame == sesion.partida.pasos == 9


def test_t4_caida_en_el_primer_paso_de_ocho_y_reinicio_manual():
    receta = valle.receta(detalle=0)
    rota = replace(receta, children=tuple(x for x in receta.children if x.name != "puente"))
    nivel = load_level(compile_level(rota, valle.PALETA))
    for manual in (True, False):
        sesion = SesionValle(nivel, manual=manual)
        for _ in range(20):
            assert sesion.avanzar(8 * DT) == 8
        assert sesion.avanzar(8 * DT) == 1
        assert sesion.partida.perdido
        assert sesion.partida.pasos == sesion.reloj.sim_frame == 161
        assert sesion.terminada == (not manual)
        assert sesion.avanzar(8 * DT) == 0
        assert sesion.partida.pasos == (0 if manual else 161)


def test_t4_meta_manual_sin_hitos_y_limite_automatico(nivel):
    sesion = SesionValle(nivel, manual=True)
    for i in range(13):
        sesion.avanzar(DT, salto=i == 12)
    for _ in range(75):
        sesion.avanzar(8 * DT)
    assert sesion.terminada and sesion.partida.meta_manual and not sesion.partida.victoria
    assert sesion.reloj.sim_frame == sesion.partida.pasos == 586
    sesion = SesionValle(nivel, manual=False)
    sesion.partida.pasos = 1199
    sesion.reloj.restore(1199)
    assert sesion.avanzar(8 * DT) == 1
    assert sesion.terminada and sesion.reloj.sim_frame == 1200
    assert sesion.reloj.dropped_steps == 0


def ventana_falsa(monkeypatch, secuencia, intervalo=DT):
    """Ejecuta el bucle del juego con los callbacks reales sobre eventos sintéticos."""

    class Ventana:
        _handle = None
        should_close = False

        def poll_events(self):
            eventos = next(ordenes)
            if eventos is None:
                self.should_close = True
                return
            for tecla, accion in eventos:
                self.entrada._on_key(None, int(tecla), 0, accion, 0)

        def set_title(self, titulo):
            titulos.append(titulo)

    def instalar(entrada, _handle):
        ventana.entrada = entrada

    def dibujar(camara, posiciones, *, sondear):
        assert not sondear
        dibujos.append((tuple(camara.eye), posiciones[1]))
        return True

    ordenes = iter(secuencia)
    dibujos, titulos, cierres = [], [], []
    ventana = Ventana()
    pintor = SimpleNamespace(
        ventana=ventana,
        frame=dibujar,
        ultimo_frame=object(),
        frames_dibujados=0,
        cerrar=lambda: cierres.append("pintor"),
    )
    tiempos = iter(i * intervalo for i in range(len(secuencia) + 2))
    monkeypatch.setattr(juego, "pintor_valle", lambda _: pintor)
    monkeypatch.setattr(
        juego, "time", SimpleNamespace(perf_counter=lambda: next(tiempos), sleep=lambda _: None)
    )
    monkeypatch.setattr(Input, "_install", instalar)
    monkeypatch.setattr(Input, "close", lambda _: cierres.append("entrada"))
    return dibujos, titulos, cierres


@pytest.mark.parametrize("salida", [None, [(Key.ESCAPE, glfw.PRESS), (Key.ESCAPE, glfw.RELEASE)]])
def test_t3_salida_y_flancos_antes_del_paso(nivel, monkeypatch, salida):
    pausa = [(Key.P, glfw.PRESS), (Key.P, glfw.RELEASE)]
    dibujos, titulos, cierres = ventana_falsa(
        monkeypatch, [[(Key.W, glfw.PRESS)], pausa, [], pausa, [], salida]
    )
    p = juego.jugar(nivel, True)
    assert p.pasos == 2 and len(dibujos) == 5
    assert dibujos[0] == dibujos[1] == dibujos[2] == dibujos[3]
    assert dibujos[0][1][2] < 21
    assert len(titulos) == 2 and "Pausa" in titulos[0] and "Pausa" not in titulos[1]
    assert cierres == ["entrada", "pintor"]


def test_t2_espacio_pulsado_y_soltado_entre_dos_pasos(nivel, monkeypatch):
    salto = [(Key.SPACE, glfw.PRESS), (Key.SPACE, glfw.RELEASE)]
    dibujos, _, _ = ventana_falsa(monkeypatch, [[], [], salto, [], None], DT / 2)
    p = juego.jugar(nivel, True)
    assert p.pasos == 2 and p.vel[1] > 0
    assert dibujos[1] == dibujos[2]
    assert dibujos[3][1][1] > dibujos[2][1][1]


@pytest.mark.parametrize("fallo", ["_install", "update", "close"])
def test_t4_cierra_el_pintor_si_falla_la_entrada(monkeypatch, nivel, fallo):
    _, _, cierres = ventana_falsa(monkeypatch, [[], None])

    def romper(*_):
        raise RuntimeError("fallo de entrada")

    monkeypatch.setattr(Input, fallo, romper)
    with pytest.raises(RuntimeError, match="fallo de entrada"):
        juego.jugar(nivel, True)
    assert cierres[-1] == "pintor"
    if fallo == "update":
        assert cierres == ["entrada", "pintor"]


@pytest.mark.gpu
@pytest.mark.window
def test_t5_pausa_antes_del_primer_paso_con_ventana(nivel):
    sesion = SesionValle(nivel, manual=True)
    pintor = juego.pintor_valle(nivel)
    try:
        pintor.ventana.set_title("Valle del Arco | Pausa")
        p = sesion.partida
        capturas = []
        for alternar in (True, False):
            assert sesion.avanzar(1.0, pausa=alternar) == 0
            assert pintor.frame(p.camara, (p.mundo.source_origin(1), p.pos), capturar=True)
            assert pintor.ultimo_frame.draws == 16
            capturas.append(pintor.captura.copy())
        assert np.ptp(capturas[0][:, :, 0]) > 50
        np.testing.assert_array_equal(*capturas)
        assert p.pasos == 0
    finally:
        pintor.cerrar()


@pytest.mark.parametrize("fallo", ["contexto", "tabla", "construccion", "cierre"])
def test_t4_el_pintor_libera_recursos_aunque_falle_el_montaje_o_cierre(monkeypatch, nivel, fallo):
    from unittest.mock import MagicMock

    from engine import platform, render, rhi

    ventana, grafica, tabla, pieza = (MagicMock() for _ in range(4))
    ventana.__enter__.return_value = ventana
    ventana.framebuffer_size = (1280, 720)
    grafica.__enter__.return_value = grafica
    grafica.surface_format = rhi.TextureFormat.RGBA8_UNORM
    monkeypatch.setattr(platform, "Window", lambda _: ventana)
    crear = MagicMock(return_value=grafica)
    materiales = MagicMock(return_value=tabla)
    monkeypatch.setattr(rhi, "create_graphics_context", crear)
    monkeypatch.setattr(render, "MaterialTable", materiales)
    monkeypatch.setattr(render, "load_gltf_textures", lambda *a, **kw: {})
    monkeypatch.setattr(render, "register_gltf_materials", lambda *a, **kw: {})
    monkeypatch.setattr(render, "LevelFeature", lambda *a: pieza)
    sitio = {
        "contexto": crear,
        "tabla": materiales,
        "construccion": pieza.build,
        "cierre": pieza.close,
    }
    sitio[fallo].side_effect = RuntimeError("fallo provocado")
    with pytest.raises(RuntimeError, match="fallo provocado"):
        juego.pintor_valle(nivel).cerrar()
    ventana.__exit__.assert_called_once()
    if fallo != "contexto":
        grafica.__exit__.assert_called_once()
    if fallo in ("construccion", "cierre"):
        tabla.close.assert_called_once()
        assert pieza.close.call_count == (1 if fallo == "construccion" else 3)


@pytest.mark.parametrize("factor", [0.9, 2.0])
def test_t5_el_banco_detecta_un_reloj_de_partida_alterado(nivel, monkeypatch, factor):
    from benchmarks import fase26_valle as banco

    class Alterada(SesionValle):
        def avanzar(self, intervalo):
            return super().avanzar(intervalo * factor)

    monkeypatch.setattr(banco, "SesionValle", Alterada)
    with pytest.raises(RuntimeError, match="incoherentes"):
        banco.cadencias(nivel)
