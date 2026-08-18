"""Subsistema U1 de la Fase 16 — el lazo de red de la colonia. Aquí vive **P1**.

    .venv/Scripts/python.exe benchmarks/s16_lazo_colonia.py [ticks] [agentes]

## Qué se mide, y por qué no lo que el diseño v1 pedía

El v1 proponía como testigo «los contadores de `encode` ≥ 1 por cliente y tick».
El panel lo midió en **seis brazos deterministas** y **no separa**: 15.000/15.000
encodes y `engine.net` en `sys.modules` = True en todos, **incluido el que manda
0 B al cable con 3.500 de 3.500 entidades divergentes**.

Lo que separa son dos cosas, y son las que este banco publica:

- **Bytes al cable**, con el cociente contra la foto completa.
- **Divergencias cliente-servidor**, que tienen que ser **0**.

Y se publican **al lado los testigos que NO separan**, igual que el banco de N4
tuvo que dejar `last_seen` a la vista en la Fase 15 para que se viera que no
valía.

## Los tres brazos

| brazo | qué es |
|---|---|
| `marcado` | el 56 cableado, marca ancha por columna — lo que la colonia puede decir |
| `columnas` | el diff comparando columnas, sin `modified` — el camino de la Fase 14 |
| `foto` | `force_baseline`: no emparejar nada. **El tercer camino** que el v1 no contemplaba |

El tercero está aquí porque el panel midió que en el régimen de la colonia el
delta cuesta **6,7681×** [6,0571..7,1670] más que la foto con los mismos bytes.
Un rediseño del emparejamiento que no supere a «no emparejar» no vale nada, así
que este banco lo tiene delante desde el principio.
"""

import pathlib
import statistics
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ))

from games.colonia import gameplay as g  # noqa: E402
from games.colonia.red import CLIENTES, LazoDeRed  # noqa: E402

from engine.ecs import World  # noqa: E402
from engine.jobs import Schedule  # noqa: E402

#: Población normativa (diseño §3). Se puede bajar por argumento para iterar,
#: y el banco **dice cuál usó** en cada línea que imprime.
AGENTES = 20_000
TICKS = 60

#: Lo que este banco compara (N1 de la Fase 15). Ninguna puerta es de tiempo:
#: son bytes y cuentas, que es lo que un criterio de correctitud tiene que ser.
PUERTAS = {
    "P1/divergencias": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "P1/bytes": {
        "magnitud": "bytes",
        "denominador": "la foto completa del mismo tick",
        "umbral": 1.0,  # literal: ver `benchmarks/m56_diff.PUERTAS`
        "constante": "UMBRAL_BYTES",
    },
}

#: El delta no puede costar MÁS bytes que la foto. No es exigente: es la
#: propiedad mínima que justifica que exista el subsistema 48.
UMBRAL_BYTES = 1.0


#: Extensión del mundo de la colonia, la misma que su arnés.
MUNDO = 110.0


def _mundo(agentes: int) -> tuple[World, object]:
    """La misma escena que `games/colonia/__main__.py`, montada sin `Engine`.

    Se replica en vez de importarse porque `escena()` de allí lee `AGENTES` de
    `sys.argv` al importarse el módulo, y un banco que dependiera del `argv` de
    quien lo llama no sería reproducible.
    """
    rng = np.random.default_rng(3)
    world = World()
    pos = rng.uniform(-MUNDO, MUNDO, (agentes, 3)).astype(np.float32)
    pos[:, 1] = 0.0
    world.spawn_batch(
        agentes,
        g.Pos(xyz=pos),
        g.Agente(
            accion=np.zeros(agentes, dtype=np.uint8),
            fatiga=rng.random(agentes, dtype=np.float32) * 0.3,
            carga=np.zeros(agentes, dtype=np.float32),
            objetivo=np.full(agentes, g.SIN_OBJETIVO, dtype=np.uint32),
            cerca=np.ones(agentes, dtype=np.float32),
        ),
        g.Material(slot=np.zeros(agentes, dtype=np.uint32)),
    )
    recursos = max(int(agentes * 0.4), 32)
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

    # Las dos configuraciones que el arnés hace y que `colisionar` y
    # `asignar_objetivos` exigen. `colisionar` **lanza** si falta la suya, a
    # propósito: sin ella el slice correría sin colisiones en silencio.
    g.configurar_grid(recursos, MUNDO)
    g.configurar_fisica(agentes, MUNDO)

    sched = Schedule()
    # El mismo orden que el arnés, y `colisionar` DESPUÉS de `mover`: al revés,
    # la corrección se pisa el mismo frame.
    for sistema in (
        g.necesidades,
        g.decidir,
        g.asignar_objetivos,
        g.mover,
        g.colisionar,
        g.recolectar,
        g.colorear,
    ):
        sched.add(sistema)
    sched.build(world)
    return world, sched


