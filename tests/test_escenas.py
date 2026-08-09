"""Criterio C17 de la Fase 11 — cargar y descargar cien veces no acumula.

**El oráculo no es el RSS.** El proyecto ya midió en la Fase 5c que `destroy` de
una textura array devuelve **0,0 MiB al proceso**: un RSS estable no prueba que
no se acumule, y un RSS que crece puede ser del asignador y no del mundo. Por
eso C17 tiene dos puertas y la primaria es **contable y exacta**.

- **Primaria**: tras 100 ciclos de crear y destruir, `len(allocator)`, la
  free-list y las filas vivas vuelven al valor del ciclo 1.
- **Secundaria**: el RSS dentro del 5 %, publicada con su matiz.

Estado de partida, medido antes de tocar nada: `spawn_batch` dejaba **500.000
ranuras** tras 100 ciclos de 5.000 porque `alloc_fresh_block` ignoraba la
free-list a propósito. El sabotaje de C17 es volver a ese camino.
"""

import numpy as np
import pytest

from engine.ecs import Prefab, Scene, SceneEntry, World, component, f32, u32
from engine.ecs.components import meta_of
from engine.ecs.errors import EcsValidationError

N = 5_000
CICLOS = 100


@component
class Pos:
    xyz: tuple[f32, 3]


@component
class Vel:
    xyz: tuple[f32, 3]


def _poblar(world: World, n: int = N) -> None:
    ceros = np.zeros((n, 3), dtype=np.float32)
    world.spawn_batch(n, Pos(xyz=ceros), Vel(xyz=ceros.copy()))


def _estado(world: World) -> tuple[int, int, int]:
    return (
        len(world._allocator),
        len(world._allocator._free),
        sum(t.count for t in world._tables.values()),
    )


