"""Subsistema U1 de la Fase 16 — el lazo de red de la colonia. **P1, P2 y P3.**

La revisión de la Fase 12 rehecha en la 16 midió que `engine.net` tenía **cero
usos fuera de `src/engine/net/`**: diez ficheros y 3.269 líneas a las que solo
llamaban sus propios bancos. Este fichero ejercita el lazo desde `games/`, que es
lo único que cuenta como producción.

## Los tres criterios, y por qué ninguno es el que el diseño v1 pedía

- **P1** medía «contadores de `encode` ≥ 1 por cliente y tick». El panel lo probó
  en seis brazos y **no separa**: un servidor que llama a `encode` y tira el
  resultado da los mismos testigos que el que entrega. Aquí se mide **entrega**:
  divergencias cliente-servidor = 0, con el número de entidades comparadas al
  lado —una comparación de cero entidades da cero divergencias y pasaría—.
- **P2** es el contrato de orden del 56: *marcar **antes** de serializar*. Su
  sabotaje vive en `games/`, no en `src/`, y se dice: de los doce mutantes de
  `m58_mutantes_sesion.py`, **ninguno toca `games/`**.
- **P3** no es «validar la forma». Eso aporta **0 de 1** casos nuevos: la
  desalineación por tamaño ya revienta con `IndexError`, y contra la de **orden**
  el testigo `modified.shape[0] == ids.size` da `True` mandando el 66,5 % del
  conjunto equivocado. Lo que se exige es el modo de verificación **encendido**.
"""

import numpy as np
import pytest
from games.colonia import gameplay as g
from games.colonia.red import ESQUEMA, LazoDeRed

from engine.jobs import Schedule

#: Población de los tests. **No es la normativa**: 20.000 agentes por test
#: multiplicarían el CI por cinco. Los números normativos los publica
#: `benchmarks/s16_lazo_colonia.py`, y este fichero comprueba **mecanismo**.
AGENTES = 1_200
MUNDO = 110.0

#: Lo que este banco compara (N1 de la Fase 15).
PUERTAS = {
    "P1/divergencias": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "P2/orden-de-fase": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
    "P3/desalineado": {"magnitud": "cuenta", "denominador": None, "umbral": 0},
}


@pytest.fixture
def colonia():
    rng = np.random.default_rng(3)
    from engine.ecs import World

    world = World()
    pos = rng.uniform(-MUNDO, MUNDO, (AGENTES, 3)).astype(np.float32)
    pos[:, 1] = 0.0
    world.spawn_batch(
        AGENTES,
        g.Pos(xyz=pos),
        g.Agente(
            accion=np.zeros(AGENTES, dtype=np.uint8),
            fatiga=rng.random(AGENTES, dtype=np.float32) * 0.3,
            carga=np.zeros(AGENTES, dtype=np.float32),
            objetivo=np.full(AGENTES, g.SIN_OBJETIVO, dtype=np.uint32),
            cerca=np.ones(AGENTES, dtype=np.float32),
        ),
        g.Material(slot=np.zeros(AGENTES, dtype=np.uint32)),
    )
    recursos = max(int(AGENTES * 0.4), 32)
    rpos = rng.uniform(-MUNDO, MUNDO, (recursos, 3)).astype(np.float32)
    rpos[:, 1] = 0.0
    world.spawn_batch(
        recursos,
        g.Pos(xyz=rpos),
        g.Recurso(
            cantidad=np.full(recursos, 12.0, dtype=np.float32),
            plazas=np.full(recursos, 4, dtype=np.uint8),
        ),
    )
    world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))
    g.configurar_grid(recursos, MUNDO)
    g.configurar_fisica(AGENTES, MUNDO)

    sched = Schedule()
    for sistema in (g.necesidades, g.decidir, g.asignar_objetivos, g.mover, g.colisionar):
        sched.add(sistema)
    sched.build(world)
    return world, sched


