"""Banco del subsistema 46 de la Fase 13 — transporte: protocolo y frontera.

Dos criterios viven aquí:

- **C8**, reescrito por el panel: la frontera del socket se verifica por **uso y
  por AST**, no por `sys.modules`. El enunciado de la v1 era inimplementable en
  sus dos lecturas, y el banco lo demuestra ejecutando.
- **C6**, partido en dos por el panel: alineado en el tiempo, y con **20 % de
  pérdida** en vez del 5 %, que no tenía potencia estadística.
"""

import ast
import pathlib
import subprocess
import sys

import numpy as np
import pytest

from engine.net import (
    ACK_WINDOW,
    MAX_PAYLOAD,
    MTU,
    PROTOCOL_ID,
    Connection,
    Header,
    LocalLink,
    ProtocolError,
    sequence_distance,
    sequence_newer,
)
from engine.net.protocol import (
    HEADER,
    MAX_FRAGMENTS,
    SEQUENCE_SPACE,
    Reassembler,
    fragment,
)

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PAQUETE = RAIZ / "src" / "engine" / "net"
#: El único módulo del paquete autorizado a llamar al socket. Está aquí y no en
#: el módulo para que cambiarlo exija tocar el banco: mover la frontera tiene
#: que ser una decisión visible, no un import que se cuela.
FRONTERA = "udp.py"


class TestSecuencia:
    """La aritmética circular de 16 bits, que es donde vive la trampa."""

    def test_lo_normal(self) -> None:
        assert sequence_newer(5, 4)
        assert not sequence_newer(4, 5)
        assert not sequence_newer(4, 4)

    def test_al_dar_la_vuelta_el_cero_es_mas_nuevo_que_el_ultimo(self) -> None:
        """**El sabotaje declarado del subsistema.** Con `>` a secas, el 0 sale
        más viejo que el 65.535 y el receptor descarta todo durante los
        siguientes 32.768 paquetes — 27 minutos a 20 Hz, sin error y sin log."""
        assert sequence_newer(0, 65535)
        assert sequence_newer(1, 65534)
        assert not sequence_newer(65535, 0)
        # Y el sabotaje, ejecutado, para que se vea que da lo contrario:
        assert not (0 > 65535), "si esto fallara, el sabotaje no separaría"

    def test_el_horizonte_del_u16_esta_medido(self, capsys) -> None:
        """**La cuenta va en DATAGRAMAS, no en ticks**, y ese factor lo corrigió
        la revisión adversarial de la Fase 14.

        A un datagrama por tick el vuelco son 54,6 minutos y se lee como «la
        segunda hora». Pero el estado de un cliente a la población normativa son
        **diez fragmentos por tick**, así que llega en **5,5 minutos**: no es un
        caso exótico de partida larga, es el primer combate.
        """
        fragmentos_por_tick = 10  # §3 de la Fase 14, medido con el codificador real
        vuelta_ingenua_s = SEQUENCE_SPACE / 20.0
        vuelta_real_s = SEQUENCE_SPACE / (20.0 * fragmentos_por_tick)
        with capsys.disabled():
            print(
                f"\n46/secuencia - el u16 da la vuelta a los {SEQUENCE_SPACE:,} DATAGRAMAS\n"
                f"  suponiendo 1 datagrama/tick: {vuelta_ingenua_s / 60:.1f} min\n"
                f"  con los {fragmentos_por_tick} fragmentos/tick normativos: "
                f"{vuelta_real_s / 60:.1f} min  <- el numero que vale\n"
                f"  ventana de descarte del sabotaje: "
                f"{SEQUENCE_SPACE / 2 / (20.0 * fragmentos_por_tick) / 60:.1f} minutos"
            )
        assert vuelta_real_s < 400.0, (
            "el vuelco se ha vuelto lejano: si eso pasa es que la poblacion "
            "normativa cambio, y hay que rehacer la cuenta"
        )

    @pytest.mark.parametrize("base", [0, 100, 32000, 65000, 65535])
    def test_la_distancia_va_con_signo_y_da_la_vuelta(self, base: int) -> None:
        for d in (-40, -1, 0, 1, 40):
            otro = (base + d) & 0xFFFF
            assert sequence_distance(otro, base) == d


