"""Banco del subsistema 45b de la Fase 13 — el mapa de identidad red↔local.

Aquí vive el **criterio C1**, reescrito por el panel de la fase. El enunciado de
la v1 lo aprobaba su propio sabotaje con nota perfecta, y las razones están en
`TestC1` porque son parte del criterio: `EntityAllocator` usa generaciones
saturantes y **retira** el slot al agotarlas, así que el entero de entidad jamás
se repite dentro de un proceso y «usarlo como identidad de red» daba 0
colisiones — exactamente el umbral que el criterio exigía.

El sabotaje que sí rompe es el **índice crudo de 32 bits**, que es lo único que
de verdad se recicla.
"""

import subprocess
import sys
import textwrap

import numpy as np
import pytest

from engine.ecs import World, component, f32
from engine.net import MAX_NET_ID, NetIdExhausted, NetIdRegistry, NetIdStatus

#: Los parámetros que C1 declara. Son parte del criterio: con menos despawn por
#: tick el índice se recicla menos y el sabotaje deja de separar.
C1_ENTIDADES = 10_000
C1_TICKS = 300
C1_ROTACION = 200


@component
class Marca:
    valor: f32


class TestRegistro:
    """La mecánica: enlazar, retirar y contestar."""

    def test_los_netid_empiezan_en_uno(self) -> None:
        """El 0 está reservado para «ninguno»: es lo que dejan los huecos de las
        tablas densas, y sin reservarlo un slot sin enlazar y el primer
        identificador de la partida serían indistinguibles."""
        w = World()
        r = NetIdRegistry()
        e = w.spawn(Marca(valor=1.0))
        nuevos, retirados = r.sync(np.array([e], dtype=np.int64))
        assert nuevos.tolist() == [1] and retirados.size == 0
        assert r.net_id_of(e) == 1 and r.entity_of(1) == e

    def test_sync_es_idempotente(self) -> None:
        """El servidor lo llama una vez por tick sobre un mundo que casi no
        cambia: si emitiera en cada llamada, el contador se agotaría en minutos
        en vez de en días."""
        w = World()
        r = NetIdRegistry()
        ents = np.array([w.spawn(Marca(valor=float(i))) for i in range(50)], dtype=np.int64)
        primera, _ = r.sync(ents)
        assert primera.size == 50
        for _ in range(10):
            nuevos, retirados = r.sync(ents)
            assert nuevos.size == 0 and retirados.size == 0
        assert r.next_net_id == 51

    def test_un_despawn_retira_su_netid(self) -> None:
        w = World()
        r = NetIdRegistry()
        ents = [w.spawn(Marca(valor=float(i))) for i in range(10)]
        r.sync(np.array(ents, dtype=np.int64))
        muerto = r.net_id_of(ents[3])
        w.despawn(ents[3])
        _, retirados = r.sync(np.array([e for e in ents if e != ents[3]], dtype=np.int64))
        assert retirados.tolist() == [muerto]
        assert r.status(muerto) is NetIdStatus.RETIRED
        assert r.entity_of(muerto) is None

    def test_un_indice_reciclado_en_el_mismo_tick_no_se_cuela(self) -> None:
        """**El caso que el `sync` por presencia se dejaría.** Despawn y spawn
        entre dos `sync`: el índice vuelve y la generación no. Sin comparar
        generaciones, el `NetId` viejo seguiría apuntando a un desconocido — que
        es el ABA que el módulo entero existe para evitar."""
        w = World()
        r = NetIdRegistry()
        viejo = w.spawn(Marca(valor=1.0))
        r.sync(np.array([viejo], dtype=np.int64))
        net_viejo = r.net_id_of(viejo)
        w.despawn(viejo)
        nuevo = w.spawn(Marca(valor=2.0))
        assert (nuevo & 0xFFFFFFFF) == (viejo & 0xFFFFFFFF), "el índice tenía que reciclarse"
        assert nuevo != viejo, "el entero de entidad no puede repetirse"
        nuevos, retirados = r.sync(np.array([nuevo], dtype=np.int64))
        assert retirados.tolist() == [net_viejo]
        assert nuevos.size == 1 and nuevos[0] != net_viejo
        assert r.status(net_viejo) is NetIdStatus.RETIRED
        assert r.entity_of(nuevos[0]) == nuevo

    def test_los_tres_estados_cubren_el_espacio(self) -> None:
        w = World()
        r = NetIdRegistry()
        ents = [w.spawn(Marca(valor=float(i))) for i in range(5)]
        r.sync(np.array(ents, dtype=np.int64))
        w.despawn(ents[0])
        r.sync(np.array(ents[1:], dtype=np.int64))
        assert r.status(0) is NetIdStatus.NEVER_ISSUED
        assert r.status(1) is NetIdStatus.RETIRED
        assert r.status(2) is NetIdStatus.LIVE
        assert r.status(999) is NetIdStatus.NEVER_ISSUED

    def test_la_consulta_vectorizada_da_lo_mismo_que_la_escalar(self) -> None:
        """Es la ruta que el interés y el delta recorren por tick, así que no
        puede ser un bucle — y no puede diferir de la escalar."""
        w = World()
        r = NetIdRegistry()
        ents = [w.spawn(Marca(valor=float(i))) for i in range(200)]
        r.sync(np.array(ents, dtype=np.int64))
        w.despawn(ents[7])
        r.sync(np.array([e for i, e in enumerate(ents) if i != 7], dtype=np.int64))
        vector = r.net_ids_of(np.array(ents, dtype=np.int64))
        escalar = np.array([r.net_id_of(e) or 0 for e in ents], dtype=np.int64)
        assert np.array_equal(vector, escalar)
        assert vector[7] == 0, "una entidad muerta no tiene NetId"

    def test_clear_no_reinicia_el_contador(self) -> None:
        """Cambiar de escena no puede hacer que los identificadores vuelvan a
        empezar: un cliente con una orden en vuelo la aplicaría a la entidad que
        heredó su número en el mundo nuevo."""
        w = World()
        r = NetIdRegistry()
        ents = [w.spawn(Marca(valor=float(i))) for i in range(10)]
        r.sync(np.array(ents, dtype=np.int64))
        r.clear()
        assert len(r) == 0
        w2 = World()
        e = w2.spawn(Marca(valor=0.0))
        nuevos, _ = r.sync(np.array([e], dtype=np.int64))
        assert nuevos[0] == 11, "el contador siguió donde estaba"
        assert r.status(3) is NetIdStatus.RETIRED

    def test_agotar_el_contador_lanza_en_vez_de_dar_la_vuelta(self) -> None:
        """El horizonte declarado son 12,4 días a 4.000 emisiones/s. Envolver el
        contador reintroduciría el ABA **en silencio**, que es un límite conocido
        convertido en un fallo que se diagnostica tres semanas después."""
        w = World()
        r = NetIdRegistry()
        r._next = MAX_NET_ID  # el último representable
        ents = np.array([w.spawn(Marca(valor=float(i))) for i in range(3)], dtype=np.int64)
        with pytest.raises(NetIdExhausted, match="ABA"):
            r.sync(ents)


