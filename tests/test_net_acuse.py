"""Banco del subsistema 51 de la Fase 14 — el acuse cableado. Aquí vive **N4**.

Hasta esta fase el servidor leía el tick base **del mensaje que escribe el
cliente** (`acked_tick_of`). Dos consecuencias, las dos medidas:

- **CABLE-2**: un cliente que acusara el tick 0 para siempre subía el caudal a
  17,21 MB/s sin autenticar nada. Se cerró en la Fase 13 con una vuelta atrás a
  la foto, que trata el síntoma.
- **NET-2**: la maquinaria de acuse del 46 no la llamaba nadie en producción, así
  que **siete de ocho mutantes destructivos sobrevivían** al banco de cliente +
  servidor + delta (medido por `benchmarks/m54_mutantes_red.py`).

Ahora el servidor anota qué secuencias llevan el estado de cada tick y deriva la
base **de qué datagramas suyos le acusaron**, en vez de leer un tick del
contenido que escribe el cliente.

## Y lo que esto NO es, que la revisión adversarial midió

**No es autenticación, y la primera versión de este módulo lo afirmaba.** `ack` y
`ack_bits` viajan en la cabecera y los escribe el cliente igual que escribía el
tick: quien acuse datagramas que no recibió consigue lo mismo que antes. El 51
cierra el camino *por la carga*; el camino *por la cabecera* solo lo cierra un
testigo no predecible —nonce o MAC truncado— que esta fase **no** implementa.

Y no hace falta un atacante: basta con que el `write` del juego falle una vez.
Medido: **21 de 300 ticks divergentes**, peor error **1,165005 m**, y la sesión
sigue viva 36 ticks después en 4 de 5 semillas. Va como deuda declarada del
informe, no como propiedad del subsistema.

## Lo que el 51 NO compra, y hay que decirlo

**Bytes.** Los refutadores del panel lo midieron con matriz de pérdida compartida
entre brazos: contra un cliente honesto el 51 es **exactamente neutro** —
diferencia 0,000000 en cinco semillas, cociente 1,0000022—. La razón es que
`Client.ack` acusa `last_applied_tick`, y un tick solo se aplica cuando el
reensamblador juntó **todos** sus fragmentos: «último aplicado» y «todas sus
secuencias acusadas» eran la misma frase por construcción.

Lo que compra es **autoridad**, y tiene precio declarado: contra un cliente
mentiroso cuesta **+6,41 %** de bytes frente a no defenderse. Eso es lo que se
mide aquí.

## Por qué es incremental y no un barrido

El panel midió que preguntar cada tick «¿están acusadas todas las secuencias de
T?» solo encuentra base en **131,5 de 300 ticks**: `Connection._acked` se poda a
la ventana —40 secuencias, o sea 3,67 ticks a diez fragmentos— y a un 20 % de
pérdida el hueco medio entre ticks completos es de **7,5**.

Anotando la confirmación **cuando llega**, la ventana solo tiene que cubrir el
viaje de ida y vuelta —2 ticks normativos— y el hueco deja de importar. Hay un
test que lo ejercita: un tick reconocido sigue sirviendo de base cincuenta ticks
después.
"""

import numpy as np

from conftest import entrar_en_sesion
from engine.net import Connection, DeltaEncoder, FieldSpec, LocalLink, Server, WireSchema
from engine.net.client import ACK_SIZE, acked_tick_of
from engine.net.protocol import MAX_FRAGMENT_PAYLOAD, MAX_FRAGMENTS

ESQUEMA = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])

ENTIDADES = 300
#: Fracción que cambia por tick. **Es el parámetro normativo del §3 y no una
#: elección del banco**, y esa distinción costó un hallazgo de la revisión
#: adversarial: la primera versión medía a 0,10 «para que el delta valiera», y a
#: 0,10 el cociente sale 7,09× mientras que en el régimen normativo sale 1,373×.
#: Publicar el 7,09 era elegir la escena por su resultado, que es exactamente la
#: regla 7 de la Constitución —la escena es parte del criterio— incumplida por
#: quien la estaba citando.
FRACCION_MOVIL = 0.717


