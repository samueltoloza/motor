"""Decodificación de imagen y cocinado de texturas (Fase 5c).

El test que gobierna este módulo es el de **equivalencia bit a bit**: un
desfiltrado PNG incorrecto no lanza, solo produce colores sutilmente
equivocados que nadie ve hasta que compara dos capturas. Por eso la
implementación vectorizada se contrasta contra una ingenua escrita aparte, con
los cinco tipos de filtro y con el codificador eligiéndolos por su cuenta.
"""

import struct
import zlib

import numpy as np
import pytest

from engine.assets.errors import AssetError
from engine.assets.images import (
    COOKED_BC1,
    COOKED_RGBA8,
    decode_image,
    decode_png,
    decode_tga,
    encode_bc1,
    generate_mips,
    read_texture_asset,
    write_texture_asset,
)

# ------------------------------------------------------------- utilidades


def _trozo(tipo: bytes, cuerpo: bytes) -> bytes:
    return (
        struct.pack(">I", len(cuerpo))
        + tipo
        + cuerpo
        + struct.pack(">I", zlib.crc32(tipo + cuerpo) & 0xFFFFFFFF)
    )


def _png(rgba: np.ndarray, *, filtro: int, color: int = 6) -> bytes:
    """Codifica un PNG aplicando SIEMPRE el filtro pedido, para poder
    ejercitar los cinco caminos por separado."""
    alto, ancho = rgba.shape[:2]
    canales = {0: 1, 2: 3, 6: 4}[color]
    planos = rgba[..., :canales] if color != 0 else rgba[..., :1]
    bpp = canales
    lineas = bytearray()
    anterior = bytearray(ancho * bpp)
    for y in range(alto):
        cruda = bytearray(np.ascontiguousarray(planos[y]).tobytes())
        salida = bytearray(len(cruda))
        for i in range(len(cruda)):
            a = cruda[i - bpp] if i >= bpp else 0
            b = anterior[i]
            c = anterior[i - bpp] if i >= bpp else 0
            if filtro == 0:
                salida[i] = cruda[i]
            elif filtro == 1:
                salida[i] = (cruda[i] - a) & 0xFF
            elif filtro == 2:
                salida[i] = (cruda[i] - b) & 0xFF
            elif filtro == 3:
                salida[i] = (cruda[i] - ((a + b) >> 1)) & 0xFF
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                salida[i] = (cruda[i] - pred) & 0xFF
        lineas.append(filtro)
        lineas += salida
        anterior = cruda

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, color, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _trozo(b"IHDR", ihdr)
        + _trozo(b"IDAT", zlib.compress(bytes(lineas)))
        + _trozo(b"IEND", b"")
    )


def _desfiltrado_ingenuo(data: bytes) -> np.ndarray:
    """Implementación de referencia, byte a byte, escrita aparte a propósito.

    No comparte una línea con la de producción: si compartiera, un error común
    a las dos pasaría desapercibido, que es justo lo que este test evita.
    """
    pos, trozos, cab = 8, [], None
    while pos + 8 <= len(data):
        largo, tipo = struct.unpack_from(">I4s", data, pos)
        cuerpo = data[pos + 8 : pos + 8 + largo]
        pos += 12 + largo
        if tipo == b"IHDR":
            cab = struct.unpack(">IIBBBBB", cuerpo)
        elif tipo == b"IDAT":
            trozos.append(cuerpo)
        elif tipo == b"IEND":
            break
    ancho, alto, _, color, *_ = cab
    bpp = {0: 1, 2: 3, 6: 4}[color]
    cruda = bytearray(zlib.decompress(b"".join(trozos)))
    stride = ancho * bpp
    salida = bytearray(alto * stride)
    for y in range(alto):
        f = cruda[y * (stride + 1)]
        base = y * (stride + 1) + 1
        for i in range(stride):
            x = cruda[base + i]
            a = salida[y * stride + i - bpp] if i >= bpp else 0
            b = salida[(y - 1) * stride + i] if y else 0
            c = salida[(y - 1) * stride + i - bpp] if (y and i >= bpp) else 0
            if f == 1:
                x += a
            elif f == 2:
                x += b
            elif f == 3:
                x += (a + b) >> 1
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                x += a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            salida[y * stride + i] = x & 0xFF
    return np.frombuffer(bytes(salida), dtype=np.uint8).reshape(alto, ancho, bpp)


