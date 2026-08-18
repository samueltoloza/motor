"""Banco del subsistema 52a de la Fase 14 — el bucle arreglado.

Dos cambios locales que el panel del diseño encontró midiendo, y que se entregan
**antes** que la codificación por lotes por una razón de método: comparar una
arquitectura nueva contra una línea base que ya sé que tiene dos defectos es
medir mi propia ventaja. Aquí se establece la línea base honesta contra la que
el 52b tendrá que ganarse el sitio.

## Qué se arregla

| Qué | Dónde | Lo que midió el panel |
|---|---|---|
| `np.isin` → marcado de lo que `_diff` ya calculó | `delta.py` | 11,91 → 0,90 ms sobre 30.900 |
| `ack_bits()` izado del bucle de fragmentos | `protocol.py` | cociente 0,376× [0,203..0,476] |

**Los números del panel se miden sobre 30.900 elementos —el CSR entero— y el
producto llama a `_diff` por cliente, con ~618.** No son el mismo régimen y aquí
se mide el del producto, que es el que decide. Lo que salga, sale.

## Por qué cada estadístico es el que es

La Fase 13 cerró con una regla que costó tres intentos: **un estadístico tiene
que medir lo que su nombre dice**. Aquí eso obliga a usar dos formas distintas
para los dos arreglos, y no la misma por comodidad:

- **El de las bajas es un cociente pareado**, porque hay dos caminos ejecutables
  que hacen lo mismo y se pueden alternar muestra a muestra en el mismo proceso.
- **El del acuse es una CUENTA**, no un tiempo. La propiedad es «`ack_bits()` se
  llama una vez por `send`, no una por fragmento», y una cuenta no depende del
  estado térmico, no necesita banda y **el mutante que devuelve la llamada al
  bucle la rompe siempre**. Cronometrarlo habría metido la deriva de esta máquina
  —hasta 16,7× dentro de una sola corrida, medido por el panel— dentro de un
  veredicto que no la necesita.
"""

import statistics
import time

import numpy as np

from engine.net import (
    Connection,
    DeltaEncoder,
    FieldSpec,
    WireSchema,
    removed_by_marking,
)
from engine.net.delta import removed_by_scan
from engine.net.interest import NORMATIVE_RADIUS, visible
from engine.net.protocol import ACK_WINDOW, Header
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

#: La terna normativa de la fase (diseño v2 §3). Va con todo número que se
#: publique: el mismo código con otro radio da otro coste por cliente.
ENTIDADES = 20_000
CLIENTES = 50
LADO, CELDA = 240.0, 12.0
#: Fracción que cambia por tick, parámetro normativo NUEVO de la Fase 14. Sin
#: él, un banco puede mandar 16 B por cliente y llamarlo el caso normal — que es
#: exactamente lo que hacía el banco del que salió el «14,2 ms» heredado.
FRACCION_MOVIL = 0.717

#: Tamaño de paquete de la terna normativa, medido por el panel con el
#: codificador real: 10.675–11.116 B, o sea **F = 10 fragmentos** (§3).
PAQUETE_NORMATIVO = 10_900

#: Rondas del banco pareado. **Par**, con inversión de orden intra-par
#: (Constitución §4.2).
RONDAS = 12


def _mundo(seed: int):
    """La escena normativa: rejilla reconstruida y clientes repartidos."""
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


def _mover(rng, xz, grid, columnas) -> None:
    """Un tick de simulación: mueve la fracción normativa y rehace la rejilla."""
    cuantos = int(ENTIDADES * FRACCION_MOVIL)
    quienes = rng.choice(ENTIDADES, cuantos, replace=False)
    xz[quienes] += rng.normal(0.0, 0.6, (cuantos, 2)).astype(np.float32)
    np.clip(xz, 0.0, LADO, out=xz)
    columnas["pos"][:, :2] = xz
    grid.rebuild(xz)


def _vistas(grid, clientes, xz) -> list[np.ndarray]:
    conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
    return [conjunto.for_client(i) for i in range(CLIENTES)]