def _correr(world, sched, lazo, ticks: int, *, marcar_antes: bool = True):
    for frame in range(ticks):
        sched.run(world, 1.0 / 20.0, frame)
        if marcar_antes:
            lazo.marcar_todo(frame)
        lazo.tick(frame)
        if not marcar_antes:
            # **El sabotaje de P2**: marcar DESPUÉS de serializar. La marca lleva
            # el tick del que ya se mandó, así que `modified > base_tick` es
            # falso para esas filas y no viajan nunca.
            lazo.marcar_todo(frame)


class TestP1:
    """**P1 — el lazo entrega, y el cliente no diverge.**"""

    def test_el_cliente_replica_el_mundo_del_servidor(self, colonia, capsys) -> None:
        world, sched = colonia
        lazo = LazoDeRed(world, clientes=6, verificadores=1)
        _correr(world, sched, lazo, 8)
        divergentes, peor, comparadas = lazo.divergencia(0)
        cliente = lazo.verificadores[0].stats
        with capsys.disabled():
            print(
                f"\nU1/P1 - {AGENTES:,} agentes · 6 clientes · 8 ticks\n"
                f"  entidades comparadas: {comparadas}\n"
                f"  divergencias: {divergentes} · peor error {peor * 100:.4f} cm "
                f"(el cable da 1 cm)\n"
                f"  el cliente: aplicados {cliente.applied} · fotos {cliente.baselines} "
                f"· inservibles {cliente.unusable}\n"
                f"  LO QUE NO SEPARA: engine.net en sys.modules, y los "
                f"{lazo.server.last_report.clients} encodes por tick"
            )
        assert comparadas > 0, "el verificador no vio ni una entidad: el escenario no vale"
        assert cliente.applied > 0, "el cliente no aplicó nada"
        assert divergentes == 0, f"{divergentes} de {comparadas} entidades divergen"

    def test_un_servidor_que_llama_a_encode_y_TIRA_el_resultado_no_pasa(self, colonia) -> None:
        """**El sabotaje de P1, y es el testigo que el diseño v1 proponía.**

        Contar llamadas a `encode` lo satisface igual quien entrega y quien no.
        Aquí el `state_for` produce y devuelve vacío: los contadores siguen
        subiendo y el cliente se queda sin mundo.
        """
        world, sched = colonia
        lazo = LazoDeRed(world, clientes=6, verificadores=1)
        honesto = lazo.estado_para

        def produce_y_tira(session, tick):
            honesto(session, tick)  # el contador sube igual
            return b""

        lazo.estado_para = produce_y_tira
        lazo.server._state_for = produce_y_tira
        _correr(world, sched, lazo, 8)
        divergentes, _peor, comparadas = lazo.divergencia(0)
        assert comparadas > 0
        assert divergentes == comparadas, (
            "el sabotaje no divergió del todo: el testigo de P1 no separa"
        )
        assert lazo.verificadores[0].stats.applied == 0


class TestP2:
    """**P2 — quien muta marca ANTES de serializar.**

    El contrato del 56 no es «quien muta, marca». La revisión de la Fase 15
    (F56-03) midió que marcar **después** del `encode` del tick base deja esas
    filas **sin viajar nunca**: 10 marcadas tarde → 0 enviadas contra 10 por
    columnas, y 10 divergentes permanentes.
    """

    def test_el_orden_correcto_no_diverge(self, colonia) -> None:
        world, sched = colonia
        lazo = LazoDeRed(world, clientes=6, verificadores=1)
        _correr(world, sched, lazo, 8, marcar_antes=True)
        divergentes, _peor, comparadas = lazo.divergencia(0)
        assert comparadas > 0 and divergentes == 0

    def test_el_recuento_delta_foto_se_publica_antes_del_veredicto(self, colonia, capsys) -> None:
        """**P2 queda SIN VEREDICTO mientras no haya deltas que corromper.**

        Y en esta colonia no los hay: cambia casi todo su estado replicado cada
        tick, así que el codificador calcula el diff y lo tira. Un criterio que
        solo puede fallar sobre deltas, medido donde no hay deltas, **no
        arbitra** — y eso se dice con el número delante, no se descubre en la
        revisión.
        """
        world, sched = colonia
        lazo = LazoDeRed(world, clientes=6, verificadores=1)
        _correr(world, sched, lazo, 8)
        stats = lazo.stats_de_codificadores()
        fotos = sum(s.baselines for s in stats)
        deltas = sum(s.deltas for s in stats)
        fallbacks = sum(s.fallbacks for s in stats)
        with capsys.disabled():
            print(
                f"\nU1/P2 - recuento antes del veredicto\n"
                f"  fotos {fotos} · deltas {deltas} · fallbacks {fallbacks}\n"
                f"  veredicto de P2: "
                f"{'SIN VEREDICTO (no hay deltas que corromper)' if deltas == 0 else 'medible'}"
            )
        # Lo que se fija es el **contrato del banco**, no el resultado: si algún
        # día esta colonia produce deltas, P2 pasa a ser medible y este test
        # tiene que empezar a exigir el sabotaje. Mientras dé 0, se publica.
        assert fotos > 0, "no se mandó nada: el escenario no vale"
        assert deltas == 0 or fallbacks == 0, (
            "hay deltas Y fallbacks a la vez: el recuento no describe un régimen"
        )


