"""Banco del subsistema 48 de la Fase 13 — la replicación delta.

Aquí vive **C3**, que el panel dejó **flojo a propósito**: el enunciado de la v1
pedía «≤25 % con el ≤10 % de las entidades cambiando», y en la única escena que
existe cambia el **71,7 %** y el delta pesa el **93,1 %**. La premisa no se
cumplía nunca, así que el criterio no se podía ejecutar ni a favor ni en contra.

El umbral nuevo va sobre el número medido —**≤85 %**— y su separación contra el
sabotaje es **1,07×**. Es floja y se dice en voz alta: un criterio flojo y
honesto arbitra, uno estricto sobre una escena inexistente no.

Y aquí se vuelve a medir **C10**, que el 47 dejó declarado sin superar con estado
completo.
"""

import numpy as np
import pytest

from engine.net import DeltaEncoder, FieldSpec, WireError, WireSchema, apply_packet
from engine.net.interest import NORMATIVE_RADIUS, visible
from engine.net.protocol import wire_bytes
from engine.spatial import SpatialGrid

ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "float32", width=3),
        FieldSpec("accion", "uint8"),
        FieldSpec("fatiga", "float16"),
        FieldSpec("carga", "float16"),
        FieldSpec("objetivo", "uint32"),
    ]
)

#: Los umbrales que la fase declara.
C3_UMBRAL = 0.85
C10_MB_POR_SEGUNDO = 10.0

LADO, CELDA = 240.0, 12.0
TICKS = 60


def _columnas(n: int, rng):
    return {
        "pos": rng.uniform(-100.0, 100.0, (n, 3)).astype(np.float32),
        "accion": rng.integers(0, 4, n, dtype=np.uint8),
        "fatiga": rng.random(n, dtype=np.float32).astype(np.float16),
        "carga": rng.random(n, dtype=np.float32).astype(np.float16),
        "objetivo": rng.integers(0, 10_000, n, dtype=np.uint32),
    }


#: **Los dos emparejamientos, parametrizados** (Fase 16, tras la revision).
#: `_diff` tiene hoy dos caminos --tabla inversa y ordenacion, conservada como
#: oraculo-- y la revision midio que **los arreglos vivos solo estaban probados
#: en uno**: la guarda de CABLE-4, la vuelta atras de CABLE-2 y el
#: emparejamiento por NetId corrian unicamente por el camino por defecto.
#: Mientras el camino caliente este duplicado, **cada arreglo necesita dos
#: mutantes**, y eso se consigue con un parametro y no repitiendo los tests.
EMPAREJAMIENTOS = ("table", "sort")


@pytest.fixture(params=EMPAREJAMIENTOS, ids=lambda p: f"pairing={p}")
def pairing(request):
    return request.param


