"""Tests del ECS v1: semántica estructural normativa (docs/design/ecs-v1.md)."""

import numpy as np
import pytest

from engine.ecs import (
    EcsStructuralError,
    EcsValidationError,
    EntityNotAlive,
    World,
    bind_queries,
    component,
    f32,
    pack,
    system,
    tag,
    unpack,
)
from engine.ecs.components import _register, meta_of


@component
class Pos:
    x: f32
    y: f32


@component
class Vel:
    x: f32
    y: f32


@component
class Health:
    value: f32 = 100.0


@tag
class Frozen: ...


class TestEntidades:
    def test_spawn_get_despawn_generaciones(self) -> None:
        w = World()
        e = w.spawn(Pos(x=1.0, y=2.0))
        assert w.alive(e)
        assert w.get(e, Pos).x == 1.0
        w.despawn(e)
        assert not w.alive(e)
        # el índice reciclado produce OTRA entity (generación nueva)
        e2 = w.spawn(Pos(x=9.0, y=9.0))
        assert unpack(e2)[0] == unpack(e)[0]
        assert e2 != e
        assert not w.alive(e)  # el handle viejo sigue muerto (anti-ABA)

    def test_get_sobre_muerta_lanza(self) -> None:
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        w.despawn(e)
        with pytest.raises(EntityNotAlive):
            w.get(e, Pos)

    def test_proxy_re_resuelve_tras_apply(self) -> None:
        """El proxy guarda la Entity, no la fila: tras despawns con swap,
        sigue leyendo la entidad correcta (regla del panel)."""
        w = World()
        a = w.spawn(Pos(x=1.0, y=0.0))
        b = w.spawn(Pos(x=2.0, y=0.0))
        proxy_b = w.get(b, Pos)
        w.despawn(a)  # swap-remove: b se muda a la fila 0
        assert proxy_b.x == 2.0

    def test_proxy_devuelve_tipos_python(self) -> None:
        w = World()
        e = w.spawn(Pos(x=1.5, y=0.0))
        assert type(w.get(e, Pos).x) is float

    def test_pack_round_trip_con_numpy(self) -> None:
        e = pack(123, 456)
        assert int(np.int64(e)) == e
        assert unpack(int(np.int64(e))) == (123, 456)

    def test_spawn_batch_devuelve_entities(self) -> None:
        w = World()
        ents = w.spawn_batch(100, Pos(x=np.arange(100, dtype=np.float32), y=0.0))
        assert ents.shape == (100,)
        assert all(w.alive(int(e)) for e in ents)
        # el orden del array corresponde al orden de los datos de entrada
        assert w.get(int(ents[7]), Pos).x == 7.0


class TestSwapRemove:
    def test_despawn_ultima_fila_no_corrompe_indices(self) -> None:
        w = World()
        entities = [w.spawn(Pos(x=float(i), y=0.0)) for i in range(3)]
        w.despawn(entities[2])  # última fila: caso degenerado
        assert w.get(entities[0], Pos).x == 0.0
        assert w.get(entities[1], Pos).x == 1.0

    def test_despawn_unica_fila(self) -> None:
        w = World()
        e = w.spawn(Pos(x=1.0, y=0.0))
        w.despawn(e)
        assert not w.alive(e)
        assert w.stats()["entities"] == 0

    def test_despawn_intermedio_actualiza_al_movido(self) -> None:
        w = World()
        entities = [w.spawn(Pos(x=float(i), y=0.0)) for i in range(5)]
        w.despawn(entities[1])
        for i in (0, 2, 3, 4):
            assert w.get(entities[i], Pos).x == float(i)

    def test_mudanza_de_ultima_fila(self) -> None:
        w = World()
        a = w.spawn(Pos(x=1.0, y=0.0))
        b = w.spawn(Pos(x=2.0, y=0.0))
        w.add(b, Frozen())  # b es la última fila de su tabla
        assert w.get(a, Pos).x == 1.0
        assert w.get(b, Pos).x == 2.0
        assert w.has(b, Frozen)


class TestEstructural:
    def test_add_existente_y_remove_ausente(self) -> None:
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        with pytest.raises(EcsValidationError, match="ya presente"):
            w.add(e, Pos(x=1.0, y=1.0))
        with pytest.raises(EcsValidationError, match="ausente"):
            w.remove(e, Health)

    def test_remove_ultimo_componente_es_legal(self) -> None:
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        w.remove(e, Pos)
        assert w.alive(e)  # entidad-marcador con firma vacía

    def test_add_conserva_valores_compartidos(self) -> None:
        w = World()
        e = w.spawn(Pos(x=3.0, y=4.0))
        w.add(e, Health(value=50.0))
        assert w.get(e, Pos).x == 3.0
        assert w.get(e, Health).value == 50.0

    def test_estructural_durante_iteracion_lanza(self) -> None:
        w = World()
        w.spawn(Pos(x=0.0, y=0.0))
        q = w.query(Pos)
        for _ in q:
            with pytest.raises(EcsStructuralError):
                w.spawn(Pos(x=1.0, y=1.0))
            with pytest.raises(EcsStructuralError):
                w.apply(w.commands())