class TestAdopcion:
    """Lo que hace el cliente: adoptar identificadores que llegan por el cable."""

    def test_el_cliente_enlaza_sus_propios_enteros(self) -> None:
        w = World()
        r = NetIdRegistry()
        e = w.spawn(Marca(valor=1.0))
        r.adopt(4242, e)
        assert r.entity_of(4242) == e and r.net_id_of(e) == 4242
        assert r.status(4242) is NetIdStatus.LIVE
        assert r.status(4243) is NetIdStatus.NEVER_ISSUED

    def test_reasignar_un_netid_vivo_se_rechaza(self) -> None:
        """Si el mismo número denota dos entidades, nada falla hasta que el
        jugador ve moverse a quien no era."""
        w = World()
        r = NetIdRegistry()
        a, b = w.spawn(Marca(valor=1.0)), w.spawn(Marca(valor=2.0))
        r.adopt(7, a)
        with pytest.raises(ValueError, match="ya denota"):
            r.adopt(7, b)

    def test_el_cero_se_rechaza(self) -> None:
        w = World()
        r = NetIdRegistry()
        with pytest.raises(ValueError, match="reservado"):
            r.adopt(0, w.spawn(Marca(valor=1.0)))


class TestC1:
    """**Criterio C1 de la Fase 13.** La identidad sobrevive al reciclado.

    El enunciado de la v1 declaraba como sabotaje «usar el entero de entidad del
    ECS como identidad de red». El panel lo ejecutó y dio **0 colisiones**, o sea
    exactamente el umbral: `EntityAllocator` documenta «jamás ABA — el slot que
    agota su generación se retira en lugar de reciclarse», así que el entero no
    puede repetirse dentro de un proceso. Tres jueces del panel lo encontraron
    por separado.

    El sabotaje de verdad es el **índice crudo de 32 bits**, que es lo único que
    se recicla, y es el que este banco ejecuta.
    """

    @staticmethod
    def _partida(identidad):
        """Corre el protocolo de C1 y cuenta colisiones.

        `identidad(entidad) -> int` es el esquema bajo juicio. Una **colisión**
        es un identificador que el observador ya había visto denotando una
        entidad y vuelve denotando otra: es exactamente el fallo que no lanza
        ninguna excepción y mueve el objeto equivocado.
        """
        w = World()
        vivos = list(w.spawn_batch(C1_ENTIDADES, Marca(valor=np.zeros(C1_ENTIDADES, np.float32))))
        visto: dict[int, int] = {}
        colisiones = 0
        for _ in range(C1_TICKS):
            for e in vivos:
                ident = identidad(e)
                anterior = visto.get(ident)
                if anterior is not None and anterior != e:
                    colisiones += 1
                visto[ident] = e
            muertos = vivos[:C1_ROTACION]
            del vivos[:C1_ROTACION]
            for e in muertos:
                w.despawn(e)
            vivos.extend(w.spawn_batch(C1_ROTACION, Marca(valor=np.zeros(C1_ROTACION, np.float32))))
        return colisiones, len(visto)

    def test_el_sabotaje_del_indice_crudo_colisiona(self, capsys) -> None:
        colisiones, distintos = self._partida(lambda e: e & 0xFFFFFFFF)
        with capsys.disabled():
            print(
                f"\nC1/sabotaje - el INDICE crudo de 32 bits\n"
                f"  colisiones {colisiones} · identificadores distintos {distintos}\n"
                f"  ({C1_ENTIDADES} entidades, {C1_TICKS} ticks, "
                f"{C1_ROTACION} despawn+spawn por tick)"
            )
        # `(ticks − 1) × rotación` y no `ticks × rotación`: los 200 que nacen
        # en el último tick no se vuelven a observar, así que su índice
        # reciclado no llega a delatarse. La cuenta exacta importa — un umbral
        # redondeado a «60.000» fallaría sin que nada estuviera roto.
        assert colisiones == (C1_TICKS - 1) * C1_ROTACION, (
            f"el sabotaje solo colisionó {colisiones} veces: si no separa, el criterio no arbitra"
        )

    def test_el_entero_de_entidad_NO_colisiona_y_por_eso_no_servia(self, capsys) -> None:
        """El sabotaje que la v1 declaraba, ejecutado. **No es un test del motor:
        es la prueba de que aquel criterio se aprobaba solo**, y está aquí para
        que nadie vuelva a proponerlo sin ver el número."""
        colisiones, distintos = self._partida(lambda e: e)
        with capsys.disabled():
            print(
                f"\nC1/el sabotaje que la v1 declaraba - entero de entidad completo\n"
                f"  colisiones {colisiones} (el umbral de C1 era «0»)\n"
                f"  identificadores distintos {distintos}"
            )
        assert colisiones == 0, (
            "si el entero de entidad colisionara, el criterio de la v1 habría "
            "arbitrado y esta explicación sobraría"
        )

    def test_el_netid_no_colisiona_y_contesta_los_tres_estados(self, capsys) -> None:
        """El camino correcto, con el protocolo entero de C1."""
        w = World()
        r = NetIdRegistry()
        vivos = list(w.spawn_batch(C1_ENTIDADES, Marca(valor=np.zeros(C1_ENTIDADES, np.float32))))
        r.sync(np.array(vivos, dtype=np.int64))
        visto: dict[int, int] = {}
        colisiones = 0
        reemitidos = 0
        retirados_vistos: set[int] = set()
        for _ in range(C1_TICKS):
            netids = r.net_ids_of(np.array(vivos, dtype=np.int64)).tolist()
            for net, e in zip(netids, vivos, strict=True):
                if net in retirados_vistos:
                    reemitidos += 1
                anterior = visto.get(net)
                if anterior is not None and anterior != e:
                    colisiones += 1
                visto[net] = e
            muertos = vivos[:C1_ROTACION]
            del vivos[:C1_ROTACION]
            for e in muertos:
                w.despawn(e)
            vivos.extend(w.spawn_batch(C1_ROTACION, Marca(valor=np.zeros(C1_ROTACION, np.float32))))
            _, retirados = r.sync(np.array(vivos, dtype=np.int64))
            retirados_vistos.update(int(n) for n in retirados)

        # El oráculo de los tres estados, sobre todo el espacio recorrido.
        estados = {NetIdStatus.LIVE: 0, NetIdStatus.RETIRED: 0, NetIdStatus.NEVER_ISSUED: 0}
        for net in [*visto, 0, r.next_net_id, r.next_net_id + 10_000]:
            estados[r.status(net)] += 1
        with capsys.disabled():
            print(
                f"\nC1 - NetId monotono, {C1_ENTIDADES} entidades, {C1_TICKS} ticks, "
                f"{C1_ROTACION} despawn+spawn/tick\n"
                f"  colisiones {colisiones} · NetId retirados reemitidos {reemitidos}\n"
                f"  emitidos {r.issued} · vivos {len(r)} · "
                f"memoria del mapa {len(r)} entradas (no {len(visto)})\n"
                f"  estados: VIVO {estados[NetIdStatus.LIVE]} · "
                f"RETIRADO {estados[NetIdStatus.RETIRED]} · "
                f"NUNCA_EMITIDO {estados[NetIdStatus.NEVER_ISSUED]}"
            )
        assert colisiones == 0
        assert reemitidos == 0, "un NetId retirado volvió a emitirse: eso es el ABA"
        assert estados[NetIdStatus.NEVER_ISSUED] == 3, "el rango de no emitidos no es exacto"
        # **La memoria va con las entidades vivas, no con la historia.** Guardar
        # los retirados costaría 8 B por cada identificador emitido: a 4.000/s
        # son 32 KB/s, 2,7 GB al día.
        assert len(r) == C1_ENTIDADES
        assert r.issued == C1_ENTIDADES + C1_TICKS * C1_ROTACION


