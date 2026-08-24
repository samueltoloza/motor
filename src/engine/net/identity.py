"""Subsistema 45b de la Fase 13 — el mapa de identidad red↔local.

El entero de entidad del ECS **no cruza el proceso**. Dentro de un proceso es
perfecto: `EntityAllocator` usa generaciones saturantes y retira el slot en vez
de reciclarlo, así que jamás repite un valor. Pero el servidor y el cliente
tienen cada uno su `World`, sus índices se asignan en otro orden y sus
generaciones cuentan otra historia — el entero 5 del servidor y el 5 del cliente
no denotan lo mismo, y nada falla al confundirlos: se mueve el agente equivocado.

## Por qué el `NetId` es monótono y no se recicla

Reciclar identificadores obliga a resolver el problema ABA: un cliente con lag
manda una orden para el `NetId` 7, que entretanto murió y renació como otra
entidad. Si el 7 se reemite, la orden se aplica a quien no era y **no hay error
que lanzar** — la entidad existe y el campo es válido.

Con un contador monótono ese caso desaparece por construcción, y aparece a
cambio la pregunta que C1 exige responder: qué se contesta cuando llega un
`NetId` que ya no está. La respuesta es de tres valores y **se calcula sin
recordar los muertos**:

    NUNCA_EMITIDO   net_id fuera de [FIRST, próximo)   ← comparación de rango
    VIVO            net_id está enlazado ahora         ← una consulta al dict
    RETIRADO        emitido y no enlazado              ← lo que queda

Esa aritmética importa: guardar el conjunto de retirados costaría 8 B por cada
identificador que la partida haya emitido —a 200 spawn por tick y 20 Hz son
**32 KB/s**, 2,7 GB al día— y el panel de la Fase 13 midió que en 300 ticks se
acumulan **60.000**. Un mapa que crece con la historia no es un mapa: es un
registro de sesión que un servidor de días no puede sostener.

## El ancho, y su horizonte declarado

`NetId` es de **32 bits sin signo** porque C2 le reserva 4 B en el cable, y a
28,4 B por entidad medidos, gastar 8 sería el 28 % del paquete en decir quién es
cada quien.

A 4.000 emisiones por segundo —200 spawn por tick a 20 Hz, el ritmo que C1
declara— el espacio se agota en **12,4 días de partida continua**. Cuando eso
pasa **se lanza**, no se envuelve: dar la vuelta al contador es exactamente el
ABA que este módulo existe para evitar, y hacerlo en silencio convertiría un
límite conocido en un bug de los que se diagnostican tres semanas después. Un
servidor que necesite más vida que eso cambia el ancho a 64 bits y paga los 4 B;
la decisión es suya y este módulo no la toma por él.

## `sync` reconcilia, no engancha

No hay observadores de spawn ni de despawn en `World`, y este módulo **no los
añade**. El servidor pasa el conjunto de entidades vivas de este tick y el
registro deduce qué es nuevo y qué se fue.

Es más robusto que un hook —no depende de que nadie se acuerde de llamarlo— y
es la única forma vectorizable: enganchar a `despawn` obligaría a una llamada de
Python por entidad, que es el patrón cuyo techo la Constitución §4 fija en
**~5.000 entidades**. Aquí se manejan 20.000 por tick.
"""

from __future__ import annotations

from enum import IntEnum

import numpy as np

#: Primer `NetId` emitido. El **0 se reserva** para «ninguno», que es lo que
#: dejan los huecos de las tablas densas: sin reservarlo, un slot sin enlazar y
#: el primer identificador de la partida serían indistinguibles.
FIRST_NET_ID = 1

#: Último `NetId` representable en 32 bits sin signo. Ver el horizonte declarado
#: en la cabecera del módulo.
MAX_NET_ID = (1 << 32) - 1

#: Máscara del índice dentro del entero de entidad, que es
#: `índice (32b) | generación (31b)`. Duplicarla aquí sería tener dos verdades
#: sobre el mismo empaquetado, así que se importa de donde vive.
_INDEX_BITS = 32
_INDEX_MASK = (1 << _INDEX_BITS) - 1


class NetIdStatus(IntEnum):
    """Lo que el servidor contesta sobre un `NetId` que le llega.

    Los tres valores son excluyentes y cubren el espacio entero: no existe un
    cuarto caso, y esa es la propiedad que C1 mide.
    """

    NEVER_ISSUED = 0
    LIVE = 1
    RETIRED = 2


