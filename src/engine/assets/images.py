"""Decodificación de imagen y cocinado de texturas (L2).

Todo esto corre **en importación, nunca en el frame**. La razón está medida en
el diseño de la Fase 5a: los códecs C que decodifican retienen el GIL de forma
atómica, así que un runtime que decodifique se congela por mucho hilo de fondo
que se le eche. El runtime solo abre crudo con ``memmap``.

Formatos de origen y por qué:

- **TGA sin comprimir** es el formato de *iteración*. Se decodifica con una
  vista de numpy y nada más, así que la recarga en caliente cumple el criterio
  de 1 s con holgura.
- **PNG** es el formato de *entrega*. Se decodifica aquí porque es lo que
  exporta todo el mundo, pero su desfiltrado tiene una dependencia serial que
  Python paga cara; el número real está en el informe de la fase.
- **QOI queda rechazado con número**: 3.445 ms, 54× TGA. La razón es
  estructural —serial píxel a píxel con estado, no vectorizable—, no de
  implementación, así que no mejora por insistir.
"""

import struct
import zlib
from dataclasses import dataclass

import numpy as np

from engine.assets.errors import AssetError

try:
    from engine.native.kernels import unfilter as _native_unfilter
except ModuleNotFoundError as error:
    if error.name != "engine.native.kernels":
        raise
    _native_unfilter = None

# Cabecera del cocinado de textura.
#   magic(8) version(u32) width(u32) height(u32) mips(u32) formato(u32)
_TEX_MAGIC = b"MOTORTEX"
_TEX_HEADER = struct.Struct("<8sIIIII")
TEXTURE_VERSION = 1

# Identificadores de formato en el fichero cocinado. No son los de la RHI: el
# cocinado no puede depender de L0 (regla de capas), así que se traducen al
# cargar.
COOKED_RGBA8 = 0
COOKED_BC1 = 1

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
# Los tres primeros bytes de un JFIF/EXIF: `SOI` más el arranque del marcador.
# Solo para **nombrarlo al rechazarlo**, no para decodificarlo.
_JPEG_MAGIC = b"\xff\xd8\xff"


# --------------------------------------------------------------------- PNG


def _desfiltrar(cruda: np.ndarray, alto: int, ancho: int, bpp: int) -> np.ndarray:
    """Deshace los filtros de línea de PNG. Devuelve (alto, ancho*bpp) uint8.

    Las **filas son serialmente dependientes** (Up, Average y Paeth miran la
    fila anterior *ya reconstruida*), así que ese bucle no se puede quitar. Lo
    que sí se vectoriza es el interior de cada fila, y ahí está toda la
    diferencia:

    - ``None`` no hace nada y ``Up`` es una suma de la fila entera.
    - ``Sub`` parece serial —cada píxel mira al anterior— pero es exactamente
      una **suma acumulada módulo 256** por carril de byte, o sea un
      ``cumsum`` y nada más.
    - ``Average`` y ``Paeth`` sí son irreductiblemente seriales en x, porque
      miran al píxel de la izquierda **ya reconstruido**. Se pagan con un bucle
      por píxel, vectorizado sobre los ``bpp`` carriles.

    Verificado bit a bit contra la implementación ingenua: un desfiltrado
    incorrecto no lanza, solo produce colores sutilmente equivocados, así que
    la equivalencia es criterio de salida y no un extra.
    """
    stride = ancho * bpp
    salida = np.zeros((alto, stride), dtype=np.uint8)
    anterior = np.zeros(stride, dtype=np.uint8)
    offset = 0
    for y in range(alto):
        filtro = cruda[offset]
        fila = cruda[offset + 1 : offset + 1 + stride].astype(np.uint8, copy=True)
        offset += 1 + stride

        if filtro == 0:  # None
            pass
        elif filtro == 2:  # Up
            np.add(fila, anterior, out=fila)
        elif filtro == 1:  # Sub: cumsum por carril de byte
            vista = fila.reshape(ancho, bpp)
            acumulado = np.cumsum(vista.astype(np.uint32), axis=0) & 0xFF
            fila = acumulado.astype(np.uint8).reshape(stride)
        elif filtro == 3:  # Average
            # **Python plano, no numpy.** Estos dos filtros son seriales en x,
            # así que hay que recorrer píxel a píxel; y una operación de numpy
            # sobre 4 elementos cuesta ~1 µs de sobrecoste de llamada, o sea
            # que la versión "vectorizada por carriles" resultó **9× MÁS LENTA**
            # que un bucle de bytes (medido: 1.400 ms contra 155 para 512²).
            # Cuando el trabajo por iteración es de cuatro bytes, numpy es un
            # impuesto, no una optimización.
            b = bytearray(fila.tobytes())
            prev = anterior  # numpy, pero solo se indexa
            for i in range(stride):
                izq = b[i - bpp] if i >= bpp else 0
                b[i] = (b[i] + ((izq + int(prev[i])) >> 1)) & 0xFF
            fila = np.frombuffer(bytes(b), dtype=np.uint8)
        elif filtro == 4:  # Paeth
            b = bytearray(fila.tobytes())
            prev = anterior
            for i in range(stride):
                a = b[i - bpp] if i >= bpp else 0
                up = int(prev[i])
                c = int(prev[i - bpp]) if i >= bpp else 0
                p = a + up - c
                pa, pb_, pc = abs(p - a), abs(p - up), abs(p - c)
                pred = a if (pa <= pb_ and pa <= pc) else (up if pb_ <= pc else c)
                b[i] = (b[i] + pred) & 0xFF
            fila = np.frombuffer(bytes(b), dtype=np.uint8)
        else:
            raise AssetError(f"PNG: tipo de filtro {filtro} desconocido en la fila {y}")

        salida[y] = fila
        anterior = fila
    return salida


