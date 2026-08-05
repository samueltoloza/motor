"""S14 — validación del instrumento de GPU (Fase 6b, criterios A y B).

Un número de GPU sin validar es exactamente lo que produjo el 1,0055 de la Fase
6. Antes de publicar un solo `ms` hay que demostrar que el instrumento **puede
distinguir carga**, y demostrarlo con algo que **pueda fallar**.

Tres pruebas, todas pareadas dentro del mismo proceso alternando frame a frame
e invirtiendo el orden intra-par (Constitución §4.2):

- **Escala `N` contra `4N`.** El `ms` del pass debe crecer con la carga.
- **Control nulo `N` contra `N`.** Publica el ruido propio del instrumento. Si
  el cociente de 4× cae dentro del rango del nulo, el instrumento no discrimina
  y **ningún número de GPU de esta fase es publicable**.
- **Cotas de cordura.** `0 < ms` (caza el cero exacto y el periodo perdido) y,
  sobre la corrida completa, `ms <= K × periodo p50 de presentación observado`.
  **No hay cota per-frame contra la pared de CPU**: la GPU es asíncrona y
  encolada, un pass absorbe la espera de imagen del swapchain y puede abarcar
  más pared que el frame de CPU que lo encoló. El panel midió que esa cota, la
  del diseño original, la violaba el 2–3 % de los frames con el instrumento
  pasando su propia prueba de escala.

Y se drena, no se lee la foto: `gpu_timings` es una ranura única que se
sobrescribe. Se publica `descartadas`, que es el criterio B.

    uv run python benchmarks/s14_gpu.py [instancias_base] [frames] [rondas]
"""

import json
import math
import statistics
import sys
import time

import numpy as np

from engine.platform import Window, WindowConfig
from engine.render import cube_mesh, look_at, perspective
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ColorAttachment,
    CullMode,
    DepthAttachment,
    DepthState,
    IndexFormat,
    PipelineDesc,
    ShaderStage,
    TextureFormat,
    TextureUsage,
    VertexAttribute,
    VertexBufferLayout,
    VertexFormat,
    create_graphics_context,
)

# Con la salida redirigida, Windows decodifica en cp1252 y un "→" mata el
# script. Un benchmark que peta según a dónde escriba no mide nada.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _arg(i: int, defecto: int) -> int:
    """Argumento numérico `i`, o el valor por defecto.

    Con `int(sys.argv[i])` a secas, **importar este módulo desde pytest
    explota**: `sys.argv[1]` es la ruta del fichero de test. El veredicto de
    los criterios A y B vive aquí y tiene que poder importarse desde un test.
    """
    return int(sys.argv[i]) if len(sys.argv) > i and sys.argv[i].isdigit() else defecto


BASE = _arg(1, 20_000)
FRAMES = _arg(2, 240)
RONDAS = _arg(3, 3)
FACTOR = 4
WARMUP = 40
ANCHO, ALTO = 1280, 720

