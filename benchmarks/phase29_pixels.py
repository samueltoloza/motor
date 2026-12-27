"""Referencia independiente para las capturas ampliadas del Valle del Arco."""

import numpy as np

from engine.rhi import TextureFormat


def _linear_axis(image, axis, points):
    base = np.floor(points).astype(int)
    weight = (points - base).reshape((-1, 1, 1) if axis == 0 else (1, -1, 1))
    lo = image.take(base, axis=axis, mode="clip")
    hi = image.take(base + 1, axis=axis, mode="clip")
    return lo + weight * (hi - lo)


def reference_image(pixels, fmt, size):
    """Filtrar en luz lineal por centros de texel. La captura sale en RGBA."""
    srgb = fmt in (TextureFormat.RGBA8_UNORM_SRGB, TextureFormat.BGRA8_UNORM_SRGB)
    width, height = size
    x = (np.arange(width) + 0.5) * pixels.shape[1] / width - 0.5
    y = (np.arange(height) + 0.5) * pixels.shape[0] / height - 0.5
    output = np.empty((height, width, 4), dtype=np.uint8)
    # Limitar la memoria de los cálculos en coma flotante a una banda.
    for start in range(0, height, 64):
        rows = y[start : start + 64]
        top = max(0, int(np.floor(rows[0])))
        bottom = int(np.floor(rows[-1])) + 2
        image = pixels[top:bottom].astype(float) / 255
        if fmt in (TextureFormat.BGRA8_UNORM, TextureFormat.BGRA8_UNORM_SRGB):
            image = image[:, :, [2, 1, 0, 3]]
        if srgb:
            rgb = image[:, :, :3]
            rgb[:] = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        image = _linear_axis(_linear_axis(image, 0, rows - top), 1, x)
        if srgb:
            rgb = image[:, :, :3]
            rgb[:] = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
        output[start : start + 64] = np.rint(255 * image).clip(0, 255)
    return output


def errors(actual, expected):
    if actual.shape != expected.shape:
        raise ValueError("las dimensiones no coinciden")
    if actual.dtype != np.uint8 or expected.dtype != np.uint8:
        raise ValueError("se esperan imágenes de bytes")
    delta = np.empty_like(actual)
    for start in range(0, len(actual), 64):
        rows = slice(start, start + 64)
        delta[rows] = np.abs(actual[rows].astype(np.int16) - expected[rows])
    peak = float(delta.max())
    rmse = np.sqrt(np.einsum("ijk,ijk->", delta, delta, dtype=float) / delta.size)
    return float(rmse), float(np.percentile(delta, 99, overwrite_input=True)), peak


def verify_capture(renderer):
    """Comparar origen interno del mismo dibujo y captura final ya terminada."""
    surface = renderer.surface
    source = surface.upscale.source
    pixels = source.read()
    width, height = surface.size
    expected_size = tuple(
        max(1, int(axis * surface.render_scale / 100 + 0.5)) for axis in surface.size
    )
    if (
        surface.render_size != expected_size
        or (source.width, source.height) != expected_size
        or pixels.shape != (source.height, source.width, 4)
        or pixels.dtype != np.uint8
        or source.format != renderer.gfx.surface_format
        or renderer.captura.shape != (height, width, 4)
    ):
        raise RuntimeError("el origen o la captura no corresponden al tamaño y formato pedidos")
    expected = reference_image(pixels, source.format, surface.size)
    result = errors(renderer.captura, expected)
    rmse, p99, peak = result
    if rmse > 1.0 or p99 > 2 or peak > 6:
        raise RuntimeError(f"la captura difiere de la ampliación de referencia {result}")
    return result