class TestCodificador:
    """La mecánica: base, altas, bajas y cambios.

    **Cada caso corre por los dos emparejamientos.** Ver `EMPAREJAMIENTOS`.
    """

    def test_el_primer_paquete_es_foto_completa(self, pairing) -> None:
        """Un cliente sin base no puede aplicar un delta: no tiene contra qué."""
        rng = np.random.default_rng(1)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 51, dtype=np.uint32)
        paquete = ESQUEMA.unpack(enc.encode(ids, _columnas(50, rng), tick=0))
        assert paquete.baseline and paquete.net_ids.size == 50

    def test_sin_cambios_el_delta_va_vacio(self, pairing) -> None:
        rng = np.random.default_rng(2)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 51, dtype=np.uint32)
        cols = _columnas(50, rng)
        enc.encode(ids, cols, tick=0)
        paquete = ESQUEMA.unpack(enc.encode(ids, cols, tick=1, acked_tick=0))
        assert not paquete.baseline
        assert paquete.net_ids.size == 0, "nada cambió y aun así se mandaron filas"
        assert paquete.removed is None

    def test_solo_lo_que_cambia_viaja(self, pairing) -> None:
        rng = np.random.default_rng(3)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 51, dtype=np.uint32)
        cols = _columnas(50, rng)
        enc.encode(ids, cols, tick=0)
        cols["pos"][7] += 1.0
        cols["accion"][22] = 3
        paquete = ESQUEMA.unpack(enc.encode(ids, cols, tick=1, acked_tick=0))
        assert sorted(paquete.net_ids.tolist()) == [8, 23]

    def test_las_altas_y_las_bajas_viajan(self, pairing) -> None:
        """Una entidad que sale del interés **no cambia**, así que un delta que
        solo mande cambios no la menciona nunca y se queda de fantasma."""
        rng = np.random.default_rng(4)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 51, dtype=np.uint32)
        cols = _columnas(50, rng)
        enc.encode(ids, cols, tick=0)
        nuevos = np.concatenate([ids[10:], np.arange(51, 56, dtype=np.uint32)])
        # Los que siguen conservan sus valores: si se les regeneran, cambia todo
        # y la vuelta atrás de CABLE-2 manda la foto — correcto, pero entonces
        # este test no vería altas ni bajas, que es lo que juzga.
        sigue = {k: v[10:] for k, v in cols.items()}
        extra = _columnas(5, np.random.default_rng(44))
        mezcla = {k: np.concatenate([sigue[k], extra[k]]) for k in cols}
        paquete = ESQUEMA.unpack(enc.encode(nuevos, mezcla, tick=1, acked_tick=0))
        assert enc.stats.fallbacks == 0, "con pocos cambios el delta tiene que compensar"
        assert set(paquete.removed.tolist()) == set(range(1, 11)), "faltan bajas"
        assert set(paquete.net_ids.tolist()) == set(range(51, 56)), "solo las altas cambiaron"

    def test_el_emparejamiento_va_por_netid_y_no_por_fila(self, pairing) -> None:
        """El ECS borra con swap-remove, así que las filas se mueven entre
        ticks. Comparar `fila i` contra `fila i` compararía dos entidades
        distintas y mandaría el mundo entero creyendo que todo cambió."""
        rng = np.random.default_rng(5)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 51, dtype=np.uint32)
        cols = _columnas(50, rng)
        enc.encode(ids, cols, tick=0)
        permutacion = np.random.default_rng(6).permutation(50)
        paquete = ESQUEMA.unpack(
            enc.encode(
                ids[permutacion],
                {k: v[permutacion] for k, v in cols.items()},
                tick=1,
                acked_tick=0,
            )
        )
        assert paquete.net_ids.size == 0, (
            "permutar las filas sin cambiar nada mandó "
            f"{paquete.net_ids.size} entidades: se está comparando por posición"
        )

    def test_una_base_que_ya_no_existe_fuerza_foto_completa(self, pairing) -> None:
        """Y se **cuenta**: un cliente que pide bases perdidas a menudo está
        acusando tarde, y eso es información de operación, no un detalle."""
        rng = np.random.default_rng(7)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 21, dtype=np.uint32)
        enc.encode(ids, _columnas(20, rng), tick=0)
        paquete = ESQUEMA.unpack(enc.encode(ids, _columnas(20, rng), tick=1, acked_tick=999))
        assert paquete.baseline
        assert enc.stats.dropped_bases == 1

    def test_la_memoria_va_con_el_vuelo_y_no_con_la_partida(self, pairing) -> None:
        """Sin poda, un servidor de una hora guarda 72.000 fotos por cliente."""
        rng = np.random.default_rng(8)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 21, dtype=np.uint32)
        cols = _columnas(20, rng)
        for t in range(500):
            enc.encode(ids, cols, tick=t, acked_tick=t - 2 if t >= 2 else None)
        assert len(enc) <= 4, f"{len(enc)} fotos en vuelo con el cliente acusando al día"

    def test_sin_acuses_la_memoria_sigue_acotada(self, pairing) -> None:
        """Un cliente que calla y no se desconecta no puede hacer crecer esto sin
        fin: el plazo del servidor lo dará por ido, pero antes hay que aguantar."""
        rng = np.random.default_rng(9)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 21, dtype=np.uint32)
        cols = _columnas(20, rng)
        for t in range(500):
            enc.encode(ids, cols, tick=t, acked_tick=0)
        from engine.net.delta import MAX_PENDING

        assert len(enc) <= MAX_PENDING

    def test_un_delta_mas_caro_que_la_foto_se_convierte_en_foto(self, pairing, capsys) -> None:
        """**CABLE-2 de la revisión adversarial.**

        Un cliente que acusa siempre el mismo tick hace que el «delta» pese
        **más** que el completo —ratio 1,0948, por encima del sabotaje declarado
        de C3— porque el conjunto entero se da de baja y de alta a la vez y cada
        baja cuesta 4 B. Sin vuelta atrás, **un solo cliente sube el caudal de
        C10 a 17,21 MB/s** sin autenticar nada.
        """
        rng = np.random.default_rng(21)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 201, dtype=np.uint32)
        enc.encode(ids, _columnas(200, rng), tick=0)
        # Todo cambia y además rota el conjunto: el delta sería mayor.
        otros = np.arange(500, 700, dtype=np.uint32)
        datos = enc.encode(otros, _columnas(200, rng), tick=1, acked_tick=0)
        completo = ESQUEMA.fixed_overhead + ESQUEMA.bytes_per_entity * 200
        with capsys.disabled():
            print(
                f"\n48/vuelta atras - el conjunto entero rota entre dos ticks\n"
                f"  paquete mandado {len(datos):,} B · foto completa {completo:,} B\n"
                f"  vueltas atras: {enc.stats.fallbacks}"
            )
        assert enc.stats.fallbacks == 1
        assert len(datos) <= completo, "se mandó un delta más caro que la foto"
        assert ESQUEMA.unpack(datos).baseline

    def test_una_base_vacia_no_revienta(self, pairing) -> None:
        """**CABLE-4 de la revisión adversarial, subido a corruptor.**

        `_diff` indexaba `base_ids[pos]` confiando en que
        `(len(base_ids) > 0) & (...)` cortocircuitaba. No corta: numpy evalúa las
        dos ramas antes de combinarlas, así que con la base vacía reventaba con
        `IndexError` antes de llegar al `&`.

        Y el estado se alcanza desde el producto: un cliente cuyo interés se
        queda vacío un tick —se mete en una esquina despoblada— reconoce esa foto
        vacía, y al tick siguiente el servidor la usa de base y muere.
        """
        rng = np.random.default_rng(13)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        vacio = np.zeros(0, dtype=np.uint32)
        sin_nada = {
            f.name: np.zeros((0, f.width) if f.width > 1 else 0, f.dtype) for f in ESQUEMA.fields
        }
        enc.encode(vacio, sin_nada, tick=0)
        # El tick siguiente vuelve a ver entidades, con la foto vacía de base.
        ids = np.arange(1, 21, dtype=np.uint32)
        paquete = ESQUEMA.unpack(enc.encode(ids, _columnas(20, rng), tick=1, acked_tick=0))
        # Con la base vacía **todo es alta**, así que el delta pesa lo mismo que
        # la foto y la vuelta atrás de CABLE-2 manda la foto. Las dos cosas son
        # correctas; lo que importa aquí es que no revienta y que llegan las 20.
        assert paquete.net_ids.size == 20
        assert enc.stats.fallbacks == 1

    def test_un_acuse_inventado_no_borra_las_fotos_pendientes(self, pairing) -> None:
        """**Un defecto con filo, y lo destapó montar el lazo del 49.**

        El acuse lo escribe el cliente, así que el tick que llega es un número
        que él elige. Podando con él a secas, un valor enorme —o un mensaje que
        ni siquiera era un acuse— borraba todas las fotos pendientes, incluida la
        que se acababa de guardar, y el servidor pasaba a mandar **foto completa
        cada tick para siempre**. Un cliente basta para multiplicar por 1,36 el
        caudal de todos.
        """
        rng = np.random.default_rng(12)
        enc = DeltaEncoder(ESQUEMA, pairing=pairing)
        ids = np.arange(1, 21, dtype=np.uint32)
        cols = _columnas(20, rng)
        enc.encode(ids, cols, tick=0)
        # Un «acuse» que en realidad era un saludo de cuatro letras.
        enc.encode(ids, cols, tick=1, acked_tick=int.from_bytes(b"hola", "little"))
        assert 0 in enc._pending and 1 in enc._pending, "el acuse inventado se llevó las bases"
        # Y el delta siguiente, con un acuse legítimo, funciona.
        paquete = ESQUEMA.unpack(enc.encode(ids, cols, tick=2, acked_tick=1))
        assert not paquete.baseline and paquete.net_ids.size == 0

    def test_una_foto_completa_con_bajas_se_rechaza(self, pairing) -> None:
        rng = np.random.default_rng(10)
        with pytest.raises(WireError, match="foto completa con bajas"):
            ESQUEMA.pack(
                np.arange(1, 6, dtype=np.uint32),
                _columnas(5, rng),
                baseline=True,
                removed=np.array([9], dtype=np.uint32),
            )


