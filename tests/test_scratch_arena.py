"""Banco del subsistema 45c de la Fase 13 — el scratch ligado a su `World`.

Aquí vive el **criterio C9**, que el panel de la fase inventó porque ningún
criterio del diseño v1 podía ver el defecto: bajo replicación por estado el
servidor pisa `Pos` cada tick, así que la divergencia vive en el estado de
**decisión** —destinos, elegidos, turno del planificador— y no en las posiciones,
que es lo único que miraban los criterios.

Los dos números que este banco reproduce los midió el panel:

- dos `World` en un proceso se pisan: **10,849192 m**, 48 de 400 agentes intactos
- un cliente con scratch fresco diverge del servidor: **0,700023 m**, contra
  **0,000000 m** restaurando el scratch
"""

import statistics
import subprocess
import sys
import textwrap

import numpy as np
import pytest

from engine.serial import ScratchArena, ScratchArenaMismatch, block_nbytes
from engine.serial.scratch import ModuleScratch, clear_registry, snapshot_all
from suelo_fijo import SUELO_DE_REFERENCIA_MS, dispersion, en_suelos, muestrear


class _Modulo:
    """Un módulo de mentira: arrays y un contador, como el gameplay real."""

    def __init__(self) -> None:
        self.destinos = np.zeros(64, dtype=np.float32)
        self.turno = 0


@pytest.fixture
def modulo():
    """Declara un scratch aislado y lo retira al salir.

    El registro es **global por diseño** —el estado que describe también lo es—,
    así que un test que no lo limpiara contaminaría a los siguientes.
    """
    from engine.serial.scratch import _REGISTRY

    previo = dict(_REGISTRY)
    clear_registry()
    m = _Modulo()
    s = ModuleScratch("tests.arena")
    s.array("destinos", m.destinos)
    s.field("turno", m, "turno")
    yield m
    clear_registry()
    # Se **devuelve** lo que había, no se deja vacío: los módulos de juego
    # registran su scratch al importarse, y un módulo ya importado no vuelve a
    # registrarse. Vaciar el registro y no reponerlo dejaría a los tests
    # posteriores creyendo que el juego no declara nada.
    _REGISTRY.update(previo)


