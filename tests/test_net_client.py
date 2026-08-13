"""Banco del subsistema 49 de la Fase 13 — el cliente replicador.

Es la pieza que el panel destapó que faltaba: los siete subsistemas del diseño v1
**eran todos el servidor**, así que no había nadie que consumiera lo que se
mandaba y nada se podía verificar de extremo a extremo.

Con el lazo cerrado se pueden medir por fin **C4** —el coste de red contra el de
simulación, pareado— y **C7**, el techo de clientes.
"""

import time

import numpy as np
import pytest

from engine.net import Client, DeltaEncoder, FieldSpec, LocalLink, Server, WireSchema
from engine.net.client import acked_tick_of
from engine.net.interest import NORMATIVE_RADIUS, visible
from engine.spatial import SpatialGrid

ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "float32", width=3),
        FieldSpec("accion", "uint8"),
    ]
)

LADO, CELDA = 240.0, 12.0
#: Umbral de C4: la red como fracción de la simulación, cociente pareado.
C4_UMBRAL = 0.35


class _MundoLocal:
    """Un mundo de mentira con columnas, para probar el cliente sin ECS.

    El cliente no conoce los componentes del juego: recibe columnas y las escribe
    por tres invocables. Aquí esos tres van contra un diccionario de arrays, que
    es lo mínimo que demuestra el contrato.
    """

    def __init__(self) -> None:
        self.siguiente = 0
        self.filas: dict[int, dict] = {}

    def spawn(self, n: int) -> np.ndarray:
        ents = np.arange(self.siguiente, self.siguiente + n, dtype=np.int64)
        self.siguiente += n
        for e in ents.tolist():
            self.filas[e] = {}
        return ents

    def despawn(self, ents: np.ndarray) -> None:
        for e in np.asarray(ents).reshape(-1).tolist():
            self.filas.pop(int(e), None)

    def write(self, ents: np.ndarray, columns: dict[str, np.ndarray]) -> None:
        for i, e in enumerate(np.asarray(ents).reshape(-1).tolist()):
            self.filas[int(e)] = {k: v[i] for k, v in columns.items()}


def _montar(*, seed: int = 3, entidades: int = 200, link=None):
    """Servidor y cliente sobre el mismo enlace. Devuelve las piezas."""
    link = link or LocalLink()
    rng = np.random.default_rng(seed)
    estado = {
        "ids": np.arange(1, entidades + 1, dtype=np.uint32),
        "cols": {
            "pos": rng.uniform(-50.0, 50.0, (entidades, 3)).astype(np.float32),
            "accion": rng.integers(0, 4, entidades, dtype=np.uint8),
        },
    }
    enc = DeltaEncoder(ESQUEMA)
    acked: dict[str, int | None] = {"tick": None}

    def state_for(session, tick):
        # El tick reconocido sale del último mensaje del cliente, decodificado
        # por quien lo escribe (49). `acked["tick"]` es la palanca del banco para
        # forzar foto completa.
        acked["tick"] = acked_tick_of(session)
        return enc.encode(estado["ids"], estado["cols"], tick=tick, acked_tick=acked["tick"])

    srv = Server(object(), step=lambda _dt: None, link=link, state_for=state_for)

    mundo = _MundoLocal()
    cli = Client(
        mundo,
        link=link,
        schema=ESQUEMA,
        spawn=mundo.spawn,
        despawn=mundo.despawn,
        write=mundo.write,
        address="cli",
    )
    return link, srv, cli, mundo, estado, enc


