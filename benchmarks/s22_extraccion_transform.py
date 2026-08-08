"""S22 — coste de extracción por variante de instancia (criterio C2, Fase 11).

El subsistema 21 añade dos streams por instancia: 16 B de cuaternión y 12 B de
escala, sobre los 16 B que ya había. C2 exige publicar lo que eso cuesta **por
variante** y con un sabotaje que lo supere: escribir la fila entrelazada.

## Qué se mide, y qué no

Se mide `extract_ms`, que es la fase de subida del frame. **No es CPU limpia**:
`write_buffer` toca el driver, y con la iGPU dibujando la contención de bus
infla el absoluto. La Constitución §4 obliga a medir CPU en `--headless`, pero
en headless `Engine.gfx` es `None` y la extracción **no se ejecuta**: el número
sería 0,0 ms. O sea que aquí no hay opción limpia, y lo honesto es decirlo.

Por eso el estadístico de C2 es el **incremento pareado** entre variantes, no el
absoluto. Las dos variantes corren en el mismo proceso, alternando el orden
dentro de cada par —A,B en las rondas pares y B,A en las impares— para que una
deriva térmica monótona no se lea como diferencia entre variantes. El absoluto
se publica igual, marcado como contaminado.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s22_extraccion_transform [n...]`
"""

import json
import math
import statistics
import sys

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.ecs import World, component, f32
from engine.platform import WindowConfig
from engine.render import transform as T
from engine.render.instanced import InstancedMeshFeature, cube_mesh
from engine.render.vertex import InstanceLayout
from engine.runtime import Engine

MUNDO = 60.0
DT = 1.0 / 60.0
FRAMES = 120
CALENTAMIENTO = 20
#: PAR, por la Constitución §4: con un número impar de rondas la inversión de
#: orden dentro del par deja una variante con una ejecución de ventaja.
RONDAS = 6


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Rot:
    xyzw: tuple[f32, 4]


@component
class Esc:
    xyz: tuple[f32, 3]


VARIANTES = {
    "base": InstanceLayout(),
    "rotacion": InstanceLayout(rotacion=True),
    "escala": InstanceLayout(escala=True),
    "completa": InstanceLayout(rotacion=True, escala=True),
}


def _medir(nombre: str, n: int) -> dict:
    """Una corrida: devuelve la mediana de `extract_ms` y los bytes por frame."""
    layout = VARIANTES[nombre]
    engine = Engine(
        EngineConfig(app_name="s22", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="s22", width=640, height=360),
        headless=False,
    )
    escena = InstancedMeshFeature(
        engine.gfx,
        cube_mesh(),
        Pos,
        rotation_component=Rot if layout.rotacion else None,
        scale_component=Esc if layout.escala else None,
    )
    engine.add_feature(escena)

    def poblar(world: World) -> None:
        rng = np.random.default_rng(5)
        pos = rng.uniform(-MUNDO, MUNDO, (n, 3)).astype(np.float32)
        comps = [Pos(xyz=pos)]
        if layout.rotacion:
            ejes = rng.standard_normal((n, 3)).astype(np.float32)
            ejes[:, 1] += 2.0  # nunca nulo
            comps.append(Rot(xyzw=T.de_eje_angulo(ejes, rng.random(n).astype(np.float32) * 6.28)))
        if layout.escala:
            comps.append(Esc(xyz=(rng.random((n, 3)).astype(np.float32) * 0.5 + 0.25)))
        world.spawn_batch(n, *comps)

    engine.start(scene=poblar)
    try:
        for _ in range(CALENTAMIENTO):
            engine.step(DT, tick=True)
        muestras = []
        bytes_frame = 0
        for _ in range(FRAMES):
            st = engine.step(DT, tick=True)
            muestras.append(st.extract_ms)
            bytes_frame = st.bytes_extracted
    finally:
        engine.close()
    muestras.sort()
    return {
        "p50_ms": statistics.median(muestras),
        "p99_ms": muestras[min(len(muestras) - 1, math.ceil(0.99 * len(muestras)) - 1)],
        "bytes_por_frame": bytes_frame,
    }


def _pareado(a: str, b: str, n: int) -> dict:
    """`a` contra `b`, alternando el orden dentro de cada par.

    La inversión de orden es la que separa «B es más caro» de «lo segundo que
    corre es más caro»: sin ella, cualquier calentamiento del proceso se atribuye
    entero a la variante que va detrás.
    """
    da, db = [], []
    for ronda in range(RONDAS):
        if ronda % 2 == 0:
            ra, rb = _medir(a, n), _medir(b, n)
        else:
            rb, ra = _medir(b, n), _medir(a, n)
        da.append(ra["p50_ms"])
        db.append(rb["p50_ms"])
    return {
        f"{a}_p50_ms": round(statistics.median(da), 5),
        f"{b}_p50_ms": round(statistics.median(db), 5),
        "incremento_p50_ms": round(statistics.median(db) - statistics.median(da), 5),
        "dispersion_min_max_ms": [round(min(db), 5), round(max(db), 5)],
        "rondas": RONDAS,
    }