class TestCommandBuffer:
    def test_spawn_reservado_y_referenciable(self) -> None:
        w = World()
        cmd = w.commands()
        nuevo = cmd.spawn(Pos(x=1.0, y=1.0))
        assert not w.alive(nuevo)  # reservado, no materializado
        with pytest.raises(EntityNotAlive):
            w.get(nuevo, Pos)
        cmd.add(nuevo, Frozen())  # referenciable en el mismo buffer
        w.apply(cmd)
        assert w.alive(nuevo)
        assert w.has(nuevo, Frozen)

    def test_orden_de_grabacion_estricto(self) -> None:
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        cmd = w.commands()
        cmd.add(e, Health())
        cmd.remove(e, Health)  # add→remove: la entidad queda SIN Health
        w.apply(cmd)
        assert not w.has(e, Health)

    def test_doble_despawn_es_noop_contado(self) -> None:
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        cmd = w.commands()
        cmd.despawn(e)
        cmd.despawn(e)
        w.apply(cmd)  # release: no lanza
        assert w.stats()["skipped_commands"] == 1

    def test_add_sobre_muerta_error_en_debug(self) -> None:
        w = World(debug=True)
        e = w.spawn(Pos(x=0.0, y=0.0))
        cmd = w.commands()
        cmd.despawn(e)
        cmd.add(e, Health())
        with pytest.raises(EntityNotAlive):
            w.apply(cmd)


class TestQueries:
    def test_validaciones(self) -> None:
        w = World()
        with pytest.raises(EcsValidationError, match="duplicado"):
            w.query(Pos, Pos)
        with pytest.raises(EcsValidationError, match="write"):
            w.query(Pos, write=(Vel,))
        with pytest.raises(EcsValidationError, match="tag"):
            w.query(Frozen)

    def test_entities_flag(self) -> None:
        w = World()
        e = w.spawn(Pos(x=1.0, y=0.0))
        q = w.query(Pos, entities=True)
        for ents, pos in q:
            assert int(ents[0]) == e
            assert pos.x[0] == 1.0

    def test_query_ve_arquetipos_nuevos(self) -> None:
        w = World()
        q = w.query(Pos)
        assert sum(1 for _ in q) == 0
        w.spawn(Pos(x=0.0, y=0.0))
        w.spawn(Pos(x=0.0, y=0.0), Vel(x=0.0, y=0.0))  # otro arquetipo con Pos
        assert sum(1 for _ in q) == 2

    def test_columnas_c_contiguas_tras_crecimiento_y_swap(self) -> None:
        """Contrato de extracción de render (Fase 4)."""
        w = World()
        ents = [w.spawn(Pos(x=float(i), y=0.0)) for i in range(100)]  # fuerza growth x2
        w.despawn(ents[3])
        for (pos,) in [v for v in w.query(Pos)]:
            assert pos.x.flags["C_CONTIGUOUS"]
            assert pos.x.dtype == np.float32
            memoryview(pos.x)  # apto para rhi.write_buffer

    def test_debug_vistas_read_only_fuera_de_write(self) -> None:
        w = World(debug=True)
        w.spawn(Pos(x=0.0, y=0.0), Vel(x=0.0, y=0.0))
        q = w.query(Pos, Vel, write=(Pos,))
        for pos, vel in q:
            pos.x += 1.0  # declarado: permitido
            with pytest.raises(ValueError):
                vel.x += 1.0  # no declarado: read-only


