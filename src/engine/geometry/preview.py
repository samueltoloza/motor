"""Previsualización PNG sin GPU ni ventana (L2).

Subsistema 88 de la Fase 24. Implementación 100 % propia (MIT).

Rasterizador ortográfico en CPU con `numpy` y codificador PNG puro
(`struct` + `zlib`), diseñado para inspeccionar assets en CI, pruebas y flujos
headless sin tocar la RHI ni `glfw`.
"""

import math
import struct
import zlib
from collections.abc import Sequence

import numpy as np

from engine.assets.formats import MeshAsset
from engine.geometry.errors import GeometryError
from engine.geometry.solid import Solid

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

#: Paleta legible por defecto para materiales por índice entero `>= 0`.
_DEFAULT_PALETTE = (
    (186, 198, 214),
    (216, 128, 88),
    (112, 168, 126),
    (104, 148, 214),
    (214, 184, 92),
    (176, 118, 196),
)

#: Color neutro propio para triángulos sin material (`mat_id < 0`).
_UNMATERIALED_COLOR = np.asarray((156, 160, 168), dtype=np.float64) / 255.0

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


def _validate_background(background: tuple[int, int, int]) -> tuple[int, int, int]:
    if not isinstance(background, Sequence) or isinstance(background, (str, bytes)):
        raise GeometryError(f"background debe ser una terna RGB, no {background!r}")
    if len(background) != 3:
        raise GeometryError(f"background debe tener 3 canales RGB, no {len(background)}")
    out: list[int] = []
    for c in background:
        if isinstance(c, bool) or not isinstance(c, (int, np.integer)):
            raise GeometryError(f"background exige enteros en 0..255, no {c!r}")
        iv = int(c)
        if not 0 <= iv <= 255:
            raise GeometryError(f"background fuera de rango 0..255: {iv}")
        out.append(iv)
    return (out[0], out[1], out[2])


