"""S21 — de qué está hecho `asignar_objetivos` (subsistema 19 de la Fase 11).

El panel midió que el sistema cuesta **4,31 ms a 20.000 agentes** —el 65,5 % de
lo que no es física y el **56 % del presupuesto entero**— y dejó explícitamente
sin medir su reparto interno. Ese reparto es lo que decide qué se puede atacar:
sin él, elegir una partida es adivinar.

El criterio C8 exige dos cosas, y la segunda es la que hace honesto al
instrumento:

1. el reparto publicado;
2. **que la suma de las partidas cierre el total dentro del 5 %**, con el total
   medido **por fuera** del instrumento.

Lo segundo existe porque un reparto puede ser plausible y no sumar. La Fase 9 ya
publicó un número que el repositorio no reproducía, y la regla que salió de ahí
es que un desglose sin cierre no es una medición: es una opinión con decimales.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s21_asignar_objetivos [agentes]`
"""

import json
import statistics
import sys
import time

import numpy as np
from games.colonia import gameplay as g

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.ecs import World
from engine.runtime import Engine

MUNDO = 110.0
DT = 1.0 / 60.0
FRAMES = 200
CALENTAMIENTO = 30

#: El mismo orden que registra `games/colonia/__main__.py`. Otro orden es otra
#: simulación: el reparto depende de qué estado encuentra cada sistema.
SISTEMAS = (g.necesidades, g.decidir, g.asignar_objetivos, g.mover, g.recolectar, g.colorear)


def _escena(world: World, n: int, recursos: int) -> None:
    rng = np.random.default_rng(3)
    pos = rng.uniform(-MUNDO, MUNDO, (n, 3)).astype(np.float32)
    pos[:, 1] = 0.0
    world.spawn_batch(
        n,
        g.Pos(xyz=pos),
        g.Agente(
            accion=np.zeros(n, dtype=np.uint8),
            fatiga=rng.random(n, dtype=np.float32) * 0.3,
            carga=np.zeros(n, dtype=np.float32),
            objetivo=np.full(n, g.SIN_OBJETIVO, dtype=np.uint32),
            cerca=np.ones(n, dtype=np.float32),
        ),
        g.Material(slot=np.zeros(n, dtype=np.uint32)),
    )
    rpos = rng.uniform(-MUNDO, MUNDO, (recursos, 3)).astype(np.float32)
    rpos[:, 1] = 0.0
    world.spawn_batch(
        recursos,
        g.Pos(xyz=rpos),
        g.Recurso(
            cantidad=np.full(recursos, 12.0, dtype=np.float32),
            plazas=np.full(recursos, 4, dtype=np.uint8),
        ),
    )
    world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))


def _motor(n: int, recursos: int) -> Engine:
    g.configurar_grid(recursos, MUNDO)
    g.configurar_fisica(n, MUNDO)
    engine = Engine(
        EngineConfig(app_name="s21", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        headless=True,
    )
    for sistema in SISTEMAS:
        engine.add_system(sistema)
    engine.start(scene=lambda w: _escena(w, n, recursos))
    return engine


def medir(n: int, *, perfil: bool) -> dict:
    """Corre la colonia y devuelve el coste del sistema, con o sin instrumento.

    El **total por fuera** se cronometra alrededor de `asignar_objetivos`
    llamándolo desde el schedule; para aislarlo se usa `ScheduleStats`, que el
    ejecutor rellena cuando `world.debug` está puesto.
    """
    recursos = max(int(n * 0.4), 1)
    engine = _motor(n, recursos)
    engine.world.debug = True
    try:
        for _ in range(CALENTAMIENTO):
            engine.step(DT, tick=True)
        if perfil:
            g.perfil_activar(True)
        totales = []
        t0 = time.perf_counter()
        for _ in range(FRAMES):
            engine.step(DT, tick=True)
            por_sistema = engine.schedule.stats.ms_por_sistema
            for nombre, ms in por_sistema.items():
                if "asignar_objetivos" in nombre:
                    totales.append(ms)
        pared = (time.perf_counter() - t0) * 1000.0
        reparto = g.perfil_leer() if perfil else {}
    finally:
        g.perfil_activar(False)
        engine.close()
    return {
        "agentes": n,
        "recursos": recursos,
        "frames": FRAMES,
        "sistema_p50_ms": round(statistics.median(totales), 5) if totales else None,
        "sistema_total_ms": round(sum(totales), 4) if totales else None,
        "reparto_ms": {k: round(v * 1000.0, 4) for k, v in sorted(reparto.items())},
        "pared_ms": round(pared, 1),
    }


def main() -> int:
    escalas = [int(a) for a in sys.argv[1:]] or [5_000, 20_000]
    salida = {"escalas": [], "estado_termico": "no controlado; portatil pasivo"}
    for n in escalas:
        con = medir(n, perfil=True)
        sin = medir(n, perfil=False)
        suma = sum(con["reparto_ms"].values())
        total = con["sistema_total_ms"] or 0.0
        cierre = abs(suma - total) / max(total, 1e-9)
        # El sobrecoste del instrumento se publica en vez de suponerse: son las
        # seis comparaciones booleanas por frame cuando está apagado, más las
        # llamadas a `perf_counter` cuando está encendido.
        sobrecoste = (con["sistema_p50_ms"] or 0.0) - (sin["sistema_p50_ms"] or 0.0)
        salida["escalas"].append(
            {
                **con,
                "sistema_p50_sin_instrumento_ms": sin["sistema_p50_ms"],
                "sobrecoste_del_instrumento_ms": round(sobrecoste, 5),
                "reparto_pct": {
                    k: round(100.0 * v / max(suma, 1e-9), 1) for k, v in con["reparto_ms"].items()
                },
                "suma_de_partidas_ms": round(suma, 4),
                "cierre_contra_el_total": round(cierre, 4),
                "cierra_dentro_del_5pct": bool(cierre <= 0.05),
            }
        )
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
