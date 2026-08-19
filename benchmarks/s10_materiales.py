"""Spike S10 — materiales de punta a punta (Fase 5c, criterios 2, 3 y 4).

S9 midió el **cocinado** de una imagen aislada. Esto mide el sistema entero, que
es donde el diseño se juega sus criterios de salida:

1. **Recarga en caliente de textura punta a punta** (criterio 2), con el
   ``AssetServer`` real y el formato declarado, sobre ≥15 muestras — el arnés de
   5a medía con n=3, por debajo de la barra del propio proyecto.
2. **RSS pico del proceso** (criterio 3), no suma de téxeles. El panel midió que
   el RSS real puede ser 2× los téxeles porque la piscina de staging se retiene
   cuando las subidas se agrupan en un submit.
3. **Factor de compresión conseguido** (criterio 4), sobre el fichero cocinado
   de verdad.
4. **Cuántas veces se hashea el fuente por recarga.** El panel publicó «4–5» y
   lo declaró deuda de 5a que 5c cobra. Aquí se cuenta en vez de suponerse.

Constitución §4: dispersión publicada y **estado térmico declarado**. JSON en la
última línea.
"""

import contextlib
import gc
import json
import statistics
import struct
import tempfile
import time
import zlib
from pathlib import Path

import numpy as np

from engine.assets import database, server
from engine.assets.images import decode_image, generate_mips, write_texture_asset
from engine.assets.server import AssetServer

#: **Puerta por absoluto de tiempo, declarada** (Fase 16, P8). La destapo ampliar
#: el barrido del descubridor a la palabra «CUMPLE»: llevaba aqui desde que se
#: escribio el banco y quedaba fuera del registro por vocabulario.
#: **Salida decidida en la Fase 17 (P7): RATIFICADA**, con su margen medido en
#: `tests/test_publicabilidad.ABSOLUTOS_HEREDADOS`.
UMBRAL_CADENA_MS = 1000.0

#: Lo que este banco compara (N1). Ver `benchmarks/m56_diff.py`.
PUERTAS = {
    "cadena_1s": {
        "magnitud": "tiempo",
        "denominador": None,
        "umbral": 1000.0,
        "constante": "UMBRAL_CADENA_MS",
    }
}


LADO = 512
MUESTRAS = 15


def contenido(lado: int, semilla: int) -> np.ndarray:
    """Fotográfico, no ruido plano: el filtro que elige un codificador real
    depende del contenido, y con ruido puro saldría siempre el mismo."""
    y, x = np.mgrid[0:lado, 0:lado].astype(np.float32)
    rng = np.random.default_rng(semilla)
    base = (
        128
        + 60 * np.sin(x / 37.0 + semilla)
        + 40 * np.cos(y / 23.0)
        + 20 * np.sin((x + y) / 11.0)
        + rng.normal(0, 6, (lado, lado))
    )
    img = np.empty((lado, lado, 4), dtype=np.uint8)
    img[..., 0] = np.clip(base, 0, 255)
    img[..., 1] = np.clip(base * 0.8 + 30, 0, 255)
    img[..., 2] = np.clip(base * 0.6 + 60, 0, 255)
    img[..., 3] = 255
    return img


def tga(rgba: np.ndarray) -> bytes:
    alto, ancho = rgba.shape[:2]
    cuerpo = rgba[..., [2, 1, 0, 3]].copy()
    return struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, ancho, alto, 32, 0x20) + (
        cuerpo.tobytes()
    )


def png(rgba: np.ndarray) -> bytes:
    """PNG con filtro Average, que es el que la heurística de libpng elige en
    2.047 de 2.048 filas de contenido fotográfico."""

    def trozo(tipo: bytes, cuerpo: bytes) -> bytes:
        return (
            struct.pack(">I", len(cuerpo))
            + tipo
            + cuerpo
            + struct.pack(">I", zlib.crc32(tipo + cuerpo) & 0xFFFFFFFF)
        )

    alto, ancho = rgba.shape[:2]
    lineas = bytearray()
    anterior = np.zeros(ancho * 4, dtype=np.int16)
    for y in range(alto):
        cruda = rgba[y].reshape(-1).astype(np.int16)
        izq = np.concatenate([np.zeros(4, np.int16), cruda[:-4]])
        lineas.append(3)
        lineas += ((cruda - ((izq + anterior) >> 1)) & 0xFF).astype(np.uint8).tobytes()
        anterior = cruda
    return (
        b"\x89PNG\r\n\x1a\n"
        + trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 6, 0, 0, 0))
        + trozo(b"IDAT", zlib.compress(bytes(lineas)))
        + trozo(b"IEND", b"")
    )


