"""Cuarto subcriterio de C5, ejecutado contra el slice REAL.

El criterio dice: *el comportamiento tras cargar no puede divergir del que tenía
antes de guardar en ≥100 frames*. `tests/test_serial.py` ya lo comprueba, pero
con una regla de simulación **sin estado de módulo**, y por eso allí siempre
converge: no hay nada que perder.

El panel de la Fase 10 escribió este subcriterio por otra cosa. La enmienda E5
lo dice con números: `SliceScheduler._ultimo` son **262.144 B fuera del `World`**,
y `_destinos`, `_elegidos`, `ALMACEN` y los contadores de `games/colonia/gameplay.py`
son de módulo y sobreviven al mundo. El panel reprodujo dos cargas con estado ECS
**idéntico**, mismo checksum (`4037c03a13511509`) y comportamiento divergente a
los 60 frames: **88 agentes de 400**.

Esto es ese experimento, con el motor de hoy. Tres brazos:

- **vivo** — se simula sin guardar ni cargar. Es la referencia.
- **cargado** — se guarda y se carga con `Engine.save_game()` / `load_game()`,
  que desde la enmienda de C5(d) hacen viajar también el contador de frames. El
  scratch de módulo queda **tal como estaba**. Es el caso real de una partida
  cargada en el mismo proceso.
- **cargado sin restaurar el reloj** — `load()` de L2 a pelo, que es lo que
  hacía el motor antes. Se conserva para que la mejora siga siendo *medible* y
  no solo afirmable: 21 agentes contra 15.
- **cargado + scratch limpio** — igual, pero reiniciando el estado de módulo.
  Es el control: si este converge y el anterior no, la divergencia es del
  scratch y no del formato de guardado.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.c5_conductual`
"""

import json
import sys

import numpy as np
from games.colonia import gameplay as g

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.ecs import World
from engine.runtime import Engine
from engine.serial import checksum, load

AGENTES = 400
RECURSOS = 120
MUNDO = 110.0
DT = 1.0 / 60.0

#: ≥100, como pide el criterio. El panel midió la divergencia a los 60.
FRAMES_ANTES = 60
FRAMES_DESPUES = 120


def _escena(world: World) -> None:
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
            plazas=np.full(RECURSOS, 4, dtype=np.uint8),
        ),
    )
    world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))


# El MISMO orden que registra `games/colonia/__main__.py`. Registrar otro orden
# sería medir otra simulación: el subcriterio compara comportamiento, y el
# comportamiento incluye en qué orden corren los sistemas.
SISTEMAS = (g.necesidades, g.decidir, g.asignar_objetivos, g.mover, g.recolectar, g.colorear)


