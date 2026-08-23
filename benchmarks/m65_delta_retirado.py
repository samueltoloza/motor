"""M65 — U2 de la Fase 18: cuánto cuesta el delta **retirado**, no desactivado.

El expediente del §2 declara este número como **ausente**, y es el que decide si
el subsistema 48 merece seguir existiendo. Hasta hoy lo más parecido que había
era `m61_vale_el_delta.py`, que mide `force_baseline=True` — y eso **no es el
delta retirado**: conserva el `pack`, la copia de la foto pendiente y el `_prune`
(`delta.py:255-262`). Mide «delta desactivado». Las dos preguntas son distintas y
la diferencia entre ellas es justo lo que este banco pone encima de la mesa.

**Por qué existe este fichero y no una cita.** El juez de la tercera tanda del
panel midió 0,4835× para esto, pero su reproductor vivía en un scratchpad y no en
el repositorio. Por la regla 13 —una corrección de un revisor es una hipótesis
hasta que se reejecuta— aquel número entró en el diseño v5 como **hipótesis con
receta**, no como hallazgo. Esta es la receta.

Los dos brazos:

- **desactivado**: `encode(..., force_baseline=True)`, el motor tal cual está.
- **retirado**: `schema.pack(..., baseline=True)` a secas. Sin `_pending`, sin la
  copia de las columnas y sin `_prune`. Es el motor que quedaría si el subsistema
  48 se borrase.

**El oráculo son los bytes.** Los dos brazos tienen que producir *exactamente* la
misma salida: si difieren, no se están midiendo dos caminos para lo mismo, y el
cociente no significa nada. Se comprueba antes de cronometrar.

    uv run python benchmarks/m65_delta_retirado.py [rondas]
"""

import importlib.util
import json
import pathlib
import statistics
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from engine.net import DeltaEncoder, visible  # noqa: E402

#: Rondas mínimas. **Par**, porque las impares invierten el orden de los brazos
#: (Constitución §4.2): sin inversión, el segundo brazo mide siempre con la caché
#: caliente del primero.
RONDAS_MINIMAS = 12

#: Lo que el banco exige para publicar el cociente: que el efecto **supere su
#: propio control nulo**. Un cociente de 0,95 con un nulo de 0,92 no es una
#: mejora, es el ruido del arnés con otro nombre.
MARGEN_SOBRE_EL_NULO = 1.0

ESTADO_APROBADO = "SUPERADO"
ESTADO_SUSPENDIDO = "NO SUPERADO"

PUERTAS = {
    "los_dos_brazos_dan_los_mismos_bytes": {
        "magnitud": "identidad",
        "denominador": "ninguno: es igualdad byte a byte",
        "umbral": 0,
        "constante": "UMBRAL_BYTES_DISTINTOS",
    },
    "el_efecto_supera_su_control_nulo": {
        "magnitud": "cociente",
        "denominador": "el control nulo del propio arnés",
        "umbral": MARGEN_SOBRE_EL_NULO,
        "constante": "MARGEN_SOBRE_EL_NULO",
    },
}

#: Bytes distintos tolerados entre los dos brazos. Cero: es un oráculo, no una
#: medida.
UMBRAL_BYTES_DISTINTOS = 0


