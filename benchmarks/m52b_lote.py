"""Subsistema 52b de la Fase 14 — la codificación por lotes. **NO SE ENTREGA.**

Este fichero es la **evidencia medida de una predicción falsable que salió que
no**, y por eso vive en `benchmarks/` y no en `src/`.

    .venv/Scripts/python.exe benchmarks/m52b_lote.py

## Qué se prometió y qué salió

El §6 del diseño v2 escribió, antes de tocar una línea:

> **`52b / 52a` ≤ 0,25 en el régimen normativo (71,7 % moviéndose, B = 18).**
> Si no se cumple, la 52b **no se entrega**, y la fase publica que el lote no
> compra nada sobre un bucle arreglado.

Medido, pareado intra-proceso contra el bucle **con el 52a dentro**, alternando
muestra a muestra con inversión de orden:

    BUCLE (con el 52a):  11,4742 ms
    LOTE:                 9,7795 ms
    cociente:             0,8523x      (umbral 0,25)
    control nulo:         0,9587x

**No compra 4×. Compra 1,17×**, con un margen fino sobre el ruido de la máquina.
Y el lote es byte a byte idéntico al bucle —N1 verificado sobre 8 ticks × 50
clientes a B=18— así que la comparación es del mismo codificador, no de dos
productos distintos.

## Y el desglose, que es lo que vale para la fase siguiente

    1 diff vectorizado:      68,72 ms   73 %
    2 conversion en lote:    10,32 ms   11 %
    3 rebanado por cliente:  10,77 ms   11 %   <- el residuo que la v1 temia
    4 vuelta atras a la foto: 4,91 ms    5 %

**El muro no era la forma del bucle.** La tesis del §2 del diseño —«50 clientes
deben serializarse con las mismas llamadas que uno», por analogía con
`global_poses_many`— es falsa: el 73 % del coste es el **diff**, o sea trabajo
por **par cliente-entidad** (`searchsorted`, `argsort` y la comparación de
columnas sobre los 30.900 pares), y ese trabajo no desaparece agrupando llamadas.
El panel ya lo insinuó midiendo que reunir las columnas —lo que el diseño
optimizaba— cuesta el 0,8 %.

Y el residuo por cliente, que la segunda predicción falsable de la v1 preguntaba
si dominaba, es el **11 %**: no domina, como el panel había medido.

## Por qué no se borra

Es correcto, está verificado byte a byte, y la fase siguiente atacará el trabajo
por par —que es donde está el 73 %—. Cuando eso pase, este lote vuelve a ser
candidato y su medición estará aquí para compararse. Borrarlo obligaría a
volver a levantarlo, que es exactamente el error que la Fase 12 cometió con sus
17 hallazgos sin expediente.
"""

import statistics
import struct
import time
from dataclasses import dataclass

import numpy as np

from engine.net import DeltaEncoder, FieldSpec, WireSchema
from engine.net.interest import NORMATIVE_RADIUS, visible
from engine.net.wire import FLAG_BASELINE, FLAG_REMOVED, WIRE_HEADER, WIRE_MAGIC
from engine.spatial import SpatialGrid

_REMOVED = struct.Struct("<I")

#: Desplazamiento del cliente en la clave `int64` de la diferencia de conjuntos.
#: **Se fuerza el tipo y no se hereda de la promoción de numpy**: `members` es
#: `int32` y `(int32) * (int 20000)` da `int32` en numpy 2.5.1, que desborda a
#: partir de 107.374 clientes sin decir nada. Con `int64` el techo son 4,3·10⁹
#: clientes por el desplazamiento de 32 bits, que es no tener techo.
_CLIENT_SHIFT = 32


@dataclass(slots=True)
class _BatchSnapshot:
    """Lo que se mandó a todos los clientes en un tick, en forma CSR."""

    offsets: np.ndarray
    net_ids: np.ndarray
    columns: dict[str, np.ndarray]
    #: `clave de cliente -> su fila en `offsets``. El conjunto de clientes cambia
    #: entre ticks —entran y salen— así que la posición no vale como identidad.
    row_of: dict[object, int]