class TestCabecera:
    def test_va_y_vuelve(self) -> None:
        h = Header(sequence=1234, ack=1200, ack_bits=0xDEADBEEF, channel=2)
        vuelto, carga = Header.unpack(h.pack() + b"hola")
        assert (vuelto.sequence, vuelto.ack, vuelto.ack_bits, vuelto.channel) == (
            1234,
            1200,
            0xDEADBEEF,
            2,
        )
        assert carga == b"hola"

    def test_un_paquete_ajeno_se_rechaza(self) -> None:
        """Un puerto UDP recibe lo que sea. Sin esto, el primer byte de basura
        se leería como una secuencia y la conexión saltaría 40.000 paquetes."""
        basura = (PROTOCOL_ID ^ 0xFFFF).to_bytes(4, "little") + bytes(HEADER.size)
        with pytest.raises(ProtocolError, match="protocol_id"):
            Header.unpack(basura)

    def test_un_paquete_corto_se_rechaza(self) -> None:
        with pytest.raises(ProtocolError, match="cabecera"):
            Header.unpack(b"\x00\x00")

    def test_un_fragmento_fuera_de_rango_se_rechaza(self) -> None:
        h = Header(sequence=1, ack=0, ack_bits=0, flags=1, fragment_index=5, fragment_count=3)
        with pytest.raises(ProtocolError, match="fuera de rango"):
            Header.unpack(h.pack())


class TestFragmentacion:
    def test_lo_que_cabe_no_se_fragmenta(self) -> None:
        """Fragmentar lo que no hace falta gastaría 4 B de cabecera por paquete
        en el 99 % del tráfico."""
        trozos = fragment(b"x" * MAX_PAYLOAD, 0)
        assert len(trozos) == 1 and trozos[0][1] == 1

    def test_lo_que_no_cabe_se_parte_y_se_junta(self) -> None:
        carga = bytes(range(256)) * 40  # 10.240 B
        c = Connection()
        datagramas = c.send(carga)
        assert len(datagramas) > 1
        assert all(len(d) <= MTU for d in datagramas), "un datagrama pasa del MTU"
        otro = Connection()
        vistos = [otro.receive(d)[1] for d in datagramas]
        completos = [v for v in vistos if v is not None]
        assert completos == [carga], "el mensaje no se reensambló"

    def test_los_fragmentos_llegan_desordenados_y_se_juntan_igual(self) -> None:
        carga = bytes(range(256)) * 40
        datagramas = Connection().send(carga)
        otro = Connection()
        rng = np.random.default_rng(7)
        for i in rng.permutation(len(datagramas)):
            resultado = otro.receive(datagramas[int(i)])[1]
            if resultado is not None:
                assert resultado == carga
                return
        raise AssertionError("nunca se completó el mensaje")

    def test_un_mensaje_demasiado_grande_se_rechaza(self) -> None:
        """El índice del fragmento es un byte. Partirlo en más de 255 daría
        índices que dan la vuelta y un mensaje que se decodifica sin error y no
        significa nada."""
        with pytest.raises(ProtocolError, match="fragmentos"):
            fragment(b"x" * (MAX_FRAGMENTS * MTU), 0)

    def test_dos_mensajes_con_el_mismo_id_no_se_mezclan(self, capsys) -> None:
        """**NET-1 de la revisión adversarial, corruptor.**

        La única defensa contra la colisión de `fragment_id` comparaba el
        **número de fragmentos**, así que dos mensajes con el mismo id y el mismo
        conteo —el caso normal, porque fotos consecutivas pesan parecido—
        mezclaban sus trozos y el mensaje salía **entero y falso**, sin excepción
        y con `dropped` en cero.

        Y el régimen peligroso es el contrario del que uno diría: con pérdida
        alta las entradas incompletas se desalojan solas, y con **buena conexión**
        se quedan de minas. Medido por la revisión: **469 mensajes corruptos por
        1,2 millones** de fragmentados a 1e−4 de pérdida.
        """
        # Se construyen a mano **con el mismo `fragment_id` y el mismo conteo**,
        # que es lo que pasa cuando el `u16` de `fragment_id` da la vuelta. Ir
        # por `Connection.send` no vale: ese incrementa el id entre mensajes, así
        # que el defecto no se alcanzaría y el test no probaría nada.
        r = Reassembler()
        FID, TROZOS = 7, 3

        def trozo(seq, index, letra):
            return Header(
                sequence=seq,
                ack=0,
                ack_bits=0,
                flags=1,
                fragment_id=FID,
                fragment_index=index,
                fragment_count=TROZOS,
            ), letra * 4

        # Mensaje A: llegan los trozos 0 y 1, se pierde el 2. Su entrada se queda
        # a medias, esperando.
        for i in range(2):
            h, p = trozo(100 + i, i, b"A")
            assert r.push(h, p) is None
        # Mensaje B, mismo id y mismo conteo: de él solo llega el trozo **2**,
        # que es justo el que le faltaba a A. Con la identidad vieja, ese trozo
        # completa la entrada de A y sale un mensaje **entero y falso**: dos
        # tercios de A y uno de B.
        salida = r.push(*trozo(200 + 2, 2, b"B"))
        with capsys.disabled():
            print(
                f"\n46/reensamblado - A pierde su trozo 2 y B aporta el suyo, "
                f"con fragment_id {FID} y {TROZOS} trozos\n"
                f"  entregado: {salida!r} "
                f"{'(nada: correcto)' if salida is None else '<- FRANKENSTEIN'}"
            )
        assert salida is None, (
            f"se entregó {salida!r} juntando trozos de dos mensajes distintos: "
            f"ninguno de los dos estaba completo"
        )

    def test_un_mensaje_incompleto_caduca(self) -> None:
        """El docstring prometía «descarta los mensajes incompletos que
        envejecen» y **no existía**: solo había desalojo por capacidad, que es
        justo el que no salta cuando la conexión es buena."""
        r = Reassembler(capacity=1000, max_age=10)
        h = Header(sequence=0, ack=0, ack_bits=0, flags=1, fragment_index=0, fragment_count=2)
        assert r.push(h, b"a") is None
        assert len(r) == 1
        for i in range(1, 40):
            otro = Header(
                sequence=100 + i * 2,
                ack=0,
                ack_bits=0,
                flags=1,
                fragment_index=0,
                fragment_count=2,
            )
            r.push(otro, b"x")
        assert r.dropped > 0, "nada caducó"
        assert len(r) < 20, f"{len(r)} entradas vivas: la caducidad no barre"

    def test_el_reensamblador_no_crece_sin_techo(self) -> None:
        """Un emisor que mande fragmentos y se caiga deja trozos ocupando
        memoria para siempre, y con mil clientes eso es una fuga que nadie sabe
        de dónde viene."""
        r = Reassembler(capacity=4)
        for fid in range(20):
            h = Header(sequence=fid, ack=0, ack_bits=0, flags=1, fragment_id=fid, fragment_count=2)
            assert r.push(h, b"a") is None
        assert len(r) <= 4 and r.dropped >= 16


