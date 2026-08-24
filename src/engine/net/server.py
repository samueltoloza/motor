"""Subsistema 45 de la Fase 13 — el servidor autoritativo y su bucle de tick.

Junta las tres piezas anteriores: el `NetIdRegistry` (45b) pone identidad, la
`ScratchArena` (45c) hace que lo replicado sea la partida, y el `Connection`
(46) numera y acusa. Aquí solo queda la disciplina: cuándo se simula, a quién se
le manda y cuándo se le da por ido.

## Corrección de capa respecto al diseño

El diseño v2 declaraba este subsistema en **L3**. Está en **L2**, y la razón es
material: un servidor que importara `engine.runtime` metería L3 dentro de
`engine.net`, rompería el `_CHECK_NET` que la fase acaba de poner y dejaría los
criterios de red sin poder medirse headless — que es exactamente el daño que la
partición del terreno evitó en la Fase 12.

Lo que hace posible bajarlo de capa es que el servidor **no necesita el motor**:
necesita *algo que avance el mundo*, y eso entra como un invocable. Quien tenga
un `Engine` le pasa `engine.step`; el banco le pasa una función de tres líneas y
mide el bucle sin abrir ventana.

## Un `World` por proceso, y es una restricción medida

El panel de la fase midió que dos mundos en un intérprete se pisan: **10,849192
m** de divergencia y 346 de 400 agentes afectados por el mero hecho de que
exista otro. La `ScratchArena` lo arregla **si se usa**, y por eso el servidor la
usa siempre — incluso con un solo mundo, donde no cuesta nada y deja el camino
abierto.

## El tick es fijo y no lo decide la máquina

A 20 Hz, un tick son 50 ms. Si el servidor tickeara «una vez por vuelta del
bucle», la simulación correría más rápido en una máquina buena y el juego sería
otro — que es el defecto que `dt` fijo existe para evitar.

El acumulador tiene **techo de recuperación declarado**. Sin él, un parón de
cinco segundos manda al servidor a simular 100 ticks de golpe, que tardan más de
cinco segundos, que generan más retraso: es la *espiral de la muerte*, y el
sistema no sale de ella nunca. Con techo, lo que se pierde **se cuenta y se
publica** en vez de acumularse en silencio.
"""

from __future__ import annotations

import math
import secrets
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np

from engine.net.identity import NetIdRegistry
from engine.net.protocol import Connection, Header, acked_sequences, sequence_newer
from engine.serial.arena import ScratchArena

#: Ticks por segundo del servidor. 20 Hz es lo que la fase declara.
DEFAULT_TICK_RATE = 20.0

#: Cuántos ticks se permite recuperar de una vez tras un parón. Cinco a 20 Hz
#: son 250 ms: bastante para absorber una pausa de GC o un fallo de página, y
#: poco para que la recuperación no cueste más que el retraso.
DEFAULT_MAX_CATCHUP = 5

#: Cuántos ticks hacia atrás se guarda el registro de «qué secuencias llevan
#: este estado». Es el HORIZONTE del acuse (51) y es un parámetro del
#: subsistema, no un número heredado: tiene que cubrir el viaje de ida y vuelta
#: —2 ticks normativos— con holgura para el jitter. A 10 fragmentos por tick son
#: 400 secuencias por sesión.
#:
#: **Lo que eso cuesta de memoria estaba mal por dos órdenes de magnitud**, y lo
#: midió la revisión adversarial con `tracemalloc` y con `getsizeof` recursivo:
#: no son «unos 30 KB con 50 clientes» sino **3.957 KiB**, porque cada entrada
#: es un `int` de Python en un `dict` y un `set`, no cuatro bytes. Sigue siendo
#: aceptable —4 MB por 50 clientes— pero se dice el número real.
DEFAULT_ACK_HORIZON = 40

#: Ticks seguidos fallando al producir o enviar antes de dar por perdida una
#: sesión. No es lo mismo que el plazo de silencio: un cliente puede seguir
#: mandando datagramas —así que nunca caduca por `timeout_ticks`— mientras su
#: estado es imposible de serializar. Sin este contador esa sesión es inmortal y
#: gasta una excepción por tick para siempre.
DEFAULT_MAX_SEND_FAILURES = 10

#: Ticks sin recibir nada antes de dar a un cliente por ido. 100 a 20 Hz son 5
#: segundos. Sin este plazo, cada cliente que cierra el juego de golpe deja su
#: sesión viva para siempre y el servidor gasta un paquete por tick en hablarle
#: a nadie.
DEFAULT_TIMEOUT_TICKS = 100

#: Tope de sesiones vivas. **El plazo de silencio acota la vida de cada sesión,
#: no cuántas hay**, y esa distinción costó un corruptor: sin tope, un atacante
#: abre las que quiera y todas viven los 100 ticks del plazo. La confirmación de
#: ruta las saca del bucle de producción; el tope acota además la memoria.
#:
#: 200 son cuatro veces los 50 clientes normativos: holgura para una avalancha de
#: reconexiones legítimas sin dejar la puerta abierta.
DEFAULT_MAX_SESSIONS = 200