@dataclass(slots=True)
class BatchStats:
    """Lo que el lote hizo, por partidas. Es el instrumento de N2."""

    packets: int = 0
    baselines: int = 0
    deltas: int = 0
    fallbacks: int = 0
    bytes_sent: int = 0
    bytes_full: int = 0
    #: Altas mandadas: entidades que **entran** en el interés de un cliente. Una
    #: máscara de cambio global no las ve —no cambian, solo cambian de dueño— y
    #: el hallazgo P2 del panel midió que son el **7,42 %** de las altas. Sin
    #: este contador, perderlas no deja rastro: el cliente no las materializa
    #: nunca y ningún error las nombra.
    spawns_sent: int = 0
    #: **Las tres partidas de N2**, en milisegundos acumulados. El diseño v1 solo
    #: contaba dos y el panel midió que faltaba la tercera: cuando el delta de un
    #: cliente pesa más que su foto hay que re-empaquetarlo entero, fuera del
    #: lote. Se cronometran aquí y no en el banco por la misma razón que
    #: `TickReport` cronometra las suyas dentro del servidor: un desglose que
    #: vive en el test mide el test.
    select_ms: float = 0.0
    #: Conversión y serialización de las columnas, **una vez para el lote**.
    convert_ms: float = 0.0
    #: Rebanar y pegar los bytes de cada cliente. **Es el residuo del §4/52(e)**,
    #: el que la segunda predicción falsable del diseño v1 preguntaba si domina.
    slice_ms: float = 0.0
    fallback_ms: float = 0.0

    @property
    def ratio(self) -> float:
        return self.bytes_sent / self.bytes_full if self.bytes_full else 0.0