def _mundo(seed: int):
    rng = np.random.default_rng(seed)
    return rng, {
        "ids": np.arange(1, ENTIDADES + 1, dtype=np.uint32),
        "cols": {
            "pos": rng.uniform(-50.0, 50.0, (ENTIDADES, 3)).astype(np.float32),
            "accion": rng.integers(0, 4, ENTIDADES, dtype=np.uint8),
        },
    }


def _mover(rng, estado) -> None:
    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    quienes = rng.choice(ENTIDADES, cuantos, replace=False)
    estado["cols"]["pos"][quienes] += rng.normal(0.0, 0.3, (cuantos, 3)).astype(np.float32)


def _servidor(link, estado, *, base_del_cliente: bool):
    """Un servidor con uno de los dos caminos de base.

    `base_del_cliente=True` es **el sabotaje declarado de N4**: el camino de la
    Fase 13, que decodifica el tick del mensaje del cliente.
    """
    enc = DeltaEncoder(ESQUEMA)

    def state_for(session, tick):
        base = acked_tick_of(session) if base_del_cliente else session.acked_tick
        return enc.encode(estado["ids"], estado["cols"], tick=tick, acked_tick=base)

    srv = Server(object(), step=lambda _dt: None, link=link, state_for=state_for)
    return srv, enc


class _ClienteMentiroso:
    """Acusa **siempre el tick 0**, y por lo demás se comporta.

    No es un caso teórico: es un cliente modificado por su dueño, que es contra
    quien un servidor autoritativo existe. Manda acuses de transporte correctos
    —los datagramas que recibió— y miente solo en el número que escribe dentro,
    que es exactamente la asimetría que el 51 aprovecha.
    """

    def __init__(self, link, servidor: object, address: str = "mentiroso") -> None:
        self.connection = Connection()
        self.address = address
        self.server = servidor
        self._link = link
        link.bind(address, self._on_datagram)

    def _on_datagram(self, _origen, datagrama: bytes) -> None:
        cabecera, mensaje = self.connection.receive(datagrama)
        if cabecera.connection_id and not self.connection.connection_id:
            self.connection.connection_id = cabecera.connection_id
        # Devuelve la PRUEBA —el XOR de las fichas de todos los fragmentos— y
        # solo cuando el mensaje llega entero, como el cliente de verdad. Con la
        # ficha suelta de la cabecera no bastaba: la revisión adversarial midió
        # que un cliente que tira todo `index != 0` conseguía el tick igual.
        if mensaje is not None:
            self.connection.outgoing_token = self.connection.incoming_proof

    def ack(self, tick: int, *, relleno: int = 0) -> None:
        """`relleno` engorda la carga para que el acuse viaje **fragmentado**.

        No es un capricho de banco: un cliente manda órdenes y chat por el mismo
        canal, y en cuanto eso pasa de 1.188 B sus acuses van repartidos en
        fragmentos que **no completan ningún mensaje por sí solos**.
        """
        carga = (0).to_bytes(ACK_SIZE, "little") + b"\0" * relleno
        for d in self.connection.send(carga):
            self._link.send(self.address, self.server, d, tick=tick)


