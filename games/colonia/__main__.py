"""Colonia — el arnés del vertical slice: monta, corre y mide.

Este módulo **no se recarga en caliente**: monta la ventana, los materiales y la
cámara, y esos recursos no sobreviven a un `importlib.reload`. La lógica está en
`gameplay.py`, que sí se recarga.

Corridas (Constitución §4.4 y criterio 1 del diseño, partido en dos):

    python -m games.colonia --headless      # 1a: CPU sin GPU compitiendo
    python -m games.colonia                 # 1b: el conjunto, con GPU

`dt` va **fijo** en las dos: con el reloj libre, el `dt` mediano fue 1,813 ms
headless contra 16,631 con vsync (9,2×), y el movimiento depende de `dt` — sin
fijarlo, las dos corridas simulan mundos distintos y no son comparables.

JSON en la última línea.
"""

import json
import math
import statistics
import sys

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.ecs import World
from engine.runtime import Engine
from games.colonia import gameplay as g

AGENTES = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 20_000
# Un montón por agente, aproximadamente. Con reserva EXCLUSIVA la fracción de
# agentes con destino no puede pasar de recursos/agentes: con 1 recurso por cada
# 20 agentes, el 95 % de la colonia estaba condenada a no tener destino nunca y
# el criterio 3 no podía cumplirse por construcción. La capacidad múltiple por
# montón es la otra salida, y queda declarada como no explorada.
RECURSOS = max(int(AGENTES * 0.4), 32)
PLAZAS_POR_MONTON = 4
HEADLESS = "--headless" in sys.argv
DEV = "--dev" in sys.argv
FRAMES = 600
WARMUP = 30
DT = 1.0 / 60.0  # FIJO: ver el docstring
MUNDO = 110.0


def escena(world: World) -> None:
    rng = np.random.default_rng(3)
    pos = rng.uniform(-MUNDO, MUNDO, (AGENTES, 3)).astype(np.float32)
    pos[:, 1] = 0.0
    world.spawn_batch(
        AGENTES,
        g.Pos(xyz=pos),
        g.Agente(
            accion=np.zeros(AGENTES, dtype=np.uint8),
            fatiga=rng.random(AGENTES, dtype=np.float32) * 0.3,
            carga=np.zeros(AGENTES, dtype=np.float32),
            objetivo=np.full(AGENTES, g.SIN_OBJETIVO, dtype=np.uint32),
            cerca=np.ones(AGENTES, dtype=np.float32),
        ),
        g.Material(slot=np.zeros(AGENTES, dtype=np.uint32)),
    )
    rpos = rng.uniform(-MUNDO, MUNDO, (RECURSOS, 3)).astype(np.float32)
    rpos[:, 1] = 0.0
    world.spawn_batch(
        RECURSOS,
        g.Pos(xyz=rpos),
        g.Recurso(
            cantidad=np.full(RECURSOS, 12.0, dtype=np.float32),
            plazas=np.full(RECURSOS, PLAZAS_POR_MONTON, dtype=np.uint8),
        ),
    )
    world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))


def _colonia(world: World) -> tuple[float, int]:
    """Lee el singleton. Fuera del frame: es para las métricas."""
    for (col,) in world.query(g.Colonia):
        return float(col.almacenado[0]), int(col.recolecciones[0])
    return 0.0, 0


def _en_el_mundo(world: World) -> float:
    total = 0.0
    for (rec,) in world.query(g.Recurso):
        total += float(rec.cantidad.sum())
    return total


def _con_destino(world: World) -> float:
    """Fracción de agentes **que quieren destino** y lo tienen.

    Los que descansan no quieren ninguno, así que contarlos como fallo mediría
    otra cosa. Lo que sí se cuenta aparte es el fallback: los que pidieron y no
    encontraron candidato.
    """
    con, quieren = 0, 0
    for (ag,) in world.query(g.Agente):
        activo = ag.accion != g.DESCANSAR
        quieren += int(np.count_nonzero(activo))
        tiene = (ag.objetivo != g.SIN_OBJETIVO) | (ag.accion == g.DEPOSITAR)
        con += int(np.count_nonzero(tiene & activo))
    return con / max(quieren, 1)