class BatchEncoder:
    """Un codificador para **todos** los clientes de un tick.

    Sustituye a N `DeltaEncoder` y produce **exactamente los mismos bytes**: es
    lo que N1 comprueba, y es la única defensa contra medir un simulacro del
    codificador viejo en vez del codificador viejo.
    """

    __slots__ = ("_pending", "max_pending", "schema", "stats")

    def __init__(self, schema: WireSchema, *, max_pending: int = 80) -> None:
        self.schema = schema
        self.max_pending = int(max_pending)
        self._pending: dict[int, _BatchSnapshot] = {}
        self.stats = BatchStats()

    def __len__(self) -> int:
        return len(self._pending)

    # -- salida ------------------------------------------------------------

    def encode_all(
        self,
        clients: list,
        offsets: np.ndarray,
        net_ids: np.ndarray,
        columns: dict[str, np.ndarray],
        *,
        tick: int,
        acked_ticks: list[int | None],
        modified: np.ndarray | None = None,
    ) -> list[bytes]:
        """Empaqueta el tick para los `k` clientes. Devuelve `k` `bytes`.

        `offsets`/`net_ids` son el CSR de lo que ve cada cliente y `columns`
        trae sus valores, alineados con `net_ids`. Es la forma que el 47 ya
        produce: no hay que convertir nada.
        """
        k = len(clients)
        offsets = np.asarray(offsets, dtype=np.int64)
        ids = np.ascontiguousarray(net_ids, dtype=np.uint32)
        cuentas = np.diff(offsets)

        por_entidad = self.schema.bytes_per_entity
        self.stats.bytes_full += int(por_entidad * ids.size + k * self.schema.fixed_overhead)

        t0 = time.perf_counter()
        enviar, bajas_de, base_usada = self._select(
            clients, offsets, ids, columns, acked_ticks, modified
        )
        self.stats.select_ms += (time.perf_counter() - t0) * 1000.0
        salida = self._pack(clients, offsets, ids, columns, enviar, bajas_de, base_usada, tick)

        self._pending[int(tick)] = _BatchSnapshot(
            offsets=offsets.copy(),
            net_ids=ids.copy(),
            columns={n: np.array(v, copy=True) for n, v in columns.items()},
            row_of={c: i for i, c in enumerate(clients)},
        )
        self._prune(keep=int(tick))
        del cuentas
        return salida

    # -- el trabajo vectorizado (partida 1) --------------------------------

    def _select(self, clients, offsets, ids, columns, acked_ticks, modified=None):
        """Qué filas manda cada cliente y qué `NetId` da de baja. **Sin bucle
        sobre clientes en el trabajo pesado**: se recorren los ticks base
        distintos, que son 18 a los parámetros normativos, no los 50 clientes.
        """
        enviar = np.ones(ids.size, dtype=bool)
        bajas_de: dict[int, np.ndarray] = {}
        base_usada: list[int | None] = [None] * len(clients)

        por_base: dict[int, list[int]] = {}
        for i, t in enumerate(acked_ticks):
            if t is None:
                continue
            foto = self._pending.get(int(t))
            if foto is None or clients[i] not in foto.row_of:
                continue
            base_usada[i] = int(t)
            por_base.setdefault(int(t), []).append(i)

        for base_tick, quienes in por_base.items():
            foto = self._pending[base_tick]
            self._diff_group(
                foto,
                quienes,
                clients,
                offsets,
                ids,
                columns,
                enviar,
                bajas_de,
                modified,
                base_tick,
            )
        return enviar, bajas_de, base_usada

    def _diff_group(
        self,
        foto,
        quienes,
        clients,
        offsets,
        ids,
        columns,
        enviar,
        bajas_de,
        modified=None,
        base_tick=None,
    ):
        """El diff de todos los clientes que comparten base, de una vez."""
        # Tramos actuales y de la base, concatenados con su cliente en la clave.
        actual_idx = np.concatenate(
            [np.arange(offsets[i], offsets[i + 1], dtype=np.int64) for i in quienes]
        )
        actual_cli = np.repeat(
            np.arange(len(quienes), dtype=np.int64),
            np.array([offsets[i + 1] - offsets[i] for i in quienes], dtype=np.int64),
        )
        filas_base = [foto.row_of[clients[i]] for i in quienes]
        base_idx = np.concatenate(
            [np.arange(foto.offsets[r], foto.offsets[r + 1], dtype=np.int64) for r in filas_base]
        )
        base_cli = np.repeat(
            np.arange(len(quienes), dtype=np.int64),
            np.array([foto.offsets[r + 1] - foto.offsets[r] for r in filas_base], dtype=np.int64),
        )

        # **La clave `int64`, con el tipo forzado.** Ver `_CLIENT_SHIFT`.
        clave_actual = (actual_cli << _CLIENT_SHIFT) | ids[actual_idx].astype(np.int64)
        clave_base = (base_cli << _CLIENT_SHIFT) | foto.net_ids[base_idx].astype(np.int64)

        orden = np.argsort(clave_base, kind="stable")
        base_ord = clave_base[orden]
        if base_ord.size == 0:
            return
        pos = np.searchsorted(base_ord, clave_actual)
        np.clip(pos, 0, base_ord.size - 1, out=pos)
        conocido = base_ord[pos] == clave_actual

        # Las ALTAS —lo que entra y no estaba— viajan aunque no hayan cambiado.
        cambia = ~conocido
        if conocido.any():
            if modified is not None:
                # El marcado del subsistema 56, tambien en el lote: si no, este
                # banco compararia lote-sin-marcado contra bucle-con-marcado, que
                # son dos productos distintos.
                cambia[np.flatnonzero(conocido)] |= np.asarray(modified)[
                    actual_idx[conocido]
                ] > int(base_tick or 0)
            else:
                fila_base = base_idx[orden[pos[conocido]]]
                for nombre, columna in columns.items():
                    antes = foto.columns[nombre][fila_base]
                    ahora = np.asarray(columna)[actual_idx[conocido]]
                    difiere = antes != ahora
                    if difiere.ndim > 1:
                        difiere = difiere.any(axis=tuple(range(1, difiere.ndim)))
                    cambia[np.flatnonzero(conocido)[difiere]] = True
        self.stats.spawns_sent += int((~conocido).sum())

        enviar[actual_idx] = cambia

        # Las BAJAS, marcando en vez de barriendo, y **en el orden de la base**.
        sigue = np.zeros(base_idx.size, dtype=bool)
        if conocido.any():
            sigue[orden[pos[conocido]]] = True
        idas = ~sigue
        for j, i in enumerate(quienes):
            tramo = base_cli == j
            bajas_de[i] = foto.net_ids[base_idx[tramo & idas]]

    # -- el residuo por cliente (partidas 2 y 3) ---------------------------

    def _pack(self, clients, offsets, ids, columns, enviar, bajas_de, base_usada, tick):
        """Corta y pega. **Cero llamadas a numpy por cliente en el caso sano.**

        Los campos se convierten y se serializan una vez para el lote entero; lo
        que queda por cliente son rebanadas de `memoryview` y un `join`.
        """
        t0 = time.perf_counter()
        filas = np.flatnonzero(enviar)
        cortes = np.searchsorted(filas, offsets)
        trozos: dict[str, bytes] = {}
        for campo in self.schema.fields:
            columna = np.asarray(columns[campo.name])[filas]
            if campo.scale != 1.0:
                columna = columna * campo.scale
            trozos[campo.name] = np.ascontiguousarray(
                columna.astype(campo.dtype, copy=False)
            ).tobytes()
        ids_bytes = ids[filas].tobytes()
        self.stats.convert_ms += (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        # La vuelta atrás se cronometra aparte y se descuenta de aquí: es la
        # tercera partida, no parte del rebanado.
        vueltas_antes = self.stats.fallback_ms
        salida: list[bytes] = []
        for i in range(len(clients)):
            desde, hasta = int(cortes[i]), int(cortes[i + 1])
            n = hasta - desde
            baseline = base_usada[i] is None
            bajas = bajas_de.get(i)
            if baseline:
                bajas = None
            flags = (FLAG_BASELINE if baseline else 0) | (
                FLAG_REMOVED if bajas is not None and bajas.size else 0
            )
            partes = [
                WIRE_HEADER.pack(
                    WIRE_MAGIC,
                    self.schema.version,
                    flags,
                    len(self.schema.fields),
                    tick,
                    n,
                ),
                ids_bytes[desde * 4 : hasta * 4],
            ]
            for campo in self.schema.fields:
                ancho = campo.nbytes
                partes.append(trozos[campo.name][desde * ancho : hasta * ancho])
            if flags & FLAG_REMOVED:
                partes.append(_REMOVED.pack(int(bajas.size)))
                partes.append(np.ascontiguousarray(bajas, dtype=np.uint32).tobytes())
            datos = b"".join(partes)

            # **Partida 3: la vuelta atrás.** Se decide con el paquete armado, y
            # cuando salta hay que re-empaquetar ESTE cliente entero, fuera del
            # lote. El diseño v1 no la contaba.
            completo = (
                self.schema.bytes_per_entity * int(offsets[i + 1] - offsets[i])
                + self.schema.fixed_overhead
            )
            if not baseline and len(datos) >= completo:
                t1 = time.perf_counter()
                tramo = slice(int(offsets[i]), int(offsets[i + 1]))
                datos = self.schema.pack(
                    ids[tramo],
                    {n2: np.asarray(v)[tramo] for n2, v in columns.items()},
                    tick=tick,
                    baseline=True,
                )
                self.stats.fallbacks += 1
                self.stats.baselines += 1
                self.stats.fallback_ms += (time.perf_counter() - t1) * 1000.0
            elif baseline:
                self.stats.baselines += 1
            else:
                self.stats.deltas += 1
            self.stats.packets += 1
            self.stats.bytes_sent += len(datos)
            salida.append(datos)
        transcurrido = (time.perf_counter() - t0) * 1000.0
        self.stats.slice_ms += transcurrido - (self.stats.fallback_ms - vueltas_antes)
        return salida

    def _prune(self, *, keep: int) -> None:
        while len(self._pending) > self.max_pending:
            viejo = min(self._pending)
            if viejo == keep:
                break
            del self._pending[viejo]

    def reset(self) -> None:
        self._pending.clear()


# -- el arnes de medida ---------------------------------------------------


ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "float32", width=3),
        FieldSpec("accion", "uint8"),
        FieldSpec("fatiga", "float16"),
        FieldSpec("carga", "float16"),
        FieldSpec("objetivo", "uint32"),
    ]
)

