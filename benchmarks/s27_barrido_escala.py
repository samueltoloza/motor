"""S27 — barrido de escala y techo (subsistema 32, medición M1 de la Fase 11).

**No es un criterio, y el panel tenía razón al señalarlo: no puede fallar.** Va
como medición publicada, que es lo que es. Lo que hace es barrer la escala hasta
que el frame deja de caber y publicar la máxima que cumple, con dispersión.

La Constitución §4 declara un techo de diseño de **~5.000 entidades activas**
para lógica por-entidad en Python puro. Si este barrido lo supera, la enmienda
se propone **con el número delante**, no con una impresión.

## Qué se barre, y por qué headless

El slice de la colonia, `--headless`, que es donde la Constitución §4 manda
medir CPU: con la iGPU dibujando, la contención de bus multiplica la simulación
por ~4 y se mide la plataforma en vez del motor.

El presupuesto es el frame de 60 Hz —16,67 ms— sobre la **mediana**, nunca sobre
el p99: en esta máquina 0 de 77 corridas cumplen un p99 absoluto a ninguna
escala, incluida carga nula sin motor. El p99 se publica como dispersión.

## Y las dos partidas que la Fase 11 arregló, medidas aparte

El barrido mide el slice, que no usa raycast ni animación. Esas dos rutas se
midieron por separado en esta misma fase y son las que decidían el techo real de
un juego que sí las use:

| ruta | antes | ahora | |
|---|---|---|---|
| raycast, 1.000 rayos | 79,30 ms | ver `s23_raycast` | a C |
| animación, 100 personajes de 30 huesos | 14,48 ms | 1,24 ms | 11,6× (vectorizado) |

Se citan aquí porque un techo publicado sobre un slice que no las ejercita
diría muy poco de un juego que sí; el número de arriba es el del slice, y estos
dos son los de las rutas que el slice no toca.

**El «0,694 ms / 114,2×» que había en esta celda se ha retirado (R-c).** No lo
producía ningún banco del repositorio: salía de un script suelto, de una sola
corrida y sin banda, y el script se borró. El número no era falso —cae en la
dispersión de tres corridas ociosas— pero un número sin su configuración no es
citable. `benchmarks/s23_raycast.py` lo mide ahora con su dispersión, y ahí es
donde hay que ir a buscarlo en vez de copiarlo a una tabla de otro banco.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s27_barrido_escala [escalas...]`
"""

import json
import statistics
import sys

import numpy as np
from games.colonia import gameplay as g

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.ecs import World
from engine.runtime import Engine

MUNDO = 110.0
DT = 1.0 / 60.0
FRAMES = 200
CALENTAMIENTO = 30
#: PAR, por la Constitución §4.
RONDAS = 2

#: El presupuesto, sobre la MEDIANA. 60 Hz.
PRESUPUESTO_MS = 1000.0 / 60.0

#: Lo que la Constitución §4 declara hoy como techo de diseño.
TECHO_DECLARADO = 5_000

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


