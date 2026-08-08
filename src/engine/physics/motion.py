"""Velocidad, masa y gravedad (subsistema 22 de la Fase 11, criterio C12).

Hasta aquí el motor tenía colisión pero no **movimiento**: `CollisionWorld`
separa cuerpos que ya se solapan, y quien los movía era el juego, a mano, en
`games/colonia/gameplay.mover`. Eso basta para agentes que caminan sobre un
plano y no basta para nada más: sin velocidad no hay proyectil, sin masa no hay
empujón y sin gravedad no hay salto.

## El integrador, y la corrección al diseño v5

El diseño declaraba **Euler semi-implícito**. Está medido que **no puede pasar
C12**, y no por poco. Con `dt = 1/60` y 60 pasos, contra `h = ½·g·t² = 4,90332`:

| integrador | altura caída | error |
|---|---|---|
| Euler explícito (el *sabotaje* de C12) | 4,82160 m | **1,667 %** |
| Euler semi-implícito (el *declarado*) | 4,98505 m | **1,667 %** |
| **Verlet de velocidad** (el implementado) | 4,90332 m | **0,000 %** |

Los dos Euler yerran **la misma magnitud**, uno por arriba y otro por abajo: el
semi-implícito suma `n(n+1)/2` pasos de `g·dt²` y el explícito `n(n−1)/2`,
mientras que la verdad es `n²/2`. O sea que C12, tal y como estaba escrito, era
**infalsable en los dos sentidos a la vez**: el integrador declarado suspendía
con 1,667 % y su sabotaje suspendía con 1,667 % — el criterio no distinguía uno
de otro. La v5 lo dio por bueno sin ejecutarlo.

Verlet de velocidad para aceleración constante:

```
p ← p + v·dt + ½·g·dt²
v ← v + g·dt
```

El término `½·g·dt²` es justo la diferencia entre `n²/2` y los dos sesgos de
arriba, así que la caída sale **exacta**, no aproximada. Sigue siendo
simpléctico, igual que el semi-implícito, así que no se paga estabilidad por
ello. Con esto el sabotaje (explícito, 1,667 %) sí suspende y C12 discrimina.

Lo que el panel sí acertó y se mantiene: con `dt = 1/240` el explícito baja a
0,417 % y **aprobaría**. Por eso C12 fija `dt = 1/60` dentro del criterio en vez
de dejarlo al banco — un criterio cuyo veredicto depende de un parámetro que el
banco elige no es un criterio.

## Masa

Se guarda la **masa inversa**, no la masa. Dos razones, y la segunda es la que
manda: `w = 0` es exactamente «inmóvil», sin ninguna rama especial ni ningún
infinito flotando por el código; y el reparto de una corrección entre dos
cuerpos es `w_i/(w_i+w_j)`, que con masas habría que escribir como
`m_j/(m_i+m_j)` —con los subíndices cruzados—, y ese cruce es un error que no
lanza: reparte al revés y los pesados salen despedidos.
"""

import numpy as np

#: Gravedad terrestre, en unidades de mundo por segundo al cuadrado. El motor no
#: tiene escala física declarada; esto es un valor por omisión, no una constante
#: de la naturaleza. Un juego con otra escala pasa la suya.
GRAVEDAD = 9.80665

#: El paso que fija el criterio C12. No es «el paso del motor»: es el paso con
#: el que el criterio está calibrado, y medir con otro cambia lo que el criterio
#: significa (a 1/240 el integrador equivocado también aprueba).
DT_CRITERIO = 1.0 / 60.0


def integrar(
    pos: np.ndarray,
    vel: np.ndarray,
    *,
    dt: float,
    gravedad: np.ndarray | tuple | None = None,
    inv_masa: np.ndarray | None = None,
) -> None:
    """Un paso de Verlet de velocidad, **in-place** sobre `pos` y `vel`.

    In-place porque son columnas del ECS: devolver arrays nuevos obligaría a
    copiarlos de vuelta y asignaría por frame, que es lo que la Constitución §5
    prohíbe en régimen permanente.

    `gravedad` es un vector `(3,)`; sin él no se aplica ninguna. `inv_masa` es
    `(n,)`: los cuerpos con `w = 0` **no aceleran** —son inmóviles o cinemáticos—
    pero sí conservan la velocidad que ya llevaran, porque un cuerpo cinemático
    es uno que se mueve por guion y al que la gravedad no afecta.
    """
    if pos.shape != vel.shape:
        raise ValueError(f"pos {pos.shape} y vel {vel.shape} no casan")
    if pos.dtype != np.float32 or vel.dtype != np.float32:
        raise ValueError("pos y vel deben ser float32: son columnas del ECS")
    dt32 = np.float32(dt)
    if gravedad is None:
        pos += vel * dt32
        return
    g = np.asarray(gravedad, dtype=np.float32)
    if inv_masa is None:
        acel = g
    else:
        # `w > 0` y no `w != 0`: una masa inversa negativa es un dato corrupto, y
        # acelerar hacia arriba por él sería un fallo que se diagnostica mirando
        # la gravedad, que es el sitio equivocado.
        acel = np.where((inv_masa > 0.0)[:, None], g, np.float32(0.0)).astype(np.float32)
    # El orden importa y es el de Verlet: la posición usa la velocidad VIEJA más
    # el término `½·a·dt²`, y la velocidad se actualiza después. Mover con la
    # velocidad ya actualizada y sin ese término es el semi-implícito, que a
    # dt = 1/60 sobreestima la caída un 1,667 % — lo mismo que el explícito
    # subestima. Ver la tabla del docstring del módulo.
    pos += vel * dt32 + acel * np.float32(0.5 * dt * dt)
    vel += acel * dt32


def aplicar_impulso(vel: np.ndarray, impulso: np.ndarray, inv_masa: np.ndarray) -> None:
    """`v += J·w`, in-place. Un cuerpo con `w = 0` no se inmuta, como debe."""
    vel += np.asarray(impulso, dtype=np.float32) * inv_masa[:, None]


def masas_a_inversas(masa: np.ndarray) -> np.ndarray:
    """`(n,)` de masas → masas inversas. Masa ≤ 0 significa **inmóvil**.

    Se acepta 0 y negativo en vez de rechazarlos porque «masa 0» es la forma
    natural de escribir «esto no se mueve» en un editor, y traducirlo aquí es
    mejor que obligar a cada llamante a acordarse de la convención.
    """
    masa = np.asarray(masa, dtype=np.float32)
    return np.where(masa > 0.0, 1.0 / np.where(masa > 0.0, masa, 1.0), 0.0).astype(np.float32)


def caida_analitica(t: float, g: float = GRAVEDAD) -> float:
    """`½·g·t²`. El oráculo de C12, escrito una vez y en el motor.

    Vive aquí y no en el test porque el criterio compara contra **la física**, y
    una fórmula que solo existe dentro de su propio test es una fórmula que
    nadie puede contradecir.
    """
    return 0.5 * g * t * t


__all__ = [
    "DT_CRITERIO",
    "GRAVEDAD",
    "aplicar_impulso",
    "caida_analitica",
    "integrar",
    "masas_a_inversas",
]