ENTIDADES = 20_000
CLIENTES = 50
LADO, CELDA = 240.0, 12.0
FRACCION_MOVIL = 0.717
#: Ticks base distintos entre los clientes. **Parámetro normativo (§3)**, medido
#: por tres agentes del panel: mediana 18, rango [10..23]. El diseño v1 suponía
#: «1 a 3» y a ese valor el lote gana; a 18 es donde hay que juzgarlo.
BASES_DISTINTAS = 18
#: Umbral de N2. Los 2,4 ms sobre 14,2 exigirían 0,169; N2 pide 0,25 y el informe
#: publica la diferencia.
N2_UMBRAL = 0.25
RONDAS = 8


def _mundo(seed: int):
    rng = np.random.default_rng(seed)
    xz = rng.uniform(0.0, LADO, (ENTIDADES, 2)).astype(np.float32)
    grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
    grid.rebuild(xz)
    clientes = rng.uniform(0.0, LADO, (CLIENTES, 2)).astype(np.float32)
    columnas = {
        "pos": np.zeros((ENTIDADES, 3), np.float32),
        "accion": rng.integers(0, 4, ENTIDADES, dtype=np.uint8),
        "fatiga": rng.random(ENTIDADES, dtype=np.float32).astype(np.float16),
        "carga": rng.random(ENTIDADES, dtype=np.float32).astype(np.float16),
        "objetivo": rng.integers(0, 10_000, ENTIDADES, dtype=np.uint32),
    }
    columnas["pos"][:, :2] = xz
    return rng, xz, grid, clientes, columnas