def rss_mib() -> float:
    try:
        import psutil

        return psutil.Process().memory_info().rss / 1048576
    except Exception:
        return float("nan")


class _ContadorDeHash:
    """Envuelve ``content_hash`` para contar llamadas y bytes leídos.

    El panel publicó que el servidor hashea el fuente **4–5 veces por recarga**,
    y que para un TGA de 16,8 MB eso son 258 ms: el 50,1 % de su latencia total,
    más que decodificar y generar mipmaps juntos. Es un número heredado y sin
    re-medir, así que aquí se cuenta de verdad antes de arreglar nada.
    """

    def __init__(self) -> None:
        self.llamadas = 0
        self.bytes = 0
        self.ms = 0.0
        self._original = database.content_hash

    def __enter__(self):
        contador = self

        def espia(path: Path) -> str:
            contador.llamadas += 1
            with contextlib.suppress(OSError):
                contador.bytes += path.stat().st_size
            t0 = time.perf_counter()
            try:
                return contador._original(path)
            finally:
                contador.ms += (time.perf_counter() - t0) * 1e3

        database.content_hash = espia
        server.content_hash = espia
        return self

    def __exit__(self, *exc) -> None:
        database.content_hash = self._original
        server.content_hash = self._original


def _recarga_sincrona(srv: AssetServer, handle, ruta: Path, datos: bytes) -> float:
    """Escribe el fuente y espera a que el handle publique. Devuelve ms."""
    record = srv._db.get(handle.asset_id)
    ruta.write_bytes(datos)
    record.content_hash = ""
    t0 = time.perf_counter()
    srv._submit(record, handle, priority=0)
    srv.wait_until_ready(handle)
    return (time.perf_counter() - t0) * 1e3


def _recarga_por_vigilante(srv: AssetServer, handle, ruta: Path, datos: bytes) -> float:
    """El camino REAL: se guarda el fichero y lo detecta el vigilante.

    Mide lo que mide el usuario —desde que el exportador escribe hasta que el
    dato está publicado—, incluidos el periodo de barrido y el antirrebote, que
    la ruta directa se salta por completo.
    """
    reloads = srv.stats().reloads
    ruta.write_bytes(datos)
    t0 = time.perf_counter()
    limite = t0 + 20.0
    while time.perf_counter() < limite:
        srv.poll(budget_ms=1000.0)
        if srv.stats().reloads > reloads and handle.ready and handle.version > 0:
            # El re-submit ya ocurrió: falta esperar a que publique.
            srv.wait_until_ready(handle)
            return (time.perf_counter() - t0) * 1e3
        time.sleep(0.002)
    raise RuntimeError("el vigilante no detectó el cambio en 20 s")


def latencia_de_recarga(raiz: Path, nombre: str, variantes: list[bytes]) -> dict:
    """Criterio 2: recarga punta a punta con el AssetServer real.

    Se miden **los dos caminos**, porque no cuestan lo mismo y el diseño solo
    hablaba de uno: la ruta directa (re-cocinar un asset ya identificado) y la
    del vigilante (guardar el fichero y que el motor se entere solo), que añade
    el periodo de barrido y las dos observaciones del antirrebote.
    """
    ruta = raiz / "assets" / nombre
    ruta.write_bytes(variantes[0])
    srv = AssetServer(raiz)
    srv.start()
    try:
        handle = srv.load(f"assets/{nombre}")
        srv.wait_until_ready(handle)
        muestras = [
            _recarga_sincrona(srv, handle, ruta, variantes[1 + i % 2]) for i in range(MUESTRAS)
        ]
        with _ContadorDeHash() as directo:
            ms_directo = _recarga_sincrona(srv, handle, ruta, variantes[0])

        srv.watch(handle)
        vigilante = [
            _recarga_por_vigilante(srv, handle, ruta, variantes[1 + i % 2]) for i in range(5)
        ]
        with _ContadorDeHash() as por_vigilante:
            ms_vigilante = _recarga_por_vigilante(srv, handle, ruta, variantes[0])
    finally:
        srv.stop()
    muestras.sort()
    vigilante.sort()
    return {
        "p50_ms": round(statistics.median(muestras), 1),
        "p90_ms": round(muestras[int(len(muestras) * 0.9)], 1),
        "max_ms": round(muestras[-1], 1),
        "dispersion": round(muestras[-1] / muestras[0], 2),
        "n": len(muestras),
        "cumple_1s": statistics.median(muestras) <= 1000.0,
        "hashes_ruta_directa": directo.llamadas,
        "mib_hasheados_ruta_directa": round(directo.bytes / 1048576, 2),
        "hash_ms_ruta_directa": round(directo.ms, 1),
        "hash_pct_ruta_directa": round(100 * directo.ms / ms_directo, 1),
        "hash_ms_via_vigilante": round(por_vigilante.ms, 1),
        "hash_pct_via_vigilante": round(100 * por_vigilante.ms / ms_vigilante, 1),
        "vigilante_p50_ms": round(statistics.median(vigilante), 1),
        "vigilante_max_ms": round(vigilante[-1], 1),
        "vigilante_n": len(vigilante),
        "vigilante_cumple_1s": statistics.median(vigilante) <= 1000.0,
        "hashes_via_vigilante": por_vigilante.llamadas,
        "mib_hasheados_via_vigilante": round(por_vigilante.bytes / 1048576, 2),
    }