class TestChanged:
    def test_no_observa_sus_propios_writes(self) -> None:
        w = World()
        w.spawn(Pos(x=0.0, y=0.0))
        q = w.query(Pos, write=(Pos,), changed=(Pos,))
        assert sum(1 for _ in q) == 1  # primera pasada: todo es nuevo
        assert sum(1 for _ in q) == 0  # su propio write no re-dispara

    def test_write_ajeno_si_dispara(self) -> None:
        w = World()
        w.spawn(Pos(x=0.0, y=0.0))
        lector = w.query(Pos, changed=(Pos,))
        escritor = w.query(Pos, write=(Pos,))
        assert sum(1 for _ in lector) == 1
        assert sum(1 for _ in lector) == 0
        for _ in escritor:
            pass
        assert sum(1 for _ in lector) == 1  # el write ajeno re-dispara

    def test_break_no_comitea(self) -> None:
        w = World()
        w.spawn(Pos(x=0.0, y=0.0))
        w.spawn(Pos(x=0.0, y=0.0), Vel(x=0.0, y=0.0))
        q = w.query(Pos, changed=(Pos,))
        for _ in q:
            break  # abandono: nada se comitea
        assert sum(1 for _ in q) == 2  # re-entrega TODO (falso positivo seguro)

    def test_spawn_dispara_changed(self) -> None:
        w = World()
        w.spawn(Pos(x=0.0, y=0.0))
        q = w.query(Pos, changed=(Pos,))
        assert sum(1 for _ in q) == 1
        assert sum(1 for _ in q) == 0
        w.spawn(Pos(x=1.0, y=1.0))  # fila nueva = escritura de sus componentes
        assert sum(1 for _ in q) == 1

    def test_estado_por_handle_no_compartido(self) -> None:
        w = World()
        w.spawn(Pos(x=0.0, y=0.0))
        q1 = w.query(Pos, changed=(Pos,))
        q2 = w.query(Pos, changed=(Pos,))
        assert sum(1 for _ in q1) == 1
        assert sum(1 for _ in q2) == 1  # q1 no consumió los cambios de q2


class TestIterMaterializado:
    def test_snapshot_y_writeback_solo_de_write(self) -> None:
        w = World()
        e = w.spawn(Pos(x=1.0, y=1.0), Vel(x=5.0, y=5.0))
        for t in w.iter(Pos, Vel, write=(Pos,)):
            assert type(t.pos_x[0]) is float  # tipos Python nativos (Nivel B)
            t.pos_x[0] = 42.0
            t.vel_x[0] = 99.0  # NO declarado en write: se descarta
        assert w.get(e, Pos).x == 42.0
        assert w.get(e, Vel).x == 5.0

    def test_entities_disponibles(self) -> None:
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        for t in w.iter(Pos):
            assert t.entities[0] == e
            assert list(t.rows()) == [0]

    def test_validaciones(self) -> None:
        w = World()
        with pytest.raises(EcsValidationError):
            w.iter(Pos, write=(Vel,)).__next__()


class TestHotReload:
    def test_mismo_nombre_y_schema_reutiliza_id(self) -> None:
        """La identidad es el nombre cualificado: un reload no rompe tablas."""
        meta_antes = meta_of(Pos)

        class PosRecargada:
            x: f32
            y: f32

        PosRecargada.__module__ = Pos.__module__
        PosRecargada.__qualname__ = Pos.__qualname__
        recargada = component(PosRecargada)
        assert meta_of(recargada).id == meta_antes.id

    def test_schema_distinto_lanza(self) -> None:
        with pytest.raises(EcsValidationError, match="schema distinto"):
            _register(f"{Pos.__module__}.{Pos.__qualname__}", (), True, Pos)