class TestC17:
    def test_cien_ciclos_no_acumulan_ranuras(self) -> None:
        """La puerta primaria, exacta: el ciclo 100 deja lo mismo que el 1."""
        world = World()
        _poblar(world)
        world.clear()
        primero = _estado(world)
        for _ in range(CICLOS - 1):
            _poblar(world)
            world.clear()
        assert _estado(world) == primero, f"{_estado(world)} contra {primero}"
        # Y el número concreto, para que un cambio de política se note aquí y
        # no en una medición de memoria dentro de tres fases.
        assert primero == (N, N, 0)

    def test_sabotaje_sin_reciclar_acumula_cien_veces_mas(self) -> None:
        """El camino de antes: índices frescos siempre, free-list ignorada.

        Se reproduce sobre el propio allocator porque es donde vivía el
        defecto. La separación no es sutil —100×— y por eso la puerta primaria
        es un igual y no una tolerancia.
        """
        from engine.ecs.entity import EntityAllocator

        recicla = EntityAllocator()
        no_recicla = EntityAllocator()
        for _ in range(CICLOS):
            indices, _ = recicla.alloc_block(N)
            recicla.free_block(indices)
            # El sabotaje: pedir siempre frescos, que es lo que hacía
            # `alloc_fresh_block`.
            start = len(no_recicla._generations)
            no_recicla._generations.extend([0] * N)
            no_recicla.free_block(range(start, start + N))
        assert len(recicla) == N
        assert len(no_recicla) == N * CICLOS
        assert len(no_recicla) / len(recicla) == CICLOS

    def test_el_identificador_de_antes_del_clear_no_revive(self) -> None:
        """Las generaciones se AVANZAN, no se reinician.

        Es la diferencia entre vaciar el mundo y fingir que nunca existió. Con
        las generaciones a cero, un identificador que el juego se guardó antes
        del `clear()` vuelve a estar vivo apuntando a **otra** entidad — y eso
        no lanza: devuelve datos plausibles de quien no es.
        """
        world = World()
        entidades = world.spawn_batch(4, Pos(xyz=np.zeros((4, 3), dtype=np.float32)))
        viejo = int(entidades[0])
        assert world.alive(viejo)
        world.clear()
        assert not world.alive(viejo)
        nuevas = world.spawn_batch(4, Pos(xyz=np.zeros((4, 3), dtype=np.float32)))
        assert not world.alive(viejo), "el identificador viejo resucitó"
        assert viejo not in set(nuevas.tolist())

    def test_el_indice_se_reutiliza_pero_el_identificador_no(self) -> None:
        """Reciclar el índice es el objetivo; reciclar el identificador, el
        fallo que el reciclado podría introducir."""
        world = World()
        a = world.spawn_batch(3, Pos(xyz=np.zeros((3, 3), dtype=np.float32)))
        world.clear()
        b = world.spawn_batch(3, Pos(xyz=np.zeros((3, 3), dtype=np.float32)))
        indices_a = {int(e) & 0xFFFFFFFF for e in a}
        indices_b = {int(e) & 0xFFFFFFFF for e in b}
        assert indices_a == indices_b, "no se reutilizaron los índices"
        assert not (set(a.tolist()) & set(b.tolist())), "se repitió un identificador"

    def test_clear_deja_las_queries_viendo_lo_nuevo(self) -> None:
        """Un query construido ANTES del `clear()` tiene que ver la escena nueva.

        Sin subir la época de arquetipos se queda con su lista de tablas
        cacheada. Están vacías, así que no devolvería basura: devolvería
        **nada**, en silencio, también para las entidades nuevas.
        """
        world = World()
        _poblar(world, 8)
        query = world.query(Pos)
        assert sum(len(v[0].xyz) for v in query) == 8
        world.clear()
        assert sum(len(v[0].xyz) for v in query) == 0
        _poblar(world, 5)
        assert sum(len(v[0].xyz) for v in query) == 5, "el query se quedó en la escena vieja"

    def test_las_tablas_conservan_su_capacidad(self) -> None:
        """Vaciar no es descartar: la capacidad es memoria ya pedida.

        Tirarla obligaría a reasignar en el primer frame de la escena nueva,
        que es justo donde el motor no quiere asignar.
        """
        world = World()
        _poblar(world, 1024)
        capacidades = {sig: t.capacity for sig, t in world._tables.items()}
        world.clear()
        assert {sig: t.capacity for sig, t in world._tables.items()} == capacidades
        assert all(t.count == 0 for t in world._tables.values())

    def test_clear_sobre_un_mundo_vacio_no_hace_nada(self) -> None:
        world = World()
        world.clear()
        assert _estado(world) == (0, 0, 0)
        world.clear()
        assert _estado(world) == (0, 0, 0)

    def test_el_camino_escalar_y_el_masivo_reciclan_igual(self) -> None:
        """`spawn` ya reciclaba y `spawn_batch` no: eran dos políticas.

        Que ahora coincidan es lo que hace que la memoria del mundo no dependa
        de por cuál de las dos puertas entró la escena.
        """
        escalar, masivo = World(), World()
        for _ in range(20):
            ids = [escalar.spawn(Pos(xyz=(0.0, 0.0, 0.0))) for _ in range(50)]
            for e in ids:
                escalar.despawn(e)
            _poblar(masivo, 50)
            masivo.clear()
        assert len(escalar._allocator) == len(masivo._allocator) == 50