def memoria_y_compresion(raiz: Path, n: int) -> dict:
    """Criterios 3 y 4: RSS **pico del proceso** y factor real del cocinado."""
    gc.collect()
    base = rss_mib()
    pico = base
    crudos = comprimidos = 0
    cocinados = []
    for k in range(n):
        img = contenido(LADO, k)
        niveles = generate_mips(img)
        destino = raiz / f"m{k}.mtex"
        crudos += write_texture_asset(destino, niveles, comprimir=False)
        cocinados.append(np.memmap(destino, dtype=np.uint8, mode="r"))
        pico = max(pico, rss_mib())
        comprimidos += write_texture_asset(raiz / f"c{k}.mtex", niveles, comprimir=True)
        pico = max(pico, rss_mib())
    residente = rss_mib()
    del cocinados
    gc.collect()
    return {
        "texturas": n,
        "lado": LADO,
        "rss_base_mib": round(base, 1),
        "rss_pico_mib": round(pico, 1),
        "rss_delta_mib": round(pico - base, 1),
        "rss_tras_mapear_mib": round(residente, 1),
        "rss_tras_soltar_mib": round(rss_mib(), 1),
        "bytes_rgba8_con_mips": crudos,
        "bytes_bc1_con_mips": comprimidos,
        "factor_de_compresion": round(crudos / comprimidos, 2),
        "suma_de_texeles_mib": round(crudos / 1048576, 1),
    }