def _motor() -> Engine:
    """Headless: el subcriterio es de comportamiento, no de píxeles."""
    engine = Engine(
        EngineConfig(app_name="c5", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        headless=True,
    )
    for sistema in SISTEMAS:
        engine.add_system(sistema)
    return engine


def _limpiar_scratch() -> None:
    """Reinicia el estado de módulo, **preguntándoselo al módulo**.

    Antes esto era una enumeración a mano —`g._destinos[:] = 0.0`, y así cuatro
    líneas— y esa enumeración ERA el hallazgo de la Fase 10: no había forma de
    preguntarle a un módulo qué estado tiene, así que cada pieza nueva había que
    acordarse de añadirla aquí, lejos de donde se define.

    Desde el subsistema 31 el gameplay lo declara junto a su definición y este
    banco lo lee del registro. Sigue existiendo porque el brazo de CONTROL de
    C5(d) lo necesita —el que mide qué pasa al reiniciar el scratch, y que la
    Fase 10 midió en 216/400—, no porque haya que llamarlo en una partida real.
    """
    for pieza in g.SCRATCH.pieces.values():
        if pieza.kind == "array":
            pieza.array[...] = 0
        else:
            actual = getattr(pieza.owner, pieza.attr)
            setattr(pieza.owner, pieza.attr, type(actual)(0))


def _huella_conductual(world: World) -> dict:
    """Observables de COMPORTAMIENTO, no de estado.

    El checksum dice si los bytes son iguales; esto dice si la partida se está
    jugando igual. El panel midió la divergencia contando agentes, así que aquí
    va lo mismo: posiciones, acciones y el estado de la colonia.
    """
    pos, acciones, cargas = [], [], []
    for vistas in world.query(g.Pos, g.Agente):
        p, a = vistas
        pos.append(np.array(p.xyz, copy=True))
        acciones.append(np.array(a.accion, copy=True))
        cargas.append(np.array(a.carga, copy=True))
    almacenado = 0.0
    for (col,) in world.query(g.Colonia):
        almacenado = float(col.almacenado[0])
    return {
        "pos": np.concatenate(pos) if pos else np.zeros((0, 3), dtype=np.float32),
        "accion": np.concatenate(acciones) if acciones else np.zeros(0, dtype=np.uint8),
        "carga": np.concatenate(cargas) if cargas else np.zeros(0, dtype=np.float32),
        "almacenado": almacenado,
    }


def _divergencia(a: dict, b: dict) -> dict:
    n = min(len(a["pos"]), len(b["pos"]))
    d = np.linalg.norm(a["pos"][:n].astype(np.float64) - b["pos"][:n].astype(np.float64), axis=1)
    distintas = int(np.count_nonzero(a["accion"][:n] != b["accion"][:n]))
    movidos = int(np.count_nonzero(d > 1e-4))
    return {
        "agentes": n,
        "agentes_desplazados": movidos,
        "pct_desplazados": round(100.0 * movidos / max(n, 1), 4),
        "desplazamiento_max": round(float(d.max()) if n else 0.0, 6),
        "acciones_distintas": distintas,
        "almacenado_a": round(a["almacenado"], 6),
        "almacenado_b": round(b["almacenado"], 6),
    }


def _simular(engine: Engine, frames: int) -> None:
    for _ in range(frames):
        engine.step(DT, tick=True)


def correr(ruta: str = "c5-conductual.mw") -> dict:
    # --- fase común: se simula y se guarda ---------------------------------
    _limpiar_scratch()
    base = _motor()
    base.start(scene=_escena)
    _simular(base, FRAMES_ANTES)
    huella_guardado = checksum(base.world)
    base.save_game(ruta)

    # --- brazo VIVO: sigue el mismo mundo, sin pasar por el fichero --------
    _simular(base, FRAMES_DESPUES)
    vivo = _huella_conductual(base.world)
    checksum_vivo = checksum(base.world)
    base.close()

    # --- brazo CARGADO: el camino de hoy, `Engine.load_game()` -------------
    # Restaura el mundo Y el contador de frames. El brazo de abajo conserva el
    # camino de antes —`load()` a pelo— para que la mejora siga siendo medible
    # y no solo afirmable.
    cargado = _motor()
    cargado.start(scene=lambda w: None)
    cargado.load_game(ruta)
    assert checksum(cargado.world) == huella_guardado, "el estado ECS cargado ya difiere"
    _simular(cargado, FRAMES_DESPUES)
    sucio = _huella_conductual(cargado.world)
    checksum_sucio = checksum(cargado.world)
    cargado.close()

    # --- brazo SIN RELOJ: el camino de antes, para medir lo que costaba ----
    # `asignar_objetivos` reconstruye la rejilla cada N frames con
    # `ctx.frame % _RECONSTRUIR_CADA`, y `decidir` trocea por turnos y marca con
    # `int(ctx.frame)`. Ese contador vivía en el reloj del Engine y no viajaba:
    # un mundo cargado empezaba en el frame 0 y ejecutaba otra fase del troceado
    # aunque el estado ECS fuese idéntico. Este brazo es ese motor.
    reloj = _motor()
    reloj.start(scene=lambda w: None)
    load(reloj.world, ruta)  # L2 a pelo: no toca el reloj
    _simular(reloj, FRAMES_DESPUES)
    con_reloj = _huella_conductual(reloj.world)
    checksum_reloj = checksum(reloj.world)
    reloj.close()

    # --- brazo CONTROL: igual, pero con el scratch reiniciado --------------
    limpio_motor = _motor()
    limpio_motor.start(scene=lambda w: None)
    limpio_motor.load_game(ruta)
    _limpiar_scratch()
    _simular(limpio_motor, FRAMES_DESPUES)
    limpio = _huella_conductual(limpio_motor.world)
    checksum_limpio = checksum(limpio_motor.world)
    limpio_motor.close()

    return {
        "criterio": "C5 subcriterio (d) — comportamiento tras cargar",
        "escala": {"agentes": AGENTES, "recursos": RECURSOS},
        "frames": {"antes_de_guardar": FRAMES_ANTES, "despues": FRAMES_DESPUES},
        "checksum_al_guardar": huella_guardado,
        "estado_ecs_identico_al_cargar": True,
        "vivo_vs_cargado": {
            **_divergencia(vivo, sucio),
            "checksum_igual": checksum_vivo == checksum_sucio,
        },
        "vivo_vs_cargado_sin_restaurar_el_reloj": {
            **_divergencia(vivo, con_reloj),
            "checksum_igual": checksum_vivo == checksum_reloj,
        },
        "vivo_vs_cargado_con_scratch_limpio": {
            **_divergencia(vivo, limpio),
            "checksum_igual": checksum_vivo == checksum_limpio,
        },
    }


if __name__ == "__main__":
    salida = correr()
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    a = salida["vivo_vs_cargado"]
    b = salida["vivo_vs_cargado_con_scratch_limpio"]
    print(
        f"\nMotor de hoy (load_game):      {a['agentes_desplazados']} de {a['agentes']} agentes "
        f"divergen ({a['pct_desplazados']} %), checksum igual: {a['checksum_igual']}"
    )
    c = salida["vivo_vs_cargado_sin_restaurar_el_reloj"]
    print(
        f"Sin restaurar el reloj:        {c['agentes_desplazados']} de {c['agentes']} agentes "
        f"divergen ({c['pct_desplazados']} %), checksum igual: {c['checksum_igual']}"
    )
    print(
        f"Con el scratch reiniciado:     {b['agentes_desplazados']} de {b['agentes']} agentes "
        f"divergen ({b['pct_desplazados']} %), checksum igual: {b['checksum_igual']}"
    )
    sys.exit(0)
