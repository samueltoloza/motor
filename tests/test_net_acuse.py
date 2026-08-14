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
base **de qué datagramas suyos le acusaron**. El cliente ya no nombra ningún
tick que el servidor se crea.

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

from engine.net import Connection, DeltaEncoder, FieldSpec, LocalLink, Server, WireSchema
from engine.net.client import ACK_SIZE, acked_tick_of

ESQUEMA = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])

ENTIDADES = 300
#: Fracción que se mueve por tick. **Baja a propósito**: con todo moviéndose el
#: delta no compensa nunca y la vuelta atrás manda la foto, así que los dos
#: brazos darían lo mismo y el banco no separaría nada. El régimen que distingue
#: autoridad de ausencia de autoridad es aquel en que el delta SÍ vale.
FRACCION_MOVIL = 0.1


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
        self.connection.receive(datagrama)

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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)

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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)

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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)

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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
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
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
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
        # **Las fotos completas NO separan aquí, y es un resultado.** Ver el test
        # siguiente: son 1 y 1.

    def test_ni_los_fallbacks_ni_las_fotos_sirven_de_vigilante(self, capsys) -> None:
        """**Una corrección medida al panel, y va contra mi propio diseño v2.**

        El diseño v1 vigilaba `fallbacks == 0`. El panel lo derribó con dos
        números —a la latencia normativa está en rojo de partida (mediana 151 de
        15.000 pares), y `fallbacks` **se mueve en dirección contraria al daño**,
        cae 720× mientras la fracción de fotos sube 7 puntos— y propuso cambiar
        el vigilante a «fracción de paquetes que salen como foto completa». El §6
        de la v2 lo recogió.

        **Ejecutado sobre el producto, ese vigilante tampoco separa**: el brazo
        saboteado y el sano dan la misma cuenta de fotos, porque un delta contra
        una base de sesenta ticks pesa casi lo que la foto pero **no llega a
        pasarse**, así que la vuelta atrás no salta ni una vez.

        Lo que separa —7,09×— son **los bytes**, que es lo que el ataque mueve.
        Un contador de sucesos no puede vigilar un daño continuo.
        """
        b51, fotos_51 = self._corrida(base_del_cliente=False)
        b13, fotos_13 = self._corrida(base_del_cliente=True)
        with capsys.disabled():
            print(
                f"\nN4/vigilante - que estadistico separa de verdad, {self.TICKS} ticks\n"
                f"  fotos completas: sabotaje {fotos_13} · con el 51 {fotos_51}"
                f"  -> NO SEPARA\n"
                f"  bytes por tick:  sabotaje {b13 / self.TICKS:,.0f} B · "
                f"con el 51 {b51 / self.TICKS:,.0f} B  -> {b13 / b51:.2f}x"
            )
        assert fotos_13 == fotos_51, (
            "las fotos separan en este escenario: si eso pasa, el vigilante del "
            "diseño v2 vale y hay que volver a ponerlo"
        )
        assert b13 / b51 > 2.0, "los bytes tampoco separan: N4 se queda sin vigilante"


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
