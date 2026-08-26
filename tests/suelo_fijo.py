"""El bloque de trabajo fijo del proyecto, **en un solo sitio**, para la batería.

Una puerta de tiempo necesita denominador (Constitución §4.2), y el denominador
de este proyecto es siempre el mismo: **5.760.000 flops** de `numpy` sobre
`float32`. Lo declaran ya `games/colonia/__main__.py`, `benchmarks/s28_*` y
`benchmarks/r6_*`, cada uno con su copia.

Este módulo existe porque **la unidad no se reinventa**, y el proyecto ya pagó
por reinventarla: `s28` escribía 0,8817 donde la colonia fija 0,9882 para el
mismo bloque declarado — 12,08 % de presupuesto regalado en dos puertas, y por
copiar mal un número, no por medir otra cosa. Una quinta copia a mano era la
quinta oportunidad de repetirlo.

**No publica veredicto y no es un banco**: aquí solo vive la unidad. Quien mida
declara su umbral y lo compara.
"""

import statistics
import time

import numpy as np

#: Las tres constantes del bloque, idénticas a las de la colonia. `SUELO_FLOPS`
#: es el producto y se ata más abajo: si alguien sube las iteraciones, el
#: denominador de todo el proyecto cambia y la identidad lo para.
SUELO_ITERACIONES = 96
SUELO_MUESTRA = 30_000
SUELO_FLOPS = 5_760_000
SUELO_DTYPE = np.float32

#: Cada iteración hace **dos** ufuncs sobre `SUELO_MUESTRA` elementos.
assert SUELO_ITERACIONES * 2 * SUELO_MUESTRA == SUELO_FLOPS

#: El coste del bloque en esta máquina, **headless**, según la colonia. Sirve
#: para expresar un presupuesto en milisegundos como cociente, y para publicar
#: la deriva como diagnóstico — no como puerta: un techo de deriva pide una
#: estabilidad que este portátil pasivo no tiene, y la Fase 21 lo midió al
#: retirar la banda de `R6`.
SUELO_DE_REFERENCIA_MS = 0.9882


def bloque() -> float:
    """Un bloque de suelo, en milisegundos.

    Los arrays se crean dentro a propósito: reutilizarlos entre llamadas dejaría
    el primer bloque midiendo el fallo de caché y los siguientes no.
    """
    a = np.ones(SUELO_MUESTRA, dtype=SUELO_DTYPE)
    b = np.empty_like(a)
    t0 = time.perf_counter()
    for _ in range(SUELO_ITERACIONES):
        np.multiply(a, SUELO_DTYPE(1.000001), out=b)
        np.add(b, SUELO_DTYPE(1.0), out=a)
    return (time.perf_counter() - t0) * 1e3


def muestrear(veces: int = 5) -> list[float]:
    """`veces` bloques seguidos. Se intercala con lo medido, no se toma al final."""
    return [bloque() for _ in range(veces)]


def en_suelos(ms: float, suelos: list[float]) -> float:
    """El tiempo `ms` expresado en unidades del suelo medido."""
    return ms / max(statistics.median(suelos), 1e-9)


def dispersion(suelos: list[float]) -> float:
    """p90/p10 del suelo. Por encima de 1,30 la máquina no estaba quieta.

    La Fase 17 midió 1,041 de dispersión intrínseca headless y ×3,09 de
    sensibilidad a contención: 1,30 deja sitio a la primera y caza la segunda.
    """
    ordenados = sorted(suelos)
    if len(ordenados) < 2:
        return 1.0
    p10 = ordenados[max(0, int(0.10 * (len(ordenados) - 1)))]
    p90 = ordenados[min(len(ordenados) - 1, int(0.90 * (len(ordenados) - 1)) + 1)]
    return p90 / max(p10, 1e-9)