class TestArena:
    """La mecánica del intercambio."""

    def test_dos_mundos_no_se_ven(self, modulo) -> None:
        """**El defecto que el módulo cierra.** Sin arena, los dos escriben en
        el mismo array de módulo y el segundo pisa al primero."""
        a, b = object(), object()
        arena = ScratchArena()
        with arena.bound(a):
            modulo.destinos[:] = 1.0
            modulo.turno = 7
        with arena.bound(b):
            assert modulo.destinos.max() == 0.0, "el mundo B vio el estado de A"
            assert modulo.turno == 0
            modulo.destinos[:] = 2.0
            modulo.turno = 99
        with arena.bound(a):
            assert modulo.destinos.max() == 1.0, "el mundo A perdió su estado"
            assert modulo.turno == 7

    def test_lo_que_el_mundo_deja_se_guarda_al_salir(self, modulo) -> None:
        """Sin esto, un tick de trabajo se pierde en cada cambio y el mundo
        retrocede sin que nada falle."""
        a, b = object(), object()
        arena = ScratchArena()
        for esperado in (3.0, 5.0, 9.0):
            with arena.bound(a):
                modulo.destinos[:] = esperado
            with arena.bound(b):
                pass
            with arena.bound(a):
                assert modulo.destinos.max() == esperado

    def test_un_mundo_nuevo_hereda_la_plantilla_y_no_ceros(self, modulo) -> None:
        """El subsistema 31 midió que **reiniciar el scratch empeora las cosas
        diez veces** (216 de 400 agentes divergiendo contra 21): ese estado no es
        basura, es estado del que la simulación depende."""
        modulo.destinos[:] = 4.0
        modulo.turno = 12
        arena = ScratchArena()  # la plantilla se toma AQUI
        modulo.destinos[:] = 0.0
        with arena.bound(object()):
            assert modulo.destinos.max() == 4.0
            assert modulo.turno == 12

    def test_registrar_dos_veces_no_borra_la_partida(self, modulo) -> None:
        a = object()
        arena = ScratchArena()
        with arena.bound(a):
            modulo.destinos[:] = 8.0
        arena.register(a)
        with arena.bound(a):
            assert modulo.destinos.max() == 8.0

    def test_anidar_dos_mundos_se_rechaza(self, modulo) -> None:
        """Se turnan, no se anidan: el de dentro dejaría su scratch puesto al
        salir y el de fuera seguiría simulando con él."""
        arena = ScratchArena()
        a, b = object(), object()
        with arena.bound(a), pytest.raises(RuntimeError, match="no se anidan"), arena.bound(b):
            pass

    def test_olvidar_el_mundo_activo_se_rechaza(self, modulo) -> None:
        arena = ScratchArena()
        a = object()
        with arena.bound(a), pytest.raises(RuntimeError, match="mundo activo"):
            arena.forget(a)

    def test_capturar_el_mundo_activo_lee_de_los_modulos(self, modulo) -> None:
        """Capturar el que está simulando tiene que devolver el estado de AHORA
        y no el del último cambio de mundo — que es lo que el servidor manda por
        el cable al final de su tick."""
        arena = ScratchArena()
        a = object()
        with arena.bound(a):
            modulo.destinos[:] = 6.0
            bloque = arena.capture(a)
        assert bloque["tests.arena"]["destinos"].max() == 6.0

    def test_aplicar_un_bloque_ajeno_se_rechaza(self, modulo) -> None:
        arena = ScratchArena()
        a = object()
        with pytest.raises(ScratchArenaMismatch, match="declara"):
            arena.apply(a, {"otro.modulo": {"x": np.zeros(1)}})

    def test_aplicar_sobre_el_mundo_activo_toma_efecto_ya(self, modulo) -> None:
        arena = ScratchArena()
        a = object()
        bloque = {"tests.arena": {"destinos": np.full(64, 3.0, np.float32), "turno": np.array([5])}}
        with arena.bound(a):
            arena.apply(a, bloque)
            assert modulo.destinos.max() == 3.0
            assert modulo.turno == 5

    def test_el_bloque_aplicado_se_copia(self, modulo) -> None:
        """**El agujero que destapó la campaña de mutación.** Si `apply`
        guardara la vista del llamante, quien mandó el bloque seguiría pudiendo
        cambiar el estado del mundo replicado después de haberlo entregado — y
        con el cable de por medio, ese llamante es un buffer que se reutiliza."""
        arena = ScratchArena()
        a = object()
        propio = np.full(64, 3.0, np.float32)
        arena.apply(a, {"tests.arena": {"destinos": propio, "turno": np.array([5])}})
        propio[:] = 99.0  # el llamante reutiliza su buffer
        with arena.bound(a):
            assert modulo.destinos.max() == 3.0, "el bloque aplicado era una vista"

    def test_el_bloque_capturado_es_copia(self, modulo) -> None:
        """Si fuera vista, el mundo seguiría simulando dentro del paquete que ya
        se dio por enviado."""
        arena = ScratchArena()
        a = object()
        with arena.bound(a):
            modulo.destinos[:] = 1.0
            bloque = arena.capture(a)
            modulo.destinos[:] = 2.0
        assert bloque["tests.arena"]["destinos"].max() == 1.0


