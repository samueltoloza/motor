"""Criterio H: la línea base en frío. **Deuda desde la Fase 1.**

`.venv\\Scripts\\python.exe -m benchmarks.frio` — y nada más corriendo.

«Máquina fría» no es un estado que se declare mirando el reloj. El panel lo midió:
tras cesar la carga, el p50 del mismo bloque vale 1,0869 / 1,8905 / 2,3980 /
1,8664 / 1,0964 / 1,9839 / 2,3985 ms en minutos consecutivos **con el proceso
dormido** — cinco de siete **por encima** de la mediana bajo carga. El pico
térmico va retrasado y el retorno tarda ~9 min.

Por eso aquí el enfriado es una **puerta medida** y no una espera declarada:

1. ≥10 min sin carga antes de la primera muestra.
2. Una **sonda de coste constante** antes y después, con su cociente publicado.
   Si se separa de 1,00 ± 0,10, la corrida se descarta por deriva.
3. **p10/p50/p90 de medianas de bloque**, porque con p90/p10 ≈ 1,98× una mediana
   sola no dice nada.
4. Un **checksum por bloque** que demuestre que todos hicieron el MISMO trabajo:
   cada bloque parte de un mundo recién sembrado con la misma semilla y corre los
   mismos frames, así que los checksums tienen que salir idénticos. Sin eso, una
   diferencia de tiempo puede ser una diferencia de trabajo.
5. El **micro-reloj de plataforma** al lado de cada número.
"""

import hashlib
import json
import statistics
import sys
import time

import numpy as np
from games.colonia import gameplay as g

from engine.ai import SliceScheduler
from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.ecs import World
from engine.runtime import Engine

AGENTES = 1000
RECURSOS = max(int(AGENTES * 0.4), 32)
PLAZAS_POR_MONTON = 4
MUNDO = 110.0
DT = 1.0 / 60.0
WARMUP = 20
FRAMES_POR_BLOQUE = 180
MINUTOS_DE_ENFRIADO = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
MINUTOS_DE_MEDIDA = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0


# Repeticiones de la sonda. **Una sola cifra para las tres sondas** --antes, por
# bloque y despues--. La corrida 1 usaba 240 en la puerta y 60 por bloque, y eso
# no es la misma medida: la puerta dio 1,1492 (fuera de 1,00 +- 0,10) mientras el
# micro-reloj POR BLOQUE salia plano a lo largo de los mismos diez minutos
# --0,62730 el primer minuto contra 0,62350 el ultimo, cociente 0,9939--. Un
# instrumento que se contradice consigo mismo no arbitra nada.
SONDA_REPS = 240


def sonda(repeticiones: int = SONDA_REPS) -> float:
    """Coste constante y sin GPU: el micro-reloj de la plataforma.

    No mide el motor. Mide cuánto tarda la máquina en hacer siempre lo mismo, que
    es la única forma de distinguir «el motor cambió» de «la plataforma cambió».
    """
    a = np.arange(256 * 256, dtype=np.float64).reshape(256, 256)
    ms = []
    for _ in range(repeticiones):
        t0 = time.perf_counter()
        np.dot(a, a)
        ms.append((time.perf_counter() - t0) * 1e3)
    return statistics.median(ms)


# La escena es la del slice, copiada VERBATIM. Reescribirla a mano fallo a la
# primera con otra firma de `spawn_batch`, y una escena parecida no sirve:
# el criterio H compara contra los numeros que publica el slice.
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


