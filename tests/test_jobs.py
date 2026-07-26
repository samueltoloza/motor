"""Tests del scheduler (docs/design/frame-v1.md §1).

La mayoría son regresiones de hallazgos del panel: cada uno documenta la
alternativa incorrecta que el diseño original tenía.
"""

import numpy as np
import pytest

from engine.ecs import World, component, f32, system, tag
from engine.jobs import Schedule, ScheduleError, SequentialExecutor, ThreadPoolExecutor


@component
class Pos:
    x: f32


@component
class Vel:
    x: f32


@component
class Hp:
    v: f32 = 100.0


@tag
class Dead: ...


@system(queries=[dict(comps=(Pos, Vel), write=(Pos,))], reads=(Pos, Vel), writes=(Pos,))
def move(ctx) -> None:
    for pos, vel in ctx.queries[0]:
        np.add(pos.x, vel.x * ctx.dt, out=pos.x)


@system(queries=[dict(comps=(Hp,), write=(Hp,))], reads=(Hp,), writes=(Hp,))
def damage(ctx) -> None:
    for (hp,) in ctx.queries[0]:
        np.subtract(hp.v, 10.0, out=hp.v)


@system(queries=[dict(comps=(Hp,), entities=True)], reads=(Hp,), records_commands=True)
def reaper(ctx) -> None:
    for ents, hp in ctx.queries[0]:
        for e, v in zip(ents.tolist(), hp.v.tolist(), strict=True):
            if v <= 0.0 and ctx.world.alive(e):
                ctx.commands.despawn(e)


class TestEtapas:
    def test_sistemas_sin_conflicto_comparten_etapa(self) -> None:
        w = World()
        s = Schedule()
        s.add(move)  # escribe Pos
        s.add(damage)  # escribe Hp: sin conflicto
        stats = s.build(w)
        assert stats.stages == 1
        assert stats.stage_widths == (2,)

    def test_conflicto_separa_etapas(self) -> None:
        w = World()
        s = Schedule()
        s.add(damage)  # escribe Hp
        s.add(reaper)  # lee Hp → conflicto
        stats = s.build(w)
        assert stats.stages == 2
        assert s.stages == (("damage",), ("reaper",))

    def test_orden_relativo_se_conserva(self) -> None:
        """Propiedad que hace correcto el paralelismo."""
        w = World()
        s = Schedule()
        s.add(move)
        s.add(damage)
        s.add(reaper)
        s.build(w)
        etapas = s.stages
        pos_damage = next(i for i, st in enumerate(etapas) if "damage" in st)
        pos_reaper = next(i for i, st in enumerate(etapas) if "reaper" in st)
        assert pos_damage < pos_reaper

    def test_sistemas_con_comandos_se_serializan(self) -> None:
        """Recurso sintético Structural: los comandos conflictúan por ENTIDAD,
        no por tipo de componente — dos sistemas con sets disjuntos podían
        pisarse (reproducido por el panel)."""

        @system(reads=(Pos,), records_commands=True)
        def a(ctx) -> None: ...

        @system(reads=(Hp,), records_commands=True)
        def b(ctx) -> None: ...

        w = World()
        s = Schedule()
        s.add(a)
        s.add(b)
        stats = s.build(w)
        assert stats.stages == 2, "dos grabadores de comandos deben serializarse"

    def test_main_thread_aisla(self) -> None:
        @system(reads=(Pos,), main_thread=True)
        def sube_a_gpu(ctx) -> None: ...

        @system(reads=(Hp,), main_thread=True)
        def toca_ventana(ctx) -> None: ...

        w = World()
        s = Schedule()
        s.add(sube_a_gpu)
        s.add(toca_ventana)
        assert s.build(w).stages == 2