class TestBajas:
    """El primer arreglo: quién se fue, sin volver a buscarlo."""

    def test_los_dos_caminos_dan_las_mismas_bajas_y_en_el_mismo_orden(self) -> None:
        """**El oráculo de corrección, y el orden es la mitad del criterio.**

        El panel midió que `within_radius` devuelve los miembros **no ordenados
        en 50 de 50 clientes** —salen en orden de anillo de celdas—, así que una
        implementación que devolviera las bajas ordenadas daría otros bytes sin
        dar ningún error. Comparar solo los conjuntos dejaría pasar ese mutante.
        """
        rng = np.random.default_rng(11)
        for _ in range(20):
            base = rng.permutation(np.arange(1, 400, dtype=np.uint32))[:200]
            siguen = rng.permutation(base)[: rng.integers(0, 200)]
            nuevos = rng.integers(400, 900, rng.integers(0, 50), dtype=np.uint32)
            ids = np.concatenate([siguen, nuevos]).astype(np.uint32)

            orden = np.argsort(base, kind="stable")
            base_ordenada = base[orden]
            pos = np.clip(np.searchsorted(base_ordenada, ids), 0, len(base_ordenada) - 1)
            conocidos = base_ordenada[pos] == ids

            marcando = removed_by_marking(base, orden[pos[conocidos]])
            barriendo = removed_by_scan(base, ids)
            assert np.array_equal(marcando, barriendo), (
                f"las bajas no coinciden:\n  marcando  {marcando}\n  barriendo {barriendo}"
            )

    def test_el_codificador_saca_los_mismos_bytes_por_los_dos_caminos(self) -> None:
        """Igualdad **byte a byte** sobre el producto, no sobre las funciones.

        Es la forma que N1 usará para el lote, ensayada aquí donde el cambio es
        pequeño: si los bytes coinciden, el arreglo no puede haber cambiado el
        significado de nada.
        """
        rng, xz, grid, clientes, columnas = _mundo(3)
        rapidos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
        lentos = [DeltaEncoder(ESQUEMA, scan_removals=True) for _ in range(CLIENTES)]

        for tick in range(6):
            _mover(rng, xz, grid, columnas)
            for i, vistos in enumerate(_vistas(grid, clientes, xz)):
                sub = {k: v[vistos] for k, v in columnas.items()}
                netids = (vistos + 1).astype(np.uint32)
                acuse = tick - 1 if tick else None
                a = rapidos[i].encode(netids, sub, tick=tick, acked_tick=acuse)
                b = lentos[i].encode(netids, sub, tick=tick, acked_tick=acuse)
                assert a == b, f"tick {tick}, cliente {i}: {len(a)} B contra {len(b)} B"

    def test_marcar_es_mas_barato_que_barrer(self, capsys) -> None:
        """**El cociente pareado del 52a**, en el régimen del producto.

        Se cronometra la partida entera de un tick —los 50 clientes— porque es la
        unidad que el presupuesto tiene: un cociente por llamada suelta de 618
        elementos no dice si el tick cabe.

        El control nulo va dentro: el mismo camino contra sí mismo. Sin él, un
        cociente de 0,9 no se distingue del ruido de esta máquina, que el panel
        midió en 16,7× dentro de una sola corrida.
        """
        rng, xz, grid, clientes, columnas = _mundo(5)
        rapidos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]
        lentos = [DeltaEncoder(ESQUEMA, scan_removals=True) for _ in range(CLIENTES)]
        nulos = [DeltaEncoder(ESQUEMA) for _ in range(CLIENTES)]

        def tanda(encoders, vistas, tick: int) -> float:
            t0 = time.perf_counter()
            for i, vistos in enumerate(vistas):
                sub = {k: v[vistos] for k, v in columnas.items()}
                encoders[i].encode(
                    (vistos + 1).astype(np.uint32),
                    sub,
                    tick=tick,
                    acked_tick=tick - 1 if tick else None,
                )
            return (time.perf_counter() - t0) * 1000.0

        # Rodaje: los tres brazos necesitan base antes de que nada se cronometre.
        for tick in range(3):
            _mover(rng, xz, grid, columnas)
            vistas = _vistas(grid, clientes, xz)
            for enc in (rapidos, lentos, nulos):
                tanda(enc, vistas, tick)

        marcar, barrer, nulo = [], [], []
        for ronda in range(RONDAS):
            tick = 3 + ronda
            _mover(rng, xz, grid, columnas)
            vistas = _vistas(grid, clientes, xz)
            # Orden invertido intra-par: sin esto el primer brazo paga siempre el
            # mismo estado de caché y el calentamiento se le atribuye entero.
            if ronda % 2 == 0:
                marcar.append(tanda(rapidos, vistas, tick))
                barrer.append(tanda(lentos, vistas, tick))
                nulo.append(tanda(nulos, vistas, tick))
            else:
                nulo.append(tanda(nulos, vistas, tick))
                barrer.append(tanda(lentos, vistas, tick))
                marcar.append(tanda(rapidos, vistas, tick))

        p50_marcar = statistics.median(marcar)
        p50_barrer = statistics.median(barrer)
        cociente = p50_marcar / p50_barrer
        control = statistics.median(nulo) / p50_marcar
        with capsys.disabled():
            print(
                f"\n52a/bajas - cociente pareado, {ENTIDADES:,} entidades, "
                f"{CLIENTES} clientes, radio {NORMATIVE_RADIUS} m, "
                f"{FRACCION_MOVIL:.1%} moviendose\n"
                f"  estado termico: no controlado, portatil pasivo\n"
                f"  BARRER (np.isin, el camino anterior): {p50_barrer:.4f} ms "
                f"[{min(barrer):.4f}..{max(barrer):.4f}]\n"
                f"  MARCAR (lo que _diff ya calculo): {p50_marcar:.4f} ms "
                f"[{min(marcar):.4f}..{max(marcar):.4f}]\n"
                f"  cociente marcar/barrer: {cociente:.4f}x\n"
                f"  CONTROL NULO (marcar contra si mismo): {control:.4f}x\n"
                f"  el panel midio 0,076x sobre 30.900 elementos; aqui el producto "
                f"llama por cliente, con ~{int(np.median([len(v) for v in vistas]))}"
            )
        # El umbral es el control nulo, no un absoluto: el arreglo tiene que
        # separarse del ruido de esta maquina, medido en la misma corrida.
        assert cociente < control, (
            f"marcar no se separa del ruido: {cociente:.4f}x contra un control "
            f"nulo de {control:.4f}x. Sin separacion no hay medicion."
        )


