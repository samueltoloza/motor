"""Subsistema 43c de la Fase 12 — el heightmap como cuarto tipo cocinado.

El servidor de assets tenía tres tipos —`mesh`, `texture`, `skeleton`— y el
panel contó que añadir uno toca **seis puntos** de `server.py`: el mapa de
sufijos fuente, el de sufijos cocinados, la versión del cocinador, la rama que
cocina, la que lee y la anotación de tipo del resultado. Están enumerados en el
banco para que el séptimo tipo no tenga que volver a buscarlos.

## El fuente es `.r16` y el cocinado `.mheight`

`.r16` es el formato de intercambio de heightmaps de facto: enteros de 16 bits
sin cabecera, cuadrados, en orden de filas. No lleva escala dentro —un `.r16` no
sabe si sus 65.535 niveles son 100 m o 4.000—, así que la escala viaja en el
`.meta` del asset, junto a la de téxel.

El cocinado guarda **float32 ya escalado**, no los enteros. Convertir en carga
costaría un recorrido completo del mapa cada vez que se abre; el cocinado se
hace una vez y el `.mheight` se lee con `mmap` sin decodificar nada, que es la
misma propiedad que hace barato al `.mmesh`.
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from engine.assets.formats import AssetError

#: Sube cuando cambia el formato del `.mheight`. Entra en la clave del cocinado,
#: así que subirla re-cocina — sin eso, el lector nuevo rechazaría para siempre
#: el fichero viejo porque el fuente no ha cambiado.
HEIGHTMAP_VERSION = 1

_MAGIC = b"MOTORHGT"
#: magic, versión, filas, columnas, tamaño de téxel, altura mínima, máxima.
_HEADER = struct.Struct("<8sIIIfff")


def import_r16(data: bytes, *, texel_size: float = 1.0, height_scale: float = 1.0):
    """Lee un `.r16` crudo. Devuelve `(alturas float32, texel_size)`.

    El lado se **deduce de la raíz cuadrada** del número de muestras, porque el
    formato no lo lleva dentro. Si no sale un cuadrado exacto, se rechaza: un
    heightmap con el lado mal deducido no da error al muestrearlo, da un terreno
    con el relieve cizallado en diagonal, y eso se diagnostica mirando en vez de
    ejecutando.
    """
    samples = np.frombuffer(data, dtype="<u2")
    if samples.size == 0:
        raise AssetError("heightmap vacío")
    side = round(samples.size**0.5)
    if side * side != samples.size:
        raise AssetError(
            f"{samples.size} muestras no forman un cuadrado: un `.r16` no lleva "
            f"sus dimensiones dentro, así que solo se admiten cuadrados"
        )
    if side < 2:
        raise AssetError(f"heightmap de {side}×{side}: hacen falta al menos 2×2 para interpolar")
    heights_out = samples.reshape(side, side).astype(np.float32)
    heights_out *= np.float32(height_scale / 65535.0)
    return heights_out, float(texel_size)


def write_heightmap(path: Path, heights: np.ndarray, *, texel_size: float = 1.0) -> int:
    """Escribe un `.mheight`. Devuelve los bytes escritos."""
    heights_out = np.ascontiguousarray(heights, dtype=np.float32)
    if heights_out.ndim != 2 or min(heights_out.shape) < 2:
        raise AssetError(f"alturas con forma {heights_out.shape}, se esperaba (rows, cols) ≥ 2×2")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Escritura atómica por fichero temporal, igual que el `.mmesh`: un cocinado
    # interrumpido a medias dejaría un fichero con cabecera válida y datos
    # truncados, que es peor que no tener nada — se lee sin error y el terreno
    # sale cortado.
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as out:
        out.write(
            _HEADER.pack(
                _MAGIC,
                HEIGHTMAP_VERSION,
                heights_out.shape[0],
                heights_out.shape[1],
                float(texel_size),
                float(heights_out.min()),
                float(heights_out.max()),
            )
        )
        out.write(heights_out.tobytes())
    tmp.replace(path)
    return path.stat().st_size


def read_heightmap(path: Path, *, mmap: bool = True):
    """Lee un `.mheight` y devuelve un `engine.terrain.HeightMap`.

    Con `mmap` el sistema pagina bajo demanda: un heightmap de 4.096² son 64 MiB
    y casi nunca se tocan todos sus téxeles en un frame.
    """
    from engine.terrain import HeightMap

    # **Solo la cabecera, no el fichero entero.** Leerlo completo y luego
    # mapearlo pagina los 64 MiB que el `mmap` existía para no pagar: el coste
    # quedaba idéntico al de `mmap=False` y encima duplicado en memoria, sin que
    # nada fallara — el parámetro no hacía nada. El tamaño para validar sale de
    # `stat`, que no lee ni un byte de datos.
    size_on_disk = path.stat().st_size
    if size_on_disk < _HEADER.size:
        raise AssetError(f"{path}: {size_on_disk} B no llegan ni a la cabecera")
    with path.open("rb") as handle:
        header = handle.read(_HEADER.size)
    magic, version, rows, cols, texel, _lo, _hi = _HEADER.unpack(header)
    if magic != _MAGIC:
        raise AssetError(f"{path}: no es un .mheight (magic {magic!r})")
    if version != HEIGHTMAP_VERSION:
        raise AssetError(
            f"{path}: versión {version}, esperada {HEIGHTMAP_VERSION}. "
            "Borra la caché de cocinados para regenerarlo."
        )
    expected = _HEADER.size + rows * cols * 4
    if size_on_disk != expected:
        raise AssetError(f"{path}: {size_on_disk} B para {rows}×{cols}, se esperaban {expected}")
    if mmap:
        heights_out = np.memmap(path, dtype=np.float32, mode="r", offset=_HEADER.size)[
            : rows * cols
        ].reshape(rows, cols)
    else:
        with path.open("rb") as handle:
            handle.seek(_HEADER.size)
            heights_out = np.frombuffer(handle.read(), dtype=np.float32).reshape(rows, cols)
    return HeightMap(heights_out, texel_size=float(texel))


def heightmap_bounds(path: Path) -> tuple[float, float]:
    """Altura mínima y máxima, **leyendo solo la cabecera**.

    Existe para decidir si un heightmap entra en la vista sin paginar sus 64
    MiB: la cabecera son 36 bytes y responde lo mismo que recorrer el mapa.
    """
    with path.open("rb") as f:
        header = f.read(_HEADER.size)
    if len(header) < _HEADER.size:
        raise AssetError(f"{path}: cabecera truncada")
    magic, _v, _r, _c, _t, lo, hi = _HEADER.unpack(header)
    if magic != _MAGIC:
        raise AssetError(f"{path}: no es un .mheight")
    return float(lo), float(hi)