class TestAcuses:
    """El mapa de bits, que es lo que hace que perder un acuse no pierda nada."""

    def test_un_paquete_acusa_hasta_treinta_y_tres(self) -> None:
        emisor, receptor = Connection(), Connection()
        for i in range(40):
            for d in emisor.send(f"{i}".encode()):
                receptor.receive(d)
        bits = receptor.ack_bits()
        assert receptor.remote_sequence == 39
        assert bin(bits).count("1") == ACK_WINDOW, "faltan acuses de la ventana"

    def test_un_hueco_se_ve_en_el_bit(self) -> None:
        emisor, receptor = Connection(), Connection()
        for i in range(10):
            for d in emisor.send(f"{i}".encode()):
                if i != 7:  # el 7 se pierde
                    receptor.receive(d)
        bits = receptor.ack_bits()
        # `remote_sequence` es 9; el bit i cubre la secuencia 9-1-i.
        assert not (bits & (1 << 1)), "el paquete perdido sale como recibido"
        assert bits & (1 << 0), "el 8 sí llegó"

    def test_el_emisor_se_entera_de_lo_que_llego(self) -> None:
        a, b = Connection(), Connection()
        for i in range(5):
            for d in a.send(f"{i}".encode()):
                b.receive(d)
        for d in b.send(b"ok"):
            a.receive(d)
        assert all(a.was_acked(i) for i in range(5))
        assert a.latest_acked() == 4

    def test_un_extremo_recien_nacido_no_acusa_lo_que_no_ha_recibido(self, capsys) -> None:
        """**El defecto que destapó montar C6, y es del protocolo.**

        `remote_sequence` empieza en 0, así que sin un bit que diga «este acuse
        vale», el primer paquete de un extremo lleva `ack = 0` y el otro lo lee
        como «recibí tu paquete 0». Medido con el defecto dentro: si el primer
        paquete del servidor se pierde, el cliente no aplica **ni uno** de los
        300 siguientes, y ningún extremo ve un error.
        """
        a, b = Connection(), Connection()
        # `b` no ha recibido nada todavía y manda su primer paquete.
        primero = b.send(b"hola")[0]
        header, _ = Header.unpack(primero)
        assert not header.acks_anything, "un extremo mudo está acusando algo"
        a.receive(primero)
        assert not a.was_acked(0), "el paquete 0 nunca llegó y sale como reconocido"
        # Y en cuanto sí ha recibido algo, su acuse vale.
        b.receive(a.send(b"eco")[0])
        segundo, _ = Header.unpack(b.send(b"ya")[0])
        with capsys.disabled():
            print(
                f"\n46/acuse - bit FLAG_ACK\n"
                f"  primer paquete de un extremo mudo: acusa={header.acks_anything}\n"
                f"  tras recibir algo:                 acusa={segundo.acks_anything}"
            )
        assert segundo.acks_anything

    def test_el_estado_no_crece_con_la_partida(self) -> None:
        """A 20 Hz son 72.000 enteros por hora y por conexión; con mil clientes
        eso decide si el servidor vive."""
        a, b = Connection(), Connection()
        for _ in range(5000):
            for d in a.send(b"x"):
                b.receive(d)
            for d in b.send(b"y"):
                a.receive(d)
        assert len(a._acked) <= ACK_WINDOW + 16
        assert len(b._received) <= ACK_WINDOW + 16
        assert a.received_count == 5000