class TestAcuseIzado:
    """El segundo arreglo: `ack_bits()` una vez por envío, no una por fragmento."""

    @staticmethod
    def _conectados() -> tuple[Connection, int]:
        """Una conexión con historia de acuse, y cuántos fragmentos manda."""
        conn = Connection()
        otro = Connection()
        for _ in range(ACK_WINDOW + 4):
            for datagrama in otro.send(b"x" * 16):
                conn.receive(datagrama)
        # **El tamaño de paquete normativo, no uno redondo.** El panel midió el
        # codificador real sobre la terna y salieron 10.675–11.116 B, de donde
        # sale el F = 10 del §3. Un `MAX_PAYLOAD * 10` habría dado 11 fragmentos
        # y el número publicado no sería el del producto.
        return conn, len(conn.send(b"y" * PAQUETE_NORMATIVO))

    def test_ack_bits_se_calcula_una_vez_por_envio(self, monkeypatch) -> None:
        """**La cuenta que caza al mutante.**

        Devolver la llamada al bucle de fragmentos no cambia ni un byte del
        cable, no rompe ningún test de protocolo y no da error: solo cuesta.
        Por eso el vigilante tiene que ser la cuenta de llamadas y no los bytes.
        """
        conn, _ = self._conectados()
        llamadas = {"n": 0}
        original = Connection.ack_bits

        def contando(self):
            llamadas["n"] += 1
            return original(self)

        monkeypatch.setattr(Connection, "ack_bits", contando)
        datagramas = conn.send(b"z" * PAQUETE_NORMATIVO)
        assert len(datagramas) > 1, "el escenario tiene que fragmentar o no prueba nada"
        assert llamadas["n"] == 1, (
            f"{llamadas['n']} llamadas a ack_bits() para {len(datagramas)} fragmentos: "
            f"esta dentro del bucle otra vez"
        )

    def test_izarlo_no_cambia_lo_que_va_en_la_cabecera(self) -> None:
        """El control de que el arreglo es una optimización y no un cambio.

        `ack_bits()` solo depende de lo **recibido**, y durante un `send` no se
        recibe nada: los fragmentos tienen que llevar el mismo mapa que llevaban
        cuando se calculaba uno a uno.
        """
        conn, _ = self._conectados()
        esperado = conn.ack_bits()
        datagramas = conn.send(b"z" * PAQUETE_NORMATIVO)
        mapas = {Header.unpack(d)[0].ack_bits for d in datagramas}
        assert mapas == {esperado}, f"mapas distintos entre fragmentos: {mapas}"

    def test_lo_que_ahorra_va_con_su_cuenta(self, capsys) -> None:
        """La aritmética del ahorro, publicada. No es una puerta: es el dato."""
        _, fragmentos = self._conectados()
        antes = ACK_WINDOW * fragmentos * CLIENTES
        despues = ACK_WINDOW * CLIENTES
        with capsys.disabled():
            print(
                f"\n52a/acuse - recorridos de la ventana por tick, "
                f"{CLIENTES} clientes x {fragmentos} fragmentos\n"
                f"  dentro del bucle: {antes:,} iteraciones\n"
                f"  izado:            {despues:,} iteraciones\n"
                f"  factor: {antes / despues:.0f}x menos, y ni un byte de diferencia"
            )
        assert despues * fragmentos == antes
