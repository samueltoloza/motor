"""¿Dónde se van los 21,92 ms de física? El banco antes de elegir camino.

La enmienda 1 del ADR-0002 (2026-08-08) permite escribir C **cuando el banco
demuestre que Python es el cuello de botella**. Esto es ese banco, y se ejecuta
antes de decidir nada, porque «Python es el cuello» tiene dos lecturas muy
distintas y llevan a fases diferentes:

1. **Sobrecoste del intérprete** — bucles y despacho de Python. Lo arregla C, y
   la GPU también.
2. **Tráfico de memoria de numpy** — listas de pares materializadas, temporales
   por operación, varias pasadas sobre los mismos datos. Aquí C gana por
   **fusionar** (un bucle sin materializar nada), no por «ser compilado», y la
   GPU gana por lo mismo: el spike S17a no construye lista de pares ninguna.

El instrumento reparte el frame de colisión en sus tres partidas —rejilla,
lista de pares, solver— y publica además cuántos bytes materializa la lista, que
es la magnitud que decide si fusionar sirve de algo.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s18_techo_de_python`
"""

import json
import statistics
import time

import numpy as np

from engine.physics.collision import CollisionWorld

#: La escala y la configuracion EXACTAS del slice (games/colonia): cambiar
#: cualquiera de las dos mide otro problema.
AGENTES = 20_000
LADO = 110.0
RADIO = 0.5
COTA_PARES = 65_536
FRAMES = 60
CALENTAMIENTO = 10


def _mundo():
    return CollisionWorld(
        origin=(-LADO - 10.0, -LADO - 10.0),
        extent=(2.0 * (LADO + 10.0), 2.0 * (LADO + 10.0)),
        radio=RADIO,
        capacidad=AGENTES,
        cota_pares=COTA_PARES,
        pasadas=3,
    )


def _posiciones(rng):
    pos = np.zeros((AGENTES, 3), dtype=np.float32)
    pos[:, 0] = rng.uniform(-LADO, LADO, AGENTES)
    pos[:, 2] = rng.uniform(-LADO, LADO, AGENTES)
    return pos


def _cronometrar(fn, *, frames: int = FRAMES) -> list[float]:
    tiempos = []
    for _ in range(frames):
        t0 = time.perf_counter()
        fn()
        tiempos.append((time.perf_counter() - t0) * 1000.0)
    return tiempos


def main() -> int:
    rng = np.random.default_rng(7)
    mundo = _mundo()
    pos = _posiciones(rng)

    # Régimen permanente: el reparto de un frame frío no es el de uno caliente.
    for _ in range(CALENTAMIENTO):
        mundo.step(pos)

    total = _cronometrar(lambda: mundo.step(pos))

    # Reparto por partida. Se llama a las piezas internas a propósito: lo que
    # este banco tiene que decir es **dónde** se va el tiempo, y para eso hay
    # que abrir la caja.
    grid = mundo._grid
    xz = np.ascontiguousarray(pos[:, ::2])
    tiempos_grid = _cronometrar(lambda: grid.rebuild(xz))
    cuantos = mundo._conteos(len(pos))
    tiempos_contar = _cronometrar(lambda: mundo._conteos(len(pos)))
    tiempos_expandir = _cronometrar(lambda: mundo._expandir(len(pos), cuantos))

    i, j = mundo._expandir(len(pos), cuantos)
    pares = len(i)
    bytes_lista = int(i.nbytes + j.nbytes)

    p50 = statistics.median
    salida = {
        "escala": {"agentes": AGENTES, "semilado": LADO, "radio": RADIO, "cota_pares": COTA_PARES},
        "frames_medidos": FRAMES,
        "resolver_total_p50_ms": round(p50(total), 4),
        "resolver_total_p99_ms": round(float(np.percentile(total, 99)), 4),
        "reparto": {
            "rejilla_p50_ms": round(p50(tiempos_grid), 4),
            "contar_vecinas_p50_ms": round(p50(tiempos_contar), 4),
            "expandir_lista_de_pares_p50_ms": round(p50(tiempos_expandir), 4),
        },
        "lista_de_pares": {
            "pares_por_frame": pares,
            "bytes_materializados": bytes_lista,
            "MiB_por_frame": round(bytes_lista / 1024 / 1024, 3),
            "MiB_por_segundo_a_60Hz": round(bytes_lista * 60 / 1024 / 1024, 1),
        },
        "estado_termico": "no controlado; portatil pasivo",
    }
    suma = sum(salida["reparto"].values())
    salida["reparto"]["suma_de_partidas_ms"] = round(suma, 4)
    salida["reparto"]["resto_no_atribuido_ms"] = round(salida["resolver_total_p50_ms"] - suma, 4)
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