class TestValidacion:
    def test_funcion_sin_decorador(self) -> None:
        s = Schedule()
        with pytest.raises(ScheduleError, match="@system"):
            s.add(lambda ctx: None)

    def test_add_despues_de_build(self) -> None:
        w = World()
        s = Schedule()
        s.build(w)
        with pytest.raises(ScheduleError, match="después de build"):
            s.add(move)

    def test_build_dos_veces(self) -> None:
        w = World()
        s = Schedule()
        s.build(w)
        with pytest.raises(ScheduleError, match="dos veces"):
            s.build(w)

    def test_run_sin_build(self) -> None:
        w = World()
        with pytest.raises(ScheduleError, match="sin build"):
            Schedule().run(w, 0.016)

    def test_query_write_no_declarado_en_el_sistema(self) -> None:
        """Validación cruzada entre los dos sitios de declaración."""

        @system(queries=[dict(comps=(Pos,), write=(Pos,))], reads=(Pos,))  # falta writes=
        def incoherente(ctx) -> None: ...

        s = Schedule()
        s.add(incoherente)
        with pytest.raises(ScheduleError, match="writes="):
            s.build(World())

    def test_query_usa_componente_no_declarado(self) -> None:
        @system(queries=[dict(comps=(Pos, Vel))], reads=(Pos,))  # falta Vel
        def incompleto(ctx) -> None: ...

        s = Schedule()
        s.add(incompleto)
        with pytest.raises(ScheduleError, match="no declarados"):
            s.build(World())


def _snapshot(world: World) -> list:
    """Estado comparable: entidades vivas por firma de arquetipo."""
    out = []
    for signature, table in world._tables.items():
        if table.count:
            out.append((tuple(sorted(signature)), sorted(table.entities[: table.count].tolist())))
    return sorted(out)


def _escena(world: World) -> None:
    world.spawn_batch(50, Pos(x=0.0), Vel(x=1.0))
    world.spawn_batch(30, Hp(v=25.0))


class TestEquivalenciaDeEjecutores:
    def test_mismo_estado_con_spawns_y_despawns(self) -> None:
        """La propiedad central del diseño: cambiar de ejecutor no cambia el
        resultado. Con cambios estructurales, que es donde el diseño original
        fallaba (el secuencial ignoraba las etapas y aplicaba en otro punto)."""
        mundos = []
        for executor in (SequentialExecutor(), ThreadPoolExecutor()):
            w = World()
            _escena(w)
            s = Schedule(executor=executor)
            s.add(move)
            s.add(damage)
            s.add(reaper)
            s.build(w)
            for f in range(6):
                s.run(w, 1 / 60, f)
            s.shutdown()
            mundos.append(w)
        assert _snapshot(mundos[0]) == _snapshot(mundos[1])
        # y hubo despawns de verdad: el escenario ejercita la ruta estructural
        assert mundos[0].stats()["entities"] < 80


class TestPoliticaDeErrores:
    def test_excepcion_no_envenena_el_mundo(self) -> None:
        """Un sistema que lanza dentro de un query dejaba _iter_depth
        incrementado y el mundo inutilizable (hallazgo bloqueante)."""

        @system(queries=[dict(comps=(Pos,))], reads=(Pos,), records_commands=True)
        def explota(ctx) -> None:
            for _ in ctx.queries[0]:
                ctx.commands.spawn(Pos(x=1.0))
                raise RuntimeError("boom")

        w = World()
        w.spawn_batch(4, Pos(x=0.0))
        s = Schedule()
        s.add(explota)
        s.build(w)
        for _ in range(5):
            with pytest.raises(RuntimeError, match="boom"):
                s.run(w, 0.016)
        # el mundo sigue usable: el guardia se restableció
        w.spawn(Pos(x=9.0))
        assert w.stats()["entities"] == 5

    def test_no_fuga_indices_reservados(self) -> None:
        """cmd.spawn reserva un Entity al grabar; un frame abortado los fugaba."""

        @system(reads=(Pos,), records_commands=True)
        def falla_tras_spawn(ctx) -> None:
            ctx.commands.spawn(Pos(x=1.0))
            ctx.commands.spawn(Pos(x=2.0))
            raise RuntimeError("abortado")

        w = World()
        s = Schedule()
        s.add(falla_tras_spawn)
        s.build(w)
        with pytest.raises(RuntimeError):
            s.run(w, 0.016)
        indices_tras_primero = len(w._allocator)
        for _ in range(20):
            with pytest.raises(RuntimeError):
                s.run(w, 0.016)
        assert len(w._allocator) == indices_tras_primero, "los índices se reciclan, no se fugan"