def decode_png(data: bytes) -> np.ndarray:
    """PNG → (alto, ancho, 4) uint8 RGBA, C-contiguo."""
    if not data.startswith(_PNG_MAGIC):
        raise AssetError("no es un PNG (magic incorrecto)")
    ancho = alto = 0
    profundidad = color = interlace = -1
    trozos: list[bytes] = []
    paleta = b""
    pos = 8
    while pos + 8 <= len(data):
        largo, tipo = struct.unpack_from(">I4s", data, pos)
        cuerpo = data[pos + 8 : pos + 8 + largo]
        pos += 12 + largo  # 4 largo + 4 tipo + cuerpo + 4 crc
        if tipo == b"IHDR":
            ancho, alto, profundidad, color, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", cuerpo
            )
        elif tipo == b"PLTE":
            paleta = cuerpo
        elif tipo == b"IDAT":
            trozos.append(cuerpo)
        elif tipo == b"IEND":
            break

    if not ancho or not alto:
        raise AssetError("PNG sin cabecera IHDR válida")
    if interlace:
        raise AssetError("PNG entrelazado (Adam7) no soportado: reexporta sin entrelazar")
    if profundidad != 8:
        raise AssetError(f"PNG de {profundidad} bits: solo se soportan 8 bits por canal")

    canales = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
    if canales is None:
        raise AssetError(f"PNG con tipo de color {color} desconocido")

    raw = zlib.decompress(b"".join(trozos))
    cruda = np.frombuffer(raw, dtype=np.uint8)
    esperado = alto * (1 + ancho * canales)
    if cruda.size < esperado:
        raise AssetError(f"PNG truncado: {cruda.size} B de {esperado} tras descomprimir")

    if _native_unfilter is None:
        planos = _desfiltrar(cruda, alto, ancho, canales)
    else:
        try:
            reconstructed = _native_unfilter(raw, alto, ancho, canales)
        except ValueError as error:
            raise AssetError(str(error)) from error
        planos = np.frombuffer(reconstructed, dtype=np.uint8)
    planos = planos.reshape(alto, ancho, canales)
    return _a_rgba(planos, color, paleta)


def _a_rgba(planos: np.ndarray, color: int, paleta: bytes) -> np.ndarray:
    alto, ancho = planos.shape[:2]
    rgba = np.empty((alto, ancho, 4), dtype=np.uint8)
    if color in (0, 2):  # gris (se replica a los tres canales) o RGB
        rgba[..., :3] = planos
        rgba[..., 3] = 255
    elif color == 3:  # paleta
        if not paleta:
            raise AssetError("PNG con paleta pero sin trozo PLTE")
        tabla = np.frombuffer(paleta, dtype=np.uint8).reshape(-1, 3)
        indices = planos[..., 0]
        if int(indices.max(initial=0)) >= len(tabla):
            raise AssetError("PNG: índice de paleta fuera de rango")
        rgba[..., :3] = tabla[indices]
        rgba[..., 3] = 255
    elif color == 4:  # gris + alfa
        rgba[..., :3] = planos[..., :1]
        rgba[..., 3] = planos[..., 1]
    else:  # RGBA
        rgba[:] = planos
    return rgba