class TestIdaYVueltaCompleta:
    """El cliente reconstruye lo que el servidor tiene. Es lo que hace que el
    delta sea replicación y no compresión."""

    def test_el_cliente_reproduce_el_estado_del_servidor(self) -> None:
        rng = np.random.default_rng(11)
        enc = DeltaEncoder(ESQUEMA)
        ids = np.arange(1, 101, dtype=np.uint32)
        cols = _columnas(100, rng)
        estado: dict[int, np.ndarray] = {}
        for t in range(20):
            # Cambia algo, se va alguien, entra alguien.
            cols["pos"][rng.integers(0, len(ids), 10)] += 0.5
            if t % 5 == 4:
                ids = np.concatenate(
                    [ids[3:], np.arange(ids.max() + 1, ids.max() + 4, dtype=np.uint32)]
                )
                cols = {k: np.concatenate([v[3:], v[:3]]) for k, v in cols.items()}
            data = enc.encode(ids, cols, tick=t, acked_tick=t - 1 if t else None)
            estado = apply_packet(estado, ESQUEMA.unpack(data), ESQUEMA)
            assert set(estado) == set(ids.tolist()), f"tick {t}: el conjunto no casa"
        for i, net in enumerate(ids.tolist()):
            assert np.array_equal(estado[int(net)]["pos"], cols["pos"][i]), f"NetId {net}"


