"""El oyente y la ley de distancia (subsistema 27, criterio C19).

Una voz colocada en el mundo suena más floja cuanto más lejos está, y **cuánto**
más floja es una ley con número, no un gusto: `1/d²` desde una distancia de
referencia `d₀`, con error ≤ 1 % sobre una década medido del búfer de salida.

## Por qué `d₀` y no `1/d²` a secas

Sin distancia de referencia, la ganancia en `d → 0` tiende a infinito, y la
primera vez que el jugador se pone encima de una fuente la mezcla satura. Con
`d₀`, la ley es `(d₀/d)²` **acotada a 1 por debajo de `d₀`**: dentro de la esfera
de referencia el sonido no crece más. Es la misma decisión que toma cualquier
motor y aquí se escribe con su porqué en vez de heredarse.

`d₀ = 1,0` por omisión, y el criterio lo declara: la década que C19 mide va de
`d₀` a `10·d₀`, así que cambiar `d₀` cambia dónde se mide, no cuánto se atenúa.

## La reconciliación con la Fase 10, que es obligatoria

El criterio C4 de la Fase 10 exige **potencia total constante** dentro de 0,5 dB
al barrer el azimut. Con atenuación esa constancia ya no puede ser absoluta —una
voz lejana suena menos, ese es el punto— así que se enuncia **normalizada a la
ganancia de distancia**: a distancia fija, barrer el azimut conserva la potencia;
la distancia la escala entera, sin repartirla entre canales.

Los dos criterios se publican juntos porque medir uno sin el otro deja pasar
justo el error que los une: una ley de distancia metida dentro de la ley de
panorámica escalaría un canal y no el otro, y eso pasa C19 y rompe C4.
"""

import math

import numpy as np

#: Distancia de referencia por omisión. Dentro de ella la ganancia vale 1.
D0 = 1.0

#: Por debajo de esto, dos posiciones se consideran la misma y el azimut deja de
#: estar definido: una fuente exactamente en la cabeza no viene de ningún lado.
#: Devolver 0° en vez de un número arbitrario del `atan2` de dos ceros es lo que
#: evita que una fuente pegada al oyente salte de un canal a otro por ruido.
EPSILON = 1e-6


class Listener:
    """Dónde y hacia dónde oye el jugador. Lo mueve el juego cada frame.

    `frente` y `derecha` son los ejes del oyente en el mundo. Se le dan los dos
    en vez de derivar el segundo del primero porque derivarlo exige fijar un
    «arriba», y un oyente tumbado —un personaje derribado, una cámara cenital—
    tiene un arriba que no es (0,1,0). Se normalizan aquí: pasarlos sin
    normalizar escala la ganancia sin que nadie lo pida.
    """

    __slots__ = ("_forward", "_right", "d0", "position")

    def __init__(
        self,
        *,
        position: tuple[float, float, float] = (0.0, 0.0, 0.0),
        forward: tuple[float, float, float] = (0.0, 0.0, -1.0),
        right: tuple[float, float, float] = (1.0, 0.0, 0.0),
        d0: float = D0,
    ) -> None:
        if d0 <= 0.0:
            raise ValueError(f"d0={d0}: la distancia de referencia debe ser positiva")
        self.d0 = float(d0)
        self.position = tuple(float(c) for c in position)
        self._forward = _unit(forward, "frente")
        self._right = _unit(right, "derecha")

    def place(self, position, forward=None, right=None) -> None:
        """Mueve el oyente. Por frame, así que no valida de más ni asigna."""
        self.position = (float(position[0]), float(position[1]), float(position[2]))
        if forward is not None:
            self._forward = _unit(forward, "frente")
        if right is not None:
            self._right = _unit(right, "derecha")

    def distance_to(self, world_pos) -> float:
        dx = world_pos[0] - self.position[0]
        dy = world_pos[1] - self.position[1]
        dz = world_pos[2] - self.position[2]
        return math.sqrt(dx * dx + dy * dy + dz * dz)

    def gain_of(self, world_pos) -> float:
        """`(d₀/d)²`, acotada a 1 dentro de `d₀`. La ley que mide C19."""
        return gain_by_distance(self.distance_to(world_pos), self.d0)

    def azimuth_of(self, world_pos) -> float:
        """Grados en `[−90, +90]`, el dominio que la Fase 10 declaró.

        Dos canales dan un grado de libertad y el azimut tiene dos, así que una
        fuente **detrás** se proyecta al mismo sitio que su espejo delante. Es
        una limitación del estéreo, no de este código, y está en el ADR-0007.
        """
        dx = world_pos[0] - self.position[0]
        dy = world_pos[1] - self.position[1]
        dz = world_pos[2] - self.position[2]
        if dx * dx + dy * dy + dz * dz < EPSILON * EPSILON:
            return 0.0
        lateral = dx * self._right[0] + dy * self._right[1] + dz * self._right[2]
        frontal = dx * self._forward[0] + dy * self._forward[1] + dz * self._forward[2]
        # `atan2(lateral, |frontal|)` y no `atan2(lateral, frontal)`: con el
        # valor absoluto, una fuente detrás cae en el mismo azimut que su espejo
        # delante en vez de saltar a ±180°, que el dominio [−90, +90] recortaría
        # a los extremos — una fuente justo detrás sonaría todo por un canal.
        return math.degrees(math.atan2(lateral, abs(frontal)))


def gain_by_distance(d: float, d0: float = D0) -> float:
    """La ley, suelta y comprobable sin construir nada.

    Vive aquí y no dentro de `Listener` por lo mismo que `analytic_fall` y
    `raycast_brute_force`: un criterio necesita poder llamar a la ley sin montar
    la escena que la usa.
    """
    if d <= d0:
        return 1.0
    ratio = d0 / d
    return ratio * ratio


def gains_by_distance(d: np.ndarray, d0: float = D0) -> np.ndarray:
    """La misma ley, vectorizada. Para barrer una década de un tirón."""
    d = np.asarray(d, dtype=np.float64)
    ratio = np.divide(d0, d, out=np.ones_like(d), where=d > d0)
    return np.where(d <= d0, 1.0, ratio * ratio)


def _unit(v, name: str) -> tuple[float, float, float]:
    x, y, z = (float(c) for c in v)
    n = math.sqrt(x * x + y * y + z * z)
    if n < EPSILON or not math.isfinite(n):
        raise ValueError(f"el eje {name} del oyente es nulo o no finito: {v!r}")
    return (x / n, y / n, z / n)


__all__ = ["D0", "EPSILON", "Listener", "gain_by_distance", "gains_by_distance"]
