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
recibió**. De ahí la ficha: el servidor emite una **por fragmento** y el cliente
devuelve el XOR de las del mensaje que aplicó.

## Lo que la revisión adversarial cambió de este fichero

Tres cosas, y las tres eran criterios que no arbitraban:

1. **La ficha era por tick**, y viajaba en la cabecera de los diez fragmentos.
   Un cliente que tirara todo `index != 0` la conseguía igual: `acked_tick = 29
   de 30` con **cero mensajes reensamblados**, y a 5.000 entidades le costaba el
   **1,4 %** del tráfico. Ahora es por fragmento y la prueba es el XOR.
2. **`_absorb_acks` seguía escribiendo `acked_tick`.** Con dos autoridades sobre
   el campo ganaba la débil —la que el cliente escribe— y ACU-1 de la Fase 14
   seguía vivo: `acked_tick = 9` con cero ticks aplicados. Hoy la prueba es la
   única autoridad y lo que el cliente dice va a `delivered_tick`.
3. **El testigo de N4 era `last_seen`**, que se escribe antes de validar nada:
   20 de 20 tanto con el código bueno como con el de antes del 58.

## El modelo de amenaza, escrito y no implícito

**Cerrados:**

- Un tercero que **no ve el tráfico** entra en la sesión de una víctima —
  con `connection_id` de 8 B no predecible.
- Un cliente reclama ticks que **no recibió**, entero o a medias — con la prueba
  por XOR, que exige todos los fragmentos.
- **Amplificación y reflexión.** No se manda estado a quien no ha probado
  retorno de ruta: 13.485,6× medido sobre socket real → ≤1×.
- **El generador de sesiones**: `connection_id = 0` reutiliza la sesión sin
  confirmar de esa dirección, y un fragmento con `index != 0` no abre nada.

**NO cerrados, y se dice:**

- Un atacante **on-path**, que ve la prueba y el `connection_id` en claro. Exige
  cifrar el canal, y eso sale de la fase.
- Una inundación de saludos **desde muchas direcciones distintas** sigue
  gastando memoria hasta `max_sessions`. Lo que cierra eso del todo es una
  cookie sin estado —`HMAC(secreto, source, época)`— y sale de la fase.
