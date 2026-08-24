"""Subsistema 46, mitad L0 — **la frontera del socket**.

Este es el **único** módulo de `engine.net` que puede tocar `socket`, y el
criterio C8 lo verifica recorriendo el árbol sintáctico del paquete. Todo lo
demás —numerar, acusar, fragmentar, reensamblar— es aritmética y vive en L2,
donde se puede medir sin abrir un puerto.

## Por qué `socket` NO es una cuarta frontera al estilo de `wgpu`

El diseño v1 de la fase lo declaraba así y el panel lo derribó ejecutando:
`import asyncio` mete `socket` en `sys.modules` incondicionalmente, y la
Constitución §3 obliga a que el transporte viva en el IOThread con asyncio. Hoy
ya pasa en el repositorio por `engine.assets.iothread`.

O sea que la comprobación de frontera que el proyecto usa —lista enumerada de
módulos ausentes de `sys.modules`, en subproceso limpio— **no puede separar** el
camino correcto del saboteado: sin `socket` en la lista pasa el sabotaje, y con
`socket` falla el camino correcto. No existe lista que sirva.

Por eso la frontera es de **uso y no de import**: lo que se prohíbe fuera de
aquí no es nombrar el módulo, es llamar a `socket.socket`, `bind`, `connect`,
`sendto` o `recvfrom`. Se comprueba por AST y nunca con expresiones regulares
(Constitución §5b), porque un `re.sub` encuentra la palabra dentro de un
comentario y un `grep` no distingue una llamada de una mención.

## El socket no bloquea, y eso no es una opción

Un `recvfrom` bloqueante en el hilo del frame para la simulación entera hasta que
llegue un paquete. Con `setblocking(False)` la lectura devuelve lo que hay y
sigue, que es lo que un bucle de tick necesita — y lo que permite que este
módulo se use desde el IOThread sin `asyncio` cuando no hace falta.
"""

from __future__ import annotations

import errno
import socket
from collections.abc import Callable

#: Tamaño del buffer de lectura. Es el MTU del protocolo con holgura: un
#: datagrama más grande llegaría **truncado y sin aviso** en algunas
#: plataformas, que es el peor fallo posible — un paquete que se decodifica sin
#: error y no significa lo que decía.
RECV_BUFFER = 2048

#: `WSAEMSGSIZE`. Windows no lo mapea a `errno.EMSGSIZE` en `errno`, así que hay
#: que mirar `winerror` además: un datagrama que no cabe llega aquí y no por la
#: vía POSIX.
_WSAEMSGSIZE = 10040


class UdpLink:
    """Un socket UDP no bloqueante, con la misma interfaz que `LocalLink`.

    Tener las dos con la misma forma es lo que permite que el servidor y el
    cliente no sepan por cuál están hablando, y que los criterios se midan sobre
    el enlace de laboratorio sin que el código de producción cambie.
    """

    __slots__ = ("_handlers", "_socket", "address", "cortes", "sobredimensionados")

    def __init__(self, address: tuple[str, int] = ("127.0.0.1", 0)) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setblocking(False)
        #: Datagramas descartados por no caber en `RECV_BUFFER`. **Se cuentan
        #: porque se pierden**: sin este contador, un cliente que manda de más
        #: —o un tercero que lo hace a propósito— desaparece del tráfico sin
        #: dejar rastro.
        self.sobredimensionados = 0
        #: Veces que el drenaje se cortó por un error del socket que no es
        #: «no hay nada». Casi siempre es el ICMP de un extremo que se fue.
        self.cortes = 0
        self._socket.bind(address)
        self.address = self._socket.getsockname()
        self._handlers: list[Callable[[object, bytes], None]] = []

    def bind(self, address: object, on_datagram: Callable[[object, bytes], None]) -> None:
        """Registra la entrega. `address` se ignora: el socket ya está atado.

        Existe para que la interfaz sea la misma que la de `LocalLink`.
        """
        del address
        self._handlers.append(on_datagram)

    def send(self, source: object, target: tuple[str, int], datagram: bytes, *, tick: int = 0):
        """Manda un datagrama. `source` y `tick` se ignoran aquí."""
        del source, tick
        self._socket.sendto(datagram, target)
        return True

    def pump(self, tick: int = 0) -> int:
        """Vacía lo que haya llegado y lo empuja a los handlers.

        Se lee **hasta agotar** y no un paquete por llamada: con un paquete por
        tick, un cliente que mande más rápido que el servidor tickea acumula
        retraso sin techo hasta que el buffer del sistema desborda y empieza a
        tirar los nuevos.
        """
        del tick
        delivered = 0
        while True:
            try:
                datagram, sender = self._socket.recvfrom(RECV_BUFFER)
            except BlockingIOError:
                return delivered
            except OSError as exc:
                # **Un datagrama que no cabe NO corta el drenaje.** En Windows,
                # `recvfrom` con un buffer más pequeño que el datagrama lanza
                # `WSAEMSGSIZE` en vez de truncar. La primera versión lo trataba
                # como «el otro extremo no está» y **salía del bucle**: medido con
                # sockets reales, cinco datagramas —uno grande en medio— se
                # entregaban 2 + 2 + 0 en tres bombas, y el grande desaparecía sin
                # contador. Un solo datagrama gordo, legítimo o no, partía el
                # drenaje en dos.
                #
                # Se cuenta y se sigue: el grande está perdido —el kernel ya lo
                # descartó— pero los que hay detrás no tienen por qué esperar.
                if getattr(exc, "winerror", None) == _WSAEMSGSIZE or exc.errno == errno.EMSGSIZE:
                    self.sobredimensionados += 1
                    continue
                # En Windows, un ICMP «puerto inalcanzable» de un envío anterior
                # hace fallar el `recvfrom` siguiente con WSAECONNRESET. No es
                # un error del socket local: es el otro extremo que no está.
                self.cortes += 1
                return delivered
            for handler in self._handlers:
                handler(sender, datagram)
            delivered += 1

    def close(self) -> None:
        self._socket.close()

    def __enter__(self) -> UdpLink:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