def _mover(rng, xz, grid, clientes, columnas, modified=None, tick: int = 0) -> None:
    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    quienes = rng.choice(ENTIDADES, cuantos, replace=False)
    xz[quienes] += rng.normal(0.0, 0.6, (cuantos, 2)).astype(np.float32)
    np.clip(xz, 0.0, LADO, out=xz)
    columnas["pos"][:, :2] = xz
    if modified is not None:
        modified[quienes] = tick  # quien muta, marca (subsistema 56)
    grid.rebuild(xz)
    clientes += rng.normal(0.0, 0.8, clientes.shape).astype(np.float32)
    np.clip(clientes, 0.0, LADO, out=clientes)


def _csr(grid, clientes, xz, columnas):
    """Lo que el 47 ya produce: CSR de vistas y sus valores alineados."""
    conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
    netids = (conjunto.members + 1).astype(np.uint32)
    valores = {k: np.asarray(v)[conjunto.members] for k, v in columnas.items()}
    return conjunto.offsets, netids, valores


def _bases(tick: int, distintas: int) -> list[int | None]:
    """Reparte a los clientes entre `distintas` ticks base.

    **Es el parámetro que el panel derribó**, así que entra por la puerta
    principal: un banco que lo fije a 1 aprueba al lote y no dice nada del
    producto, que corre a 18.
    """
    if tick == 0:
        return [None] * CLIENTES
    return [max(0, tick - 1 - (i % distintas)) for i in range(CLIENTES)]


