"""Bloque 101. Un ciclo y un paso físico por muestra en cada brazo."""

import argparse
import cProfile
import pstats
import time
from functools import partial

import glfw
from benchmarks.fase26_control import entrada_activa, medir_pares
from games.plataformas import valle
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import foto_fisica
from games.plataformas.jugar_valle import DT, SesionValle

from engine.platform import Key


def pulsar(entrada, tecla):
    entrada._on_key(None, tecla, 0, glfw.PRESS, 0)
    entrada._on_key(None, tecla, 0, glfw.RELEASE, 0)


def comprobar(sesion, referencia, paso, *, pausa, escala, preparacion=2):
    reloj = sesion.reloj
    if not (
        reloj.paused == pausa
        and reloj.scale == escala
        and reloj.wall_frame == paso + preparacion
        and reloj.dropped_steps == 0
        and reloj.sim_frame == sesion.partida.pasos == paso
        and not sesion.salto_pendiente
        and sesion.terminada == referencia.meta_manual == (paso == 588)
        and foto_fisica(sesion.partida) == foto_fisica(referencia)
    ):
        raise RuntimeError(f"reloj o trayectoria incorrectos en el paso {paso}")


def pareja_tiempo(nivel, pausa, ronda, muestrear):
    entradas = entrada_activa(), entrada_activa()
    controles = [ControlManual(SesionValle(nivel, manual=True)) for _ in entradas]
    referencia = SesionValle(nivel, manual=True).partida
    intervalos = DT, 1.0 if pausa else 4 * DT
    escala = 1.0 if pausa else 0.25
    pulsar(entradas[1], Key.P if pausa else Key.B)
    # Una muestra sin X y con tiempo insuficiente para la cámara lenta
    # descubre un brazo que imponga siempre un paso por ciclo.
    for ciclo in (1, 2):
        for i in (0, 1):
            dt = DT if ciclo == 2 and i == 1 else 0.0
            if controles[i].avanzar(entradas[i].update(), dt) != 0:
                raise RuntimeError("la preparación debe conservar el paso 0")
            comprobar(
                controles[i].sesion,
                referencia,
                0,
                pausa=pausa and i == 1,
                escala=escala if i else 1.0,
                preparacion=ciclo,
            )

    muestras, suelos = ([], []), []
    for paso in range(1, 589):
        if (paso - 1) % 60 == 0:
            suelos.extend(muestrear(1))
        for entrada in entradas:
            if paso in (12, 15):
                entrada._on_key(None, Key.W, 0, glfw.RELEASE if paso == 12 else glfw.PRESS, 0)
            if paso == 13:
                pulsar(entrada, Key.SPACE)
        if pausa:
            pulsar(entradas[1], Key.X)
        for i in (0, 1) if (ronda + paso) % 2 else (1, 0):
            inicio = time.perf_counter_ns()
            pasos = controles[i].avanzar(entradas[i].update(), intervalos[i])
            muestras[i].append((time.perf_counter_ns() - inicio) * 1e-6)
            if pasos != 1:
                raise RuntimeError(f"se esperaba un único paso en la muestra {paso}")
        # Oráculo directo, sin pasar por el reloj ni los controles ensayados.
        referencia.paso(0, 0 if 12 <= paso <= 14 else 1, paso == 13)
        comprobar(controles[0].sesion, referencia, paso, pausa=False, escala=1.0)
        comprobar(controles[1].sesion, referencia, paso, pausa=pausa, escala=escala)
    return muestras, suelos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", required=True, action="store_true")
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se requiere al menos una ronda")
    nivel = valle.cargar()
    pares = (
        ("normal frente a cámara lenta", partial(pareja_tiempo, nivel, False)),
        ("normal frente a paso en pausa", partial(pareja_tiempo, nivel, True)),
    )
    medir_pares(pares, args.rondas)
    if args.perfil:
        with cProfile.Profile() as perfil:
            for _, medir_par in pares:
                medir_par(0, lambda _: [])
        pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats(
            "gametime.py|control_valle.py.*avanzar|jugar_valle.py.*avanzar|input.py.*update"
        )


if __name__ == "__main__":
    main()