class TestC9:
    """**Criterio C9 de la Fase 13.** La unidad de replicación es la partida.

    Se mide sobre la colonia real y en **procesos separados**, uno por brazo: si
    los dos brazos corrieran en el mismo intérprete se contaminarían por el mismo
    estado de módulo que el criterio juzga, y el banco mediría su propio defecto.
    """

    AGENTES = 400
    FRAMES = 60

    GUION = textwrap.dedent(
        '''
        """Un brazo por proceso: servidor, cliente sin scratch, cliente con él."""
        import json, sys
        import numpy as np
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.runtime import Engine
        from engine.serial import ScratchArena
        from engine.serial.scratch import snapshot_all, restore_all
        import games.colonia.gameplay as g

        BRAZO = sys.argv[1]
        AGENTES, RECURSOS, MUNDO, FRAMES = 400, 400, 100.0, 60

        def escena(world):
            rng = np.random.default_rng(3)
            pos = rng.uniform(-MUNDO, MUNDO, (AGENTES, 3)).astype(np.float32)
            pos[:, 1] = 0.0
            world.spawn_batch(AGENTES, g.Pos(xyz=pos),
                g.Agente(accion=np.zeros(AGENTES, np.uint8),
                         fatiga=rng.random(AGENTES, dtype=np.float32) * 0.3,
                         carga=np.zeros(AGENTES, np.float32),
                         objetivo=np.full(AGENTES, g.SIN_OBJETIVO, np.uint32),
                         cerca=np.ones(AGENTES, np.float32)),
                g.Material(slot=np.zeros(AGENTES, np.uint32)))
            rpos = rng.uniform(-MUNDO, MUNDO, (RECURSOS, 3)).astype(np.float32)
            rpos[:, 1] = 0.0
            world.spawn_batch(RECURSOS, g.Pos(xyz=rpos),
                g.Recurso(cantidad=np.full(RECURSOS, 12.0, np.float32),
                          plazas=np.full(RECURSOS, 3, np.uint8)))
            world.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))

        def motor(nombre):
            e = Engine(EngineConfig(app_name=nombre, mode=RunMode.PERF,
                                    gc_policy=GcPolicy.HOST),
                       window_config=None, headless=True)
            for s in (g.necesidades, g.decidir, g.asignar_objetivos, g.mover,
                      g.recolectar, g.colorear):
                e.add_system(s)
            g.configurar_grid(RECURSOS, MUNDO)
            e.start(scene=escena)
            return e

        def posiciones(w):
            for ents, pos, _ag in w.query(g.Pos, g.Agente, entities=True):
                orden = np.argsort(ents)
                return pos.xyz[orden].copy()
            raise AssertionError("mundo sin agentes")

        def vuelca(w):
            """El ECS ENTERO, no solo las posiciones. Igualar solo `Pos` deja
            fuera la accion, la fatiga, la carga, el objetivo y los recursos, y
            entonces el brazo mide su propio recorte en vez del scratch."""
            d = {}
            for ents, pos, ag in w.query(g.Pos, g.Agente, entities=True):
                d["ag_e"] = ents.tolist(); d["ag_p"] = pos.xyz.tolist()
                d["ag_a"] = ag.accion.tolist(); d["ag_f"] = ag.fatiga.tolist()
                d["ag_c"] = ag.carga.tolist(); d["ag_o"] = ag.objetivo.tolist()
                d["ag_n"] = ag.cerca.tolist()
            for ents, pos, rec in w.query(g.Pos, g.Recurso, entities=True):
                d["re_e"] = ents.tolist(); d["re_p"] = pos.xyz.tolist()
                d["re_c"] = rec.cantidad.tolist(); d["re_z"] = rec.plazas.tolist()
            return d

        def monta(w, d):
            for ents, pos, ag in w.query(
                g.Pos, g.Agente, entities=True, write=(g.Pos, g.Agente)
            ):
                assert np.array_equal(ents, np.asarray(d["ag_e"])), "las filas no casan"
                pos.xyz[:] = d["ag_p"]; ag.accion[:] = d["ag_a"]
                ag.fatiga[:] = d["ag_f"]; ag.carga[:] = d["ag_c"]
                ag.objetivo[:] = d["ag_o"]; ag.cerca[:] = d["ag_n"]
            for ents, pos, rec in w.query(
                g.Pos, g.Recurso, entities=True, write=(g.Pos, g.Recurso)
            ):
                assert np.array_equal(ents, np.asarray(d["re_e"]))
                pos.xyz[:] = d["re_p"]; rec.cantidad[:] = d["re_c"]
                rec.plazas[:] = d["re_z"]

        def avanza(e, n):
            for _ in range(n):
                e.step(1.0 / 60.0, tick=True)

        if BRAZO == "servidor":
            e = motor("srv")
            avanza(e, FRAMES)
            estado = {"ecs": vuelca(e.world),
                      "scratch": {m: {k: v.tolist() for k, v in p.items()}
                                  for m, p in snapshot_all().items()}}
            avanza(e, FRAMES)
            estado["final"] = posiciones(e.world).tolist()
            print(json.dumps(estado))

        elif BRAZO in ("cliente_sin_scratch", "cliente_con_scratch"):
            entrada = json.loads(sys.stdin.read())
            e = motor("cli")
            # El ECS se iguala BIT A BIT, componentes incluidos.
            monta(e.world, entrada["ecs"])
            if BRAZO == "cliente_con_scratch":
                restore_all({m: {k: np.asarray(v) for k, v in p.items()}
                             for m, p in entrada["scratch"].items()})
            avanza(e, FRAMES)
            print(json.dumps({"final": posiciones(e.world).tolist()}))

        elif BRAZO in ("un_mundo", "dos_mundos"):
            usar_arena = sys.argv[2] == "arena"
            arena = ScratchArena()
            a = motor("a")
            b = motor("b") if BRAZO == "dos_mundos" else None
            for _ in range(FRAMES):
                if usar_arena:
                    with arena.bound(a.world):
                        a.step(1.0 / 60.0, tick=True)
                    if b is not None:
                        with arena.bound(b.world):
                            b.step(1.0 / 60.0, tick=True)
                else:
                    a.step(1.0 / 60.0, tick=True)
                    if b is not None:
                        b.step(1.0 / 60.0, tick=True)
            print(json.dumps({"final": posiciones(a.world).tolist()}))
        '''
    ).strip()

    @classmethod
    def _brazo(cls, *args, entrada: str | None = None) -> dict:
        import json

        r = subprocess.run(
            [sys.executable, "-c", cls.GUION, *args],
            input=entrada,
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise AssertionError(f"brazo {args} falló:\n{r.stderr[-2000:]}")
        return json.loads(r.stdout.strip().splitlines()[-1])

    @staticmethod
    def _divergencia(a, b) -> tuple[float, int, int]:
        pa, pb = np.asarray(a, np.float64), np.asarray(b, np.float64)
        d = np.linalg.norm(pa - pb, axis=1)
        return float(d.max()), int((d > 0.01).sum()), int((d == 0.0).sum())

    def test_replicar_solo_el_ecs_no_replica_la_partida(self, capsys) -> None:
        """**El sabotaje declarado de C9**: mandar solo `snapshot()`."""
        import json

        servidor = self._brazo("servidor")
        entrada = json.dumps({"ecs": servidor["ecs"], "scratch": servidor["scratch"]})
        sin = self._brazo("cliente_sin_scratch", entrada=entrada)
        con = self._brazo("cliente_con_scratch", entrada=entrada)

        max_sin, fuera_sin, iguales_sin = self._divergencia(servidor["final"], sin["final"])
        max_con, fuera_con, iguales_con = self._divergencia(servidor["final"], con["final"])
        with capsys.disabled():
            print(
                f"\nC9 - unidad de replicacion, {self.AGENTES} agentes, "
                f"{self.FRAMES} frames, un proceso por brazo\n"
                f"  SABOTAJE (solo el ECS): max {max_sin:.6f} m · "
                f"{fuera_sin}/{self.AGENTES} por encima de 1 cm · "
                f"identicos {iguales_sin}/{self.AGENTES}\n"
                f"  con el scratch:         max {max_con:.6f} m · "
                f"{fuera_con}/{self.AGENTES} · identicos {iguales_con}/{self.AGENTES}"
            )
        assert max_con == 0.0, (
            f"el cliente con scratch diverge {max_con:.6f} m: la unidad de "
            f"replicación declarada no basta"
        )
        assert max_sin > 0.1, (
            f"el sabotaje solo separa {max_sin:.6f} m: si replicar el ECS a secas "
            f"bastara, este subsistema no haría falta"
        )

    def test_dos_mundos_en_un_proceso_se_pisan_sin_arena(self, capsys) -> None:
        """El otro defecto: **10,849192 m** medidos por el panel."""
        solo = self._brazo("un_mundo", "sin")
        sin_arena = self._brazo("dos_mundos", "sin")
        con_arena = self._brazo("dos_mundos", "arena")

        max_sin, fuera_sin, _ = self._divergencia(solo["final"], sin_arena["final"])
        max_con, fuera_con, iguales = self._divergencia(solo["final"], con_arena["final"])
        with capsys.disabled():
            print(
                f"\nC9/mundos - el mismo mundo A, solo contra acompanado\n"
                f"  SIN arena: max {max_sin:.6f} m · {fuera_sin}/{self.AGENTES} "
                f"por encima de 1 cm\n"
                f"  CON arena: max {max_con:.6f} m · {fuera_con}/{self.AGENTES} · "
                f"identicos {iguales}/{self.AGENTES}"
            )
        assert max_con == 0.0, (
            f"con arena, el mundo A sigue notando al B en {max_con:.6f} m: el intercambio no aísla"
        )
        assert max_sin > 1.0, (
            f"sin arena solo se pisan {max_sin:.6f} m: si no se pisaran, este "
            f"subsistema no haría falta"
        )


class TestCosteDelIntercambio:
    """Lo que cuesta cambiar de mundo. Se publica en vez de suponerse: un
    intercambio más caro que el tick convertiría la solución en el problema."""

    def test_el_intercambio_se_mide_y_se_publica(self, capsys) -> None:
        import time

        from engine.serial.scratch import _REGISTRY

        previo = dict(_REGISTRY)
        clear_registry()
        modulo = _Modulo()
        # Un scratch del tamaño del de la colonia, que son 786.444 B declarados.
        grande = np.zeros(196_608, dtype=np.float32)
        s = ModuleScratch("tests.arena.grande")
        s.array("grande", grande)
        s.field("turno", modulo, "turno")
        try:
            arena = ScratchArena()
            a, b = object(), object()
            arena.register(a)
            arena.register(b)
            bytes_bloque = block_nbytes(snapshot_all())
            for _ in range(20):
                with arena.bound(a):
                    pass
                with arena.bound(b):
                    pass
            # El suelo se intercala con la medida, no se toma al final.
            muestrear(2)
            suelos = muestrear()
            muestras = []
            for i in range(200):
                t0 = time.perf_counter()
                with arena.bound(a):
                    pass
                muestras.append((time.perf_counter() - t0) * 1000.0)
                t0 = time.perf_counter()
                with arena.bound(b):
                    pass
                muestras.append((time.perf_counter() - t0) * 1000.0)
                if i % 50 == 49:
                    suelos.extend(muestrear(1))
            suelos.extend(muestrear())
            p50 = float(np.median(muestras))
            tick_ms = 50.0  # el tick del servidor, 20 Hz
            # **El umbral era `tick_ms * 0.05` = 2,5 ms, un absoluto sin
            # denominador**, y se convirtió en la Fase 21. Lo que el criterio
            # afirma —«el intercambio no se come el 5 % del tick»— no cambia; lo
            # que cambia es que en una máquina el doble de lenta el intercambio
            # costaba el doble y el umbral no se enteraba.
            #
            # No se afloja: es el mismo 2,5 dividido por la unidad que sigue a
            # la máquina. El tick de 20 Hz sigue publicándose como fracción,
            # porque es la magnitud que el criterio nombra, pero **no arbitra**.
            umbral = round(tick_ms * 0.05 / SUELO_DE_REFERENCIA_MS, 4)
            cociente = en_suelos(p50, suelos)
            suelo_p50 = statistics.median(suelos)
            with capsys.disabled():
                print(
                    f"\n45c/coste - intercambio de scratch de {bytes_bloque:,} B\n"
                    f"  suelo intercalado: p50 {suelo_p50:.4f} ms · "
                    f"dispersion {dispersion(suelos):.3f} · "
                    f"deriva {suelo_p50 / SUELO_DE_REFERENCIA_MS:.3f} (diagnostico)\n"
                    f"  p50 {cociente:.4f} suelos (umbral {umbral})\n"
                    f"  informativo, NO arbitra: {p50:.4f} ms · p99 "
                    f"{np.percentile(muestras, 99):.4f} · max {max(muestras):.4f} · "
                    f"fraccion de un tick de 20 Hz {p50 / tick_ms:.2%}\n"
                    f"  estado termico: no controlado, portatil pasivo"
                )
            assert cociente < umbral, (
                f"el intercambio cuesta {cociente:.4f} suelos ({p50:.4f} ms sobre "
                f"un suelo de {suelo_p50:.4f}), más del 5 % del tick: aislar los "
                f"mundos costaría más que simularlos"
            )
        finally:
            clear_registry()
            _REGISTRY.update(previo)
