"""Time-slicing de decisiones (L3).

Reparte los agentes en S turnos y garantiza que **todos** deciden en S frames.
Trae su propio instrumento de verificación porque, sin él, «time-slicing» es
indistinguible de «algunos agentes nunca deciden» — y el panel de diseño midió
justo eso: un criterio mal instrumentado daba PASA con **0 de 4.000 agentes**
decidiendo.

Dos cosas que el diseño creía y que la medición corrigió:

- **No hay un óptimo de S por coste.** El «valle» que publicaba la v1 (1/4 y 1/8
  a 80 ns/agente contra 126 sin trocear) era deriva entre bloques: refutado por
  pareado (1,06), por el instrumento original en procesos limpios (1,02/0,92/
  1,15) y por 21 procesos limpios (1,06). El coste por agente es plano dentro del
  ruido entre 1/4 y 1/16 y ~20 % peor en los extremos. **S se elige por la
  latencia que el juego tolera, no por un óptimo de coste del ±6 %.**
- **El trabajo se reparte, no se concentra.** Hacer todo el trabajo del ciclo en
  el frame de la rebanada cuesta 1,32× más de media y produce picos de **22–35×
  la mediana**; repartiéndolo, 3,6–4,2×. La mediana no ve esos picos: por eso el
  criterio publica el máximo del ciclo.
"""

import numpy as np

# Centinela de «este agente no ha decidido nunca». No es 0 ni -1: el frame 0 es
# un frame válido y -1 en un contador sin signo es el máximo. Un centinela que se
# confunde con un valor real es cómo un instrumento roto da PASA.
NUNCA = np.int64(-(2**62))


class SliceScheduler:
    """Reparte índices en S turnos y mide la latencia de decisión real.

    Uso::

        turnos = SliceScheduler(slices=8, capacity=20_000)
        # por frame:
        vista = turnos.current(n_agentes)     # los índices de este turno
        ...decidir sobre esos agentes...
        turnos.mark(vista, frame_index)       # registra que decidieron
        turnos.advance()
    """

    __slots__ = ("_ultimo", "capacity", "slices", "turn")

    def __init__(self, slices: int, capacity: int) -> None:
        if slices < 1:
            raise ValueError(f"slices={slices}: al menos 1")
        if capacity <= 0:
            raise ValueError(f"capacidad {capacity}: debe ser positiva")
        self.slices = slices
        self.capacity = capacity
        self.turn = 0
        # Frame en que cada agente decidió por última vez.
        self._ultimo = np.full(capacity, NUNCA, dtype=np.int64)

    @property
    def last_seen(self) -> np.ndarray:
        """En qué frame se atendió a cada agente. **Estado, no telemetría.**

        Es público desde el subsistema 31: el gameplay tiene que poder declarar
        este array como parte de su scratch para que viaje en la partida, y
        alcanzarlo por `_ultimo` era romper la frontera motor/juego — lo cazó el
        auditor de `test_slice`, que es la tercera fase seguida en que encuentra
        un agujero de API real.
        """
        return self._ultimo

    def current(self, n: int) -> slice:
        """Los agentes del turno actual, como ``slice`` con salto.

        Se devuelve un ``slice`` y no una lista de índices a propósito: rebanar
        con salto produce una **vista**, sin copia ni asignación por frame.

        Advertencia declarada: con **una** tabla esto reparte todos los agentes,
        pero con varios arquetipos hay que repartir el turno *entre* tablas, y
        entonces la garantía de cobertura deja de salir gratis. El panel no lo
        midió y queda como deuda declarada de la fase.
        """
        if n > self.capacity:
            raise ValueError(f"{n} agentes sobre una capacidad de {self.capacity}")
        return slice(self.turn, n, self.slices)

    def mark(self, seleccion: slice, frame: int) -> None:
        """Registra que los agentes de esta rebanada acaban de decidir."""
        self._ultimo[seleccion] = frame

    def advance(self) -> None:
        self.turn = (self.turn + 1) % self.slices

    # -- instrumento del criterio 2 ---------------------------------------

    def max_latency(self, frame: int, n: int) -> int:
        """Frames transcurridos desde la decisión más antigua **viva**.

        Es ground truth por entidad, no un contador de confianza: se calcula
        sobre el estado real de los agentes.
        """
        if n == 0:
            return 0
        ultimos = self._ultimo[:n]
        vivos = ultimos != NUNCA
        if not vivos.any():
            return 0
        return int(frame - ultimos[vivos].min())

    def never_decided(self, n: int) -> int:
        """Cuántos agentes no han decidido **nunca**.

        El criterio exige cero. Sin esta cuenta, una latencia máxima pequeña es
        compatible con que la mayoría de los agentes jamás haya decidido: la
        latencia solo mira a los que sí.
        """
        if n == 0:
            return 0
        return int(np.count_nonzero(self._ultimo[:n] == NUNCA))

    def reset(self) -> None:
        self._ultimo[:] = NUNCA
        self.turn = 0