"""

import numpy as np

from engine.net import (
    Client,
    Connection,
    DeltaEncoder,
    FieldSpec,
    Header,
    LocalLink,
    Server,
    WireSchema,
)
from engine.net.protocol import HEADER

ESQUEMA = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])
ENTIDADES = 200

#: Lo que este banco compara (N1). Ver `benchmarks/m56_diff.py`. Ninguna de sus
#: puertas es de tiempo: son cuentas y fracciones, que es lo que un criterio de
#: seguridad tiene que ser para no medir la maquina.
PUERTAS = {
    "N3/prueba": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "N4/sesion": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "N5/cabecera": {
        "magnitud": "bytes",
        "denominador": "el trafico total en el cable",
        "umbral": 0.10,
    },
    "N6/fichas": {"magnitud": "cuenta", "denominador": None, "umbral": 41},
}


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
    """Un cliente honesto: repite su sesión y devuelve la prueba que aplicó.

    **Nada de atajos de arnés aquí.** El `conftest` tiene un ayudante que le pasa
    el `connection_id` al extremo por debajo de la mesa; en este fichero no se
    usa, porque lo que se mide es justo que el identificador solo llegue por el
    cable y solo a la dirección que lo pidió.
    """

    def __init__(self, link, srv, address: str) -> None:
        self.connection = Connection()
        self.address = address
        self.server = srv.address
        self._link = link
        self.aplicados = 0
        self.tick = 0
        link.bind(address, self._entra)

    def _entra(self, _origen, datagrama: bytes) -> None:
        cabecera, mensaje = self.connection.receive(datagrama)
        if cabecera.connection_id and not self.connection.connection_id:
            self.connection.connection_id = cabecera.connection_id
            # **Y contesta**: hasta que algo vuelva con esta sesión, el servidor
            # no le manda estado. Es lo que un tercero con dirección falsificada
            # no puede hacer.
            self._manda(b"", self.tick)
        if mensaje:
            self.aplicados += 1
            self.connection.outgoing_token = self.connection.incoming_proof

    def _manda(self, carga: bytes, tick: int) -> None:
        for d in self.connection.send(carga):
            self._link.send(self.address, self.server, d, tick=tick)

    def entra(self, link, srv, tick: int = 0):
        """El handshake entero, por el cable. Devuelve la sesión del servidor."""
        self.tick = tick
        self._manda(b"hola", tick)
        link.pump(tick)  # el servidor abre y contesta
        link.pump(tick)  # llega el saludo y este cliente contesta
        link.pump(tick)  # el servidor da la ruta por probada
        return srv.session_by_id(self.connection.connection_id)

    def saluda(self, tick: int = 0) -> None:
        self.tick = tick
        self._manda(b"hola", tick)

    def habla(self, tick: int) -> None:
        self.tick = tick
        self._manda(b"orden", tick)


def _victima_bajo_ataque(link, srv, victima, sesion, *, ticks: int = 20):
    """Corre `ticks` órdenes legítimas y devuelve los tres testigos.

    Existe porque N4 se mide **contra el código de antes del 58** —sesión por
    dirección— y las dos ramas tienen que correr el mismo escenario. Un criterio
    que solo se ejecuta sobre el código bueno no separa nada.
    """
    aceptadas_por_last_seen = 0
    aceptadas_por_secuencia = 0
    rancios = srv.stale_datagrams
    ultima = sesion.last_sequence
    for tick in range(1, ticks + 1):
        victima.habla(tick)
        link.pump(tick)
        srv.step_once()
        link.pump(tick)
        if sesion.last_seen == srv.tick - 1:
            aceptadas_por_last_seen += 1
        if sesion.last_sequence != ultima:
            aceptadas_por_secuencia += 1
            ultima = sesion.last_sequence
    return aceptadas_por_last_seen, aceptadas_por_secuencia, srv.stale_datagrams - rancios


class TestN4:
    """**N4 — un tercero que no ve el tráfico no entra en la sesión ajena.**

    ## El testigo cambió, y por qué

    La primera versión medía «orden aceptada» con `last_seen == tick - 1`, y la
    revisión adversarial midió que **ese testigo tiene poder discriminante cero**:
    `_on_datagram` escribe `last_seen` antes del `try` y antes de validar nada,
    así que con la sesión indexada **por dirección** —el código exacto de antes
    del 58, el que la Fase 14 midió en 0 de 198 órdenes aceptadas— el test
    seguía diciendo 20 de 20 y pasaba en verde.

    Separación medida de los tres testigos sobre el mismo escenario:

    | testigo | con `connection_id` | por dirección | ¿separa? |
    |---|---|---|---|
    | `last_seen` | 20 | 20 | **no** |
    | `last_sequence` | 20 | 0 | sí |
    | `stale_datagrams` | +0 | +20 | sí |

    Se publican los tres y **arbitran los dos que separan**. El primero se deja a
    la vista precisamente para que se vea que no vale.
    """

    def test_el_tercero_no_deja_muda_a_la_victima(self, capsys) -> None:
        """El ataque de la revisión: un datagrama de secuencia muy alta desde la
        dirección de la víctima le tira **0 de 198** órdenes durante 27,31 min.

        Con `connection_id` el tercero no sabe a qué sesión escribir, así que
        abre la suya y no toca la de nadie.
        """
        link, srv, _estado = _montar()
        victima = _Cliente(link, srv, "victima")
        sesion = victima.entra(link, srv)
        assert sesion is not None, "la víctima no tiene sesión: el escenario no vale"

        # El tercero conoce la dirección y **no** el `connection_id`.
        hostil = Connection()
        hostil.local_sequence = (victima.connection.local_sequence + 30_000) & 0xFFFF
        for d in hostil.send(b"soy tu"):
            srv._on_datagram("victima", d)

        por_last_seen, por_secuencia, rancios = _victima_bajo_ataque(link, srv, victima, sesion)
        with capsys.disabled():
            print(
                f"\n58/N4 - un tercero manda desde la direccion de la victima\n"
                f"  sesiones vivas: {len(srv.sessions)} (la victima y la del tercero)\n"
                f"  ordenes legitimas aceptadas (last_sequence): {por_secuencia} de 20\n"
                f"  datagramas rancios en la sesion de la victima: {rancios}\n"
                f"  testigo que NO separa (last_seen): {por_last_seen} de 20\n"
                f"  la sesion de la victima sigue siendo la suya: "
                f"{srv.session_by_id(victima.connection.connection_id) is sesion}"
            )
        assert por_secuencia == 20, (
            f"{por_secuencia} de 20: el tercero dejo muda a la victima, que es el "
            f"ataque que N4 tiene que cerrar"
        )
        assert rancios == 0, f"{rancios} ordenes legitimas descartadas por rancias"
        assert srv.session_by_id(victima.connection.connection_id) is sesion

    def test_el_testigo_separa_del_codigo_de_antes_del_58(self, capsys) -> None:
        """**El sabotaje de N4, y es el código de la Fase 14, no un muñeco.**

        Se restituye el índice por dirección —`_on_datagram` buscando en
        `_sessions[source]` en vez de en `_by_id[connection_id]`— y se corre el
        mismo escenario. Si el testigo no distingue las dos ramas, N4 no está
        midiendo nada.
        """
        link, srv, _estado = _montar()
        victima = _Cliente(link, srv, "victima")
        sesion = victima.entra(link, srv)

        # El código de antes del 58: la sesión se busca por la dirección de
        # origen, que no autentica nadie.
        def por_direccion(source, datagrama):
            s = srv._sessions.get(source)
            if s is None:
                s = srv._open_session(source)
                if s is None:
                    return
            s.address = source
            s.last_seen = srv.tick
            try:
                cabecera, mensaje = s.connection.receive(datagrama)
                if mensaje:
                    from engine.net.protocol import sequence_newer

                    if s.last_sequence is None or sequence_newer(
                        cabecera.sequence, s.last_sequence
                    ):
                        s.last_message, s.last_sequence = mensaje, cabecera.sequence
                    else:
                        srv.stale_datagrams += 1
                srv._absorb_acks(s, cabecera)
                srv._absorb_token(s, cabecera)
            except Exception:
                return

        link.bind(srv.address, por_direccion)
        hostil = Connection()
        hostil.local_sequence = (victima.connection.local_sequence + 30_000) & 0xFFFF
        for d in hostil.send(b"soy tu"):
            por_direccion("victima", d)

        roto_seen, roto_seq, roto_rancios = _victima_bajo_ataque(link, srv, victima, sesion)
        with capsys.disabled():
            print(
                f"\n58/N4 - el sabotaje: sesion indexada por direccion\n"
                f"  last_sequence:   {roto_seq} de 20   (con connection_id: 20)\n"
                f"  stale_datagrams: +{roto_rancios}    (con connection_id: +0)\n"
                f"  last_seen:       {roto_seen} de 20   <- el testigo que la "
                f"primera version usaba, y que NO separa"
            )
        assert roto_seq == 0 and roto_rancios >= 20, (
            f"el sabotaje aceptó {roto_seq} de 20 órdenes y descartó {roto_rancios}: "
            f"si el código roto se comporta como el bueno, N4 no arbitra"
        )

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

    def test_el_saludo_con_sesion_cero_no_es_un_generador(self, capsys) -> None:
        """**El caso que faltaba, y era el generador gratis de verdad.**

        `connection_id = 0` es lo que lleva todo saludo, así que el camino que
        `test_una_sesion_inventada_se_descarta` cierra no es el que un atacante
        usaría. La revisión adversarial lo midió sobre socket real: 1.000
        datagramas idénticos de una misma dirección abrían **1.000 sesiones**, y
        un saludo de 26 B con dirección falsificada sacaba 350.626 B en 301
        datagramas — **13.485,6× de amplificación** contra la víctima.

        Dos cosas lo cierran y las dos se comprueban aquí: la dirección que ya
        tiene una sesión sin confirmar **reutiliza la suya**, y a una sesión sin
        confirmar **no se le manda estado**.
        """
        link, srv, _estado = _montar()
        # La dirección falsificada es de una víctima que existe y no ha pedido
        # nada: lo que llegue ahí es exactamente la amplificación.
        reflejado = []
        link.bind("falsificada", lambda _s, d: reflejado.append(d))
        hostil = Connection()
        entrada = 0
        for _ in range(200):
            for d in hostil.send(b"hola"):
                entrada += len(d)
                srv._on_datagram("falsificada", d)
        abiertas = len(srv.sessions)
        srv.step_once()
        link.pump(srv.tick)
        salida = sum(len(d) for d in reflejado)
        with capsys.disabled():
            print(
                f"\n58/N4 - 200 saludos con connection_id = 0 desde una direccion\n"
                f"  sesiones abiertas: {abiertas} (antes del arreglo: 200)\n"
                f"  sesiones sin confirmar en el tick: {srv.last_report.unconfirmed}\n"
                f"  bytes de entrada {entrada} -> reflejados {salida} "
                f"({salida / entrada:.3f}x; antes del arreglo: 13.485,6x)"
            )
        assert abiertas == 1, (
            f"{abiertas} sesiones de una sola dirección: sigue siendo un generador"
        )
        assert salida <= entrada, (
            f"{salida} B de salida por {entrada} de entrada: el servidor amplifica"
        )
        assert sum(s.bytes_sent for s in srv.sessions) == 0, (
            f"{salida} B mandados a una sesión que no ha probado retorno de ruta: "
            f"eso es el amplificador"
        )
        assert srv.last_report.unconfirmed == 1


class TestN3:
    """**N3 — la prueba de recepción no se puede fabricar.**

    ## Qué falla si se quita el mecanismo, y por qué la primera versión no medía

    La revisión adversarial midió que **N3 aprobaba el código sin la ficha**:
    poniendo `outgoing_token = 0` —la ficha desaparece del cable— la batería de
    red entera salía en `rc=0`, cero fallos, y los tres tests de esta clase
    imprimían exactamente lo mismo. La razón era doble:

    1. El sabotaje elegía `remote_sequence = 60_000`, un valor que ningún
       atacante usaría. Con los plausibles funcionaban **37 de 40**, y con el
       60.000 ninguno: el escenario estaba elegido en el régimen en que el
       ataque falla solo.
    2. `_absorb_acks` seguía escribiendo `acked_tick`, así que había **dos
       autoridades** sobre el campo y ganaba la débil — la que el cliente
       escribe. Ahí seguía vivo ACU-1 de la Fase 14, dos fases después.

    Hoy el sabotaje **es el código de hoy sin ficha**, y quien lo caza es el
    control: sin prueba de recepción el cliente honesto no confirma nada, y
    `test_el_cliente_honesto_si_confirma` se pone rojo.
    """

    def test_un_cliente_que_no_recibio_el_tick_no_lo_confirma(self, capsys) -> None:
        """**El sabotaje**: el cliente del 51, que reclama por cabecera.

        Se le da todo lo que un atacante tendría —su sesión, y `ack`/`ack_bits`
        puestos a mano— y **no recibe ni un tick**. Con el 51 eso bastaba:
        medido, 300 de 300 aceptadas y `acked_tick` en 65.535 con cero ticks
        recibidos.

        Se barren las 40 secuencias plausibles y no una elegida: con el 60.000
        de la primera versión el ataque fallaba solo, y publicar ese caso era
        elegir el régimen en el que la conclusión sale bien.
        """
        conseguidos = []
        for reclamada in range(40):
            link, srv, _estado = _montar()
            cli = _Cliente(link, srv, "cli")
            sesion = cli.entra(link, srv)

            # El servidor manda unos cuantos ticks que el cliente NUNCA recibe.
            link.bind("cli", lambda _s, _d: None)
            for tick in range(1, 8):
                srv.step_once()
                link.pump(tick)

            # Y ahora el cliente miente por cabecera: acusa secuencias que no vio,
            # con la ventana llena, que es lo que hace falta para que cuele.
            mentiroso = Connection()
            mentiroso.connection_id = cli.connection.connection_id
            mentiroso.started = True
            mentiroso.remote_sequence = reclamada
            mentiroso._received = {(reclamada - i) & 0xFFFF for i in range(33)}
            for d in mentiroso.send(b"lo tengo todo"):
                srv._on_datagram("cli", d)
            if sesion.acked_tick is not None:
                conseguidos.append((reclamada, sesion.acked_tick))
            # Y el testigo del camino viejo, que sigue existiendo y ya no manda.
            dichos = sesion.delivered_tick

        with capsys.disabled():
            print(
                f"\n58/N3 - cliente que reclama por cabecera sin recibir nada\n"
                f"  secuencias probadas: 40 (antes se publicaba solo la 60.000)\n"
                f"  ticks que le mando el servidor: 7 · que recibio: 0\n"
                f"  veces que consigue acked_tick: {len(conseguidos)} de 40\n"
                f"  lo que el camino viejo le habria dado (delivered_tick): {dichos}"
            )
        assert not conseguidos, (
            f"consiguio confirmar en {len(conseguidos)} de 40 secuencias "
            f"({conseguidos[:3]}) sin recibir ninguna: la prueba no cierra el ataque"
        )

    def test_el_cliente_honesto_si_confirma(self) -> None:
        """**El control, y es quien caza el mutante.** Sin él N3 lo pasaría un
        servidor que no confirma nunca — y lo pasaba: con `outgoing_token = 0` la
        batería entera seguía en verde."""
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        sesion = cli.entra(link, srv)
        for tick in range(1, 5):
            srv.step_once()
            link.pump(tick)
            cli.habla(tick)
            link.pump(tick)
        assert cli.aplicados > 0, "el cliente no recibio nada: el control no vale"
        assert sesion.acked_tick is not None, "el cliente honesto no consigue confirmar"

    def test_un_cliente_que_tira_los_fragmentos_no_confirma(self, capsys) -> None:
        """**La otra mitad, y era la grande.**

        Con una ficha por TICK en la cabecera de los diez fragmentos, un cliente
        adversario que tire todo `index != 0` la consigue igual: medido,
        `acked_tick = 29 de 30` con **cero mensajes reensamblados**, y el coste
        para el atacante cae con la población — 34,1 % del tráfico a 200
        entidades, 6,9 % a mil, **1,4 % a cinco mil**.

        Con una ficha por FRAGMENTO y la prueba por XOR hace falta el mensaje
        entero: falta un trozo, falta un sumando.
        """
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        sesion = cli.entra(link, srv)

        entero = cli._entra
        vistos = {"total": 0, "aceptados": 0}

        def solo_el_primero(origen, datagrama):
            cabecera, _ = Header.unpack(datagrama)
            vistos["total"] += 1
            if cabecera.fragmented and cabecera.fragment_index != 0:
                return
            vistos["aceptados"] += 1
            entero(origen, datagrama)

        link.bind("cli", solo_el_primero)
        for tick in range(1, 31):
            srv.step_once()
            link.pump(tick)
            cli.habla(tick)
            link.pump(tick)

        with capsys.disabled():
            print(
                f"\n58/N3 - cliente adversario que tira todo fragmento index != 0\n"
                f"  datagramas que le llegan: {vistos['total']} · que acepta: "
                f"{vistos['aceptados']} ({vistos['aceptados'] / max(vistos['total'], 1):.1%})\n"
                f"  mensajes reensamblados: {cli.aplicados}\n"
                f"  acked_tick que consigue: {sesion.acked_tick} (con ficha por tick: 29 de 30)"
            )
        assert sesion.packets_sent > 30, "el estado no se fragmento: el escenario no vale"
        assert cli.aplicados == 0, "el escenario no vale: el cliente reensambló algo"
        assert sesion.acked_tick is None, (
            f"consiguio el tick {sesion.acked_tick} sin reensamblar ni un mensaje: "
            f"la prueba se puede fabricar con un fragmento"
        )

    def test_un_tick_a_medias_no_cuenta_como_recibido(self, capsys) -> None:
        """La mitad que `protocol.py` no puede resolver: una secuencia entra en
        `_received` **antes** de reensamblar, así que un tick al que le falta un
        fragmento contaba como recibido. La prueba solo se devuelve al **aplicar**,
        y aplicar exige el mensaje entero."""
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        cli.entra(link, srv)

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


class TestN6:
    """**N6 — lo que la revisión adversarial encontró y esta fase no medía.**

    Tres arreglos que estaban en el código sin nadie que los ejercitara. La
    campaña de mutantes los dejó **sobreviviendo**, que es la misma forma que
    NET-2 en la Fase 13: mecanismo puesto, banco ciego.
    """

    def test_las_pruebas_no_crecen_con_un_cliente_HONESTO(self, capsys) -> None:
        """**La fuga cuyo disparador es la conducta correcta.**

        `_forget_old` salía por un `return` temprano que mira `missing_of_tick`,
        y un cliente honesto lo vacía en cuanto acusa: cuanto mejor iba la
        conexión, más fugaba. Medido antes del arreglo: crecimiento exactamente
        lineal —100/300/600/1.000 entradas a los ticks 100/300/600/1.000, 960 de
        1.000 podables sin podar— y **344 MiB por hora con 50 clientes**. Con
        pérdida 0,05 se quedaba en 42, o sea que el régimen malo era el bueno.
        """
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        sesion = cli.entra(link, srv)
        # **El cliente recibe todo y habla cada cinco ticks**, que es lo normal:
        # un cliente manda órdenes cuando el jugador hace algo, no una vez por
        # tick. Cada mensaje suyo devuelve UNA prueba, así que las otras cuatro
        # solo las quita la poda. Con un cliente que acusara literalmente cada
        # tick el mapa se vacía solo y el banco no vería la fuga — es el mismo
        # error de régimen que la revisión reprocha en otros sitios.
        muestras = {}
        for tick in range(1, 401):
            srv.step_once()
            link.pump(tick)
            if tick % 5 == 0:
                cli.habla(tick)
            link.pump(tick)
            if tick in (100, 200, 400):
                muestras[tick] = len(sesion.tick_of_token)
        with capsys.disabled():
            print(
                f"\n58/N6 - fichas vivas con un cliente que recibe TODO y habla cada 5\n"
                f"  tick 100: {muestras[100]} · 200: {muestras[200]} · "
                f"400: {muestras[400]}   (horizonte {srv.ack_horizon})\n"
                f"  antes del arreglo crecian lineales: 100 / 300 / 1.000\n"
                f"  huecos en missing_of_tick: {len(sesion.missing_of_tick)} "
                f"<- el `return` temprano miraba esto, y por eso no podaba nunca"
            )
        assert muestras[400] <= srv.ack_horizon + 1, (
            f"{muestras[400]} fichas vivas con un horizonte de {srv.ack_horizon}: "
            f"la poda vuelve a estar detras del return temprano"
        )
        assert muestras[400] <= muestras[200] + 1, (
            f"las fichas crecen con la partida ({muestras[200]} -> {muestras[400]}): "
            f"eso no es estado, es registro de sesion"
        )

    def test_una_prueba_repetida_no_confirma_un_tick_que_no_se_aplico(self, capsys) -> None:
        """**La colisión, que es un corruptor sin atacante.**

        `tick_of_token[p] = tick` pisaba sin comprobar. Dos ticks con la misma
        prueba y un acuse retrasado legítimo confirma el que no se aplicó — el
        fallo que la prueba existe para impedir. Medido forzándolo: un cliente
        que aplicó hasta el tick 6 se llevaba `acked_tick = 39`, **33 ticks de
        adelanto**.
        """
        link, srv, _estado = _montar()
        cli = _Cliente(link, srv, "cli")
        sesion = cli.entra(link, srv)
        srv.step_once()
        link.pump(1)
        prueba = cli.connection.incoming_proof
        aplicado = srv.tick - 1

        # El servidor emite la MISMA prueba diez ticks despues.
        for tick in range(2, 12):
            srv.step_once()
            link.pump(tick)
        srv._record_proof(sesion, prueba)
        sesion.acked_tick = None
        cabecera = Header(sequence=0, ack=0, ack_bits=0, token=prueba)
        srv._absorb_token(sesion, cabecera)

        with capsys.disabled():
            print(
                f"\n58/N6 - la misma prueba emitida dos veces\n"
                f"  tick que el cliente aplico de verdad: {aplicado}\n"
                f"  tick que el servidor le concede:      {sesion.acked_tick}\n"
                f"  colisiones contadas: {sesion.token_collisions}\n"
                f"  antes del arreglo: adelanto de 33 ticks"
            )
        assert sesion.acked_tick is None, (
            f"la prueba repetida confirmo el tick {sesion.acked_tick}: la colision "
            f"vuelve a pisar y basta un acuse retrasado para corromper la base"
        )
        assert sesion.token_collisions >= 1, "la colision no se cuenta, asi que no se ve"

    def test_el_cliente_vuelve_a_jugar_tras_un_corte(self, capsys) -> None:
        """**La regresión que el 58 introdujo contra su propio padre.**

        El cliente adopta el `connection_id` una vez —tiene que ser así, si no un
        tercero le roba la sesión— y no lo soltaba **nunca**. Medido pareado
        contra `9a07f68`, idéntico en tres semillas: HEAD daba 0 sesiones, 0
        aplicados, **200 datagramas rancios** y ticks hasta volver = **NUNCA**; el
        padre volvía en **1**.
        """
        link = LocalLink()
        mundo = {"filas": {}}

        def spawn(n):
            base = len(mundo["filas"])
            ents = np.arange(base, base + n, dtype=np.int64)
            for e in ents.tolist():
                mundo["filas"][e] = {}
            return ents

        rng = np.random.default_rng(5)
        estado = {
            "ids": np.arange(1, 51, dtype=np.uint32),
            "cols": {
                "pos": rng.uniform(-10.0, 10.0, (50, 3)).astype(np.float32),
                "accion": rng.integers(0, 4, 50, dtype=np.uint8),
            },
        }
        enc = DeltaEncoder(ESQUEMA)
        srv = Server(
            object(),
            step=lambda _dt: None,
            link=link,
            state_for=lambda s, t: enc.encode(
                estado["ids"], estado["cols"], tick=t, acked_tick=s.acked_tick
            ),
            timeout_ticks=20,
        )
        cli = Client(
            object(),
            link=link,
            schema=ESQUEMA,
            spawn=spawn,
            despawn=lambda e: None,
            write=lambda e, c: None,
            address="cli",
            server=srv.address,
            reconnect_after=12,
        )
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)

        def corre(desde, hasta, *, cortado):
            link.loss = 1.0 if cortado else 0.0
            for tick in range(desde, hasta):
                srv.step_once()
                link.pump(tick)
                cli.ack(tick=tick)
                link.pump(tick)

        corre(0, 10, cortado=False)
        antes = cli.stats.applied
        assert antes > 0, "el cliente no llego a jugar: el escenario no vale"
        corre(10, 45, cortado=True)  # el corte pasa del plazo del servidor
        durante = cli.stats.applied
        corte_termino = srv.tick
        corre(45, 75, cortado=False)
        volvio = cli.stats.applied - durante
        ticks_hasta_volver = None
        if volvio:
            # se busca el primer tick con estado aplicado tras reabrir el cable
            ticks_hasta_volver = srv.tick - corte_termino - (75 - 45) + volvio

        with capsys.disabled():
            print(
                f"\n58/N6 - corte de 35 ticks con un plazo de servidor de 20\n"
                f"  aplicados antes del corte: {antes}\n"
                f"  aplicados durante:         {durante - antes}\n"
                f"  aplicados despues:         {volvio}   (antes del arreglo: 0, NUNCA)\n"
                f"  reconexiones del cliente:  {cli.stats.reconnects}\n"
                f"  datagramas rancios del servidor: {srv.stale_datagrams}\n"
                f"  sesiones vivas: {len(srv.sessions)}"
            )
        assert cli.stats.reconnects >= 1, "el cliente no solto la sesion muerta"
        assert volvio > 0, (
            "el cliente no volvio a aplicar nada tras el corte: es la regresion que "
            "el 58 introdujo contra su propio padre"
        )
        del ticks_hasta_volver


class TestN5:
    """**N5 — el precio de la seguridad, publicado.**

    ## El denominador tenía tres valores, y ya no

    La primera versión cableaba `10.0 - 8.84` y publicaba «el 6,55 % de la
    holgura». La revisión adversarial midió que había **tres holguras en
    circulación** —2,74 MB/s en el diseño, 1,16 en este test, 0,95 contando la
    cabecera que C10 no veía— con un factor **2,36×** entre las dos primeras: el
    porcentaje era 6,55 % o 2,78 % según a quién se preguntara. Y ninguno valía,
    porque los tres se calculaban suponiendo que el coste del propio 58 no
    existía.

    Hoy el cable se mide con `wire_bytes` en un solo sitio —el banco de C10— y
    aquí se mide **lo mismo, sobre un servidor de verdad**: qué fracción del
    tráfico son cabeceras, y qué cuesta el crecimiento del 58. Sin
    extrapolaciones y sin un denominador escrito a mano.

    N5 pedía además el **coste de CPU del primitivo**, y esa mitad no se entrega:
    no hay primitivo criptográfico —la prueba es `secrets.token_bytes`— y el
    cociente `step_once` con ficha / sin ficha salió **1,0522 [0,8710..1,2873]**,
    banda que cruza 1,0, o sea **SIN VEREDICTO** en esta máquina. Se dice.
    """

    def test_lo_que_cuesta_en_bytes(self, capsys) -> None:
        anterior = 14  # `<IHHIBB` antes del 58
        coste = HEADER.size - anterior
        link, srv, _estado = _montar()
        clientes = [_Cliente(link, srv, f"c{i}") for i in range(10)]
        for c in clientes:
            c.entra(link, srv)
        for tick in range(1, 21):
            srv.step_once()
            link.pump(tick)
            for c in clientes:
                c.habla(tick)
            link.pump(tick)

        datagramas = sum(s.packets_sent for s in srv.sessions)
        en_cable = sum(s.bytes_sent for s in srv.sessions)
        cabeceras = datagramas * HEADER.size
        crecimiento = datagramas * coste
        with capsys.disabled():
            print(
                f"\n58/N5 - el precio de la sesion y la prueba, sobre un servidor real\n"
                f"  cabecera: {anterior} B -> {HEADER.size} B  (+{coste})\n"
                f"  {datagramas} datagramas / {len(clientes)} clientes / 20 ticks\n"
                f"  en el cable: {en_cable:,} B · cabeceras {cabeceras:,} B "
                f"({cabeceras / en_cable:.2%} del trafico)\n"
                f"  lo que el 58 anadio: {crecimiento:,} B = "
                f"{crecimiento / en_cable:.2%} del trafico\n"
                f"  datagramas/tick por cliente: {datagramas / len(clientes) / 20:.1f} "
                f"(el §3 declaraba 332 en total, con la cabecera VIEJA; hoy son 336)\n"
                f"  carga util por datagrama: {1200 - anterior} B -> {1200 - HEADER.size} B"
            )
        assert coste == 12, "el coste cambio: hay que republicar el numero"
        # **La puerta es C10 y está en su banco.** Aquí solo se publica la
        # fracción; poner un umbral propio es cómo se acaba teniendo tres.
        assert 0.0 < crecimiento / en_cable < 0.10, (
            f"el 58 se lleva el {crecimiento / en_cable:.2%} del cable: si pasa del "
            f"10 % hay que volver a medir C10 antes de seguir"
        )
