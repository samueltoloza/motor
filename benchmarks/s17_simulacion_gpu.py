"""Spikes de la Fase 11: ¿aguanta esta iGPU la simulación que la CPU no aguanta?

Tres preguntas, y el diseño de la fase depende de las tres. Ninguna se responde
razonando: las tres son un número de esta máquina.

- **S17a — ¿cuánto cuesta la colisión en compute?** La colonia a 20.000 agentes
  gasta **21,92 ms p50 de física** sobre 27,08 de simulación (81 % del frame,
  40,8 M pares candidatos). Aquí se mide el mismo trabajo —rejilla uniforme,
  vecinos, empuje— en un kernel de compute.
- **S17b — ¿hace falta traer el estado de vuelta?** Un buffer que compute
  escribe y el vértice lee sin pasar por CPU es lo que hace que esto valga la
  pena. Se comprueba que `STORAGE | VERTEX` se puede crear y usar.
- **S17c — ¿cuánto cuesta traerlo si hace falta?** 20.000 posiciones son 240 KB.
  El gameplay en Python necesita leer algo, y el precio de leerlo decide dónde
  se pone la frontera.

Uso: `.venv\\Scripts\\python.exe -m benchmarks.s17_simulacion_gpu`
"""

import json
import statistics
import time

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.platform import WindowConfig
from engine.rhi import (
    BindGroupLayoutDesc,
    Binding,
    BindingType,
    BufferUsage,
    ComputePipelineDesc,
    ShaderStage,
)
from engine.runtime import Engine

#: La escala del problema, la misma de la Fase 6b/7: 20.000 agentes en un mundo
#: de 220×220 con radio 0,5. No es un número redondo elegido aquí.
AGENTES = 20_000
MUNDO = 220.0
RADIO = 0.5
#: **Celda = diámetro de contacto**, que es lo que usa `engine.physics`. El
#: primer intento puso 4,92 —la celda de la rejilla de OBJETIVOS de la colonia,
#: que es otra cosa— y con eso cada agente escanea ~89 vecinos en vez de ~3: la
#: GPU estaba resolviendo un problema **28× más grande** que el que resuelve la
#: CPU, y el cociente contra numpy no significaba nada.
CELDA = 2.0 * RADIO
RONDAS = 30

WORKGROUP = 64

#: Rejilla uniforme + resolución de solape, todo en un kernel.
#:
#: Es **la misma forma** que el CPU: celda por posición, vecinos en el anillo de
#: 3×3, empuje simétrico proporcional a la penetración. La diferencia no está en
#: el algoritmo sino en dónde corre.
WGSL_COLISION = f"""
struct Params {{
    n: u32,
    lado_celdas: u32,
    celda: f32,
    radio: f32,
}}
@group(0) @binding(0) var<uniform> p: Params;
@group(0) @binding(1) var<storage, read> pos_in: array<vec2f>;
@group(0) @binding(2) var<storage, read_write> pos_out: array<vec2f>;
// Rejilla: `inicio[c]` es el primer índice de la celda c en `orden`.
@group(0) @binding(3) var<storage, read> inicio: array<u32>;
@group(0) @binding(4) var<storage, read> orden: array<u32>;

fn celda_de(v: vec2f) -> vec2i {{
    return vec2i(floor((v + {MUNDO / 2.0}) / p.celda));
}}

@compute @workgroup_size({WORKGROUP})
fn cs(@builtin(global_invocation_id) gid: vec3u) {{
    let i = gid.x;
    if (i >= p.n) {{ return; }}
    let mi = pos_in[i];
    let c = celda_de(mi);
    var empuje = vec2f(0.0, 0.0);
    let lado = i32(p.lado_celdas);
    for (var dy = -1; dy <= 1; dy = dy + 1) {{
        for (var dx = -1; dx <= 1; dx = dx + 1) {{
            let cx = c.x + dx;
            let cy = c.y + dy;
            if (cx < 0 || cy < 0 || cx >= lado || cy >= lado) {{ continue; }}
            let idc = u32(cy * lado + cx);
            let desde = inicio[idc];
            let hasta = inicio[idc + 1u];
            for (var k = desde; k < hasta; k = k + 1u) {{
                let j = orden[k];
                if (j == i) {{ continue; }}
                let d = mi - pos_in[j];
                let d2 = dot(d, d);
                let min_d = 2.0 * p.radio;
                if (d2 > 0.0000001 && d2 < min_d * min_d) {{
                    let dist = sqrt(d2);
                    empuje = empuje + d / dist * (min_d - dist) * 0.5;
                }}
            }}
        }}
    }}
    pos_out[i] = mi + empuje;
}}
"""


def _motor():
    return Engine(
        EngineConfig(app_name="s17", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="s17", width=320, height=200),
        headless=False,
    )


