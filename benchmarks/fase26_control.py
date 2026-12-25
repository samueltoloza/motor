"""Bloques 99 y 100. Coste de la entrada manual en serie, sin ventana ni esperas."""

import argparse
import cProfile
import pstats
import statistics
import sys
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import glfw
import numpy as np
from games.plataformas import valle
from games.plataformas.control_valle import PRIORITARIAS, ControlManual
from games.plataformas.informe_valle import InformeManual, foto
from games.plataformas.jugar_valle import DT, SesionValle
from games.plataformas.mando_valle import MandoValle

from engine.platform import FakeGamepadSource, Gamepad, GamepadAxis, GamepadButton, Input, Key


def entrada_activa(*, avance=True):
    with patch.object(Input, "_install", lambda *_: None):
        entrada = Input(SimpleNamespace(_handle=None), priority_keys=PRIORITARIAS)
    if avance:
        entrada._on_key(None, Key.W, 0, glfw.PRESS, 0)
    return entrada


def anterior(entrada, control, _informe):
    """Cableado anterior de la partida manual, sobre el mismo consolidador."""
    estado = entrada.update()
    control.sesion.avanzar(
        DT,
        estado.axis(Key.A, Key.D),
        estado.axis(Key.S, Key.W),
        estado.just_pressed(Key.SPACE),
        pausa=estado.just_pressed(Key.P),
        reinicio=estado.just_pressed(Key.R),
    )


def actual(entrada, control, _informe):
    control.avanzar(entrada.update(), DT)


def observado(entrada, control, informe):
    control.avanzar(entrada.update(), DT, informe=informe)
    # Se mide la contabilidad de un dibujo entregado, sin rasterizar.
    informe.despues(control.sesion, True)


def pareja(nivel, brazos, ronda, muestrear):
    controles = [ControlManual(SesionValle(nivel, manual=True)) for _ in brazos]
    entradas = [entrada_activa() for _ in brazos]
    informes = [InformeManual() for _ in brazos]
    muestras, suelos = ([], []), []
    for paso in range(1200):
        if paso % 60 == 0:
            suelos.extend(muestrear(1))
        for i in (0, 1) if (ronda + paso) % 2 else (1, 0):
            inicio = time.perf_counter_ns()
            brazos[i](entradas[i], controles[i], informes[i])
            muestras[i].append((time.perf_counter_ns() - inicio) * 1e-6)
        a, b = controles[0].sesion, controles[1].sesion
        if not a.partida.pasos == b.partida.pasos == paso + 1:
            raise RuntimeError("se requiere exactamente un paso por muestra en ambos brazos")
        if a.terminada or b.terminada:
            break
    if not (
        a.partida.meta_manual
        and b.partida.meta_manual
        and foto(a) == foto(b)
        and a.reloj.sim_frame == b.reloj.sim_frame == len(muestras[0])
        and a.reloj.dropped_steps == 0
    ):
        raise RuntimeError("la partida manual no coincide con el control")
    if observado in brazos:
        informe = informes[brazos.index(observado)]
        if not (
            informe.pasos == informe.dibujos == informe.ciclos == a.partida.pasos
            and informe.reinicios == informe.interrupciones == informe.ocultos == 0
            and informe.resultado == "incompleto"
        ):
            raise RuntimeError("el informe de la ruta manual es incoherente")
    return muestras, suelos


class FuenteContada(FakeGamepadSource):
    def __init__(self):
        super().__init__()
        self.lecturas = 0
        self.muestra = self.buttons, self.axes

    def read(self, slot):
        if slot != 0:
            raise RuntimeError("el banco espera el mando del puesto 0")
        self.lecturas += 1
        return self.muestra if self.connected else None


