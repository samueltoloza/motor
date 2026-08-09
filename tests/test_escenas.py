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

from engine.ecs import World, component, f32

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
