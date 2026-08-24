"""Subsistema 49 de la Fase 13 — el cliente replicador.

El panel encontró que los siete subsistemas del diseño v1 **eran todos el
servidor**: no había nadie que consumiera lo que se mandaba, así que nada se
podía verificar de extremo a extremo. Esta pieza es ese extremo.

Ocupa el número que tenía la predicción, que salió de la fase con razón medida:
la simulación depende del **orden de fila** —45,47 m de divergencia permutando
filas sobre la misma escena— y sin eso resuelto un cliente no puede re-simular.
Este cliente **observa y aplica**; no predice.

## Materializa por `NetId`, y esa es la razón de existir del 45b

Los enteros de entidad del cliente no son los del servidor: cada `World` los
asigna por su cuenta y en otro orden. El cliente crea sus entidades locales y las
enlaza al `NetId` que llegó por el cable; a partir de ahí, «la entidad 7 del
servidor» y «la entidad 91 del cliente» son la misma cosa y nada más lo dice.

## No conoce los componentes del juego

Recibe columnas y las escribe a través de tres invocables —crear, borrar,
escribir— que le pasa quien lo monta. Es lo que mantiene el módulo en L2: si
conociera `games.colonia`, el motor dependería de un juego.

## Acusa lo que APLICÓ, no lo que recibió

Y la diferencia decide el subsistema 48. El servidor calcula el delta contra la
última foto **reconocida**; si el cliente acusara un paquete que recibió pero no
pudo aplicar —porque le faltaba la base, porque venía a medio fragmentar—, el
servidor construiría el siguiente delta sobre un estado que el cliente no tiene.
Ese es exactamente el fallo que el panel midió: **0 de 300 paquetes aplicados**,
sin que ninguno de los dos extremos vea un error.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from engine.net.identity import NetIdRegistry
from engine.net.protocol import Connection
from engine.net.wire import WireSchema
from engine.serial.arena import ScratchArena


@dataclass(slots=True)
class ClientStats:
    """Lo que el cliente hizo. Contadores, no comentarios: un cliente que deja
    de aplicar sigue dibujando el último estado y solo el contador lo dice."""

    received: int = 0
    applied: int = 0
    baselines: int = 0
    spawned: int = 0
    despawned: int = 0
    #: Altas deshechas porque `_write` del juego lanzó a mitad del paquete. Si no
    #: es cero, el juego tiene un defecto en su escritura **y el mundo local
    #: quedó sin las entidades que ese paquete traía**, no a medias.
    rolled_back: int = 0
    bytes_received: int = 0
    #: Paquetes que llegaron y **no** se pudieron aplicar. Si esto crece, el
    #: cliente está mirando en vez de siguiendo.
    unusable: int = 0
    #: Saludos del servidor: traen la sesión y ningún estado (58).
    handshakes: int = 0
    #: Veces que el cliente ha soltado la sesión y ha vuelto a saludar tras un
    #: silencio largo. Si crece sin que la partida se corte, el plazo está corto.
    reconnects: int = 0
    #: Saludos reintentados por no haber recibido sesión. Distinto de
    #: `reconnects`: aquí no se había llegado a jugar.
    handshake_retries: int = 0
    #: Paquetes descartados por venir de un tick que ya se aplicó. Reordenación y
    #: duplicados son legales en UDP, así que esto no es un error: lo que sería
    #: un error es aplicarlos, porque el mundo retrocedería.
    stale: int = 0


class Client:
    """Un cliente que replica el mundo del servidor. No predice: observa.

    `spawn(n)` crea `n` entidades y devuelve sus enteros locales; `despawn(ents)`
    las quita; `write(ents, columns)` mete las columnas en ellas. Los tres los
    pone quien monta el cliente, y son lo que mantiene este módulo sin saber nada
    del juego.
    """

    __slots__ = (
        "_arena",
        "_despawn",
        "_link",
        "_pending_ack",
        "_silence",
        "_spawn",
        "_tick",
        "_write",
        "address",
        "connection",
        "last_applied_tick",
        "netids",
        "reconnect_after",
        "schema",
        "server",
        "stats",
        "world",
    )

    def __init__(
        self,
        world: object,
        *,
        link: object,
        schema: WireSchema,
        spawn: Callable[[int], np.ndarray],
        despawn: Callable[[np.ndarray], None],
        write: Callable[[np.ndarray, dict[str, np.ndarray]], None],
        address: object = "client",
        server: object = "server",
        reconnect_after: int = 60,
        arena: ScratchArena | None = None,
    ) -> None:
        self.world = world
        self.address = address
        self.server = server
        self.schema = schema
        self.connection = Connection()
        self.netids = NetIdRegistry()
        self.stats = ClientStats()
        self.last_applied_tick: int | None = None
        self._link = link
        self._spawn = spawn
        self._despawn = despawn
        self._write = write
        self._arena = arena
        if arena is not None:
            arena.register(world)
        self._pending_ack = False
        #: Ticks seguidos sin recibir nada. Lo cuenta `ack()`, que el bucle llama
        #: una vez por tick; el cliente no tiene reloj propio a propósito.
        self._silence = 0
        #: El último tick que le dijeron. El cliente no tiene reloj: lo aprende
        #: en `ack()` y lo usa para poner marca a lo que manda por su cuenta.
        self._tick = 0
        #: Tras cuántos ticks de silencio se suelta la sesión. **Tiene que ser
        #: menor que el plazo del servidor** (100 por defecto): si fuera mayor, el
        #: cliente repetiría un `connection_id` ya caducado y el servidor lo
        #: descartaría sin abrirle nada.
        self.reconnect_after = int(reconnect_after)
        link.bind(address, self._on_datagram)

    # -- entrada -----------------------------------------------------------

    def _on_datagram(self, source: object, datagram: bytes) -> None:
        del source
        self.stats.received += 1
        self.stats.bytes_received += len(datagram)
        self._silence = 0
        try:
            header, message = self.connection.receive(datagram)
            # **La sesión la emite el servidor y el cliente la repite** (58). Sin
            # esto, sus datagramas llegan sin `connection_id` y el servidor los
            # trata como un saludo nuevo.
            #
            # **Y solo se adopta UNA vez.** Un tercero que conozca la dirección
            # manda un saludo, el servidor le contesta con una sesión nueva **a
            # esa dirección**, y un cliente que adoptara lo último que le llega
            # cambiaría de sesión sin enterarse: perdería su base y su estado. El
            # test de N4 lo cazó nada más escribirlo.
            if header.connection_id and not self.connection.connection_id:
                self.connection.connection_id = header.connection_id
        except Exception:
            # Un datagrama corrupto no puede tirar al cliente: se descarta y la
            # sesión sigue. Lo mismo que hace el servidor con la basura que
            # llega a un puerto abierto.
            self.stats.unusable += 1
            return
        if message is None:
            return  # era un fragmento y faltan trozos
        if not message:
            # **El saludo del servidor** (58): trae el `connection_id` y nada
            # más. No es estado, así que no cuenta como paquete inservible —
            # contarlo haría que `unusable` empezara en 1 en toda sesión y el
            # contador dejaría de significar «algo va mal».
            self.stats.handshakes += 1
            # **Y se contesta en el acto**, porque hasta que el servidor reciba
            # algo con este `connection_id` no manda estado: es lo que prueba que
            # esta dirección es de verdad la nuestra. Contestar aquí y no en el
            # `ack()` del tick siguiente ahorra un tick de espera al entrar.
            self._confirm_route(self._tick)
            return
        try:
            packet = self.schema.unpack(message)
        except Exception:
            self.stats.unusable += 1
            return
        try:
            self._apply(packet)
            # **La prueba se devuelve solo si el tick se APLICÓ** (58). Es lo que
            # la hace prueba de recepción: es el XOR de una ficha por fragmento,
            # así que un tick a medias no la produce, y uno que no se recibió no
            # tiene nada que devolver.
            self.connection.outgoing_token = self.connection.incoming_proof
        except Exception:
            # **El cliente no puede matar al servidor.** `_on_datagram` lo llama
            # el enlace desde dentro del `pump` del tick, así que una excepción
            # aquí sube por `Server.step_once` y para la simulación de TODOS.
            # La revisión midió tres caminos distintos que llegaban a esto: un
            # `write` del juego que lanza, un `NetId` retirado que vuelve a
            # entrar en el interés, y una foto completa duplicada.
            #
            # Se cuenta y se sigue. Un cliente que no puede aplicar es un cliente
            # que se queda atrás; el servidor no tiene por qué enterarse.
            self.stats.unusable += 1

    def _apply(self, packet) -> None:
        """Mete el paquete en el mundo local.

        **NO es «todo o nada», y decirlo era mentira.** El docstring de la
        primera versión lo prometía y la revisión adversarial lo midió: con el
        `write` del juego lanzando a mitad del primer paquete quedaron **60 filas
        creadas y 60 `NetId` adoptados** con `applied=0` y `last_applied_tick`
        todavía en `None`. Sesenta entidades comprometidas de un paquete que el
        cliente declara no aplicado, y el contador que el docstring vendía como
        delator marcando cero.

        Lo que hay hoy: si `_apply` lanza, `_on_datagram` lo cuenta en
        `unusable` y el mundo local puede quedar a medias. Es aceptable porque el
        paquete siguiente lo corrige —y una foto completa lo barre— pero **no es
        atomicidad y no se llama así**. Hacerlo atómico de verdad exige calcular
        altas, bajas y escrituras en local y tocar mundo y registro detrás de un
        único punto de fallo; está declarado como deuda de la fase.

        Las altas se crean **en bloque** y no una a una: `spawn` por entidad es
        una llamada de Python por entidad y por tick, que es el patrón cuyo techo
        la Constitución §4 fija en ~5.000. Un cliente ve 618 entidades y en un
        alta masiva —la foto completa al conectar— son 20.000.
        """
        # **Lo viejo se descarta, y la cabecera ya traía con qué.** La revisión
        # midió que un datagrama reordenado o duplicado —los dos legales en
        # UDP— hacía retroceder el mundo: el cliente volvía a x=10,0 con el
        # servidor en 20,0, y `unusable` marcaba cero. Peor: una **foto completa
        # vieja duplicada** soltaba los `NetId` de todo lo nacido después.
        if self.last_applied_tick is not None and int(packet.tick) <= self.last_applied_tick:
            self.stats.stale += 1
            return

        ids = packet.net_ids
        if packet.baseline:
            # Una foto completa dice el mundo entero: lo que el cliente tuviera
            # y no venga en ella, no existe. Borrarlo es parte de aplicarla, no
            # una limpieza — sin esto, reconectar deja los restos de la sesión
            # anterior mezclados con el mundo nuevo.
            #
            # **Se retira lo que sobra, NO se vacía el registro.** Vaciarlo y
            # volver a adoptar era mi primera versión y se cayó sola: `clear()`
            # no reinicia el contador —a propósito, para que el servidor no
            # reemita— así que los mismos `NetId` de la foto salían RETIRADOS y
            # readoptarlos lanzaba. La foto completa no mata a nadie que siga en
            # ella; solo dice quién ya no está.
            live = self.netids.live_net_ids()
            stale = live[~np.isin(live, ids)]
            if stale.size:
                entities = self.netids.net_ids_to_entities(stale)
                entities = entities[entities >= 0]
                if entities.size:
                    self._despawn(entities)
                    self.stats.despawned += int(entities.size)
                self.netids.release(stale)
            self.stats.baselines += 1

        if packet.removed is not None and packet.removed.size:
            bajas = [self.netids.entity_of(int(n)) for n in packet.removed.tolist()]
            vivas = np.array([e for e in bajas if e is not None], dtype=np.int64)
            if vivas.size:
                self._despawn(vivas)
                self.stats.despawned += int(vivas.size)
            self.netids.release(packet.removed)

        if ids.size:
            resolved = self.netids.net_ids_to_entities(ids)
            missing = resolved < 0
            nacidas = np.zeros(0, dtype=np.int64)
            adoptados = np.zeros(0, dtype=np.uint32)
            if missing.any():
                fresh = self._spawn(int(missing.sum()))
                fresh = np.asarray(fresh, dtype=np.int64).reshape(-1)
                for net, ent in zip(ids[missing].tolist(), fresh.tolist(), strict=True):
                    self.netids.adopt(int(net), int(ent))
                resolved[missing] = fresh
                nacidas, adoptados = fresh, ids[missing]
                self.stats.spawned += int(fresh.size)
            try:
                self._write(resolved, packet.columns)
            except Exception:
                # **Se deshace lo que este paquete creó.** `_write` es código del
                # juego y puede lanzar; antes, cuando lo hacía, quedaban las altas
                # hechas y los `NetId` adoptados con `applied = 0` y
                # `last_applied_tick` en `None`. Medido: **60 entidades y 60
                # `NetId` comprometidos** de un paquete que el cliente declara no
                # aplicado, y el contador que debía delatarlo marcando cero.
                #
                # **Lo que NO se deshace, y por eso esto no se llama atomicidad:**
                # las bajas ya aplicadas —no se puede resucitar una entidad que el
                # juego borró— y las columnas que `_write` alcanzara a escribir
                # sobre entidades **preexistentes**. Eso lo corrige la foto
                # completa siguiente, no este bloque.
                if nacidas.size:
                    self._despawn(nacidas)
                    self.netids.release(adoptados)
                    self.stats.spawned -= int(nacidas.size)
                    self.stats.rolled_back += int(nacidas.size)
                raise

        if packet.scratch and self._arena is not None:
            self._arena.apply(self.world, packet.scratch)

        self.last_applied_tick = int(packet.tick)
        self.stats.applied += 1
        self._pending_ack = True

    # -- salida ------------------------------------------------------------

    def ack(self, *, tick: int = 0) -> int:
        """Manda el acuse. Devuelve cuántos datagramas salieron.

        Lleva **el tick que se aplicó**, no el que se recibió. Ver la cabecera:
        acusar lo recibido hace que el servidor construya el delta siguiente
        sobre un estado que el cliente no tiene.

        También es donde el cliente **cuenta el silencio**: se llama una vez por
        tick y es el único punto del cliente que sabe que el tiempo pasa.
        """
        self._tick = int(tick)
        self._silence += 1
        # **Sin la sesión también se reintenta**, y este guardián llevaba la
        # condición `and self.connection.connection_id`, que lo hacía disparar
        # UNA sola vez: `_reconnect` pone el identificador a 0, así que el
        # cliente cuyo saludo de vuelta se perdiera no volvía a intentarlo nunca
        # — la misma regresión que venía a arreglar, un piso más abajo. Lo cazó
        # la campaña de mutantes al escribir el test que faltaba.
        if self._silence >= self.reconnect_after:
            return self._reconnect(tick)
        if self.last_applied_tick is None:
            # Todavía no hay nada que acusar. Si ya tenemos sesión, se repite la
            # confirmación: el saludo del servidor pudo perderse, y sin esto el
            # cliente se quedaría esperando un estado que no va a llegar.
            return self._confirm_route(tick) if self.connection.connection_id else 0
        payload = int(self.last_applied_tick).to_bytes(4, "little")
        sent = 0
        for datagram in self.connection.send(payload):
            self._link.send(self.address, self.server, datagram, tick=tick)
            sent += 1
        self._pending_ack = False
        return sent

    def _confirm_route(self, tick: int) -> int:
        """Devuelve un datagrama vacío con la sesión puesta.

        Es la prueba de retorno de ruta que el servidor exige antes de mandar
        estado. Un tercero que falsifique la dirección de la víctima recibe el
        saludo —26 B por 26 B— y nunca llega aquí, porque el `connection_id` va
        a la dirección de la víctima y no a la suya.
        """
        sent = 0
        for datagram in self.connection.send(b""):
            self._link.send(self.address, self.server, datagram, tick=tick)
            sent += 1
        return sent

    def _reconnect(self, tick: int) -> int:
        """Suelta la sesión y vuelve a saludar.

        **Esto faltaba, y era una regresión que el 58 introdujo contra su propio
        padre.** El cliente adopta el `connection_id` una sola vez —tiene que ser
        así: si adoptara lo último que llega, un tercero que salude desde su
        dirección le robaría la sesión— pero no lo soltaba **nunca**. Tras
        caducar la sesión por silencio, el cliente seguía repitiendo un id muerto
        y el servidor lo descartaba. Medido, pareado contra el commit padre y en
        las tres semillas por igual: 0 sesiones, 0 aplicados, **200 datagramas
        rancios** y ticks hasta volver a jugar = **NUNCA**. El padre volvía en 1.

        Se tira todo el estado de conexión, no solo el id: las secuencias, la
        ventana de acuse y el reensamblador son de la sesión vieja. Y
        `last_applied_tick` vuelve a `None` porque el servidor de después puede
        estar en un tick más bajo —uno reiniciado empieza en 0— y el descarte de
        lo viejo dejaría al cliente mudo para siempre por segunda vez.
        """
        if self.connection.connection_id:
            self.stats.reconnects += 1
        else:
            # No había sesión que soltar: esto es el saludo reintentado, y se
            # cuenta aparte para que `reconnects` siga significando «se perdió
            # una partida en curso».
            self.stats.handshake_retries += 1
        self.connection = Connection()
        self.last_applied_tick = None
        self._pending_ack = False
        self._silence = 0
        sent = 0
        for datagram in self.connection.send(b""):
            self._link.send(self.address, self.server, datagram, tick=tick)
            sent += 1
        return sent

    @property
    def owes_ack(self) -> bool:
        """Hay algo aplicado sin acusar. Un cliente que no acusa nunca fuerza
        al servidor a mandarle fotos completas para siempre."""
        return self._pending_ack


#: Bytes del acuse: el tick aplicado, `u32` little-endian.
ACK_SIZE = 4


def acked_tick_of(session) -> int | None:
    """Qué tick reconoció un cliente, leído de su último mensaje.

    Vive aquí y no en el servidor porque **el formato del acuse es del cliente**:
    el servidor guarda el mensaje sin interpretarlo, y quien lo escribe es quien
    lo lee. Ponerlo en dos sitios es cómo se acaban teniendo dos formatos que un
    día se separan.
    """
    message = getattr(session, "last_message", None)
    if not message or len(message) < ACK_SIZE:
        return None
    return int.from_bytes(message[:ACK_SIZE], "little")
