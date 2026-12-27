"""Subsistema 46, mitad L2 — el enlace, y su versión de laboratorio.

Un `Link` es «algo por lo que salen y entran datagramas». Hay dos:

- `LocalLink`, en memoria, con pérdida, latencia y reordenación **declaradas y
  con semilla**. Es el instrumento de los criterios.
- `UdpLink`, en `engine.net.udp`, que es la frontera L0 y el único módulo del
  paquete que toca `socket`.

## Por qué el instrumento vive en el motor y no en el banco

Porque el criterio C6 lo necesita para existir. Medir «el transporte se recupera
con un 20 % de pérdida» exige poder perder paquetes **a voluntad y de forma
reproducible**, y un test que abriera puertos reales mediría la pila de red del
sistema operativo en vez del protocolo — además de fallar en cualquier máquina
con el cortafuegos puesto.

Que sea reproducible es la mitad del valor: con semilla, el mismo experimento da
el mismo patrón de pérdidas, así que un fallo se vuelve a ver en lugar de
contarse. El panel de la fase midió que con 5 % de pérdida iid **hace falta
esperar ~150.000 ticks para ver una racha de cuatro**, y de ahí sale el 20 % que
C6 declara: no es dureza gratuita, es potencia estadística.

## Empujar, no sondear

El servidor de assets publica por `poll`, y el panel midió que copiar ese patrón
aquí cuesta **25 ms p50 de latencia añadida** a 20 Hz sobre un suelo de 0,02 ms.
Por eso `Link` entrega por **callback** —el que recibe empuja— y no por una cola
que alguien tenga que ir a mirar.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

#: Dirección de un extremo. Para `LocalLink` es un nombre; para `UdpLink`, el
#: par `(host, puerto)` que devuelve el socket.
type Address = object


@dataclass(slots=True)
class LinkStats:
    """Lo que pasó por el enlace. Son contadores y no comentarios: la pérdida
    es exactamente lo que se rompe en silencio."""

    sent: int = 0
    delivered: int = 0
    dropped: int = 0
    bytes_sent: int = 0
    #: Entregas cuyo consumidor lanzó. **No es lo mismo que perdidos**: el
    #: datagrama llegó y quien lo recibía se atragantó. Se cuenta aparte porque
    #: significa un defecto del receptor, no del cable.
    handler_errors: int = 0

    @property
    def loss(self) -> float:
        return 0.0 if not self.sent else self.dropped / self.sent


class LocalLink:
    """Dos extremos unidos en memoria, con la red mala que se le declare.

    `loss` es probabilidad por datagrama; `latency_ticks` retrasa la entrega ese
    número de llamadas a `pump`; `reorder` baraja lo que llega en el mismo tick.

    El tiempo va en **ticks y no en segundos**: un enlace que dependiera del
    reloj de la máquina haría que el criterio midiera la carga del portátil.
    """

    __slots__ = (
        "_endpoints",
        "_queues",
        "_rng",
        "current_tick",
        "latency_ticks",
        "loss",
        "reorder",
        "stats",
    )

    def __init__(
        self,
        *,
        loss: float = 0.0,
        latency_ticks: int = 0,
        reorder: bool = False,
        seed: int = 0,
    ) -> None:
        if not 0.0 <= loss <= 1.0:
            raise ValueError(f"loss={loss}: es una probabilidad")
        self.loss = float(loss)
        self.latency_ticks = int(latency_ticks)
        self.reorder = bool(reorder)
        self._rng = np.random.default_rng(seed)
        self._endpoints: dict[Address, Callable[[Address, bytes], None]] = {}
        #: `destino -> [(tick_de_entrega, origen, datagrama)]`
        self._queues: dict[Address, list[tuple[int, Address, bytes]]] = {}
        self.stats = LinkStats()
        self.current_tick = 0

    def bind(self, address: Address, on_datagram: Callable[[Address, bytes], None]) -> None:
        """Da de alta un extremo y su entrega. **Empuja, no se sondea.**"""
        self._endpoints[address] = on_datagram
        self._queues.setdefault(address, [])

    def send(self, source: Address, target: Address, datagram: bytes, *, tick: int = 0) -> bool:
        """Mete un datagrama. Devuelve si sobrevivió a la pérdida.

        Que devuelva `False` **no es un error**: es un canal poco fiable
        haciendo su trabajo, y el emisor no puede distinguirlo de una pérdida en
        el cable — igual que en la realidad.
        """
        if target not in self._endpoints:
            raise KeyError(f"no hay ningún extremo en {target!r}")
        self.stats.sent += 1
        self.stats.bytes_sent += len(datagram)
        if self.loss and float(self._rng.random()) < self.loss:
            self.stats.dropped += 1
            return False
        self._queues[target].append((tick + self.latency_ticks, source, datagram))
        return True

    def pump(self, tick: int) -> int:
        """Entrega lo que toca en este tick. Devuelve cuántos datagramas salieron.

        **Cada entrega va aislada**, y no es defensa preventiva: la revisión
        adversarial midió que un consumidor que lanza se llevaba por delante los
        datagramas restantes de su misma cola —2 de 4 medidos— y, peor, subía por
        `Server.step_once` y **paraba la simulación de todos**. Un cable real no
        tiene esa propiedad: si el destinatario se atraganta, el cable no deja de
        entregar al resto.

        Lo que lanza **se cuenta** en `stats.handler_errors` y no se traga en
        silencio: un contador que nadie mira sigue siendo mejor que una excepción
        que mata el tick, pero un fallo invisible no lo arregla nadie.
        """
        self.current_tick = tick
        delivered = 0
        for address, queue in self._queues.items():
            ready = [item for item in queue if item[0] <= tick]
            if not ready:
                continue
            queue[:] = [item for item in queue if item[0] > tick]
            if self.reorder and len(ready) > 1:
                order = self._rng.permutation(len(ready))
                ready = [ready[i] for i in order]
            deliver = self._endpoints[address]
            for _cuando, source, datagram in ready:
                try:
                    deliver(source, datagram)
                except Exception:
                    self.stats.handler_errors += 1
                delivered += 1
        self.stats.delivered += delivered
        return delivered

    def pending(self) -> int:
        """Datagramas en vuelo. Un banco que termine con esto distinto de cero
        está midiendo una conversación a medias."""
        return sum(len(q) for q in self._queues.values())