def _extract_triangles_and_materials(
    subject: Solid | MeshAsset,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if isinstance(subject, Solid):
        pos = subject.positions.astype(np.float64)
        if not np.all(np.isfinite(pos)):
            raise GeometryError("positions contiene valores no finitos (NaN o Inf)")
        return (
            pos,
            subject.faces.astype(np.int64),
            subject.face_materials.astype(np.int32),
        )
    if isinstance(subject, MeshAsset):
        raw_verts = np.asarray(subject.vertices)
        if raw_verts.size == 0:
            pos = np.zeros((0, 3), dtype=np.float64)
        elif raw_verts.ndim != 2 or raw_verts.shape[1] < 3:
            raise GeometryError(f"vertices de MeshAsset debe ser (V, k>=3), no {raw_verts.shape}")
        else:
            pos = np.ascontiguousarray(raw_verts[:, :3], dtype=np.float64)
        if not np.all(np.isfinite(pos)):
            raise GeometryError("vertices de MeshAsset contiene valores no finitos (NaN o Inf)")

        # `MeshAsset.indices` conserva su nombre heredado de Fase 5b.
        raw_idx = np.asarray(subject.indices)
        if raw_idx.size == 0:
            return (
                pos,
                np.zeros((0, 3), dtype=np.int64),
                np.zeros((0,), dtype=np.int32),
            )
        if raw_idx.ndim != 1:
            raise GeometryError(f"indices de MeshAsset debe ser 1D, no {raw_idx.shape}")
        if not np.issubdtype(raw_idx.dtype, np.integer) or raw_idx.dtype == np.bool_:
            raise GeometryError(f"indices de MeshAsset debe ser entero, no {raw_idx.dtype}")
        if len(raw_idx) % 3 != 0:
            raise GeometryError(f"indices de MeshAsset debe ser múltiplo de 3, no {len(raw_idx)}")
        if len(pos) == 0 or int(raw_idx.min()) < 0 or int(raw_idx.max()) >= len(pos):
            raise GeometryError("indices de MeshAsset fuera de rango respecto a vertices")

        faces = raw_idx.reshape(-1, 3).astype(np.int64)
        # Los triángulos sin submalla declarada no tienen material (-1), no material 0.
        mats = np.full(len(faces), -1, dtype=np.int32)
        for sub in subject.submeshes:
            if not isinstance(sub, (tuple, list)) or len(sub) != 3:
                raise GeometryError(f"submesh inválida: {sub!r}")
            first, count, mat_id = sub
            if (
                isinstance(first, bool)
                or not isinstance(first, (int, np.integer))
                or isinstance(count, bool)
                or not isinstance(count, (int, np.integer))
                or isinstance(mat_id, bool)
                or not isinstance(mat_id, (int, np.integer))
            ):
                raise GeometryError(f"submesh exige enteros (first, count, mat_id): {sub!r}")
            f_i, c_i, m_i = int(first), int(count), int(mat_id)
            if f_i < 0 or c_i < 0 or f_i % 3 != 0 or c_i % 3 != 0 or f_i + c_i > len(raw_idx):
                raise GeometryError(
                    f"submesh fuera de rango o no alineada a 3: ({f_i}, {c_i}) para {len(raw_idx)}"
                )
            t0 = f_i // 3
            t1 = (f_i + c_i) // 3
            mats[t0:t1] = m_i
        return pos, faces, mats
    raise GeometryError(f"subject debe ser Solid o MeshAsset, no {type(subject).__name__}")


def _validate_materials(materials) -> list[np.ndarray]:
    """Valida y normaliza la tabla de materiales a RGB `float64` en `[0..1]`.

    - Objetos con atributo `base_color` (p. ej. `GltfMaterial`): exige 3–4
      números finitos en `[0.0, 1.0]`.
    - Tuplas/listas RGB o RGBA:
      - si todos sus 3 canales son enteros (no `bool`) y alguno es `> 1`, se
        interpretan en `[0..255]` y se dividen por `255.0`;
      - en cualquier otro caso se exigen números finitos en `[0.0, 1.0]`.
    """
    if isinstance(materials, (str, bytes, np.ndarray, dict)):
        raise GeometryError(
            f"materials debe ser una secuencia de materiales, no {type(materials).__name__}"
        )
    if not isinstance(materials, Sequence):
        raise GeometryError(f"materials debe ser una secuencia, no {type(materials).__name__}")

    normalized: list[np.ndarray] = []
    for idx, mat in enumerate(materials):
        if hasattr(mat, "base_color"):
            raw = getattr(mat, "base_color")  # noqa: B009
            if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) < 3:
                raise GeometryError(f"material {idx}: base_color inválido {raw!r}")
            vals: list[float] = []
            for ch in raw[:3]:
                if isinstance(ch, bool) or not isinstance(ch, (int, float, np.number)):
                    raise GeometryError(f"material {idx}: canal no numérico {ch!r}")
                fv = float(ch)
                if not math.isfinite(fv) or not 0.0 <= fv <= 1.0:
                    raise GeometryError(
                        f"material {idx}: base_color fuera de [0, 1] o no finito: {ch!r}"
                    )
                vals.append(fv)
            normalized.append(np.asarray(vals, dtype=np.float64))
            continue

        if not isinstance(mat, Sequence) or isinstance(mat, (str, bytes)) or len(mat) < 3:
            raise GeometryError(f"material {idx}: se esperaba tupla RGB o GltfMaterial, no {mat!r}")
        rgb_raw = mat[:3]
        for ch in rgb_raw:
            if isinstance(ch, bool) or not isinstance(ch, (int, float, np.number)):
                raise GeometryError(f"material {idx}: canal no numérico {ch!r}")
        all_int = all(isinstance(ch, (int, np.integer)) for ch in rgb_raw)
        if all_int and any(int(ch) > 1 for ch in rgb_raw):
            iv = [int(ch) for ch in rgb_raw]
            if any(c < 0 or c > 255 for c in iv):
                raise GeometryError(f"material {idx}: color entero fuera de 0..255: {iv}")
            normalized.append(np.asarray(iv, dtype=np.float64) / 255.0)
        else:
            vals = []
            for ch in rgb_raw:
                fv = float(ch)
                if not math.isfinite(fv) or not 0.0 <= fv <= 1.0:
                    raise GeometryError(
                        f"material {idx}: color fuera de [0, 1] o no finito: {ch!r}"
                    )
                vals.append(fv)
            normalized.append(np.asarray(vals, dtype=np.float64))
    return normalized