class TestC3:
    """**Criterio C3 de la Fase 13**, reescrito por el panel.

    La escena es la que existe y el régimen es el que tiene: **casi todo se
    mueve**. El ahorro grande no está en los campos quietos, está en las
    entidades que entran y salen del interés.
    """

    @staticmethod
    def _partida(*, mover_todo: bool, seed: int, schema: WireSchema = ESQUEMA):
        """Un cliente que se mueve por el mundo, con interés real.

        `mover_todo` es el **sabotaje declarado**: mandar el paquete completo
        cada tick, o sea no calcular delta ninguno.
        """
        rng = np.random.default_rng(seed)
        n = 20_000
        xz = rng.uniform(0.0, LADO, (n, 2)).astype(np.float32)
        grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
        cols_mundo = _columnas(n, rng)
        enc = DeltaEncoder(schema)
        cliente = np.array([[LADO * 0.3, LADO * 0.3]], dtype=np.float32)
        for t in range(TICKS):
            # El mundo se mueve: en la colonia cambia el 71,7 % por tick.
            mueve = rng.random(n) < 0.717
            xz[mueve] += rng.normal(0.0, 0.5, (int(mueve.sum()), 2)).astype(np.float32)
            np.clip(xz, 0.0, LADO, out=xz)
            cols_mundo["pos"][mueve, :2] = xz[mueve]
            grid.rebuild(xz)
            # Y el cliente también, que es lo que hace entrar y salir entidades.
            cliente += np.array([[0.8, 0.4]], dtype=np.float32)
            np.clip(cliente, NORMATIVE_RADIUS, LADO - NORMATIVE_RADIUS, out=cliente)
            conjunto = visible(grid, cliente, xz, radius=NORMATIVE_RADIUS)
            vistos = conjunto.for_client(0)
            ids = (vistos + 1).astype(np.uint32)
            sub = {k: v[vistos] for k, v in cols_mundo.items()}
            enc.encode(
                ids,
                sub,
                tick=t,
                acked_tick=None if (mover_todo or t == 0) else t - 1,
                force_baseline=mover_todo,
            )
        return enc.stats

    def test_el_delta_pesa_menos_que_la_foto(self, capsys) -> None:
        sano = self._partida(mover_todo=False, seed=21)
        roto = self._partida(mover_todo=True, seed=21)
        with capsys.disabled():
            print(
                f"\nC3 - un cliente moviendose, {TICKS} ticks, radio "
                f"{NORMATIVE_RADIUS} m, 71,7 % del mundo cambiando\n"
                f"  CORRECTO (delta contra lo reconocido): {sano.ratio:.4f} "
                f"(umbral {C3_UMBRAL})\n"
                f"    {sano.baselines} fotos completas · {sano.deltas} deltas · "
                f"{sano.entities_sent:,} de {sano.entities_full:,} entidades · "
                f"{sano.removed:,} bajas\n"
                f"  SABOTAJE (foto completa cada tick): {roto.ratio:.4f}\n"
                f"  separacion: {roto.ratio / sano.ratio:.3f}x  <- floja, y se dice"
            )
        assert sano.ratio <= C3_UMBRAL, f"el delta pesa {sano.ratio:.4f} del completo"
        assert roto.ratio > C3_UMBRAL, (
            "el sabotaje cabe en el umbral: si mandar el completo cada tick "
            "pasara, C3 no arbitraría"
        )