class TestEnlaceLocal:
    def test_sin_perdida_llega_todo(self) -> None:
        link = LocalLink()
        recibidos = []
        link.bind("b", lambda _src, d: recibidos.append(d))
        for i in range(10):
            link.send("a", "b", f"{i}".encode(), tick=i)
            link.pump(i)
        assert len(recibidos) == 10 and link.pending() == 0

    def test_la_perdida_declarada_se_cumple(self, capsys) -> None:
        link = LocalLink(loss=0.2, seed=3)
        link.bind("b", lambda _src, _d: None)
        for i in range(5000):
            link.send("a", "b", b"x", tick=i)
        with capsys.disabled():
            print(
                f"\n46/enlace - perdida declarada 0.20, medida {link.stats.loss:.4f} "
                f"sobre {link.stats.sent} datagramas"
            )
        assert abs(link.stats.loss - 0.2) < 0.02

    def test_la_latencia_retrasa_los_ticks_declarados(self) -> None:
        link = LocalLink(latency_ticks=3)
        recibidos = []
        link.bind("b", lambda _src, d: recibidos.append(d))
        link.send("a", "b", b"x", tick=0)
        for t in range(3):
            link.pump(t)
            assert not recibidos, f"llegó en el tick {t}, y se declararon 3"
        link.pump(3)
        assert len(recibidos) == 1

    def test_la_misma_semilla_da_el_mismo_patron(self) -> None:
        """Con semilla, un fallo se vuelve a ver en lugar de contarse."""

        def patron(seed):
            link = LocalLink(loss=0.3, seed=seed)
            link.bind("b", lambda _s, _d: None)
            return [link.send("a", "b", b"x", tick=i) for i in range(200)]

        assert patron(11) == patron(11)
        assert patron(11) != patron(12)