#: **Cadencia de envío por cliente.** A cada cliente le toca 1 de cada
#: `cadencia` ticks. `1` es «a todos, todos los ticks», que es lo que el motor
#: hacía y sigue siendo lo que hace por omisión.
#:
#: Existe porque el perfilado del §2 midió que **el 69,6 % del coste de la red no
#: escala con los pares cliente-entidad: escala con el NÚMERO DE LLAMADAS**. Ese
#: 69,6 % no lo quita ningún rediseño del diff, y agrupar llamadas ya se probó
#: dos veces y chocó con que los conjuntos visibles son casi disjuntos (Jaccard
#: medio 0,0204). Lo que no se había probado es **reducirlas**.
#:
#: Medido en la Fase 18 sobre el mundo de `m61`, 50 clientes, dos corridas con
#: bytes y llamadas **idénticos**:
#:
#: | `k` | llamadas/tick | B/tick | MB/s | deltas | fallbacks |
#: |-----|---------------|--------|------|--------|-----------|
#: | 1   | 50,0          | 405.429| 8,11 | 2.150  | 0         |
#: | 2   | 25,0          | 258.050| 5,16 | 1.050  | **0**     |
#: | 3   | 16,6          | 184.190| 3,68 |   619  | 64        |
#: | 4   | 12,5          | 142.034| 2,84 |    80  | 420       |
#:
#: **`k = 2` es el único punto que no paga**: parte las llamadas por la mitad sin
#: un solo fallback. A partir de 3 la base envejece entre envíos, el delta deja
#: de emparejar y el codificador vuelve a la foto — o sea que se ahorran llamadas
#: comprando bytes, que es el intercambio contrario al que se busca.
#:
#: **Lo que cuesta, y no es de rendimiento**: la latencia por cliente pasa de 1 a
#: `k` ticks. A 20 Hz, de 50 a 100 ms con `k = 2`. Es una decisión de producto y
#: por eso el valor por omisión sigue siendo 1: el motor no la toma por nadie.
DEFAULT_CADENCE = 1


@dataclass(slots=True)
class Session:
    """Un cliente. Vive mientras dé señales de vida."""

    address: object
    connection: Connection = field(default_factory=Connection)
    #: Último tick en que llegó algo suyo.
    last_seen: int = 0
    #: **Ranura de cadencia.** Fija al abrir la sesión y estable mientras viva:
    #: el cliente recibe estado en los ticks `t` con `(t + ranura) % cadencia ==
    #: 0`. Si se recalculara por tick —por posición en un diccionario, por
    #: ejemplo— un cliente que entra o sale correría las fases de los demás y
    #: habría clientes saltados dos veces seguidas.
    slot: int = 0
    #: Todavía no ha recibido una foto completa. Lo consume el subsistema 48:
    #: un cliente que entra a mitad de partida **no puede** recibir un delta,
    #: porque no tiene contra qué aplicarlo.
    needs_baseline: bool = True
    bytes_sent: int = 0
    packets_sent: int = 0
    #: El último mensaje completo que mandó este cliente. El servidor **no lo
    #: interpreta**: el formato del acuse es del cliente (49), y ponerlo aquí
    #: además es cómo se acaban teniendo dos formatos que se separan un día.
    last_message: bytes | None = None
    #: La secuencia de ese mensaje. Es lo que permite descartar lo viejo sin
    #: entender el contenido.
    last_sequence: int | None = None
    #: **El tick base que el servidor SABE que este cliente tiene entero.**
    #: Autoridad única: la prueba de ficha (58). Ver `_absorb_token`.
    #:
    #: El 51 lo derivaba de los acuses de cabecera y **eso no era saber nada**: la
    #: revisión adversarial midió que un cliente que escribe `ack`/`ack_bits` a
    #: mano lo pone donde quiera. Ahí estaba ACU-1 de la Fase 14, que el 58 creyó
    #: cerrar añadiendo la ficha **sin retirar el camino viejo**: con las dos
    #: autoridades sobre el mismo campo ganaba la débil, porque `_absorb_acks`
    #: corría antes y solo podía subir el valor. Medido en 5 de 5 semillas:
    #: `acked_tick = 9` con **cero** ticks aplicados, y el tick siguiente saliendo
    #: como delta de 59 B contra una base que el cliente nunca tuvo.
    acked_tick: int | None = None
    #: **Lo que el cliente DICE haber recibido**, derivado de sus acuses de
    #: cabecera. No decide nada: es el testigo de entrega del 51, y se conserva
    #: porque mide algo real —qué datagramas volvieron— siempre que no se le
    #: llame autoridad. Un cliente lo pone donde quiera.
    delivered_tick: int | None = None
    #: **La sesión, emitida por el servidor** (58). Ocho bytes aleatorios: el
    #: `source` del datagrama no autentica nada y un tercero que conozca la
    #: dirección de la víctima entra en su sesión.
    connection_id: int = 0
    #: `prueba -> tick`. La prueba es el **XOR de una ficha por fragmento**, y el
    #: cliente la devuelve cuando **aplica** ese tick. Lo que no recibió entero no
    #: lo puede producir, y eso es lo que hace verdad la autoridad del 51.
    tick_of_token: dict[int, int] = field(default_factory=dict)
    #: Pruebas descartadas por repetirse. Con 32 bits y ≤40 vivas la colisión es
    #: rarísima, pero cuando pasa **las dos entradas se tiran**: confirmar el tick
    #: equivocado es exactamente el fallo que la ficha existe para impedir, y
    #: perder una confirmación solo cuesta una foto completa.
    token_collisions: int = 0
    #: **Ha probado retorno de ruta**: ha llegado algo suyo con el
    #: `connection_id` que solo se dijo a su dirección. Hasta entonces no se le
    #: manda estado — ver `Server._abrir`.
    confirmed: bool = False
    #: `secuencia -> tick` de lo mandado y aún sin confirmar.
    tick_of_sequence: dict[int, int] = field(default_factory=dict)
    #: Ticks seguidos en los que producir o enviar su estado ha fallado. Se
    #: pone a cero en cuanto uno sale bien.
    send_failures: int = 0
    #: `tick -> secuencias suyas que faltan por acusar`. Un tick sirve de base
    #: **solo cuando el conjunto se vacía**: un delta se aplica sobre el estado
    #: entero, y un tick al que le falta un fragmento no es un estado.
    missing_of_tick: dict[int, set[int]] = field(default_factory=dict)