def _resolve_color(mat_id: int, palette_custom: list[np.ndarray]) -> np.ndarray:
    mid = int(mat_id)
    if mid < 0:
        return _UNMATERIALED_COLOR
    if palette_custom and 0 <= mid < len(palette_custom):
        return palette_custom[mid]
    rgb = _DEFAULT_PALETTE[mid % len(_DEFAULT_PALETTE)]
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
    if isinstance(width, bool) or not isinstance(width, (int, np.integer)) or int(width) < 1:
        raise GeometryError(f"resolución inválida: {width}x{height}")
    if isinstance(height, bool) or not isinstance(height, (int, np.integer)) or int(height) < 1:
        raise GeometryError(f"resolución inválida: {width}x{height}")
    w = int(width)
    h = int(height)
    bg = _validate_background(background)
    right, up, to_cam = _camera_basis(view)
    palette_custom = _validate_materials(materials)

    img = np.empty((h, w, 4), dtype=np.uint8)
    img[..., 0] = bg[0]
    img[..., 1] = bg[1]
    img[..., 2] = bg[2]
    img[..., 3] = 255

    pos, faces, mats = _extract_triangles_and_materials(subject)
    if len(faces) == 0:
        return img

    # Encuadrar únicamente con los vértices referenciados por `faces`.
    used_verts = np.unique(faces)
    ref_pos = pos[used_verts]
    p_min = ref_pos.min(axis=0)
    p_max = ref_pos.max(axis=0)
    center = 0.5 * (p_min + p_max)
    rel = pos - center

    cx = rel @ right
    cy = rel @ up
    cz = rel @ to_cam

    cx_ref = cx[used_verts]
    cy_ref = cy[used_verts]
    cz_ref = cz[used_verts]
    span_x = float(cx_ref.max() - cx_ref.min())
    span_y = float(cy_ref.max() - cy_ref.min())
    mid_x = 0.5 * float(cx_ref.max() + cx_ref.min())
    mid_y = 0.5 * float(cy_ref.max() + cy_ref.min())
    pad = 1.24  # ~12 % de margen en cada lado
    scale = min(
        w / max(span_x * pad, 1e-12),
        h / max(span_y * pad, 1e-12),
    )

    sx = (cx - mid_x) * scale + 0.5 * w
    sy = 0.5 * h - (cy - mid_y) * scale

    # `zbuf` en float64 para no perder profundidad con triángulos lejanos.
    zbuf = np.full((h, w), -np.inf, dtype=np.float64)
    light_dir = to_cam * 0.65 + right * 0.45 + up * 0.60
    light_dir /= float(np.linalg.norm(light_dir))

    color_cache: dict[int, np.ndarray] = {}
    for fi in range(len(faces)):
        i0, i1, i2 = int(faces[fi, 0]), int(faces[fi, 1]), int(faces[fi, 2])
        x0, y0, z0 = float(sx[i0]), float(sy[i0]), float(cz[i0])
        x1, y1, z1 = float(sx[i1]), float(sy[i1]), float(cz[i1])
        x2, y2, z2 = float(sx[i2]), float(sy[i2]), float(cz[i2])

        area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if area2 >= -1e-6:  # y invertida en pantalla -> front-facing es negativo
            continue

        min_px = max(0, math.floor(min(x0, x1, x2)))
        max_px = min(w - 1, math.ceil(max(x0, x1, x2)))
        min_py = max(0, math.floor(min(y0, y1, y2)))
        max_py = min(h - 1, math.ceil(max(y0, y1, y2)))
        if min_px > max_px or min_py > max_py:
            continue

        # Normal sobre coordenadas escaladas para no descartar sólidos diminutos válidos.
        e1 = (pos[i1] - pos[i0]) * scale
        e2 = (pos[i2] - pos[i0]) * scale
        n3 = np.cross(e1, e2)
        n_len = float(np.linalg.norm(n3))
        if n_len <= 1e-12:
            continue
        n3 /= n_len

        mat_id = int(mats[fi])
        base = color_cache.get(mat_id)
        if base is None:
            base = _resolve_color(mat_id, palette_custom)
            color_cache[mat_id] = base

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
        z = w0 * z0 + w1 * z1 + w2 * z2
        sub_z = zbuf[min_py : max_py + 1, min_px : max_px + 1]
        hit = inside & (z > sub_z)
        if np.any(hit):
            sub_z[hit] = z[hit]
            sub_img = img[min_py : max_py + 1, min_px : max_px + 1]
            sub_img[hit, 0] = rgb[0]
            sub_img[hit, 1] = rgb[1]
            sub_img[hit, 2] = rgb[2]

    # Silueta simétrica: en saltos de profundidad oscurece siempre el lado cercano.
    valid = np.isfinite(zbuf)
    if np.any(valid):
        z_range = max(float(cz_ref.max() - cz_ref.min()), 1e-12)
        edge_thresh = 0.04 * z_range
        z_safe = np.where(valid, zbuf, 0.0)
        edge = np.zeros((h, w), dtype=bool)
        if h > 1:
            both = valid[:-1, :] & valid[1:, :]
            jump = both & (np.abs(z_safe[:-1, :] - z_safe[1:, :]) > edge_thresh)
            near_top = z_safe[:-1, :] >= z_safe[1:, :]
            edge[:-1, :] |= (jump & near_top) | (valid[:-1, :] & ~valid[1:, :])
            edge[1:, :] |= (jump & ~near_top) | (valid[1:, :] & ~valid[:-1, :])
        if w > 1:
            both = valid[:, :-1] & valid[:, 1:]
            jump = both & (np.abs(z_safe[:, :-1] - z_safe[:, 1:]) > edge_thresh)
            near_left = z_safe[:, :-1] >= z_safe[:, 1:]
            edge[:, :-1] |= (jump & near_left) | (valid[:, :-1] & ~valid[:, 1:])
            edge[:, 1:] |= (jump & ~near_left) | (valid[:, 1:] & ~valid[:, :-1])
        img[edge, :3] = (img[edge, :3].astype(np.uint16) * 55 // 100).astype(np.uint8)

    return img


def render_quad_preview(
    subject: Solid | MeshAsset,
    *,
    size: int = 512,
    background: tuple[int, int, int] = (24, 28, 36),
    materials=(),
) -> bytes:
    """Renderiza una cuadrícula 2×2 (`front`, `right`, `top`, `iso`) de `size×size` exacto."""
    if isinstance(size, bool) or not isinstance(size, (int, np.integer)):
        raise GeometryError(f"size de render_quad_preview debe ser entero, no {size!r}")
    total = int(size)
    if total < 9:
        raise GeometryError(f"size de render_quad_preview debe ser >= 9, no {total}")

    # Divisor de 1 px entre cuadrantes: no sobrescribe píxeles de la escena.
    w_left = (total - 1) // 2
    w_right = total - 1 - w_left
    h_top = (total - 1) // 2
    h_bottom = total - 1 - h_top

    grid = np.empty((total, total, 4), dtype=np.uint8)
    grid[h_top, :, :3] = 52
    grid[h_top, :, 3] = 255
    grid[:, w_left, :3] = 52
    grid[:, w_left, 3] = 255

    grid[:h_top, :w_left] = render_preview(
        subject,
        width=w_left,
        height=h_top,
        view="front",
        background=background,
        materials=materials,
    )
    grid[:h_top, w_left + 1 :] = render_preview(
        subject,
        width=w_right,
        height=h_top,
        view="right",
        background=background,
        materials=materials,
    )
    grid[h_top + 1 :, :w_left] = render_preview(
        subject,
        width=w_left,
        height=h_bottom,
        view="top",
        background=background,
        materials=materials,
    )
    grid[h_top + 1 :, w_left + 1 :] = render_preview(
        subject,
        width=w_right,
        height=h_bottom,
        view="iso",
        background=background,
        materials=materials,
    )
    return encode_png(grid)