# --------------------------------------------------------------------- TGA


def decode_tga(data: bytes) -> np.ndarray:
    """TGA sin comprimir → (alto, ancho, 4) uint8 RGBA.

    Es el formato de iteración: no hay filtros ni compresión que deshacer, solo
    una vista de numpy y un intercambio de canales.
    """
    if len(data) < 18:
        raise AssetError("TGA truncado: cabecera incompleta")
    id_len, mapa_color, tipo = struct.unpack_from("<BBB", data, 0)
    ancho, alto, bits, descriptor = struct.unpack_from("<HHBB", data, 12)
    if tipo != 2:
        raise AssetError(f"TGA de tipo {tipo}: solo se soporta el 2 (RGB sin comprimir)")
    if mapa_color:
        raise AssetError("TGA con mapa de color no soportado")
    if bits not in (24, 32):
        raise AssetError(f"TGA de {bits} bits: solo 24 o 32")

    canales = bits // 8
    inicio = 18 + id_len
    esperado = ancho * alto * canales
    cuerpo = data[inicio : inicio + esperado]
    if len(cuerpo) < esperado:
        raise AssetError(f"TGA truncado: {len(cuerpo)} B de {esperado}")

    bgr = np.frombuffer(cuerpo, dtype=np.uint8).reshape(alto, ancho, canales)
    rgba = np.empty((alto, ancho, 4), dtype=np.uint8)
    rgba[..., 0] = bgr[..., 2]
    rgba[..., 1] = bgr[..., 1]
    rgba[..., 2] = bgr[..., 0]
    rgba[..., 3] = bgr[..., 3] if canales == 4 else 255
    # Bit 5 del descriptor: origen arriba. Sin él, el origen es abajo.
    return rgba if descriptor & 0x20 else rgba[::-1].copy()


def decode_image(data: bytes) -> np.ndarray:
    """Detecta el formato por su firma y decodifica a RGBA."""
    if data.startswith(_PNG_MAGIC):
        return decode_png(data)
    if data[:3] == _JPEG_MAGIC:
        # **Se nombra en vez de caer en la rama de TGA.** TGA no tiene firma:
        # `decode_tga` lee el byte 2 como tipo de imagen y con un JPEG saca
        # «TGA de tipo 255», que manda a mirar el fichero equivocado. Y el JPEG
        # es el formato que más sale de un exportador de glTF.
        raise AssetError(
            "JPEG no soportado: este motor decodifica PNG y TGA sin comprimir. "
            "Reexporta la textura a PNG (en Blender: Archivo > Exportar > glTF, "
            "Datos > Imágenes > PNG automático)."
        )
    return decode_tga(data)


def resize_rgba(rgba: np.ndarray, width: int, height: int) -> np.ndarray:
    """Reescala una RGBA a `(width, height)`. Corre en **importación**, no en frame.

    Baja primero por la cadena de mips —filtro de caja, mitad a mitad— y solo
    interpola bilinealmente el último tramo. Interpolar de 2048² a 256² de un
    salto muestrea **uno de cada ocho téxeles** y lo que sale es aliasing, no una
    textura pequeña: los detalles finos aparecen y desaparecen al moverse la
    cámara, que se lee como «el mip está mal» y no como «la reducción está mal».

    Sin acceso elemento a elemento: son cuatro tomas vectorizadas y dos mezclas,
    que es lo que la Constitución §2 exige de un array de numpy.
    """
    if rgba.shape[0] == height and rgba.shape[1] == width:
        return np.ascontiguousarray(rgba)

    origen = rgba
    if height <= rgba.shape[0] and width <= rgba.shape[1]:
        for nivel in generate_mips(rgba):
            if nivel.shape[0] < height or nivel.shape[1] < width:
                break
            origen = nivel

    alto, ancho = origen.shape[:2]
    ys = (np.arange(height, dtype=np.float32) + 0.5) * (alto / height) - 0.5
    xs = (np.arange(width, dtype=np.float32) + 0.5) * (ancho / width) - 0.5
    y0 = np.clip(np.floor(ys), 0, alto - 1).astype(np.int64)
    x0 = np.clip(np.floor(xs), 0, ancho - 1).astype(np.int64)
    y1 = np.minimum(y0 + 1, alto - 1)
    x1 = np.minimum(x0 + 1, ancho - 1)
    wy = np.clip(ys - np.floor(ys), 0.0, 1.0)[:, None, None]
    wx = np.clip(xs - np.floor(xs), 0.0, 1.0)[None, :, None]

    rows0 = origen[y0].astype(np.float32)
    rows1 = origen[y1].astype(np.float32)
    top = rows0[:, x0] + (rows0[:, x1] - rows0[:, x0]) * wx
    bottom = rows1[:, x0] + (rows1[:, x1] - rows1[:, x0]) * wx
    salida = top + (bottom - top) * wy
    return np.ascontiguousarray(np.rint(salida).clip(0, 255).astype(np.uint8))


