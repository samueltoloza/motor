"""S25 — presupuesto de GPU del frame (criterio C16, Fase 11).

C16 es *el criterio que la v4 no tenía y el panel echó en falta*: U3 mete **dos
cargas nuevas de GPU** —partículas y skinning— y C1 es headless, así que sin
C16 nadie las mira.

El criterio: con las dos activas, la suma de los pases de GPU del slice se
mantiene **≤ 1,5×** la del slice de la Fase 10, y se publican el veredicto
`manda` y el cociente GPU/CPU. Sabotaje: subir las partículas a 1.000.000 tiene
que suspenderlo.

## La línea base se vuelve a medir aquí, y no se lee del informe

El diseño cita 0,6094 ms de la Fase 10. Ese número se midió en otra sesión, con
otro estado térmico y otra versión del driver, y la Constitución §4 dice que un
absoluto sin su condición no es reproducible. Así que el brazo de control
—**el mismo slice, con las dos cargas apagadas**— corre en esta misma sesión,
alternando con el brazo cargado e invirtiendo el orden dentro de cada par. El
0,6094 se publica al lado, como referencia histórica y no como puerta.

Que las dos cargas nazcan **apagadas** en el slice no es comodidad: el slice de
la Fase 10 tiene criterios medidos contra su fotograma, y encenderlas por
omisión los invalidaría todos de una vez.

## Resultado: C16 se cumple a 25.000 y NO ARBITRA a 50.000

Dos corridas completas, y el veredicto a 50.000 partículas **cambia de signo**:

| partículas | corrida A | corrida B | ¿dentro de 1,5×? |
|---|---|---|---|
| base (control) | 1,1043 ms | 1,2456 ms | — |
| 5.000 | 1,11× | 1,01× | sí / sí |
| 10.000 | 1,22× | 1,07× | sí / sí |
| 25.000 | 1,34× | 1,19× | **sí / sí** |
| 50.000 | **1,56×** | **1,46×** | **no / sí** |
| 1.000.000 (sabotaje) | 14,90× | 15,67× | no / no |

La línea base se mueve un 13 % entre corridas (1,1043 → 1,2456) y el margen a
50.000 es del 4 %: **la dispersión de la máquina es mayor que lo que se está
midiendo**. Así que el veredicto honesto no es «pasa» ni «falla», es que a esa
carga el criterio **no arbitra**, exactamente como le pasó al criterio H de la
Fase 9 —dos corridas, dos sentidos opuestos—.

**Lo que sí queda establecido: el presupuesto es 25.000 partículas** a 800×500
con tamaño 0,08, donde las dos corridas coinciden y sobra margen. Y el sabotaje
suspende por catorce o quince veces, que no lo mueve ninguna deriva térmica.

**El coste NO está en la simulación.** A 50.000, `particulas-sim` cuesta
0,1625 ms y el dibujo —que va dentro del pase `scene`— sube ese pase de 0,2295 a
0,6444: cuatro veces más. Son quads aditivos a pantalla, o sea **relleno**, y el
relleno no baja optimizando el compute. Las palancas son el tamaño de partícula
y la resolución, no el kernel.

Y la tensión con C15, dicha en voz alta: C15 pasa con **100.000** partículas
porque las mide solas y a 640×360. C16 las mide **dentro del frame del slice** a
800×500, y ahí el presupuesto es 25.000. No se contradicen: el motor sabe
simular cien mil y esta iGPU no tiene presupuesto para dibujarlas encima de todo
lo demás.

El veredicto `manda` sigue siendo **CPU** con la carga dentro de presupuesto
(GPU/CPU = 0,56), y se da la vuelta a **GPU** con el sabotaje (5,47). La
conclusión de la Fase 6b —manda la CPU— sobrevive a U3.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s25_presupuesto_gpu [particulas]`
"""

import json
import statistics
import sys

from games.gargantua.completo import armar_slice

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.platform import WindowConfig
from engine.runtime import Engine

ANCHO, ALTO = 800, 500
DT = 1.0 / 60.0
FRAMES = 120
CALENTAMIENTO = 25
#: PAR, por la Constitución §4: con impar, la inversión de orden deja sesgo.
RONDAS = 4

#: Lo que publicó la Fase 10 en su informe. **Referencia, no puerta.**
BASE_FASE10_MS = 0.6094

#: El factor del criterio sobre la línea base medida en esta misma sesión.
FACTOR_C16 = 1.5

#: Partículas del brazo cargado y del sabotaje.
#: 25.000 y no 50.000: es donde las dos corridas coinciden. Ver el docstring.
CARGA = 25_000
SABOTAJE = 1_000_000