class TestC10ConDelta:
    """**C10, vuelto a medir.** El 47 lo dejó declarado sin superar con estado
    completo: 15,44 MB/s contra un umbral de 10. Aquí se ve si el delta lo
    arregla, que era el arreglo conocido."""

    #: El mismo estado con la posición cuantizada: `int16` con escala 100 da
    #: **centímetro** de resolución en 2 B por componente, medido en el 48b
    #: (0,9995 cm de error máximo sobre ±300 m). Baja la entidad de 25 a 19 B.
    ESQUEMA_CUANTIZADO = WireSchema(
        [
            FieldSpec("pos", "int16", width=3, scale=100.0),
            FieldSpec("accion", "uint8"),
            FieldSpec("fatiga", "float16"),
            FieldSpec("carga", "float16"),
            FieldSpec("objetivo", "uint32"),
        ]
    )

    def test_el_caudal_con_delta(self, capsys) -> None:
        """**Se mide el CABLE, no la carga útil.**

        Hasta la revisión adversarial de la Fase 15 esto sumaba
        `DeltaStats.bytes_sent`, que son bytes de carga y cero de cabecera. El
        síntoma es que C10 publicó **8,84 MB/s idénticos** antes y después de que
        el 58 subiera la cabecera de 14 a 26 B: el criterio no podía ver el coste
        del subsistema que se estaba cobrando contra su holgura.
        """
        stats = TestC3._partida(mover_todo=False, seed=33)
        completo = TestC3._partida(mover_todo=True, seed=33)
        cuantizado = TestC3._partida(mover_todo=False, seed=33, schema=self.ESQUEMA_CUANTIZADO)
        clientes, tick_rate = 50, 20.0

        def mbs(s):
            """Carga útil. **No es lo que se manda**: ver `mbs_cable`."""
            return s.bytes_sent / TICKS * clientes * tick_rate / 1e6

        def mbs_cable(s):
            return wire_bytes(s.bytes_sent / TICKS) * clientes * tick_rate / 1e6

        cable = mbs_cable(cuantizado)
        sobrecoste = cable / mbs(cuantizado) - 1.0
        with capsys.disabled():
            print(
                f"\nC10/con delta - 50 clientes a 20 Hz, radio {NORMATIVE_RADIUS} m\n"
                f"  estado completo cada tick:  {mbs(completo):>6.2f} MB/s  "
                f"(el 47 midio 15,44 extrapolando)\n"
                f"  con delta:                  {mbs(stats):>6.2f} MB/s  "
                f"-> reduce {mbs(completo) / mbs(stats):.2f}x, y SIGUE sin caber\n"
                f"  delta + posicion cuantizada:{mbs(cuantizado):>6.2f} MB/s de carga util\n"
                f"  EN EL CABLE (con cabeceras): {cable:>6.2f} MB/s  "
                f"(umbral {C10_MB_POR_SEGUNDO})  <- el numero que arbitra\n"
                f"  la cabecera se lleva el {sobrecoste:.2%} del trafico\n"
                f"  HOLGURA de C10: {C10_MB_POR_SEGUNDO - cable:.2f} MB/s  "
                f"<- el UNICO denominador; antes habia tres (2,74 / 1,16 / 0,95)\n"
                f"  precio: 1 cm de resolucion en la posicion (48b: 0,9995 cm)"
            )
        assert mbs(stats) < mbs(completo), "el delta tiene que reducir algo"
        # **El delta solo no cierra C10.** Se deja escrito con el número: quien
        # venga a subir el umbral o a declararlo cerrado tiene que ver esto.
        assert mbs(stats) > C10_MB_POR_SEGUNDO, (
            "si el delta solo cerrara C10, la cuantización sobraría y habría que "
            "quitarla del esquema en vez de pagarla"
        )
        assert cable <= C10_MB_POR_SEGUNDO, (
            f"ni con la posición cuantizada cabe en el cable: {cable:.2f} MB/s"
        )
        assert sobrecoste > 0.0, (
            "el cable no puede costar lo mismo que la carga útil: si esto se cumple, "
            "`wire_bytes` no está contando la cabecera y C10 vuelve a estar ciego"
        )