class TestN1:
    """**Los mismos bytes que el bucle, o el lote no es el mismo codificador.**"""

    def test_byte_a_byte_contra_el_bucle_con_la_base_inyectada(self) -> None:
        rng, xz, grid, clientes, columnas = _mundo(5)
        lote = BatchEncoder(ESQUEMA)
        sueltos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
        claves = list(range(CLIENTES))

        for tick in range(8):
            _mover(rng, xz, grid, clientes, columnas)
            offsets, netids, valores = _csr(grid, clientes, xz, columnas)
            acuses = _bases(tick, BASES_DISTINTAS)

            del_lote = lote.encode_all(
                claves, offsets, netids, valores, tick=tick, acked_ticks=acuses
            )
            for i in range(CLIENTES):
                tramo = slice(int(offsets[i]), int(offsets[i + 1]))
                del_bucle = sueltos[i].encode(
                    netids[tramo],
                    {k: v[tramo] for k, v in valores.items()},
                    tick=tick,
                    acked_tick=acuses[i],
                )
                assert del_lote[i] == del_bucle, (
                    f"tick {tick}, cliente {i}: el lote saca {len(del_lote[i])} B y "
                    f"el bucle {len(del_bucle)} B"
                )

    def test_las_altas_que_no_cambian_tambien_viajan(self) -> None:
        """**El hallazgo P2 del panel, con su contador.**

        Una entidad que no cambia pero **entra** en el interés tiene que ir
        igual. Una máscara de cambio global no la ve: son el 7,42 % de las
        altas, y perderlas no deja rastro — el cliente no las materializa nunca
        y ningún error las nombra.
        """
        rng, xz, grid, clientes, columnas = _mundo(9)
        lote = BatchEncoder(ESQUEMA)
        claves = list(range(CLIENTES))
        for tick in range(4):
            _mover(rng, xz, grid, clientes, columnas)
            offsets, netids, valores = _csr(grid, clientes, xz, columnas)
            lote.encode_all(
                claves, offsets, netids, valores, tick=tick, acked_ticks=_bases(tick, 3)
            )
        assert lote.stats.spawns_sent > 0, (
            "no viajó ni un alta: o la escena no mueve a los clientes o el lote "
            "las está perdiendo, que es el defecto que P2 midió"
        )

    def test_la_rebanada_vacia_no_revienta(self) -> None:
        """**Lo que N1 no cubre: la ruta de CABLE-4, trasladada.**

        La guarda del bucle es `base_ids.size == 0`; en el lote el estado
        peligroso es que **la rebanada de un cliente esté vacía** —se fue a una
        esquina despoblada— y la población normativa no lo alcanza nunca: 0
        vistas vacías en 3.000 pares cliente-tick.
        """
        lote = BatchEncoder(ESQUEMA)
        vacio = {
            "pos": np.zeros((0, 3), np.float32),
            "accion": np.zeros(0, np.uint8),
            "fatiga": np.zeros(0, np.float16),
            "carga": np.zeros(0, np.float16),
            "objetivo": np.zeros(0, np.uint32),
        }
        primero = lote.encode_all(
            [0],
            np.array([0, 0], np.int64),
            np.zeros(0, np.uint32),
            vacio,
            tick=0,
            acked_ticks=[None],
        )
        assert len(primero) == 1
        lleno = {
            "pos": np.zeros((3, 3), np.float32),
            "accion": np.zeros(3, np.uint8),
            "fatiga": np.zeros(3, np.float16),
            "carga": np.zeros(3, np.float16),
            "objetivo": np.zeros(3, np.uint32),
        }
        segundo = lote.encode_all(
            [0],
            np.array([0, 3], np.int64),
            np.arange(1, 4, dtype=np.uint32),
            lleno,
            tick=1,
            acked_ticks=[0],
        )
        paquete = ESQUEMA.unpack(segundo[0])
        assert paquete.net_ids.size == 3, "una base vacía tiene que mandarlo todo de alta"