class TestC6:
    """**Criterio C6 de la Fase 13**, reescrito por el panel.

    La v1 pedía «con 5 % de pérdida, la divergencia vuelve a 0 en ≤3 ticks». El
    panel lo derribó con dos números:

    - con 5 % iid, la probabilidad de que exista **una sola** racha de más de 3
      pérdidas en 300 ticks es **0,002**: el umbral lo concedía la estadística y
      el sabotaje pasaba el **99,8 %** de las veces;
    - y «vuelve a 0» contra el estado actual es inalcanzable: con 100 ms el
      cliente va 2 ticks por detrás y los agentes se mueven **0,294 m/tick**.

    De ahí las dos mitades: **alineado en el tiempo** y **20 % de pérdida**.
    """

    TICKS = 300
    PERDIDA = 0.20

    @staticmethod
    def _partida(*, contra_la_ultima_enviada: bool, seed: int) -> tuple[int, int, float]:
        """Servidor y cliente hablando sobre un enlace malo.

        El «estado» es un contador que sube 1 por tick. Cada paquete lleva
        `(secuencia de la base, delta contra esa base)`, que es como funciona un
        delta de verdad: el cliente **resuelve** el delta sobre el estado que
        tenía en esa base, no lo acumula sobre lo que sea que tenga ahora.

        - **Correcto**: la base es la última secuencia que el cliente
          **reconoció**, así que el cliente siempre la tiene y siempre puede
          aplicar el paquete — una pérdida se recupera en el tick siguiente.
        - **Sabotaje**: la base es la última secuencia **enviada**. Si esa se
          perdió, el cliente no tiene con qué resolver y se queda descolgado; y
          como el paquete siguiente se basa en el que tampoco pudo aplicar, no
          vuelve a engancharse nunca.

        **El estadístico, y por qué no es «la divergencia vuelve a 0».** Con
        pérdida, el cliente va por detrás mientras no le llegue nada: exigir
        cero en todo tick es inalcanzable por construcción, y medido da 4 en el
        camino correcto — la racha de pérdidas más larga. Lo que sí distingue es
        **qué pasa cuando un paquete SÍ llega**:

        - correcto: cada paquete que llega deja al cliente exactamente donde
          está el servidor, y llegan casi todos;
        - sabotaje: tras la primera pérdida no vuelve a aplicarse **ninguno**, y
          la divergencia crece con la partida entera.

        Devuelve `(peor divergencia, aplicados, fallos tras aplicar, pérdida)`.
        """
        link = LocalLink(loss=TestC6.PERDIDA, seed=seed)
        srv, cli = Connection(), Connection()
        estado_srv = 0
        estado_cli = 0
        enviados: dict[int, int] = {}  # secuencia propia -> estado del servidor
        #: Lo que el cliente tenía tras aplicar cada secuencia.
        historial: dict[int, int] = {}
        #: **«Desde cero» va en un byte aparte y no en la secuencia 0.** Usar el
        #: 0 como marcador choca con el primer paquete, que también lleva
        #: secuencia 0: el cliente sobrescribía el estado inicial con el estado
        #: tras aplicarlo, y todo lo que se basara en el 0 después salía
        #: desplazado en uno. Es la misma colisión que el `NetId` evita
        #: reservando su propio 0 para «ninguno».
        DESDE_CERO = 0
        CON_BASE = 1

        aplicado_este_tick = False

        def del_cliente(_src, datagram):
            nonlocal estado_cli, aplicado_este_tick
            h, carga = cli.receive(datagram)
            if not carga:
                return
            modo = carga[0]
            base_seq = int.from_bytes(carga[1:3], "little")
            delta = int.from_bytes(carga[3:], "little", signed=True)
            if modo == CON_BASE and base_seq not in historial:
                # **No se puede aplicar.** El cliente no tiene esa base, así que
                # descartar es lo único honesto: aplicarlo sobre otra cosa daría
                # un estado que no es el del servidor y nada lo diría.
                return
            estado_cli = (0 if modo == DESDE_CERO else historial[base_seq]) + delta
            historial[h.sequence] = estado_cli
            aplicado_este_tick = True

        def del_servidor(_src, datagram):
            srv.receive(datagram)

        link.bind("cli", del_cliente)
        link.bind("srv", del_servidor)

        peor, aplicados, fallos = 0, 0, 0
        ultima_enviada = 0
        for t in range(TestC6.TICKS):
            aplicado_este_tick = False
            # `estado_srv` va con el tick, pero NO se saca de `enumerate`: el
            # bucle tambien avanza el enlace y las dos conexiones, y atarlo al
            # indice del bucle escondería que el estado es del servidor.
            estado_srv = t + 1
            if contra_la_ultima_enviada:
                modo, base_seq = (CON_BASE, ultima_enviada) if enviados else (DESDE_CERO, 0)
            else:
                acusadas = [s for s in enviados if srv.was_acked(s)]
                if acusadas:
                    modo = CON_BASE
                    base_seq = max(acusadas, key=lambda s: sequence_distance(s, srv.local_sequence))
                else:
                    modo, base_seq = DESDE_CERO, 0
            delta = estado_srv - (0 if modo == DESDE_CERO else enviados[base_seq])
            seq = srv.local_sequence
            carga = (
                bytes([modo])
                + (base_seq & 0xFFFF).to_bytes(2, "little")
                + delta.to_bytes(4, "little", signed=True)
            )
            for d in srv.send(carga):
                link.send("srv", "cli", d, tick=t)
            enviados[seq] = estado_srv
            ultima_enviada = seq
            for d in cli.send(b"ack"):
                link.send("cli", "srv", d, tick=t)
            link.pump(t)
            # **Alineado en el tiempo**: el estado del cliente en el tick T
            # contra el del servidor en el tick T.
            error = abs(estado_cli - estado_srv)
            peor = max(peor, error)
            if aplicado_este_tick:
                aplicados += 1
                fallos += error != 0
        return peor, aplicados, fallos, link.stats.loss

    def test_el_delta_contra_lo_reconocido_se_recupera(self, capsys) -> None:
        sano = [self._partida(contra_la_ultima_enviada=False, seed=s) for s in (1, 2, 3)]
        roto = [self._partida(contra_la_ultima_enviada=True, seed=s) for s in (1, 2, 3)]
        peor_sano = max(p for p, _, _, _ in sano)
        peor_roto = max(p for p, _, _, _ in roto)
        aplicados_sano = [a for _, a, _, _ in sano]
        aplicados_roto = [a for _, a, _, _ in roto]
        fallos_sano = sum(f for _, _, f, _ in sano)
        with capsys.disabled():
            print(
                f"\nC6 - {self.TICKS} ticks, perdida declarada {self.PERDIDA:.0%}, 3 semillas\n"
                f"  perdida medida: {', '.join(f'{p:.3f}' for _, _, _, p in sano)}\n"
                f"  CORRECTO (delta contra la ultima RECONOCIDA):\n"
                f"    paquetes aplicados {aplicados_sano} de {self.TICKS}\n"
                f"    de los aplicados, con el estado equivocado: {fallos_sano}\n"
                f"    peor retraso momentaneo: {peor_sano} ticks (la racha de perdidas)\n"
                f"  SABOTAJE (delta contra la ultima ENVIADA):\n"
                f"    paquetes aplicados {aplicados_roto} de {self.TICKS}\n"
                f"    divergencia final: {peor_roto}"
            )
        # (a) **Alineado en el tiempo.** Cada paquete que llega deja al cliente
        # exactamente donde está el servidor. Cero, no «poco».
        assert fallos_sano == 0, (
            f"{fallos_sano} paquetes aplicados dejaron al cliente en otro estado: "
            f"el delta contra lo reconocido tiene que resolver siempre"
        )
        # Y llegan casi todos: sin esto, un cliente que no aplicara nada pasaría
        # la parte (a) con nota perfecta — es el mismo modo de fallo que dejó a
        # C6 de la Fase 12 aprobando una sombra que lo apagaba todo.
        assert min(aplicados_sano) > self.TICKS * 0.7, (
            f"solo se aplicaron {min(aplicados_sano)} de {self.TICKS}: el cliente "
            f"no está siguiendo al servidor, está mirando"
        )
        # (b) El sabotaje se descuelga y **no vuelve**.
        assert max(aplicados_roto) < self.TICKS * 0.1, (
            f"el sabotaje aplicó {max(aplicados_roto)} paquetes: si se recuperara, C6 no arbitraría"
        )
        assert peor_roto > self.TICKS * 0.5, (
            f"el sabotaje solo separa {peor_roto}: la divergencia tiene que crecer "
            f"con la partida entera"
        )

    def test_la_perdida_del_cinco_por_ciento_no_tendria_potencia(self, capsys) -> None:
        """**Por qué el umbral subió al 20 %.** No es dureza gratuita: al 5 % el
        banco no puede decidir. Este test no juzga el motor — juzga el
        criterio, y está aquí para que nadie lo baje sin ver el número."""
        rng = np.random.default_rng(5)
        ensayos = 2000
        con_racha = 0
        for _ in range(ensayos):
            perdidas = rng.random(self.TICKS) < 0.05
            racha = maxima = 0
            for p in perdidas:
                racha = racha + 1 if p else 0
                maxima = max(maxima, racha)
            con_racha += maxima > 3
        p5 = con_racha / ensayos
        con_racha20 = 0
        for _ in range(ensayos):
            perdidas = rng.random(self.TICKS) < 0.20
            racha = maxima = 0
            for p in perdidas:
                racha = racha + 1 if p else 0
                maxima = max(maxima, racha)
            con_racha20 += maxima > 3
        p20 = con_racha20 / ensayos
        with capsys.disabled():
            print(
                f"\nC6/potencia - probabilidad de UNA racha de mas de 3 perdidas "
                f"en {self.TICKS} ticks\n"
                f"  con  5 % de perdida: {p5:.4f}   <- el umbral lo concedia la estadistica\n"
                f"  con 20 % de perdida: {p20:.4f}   <- {p20 / max(p5, 1e-9):.0f}x de potencia\n"
                f"  el panel dijo ~0,8 al 20 % y NO se reproduce; la enmienda\n"
                f"  vale igual, su cifra no"
            )
        assert p5 < 0.02, "al 5 % el criterio sí tendría potencia y el panel se equivocó"
        # **El «~0,8» del panel no se reproduce**, y el número correcto sigue
        # dando la razón a la enmienda: la probabilidad sube de 0,0020 a 0,3085,
        # o sea **154×** de potencia. Al 20 % el banco decide en tres corridas,
        # no en una; al 5 % harían falta ~500. La enmienda vale, su cifra no.
        assert p20 > 0.25
        assert p20 / max(p5, 1e-9) > 50


