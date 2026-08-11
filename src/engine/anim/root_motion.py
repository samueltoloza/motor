"""Subsistema 42 de la Fase 12 — root motion.

Un clip de marcha lleva el avance del personaje **dentro**: su nodo raíz se
desplaza 1,52 m a lo largo del ciclo. Eso está bien para reproducirlo en el
sitio, pero un personaje que se mueve por el mundo necesita lo contrario — que
ese desplazamiento salga de la pose y se aplique a su transformación.

De ahí las dos mitades de este módulo:

1. **Extraer** el delta de la raíz entre frames y devolverlo como movimiento del
   personaje (`RootMotion`).
2. **Quitarlo** de la pose (`strip_root`), o el personaje avanza **dos veces**:
   una porque su transformación se mueve y otra porque su esqueleto se aleja
   dentro de él. Ese es el sabotaje declarado de C9, y el panel lo midió: 2,000
   contra 4,000, o sea **100 % de error**.

## El salto del ciclo

La raíz de un clip cíclico va de 0 a −1,52 y luego vuelve a 0 de golpe. Restar
posiciones sin más da un delta de **+1,52 m hacia atrás** en el frame del
cierre: el personaje pega un salto a su punto de partida una vez por zancada.
Por eso `advance` necesita que le digan que el ciclo dio la vuelta y cuánto
avanza un ciclo entero — dos datos que el grafo tiene y la pose no.
"""

from __future__ import annotations

import numpy as np


def strip_root(pose, node: int = 0):
    """Devuelve la pose con la traslación de ese nodo puesta a cero.

    **La copia no es opcional.** `sample_clip` devuelve arrays recién creados,
    pero un llamante que reutilice la pose —o una futura caché de poses— vería
    su raíz borrada por debajo, y el personaje se quedaría plantado en el sitio
    sin que nada fallara.
    """
    t, r, s = pose
    t = np.array(t, dtype=np.float32, copy=True)
    t[node] = 0.0
    return t, r, s


def root_translation(pose, node: int = 0) -> np.ndarray:
    """La traslación local de la raíz en esa pose. `(3,)` float64."""
    return np.asarray(pose[0][node], dtype=np.float64).copy()


class RootMotion:
    """Acumula el desplazamiento del personaje a partir de la raíz del clip.

    Lo que se acumula es el **delta entre frames**, no la posición absoluta de
    la raíz: así el personaje sigue avanzando al pasar de un ciclo al siguiente
    y al cambiar de clip a mitad de una transición, que es cuando la posición
    absoluta de la raíz salta.
    """

    __slots__ = ("_node", "_previous", "position")

    def __init__(self, node: int = 0) -> None:
        self._node = int(node)
        self._previous: np.ndarray | None = None
        self.position = np.zeros(3, dtype=np.float64)

    @property
    def node(self) -> int:
        return self._node

    def reset(self, pose=None, *, position=None) -> None:
        """Reengancha el acumulador a una pose, sin producir movimiento.

        Hace falta al arrancar y después de un `play`: sin esto, el primer
        `advance` compara contra `None` —y devuelve cero, que es correcto— o
        contra la raíz del clip anterior, que sería un salto.
        """
        self._previous = None if pose is None else root_translation(pose, self._node)
        if position is not None:
            self.position = np.asarray(position, dtype=np.float64).copy()

    def advance(self, pose, *, cycled: bool = False, cycle_advance=None) -> np.ndarray:
        """Delta de este frame, y lo acumula en `position`.

        `cycled` dice que la fase dio la vuelta en este frame, y
        `cycle_advance` cuánto se desplaza la raíz en un ciclo entero. Sin los
        dos, el frame del cierre devuelve el ciclo entero **con el signo
        cambiado**: el personaje vuelve de un salto a donde empezó, una vez por
        zancada.
        """
        actual = root_translation(pose, self._node)
        if self._previous is None:
            self._previous = actual
            return np.zeros(3, dtype=np.float64)
        delta = actual - self._previous
        if cycled and cycle_advance is not None:
            delta = delta + np.asarray(cycle_advance, dtype=np.float64)
        self._previous = actual
        self.position = self.position + delta
        return delta


class FootLock:
    """Clava el pie de apoyo corrigiendo la posición del **personaje**.

    Es la otra forma de sacar el movimiento de una animación: en vez de creerle
    a la raíz del clip, se le cree a los pies. Mientras un pie apoya, no puede
    moverse respecto al suelo; si la pose dice que se movió, quien se movió mal
    es el personaje, y se le corrige.

    **Existe por el criterio C8.** Al mezclar dos marchas de zancadas distintas
    —0,38 m y 0,64 m por medio ciclo— la pose mezclada pone el pie en medio de
    los dos sitios, y ninguna sincronización de fase lo arregla: es geometría,
    no ritmo. Medido sin esto: **33,75 %** de deslizamiento contra un umbral del
    30 %. El subsistema 41 dejó la causa aislada y esta es su respuesta.

    Corrige solo en el **plano**. La vertical la lleva el propio clip —el
    balanceo de cadera es parte del gesto— y corregirla aplanaría la marcha.
    """

    __slots__ = ("_anchor", "_node", "_plane")

    def __init__(self, *, plane: tuple[int, ...] = (0, 2)) -> None:
        self._node: int | None = None
        self._anchor: np.ndarray | None = None
        self._plane = tuple(plane)

    @property
    def anchored_node(self) -> int | None:
        """El nodo clavado ahora mismo, o `None` si no hay ninguno."""
        return self._node

    def release(self) -> None:
        """Suelta el ancla. El siguiente `correction` vuelve a engancharse."""
        self._node = None
        self._anchor = None

    def correction(self, foot_world: np.ndarray, node: int | None) -> np.ndarray:
        """Cuánto hay que mover al personaje para que ese pie no se haya movido.

        `foot_world` es dónde está el pie **con la posición actual del personaje
        ya aplicada**. Devuelve el desplazamiento a sumar a esa posición.

        Al cambiar de pie de apoyo se reengancha en vez de corregir: la
        distancia entre los dos pies no es deslizamiento, es geometría, y
        corregirla teletransportaría al personaje media zancada en un frame.
        """
        if node is None:
            self.release()
            return np.zeros(3, dtype=np.float64)
        actual = np.asarray(foot_world, dtype=np.float64)
        if node != self._node or self._anchor is None:
            self._node = node
            self._anchor = actual.copy()
            return np.zeros(3, dtype=np.float64)
        delta = np.zeros(3, dtype=np.float64)
        for eje in self._plane:
            delta[eje] = self._anchor[eje] - actual[eje]
        return delta