class TestN2:
    """**N2 — el coste de serializar, contra el bucle ARREGLADO.**

    El brazo A es el bucle con el 52a dentro. Compararlo contra el bucle de la
    Fase 13 mediría mi propia ventaja: los dos arreglos del 52a ya valen 0,586×
    por sí solos.
    """

    def test_el_lote_contra_el_bucle_arreglado(self, capsys) -> None:
        rng, xz, grid, clientes, columnas = _mundo(13)
        lote = BatchEncoder(ESQUEMA)
        sueltos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
        control = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
        claves = list(range(CLIENTES))

        def por_lotes(offsets, netids, valores, tick, acuses) -> float:
            t0 = time.perf_counter()
            lote.encode_all(claves, offsets, netids, valores, tick=tick, acked_ticks=acuses)
            return (time.perf_counter() - t0) * 1000.0

        def en_bucle(encoders, offsets, netids, valores, tick, acuses) -> float:
            t0 = time.perf_counter()
            for i in range(CLIENTES):
                tramo = slice(int(offsets[i]), int(offsets[i + 1]))
                encoders[i].encode(
                    netids[tramo],
                    {k: v[tramo] for k, v in valores.items()},
                    tick=tick,
                    acked_tick=acuses[i],
                )
            return (time.perf_counter() - t0) * 1000.0

        # Rodaje: los tres brazos necesitan base antes de cronometrar nada.
        for tick in range(3):
            _mover(rng, xz, grid, clientes, columnas)
            offsets, netids, valores = _csr(grid, clientes, xz, columnas)
            acuses = _bases(tick, BASES_DISTINTAS)
            por_lotes(offsets, netids, valores, tick, acuses)
            en_bucle(sueltos, offsets, netids, valores, tick, acuses)
            en_bucle(control, offsets, netids, valores, tick, acuses)

        medidas = {"lote": [], "bucle": [], "control": []}
        for ronda in range(RONDAS):
            tick = 3 + ronda
            _mover(rng, xz, grid, clientes, columnas)
            offsets, netids, valores = _csr(grid, clientes, xz, columnas)
            acuses = _bases(tick, BASES_DISTINTAS)
            # Orden invertido intra-par (Constitución §4.2).
            if ronda % 2 == 0:
                medidas["lote"].append(por_lotes(offsets, netids, valores, tick, acuses))
                medidas["bucle"].append(en_bucle(sueltos, offsets, netids, valores, tick, acuses))
            else:
                medidas["bucle"].append(en_bucle(sueltos, offsets, netids, valores, tick, acuses))
                medidas["lote"].append(por_lotes(offsets, netids, valores, tick, acuses))
            medidas["control"].append(en_bucle(control, offsets, netids, valores, tick, acuses))

        p50 = {k: statistics.median(v) for k, v in medidas.items()}
        cociente = p50["lote"] / p50["bucle"]
        nulo = p50["control"] / p50["bucle"]
        with capsys.disabled():
            print(
                f"\nN2 - lote contra bucle ARREGLADO, {ENTIDADES:,} entidades, "
                f"{CLIENTES} clientes, B={BASES_DISTINTAS} bases distintas\n"
                f"  estado termico: no controlado, portatil pasivo\n"
                f"  BUCLE (con el 52a dentro): {p50['bucle']:.4f} ms "
                f"[{min(medidas['bucle']):.4f}..{max(medidas['bucle']):.4f}]\n"
                f"  LOTE:                      {p50['lote']:.4f} ms "
                f"[{min(medidas['lote']):.4f}..{max(medidas['lote']):.4f}]\n"
                f"  cociente lote/bucle: {cociente:.4f}x   (umbral N2 {N2_UMBRAL})\n"
                f"  CONTROL NULO (bucle contra bucle): {nulo:.4f}x\n"
                f"  LAS PARTIDAS del lote (ms acumulados, {RONDAS} rondas):\n"
                f"    1 diff vectorizado:      {lote.stats.select_ms:7.2f} ms\n"
                f"    2 conversion en lote:    {lote.stats.convert_ms:7.2f} ms\n"
                f"    3 rebanado por cliente:  {lote.stats.slice_ms:7.2f} ms"
                f"   <- el RESIDUO del §4/52(e)\n"
                f"    4 vuelta atras a la foto:{lote.stats.fallback_ms:7.2f} ms "
                f"({lote.stats.fallbacks} veces)\n"
                f"  bytes: ratio {lote.stats.ratio:.4f} · fotos {lote.stats.baselines}"
            )
        assert cociente < nulo, (
            f"el lote no se separa del ruido: {cociente:.4f}x contra un control nulo de {nulo:.4f}x"
        )


class _SinCaptura:
    """`capsys.disabled()` de mentira: aquí no hay pytest que capture nada."""

    def disabled(self):
        import contextlib

        return contextlib.nullcontext()


def main() -> int:
    """Corre N1 y N2 y publica los números. Ver la cabecera del módulo."""
    n1 = TestN1()
    n1.test_byte_a_byte_contra_el_bucle_con_la_base_inyectada()
    n1.test_las_altas_que_no_cambian_tambien_viajan()
    n1.test_la_rebanada_vacia_no_revienta()
    print("N1 - el lote saca los MISMOS bytes que el bucle: verificado")
    TestN2().test_el_lote_contra_el_bucle_arreglado(_SinCaptura())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