def _corrida(agentes: int, ticks: int, *, marcar: bool, foto: bool, verificadores: int = 1):
    world, sched = _mundo(agentes)
    lazo = LazoDeRed(
        world,
        clientes=CLIENTES,
        verificadores=verificadores,
        marcar=marcar,
        force_baseline=foto,
    )
    # Dos ticks de rodaje: el primero es foto completa por definición —nadie
    # tiene base— y medirlo dentro falsearía el cociente de bytes a favor del
    # brazo que menos deltas manda.
    for frame in range(2):
        sched.run(world, 1.0 / 20.0, frame)
        lazo.marcar_todo(frame)
        lazo.tick(frame)

    bytes_totales = 0
    encodes = 0
    ms = []
    for frame in range(2, ticks):
        sched.run(world, 1.0 / 20.0, frame)
        lazo.marcar_todo(frame)
        t0 = time.perf_counter()
        report = lazo.tick(frame)
        ms.append((time.perf_counter() - t0) * 1000.0)
        bytes_totales += report.bytes_sent
        encodes += report.clients

    divergentes, peor, comparadas, por_columna = lazo.divergencia(0)
    # **La suma de los contadores del codificador**, que es lo que dice si el
    # delta esta haciendo algo. Sin `fallbacks` publicado, un lazo donde el
    # delta no ahorra un byte se lee igual que uno donde ahorra la mitad.
    stats = lazo.stats_de_codificadores()
    return {
        "bytes": bytes_totales,
        "encodes": encodes,
        "ms": statistics.median(ms),
        "ms_rango": (min(ms), max(ms)),
        "divergentes": divergentes,
        "peor_m": peor,
        "comparadas": comparadas,
        "por_columna": por_columna,
        "aplicados": lazo.verificadores[0].stats.applied,
        "fotos": lazo.verificadores[0].stats.baselines,
        "inservibles": lazo.verificadores[0].stats.unusable,
        "espejos_aplicados": sum(e.aplicados for e in lazo.espejos),
        "sesiones": len(lazo.server.sessions),
        "en_sys_modules": "engine.net" in sys.modules,
        "vistas": lazo.pares_vistos,
        "fotos_srv": sum(s.baselines for s in stats),
        "deltas_srv": sum(s.deltas for s in stats),
        "fallbacks": sum(s.fallbacks for s in stats),
        "ratio": (sum(s.bytes_sent for s in stats) / max(sum(s.bytes_full for s in stats), 1)),
    }


