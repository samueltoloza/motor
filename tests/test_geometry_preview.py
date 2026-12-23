"""Tests del renderizador ortográfico y codificador PNG sin GPU (`G7` + regresiones)."""

import numpy as np
import pytest

from engine.assets import GltfMaterial, MeshAsset, decode_image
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
        png1 = render_quad_preview(solid, size=255, background=bg, materials=mats)
        png2 = render_quad_preview(solid, size=255, background=bg, materials=mats)
        assert png1 == png2

        img = decode_image(png1)
        # H-C6: size impar exacto y divisor simétrico en 127.
        assert img.shape == (255, 255, 4)
        assert np.all(img[127, :, :3] == 52)
        assert np.all(img[:, 127, :3] == 52)
        assert np.all(img[..., 3] == 255)

        q_front = img[:127, :127, :3]
        q_right = img[:127, 128:, :3]
        q_top = img[128:, :127, :3]
        q_iso = img[128:, 128:, :3]

        quads = (q_front, q_right, q_top, q_iso)
        for i in range(4):
            for j in range(i + 1, 4):
                assert not np.array_equal(quads[i], quads[j])

        bg_arr = np.asarray(bg, dtype=np.uint8)
        for q in quads:
            fg = np.any(q != bg_arr, axis=2)
            assert 0.05 < float(fg.mean()) < 0.95

        with pytest.raises(GeometryError):
            render_quad_preview(solid, size=8.5)  # type: ignore[arg-type]

    def test_zbuffer_orden_profundidad_y_silueta_simetrica(self) -> None:
        # Plano trasero azul en z=0.0, delantero rojo en z=0.01, lejano verde en z=-1e7 (H-C4).
        pos = np.array(
            [
                [-1, -1, 0.0],
                [1, -1, 0.0],
                [1, 1, 0.0],
                [-1, 1, 0.0],
                [-0.5, -0.5, 0.01],
                [0.5, -0.5, 0.01],
                [0.5, 0.5, 0.01],
                [-0.5, 0.5, 0.01],
                [-1, -1, -1e7],
                [1, -1, -1e7],
                [0, 1, -1e7],
            ],
            dtype=np.float32,
        )
        faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7], [8, 9, 10]], dtype=np.uint32)
        mats = np.array([0, 0, 1, 1, 2], dtype=np.int32)
        palette = [(0, 0, 255), (255, 0, 0), (0, 255, 0)]
        img = render_preview(
            Solid(pos, faces, mats),
            width=64,
            height=64,
            view="front",
            background=(10, 20, 30),
            materials=palette,
        )
        # El centro debe ser rojo (delantero), no azul (trasero), con RGB en orden correcto.
        assert img[32, 32, 0] > 150
        assert img[32, 32, 2] == 0
        assert img[32, 32, 3] == 255

        # H-C8: en salto de profundidad, oscurece siempre el plano cercano (rojo).
        pos2 = np.array(
            [
                [-1, -1, -10.0],
                [1, -1, -10.0],
                [1, 1, -10.0],
                [-1, 1, -10.0],
                [-0.5, -0.5, 10.0],
                [0.5, -0.5, 10.0],
                [0.5, 0.5, 10.0],
                [-0.5, 0.5, 10.0],
            ],
            dtype=np.float32,
        )
        faces2 = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.uint32)
        im2 = render_preview(
            Solid(pos2, faces2, np.array([0, 0, 1, 1], dtype=np.int32)),
            width=64,
            height=64,
            view="front",
            background=(10, 20, 30),
            materials=[(0, 0, 255), (255, 0, 0)],
        )
        # Borde superior e inferior del cuadrado rojo: ambos lados oscurecidos deben ser rojos.
        col = im2[:, 32, :3]
        red_rows = np.nonzero(col[:, 0] > 50)[0]
        top_edge = col[red_rows[0]]
        bot_edge = col[red_rows[-1]]
        assert top_edge[0] < im2[32, 32, 0] and top_edge[2] == 0
        assert bot_edge[0] < im2[32, 32, 0] and bot_edge[2] == 0
        # Y la fila inmediatamente encima (azul) NO debe estar oscurecida.
        assert col[red_rows[0] - 1, 2] == col[red_rows[0] - 2, 2]

    def test_materiales_negativos_validacion_y_encuadre(self) -> None:
        pos = np.array([[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
        f = np.array([[0, 1, 2]], dtype=np.uint32)
        # H-C1: -1 no debe colisionar con 1 ni con len(palette)-1 (5).
        im_m1 = render_preview(
            Solid(pos, f, np.array([-1], dtype=np.int32)), width=32, height=32, view="front"
        )
        im_1 = render_preview(
            Solid(pos, f, np.array([1], dtype=np.int32)), width=32, height=32, view="front"
        )
        im_5 = render_preview(
            Solid(pos, f, np.array([5], dtype=np.int32)), width=32, height=32, view="front"
        )
        assert not np.array_equal(im_m1[16, 16, :3], im_1[16, 16, :3])
        assert not np.array_equal(im_m1[16, 16, :3], im_5[16, 16, :3])

        # H-C2: submeshes vacías dan -1 y valores inválidos lanzan GeometryError.
        v6 = np.zeros((6, 8), dtype=np.float32)
        v6[:3, :3] = pos
        v6[3:, :3] = pos + np.array([0.0, 0.0, 0.1], dtype=np.float32)
        idx6 = np.arange(6, dtype=np.uint32)
        im_unmat = render_preview(
            MeshAsset(v6, idx6, ()),
            width=32,
            height=32,
            view="front",
            materials=[(1.0, 0.0, 0.0)],
        )
        assert im_unmat[16, 16, 0] != im_unmat[16, 16, 2] or im_unmat[16, 16, 0] < 180
        with pytest.raises(GeometryError):
            render_preview(MeshAsset(v6, idx6, ((-3, 3, 0),)), width=16, height=16, view="front")
        with pytest.raises(GeometryError):
            render_preview(MeshAsset(v6, np.arange(4, dtype=np.uint32), ()), width=16, height=16)

        # H-C3 / H-C7: materiales y background inválidos lanzan GeometryError.
        with pytest.raises(GeometryError):
            render_preview(
                Solid.box((1, 1, 1)), width=16, height=16, materials=[(float("nan"), 0, 0)]
            )
        with pytest.raises(GeometryError):
            render_preview(
                Solid.box((1, 1, 1)), width=16, height=16, materials=np.array([[1, 0, 0]])
            )
        with pytest.raises(GeometryError):
            render_preview(Solid.empty(), width=8, height=8, background=(300, 0, 0))
        with pytest.raises(GeometryError):
            render_preview(Solid.empty(), width=8, height=8, background=(1, 2, 3, 0))  # type: ignore[arg-type]

        # H-C4: vértice no referenciado lejano no rompe encuadre.
        b = Solid.box((1.0, 1.0, 1.0))
        b_unused = Solid(
            np.vstack([b.positions, np.array([[1000.0, 0.0, 0.0]], dtype=np.float32)]),
            b.faces,
            b.face_materials,
        )
        bg = (10, 20, 30)
        im_norm = render_preview(b, width=64, height=64, view="front", background=bg)
        im_un = render_preview(b_unused, width=64, height=64, view="front", background=bg)
        assert np.array_equal(im_norm, im_un)

        # H-C5: sólido diminuto válido (1e-6) se sigue renderizando.
        im_tiny = render_preview(
            Solid.box((1e-6, 1e-6, 1e-6)), width=64, height=64, view="iso", background=bg
        )
        assert int(np.any(im_tiny[..., :3] != np.array(bg, dtype=np.uint8), axis=2).sum()) > 100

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