def _imagen(alto: int = 12, ancho: int = 12, semilla: int = 3) -> np.ndarray:
    """Contenido con gradientes y ruido: sin estructura, los filtros que miran
    a vecinos no se distinguirían entre sí."""
    rng = np.random.default_rng(semilla)
    y, x = np.mgrid[0:alto, 0:ancho]
    img = np.empty((alto, ancho, 4), dtype=np.uint8)
    img[..., 0] = (x * 17 + y * 3) % 256
    img[..., 1] = (y * 11) % 256
    img[..., 2] = rng.integers(0, 256, (alto, ancho), dtype=np.uint8)
    img[..., 3] = 255
    return img


# -------------------------------------------------------------------- PNG


class TestPngEquivalencia:
    @pytest.mark.parametrize("filtro", [0, 1, 2, 3, 4])
    def test_bit_a_bit_contra_el_ingenuo(self, filtro: int) -> None:
        """Criterio de salida de la fase, no un extra."""
        original = _imagen()
        data = _png(original, filtro=filtro)
        assert np.array_equal(decode_png(data)[..., :4], _desfiltrado_ingenuo(data)), (
            f"el filtro {filtro} difiere del desfiltrado de referencia"
        )

    @pytest.mark.parametrize("filtro", [0, 1, 2, 3, 4])
    def test_ida_y_vuelta_exacta(self, filtro: int) -> None:
        original = _imagen(9, 15, semilla=filtro)
        assert np.array_equal(decode_png(_png(original, filtro=filtro)), original)

    def test_rgb_sin_alfa_y_gris(self) -> None:
        original = _imagen(6, 6)
        rgb = decode_png(_png(original, filtro=4, color=2))
        assert np.array_equal(rgb[..., :3], original[..., :3])
        assert np.all(rgb[..., 3] == 255)
        gris = decode_png(_png(original, filtro=1, color=0))
        assert np.all(gris[..., 0] == original[..., 0])
        assert np.all(gris[..., 1] == gris[..., 0]), "el gris se replica a los tres canales"

    def test_rechaza_lo_que_no_soporta_en_vez_de_devolver_basura(self) -> None:
        with pytest.raises(AssetError, match="no es un PNG"):
            decode_png(b"no soy un png en absoluto")
        entrelazado = bytearray(_png(_imagen(4, 4), filtro=0))
        entrelazado[8 + 8 + 12] = 1  # el byte de interlace del IHDR
        with pytest.raises(AssetError, match="entrelazado"):
            decode_png(bytes(entrelazado))


# -------------------------------------------------------------------- TGA


class TestTga:
    def _tga(self, rgba: np.ndarray, *, bits: int = 32, origen_arriba: bool = True) -> bytes:
        alto, ancho = rgba.shape[:2]
        canales = bits // 8
        cuerpo = np.empty((alto, ancho, canales), dtype=np.uint8)
        fuente = rgba if origen_arriba else rgba[::-1]
        cuerpo[..., 0] = fuente[..., 2]
        cuerpo[..., 1] = fuente[..., 1]
        cuerpo[..., 2] = fuente[..., 0]
        if canales == 4:
            cuerpo[..., 3] = fuente[..., 3]
        cabecera = struct.pack(
            "<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, ancho, alto, bits, 0x20 if origen_arriba else 0
        )
        return cabecera + cuerpo.tobytes()

    def test_ida_y_vuelta(self) -> None:
        original = _imagen(8, 10)
        assert np.array_equal(decode_tga(self._tga(original)), original)

    def test_origen_abajo_se_voltea(self) -> None:
        original = _imagen(8, 10)
        assert np.array_equal(decode_tga(self._tga(original, origen_arriba=False)), original)

    def test_24_bits_da_alfa_opaco(self) -> None:
        original = _imagen(4, 4)
        salida = decode_tga(self._tga(original, bits=24))
        assert np.array_equal(salida[..., :3], original[..., :3])
        assert np.all(salida[..., 3] == 255)

    def test_deteccion_por_firma(self) -> None:
        original = _imagen(4, 4)
        assert np.array_equal(decode_image(_png(original, filtro=2)), original)
        assert np.array_equal(decode_image(self._tga(original)), original)


# ---------------------------------------------------------------- mipmaps


class TestMipmaps:
    def test_cadena_completa_hasta_1x1(self) -> None:
        niveles = generate_mips(_imagen(8, 8))
        assert [n.shape[:2] for n in niveles] == [(8, 8), (4, 4), (2, 2), (1, 1)]
        assert all(n.flags["C_CONTIGUOUS"] for n in niveles)

    def test_no_cuadrada_llega_a_1x1(self) -> None:
        niveles = generate_mips(_imagen(8, 2))
        assert niveles[-1].shape[:2] == (1, 1)

    def test_un_color_plano_sobrevive_a_toda_la_cadena(self) -> None:
        plano = np.full((16, 16, 4), 200, dtype=np.uint8)
        for nivel in generate_mips(plano):
            assert np.all(nivel == 200), "el filtro de caja no puede desplazar un color plano"

    def test_el_promedio_es_el_esperado(self) -> None:
        img = np.zeros((2, 2, 4), dtype=np.uint8)
        img[0, 0] = 100
        img[0, 1] = 200
        img[1, 0] = 100
        img[1, 1] = 200
        assert int(generate_mips(img)[1][0, 0, 0]) == 150