@pytest.mark.slow
class TestC17Memoria:
    """La puerta secundaria. Marcada aparte porque mide el proceso, no el mundo."""

    def test_la_memoria_es_plana_en_regimen_permanente(self) -> None:
        """Se compara la SEGUNDA mitad de los ciclos contra la primera.

        Medir «ciclo 1 contra ciclo 100» mezcla dos cosas: lo que el mundo
        retiene de arranque —capacidad de tabla, free-list, generaciones: todo
        eso se paga una vez— y lo que acumula por ciclo, que es lo único que
        C17 controla. La primera versión de este test comparaba contra la base
        y publicó «creció un 19.360.000 %», que es lo que sale al dividir por
        una base de unos pocos bytes. Con la comparación por mitades, un
        crecimiento de arranque sale cero y una fuga real sale lineal.
        """
        import gc
        import tracemalloc

        world = World()
        for _ in range(10):  # calentamiento: la capacidad se paga aquí
            _poblar(world)
            world.clear()
        gc.collect()
        tracemalloc.start()
        for _ in range(45):
            _poblar(world)
            world.clear()
        gc.collect()
        mitad = tracemalloc.get_traced_memory()[0]
        for _ in range(45):
            _poblar(world)
            world.clear()
        gc.collect()
        final = tracemalloc.get_traced_memory()[0]
        tracemalloc.stop()
        un_ciclo = N * 3 * 4 * 2  # 120 KB de datos por ciclo
        crecimiento = final - mitad
        assert crecimiento < un_ciclo // 10, (
            f"{crecimiento} B en los segundos 45 ciclos: con 45 ciclos de "
            f"{un_ciclo} B cada uno, eso es una fuga"
        )


# ══════════════════════════════════════════════════════════════════════════
#  Prefabs y escenas
# ══════════════════════════════════════════════════════════════════════════


@component
class Mat:
    slot: u32


ARBOL = Prefab("arbol", (Pos(xyz=(1.0, 2.0, 3.0)), Mat(slot=2)))


class TestPrefab:
    def test_el_molde_se_difunde_a_todas_las_instancias(self) -> None:
        """Un campo vectorial del molde NO es una columna de tres filas.

        `spawn_batch` no puede distinguirlo —ve algo con `__len__` de 3 y lo
        compara con `(n, 3)`— y por eso el prefab difunde: conoce la forma del
        campo porque la conoce el componente.
        """
        world = World()
        ids = ARBOL.spawn(world, 4)
        assert len(ids) == 4
        for vistas in world.query(Pos, Mat):
            assert vistas[0].xyz.shape == (4, 3)
            assert np.all(vistas[0].xyz == np.array([1.0, 2.0, 3.0], dtype=np.float32))
            assert vistas[1].slot.tolist() == [2, 2, 2, 2]

    def test_un_override_por_instancia_manda_sobre_el_molde(self) -> None:
        world = World()
        xyz = np.arange(9, dtype=np.float32).reshape(3, 3)
        ARBOL.spawn(world, 3, xyz=xyz)
        for vistas in world.query(Pos, Mat):
            assert np.array_equal(vistas[0].xyz, xyz)
            assert vistas[1].slot.tolist() == [2, 2, 2]  # el molde sigue mandando aquí

    def test_la_columna_difundida_es_escribible_y_propia(self) -> None:
        """`broadcast_to` devuelve solo lectura con stride 0.

        Si esa vista llegara a la columna del ECS, escribir en una entidad
        escribiría en todas — o lanzaría, según por dónde. Se copia a propósito.
        """
        world = World()
        ARBOL.spawn(world, 3)
        for vistas in world.query(Pos, write=(Pos,)):
            vistas[0].xyz[0, 0] = 99.0
            assert vistas[0].xyz[:, 0].tolist() == [99.0, 1.0, 1.0]

    def test_un_campo_que_no_existe_falla_al_crear_y_dice_cuales_hay(self) -> None:
        world = World()
        with pytest.raises(EcsValidationError, match="no son campos"):
            ARBOL.spawn(world, 1, posicion=(0.0, 0.0, 0.0))

    def test_un_prefab_sin_componentes_se_rechaza_al_declararlo(self) -> None:
        """Al DECLARAR, que es la mitad del valor de que esto sea un tipo.

        Una entidad sin componentes no aparece en ningún query y no se puede
        distinguir de que el spawn no ocurriera.
        """
        with pytest.raises(EcsValidationError, match="sin componentes"):
            Prefab("vacio", ())

    def test_un_componente_repetido_se_rechaza(self) -> None:
        """El último ganaría y el primero desaparecería sin decir nada."""
        with pytest.raises(EcsValidationError, match="dos veces"):
            Prefab("doble", (Mat(slot=1), Mat(slot=2)))

    def test_un_campo_ambiguo_entre_dos_componentes_se_rechaza(self) -> None:
        """`xyz` está en Pos y en Vel: «el que salga primero» no es una regla."""
        p = Prefab("ambiguo", (Pos(xyz=(0.0, 0.0, 0.0)), Vel(xyz=(0.0, 0.0, 0.0))))
        with pytest.raises(EcsValidationError, match="está en"):
            p.spawn(World(), 1, xyz=(1.0, 1.0, 1.0))

    def test_la_firma_se_conoce_sin_crear_nada(self) -> None:
        assert ARBOL.component_names == tuple(
            sorted((meta_of(Pos).qualified_name, meta_of(Mat).qualified_name))
        )

    def test_with_sustituye_y_no_recuerda_de_donde_viene(self) -> None:
        otro = ARBOL.with_(Mat(slot=9))
        assert otro is not ARBOL
        assert ARBOL.carriers[1].slot == 2, "el original se mutó"
        world = World()
        otro.spawn(world, 2)
        for vistas in world.query(Mat):
            assert vistas[0].slot.tolist() == [9, 9]