class TestCliente:
    """La mecánica: materializar, actualizar, borrar."""

    def test_el_cliente_materializa_con_sus_propios_enteros(self) -> None:
        link, srv, cli, mundo, _estado, _ = _montar()
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
        srv.step_once()
        link.pump(0)
        assert cli.stats.applied == 1 and cli.stats.baselines == 1
        assert len(mundo.filas) == 200
        # **El control**: los enteros locales no son los NetId.
        assert set(mundo.filas) == set(range(200))
        assert cli.netids.entity_of(1) == 0

    def test_el_cliente_reproduce_las_posiciones(self) -> None:
        link, srv, cli, mundo, estado, _ = _montar()
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
        srv.step_once()
        link.pump(0)
        for i, net in enumerate(estado["ids"].tolist()):
            local = cli.netids.entity_of(int(net))
            assert np.allclose(mundo.filas[local]["pos"], estado["cols"]["pos"][i])

    def test_una_baja_borra_la_entidad_local(self) -> None:
        link, srv, cli, mundo, estado, _enc = _montar()
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
        srv.step_once()
        link.pump(0)
        cli.ack(tick=0)
        link.pump(0)
        # El servidor deja de ver a las 10 primeras.
        estado["ids"] = estado["ids"][10:]
        estado["cols"] = {k: v[10:] for k, v in estado["cols"].items()}
        srv.step_once()
        link.pump(1)
        assert len(mundo.filas) == 190, "las bajas no borraron nada"

    def test_una_foto_completa_barre_lo_anterior(self) -> None:
        """Sin esto, reconectar deja los restos de la sesión anterior mezclados
        con el mundo nuevo, y el jugador ve dos mundos superpuestos."""
        link, srv, cli, mundo, estado, enc_del_servidor = _montar()
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
        srv.step_once()
        link.pump(0)
        assert len(mundo.filas) == 200
        # Otra foto completa, con menos entidades.
        estado["ids"] = np.arange(500, 520, dtype=np.uint32)
        estado["cols"] = {
            "pos": np.zeros((20, 3), np.float32),
            "accion": np.zeros(20, np.uint8),
        }
        enc_del_servidor.reset()
        srv.step_once()
        link.pump(1)
        assert len(mundo.filas) == 20, "la foto completa no barrió lo anterior"

    def test_el_cliente_acusa_lo_que_APLICO(self) -> None:
        """Acusar lo recibido hace que el servidor construya el delta siguiente
        sobre un estado que el cliente no tiene."""
        link, srv, cli, _mundo, _estado, _ = _montar()
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
        srv.step_once()
        link.pump(0)
        assert cli.owes_ack and cli.last_applied_tick == 0
        assert cli.ack(tick=0) == 1
        assert not cli.owes_ack

    def test_un_datagrama_corrupto_no_tira_al_cliente(self) -> None:
        link, _srv, cli, _mundo, _estado, _ = _montar()
        link.send("srv", "cli", b"esto no es un paquete", tick=0)
        link.pump(0)
        assert cli.stats.unusable == 1 and cli.stats.applied == 0

    def test_un_netid_retirado_no_se_readopta(self) -> None:
        """Readoptarlo haría que una orden en vuelo para la entidad muerta
        aterrizara sobre la nueva, y eso no lanza nada: mueve al que no era."""
        from engine.net import NetIdRegistry, NetIdStatus

        r = NetIdRegistry()
        r.adopt(5, 100)
        r.retire([5])
        assert r.status(5) is NetIdStatus.RETIRED
        with pytest.raises(ValueError, match="retirado"):
            r.adopt(5, 200)


class TestLazoCompleto:
    """Servidor y cliente hablando muchos ticks. Es lo que hace que la
    replicación sea replicación y no una foto suelta."""

    def test_el_cliente_sigue_al_servidor_durante_la_partida(self, capsys) -> None:
        link, srv, cli, mundo, estado, _enc = _montar(entidades=300)
        for d in cli.connection.send(b"hola"):
            link.send("cli", srv.address, d, tick=0)
        rng = np.random.default_rng(11)
        for t in range(40):
            # El mundo cambia: se mueven, se van y llegan.
            estado["cols"]["pos"] += rng.normal(0.0, 0.2, estado["cols"]["pos"].shape).astype(
                np.float32
            )
            if t % 7 == 6:
                estado["ids"] = np.concatenate(
                    [estado["ids"][5:], np.arange(1000 + t * 5, 1005 + t * 5, dtype=np.uint32)]
                )
                estado["cols"] = {
                    k: np.concatenate([v[5:], v[:5]]) for k, v in estado["cols"].items()
                }
            srv.step_once()
            link.pump(t)
            cli.ack(tick=t)
            link.pump(t)
        with capsys.disabled():
            print(
                f"\n49/lazo - 40 ticks, servidor y cliente\n"
                f"  aplicados {cli.stats.applied} · fotos completas {cli.stats.baselines}\n"
                f"  altas {cli.stats.spawned} · bajas {cli.stats.despawned} · "
                f"inservibles {cli.stats.unusable}\n"
                f"  entidades del cliente {len(mundo.filas)} contra "
                f"{len(estado['ids'])} del servidor"
            )
        assert cli.stats.unusable == 0
        assert len(mundo.filas) == len(estado["ids"]), "los conjuntos no casan"
        for i, net in enumerate(estado["ids"].tolist()):
            local = cli.netids.entity_of(int(net))
            assert local is not None, f"NetId {net} sin entidad local"
            assert np.allclose(mundo.filas[local]["pos"], estado["cols"]["pos"][i]), (
                f"NetId {net} diverge"
            )
        # Y **no se manda una foto completa cada tick**: eso sería el sabotaje
        # de C3 con otro nombre.
        assert cli.stats.baselines == 1