def memoria_en_gpu(raiz: Path, n: int) -> dict:
    """Criterio 3 de verdad: RSS pico **con las texturas subidas**.

    El cocinado en CPU no es donde está la memoria: el panel midió que el RSS
    real puede ser **2× los téxeles** si las subidas se agrupan en un submit,
    porque la piscina de staging se retiene. Medirlo sin GPU sería medir otra
    cosa y llamarla igual.
    """
    from engine.assets.images import read_texture_asset
    from engine.platform import Window, WindowConfig
    from engine.render.materials import MaterialTable
    from engine.rhi import create_graphics_context

    rutas = []
    for k in range(n):
        destino = raiz / f"g{k}.mtex"
        write_texture_asset(destino, generate_mips(contenido(LADO, 100 + k)), comprimir=False)
        rutas.append(destino)

    gc.collect()
    base = rss_mib()
    pico = base
    with (
        Window(WindowConfig(title="s10", width=64, height=64)) as win,
        create_graphics_context(win) as gfx,
    ):
        tras_device = rss_mib()
        pico = max(pico, tras_device)
        tabla = MaterialTable(gfx)
        for destino in rutas:
            tabla.add(read_texture_asset(destino))
        # Cada `sync` va DENTRO de un frame real, con su `finish()`. No es
        # ceremonia: sin submit, la cola retiene la piscina de staging entera y
        # lo que se mide es el instrumento, no el motor (medido: 143 MiB de
        # delta sin frames, para 21,3 MiB de téxeles).
        # El primer `sync` es el que COLOCA (y por tanto el que encola): antes
        # de él no hay pendientes que contar, así que un `while` a secas no
        # entraría nunca y se mediría el RSS de no haber subido nada.
        frames = 0
        while True:
            frame = gfx.begin_frame()
            tabla.sync()
            frame.finish()
            frames += 1
            pico = max(pico, rss_mib())
            if not tabla.pending_uploads:
                break
            if frames > 500:
                raise RuntimeError("la subida troceada no termina")
        con_texturas = rss_mib()
        tabla.close()
        gc.collect()
        tras_destruir = rss_mib()
    texeles = sum(p.stat().st_size for p in rutas) / 1048576
    return {
        "texturas": n,
        "frames_de_subida": frames,
        "texeles_mib": round(texeles, 1),
        "rss_base_mib": round(base, 1),
        "rss_tras_device_mib": round(tras_device, 1),
        "rss_pico_mib": round(pico, 1),
        "rss_con_texturas_mib": round(con_texturas, 1),
        "rss_tras_destroy_mib": round(tras_destruir, 1),
        "delta_subida_mib": round(con_texturas - tras_device, 1),
        "delta_sobre_texeles": round((con_texturas - tras_device) / texeles, 2),
        "recuperado_por_destroy_mib": round(con_texturas - tras_destruir, 1),
    }


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    img_a, img_b, img_c = contenido(LADO, 1), contenido(LADO, 2), contenido(LADO, 3)
    assert np.array_equal(decode_image(tga(img_a)), img_a), "el TGA de prueba no da la vuelta"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        raiz = Path(tmp)
        (raiz / "assets").mkdir()
        recarga_tga = latencia_de_recarga(raiz, "a.tga", [tga(img_a), tga(img_b), tga(img_c)])
        recarga_png = latencia_de_recarga(raiz, "a.png", [png(img_a), png(img_b), png(img_c)])
        memoria = memoria_y_compresion(raiz, 16)
        try:
            gpu = memoria_en_gpu(raiz, 16)
        except Exception as exc:  # sin ventana ni adaptador: se declara, no se calla
            gpu = {"error": f"{type(exc).__name__}: {exc}"}

    escala = (2048 / LADO) ** 2
    return {
        "spike": "S10",
        "lado": LADO,
        "recarga_tga": recarga_tga,
        "recarga_png": recarga_png,
        "extrapolado_2048_tga_ms": round(recarga_tga["p50_ms"] * escala, 1),
        "extrapolado_2048_png_ms": round(recarga_png["p50_ms"] * escala, 1),
        "memoria": memoria,
        "memoria_gpu": gpu,
        "estado_termico": "no controlado; corridas seguidas en portatil pasivo",
    }


if __name__ == "__main__":
    r = main()
    for nombre in ("tga", "png"):
        d = r[f"recarga_{nombre}"]
        print(
            f"S10 · recarga {nombre.upper()} {r['lado']}²: p50 {d['p50_ms']} ms · "
            f"p90 {d['p90_ms']} · max {d['max_ms']} · dispersión {d['dispersion']}× · "
            f"n={d['n']} · {'CUMPLE' if d['cumple_1s'] else 'INCUMPLE'} el criterio de 1 s"
        )
        print(
            f"    vía vigilante: p50 {d['vigilante_p50_ms']} ms · max {d['vigilante_max_ms']} · "
            f"n={d['vigilante_n']} · "
            f"{'CUMPLE' if d['vigilante_cumple_1s'] else 'INCUMPLE'}"
        )
        print(
            f"    hashes del fuente: {d['hashes_ruta_directa']} en ruta directa "
            f"({d['hash_ms_ruta_directa']} ms, {d['hash_pct_ruta_directa']} %) · "
            f"{d['hashes_via_vigilante']} vía vigilante "
            f"({d['hash_ms_via_vigilante']} ms, {d['hash_pct_via_vigilante']} %)"
        )
    m = r["memoria"]
    print(
        f"  cocinado de {m['texturas']} texturas {m['lado']}²: RSS pico {m['rss_pico_mib']} MiB "
        f"(+{m['rss_delta_mib']} sobre la base), téxeles {m['suma_de_texeles_mib']} MiB · "
        f"compresión {m['factor_de_compresion']}×"
    )
    g = r["memoria_gpu"]
    if "error" in g:
        print(f"  RSS en GPU: NO MEDIDO ({g['error']})")
    else:
        print(
            f"  {g['texturas']} texturas subidas en {g['frames_de_subida']} frames: "
            f"RSS pico {g['rss_pico_mib']} MiB · delta de subida +{g['delta_subida_mib']} "
            f"sobre {g['texeles_mib']} MiB de téxeles ({g['delta_sobre_texeles']}×) · "
            f"destroy recupera {g['recuperado_por_destroy_mib']} MiB"
        )
    print(
        f"  extrapolado a 2048²: TGA {r['extrapolado_2048_tga_ms']} ms · "
        f"PNG {r['extrapolado_2048_png_ms']} ms"
    )
    print(json.dumps(r))