class TestScene:
    def _escena(self) -> Scene:
        return Scene(
            "bosque",
            (SceneEntry(ARBOL, 3), SceneEntry(ARBOL.with_(Mat(slot=7)), 2)),
        )

    def test_cuenta_y_arquetipos_sin_ejecutarla(self) -> None:
        """Lo que hace que una escena sea dato y no una función.

        Una escena que fuera una función no se puede inspeccionar sin correrla,
        y correr es justo lo que no se quiere hacer para validar.
        """
        escena = self._escena()
        assert escena.entity_count == 5
        assert len(escena.signatures) == 1  # los dos prefabs comparten arquetipo

    def test_cargar_dos_veces_no_apila(self) -> None:
        """Es C17 visto desde la API que el juego usa de verdad."""
        world = World()
        self._escena().load(world)
        primero = _estado(world)
        for _ in range(10):
            self._escena().load(world)
        assert _estado(world) == primero
        assert sum(t.count for t in world._tables.values()) == 5

    def test_cargar_sin_vaciar_se_pide_explicitamente(self) -> None:
        world = World()
        self._escena().load(world)
        self._escena().load(world, clear=False)
        assert sum(t.count for t in world._tables.values()) == 10

    def test_dos_entradas_del_mismo_prefab_se_concatenan(self) -> None:
        """Pisarse perdería entidades vivas del diccionario de vuelta."""
        escena = Scene("dos", (SceneEntry(ARBOL, 2), SceneEntry(ARBOL, 3)))
        ids = escena.load(World())
        assert len(ids["arbol"]) == 5
        assert len(set(ids["arbol"].tolist())) == 5

    def test_una_entrada_que_no_crea_nada_se_rechaza(self) -> None:
        with pytest.raises(EcsValidationError, match="count=0"):
            SceneEntry(ARBOL, 0)

    def test_la_misma_escena_en_dos_mundos_da_el_mismo_checksum(self) -> None:
        """El oráculo fuerte: una escena es reproducible bit a bit.

        Usa el checksum de `engine.serial`, que se calcula desde el MUNDO. Si
        cargar la misma escena dos veces diera mundos distintos, todo lo que la
        Fase 10 construyó sobre guardado y carga dejaría de valer.
        """
        from engine.serial import checksum

        a, b = World(), World()
        self._escena().load(a)
        self._escena().load(b)
        assert checksum(a) == checksum(b)

    def test_el_orden_de_las_entradas_se_conserva(self) -> None:
        """Un juego que guarde referencias por posición depende de esto."""
        escena = Scene(
            "orden",
            (SceneEntry(ARBOL.with_(Mat(slot=1)), 1), SceneEntry(ARBOL.with_(Mat(slot=5)), 1)),
        )
        world = World()
        escena.load(world)
        slots = [s for v in world.query(Mat) for s in v[0].slot.tolist()]
        assert slots == [1, 5]


