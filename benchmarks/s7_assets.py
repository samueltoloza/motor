"""Spike S7 — coste del sistema de assets en el frame (Fase 5a).

Mide las tres cosas que deciden si esta fase cumple:

1. **Cocinado vs carga**: el eje del diseño es que cocinar es caro pero
   ocurre una vez, y cargar es barato porque no decodifica nada.
2. **Coste de `poll()` con un asset grande vigilado**: el panel de revisión
   midió hasta 101 ms de peor sondeo cuando el vigilante hasheaba en el hilo
   del frame. Tras moverlo al IOThread, esto lo comprueba.
3. **Latencia de recarga en caliente**: el criterio de la fase.

JSON en la última línea.
"""

import json
import statistics
import struct
import tempfile
import time
from pathlib import Path

import numpy as np

from engine.assets import AssetServer, import_glb, read_mesh, write_mesh

POLLS = 200
RECARGAS = 15


def make_glb(n_quads: int) -> bytes:
    """Genera un .glb 2.0 con n_quads quads (2 triángulos cada uno)."""
    idx_all, pos_all, nrm_all = [], [], []
    for i in range(n_quads):
        base = len(pos_all)
        x = float(i % 512)
        y = float(i // 512)
        pos_all += [(x, y, 0.0), (x + 1, y, 0.0), (x + 1, y + 1, 0.0), (x, y + 1, 0.0)]
        nrm_all += [(0.0, 0.0, 1.0)] * 4
        idx_all += [base, base + 1, base + 2, base, base + 2, base + 3]

    pos = np.array(pos_all, dtype=np.float32)
    nrm = np.array(nrm_all, dtype=np.float32)
    idx = np.array(idx_all, dtype=np.uint32)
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


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    resultados: dict[str, object] = {"spike": "S7"}

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        (root / "assets").mkdir()
        glb = root / "assets" / "grande.glb"
        datos = make_glb(120_000)  # ~240k triángulos
        glb.write_bytes(datos)
        resultados["glb_mib"] = round(len(datos) / 1048576, 2)

        # --- 1. cocinar vs cargar -------------------------------------
        t0 = time.perf_counter()
        malla = import_glb(datos)
        cocinar_ms = (time.perf_counter() - t0) * 1e3
        destino = root / "grande.mmesh"
        t0 = time.perf_counter()
        write_mesh(destino, malla)
        escribir_ms = (time.perf_counter() - t0) * 1e3

        cargas = []
        for _ in range(20):
            t0 = time.perf_counter()
            leida = read_mesh(destino, mmap=True)
            _ = leida.vertices[0, 0]  # fuerza la primera página
            cargas.append((time.perf_counter() - t0) * 1e3)
            del leida
        resultados.update(
            triangulos=malla.triangle_count,
            cocinar_glb_ms=round(cocinar_ms, 2),
            escribir_mmesh_ms=round(escribir_ms, 2),
            cargar_mmesh_p50_ms=round(statistics.median(cargas), 3),
            ventaja_carga_sobre_cocinado=round(cocinar_ms / statistics.median(cargas), 1),
        )

        # --- 2. coste de poll() con un asset grande vigilado -----------
        server = AssetServer(root)
        server.start()
        try:
            handle = server.load("assets/grande.glb")
            server.wait_until_ready(handle)
            server.watch(handle)
            muestras = []
            for _ in range(POLLS):
                t0 = time.perf_counter()
                server.poll(budget_ms=0.5)
                muestras.append((time.perf_counter() - t0) * 1e3)
                time.sleep(0.001)
            ordenadas = sorted(muestras)
            resultados.update(
                poll_p50_ms=round(statistics.median(muestras), 4),
                poll_p99_ms=round(ordenadas[int(0.99 * len(ordenadas)) - 1], 4),
                poll_max_ms=round(ordenadas[-1], 4),
                polls_sobre_presupuesto=sum(1 for m in muestras if m > 0.5),
                polls=POLLS,
            )

            # --- 3. latencia de recarga en caliente ------------------
            # RECARGAS >= 15: con n=3 no hay p99 ni dispersión que publicar, y
            # Constitución §4.3 dice que sin dispersión no hay medición. El
            # panel de 5b lo señaló como incumplimiento de la propia barra.
            latencias = []
            for i in range(RECARGAS):
                _, version = handle.snapshot()
                glb.write_bytes(make_glb(120_000 + (i + 1) * 5_000))
                t0 = time.perf_counter()
                for _ in range(4000):
                    server.poll(budget_ms=5.0)
                    _, nueva = handle.snapshot()
                    if nueva > version:
                        latencias.append((time.perf_counter() - t0) * 1e3)
                        break
                    time.sleep(0.001)
            ordenadas_r = sorted(latencias)
            resultados.update(
                recargas=len(latencias),
                recarga_p50_ms=round(statistics.median(latencias), 1) if latencias else None,
                recarga_p90_ms=round(ordenadas_r[int(0.9 * len(ordenadas_r))], 1)
                if latencias
                else None,
                recarga_min_ms=round(min(latencias), 1) if latencias else None,
                recarga_max_ms=round(max(latencias), 1) if latencias else None,
                criterio_1s_cumplido=bool(latencias) and max(latencias) <= 1000.0,
            )
        finally:
            server.stop()
    return resultados


if __name__ == "__main__":
    r = main()
    print(
        f"S7 · glb de {r['glb_mib']} MiB ({r['triangulos']:,} triángulos): "
        f"cocinar {r['cocinar_glb_ms']} ms vs cargar {r['cargar_mmesh_p50_ms']} ms "
        f"({r['ventaja_carga_sobre_cocinado']}x)"
    )
    print(
        f"  poll() con asset vigilado: p50 {r['poll_p50_ms']} ms · max {r['poll_max_ms']} ms · "
        f"{r['polls_sobre_presupuesto']}/{r['polls']} sobre el presupuesto de 0,5 ms"
    )
    print(
        f"  recarga en caliente ({r['recargas']} muestras): p50 {r['recarga_p50_ms']} ms · "
        f"p90 {r['recarga_p90_ms']} · rango {r['recarga_min_ms']}–{r['recarga_max_ms']} ms "
        f"(criterio 1 s: {'CUMPLIDO' if r['criterio_1s_cumplido'] else 'NO'})"
    )
    print(json.dumps(r))
