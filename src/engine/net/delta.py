"""Subsistema 48 de la Fase 13 — la replicación delta.

Manda solo lo que cambió desde **la última foto que el cliente reconoció**. Las
tres palabras que importan son «que el cliente reconoció», y el panel las midió:
contra la última **enviada**, una sola pérdida deja al cliente descolgado para
siempre — 300 ticks y **0 paquetes aplicados**, sin que ninguno de los dos
extremos vea un error.

## Por qué la base es la reconocida y no la última

Un delta es una instrucción relativa: «suma esto a lo que ya tienes». Si el
servidor lo calcula contra un estado que el cliente no llegó a recibir, el
cliente no tiene con qué resolverlo. Y como el paquete siguiente se basa en el
que tampoco pudo aplicar, **no vuelve a engancharse**.

Con la base reconocida —que el mapa de acuses del subsistema 46 dice en cada
paquete— el cliente siempre la tiene por construcción, así que una pérdida se
recupera en el tick siguiente. Medido en C6: **242 de 300 paquetes aplicados con
un 20 % de pérdida, y ninguno dejó al cliente en otro estado**.

## Las bajas van explícitas

Una entidad que sale del interés de un cliente **no cambia**, así que un delta
que solo mande cambios no la menciona nunca y se queda en el mundo del cliente
para siempre: un fantasma parado que ningún error nombra. Por eso el formato de
cable subió a la versión 2 con su lista de bajas.

## Lo que el delta ahorra, y lo que no

El panel derribó el C3 del diseño v1 midiendo que **en la colonia cambia el
71,7 % de las entidades por tick** y el delta pesa el **93,1 %** del paquete
completo. Ese es el régimen real de esta escena: casi todo se mueve.

El ahorro grande no está en los campos que no cambian, está en **las entidades
que entran y salen del interés**: un cliente que ve 618 entidades y del que 40
cambian de vecindario manda 40 altas y 40 bajas en vez de 618 filas. Por eso el
delta se calcula contra el conjunto que el cliente **veía**, no contra el mundo.

## La memoria va con el vuelo, no con la partida

Se guardan las fotos enviadas y aún no reconocidas. En cuanto el cliente acusa
una, todas las anteriores se tiran: lo que queda acotado es el número de ticks en
vuelo, que es la latencia, no la duración de la sesión. Sin esa poda, un servidor
de una hora guarda 72.000 fotos por cliente.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from engine.net.wire import WireSchema

_log = logging.getLogger("motor.net.delta")

#: Fotos enviadas que se conservan como mucho. A 20 Hz son 4 segundos de vuelo:
#: un cliente que no acuse nada en ese tiempo se ha ido, y el plazo del servidor
#: (45) lo dará por ido a los 5. Sin techo, un cliente que calle y no se
#: desconecte hace crecer esto sin fin.
MAX_PENDING = 80

#: **Techo de la tabla inversa, en OCTETOS.** Por encima se cae al
#: emparejamiento por ordenación, que es el **oráculo declarado** de este camino:
#: mismos bytes, `n log n`, memoria del tamaño de la base.
#:
#: Lo que acota es memoria, así que el techo va en memoria. La primera versión de
#: este arreglo lo puso como un **cociente** —«el tramo no puede pasar de 8 veces
#: las filas»— con la justificación de que «en el producto el tramo es ~1,0× las
#: filas porque las entidades de un cliente se emiten juntas». **Las dos cosas
#: eran falsas y la revisión adversarial las midió:**
#:
#: - El tramo real de un cliente de la colonia es **32,6× las filas** (p05 30,4,
#:   p95 55,4 sobre 1.500 bases). Nada correlaciona el `NetId` con la posición:
#:   un cliente ve ~610 de 20.000 entidades **repartidas por todo el mundo**, así
#:   que su tramo es prácticamente el rango entero de `NetId`.
#: - Con el techo por cociente, el **100 %** de las bases del producto caía al
#:   oráculo —confirmado desde dentro del codificador en `m53` (500 de 500) y
#:   `m57` (3.160 de 3.160)—, o sea que aquel arreglo **apagaba la tabla densa de
#:   la Fase 16 para todos los clientes** sin decirlo.
#: - Y el cociente no predice el intercambio: medido de factor 1 a 32, el coste
#:   relativo se queda plano en **1,02–1,03**. Lo que manda es `n`.
#:
#: El número, derivado y no inventado: a escala normativa la tabla mide
#: **159.568–159.960 B** (el rango de `NetId` del mundo, 20.000 × 8 B), y el caso
#: patológico que motivó el frente —600 vivas de un millón vistas— pide
#: **8.000.000 B**. `524.288` deja **3,28× de margen** sobre el producto y acota
#: un servidor de 50 clientes en 25 MB en vez de los 400 MB que el defecto
#: permitía. Con el techo puesto, **0 % de las bases del producto cae al oráculo**.
#: **Cada cuántos `encode` se comprueba que `modified` está alineado.**
#:
#: El subsistema 56 sustituye «¿cambió esta fila?» por la lectura de un entero
#: que escribe el juego. Si ese array llega **desalineado por orden** —mismo
#: tamaño, otro orden— el codificador manda el conjunto equivocado y **no pasa
#: nada visible**: mismos bytes, ninguna excepción, ningún contador. Medido en la
#: Fase 19 con 1.000 entidades y la mitad cambiando: **el 25,7 % de las entidades
#: le quedan mal al cliente**, y así se queda.
#:
#: La comprobación completa existe desde la Fase 16 (`verify=True`) y **estaba
#: apagada por omisión**, que es lo mismo que no tenerla: nadie enciende un modo
#: de diagnóstico antes de tener el defecto. Muestrear la deja encendida siempre
#: por **1/64 del coste** —el trabajo que el 56 vino a quitar se paga una vez de
#: cada 64— y una desalineación aparece dentro de los primeros 64 envíos: a 20 Hz
#: y 50 clientes, en menos de un tick.
VERIFY_EVERY = 64

#: Cada cuántos envíos se **reintenta** tras apagar el marcado. Sin reintento, un
#: solo tick raro dejaba el 56 apagado el resto de la sesión, y quedarse apagado
#: cuesta **+38,6 %** en la ruta de codificación —medido— a cambio de nada si el
#: apagón fue un falso positivo.
RETRY_EVERY = VERIFY_EVERY * 16

MAX_TABLE_BYTES = 524_288

#: Octetos por entrada de la tabla. `int64` porque guarda índices de fila y −1.
TABLE_ENTRY_BYTES = 8


def removed_by_marking(base_net_ids: np.ndarray, base_row: np.ndarray) -> np.ndarray:
    """Los `NetId` de la base que ya no están. **Sin volver a buscar nada.**

    `base_row` son las filas de la base que siguen vivas, y `_diff` ya las tiene
    calculadas para comparar columnas: marcar y negar es O(n) sin una sola
    comparación de claves.

    El orden de salida es el **de almacenamiento de la base**, no el ascendente,
    y eso no es un detalle: los `NetId` de baja viajan en el paquete en ese
    orden, así que cambiarlo cambiaría los bytes que salen al cable.
    """
    still_there = np.zeros(base_net_ids.size, dtype=bool)
    still_there[base_row] = True
    return base_net_ids[~still_there]


def removed_by_scan(base_net_ids: np.ndarray, net_ids: np.ndarray) -> np.ndarray:
    """**El camino anterior, conservado como brazo de referencia.**

    Contestaba la misma pregunta con `np.isin`, que ordena los dos conjuntos
    enteros — para responder algo que `_diff` ya tenía resuelto tres líneas más
    arriba.

    Vive aquí y no en el banco por la misma razón que `visible_all` vive en
    `engine.net.interest`: **un criterio no puede reescribir la función que
    juzga.** Es el brazo A del banco del subsistema 52a y el oráculo de
    corrección de `removed_by_marking`, así que no se borra.
    """
    return base_net_ids[~np.isin(base_net_ids, net_ids, assume_unique=False)]


@dataclass(slots=True)
class _Snapshot:
    """Lo que se le mandó a un cliente en un tick, para poder restarlo luego."""

    net_ids: np.ndarray
    columns: dict[str, np.ndarray]


@dataclass(slots=True)
class DeltaStats:
    """Lo que el delta hizo. Es el instrumento de C3 y C10."""

    baselines: int = 0
    deltas: int = 0
    bytes_full: int = 0
    bytes_sent: int = 0
    entities_full: int = 0
    entities_sent: int = 0
    removed: int = 0
    dropped_bases: int = 0
    #: Entidades en las que el conjunto por marcado y el conjunto por columnas
    #: discrepan, con `verify=True`. **Si esto no es cero, `modified` esta
    #: desalineado** y el cliente esta divergiendo en silencio.
    marking_mismatches: int = 0
    #: Veces que el modo de verificacion corrio. Va al lado del anterior porque
    #: cero discrepancias con cero comprobaciones no dice nada.
    marking_checks: int = 0
    #: Veces que se **apago** el marcado por llegar desalineado. Si no es cero, el
    #: juego tiene un defecto de orden de fase y el codificador esta pagando el
    #: coste que el 56 vino a quitar.
    marking_disabled: int = 0
    #: Veces que el marcado se **reactivó** tras un apagón. Va al lado del
    #: anterior: `disabled` sin `restored` no dice si el juego lo arregló.
    marking_restored: int = 0
    #: Veces que el delta salió más caro que la foto y se mandó la foto. Si esto
    #: crece, o el cliente acusa mal o el interés le está cambiando entero cada
    #: tick — las dos cosas hay que mirarlas, y ninguna se ve sin el contador.
    fallbacks: int = 0

    @property
    def ratio(self) -> float:
        """Bytes mandados contra los que costaría mandarlo todo. **El número de
        C3.** Sin bytes enviados es 0, que es distinto de «no se ahorró nada»."""
        return self.bytes_sent / self.bytes_full if self.bytes_full else 0.0


class DeltaEncoder:
    """Un codificador por cliente. Sabe qué le mandó y qué le reconoció.

    No conoce el transporte: quien lo usa le dice qué tick reconoció el cliente,
    y eso sale del mapa de acuses del subsistema 46. Separarlos es lo que permite
    medir C3 sin abrir un puerto.
    """

    __slots__ = (
        "_inverse",
        "_marking_broken",
        "_pairing",
        "_pending",
        "_removed_of",
        "_since_last_check",
        "_verify",
        "schema",
        "stats",
    )

    def __init__(
        self,
        schema: WireSchema,
        *,
        scan_removals: bool = False,
        verify: bool = False,
        pairing: str = "table",
    ) -> None:
        self.schema = schema
        #: `tick -> foto enviada`. Se poda al reconocer. Ver la cabecera.
        self._pending: dict[int, _Snapshot] = {}
        self.stats = DeltaStats()
        #: **La costura del banco del 52a, y es una sola línea a propósito.**
        #: Con `scan_removals=True` el codificador vuelve al camino de `np.isin`.
        #: Existe para que el cociente pareado mida **el producto con una línea
        #: cambiada** en vez de un producto contra una maqueta escrita en el
        #: test, que es el modo de fallo dominante que la Fase 14 arregla.
        self._removed_of = removed_by_scan if scan_removals else None
        #: **El modo de verificacion del marcado** (P3 de la Fase 16). Calcula
        #: TAMBIEN el conjunto por columnas y cuenta en cuantas entidades
        #: discrepan. Apagado por defecto porque duplica el trabajo que el 56
        #: existe para quitar; encendido es la unica forma de cazar un `modified`
        #: **desalineado por orden**, que la revision de la Fase 15 midio como
        #: silencioso: mismo tamano, mismos bytes, ni excepcion ni contador, y el
        #: 66,5 % del conjunto enviado equivocado.
        #:
        #: Validar la forma NO sirve: la desalineacion por tamano ya revienta con
        #: `IndexError`, asi que aporta 0 de 1 casos nuevos.
        self._verify = bool(verify)
        #: Cuántos `encode` van desde la última comprobación muestreada.
        #: **Arranca desfasado** por codificador. Si todos empezaran en cero, los
        #: 50 clientes de una partida comprobarían en el mismo tick —un pico de
        #: coste sincronizado— y la primera comprobación de todos llegaría a los
        #: 3,25 s. Desfasados, la primera llega en el tick 2.
        self._since_last_check = id(self) // 16 % VERIFY_EVERY
        #: **Se apagó el marcado porque llegó desalineado.** A partir de aquí el
        #: codificador compara columnas: más lento y **correcto**. Es deliberado
        #: que no lance: un `modified` mal alineado es un defecto del juego que lo
        #: produce, no entrada hostil, y tirar el servidor de un jugador por un
        #: error de programación de otro no arregla nada. Lo que no puede pasar es
        #: **seguir mandando estado erróneo en silencio**, que es lo que pasaba.
        self._marking_broken = False
        #: Cómo se empareja `NetId` con fila de la base (Fase 16, U2).
        #: `"table"` es la tabla inversa densa; `"sort"` es el camino por
        #: `argsort` + `searchsorted`, **conservado como oráculo** y no como
        #: cortesía: es contra lo que se comprueba que los dos producen los
        #: mismos bytes. Ver `_diff`.
        if pairing not in ("table", "sort"):
            raise ValueError(f"pairing={pairing!r}: solo 'table' u 'sort'")
        self._pairing = pairing
        #: Scratch de `NetId → fila`. Ver `_tabla_inversa`.
        self._inverse: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self._pending)

    def encode(
        self,
        net_ids: np.ndarray,
        columns: dict[str, np.ndarray],
        *,
        tick: int,
        acked_tick: int | None = None,
        scratch=None,
        force_baseline: bool = False,
        modified: np.ndarray | None = None,
    ) -> bytes:
        """Empaqueta lo que le toca a este cliente en este tick.

        `acked_tick` es el último tick cuya foto el cliente reconoció. `None` —o
        un tick que ya se podó— fuerza una **foto completa**: es lo correcto y no
        un caso degenerado, porque un cliente sin base no puede aplicar un delta.

        `modified` es el **subsistema 56**: un `tick` por fila que dice cuándo
        cambió por última vez el estado replicado de esa entidad. Con él, «¿ha
        cambiado desde la base?» es una comparación de enteros en vez del recorrido
        de todas las columnas — que el panel del diseño de la Fase 15 midió como el
        **59–60 %** del coste del diff. Si no se pasa, se comparan las columnas
        como siempre.
        """
        ids = np.ascontiguousarray(net_ids, dtype=np.uint32)
        base = None if acked_tick is None else self._pending.get(int(acked_tick))
        if base is None and acked_tick is not None:
            self.stats.dropped_bases += 1

        full_size = self.schema.bytes_per_entity * ids.size + self.schema.fixed_overhead
        self.stats.bytes_full += full_size
        self.stats.entities_full += int(ids.size)

        if force_baseline or base is None:
            data = self.schema.pack(ids, columns, tick=tick, baseline=True, scratch=scratch)
            self.stats.baselines += 1
            self.stats.entities_sent += int(ids.size)
        else:
            to_send, gone = self._diff(base, ids, columns, modified, acked_tick)
            subset = {name: columns[name][to_send] for name in columns}
            data = self.schema.pack(ids[to_send], subset, tick=tick, scratch=scratch, removed=gone)
            # **Si el delta no ahorra, se manda la foto.** La revisión midió que
            # un cliente acusando siempre el tick 0 hace que el «delta» pese más
            # que el completo —ratio **1,0948**, por encima del sabotaje
            # declarado de C3— porque cada baja cuesta 4 B y el conjunto entero
            # se da de baja y de alta a la vez. Sin esta vuelta atrás, un solo
            # cliente sube el caudal de C10 a **17,21 MB/s** sin autenticar nada.
            if len(data) >= full_size:
                data = self.schema.pack(ids, columns, tick=tick, baseline=True, scratch=scratch)
                self.stats.baselines += 1
                self.stats.fallbacks += 1
                self.stats.entities_sent += int(ids.size)
            else:
                self.stats.deltas += 1
                self.stats.entities_sent += int(to_send.sum())
                self.stats.removed += int(gone.size)

        self._pending[int(tick)] = _Snapshot(
            net_ids=ids.copy(), columns={k: np.array(v, copy=True) for k, v in columns.items()}
        )
        # **Se poda con la base que de verdad se USÓ, no con la que pidieron.**
        # Podar con el número recibido a secas es un defecto con filo: el acuse
        # lo escribe el cliente, así que un tick inventado —o simplemente un
        # mensaje que no era un acuse— borraba todas las fotos pendientes, y
        # entre ellas la que se acababa de guardar. El servidor pasaba a mandar
        # foto completa cada tick para siempre. Medido montando el lazo: dos
        # bases perdidas seguidas con un «hola» de 4 bytes por acuse.
        self._prune(acked_tick if base is not None else None, keep=int(tick))
        self.stats.bytes_sent += len(data)
        return data

    def _diff(
        self,
        base: _Snapshot,
        ids: np.ndarray,
        columns: dict[str, np.ndarray],
        modified: np.ndarray | None = None,
        base_tick: int | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Qué filas mandar y qué `NetId` dar de baja. Vectorizado.

        El emparejamiento va por `NetId` y **no por posición**: las filas se
        mueven entre ticks —el ECS borra con swap-remove— así que comparar
        `fila i` contra `fila i` compararía dos entidades distintas y mandaría
        el mundo entero creyendo que todo cambió.

        ## Cómo se empareja, y por qué ya no se ordena (Fase 16, U2)

        Se ordenaba: `argsort` + `searchsorted`, o sea **O(n log n)** para
        contestar una pregunta que es una indirección. El panel de la Fase 16 lo
        midió por ablación y el reparto estaba al revés de lo que el diseño
        suponía: **`argsort` pesa 35,3–41,0 %** del emparejamiento y
        `searchsorted` 19,2–38,6 %.

        Hoy es una **tabla inversa densa**: `NetId → fila` en un array, llenada
        de una pasada y consultada de otra. Ni ordena ni busca. Medido por el
        panel, byte a byte idéntico al camino anterior en los 50 clientes:
        **0,6044×** [0,5701..0,6268] cv 11,1 %.

        El camino de ordenación **se conserva** —`pairing="sort"`— y no como
        cortesía: es el oráculo con el que se comprueba que los dos producen los
        mismos bytes, que es lo que la Constitución §2 exige de cualquier
        sustitución del camino caliente.
        """
        if self._pairing == "sort":
            return self._diff_ordenando(base, ids, columns, modified, base_tick)
        base_ids = base.net_ids
        if base_ids.size == 0:
            # **Base vacía: todo es alta y no hay bajas.** El guardaespaldas
            # `(len(base_ids) > 0) & ...` de la primera versión NO servía: numpy
            # evalúa las dos ramas antes de combinarlas, así que `base_ids[pos]`
            # reventaba con IndexError antes de llegar al `&`. Y el estado se
            # alcanza desde el producto: un cliente cuyo interés se queda vacío
            # un tick —se va a una esquina despoblada— reconoce esa foto vacía, y
            # el tick siguiente el servidor la usa de base y muere.
            return np.ones(ids.size, dtype=bool), base.net_ids[:0]

        # La tabla se dimensiona al TRAMO de la base --`max - min + 1`--, no a su
        # mayor `NetId`. La diferencia no es cosmética: los `NetId` se emiten
        # crecientes y no se reciclan, así que dimensionar al máximo ata la
        # memoria a **la historia de la sesión** en vez de a lo que hay vivo.
        # Medido en la Fase 18 con el conjunto vivo fijo en 600 entidades y 100
        # altas por tick durante 10.000 ticks: la tabla llegaba a **8,00 MB por
        # codificador** —8,00 B por entidad **vista**, o sea 13.340 B por entidad
        # **viva**— y seguía subiendo. Un servidor de partida larga se lo comía
        # entero por cliente.
        #
        # Y es un scratch del codificador, no del `_Snapshot`: guardarla por foto
        # serían 80 KB × 40 fotos × 50 clientes = 160 MB de tabla para consultar
        # cada entrada una vez.
        lo = int(base_ids.min())
        span = int(base_ids.max()) - lo + 1
        if span * TABLE_ENTRY_BYTES > MAX_TABLE_BYTES:
            # **La base está desperdigada: la tabla no compensa.** Es el caso que
            # producía el defecto —tres entidades vivas repartidas por un millón
            # de `NetId`— y ahí una tabla densa es peor que ordenar en todo:
            # memoria proporcional al hueco y una pasada para limpiarlo.
            #
            # El camino de ordenación **no es un apaño**: es el oráculo declarado
            # de este emparejamiento, el que produce los mismos bytes y contra el
            # que se comprueba la tabla. Caer en él cuesta `n log n` y no cambia
            # ni un octeto de la salida.
            return self._diff_ordenando(base, ids, columns, modified, base_tick)
        table = self._inverse_table(span)
        table[base_ids - lo] = np.arange(base_ids.size, dtype=np.int64)
        # **El extremo de abajo no lo guarda esta línea: lo guarda el tipo.**
        # `encode` fuerza `uint32`, así que `ids - lo` de un `NetId` menor que
        # `lo` no da negativo — desborda a ~4.294.967.295— y la comparación de
        # arriba lo deja fuera. Con enteros con signo daría índice negativo y
        # numpy leería **por el final de la tabla**: emparejamiento falso y
        # silencioso, un delta contra el estado de otra entidad.
        #
        # Se deja escrito porque no es evidente y porque **ningún test puede
        # distinguirlo hoy**: se intentó, y el mutante que quita el guardia
        # explícito sobrevive a los tres criterios de U4. Lo que sí se ata es el
        # tipo, en `test_los_NetId_entran_como_uint32_y_eso_es_lo_que_protege`.
        inside = ids - lo < span
        row = np.full(ids.size, -1, dtype=np.int64)
        row[inside] = table[ids[inside] - lo]
        # **Se limpia lo que se tocó, no la tabla entera.** Un `fill(-1)` sobre
        # el mayor NetId visto haría el coste proporcional a la historia de la
        # partida en vez de al tamaño de la base.
        table[base_ids - lo] = -1

        known = row >= 0
        changed = ~known  # las altas van siempre
        base_row = row[known]
        if known.any():
            # **Un entero contra un entero.** La pregunta «¿cambió desde la
            # base?» la contesta quien mutó el estado, no una comparación de 21 B
            # por fila. Con B = 18 la base tiene ~9 ticks y a 71,7 % moviéndose
            # casi todo ha cambiado: el diff hacía 28.340 filas de trabajo para
            # descubrir que ~99 % cambió.
            #
            # `>` y no `>=`: el estado marcado EN el tick base ya viajó con esa
            # foto. Con `>=` se reenviaría entero cada vez.
            marks = None if modified is None else np.asarray(modified)[known] > int(base_tick or 0)
            if marks is not None and not self._marking_broken:
                changed[np.flatnonzero(known)[marks]] = True
                self._check_marking(marks, columns, base, base_row, known)
            else:
                # Sin marcado, o con el marcado apagado por no ser de fiar.
                by_columns = self._changed_by_columns(columns, base, base_row, known)
                changed[np.flatnonzero(known)[by_columns]] = True
                if marks is not None:
                    # **El reintento vive aquí, y no en la rama de arriba.** La
                    # primera versión comprobaba solo cuando el marcado estaba
                    # activo, así que tras apagarlo no volvía a mirar nunca y el
                    # «se reintenta» del aviso era falso.
                    self._retry_marking(marks, by_columns)

        if self._removed_of is not None:
            return changed, self._removed_of(base.net_ids, ids)
        return changed, removed_by_marking(base.net_ids, base_row)

    def _inverse_table(self, size: int) -> np.ndarray:
        """El scratch de `NetId − min → fila`, a −1 y del tamaño que haga falta.

        Crece y no encoge, pero ahora **con techo**: el llamante solo pide un
        tamaño cuando la tabla cabe en `MAX_TABLE_BYTES`, así que queda acotada
        por un presupuesto de memoria y no por la historia de la sesión. La cota
        es dura —no «crece despacio»—: por encima se ordena. Preasignar en el
        constructor no vale —el codificador no sabe cuántas entidades habrá— y
        asignar por tick sería el patrón que la Constitución §5 prohíbe.
        """
        if self._inverse is None or self._inverse.size < size:
            self._inverse = np.full(max(size, 1024), -1, dtype=np.int64)
        return self._inverse

    def _changed_by_columns(self, columns, base, base_row, known) -> np.ndarray:
        """El conjunto que cambió, comparando columna a columna.

        Es el camino que el subsistema 56 vino a evitar y el que queda cuando el
        marcado no es de fiar. Vive aquí porque lo usan tres sitios —las dos
        rutas de emparejamiento y la comprobación muestreada— y tenerlo escrito
        tres veces es tener tres sitios donde puede divergir.
        """
        by_columns = np.zeros(int(np.count_nonzero(known)), dtype=bool)
        for name, col in columns.items():
            before = base.columns[name][base_row]
            now = np.asarray(col)[known]
            differs = before != now
            if differs.ndim > 1:
                differs = differs.any(axis=tuple(range(1, differs.ndim)))
            by_columns |= differs
        return by_columns

    def _retry_marking(self, marks, by_columns) -> None:
        """Con el marcado apagado, mira **de vez en cuando** si ya se puede volver.

        Se llama desde el camino por columnas, que es el que corre mientras el
        marcado está apagado, y por eso recibe `by_columns` ya calculado: el
        reintento no cuesta nada más que la comparación de dos arrays de bool.

        Existe porque sin él un solo tick raro —un `NaN` quieto, un valor que fue
        y volvió entre dos acuses— condenaba la sesión entera a pagar **+38,6 %**
        en la ruta de codificación, medido, y a cambio de nada si el apagón fue un
        falso positivo.
        """
        if not self._marking_broken:
            return
        self._since_last_check += 1
        if self._since_last_check < RETRY_EVERY:
            return
        self._since_last_check = 0
        self.stats.marking_checks += 1
        missing = int(np.count_nonzero(by_columns & ~marks))
        self.stats.marking_mismatches += missing
        if not missing:
            self._marking_broken = False
            self.stats.marking_restored += 1
            _log.info("`modified` vuelve a cubrir lo que cambió: marcado reactivado")

    def _check_marking(self, changed_rows, columns, base, base_row, known) -> None:
        """Muestrea si el marcado es un **superconjunto** de lo que cambió.

        **Superconjunto y no igualdad, y ahí estaba el defecto.** La primera
        versión comparaba los dos conjuntos con `!=`, que es simétrico, y las dos
        discrepancias no son la misma cosa:

        - **cambió y NO está marcado** → el cliente se queda con estado viejo.
          Ese es el defecto, y es lo único que se persigue aquí.
        - **está marcado y no cambió** → se manda de más. **Es legal**, y es
          justo lo que hace la colonia: `marcar_todo` escribe la columna entera
          porque tres de sus cinco sistemas usan `ufunc` y **no saben quiénes
          cambiaron**; la marca estrecha cuesta 40,3× más donde serviría.

        Con el criterio simétrico, la marca ancha —correcta y documentada—
        apagaba el 56 en la primera comprobación con **cero entidades mal en el
        cliente**, y el aviso acusaba al juego de un defecto que no tenía. Lo
        mismo con un valor que sube y baja entre dos acuses, o con un `NaN`
        quieto en una columna: `NaN != NaN` dice que cambió.

        Por qué no saltó en la colonia, medido por la revisión adversarial:
        sobrevive por un margen de **exactamente cero filas** —hoy el 100 % del
        conjunto de interés cambia cada tick— y el banco que lo habría visto
        corre 60 ticks, **cuatro por debajo del primer muestreo**.
        """
        self._since_last_check += 1
        due = self._since_last_check >= VERIFY_EVERY
        if due:
            self._since_last_check = 0
        if not (self._verify or due):
            return

        # El mismo conjunto, calculado por columnas. Duplica el trabajo que el 56
        # vino a quitar, y por eso se muestrea en vez de hacerse siempre.
        by_columns = self._changed_by_columns(columns, base, base_row, known)
        self.stats.marking_checks += 1
        # **Solo «cambió y no está marcado».** Marcar de más no es un defecto.
        missing = int(np.count_nonzero(by_columns & ~changed_rows))
        self.stats.marking_mismatches += missing

        if missing and not self._marking_broken:
            # Se deja de usar el marcado, y se dice. Seguir usándolo es seguir
            # corrompiendo al cliente; comparar columnas da el conjunto correcto
            # y cuesta lo que el 56 ahorraba: **+38,6 %**, medido.
            self._marking_broken = True
            self.stats.marking_disabled += 1
            _log.error(
                "`modified` no cubre lo que cambió: %d de %d filas cambiaron y no "
                "están marcadas. Se deja de usar el marcado en este codificador y "
                "se compara por columnas —correcto y ~38 %% más lento—, con "
                "reintento cada %d envíos. Causa más probable: el orden de fase, "
                "porque el 56 exige MARCAR ANTES DE SERIALIZAR",
                missing,
                changed_rows.size,
                RETRY_EVERY,
            )

    def _diff_ordenando(
        self,
        base: _Snapshot,
        ids: np.ndarray,
        columns: dict[str, np.ndarray],
        modified: np.ndarray | None,
        base_tick: int | None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """**El oráculo**: el emparejamiento por ordenación, tal como estaba.

        No se borra porque es contra lo que se comprueba que la tabla inversa
        produce los mismos bytes. La Constitución §2 lo pide para la escalada a
        nativo; aquí no se ha bajado de nivel, pero la razón vale igual: una
        sustitución del camino caliente sin oráculo no se puede depurar.
        """
        order = np.argsort(base.net_ids, kind="stable")
        base_ids = base.net_ids[order]
        if base_ids.size == 0:
            return np.ones(ids.size, dtype=bool), base.net_ids[:0]
        pos = np.searchsorted(base_ids, ids)
        np.clip(pos, 0, len(base_ids) - 1, out=pos)
        known = base_ids[pos] == ids
        changed = ~known
        base_row = order[pos[known]]
        if known.any():
            # **La misma comprobación que la ruta de la tabla.** La primera
            # versión solo comprobaba allí, así que `pairing="sort"` —y la tabla
            # cuando la base se desperdiga y cae aquí por el techo de la Fase
            # 18— se quedaban ciegas: medido por la revisión adversarial, **70 de
            # 200 entidades permanentemente mal con `marking_checks = 0`**. Un
            # oráculo que no hace lo mismo que el camino que juzga no es oráculo.
            marks = None if modified is None else np.asarray(modified)[known] > int(base_tick or 0)
            if marks is not None and not self._marking_broken:
                changed[np.flatnonzero(known)[marks]] = True
                self._check_marking(marks, columns, base, base_row, known)
            else:
                by_columns = self._changed_by_columns(columns, base, base_row, known)
                changed[np.flatnonzero(known)[by_columns]] = True
                if marks is not None:
                    self._retry_marking(marks, by_columns)
        if self._removed_of is not None:
            return changed, self._removed_of(base.net_ids, ids)
        return changed, removed_by_marking(base.net_ids, base_row)

    def _prune(self, acked_tick: int | None, *, keep: int) -> None:
        """`keep` es el tick que se acaba de guardar y **nunca se tira**.

        Sin esa salvaguarda, un `acked_tick` mayor que el actual —que el cliente
        puede mandar, porque el acuse lo escribe él— se lleva por delante la foto
        del tick en curso y el delta siguiente se queda sin base.
        """
        if acked_tick is not None:
            for t in [t for t in self._pending if t < int(acked_tick) and t != keep]:
                del self._pending[t]
        while len(self._pending) > MAX_PENDING:
            oldest = min(self._pending)
            if oldest == keep:
                break
            del self._pending[oldest]

    def reset(self) -> None:
        """Olvida el vuelo. El cliente volverá a necesitar foto completa."""
        self._pending.clear()


def apply_packet(state: dict[int, np.ndarray], packet, schema: WireSchema) -> dict:
    """Aplica un paquete al estado de un cliente. Devuelve el estado nuevo.

    `state` va por `NetId` porque es lo único que significa lo mismo en los dos
    procesos: los índices locales del cliente no son los del servidor, y esa es
    la razón de existir del subsistema 45b.
    """
    if packet.baseline:
        state = {}
    for i, net in enumerate(packet.net_ids.tolist()):
        state[int(net)] = {name: packet.columns[name][i] for name in packet.columns}
    if packet.removed is not None:
        for net in packet.removed.tolist():
            state.pop(int(net), None)
    del schema
    return state