class TestH4:
    """**H4.** `clear()` no invalidaba las entidades **reservadas**.

    `CommandBuffer.spawn` reserva un `Entity` real al grabar y lo materializa en
    `apply()`. Entre las dos cosas, `_entity_table[i]` vale `None` —igual que un
    índice que nunca se pidió—, y `clear()` recorre buscando `t is not None`: la
    reserva no se veía, su generación no avanzaba y `matches()` seguía dando
    True. Contra el docstring literal de `clear`: «ninguna entidad viva».

    Dos consecuencias medidas. **Un fantasma**: escena A reserva el índice 3,
    `Escena B.load(world)`, `world.apply(cb)` **no lanza** y deja vivas
    `[1,2,3]`, con la 3 llevando `xyz=[9,9,9]` de la escena anterior dentro de
    la nueva. **Una fuga**: 10/50/200 ciclos perdían 20/100/400 ranuras con la
    free-list a cero. Con `discard()` la fuga no ocurría (50 ciclos → free-list
    2, 0 perdidas), o sea que el camino limpio ya lo hacía bien y el sucio no.

    Cobertura previa: `tests/test_escenas.py` llama a `clear()` trece veces y a
    `commands()` **cero**.
    """

    def test_una_reserva_no_sobrevive_al_cambio_de_escena(self) -> None:
        w = World()
        cb = w.commands()
        fantasma = cb.spawn(Pos(xyz=(9.0, 9.0, 9.0)))
        w.clear()
        assert not w.alive(fantasma)
        # Y aplicar el buffer caduco no puede materializarlo: el spawn se salta
        # como cualquier comando sobre una entidad muerta.
        w.apply(cb)
        assert not w.alive(fantasma), "el fantasma entró en la escena nueva"

    def test_el_indice_reservado_vuelve_a_la_free_list(self) -> None:
        """La fuga, en su forma más pequeña: sin esto la ranura se pierde."""
        w = World()
        antes = len(w._allocator)
        for _ in range(20):
            cb = w.commands()
            cb.spawn(Pos(xyz=(0.0, 0.0, 0.0)))
            w.clear()
        # Veinte ciclos con una reserva cada uno: si no vuelven, el allocator
        # crece veinte índices. Con el arreglo crece uno y lo recicla.
        assert len(w._allocator) - antes <= 2, (
            f"{len(w._allocator) - antes} ranuras nuevas en 20 ciclos: se fugan"
        )

    def test_lo_que_si_se_aplico_no_se_libera_dos_veces(self) -> None:
        """El control. Un `clear()` que liberase también las ya materializadas
        metería el mismo índice dos veces en la free-list, y eso es el ABA que
        las generaciones existen para impedir."""
        w = World()
        cb = w.commands()
        e = cb.spawn(Pos(xyz=(1.0, 2.0, 3.0)))
        w.apply(cb)
        assert w.alive(e)
        w.clear()
        assert not w.alive(e)
        libres = list(w._allocator._free)
        assert len(libres) == len(set(libres)), f"índice duplicado en la free-list: {libres}"

    def test_descartar_sigue_funcionando_despues_del_clear(self) -> None:
        """`discard()` ya liberaba bien; no puede empezar a liberar dos veces."""
        w = World()
        cb = w.commands()
        cb.spawn(Pos(xyz=(0.0, 0.0, 0.0)))
        w.clear()
        assert cb.discard() == 0, "el clear ya la liberó; discard no debe repetir"
        libres = list(w._allocator._free)
        assert len(libres) == len(set(libres))
