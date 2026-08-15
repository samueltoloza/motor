"""s15 — línea base del reloj de pared (Fase 7, criterio A).

Seis fases afirmando «cabe en el frame» sin haber medido nunca
*present-to-present*. Esto lo cierra.

**Qué mide y por qué así.** El motor publica `python_total_ms`, que es CPU de
Python **sin esperas de driver**. Eso responde «¿cabe en los 6,0 ms de la
Constitución §4?» y **no** responde «¿sale el frame a tiempo?». La segunda
pregunta solo la contesta el intervalo entre dos presentaciones consecutivas, y
ese número no lo tenía nadie.

**Lo que el panel de diseño resolvió y este banco hereda como método.** La espera
de driver **no es una causa, es el residuo elástico del período de vsync**:
`corr(cpu_python, esperas)` salió entre −0,566 y −0,765 en dos bancos
independientes. Por tanto la atribución esperas/CPU **no es una constante de la
plataforma y no se hereda**: se midió entre 5,4 % y 73,4 % sobre el mismo
binario y la misma escena según cuánta CPU comiera el frame, un rango de 13,6×.
Un presupuesto derivado de una atribución heredada está derivado de nada.

Lo que sí es heredable —y por eso se publica por corrida— es la **holgura de
esperas**: cuánta CPU cabe todavía antes de que la pared se mueva.

**El guardián, que es la mitad del valor de este fichero.** Con la ventana
minimizada `begin_frame()` devuelve `None`, el motor no llama a `finish()` y
`last_frame_stats` **se congela**: el banco publica entonces las esperas del
último frame bueno dentro de frames que no dibujaron, y salen aberraciones
aritméticas —11,85 ms de espera dentro de un frame de 4,90 ms de pared— sin que
nada proteste. `draws > 0` es la condición, y los frames descartados se cuentan
y se publican. Un banco sin este contador no es un banco.

Uso:

    python -m benchmarks.s15_pared                 # 3 corridas en procesos frescos
    python -m benchmarks.s15_pared --corridas 5
    python -m benchmarks.s15_pared --hijo          # una corrida, JSON a stdout

`dt` va **fijo**: con el reloj libre el `dt` mediano fue 1,813 ms headless contra
16,631 con vsync (9,2×), y el movimiento depende de `dt`.
"""

import json
import statistics
import subprocess
import sys
import time

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode, configure_logging
from engine.ecs import World
from engine.runtime import Engine

AGENTES = 2_000
FRAMES = 1_200
WARMUP = 120
DT = 1.0 / 60.0
MUNDO = 110.0
PERIODO_OBJETIVO_MS = 1000.0 / 60.0

# Escalones de CPU inyectada, en ms, para medir la elasticidad de la espera. El
# panel midió que la degradación **no es un escalón**: el 79 % de los frames
# cargados caen *entre* uno y dos períodos, con delta creciente en el exceso. Se
# barre para publicar la curva, no para confirmar una dicotomía.
INYECCIONES_MS = (0.0, 2.0, 5.0, 9.0, 13.0)


def _pct(muestras, q: float) -> float:
    return float(np.percentile(np.asarray(muestras, dtype=np.float64), q))


def _resumen(muestras) -> dict:
    """Siempre las mismas claves, también con cero muestras.

    Un resumen que cambia de forma cuando no hay datos convierte «no medí nada»
    en un `KeyError` tres capas más arriba, y eso oculta el hecho que importa:
    que no había nada que medir. Aquí sale como `None` y se publica.
    """
    if not muestras:
        return {"n": 0, "p50": None, "p90": None, "p99": None, "max": None}
    return {
        "n": len(muestras),
        "p50": round(statistics.median(muestras), 4),
        "p90": round(_pct(muestras, 90), 4),
        "p99": round(_pct(muestras, 99), 4),
        "max": round(max(muestras), 4),
    }