class TestP3:
    """**P3 — el marcado desalineado no pasa mudo.**

    ## Este criterio NO se puede medir sobre la colonia, y la razón es la misma

    `modified` **solo se lee en el camino del delta**. En una foto completa viaja
    el conjunto entero y el marcado da igual. Y esta colonia no produce ni un
    delta —ver `TestP2`—, así que sobre ella los dos sabotajes de P3 son
    silenciosos **por ausencia de camino, no por ausencia de guarda**: medido, la
    permutación cambia 0 de 400 entidades y el `modified` de tamaño equivocado
    **no lanza**, porque nadie lo indexa.

    Así que P3 se mide sobre una base controlada, con el mismo codificador de
    producción. Se dice en vez de disimularlo: es un banco sintético, y lo es
    porque el producto no tiene el camino que el criterio juzga.
    """

    @staticmethod
    def _con_base(n: int = 400):
        """Un codificador con base de verdad: foto en el tick 0, delta en el 1."""
        from engine.net import DeltaEncoder

        rng = np.random.default_rng(4)
        enc = DeltaEncoder(ESQUEMA)
        ids = np.arange(1, n + 1, dtype=np.uint32)
        cols = {
            "pos": rng.uniform(-50.0, 50.0, (n, 3)).astype(np.float32),
            "accion": rng.integers(0, 4, n, dtype=np.uint8),
            "fatiga": rng.random(n, dtype=np.float32).astype(np.float16),
            "carga": rng.random(n, dtype=np.float32).astype(np.float16),
            "objetivo": rng.integers(0, 1000, n, dtype=np.uint32),
        }
        marcas = np.full(n, -1, dtype=np.int64)
        enc.encode(ids, cols, tick=0, acked_tick=None, modified=marcas)
        # La mitad se mueve de verdad en el tick 1, y se marca.
        cols["pos"][: n // 2] += rng.normal(0.0, 0.5, (n // 2, 3)).astype(np.float32)
        marcas[: n // 2] = 1
        return enc, ids, cols, marcas

    def test_desalinear_por_TAMANO_ya_revienta_hoy(self) -> None:
        """Y por eso «validar la forma» aporta **0 de 1** casos nuevos: esta
        mitad estaba cubierta antes de que P3 existiera."""
        enc, ids, cols, marcas = self._con_base()
        with pytest.raises((IndexError, ValueError)):
            enc.encode(ids, cols, tick=1, acked_tick=0, modified=np.concatenate([marcas, marcas]))

    def test_desalinear_por_ORDEN_es_el_caso_que_pasa_mudo(self, capsys) -> None:
        """**El que P3 tiene que cerrar.** Mismo tamaño, permutado: ni excepción
        ni contador. La revisión midió 832 de menos y 832 de más —69,3 % en cada
        sentido— con paquetes del mismo tamaño exacto.
        """
        enc, ids, cols, marcas = self._con_base()
        recto = enc.encode(ids, cols, tick=1, acked_tick=0, modified=marcas)

        enc2, ids2, cols2, marcas2 = self._con_base()
        permutado = np.random.default_rng(7).permutation(marcas2)
        torcido = enc2.encode(ids2, cols2, tick=1, acked_tick=0, modified=permutado)

        p_recto = ESQUEMA.unpack(recto)
        p_torcido = ESQUEMA.unpack(torcido)
        rectos = set(p_recto.net_ids.tolist())
        torcidos = set(p_torcido.net_ids.tolist())
        de_mas = len(torcidos - rectos)
        de_menos = len(rectos - torcidos)
        with capsys.disabled():
            print(
                f"\nU1/P3 - marcado permutado, mismo tamano, sobre base real\n"
                f"  entidades en el paquete recto:    {p_recto.net_ids.size}\n"
                f"  entidades en el paquete torcido:  {p_torcido.net_ids.size}\n"
                f"  de mas {de_mas} · de menos {de_menos}  "
                f"({de_mas / max(p_recto.net_ids.size, 1):.1%} del conjunto)\n"
                f"  bytes: {len(recto)} contra {len(torcido)}\n"
                f"  ni excepcion ni contador: **este es el caso que P3 cierra**"
            )
        assert de_mas or de_menos, (
            "permutar el marcado no cambió el conjunto enviado: el escenario no "
            "vale, y sin él P3 no tiene nada que cerrar"
        )

    def test_el_modo_de_verificacion_lo_CAZA_y_lo_cuenta(self, capsys) -> None:
        """**Esta es la mitad de P3 que el codificador tenía que aportar.**

        `verify=True` calcula también el conjunto por columnas y cuenta la
        discrepancia en `DeltaStats.marking_mismatches`. Duplica el trabajo que
        el 56 existe para quitar, así que está apagado por defecto: es
        diagnóstico, no el camino normal.

        Y se publica `marking_checks` al lado, porque **cero discrepancias con
        cero comprobaciones no dice nada** — que es el defecto de los contadores
        que la revisión de la Fase 12 encontró en `_cluster_stats`.
        """
        from engine.net import DeltaEncoder

        def con_verificacion(permutar: bool):
            rng = np.random.default_rng(4)
            enc = DeltaEncoder(ESQUEMA, verify=True)
            n = 400
            ids = np.arange(1, n + 1, dtype=np.uint32)
            cols = {
                "pos": rng.uniform(-50.0, 50.0, (n, 3)).astype(np.float32),
                "accion": rng.integers(0, 4, n, dtype=np.uint8),
                "fatiga": rng.random(n, dtype=np.float32).astype(np.float16),
                "carga": rng.random(n, dtype=np.float32).astype(np.float16),
                "objetivo": rng.integers(0, 1000, n, dtype=np.uint32),
            }
            marcas = np.full(n, -1, dtype=np.int64)
            enc.encode(ids, cols, tick=0, acked_tick=None, modified=marcas)
            cols["pos"][: n // 2] += rng.normal(0.0, 0.5, (n // 2, 3)).astype(np.float32)
            marcas[: n // 2] = 1
            if permutar:
                marcas = np.random.default_rng(7).permutation(marcas)
            enc.encode(ids, cols, tick=1, acked_tick=0, modified=marcas)
            return enc.stats

        recto = con_verificacion(False)
        torcido = con_verificacion(True)
        with capsys.disabled():
            print(
                f"\nU1/P3 - el modo de verificacion encendido\n"
                f"  marcado recto:   {recto.marking_mismatches} discrepancias en "
                f"{recto.marking_checks} comprobaciones\n"
                f"  marcado torcido: {torcido.marking_mismatches} discrepancias en "
                f"{torcido.marking_checks} comprobaciones\n"
                f"  sin el modo encendido, el torcido es indistinguible del recto"
            )
        assert recto.marking_checks == 1 and torcido.marking_checks == 1, (
            "el modo no corrió: cero discrepancias con cero comprobaciones no dice nada"
        )
        assert recto.marking_mismatches == 0, (
            f"{recto.marking_mismatches} discrepancias con el marcado CORRECTO: "
            f"el modo de verificación acusa al código bueno"
        )
        assert torcido.marking_mismatches > 0, (
            "el marcado permutado no produjo ni una discrepancia: el modo de "
            "verificación no caza el caso que P3 existe para cerrar"
        )
