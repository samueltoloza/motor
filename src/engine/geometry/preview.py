"""Previsualización PNG sin GPU ni ventana (L2).

Subsistema 88 de la Fase 24. Implementación 100 % propia (MIT).

Rasterizador ortográfico en CPU con `numpy` y codificador PNG puro
(`struct` + `zlib`), diseñado para inspeccionar assets en CI, pruebas y flujos
headless sin tocar la RHI ni `glfw`.
"""

import struct
import zlib

import numpy as np

from engine.assets.formats import MeshAsset
from engine.geometry.errors import GeometryError
from engine.geometry.solid import Solid

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

#: Paleta legible por defecto para materiales por índice entero.
_DEFAULT_PALETTE = (
    (186, 198, 214),
    (216, 128, 88),
    (112, 168, 126),
    (104, 148, 214),
    (214, 184, 92),
    (176, 118, 196),
)

#: Direcciones de vista (vector *desde* el origen hacia la cámara).
_VIEW_DIRS = {
    "front": (0.0, 0.0, 1.0),
    "right": (1.0, 0.0, 0.0),
    "top": (0.0, 1.0, 0.0),
    "iso": (1.0, 0.8, 1.0),
}


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def encode_png(image: np.ndarray) -> bytes:
    """Codifica un array `(H, W, 3)` o `(H, W, 4)` `uint8` a PNG sin comprimir filtros."""
    arr = np.asarray(image)
    if arr.dtype != np.uint8:
        raise GeometryError(f"encode_png exige uint8, no {arr.dtype}")
    if arr.ndim != 3 or arr.shape[2] not in (3, 4):
        raise GeometryError(f"encode_png exige forma (H, W, 3|4), no {arr.shape}")
    height, width, channels = arr.shape
    if height < 1 or width < 1:
        raise GeometryError(f"dimensiones de imagen inválidas: {width}x{height}")

    color_type = 2 if channels == 3 else 6
    rows = np.ascontiguousarray(arr)
    # Filtro 0 (`None`) por fila para máxima simplicidad y round-trip exacto.
    stride = width * channels
    raw = np.empty((height, 1 + stride), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = rows.reshape(height, stride)
    idat = zlib.compress(raw.tobytes(), level=6)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (
        _PNG_SIGNATURE
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def _extract_triangles_and_materials(
    subject: Solid | MeshAsset,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if isinstance(subject, Solid):
        return (
            subject.positions.astype(np.float64),
            subject.faces.astype(np.int64),
            subject.face_materials.astype(np.int32),
        )
    if isinstance(subject, MeshAsset):
        # `MeshAsset.indices` conserva su nombre heredado de Fase 5b.
        raw_idx = np.asarray(subject.indices)
        if len(raw_idx) == 0:
            return (
                np.zeros((0, 3), dtype=np.float64),
                np.zeros((0, 3), dtype=np.int64),
                np.zeros((0,), dtype=np.int32),
            )
        pos = subject.vertices[:, :3].astype(np.float64)
        faces = raw_idx.reshape(-1, 3).astype(np.int64)
        mats = np.zeros(len(faces), dtype=np.int32)
        for first, count, mat_id in subject.submeshes:
            t0 = first // 3
            t1 = (first + count) // 3
            mats[t0:t1] = int(mat_id)
        return pos, faces, mats
    raise GeometryError(f"subject debe ser Solid o MeshAsset, no {type(subject).__name__}")


def _resolve_color(mat_id: int, materials) -> np.ndarray:
    if materials and 0 <= mat_id < len(materials):
        mat = materials[mat_id]
        if hasattr(mat, "base_color"):
            rgb = mat.base_color[:3]
            return np.asarray([rgb[0], rgb[1], rgb[2]], dtype=np.float64)
        return np.asarray(mat[:3], dtype=np.float64) / (255.0 if max(mat[:3]) > 1.0 else 1.0)
    rgb = _DEFAULT_PALETTE[abs(int(mat_id)) % len(_DEFAULT_PALETTE)]
    return np.asarray(rgb, dtype=np.float64) / 255.0


def _camera_basis(view: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if view not in _VIEW_DIRS:
        raise GeometryError(f"vista desconocida {view!r}; válidas: {tuple(_VIEW_DIRS)}")
    to_cam = np.asarray(_VIEW_DIRS[view], dtype=np.float64)
    to_cam /= float(np.linalg.norm(to_cam))
    world_up = np.array([0.0, 0.0, -1.0]) if abs(to_cam[1]) > 0.99 else np.array([0.0, 1.0, 0.0])
    right = np.cross(world_up, to_cam)
    right /= float(np.linalg.norm(right))
    up = np.cross(to_cam, right)
    return right, up, to_cam


def render_preview(
    subject: Solid | MeshAsset,
    *,
    width: int = 256,
    height: int = 256,
    view: str = "iso",
    background: tuple[int, int, int] = (24, 28, 36),
    materials=(),
) -> np.ndarray:
    """Rasteriza una vista ortográfica autoencuadrada a `(height, width, 4)` uint8."""
    if width < 1 or height < 1:
        raise GeometryError(f"resolución inválida: {width}x{height}")
    right, up, to_cam = _camera_basis(view)
    img = np.empty((height, width, 4), dtype=np.uint8)
    img[..., 0] = background[0]
    img[..., 1] = background[1]
    img[..., 2] = background[2]
    img[..., 3] = 255

    pos, faces, mats = _extract_triangles_and_materials(subject)
    if len(faces) == 0:
        return img

    p_min = pos.min(axis=0)
    p_max = pos.max(axis=0)
    center = 0.5 * (p_min + p_max)
    rel = pos - center

    # Coordenadas de cámara: x derecha, y arriba, z hacia la cámara (mayor = más cerca).
    cx = rel @ right
    cy = rel @ up
    cz = rel @ to_cam

    span_x = float(cx.max() - cx.min())
    span_y = float(cy.max() - cy.min())
    mid_x = 0.5 * float(cx.max() + cx.min())
    mid_y = 0.5 * float(cy.max() + cy.min())
    pad = 1.24  # ~12 % de margen en cada lado
    scale = min(
        width / max(span_x * pad, 1e-6),
        height / max(span_y * pad, 1e-6),
    )

    sx = (cx - mid_x) * scale + 0.5 * width
    sy = 0.5 * height - (cy - mid_y) * scale

    zbuf = np.full((height, width), -np.inf, dtype=np.float32)
    light_dir = to_cam * 0.65 + right * 0.45 + up * 0.60
    light_dir /= float(np.linalg.norm(light_dir))

    # Color por material precalculado.
    color_cache: dict[int, np.ndarray] = {}
    for fi in range(len(faces)):
        i0, i1, i2 = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        x0, y0, z0 = float(sx[i0]), float(sy[i0]), float(cz[i0])
        x1, y1, z1 = float(sx[i1]), float(sy[i1]), float(cz[i1])
        x2, y2, z2 = float(sx[i2]), float(sy[i2]), float(cz[i2])

        # Área en pantalla; descartamos triángulos degenerados o de espaldas.
        area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if area2 >= -1e-6:  # y invertida en pantalla -> front-facing es negativo
            continue

        min_px = max(0, int(np.floor(min(x0, x1, x2))))
        max_px = min(width - 1, int(np.ceil(max(x0, x1, x2))))
        min_py = max(0, int(np.floor(min(y0, y1, y2))))
        max_py = min(height - 1, int(np.ceil(max(y0, y1, y2))))
        if min_px > max_px or min_py > max_py:
            continue

        mat_id = int(mats[fi])
        base = color_cache.get(mat_id)
        if base is None:
            base = _resolve_color(mat_id, materials)
            color_cache[mat_id] = base

        n3 = np.cross(pos[i1] - pos[i0], pos[i2] - pos[i0])
        n_len = float(np.linalg.norm(n3))
        if n_len <= 1e-12:
            continue
        n3 /= n_len
        lambert = max(0.0, float(np.dot(n3, light_dir)))
        hemi = 0.28 + 0.14 * float(n3[1])
        shade = min(1.0, hemi + 0.72 * lambert)
        rgb = np.clip(np.rint(base * shade * 255.0), 0, 255).astype(np.uint8)

        px = np.arange(min_px, max_px + 1, dtype=np.float64)[None, :] + 0.5
        py = np.arange(min_py, max_py + 1, dtype=np.float64)[:, None] + 0.5
        w0 = ((x1 - px) * (y2 - py) - (y1 - py) * (x2 - px)) / area2
        w1 = ((x2 - px) * (y0 - py) - (y2 - py) * (x0 - px)) / area2
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not np.any(inside):
            continue
        z = (w0 * z0 + w1 * z1 + w2 * z2).astype(np.float32)
        sub_z = zbuf[min_py : max_py + 1, min_px : max_px + 1]
        hit = inside & (z > sub_z)
        if np.any(hit):
            sub_z[hit] = z[hit]
            sub_img = img[min_py : max_py + 1, min_px : max_px + 1]
            sub_img[hit, 0] = rgb[0]
            sub_img[hit, 1] = rgb[1]
            sub_img[hit, 2] = rgb[2]

    # Realce sutil de silueta por salto en profundidad.
    valid = np.isfinite(zbuf)
    if np.any(valid):
        z_range = max(float(cz.max() - cz.min()), 1e-6)
        edge_thresh = 0.04 * z_range
        z_safe = np.where(valid, zbuf, 0.0)
        edge = np.zeros((height, width), dtype=bool)
        if height > 1:
            both = valid[:-1, :] & valid[1:, :]
            diff = np.abs(z_safe[:-1, :] - z_safe[1:, :]) > edge_thresh
            edge[:-1, :] |= (both & diff) | (valid[:-1, :] & ~valid[1:, :])
            edge[1:, :] |= valid[1:, :] & ~valid[:-1, :]
        if width > 1:
            both = valid[:, :-1] & valid[:, 1:]
            diff = np.abs(z_safe[:, :-1] - z_safe[:, 1:]) > edge_thresh
            edge[:, :-1] |= (both & diff) | (valid[:, :-1] & ~valid[:, 1:])
            edge[:, 1:] |= valid[:, 1:] & ~valid[:, :-1]
        img[edge, :3] = (img[edge, :3].astype(np.uint16) * 55 // 100).astype(np.uint8)

    return img


def render_quad_preview(
    subject: Solid | MeshAsset,
    *,
    size: int = 512,
    background: tuple[int, int, int] = (24, 28, 36),
    materials=(),
) -> bytes:
    """Renderiza una cuadrícula 2×2 (`front`, `right`, `top`, `iso`) a bytes PNG."""
    half = size // 2
    if half < 4:
        raise GeometryError(f"size de render_quad_preview debe ser >= 8, no {size}")
    quad_h = half
    quad_w = half
    grid = np.empty((quad_h * 2, quad_w * 2, 4), dtype=np.uint8)
    grid[:quad_h, :quad_w] = render_preview(
        subject,
        width=quad_w,
        height=quad_h,
        view="front",
        background=background,
        materials=materials,
    )
    grid[:quad_h, quad_w:] = render_preview(
        subject,
        width=quad_w,
        height=quad_h,
        view="right",
        background=background,
        materials=materials,
    )
    grid[quad_h:, :quad_w] = render_preview(
        subject, width=quad_w, height=quad_h, view="top", background=background, materials=materials
    )
    grid[quad_h:, quad_w:] = render_preview(
        subject, width=quad_w, height=quad_h, view="iso", background=background, materials=materials
    )
    # Línea divisoria de 1 px entre cuadrantes.
    grid[quad_h - 1 : quad_h, :, :3] = 52
    grid[:, quad_w - 1 : quad_w, :3] = 52
    return encode_png(grid)
