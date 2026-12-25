"""Bloque 102. Marcar y volver en la balsa frente a una espera en pausa."""

import argparse
import cProfile
import pstats
import time
from functools import partial

from benchmarks.fase26_control import entrada_activa, medir_pares
from benchmarks.fase26_tiempo import pulsar
from games.plataformas import valle
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import foto_fisica
from games.plataformas.jugar_valle import DT, SesionValle

from engine.platform import Key


def preparar(nivel):
    sesion = SesionValle(nivel, manual=True)
    for _ in range(60):
        sesion.avanzar(8 * DT)
    if sesion.partida.apoyo.source != 1 or sesion.partida.pasos != 480:
        raise RuntimeError("la ruta no alcanzó la balsa")
    sesion.avanzar(0, pausa=True)
    return ControlManual(sesion)


def verificar(s, foto, ciclo):
    if not (
        s.reloj.paused
        and not s.terminada
        and s.reloj.scale == 1
        and s.reloj.wall_frame == ciclo
        and s.reloj.sim_frame == s.partida.pasos
        and s.reloj.dropped_steps == 0
        and not s.salto_pendiente
        and foto_fisica(s.partida) == foto
    ):
        raise RuntimeError(f"estado incorrecto en el ciclo {ciclo} de práctica")


def pareja_marca(nivel, tecla, ronda, muestrear, *, muestras=300):
    controles = preparar(nivel), preparar(nivel)
    entradas = entrada_activa(), entrada_activa()
    referencia = preparar(nivel).sesion.partida
    antes = foto_fisica(referencia)
    referencia.paso()
    despues = foto_fisica(referencia)
    s = controles[1].sesion
    inicial = s.partida
    ciclo = s.reloj.wall_frame
    tiempos, suelos = ([], []), []
    if tecla == Key.Z:
        pulsar(entradas[1], Key.C)
        controles[1].avanzar(entradas[1].update(), 0)
        ciclo += 1
        verificar(s, antes, ciclo)
        pulsar(entradas[1], Key.X)
        controles[1].avanzar(entradas[1].update(), 0)
        ciclo += 1
        verificar(s, despues, ciclo)

    for indice in range(muestras):
        if indice % 60 == 0:
            suelos.extend(muestrear(1))
        previa = s.marca
        partida = s.partida
        pulsar(entradas[1], tecla)
        for i in (0, 1) if (ronda + indice) % 2 else (1, 0):
            inicio = time.perf_counter_ns()
            pasos = controles[i].avanzar(entradas[i].update(), 1.0)
            tiempos[i].append((time.perf_counter_ns() - inicio) * 1e-6)
            if pasos != 0:
                raise RuntimeError("la operación de práctica ejecutó física")
        ciclo += 1
        verificar(controles[0].sesion, antes, 62 + indice)
        verificar(s, antes, ciclo)
        if (
            controles[0].sesion.marca is not None
            or s.marca is None
            or (s.marca is previa) != (tecla == Key.Z)
            or (partida is s.partida) != (tecla == Key.C)
        ):
            raise RuntimeError("la orden de marca no llegó al juego")

        # Seguir un paso detecta una cámara o un transporte mal restaurados.
        # Estas comprobaciones siempre quedan fuera del tramo cronometrado.
        pulsar(entradas[1], Key.X)
        controles[1].avanzar(entradas[1].update(), 0)
        ciclo += 1
        verificar(s, despues, ciclo)
        if tecla == Key.C:
            pulsar(entradas[1], Key.Z)
            controles[1].avanzar(entradas[1].update(), 0)
            ciclo += 1
            verificar(s, antes, ciclo)
        if (
            s.partida.rejilla is not inicial.rejilla
            or s.partida.movil is not inicial.movil
            or s.partida.consultas is not inicial.consultas
        ):
            raise RuntimeError("se duplicó la geometría al volver")
    if tecla == Key.C:
        # El último retorno también debe tener una continuación comprobada.
        pulsar(entradas[1], Key.X)
        controles[1].avanzar(entradas[1].update(), 0)
        verificar(s, despues, ciclo + 1)
    return tiempos, suelos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se requiere al menos una ronda")
    nivel = valle.cargar()
    pares = (
        ("espera frente a marcar", partial(pareja_marca, nivel, Key.C)),
        ("espera frente a volver", partial(pareja_marca, nivel, Key.Z)),
    )
    medir_pares(pares, args.rondas, unidad="operaciones")
    if args.perfil:
        with cProfile.Profile() as perfil:
            for _, medir_par in pares:
                medir_par(0, lambda _: [])
        pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats(
            "copia_practica|recuperar|dynamic.py.*fork|copy.py.*deepcopy"
        )


if __name__ == "__main__":
    main()