def pareja_mando(nivel, ronda, muestrear):
    """T13. Comparar con el teclado y con órdenes físicas independientes."""
    fuente = FuenteContada()
    teclado = ControlManual(SesionValle(nivel, manual=True))
    mando = ControlManual(SesionValle(nivel, manual=True), mando=MandoValle(Gamepad(fuente)))
    referencia = SesionValle(nivel, manual=True)
    entradas = entrada_activa(avance=False), entrada_activa(avance=False)
    controles = teclado, mando
    muestras, suelos = ([], []), []
    for i in (0, 1):
        controles[i].avanzar(entradas[i].update(), 0.0)
    if fuente.lecturas != 1:
        raise RuntimeError("el mando requiere una lectura neutra inicial")
    for paso in range(1, 589):
        if (paso - 1) % 60 == 0:
            suelos.extend(muestrear(1))
        if paso in (1, 12, 15):
            entradas[0]._on_key(None, Key.W, 0, glfw.RELEASE if paso == 12 else glfw.PRESS, 0)
            fuente.set_axis(GamepadAxis.LEFT_Y, 0 if paso == 12 else -1)
        if paso == 13:
            entradas[0]._on_key(None, Key.SPACE, 0, glfw.PRESS, 0)
            entradas[0]._on_key(None, Key.SPACE, 0, glfw.RELEASE, 0)
            fuente.press(GamepadButton.A)
        if paso == 14:
            fuente.press()
        for i in (0, 1) if (ronda + paso) % 2 else (1, 0):
            inicio = time.perf_counter_ns()
            controles[i].avanzar(entradas[i].update(), DT)
            muestras[i].append((time.perf_counter_ns() - inicio) * 1e-6)
        referencia.avanzar(DT, 0, 0 if 12 <= paso <= 14 else 1, paso == 13)
        estado = entradas[1].state
        if (
            fuente.lecturas != paso + 1
            or estado.keys.any()
            or any(estado.just_pressed(tecla) or estado.just_released(tecla) for tecla in Key)
        ):
            raise RuntimeError(f"lectura de mando o teclado incorrecta en el paso {paso}")
        for sesion in (teclado.sesion, mando.sesion, referencia):
            if not sesion.partida.pasos == sesion.reloj.sim_frame == paso:
                raise RuntimeError(f"la muestra debe ejecutar sólo el paso {paso}")
        if not foto(teclado.sesion) == foto(mando.sesion) == foto(referencia):
            raise RuntimeError(f"trayectoria incorrecta en el paso {paso}")
    for sesion in (teclado.sesion, mando.sesion, referencia):
        if not (
            sesion.terminada
            and sesion.partida.meta_manual
            and sesion.partida.pasos == 588
            and sesion.reloj.sim_frame == 588
            and sesion.reloj.dropped_steps == 0
        ):
            raise RuntimeError("la ruta de mando no llegó en 588 pasos sin descartes")
    return muestras, suelos


def medir(nivel, rondas, *, mando=False):
    pares = (
        [("teclado frente a mando simulado", partial(pareja_mando, nivel))]
        if mando
        else [
            (f"{a.__name__} frente a {b.__name__}", partial(pareja, nivel, (a, b)))
            for a, b in ((anterior, actual), (actual, observado))
        ]
    )
    medir_pares(pares, rondas)


def medir_pares(pares, rondas, *, unidad="pasos"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    try:
        from suelo_fijo import dispersion, muestrear
    finally:
        sys.path.pop(0)
    print("sin ventana, térmico sin controlar, control manual AB/BA")
    for titulo, medir_par in pares:
        print(titulo)
        medir_par(0, muestrear)
        suelos, p99 = [], []
        for ronda in range(rondas):
            muestras, base = medir_par(ronda, muestrear)
            suelos.extend(base)
            a, b = np.percentile(muestras, 99, axis=1)
            p99.append((a, b))
            print(
                f"{ronda + 1} · {len(muestras[0])} {unidad}, p99 {a:.4f} y {b:.4f} ms, "
                f"B/A {b / a:.4f}, B/suelo {b / statistics.median(base):.4f}"
            )
        a, b = np.median(p99, axis=0)
        print(f"medianas p99 {a:.4f} y {b:.4f} ms")
        print(f"suelo mediano {statistics.median(suelos):.4f} ms, p90/p10 {dispersion(suelos):.3f}")


def perfilar(nivel, *, mando=False):
    if mando:
        with cProfile.Profile() as perfil:
            pareja_mando(nivel, 0, lambda _: [])
        pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats(
            "mando_valle|gamepad.py|control_valle.py.*avanzar|input.py.*update"
        )
        return
    control = ControlManual(SesionValle(nivel, manual=True))
    entrada = entrada_activa()
    informe = InformeManual()
    with cProfile.Profile() as perfil:
        for _ in range(1200):
            observado(entrada, control, informe)
            if control.sesion.terminada:
                break
    pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats(
        "observado|control_valle|informe_valle|input.py.*update"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    parser.add_argument("--mando", action="store_true")
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se requiere al menos una ronda")
    nivel = valle.cargar()
    medir(nivel, args.rondas, mando=args.mando)
    if args.perfil:
        perfilar(nivel, mando=args.mando)
