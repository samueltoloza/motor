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

BASE = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else 20_000
FRAMES = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 240
RONDAS = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 3
FACTOR = 4
WARMUP = 40
ANCHO, ALTO = 1280, 720
K_CORDURA = 4.0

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
                "K_observado": round(max(todas) / max(periodo_p50, 1e-9), 3),
                "perdidas": gfx.gpu_timings_dropped - base_perdidas,
                "overflow": gfx.last_frame_stats.timestamp_overflow,
            }

        escala = [corre(BASE, BASE * FACTOR, f"escala {FACTOR}x") for _ in range(RONDAS)]
        nulo = [corre(BASE, BASE, "control nulo") for _ in range(RONDAS)]

    ce = [r["cociente"] for r in escala]
    cn = [r["cociente"] for r in nulo]
    solapa = not (min(ce) > max(cn) or min(cn) > max(ce))
    ceros = sum(r["ceros_exactos"] for r in escala + nulo)
    perdidas = sum(r["perdidas"] for r in escala + nulo)
    overflow = max(r["overflow"] for r in escala + nulo)
    k_max = max(r["K_observado"] for r in escala + nulo)

    print(f"\nS14 · {BASE:,} instancias base · {FRAMES} frames × {RONDAS} rondas")
    for r in escala + nulo:
        print(
            f"  {r['prueba']:<12s} p50 {r['p50_a_ms']:7.3f} → {r['p50_b_ms']:7.3f} ms · "
            f"cociente {r['cociente']:6.3f} · n {r['n_a']}/{r['n_b']} · "
            f"perdidas {r['perdidas']} · K {r['K_observado']:.2f}"
        )
    print(f"\ncociente {FACTOR}x : {min(ce):.3f}–{max(ce):.3f}")
    print(f"control nulo: {min(cn):.3f}–{max(cn):.3f}")
    print(f"rangos {'SE SOLAPAN → el instrumento NO discrimina' if solapa else 'DISJUNTOS'}")
    print(f"cotas: {ceros} ceros exactos · K máximo observado {k_max:.2f} (techo {K_CORDURA})")
    print(f"criterio B: {perdidas} muestras resueltas perdidas · overflow {overflow}")

    criterio_a = (not solapa) and ceros == 0 and k_max <= K_CORDURA
    criterio_b = perdidas == 0 and overflow == 0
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
                "K_max_observado": k_max,
                "K_techo": K_CORDURA,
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