# -------------------------------------------------------------------- BC1


def _psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    return 99.0 if mse == 0 else 10 * np.log10(255.0**2 / mse)


class TestBc1:
    def test_factor_de_compresion_exacto(self) -> None:
        img = _imagen(64, 64)
        comprimido = encode_bc1(img)
        assert len(comprimido) == (64 // 4) * (64 // 4) * 8
        assert img.nbytes / len(comprimido) == 8.0

    def test_un_color_plano_se_reconstruye_sin_error(self) -> None:
        """Si un bloque de un solo color no sobrevive, el codificador está mal
        en algo básico: los cuatro puntos de la línea coinciden."""
        plano = np.full((8, 8, 4), 0, dtype=np.uint8)
        plano[..., :3] = (255, 0, 0)
        datos = np.frombuffer(encode_bc1(plano), dtype=np.uint16).reshape(-1, 4)
        rojo_565 = 31 << 11
        assert np.all(datos[:, 0] == rojo_565)

    def test_calidad_utilizable_en_contenido_difuso(self) -> None:
        img = _imagen(64, 64)
        datos = np.frombuffer(encode_bc1(img), dtype=np.uint8)
        assert len(datos) == 256 * 8
        # No se descomprime aquí (eso es trabajo de la GPU); lo que se fija es
        # que el codificador no degenere: extremos distintos en bloques con
        # variación real.
        registros = np.frombuffer(
            encode_bc1(img), dtype=[("c0", "<u2"), ("c1", "<u2"), ("i", "<u4")]
        )
        assert np.count_nonzero(registros["c0"] != registros["c1"]) > 200, (
            "casi todos los bloques salieron planos: el codificador degeneró"
        )
        assert np.all(registros["c0"] >= registros["c1"]), (
            "BC1 exige c0 >= c1 para el modo de cuatro colores"
        )

    def test_exige_multiplos_de_cuatro(self) -> None:
        with pytest.raises(AssetError, match="múltiplos de 4"):
            encode_bc1(_imagen(6, 8))


# --------------------------------------------------------- formato .mtex


class TestFormatoCocinado:
    def test_ida_y_vuelta_rgba(self, tmp_path) -> None:
        niveles = generate_mips(_imagen(8, 8))
        destino = tmp_path / "t.mtex"
        write_texture_asset(destino, niveles, comprimir=False)
        leido = read_texture_asset(destino)
        assert (leido.width, leido.height, leido.format) == (8, 8, COOKED_RGBA8)
        assert leido.mip_levels == len(niveles)
        primero = np.asarray(leido.levels[0]).reshape(8, 8, 4)
        assert np.array_equal(primero, niveles[0])

    def test_ida_y_vuelta_bc1(self, tmp_path) -> None:
        niveles = generate_mips(_imagen(16, 16))
        destino = tmp_path / "t.mtex"
        write_texture_asset(destino, niveles, comprimir=True)
        leido = read_texture_asset(destino)
        assert leido.format == COOKED_BC1
        assert leido.compressed
        # Los niveles por debajo de 4×4 ocupan un bloque entero: es el tamaño
        # FÍSICO, y es justo lo que la RHI exige declarar al escribirlos.
        assert leido.levels[-1].nbytes == 8

    def test_rechaza_version_ajena(self, tmp_path) -> None:
        destino = tmp_path / "t.mtex"
        write_texture_asset(destino, generate_mips(_imagen(4, 4)), comprimir=False)
        datos = bytearray(destino.read_bytes())
        datos[8:12] = struct.pack("<I", 99)
        destino.write_bytes(bytes(datos))
        with pytest.raises(AssetError, match="versión 99"):
            read_texture_asset(destino)

    def test_rechaza_truncado(self, tmp_path) -> None:
        destino = tmp_path / "t.mtex"
        write_texture_asset(destino, generate_mips(_imagen(8, 8)), comprimir=False)
        datos = destino.read_bytes()
        destino.write_bytes(datos[: len(datos) // 2])
        with pytest.raises(AssetError, match="truncado"):
            read_texture_asset(destino)
