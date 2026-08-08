"""Arnés del slice completo: corre la escena y publica los once observables.

Se invoca con `python -m games.gargantua --completo`. No mide criterios —cada
subsistema tiene el suyo en `tests/`— sino que **demuestra que corren juntos** y
deja los contadores de todos en un solo artefacto, que es lo que el informe de
la fase necesita citar.
"""

import time

import numpy as np

from engine.core import EngineConfig, GcPolicy, RunMode
from engine.platform import WindowConfig
from engine.runtime import Engine
from games.gargantua import completo


def correr(*, ancho: int, alto: int, frames: int, fraccion: float = 0.6) -> dict:
    engine = Engine(
        EngineConfig(app_name="gargantua-completo", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
        window_config=WindowConfig(title="Gargantua — slice completo", width=ancho, height=alto),
        headless=False,
        scene_hdr=True,
        scene_clear=(0.0, 0.0, 0.0, 1.0),
    )
    escena = completo.armar_slice(engine, ancho=ancho, alto=alto, fraccion=fraccion)
    engine.start(scene=lambda world: escena.poblar(world, n=12))
    # El flujo se abre DESPUÉS del arranque: antes, la compilación de pipelines
    # y la tabla BRDF se contarían como underruns del frame loop (ADR-0007 §4).
    escena.arrancar_audio()

    candidatos = [(fx, fy) for fx in (0.72, 0.28, 0.62, 0.38, 0.5) for fy in (0.5, 0.38, 0.62)]
    cpu: list[float] = []
    try:
        for i in range(frames):
            escena.avanzar(engine, 1 / 60)
            t0 = time.perf_counter()
            stats = engine.step(1 / 60, tick=True)
            cpu.append(stats.python_total_ms)
            # **Una consulta por frame, no quince.** `pick_id` es bloqueante
            # —abre su frame y lee de vuelta— y encadenar varias en el mismo
            # frame vacía el anillo de audio: medido, 18 de 296 bloques (6,1 %)
            # tanteando una rejilla de golpe, contra 2 de 282 (0,7 %) con una
            # sola. Es la deuda declarada del subsistema 2 —lectura asíncrona
            # con anillo— vista desde el otro lado.
            if i >= frames // 2 and escena.seleccion is None and candidatos:
                fx, fy = candidatos.pop(0)
                x, y = ancho * fx, alto * fy
                if escena.picking.pick_id(int(x), int(y))[0]:
                    escena.clic(engine, x, y)
            _ = t0
        gpu = {}
        for muestra in engine.gfx.drain_gpu_timings():
            for etiqueta, ms in muestra.ms.items():
                gpu.setdefault(etiqueta, []).append(ms)
        salida = {
            "demo": "gargantua-completo",
            "frames": frames,
            "resolucion": f"{ancho}x{alto}",
            "pases_declarados": [list(p) for p in engine.declared_passes],
            "pases_ejecutados": [list(p) for p in engine.executed_passes],
            "python_total_p50_ms": float(np.median(cpu)),
            "python_total_p99_ms": float(np.percentile(cpu, 99)),
            "gpu_p50_por_pase_ms": {k: float(np.median(v)) for k, v in sorted(gpu.items())},
            "gpu_timestamp_overflow": engine.gfx.gpu_timestamp_overflow,
            "gpu_timings_dropped": engine.gfx.gpu_timings_dropped,
            "subsistemas": {
                "0_pases": len(engine.executed_passes),
                "1_compute_y_2_picking": {
                    "draws": escena.picking.draws,
                    "seleccion": escena.seleccion,
                    "ids_no_vacios": int(np.count_nonzero(escena.picking.read_ids())),
                },
                "3_ui": {"widgets": len(escena.ui), "instancias_hud": escena.hud.instances},
                "4_audio": {
                    "bloques_mezclados": escena.mezclador.bloques_mezclados,
                    "bloques_consumidos": escena.audio.bloques_consumidos,
                    "underruns": escena.audio.underruns,
                    "profundidad_anillo": escena.anillo.profundidad,
                    "voces_activas": escena.mezclador.voces_activas,
                    "azimut_grados": round(float(escena.voz.azimut), 4),
                },
                "5_guardado": {"checksum": escena.guardar(engine.world, "partida.mw")},
                "6_sombras": {
                    "draws": escena.sombra.draws,
                    "activa": escena.malla.shadow.enabled,
                    "mapa": escena.malla.shadow.size,
                },
                "7_pbr": {"activo": escena.malla.pbr is not None},
                "8_post_hdr": {
                    "formato_escena": engine.scene_target.format.name,
                    "max_hdr": float(
                        np.asarray(engine.scene_target.read()[:, :, :3], dtype=np.float64).max()
                    ),
                },
                "9_raymarcher": {
                    "nativo": f"{escena.raymarch.target.width}x{escena.raymarch.target.height}",
                    "formato": escena.raymarch.target.format.name,
                },
                "10_iluminacion": {
                    "luces": escena.malla.lights.count,
                    "ambiente": [round(v, 4) for v in escena.malla.lights.ambient],
                },
            },
        }
    finally:
        escena.cerrar()
        engine.close()
    return salida