def _corrida(n: int) -> dict:
    recursos = max(int(n * 0.4), 1)
    g.configurar_grid(recursos, MUNDO)
    g.configurar_fisica(n, MUNDO)
    engine = Engine(
        EngineConfig(app_name="s27", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        headless=True,
    )
    for sistema in SISTEMAS:
        engine.add_system(sistema)
    engine.start(scene=lambda w: _escena(w, n, recursos))
    try:
        for _ in range(CALENTAMIENTO):
            engine.step(DT, tick=True)
        muestras = []
        for _ in range(FRAMES):
            engine.step(DT, tick=True)
            muestras.append(engine.last_frame.python_total_ms)
    finally:
        engine.close()
    muestras.sort()
    return {
        "p50_ms": round(statistics.median(muestras), 4),
        "p99_ms": round(muestras[int(0.99 * len(muestras)) - 1], 4),
        "max_ms": round(muestras[-1], 4),
    }


def _escala(n: int) -> dict:
    if n > g.CAPACITY:
        # La capacidad del JUEGO, no el techo del motor. Confundirlos publicaría
        # «el motor no pasa de 32.768» cuando lo que hay es una constante de la
        # colonia; el barrido lo dice y sigue.
        return {
            "agentes": n,
            "p50_ms": None,
            "cabe_en_60hz": False,
            "motivo": (
                f"{n} supera la capacidad declarada del juego "
                f"({g.CAPACITY}); es un limite de games.colonia, no del motor"
            ),
        }
    corridas = [_corrida(n) for _ in range(RONDAS)]
    p50s = [c["p50_ms"] for c in corridas]
    p50 = statistics.median(p50s)
    return {
        "agentes": n,
        "p50_ms": round(p50, 4),
        "dispersion_p50_min_max": [round(min(p50s), 4), round(max(p50s), 4)],
        "p99_ms": round(statistics.median([c["p99_ms"] for c in corridas]), 4),
        "cabe_en_60hz": bool(p50 <= PRESUPUESTO_MS),
        "fraccion_del_presupuesto": round(p50 / PRESUPUESTO_MS, 3),
        "rondas": RONDAS,
    }


def main() -> int:
    escalas = [int(x) for x in sys.argv[1:]] or [2_000, 5_000, 10_000, 20_000, 32_000]
    filas = [_escala(n) for n in escalas]
    caben = [f["agentes"] for f in filas if f["cabe_en_60hz"]]
    techo = max(caben) if caben else None
    # ¿Se encontró el techo, o se acabó otra cosa antes? Distinguirlo es la
    # mitad del valor de un barrido: «32.000 caben» y «32.000 es el máximo» son
    # afirmaciones distintas, y publicar la segunda cuando solo se midió la
    # primera es exactamente el tipo de número que este proyecto no publica.
    mayor = max(f["agentes"] for f in filas)
    fallaron_por_presupuesto = [
        f["agentes"] for f in filas if f["p50_ms"] is not None and not f["cabe_en_60hz"]
    ]
    encontrado = bool(fallaron_por_presupuesto)
    holgura = next((f["fraccion_del_presupuesto"] for f in filas if f["agentes"] == techo), 0.0)
    salida = {
        "estado_termico": "no controlado; portatil pasivo",
        "headless": True,
        "presupuesto_ms": round(PRESUPUESTO_MS, 4),
        "estadistico": (
            "MEDIANA, nunca p99: en esta maquina 0 de 77 corridas cumplen un p99 "
            "absoluto a ninguna escala, incluida carga nula sin motor "
            "(Constitucion §4.1). El p99 se publica como dispersion."
        ),
        "techo_declarado_constitucion": TECHO_DECLARADO,
        "maxima_escala_que_cabe": techo,
        "techo_encontrado": encontrado,
        "por_que": (
            "el frame dejo de caber"
            if encontrado
            else f"NO se encontro: el barrido llego a {mayor} —la capacidad del "
            f"juego— con el frame al "
            f"{holgura:.0%} "
            "del presupuesto. Lo que se agoto fue la escena, no el motor."
        ),
        "barrido": filas,
        "veredicto": (
            "NO ES UN CRITERIO: no puede fallar. Es la medicion M1, publicada "
            "para que el techo de la Constitucion §4 se pueda revisar con un "
            "numero delante en vez de con una impresion."
        ),
    }
    if techo is not None and techo > TECHO_DECLARADO:
        salida["enmienda_propuesta"] = (
            f"La Constitucion §4 declara ~{TECHO_DECLARADO} entidades activas "
            f"como techo de diseno de la logica por-entidad en Python puro. "
            f"Medido headless sobre el slice: {techo} caben con holgura, y el "
            f"techo NO se alcanzo. El numero de la Constitucion es de la Fase "
            f"6b, cuando `asignar_objetivos` era el 56 % del frame y todo era "
            f"Python; los subsistemas 17 y 20 lo bajaron a C. La enmienda se "
            f"propone con lo MEDIDO —>= {techo}— y no con la extrapolacion."
        )
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
