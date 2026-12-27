"""`engine.net` — la red (L2).

**L2 y no L3**: replicar un mundo es aritmética sobre columnas y un formato de
bytes. Nada de esto necesita adaptador gráfico, y si lo necesitara, los criterios
de la Fase 13 pasarían a ser tests de hardware que el CI por omisión se salta —
que es exactamente el daño que la partición del terreno evitó en la Fase 12.

La frontera la verifica `tests/test_layering.py` con `_CHECK_NET`, añadido **en
el mismo commit que este paquete**. El panel de la Fase 12 midió (hallazgo B8)
que ese fichero nombra los paquetes uno a uno, así que un paquete nuevo sin su
comprobación no dispara ningún test: la frontera no existiría y nadie se
enteraría hasta romperla.

## Lo que `socket` no es

El diseño v1 declaraba `socket` como **cuarta frontera de L0**, junto a `wgpu`,
`glfw` y el sistema de ficheros. El panel lo derribó ejecutando: `import asyncio`
mete `socket` en `sys.modules` incondicionalmente, y la Constitución §3 obliga a
que el transporte viva en el IOThread con asyncio. Hoy ya pasa en el repositorio
por `engine.assets.iothread`.

O sea que la comprobación por `sys.modules` **no puede separar** el camino
correcto del saboteado: sin `socket` en la lista de prohibidos pasa el sabotaje,
y con él falla el camino correcto. La frontera del socket se verifica por **uso**
—por AST, nunca por expresiones regulares (Constitución §5b)— y es el criterio C8
de la fase quien lo hace.
"""

from engine.net.client import Client, ClientStats

#: `removed_by_scan` **no se reexporta**: es el brazo de referencia del
#: subsistema 52a —el camino por `np.isin` que el marcado sustituyo— y por tanto
#: un sabotaje declarado. Lo cazo el trinquete de `test_layering.py` al escribirlo
#: para los dos del interes.
from engine.net.delta import DeltaEncoder, DeltaStats, apply_packet, removed_by_marking
from engine.net.identity import (
    FIRST_NET_ID,
    MAX_NET_ID,
    NetIdExhausted,
    NetIdRegistry,
    NetIdStatus,
)

#: **El interés se reexporta desde el paquete** (Fase 16, U1). No estaba, y eso
#: era una carencia del motor y no del juego: `games/colonia/red.py` necesita
#: `visible()` para saber qué manda a cada cliente, y sin export tenía que
#: importar `engine.net.interest` — que el auditor de frontera de `test_slice.py`
#: marca como violación, con razón. El subsistema 47 es API pública o no sirve.
#: **`visible_all` y `visible_blind_at_edge` NO se reexportan**: son los
#: sabotajes declarados de C5 y N7. Viven en `engine.net.interest` para que el
#: criterio no reescriba la funcion que juzga, y ponerlos en el `__all__` del
#: paquete los convertia en API publica — un juego podia llamarlos por error y
#: mandar el mundo entero a todos los clientes sin que nada fallara. Quien los
#: necesite escribe `from engine.net.interest import visible_all` y deja dicho
#: en su propio import que esta usando un sabotaje.
from engine.net.interest import NORMATIVE_RADIUS, InterestSet, visible
from engine.net.link import LinkStats, LocalLink
from engine.net.protocol import (
    ACK_WINDOW,
    MAX_PAYLOAD,
    MTU,
    PROTOCOL_ID,
    Connection,
    Header,
    ProtocolError,
    Reassembler,
    sequence_distance,
    sequence_newer,
)
from engine.net.secure import RouteCookies, SecureLink
from engine.net.server import (
    DEFAULT_MAX_CATCHUP,
    DEFAULT_TICK_RATE,
    DEFAULT_TIMEOUT_TICKS,
    Server,
    Session,
    TickReport,
)
from engine.net.wire import (
    WIRE_VERSION,
    FieldSpec,
    WireError,
    WirePacket,
    WireSchema,
)

#: `UdpLink` **no se reexporta aquí a propósito.** Importar `engine.net` no puede
#: arrastrar el socket: quien quiera hablar por la red de verdad escribe
#: `from engine.net.udp import UdpLink` y con eso deja dicho en su propio import
#: que está cruzando a L0.

__all__ = [
    "ACK_WINDOW",
    "DEFAULT_MAX_CATCHUP",
    "DEFAULT_TICK_RATE",
    "DEFAULT_TIMEOUT_TICKS",
    "FIRST_NET_ID",
    "MAX_NET_ID",
    "MAX_PAYLOAD",
    "MTU",
    "NORMATIVE_RADIUS",
    "PROTOCOL_ID",
    "WIRE_VERSION",
    "Client",
    "ClientStats",
    "Connection",
    "DeltaEncoder",
    "DeltaStats",
    "FieldSpec",
    "Header",
    "InterestSet",
    "LinkStats",
    "LocalLink",
    "NetIdExhausted",
    "NetIdRegistry",
    "NetIdStatus",
    "ProtocolError",
    "Reassembler",
    "RouteCookies",
    "SecureLink",
    "Server",
    "Session",
    "TickReport",
    "WireError",
    "WirePacket",
    "WireSchema",
    "apply_packet",
    "removed_by_marking",
    "sequence_distance",
    "sequence_newer",
    "visible",
]