class TestRegresionesRevision:
    """Regresiones de los hallazgos confirmados en la revisión de Fase 3."""

    def test_apply_fallido_no_duplica_al_reintentar(self) -> None:
        """[crítica] El buffer se consume: un reintento no re-ejecuta spawns
        ya materializados (dejaba filas zombi permanentes)."""
        w = World()
        e = w.spawn(Pos(x=1.0, y=1.0))
        cmd = w.commands()
        nuevo = cmd.spawn(Pos(x=2.0, y=2.0))
        cmd.add(e, Pos(x=0.0, y=0.0))  # falla: componente ya presente
        with pytest.raises(EcsValidationError):
            w.apply(cmd)
        assert w.alive(nuevo)
        entidades_tras_fallo = w.stats()["entities"]
        with pytest.raises(EcsValidationError):
            w.apply(cmd)  # reintento: el spawn NO se repite
        assert w.stats()["entities"] == entidades_tras_fallo
        # sin filas huérfanas: cada fila entregada corresponde a una entidad viva
        for ents, _pos in w.query(Pos, entities=True):
            for ent in ents.tolist():
                assert w.alive(ent)

    def test_componentes_homonimos_en_iter_lanzan(self) -> None:
        """[mayor] Dos clases con igual __name__ en módulos distintos
        colisionaban en el mismo slot y se pisaban los datos en silencio."""

        class Damage:
            amount: f32

        class Damage2:
            amount: f32

        Damage.__module__ = "juego.m1"
        Damage2.__module__ = "juego.m2"
        # Mismo nombre de clase, módulo distinto: identidades ECS distintas
        # (la clave es el nombre cualificado) pero prefijo de atributo idéntico.
        Damage2.__name__ = "Damage"
        Damage2.__qualname__ = "Damage"
        d1 = component(Damage)
        d2 = component(Damage2)
        w = World()
        w.spawn(d1(amount=10.0), d2(amount=99.0))
        with pytest.raises(EcsValidationError, match="colisión"):
            next(iter(w.iter(d1, d2)))

    def test_spawn_batch_valida_longitudes(self) -> None:
        """[mayor] Un array de longitud errónea fugaba índices y rompía el
        invariante del índice denso (alive() llegaba a lanzar IndexError)."""
        w = World()
        with pytest.raises(EcsValidationError, match="forma"):
            w.spawn_batch(100, Pos(x=np.zeros(50, dtype=np.float32), y=0.0))
        # el mundo queda consistente: alive() nunca lanza
        for candidato in (0, 50, 99):
            assert w.alive(candidato) is False
        # y el mundo sigue siendo usable
        ents = w.spawn_batch(10, Pos(x=0.0, y=0.0))
        assert len(ents) == 10

    def test_spawn_con_valor_invalido_libera_la_reserva(self) -> None:
        """[menor] El índice reservado se fugaba si el push fallaba."""
        w = World()
        with pytest.raises(EcsValidationError):
            w.spawn(Pos(x="no soy un float", y=0.0))
        e = w.spawn(Pos(x=1.0, y=1.0))
        assert unpack(e)[0] == 0  # el índice se reutilizó: no hubo fuga

    def test_with_tags_y_without_tags(self) -> None:
        """[mayor] El mensaje de error prometía with_tags= y no existía."""
        w = World()
        congelada = w.spawn(Pos(x=1.0, y=0.0), Frozen())
        w.spawn(Pos(x=2.0, y=0.0))
        con = w.query(Pos, with_tags=(Frozen,))
        sin = w.query(Pos, without_tags=(Frozen,))
        assert [p.x[0] for (p,) in con] == [1.0]
        assert [p.x[0] for (p,) in sin] == [2.0]
        w.remove(congelada, Frozen)
        assert sum(1 for _ in con) == 0
        assert sum(1 for _ in sin) == 1  # ambas entidades en la misma tabla ahora

    def test_with_tags_valida_que_sean_tags(self) -> None:
        w = World()
        with pytest.raises(EcsValidationError, match="no es un tag"):
            w.query(Pos, with_tags=(Vel,))
        with pytest.raises(EcsValidationError, match="with_tags y without_tags"):
            w.query(Pos, with_tags=(Frozen,), without_tags=(Frozen,))

    def test_iter_entities_es_perezoso(self) -> None:
        """[mayor] entities se materializaba siempre (~106 µs/frame no usados)."""
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0))
        for t in w.iter(Pos):
            assert t._entities_cache is None  # aún no se ha pagado
            assert t.entities[0] == e
            assert t._entities_cache is not None  # cacheado tras el primer uso


class TestContratosDeExtraccion:
    """Contratos que la Fase 4 (extracción de render) consumirá."""

    def test_campos_vectoriales_contiguos(self) -> None:
        @component
        class Transform:
            xyz: tuple[f32, 3]

        w = World()
        ents = [w.spawn(Transform(xyz=(float(i), 0.0, 0.0))) for i in range(100)]
        w.despawn(ents[5])
        for (tr,) in w.query(Transform):
            assert tr.xyz.shape == (99, 3)
            assert tr.xyz.dtype == np.float32
            assert tr.xyz.flags["C_CONTIGUOUS"]
            memoryview(tr.xyz)  # apto para rhi.write_buffer sin copia

    def test_proxy_de_campo_vectorial_devuelve_tupla(self) -> None:
        @component
        class Vec3:
            v: tuple[f32, 3]

        w = World()
        e = w.spawn(Vec3(v=(1.0, 2.0, 3.0)))
        assert w.get(e, Vec3).v == (1.0, 2.0, 3.0)

    def test_entity_ref_marcado_para_el_serializador(self) -> None:
        from engine.ecs import entity_ref, i64
        from engine.ecs.components import meta_of as meta

        @component
        class Link:
            target: entity_ref
            plain: i64

        campos = {f.name: f for f in meta(Link).fields}
        assert campos["target"].dtype.is_entity is True
        assert campos["plain"].dtype.is_entity is False
        assert campos["target"].schema_key() != campos["plain"].schema_key()


class TestSistemas:
    def test_metadatos_y_binding(self) -> None:
        @system(queries=[dict(comps=(Pos, Vel), write=(Pos,))])
        def integrate(world, q, dt):
            for pos, vel in q:
                pos.x += vel.x * dt

        assert integrate.__ecs_system__.queries[0].write == (Pos,)
        w = World()
        e = w.spawn(Pos(x=0.0, y=0.0), Vel(x=2.0, y=0.0))
        (q,) = bind_queries(w, integrate)
        integrate(w, q, 0.5)
        assert w.get(e, Pos).x == 1.0