class TestLaBaseLaDiceElServidor:
    """El mecanismo: qué se anota, cuándo se confirma y cuándo NO."""

    @staticmethod
    def _lazo(ticks: int = 6):
        link = LocalLink()
        rng, estado = _mundo(4)
        srv, _enc = _servidor(link, estado, base_del_cliente=False)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)
        for t in range(ticks):
            _mover(rng, estado)
            srv.step_once()
            link.pump(t)
            cli.ack(t)
            link.pump(t)
        return srv, srv.session("cli")

    def test_el_servidor_sabe_que_tick_tiene_el_cliente(self) -> None:
        """Con un cliente que recibe todo, la base avanza sola."""
        srv, sesion = self._lazo()
        assert sesion.acked_tick is not None, (
            "el servidor no confirmó ni un tick: o no anota lo que manda o no absorbe los acuses"
        )
        assert sesion.acked_tick >= srv.tick - 3, (
            f"la base se quedó en el tick {sesion.acked_tick} y el servidor va por "
            f"el {srv.tick}: se está confirmando con retraso creciente"
        )

    def test_un_tick_al_que_le_falta_un_fragmento_no_sirve_de_base(self) -> None:
        """**El corazón del criterio, con la pérdida en el cable.**

        Un delta se aplica sobre el estado entero; un tick al que le falta un
        trozo no es un estado, y usarlo de base deja al cliente con un mundo que
        ningún error nombra.

        La pérdida se provoca **descartando un datagrama a la entrada del
        cliente**, que es lo que hace la red: nada de tocar los mapas del
        servidor a mano, porque entonces el test comprobaría mi aritmética en vez
        del mecanismo.
        """
        link = LocalLink()
        rng, estado = _mundo(9)
        srv, _enc = _servidor(link, estado, base_del_cliente=False)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)

        # **El saludo primero.** Desde el 58 el servidor contesta el saludo con
        # un datagrama que solo trae la sesión; si la «pérdida» se comiera ése,
        # el escenario mediría otra cosa.
        link.pump(0)

        entero = cli._on_datagram
        tirar = {"cuantos": 1}

        def con_perdida(origen, datagrama):
            if tirar["cuantos"]:
                tirar["cuantos"] -= 1
                return  # este fragmento no llegó
            entero(origen, datagrama)

        cli._on_datagram = con_perdida
        link.bind("cli", con_perdida)

        _mover(rng, estado)
        srv.step_once()
        link.pump(0)
        cli.ack(0)
        link.pump(0)

        sesion = srv.session("cli")
        # El control que hace valer la medida: el paquete se fragmentó de verdad,
        # o «le falta uno» no querría decir nada.
        assert sesion.packets_sent > 1, (
            f"{sesion.packets_sent} datagrama(s): sin fragmentación este test no prueba lo que dice"
        )
        assert sesion.acked_tick is None, (
            f"el tick {sesion.acked_tick} se dio por bueno faltándole un "
            f"fragmento: el criterio es «todas sus secuencias», no «la mayoría»"
        )

    def test_un_tick_confirmado_sigue_sirviendo_mucho_despues(self) -> None:
        """**Por qué el 51 es incremental y no un barrido.**

        `Connection._acked` se poda a la ventana, así que un barrido pierde la
        confirmación en 3,67 ticks. Aquí el cliente confirma el primer tick y
        luego calla cincuenta: la base tiene que seguir en pie.
        """
        link = LocalLink()
        rng, estado = _mundo(5)
        srv, _enc = _servidor(link, estado, base_del_cliente=False)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)
        _mover(rng, estado)
        srv.step_once()
        link.pump(0)
        cli.ack(0)
        link.pump(0)
        confirmado = srv.session("cli").acked_tick
        assert confirmado is not None, "el control: el primer tick sí se confirmó"

        for t in range(1, 51):  # el cliente calla; el servidor sigue mandando
            _mover(rng, estado)
            srv.step_once()
            link.pump(t)
        assert srv.session("cli").acked_tick == confirmado, (
            f"la confirmación del tick {confirmado} se perdió al pasar la ventana: "
            f"un barrido sobre `_acked` haría justo eso, y por eso esto se anota "
            f"cuando llega"
        )

    def test_la_base_no_retrocede_aunque_un_tick_viejo_se_complete_despues(self) -> None:
        """**Los acuses no llegan en orden, y un tick viejo puede completarse
        después que uno nuevo.**

        Pasa sin que nadie haga nada raro: si un fragmento del tick T llega
        reordenado, el cliente lo acusa cuando le llega, o sea después de haber
        acusado el T+1 entero. Sin la guarda, la base **retrocede** y el servidor
        calcula el delta siguiente contra un estado más viejo del que el cliente
        ya tiene — más bytes, y para siempre.
        """
        link = LocalLink()
        rng, estado = _mundo(13)
        srv, _enc = _servidor(link, estado, base_del_cliente=False)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)

        entero = cli._on_datagram
        retenido: list[bytes] = []

        def reteniendo(origen, datagrama):
            # Se queda UN fragmento del tick 0 y lo suelta más tarde.
            if not retenido and srv.tick == 1:
                retenido.append(datagrama)
                return
            entero(origen, datagrama)

        link.bind("cli", reteniendo)

        _mover(rng, estado)
        srv.step_once()  # tick 0, con un fragmento retenido
        link.pump(0)
        cli.ack(0)
        link.pump(0)
        _mover(rng, estado)
        srv.step_once()  # tick 1, entero
        link.pump(1)
        cli.ack(1)
        link.pump(1)
        avanzado = srv.session("cli").acked_tick
        assert avanzado == 1, f"el control: el tick 1 tenía que confirmarse, no {avanzado}"

        # Ahora aterriza el fragmento reordenado del tick 0 y el cliente lo acusa.
        assert retenido, "el escenario no retuvo nada: no prueba lo que dice"
        entero(srv.address, retenido[0])
        cli.ack(2)
        link.pump(2)
        assert srv.session("cli").acked_tick == 1, (
            f"la base retrocedió a {srv.session('cli').acked_tick} al completarse "
            f"el tick 0 después del 1"
        )

    def test_los_acuses_de_un_fragmento_suelto_tambien_cuentan(self) -> None:
        """**El acuse no viaja en el mensaje: viaja en la CABECERA.**

        Un cliente que manda algo grande —órdenes, chat— reparte su carga en
        fragmentos, y los primeros no completan ningún mensaje. Sus acuses son
        igual de válidos: hablan de lo que mandamos **nosotros** y no tienen nada
        que ver con el mensaje que él esté armando.

        Descartarlos con el mensaje incompleto pierde confirmaciones que no se
        repiten, y el servidor se queda mandando fotos completas sin motivo.
        """
        link = LocalLink()
        rng, estado = _mundo(17)
        srv, _enc = _servidor(link, estado, base_del_cliente=False)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)

        # Se pierde un fragmento del mensaje del cliente, así que **ese mensaje
        # no se completa nunca**. Es la única forma de que el caso separe: si el
        # mensaje llega entero, su último fragmento repite los mismos acuses y
        # da igual que se tiren los anteriores.
        entero = srv._on_datagram
        tirar = {"cual": 1, "visto": 0}

        def con_perdida(origen, datagrama):
            tirar["visto"] += 1
            if tirar["visto"] == tirar["cual"]:
                return
            entero(origen, datagrama)

        _mover(rng, estado)
        srv.step_once()
        link.pump(0)
        link.bind(srv.address, con_perdida)
        cli.ack(0, relleno=4096)  # 4 KB: cuatro fragmentos, y uno se cae
        entregados = link.pump(0)
        assert entregados > 1, "el acuse no se fragmentó: el escenario no vale"
        sesion = srv.session("cli")
        assert sesion.last_message == b"hola", (
            f"el mensaje del acuse llegó entero ({sesion.last_message!r}): entonces "
            f"su último fragmento repite los acuses y este test no distingue nada"
        )
        assert sesion.acked_tick is not None, (
            "el servidor tiró los acuses que venían en fragmentos que no "
            "completaban mensaje, y esos no se repiten"
        )

    def test_el_registro_no_crece_con_la_partida(self) -> None:
        """Un cliente que no acusa nunca no puede hacer crecer los mapas.

        Es el mismo fallo que `Connection._prune` evita una capa más abajo: un
        mapa que crece con la historia no es estado, es registro de sesión.
        """
        link = LocalLink()
        rng, estado = _mundo(6)
        srv, _enc = _servidor(link, estado, base_del_cliente=False)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)
        # Menos que `timeout_ticks`: pasado el plazo el servidor da al cliente
        # por ido y borra la sesión entera, que también acota los mapas pero por
        # otra razón. Lo que aquí se mide es la poda, no el plazo.
        for t in range(min(srv.ack_horizon * 2, srv.timeout_ticks - 1)):
            _mover(rng, estado)
            srv.step_once()
            link.pump(t)  # se entrega, pero el cliente no contesta
        sesion = srv.session("cli")
        assert len(sesion.missing_of_tick) <= srv.ack_horizon, (
            f"{len(sesion.missing_of_tick)} ticks anotados con un horizonte de {srv.ack_horizon}"
        )
        assert len(sesion.tick_of_sequence) <= srv.ack_horizon * 64