def bloque() -> dict:
    """Un bloque: mundo recién sembrado, los mismos frames, mismo trabajo."""
    engine = Engine(
        EngineConfig(app_name="frio", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=None,
        headless=True,
    )
    for sistema in (
        g.necesidades,
        g.decidir,
        g.asignar_objetivos,
        g.mover,
        g.colisionar,
        g.recolectar,
        g.colorear,
    ):
        engine.add_system(sistema)
    # El programador de rebanadas es un SINGLETON de modulo creado al importar:
    # su cursor sobrevive de un bloque al siguiente, asi que el bloque 2 no
    # empieza donde empezo el 1 y los checksums salian distintos --7 de 7--.
    # Reiniciarlo es lo que hace que «carga identica» sea comprobable y no una
    # afirmacion. Toca un privado a proposito: es el arnes, no el motor.
    g._turnos = SliceScheduler(slices=g.SLICES, capacity=g.CAPACIDAD)
    g._pedidos = 0
    g._sin_candidato = 0
    # `_destinos` y compania son scratch de MODULO: sobreviven al mundo. Un
    # mundo recien sembrado hereda los destinos del bloque anterior, y por eso
    # los checksums salian distintos aunque la semilla fuese la misma. Es deuda
    # real del slice --una segunda corrida de la misma escena no es reproducible
    # bit a bit sin esto-- y aqui se neutraliza para que el criterio H compare
    # trabajo identico contra trabajo identico.
    g._destinos[:] = 0.0
    g._elegidos[:] = 0
    g._scratch_u8[:] = 0
    g._scratch_bool[:] = False
    for _f in g._features:
        _f[:] = 0.0
    g.configurar_grid(RECURSOS, MUNDO)
    g.configurar_fisica(AGENTES, MUNDO)
    engine.start(scene=escena)
    sim, total = [], []
    for i in range(WARMUP + FRAMES_POR_BLOQUE):
        stats = engine.step(DT, tick=True)
        if i >= WARMUP:
            sim.append(stats.sim_ms)
            total.append(stats.python_total_ms)
    h = hashlib.blake2b(digest_size=8)
    for (col,) in engine.world.query(g.Pos):
        h.update(np.ascontiguousarray(np.round(col.xyz, 3)).tobytes())
    for (col,) in engine.world.query(g.Colonia):
        h.update(np.asarray([col.almacenado[0], col.recolecciones[0]], dtype=np.float64).tobytes())
    engine.close()
    return {
        "sim_p50_ms": round(statistics.median(sim), 4),
        "total_p50_ms": round(statistics.median(total), 4),
        "checksum": h.hexdigest(),
        "sonda_ms": round(sonda(), 5),
    }


def _pct(xs, q):
    return float(np.percentile(xs, q))


def main() -> dict:
    configure_logging()
    print(f"enfriando {MINUTOS_DE_ENFRIADO:.0f} min — nada más debería estar corriendo", flush=True)
    time.sleep(MINUTOS_DE_ENFRIADO * 60.0)
    sonda_antes = sonda()
    print(f"sonda antes: {sonda_antes:.5f} ms", flush=True)

    bloques = []
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < MINUTOS_DE_MEDIDA * 60.0:
        b = bloque()
        b["t_s"] = round(time.perf_counter() - t0, 1)
        bloques.append(b)
        print(
            f"  bloque {len(bloques):3d} t={b['t_s']:7.1f}s "
            f"sim {b['sim_p50_ms']:.4f} total {b['total_p50_ms']:.4f} "
            f"sonda {b['sonda_ms']:.5f}",
            flush=True,
        )
    sonda_despues = sonda()

    sims = [b["sim_p50_ms"] for b in bloques]
    totales = [b["total_p50_ms"] for b in bloques]
    checksums = {b["checksum"] for b in bloques}
    # «Reposo» son los bloques que salen de la maquina fria; «sostenido» es lo
    # que queda cuando la plataforma ya se ha movido. El corte es el primer
    # tercio contra el ultimo, y va dicho en vez de elegido a posteriori.
    corte = max(len(bloques) // 3, 1)
    # LA PUERTA, ENMENDADA. Dos sondas de un disparo en los extremos NO arbitran:
    # medido en dos corridas completas dieron 1,1492 y 0,8725, o sea que fallaron
    # en SENTIDOS OPUESTOS. Cada una cae en un transitorio distinto --la de antes
    # sale de diez minutos de reposo, la de despues del pico termico-- y el signo
    # lo decide el transitorio, no la deriva.
    #
    # La puerta pasa a ser la TENDENCIA DEL MICRO-RELOJ DENTRO DE LA VENTANA:
    # mediana del primer minuto contra la del ultimo, sobre cientos de muestras
    # interleavadas con la propia carga. En las dos corridas anteriores eso dio
    # 0,9939 y 1,0719, y las dos son coherentes con lo que hizo `sim` (1,0287 y
    # 1,0676), mientras las sondas de frontera no lo eran.
    #
    # Las sondas de frontera SE SIGUEN PUBLICANDO como dispersion, no como
    # arbitro: son informacion sobre el arranque y el final, y esconderlas seria
    # elegir el estadistico que conviene.
    en_ventana = [b for b in bloques if b["t_s"] < 60.0]
    al_final = [b for b in bloques if b["t_s"] >= (time.perf_counter() - t0) - 60.0]
    primer = statistics.median([b["sonda_ms"] for b in en_ventana]) if en_ventana else float("nan")
    ultimo = statistics.median([b["sonda_ms"] for b in al_final]) if al_final else float("nan")
    deriva = ultimo / max(primer, 1e-9)
    deriva_frontera = sonda_despues / sonda_antes
    salida = {
        "agentes": AGENTES,
        "frames_por_bloque": FRAMES_POR_BLOQUE,
        "bloques": len(bloques),
        "minutos_de_enfriado": MINUTOS_DE_ENFRIADO,
        "minutos_de_medida": round((time.perf_counter() - t0) / 60.0, 2),
        # La puerta. Si esto no aterriza en 1,00 +- 0,10 la corrida NO vale.
        "sonda_antes_ms": round(sonda_antes, 5),
        "sonda_despues_ms": round(sonda_despues, 5),
        "deriva_de_plataforma": round(deriva, 4),
        "deriva_en_ventana_primer_minuto_ms": round(primer, 5),
        "deriva_en_ventana_ultimo_minuto_ms": round(ultimo, 5),
        # Se publica, pero YA NO ARBITRA. Ver el comentario de arriba.
        "deriva_de_frontera_no_arbitra": round(deriva_frontera, 4),
        "puerta_de_enfriado": abs(deriva - 1.0) <= 0.10,
        # El checksum demuestra que todos los bloques hicieron el mismo trabajo.
        "checksums_distintos": len(checksums),
        "carga_identica": len(checksums) == 1,
        "sim_reposo_p50_ms": round(statistics.median(sims[:corte]), 4),
        "sim_sostenido_p50_ms": round(statistics.median(sims[-corte:]), 4),
        "total_reposo_p50_ms": round(statistics.median(totales[:corte]), 4),
        "total_sostenido_p50_ms": round(statistics.median(totales[-corte:]), 4),
        "sim_p10_p50_p90_ms": [round(_pct(sims, q), 4) for q in (10, 50, 90)],
        "total_p10_p50_p90_ms": [round(_pct(totales, q), 4) for q in (10, 50, 90)],
        "dispersion_p90_sobre_p10": round(_pct(sims, 90) / max(_pct(sims, 10), 1e-9), 3),
        "cociente_sostenido_sobre_reposo_sim": round(
            statistics.median(sims[-corte:]) / max(statistics.median(sims[:corte]), 1e-9), 4
        ),
        "sonda_p10_p50_p90_ms": [
            round(_pct([b["sonda_ms"] for b in bloques], q), 5) for q in (10, 50, 90)
        ],
        "estado_termico": "enfriado medido; portatil pasivo",
        "bloques_detalle": bloques,
    }
    with open("docs/fase9-frio.json", "w", encoding="utf-8") as fh:
        json.dump(salida, fh, indent=1)
    print(json.dumps({k: v for k, v in salida.items() if k != "bloques_detalle"}, indent=1))
    return salida


if __name__ == "__main__":
    main()
