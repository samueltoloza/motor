"""Subsistema 46 de la Fase 13, mitad L2 — el protocolo.

Aquí no hay sockets. Esto es la aritmética de un canal poco fiable: numerar lo
que sale, acusar lo que entra, deducir qué se perdió y partir lo que no cabe.
Se puede probar entero sin abrir un puerto, y esa es la razón de que viva
separado de la frontera L0 (`engine.net.udp`).

## Los números de secuencia son de 16 bits, y eso tiene una trampa

Un `u16` da la vuelta a los **65.536 paquetes**. A los 20 Hz del tick del
servidor eso son **54,6 minutos** de partida: no es un caso exótico, es la
segunda hora de juego.

Y cuando da la vuelta, comparar con `>` a secas dice que el paquete 0 es más
viejo que el 65.535. Un receptor que ordene así **descarta todo lo que llegue
durante los siguientes 32.768 paquetes** —27 minutos— y el síntoma es que la
partida se congela sola pasada una hora, sin error y sin nada en el log.

`sequence_newer` compara **por la mitad del espacio**: dos números están en el
orden que dicen si su distancia es menor que 32.768, y al revés si es mayor. Es
el sabotaje declarado de este subsistema y el banco lo ejecuta.

## El acuse va en un mapa de bits, no en un mensaje por paquete

Cada paquete lleva `ack` —la secuencia más alta que hemos recibido— y
`ack_bits`, 32 bits que dicen cuáles de las 32 anteriores llegaron. Con eso, un
solo paquete acusa hasta 33, y **perder un acuse no pierde la información**: el
siguiente paquete la repite.

Esto importa para el 48: el delta se calcula contra la última foto
**reconocida**, no contra la última enviada. El panel de la fase midió que
confundir las dos es el sabotaje que C6 tiene que separar, porque acumula error
tras cada pérdida en vez de recuperarse.

## Fragmentar: 1.200 B y por qué ese número

El MTU de Ethernet son 1.500 B, menos 20 de IP y 8 de UDP quedan 1.472. Se usan
**1.200** porque los túneles —VPN, PPPoE, IPv6 sobre IPv4— comen entre 20 y 80 B
y un paquete que pasa el laboratorio y no la casa del jugador es peor que uno
lento. Por encima de eso el IP fragmenta por su cuenta, y **un datagrama IP
fragmentado se pierde entero si se pierde un fragmento**: la pérdida efectiva se
multiplica por el número de trozos.

Fragmentar aquí en vez de dejárselo a IP permite reintentar por trozos y saber
cuál falta.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

#: Identifica al motor en el primer campo del paquete. No es seguridad: es que
#: un puerto UDP recibe lo que sea —escáneres, restos de otra partida— y sin
#: esto el primer byte de basura se interpretaría como una secuencia.
PROTOCOL_ID = 0x4D544F52  # 'MTOR'

#: Espacio de secuencia. Ver la trampa del `u16` en la cabecera.
SEQUENCE_BITS = 16
SEQUENCE_SPACE = 1 << SEQUENCE_BITS
SEQUENCE_HALF = SEQUENCE_SPACE >> 1

#: Cuántas secuencias anteriores acusa el mapa de bits.
ACK_WINDOW = 32

#: Carga útil máxima por datagrama, cabecera incluida. Ver la cabecera.
MTU = 1200

#: `protocol_id, sequence, ack, ack_bits, channel, flags`.
HEADER = struct.Struct("<IHHIBB")
#: Bloque extra cuando el paquete es un fragmento: `id, índice, total`.
FRAGMENT = struct.Struct("<HBB")

FLAG_FRAGMENT = 1 << 0
#: **El acuse de esta cabecera vale.** Sin este bit, una conexión recién nacida
#: manda `ack = 0` porque su `remote_sequence` empieza en 0, y el otro extremo lo
#: lee como «recibí tu paquete 0» — que es justo lo que aún no ha pasado.
#:
#: El daño no es teórico y se midió montando C6: si el primer paquete del
#: servidor se pierde, el cliente contesta con ese `ack = 0` falso, el servidor
#: se cree reconocido y empieza a mandar deltas contra una base que el cliente
#: nunca tuvo. El cliente no puede aplicar nada **en toda la partida** —medido:
#: 0 de 300 paquetes aplicados— y ni uno de los dos extremos ve un error.
FLAG_ACK = 1 << 1

#: Lo que cabe de datos en un datagrama, con y sin fragmentar.
MAX_PAYLOAD = MTU - HEADER.size
MAX_FRAGMENT_PAYLOAD = MTU - HEADER.size - FRAGMENT.size

#: Un mensaje no puede partirse en más de esto: el índice del fragmento es un
#: byte. 255 × 1.182 B son 301.410 B por mensaje.
MAX_FRAGMENTS = 255


class ProtocolError(RuntimeError):
    """El paquete no es de este protocolo, o no se puede interpretar."""


def sequence_newer(a: int, b: int) -> bool:
    """¿Es `a` más reciente que `b`, en aritmética de 16 bits circular?

    **El sabotaje declarado es comparar con `>` a secas.** Con `u16`, al dar la
    vuelta a los 65.536 paquetes —54,6 minutos a 20 Hz— el 0 parece más viejo
    que el 65.535 y el receptor descarta todo durante los siguientes 32.768
    paquetes. La partida se congela sola en la segunda hora, sin error.
    """
    a &= SEQUENCE_SPACE - 1
    b &= SEQUENCE_SPACE - 1
    return ((a > b) and (a - b <= SEQUENCE_HALF)) or ((a < b) and (b - a > SEQUENCE_HALF))


def sequence_distance(a: int, b: int) -> int:
    """Cuántas secuencias hay de `b` a `a`, con signo y dando la vuelta bien."""
    d = (int(a) - int(b)) & (SEQUENCE_SPACE - 1)
    return d - SEQUENCE_SPACE if d > SEQUENCE_HALF else d


@dataclass(slots=True)
class Header:
    """Lo que va delante de cada datagrama."""

    sequence: int
    ack: int
    ack_bits: int
    channel: int = 0
    flags: int = 0
    fragment_id: int = 0
    fragment_index: int = 0
    fragment_count: int = 1

    @property
    def fragmented(self) -> bool:
        return bool(self.flags & FLAG_FRAGMENT)

    @property
    def acks_anything(self) -> bool:
        """¿Los campos `ack` y `ack_bits` de esta cabecera significan algo?"""
        return bool(self.flags & FLAG_ACK)

    def pack(self) -> bytes:
        base = HEADER.pack(
            PROTOCOL_ID,
            self.sequence & 0xFFFF,
            self.ack & 0xFFFF,
            self.ack_bits & 0xFFFFFFFF,
            self.channel & 0xFF,
            self.flags & 0xFF,
        )
        if not self.fragmented:
            return base
        return base + FRAGMENT.pack(
            self.fragment_id & 0xFFFF, self.fragment_index & 0xFF, self.fragment_count & 0xFF
        )

    @classmethod
    def unpack(cls, data: bytes) -> tuple[Header, bytes]:
        """Devuelve `(cabecera, carga)`. Lanza si no es de este protocolo."""
        if len(data) < HEADER.size:
            raise ProtocolError(f"{len(data)} B no llegan ni a la cabecera de {HEADER.size}")
        magic, sequence, ack, ack_bits, channel, flags = HEADER.unpack_from(data, 0)
        if magic != PROTOCOL_ID:
            raise ProtocolError(
                f"protocol_id {magic:#010x} no es {PROTOCOL_ID:#010x}: un puerto UDP "
                f"recibe lo que sea, y sin esta comprobación el primer byte de basura "
                f"se leería como una secuencia"
            )
        header = cls(sequence=sequence, ack=ack, ack_bits=ack_bits, channel=channel, flags=flags)
        offset = HEADER.size
        if header.fragmented:
            if len(data) < offset + FRAGMENT.size:
                raise ProtocolError("el paquete se declara fragmento y no trae el bloque")
            fid, index, count = FRAGMENT.unpack_from(data, offset)
            if count == 0 or index >= count:
                raise ProtocolError(f"fragmento {index} de {count}: fuera de rango")
            header.fragment_id, header.fragment_index, header.fragment_count = fid, index, count
            offset += FRAGMENT.size
        return header, data[offset:]


def fragment(payload: bytes, fragment_id: int) -> list[tuple[int, int, bytes]]:
    """Parte una carga en trozos que quepan. `[(índice, total, trozo)]`.

    Devuelve **un solo trozo sin marcar** cuando cabe entero: fragmentar lo que
    no hace falta gastaría 4 B de cabecera por paquete en el 99 % del tráfico.
    """
    if len(payload) <= MAX_PAYLOAD:
        return [(0, 1, payload)]
    chunks = [
        payload[i : i + MAX_FRAGMENT_PAYLOAD] for i in range(0, len(payload), MAX_FRAGMENT_PAYLOAD)
    ]
    if len(chunks) > MAX_FRAGMENTS:
        raise ProtocolError(
            f"{len(payload)} B salen {len(chunks)} fragmentos y el índice es de un byte "
            f"(máximo {MAX_FRAGMENTS}, o sea {MAX_FRAGMENTS * MAX_FRAGMENT_PAYLOAD} B). "
            f"Un mensaje más grande se parte en varios mensajes, no en más fragmentos"
        )
    return [(i, len(chunks), t) for i, t in enumerate(chunks)]


@dataclass(slots=True)
class _Reassembly:
    count: int
    pieces: dict[int, bytes] = field(default_factory=dict)


class Reassembler:
    """Junta fragmentos. Descarta los mensajes incompletos que envejecen.

    El descarte no es limpieza: sin él, un emisor que mande fragmentos y se
    caiga deja los trozos recibidos ocupando memoria **para siempre**, y un
    servidor con mil clientes lo nota como una fuga que nadie sabe de dónde
    viene.
    """

    __slots__ = ("_order", "_pending", "capacity", "dropped")

    def __init__(self, *, capacity: int = 64) -> None:
        self.capacity = int(capacity)
        self._pending: dict[int, _Reassembly] = {}
        self._order: list[int] = []
        self.dropped = 0

    def __len__(self) -> int:
        return len(self._pending)

    def push(self, header: Header, payload: bytes) -> bytes | None:
        """Mete un trozo. Devuelve el mensaje entero cuando se completa."""
        if not header.fragmented:
            return payload
        fid = header.fragment_id
        entry = self._pending.get(fid)
        if entry is None:
            entry = _Reassembly(count=header.fragment_count)
            self._pending[fid] = entry
            self._order.append(fid)
            self._evict()
        elif entry.count != header.fragment_count:
            # Dos mensajes distintos con el mismo id: el espacio de `u16` dio la
            # vuelta. Se queda el nuevo — mezclar trozos de dos mensajes daría
            # un mensaje que se decodifica sin error y no significa nada.
            entry = _Reassembly(count=header.fragment_count)
            self._pending[fid] = entry
        entry.pieces[header.fragment_index] = payload
        if len(entry.pieces) != entry.count:
            return None
        del self._pending[fid]
        self._order.remove(fid)
        return b"".join(entry.pieces[i] for i in range(entry.count))

    def _evict(self) -> None:
        while len(self._order) > self.capacity:
            oldest = self._order.pop(0)
            self._pending.pop(oldest, None)
            self.dropped += 1


class Connection:
    """El estado de un extremo: qué mandó, qué le llegó y qué le acusaron.

    No tiene reloj ni socket. El servidor la usa por tick y el banco la usa a
    mano, que es lo que permite medir C6 sin abrir un puerto y sin depender del
    reloj de la máquina.
    """

    __slots__ = (
        "_acked",
        "_next_fragment_id",
        "_received",
        "local_sequence",
        "reassembler",
        "received_count",
        "remote_sequence",
        "started",
    )

    def __init__(self) -> None:
        self.local_sequence = 0
        self.remote_sequence = 0
        self.started = False
        self.received_count = 0
        #: Secuencias remotas recibidas, para construir `ack_bits`. Acotado a la
        #: ventana: guardar todo lo recibido sería historia, no estado.
        self._received: set[int] = set()
        #: Secuencias propias que el otro extremo ha acusado.
        self._acked: set[int] = set()
        self._next_fragment_id = 0
        self.reassembler = Reassembler()

    # -- salida ------------------------------------------------------------

    def send(self, payload: bytes, *, channel: int = 0) -> list[bytes]:
        """Empaqueta una carga. Devuelve **los datagramas** a poner en el cable.

        Son varios cuando la carga no cabe. Cada uno lleva su propia secuencia,
        porque perder un fragmento no puede invalidar el acuse de los demás.
        """
        chunks = fragment(payload, self._next_fragment_id)
        fid = self._next_fragment_id
        if len(chunks) > 1:
            self._next_fragment_id = (self._next_fragment_id + 1) & 0xFFFF
        out = []
        # El bit de acuse solo se pone cuando de verdad hemos recibido algo. Ver
        # `FLAG_ACK`: sin él, un extremo recién nacido reconoce el paquete 0 que
        # nunca le llegó.
        base_flags = FLAG_ACK if self.started else 0
        for index, count, chunk in chunks:
            header = Header(
                sequence=self.local_sequence,
                ack=self.remote_sequence,
                ack_bits=self.ack_bits(),
                channel=channel,
                flags=base_flags | (FLAG_FRAGMENT if count > 1 else 0),
                fragment_id=fid,
                fragment_index=index,
                fragment_count=count,
            )
            out.append(header.pack() + chunk)
            self.local_sequence = (self.local_sequence + 1) & 0xFFFF
        return out

    def ack_bits(self) -> int:
        """Los 32 anteriores a `remote_sequence`, uno por bit."""
        bits = 0
        for i in range(ACK_WINDOW):
            seq = (self.remote_sequence - 1 - i) & 0xFFFF
            if seq in self._received:
                bits |= 1 << i
        return bits

    # -- entrada -----------------------------------------------------------

    def receive(self, datagram: bytes) -> tuple[Header, bytes | None]:
        """Procesa un datagrama. Devuelve `(cabecera, mensaje o None)`.

        `None` significa que era un fragmento y aún faltan trozos.
        """
        header, payload = Header.unpack(datagram)
        self.received_count += 1
        if not self.started or sequence_newer(header.sequence, self.remote_sequence):
            self.started = True
            self.remote_sequence = header.sequence
        self._received.add(header.sequence)
        self._prune()
        self._absorb_acks(header)
        return header, self.reassembler.push(header, payload)

    def _absorb_acks(self, header: Header) -> None:
        if not header.acks_anything:
            return
        self._acked.add(header.ack & 0xFFFF)
        for i in range(ACK_WINDOW):
            if header.ack_bits & (1 << i):
                self._acked.add((header.ack - 1 - i) & 0xFFFF)

    def _prune(self) -> None:
        """Olvida lo que ya cayó fuera de la ventana de acuse.

        Sin esto los dos conjuntos crecen con la partida entera: a 20 Hz son
        72.000 enteros por hora y por conexión, y con mil clientes eso no es una
        optimización, es la diferencia entre que el servidor viva o no.
        """
        window = ACK_WINDOW + 8
        self._received = {
            s for s in self._received if 0 <= -sequence_distance(s, self.remote_sequence) <= window
        }
        self._acked = {
            s for s in self._acked if abs(sequence_distance(s, self.local_sequence)) <= window
        }

    # -- consulta ----------------------------------------------------------

    def was_acked(self, sequence: int) -> bool:
        """¿Nos acusaron este paquete? Es lo que el 48 pregunta para saber
        contra qué foto calcular el delta."""
        return (int(sequence) & 0xFFFF) in self._acked

    def latest_acked(self) -> int | None:
        """La secuencia propia más alta que el otro extremo reconoció."""
        if not self._acked:
            return None
        return max(self._acked, key=lambda s: sequence_distance(s, self.local_sequence))