# -- las cotas del criterio A, y por qué cada una vale lo que vale ------------
#
# La revisión adversarial demostró que este criterio tenía LOS DOS DEFECTOS
# OPUESTOS A LA VEZ: fallaba sobre datos sanos y pasaba sobre datos corruptos.
#
# 1. FALLABA SOBRE DATOS SANOS. La cota iba contra `max(todas)`, una sola
#    muestra extrema. Medido en 18 corridas del script intacto en tres
#    sesiones, el máximo cruzaba el techo de 4,0 en la MITAD de ellas
#    (1,505 · 2,978 · 7,181 · 5,808 · 2,971 · 5,626 · 2,708 · 5,440 …), y en
#    3 de cada 4 fallos el máximo salía DEL PROPIO CONTROL NULO: 115,7 ms
#    contra su mediana de 1,75 (66× su mediana). Ese máximo no es un fallo del
#    instrumento: es la espera de imagen del swapchain absorbida dentro del
#    pass, que es exactamente lo que el diseño dice que NO hay que confundir
#    con un periodo mal leído. La cota va ahora contra la MEDIANA.
# 2. PASABA SOBRE DATOS CORRUPTOS. No había ninguna cota inferior: moviendo la
#    atribución de la muestra antes de `frame.finish()` —el off-by-one que el
#    comentario del bucle advierte— el instrumento se quedaba recuperando el
#    12 % de la señal (cociente 1,166–1,716 contra 3,2–4,4 sano) y el script
#    imprimía PASA en 3 de 3. El control nulo es CIEGO a eso por construcción:
#    con `a == b`, atribuir mal es inocuo.
#
# Los umbrales de abajo se fijan sobre rango medido, no sobre criterio:
COCIENTE_MIN = 2.5  # sano 3,14–4,41 en tres sesiones; atribución corrupta 1,17–1,72.
COCIENTE_MAX = 6.0  # techo laxo: un cociente > 6 con FACTOR=4 huele a contaminación.
NULO_TOLERANCIA = 0.10  # |nulo − 1|; sano 0,965–1,018, con carga inyectada 1,444–1,503.
K_CORDURA = 4.0  # ahora sobre la MEDIANA, donde el margen medido es de un orden.
# Un periodo de timestamp mal leído es multiplicativo sobre TODAS las muestras,
# así que la mediana lo caza igual de bien y sin falsos positivos. Y el caso
# concreto que se coló —el fallback devolviendo 1,0 ns— se caza mirando el
# periodo directamente, que es determinista, en vez de infiriéndolo de la cola.
PERIODO_NS_MIN, PERIODO_NS_MAX = 1.5, 1000.0

SHADER = """
struct Camera { view_proj: mat4x4f }
@group(0) @binding(0) var<uniform> cam: Camera;
struct VSIn {
    @location(0) pos: vec3f,
    @location(1) ipos: vec3f,
}
@vertex
fn vs(in: VSIn) -> @builtin(position) vec4f {
    return cam.view_proj * vec4f(in.pos * 0.35 + in.ipos, 1.0);
}
@fragment
fn fs() -> @location(0) vec4f { return vec4f(0.6, 0.75, 0.95, 1.0); }
"""


def veredicto(escala: list[dict], nulo: list[dict], periodo_ns: float) -> dict:
    """Decide los criterios A y B a partir de las rondas medidas.

    **Función pura, a propósito.** La revisión adversarial demostró que este
    veredicto tenía los dos defectos opuestos (pasaba con datos corruptos y
    fallaba con datos sanos) y que nada podía cazarlo, porque la lógica vivía
    enterrada en un script que exige ventana y GPU. Separada así, se le pueden
    dar números medidos —sanos y saboteados— desde un test que corre en CI sin
    hardware. Ver `tests/test_slice.py::TestVeredictoDeS14`.
    """
    ce = [r["cociente"] for r in escala]
    cn = [r["cociente"] for r in nulo]
    return {
        "cocientes_escala": ce,
        "cocientes_nulo": cn,
        "rangos_solapan": not (min(ce) > max(cn) or min(cn) > max(ce)),
        "ceros_exactos": sum(r["ceros_exactos"] for r in escala + nulo),
        "muestras_perdidas": sum(r["perdidas"] for r in escala + nulo),
        "timestamp_overflow": max(r["overflow"] for r in escala + nulo),
        "K_p50_max": max(r["K_p50"] for r in escala + nulo),
        "K_max_diagnostico": max(r["K_max_diagnostico"] for r in escala + nulo),
        # Las cotas INFERIORES, que es lo que faltaba: sin ellas el criterio
        # pasa con el instrumento recuperando el 12 % de la señal.
        "escala_en_banda": all(COCIENTE_MIN <= c <= COCIENTE_MAX for c in ce),
        "nulo_centrado": all(abs(c - 1.0) <= NULO_TOLERANCIA for c in cn),
        "periodo_ok": PERIODO_NS_MIN <= periodo_ns <= PERIODO_NS_MAX,
    }


