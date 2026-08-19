"""Spike S9 — coste del cocinado de textura (Fase 5c).

Contesta las tres preguntas que deciden si el diseño se sostiene:

1. **¿Cuánto cuesta decodificar cada formato de origen?** El diseño promueve
   TGA como formato de *iteración* y deja PNG para la *entrega*, y esa
   separación solo vale si los números la respaldan.
2. **¿Cumple la recarga en caliente el criterio de 1 s?** Se mide la cadena
   completa: decodificar + mipmaps + escribir el cocinado.
3. **¿Cuánto cuesta BC1 y cuánto ahorra?** Se publica el factor real, no el
   teórico.

Medición pareada donde compara (Constitución §4.2), y **estado térmico
declarado**: se ejecuta seguido, sin control de temperatura, en un portátil
pasivo. JSON en la última línea.
"""

import gc
import json
import statistics
import struct
import tempfile
import time
import zlib
from pathlib import Path

import numpy as np

from engine.assets.images import (
    decode_png,
    decode_tga,
    encode_bc1,
    generate_mips,
    write_texture_asset,
)

#: **Puerta por absoluto de tiempo, declarada** (Fase 16, P8). La destapo
#: ampliar el barrido del descubridor a la palabra «CUMPLE»: llevaba aqui desde
#: que se escribio el banco y quedaba fuera del registro por vocabulario.
#: **Salida decidida en la Fase 17 (P7): RATIFICADA.** El umbral es el
#: requisito --percepcion humana de recarga instantanea-- y no un presupuesto
#: de maquina, asi que el absoluto se queda con su margen publicado en
#: `tests/test_publicabilidad.ABSOLUTOS_HEREDADOS`. Y ojo al margen: el camino
#: PNG **INCUMPLE** extrapolado a 2048^2 (6.726,7 ms contra 1.000).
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


LADO = 512  # 2048² con Paeth serial tarda minutos: se mide 512 y se extrapola
REPS = 5


def contenido(lado: int) -> np.ndarray:
    """Fotográfico, no ruido plano: el filtro que elige un codificador real
    depende del contenido, y con ruido puro saldría siempre el mismo."""
    y, x = np.mgrid[0:lado, 0:lado].astype(np.float32)
    rng = np.random.default_rng(7)
    base = (
        128
        + 60 * np.sin(x / 37.0)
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


def _trozo(tipo: bytes, cuerpo: bytes) -> bytes:
    return (
        struct.pack(">I", len(cuerpo))
        + tipo
        + cuerpo
        + struct.pack(">I", zlib.crc32(tipo + cuerpo) & 0xFFFFFFFF)
    )


def png(rgba: np.ndarray, filtro: int) -> bytes:
    alto, ancho = rgba.shape[:2]
    lineas = bytearray()
    plano = np.ascontiguousarray(rgba)
    anterior = np.zeros(ancho * 4, dtype=np.int16)
    for y in range(alto):
        cruda = plano[y].reshape(-1).astype(np.int16)
        if filtro == 0:
            cod = cruda
        elif filtro == 2:
            cod = cruda - anterior
        else:  # Average, el que la heurística de libpng elige en fotográfico
            izq = np.concatenate([np.zeros(4, np.int16), cruda[:-4]])
            cod = cruda - ((izq + anterior) >> 1)
        lineas.append(filtro)
        lineas += (cod & 0xFF).astype(np.uint8).tobytes()
        anterior = cruda
    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _trozo(b"IHDR", ihdr)
        + _trozo(b"IDAT", zlib.compress(bytes(lineas)))
        + _trozo(b"IEND", b"")
    )


def tga(rgba: np.ndarray) -> bytes:
    alto, ancho = rgba.shape[:2]
    cuerpo = rgba[..., [2, 1, 0, 3]].copy()
    return struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, ancho, alto, 32, 0x20) + (
        cuerpo.tobytes()
    )


def perfil(fn, reps: int = REPS) -> tuple[float, float]:
    fn()
    m = []
    gc.disable()
    try:
        for _ in range(reps):
            t0 = time.perf_counter()
            fn()
            m.append((time.perf_counter() - t0) * 1e3)
    finally:
        gc.enable()
    return statistics.median(m), max(m)


