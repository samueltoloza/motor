"""Banco del Valle del Arco. Ejecutar en serie con python benchmarks/fase25_valle.py.

El perfil, las consultas de diagnóstico y la GPU van fuera de la medida del tick.
"""

import argparse
import cProfile
import json
import platform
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


def medir(nivel, rondas, *, perfil=False):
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
    )
    if perfil:
        muestra = cProfile.Profile()
        muestra.runcall(recorrido, nivel)
        muestra.print_stats("cumulative")
    return {
        "pasos": len(muestras),
        "p99_ms": p99,
        "mediana_p99_ms": statistics.median(p99),
        "global_p99_ms": total,
        "global_p50_ms": statistics.median(muestras),
        "suelo_p50_ms": base,
        "dispersion_suelo": dispersion(suelos),
        "p99_en_suelos": razones,
        "dispersion_p99_en_suelos": max(razones) / min(razones),
        "cumple_1_5_ms": statistics.median(p99) <= 1.5,
    }


def gpu_fisica(adaptador):
    """Aceptar sólo adaptadores que el backend identifica como GPU física."""
    tipo = adaptador.adapter_type.lower().replace("_", "").replace(" ", "")
    software = (
        "basic render",
        "basic display",
        "remote display",
        "virtualbox",
        "warp",
        "llvmpipe",
        "swiftshader",
        "software",
    )
    return tipo in {"discretegpu", "integratedgpu"} and not any(
        marca in adaptador.name.lower() for marca in software
    )


def resumen_ventana(muestras):
    """Mismo estimador que RhiFrameStats. La pared conserva todas las esperas."""
    pared, tick, adquirir, enviar, presentar = np.asarray(muestras).T
    activo = pared - adquirir - enviar - presentar
    if (
        not np.isfinite(muestras).all()
        or np.any(np.asarray(muestras) < 0)
        or np.any(activo <= tick)
    ):
        raise ValueError("los tiempos del fotograma y las esperas del controlador son incoherentes")
    envio = float(np.median(enviar))
    return {
        "frames": len(pared),
        "cpu_estimada_p99_ms": float(np.percentile(activo, 99)) + envio,
        "render_estimado_p99_ms": float(np.percentile(activo - tick, 99)) + envio,
        "envio_p50_ms": envio,
        "pared_p99_ms": float(np.percentile(pared, 99)),
        "fps_medios": 1000 / float(np.mean(pared)),
    }


def ventana(nivel, rondas, *, exigir_gpu=False):
    pintor = pintor_valle(nivel, vsync=False)
    try:
        adaptador = pintor.gfx.adapter
        datos = {
            "nombre": adaptador.name,
            "backend": adaptador.backend,
            "tipo": adaptador.adapter_type,
            "gpu_fisica": gpu_fisica(adaptador),
            "resolucion": pintor.ventana.framebuffer_size,
            "vsync_solicitado": False,
            "rondas": [],
        }
        print(datos, flush=True)
        if exigir_gpu and not datos["gpu_fisica"]:
            print("El adaptador no acredita una GPU física. Se omite el banco de ventana.")
            return datos
        piezas = (pintor.feature, *pintor.moviles)
        esperados = sum(p.submesh_count for p in piezas)
        if len(piezas) != 3 or any(p.submesh_count <= 0 for p in piezas):
            raise RuntimeError("faltan submallas del valle, la balsa o el personaje")
        datos["dibujos_por_frame"] = esperados
        # Calentar las tuberías fuera del reloj y reiniciar desde el mismo punto.
        for ronda in range(rondas + 1):
            partida = Partida(nivel)
            muestras = []
            for _ in range(30 if ronda == 0 else 1200):
                inicio = time.perf_counter_ns()
                partida.paso()
                simulado = time.perf_counter_ns()
                if not pintor.frame(partida.camara, (partida.mundo.source_origin(1), partida.pos)):
                    raise RuntimeError("ventana cerrada")
                fin = time.perf_counter_ns()
                stats = pintor.ultimo_frame
                if stats is None:
                    raise RuntimeError("fotograma omitido, mantén visible la ventana")
                if stats.draws != esperados or stats.instances != esperados:
                    raise RuntimeError("dibujo incompleto del valle")
                muestras.append(
                    (
                        (fin - inicio) * 1e-6,
                        (simulado - inicio) * 1e-6,
                        stats.acquire_wait_ms,
                        stats.submit_wait_ms,
                        stats.present_wait_ms,
                    )
                )
                if partida.victoria:
                    break
            if ronda == 0:
                continue
            if not partida.victoria:
                raise RuntimeError("ruta no completada")
            resultado = resumen_ventana(muestras)
            datos["rondas"].append(resultado)
            print("ronda", ronda, resultado, flush=True)
    finally:
        pintor.cerrar()
    medianas = {
        clave: statistics.median(r[clave] for r in datos["rondas"])
        for clave in datos["rondas"][0]
        if clave != "frames"
    }
    datos["medianas"] = medianas
    datos["dispersion_max_min"] = {}
    for clave in ("cpu_estimada_p99_ms", "render_estimado_p99_ms", "pared_p99_ms"):
        serie = [r[clave] for r in datos["rondas"]]
        datos["dispersion_max_min"][clave] = max(serie) / min(serie)
    datos["cumple_cpu_estimada_6_ms"] = medianas["cpu_estimada_p99_ms"] <= 6
    datos["cumple_render_estimado_1_5_ms"] = medianas["render_estimado_p99_ms"] <= 1.5
    datos["cumple_60_fps"] = medianas["pared_p99_ms"] <= 1000 / 60 and medianas["fps_medios"] >= 60
    print("medianas", medianas)
    return datos


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--ventana", action="store_true")
    modo.add_argument("--headless", action="store_true")
    parser.add_argument("--exigir-gpu", action="store_true")
    parser.add_argument("--rondas", type=int, default=5)
    parser.add_argument("--perfil", action="store_true")
    parser.add_argument("--json", type=Path)
    parser.add_argument(
        "--frio", action="store_true", help="inicio en frío declarado por el operador"
    )
    args = parser.parse_args()
    if args.rondas < 1 or (args.exigir_gpu and not args.ventana):
        parser.error("se requiere al menos una ronda y --exigir-gpu requiere --ventana")
    nivel = valle.cargar()
    print("inicio en frío declarado" if args.frio else "térmico sin controlar")
    informe = {
        "python": platform.python_version(),
        "sistema": platform.platform(),
        "procesador": platform.processor(),
        "inicio_en_frio_declarado": args.frio,
    }
    if args.ventana:
        informe["ventana"] = ventana(nivel, args.rondas, exigir_gpu=args.exigir_gpu)
    else:
        estructura(nivel)
        informe["simulacion"] = medir(nivel, args.rondas, perfil=args.perfil)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.exigir_gpu and not informe["ventana"]["gpu_fisica"]:
        sys.exit(2)
