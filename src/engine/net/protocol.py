"""Subsistema 46 de la Fase 13, mitad L2 — el protocolo.

Aquí no hay sockets. Esto es la aritmética de un canal poco fiable: numerar lo
que sale, acusar lo que entra, deducir qué se perdió y partir lo que no cabe.
Se puede probar entero sin abrir un puerto, y esa es la razón de que viva
separado de la frontera L0 (`engine.net.udp`).

## Los números de secuencia son de 16 bits, y eso tiene una trampa

Un `u16` da la vuelta a los **65.536 datagramas**, y la cuenta que importa es en
DATAGRAMAS y no en ticks — la revisión adversarial de la Fase 14 corrigió aquí un
factor 9. A 20 Hz y **un** datagrama por tick serían 54,6 minutos; con la
población normativa de la fase el estado de un cliente son **10 fragmentos por
tick**, así que el vuelco llega en **5,5 minutos** de partida. No es la segunda
hora: es el primer combate.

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

import secrets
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

#: `protocol_id, sequence, ack, ack_bits, channel, flags, connection_id, token`.
#:
#: **Los dos últimos campos son del subsistema 58** y cuestan 12 B por datagrama:
#:
#: - `connection_id` (8 B) identifica la sesión. Sin él la sesión se indexa por
#:   la dirección de origen, que nadie autentica: un tercero que la conozca entra
#:   en la sesión de una víctima y la deja muda **27,31 minutos** con un solo
#:   datagrama de secuencia alta.
#: - `token` (4 B) es la **ficha**: el servidor emite una distinta **por
#:   datagrama** y el cliente devuelve el XOR de las del mensaje que aplicó. Lo
#:   que no recibiste no lo puedes producir, y eso es lo único que hace verdad la
#:   autoridad que el 51 decía tener. `ack` y `ack_bits` los escribe el cliente,
#:   así que puede reclamar ticks que no le llegaron: medido, **300 de 300**
#:   falsificaciones aceptadas y `acked_tick` en 65.535 con **cero** ticks
#:   recibidos.
#:
#:   **Una ficha por TICK no bastaba, y lo midió la revisión adversarial.** Si la
#:   misma ficha viaja en la cabecera de los diez fragmentos, un cliente que tire
#:   todo `index != 0` la consigue igual: **acked_tick = 29 de 30 con cero
#:   mensajes reensamblados**, y le cuesta el 34,1 % del tráfico a 200 entidades,
#:   el 6,9 % a mil y el **1,4 % a cinco mil** — cuanto más normativa la
#:   población, más barato el ataque. Una ficha por fragmento y la prueba por XOR
#:   exigen el mensaje **entero**: falta un trozo, falta un sumando, y el XOR no
#:   sale. Cuesta los mismos 4 B.
HEADER = struct.Struct("<IHHIBBQI")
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
#: byte. 255 × 1.170 B son **298.350 B** por mensaje — el número era 301.410 con
#: la cabecera de 14 B y la revisión adversarial midió que nadie lo republicó al
#: crecer a 26. Con el esquema de los bancos eso son **~17.545 entidades**, o sea
#: que la foto completa del escenario normativo —20.000— **no cabe**, y no cabía
#: tampoco antes del 58. Un mensaje más grande se parte en varios mensajes.
MAX_FRAGMENTS = 255


class ProtocolError(RuntimeError):
    """El paquete no es de este protocolo, o no se puede interpretar."""


def sequence_newer(a: int, b: int) -> bool:
    """¿Es `a` más reciente que `b`, en aritmética de 16 bits circular?

    **El sabotaje declarado es comparar con `>` a secas.** Con `u16`, al dar la
    vuelta a los 65.536 datagramas —**5,5 minutos** a 20 Hz y diez fragmentos por
    tick, no los 54,6 que salen suponiendo un datagrama por tick— el 0 parece más
    viejo que el 65.535 y el receptor descarta todo durante los siguientes 32.768
    datagramas. La partida se congela sola, sin error.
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
    #: La sesión a la que pertenece este datagrama (58). 0 mientras el servidor
    #: no ha emitido ninguna: el saludo lo lleva a 0 y la respuesta trae la suya.
    connection_id: int = 0
    #: La ficha del tick (58). De ida, la que el servidor emite; de vuelta, la
    #: del último tick que el cliente **aplicó**.
    token: int = 0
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
            self.connection_id & 0xFFFFFFFFFFFFFFFF,
            self.token & 0xFFFFFFFF,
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
        magic, sequence, ack, ack_bits, channel, flags, conn, token = HEADER.unpack_from(data, 0)
        if magic != PROTOCOL_ID:
            raise ProtocolError(
                f"protocol_id {magic:#010x} no es {PROTOCOL_ID:#010x}: un puerto UDP "
                f"recibe lo que sea, y sin esta comprobación el primer byte de basura "
                f"se leería como una secuencia"
            )
        header = cls(
            sequence=sequence,
            ack=ack,
            ack_bits=ack_bits,
            channel=channel,
            flags=flags,
            connection_id=conn,
            token=token,
        )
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