def _activos(world: World) -> int:
    """El denominador de `fraccion_con_destino`. Publicarlo importa: con un solo
    agente activo, la fracción vale 1,000 y el criterio pasa."""
    return sum(int(np.count_nonzero(ag.accion != g.DESCANSAR)) for (ag,) in world.query(g.Agente))


def _cargando(world: World) -> float:
    llevado = 0.0
    for (ag,) in world.query(g.Agente):
        llevado += float(ag.carga.sum())
    return llevado


def main() -> dict:
    configure_logging()
    if not HEADLESS:
        from engine.platform import WindowConfig

    engine = Engine(
        EngineConfig(
            app_name=f"colonia-{AGENTES}",
            mode=RunMode.DEV if DEV else RunMode.PERF,
            gc_policy=GcPolicy.ENGINE,
        ),
        window_config=None
        if HEADLESS
        else WindowConfig(title=f"Colonia — {AGENTES:,} agentes", width=1280, height=720),
        headless=HEADLESS,
    )
    for sistema in (
        g.necesidades,
        g.decidir,
        g.asignar_objetivos,
        g.mover,
        g.recolectar,
        g.colorear,
    ):
        engine.add_system(sistema)

    feature = None
    if not HEADLESS:
        from engine.render import InstancedMeshFeature, MaterialTable, cube_mesh

        materiales = MaterialTable(engine.gfx)
        for color in ((90, 160, 230), (110, 210, 120), (235, 180, 70), (170, 120, 220)):
            materiales.add(_material_liso(color))
        feature = InstancedMeshFeature(
            engine.gfx,
            cube_mesh(),
            g.Pos,
            material_component=g.Material,
            materials=materiales,
        )
        engine.add_feature(feature)

    # La cota de candidatos se declara con la escena, no se hereda.
    g.configurar_grid(RECURSOS, MUNDO)
    engine.start(scene=escena)
    inicial = _en_el_mundo(engine.world)

    sim, total, extract, render = [], [], [], []
    picos = []
    conservacion_rota = 0
    # El criterio 2 se mide SOBRE LA CORRIDA, no al final. `_ultimo` solo guarda
    # la última marca por fila, así que una hambruna transitoria se borra en
    # cuanto el troceado se recupera: medido, una corrida sana y otra con 570 de
    # 630 frames congelados publicaban los MISMOS números.
    peor_latencia = 0
    peor_sin_decidir = 0
    peor_destino = 1.0
    try:
        for i in range(FRAMES + WARMUP):
            if engine.window is not None and engine.window.should_close:
                break
            if feature is not None:
                _camara(engine, feature, i * DT)
            stats = engine.step(DT, tick=True)
            if i < WARMUP:
                continue
            sim.append(stats.sim_ms)
            extract.append(stats.extract_ms)
            render.append(stats.render_cpu_ms)
            total.append(stats.python_total_ms)
            picos.append(stats.python_total_ms)
            almacenado, _ = _colonia(engine.world)
            total_ahora = _en_el_mundo(engine.world) + almacenado + _cargando(engine.world)
            if abs(total_ahora - inicial) > 0.5:
                conservacion_rota += 1
            frame_actual = engine.app.clock.frame_index
            peor_latencia = max(peor_latencia, g.turnos().max_latency(frame_actual, AGENTES))
            peor_sin_decidir = max(peor_sin_decidir, g.turnos().never_decided(AGENTES))
            peor_destino = min(peor_destino, _con_destino(engine.world))

        almacenado, recolecciones = _colonia(engine.world)
        turnos = g.turnos()
        n_ag = AGENTES
        frame_final = engine.app.clock.frame_index
        resultado = {
            "demo": "colonia",
            "modo": "headless" if HEADLESS else "gpu",
            "agentes": AGENTES,
            "recursos": RECURSOS,
            "plazas_por_monton": PLAZAS_POR_MONTON,
            "slices": g.SLICES,
            "acciones": len(g.ACCIONES),
            "consideraciones": len(g.POLITICA.considerations),
            "kernel": "gemm (n,M)x(M,K)",
            "grupos_de_malla": 1,
            "cell_size": round(g.grid().cell_size, 2),
            "celdas": g.grid().n_cells,
            "rings": g.RINGS,
            "arquetipos": engine.world.stats()["archetypes"],
            "frames": len(sim),
            "dt_fijo_ms": DT * 1e3,
            "adaptador": "headless" if HEADLESS else engine.gfx.adapter.name,
            # -- criterio 1
            "sim_p50_ms": round(statistics.median(sim), 4),
            "extract_p50_ms": round(statistics.median(extract), 4),
            "render_cpu_p50_ms": round(statistics.median(render), 4),
            "python_total_p50_ms": round(statistics.median(total), 4),
            "python_total_max_ms": round(max(picos), 4),
            "pico_sobre_mediana": round(max(picos) / max(statistics.median(total), 1e-9), 2),
            "dispersion_total": round(max(total) / max(min(total), 1e-9), 2),
            "partida_ecs_3ms": statistics.median(sim) <= 3.0,
            "partida_render_1_5ms": None
            if HEADLESS
            else (statistics.median(extract) + statistics.median(render)) <= 1.5,
            "python_total_6ms": statistics.median(total) <= 6.0,
            # -- criterio 2
            "latencia_max_decision": peor_latencia,
            "agentes_que_nunca_decidieron": peor_sin_decidir,
            "latencia_final": turnos.max_latency(frame_final, n_ag),
            "sin_decidir_final": turnos.never_decided(n_ag),
            "frame_index_final": frame_final,
            # -- criterio 3
            "recolecciones": recolecciones,
            "almacenado": round(almacenado, 1),
            "fraccion_con_destino": round(peor_destino, 3),
            "fraccion_con_destino_final": round(_con_destino(engine.world), 3),
            "agentes_activos_final": _activos(engine.world),
            "consultas_de_objetivo": g.fallback()[0],
            "sin_candidato": g.fallback()[1],
            "tasa_de_fallback": round(g.fallback()[1] / max(g.fallback()[0], 1), 4),
            "frames_con_conservacion_rota": conservacion_rota,
            "recursos_iniciales": round(inicial, 1),
            "estado_termico": "no controlado; portatil pasivo",
        }
    finally:
        engine.close()
    return resultado