class TestRegresionesRevision:
    """Regresiones de los hallazgos confirmados en la revisión de Fase 4."""

    def test_excepcion_en_hilo_no_envenena_a_otro_que_itera(self) -> None:
        """[crítica] El guardia de iteración era un contador GLOBAL: la
        excepción de un sistema ponía a cero la profundidad de otro hilo que
        seguía iterando, el contador acababa en −1 (truthy) y TODO cambio
        estructural fallaba para siempre."""

        @system(queries=[dict(comps=(Pos,))], reads=(Pos,))
        def lento(ctx) -> None:
            for (pos,) in ctx.queries[0]:
                for _ in range(50):
                    np.add(pos.x, 0.0, out=pos.x)

        @system(reads=(Hp,))
        def explota(ctx) -> None:
            raise RuntimeError("boom")

        w = World()
        w.spawn_batch(200, Pos(x=0.0))
        w.spawn_batch(10, Hp(v=1.0))
        s = Schedule(executor=ThreadPoolExecutor(workers=2))
        s.add(lento)
        s.add(explota)
        assert s.build(w).stage_widths == (2,), "deben compartir etapa"
        with pytest.raises(RuntimeError, match="boom"):
            s.run(w, 0.016)
        s.shutdown()
        w.spawn(Pos(x=1.0))  # el mundo sigue usable
        assert w.stats()["entities"] == 211

    def test_threadpool_sin_pool_ejecuta_toda_la_etapa(self) -> None:
        """[crítica] Con workers<=1 el ejecutor corría solo stage[0] y
        descartaba los demás en silencio — justo la configuración con la que
        ADR-0005 pide comparar 1 hilo contra N."""
        llamados: list[str] = []

        @system(reads=(Pos,))
        def uno(ctx) -> None:
            llamados.append("uno")

        @system(reads=(Vel,))
        def dos(ctx) -> None:
            llamados.append("dos")

        @system(reads=(Hp,))
        def tres(ctx) -> None:
            llamados.append("tres")

        for workers in (1, 2, None):
            llamados.clear()
            w = World()
            s = Schedule(executor=ThreadPoolExecutor(workers=workers))
            s.add(uno)
            s.add(dos)
            s.add(tres)
            assert s.build(w).stage_widths == (3,)
            s.run(w, 0.016)
            s.shutdown()
            assert sorted(llamados) == ["dos", "tres", "uno"], f"con workers={workers}"

    def test_recordar_comandos_serializa_las_etapas(self) -> None:
        """Dos declarantes de comandos nunca comparten etapa, así que la
        etapa que va primero confirma sus comandos con normalidad aunque una
        posterior falle: es la semántica de barrera por etapa."""

        @system(reads=(Pos,), records_commands=True)
        def graba(ctx) -> None:
            ctx.commands.spawn(Pos(x=1.0))

        @system(reads=(Hp,), records_commands=True)
        def falla(ctx) -> None:
            raise RuntimeError("abortado")

        w = World()
        s = Schedule()
        s.add(graba)
        s.add(falla)
        assert s.build(w).stages == 2
        for _ in range(3):
            with pytest.raises(RuntimeError):
                s.run(w, 0.016)
        assert w.stats()["entities"] == 3  # la etapa 0 confirmó, la 1 falló

    def test_excepcion_descarta_los_buffers_de_toda_la_etapa(self) -> None:
        """[mayor] Los comandos de un compañero de etapa ni se aplicaban ni se
        descartaban, y como el buffer se reutiliza entre frames, reaparecían
        en el siguiente. Alcanzable cuando un sistema graba comandos SIN
        declarar ``records_commands`` (la declaración es manual)."""

        @system(reads=(Pos,))  # graba sin declararlo: no hay Structural
        def graba_sin_declarar(ctx) -> None:
            ctx.commands.spawn(Pos(x=1.0))

        @system(reads=(Hp,))
        def falla(ctx) -> None:
            raise RuntimeError("abortado")

        w = World()
        s = Schedule()
        s.add(graba_sin_declarar)
        s.add(falla)
        assert s.build(w).stage_widths == (2,), "sin declarar, comparten etapa"
        for _ in range(5):
            with pytest.raises(RuntimeError):
                s.run(w, 0.016)
        assert w.stats()["entities"] == 0, "ningún spawn debe materializarse"
        assert len(w._allocator) <= 2, "los índices reservados se reciclan"