def acked_sequences(header: Header) -> list[int]:
    """Qué secuencias reconoce esta cabecera: la de `ack` y las de su mapa.

    **Esta función existe desde la Fase 14 y es lo que cierra NET-2.** Hasta
    entonces la aritmética vivía dentro de `Connection._absorb_acks`, o sea que
    la maquinaria de acuse solo se hablaba a sí misma: se podía vaciar entera sin
    que cambiara un byte de lo que el servidor manda, y siete mutantes
    destructivos sobrevivían al banco de producto.

    Sacarla aquí permite que el servidor (51) pregunte **qué datagramas suyos
    llegaron**, que es de donde deriva la base del delta en vez de leer un tick
    del *contenido* que escribe el cliente.

    ## Lo que esto NO es, y la revisión adversarial lo midió

    **No es autenticación.** `ack` y `ack_bits` viajan en la cabecera y los
    escribe el cliente igual que escribía el tick: un cliente que acuse
    datagramas que no recibió consigue exactamente lo mismo que antes. Lo que el
    51 quita es el camino *por la carga*; el camino *por la cabecera* sigue
    abierto y solo lo cierra un testigo no predecible —un nonce o un MAC
    truncado— que esta fase **no** implementa.

    Medido: sin atacante ninguno, basta con que el `write` del juego falle una
    vez para que el cliente diverja **21 de 300 ticks** con un peor error de
    **1,165005 m**, y siga vivo 36 ticks después en 4 de 5 semillas.
    """
    if not header.acks_anything:
        return []
    bits = int(header.ack_bits)
    out = [header.ack & 0xFFFF]
    out.extend((header.ack - 1 - i) & 0xFFFF for i in range(ACK_WINDOW) if bits & (1 << i))
    return out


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