@dataclass(slots=True)
class TickReport:
    """Lo que costó un tick, por partidas.

    Existe con esta forma porque C4 se mide sobre ella: el panel de la fase
    midió que el diseño v1 **dejaba fuera el envío**, que es la partida más
    cara, y un informe que no la separe repetiría el error.
    """

    tick: int
    #: Milisegundos por partida.
    sim_ms: float = 0.0
    identity_ms: float = 0.0
    produce_ms: float = 0.0
    send_ms: float = 0.0
    clients: int = 0
    bytes_sent: int = 0
    packets_sent: int = 0
    joined: int = 0
    dropped: int = 0
    #: Sesiones cuya producción o envío lanzó en este tick. **Va en el informe
    #: porque un fallo que no se publica es indistinguible de un cliente que no
    #: recibe nada.**
    send_errors: int = 0
    #: Sesiones que este tick no recibieron estado por no haber probado retorno
    #: de ruta. **Se publica**: si crece, o hay clientes que no consiguen
    #: repetir su `connection_id`, o alguien está inundando de saludos.
    unconfirmed: int = 0
    #: Sesiones que este tick no tocaban por cadencia. **Se publica**: sin él no
    #: hay forma de distinguir «los aplacé» de «los perdí».
    deferred: int = 0
    #: **La identidad que cuadra**, y no es la obvia:
    #:
    #:     served + deferred + unconfirmed == clients + dropped
    #:
    #: `clients` se toma **después** de `_drop_silent`, así que un tick con bajas
    #: tiene sesiones contabilizadas en las tres primeras casillas que ya no están
    #: en la cuarta. No hay ningún camino en que una sesión no sume en una de las
    #: tres —comprobado con `_state_for` lanzando, con carga vacía y con sesión
    #: recién abierta sin confirmar—, pero la suma solo cierra con `dropped`.
    #:
    #: **Llamadas a `_state_for` en este tick.** No es `clients`, que son las
    #: sesiones vivas: es el número que el frente U8 ataca, porque el 69,6 % del
    #: coste de la red va por llamada y no por par cliente-entidad. Sin este
    #: contador, la cadencia no se puede medir desde dentro del motor —solo desde
    #: un banco— y un criterio que solo vive en un banco no lo vigila el CI.
    served: int = 0

    @property
    def net_ms(self) -> float:
        """Todo lo que no es simular. Es el numerador de C4."""
        return self.identity_ms + self.produce_ms + self.send_ms

    @property
    def net_over_sim(self) -> float:
        """El cociente pareado que C4 juzga. Ver el §6 del diseño v2: la forma
        en fracción de `tick − sim` era **1,83× más inestable** que ésta."""
        return self.net_ms / self.sim_ms if self.sim_ms > 0 else float("inf")


