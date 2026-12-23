"""Tests del renderizador ortográfico y codificador PNG sin GPU (`G7`)."""

import numpy as np
import pytest

from engine.assets import GltfMaterial, decode_image
from engine.geometry import (
    GeometryError,
    Solid,
    encode_png,
    parse_pipe,
    render_preview,
    render_quad_preview,
)


class TestG7Preview:
    def test_encode_png_roundtrip_bit_a_bit(self) -> None:
        rng = np.random.default_rng(42)
        rgba = rng.integers(0, 256, size=(23, 31, 4), dtype=np.uint8)
        png_rgba = encode_png(rgba)
        decoded_rgba = decode_image(png_rgba)
        assert np.array_equal(decoded_rgba, rgba)

        rgb = rng.integers(0, 256, size=(17, 19, 3), dtype=np.uint8)
        png_rgb = encode_png(rgb)
        decoded_rgb = decode_image(png_rgb)
        assert np.array_equal(decoded_rgb[..., :3], rgb)
        assert np.all(decoded_rgb[..., 3] == 255)

        with pytest.raises(GeometryError):
            encode_png(np.zeros((4, 4, 3), dtype=np.float32))
        with pytest.raises(GeometryError):
            encode_png(np.zeros((4, 4, 2), dtype=np.uint8))

    def test_render_quad_preview_cuadrantes_distintos_y_determinista(self) -> None:
        solid = parse_pipe(
            'box(3, 1, 1) | paint("top", 1) + (ramp(1, 2, 1) | move(1.5, 1.0, 0.5) | material(2))'
        )
        mats = (
            GltfMaterial(name="a", base_color=(0.7, 0.7, 0.75, 1.0), metallic=0.0, roughness=0.8),
            GltfMaterial(name="b", base_color=(0.25, 0.75, 0.35, 1.0), metallic=0.0, roughness=0.8),
            GltfMaterial(name="c", base_color=(0.85, 0.40, 0.25, 1.0), metallic=0.0, roughness=0.7),
        )
        bg = (24, 28, 36)
        png1 = render_quad_preview(solid, size=256, background=bg, materials=mats)
        png2 = render_quad_preview(solid, size=256, background=bg, materials=mats)
        assert png1 == png2

        img = decode_image(png1)
        assert img.shape == (256, 256, 4)

        q_front = img[:127, :127, :3]
        q_right = img[:127, 128:, :3]
        q_top = img[128:, :127, :3]
        q_iso = img[128:, 128:, :3]

        # Los 4 cuadrantes deben diferir entre sí en un sólido asimétrico.
        quads = (q_front, q_right, q_top, q_iso)
        for i in range(4):
            for j in range(i + 1, 4):
                assert not np.array_equal(quads[i], quads[j])

        # Cobertura razonable (ni vacío ni saturando toda la vista).
        bg_arr = np.asarray(bg, dtype=np.uint8)
        for q in quads:
            fg = np.any(q != bg_arr, axis=2)
            ratio = float(fg.mean())
            assert 0.05 < ratio < 0.95

    def test_render_preview_acepta_mesh_asset(self) -> None:
        solid = Solid.cylinder(0.5, 2.0, segments=16)
        mesh = solid.to_mesh_asset(smooth=False)
        img = render_preview(mesh, width=96, height=96, view="iso", background=(10, 10, 10))
        assert img.shape == (96, 96, 4)
        fg = np.any(img[..., :3] != np.array([10, 10, 10], dtype=np.uint8), axis=2)
        assert 0.05 < float(fg.mean()) < 0.95

    def test_backface_culling_descarta_cara_trasera(self) -> None:
        bg = (12, 16, 20)
        pos = np.array([[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
        mats = np.zeros(1, dtype=np.int32)
        # Vista "front" mira desde +Z: CCW mirando a +Z se pinta; CW mirando a -Z se descarta.
        front_tri = Solid(pos, np.array([[0, 1, 2]], dtype=np.uint32), mats)
        back_tri = Solid(pos, np.array([[0, 2, 1]], dtype=np.uint32), mats)
        img_front = render_preview(front_tri, width=48, height=48, view="front", background=bg)
        img_back = render_preview(back_tri, width=48, height=48, view="front", background=bg)
        bg_arr = np.array(bg, dtype=np.uint8)
        assert np.any(img_front[..., :3] != bg_arr)
        assert np.all(img_back[..., :3] == bg_arr)

    def test_sabotaje_malla_vacia_sin_primer_plano(self) -> None:
        bg = (15, 20, 25)
        img = render_preview(Solid.empty(), width=64, height=64, view="iso", background=bg)
        assert np.all(img[..., :3] == np.array(bg, dtype=np.uint8))
        assert np.all(img[..., 3] == 255)