class _Quemador:
    """Carga de CPU de coste calibrado, para medir la elasticidad de la espera.

    Se calibra contra el reloj, no contra un número de iteraciones: el mismo
    bucle cuesta cosas distintas según el estado térmico, y este banco corre
    largo. Se publica objetivo y conseguido, como el suelo de plataforma del
    arnés del slice: sin las dos cifras la inyección no es auditable.
    """

    __slots__ = ("_a", "_b", "conseguido_ms", "convergio", "iters", "objetivo_ms")

    def __init__(self, objetivo_ms: float) -> None:
        self._a = np.ones(30_000, dtype=np.float32)
        self._b = np.empty_like(self._a)
        self.objetivo_ms = objetivo_ms
        self.iters = 0
        self.conseguido_ms = 0.0
        self.convergio = objetivo_ms <= 0.0
        if objetivo_ms <= 0.0:
            return
        # **BIDIRECCIONAL, y publica si convergió.** La versión anterior solo
        # sabía SUBIR —cortaba en `coste >= objetivo*0,9` y el paso era siempre
        # creciente— así que un sobrepaso no tenía vuelta. El panel del diseño de
        # la Fase 15 lo midió inyectando hasta **1,882× su carga declarada**
        # (objetivo 5 ms → 9,41 conseguidos, banda 0,904..1,882) sin decirlo:
        # este banco mide la elasticidad de la espera, así que una carga que no
        # es la declarada falsea el eje entero.
        #
        # Es el mismo defecto que la Fase 6b arregló en el suelo de la colonia, y
        # que aquí sobrevivió porque nadie miró este fichero.
        iters = 8
        for _ in range(10):
            coste = statistics.median([self._bloque(iters) for _ in range(9)])
            self.conseguido_ms = coste
            razon = coste / max(objetivo_ms, 1e-9)
            if 0.9 <= razon <= 1.1:
                self.convergio = True
                break
            siguiente = min(max(round(iters / max(razon, 1e-9)), 1), 8192)
            if siguiente == iters:
                break
            iters = siguiente
        self.iters = iters

    def _bloque(self, iters: int) -> float:
        t0 = time.perf_counter()
        a, b = self._a, self._b
        for _ in range(iters):
            np.multiply(a, np.float32(1.000001), out=b)
            np.add(b, np.float32(1.0), out=a)
        return (time.perf_counter() - t0) * 1e3

    def quema(self) -> None:
        if self.iters:
            self._bloque(self.iters)


def _escena(world: World) -> None:
    """La escena del slice, reducida a lo que la pared necesita.

    No se importa `games.colonia`: arrastra estado mutable de módulo que
    sobrevive a `engine.close()` —dos corridas en el mismo proceso divergen con
    `max|dif| = 39,08` aunque el código sea idéntico— y aquí se miden varias
    configuraciones seguidas dentro de un proceso.
    """
    from benchmarks._escena_pared import poblar

    poblar(world, AGENTES, MUNDO)