def main() -> dict[str, object]:
    try:
        import psutil

        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
    except Exception:
        pass

    img = contenido(LADO)
    datos_tga = tga(img)
    png_none = png(img, 0)
    png_up = png(img, 2)
    png_avg = png(img, 3)

    assert np.array_equal(decode_tga(datos_tga), img), "el TGA de prueba no da la vuelta"
    assert np.array_equal(decode_png(png_avg), img), "el PNG de prueba no da la vuelta"

    tga_p50, _ = perfil(lambda: decode_tga(datos_tga))
    none_p50, _ = perfil(lambda: decode_png(png_none))
    up_p50, _ = perfil(lambda: decode_png(png_up))
    avg_p50, avg_max = perfil(lambda: decode_png(png_avg), reps=3)
    mips_p50, _ = perfil(lambda: generate_mips(img))
    bc1_p50, _ = perfil(lambda: encode_bc1(img), reps=3)

    niveles = generate_mips(img)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        destino = Path(tmp) / "t.mtex"
        crudo = write_texture_asset(destino, niveles, comprimir=False)
        comprimido = write_texture_asset(destino, niveles, comprimir=True)

        def cadena_tga() -> None:
            write_texture_asset(destino, generate_mips(decode_tga(datos_tga)), comprimir=False)

        def cadena_png() -> None:
            write_texture_asset(destino, generate_mips(decode_png(png_avg)), comprimir=False)

        cadena_tga_p50, _ = perfil(cadena_tga, reps=3)
        cadena_png_p50, _ = perfil(cadena_png, reps=3)

    mib = img.nbytes / 1048576
    escala = (2048 / LADO) ** 2  # el coste es lineal en píxeles
    return {
        "spike": "S9",
        "lado": LADO,
        "mib_nivel0": round(mib, 2),
        "decodificar_tga_ms": round(tga_p50, 2),
        "decodificar_png_none_ms": round(none_p50, 2),
        "decodificar_png_up_ms": round(up_p50, 2),
        "decodificar_png_average_ms": round(avg_p50, 2),
        "png_average_peor_ms": round(avg_max, 2),
        "ratio_png_average_sobre_tga": round(avg_p50 / tga_p50, 1),
        "mipmaps_ms": round(mips_p50, 2),
        "mipmaps_ms_por_mib": round(mips_p50 / mib, 2),
        "bc1_ms": round(bc1_p50, 2),
        "bc1_ms_por_mib": round(bc1_p50 / mib, 2),
        "bytes_rgba8_con_mips": crudo,
        "bytes_bc1_con_mips": comprimido,
        "factor_de_compresion": round(crudo / comprimido, 2),
        "cadena_completa_tga_ms": round(cadena_tga_p50, 2),
        "cadena_completa_png_ms": round(cadena_png_p50, 2),
        # Extrapolación declarada COMO extrapolación: medir 2048² con el
        # camino serial de Average tarda minutos por muestra.
        "extrapolado_2048_tga_ms": round(cadena_tga_p50 * escala, 1),
        "extrapolado_2048_png_ms": round(cadena_png_p50 * escala, 1),
        "criterio_1s_tga": cadena_tga_p50 * escala <= 1000.0,
        "criterio_1s_png": cadena_png_p50 * escala <= 1000.0,
        "estado_termico": "no controlado; corridas seguidas en portatil pasivo",
    }


if __name__ == "__main__":
    r = main()
    print(
        f"S9 · {r['lado']}² ({r['mib_nivel0']} MiB) · decodificar: "
        f"TGA {r['decodificar_tga_ms']} ms · "
        f"PNG None {r['decodificar_png_none_ms']} · Up {r['decodificar_png_up_ms']} · "
        f"Average {r['decodificar_png_average_ms']} ({r['ratio_png_average_sobre_tga']}× TGA)"
    )
    print(
        f"  mipmaps {r['mipmaps_ms']} ms ({r['mipmaps_ms_por_mib']} ms/MiB) · "
        f"BC1 {r['bc1_ms']} ms ({r['bc1_ms_por_mib']} ms/MiB) · "
        f"compresión {r['factor_de_compresion']}×"
    )
    print(
        f"  cadena completa: TGA {r['cadena_completa_tga_ms']} ms · "
        f"PNG {r['cadena_completa_png_ms']} ms"
        f"  → extrapolado a 2048²: TGA {r['extrapolado_2048_tga_ms']} ms "
        f"({'CUMPLE' if r['criterio_1s_tga'] else 'INCUMPLE'}) · "
        f"PNG {r['extrapolado_2048_png_ms']} ms "
        f"({'CUMPLE' if r['criterio_1s_png'] else 'INCUMPLE'})"
    )
    print(json.dumps(r))
