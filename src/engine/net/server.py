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
    #: **La sesión, emitida por el servidor** (58). Ocho bytes aleatorios: el
    #: `source` del datagrama no autentica nada y un tercero que conozca la
    #: dirección de la víctima entra en su sesión.
    connection_id: int = 0
    #: `ficha -> tick`. La ficha va en la cabecera de lo que se manda y el
    #: cliente la devuelve cuando **aplica** ese tick. Lo que no recibió no lo
    #: puede producir, y eso es lo que hace verdad la autoridad del 51.
    tick_of_token: dict[int, int] = field(default_factory=dict)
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
        "_state_for",
        "_step",
        "ack_horizon",
        "address",
        "max_catchup",
        "max_send_failures",
        "netids",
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
        #: Total de fallos de producción o envío desde que arrancó.
        self.send_errors = 0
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
            session = self._abrir(source)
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
            try:
                t0 = time.perf_counter()
                payload = self._state_for(session, self.tick)
                report.produce_ms += (time.perf_counter() - t0) * 1000.0
                if not payload:
                    session.send_failures = 0
                    continue
                t0 = time.perf_counter()
                # **Una ficha distinta por tick y por sesión.** Se emite antes de
                # mandar y viaja en la cabecera de todos sus fragmentos.
                token = secrets.randbits(32) or 1
                session.tick_of_token[token] = self.tick
                session.connection.outgoing_token = token
                first_sequence = session.connection.local_sequence
                for datagram in session.connection.send(payload):
                    self._link.send(self.address, session.address, datagram, tick=self.tick)
                    session.bytes_sent += len(datagram)
                    session.packets_sent += 1
                    report.bytes_sent += len(datagram)
                    report.packets_sent += 1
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

    def _abrir(self, source: object) -> Session:
        """Abre una sesión y le emite su `connection_id`.

        **No predecible.** Un identificador secuencial o derivado de la
        dirección no valdría: lo que impide entrar en la sesión ajena es que un
        tercero no pueda adivinarlo.
        """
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

    def _absorb_token(self, session: Session, header) -> None:
        """La ficha que vuelve dice qué tick **aplicó** el cliente.

        Es lo que el 51 no podía saber: `ack` y `ack_bits` los escribe el
        cliente, así que puede reclamar ticks que no recibió —medido, 300 de 300
        falsificaciones aceptadas—. La ficha no, porque no la tiene.

        Y de paso resuelve lo que `protocol.py` no puede: una secuencia entra en
        `_received` **antes de reensamblar**, así que un tick a medias contaba
        como recibido. El cliente solo devuelve la ficha del tick que aplicó, y
        aplicar exige el mensaje entero.
        """
        if not header.token:
            return
        tick = session.tick_of_token.get(int(header.token))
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
        for oldest in sorted(session.missing_of_tick)[: -self.ack_horizon]:
            for seq in session.missing_of_tick.pop(oldest):
                session.tick_of_sequence.pop(seq, None)
        horizon = self.tick - self.ack_horizon
        for token in [f for f, tk in session.tick_of_token.items() if tk < horizon]:
            del session.tick_of_token[token]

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
            self._by_id.pop(s.connection_id, None)
            # Solo si el índice por dirección sigue apuntando a ESTA sesión: otra
            # puede haberlo tomado, y borrarlo dejaría a la viva sin buscar.
            if self._sessions.get(s.address) is s:
                del self._sessions[s.address]
        return len(gone)

    def close(self) -> None:
        self._sessions.clear()
        self._by_id.clear()