class TestN4:
    """**N4 — la base la decide el servidor, no el cliente.**

    El sabotaje es el camino de la Fase 13, y el cliente el mismo en los dos
    brazos: lo único que cambia es de dónde sale el tick base.
    """

    TICKS = 60

    def _corrida(self, *, base_del_cliente: bool) -> tuple[int, int]:
        link = LocalLink()
        rng, estado = _mundo(21)
        srv, enc = _servidor(link, estado, base_del_cliente=base_del_cliente)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)
        for t in range(self.TICKS):
            _mover(rng, estado)
            srv.step_once()
            link.pump(t)
            cli.ack(t)
            link.pump(t)
        return srv.session("cli").bytes_sent, enc.stats.baselines

    def test_un_cliente_que_miente_no_mueve_los_bytes_que_salen(self, capsys) -> None:
        con_51, fotos_51 = self._corrida(base_del_cliente=False)
        con_13, fotos_13 = self._corrida(base_del_cliente=True)
        with capsys.disabled():
            print(
                f"\nN4 - cliente que acusa siempre el tick 0, {self.TICKS} ticks, "
                f"{ENTIDADES} entidades, {FRACCION_MOVIL:.0%} moviendose\n"
                f"  SABOTAJE (base del mensaje del cliente, camino de la F13): "
                f"{con_13:,} B · {fotos_13} fotos completas\n"
                f"  CON EL 51 (base de los acuses del servidor):               "
                f"{con_51:,} B · {fotos_51} fotos completas\n"
                f"  cociente sabotaje/51: {con_13 / con_51:.4f}x"
            )
        assert con_51 < con_13, (
            f"el 51 no defiende: {con_51:,} B contra {con_13:,} B del camino que se cree al cliente"
        )
        assert fotos_51 < fotos_13, (
            f"las fotos no separan: {fotos_51} contra {fotos_13}. En el régimen "
            f"normativo tienen que separar, y si dejan de hacerlo hay que mirar la "
            f"escena antes que el código"
        )

    def test_el_vigilante_es_la_fraccion_de_fotos(self, capsys) -> None:
        """**El vigilante del diseño v2, restituido, y por qué se cayó.**

        El diseño v1 vigilaba `fallbacks == 0`. El panel lo derribó midiendo que
        a la latencia normativa está en rojo de partida —mediana 151 de 15.000
        pares— y que `fallbacks` **se mueve en dirección contraria al daño**: cae
        720× mientras la fracción de fotos sube 7 puntos. Propuso vigilar «qué
        fracción de los paquetes sale como foto completa», y el §6 de la v2 lo
        recogió.

        **Entonces yo escribí que ese vigilante tampoco separaba, y me equivoqué
        de escena.** Lo medí con el 10 % de las entidades moviéndose, y a esa
        fracción el delta contra una base vieja pesa casi lo que la foto pero no
        llega a pasarse, así que la vuelta atrás no salta y las fotos empatan.
        Con la fracción normativa del §3 —**71,7 %**— separan de sobra.

        Es la regla 7 de la Constitución, *la escena es parte del criterio*,
        incumplida por quien la estaba citando: elegí el régimen en el que mi
        conclusión era cierta. Lo destapó la revisión adversarial barriendo la
        fracción, y el barrido va aquí para que no vuelva a pasar.
        """
        b51, fotos_51 = self._corrida(base_del_cliente=False)
        b13, fotos_13 = self._corrida(base_del_cliente=True)
        with capsys.disabled():
            print(
                f"\nN4/vigilante - fraccion normativa {FRACCION_MOVIL:.1%}, "
                f"{self.TICKS} ticks\n"
                f"  fotos completas: sabotaje {fotos_13} · con el 51 {fotos_51}"
                f"  -> SEPARAN {fotos_13 / max(fotos_51, 1):.0f}x\n"
                f"  bytes por tick:  sabotaje {b13 / self.TICKS:,.0f} B · "
                f"con el 51 {b51 / self.TICKS:,.0f} B  -> {b13 / b51:.2f}x\n"
                f"  a fraccion 0,10 —fuera de la normativa— las fotos empatan (1 y 1)\n"
                f"  y los bytes dan 7,09x: el numero que publique eligiendo la escena"
            )
        assert fotos_13 > fotos_51, "el vigilante de fotos no separa en el régimen normativo"
        assert b13 > b51, "los bytes tampoco separan: N4 se quedaría sin vigilante"


