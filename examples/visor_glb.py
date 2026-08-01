"""Demo de Fase 5b — un `.glb` de disco en pantalla, con cámara y hot reload.

Lo que esta demo demuestra y ninguna anterior podía:

1. La malla **viene de un fichero**, no de código. Se cocina la primera vez y
   se carga con ``memmap`` las siguientes.
2. Hay **dos mallas distintas** a la vez, agrupadas por arquetipo. Fíjate en
   ``draws``: son 2, no 2.000. El eje es «draws de orden O(assets)».
3. **Te mueves**: WASD para desplazarte, Q/E para subir y bajar, ratón derecho
   pulsado para mirar, Shift para correr.
4. **Editas el .glb con el juego corriendo** y aparece solo. Prueba a ejecutar
   con ``--editar`` y verás cómo la geometría cambia sin reiniciar.

Uso::

    uv run python examples/visor_glb.py
    uv run python examples/visor_glb.py --editar     # se modifica solo, para verlo
    uv run python examples/visor_glb.py --headless   # mide sin ventana
"""

import gc
import json
import math
import struct
import sys
import time
from pathlib import Path

import numpy as np

from engine.core import EngineConfig, FrameStats, GcPolicy, RunMode, configure_logging
from engine.ecs import World, component, f32, system, tag
from engine.platform import Key, WindowConfig
from engine.render import FlyCamera, InstancedMeshFeature, MeshGroup
from engine.runtime import Engine

HEADLESS = "--headless" in sys.argv
AUTO_EDITA = "--editar" in sys.argv
_ARG_FRAMES = [a for a in sys.argv[1:] if a.isdigit()]
N_FRAMES = int(_ARG_FRAMES[0]) if _ARG_FRAMES else (400 if HEADLESS else 100_000)
WARMUP = 30
PROYECTO = Path(__file__).resolve().parent / "_visor"


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Giro:
    velocidad: f32


@tag
class Cubo: ...


@tag
class Piramide: ...


@system(
    queries=[dict(comps=(Pos, Giro), write=(Pos,))],
    reads=(Pos, Giro),
    writes=(Pos,),
)
def orbitar(ctx) -> None:
    """Mueve las entidades en círculo. Existe para que la escena esté viva
    mientras se recarga la malla: así se ve que el ECS no se entera."""
    for pos, giro in ctx.queries[0]:
        radio = np.hypot(pos.xyz[:, 0], pos.xyz[:, 2])
        angulo = np.arctan2(pos.xyz[:, 2], pos.xyz[:, 0]) + giro.velocidad * ctx.dt
        pos.xyz[:, 0] = radio * np.cos(angulo)
        pos.xyz[:, 2] = radio * np.sin(angulo)


# --------------------------------------------------------------- assets


def _glb(vertices: np.ndarray, indices: np.ndarray) -> bytes:
    """Empaqueta posiciones+normales e índices en un .glb 2.0 mínimo."""
    pos = np.ascontiguousarray(vertices[:, :3], dtype=np.float32)
    nrm = np.ascontiguousarray(vertices[:, 3:], dtype=np.float32)
    idx = np.ascontiguousarray(indices, dtype=np.uint32)
    blob = pos.tobytes() + nrm.tobytes() + idx.tobytes()
    blob += b"\x00" * (-len(blob) % 4)
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": pos.nbytes},
            {"buffer": 0, "byteOffset": pos.nbytes, "byteLength": nrm.nbytes},
            {"buffer": 0, "byteOffset": pos.nbytes + nrm.nbytes, "byteLength": idx.nbytes},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(pos), "type": "VEC3"},
            {"bufferView": 1, "componentType": 5126, "count": len(nrm), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5125, "count": len(idx), "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2}]}],
    }
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(js), b"JSON")
        + js
        + struct.pack("<I4s", len(blob), b"BIN\x00")
        + blob
    )


def cubo_glb(lado: float = 1.0) -> bytes:
    h = lado / 2
    caras = [
        ((0, 0, 1), [(-h, -h, h), (h, -h, h), (h, h, h), (-h, h, h)]),
        ((0, 0, -1), [(h, -h, -h), (-h, -h, -h), (-h, h, -h), (h, h, -h)]),
        ((1, 0, 0), [(h, -h, h), (h, -h, -h), (h, h, -h), (h, h, h)]),
        ((-1, 0, 0), [(-h, -h, -h), (-h, -h, h), (-h, h, h), (-h, h, -h)]),
        ((0, 1, 0), [(-h, h, h), (h, h, h), (h, h, -h), (-h, h, -h)]),
        ((0, -1, 0), [(-h, -h, -h), (h, -h, -h), (h, -h, h), (-h, -h, h)]),
    ]
    v = np.zeros((24, 6), dtype=np.float32)
    idx = np.zeros(36, dtype=np.uint32)
    for f, (normal, esquinas) in enumerate(caras):
        for k, esquina in enumerate(esquinas):
            v[f * 4 + k, :3] = esquina
            v[f * 4 + k, 3:] = normal
        b = f * 4
        idx[f * 6 : f * 6 + 6] = [b, b + 1, b + 2, b, b + 2, b + 3]
    return _glb(v, idx)