class TestC1CruceDeProceso:
    """**La segunda mitad de C1**: la identidad tiene que cruzar el proceso.

    Dentro de un proceso el entero de entidad es perfecto, y por eso el criterio
    de la v1 no arbitraba. Lo que rompe es que el cliente reconstruye su `World`
    en otro orden y sus enteros locales **no son los del servidor**.
    """

    GUION = textwrap.dedent(
        """
        import json, sys
        import numpy as np
        from engine.ecs import World, component, f32
        from engine.net import NetIdRegistry, NetIdStatus

        @component
        class Marca:
            valor: f32

        cable = json.loads(sys.stdin.read())
        w = World()
        # El cliente crea entidades de relleno primero: sus indices arrancan
        # desplazados y ninguno coincide con los del servidor.
        for _ in range(cable["desfase"]):
            w.spawn(Marca(valor=0.0))
        r = NetIdRegistry()
        locales = {}
        for net in cable["vivos"]:
            e = w.spawn(Marca(valor=float(net)))
            r.adopt(net, e)
            locales[net] = e
        iguales = sum(1 for net, e in locales.items() if e == cable["entidades"][str(net)])
        print(json.dumps({
            "resueltos": sum(1 for net in cable["vivos"] if r.entity_of(net) is not None),
            "enteros_que_coinciden_con_el_servidor": iguales,
            "estado_de_un_retirado": int(r.status(cable["retirado"])),
        }))
        """
    ).strip()

    def test_el_cliente_resuelve_los_netid_con_sus_propios_enteros(self, capsys) -> None:
        w = World()
        r = NetIdRegistry()
        ents = list(w.spawn_batch(500, Marca(valor=np.zeros(500, np.float32))))
        r.sync(np.array(ents, dtype=np.int64))
        for e in ents[:50]:
            w.despawn(e)
        _, retirados = r.sync(np.array(ents[50:], dtype=np.int64))
        vivos = [int(n) for n in r.net_ids_of(np.array(ents[50:], dtype=np.int64))]
        cable = {
            "vivos": vivos,
            "entidades": {str(n): int(e) for n, e in zip(vivos, ents[50:], strict=True)},
            "retirado": int(retirados[0]),
            "desfase": 137,
        }

        import json

        salida = subprocess.run(
            [sys.executable, "-c", self.GUION],
            input=json.dumps(cable),
            capture_output=True,
            text=True,
            check=True,
        )
        cliente = json.loads(salida.stdout)
        with capsys.disabled():
            print(
                f"\nC1/cruce de proceso - {len(vivos)} NetId por el cable\n"
                f"  resueltos por el cliente: {cliente['resueltos']} de {len(vivos)}\n"
                f"  enteros locales que coinciden con los del servidor: "
                f"{cliente['enteros_que_coinciden_con_el_servidor']}\n"
                f"  un NetId retirado, visto por el cliente: "
                f"{NetIdStatus(cliente['estado_de_un_retirado']).name}"
            )
        assert cliente["resueltos"] == len(vivos)
        # **El control sin el que este test no probaría nada.** Si los enteros
        # locales coincidieran, el cliente resolvería igual usando el entero del
        # servidor y el 45b no haría falta.
        assert cliente["enteros_que_coinciden_con_el_servidor"] == 0, (
            "los enteros del cliente coinciden con los del servidor: el banco no "
            "está cruzando ningún proceso de verdad"
        )
        # **RETIRADO, y no NUNCA_EMITIDO.** El cliente jamás vio ese `NetId` —el
        # servidor lo retiró antes de mandar nada—, y aun así contesta bien,
        # porque la monotonía convierte «emitido» en una comparación de rango:
        # cualquier número por debajo de su marca de agua fue emitido alguna vez.
        # Esperar NUNCA_EMITIDO aquí era un error mío de lectura del criterio, y
        # el comportamiento real es más fuerte que el que pedía.
        assert cliente["estado_de_un_retirado"] == int(NetIdStatus.RETIRED), (
            "el cliente tiene que poder decir que ese NetId existió y ya no está, "
            "aunque nunca lo haya visto vivo"
        )