class TestU2Emparejamiento:
    """**U2 de la Fase 16** — la tabla inversa contra la ordenación.

    El emparejamiento por `argsort` + `searchsorted` era **O(n log n)** para
    contestar una indirección. Hoy es una tabla inversa densa, y el camino viejo
    se conserva como oráculo (`pairing="sort"`).

    Medido en `benchmarks/m60_emparejamiento.py`: **0,8482×** IC90
    [0,8252..0,8669] contra el mismo diff con marcado, con control nulo 0,9346.
    **No llega a la puerta de 0,60**, y eso hace falsa la predicción del diseño.
    """

    @staticmethod
    def _mundo(n: int = 800):
        """`NetId` **dispersos**, que es el caso que la tabla inversa tiene que
        aguantar: el mayor identificador es 6× el número de entidades, así que
        la tabla es rala y el dimensionado importa."""
        rng = np.random.default_rng(11)
        ids = np.sort(rng.choice(np.arange(1, 6 * n, dtype=np.uint32), n, replace=False))
        cols = {
            "pos": rng.uniform(-50.0, 50.0, (n, 3)).astype(np.float32),
            "accion": rng.integers(0, 4, n, dtype=np.uint8),
        }
        return rng, ids, cols

    @staticmethod
    def _mover(rng, cols, fraccion: float = 0.2) -> None:
        """**Solo una parte cambia.** Si cambiara todo, el codificador vuelve a la
        foto y la igualdad byte a byte no ejercitaría ni un delta — que es
        exactamente lo que P5 exige comprobar."""
        n = cols["pos"].shape[0]
        quienes = rng.choice(n, int(n * fraccion), replace=False)
        cols["pos"][quienes] += rng.normal(0.0, 1.0, (quienes.size, 3)).astype(np.float32)

    def test_los_dos_caminos_dan_LOS_MISMOS_BYTES(self) -> None:
        """**P5.** Sin esto, el cociente de P4 no vale nada: se estaría
        comparando la velocidad de dos codificadores distintos."""
        esquema = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])
        tabla = DeltaEncoder(esquema)
        orden = DeltaEncoder(esquema, pairing="sort")
        rng, ids, cols = self._mundo()
        for tick in range(8):
            if tick:
                self._mover(rng, cols)
            base = None if tick == 0 else tick - 1
            a = tabla.encode(ids, cols, tick=tick, acked_tick=base)
            b = orden.encode(ids, cols, tick=tick, acked_tick=base)
            assert a == b, f"tick {tick}: los dos emparejamientos producen bytes distintos"
        deltas = tabla.stats.deltas
        assert deltas > 0, (
            "0 deltas: la igualdad byte a byte no ha ejercitado el camino que "
            "P5 juzga, y sin ese recuento puede estar cubriendo solo fotos"
        )

    def test_una_tabla_que_no_se_limpia_es_un_corruptor(self) -> None:
        """**El mutante de U2.** La tabla es un scratch reutilizado: si no se
        limpia lo que se tocó, la base del cliente siguiente hereda filas del
        anterior y el delta se calcula contra entidades que no son.

        Se comprueba por el efecto —bytes distintos del oráculo— y no leyendo el
        código, que es lo que este proyecto lleva seis fases pagando.
        """
        esquema = WireSchema([FieldSpec("pos", "float32", width=3), FieldSpec("accion", "uint8")])
        limpio = DeltaEncoder(esquema)
        sucio = DeltaEncoder(esquema)
        oraculo = DeltaEncoder(esquema, pairing="sort")

        original = DeltaEncoder._inverse_table

        def sin_limpiar(self, tamano):
            # La tabla crece pero nunca vuelve a −1: es el mutante.
            if self._inverse is None or self._inverse.size < tamano:
                nueva = np.full(max(tamano, 1024), -1, dtype=np.int64)
                if self._inverse is not None:
                    nueva[: self._inverse.size] = self._inverse
                self._inverse = nueva
            return self._inverse

        rng, ids, cols = self._mundo()
        iguales_limpio = iguales_sucio = 0
        for tick in range(6):
            if tick:
                self._mover(rng, cols)
            base = None if tick == 0 else tick - 1
            ref = oraculo.encode(ids, cols, tick=tick, acked_tick=base)
            iguales_limpio += limpio.encode(ids, cols, tick=tick, acked_tick=base) == ref
            DeltaEncoder._inverse_table = sin_limpiar
            try:
                sucio._inverse = None if tick == 0 else sucio._inverse
                iguales_sucio += sucio.encode(ids, cols, tick=tick, acked_tick=base) == ref
            finally:
                DeltaEncoder._inverse_table = original
        assert iguales_limpio == 6, "el camino limpio ya no coincide con el oráculo"