def _m61():
    ruta = RAIZ / "benchmarks" / "m61_vale_el_delta.py"
    spec = importlib.util.spec_from_file_location("m61_vale_el_delta", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _escena(m61, tick: int, rng, xz, grid, clientes, columnas, modified):
    m61._mover(rng, xz, grid, clientes, columnas, modified, tick)
    conjunto = visible(grid, clientes, xz, radius=m61.NORMATIVE_RADIUS)
    ids = (conjunto.members + 1).astype(np.uint32)
    val = {c: np.asarray(v)[conjunto.members] for c, v in columnas.items()}
    return conjunto.offsets, ids, val


def main(rondas: int = RONDAS_MINIMAS) -> int:
    m61 = _m61()
    if rondas % 2:
        rondas += 1
    # El mundo se pasa entero a `_escena`; aquí no se desempaqueta porque
    # ninguna de sus seis piezas se usa por separado en este banco.
    mundo = m61._mundo(13)
    desactivado = [DeltaEncoder(m61.ESQUEMA) for _ in range(m61.CLIENTES)]
    esquema = m61.ESQUEMA

    def brazo_desactivado(off, ids, val, tick):
        total = 0
        t0 = time.perf_counter()
        for i in range(m61.CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            datos = desactivado[i].encode(
                np.ascontiguousarray(ids[tramo], dtype=np.uint32),
                {c: v[tramo] for c, v in val.items()},
                tick=tick,
                force_baseline=True,
            )
            total += len(datos)
        return (time.perf_counter() - t0) * 1000.0, total

    def brazo_retirado(off, ids, val, tick):
        """El motor sin subsistema 48: empaquetar y mandar. Nada más."""
        total = 0
        t0 = time.perf_counter()
        for i in range(m61.CLIENTES):
            tramo = slice(int(off[i]), int(off[i + 1]))
            datos = esquema.pack(
                np.ascontiguousarray(ids[tramo], dtype=np.uint32),
                {c: v[tramo] for c, v in val.items()},
                tick=tick,
                baseline=True,
            )
            total += len(datos)
        return (time.perf_counter() - t0) * 1000.0, total

    # --- El oráculo, ANTES de cronometrar nada -----------------------------
    off, ids, val = _escena(m61, 0, *mundo)
    distintos = 0
    for i in range(m61.CLIENTES):
        tramo = slice(int(off[i]), int(off[i + 1]))
        trozo = np.ascontiguousarray(ids[tramo], dtype=np.uint32)
        cols = {c: v[tramo] for c, v in val.items()}
        a = bytes(DeltaEncoder(m61.ESQUEMA).encode(trozo, cols, tick=0, force_baseline=True))
        b = bytes(esquema.pack(trozo, cols, tick=0, baseline=True))
        distintos += a != b

    # --- El cronómetro, pareado y con el orden invertido -------------------
    pares: list[float] = []
    nulo: list[float] = []
    for ronda in range(rondas):
        tick = 1 + ronda
        off, ids, val = _escena(m61, tick, *mundo)
        if ronda % 2 == 0:
            d, _ = brazo_desactivado(off, ids, val, tick)
            r, _ = brazo_retirado(off, ids, val, tick)
        else:
            r, _ = brazo_retirado(off, ids, val, tick)
            d, _ = brazo_desactivado(off, ids, val, tick)
        pares.append(r / max(d, 1e-9))
        # Control nulo: el brazo caro contra sí mismo, en la misma ronda y con
        # la misma escena. Es lo que el arnés mide cuando no hay nada que medir.
        a, _ = brazo_desactivado(off, ids, val, tick)
        b, _ = brazo_desactivado(off, ids, val, tick)
        nulo.append(min(a, b) / max(max(a, b), 1e-9))

    p50 = statistics.median(pares)
    p50_nulo = statistics.median(nulo)
    ic = m61.ic_bootstrap(pares)
    # El efecto tiene que ser MÁS FUERTE que el ruido: el cociente real por
    # debajo del nulo, no solo por debajo de 1.
    supera = p50 < p50_nulo * MARGEN_SOBRE_EL_NULO
    identicos = distintos == UMBRAL_BYTES_DISTINTOS
    estado = ESTADO_APROBADO if (identicos and supera) else ESTADO_SUSPENDIDO

    print(
        f"\n  {m61.CLIENTES} clientes · {rondas} rondas pareadas con inversión\n"
        f"\n  ORÁCULO: {m61.CLIENTES - distintos}/{m61.CLIENTES} clientes con bytes "
        f"idénticos (umbral {UMBRAL_BYTES_DISTINTOS} distintos)\n"
        f"\n  retirado/desactivado: {p50:.4f}  IC90 [{ic[0]:.4f}..{ic[1]:.4f}]\n"
        f"  CONTROL NULO:         {p50_nulo:.4f}  "
        f"[{min(nulo):.4f}..{max(nulo):.4f}]\n"
        f"  p10–p90 de los pares: [{sorted(pares)[len(pares) // 10]:.4f}.."
        f"{sorted(pares)[-1 - len(pares) // 10]:.4f}]\n"
    )
    if identicos and supera:
        print(
            f"  Con los MISMOS BYTES, retirar el delta cuesta {p50:.4f} veces lo que\n"
            f"  cuesta desactivarlo. O sea que **{(1 - p50) * 100:.1f} % del brazo "
            f"«foto» de `m61` es\n  maquinaria de delta que `force_baseline` "
            f"conserva**: la copia de la foto\n  pendiente y el `_prune`, por "
            f"llamada y por cliente.\n"
        )
    print(f"  {estado}\n")
    print(
        json.dumps(
            {
                "banco": "m65_delta_retirado",
                "estado": estado,
                "clientes_con_bytes_distintos": distintos,
                "cociente_p50": round(p50, 4),
                "ic90": [round(ic[0], 4), round(ic[1], 4)],
                "control_nulo_p50": round(p50_nulo, 4),
                "rondas": rondas,
                "puertas": PUERTAS,
            }
        )
    )
    return 0 if estado == ESTADO_APROBADO else 1


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else RONDAS_MINIMAS))