class TestC8:
    """**Criterio C8 de la Fase 13**, reescrito por el panel.

    La v1 declaraba `socket` como cuarta frontera de L0 y lo verificaba con la
    técnica de `sys.modules`. Es inimplementable en sus dos lecturas, y la
    primera mitad de este banco lo **ejecuta** en vez de argumentarlo.
    """

    LLAMADAS_PROHIBIDAS = frozenset(
        {"socket", "bind", "connect", "sendto", "recvfrom", "recv", "send", "listen", "accept"}
    )

    def test_asyncio_arrastra_socket_y_por_eso_el_enunciado_viejo_no_valia(self, capsys) -> None:
        """**La demostración de que C8 tenía que reescribirse.**

        No es un test del motor: es la prueba de que la forma de verificación
        del proyecto no puede separar aquí, para que nadie vuelva a proponerla.
        """

        def carga(modulo: str) -> bool:
            r = subprocess.run(
                [sys.executable, "-c", f"import sys, {modulo}; print('socket' in sys.modules)"],
                capture_output=True,
                text=True,
                check=True,
            )
            return r.stdout.strip() == "True"

        por_asyncio = carga("asyncio")
        por_assets = carga("engine.assets")
        por_net = carga("engine.net")
        control = carga("engine.ecs")
        with capsys.disabled():
            print(
                f"\nC8/por que se reescribio - socket en sys.modules tras importar:\n"
                f"  asyncio        {por_asyncio}   <- y la Constitucion 3 exige asyncio\n"
                f"  engine.assets  {por_assets}   <- ya pasa hoy en el repositorio\n"
                f"  engine.net     {por_net}\n"
                f"  engine.ecs     {control}   <- control: la fuga no es general"
            )
        assert por_asyncio, "si asyncio no arrastrara socket, el enunciado viejo valdría"
        assert por_assets, "el repositorio ya lo hace hoy"
        assert not control, "la fuga es de asyncio, no de todo el motor"

    def test_solo_la_frontera_llama_al_socket(self) -> None:
        """**El criterio C8, mitad (b).** Por AST y no por expresiones
        regulares: un `re.sub` encuentra la palabra dentro de un comentario y un
        `grep` no distingue una llamada de una mención."""
        culpables = []
        for ruta in sorted(PAQUETE.rglob("*.py")):
            if ruta.name == FRONTERA:
                continue
            arbol = ast.parse(ruta.read_text(encoding="utf8"), filename=str(ruta))
            for nodo in ast.walk(arbol):
                if isinstance(nodo, ast.Call):
                    f = nodo.func
                    nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                    if nombre in self.LLAMADAS_PROHIBIDAS and _menciona_socket(nodo):
                        culpables.append(f"{ruta.name}:{nodo.lineno} {nombre}()")
                if isinstance(nodo, ast.Import):
                    culpables += [
                        f"{ruta.name}:{nodo.lineno} import {a.name}"
                        for a in nodo.names
                        if a.name.split(".")[0] == "socket"
                    ]
                if isinstance(nodo, ast.ImportFrom) and (nodo.module or "").split(".")[0] == (
                    "socket"
                ):
                    culpables.append(f"{ruta.name}:{nodo.lineno} from socket import ...")
        assert not culpables, (
            f"módulos de engine.net fuera de {FRONTERA} tocan el socket: {culpables}. "
            f"La frontera es de USO, no de import: mover el socket exige moverlo a "
            f"{FRONTERA} o declarar otra frontera en el banco"
        )

    def test_el_sabotaje_declarado_se_caza(self, tmp_path) -> None:
        """Sin esto, la mitad (b) sería un test que pasa porque no hay nada que
        encontrar. Se inyecta la llamada en un módulo L2 de mentira y se
        comprueba que el detector la ve."""
        falso = tmp_path / "protocolo_saboteado.py"
        falso.write_text(
            "import socket\n\n\ndef abrir():\n    return socket.socket()\n", encoding="utf8"
        )
        arbol = ast.parse(falso.read_text(encoding="utf8"))
        encontrados = [
            n
            for n in ast.walk(arbol)
            if isinstance(n, ast.Import) and any(a.name == "socket" for a in n.names)
        ]
        llamadas = [
            n
            for n in ast.walk(arbol)
            if isinstance(n, ast.Call) and _menciona_socket(n) and _nombre(n.func) == "socket"
        ]
        assert encontrados and llamadas, "el detector no caza el sabotaje declarado"

    def test_la_frontera_existe_y_es_la_unica(self) -> None:
        frontera = PAQUETE / FRONTERA
        assert frontera.is_file(), f"{FRONTERA} es la frontera declarada y no existe"
        fuente = frontera.read_text(encoding="utf8")
        assert "import socket" in fuente, "la frontera no importa el socket: ¿se movió?"