class Server:
    """El servidor autoritativo. Un `World`, N clientes, sin render.

    `step(dt)` avanza el mundo. `state_for(session, tick)` produce lo que se le
    manda a cada cliente y devuelve `bytes`; los subsistemas 47 y 48 son los que
    lo rellenan de verdad — aquí es un enchufe declarado, no una simplificación
    que se olvidó cerrar.
    """

    __slots__ = (
        "_accumulator",
        "_arena",
        "_by_id",
        "_entities",
        "_last_report",
        "_link",
        "_sessions",
        "_slot_census",
        "_state_for",
        "_step",
        "ack_horizon",
        "address",
        "cadence",
        "max_catchup",
        "max_send_failures",
        "max_sessions",
        "netids",
        "rejected_sessions",
        "send_errors",
        "skipped_ticks",
        "stale_datagrams",
        "tick",
        "tick_rate",
        "timeout_ticks",
        "world",
    )

    def __init__(
        self,
        world: object,
        *,
        step: Callable[[float], None],
        link: object,
        address: object = "server",
        state_for: Callable[[Session, int], bytes] | None = None,
        entities: Callable[[], Iterable[int]] | None = None,
        tick_rate: float = DEFAULT_TICK_RATE,
        max_catchup: int = DEFAULT_MAX_CATCHUP,
        timeout_ticks: int = DEFAULT_TIMEOUT_TICKS,
        ack_horizon: int = DEFAULT_ACK_HORIZON,
        max_send_failures: int = DEFAULT_MAX_SEND_FAILURES,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        cadence: int = DEFAULT_CADENCE,
        arena: ScratchArena | None = None,
    ) -> None:
        if tick_rate <= 0.0:
            raise ValueError(f"tick_rate={tick_rate}: un servidor sin tick no simula")
        self.world = world
        self.address = address
        self.tick_rate = float(tick_rate)
        self.max_catchup = int(max_catchup)
        self.timeout_ticks = int(timeout_ticks)
        self.ack_horizon = max(int(ack_horizon), 1)
        self.max_send_failures = max(int(max_send_failures), 1)
        self.max_sessions = max(int(max_sessions), 1)
        # **Se valida, no se recorta.** Un `max(..., 1)` silencioso convertiría
        # `cadencia=0` en «a todos, todos los ticks», que es justo lo contrario
        # de lo que quien escribe un 0 espera; y `cadencia=-1` es un error de
        # cálculo del llamante, no una preferencia.
        if int(cadence) < 1:
            raise ValueError(
                f"cadencia={cadence}: al menos 1. Es «1 de cada k ticks por "
                "cliente», así que 1 es «a todos, todos los ticks»"
            )
        # **Y no puede pasar del plazo de silencio.** Con `cadence >=
        # timeout_ticks` el cliente no recibe nada que acusar antes de que el
        # servidor lo lea como mudo: medido con `timeout_ticks = 100`, k=150 mata
        # la sesión en el tick 102. Es una configuración que no puede funcionar,
        # y el sitio de decirlo es aquí.
        if int(cadence) >= self.timeout_ticks:
            raise ValueError(
                f"cadence={cadence} con timeout_ticks={self.timeout_ticks}: el "
                "cliente se quedaría mudo antes de recibir su primera foto y el "
                "servidor lo desconectaría por silencio"
            )
        self.cadence = int(cadence)
        #: Ranura del próximo cliente. Reparte las fases para que los clientes no
        #: caigan todos en el mismo tick: con todos a fase 0 la cadencia no
        #: ahorraría trabajo, lo APELOTONARÍA en uno de cada `k` ticks y dejaría
        #: los otros vacíos. El pico es lo que mata un frame, no la media.
        #: Cuántas sesiones **confirmadas** hay en cada ranura. La ranura nueva
        #: es la menos poblada, y no un contador que avanza.
        self._slot_census = [0] * self.cadence
        #: Total de fallos de producción o envío desde que arrancó.
        self.send_errors = 0
        #: Saludos que no consiguieron sesión, o desalojaron a una sin confirmar,
        #: por estar el servidor en el tope. **Se publica**: si crece sin que
        #: crezcan los clientes, alguien está inundando.
        self.rejected_sessions = 0
        self.tick = 0
        self.skipped_ticks = 0
        #: Datagramas descartados por venir de una secuencia ya vista.
        self.stale_datagrams = 0
        self.netids = NetIdRegistry()
        self._step = step
        self._link = link
        self._state_for = state_for or (lambda _s, _t: b"")
        self._entities = entities or (lambda: ())
        self._sessions: dict[object, Session] = {}
        #: `connection_id -> sesión`. Es el índice de verdad (58); el de
        #: dirección se conserva para poder contestar y para las consultas.
        self._by_id: dict[int, Session] = {}
        self._accumulator = 0.0
        self._last_report: TickReport | None = None
        # Siempre, aunque haya un solo mundo: no cuesta nada y deja el camino
        # abierto al segundo. Ver la cabecera.
        self._arena = arena or ScratchArena()
        self._arena.register(world)
        link.bind(address, self._on_datagram)

    # -- consulta ----------------------------------------------------------

    @property
    def dt(self) -> float:
        return 1.0 / self.tick_rate

    @property
    def sessions(self) -> tuple[Session, ...]:
        # **El índice de verdad es `_by_id`** (58). El de dirección solo sirve
        # para buscar, y ahí puede haber colisiones: dos clientes detrás del
        # mismo NAT comparten dirección, y un tercero puede falsificarla. Si el
        # bucle iterara por dirección, una colisión dejaría a una sesión sin
        # servicio y sin caducar nunca.
        return tuple(self._by_id.values())

    @property
    def last_report(self) -> TickReport | None:
        return self._last_report

    def session(self, address: object) -> Session | None:
        """Busca por dirección. **Es una comodidad, no el índice**: ver
        `sessions`. Con dos sesiones en la misma dirección devuelve la última."""
        return self._sessions.get(address)

    def session_by_id(self, connection_id: int) -> Session | None:
        return self._by_id.get(int(connection_id))

    # -- entrada -----------------------------------------------------------

    def _on_datagram(self, source: object, datagram: bytes) -> None:
        """Lo llama el enlace. **Empuja, no se sondea**: el panel midió que
        copiar el `poll` de `engine.assets` cuesta 25 ms p50 de latencia
        añadida a 20 Hz sobre un suelo de 0,02 ms."""
        # **La sesión se busca por `connection_id`, no por dirección** (58). Un
        # `source` no autentica nada: la revisión midió que un tercero que
        # conozca la dirección de la víctima le manda un datagrama de secuencia
        # alta y le deja **0 de 198** órdenes legítimas aceptadas, con 27,31
        # minutos de recuperación en el peor caso.
        try:
            header, _ = Header.unpack(datagram)
        except Exception:
            return
        session = self._by_id.get(header.connection_id) if header.connection_id else None
        if session is None:
            if header.connection_id:
                # Trae una sesión que no existe: o caducó o se la inventó.
                self.stale_datagrams += 1
                return
            # **Un fragmento suelto no abre sesión.** Con `connection_id = 0` todo
            # datagrama llamaba a `_abrir`, así que un primer mensaje fragmentado
            # abría **una sesión por fragmento**: medido, 4.000 B del mismo cliente
            # dejaban `len(sessions) == 4`. El saludo cabe de sobra en un
            # datagrama, y quien mande un mensaje grande sin sesión ya está
            # haciendo algo que el protocolo no contempla.
            if header.fragmented and header.fragment_index != 0:
                self.stale_datagrams += 1
                return
            session = self._open_session(source)
            if session is None:
                return
        else:
            # **Retorno de ruta probado**: este datagrama trae el `connection_id`
            # que solo se mandó a la dirección de la sesión. Ver `_abrir`.
            if not session.confirmed:
                self._assign_slot(session)
            session.confirmed = True
        session.address = source  # puede cambiar de puerto; la sesión no
        session.last_seen = self.tick
        try:
            header, message = session.connection.receive(datagram)
            if message:
                # **Solo si es más nuevo.** Sin esto, un datagrama reordenado o
                # duplicado hacía retroceder el acuse —medido: 10 → 12 → **11**,
                # y 10 → 11 → 12 → **10**— y el servidor recalculaba el delta
                # contra una base vieja. Un solo acuse reordenado costó **+48,6 %
                # de bytes** en veinte ticks y una foto completa de más.
                #
                # `sequence_newer` compara en el espacio circular de 16 bits: con
                # `>` a secas, el primer paquete tras el giro parecería viejo y el
                # servidor dejaría de acusar durante 32.768 paquetes.
                if session.last_sequence is None or sequence_newer(
                    header.sequence, session.last_sequence
                ):
                    session.last_message = message
                    session.last_sequence = header.sequence
                else:
                    self.stale_datagrams += 1
            # **Los acuses se absorben SIEMPRE**, aunque el datagrama traiga un
            # fragmento suelto o venga reordenado: el mapa de acuse habla de lo
            # que mandamos NOSOTROS y no tiene nada que ver con el orden en que
            # llegan sus mensajes. Descartarlo con el mensaje viejo perdería
            # confirmaciones que no volverían a repetirse.
            self._absorb_acks(session, header)
            self._absorb_token(session, header)
        except Exception:
            # Un datagrama corrupto o de otro protocolo **no puede tirar el
            # tick**: se descarta y la sesión sigue. Lanzar aquí convertiría a
            # cualquiera con un puerto abierto en alguien que puede parar el
            # servidor mandando basura.
            return

    # -- el bucle ----------------------------------------------------------

    def advance(self, elapsed: float) -> int:
        """Corre los ticks que toquen tras `elapsed` segundos de reloj.

        Devuelve cuántos corrió. Los que no caben por el techo de recuperación
        **se cuentan en `skipped_ticks`**, no se acumulan: ver la espiral de la
        muerte en la cabecera del módulo.
        """
        # **NaN e inf, antes que el signo.** `nan < 0.0` es `False`, así que la
        # guarda de abajo los dejaba pasar y **envenenaban el acumulador**: a
        # partir de ahí `int(nan / dt)` lanza en TODOS los `advance` siguientes y
        # el servidor no vuelve a tickear jamás. Medido en la Fase 19: tras un
        # solo `advance(nan)`, 5 de 5 llamadas normales lanzan y `tick` queda
        # congelado. Un estado terminal permanente a partir de un valor que un
        # reloj puede producir —una resta de dos lecturas iguales dividida por
        # cero, un `perf_counter` de un proceso suspendido—.
        #
        # Se lanza en vez de ignorar el frame: el acumulador queda **intacto**,
        # así que el error es del llamante y el servidor sigue vivo, que es la
        # diferencia entre un fallo y un estado terminal.
        if not math.isfinite(elapsed):
            raise ValueError(
                f"elapsed={elapsed}: no es finito. El acumulador queda intacto y "
                "el servidor sigue vivo; revisa el reloj del llamante"
            )
        if elapsed < 0.0:
            raise ValueError(f"elapsed={elapsed}: el reloj no va hacia atrás")
        self._accumulator += elapsed
        due = int(self._accumulator / self.dt)
        ran = min(due, self.max_catchup)
        if due > ran:
            self.skipped_ticks += due - ran
        self._accumulator -= due * self.dt
        for _ in range(ran):
            self.step_once()
        return ran

    def step_once(self) -> TickReport:
        """Un tick completo: entrada, simulación, identidad, envío."""
        report = TickReport(tick=self.tick)
        before = len(self._by_id)

        # 1. La entrada, **antes de simular**. Una orden que llega en el tick T
        #    tiene que influir en el tick T; procesarla después la retrasa uno
        #    entero, y a 20 Hz eso son 50 ms que el jugador nota.
        self._link.pump(self.tick)
        report.joined = len(self._by_id) - before

        # 2. La simulación, con el scratch de ESTE mundo puesto.
        t0 = time.perf_counter()
        with self._arena.bound(self.world):
            self._step(self.dt)
        report.sim_ms = (time.perf_counter() - t0) * 1000.0

        # 3. La identidad: quién nació y quién murió en este tick.
        t0 = time.perf_counter()
        alive = np.fromiter(self._entities(), dtype=np.int64)
        self.netids.sync(alive)
        report.identity_ms = (time.perf_counter() - t0) * 1000.0

        # 4. Producir y enviar, con los relojes separados: C4 se mide sobre
        #    estas partidas y el panel derribó al diseño v1 por dejar el envío
        #    fuera de la contabilidad.
        for session in list(self._by_id.values()):
            # **Aislado POR SESIÓN.** La entrada ya lo estaba —`_on_datagram`
            # envuelve— y la salida no, y la revisión adversarial midió lo que
            # eso cuesta: un `state_for` que lanza congela `self.tick` mientras
            # `self._step(dt)` sigue avanzando el mundo, así que **197 de 200
            # ticks se pierden**, salen 197 datagramas etiquetados con el mismo
            # tick y estados distintos, y `_drop_silent` no llega a correr nunca
            # —las sesiones se vuelven inmortales—.
            #
            # Un cliente no puede parar a los demás, y tampoco puede pararse el
            # servidor entero por un paquete que no cabe: la foto completa a
            # 20.000 entidades pasa del tope de fragmentación (17.731 con el
            # esquema de los bancos) y `send` lanza.
            # **A quien no ha probado retorno de ruta no se le manda estado.**
            # Ver `_abrir`: es lo que separa 13.485,6× de amplificación de 1×, y
            # lo que impide que 1.000 sesiones fantasma se coman el tick.
            if not session.confirmed:
                report.unconfirmed += 1
                continue
            # **La cadencia va DESPUÉS de la confirmación y ANTES de producir.**
            # Después, porque un cliente sin retorno de ruta probado no está
            # aplazado: está sin derecho a estado, y contarlo en las dos casillas
            # haría que las cifras del informe no sumaran. Y antes de producir,
            # porque el 69,6 % que este frente ataca **es la llamada**: aplazar
            # después de `_state_for` ahorraría el envío y pagaría el codificador
            # igual, que es la mitad barata.
            if self.cadence > 1 and (self.tick + session.slot) % self.cadence:
                report.deferred += 1
                continue
            try:
                t0 = time.perf_counter()
                report.served += 1
                payload = self._state_for(session, self.tick)
                report.produce_ms += (time.perf_counter() - t0) * 1000.0
                if not payload:
                    session.send_failures = 0
                    continue
                t0 = time.perf_counter()
                first_sequence = session.connection.local_sequence
                # **Una ficha por fragmento**, y lo que se guarda es el XOR: la
                # prueba de haber recibido el mensaje entero. Se anota después de
                # mandar porque el número de fragmentos lo decide `send`.
                for datagram in session.connection.send(payload, prove=True):
                    self._link.send(self.address, session.address, datagram, tick=self.tick)
                    session.bytes_sent += len(datagram)
                    session.packets_sent += 1
                    report.bytes_sent += len(datagram)
                    report.packets_sent += 1
                self._record_proof(session, session.connection.token_proof)
                self._record_sent(session, first_sequence, session.connection.local_sequence)
                report.send_ms += (time.perf_counter() - t0) * 1000.0
                session.send_failures = 0
            except Exception:
                # **Se cuenta y se publica**, no se traga en silencio: un fallo
                # que no aparece en el `TickReport` es indistinguible de un
                # cliente que no recibe nada.
                session.send_failures += 1
                self.send_errors += 1
                report.send_errors += 1

        report.dropped = self._drop_silent()
        report.clients = len(self._by_id)
        self.tick += 1
        self._last_report = report
        return report

    # -- la sesion y la ficha (subsistema 58) ------------------------------

    def _open_session(self, source: object) -> Session | None:
        """Abre una sesión y le emite su `connection_id`.

        **No predecible.** Un identificador secuencial o derivado de la
        dirección no valdría: lo que impide entrar en la sesión ajena es que un
        tercero no pueda adivinarlo. Son 64 bits del CSPRNG y la revisión
        adversarial lo comprobó: 2,71e-18 por intento con 50 sesiones vivas, y un
        id inexistente devuelve **0 datagramas**, así que tampoco hay oráculo.

        ## Lo que este método NO puede hacer: creer al `source`

        La dirección de origen de un datagrama UDP no la autentica nadie. Hasta
        que vuelva algo con el `connection_id` —que solo se dijo a esa
        dirección— la sesión está **sin confirmar** y `step_once` no le manda
        estado. La revisión adversarial midió lo que costaba no hacerlo, y sobre
        socket real, no sobre el enlace de mentira:

        - **Amplificación 13.485,6×**: un saludo de 26 B con dirección
          falsificada sacaba 350.626 B en 301 datagramas contra la víctima.
        - **Inundación de CPU 448,9×** [354,3..517,4]: cada sesión fantasma
          entraba en el bucle de producción durante los 100 ticks del plazo, a
          0,0455 ms cada una, así que el presupuesto de 50 ms se agotaba con
          **11 saludos por tick — 5,7 KB/s**, y eso con 200 entidades.

        Con la confirmación, lo que un saludo falsificado saca es **el saludo de
        vuelta y nada más**. No es una cookie sin estado —eso exige un HMAC con
        secreto y época, y sale de esta fase— así que el estado por sesión sigue
        existiendo y por eso hay `max_sessions`.
        """
        # Un cliente que aún no sabe su sesión reintenta el saludo. Si cada
        # reintento abriera una sesión, el propio cliente honesto sería el
        # generador: medido, 1.000 datagramas idénticos → 1.000 sesiones.
        existing = self._sessions.get(source)
        if (
            existing is not None
            and not existing.confirmed
            and existing.connection_id in self._by_id
        ):
            for datagram in existing.connection.send(b""):
                self._link.send(self.address, source, datagram, tick=self.tick)
            return existing
        if len(self._by_id) >= self.max_sessions:
            # Se desaloja a la **más joven sin confirmar**: la que menos ha
            # probado y la que más probablemente sea del que está inundando.
            # Sacrificar a una confirmada premiaría al atacante.
            newest = max(
                (s for s in self._by_id.values() if not s.confirmed),
                key=lambda s: s.last_seen,
                default=None,
            )
            if newest is None:
                self.rejected_sessions += 1
                return None
            self._forget_session(newest)
            self.rejected_sessions += 1
        session = Session(address=source, connection_id=secrets.randbits(64))
        session.connection.connection_id = session.connection_id
        self._sessions[source] = session
        self._by_id[session.connection_id] = session
        # **El saludo se contesta en el acto, aunque no haya estado que mandar.**
        # El cliente no puede repetir un `connection_id` que nadie le ha dicho, y
        # un servidor cuyo `state_for` devuelve vacío —un lobby, un tick sin
        # cambios— dejaría a ese cliente abriendo una sesión nueva con cada
        # datagrama. Medido antes de arreglarlo: 30 datagramas del mismo cliente
        # abrían **10 sesiones**.
        for datagram in session.connection.send(b""):
            self._link.send(self.address, source, datagram, tick=self.tick)
        return session

    def _record_proof(self, session: Session, proof: int) -> None:
        """Guarda `prueba -> tick`, y **no pisa nunca**.

        `tick_of_token[p] = tick` a secas era un corruptor sin atacante: dos ticks
        con la misma prueba y un acuse retrasado legítimo confirma el que no se
        aplicó — justo lo que la ficha existe para impedir. Medido forzando la
        colisión: un cliente que aplicó hasta el tick 6 y devuelve esa prueba se
        lleva `acked_tick = 39`, **33 ticks de adelanto**.

        Cuando choca se tiran **las dos**. Perder una confirmación cuesta una foto
        completa; confirmar el tick equivocado cuesta la partida. Y el 0 se
        descarta igual, porque `_absorb_token` lo lee como «sin ficha».
        """
        if proof == 0 or proof in session.tick_of_token:
            session.tick_of_token.pop(proof, None)
            session.token_collisions += 1
            return
        session.tick_of_token[proof] = self.tick

    def _absorb_token(self, session: Session, header) -> None:
        """La prueba que vuelve dice qué tick **aplicó** el cliente.

        **Es la única autoridad sobre `acked_tick`.** Es lo que el 51 no podía
        saber: `ack` y `ack_bits` los escribe el cliente, así que puede reclamar
        ticks que no recibió —medido, 300 de 300 falsificaciones aceptadas—. La
        prueba no, porque es el XOR de una ficha por fragmento y solo la tiene
        quien recibió el mensaje entero.

        Y de paso resuelve lo que `protocol.py` no puede: una secuencia entra en
        `_received` **antes de reensamblar**, así que un tick a medias contaba
        como recibido.

        La prueba **se consume**. Un cliente que repita la misma no vuelve a
        mover nada, y eso cierra de paso el reenvío de un datagrama capturado.
        """
        if not header.token:
            return
        tick = session.tick_of_token.pop(int(header.token), None)
        if tick is None:
            return
        if session.acked_tick is None or tick > session.acked_tick:
            session.acked_tick = tick

    # -- el acuse cableado (subsistema 51) ---------------------------------

    def _record_sent(self, session: Session, first: int, last: int) -> None:
        """Anota qué secuencias llevan el estado de este tick.

        Es la mitad del 51 que el servidor escribe; la otra la lee de los acuses.
        Sin esta anotación no hay forma de saber qué tick reconstruye un acuse:
        el mapa de bits del 46 habla de **datagramas**, y un tick son diez.
        """
        sequences = set()
        seq = int(first)
        while seq != int(last):
            session.tick_of_sequence[seq] = self.tick
            sequences.add(seq)
            seq = (seq + 1) & 0xFFFF
        if sequences:
            session.missing_of_tick[self.tick] = sequences
        self._forget_old(session)

    def _absorb_acks(self, session: Session, header) -> None:
        """Marca como recibidas las secuencias que esta cabecera reconoce.

        **Escribe `delivered_tick`, NO `acked_tick`.** Lo segundo es lo que hacía
        y era la raíz de tres hallazgos de la revisión: el cliente escribe
        `ack`/`ack_bits`, así que esto es *lo que el cliente dice*, no lo que el
        servidor sabe. Sigue aquí porque medir la entrega es útil; lo que no vale
        es que decida la base del delta.

        **Es incremental y no un barrido, y la razón está medida.** El panel de
        la fase midió que `_acked` se poda a la ventana —40 secuencias, o sea
        **4,0 ticks** a diez fragmentos; el 3,67 que se publicó al principio era
        la cuenta a nueve— así que preguntar cada tick «¿están todas las de T?»
        solo encuentra base en **131,5 de 300 ticks**: a un 20 % de pérdida el
        hueco medio entre ticks completos es de **7,5**, mucho más que la
        ventana.

        Anotando la confirmación **cuando llega**, la ventana solo tiene que
        cubrir el viaje de ida y vuelta —2 ticks normativos, 20 secuencias, que
        sí caben en 33— y el hueco entre ticks completos deja de importar.
        """
        for seq in acked_sequences(header):
            tick = session.tick_of_sequence.pop(seq, None)
            if tick is None:
                continue
            missing = session.missing_of_tick.get(tick)
            if missing is None:
                continue
            missing.discard(seq)
            if missing:
                continue
            del session.missing_of_tick[tick]
            if session.delivered_tick is None or tick > session.delivered_tick:
                session.delivered_tick = tick

    def _forget_old(self, session: Session) -> None:
        """Olvida los ticks que ya no pueden servir de base.

        Sin esto, un cliente que no acuse nunca hace crecer los dos mapas con la
        partida entera — que es el mismo fallo que `Connection._prune` evita una
        capa más abajo, y por el mismo motivo: un mapa que crece con la historia
        no es estado, es registro de sesión.

        ## Las pruebas se podan SIEMPRE, y por qué estaban detrás del `return`

        Estaban, y era una fuga cuyo disparador es **la conducta correcta**. El
        `return` temprano mira `missing_of_tick`, que un cliente honesto vacía en
        cuanto acusa: con pérdida 0,00 el mapa llegaba a **1.000 fichas en 1.000
        ticks** —crecimiento exactamente lineal, 960 de ellas podables— y con
        pérdida 0,05 se quedaba en 42, o sea que **cuanto mejor iba la conexión,
        más fugaba**. Medido con `tracemalloc`: 100,2 B por entrada, **344 MiB por
        hora con 50 clientes**. Es la misma inversión de régimen que NET-1 en la
        Fase 13, y multiplicaba por 900 la probabilidad de que dos pruebas
        colisionaran.
        """
        horizon = self.tick - self.ack_horizon
        for token in [f for f, tk in session.tick_of_token.items() if tk < horizon]:
            del session.tick_of_token[token]
        if len(session.missing_of_tick) <= self.ack_horizon:
            return
        for oldest in sorted(session.missing_of_tick)[: -self.ack_horizon]:
            for seq in session.missing_of_tick.pop(oldest):
                session.tick_of_sequence.pop(seq, None)

    def _drop_silent(self) -> int:
        """Da de baja a los que callan **y a los que no se pueden servir**.

        Los dos casos existen por separado y ninguno cubre al otro: un cliente
        que se va deja de mandar, pero uno cuyo estado no se puede serializar
        sigue mandando y nunca caducaría por silencio.
        """
        gone = [
            s
            for s in self._by_id.values()
            if self.tick - s.last_seen >= self.timeout_ticks
            or s.send_failures >= self.max_send_failures
        ]
        for s in gone:
            self._forget_session(s)
        return len(gone)

    def _assign_slot(self, session: Session) -> None:
        """La ranura **menos poblada**, y solo al confirmar el retorno de ruta.

        Las dos mitades son correcciones de la revisión adversarial, y las dos
        tenían filo:

        1. **Al confirmar, no al abrir.** La primera versión asignaba en
           `_open_session`, antes de que la sesión probase retorno de ruta, así
           que la puerta que para los 13.485,6× de amplificación **no protegía el
           contador**. Medido: con `k−1` saludos de 26 B con dirección
           falsificada por cada alta legítima, los 20 clientes caían en la misma
           ranura —pico 20 contra un ideal de 5— y la cadencia dejaba de repartir
           para pasar a **multiplicar el pico**, que es justo lo que el frente
           quiere evitar. Y de paso el atacante fijaba la latencia de entrada de
           quien se conectara.
        2. **La menos poblada, no un contador monótono.** Con altas y bajas
           normales, un contador que solo sube es un paseo aleatorio sin fuerza
           restauradora: medido con 50 clientes y 500 bajas/altas, el reparto
           derivaba a 34/16 —pico 1,36× el ideal— y empeora con la duración de la
           partida.

        Empatar por la ranura más baja es deliberado: mantiene el reparto
        determinista, que es lo que hace reproducible una partida grabada.
        """
        session.slot = self._slot_census.index(min(self._slot_census))
        self._slot_census[session.slot] += 1

    def _forget_session(self, session: Session) -> None:
        """Saca una sesión de los dos índices."""
        # El censo de ranuras **se decrementa aquí**: sin esto, la ranura de un
        # cliente que se fue seguiría contando como ocupada y el reparto se
        # desequilibraría solo con el paso de la partida.
        if session.confirmed and self._by_id.get(session.connection_id) is session:
            self._slot_census[session.slot] -= 1
        self._by_id.pop(session.connection_id, None)
        # Solo si el índice por dirección sigue apuntando a ESTA sesión: otra
        # puede haberlo tomado, y borrarlo dejaría a la viva sin buscar.
        if self._sessions.get(session.address) is session:
            del self._sessions[session.address]

    def close(self) -> None:
        self._sessions.clear()
        self._by_id.clear()