class TestId3UnaEntidadUnNetId:
    """ID-3 de la Fase 13, sin arbitrar hasta que se abrió el lote de la Fase 19.

    La guarda existía **en un solo sentido**: `adopt` rechazaba reasignar un
    `NetId` vivo a otra entidad, pero aceptaba dos `NetId` sobre la **misma**
    entidad. Con eso el registro quedaba incoherente sin que nada fallara —la ida
    con dos entradas, la vuelta con una— y soltar uno de los dos mataba la entidad
    que el otro seguía denotando.
    """

    def test_dos_NetId_sobre_la_misma_entidad_LANZAN(self) -> None:
        r = NetIdRegistry()
        r.adopt(100, 7)
        with pytest.raises(ValueError, match="ya denota el NetId"):
            r.adopt(200, 7)
        assert r.live_net_ids().tolist() == [100]
        assert r.entity_of(200) is None

    def test_readoptar_el_MISMO_par_sigue_siendo_legal(self) -> None:
        """El otro lado: una guarda demasiado estrecha rompería el reenvío de una
        foto completa, donde el cliente vuelve a ver los mismos pares."""
        r = NetIdRegistry()
        r.adopt(100, 7)
        r.adopt(100, 7)
        assert r.entity_of(100) == 7

    def test_tras_soltar_la_entidad_se_puede_reusar(self) -> None:
        """Y el otro: el juego recicla entidades, así que una entidad libre tiene
        que poder adoptar un `NetId` nuevo."""
        r = NetIdRegistry()
        r.adopt(100, 7)
        r.release(np.array([100], dtype=np.uint32))
        r.adopt(200, 7)
        assert r.entity_of(200) == 7 and r.entity_of(100) is None
