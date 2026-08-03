"""Spike S12 — cuánto cuesta la IA, pareado contra su ausencia (criterio 5).

El instrumento lo nombró el panel de diseño y no es negociable: **dos
``Schedule`` sobre un único ``World``**, uno con el sistema de decisión y otro
sin él, alternando frame a frame con inversión intra-par, midiendo
``FramePhaseStats.sim_ms`` — **no** el reloj de pared de ``step()``, que incluye
GC e integración de assets.

Por qué así y no restando dos corridas: el mismo binario de este slice derivó
**+56 %** entre corridas de la misma sesión. Un cociente pareado intra-proceso es
inmune a eso; una resta entre procesos mide la máquina.

**Costura declarada:** los dos brazos tienen distinto número de etapas, así que
el delta incluye una frontera de etapa. Se publica el control nulo —dos brazos
idénticos— para saber cuánto de lo medido es el instrumento.

Constitución §4: mediana, dispersión y estado térmico. JSON en la última línea.
"""

import json
import statistics
import sys

import numpy as np
from games.colonia import gameplay as g

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.jobs import Schedule
from engine.runtime import Engine

AGENTES = int(sys.argv[1]) if len(sys.argv) > 1 else 5_000
RECURSOS = max(int(AGENTES * 0.4), 32)
RONDAS = 5
FRAMES = 120
DT = 1.0 / 60.0
MUNDO = 110.0

# `colorear` va en los DOS brazos porque es quien llama a `_turnos.advance()`.
# Sin él, el turno se queda clavado en 0: `decidir` re-decide siempre la misma
# rebanada `0::8` y **el 87,5 % de la colonia no decide nunca**, así que el
# cociente se medía sobre un mundo inerte y sobre las mismas 250 filas calientes
# en caché — sesgado hacia abajo justo en la dirección de la conclusión.
CON_IA = (g.necesidades, g.decidir, g.asignar_objetivos, g.mover, g.recolectar, g.colorear)
SIN_IA = (g.necesidades, g.asignar_objetivos, g.mover, g.recolectar, g.colorear)


def escena(world) -> None:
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
    )
    rpos = rng.uniform(-MUNDO, MUNDO, (RECURSOS, 3)).astype(np.float32)
    rpos[:, 1] = 0.0
    world.spawn_batch(
        RECURSOS,
        g.Pos(xyz=rpos),
        g.Recurso(
            cantidad=np.full(RECURSOS, 12.0, dtype=np.float32),
            plazas=np.full(RECURSOS, 4, dtype=np.uint8),
        ),
    )
    world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))


def _schedule(world, sistemas) -> Schedule:
    """Un schedule construido sobre el MISMO mundo. Reasignar
    ``engine.schedule`` es API pública: es lo que hace el propio motor al
    recargar gameplay."""
    s = Schedule()
    for fn in sistemas:
        s.add(fn)
    s.build(world)
    return s


def main() -> dict:
    g.configurar_grid(RECURSOS, MUNDO)
    engine = Engine(
        EngineConfig(app_name="s12", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        headless=True,
    )
    for fn in CON_IA:
        engine.add_system(fn)
    engine.start(scene=escena)

    con = _schedule(engine.world, CON_IA)
    sin = _schedule(engine.world, SIN_IA)

    def un_frame(schedule) -> float:
        engine.schedule = schedule
        engine.context.schedule = schedule
        return engine.step(DT, tick=True).sim_ms

    def pareado(a, b, frames: int) -> tuple[list[float], list[float]]:
        """Alterna **frame a frame**, invirtiendo el orden intra-par.

        Por bloques no vale, y no por purismo: este slice tiene estado, así que
        dos bloques consecutivos no ven el mismo mundo. Medido por bloques de
        120 frames, el **control nulo** —dos brazos idénticos— salió 0,86 con
        rango 0,63–1,37, o sea más ruido que el efecto que se quería medir.
        """
        ma, mb = [], []
        for i in range(frames):
            if i % 2 == 0:
                ma.append(un_frame(a))
                mb.append(un_frame(b))
            else:
                mb.append(un_frame(b))
                ma.append(un_frame(a))
        return ma, mb

    # Calentamiento: el primer frame de cada schedule paga sus queries.
    pareado(con, sin, 20)

    cocientes, nulos = [], []
    con_ms, sin_ms = [], []
    try:
        for _ in range(RONDAS):
            ma, mb = pareado(con, sin, FRAMES)
            con_ms.append(statistics.median(ma))
            sin_ms.append(statistics.median(mb))
            cocientes.append(statistics.median(ma) / statistics.median(mb))
            na, nb = pareado(con, con, FRAMES)
            nulos.append(statistics.median(na) / statistics.median(nb))
    finally:
        engine.close()
    return {
        "spike": "S12",
        "agentes": AGENTES,
        "slices": g.SLICES,
        "acciones": len(g.ACCIONES),
        "consideraciones": len(g.POLITICA.considerations),
        "frames_por_brazo": FRAMES,
        "rondas": RONDAS,
        "con_ia_p50_ms": round(statistics.median(con_ms), 4),
        "sin_ia_p50_ms": round(statistics.median(sin_ms), 4),
        "cociente_p50": round(statistics.median(cocientes), 4),
        "cociente_min": round(min(cocientes), 4),
        "cociente_max": round(max(cocientes), 4),
        "control_nulo_p50": round(statistics.median(nulos), 4),
        "control_nulo_min": round(min(nulos), 4),
        "control_nulo_max": round(max(nulos), 4),
        "coste_ia_ms": round(statistics.median(con_ms) - statistics.median(sin_ms), 4),
        "coste_ia_ns_por_agente": round(
            (statistics.median(con_ms) - statistics.median(sin_ms)) * 1e6 / AGENTES, 1
        ),
        "costura": "los dos brazos tienen distinto numero de etapas: el delta "
        "incluye una frontera de etapa",
        # Sin esto no se sabe si el mundo estaba vivo mientras se medía.
        "agentes_que_nunca_decidieron": g.turnos().never_decided(AGENTES),
        "turno_final": g.turnos().turn,
        "estado_termico": "no controlado; portatil pasivo",
    }


if __name__ == "__main__":
    r = main()
    print(
        f"S12 · {r['agentes']:,} agentes · con IA {r['con_ia_p50_ms']} ms · "
        f"sin IA {r['sin_ia_p50_ms']} ms"
    )
    print(
        f"  cociente con/sin = {r['cociente_p50']} [{r['cociente_min']}..{r['cociente_max']}] · "
        f"control nulo {r['control_nulo_p50']} "
        f"[{r['control_nulo_min']}..{r['control_nulo_max']}]"
    )
    print(
        f"  → la IA cuesta {r['coste_ia_ms']} ms, {r['coste_ia_ns_por_agente']} ns/agente "
        f"(decidiendo 1/{r['slices']} por frame)"
    )
    print(json.dumps(r))