class TestElEnvioEstaAislado:
    """ACU-3 y ACU-4 de la revisión adversarial: **la salida no estaba aislada.**

    La entrada sí lo estaba —`_on_datagram` envuelve desde la Fase 13— y por eso
    el defecto se leía como cerrado. Pero un `state_for` que lanza, o un paquete
    que no cabe en el tope de fragmentación, subía por `step_once` y **congelaba
    `self.tick` mientras `self._step(dt)` seguía avanzando el mundo**.

    Lo medido por la revisión: **197 de 200 llamadas a `step_once` lanzan**, el
    reloj clavado en el tick 3 con el mundo 200 pasos por delante, **197
    datagramas etiquetados con el mismo tick y estados distintos**, dos sesiones
    vivas y cero caducadas —`_drop_silent` no llega a correr—, y `acked_tick`
    en `None` para siempre. Cinco de cinco repeticiones idénticas.
    """

    @staticmethod
    def _servidor_que_revienta(cuando):
        link = LocalLink()
        rng, estado = _mundo(31)
        llamadas = {"n": 0}

        def state_for(session, tick):
            llamadas["n"] += 1
            if cuando(session, tick):
                raise RuntimeError("este cliente no se puede servir")
            return b"x" * 64

        srv = Server(object(), step=lambda _dt: None, link=link, state_for=state_for)
        for quien in ("malo", "bueno"):
            cli = _ClienteMentiroso(link, srv.address, quien)
            entrar_en_sesion(link, srv, cli.connection, quien, tick=0)
        srv.step_once()
        del rng, estado
        return link, srv, llamadas

    def test_un_cliente_que_no_se_puede_servir_no_para_el_reloj(self, capsys) -> None:
        """**El corruptor**: el tick tiene que avanzar aunque una sesión falle."""
        _link, srv, _ = self._servidor_que_revienta(lambda s, _t: s.address == "malo")
        antes = srv.tick
        for _ in range(20):
            srv.step_once()
        with capsys.disabled():
            print(
                f"\n51/aislamiento - una sesion de dos lanza al producir\n"
                f"  ticks corridos: {srv.tick - antes} de 20\n"
                f"  fallos de envio contados: {srv.send_errors}\n"
                f"  sesiones vivas: {len(srv.sessions)}"
            )
        assert srv.tick - antes == 20, (
            f"el reloj avanzó {srv.tick - antes} de 20 ticks: una sesión que falla "
            f"está parando el servidor entero"
        )
        # **No son 20 sino `max_send_failures`, y eso es lo correcto**: a los diez
        # fallos seguidos la sesión se da de baja y deja de intentarlo. Un banco
        # que exigiera 20 estaría pidiendo que la sesión fuera inmortal.
        assert srv.send_errors == srv.max_send_failures, (
            f"{srv.send_errors} fallos contados con un tope de {srv.max_send_failures}: "
            f"si no se publican, un cliente que no recibe nada es indistinguible de "
            f"uno servido"
        )

    def test_la_sesion_que_falla_siempre_acaba_dandose_de_baja(self) -> None:
        """Sin esto la sesión es **inmortal**: sigue mandando —así que nunca
        caduca por silencio— y gasta una excepción por tick para siempre."""
        _link, srv, _ = self._servidor_que_revienta(lambda s, _t: s.address == "malo")
        for _ in range(srv.max_send_failures + 2):
            srv.step_once()
        vivas = {s.address for s in srv.sessions}
        assert "malo" not in vivas, (
            f"la sesión que falla sigue viva tras {srv.max_send_failures + 2} ticks"
        )
        assert "bueno" in vivas, "se llevó por delante a la sesión que sí funcionaba"

    def test_una_foto_que_no_cabe_en_los_fragmentos_no_tira_el_tick(self, capsys) -> None:
        """**ACU-4.** El tope son 255 fragmentos × 1.170 B = **298.350 B**, o sea
        **17.545 entidades** con los 17 B/entidad de los propios bancos — por
        debajo de las **20.000** que el §3 declara normativas. Con la escala de
        la fase, la foto completa de un cliente que lo ve todo **no cabe**.

        Los números eran 1.182 / 301.410 / 17.731 con la cabecera de 14 B. El 58
        la subió a 26 y **nadie los republicó**: lo cazó la revisión adversarial
        de la Fase 15, y por eso ahora salen de las constantes y no de un literal.
        """
        link = LocalLink()
        enorme = b"y" * (MAX_FRAGMENTS * MAX_FRAGMENT_PAYLOAD + 1)

        def state_for(_session, _tick):
            return enorme

        srv = Server(object(), step=lambda _dt: None, link=link, state_for=state_for)
        cli = _ClienteMentiroso(link, srv.address, "cli")
        entrar_en_sesion(link, srv, cli.connection, "cli", tick=0)
        srv.step_once()
        antes = srv.tick
        for _ in range(5):
            srv.step_once()
        with capsys.disabled():
            print(
                f"\n51/tope de fragmentacion - carga de {len(enorme):,} B "
                f"(tope {MAX_FRAGMENTS * MAX_FRAGMENT_PAYLOAD:,} B)\n"
                f"  ticks corridos: {srv.tick - antes} de 5 · fallos {srv.send_errors}"
            )
        assert srv.tick - antes == 5, "un paquete que no cabe paró el tick"
        assert srv.send_errors >= 5


class TestElConsumidorExiste:
    """NET-2, cerrado: la maquinaria de acuse ya tiene consumidor de producción.

    Este test es el reverso del que el subsistema 54 dejó escrito. Aquel afirmaba
    que **nadie** consumía el mapa de acuse y era cierto; éste afirma que el
    servidor sí, y los dos no pueden estar en verde a la vez.
    """

    def test_el_servidor_consume_el_mapa_de_acuse_del_46(self) -> None:
        import ast
        import pathlib

        fuente = pathlib.Path(__file__).resolve().parents[1] / "src/engine/net/server.py"
        arbol = ast.parse(fuente.read_text(encoding="utf8"))
        llamadas = {
            nodo.func.id
            for nodo in ast.walk(arbol)
            if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name)
        }
        assert "acked_sequences" in llamadas, (
            "el servidor no consume la maquinaria de acuse: NET-2 sigue abierto y "
            "siete mutantes destructivos vuelven a sobrevivir al banco de producto"
        )