def wire_bytes(payload_size: int) -> int:
    """Lo que un mensaje de `payload_size` B ocupa **en el cable**, cabeceras
    incluidas.

    Existe porque C10 llevaba dos fases midiendo un número que nadie manda.
    `DeltaStats.bytes_sent` cuenta carga útil, así que el criterio publicó
    **8,84 MB/s idénticos antes y después** de que el 58 subiera la cabecera un
    86 % (14 → 26 B). Medido de verdad sobre un `Server` con 20 clientes y 50
    ticks: **9,05 MB/s**, y la cabecera es el 2,19 % del tráfico.

    Y de ahí salían **tres holguras en circulación** —2,74, 1,16 y 0,95 MB/s—
    con un factor 2,36× entre las dos primeras, según a qué documento se
    preguntara. Con esta función hay una.
    """
    n = int(payload_size)
    if n <= MAX_PAYLOAD:
        return n + HEADER.size
    chunks = -(-n // MAX_FRAGMENT_PAYLOAD)
    return n + chunks * (HEADER.size + FRAGMENT.size)


#: Empujones que sobrevive un mensaje incompleto antes de descartarse. A 20 Hz y
#: nueve fragmentos por foto son unos veinte ticks: de sobra para que lleguen los
#: trozos retrasados, y poco para que una entrada huérfana se quede de mina.
MAX_REASSEMBLY_AGE = 200


@dataclass(slots=True)
class _Reassembly:
    count: int
    age: int
    pieces: dict[int, bytes] = field(default_factory=dict)
    #: XOR de las fichas de los trozos vistos. Ver `Reassembler.last_proof`.
    proof: int = 0


class Reassembler:
    """Junta fragmentos. Descarta los mensajes incompletos que envejecen.

    El descarte no es limpieza: sin él, un emisor que mande fragmentos y se
    caiga deja los trozos recibidos ocupando memoria **para siempre**, y un
    servidor con mil clientes lo nota como una fuga que nadie sabe de dónde
    viene.

    ## La identidad de un mensaje NO es su `fragment_id`

    Lo era, y la revisión adversarial midió lo que costaba. La única defensa
    contra la colisión de `fragment_id` era comparar el **número de fragmentos**,
    así que dos mensajes con el mismo id y el mismo conteo —el caso normal,
    porque fotos consecutivas pesan parecido— mezclaban sus trozos: los del viejo
    rellenaban los huecos del nuevo, `len(pieces) == count` se cumplía y el
    mensaje salía **entero y falso**, sin excepción y con `dropped` en cero.

    Y el régimen peligroso resultó ser el contrario del que uno esperaría: con
    pérdida alta las entradas incompletas se desalojan solas por capacidad, y con
    **buena conexión** se quedan de minas. Medido: **469 mensajes corruptos por
    1,2 millones** de fragmentados a 1e−4 de pérdida, o sea uno cada dos minutos
    a 20 Hz.

    La identidad correcta es **la secuencia del primer fragmento**, y sale gratis:
    `sequence − fragment_index` la reconstruye desde *cualquier* trozo, así que no
    hace falta mandar un byte más. Cambia con cada mensaje porque las secuencias
    avanzan, y solo puede repetirse cuando el `u16` da la vuelta — 65.536
    paquetes— que es mucho después de que la caducidad haya barrido la entrada.
    """

    __slots__ = ("_clock", "_order", "_pending", "capacity", "dropped", "last_proof", "max_age")

    def __init__(self, *, capacity: int = 64, max_age: int = MAX_REASSEMBLY_AGE) -> None:
        self.capacity = int(capacity)
        self.max_age = int(max_age)
        self._pending: dict[int, _Reassembly] = {}
        self._order: list[int] = []
        #: **La prueba del último mensaje completado**: el XOR de las fichas de
        #: todos sus trozos. Vale solo hasta el siguiente `push` que complete algo;
        #: quien la necesite la lee en el acto, que es lo que hace `Connection`.
        #:
        #: El XOR se acumula **una vez por índice**. Un fragmento duplicado
        #: —legal en UDP— lo aplicaría dos veces y se cancelaría solo, y el
        #: cliente honesto perdería el tick por haber recibido de más.
        self.last_proof = 0
        #: Reloj de empujones. No es tiempo real a propósito: un reensamblador
        #: que dependiera del reloj de la máquina caducaría distinto según la
        #: carga, y el banco mediría el portátil.
        self._clock = 0
        self.dropped = 0

    def __len__(self) -> int:
        return len(self._pending)

    @staticmethod
    def message_key(header: Header) -> int:
        """La identidad del mensaje al que pertenece este trozo.

        **Derivada, no enviada.** Ver la cabecera de la clase.
        """
        return (header.sequence - header.fragment_index) & 0xFFFF

    def push(self, header: Header, payload: bytes) -> bytes | None:
        """Mete un trozo. Devuelve el mensaje entero cuando se completa."""
        if not header.fragmented:
            self.last_proof = int(header.token)
            return payload
        self._clock += 1
        self._expire()
        key = self.message_key(header)
        entry = self._pending.get(key)
        if entry is None:
            entry = _Reassembly(count=header.fragment_count, age=self._clock)
            self._pending[key] = entry
            self._order.append(key)
            self._evict()
        elif entry.count != header.fragment_count:
            # Dos mensajes distintos con la misma clave: solo puede pasar si el
            # `u16` de secuencia dio la vuelta entera sin que caducara la
            # entrada. Se queda el nuevo.
            entry = _Reassembly(count=header.fragment_count, age=self._clock)
            self._pending[key] = entry
        if header.fragment_index not in entry.pieces:
            entry.proof ^= int(header.token)
        entry.pieces[header.fragment_index] = payload
        if len(entry.pieces) != entry.count:
            return None
        del self._pending[key]
        self._order.remove(key)
        self.last_proof = entry.proof
        return b"".join(entry.pieces[i] for i in range(entry.count))

    def _expire(self) -> None:
        """Tira lo que lleva demasiado sin completarse.

        El docstring de la primera versión prometía esto y **no existía**: solo
        había desalojo por capacidad, que es justo el que no salta cuando la
        conexión es buena.
        """
        if not self._pending:
            return
        limite = self._clock - self.max_age
        viejas = [k for k in self._order if self._pending[k].age < limite]
        for k in viejas:
            del self._pending[k]
            self._order.remove(k)
            self.dropped += 1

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
        "connection_id",
        "incoming_proof",
        "local_sequence",
        "outgoing_token",
        "reassembler",
        "received_count",
        "remote_sequence",
        "started",
        "token_proof",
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
        #: La sesión (58). El servidor la emite; el cliente la copia de lo que
        #: le llega y la repite en todo lo que manda.
        self.connection_id = 0
        #: Lo que este extremo pone en el campo `token` de lo que manda cuando no
        #: emite fichas propias: en el cliente, la **prueba** del último tick que
        #: aplicó. El servidor no lo usa — emite una ficha por fragmento.
        self.outgoing_token = 0
        #: XOR de las fichas emitidas en el último `send(prove=True)`. Es lo que
        #: el servidor guarda como `ficha -> tick`.
        self.token_proof = 0
        #: XOR de las fichas del último mensaje **completo** que entró. Es lo que
        #: el cliente devuelve, y solo lo puede tener quien recibió todos los
        #: trozos.
        self.incoming_proof = 0
        self.reassembler = Reassembler()

    # -- salida ------------------------------------------------------------

    def send(self, payload: bytes, *, channel: int = 0, prove: bool = False) -> list[bytes]:
        """Empaqueta una carga. Devuelve **los datagramas** a poner en el cable.

        Son varios cuando la carga no cabe. Cada uno lleva su propia secuencia,
        porque perder un fragmento no puede invalidar el acuse de los demás.

        Con `prove=True` cada datagrama lleva una **ficha propia** y `token_proof`
        queda con el XOR de todas: es la prueba que solo puede devolver quien
        recibió el mensaje entero. Ver el campo `token` en la cabecera del módulo.

        Las fichas salen de **una sola llamada** al CSPRNG por mensaje y no una
        por fragmento: a los parámetros normativos —50 clientes, 10 fragmentos, 20
        Hz— la diferencia son 1.000 llamadas por segundo contra 10.000.
        """
        chunks = fragment(payload, self._next_fragment_id)
        fid = self._next_fragment_id
        if len(chunks) > 1:
            self._next_fragment_id = (self._next_fragment_id + 1) & 0xFFFF
        tokens: list[int] | None = None
        if prove:
            raw = secrets.token_bytes(4 * len(chunks))
            tokens = [int.from_bytes(raw[i * 4 : i * 4 + 4], "little") for i in range(len(chunks))]
            self.token_proof = 0
            for f in tokens:
                self.token_proof ^= f
        out = []
        # El bit de acuse solo se pone cuando de verdad hemos recibido algo. Ver
        # `FLAG_ACK`: sin él, un extremo recién nacido reconoce el paquete 0 que
        # nunca le llegó.
        base_flags = FLAG_ACK if self.started else 0
        # **Fuera del bucle.** `ack_bits()` recorre la ventana entera y solo
        # depende de lo RECIBIDO, que no cambia mientras mandamos: dentro del
        # bucle se recalculaba idéntico una vez por fragmento. A los parámetros
        # normativos de la Fase 14 son 10 fragmentos por cliente y 50 clientes,
        # o sea **500 datagramas por tick × 32 iteraciones = 16.000 recorridos
        # de lo mismo**. Medido por el panel: el envío queda en **0,376×
        # [0,203..0,476]** solo con izarlo.
        acks = self.ack_bits()
        for index, count, chunk in chunks:
            header = Header(
                sequence=self.local_sequence,
                ack=self.remote_sequence,
                ack_bits=acks,
                connection_id=self.connection_id,
                token=self.outgoing_token if tokens is None else tokens[index],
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
        message = self.reassembler.push(header, payload)
        if message is not None:
            # **La prueba se toma aquí y solo al completar.** El `header.token` de
            # un fragmento suelto no vale nada por sí mismo: ese es justo el
            # camino que dejaba conseguir el tick tirando todo `index != 0`.
            self.incoming_proof = self.reassembler.last_proof
        return header, message

    def _absorb_acks(self, header: Header) -> None:
        self._acked.update(acked_sequences(header))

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
