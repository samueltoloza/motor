"""Subsistema 58 de la Fase 15 — la sesión y la ficha. **N3, N4 y N5.**

El 51 dijo que quitaba al cliente la autoría de la base del delta. La revisión
adversarial midió que no: `ack` y `ack_bits` viajan en la **cabecera** y los
escribe el cliente igual que escribía el tick. El 51 cerró el camino por la
carga y dejó abierto el de la cabecera.

Y el testigo que el diseño v1 de esta fase proponía —un MAC con clave de sesión—
**tampoco lo cerraba, y no por criptografía sino por modelo de amenaza**: el
atacante de ese ataque *es* el cliente de la sesión, o sea el titular legítimo de
la clave. Firma su propia mentira. Medido por el panel: **30 de 30**
falsificaciones aceptadas, con el `acked_tick` del atacante **por delante** del
cliente honesto.

Lo único que cierra ese ataque es que el cliente **no pueda producir lo que no
recibió**. De ahí la ficha: el servidor manda una distinta con cada tick, y el
cliente la devuelve cuando **aplica** ese tick.

## El modelo de amenaza, escrito y no implícito

**Cerrados:**

- Un tercero que **no ve el tráfico** entra en la sesión de una víctima —
  con `connection_id` de 8 B no predecible.
- Un cliente reclama ticks que **no recibió** — con la ficha.
- Un tick a medias cuenta como recibido: `protocol.py` mete la secuencia en
  `_received` **antes** de reensamblar. Aplicar exige el mensaje entero.

**NO cerrados, y se dice:**

- Un atacante **on-path**, que ve la ficha y el `connection_id` en claro. Exige
  cifrar el canal, y eso sale de la fase.
- Una **inundación de saludos** que abre sesiones. Se acota con el plazo de
  silencio; un *cookie* de handshake sale de la fase.
"""

import numpy as np

from engine.net import Connection, DeltaEncoder, FieldSpec, Header, LocalLink, Server, WireSchema
from engine.net.protocol import HEADER

ESQUEMA = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])
ENTIDADES = 200


def _montar(seed: int = 3):
    link = LocalLink()
    rng = np.random.default_rng(seed)
    estado = {
        "ids": np.arange(1, ENTIDADES + 1, dtype=np.uint32),
        "cols": {
            "pos": rng.uniform(-50.0, 50.0, (ENTIDADES, 3)).astype(np.float32),
            "accion": rng.integers(0, 4, ENTIDADES, dtype=np.uint8),
        },
    }
    enc = DeltaEncoder(ESQUEMA)

    def state_for(session, tick):
        return enc.encode(estado["ids"], estado["cols"], tick=tick, acked_tick=session.acked_tick)

    srv = Server(object(), step=lambda _dt: None, link=link, state_for=state_for)
    return link, srv, estado


class _Cliente:
    """Un cliente honesto: repite su sesión y devuelve la ficha que aplicó."""

    def __init__(self, link, srv, address: str) -> None:
        self.connection = Connection()
        self.address = address
        self.server = srv.address
        self._link = link
        self.aplicados = 0
        link.bind(address, self._entra)

    def _entra(self, _origen, datagrama: bytes) -> None:
        cabecera, mensaje = self.connection.receive(datagrama)
        if cabecera.connection_id and not self.connection.connection_id:
            self.connection.connection_id = cabecera.connection_id
        if mensaje:
            self.aplicados += 1
            self.connection.outgoing_token = cabecera.token

    def saluda(self, tick: int = 0) -> None:
        for d in self.connection.send(b"hola"):
            self._link.send(self.address, self.server, d, tick=tick)

    def habla(self, tick: int) -> None:
        for d in self.connection.send(b"orden"):
            self._link.send(self.address, self.server, d, tick=tick)


class TestN4:
    """**N4 — un tercero que no ve el tráfico no entra en la sesión ajena.**"""

    def test_el_tercero_no_deja_muda_a_la_victima(self, capsys) -> None:
        """El ataque de la revisión: un datagrama de secuencia muy alta desde la
        dirección de la víctima le tira **0 de 198** órdenes durante 27,31 min.

        Con `connection_id` el tercero no sabe a qué sesión escribir, así que
        abre la suya y no toca la de nadie.
        """
        link, srv, _estado = _montar()
        victima = _Cliente(link, srv, "victima")
        victima.saluda()
        link.pump(0)
        srv.step_once()
        link.pump(0)
        sesion = srv.session_by_id(victima.connection.connection_id)
        assert sesion is not None, "la víctima no tiene sesión: el escenario no vale"

        # El tercero conoce la dirección y **no** el `connection_id`.
        hostil = Connection()
        hostil.local_sequence = (victima.connection.local_sequence + 30_000) & 0xFFFF
        for d in hostil.send(b"soy tu"):
            srv._on_datagram("victima", d)

        aceptadas = 0
        for tick in range(1, 21):
            victima.habla(tick)
            link.pump(tick)
            srv.step_once()
            link.pump(tick)
            if sesion.last_seen == srv.tick - 1:
                aceptadas += 1
        with capsys.disabled():
            print(
                f"\n58/N4 - un tercero manda desde la direccion de la victima\n"
                f"  sesiones vivas: {len(srv.sessions)} (la victima y la del tercero)\n"
                f"  ordenes legitimas aceptadas tras el ataque: {aceptadas} de 20\n"
                f"  la sesion de la victima sigue siendo la suya: "
                f"{srv.session_by_id(victima.connection.connection_id) is sesion}"
            )
        assert aceptadas == 20, (
            f"{aceptadas} de 20: el tercero dejo muda a la victima, que es el "
            f"ataque que N4 tiene que cerrar"
        )
        assert srv.session_by_id(victima.connection.connection_id) is sesion

    def test_una_sesion_inventada_se_descarta(self) -> None:
        """Y no abre una nueva: un `connection_id` que no existe es basura, no
        un saludo. Si abriera sesión, el atacante tendría un generador gratis."""
        link, srv, _estado = _montar()
        antes = len(srv.sessions)
        hostil = Connection()
        hostil.connection_id = 0xDEADBEEFCAFEBABE
        for d in hostil.send(b"hola"):
            srv._on_datagram("hostil", d)
        assert len(srv.sessions) == antes
        assert srv.stale_datagrams >= 1
        del link


