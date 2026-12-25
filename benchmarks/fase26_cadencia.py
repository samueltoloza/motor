"""Bloque 103. Coste de observar la cadencia de dibujo, sin rasterizar."""

import argparse
import cProfile
import pstats
import time
from array import array
from functools import partial
from types import SimpleNamespace

import numpy as np
from benchmarks.fase26_control import entrada_activa, medir_pares
from games.plataformas import valle
from games.plataformas.cadencia_valle import InformeCadencia
from games.plataformas.control_valle import ControlManual
from games.plataformas.informe_valle import foto
from games.plataformas.jugar_valle import DT, SesionValle


def pareja_cadencia(nivel, ronda, muestrear):
    controles = [ControlManual(SesionValle(nivel, manual=True)) for _ in range(2)]
    entradas = entrada_activa(), entrada_activa()
    finales = array("q", [0]) * 1170
    lecturas = 0

    def registrar_fin():
        nonlocal lecturas
        fin = time.perf_counter_ns()
        finales[lecturas] = fin
        lecturas += 1
        return fin

    informe = InformeCadencia(registrar_fin)
    pintor = SimpleNamespace(frames_dibujados=0, ultimo_frame=None)
    datos = SimpleNamespace(draws=16, instances=16)
    muestras, suelos = ([], []), []
    for ciclo in range(1, 1171):
        if ciclo % 60 == 1:
            suelos.extend(muestrear(1))
        # Simular el resultado del pintor. El reloj del observador sí se lee.
        dibujado = ciclo % 10 not in (4, 5, 6)
        pintor.frames_dibujados += dibujado
        pintor.ultimo_frame = datos if dibujado else None
        for i in (0, 1) if (ronda + ciclo) % 2 else (1, 0):
            control = controles[i]
            inicio = time.perf_counter_ns()
            pasos = control.avanzar(entradas[i].update(), DT / 2)
            if i:
                informe.registrar(control.sesion, pintor, pasos, 1.0, False)
            muestras[i].append((time.perf_counter_ns() - inicio) * 1e-6)
            if pasos != int(ciclo % 2 == 0):
                raise RuntimeError("pasos incorrectos a 120 Hz")
        a, b = controles[0].sesion, controles[1].sesion
        if foto(a) != foto(b) or a.terminada != b.terminada:
            raise RuntimeError(f"trayectoria distinta en el ciclo {ciclo}")
    if not (a.terminada and a.partida.meta_manual and a.partida.pasos == 585):
        raise RuntimeError("la ruta no llegó al patio")

    normal = informe.normal.resumen()
    if lecturas != 819:
        raise RuntimeError("cadencia incoherente con los dibujos simulados")
    # Comprobar fuera de la medida las unidades y los tiempos reales de la serie.
    intervalos = np.diff(finales[:lecturas]) / 1e6
    p50, p99 = np.percentile(intervalos, [50, 99])
    total = finales[lecturas - 1] - finales[0]
    if not (
        not informe.fallo
        and informe.ciclos == a.reloj.wall_frame == b.reloj.wall_frame == 1170
        and informe.pasos == normal["pasos_entre_dibujos"] == 585
        and informe.dibujos == 819
        and informe.en_pausa == informe.lenta.intervalos == 0
        and normal["intervalos"] == normal["intervalos_percentiles"] == 818
        and normal["sin_paso"] == 350
        and normal["un_paso"] == 351
        and normal["varios_pasos"] == 117
        and normal["max_pasos"] == 2
        and normal["p99_ms"] == p99
        and normal["p50_ms"] == p50
        and normal["segundos"] == total / 1e9
        and normal["dibujos_por_segundo"] == 818e9 / total
        and a.reloj.dropped_steps == b.reloj.dropped_steps == 0
    ):
        raise RuntimeError("cadencia incoherente con los dibujos simulados")
    return muestras, suelos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", required=True)
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    args = parser.parse_args()
    if args.rondas < 1:
        parser.error("se requiere al menos una ronda")
    medir = partial(pareja_cadencia, valle.cargar())
    medir_pares([("manual frente a manual con cadencia", medir)], args.rondas, unidad="ciclos")
    if args.perfil:
        with cProfile.Profile() as perfil:
            medir(0, lambda _: [])
        pstats.Stats(perfil).strip_dirs().sort_stats("cumulative").print_stats(
            "cadencia_valle|control_valle.py.*avanzar|input.py.*update"
        )


if __name__ == "__main__":
    main()