def _correr(*, particulas: int, skinning: bool) -> dict:
    engine = Engine(
        EngineConfig(app_name="s25", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="s25", width=ANCHO, height=ALTO),
        headless=False,
        scene_hdr=True,
    )
    sl = armar_slice(engine, ancho=ANCHO, alto=ALTO, particulas=particulas, skinning=skinning)
    engine.start(scene=sl.poblar)
    gpu: dict[str, list[float]] = {}
    cpu: list[float] = []
    try:
        for i in range(CALENTAMIENTO + FRAMES):
            sl.avanzar(engine, DT)
            engine.step(DT, tick=True)
            muestras = engine.gfx.drain_gpu_timings()
            if i < CALENTAMIENTO:
                continue
            # `python_total_ms` y no el reloj de pared: la Fase 10 midió que
            # cronometrar el frame con `perf_counter` alrededor de `step` mide
            # el VSYNC (16,59 contra 16,51 ms), no el motor.
            cpu.append(engine.last_frame.python_total_ms)
            for m in muestras:
                for etiqueta, ms in m.ms.items():
                    gpu.setdefault(etiqueta, []).append(ms)
    finally:
        engine.close()
    por_pase = {k: statistics.median(v) for k, v in sorted(gpu.items())}
    total = sum(por_pase.values())
    p50_cpu = statistics.median(cpu) if cpu else 0.0
    return {
        "particulas": particulas,
        "skinning": skinning,
        "gpu_por_pase_p50_ms": {k: round(v, 4) for k, v in por_pase.items()},
        "gpu_total_p50_ms": round(total, 4),
        "cpu_p50_ms": round(p50_cpu, 4),
        "cociente_gpu_sobre_cpu": round(total / max(p50_cpu, 1e-9), 4),
        # El veredicto que C16 exige publicar. Es la pregunta que la Fase 6b
        # dejó contestada para el slice sin cargas (mandaba la CPU por ~16×) y
        # que estas dos cargas podrían dar la vuelta.
        "manda": "GPU" if total > p50_cpu else "CPU",
        "muestras": {k: len(v) for k, v in sorted(gpu.items())},
    }


def _pareado(particulas: int) -> dict:
    """Control (sin cargas) contra cargado, alternando el orden por ronda."""
    base, cargado = [], []
    detalle_base = detalle_carga = None
    for ronda in range(RONDAS):
        if ronda % 2 == 0:
            a = _correr(particulas=0, skinning=False)
            b = _correr(particulas=particulas, skinning=True)
        else:
            b = _correr(particulas=particulas, skinning=True)
            a = _correr(particulas=0, skinning=False)
        base.append(a["gpu_total_p50_ms"])
        cargado.append(b["gpu_total_p50_ms"])
        detalle_base, detalle_carga = a, b
    p_base = statistics.median(base)
    p_carga = statistics.median(cargado)
    return {
        "control_sin_cargas": detalle_base,
        "con_particulas_y_skinning": detalle_carga,
        "base_gpu_p50_ms": round(p_base, 4),
        "cargado_gpu_p50_ms": round(p_carga, 4),
        "cociente_contra_la_base": round(p_carga / max(p_base, 1e-9), 4),
        "puerta_c16": FACTOR_C16,
        "cumple_c16": bool(p_carga <= FACTOR_C16 * p_base),
        "dispersion_base_min_max_ms": [round(min(base), 4), round(max(base), 4)],
        "dispersion_cargado_min_max_ms": [round(min(cargado), 4), round(max(cargado), 4)],
        "rondas": RONDAS,
    }


def _barrido(base: float, escalas) -> list[dict]:
    """Cuántas partículas caben dentro de la puerta. **Sin esto, C16 solo dice
    sí o no**, y lo que un presupuesto tiene que dar es un número que sirva
    para decidir.

    No está pareado —una corrida por escala— y se declara: la señal buscada aquí
    es la FORMA de la curva, y el brazo de control ya está medido pareado
    arriba.
    """
    fila = []
    for n in escalas:
        r = _correr(particulas=n, skinning=True)
        r["cociente_contra_la_base"] = round(r["gpu_total_p50_ms"] / max(base, 1e-9), 4)
        r["dentro_de_la_puerta"] = bool(r["gpu_total_p50_ms"] <= FACTOR_C16 * base)
        fila.append(r)
    return fila


def main() -> int:
    carga = int(sys.argv[1]) if len(sys.argv) > 1 else CARGA
    resultado = _pareado(carga)
    base = resultado["base_gpu_p50_ms"]

    sabotaje = _correr(particulas=SABOTAJE, skinning=True)
    sabotaje["cociente_contra_la_base"] = round(sabotaje["gpu_total_p50_ms"] / max(base, 1e-9), 4)
    sabotaje["suspende_c16"] = bool(sabotaje["gpu_total_p50_ms"] > FACTOR_C16 * base)

    print(
        json.dumps(
            {
                "estado_termico": "no controlado; portatil pasivo",
                "resolucion": [ANCHO, ALTO],
                "referencia_historica_fase10_ms": BASE_FASE10_MS,
                "nota": (
                    "La linea base se vuelve a medir EN ESTA SESION, pareada e "
                    "invirtiendo el orden por ronda. El 0,6094 del informe de la "
                    "Fase 10 se midio con otro estado termico y otra version del "
                    "driver; se publica como referencia, no como puerta."
                ),
                "pareado": resultado,
                "barrido": _barrido(base, (5_000, 10_000, 25_000, 50_000)),
                "sabotaje_un_millon_de_particulas": sabotaje,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