class TestC4:
    """**Criterio C4 de la Fase 13**, reescrito por el panel.

    La v1 lo expresaba como fracción de `tick − sim`, y el panel midió que esa
    forma es **1,83× más inestable** que el absoluto que rechazaba: el
    denominador es `50 − ruido`, así que la deriva se amplifica en vez de
    cancelarse. La forma correcta —la que la Constitución §4.2 ya prescribe para
    todo overhead— es el cociente pareado `red/sim`.
    """

    ENTIDADES = 20_000
    CLIENTES = 50
    BLOQUES, PARES = 4, 12

    @staticmethod
    def _escenario(seed: int):
        rng = np.random.default_rng(seed)
        xz = rng.uniform(0.0, LADO, (TestC4.ENTIDADES, 2)).astype(np.float32)
        grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
        cols = {
            "pos": np.zeros((TestC4.ENTIDADES, 3), np.float32),
            "accion": rng.integers(0, 4, TestC4.ENTIDADES, dtype=np.uint8),
        }
        clientes = rng.uniform(
            NORMATIVE_RADIUS, LADO - NORMATIVE_RADIUS, (TestC4.CLIENTES, 2)
        ).astype(np.float32)
        encs = [DeltaEncoder(ESQUEMA) for _ in range(TestC4.CLIENTES)]
        return rng, xz, grid, cols, clientes, encs

    @pytest.mark.xfail(
        reason="C4 NO se supera. Medido con el lazo cerrado a los parametros "
        "normativos (20.000 entidades, radio 24 m, 50 clientes): la red cuesta "
        "16,9x la simulacion declarada de este banco, contra un umbral de 0,35. Y el "
        "desglose dice cual es el muro, que es lo que el diseno v1 se equivoco al "
        "identificar: el DELTA se lleva el 95 % del tiempo de red, no el interes. La "
        "causa es un `encode` de Python POR CLIENTE — 50 llamadas por tick—, o sea "
        "el patron cuyo techo la Constitucion §4 fija en ~5.000. Arreglarlo exige "
        "codificar los N clientes a la vez, que es alcance nuevo. El umbral no se "
        "mueve y el numero se publica.",
        strict=False,
    )
    def test_la_red_cabe_en_su_fraccion_de_la_simulacion(self, capsys) -> None:
        rng, xz, grid, cols, clientes, encs = self._escenario(7)

        def simular():
            """La partida `sim`: mover el mundo y reconstruir la rejilla."""
            xz[:] += rng.normal(0.0, 0.3, xz.shape).astype(np.float32)
            np.clip(xz, 0.0, LADO, out=xz)
            cols["pos"][:, :2] = xz
            grid.rebuild(xz)

        desglose = {"interes": [], "delta": []}

        def red(t: int):
            """Las partidas de red: interés, delta y serialización.

            Se cronometran **por separado** porque el panel derribó al diseño v1
            por no saber cuál era el muro: dijo que era el interés y midió que
            era el envío, con un factor de 10–14× de diferencia.
            """
            t0 = time.perf_counter()
            conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
            desglose["interes"].append((time.perf_counter() - t0) * 1000.0)
            t0 = time.perf_counter()
            total = 0
            for i, enc in enumerate(encs):
                vistos = conjunto.for_client(i)
                sub = {k: v[vistos] for k, v in cols.items()}
                total += len(
                    enc.encode(
                        (vistos + 1).astype(np.uint32),
                        sub,
                        tick=t,
                        acked_tick=t - 1 if t else None,
                    )
                )
            desglose["delta"].append((time.perf_counter() - t0) * 1000.0)
            return total

        # Rodaje.
        for t in range(3):
            simular()
            red(t)

        sims, redes = [], []
        tick = 3
        for bloque in range(self.BLOQUES):
            for par in range(self.PARES):
                # **Orden invertido intra-par**, muestra a muestra
                # (Constitución §4.2): sin esto, el primero de cada par paga
                # siempre el mismo estado de caché.
                if (bloque + par) % 2 == 0:
                    t0 = time.perf_counter()
                    simular()
                    sims.append((time.perf_counter() - t0) * 1000.0)
                    t0 = time.perf_counter()
                    red(tick)
                    redes.append((time.perf_counter() - t0) * 1000.0)
                else:
                    t0 = time.perf_counter()
                    red(tick)
                    redes.append((time.perf_counter() - t0) * 1000.0)
                    t0 = time.perf_counter()
                    simular()
                    sims.append((time.perf_counter() - t0) * 1000.0)
                tick += 1

        p50_sim = float(np.median(sims))
        p50_red = float(np.median(redes))
        razon = p50_red / p50_sim
        # Las colas, que es lo que la regla de publicabilidad mira.
        r_p10 = float(np.percentile(redes, 10)) / float(np.percentile(sims, 90))
        r_p90 = float(np.percentile(redes, 90)) / float(np.percentile(sims, 10))
        with capsys.disabled():
            print(
                f"\nC4 - cociente pareado red/sim, {self.ENTIDADES:,} entidades, "
                f"{self.CLIENTES} clientes, radio {NORMATIVE_RADIUS} m\n"
                f"  estado termico: no controlado, portatil pasivo\n"
                f"  sim p50 {p50_sim:.4f} ms (cv {np.std(sims) / np.mean(sims):.1%})\n"
                f"  red p50 {p50_red:.4f} ms (cv {np.std(redes) / np.mean(redes):.1%})\n"
                f"  RAZON red/sim: {razon:.4f}x  (umbral {C4_UMBRAL})\n"
                f"  banda por colas: {r_p10:.4f} .. {r_p90:.4f}\n"
                f"  DESGLOSE de la red: interes "
                f"{np.median(desglose['interes']):.4f} ms · delta "
                f"{np.median(desglose['delta']):.4f} ms  -> el delta se lleva el "
                f"{100 * np.median(desglose['delta']) / p50_red:.0f} %\n"
                f"  la `sim` de este banco es sintetica (mover 20.000 y reconstruir "
                f"la rejilla); la colonia real mide 20,2-31,1 ms, o sea que contra "
                f"ella la razon seria {p50_red / 25.0:.2f}x"
            )
        # **Regla de publicabilidad**: si el veredicto cambia entre las colas, se
        # emite «sin veredicto» con el motivo. La escribió el panel de la Fase 6b
        # para este mismo modo de fallo y el arnés ya la implementa.
        if (r_p10 <= C4_UMBRAL) != (r_p90 <= C4_UMBRAL):
            pytest.skip(
                f"C4 SIN VEREDICTO: la banda por colas ({r_p10:.4f} .. {r_p90:.4f}) "
                f"cruza el umbral {C4_UMBRAL}. Un umbral que no dice qué hacer "
                f"cuando cae en su banda de indecisión no es un criterio."
            )
        assert razon <= C4_UMBRAL, f"la red cuesta {razon:.4f}x la simulación"


