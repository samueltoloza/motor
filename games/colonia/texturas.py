"""Texturas de terreno procedimentales para la colonia.

**Esto es contenido del juego, no del motor.** Genera con numpy —que ya está en
la lista blanca— y entrega ``TextureAsset``, así que entra por el mismo camino
que cualquier textura cocinada: mipmaps, clase de tamaño y capa del array.

Por qué procedimental y no un fichero: el motor lee PNG y TGA (Fase 5c), y los
packs de assets suelen venir en JPEG, que **no está soportado y no se puede
añadir sin enmendar la Constitución §2**. Generar es la vía que no toca la lista
blanca, no cuesta disco y se parametriza — la misma función da césped, césped
nevado y nieve moviendo un número.
"""

import numpy as np

from engine.assets import COOKED_RGBA8, TextureAsset


def _ruido(lado: int, octavas: int, semilla: int) -> np.ndarray:
    """Ruido fractal **tileable**, en [0, 1].

    Tileable importa: una textura de terreno se repite, y una costura se ve
    inmediatamente. Se consigue sumando senos de frecuencia entera sobre el
    lado, que por construcción encajan consigo mismos en el borde.
    """
    rng = np.random.default_rng(semilla)
    y, x = np.mgrid[0:lado, 0:lado].astype(np.float32)
    total = np.zeros((lado, lado), dtype=np.float32)
    amplitud = 1.0
    suma = 0.0
    for o in range(octavas):
        f = float(2 ** (o + 1))
        fase_x, fase_y = rng.uniform(0, 2 * np.pi, 2)
        onda = np.sin(2 * np.pi * f * x / lado + fase_x) * np.cos(2 * np.pi * f * y / lado + fase_y)
        onda += np.sin(2 * np.pi * f * (x + y) / lado + fase_y)
        total += amplitud * onda
        suma += amplitud
        amplitud *= 0.55
    total /= suma * 2.0
    total -= total.min()
    return (total / max(total.max(), 1e-6)).astype(np.float32)


def _grano(lado: int, semilla: int, escala: float = 0.12) -> np.ndarray:
    """Grano fino sin correlación: es lo que evita que se vea «plástico»."""
    rng = np.random.default_rng(semilla + 977)
    return (rng.random((lado, lado), dtype=np.float32) - 0.5) * escala


def cesped(lado: int = 256, semilla: int = 7) -> np.ndarray:
    """Césped: verdes con variación de tono, saturación y densidad."""
    base = _ruido(lado, 5, semilla)
    parches = _ruido(lado, 2, semilla + 31)
    rgba = np.empty((lado, lado, 4), dtype=np.uint8)
    # El verde de la hierba varía sobre todo en TONO y luminosidad, no en canal
    # rojo puro: mezclar entre dos verdes reales da mejor resultado que sumar
    # ruido a un verde fijo.
    oscuro = np.array([46, 82, 34], dtype=np.float32)
    claro = np.array([124, 168, 74], dtype=np.float32)
    seco = np.array([150, 148, 78], dtype=np.float32)
    t = np.clip(base * 0.75 + parches * 0.35, 0, 1)[..., None]
    color = oscuro + (claro - oscuro) * t
    # Manchas secas donde el ruido de baja frecuencia es alto.
    sequedad = np.clip((parches - 0.62) * 3.2, 0, 1)[..., None]
    color = color + (seco - color) * sequedad
    color += (_grano(lado, semilla) * 255.0)[..., None]
    rgba[..., :3] = np.clip(color, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255
    return rgba


def nieve(lado: int = 256, semilla: int = 11) -> np.ndarray:
    """Nieve: casi blanca, con sombras **azuladas** y brillo de cristales.

    Dos detalles que separan «nieve» de «blanco»: las sombras de la nieve tiran
    a azul —la luz que se dispersa dentro del hielo pierde el rojo— y hay
    destellos puntuales de cristales, que son pocos píxeles muy brillantes.
    """
    dunas = _ruido(lado, 4, semilla)
    micro = _ruido(lado, 7, semilla + 13)
    rgba = np.empty((lado, lado, 4), dtype=np.uint8)
    sombra = np.array([198, 212, 236], dtype=np.float32)  # azulada
    luz = np.array([252, 253, 255], dtype=np.float32)
    t = np.clip(dunas * 0.7 + micro * 0.45, 0, 1)[..., None]
    color = sombra + (luz - sombra) * t
    # Cristales: el 0,7 % de los téxeles, saturados al máximo.
    rng = np.random.default_rng(semilla + 401)
    destellos = rng.random((lado, lado)) > 0.993
    color[destellos] = 255.0
    color += (_grano(lado, semilla, 0.05) * 255.0)[..., None]
    rgba[..., :3] = np.clip(color, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255
    return rgba


def nevar(base: np.ndarray, cantidad: float = 0.5, semilla: int = 23) -> np.ndarray:
    """Cubre de nieve una textura existente. ``cantidad`` va de 0 a 1.

    No es un `lerp` a blanco: la nieve **se acumula por zonas** —primero en las
    depresiones y en las zonas claras, luego en todo—, así que la máscara es
    ruido con umbral móvil. Con un `lerp` plano la transición se ve como niebla
    en vez de como nieve.
    """
    lado = base.shape[0]
    manto = nieve(lado, semilla)
    acumulacion = _ruido(lado, 3, semilla + 7)
    # El umbral baja con `cantidad`: a 0 no cubre nada, a 1 lo cubre todo.
    umbral = 1.0 - np.clip(cantidad, 0.0, 1.0)
    mascara = np.clip((acumulacion - umbral) * 4.0, 0.0, 1.0)
    # Borde suave y con grano: una máscara limpia se ve recortada.
    mascara = np.clip(mascara + _grano(lado, semilla, 0.25), 0.0, 1.0)[..., None]
    salida = np.empty_like(base)
    mezcla = (
        base[..., :3].astype(np.float32) * (1 - mascara)
        + manto[..., :3].astype(np.float32) * mascara
    )
    salida[..., :3] = np.clip(mezcla, 0, 255).astype(np.uint8)
    salida[..., 3] = 255
    return salida


def como_asset(rgba: np.ndarray) -> TextureAsset:
    """Empaqueta una textura RGBA como asset del motor, con su cadena de mips.

    Los mipmaps no son opcionales: sin ellos, un terreno visto en perspectiva
    hierve. El motor los genera con el mismo código que usa el cocinador.
    """
    from engine.assets import generate_mips

    niveles = generate_mips(np.ascontiguousarray(rgba))
    return TextureAsset(
        width=rgba.shape[1],
        height=rgba.shape[0],
        format=COOKED_RGBA8,
        levels=tuple(np.ascontiguousarray(n).reshape(-1) for n in niveles),
    )
