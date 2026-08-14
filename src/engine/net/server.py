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

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np

from engine.net.identity import NetIdRegistry
from engine.net.protocol import Connection, acked_sequences, sequence_newer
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
#: —2 ticks normativos— con holgura para el jitter. A 10 fragmentos por tick,
#: 40 ticks son 400 secuencias por sesión, o sea unos 30 KB con 50 clientes.
DEFAULT_ACK_HORIZON = 40

#: Ticks sin recibir nada antes de dar a un cliente por ido. 100 a 20 Hz son 5
#: segundos. Sin este plazo, cada cliente que cierra el juego de golpe deja su
#: sesión viva para siempre y el servidor gasta un paquete por tick en hablarle
#: a nadie.
DEFAULT_TIMEOUT_TICKS = 100


@dataclass(slots=True)
class Session:
    """Un cliente. Vive mientras dé señales de vida."""

    address: object
    connection: Connection = field(default_factory=Connection)
    #: Último tick en que llegó algo suyo.
    last_seen: int = 0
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
    #: **El tick base que el servidor SABE que este cliente tiene entero** (51).
    #: No lo escribe el cliente: sale de qué datagramas propios le acusaron.
    acked_tick: int | None = None
    #: `secuencia -> tick` de lo mandado y aún sin confirmar.
    tick_of_sequence: dict[int, int] = field(default_factory=dict)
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
        "_entities",
        "_last_report",
        "_link",
        "_sessions",
        "_state_for",
        "_step",
        "ack_horizon",
        "address",
        "max_catchup",
        "netids",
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
        return tuple(self._sessions.values())

    @property
    def last_report(self) -> TickReport | None:
        return self._last_report

    def session(self, address: object) -> Session | None:
        return self._sessions.get(address)

    # -- entrada -----------------------------------------------------------

    def _on_datagram(self, source: object, datagram: bytes) -> None:
        """Lo llama el enlace. **Empuja, no se sondea**: el panel midió que
        copiar el `poll` de `engine.assets` cuesta 25 ms p50 de latencia
        añadida a 20 Hz sobre un suelo de 0,02 ms."""
        session = self._sessions.get(source)
        if session is None:
            session = Session(address=source)
            self._sessions[source] = session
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
        before = len(self._sessions)

        # 1. La entrada, **antes de simular**. Una orden que llega en el tick T
        #    tiene que influir en el tick T; procesarla después la retrasa uno
        #    entero, y a 20 Hz eso son 50 ms que el jugador nota.
        self._link.pump(self.tick)
        report.joined = len(self._sessions) - before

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
        for session in list(self._sessions.values()):
            t0 = time.perf_counter()
            payload = self._state_for(session, self.tick)
            report.produce_ms += (time.perf_counter() - t0) * 1000.0
            if not payload:
                continue
            t0 = time.perf_counter()
            primera = session.connection.local_sequence
            for datagram in session.connection.send(payload):
                self._link.send(self.address, session.address, datagram, tick=self.tick)
                session.bytes_sent += len(datagram)
                session.packets_sent += 1
                report.bytes_sent += len(datagram)
                report.packets_sent += 1
            self._record_sent(session, primera, session.connection.local_sequence)
            report.send_ms += (time.perf_counter() - t0) * 1000.0

        report.dropped = self._drop_silent()
        report.clients = len(self._sessions)
        self.tick += 1
        self._last_report = report
        return report

    # -- el acuse cableado (subsistema 51) ---------------------------------

    def _record_sent(self, session: Session, first: int, last: int) -> None:
        """Anota qué secuencias llevan el estado de este tick.

        Es la mitad del 51 que el servidor escribe; la otra la lee de los acuses.
        Sin esta anotación no hay forma de saber qué tick reconstruye un acuse:
        el mapa de bits del 46 habla de **datagramas**, y un tick son diez.
        """
        secuencias = set()
        seq = int(first)
        while seq != int(last):
            session.tick_of_sequence[seq] = self.tick
            secuencias.add(seq)
            seq = (seq + 1) & 0xFFFF
        if secuencias:
            session.missing_of_tick[self.tick] = secuencias
        self._forget_old(session)

    def _absorb_acks(self, session: Session, header) -> None:
        """Marca como recibidas las secuencias que esta cabecera reconoce.

        **Es incremental y no un barrido, y la razón está medida.** El panel de
        la fase midió que `_acked` se poda a la ventana —40 secuencias, o sea
        3,67 ticks a diez fragmentos— así que preguntar cada tick «¿están todas
        las de T?» solo encuentra base en **131,5 de 300 ticks**: a un 20 % de
        pérdida el hueco medio entre ticks completos es de **7,5**, mucho más que
        la ventana.

        Anotando la confirmación **cuando llega**, la ventana solo tiene que
        cubrir el viaje de ida y vuelta —2 ticks normativos, 20 secuencias, que
        sí caben en 33— y el hueco entre ticks completos deja de importar.
        """
        for seq in acked_sequences(header):
            tick = session.tick_of_sequence.pop(seq, None)
            if tick is None:
                continue
            faltan = session.missing_of_tick.get(tick)
            if faltan is None:
                continue
            faltan.discard(seq)
            if faltan:
                continue
            del session.missing_of_tick[tick]
            if session.acked_tick is None or tick > session.acked_tick:
                session.acked_tick = tick

    def _forget_old(self, session: Session) -> None:
        """Olvida los ticks que ya no pueden servir de base.

        Sin esto, un cliente que no acuse nunca hace crecer los dos mapas con la
        partida entera — que es el mismo fallo que `Connection._prune` evita una
        capa más abajo, y por el mismo motivo: un mapa que crece con la historia
        no es estado, es registro de sesión.
        """
        if len(session.missing_of_tick) <= self.ack_horizon:
            return
        for viejo in sorted(session.missing_of_tick)[: -self.ack_horizon]:
            for seq in session.missing_of_tick.pop(viejo):
                session.tick_of_sequence.pop(seq, None)

    def _drop_silent(self) -> int:
        """Da por idos a los que llevan `timeout_ticks` sin decir nada."""
        gone = [
            address
            for address, s in self._sessions.items()
            if self.tick - s.last_seen >= self.timeout_ticks
        ]
        for address in gone:
            del self._sessions[address]
        return len(gone)

    def close(self) -> None:
        self._sessions.clear()