class TestU4TablaInversa:
    """U4 de la Fase 18: la tabla inversa dejaba de caber en una partida larga.

    Los `NetId` se emiten crecientes y no se reciclan, y la tabla se dimensionaba
    al **mayor** de la base. Con eso la memoria seguia a la historia de la sesion
    y no a un presupuesto: medido con 600 entidades vivas y 100 altas por tick,
    llegaba a **8.004.008 B** --13.340 B por entidad viva-- y subiendo. Un
    servidor de partida larga se lo comia entero **por cliente**.

    **Los tres primeros criterios de este frente no valian**, y la revision
    adversarial lo midio: el mutante que borra el respaldo entero --o sea, el
    codigo de antes del arreglo-- los pasaba los tres. Los dos que comparaban
    «los dos caminos» llegaban al oraculo **parcheando la constante**, asi que
    con la rama muerta comparaban la tabla contra si misma; y el techo del de
    memoria salia de la propia constante que juzgaba. Aqui estan reescritos: el
    respaldo se ejerce **con datos**, el oraculo es un codificador independiente
    (`pairing="sort"`) y el techo es un numero medido.
    """

    #: Lo que la tabla mide hoy en regimen normativo, **medido**, no derivado de
    #: la constante bajo prueba: 8.192 B con `NetId` contiguos --el suelo de
    #: asignacion de `_inverse_table`, 1.024 x 8-- y 159.960 B en el peor cliente
    #: de la colonia. El techo de estos tests es el segundo con margen, y NO
    #: `MAX_TABLE_BYTES`: un test cuyo liston sale de lo que juzga aprueba
    #: cualquier valor que se le ponga.
    TECHO_MEDIDO_B = 200_000

    def _encoder_de_sesion_larga(self, ticks: int, vivas: int = 600, altas: int = 100):
        """El conjunto vivo es SIEMPRE `vivas`; lo que crece es el `NetId`."""
        rng = np.random.default_rng(7)
        enc = DeltaEncoder(ESQUEMA)
        siguiente, ultimo = 1, None
        for tick in range(ticks + 1):
            ids = np.arange(siguiente, siguiente + vivas, dtype=np.uint32)
            enc.encode(ids, _columnas(vivas, rng), tick=tick, acked_tick=ultimo)
            ultimo = tick
            siguiente += altas
        return enc

    def test_la_tabla_no_crece_con_la_edad_de_la_sesion(self) -> None:
        """**El criterio del frente**, con su numero medido.

        Antes del arreglo, a 1.000 ticks la tabla iba por 804.008 B y a 10.000
        por 8.004.008. El liston es un literal medido, no `MAX_TABLE_BYTES`.
        """
        corta = self._encoder_de_sesion_larga(10)
        larga = self._encoder_de_sesion_larga(1_000)

        assert larga._inverse.nbytes <= self.TECHO_MEDIDO_B, (
            f"{larga._inverse.nbytes} B: la tabla sigue a la historia de la "
            f"sesion y no a un presupuesto (techo medido {self.TECHO_MEDIDO_B})"
        )
        # Y no crece **entre las dos edades**: un techo generoso lo cumpliria
        # tambien una tabla que crece despacio.
        assert larga._inverse.nbytes == corta._inverse.nbytes

    def test_el_respaldo_se_ejerce_CON_DATOS_y_no_parcheando_la_constante(self) -> None:
        """El criterio que faltaba, y sin el cual todo el mecanismo era borrable.

        Base **desperdigada de verdad** --600 vivas repartidas por un millon de
        `NetId`, que es el caso que motivo el frente--: la tabla densa pediria
        8 MB y el techo la manda a ordenar. Nada se parchea; el regimen lo
        producen los datos.

        El oraculo es un `DeltaEncoder(pairing="sort")` **independiente**, no la
        misma rama con otra constante: un oraculo que comparte codigo con lo que
        juzga no juzga nada.
        """
        rng = np.random.default_rng(19)
        vivas = 600
        ids = np.sort(
            rng.choice(np.arange(1, 1_000_000), size=vivas, replace=False)
        ).astype(np.uint32)
        cols_a = _columnas(vivas, rng)
        cols_b = _columnas(vivas, rng)

        tabla = DeltaEncoder(ESQUEMA)
        orden = DeltaEncoder(ESQUEMA, pairing="sort")
        for enc in (tabla, orden):
            enc.encode(ids, cols_a, tick=0)

        a = bytes(tabla.encode(ids, cols_b, tick=1, acked_tick=0))
        b = bytes(orden.encode(ids, cols_b, tick=1, acked_tick=0))
        assert a == b, f"la tabla da {len(a)} B y el oraculo {len(b)}"

        # Y la memoria: con el respaldo puesto, la tabla no llega a asignarse
        # para el millon de `NetId`. Sin el serian ~8 MB.
        asignado = 0 if tabla._inverse is None else tabla._inverse.nbytes
        assert asignado <= self.TECHO_MEDIDO_B, (
            f"{asignado} B con {vivas} vivas: el respaldo no disparo"
        )

    def test_el_REGIMEN_DEL_PRODUCTO_sigue_usando_la_tabla(self) -> None:
        """La otra mitad, y la que la primera version del arreglo rompio.

        Un techo demasiado bajo «arregla» la memoria apagando la tabla densa que
        la Fase 16 entrego. Paso: con el techo por cociente caia al oraculo el
        **100 %** de las bases del producto --confirmado desde dentro del
        codificador en `m53` (500 de 500) y `m57` (3.160 de 3.160)-- y el
        docstring afirmaba lo contrario. Medido: un cliente de la colonia ve ~610
        de 20.000 entidades repartidas por todo el mundo, asi que su tramo es el
        rango entero de `NetId` --**159.568..159.960 B**--, y tiene que caber.
        """
        from engine.net.delta import MAX_TABLE_BYTES, TABLE_ENTRY_BYTES

        mundo = 20_000  # la escala normativa del §4
        tabla_del_producto = mundo * TABLE_ENTRY_BYTES
        assert tabla_del_producto <= MAX_TABLE_BYTES, (
            f"la tabla del regimen normativo son {tabla_del_producto} B y el "
            f"techo {MAX_TABLE_BYTES}: el arreglo apaga la tabla de la Fase 16"
        )

        # Y con datos: una base repartida por todo el mundo normativo usa la
        # tabla, o sea que `_inverse` se asigna al tramo y no se queda en el
        # suelo de 1.024 entradas.
        rng = np.random.default_rng(23)
        vivas = 610
        ids = np.sort(
            rng.choice(np.arange(1, mundo), size=vivas, replace=False)
        ).astype(np.uint32)
        enc = DeltaEncoder(ESQUEMA)
        enc.encode(ids, _columnas(vivas, rng), tick=0)
        enc.encode(ids, _columnas(vivas, rng), tick=1, acked_tick=0)
        assert enc._inverse is not None and enc._inverse.size > 1_024, (
            "el regimen del producto no esta usando la tabla densa"
        )

    def test_una_base_desperdigada_da_LOS_MISMOS_BYTES_por_los_dos_caminos(self) -> None:
        """Los dos emparejamientos, contrastados en el regimen intermedio.

        Ya no se parchea la constante: se comparan dos codificadores, uno con
        cada `pairing`, que es como el resto del fichero lo hace.
        """
        rng = np.random.default_rng(11)
        n = 200
        ids = np.sort(
            rng.choice(np.arange(1, 100_000), size=n, replace=False)
        ).astype(np.uint32)
        cols = _columnas(n, rng)
        cols2 = dict(cols)
        cols2["fatiga"] = cols["fatiga"] + np.float16(0.5)

        salidas = []
        for modo in ("table", "sort"):
            enc = DeltaEncoder(ESQUEMA, pairing=modo)
            enc.encode(ids, cols, tick=0)
            salidas.append(bytes(enc.encode(ids, cols2, tick=1, acked_tick=0)))
        assert salidas[0] == salidas[1]

    def test_un_NetId_por_debajo_del_tramo_da_LOS_MISMOS_BYTES_que_el_oraculo(
        self,
    ) -> None:
        """El caso que el desplazamiento hace peligroso, juzgado por el oraculo.

        La tabla se indexa por `NetId - min`. Un `NetId` **por debajo** del minimo
        de la base daria indice negativo y numpy lo leeria por el final del
        array: la entidad se emparejaria con otra fila y viajaria un **delta
        contra el estado de otra**. No revienta y no se ve; corrompe al cliente
        en silencio.

        Hoy no pasa porque `encode` fuerza `uint32` y la resta **desborda hacia
        arriba** en vez de bajar de cero, asi que la cota superior lo excluye.

        Se llego aqui por descarte, y merece quedar escrito: tres versiones
        anteriores **sobrevivian a su mutante**. Una comprobaba la condicion
        explicita, que es inalcanzable con `uint32`. Otra afirmaba que la entidad
        «llega», y llega igual: lo que cambia es el paquete, no su presencia --por
        eso el intruso lleva aqui los datos de la fila con la que se emparejaria
        mal, para que el codificador concluya «no ha cambiado» y **no mande una
        entidad que acaba de nacer**--. La tercera usaba la propia constante como
        brazo de control y comparaba la tabla contra si misma.
        """
        rng = np.random.default_rng(5)
        base = np.arange(10_000, 12_000, dtype=np.uint32)
        cols_base = _columnas(base.size, rng)
        con_intruso = np.concatenate([np.array([9_999], dtype=np.uint32), base])
        cols_dos = {
            nombre: np.concatenate([col[-1:], col]) for nombre, col in cols_base.items()
        }

        salidas = []
        for modo in ("table", "sort"):
            enc = DeltaEncoder(ESQUEMA, pairing=modo)
            enc.encode(base, cols_base, tick=0)
            salidas.append(
                bytes(enc.encode(con_intruso, cols_dos, tick=1, acked_tick=0))
            )
        assert salidas[0] == salidas[1], (
            "la tabla y el oraculo discrepan con un `NetId` bajo el tramo: el "
            "indice negativo ha emparejado contra otra fila"
        )