def piramide_glb(lados: int = 4, altura: float = 1.2) -> bytes:
    """Pirámide de N lados. Cambiar N cambia la geometría: es lo que se edita
    en caliente para ver el efecto sin reiniciar."""
    v, idx = [], []
    cima = (0.0, altura / 2, 0.0)
    for i in range(lados):
        a0 = 2 * math.pi * i / lados
        a1 = 2 * math.pi * (i + 1) / lados
        p0 = (math.cos(a0) * 0.6, -altura / 2, math.sin(a0) * 0.6)
        p1 = (math.cos(a1) * 0.6, -altura / 2, math.sin(a1) * 0.6)
        n = np.cross(np.subtract(p1, p0), np.subtract(cima, p0))
        n = n / (np.linalg.norm(n) or 1.0)
        base = len(v)
        v.extend([*p, *n] for p in (p0, p1, cima))
        idx += [base, base + 1, base + 2]
    return _glb(np.array(v, dtype=np.float32), np.array(idx, dtype=np.uint32))


def escena(world: World) -> None:
    rng = np.random.default_rng(7)
    for etiqueta, radio in ((Cubo(), 4.0), (Piramide(), 7.0)):
        n = 24
        angulos = np.linspace(0, 2 * np.pi, n, endpoint=False, dtype=np.float32)
        xyz = np.zeros((n, 3), dtype=np.float32)
        xyz[:, 0] = radio * np.cos(angulos)
        xyz[:, 1] = rng.uniform(-1.5, 1.5, n)
        xyz[:, 2] = radio * np.sin(angulos)
        world.spawn_batch(n, Pos(xyz=xyz), Giro(velocidad=0.4 if radio < 5 else -0.25), etiqueta)