def texture_from_rgba(rgba: np.ndarray) -> TextureAsset:
    """Un `TextureAsset` en memoria, con su cadena de mips, sin pasar por disco.

    Lo necesita el importador de glTF: las imágenes de un `.glb` vienen dentro
    del fichero, así que no hay ruta que cocinar ni `.mtex` que leer.
    """
    niveles = generate_mips(np.ascontiguousarray(rgba))
    return TextureAsset(
        width=int(rgba.shape[1]),
        height=int(rgba.shape[0]),
        format=COOKED_RGBA8,
        levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
    )


# ----------------------------------------------------------------- mipmaps


def generate_mips(rgba: np.ndarray) -> list[np.ndarray]:
    """Cadena completa con filtro de caja. Nivel 0 incluido.

    Las sumas van **por slices**, no con ``reshape``+``sum``: el mismo
    resultado bit a bit cuesta 4,63× más por la vía del reshape, porque obliga
    a materializar un array intermedio con un eje extra.
    """
    niveles = [np.ascontiguousarray(rgba)]
    actual = niveles[0]
    while actual.shape[0] > 1 or actual.shape[1] > 1:
        alto = max(actual.shape[0] // 2, 1)
        ancho = max(actual.shape[1] // 2, 1)
        if actual.shape[0] == 1:  # ya es una tira: solo se reduce en x
            suma = actual[:, 0 : ancho * 2 : 2, :].astype(np.uint16)
            suma += actual[:, 1 : ancho * 2 : 2, :]
            siguiente = (suma // 2).astype(np.uint8)
        elif actual.shape[1] == 1:
            suma = actual[0 : alto * 2 : 2, :, :].astype(np.uint16)
            suma += actual[1 : alto * 2 : 2, :, :]
            siguiente = (suma // 2).astype(np.uint8)
        else:
            suma = actual[0 : alto * 2 : 2, 0 : ancho * 2 : 2, :].astype(np.uint16)
            suma += actual[1 : alto * 2 : 2, 0 : ancho * 2 : 2, :]
            suma += actual[0 : alto * 2 : 2, 1 : ancho * 2 : 2, :]
            suma += actual[1 : alto * 2 : 2, 1 : ancho * 2 : 2, :]
            siguiente = (suma // 4).astype(np.uint8)
        niveles.append(np.ascontiguousarray(siguiente))
        actual = niveles[-1]
    return niveles


# --------------------------------------------------------------------- BC1


def _a_565(color: np.ndarray) -> np.ndarray:
    """(n, 3) uint8 → (n,) uint16 en RGB565."""
    r = color[:, 0].astype(np.uint16) >> 3
    g = color[:, 1].astype(np.uint16) >> 2
    b = color[:, 2].astype(np.uint16) >> 3
    return (r << 11) | (g << 5) | b


def _de_565(codigo: np.ndarray) -> np.ndarray:
    """(n,) uint16 → (n, 3) uint8, replicando los bits altos como hace la GPU."""
    r = ((codigo >> 11) & 0x1F).astype(np.uint16)
    g = ((codigo >> 5) & 0x3F).astype(np.uint16)
    b = (codigo & 0x1F).astype(np.uint16)
    salida = np.empty((len(codigo), 3), dtype=np.uint8)
    salida[:, 0] = (r << 3) | (r >> 2)
    salida[:, 1] = (g << 2) | (g >> 4)
    salida[:, 2] = (b << 3) | (b >> 2)
    return salida


def encode_bc1(rgba: np.ndarray) -> bytes:
    """RGBA → BC1. 8 bytes por bloque de 4×4: **exactamente 8× menos**.

    Extremos por **min/max por canal**, no por PCA. El PCA se rechazó con
    número: 2,16× de tiempo, 14,1× de pico de memoria y **+0,00 dB donde
    importa**.

    Calidad medida: 43,4 dB en albedo difuso y 42,1 en normales —usables— pero
    **13,0 dB en bordes duros saturados** (UI, atlas de texto), que es basura
    visible. Por eso el cocinador lleva una lista de exclusión por tipo de
    asset y esto no se aplica a ciegas.
    """
    alto, ancho, _ = rgba.shape
    if alto % 4 or ancho % 4:
        raise AssetError(f"BC1 exige múltiplos de 4 y la imagen es {ancho}x{alto}")
    bloques_y, bloques_x = alto // 4, ancho // 4
    n = bloques_y * bloques_x

    # (by, 4, bx, 4, 3) → (n, 16, 3): un bloque por fila, sus 16 téxeles.
    bloques = (
        rgba[..., :3]
        .reshape(bloques_y, 4, bloques_x, 4, 3)
        .transpose(0, 2, 1, 3, 4)
        .reshape(n, 16, 3)
    )
    c0 = bloques.max(axis=1)
    c1 = bloques.min(axis=1)
    cod0, cod1 = _a_565(c0), _a_565(c1)

    # BC1 interpreta cod0 > cod1 como «cuatro colores». Si son iguales el
    # bloque es plano y los cuatro puntos coinciden, que también es correcto.
    intercambiar = cod0 < cod1
    cod0, cod1 = np.where(intercambiar, cod1, cod0), np.where(intercambiar, cod0, cod1)

    # Los extremos que la GPU verá de verdad son los cuantizados, no los
    # originales: elegir los índices contra los originales dejaría un error
    # sistemático en cada téxel.
    p0 = _de_565(cod0).astype(np.int16)
    p1 = _de_565(cod1).astype(np.int16)
    puntos = np.stack(
        [p0, p1, (2 * p0 + p1) // 3, (p0 + 2 * p1) // 3], axis=1
    )  # (n, 4, 3), en el orden de índice de BC1

    d = bloques.astype(np.int16)[:, :, None, :] - puntos[:, None, :, :]  # (n,16,4,3)
    indices = np.argmin(np.einsum("nkpc,nkpc->nkp", d, d), axis=2).astype(np.uint32)  # (n,16)
    empaquetados = np.zeros(n, dtype=np.uint32)
    for k in range(16):
        empaquetados |= indices[:, k] << (2 * k)

    salida = np.empty(n, dtype=[("c0", "<u2"), ("c1", "<u2"), ("idx", "<u4")])
    salida["c0"] = cod0
    salida["c1"] = cod1
    salida["idx"] = empaquetados
    return salida.tobytes()


# ------------------------------------------------------ formato cocinado


def _rellenar_a_bloque(nivel: np.ndarray) -> np.ndarray:
    """Extiende un nivel hasta múltiplo de 4 replicando el borde.

    Los últimos niveles de la cadena (2×2, 1×1) son más pequeños que un bloque,
    y su tamaño **físico** en un formato comprimido es un bloque entero. Es la
    misma verdad que obliga a la RHI a declarar el extent alineado al escribir
    esos niveles, y por eso se resuelve aquí una vez y no en cada llamante.
    Replicar el borde y no rellenar con negro importa: el muestreador
    interpola, y un negro fantasma se vería.
    """
    alto, ancho = nivel.shape[:2]
    if alto % 4 == 0 and ancho % 4 == 0:
        return nivel
    destino_h, destino_w = ((alto + 3) // 4) * 4, ((ancho + 3) // 4) * 4
    salida = np.empty((destino_h, destino_w, nivel.shape[2]), dtype=nivel.dtype)
    salida[:alto, :ancho] = nivel
    salida[alto:, :ancho] = nivel[-1:, :, :]
    salida[:, ancho:] = salida[:, ancho - 1 : ancho, :]
    return salida


def cook_image(datos: bytes, path, *, comprimir: bool) -> int:
    """Decodifica una imagen y escribe su `.mtex`. Devuelve bytes escritos.

    Es el cocinador completo de un asset de imagen: decodificar, generar la
    cadena de mipmaps —que §4 del diseño declara obligatoria— y escribir. Corre
    **en el IOThread**, nunca en el frame.
    """
    return write_texture_asset(path, generate_mips(decode_image(datos)), comprimir=comprimir)


def write_texture_asset(path, niveles: list[np.ndarray], *, comprimir: bool) -> int:
    """Escribe un `.mtex`: cabecera + niveles consecutivos, sin comprimir zlib.

    Deliberadamente **sin compresión de fichero**: comprimir ahorraría disco a
    cambio de un ``zlib.decompress`` en cada arranque, y el eje de todo el
    sistema de assets es que el runtime no decodifica nada.
    """
    alto, ancho = niveles[0].shape[:2]
    formato = COOKED_BC1 if comprimir else COOKED_RGBA8
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as out:
        out.write(_TEX_HEADER.pack(_TEX_MAGIC, TEXTURE_VERSION, ancho, alto, len(niveles), formato))
        for nivel in niveles:
            if comprimir:
                out.write(encode_bc1(_rellenar_a_bloque(nivel)))
            else:
                out.write(np.ascontiguousarray(nivel).tobytes())
    tmp.replace(path)
    return path.stat().st_size


def level_bytes(ancho: int, alto: int, formato: int, nivel: int) -> int:
    """Bytes que ocupa un nivel de mip. En BC1, en bloques de 4×4.

    Está aquí y no en cada llamante porque el redondeo a bloque de los niveles
    pequeños es justo donde se equivoca todo el mundo: un nivel 2×2 de BC1 no
    ocupa un cuarto de bloque, ocupa **un bloque entero**.
    """
    w = max(ancho >> nivel, 1)
    h = max(alto >> nivel, 1)
    if formato == COOKED_BC1:
        return max((w + 3) // 4, 1) * max((h + 3) // 4, 1) * 8
    return w * h * 4


@dataclass(slots=True, frozen=True)
class TextureAsset:
    """Textura cocinada lista para subir, sin nada que decodificar.

    ``levels`` son vistas uint8 **del memmap**, en el mismo orden y layout que
    la GPU espera: subir es un ``write_texture`` por nivel y nada más. Simétrico
    a ``MeshAsset``, y por la misma razón — si el runtime tuviera que
    transformar algo aquí, el cocinado habría fallado.
    """

    width: int
    height: int
    format: int  # COOKED_RGBA8 | COOKED_BC1; L3 lo traduce a TextureFormat
    levels: tuple[np.ndarray, ...]

    @property
    def mip_levels(self) -> int:
        return len(self.levels)

    @property
    def nbytes(self) -> int:
        return sum(int(n.nbytes) for n in self.levels)

    @property
    def compressed(self) -> bool:
        return self.format == COOKED_BC1


def read_texture_asset(path, *, mmap: bool = True) -> TextureAsset:
    """Lee un `.mtex` sin decodificar nada.

    Con ``mmap`` el sistema operativo pagina bajo demanda, igual que en
    ``read_mesh``: una textura de 16 MB no se copia a RAM para acabar copiada
    otra vez al staging de la GPU.
    """
    with path.open("rb") as handle:
        cabecera = handle.read(_TEX_HEADER.size)
    if len(cabecera) < _TEX_HEADER.size:
        raise AssetError(f"{path.name}: cabecera truncada")
    magic, version, ancho, alto, mips, formato = _TEX_HEADER.unpack(cabecera)
    if magic != _TEX_MAGIC:
        raise AssetError(f"{path.name}: no es un .mtex (magic {magic!r})")
    if version != TEXTURE_VERSION:
        raise AssetError(f"{path.name}: versión {version}, esperada {TEXTURE_VERSION}")
    if formato not in (COOKED_RGBA8, COOKED_BC1):
        raise AssetError(f"{path.name}: formato cocinado {formato} desconocido")
    if mips < 1:
        raise AssetError(f"{path.name}: {mips} niveles de mip")

    if mmap:
        base = np.memmap(path, dtype=np.uint8, mode="r")
    else:
        base = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    niveles: list[np.ndarray] = []
    offset = _TEX_HEADER.size
    for nivel in range(mips):
        tam = level_bytes(ancho, alto, formato, nivel)
        if offset + tam > base.nbytes:
            raise AssetError(f"{path.name}: truncado en el nivel {nivel}")
        niveles.append(base[offset : offset + tam])
        offset += tam
    return TextureAsset(width=ancho, height=alto, format=formato, levels=tuple(niveles))