def _una_corrida(inyeccion_ms: float) -> dict:
    """Una configuración completa, con ventana. Devuelve el resumen crudo."""
    from benchmarks._escena_pared import Material, Pos, camara, material_liso, mover_recto

    from engine.platform import WindowConfig
    from engine.render import InstancedMeshFeature, MaterialTable, cube_mesh

    engine = Engine(
        EngineConfig(app_name="s15-pared", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(
            title=f"s15 — pared ({inyeccion_ms:.0f} ms)", width=1280, height=720
        ),
        headless=False,
    )
    engine.add_system(mover_recto)
    materiales = MaterialTable(engine.gfx)
    for color in ((90, 160, 230), (110, 210, 120), (235, 180, 70), (170, 120, 220)):
        materiales.add(material_liso(color))
    feature = InstancedMeshFeature(
        engine.gfx, cube_mesh(), Pos, material_component=Material, materials=materiales
    )
    engine.add_feature(feature)
    engine.start(scene=_escena)

    quemador = _Quemador(inyeccion_ms)
    p2p, cpu, esperas, acquire, submit, present, encode = [], [], [], [], [], [], []
    sin_present = 0
    descartadas_por_vecino = 0
    presento = False
    marca = None
    try:
        for i in range(FRAMES + WARMUP):
            if engine.window is not None and engine.window.should_close:
                break
            camara(engine, feature, i * DT, MUNDO)
            stats = engine.step(DT, tick=True)
            quemador.quema()
            # La marca va DESPUÉS de `step`, que es donde ocurre la
            # presentación: el intervalo entre dos marcas consecutivas es
            # present-to-present. Se toma siempre, también en el warmup, para
            # que el primer intervalo medido no incluya el arranque.
            ahora = time.perf_counter()
            anterior, marca = marca, ahora
            presento_antes, presento = presento, stats.draws > 0
            if i < WARMUP or anterior is None:
                continue
            # EL GUARDIÁN, y es más estricto que «descartar el frame malo».
            #
            # Si `begin_frame()` devolvió None, el motor no llamó a `finish()` y
            # `last_frame_stats` es la foto del frame anterior: sumar sus esperas
            # a este frame publica aritmética imposible. Pero además **el
            # intervalo contra un frame que no presentó no es
            # present-to-present**: es loop-to-loop. Así que se descarta también
            # la muestra siguiente a un frame descartado.
            #
            # No es hipotético: medido en esta máquina, con la ventana sin foco
            # `begin_frame()` devuelve None en el **27,7 %** de los frames
            # (`tables == 0` lo confirma: las features ni se llaman). Un banco
            # que no mire esto publica un p50 de vsync perfecto construido sobre
            # intervalos que no son intervalos.
            if not presento:
                sin_present += 1
                continue
            if not presento_antes:
                descartadas_por_vecino += 1
                continue
            rhi = engine.gfx.last_frame_stats
            espera = rhi.acquire_wait_ms + rhi.submit_wait_ms + rhi.present_wait_ms
            p2p.append((ahora - anterior) * 1e3)
            # **Lo CONSEGUIDO, no lo declarado.** El eje de este banco es la
            # carga real; usar el objetivo cuando el calibrador no converge
            # desplaza todos los puntos y la elasticidad medida es de otra cosa.
            cpu.append(stats.python_total_ms + (quemador.conseguido_ms if quemador.iters else 0.0))
            esperas.append(espera)
            acquire.append(rhi.acquire_wait_ms)
            submit.append(rhi.submit_wait_ms)
            present.append(rhi.present_wait_ms)
            encode.append(rhi.encode_ms)
        adaptador = engine.gfx.adapter.name
    finally:
        engine.close()

    # La atribución se calcula por frame y luego se resume: la razón de las
    # medianas no es la mediana de las razones, y lo que el criterio pide es
    # cuánto del frame es espera, frame a frame.
    fraccion = [e / p for e, p in zip(esperas, p2p, strict=True) if p > 0.0]
    correlacion = 0.0
    if len(cpu) > 2 and statistics.pstdev(cpu) > 0 and statistics.pstdev(esperas) > 0:
        correlacion = float(np.corrcoef(np.asarray(cpu), np.asarray(esperas))[0, 1])
    return {
        "inyeccion_objetivo_ms": round(inyeccion_ms, 3),
        "inyeccion_iteraciones": quemador.iters,
        # **Objetivo Y conseguido, y si convergió.** Sin las tres cifras la
        # inyección no es auditable: el calibrador viejo llegó a meter 1,882×
        # lo declarado sin que nada lo dijera.
        "inyeccion_conseguido_ms": round(quemador.conseguido_ms, 3),
        "inyeccion_convergio": quemador.convergio,
        "adaptador": adaptador,
        "frames_medidos": len(p2p),
        "frames_sin_present": sin_present,
        "muestras_descartadas_por_vecino": descartadas_por_vecino,
        "p2p_ms": _resumen(p2p),
        "cpu_python_ms": _resumen(cpu),
        "esperas_ms": _resumen(esperas),
        "acquire_wait_ms": _resumen(acquire),
        "submit_wait_ms": _resumen(submit),
        "present_wait_ms": _resumen(present),
        "encode_ms": _resumen(encode),
        # La atribución. Se publica con su dispersión porque NO es una constante
        # de la plataforma: depende de cuánta CPU coma el frame.
        "frac_esperas_p50": round(statistics.median(fraccion), 4) if fraccion else None,
        "frac_esperas_p10": round(_pct(fraccion, 10), 4) if fraccion else None,
        "frac_esperas_p90": round(_pct(fraccion, 90), 4) if fraccion else None,
        # La holgura: lo único heredable de esta corrida hacia un presupuesto.
        "holgura_esperas_p50_ms": round(statistics.median(esperas), 4) if esperas else None,
        "corr_cpu_esperas": round(correlacion, 4),
        "frames_sobre_periodo": sum(1 for x in p2p if x > PERIODO_OBJETIVO_MS * 1.05),
        "frames_sobre_dos_periodos": sum(1 for x in p2p if x > PERIODO_OBJETIVO_MS * 2.05),
    }


def _hijo() -> None:
    configure_logging()
    corrida = {"barrido": [_una_corrida(ms) for ms in INYECCIONES_MS]}
    print(json.dumps(corrida))


def _dispersión(valores) -> dict:
    """Dispersión entre corridas. Sin esto no es una medición (Constitución §4.3)."""
    limpios = [v for v in valores if v is not None]
    if not limpios:
        return {"n": 0}
    return {
        "n": len(limpios),
        "min": round(min(limpios), 4),
        "mediana": round(statistics.median(limpios), 4),
        "max": round(max(limpios), 4),
        "rango_x": round(max(limpios) / min(limpios), 2) if min(limpios) > 0 else None,
    }


def main() -> dict:
    corridas = 3
    if "--corridas" in sys.argv:
        corridas = int(sys.argv[sys.argv.index("--corridas") + 1])

    salidas = []
    for i in range(corridas):
        # Procesos FRESCOS, como exige el criterio A: el estado de módulo y el
        # calentamiento del proceso son variables que no se quieren mezclar
        # entre corridas.
        proc = subprocess.run(
            [sys.executable, "-m", "benchmarks.s15_pared", "--hijo"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr[-4000:])
            raise SystemExit(f"la corrida {i} falló con código {proc.returncode}")
        salidas.append(json.loads(proc.stdout.strip().splitlines()[-1]))

    por_inyeccion = []
    for k, ms in enumerate(INYECCIONES_MS):
        arms = [s["barrido"][k] for s in salidas]
        por_inyeccion.append(
            {
                "inyeccion_ms": ms,
                "p2p_p50_ms": _dispersión([a["p2p_ms"]["p50"] for a in arms]),
                "p2p_p99_ms": _dispersión([a["p2p_ms"]["p99"] for a in arms]),
                "cpu_python_p50_ms": _dispersión([a["cpu_python_ms"]["p50"] for a in arms]),
                "esperas_p50_ms": _dispersión([a["esperas_ms"]["p50"] for a in arms]),
                "frac_esperas_p50": _dispersión([a["frac_esperas_p50"] for a in arms]),
                "corr_cpu_esperas": _dispersión([a["corr_cpu_esperas"] for a in arms]),
                "frames_sobre_periodo": [a["frames_sobre_periodo"] for a in arms],
                "frames_sin_present": [a["frames_sin_present"] for a in arms],
                "descartadas_por_vecino": [a["muestras_descartadas_por_vecino"] for a in arms],
            }
        )

    base = por_inyeccion[0]
    sin_present_total = sum(sum(x["frames_sin_present"]) for x in por_inyeccion)
    # La atribución a través de TODO el barrido: es el número que demuestra que
    # heredarla como constante es un error de método.
    fracs = [
        f
        for x in por_inyeccion
        for f in [x["frac_esperas_p50"]["min"], x["frac_esperas_p50"]["max"]]
        if f is not None
    ]
    resultado = {
        "banco": "s15_pared",
        "criterio": "A",
        "agentes": AGENTES,
        "frames_por_corrida": FRAMES,
        "dt_fijo_ms": round(DT * 1e3, 4),
        "corridas": corridas,
        "adaptador": salidas[0]["barrido"][0]["adaptador"],
        "por_inyeccion": por_inyeccion,
        "linea_base": {
            "p2p_p50_ms": base["p2p_p50_ms"],
            "p2p_p99_ms": base["p2p_p99_ms"],
            "holgura_esperas_p50_ms": base["esperas_p50_ms"],
            "frac_esperas_p50": base["frac_esperas_p50"],
        },
        # VEREDICTO DEL GUARDIÁN. El criterio A falla si esto no es cero: las
        # esperas publicadas en un frame que no presentó son las del frame
        # anterior.
        "frames_sin_present_total": sin_present_total,
        "guardian_ok": sin_present_total == 0,
        "atribucion_rango_x": (
            round(max(fracs) / min(fracs), 2) if fracs and min(fracs) > 0 else None
        ),
    }
    print(json.dumps(resultado, indent=2))
    return resultado


if __name__ == "__main__":
    if "--hijo" in sys.argv:
        _hijo()
    else:
        main()