def _sabotaje_entrelazado(n: int) -> dict:
    """Lo que costaría subir la fila entrelazada en vez de tres streams.

    Es el sabotaje que exige C2, y se mide **sin GPU** a propósito: la diferencia
    entre las dos estrategias es CPU pura —construir la fila `(n,10)` frente a no
    construirla— y meter el driver por medio solo añadiría el ruido que la
    Constitución §4 obliga a evitar cuando se puede.

    La cuarta columna del cuaternión obliga a un `(n,10)`: 3 de posición, 4 de
    rotación y 3 de escala. El slot de material se queda fuera porque es `u32` y
    entrelazarlo con floats exigiría una vista `structured`.
    """
    import time

    rng = np.random.default_rng(9)
    pos = rng.random((n, 3), dtype=np.float32)
    rot = rng.random((n, 4), dtype=np.float32)
    esc = rng.random((n, 3), dtype=np.float32)
    tres, uno = [], []
    for ronda in range(RONDAS * 4):
        if ronda % 2 == 0:
            t0 = time.perf_counter()
            for col in (pos, rot, esc):  # tres subidas, cada columna tal cual
                memoryview(col)
            tres.append((time.perf_counter() - t0) * 1e3)
            t0 = time.perf_counter()
            fila = np.empty((n, 10), dtype=np.float32)
            fila[:, 0:3] = pos
            fila[:, 3:7] = rot
            fila[:, 7:10] = esc
            memoryview(fila)
            uno.append((time.perf_counter() - t0) * 1e3)
        else:
            t0 = time.perf_counter()
            fila = np.empty((n, 10), dtype=np.float32)
            fila[:, 0:3] = pos
            fila[:, 3:7] = rot
            fila[:, 7:10] = esc
            memoryview(fila)
            uno.append((time.perf_counter() - t0) * 1e3)
            t0 = time.perf_counter()
            for col in (pos, rot, esc):
                memoryview(col)
            tres.append((time.perf_counter() - t0) * 1e3)
    return {
        "tres_streams_p50_ms": round(statistics.median(tres), 5),
        "entrelazado_p50_ms": round(statistics.median(uno), 5),
        "veces_mas_caro": round(statistics.median(uno) / max(statistics.median(tres), 1e-9), 1),
        "dispersion_entrelazado_min_max_ms": [round(min(uno), 5), round(max(uno), 5)],
    }


def main() -> int:
    escalas = [int(x) for x in sys.argv[1:]] or [5_000, 20_000]
    salida = {
        "estado_termico": "no controlado; portatil pasivo",
        "aviso": (
            "extract_ms NO es CPU limpia: write_buffer toca el driver y la iGPU "
            "esta dibujando. En --headless la extraccion no se ejecuta (gfx=None) "
            "y el numero seria 0,0. El estadistico de C2 es el INCREMENTO pareado."
        ),
        # Sobre el INCREMENTO base→completa, que es como las fija el diseño v5.
        "puertas_c2": {"5000": 0.10, "20000": 0.25},
        "escalas": [],
    }
    for n in escalas:
        absolutos = {k: _medir(k, n) for k in VARIANTES}
        fila = {
            "instancias": n,
            "absolutos_contaminados": {
                k: {
                    "p50_ms": round(v["p50_ms"], 5),
                    "p99_ms": round(v["p99_ms"], 5),
                    "bytes_por_frame": v["bytes_por_frame"],
                }
                for k, v in absolutos.items()
            },
            "bytes_por_instancia": {k: L.bytes_por_instancia for k, L in VARIANTES.items()},
            "pareado_base_vs_completa": _pareado("base", "completa", n),
            "sabotaje_entrelazado": _sabotaje_entrelazado(n),
        }
        puerta = salida["puertas_c2"].get(str(n))
        if puerta is not None:
            # La puerta es sobre el INCREMENTO, no sobre el absoluto: el diseño
            # v5 la fija «desde lo medido por el panel (+0,032 a +0,052), deja
            # ~2× de margen». Compararla contra el absoluto la haría imposible
            # de cumplir por una razón que no tiene nada que ver con esta fase:
            # la variante base ya cuesta 0,180 ms a 5.000 ella sola.
            inc = fila["pareado_base_vs_completa"]["incremento_p50_ms"]
            fila["cumple_c2"] = bool(inc <= puerta)
            fila["margen_sobre_la_puerta_ms"] = round(puerta - inc, 5)
        salida["escalas"].append(fila)
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
