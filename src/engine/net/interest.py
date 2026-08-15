"""Subsistema 47 de la Fase 13 — el interés por cliente.

Qué entidades ve cada cliente. Es la pieza que decide el techo de la fase, y el
panel dejó tres cosas medidas que este módulo tiene escritas encima:

**El radio es un parámetro normativo, no un detalle.** El coste por cliente se
multiplica por **13** entre radio 3 y radio 96 sobre el mismo mundo, así que un
número de escala sin radio declarado no es un dato. Todo lo que se publique aquí
va como terna `(entidades, densidad, radio)`.

**Los 45,6 µs/cliente que el diseño heredaba solo salen a radio 6**, o sea un
cliente que ve **40 de 20.000** entidades —el 0,2 % del mundo— con un campo de
visión de 1/40 del ancho del mapa. A los 24 m que la fase declara jugables, el
panel midió **171,1–210,2 µs/cliente** en bucle y **109,9–154,5** vectorizado.

**Vectorizar compra poco, y por debajo de ~100 clientes es peor.** Medido por el
panel: cociente bucle/vectorizado de **0,28–0,33 a 10 clientes** (el vectorizado
pierde), 0,74–0,80 a 50, y solo pasa de 1 a partir de ~200. La razón está en el
desglose: a 1.000 clientes y radio 24, el **87 %** del tiempo es trabajo de numpy
proporcional a `candidatos × clientes`, no interpretación de Python. Vectorizar
no quita ese trabajo, solo el envoltorio.

## El techo no es ninguno de los dos de la Constitución

Ni el de ~5.000 entidades en bucle de Python ni el de 10⁵–10⁶ elementos
vectorizados. Lo que manda es una magnitud que la §4 no tiene: **pares
cliente-entidad por tick**. En el muro medido por el panel son 5,7·10⁵ pares
—dentro de la banda que la Constitución da por buena para lo vectorizado— y
cuestan 124–316 ms, o sea entre dos y seis ticks.

Sobre esta máquina el interés vectorizado sostiene del orden de **2,5·10⁵ pares
por tick** dentro de 50 ms. Ese es el número que decide cuántos clientes caben, y
va con su terna.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: Parámetros normativos de la fase (diseño v2 §3). Están aquí y no en el banco
#: porque son **parte de cualquier número que se publique**: el mismo código con
#: otro radio da otro techo, y sin la terna delante los dos números parecen
#: comparables.
NORMATIVE_RADIUS = 24.0
NORMATIVE_DENSITY = 0.347  # entidades por m², 20.000 en 240×240
NORMATIVE_ENTITIES = 20_000


@dataclass(slots=True)
class InterestSet:
    """Qué ve cada cliente, en forma CSR.

    `members[offsets[i]:offsets[i+1]]` son las entidades que ve el cliente `i`.
    No es una lista de listas: eso sería un objeto por cliente y por tick, que es
    lo que la Constitución §5 prohíbe en el camino caliente.
    """

    offsets: np.ndarray
    members: np.ndarray
    #: Candidatos que hubo que mirar. El cociente contra `len(members)` es el
    #: desperdicio de la rejilla: el panel midió **2,2× a radio 24** y **11,3× a
    #: radio 6**. Sube cuando el tamaño de celda no casa con el radio.
    candidates: int = 0

    def __len__(self) -> int:
        return max(len(self.offsets) - 1, 0)

    @property
    def pairs(self) -> int:
        """Pares cliente-entidad. **Es la magnitud que decide el techo**, no el
        número de clientes ni el de entidades por separado."""
        return int(self.members.size)

    @property
    def waste(self) -> float:
        """Candidatos mirados por cada entidad que de verdad entra."""
        return self.candidates / self.pairs if self.pairs else 0.0

    def for_client(self, i: int) -> np.ndarray:
        return self.members[self.offsets[i] : self.offsets[i + 1]]


def visible(
    grid,
    clients_xz: np.ndarray,
    entities_xz: np.ndarray,
    *,
    radius: float = NORMATIVE_RADIUS,
) -> InterestSet:
    """Lo que cada cliente ve. La rejilla tiene que estar reconstruida.

    Todos los clientes a la vez: el bucle de dentro va sobre las celdas del
    anillo, no sobre los clientes, que es lo que permite que el eje que se quiere
    escalar no sea el que se recorre en Python.
    """
    offsets, members, candidates = grid.within_radius(clients_xz, entities_xz, radius)
    return InterestSet(offsets=offsets, members=members, candidates=candidates)


def visible_all(clients: int, entities: int) -> InterestSet:
    """**El sabotaje declarado de C5**: mandar el mundo entero a todos.

    Vive en el módulo y no en el banco para que el criterio no reescriba la
    función que juzga — la misma razón por la que `triangle_slope` acabó dentro
    de `engine.terrain` en la Fase 12.

    No es un caso teórico: es lo que hace cualquier servidor antes de tener
    interés, y es contra lo que hay que medir los bytes que salen (C10).
    """
    members = np.tile(np.arange(entities, dtype=np.int32), clients)
    offsets = np.arange(clients + 1, dtype=np.int64) * entities
    return InterestSet(offsets=offsets, members=members, candidates=clients * entities)


def visible_nearest_only(grid, clients_xz: np.ndarray, entities_xz: np.ndarray) -> InterestSet:
    """**El segundo sabotaje de C5**: mandar solo el vecino más próximo.

    Lo pidió el panel porque el primero no basta. A radio pequeño, un cliente en
    el extremo del mapa ve **una** entidad, así que «0 fuera del radio» lo cumple
    también quien manda solo la más cercana: el sabotaje pasaba **60 de 60**. La
    mitad de C5 que lo caza es la que exige ver **todas** las de dentro.
    """
    chosen = grid.nearest(clients_xz, entities_xz, rings=2)
    valid = chosen >= 0
    members = chosen[valid].astype(np.int32)
    offsets = np.zeros(len(clients_xz) + 1, dtype=np.int64)
    np.cumsum(valid.astype(np.int64), out=offsets[1:])
    return InterestSet(offsets=offsets, members=members, candidates=int(members.size))


def visible_blind_at_edge(
    grid,
    clients_xz: np.ndarray,
    entities_xz: np.ndarray,
    *,
    radius: float = NORMATIVE_RADIUS,
) -> InterestSet:
    """**El tercer sabotaje de C5, y lo encontró la revisión de la Fase 13.**

    Mete la posición del cliente hacia dentro antes de consultar, que es la forma
    natural de «arreglar» un índice de celda que se sale de la rejilla. El
    resultado es que un cliente del filo mira el vecindario de otro punto: se
    pierde lo que tiene al lado y recibe lo que no ve.

    Vale como sabotaje porque **pasaba 250 tests**: el banco de la Fase 13
    colocaba a los clientes lejos del borde, así que el `clip` no cambiaba nada y
    el defecto era invisible. Sin cubrir quedaba el **36,7 % del mundo**.
    """
    origin = np.asarray(grid.origin, dtype=np.float32)
    side = np.array([grid.cells_x, grid.cells_z], dtype=np.float32) * grid.cell_size
    clamped = np.clip(
        np.asarray(clients_xz, dtype=np.float32), origin + radius, origin + side - radius
    )
    offsets, members, candidates = grid.within_radius(clamped, entities_xz, radius)
    return InterestSet(offsets=offsets, members=members, candidates=candidates)


def expected_views(radius: float, density: float = NORMATIVE_DENSITY) -> float:
    """Cuántas entidades debería ver un cliente, según la terna.

    Es el oráculo de C5: sin él, «ve todas las de dentro» se comprueba contra sí
    mismo. Con densidad 0,347 y radio 24 son **628** — el banco publica la
    diferencia contra lo medido, que en un mundo finito es menor porque los
    clientes del borde ven medio círculo.
    """
    return float(np.pi * radius * radius * density)