def main() -> dict[str, object]:
    configure_logging()
    PROYECTO.mkdir(exist_ok=True)
    (PROYECTO / "assets").mkdir(exist_ok=True)
    cubo = PROYECTO / "assets" / "cubo.glb"
    piramide = PROYECTO / "assets" / "piramide.glb"
    cubo.write_bytes(cubo_glb())
    if not piramide.is_file():
        piramide.write_bytes(piramide_glb(4))

    engine = Engine(
        EngineConfig(app_name="visor-glb", mode=RunMode.DEV, gc_policy=GcPolicy.ENGINE),
        window_config=None
        if HEADLESS
        else WindowConfig(title="Motor — Fase 5b: .glb en pantalla", width=1280, height=720),
        headless=HEADLESS,
        assets_root=PROYECTO,
    )
    engine.add_system(orbitar)

    feature = None
    camara = FlyCamera(position=(0.0, 3.0, 14.0), pitch=math.radians(-10.0))
    handles = []
    try:
        engine.assets.start()
        h_cubo = engine.assets.load("assets/cubo.glb")
        h_pir = engine.assets.load("assets/piramide.glb")
        handles = [h_cubo, h_pir]

        if not HEADLESS:
            feature = InstancedMeshFeature(
                engine.gfx,
                [MeshGroup(mesh=h_cubo, tag=Cubo), MeshGroup(mesh=h_pir, tag=Piramide)],
                Pos,
            )
            engine.add_feature(feature)

        engine.start(scene=escena)
        # Espera de carga INICIAL, fuera del bucle. Es el único uso legítimo de
        # wait_until_ready: bloquea, así que jamás dentro del frame. Sin ella,
        # en headless el bucle entero (400 frames en ~16 ms de reloj) termina
        # antes de que el IOThread acabe de cocinar, y no se mediría nada.
        for h in handles:
            engine.assets.wait_until_ready(h)
            engine.assets.watch(h)  # vigila los dos: la recarga es automática

        sim = FrameStats(capacity=N_FRAMES)
        total = FrameStats(capacity=N_FRAMES)
        entrada = FrameStats(capacity=N_FRAMES)
        assets = FrameStats(capacity=N_FRAMES)
        recargas_vistas = 0
        proxima_edicion = time.perf_counter() + 2.0
        lados = 4

        while engine.app.clock.frame_index < N_FRAMES:
            if engine.window is not None and engine.window.should_close:
                break
            dt = engine.app.clock.tick()
            if not HEADLESS:
                estado = engine.input.state
                if estado.pressed(Key.ESCAPE):
                    break
                camara.update(estado, min(dt, 1 / 30))
                w, h = engine.window.framebuffer_size
                feature.set_camera(camara.view_proj(max(w, 1) / max(h, 1)))

            # Edición automática: reescribe la pirámide cada 2 s con otro
            # número de lados. Es lo que un humano haría en Blender.
            if AUTO_EDITA and time.perf_counter() >= proxima_edicion:
                lados = 3 + (lados - 2) % 6
                piramide.write_bytes(piramide_glb(lados))
                proxima_edicion = time.perf_counter() + 2.0

            fase = engine.step(min(dt, 1 / 30))
            if engine.app.clock.frame_index > WARMUP:
                sim.record(fase.sim_ms / 1e3)
                total.record(fase.python_total_ms / 1e3)
                entrada.record(fase.input_ms / 1e3)
                assets.record(fase.assets_ms / 1e3)
            recargas_vistas = engine.assets.stats().reloads

        ultimo = engine.last_frame
        rhi = None if HEADLESS else engine.gfx.last_frame_stats
        estado_assets = engine.assets.stats()
        gc_activo = gc.isenabled()
        indices = feature.index_counts if feature is not None else ()
        instancias_grupo = feature.instances_by_group if feature is not None else ()
        subidas = feature.mesh_uploads if feature is not None else 0
        listos = [h.state.value for h in handles]
    finally:
        engine.close()

    return {
        "demo": "visor_glb",
        "modo": "headless" if HEADLESS else "ventana",
        "frames": N_FRAMES,
        "assets": listos,
        "draws": None if rhi is None else rhi.draws,
        "instancias_por_grupo": list(instancias_grupo),
        "indices_por_grupo": list(indices),
        # Del feature, no de last_frame: si el último frame no llegó a
        # renderizar —begin_frame() devuelve None cuando la superficie no es
        # presentable, p.ej. al cerrar la ventana— sus stats valen 0 y parecería
        # que no se dibujó nada en toda la corrida.
        "instancias": sum(instancias_grupo),
        "instancias_ultimo_frame": ultimo.instances,
        "sim_p50_ms": round(sim.p50_ms, 3),
        # None en headless, igual que `draws`: sin ventana no hay bombeo de
        # eventos ni consolidación, así que `input_ms` vale 0.0 **por
        # construcción**, no por ser barato. Publicarlo como número lo hace
        # indistinguible de una medición legítima — y la norma del proyecto es
        # medir CPU con --headless.
        "input_p50_ms": None if HEADLESS else round(entrada.p50_ms, 4),
        "input_p99_ms": None if HEADLESS else round(entrada.p99_ms, 4),
        "assets_p50_ms": round(assets.p50_ms, 4),
        "assets_p99_ms": round(assets.p99_ms, 4),
        "python_total_p50_ms": round(total.p50_ms, 3),
        "python_total_p99_ms": round(total.p99_ms, 3),
        "recargas": recargas_vistas,
        # Prueba de que la RECARGA llegó a la GPU: el recuento de índices final
        # puede coincidir con el inicial por casualidad (el ciclo de lados
        # vuelve a empezar), pero este contador solo sube cuando la feature
        # detecta una versión nueva y recrea sus buffers.
        "subidas_de_malla": subidas,
        "bytes_cargados": estado_assets.bytes_loaded,
        "gc_ciclico_activo_durante_medicion": gc_activo,
    }


if __name__ == "__main__":
    r = main()
    print(
        f"visor_glb · {r['modo']} · assets {r['assets']} · draws {r['draws']} "
        f"para {r['instancias']} instancias {r['instancias_por_grupo']}"
    )
    print(
        f"  sim {r['sim_p50_ms']} ms · entrada p50 {r['input_p50_ms']} / p99 {r['input_p99_ms']} ms"
        f" · assets p50 {r['assets_p50_ms']} / p99 {r['assets_p99_ms']} ms"
    )
    print(
        f"  total Python p50 {r['python_total_p50_ms']} / p99 {r['python_total_p99_ms']} ms"
        f" · recargas {r['recargas']} · subidas de malla a GPU {r['subidas_de_malla']}"
    )
    print(json.dumps(r))