def _nombre(func) -> str | None:
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)


def _menciona_socket(nodo: ast.Call) -> bool:
    """¿La llamada cuelga de algo llamado `socket`?

    Sin esta comprobación, `self._socket.send(...)` y `link.send(...)` serían
    indistinguibles y el criterio marcaría como frontera cualquier `send` del
    paquete — que es la mitad de sus métodos.
    """
    f = nodo.func
    if isinstance(f, ast.Attribute):
        base = f.value
        while isinstance(base, ast.Attribute):
            base = base.value
        return isinstance(base, ast.Name) and "socket" in base.id.lower()
    return isinstance(f, ast.Name) and "socket" in f.id.lower()


class TestNet6DatagramaQueNoCabe:
    """NET-6 de la Fase 13, sin arbitrar hasta el lote de la Fase 19.

    En Windows, `recvfrom` con un buffer más pequeño que el datagrama **lanza**
    `WSAEMSGSIZE` en vez de truncar. El bucle lo trataba como «el otro extremo no
    está» y **salía**, así que un solo datagrama gordo —legítimo o no— partía el
    drenaje y desaparecía sin dejar contador.

    Medido con sockets reales, cinco datagramas con uno grande en medio: se
    entregaban **2 + 2 + 0** en tres bombas. Hoy, **4 + 0 + 0**.
    """

    def test_un_datagrama_grande_no_corta_el_drenaje(self) -> None:
        import socket as _socket
        import time

        from engine.net.udp import RECV_BUFFER, UdpLink

        recibidos: list[int] = []
        link = UdpLink(("127.0.0.1", 0))
        link.bind("yo", lambda _src, d: recibidos.append(len(d)))
        puerto = link._socket.getsockname()[1]
        emisor = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
        try:
            for carga in (
                b"a" * 100,
                b"b" * 100,
                b"X" * (RECV_BUFFER + 500),
                b"c" * 100,
                b"d" * 100,
            ):
                emisor.sendto(carga, ("127.0.0.1", puerto))
            time.sleep(0.2)

            entregados = link.pump(tick=1)
            assert entregados == 4, (
                f"la primera bomba entregó {entregados} de 4: el datagrama grande "
                "cortó el drenaje y los de detrás esperan al frame siguiente"
            )
            assert recibidos == [100, 100, 100, 100]
            assert link.sobredimensionados == 1, (
                "el datagrama grande se perdió sin contador: un cliente que manda "
                "de más desaparece del tráfico sin dejar rastro"
            )
        finally:
            link.close()
            emisor.close()