def _material_liso(color):
    from engine.assets import COOKED_RGBA8, TextureAsset

    return TextureAsset(
        width=1,
        height=1,
        format=COOKED_RGBA8,
        levels=(np.array([*color, 255], dtype=np.uint8),),
    )


def _camara(engine, feature, t: float) -> None:
    from engine.render import look_at, perspective

    w, h = engine.window.framebuffer_size
    radio = MUNDO * 1.6
    ojo = np.array(
        [radio * math.cos(t * 0.15), radio * 0.55, radio * math.sin(t * 0.15)], dtype=np.float32
    )
    vista = look_at(ojo, np.zeros(3, dtype=np.float32), np.array([0, 1, 0], dtype=np.float32))
    proj = perspective(math.radians(55.0), max(w, 1) / max(h, 1), 1.0, radio * 4)
    feature.set_camera(vista @ proj)


if __name__ == "__main__":
    r = main()
    print(
        f"colonia · {r['agentes']:,} agentes · {r['modo']} · "
        f"sim {r['sim_p50_ms']} + extract {r['extract_p50_ms']} + "
        f"render {r['render_cpu_p50_ms']} = {r['python_total_p50_ms']} ms p50 "
        f"(max {r['python_total_max_ms']}, pico/p50 {r['pico_sobre_mediana']}×)"
    )
    print(
        f"  criterio 2: latencia max {r['latencia_max_decision']} frames (S={r['slices']}) · "
        f"nunca decidieron: {r['agentes_que_nunca_decidieron']} · "
        f"frame final {r['frame_index_final']}"
    )
    print(
        f"  criterio 3: {r['recolecciones']} recolecciones · {r['almacenado']} almacenado · "
        f"{r['fraccion_con_destino'] * 100:.1f} % con destino · "
        f"conservación rota en {r['frames_con_conservacion_rota']} frames"
    )
    print(json.dumps(r))