class TestValidacionDeSetsEnDev:
    def test_get_sin_declarar_lanza_en_dev(self) -> None:
        """ADR-0005 §5 prometía que mentir en el write-set es error inmediato,
        pero solo Query estaba protegido: iter() y get() escribían en silencio."""

        @system(reads=(Pos,))
        def tramposo(ctx) -> None:
            e = int(ctx.world._tables[next(iter(ctx.world._tables))].entities[0])
            ctx.world.get(e, Hp).v = 0.0  # Hp no está declarado

        w = World(debug=True)
        w.spawn(Pos(x=0.0), Hp(v=50.0))
        s = Schedule()
        s.add(tramposo)
        s.build(w)
        with pytest.raises(Exception, match="sin declararlo"):
            s.run(w, 0.016)

    def test_iter_sin_declarar_lanza_en_dev(self) -> None:
        @system(reads=(Pos,))
        def tramposo_iter(ctx) -> None:
            for _ in ctx.world.iter(Hp, write=(Hp,)):
                pass

        w = World(debug=True)
        w.spawn(Pos(x=0.0), Hp(v=50.0))
        s = Schedule()
        s.add(tramposo_iter)
        s.build(w)
        with pytest.raises(Exception, match="sin declararlo"):
            s.run(w, 0.016)

    def test_en_perf_no_valida(self) -> None:
        """La validación es de dev: en perf no se paga."""

        @system(reads=(Pos,))
        def tramposo(ctx) -> None:
            for _ in ctx.world.iter(Hp):
                pass

        w = World(debug=False)
        w.spawn(Pos(x=0.0), Hp(v=50.0))
        s = Schedule()
        s.add(tramposo)
        s.build(w)
        s.run(w, 0.016)  # no lanza


def _mata_al_primero(ctx) -> None:
    for table in list(ctx.world._tables.values()):
        if table.count:
            ctx.commands.despawn(int(table.entities[0]))
            break


class TestComandosEnBarrera:
    """Semántica normativa: los comandos se aplican al final de la ETAPA.

    Consecuencia en dos mitades, ambas deliberadas y deterministas: quien
    comparte etapa con el grabador ve el estado PREVIO; quien está en una
    etapa posterior ve el efecto. Para forzar el orden hay que crear un
    conflicto real de componentes — es la única dependencia que el DAG modela.
    """

    def test_misma_etapa_ve_el_estado_previo(self) -> None:
        visto: list[int] = []

        @system(reads=(Hp,), records_commands=True)
        def mata(ctx) -> None:
            _mata_al_primero(ctx)

        @system(queries=[dict(comps=(Hp,))], reads=(Hp,))
        def cuenta(ctx) -> None:
            visto.append(sum(len(hp.v) for (hp,) in ctx.queries[0]))

        w = World()
        w.spawn_batch(5, Hp(v=10.0))
        s = Schedule()
        s.add(mata)
        s.add(cuenta)
        s.build(w)
        assert s.stats.stages == 1, "solo leen Hp: sin conflicto, misma etapa"
        s.run(w, 0.016)
        assert visto == [5]
        assert w.stats()["entities"] == 4, "pero el comando SÍ se aplicó en la barrera"

    def test_etapa_posterior_ve_el_efecto(self) -> None:
        visto: list[int] = []

        @system(
            queries=[dict(comps=(Hp,), write=(Hp,))],
            reads=(Hp,),
            writes=(Hp,),
            records_commands=True,
        )
        def mata_escribiendo(ctx) -> None:
            for (hp,) in ctx.queries[0]:
                np.subtract(hp.v, 1.0, out=hp.v)
            _mata_al_primero(ctx)

        @system(queries=[dict(comps=(Hp,))], reads=(Hp,))
        def cuenta(ctx) -> None:
            visto.append(sum(len(hp.v) for (hp,) in ctx.queries[0]))

        w = World()
        w.spawn_batch(5, Hp(v=10.0))
        s = Schedule()
        s.add(mata_escribiendo)
        s.add(cuenta)
        s.build(w)
        assert s.stats.stages == 2, "el write sobre Hp crea el conflicto"
        s.run(w, 0.016)
        assert visto == [4]