def main(ticks: int = TICKS, agentes: int = AGENTES) -> int:
    marcado = _corrida(agentes, ticks, marcar=True, foto=False)
    columnas = _corrida(agentes, ticks, marcar=False, foto=False)
    foto = _corrida(agentes, ticks, marcar=False, foto=True)

    razon = marcado["bytes"] / max(foto["bytes"], 1)
    print(
        f"\nU1/P1 - el lazo de red de la colonia, {agentes:,} agentes · "
        f"{CLIENTES} clientes · {ticks} ticks\n"
        f"  estado termico: no controlado, portatil pasivo\n"
        f"  vistas por tick: {marcado['vistas']:,} pares cliente-entidad\n"
        f"  verificadores: 1 (cliente real, con mundo replicado) · "
        f"espejos: {CLIENTES - 1}\n"
        f"\n  LO QUE SEPARA:\n"
        f"    divergencias cliente-servidor: {marcado['divergentes']} de {marcado['comparadas']} "
        f"(peor error {marcado['peor_m'] * 100:.4f} cm; el cable da 1 cm)\n"
        f"    bytes al cable: marcado {marcado['bytes']:,} · "
        f"columnas {columnas['bytes']:,} · foto {foto['bytes']:,}\n"
        f"    marcado/foto: {razon:.4f}x   (umbral {UMBRAL_BYTES})\n"
        f"\n  LO QUE NO SEPARA, y por eso se publica:\n"
        f"    llamadas a encode: marcado {marcado['encodes']:,} · "
        f"columnas {columnas['encodes']:,} · foto {foto['encodes']:,}\n"
        f"    engine.net en sys.modules: {marcado['en_sys_modules']} en los tres\n"
        f"\n  QUE HACE EL DELTA (fotos · deltas · fallbacks · ratio de bytes):\n"
        f"    marcado:  {marcado['fotos_srv']:,} · {marcado['deltas_srv']:,} · "
        f"{marcado['fallbacks']:,} · {marcado['ratio']:.4f}\n"
        f"    columnas: {columnas['fotos_srv']:,} · {columnas['deltas_srv']:,} · "
        f"{columnas['fallbacks']:,} · {columnas['ratio']:.4f}\n"
        f"    foto:     {foto['fotos_srv']:,} · {foto['deltas_srv']:,} · "
        f"{foto['fallbacks']:,} · {foto['ratio']:.4f}\n"
        f"\n  el cliente real: aplicados {marcado['aplicados']} · "
        f"fotos completas {marcado['fotos']} · inservibles {marcado['inservibles']}\n"
        f"  los espejos aplicaron {marcado['espejos_aplicados']:,} mensajes\n"
        f"  coste del tick de red: marcado {marcado['ms']:.4f} ms "
        f"[{marcado['ms_rango'][0]:.4f}..{marcado['ms_rango'][1]:.4f}] · "
        f"columnas {columnas['ms']:.4f} · foto {foto['ms']:.4f}"
    )

    if marcado["comparadas"] == 0:
        # El control sin el que P1 pasa comparando cero entidades. Y no es
        # teórico: la primera corrida de este banco puso la rejilla en [0, 240]
        # cuando la colonia vive en ±110, y el verificador aplicó cinco «fotos
        # completas» de un conjunto vacío.
        print("\n  P1: NO SUPERADO — el verificador no vio ni una entidad")
        return 1
    if marcado["divergentes"] or marcado["aplicados"] == 0:
        print("\n  P1: NO SUPERADO")
        return 1
    if razon > UMBRAL_BYTES:
        print(f"\n  P1: NO SUPERADO — el delta cuesta {razon:.4f}x la foto.")
        return 1

    print("\n  P1: SUPERADO — el lazo existe, entrega y no diverge.")
    # **Y a continuación el hallazgo, que P1 no puede expresar y no debe tapar.**
    # Un criterio de correctitud verde no dice nada de si el mecanismo sirve, y
    # dejarlo así sería exactamente lo que la Fase 15 hizo con N2b.
    if marcado["deltas_srv"] == 0 and marcado["fallbacks"] > 0:
        sobrecoste = marcado["ms"] / max(foto["ms"], 1e-9)
        print(
            f"\n  HALLAZGO DE U1, y es el numero que esta fase vino a buscar:\n"
            f"  **el delta no produce ni un delta en esta colonia.**\n"
            f"    {marcado['fallbacks']:,} de {marcado['fotos_srv']:,} encodes calculan el\n"
            f"    diff y lo TIRAN porque sale mas caro que la foto. Ratio 1,0000.\n"
            f"    Y cuesta: el tick de red va a {sobrecoste:.4f}x el de la foto\n"
            f"    ({marcado['ms']:.2f} contra {foto['ms']:.2f} ms) para no ahorrar un byte.\n"
            f"  La causa NO es el codificador: es que esta colonia cambia casi todo\n"
            f"  su estado replicado cada tick (100 % por union, 98,84 % solo\n"
            f"  posicion) y con marca ANCHA el 56 no puede distinguir nada. La\n"
            f"  marca estrecha cuesta 40,3x mas justo donde serviria.\n"
            f"  Consecuencia para U2: el emparejamiento que U2 quiere abaratar\n"
            f"  **no tiene por que existir en este juego**. El tercer camino\n"
            f"  --force_baseline-- es el mas rapido de los tres, medido aqui."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(
        main(
            int(sys.argv[1]) if len(sys.argv) > 1 else TICKS,
            int(sys.argv[2]) if len(sys.argv) > 2 else AGENTES,
        )
    )
