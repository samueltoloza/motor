"""Banco del Valle del Arco. Ejecutar en serie con python benchmarks/fase25_valle.py.

El perfil, las consultas de diagnóstico y la GPU van fuera de la medida del tick.
"""

import argparse
import cProfile
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from games.plataformas import valle
from games.plataformas.jugar_valle import CELDA, Partida, pintor_valle, recorrido

from engine.collision import BODY_RADIUS, CollisionMesh, TriangleGrid


def candidatos(rejilla, xz):
    filas, caras = rejilla.candidates_in_box(xz[:, 0], xz[:, 1], BODY_RADIUS)
    unicos = np.unique(np.column_stack((filas, caras)), axis=0)
    return np.bincount(unicos[:, 0].astype(int), minlength=len(xz))


def traza(nivel):
    datos = []

    def guardar(p):
        datos.append((*p.pos, *p.mundo.source_origin(1)))

    partida = recorrido(nivel, observar=guardar)
    if not partida.victoria:
        raise RuntimeError("el recorrido quedó incompleto")
    filas = np.array(datos)
    xz = filas[:, [0, 2]]
    en_balsa = xz - filas[:, [3, 5]]
    moviles = candidatos(partida.movil, en_balsa)
    return filas, candidatos(partida.rejilla, xz) + moviles


def estructura(nivel):
    filas, conteo = traza(nivel)
    arte = nivel.visual
    unida = TriangleGrid(CollisionMesh(arte.vertices, arte.faces), cell_size=CELDA)
    balsa = nivel.movers[0].visual
    unida_movil = TriangleGrid(CollisionMesh(balsa.vertices, balsa.faces), cell_size=CELDA)
    xz = filas[:, [0, 2]]
    juntos = candidatos(unida, xz) + candidatos(unida_movil, xz - filas[:, [3, 5]])
    print(
        "candidatos p95 física y unificada",
        np.percentile(conteo, 95),
        np.percentile(juntos, 95),
        "máximos",
        max(conteo),
        max(juntos),
    )
    print(
        "visuales, de adorno y físicos",
        arte.triangle_count + balsa.triangle_count,
        nivel.decoration_triangles,
        nivel.collision.count + nivel.movers[0].collision.count,
    )


def medir(nivel, rondas):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    try:
        from suelo_fijo import SUELO_DE_REFERENCIA_MS, dispersion, muestrear
    finally:
        sys.path.pop(0)
    recorrido(nivel)
    suelos = []
    p99 = []
    razones = []
    muestras = []
    for _ in range(rondas):
        primero = len(suelos)
        partida = Partida(nivel)
        tiempos = []
        for i in range(1200):
            if i % 60 == 0:
                suelos.extend(muestrear(1))
            inicio = time.perf_counter_ns()
            partida.paso()
            tiempos.append((time.perf_counter_ns() - inicio) * 1e-6)
            if partida.victoria:
                break
        if not partida.victoria:
            raise RuntimeError("ruta no completada")
        muestras.extend(tiempos)
        p99.append(float(np.percentile(tiempos, 99)))
        razones.append(p99[-1] / statistics.median(suelos[primero:]))
    print("p99 en suelos por ronda", np.round(razones, 4))
    base = statistics.median(suelos)
    total = float(np.percentile(muestras, 99))
    print(
        "p99 por ronda (ms)",
        np.round(p99, 4),
        "global",
        round(total, 4),
        "p50",
        round(statistics.median(muestras), 4),
        "n",
        len(muestras),
    )
    print(
        "suelo p50 ms",
        round(base, 4),
        "dispersión",
        round(dispersion(suelos), 3),
        "p99/suelo",
        round(total / base, 4),
        "límite §4",
        round(1.5 / SUELO_DE_REFERENCIA_MS, 4),
        "térmico sin controlar",
    )
    perfil = cProfile.Profile()
    perfil.runcall(recorrido, nivel)
    perfil.print_stats("cumulative")


def ventana(nivel):
    pintor = pintor_valle(nivel)
    partida = Partida(nivel)
    cpu, pared = [], []
    try:
        while not partida.victoria and partida.pasos < 1200:
            inicio = time.perf_counter_ns()
            hilo = time.thread_time_ns()
            partida.paso()
            if not pintor.frame(partida.camara, (partida.mundo.source_origin(1), partida.pos)):
                raise RuntimeError("ventana cerrada")
            cpu.append((time.thread_time_ns() - hilo) * 1e-6)
            pared.append((time.perf_counter_ns() - inicio) * 1e-6)
    finally:
        pintor.cerrar()
    if not partida.victoria:
        raise RuntimeError("ruta no completada")
    print(
        "ventana, frames",
        pintor.frames_dibujados,
        "p99 ms hilo y pared",
        np.percentile(cpu, 99),
        np.percentile(pared, 99),
        "térmico sin controlar",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ventana", action="store_true")
    args = parser.parse_args()
    nivel = valle.cargar()
    if args.ventana:
        ventana(nivel)
    else:
        estructura(nivel)
        medir(nivel, 5)