class NetIdExhausted(RuntimeError):
    """El contador llegó a `MAX_NET_ID`. Ver el horizonte declarado."""


class NetIdRegistry:
    """Enlaza entidades locales con identificadores de red monótonos.

    Un registro por `World`. El servidor tiene el suyo y **emite**; el cliente
    tiene el suyo y **adopta** los que llegan por el cable, que es la asimetría
    que hace que la identidad cruce el proceso.
    """

    __slots__ = ("_capacity", "_entity_by_net", "_gen_by_index", "_net_by_index", "_next", "issued")

    def __init__(self, *, capacity: int = 1024) -> None:
        capacity = max(int(capacity), 1)
        self._capacity = capacity
        # Indexados por el ÍNDICE del ECS, que es denso. Un dict entidad→netid
        # obligaría a un bucle de Python por entidad y por tick.
        self._net_by_index = np.zeros(capacity, dtype=np.int64)
        # La generación del enlace, sin la cual un slot reciclado se leería como
        # la misma entidad de antes: el índice vuelve, la generación no.
        self._gen_by_index = np.full(capacity, -1, dtype=np.int64)
        #: Solo los VIVOS. Los retirados se borran, y por eso la memoria va con
        #: las entidades y no con la historia.
        self._entity_by_net: dict[int, int] = {}
        self._next = FIRST_NET_ID
        self.issued = 0

    # -- consulta ----------------------------------------------------------

    def __len__(self) -> int:
        """Cuántos `NetId` están vivos ahora."""
        return len(self._entity_by_net)

    @property
    def next_net_id(self) -> int:
        """El próximo que se emitirá. Es la frontera de NUNCA_EMITIDO."""
        return self._next

    def status(self, net_id: int) -> NetIdStatus:
        """Qué es este `NetId`. **O(1) y sin recordar a los muertos.**"""
        net_id = int(net_id)
        if net_id < FIRST_NET_ID or net_id >= self._next:
            return NetIdStatus.NEVER_ISSUED
        if net_id in self._entity_by_net:
            return NetIdStatus.LIVE
        return NetIdStatus.RETIRED

    def entity_of(self, net_id: int) -> int | None:
        """La entidad local que denota, o `None` si no está viva."""
        return self._entity_by_net.get(int(net_id))

    def net_id_of(self, entity: int) -> int | None:
        """El `NetId` de una entidad local, o `None` si no está enlazada."""
        index = int(entity) & _INDEX_MASK
        if index >= self._capacity:
            return None
        if self._gen_by_index[index] != (int(entity) >> _INDEX_BITS):
            return None
        net = int(self._net_by_index[index])
        return net or None

    def net_ids_of(self, entities: np.ndarray) -> np.ndarray:
        """Vectorizado: `(n,)` entidades → `(n,)` `NetId`, con **0 donde no hay
        enlace**. Es el camino que el interés y el delta recorren por tick, así
        que no puede ser un bucle."""
        ent = np.asarray(entities, dtype=np.int64)
        out = np.zeros(ent.size, dtype=np.int64)
        if ent.size == 0:
            return out
        index = ent & _INDEX_MASK
        dentro = index < self._capacity
        idx = index[dentro]
        casa = self._gen_by_index[idx] == (ent[dentro] >> _INDEX_BITS)
        parcial = np.where(casa, self._net_by_index[idx], 0)
        out[dentro] = parcial
        return out

    def live_net_ids(self) -> np.ndarray:
        """Los `NetId` enlazados ahora. Acotado por lo vivo, no por la historia."""
        return np.fromiter(self._entity_by_net, dtype=np.int64, count=len(self._entity_by_net))

    def net_ids_to_entities(self, net_ids: np.ndarray) -> np.ndarray:
        """`(n,)` `NetId` → `(n,)` entidades locales, con **−1** donde no hay.

        El camino inverso de `net_ids_of`, y el que recorre el cliente al aplicar
        un paquete. El −1 es explícito y no un 0: el 0 es una entidad legítima
        —índice 0, generación 0— y confundirlos escribiría el estado ajeno
        encima de la primera entidad del mundo sin que nada fallara.
        """
        ids = np.asarray(net_ids, dtype=np.int64).reshape(-1)
        out = np.full(ids.size, -1, dtype=np.int64)
        # Bucle sobre el PAQUETE, no sobre el mundo: un delta trae centenares de
        # entidades, no las 20.000. Vectorizarlo exigiría un array indexado por
        # `NetId`, que crece con la historia y no con lo vivo — justo lo que este
        # módulo evita.
        buscar = self._entity_by_net.get
        for i, net in enumerate(ids.tolist()):
            e = buscar(int(net))
            if e is not None:
                out[i] = e
        return out

    # -- mando -------------------------------------------------------------

    def release(self, net_ids) -> None:
        """Suelta el enlace de estos `NetId`. **Se pueden volver a adoptar.**

        Es lo que hace el cliente cuando el servidor le dice que unas entidades
        ya no están en su interés. Y el matiz de que se puedan readoptar costó un
        corruptor: la primera versión llamaba a esto `retire` y **prohibía
        readoptar para siempre**, así que una entidad que salía del radio y
        **volvía a entrar** —o sea exactamente el ahorro que el 47 y el 48
        declaran como su razón de ser— lanzaba `ValueError` desde `adopt`, y esa
        excepción subía por el `pump` del tick y paraba al servidor entero.

        La guarda era invención mía y estaba en la capa equivocada. El ABA que
        preocupa —que una orden en vuelo aterrice sobre otra entidad— **lo evita
        el emisor**: `sync` reparte de un contador monótono y jamás reemite. Un
        receptor que rehúsa readoptar no añade seguridad ninguna y rompe el caso
        normal.

        Lo que sí sigue prohibido, y es la comprobación que de verdad protege, es
        atar un `NetId` que ahora mismo denota a **otra** entidad. Eso lo mira
        `adopt`.
        """
        for net in np.asarray(net_ids, dtype=np.int64).reshape(-1).tolist():
            entity = self._entity_by_net.pop(int(net), None)
            if entity is None:
                continue
            index = int(entity) & _INDEX_MASK
            if index < self._capacity and self._net_by_index[index] == int(net):
                self._net_by_index[index] = 0
                self._gen_by_index[index] = -1

    def sync(self, entities: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Reconcilia con el conjunto de entidades vivas de este tick.

        Devuelve `(net_ids_nuevos, net_ids_retirados)`, los dos `(k,)` int64 y
        en el orden en que se descubrieron. Llamarlo dos veces con el mismo
        conjunto no emite nada: es idempotente, y tiene que serlo porque el
        servidor lo llama una vez por tick sobre un mundo que casi no cambia.
        """
        ent = np.asarray(entities, dtype=np.int64).reshape(-1)
        index = ent & _INDEX_MASK
        gen = ent >> _INDEX_BITS
        if ent.size and int(index.max()) >= self._capacity:
            self._grow(int(index.max()) + 1)

        # Presencia por índice. Un array booleano del tamaño de la capacidad y
        # no un `set`: el conjunto vivo son 20.000 entidades por tick, y
        # `in` sobre un set de Python es una llamada por entidad.
        presente = np.zeros(self._capacity, dtype=bool)
        gen_ahora = np.full(self._capacity, -1, dtype=np.int64)
        if ent.size:
            presente[index] = True
            gen_ahora[index] = gen

        enlazado = self._net_by_index != 0
        # Se retira lo que estaba enlazado y ya no está, **y también** lo que
        # sigue presente con OTRA generación: eso no es la misma entidad, es un
        # índice reciclado. Sin esta segunda mitad, un despawn y un spawn en el
        # mismo tick pasarían desapercibidos y el `NetId` viejo seguiría
        # apuntando a un desconocido — que es justo el ABA que el módulo evita.
        muerto = enlazado & (~presente | (gen_ahora != self._gen_by_index))
        idx_muerto = np.flatnonzero(muerto)
        retirados = self._net_by_index[idx_muerto].copy()
        if idx_muerto.size:
            for net in retirados.tolist():
                self._entity_by_net.pop(int(net), None)
            self._net_by_index[idx_muerto] = 0
            self._gen_by_index[idx_muerto] = -1

        sin_enlace = np.flatnonzero(presente & (self._net_by_index == 0))
        nuevos = np.zeros(sin_enlace.size, dtype=np.int64)
        if sin_enlace.size:
            fin = self._next + sin_enlace.size
            if fin - 1 > MAX_NET_ID:
                raise NetIdExhausted(
                    f"el contador de NetId llega a {fin - 1} y el máximo de 32 bits es "
                    f"{MAX_NET_ID}. Dar la vuelta reemitiría identificadores y "
                    f"reintroduciría el ABA que este módulo evita; el ancho se sube a "
                    f"64 bits o la partida se corta."
                )
            nuevos = np.arange(self._next, fin, dtype=np.int64)
            self._net_by_index[sin_enlace] = nuevos
            self._gen_by_index[sin_enlace] = gen_ahora[sin_enlace]
            entity_by_index = np.zeros(self._capacity, dtype=np.int64)
            entity_by_index[index] = ent
            for net, e in zip(nuevos.tolist(), entity_by_index[sin_enlace].tolist(), strict=True):
                self._entity_by_net[int(net)] = int(e)
            self._next = fin
            self.issued += int(sin_enlace.size)
        return nuevos, retirados

    def adopt(self, net_id: int, entity: int) -> None:
        """Enlaza un `NetId` que **llegó por el cable** a una entidad local.

        Es lo que hace el cliente, y por eso no toca el contador: el cliente no
        emite. Adoptar un `NetId` retirado se rechaza — si el servidor lo retiró
        y el cliente lo revive, los dos dejan de hablar de lo mismo y nada falla
        hasta que el jugador ve moverse a quien no era.
        """
        net_id = int(net_id)
        if net_id < FIRST_NET_ID:
            raise ValueError(f"NetId {net_id}: el 0 está reservado para «ninguno»")
        # **No se rehúsa readoptar un `NetId` que ya no está enlazado.** Ver
        # `release`: esa guarda estaba en la capa equivocada y era un corruptor.
        vivo = self._entity_by_net.get(net_id)
        if vivo is not None and vivo != int(entity):
            raise ValueError(
                f"NetId {net_id} ya denota la entidad {vivo}; reasignarlo movería "
                f"el objeto equivocado sin que nada falle"
            )
        index = int(entity) & _INDEX_MASK
        if index >= self._capacity:
            self._grow(index + 1)
        # **Y la guarda simétrica: una entidad no puede denotar dos `NetId`.**
        # La había en un solo sentido, y con eso el registro quedaba incoherente
        # sin que nada fallara: medido, `adopt(100, 7)` seguido de `adopt(200, 7)`
        # dejaba la ida con **dos** entradas —`entity_of(100) == entity_of(200) == 7`
        # y `live_net_ids() == [100, 200]`— y la vuelta con una sola. Soltar uno
        # de los dos mataba la entidad que el otro seguía denotando, y a partir de
        # ahí las escrituras iban a una entidad muerta.
        #
        # Hallazgo ID-3 de la Fase 13, sin arbitrar hasta que se abrió el lote.
        previo = int(self._net_by_index[index]) if index < self._capacity else 0
        if previo and previo != net_id and self._entity_by_net.get(previo) == int(entity):
            raise ValueError(
                f"la entidad {entity} ya denota el NetId {previo}; adoptar "
                f"{net_id} sobre ella dejaría el registro incoherente —dos NetId "
                f"vivos y una sola vuelta— y soltar uno mataría al otro"
            )
        self._net_by_index[index] = net_id
        self._gen_by_index[index] = int(entity) >> _INDEX_BITS
        self._entity_by_net[net_id] = int(entity)
        # El contador del cliente avanza por delante de lo adoptado para que su
        # `status` siga contestando NUNCA_EMITIDO a lo que no ha visto.
        if net_id >= self._next:
            self._next = net_id + 1
            self.issued += 1

    def clear(self) -> None:
        """Vacía el registro **sin reiniciar el contador**.

        Cambiar de escena no puede hacer que los identificadores vuelvan a
        empezar: un cliente con una orden en vuelo la aplicaría a la entidad que
        heredó su número en el mundo nuevo.
        """
        self._net_by_index[:] = 0
        self._gen_by_index[:] = -1
        self._entity_by_net.clear()

    # -- interno -----------------------------------------------------------

    def _grow(self, needed: int) -> None:
        nueva = max(self._capacity * 2, needed)
        net = np.zeros(nueva, dtype=np.int64)
        gen = np.full(nueva, -1, dtype=np.int64)
        net[: self._capacity] = self._net_by_index
        gen[: self._capacity] = self._gen_by_index
        self._net_by_index = net
        self._gen_by_index = gen
        self._capacity = nueva
