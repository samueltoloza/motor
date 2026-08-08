"""Ley de panorama y su decodificador (L2) — subsistema 4 de la Fase 10.

Aquí está **la teoría cerrada**, y por eso vive separada del mezclador y del
dispositivo: el criterio C4 mide el azimut recuperado del búfer de salida contra
esta ley, y una ley que se comprueba contra su propia implementación no
comprueba nada.

Dos decisiones, ambas del ADR-0007 y ambas con número:

1. **Ley de potencia constante** (seno-coseno), no lineal. La lineal tiene un
   agujero de potencia en el centro —medido aquí abajo— y ese agujero es lo
   único que separa la ley sana de la rota: **una ley rota leída con su propio
   decodificador da 0,000° de error**. Ese espejo es el error de la Fase 8
   repetido en otro subsistema, y hay un test que exige que las dos convenciones
   **no** coincidan.
2. **Dominio `[−90°, +90°]`.** Con dos canales hay una sola diferencia de
   amplitud, o sea **un grado de libertad**, y el azimut tiene dos: el cono de
   confusión delante/detrás no se resuelve. Restringir el dominio no es aflojar
   el criterio; es no medir lo que el estéreo no puede dar.
"""

import numpy as np

#: Extremos del arco frontal, en grados. Fuera de aquí el estéreo no informa.
AZIMUT_MIN = -90.0
AZIMUT_MAX = 90.0


def _normalizar(azimut_grados):
    """Azimut → parámetro `t ∈ [0, 1]`, con 0 = izquierda dura."""
    az = np.clip(np.asarray(azimut_grados, dtype=np.float64), AZIMUT_MIN, AZIMUT_MAX)
    return (az - AZIMUT_MIN) / (AZIMUT_MAX - AZIMUT_MIN)


def ganancias(azimut_grados):
    """Ganancias `(L, R)` de potencia constante. `L² + R² = 1` exacto.

    Es la ley del motor. Su decodificador es `azimut_de_ganancias`, y la pareja
    está cerrada: `azimut_de_ganancias(ganancias(θ)) == θ` en todo el dominio.
    """
    t = _normalizar(azimut_grados)
    angulo = t * (np.pi / 2.0)
    return np.cos(angulo), np.sin(angulo)


def ganancias_lineales(azimut_grados):
    """La ley **rota**, para el sabotaje: `L = 1−t`, `R = t`.

    Suena plausible y tiene un agujero de potencia en el centro. Está aquí, y no
    en el test, porque el sabotaje declarado tiene que poder ejecutarse contra el
    mismo mezclador que la ley sana.
    """
    t = _normalizar(azimut_grados)
    return 1.0 - t, t


def azimut_de_ganancias(izquierda, derecha):
    """Decodificador **derivado de la ley**, no ajustado a ella.

    De `L = cos(φ)` y `R = sin(φ)` sale `φ = atan2(R, L)` sin más álgebra, y de
    ahí el azimut. Que la derivación sea de una línea es el punto: un
    decodificador con constantes de ajuste sería un segundo modelo, y dos
    modelos que se persiguen siempre acaban coincidiendo.
    """
    phi = np.arctan2(np.asarray(derecha, dtype=np.float64), np.asarray(izquierda, dtype=np.float64))
    t = phi / (np.pi / 2.0)
    return AZIMUT_MIN + t * (AZIMUT_MAX - AZIMUT_MIN)


def azimut_de_bloque(bloque: np.ndarray) -> float:
    """Azimut leído **del búfer de salida**, que es lo que mide el criterio.

    Se usa la energía por canal (RMS) y no la muestra suelta: una muestra
    cualquiera puede caer en un cruce por cero de la onda y decir cualquier cosa.
    """
    bloque = np.asarray(bloque, dtype=np.float64)
    if bloque.ndim != 2 or bloque.shape[1] != 2:
        raise ValueError(f"se esperaba un bloque estéreo (n, 2) y llegó {bloque.shape}")
    rms = np.sqrt(np.mean(bloque**2, axis=0))
    if rms.sum() <= 0.0:
        raise ValueError("bloque en silencio: no hay azimut que leer")
    return float(azimut_de_ganancias(rms[0], rms[1]))


def potencia_db(izquierda, derecha) -> np.ndarray:
    """Potencia total en dB. Constante = 0 dB para la ley sana, por definición."""
    p = np.asarray(izquierda, dtype=np.float64) ** 2 + np.asarray(derecha, dtype=np.float64) ** 2
    return 10.0 * np.log10(np.maximum(p, 1e-12))


__all__ = [
    "AZIMUT_MAX",
    "AZIMUT_MIN",
    "azimut_de_bloque",
    "azimut_de_ganancias",
    "ganancias",
    "ganancias_lineales",
    "potencia_db",
]