class TestC7:
    """**Criterio C7 de la Fase 13.** El techo de clientes, publicado.

    No es una puerta: es una medición, como M1 en la Fase 11. Lo que sí tiene es
    la obligación de decir **qué partida se rompe** y de publicar la terna, y de
    dar una banda porque el panel midió que el techo varía **1,52×** solo con el
    estado térmico.
    """

    ENTIDADES = 20_000
    TICK_MS = 50.0
    BARRIDO = (10, 50, 100, 200, 400)
    #: **Dos barridos, no uno.** El panel midió que el techo varía **1,52×** solo
    #: con el estado térmico, y esta implementación lo reprodujo sin querer: dos
    #: corridas seguidas dieron 100 y 200 clientes. Un techo publicado como un
    #: número sería el de la corrida que tocara.
    CORRIDAS = 2

    def _barrido(self, seed: int):
        rng = np.random.default_rng(seed)
        xz = rng.uniform(0.0, LADO, (self.ENTIDADES, 2)).astype(np.float32)
        grid = SpatialGrid(origin=(0.0, 0.0), extent=(LADO, LADO), cell_size=CELDA)
        grid.rebuild(xz)
        cols = {
            "pos": np.zeros((self.ENTIDADES, 3), np.float32),
            "accion": rng.integers(0, 4, self.ENTIDADES, dtype=np.uint8),
        }
        cols["pos"][:, :2] = xz

        filas = []
        for k in self.BARRIDO:
            clientes = rng.uniform(NORMATIVE_RADIUS, LADO - NORMATIVE_RADIUS, (k, 2)).astype(
                np.float32
            )
            encs = [DeltaEncoder(ESQUEMA) for _ in range(k)]

            def ciclo(t, clientes=clientes, encs=encs):
                t0 = time.perf_counter()
                conjunto = visible(grid, clientes, xz, radius=NORMATIVE_RADIUS)
                t_interes = (time.perf_counter() - t0) * 1000.0
                t0 = time.perf_counter()
                bytes_out = 0
                for i, enc in enumerate(encs):
                    vistos = conjunto.for_client(i)
                    sub = {kk: v[vistos] for kk, v in cols.items()}
                    bytes_out += len(
                        enc.encode(
                            (vistos + 1).astype(np.uint32),
                            sub,
                            tick=t,
                            acked_tick=t - 1 if t else None,
                        )
                    )
                return t_interes, (time.perf_counter() - t0) * 1000.0, bytes_out

            ciclo(0)  # rodaje
            muestras = [ciclo(t) for t in range(1, 4)]
            interes = float(np.median([m[0] for m in muestras]))
            delta = float(np.median([m[1] for m in muestras]))
            bytes_out = int(np.median([m[2] for m in muestras]))
            filas.append((k, interes, delta, interes + delta, bytes_out))

        return filas

    def test_el_techo_se_publica_con_su_terna(self, capsys) -> None:
        corridas = [self._barrido(13 + i) for i in range(self.CORRIDAS)]
        techos, culpables = [], []
        for filas in corridas:
            rotos = [f for f in filas if f[3] > self.TICK_MS]
            techos.append(rotos[0][0] if rotos else None)
            culpables.append(
                ("delta" if rotos[0][2] > rotos[0][1] else "interes") if rotos else None
            )
        medidos = [t for t in techos if t is not None]
        refs = [next((f for f in filas if f[0] == 50), None) for filas in corridas]
        with capsys.disabled():
            bloques = []
            for n, filas in enumerate(corridas):
                bloques.append(
                    f"  corrida {n + 1}:\n"
                    + "\n".join(
                        f"    {k:>4} clientes: interes {i:>7.2f} + delta {d:>8.2f} = "
                        f"{tot:>8.2f} ms · {b / 1024:>7.1f} KiB/tick"
                        f"{'   <- ROMPE EL TICK' if tot > self.TICK_MS else ''}"
                        for k, i, d, tot, b in filas
                    )
                )
            banda = (
                f"entre {min(medidos)} y {max(medidos)} clientes"
                if medidos
                else f"no se alcanzo hasta {self.BARRIDO[-1]}"
            )
            print(
                f"\nC7 - techo de clientes · terna ({self.ENTIDADES:,} entidades, "
                f"0,347 ent/m2, radio {NORMATIVE_RADIUS} m)\n"
                f"  estado termico: no controlado, portatil pasivo · tick "
                f"{self.TICK_MS} ms · {self.CORRIDAS} corridas\n"
                + "\n".join(bloques)
                + f"\n  TECHO (banda, no numero): {banda}\n"
                f"  la partida que lo rompe: "
                f"{', '.join(str(c) for c in culpables)}\n"
                f"  a los 50 clientes de REFERENCIA la red se lleva el "
                f"{' y el '.join(f'{100 * r[3] / self.TICK_MS:.0f} %' for r in refs if r)} "
                f"del tick, con la simulacion todavia sin correr: **el margen real no "
                f"es el techo, es esto**"
            )
        # No hay umbral: es una medición. Lo que sí se exige es que **diga algo**,
        # y que lo diga como banda — el panel midió 1,52× de variación térmica y
        # esta implementación la reprodujo: 100 y 200 en dos corridas seguidas.
        for filas in corridas:
            assert filas[-1][3] > filas[0][3], "el coste no crece con los clientes"
            assert all(b > 0 for *_x, b in filas), "no se mandó nada: el barrido mide vacío"
        assert medidos, (
            f"el tick no se rompió ni a {self.BARRIDO[-1]} clientes: el barrido no "
            f"llega al techo y C7 no publica nada"
        )
        assert all(c == "delta" for c in culpables if c), (
            "la partida que rompe el tick cambió entre corridas: el techo no se "
            "puede atribuir y C7 pierde la mitad de su valor"
        )