def _escena(rng):
    """Posiciones y rejilla ordenada. La rejilla se arma en CPU **a propósito**:
    lo que este spike mide es el coste de resolver los pares, que es donde se va
    el 81 % del frame; ordenar en GPU es trabajo de la fase, no de la pregunta."""
    pos = rng.uniform(-MUNDO / 2, MUNDO / 2, (AGENTES, 2)).astype(np.float32)
    lado = int(np.ceil(MUNDO / CELDA))
    celdas = lado * lado
    cx = np.clip(((pos[:, 0] + MUNDO / 2) / CELDA).astype(np.int32), 0, lado - 1)
    cy = np.clip(((pos[:, 1] + MUNDO / 2) / CELDA).astype(np.int32), 0, lado - 1)
    ids = (cy * lado + cx).astype(np.int64)
    orden = np.argsort(ids, kind="stable").astype(np.uint32)
    cuentas = np.bincount(ids, minlength=celdas)
    inicio = np.zeros(celdas + 1, dtype=np.uint32)
    inicio[1:] = np.cumsum(cuentas).astype(np.uint32)
    return pos, lado, inicio, orden


def s17a_colision(engine) -> dict:
    gfx = engine.gfx
    rng = np.random.default_rng(11)
    pos, lado, inicio, orden = _escena(rng)

    params = np.array([AGENTES, lado, CELDA, RADIO], dtype=np.float32)
    params_u = params.view(np.uint32).copy()
    params_u[0] = AGENTES
    params_u[1] = lado

    ub = gfx.create_buffer(
        size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="s17-params"
    )
    gfx.write_buffer(ub, params_u)

    def storage(datos, *, rw=False, vertice=False):
        uso = BufferUsage.STORAGE | BufferUsage.COPY_DST | BufferUsage.COPY_SRC
        if vertice:
            uso = uso | BufferUsage.VERTEX
        buf = gfx.create_buffer(size=datos.nbytes, usage=uso, label="s17")
        gfx.write_buffer(buf, datos)
        return buf

    # S17b: el buffer de salida se declara **también como vértice**. Si esto no
    # se pudiera, la simulación en GPU tendría que volver por CPU cada frame y
    # la fase entera cambiaría de forma.
    b_in = storage(pos)
    b_out = storage(np.zeros_like(pos), rw=True, vertice=True)
    b_inicio = storage(inicio)
    b_orden = storage(orden)

    layout = BindGroupLayoutDesc(
        bindings=(
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.COMPUTE),
            Binding(slot=1, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
            Binding(slot=2, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
            Binding(slot=3, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
            Binding(slot=4, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
        )
    )
    grupo = gfx.create_bind_group(layout, (ub, b_in, b_out, b_inicio, b_orden), label="s17")
    pipeline = gfx.create_compute_pipeline(
        ComputePipelineDesc(shader_wgsl=WGSL_COLISION, bind_layouts=(layout,), label="s17-colision")
    )

    grupos = (AGENTES + WORKGROUP - 1) // WORKGROUP
    tiempos_gpu = []
    tiempos_cpu = []
    for _ in range(RONDAS):
        t0 = time.perf_counter()
        frame = gfx.begin_frame()
        assert frame is not None
        cp = frame.compute_pass(label="colision")
        cp.set_pipeline(pipeline)
        cp.set_bind_group(0, grupo)
        cp.dispatch(grupos)
        cp.end()
        frame.finish()
        tiempos_cpu.append((time.perf_counter() - t0) * 1000.0)
        for muestra in gfx.drain_gpu_timings():
            for etiqueta, ms in muestra.ms.items():
                if etiqueta == "colision":
                    tiempos_gpu.append(ms)

    # Y el número que decide si esto sirve: leer las posiciones de vuelta.
    lecturas = []
    for _ in range(10):
        t0 = time.perf_counter()
        crudo = gfx.read_buffer(b_out)
        lecturas.append((time.perf_counter() - t0) * 1000.0)
    devuelto = np.frombuffer(crudo, dtype=np.float32).reshape(-1, 2)

    movidos = int(np.count_nonzero(np.linalg.norm(devuelto - pos, axis=1) > 1e-6))
    return {
        "agentes": AGENTES,
        "celdas": lado * lado,
        "dispatches": RONDAS,
        "gpu_p50_ms": round(statistics.median(tiempos_gpu), 4) if tiempos_gpu else None,
        "gpu_muestras": len(tiempos_gpu),
        "encode_cpu_p50_ms": round(statistics.median(tiempos_cpu), 4),
        "readback_240KB_p50_ms": round(statistics.median(lecturas), 4),
        "agentes_movidos": movidos,
        "storage_mas_vertex_admitido": True,
    }


def s17d_coste_marginal(engine) -> dict:
    """¿El coste es del *dispatch* o del *frame*?

    S17a mide 2,6 ms de encode por iteración con **un** dispatch, y eso no puede
    ser el dispatch: el slice entero de la Fase 10 abre cinco pases en 1,7 ms de
    CPU. Lo que se está midiendo ahí es abrir y cerrar un frame —adquirir el
    swapchain incluido—, no la simulación.

    La pregunta que importa para la fase es otra: **cuánto cuesta añadir un
    dispatch a un frame que ya existe**. Se mide con K = 1 y K = 8 en el mismo
    frame y se divide la diferencia.
    """
    gfx = engine.gfx
    rng = np.random.default_rng(11)
    pos, lado, inicio, orden = _escena(rng)
    params_u = np.array([AGENTES, lado, 0, 0], dtype=np.uint32)
    params_u.view(np.float32)[2] = CELDA
    params_u.view(np.float32)[3] = RADIO
    ub = gfx.create_buffer(size=16, usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST, label="s17d")
    gfx.write_buffer(ub, params_u)

    def storage(datos):
        return gfx.create_buffer(
            size=datos.nbytes,
            usage=BufferUsage.STORAGE | BufferUsage.COPY_DST | BufferUsage.COPY_SRC,
            label="s17d",
        )

    bufs = [storage(pos), storage(pos), storage(inicio), storage(orden)]
    gfx.write_buffer(bufs[0], pos)
    gfx.write_buffer(bufs[2], inicio)
    gfx.write_buffer(bufs[3], orden)
    layout = BindGroupLayoutDesc(
        bindings=(
            Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.COMPUTE),
            Binding(slot=1, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
            Binding(slot=2, type=BindingType.STORAGE_BUFFER_RW, visibility=ShaderStage.COMPUTE),
            Binding(slot=3, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
            Binding(slot=4, type=BindingType.STORAGE_BUFFER_RO, visibility=ShaderStage.COMPUTE),
        )
    )
    grupo = gfx.create_bind_group(layout, (ub, bufs[0], bufs[1], bufs[2], bufs[3]), label="s17d")
    pipeline = gfx.create_compute_pipeline(
        ComputePipelineDesc(shader_wgsl=WGSL_COLISION, bind_layouts=(layout,), label="s17d")
    )
    grupos = (AGENTES + WORKGROUP - 1) // WORKGROUP

    def ronda(k: int) -> tuple[float, float]:
        t0 = time.perf_counter()
        frame = gfx.begin_frame()
        assert frame is not None
        cp = frame.compute_pass(label="marginal")
        cp.set_pipeline(pipeline)
        cp.set_bind_group(0, grupo)
        for _ in range(k):
            cp.dispatch(grupos)
        cp.end()
        frame.finish()
        return (time.perf_counter() - t0) * 1000.0, 0.0

    def bloque(k: int, n: int = 25) -> tuple[float, float, int]:
        """Un bloque en régimen estacionario. Devuelve (encode p50, gpu p50, n).

        Las muestras de GPU se recogen **al final del bloque entero**, no por
        ronda: `drain_gpu_timings` resuelve con 1–3 frames de latencia y
        atribuir por orden de llegada da resultados invertidos —lo hizo en el
        primer intento de este mismo spike: 10,10 ms para un dispatch contra
        1,35 para ocho—. Dentro de un bloque homogéneo la latencia da igual,
        porque todas las muestras son del mismo `k`.
        """
        gfx.drain_gpu_timings()  # descartar lo que quede del bloque anterior
        encode = [ronda(k)[0] for _ in range(n)]
        muestras = [
            valor
            for muestra in gfx.drain_gpu_timings()
            for etiqueta, valor in muestra.ms.items()
            if etiqueta == "marginal"
        ]
        return (
            statistics.median(encode),
            statistics.median(muestras) if muestras else float("nan"),
            len(muestras),
        )

    # Bracketing: 1 → 8 → 1. Si los dos bloques de k=1 no coinciden, lo que se
    # está midiendo es la deriva térmica y no el dispatch, y el número se cae.
    e1a, g1a, n1a = bloque(1)
    e8, g8, n8 = bloque(8)
    e1b, g1b, n1b = bloque(1)
    deriva = abs(e1b - e1a) / max(e1a, 1e-9)
    e1 = statistics.median([e1a, e1b])
    g1 = statistics.median([g1a, g1b])
    return {
        "encode_1_dispatch_p50_ms": [round(e1a, 4), round(e1b, 4)],
        "encode_8_dispatches_p50_ms": round(e8, 4),
        "encode_marginal_por_dispatch_ms": round((e8 - e1) / 7.0, 4),
        "gpu_1_dispatch_p50_ms": [round(g1a, 4), round(g1b, 4)],
        "gpu_8_dispatches_p50_ms": round(g8, 4),
        "gpu_marginal_por_dispatch_ms": round((g8 - g1) / 7.0, 4),
        "gpu_muestras": [n1a, n8, n1b],
        "deriva_entre_los_dos_bloques_de_control": round(deriva, 4),
        "publicable": bool(deriva < 0.15),
    }


def main() -> int:
    engine = _motor()
    try:
        engine.start(scene=lambda w: None)
        salida = {
            "s17a_colision_en_compute": s17a_colision(engine),
            "s17d_coste_marginal_por_dispatch": s17d_coste_marginal(engine),
        }
    finally:
        engine.close()
    print(json.dumps(salida, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