class TestN3:
    """**N3 — la ficha no se puede fabricar.**"""

    def test_un_cliente_que_no_recibio_el_tick_no_lo_confirma(self, capsys) -> None:
        """**El sabotaje**: el cliente del 51, que reclama por cabecera.

        Se le da todo lo que un atacante tendría —su sesión, y `ack`/`ack_bits`
        puestos a mano— y **no recibe ni un tick**. Con el 51 eso bastaba:
        medido, 300 de 300 aceptadas y `acked_tick` en 65.535 con cero ticks
        recibidos.
        """
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        cli.saluda()
        link.pump(0)
        sesion = srv.session_by_id(cli.connection.connection_id)

        # El servidor manda unos cuantos ticks que el cliente NUNCA recibe.
        link.bind("cli", lambda _s, _d: None)
        for tick in range(1, 8):
            srv.step_once()
            link.pump(tick)

        # Y ahora el cliente miente por cabecera: acusa secuencias que no vio.
        mentiroso = Connection()
        mentiroso.connection_id = cli.connection.connection_id
        mentiroso.started = True
        mentiroso.remote_sequence = 60_000
        for d in mentiroso.send(b"lo tengo todo"):
            srv._on_datagram("cli", d)

        with capsys.disabled():
            print(
                f"\n58/N3 - cliente que reclama por cabecera sin recibir nada\n"
                f"  ticks que le mando el servidor: 7\n"
                f"  ticks que recibio: 0\n"
                f"  acked_tick que consigue: {sesion.acked_tick}"
            )
        assert sesion.acked_tick is None, (
            f"consiguio confirmar el tick {sesion.acked_tick} sin recibir ninguno: "
            f"la ficha no esta cerrando el ataque"
        )
        del link

    def test_el_cliente_honesto_si_confirma(self) -> None:
        """El control sin el que N3 lo pasaría un servidor que no confirma nunca."""
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        cli.saluda()
        link.pump(0)
        for tick in range(1, 5):
            srv.step_once()
            link.pump(tick)
            cli.habla(tick)
            link.pump(tick)
        sesion = srv.session_by_id(cli.connection.connection_id)
        assert cli.aplicados > 0, "el cliente no recibio nada: el control no vale"
        assert sesion.acked_tick is not None, "el cliente honesto no consigue confirmar"

    def test_un_tick_a_medias_no_cuenta_como_recibido(self, capsys) -> None:
        """La mitad que `protocol.py` no puede resolver: una secuencia entra en
        `_received` **antes** de reensamblar, así que un tick al que le falta un
        fragmento contaba como recibido. La ficha solo se devuelve al **aplicar**,
        y aplicar exige el mensaje entero."""
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        cli.saluda()
        link.pump(0)

        entero = cli._entra
        tirar = {"n": 1}

        def con_perdida(origen, datagrama):
            cabecera, _ = Header.unpack(datagrama)
            if cabecera.fragmented and tirar["n"]:
                tirar["n"] -= 1
                return
            entero(origen, datagrama)

        link.bind("cli", con_perdida)
        srv.step_once()
        link.pump(1)
        cli.habla(1)
        link.pump(1)
        sesion = srv.session_by_id(cli.connection.connection_id)
        with capsys.disabled():
            print(
                f"\n58/N3 - tick con un fragmento perdido\n"
                f"  datagramas del tick: {sesion.packets_sent}\n"
                f"  aplicados por el cliente: {cli.aplicados}\n"
                f"  acked_tick: {sesion.acked_tick}"
            )
        assert sesion.packets_sent > 1, "el estado no se fragmento: el escenario no vale"
        assert sesion.acked_tick is None, "un tick a medias se dio por recibido"


class TestN5:
    """**N5 — el precio de la seguridad, publicado.** No es una puerta."""

    def test_lo_que_cuesta_en_bytes(self, capsys) -> None:
        """Contra la **holgura** de C10, no contra el presupuesto entero."""
        anterior = 14  # `<IHHIBB` antes del 58
        coste = HEADER.size - anterior
        datagramas_por_tick = 332  # §3, la carga real a F = 10 y 50 clientes
        por_segundo = coste * datagramas_por_tick * 20
        holgura_mb = 10.0 - 8.84  # C10: umbral menos lo que ya se gasta
        with capsys.disabled():
            print(
                f"\n58/N5 - el precio de la sesion y la ficha\n"
                f"  cabecera: {anterior} B -> {HEADER.size} B  (+{coste})\n"
                f"  a {datagramas_por_tick} datagramas/tick y 20 Hz: "
                f"{por_segundo / 1024:.1f} KB/s\n"
                f"  holgura de C10: {holgura_mb:.2f} MB/s  ->  se lleva el "
                f"{por_segundo / (holgura_mb * 1024 * 1024):.2%}\n"
                f"  carga util por datagrama: 1.186 B -> {1200 - HEADER.size} B"
            )
        assert coste == 12, "el coste cambio: hay que republicar el numero"
        assert por_segundo < holgura_mb * 1024 * 1024, "no cabe en la holgura de C10"
