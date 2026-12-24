"""Bloque 99. Coste de la entrada manual en serie, sin ventana ni esperas."""

import argparse
import cProfile
import pstats
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import glfw
import numpy as np
from games.plataformas import valle
from games.plataformas.control_valle import PRIORITARIAS, ControlManual
from games.plataformas.informe_valle import InformeManual, foto
from games.plataformas.jugar_valle import DT, SesionValle

from engine.platform import Input, Key


def entrada_activa():
    with patch.object(Input, "_install", lambda *_: None):
        entrada = Input(SimpleNamespace(_handle=None), priority_keys=PRIORITARIAS)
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
    estado = entrada.update()
    informe.antes(control.sesion, estado)
    control.avanzar(estado, DT)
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


def medir(nivel, rondas):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    try:
        from suelo_fijo import dispersion, muestrear
    finally:
        sys.path.pop(0)
    print("sin ventana, térmico sin controlar, control manual AB/BA")
    for brazos in ((anterior, actual), (actual, observado)):
        print(brazos[0].__name__, "frente a", brazos[1].__name__)
        pareja(nivel, brazos, 0, muestrear)
        suelos, p99 = [], []
        for ronda in range(rondas):
            muestras, base = pareja(nivel, brazos, ronda, muestrear)
            suelos.extend(base)
            a, b = np.percentile(muestras, 99, axis=1)
            p99.append((a, b))
            print(
                f"{ronda + 1} · {len(muestras[0])} pasos, p99 {a:.4f} y {b:.4f} ms, "
                f"B/A {b / a:.4f}, B/suelo {b / statistics.median(base):.4f}"
            )
        a, b = np.median(p99, axis=0)
        print(f"medianas p99 {a:.4f} y {b:.4f} ms")
        print(f"suelo mediano {statistics.median(suelos):.4f} ms, p90/p10 {dispersion(suelos):.3f}")


def perfilar(nivel):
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
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se requiere al menos una ronda")
    nivel = valle.cargar()
    medir(nivel, args.rondas)
    if args.perfil:
        perfilar(nivel)