def criterios(v: dict) -> tuple[bool, bool]:
    """`(A, B)` a partir del veredicto. También pura."""
    a = (
        (not v["rangos_solapan"])
        and v["ceros_exactos"] == 0
        and v["K_p50_max"] <= K_CORDURA
        and v["escala_en_banda"]
        and v["nulo_centrado"]
        and v["periodo_ok"]
    )
    b = v["muestras_perdidas"] == 0 and v["timestamp_overflow"] == 0
    return a, b


def _nube(n: int, rng) -> np.ndarray:
    lado = 60.0
    p = rng.uniform(-lado, lado, (n, 3)).astype(np.float32)
    return np.ascontiguousarray(p)


def _camara(aspecto: float, t: float) -> np.ndarray:
    ojo = np.array([95.0 * math.cos(t), 40.0, 95.0 * math.sin(t)], dtype=np.float32)
    vista = look_at(ojo, np.zeros(3, dtype=np.float32), np.array([0, 1, 0], dtype=np.float32))
    return np.ascontiguousarray(
        (vista @ perspective(math.radians(55.0), aspecto, 1.0, 500.0)).ravel()
    )


def main() -> None:
    rng = np.random.default_rng(11)
    malla = cube_mesh()
    with (
        Window(WindowConfig(title="S14 — instrumento de GPU", width=ANCHO, height=ALTO)) as win,
        create_graphics_context(win) as gfx,
    ):
        vb = gfx.create_buffer(data=malla.vertices.tobytes(), usage=BufferUsage.VERTEX)
        ib = gfx.create_buffer(data=malla.indices.tobytes(), usage=BufferUsage.INDEX)
        inst = gfx.create_buffer(data=_nube(BASE * FACTOR, rng).tobytes(), usage=BufferUsage.VERTEX)
        cam = np.zeros(16, dtype=np.float32)
        ub = gfx.create_buffer(size=cam.nbytes, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST)
        layout = BindGroupLayoutDesc(
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.VERTEX),
            )
        )
        grupo = gfx.create_bind_group(layout, (ub,))
        pipe = gfx.create_pipeline(
            PipelineDesc(
                shader_wgsl=SHADER,
                vertex_layouts=(
                    VertexBufferLayout(
                        stride=malla.vertices.shape[1] * 4,
                        attributes=(
                            VertexAttribute(location=0, format=VertexFormat.FLOAT32X3, offset=0),
                        ),
                    ),
                    VertexBufferLayout(
                        stride=12,
                        per_instance=True,
                        attributes=(
                            VertexAttribute(location=1, format=VertexFormat.FLOAT32X3, offset=0),
                        ),
                    ),
                ),
                bind_layouts=(layout,),
                color_formats=(gfx.surface_format,),
                depth=DepthState(),
                cull=CullMode.BACK,
                label="s14",
            )
        )
        z = gfx.create_texture(
            width=ANCHO,
            height=ALTO,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
        )

        def corre(a: int, b: int, etiqueta: str) -> dict:
            """Alterna `a` y `b` instancias frame a frame, invirtiendo el orden
            intra-par. La cámara es la MISMA función del índice de frame en las
            dos ramas: si dependiera de la rama, se mediría el encuadre."""
            gfx.drain_gpu_timings()
            base_perdidas = gfx.gpu_timings_dropped
            # Las ramas se indexan por RAMA ("a"/"b"), no por número de
            # instancias. Con `a == b` —que es justo el control nulo— indexar
            # por instancias hace que las dos ramas escriban en la MISMA lista y
            # el cociente sale exactamente 1,000: un control nulo comparándose
            # consigo mismo, que no controla nada y hace pasar el criterio A por
            # construcción. El 1,000 exacto era la delación.
            cuantas: dict[int, str] = {}
            ms: dict[str, list[float]] = {"a": [], "b": []}
            periodos: list[float] = []
            t_prev = time.perf_counter()
            for i in range(FRAMES + WARMUP):
                win.poll_events()
                # Orden invertido cada par: a,b,b,a,a,b,b,a...
                rama = "a" if (i % 4) in (0, 3) else "b"
                cual = a if rama == "a" else b
                cam[:] = _camara(ANCHO / ALTO, i * 0.01)
                frame = gfx.begin_frame()
                if frame is None:
                    continue
                gfx.write_buffer(ub, cam)
                paso = frame.render_pass(
                    colors=(ColorAttachment(target=frame.backbuffer),),
                    depth=DepthAttachment(texture=z),
                    label="carga",
                )
                paso.set_pipeline(pipe)
                paso.set_bind_group(0, grupo)
                paso.set_vertex_buffer(0, vb)
                paso.set_vertex_buffer(1, inst)
                paso.set_index_buffer(ib, IndexFormat.UINT32)
                paso.draw_indexed(len(malla.indices), instances=cual)
                paso.end()
                frame.finish()
                # DESPUÉS del finish: `last_frame_stats.frame_index` es el del
                # frame recién cerrado, que es el mismo que la RHI graba en la
                # muestra de timestamps. Leerlo antes atribuye cada medida al
                # frame anterior, o sea a la OTRA rama.
                if i >= WARMUP:
                    cuantas[gfx.last_frame_stats.frame_index] = rama
                ahora = time.perf_counter()
                if i >= WARMUP:
                    periodos.append((ahora - t_prev) * 1e3)
                t_prev = ahora
                # Solo cuentan las muestras atribuibles: `cuantas` únicamente
                # tiene los frames posteriores al warmup, así que el warmup se
                # filtra solo y sin comparar dos contadores distintos.
                for muestra in gfx.drain_gpu_timings():
                    n = cuantas.get(muestra.frame_index)
                    if n is not None:
                        ms[n].append(muestra.ms.get("carga", 0.0))
            for resto in gfx.drain_gpu_timings():
                n = cuantas.get(resto.frame_index)
                if n is not None:
                    ms[n].append(resto.ms.get("carga", 0.0))
            pa, pb = ms["a"], ms["b"]
            if not pa or not pb:
                raise RuntimeError(
                    f"{etiqueta}: una rama se quedó sin muestras ({len(pa)}/{len(pb)})"
                )
            ma, mb = statistics.median(pa), statistics.median(pb)
            todas = pa + pb
            periodo_p50 = statistics.median(periodos)
            return {
                "prueba": etiqueta,
                "n_a": len(pa),
                "n_b": len(pb),
                "p50_a_ms": round(ma, 4),
                "p50_b_ms": round(mb, 4),
                "cociente": round(mb / max(ma, 1e-9), 4),
                "max_ms": round(max(todas), 4),
                "min_ms": round(min(todas), 4),
                "ceros_exactos": sum(1 for x in todas if x <= 0.0),
                "periodo_presentacion_p50_ms": round(periodo_p50, 4),
                # K va contra la MEDIANA. El máximo se sigue publicando al lado
                # como diagnóstico —y su dispersión es de 4,8×— pero NO decide:
                # está dominado por la espera del swapchain, no por el reloj.
                "K_p50": round(statistics.median(todas) / max(periodo_p50, 1e-9), 4),
                "K_max_diagnostico": round(max(todas) / max(periodo_p50, 1e-9), 3),
                "perdidas": gfx.gpu_timings_dropped - base_perdidas,
                "overflow": gfx.last_frame_stats.timestamp_overflow,
            }

        escala = [corre(BASE, BASE * FACTOR, f"escala {FACTOR}x") for _ in range(RONDAS)]
        nulo = [corre(BASE, BASE, "control nulo") for _ in range(RONDAS)]
        # El periodo se lee del contexto, no se infiere de la cola: el fallback
        # de `_timestamp_period` devuelve 1,0 ns y con él los `ms` salen 52×
        # pequeños sin que ninguna cota superior lo note.
        periodo_ns = gfx.gpu_timestamp_period_ns

    v = veredicto(escala, nulo, periodo_ns)
    ce, cn = v["cocientes_escala"], v["cocientes_nulo"]
    solapa, ceros = v["rangos_solapan"], v["ceros_exactos"]
    perdidas, overflow = v["muestras_perdidas"], v["timestamp_overflow"]
    k_p50, k_max_diag = v["K_p50_max"], v["K_max_diagnostico"]
    escala_en_banda, nulo_centrado = v["escala_en_banda"], v["nulo_centrado"]
    periodo_ok = v["periodo_ok"]

    print(f"\nS14 · {BASE:,} instancias base · {FRAMES} frames × {RONDAS} rondas")
    for r in escala + nulo:
        print(
            f"  {r['prueba']:<12s} p50 {r['p50_a_ms']:7.3f} → {r['p50_b_ms']:7.3f} ms · "
            f"cociente {r['cociente']:6.3f} · n {r['n_a']}/{r['n_b']} · "
            f"perdidas {r['perdidas']} · K_p50 {r['K_p50']:.3f} "
            f"(max {r['K_max_diagnostico']:.2f})"
        )
    print(
        f"\ncociente {FACTOR}x : {min(ce):.3f}–{max(ce):.3f}  (banda exigida "
        f"{COCIENTE_MIN}–{COCIENTE_MAX}: {'SÍ' if escala_en_banda else 'NO'})"
    )
    print(
        f"control nulo: {min(cn):.3f}–{max(cn):.3f}  (|nulo−1| ≤ {NULO_TOLERANCIA}: "
        f"{'SÍ' if nulo_centrado else 'NO'})"
    )
    print(f"rangos {'SE SOLAPAN → el instrumento NO discrimina' if solapa else 'DISJUNTOS'}")
    print(
        f"cotas: {ceros} ceros exactos · K_p50 máximo {k_p50:.3f} (techo {K_CORDURA}) · "
        f"periodo {periodo_ns:.4f} ns ({'ok' if periodo_ok else 'FUERA DE RANGO'})"
    )
    print(
        f"  diagnóstico, NO criterio: K sobre el máximo = {k_max_diag:.2f} "
        f"(la cola es espera del swapchain, no el reloj)"
    )
    print(f"criterio B: {perdidas} muestras resueltas perdidas · overflow {overflow}")

    criterio_a, criterio_b = criterios(v)
    va, vb = "PASA" if criterio_a else "FALLA", "PASA" if criterio_b else "FALLA"
    print(f"CRITERIO A: {va} · CRITERIO B: {vb}")
    print(
        json.dumps(
            {
                "bench": "s14_gpu",
                "instancias_base": BASE,
                "factor": FACTOR,
                "frames": FRAMES,
                "rondas": RONDAS,
                "escala": escala,
                "nulo": nulo,
                "rangos_solapan": solapa,
                "ceros_exactos": ceros,
                "K_p50_max": k_p50,
                "K_techo": K_CORDURA,
                "K_max_diagnostico": k_max_diag,
                "cociente_banda": [COCIENTE_MIN, COCIENTE_MAX],
                "escala_en_banda": escala_en_banda,
                "nulo_centrado": nulo_centrado,
                "nulo_tolerancia": NULO_TOLERANCIA,
                "periodo_timestamp_ns": periodo_ns,
                "periodo_ok": periodo_ok,
                "muestras_perdidas": perdidas,
                "timestamp_overflow": overflow,
                "criterio_A": criterio_a,
                "criterio_B": criterio_b,
                "estado_termico": "no controlado; portatil pasivo",
            }
        )
    )


if __name__ == "__main__":
    main()
