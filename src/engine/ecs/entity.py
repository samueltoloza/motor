"""Entidades y su allocator (L2).

Entity = int de Python: ``índice (32 bits) | generación (31 bits, saturante)``.
Siempre no-negativo (63 bits): el empaquetado sobrevive el viaje por columnas
``entity_ref`` (int64) sin cambiar de signo.

Generaciones y free-list en listas Python: medido en el panel de Fase 3,
``alive()`` con listas cuesta 217 ns frente a 353 ns con arrays numpy — el
indexado escalar de numpy pierde justo donde no hay vectorización posible.
"""

type Entity = int

_INDEX_BITS = 32
_INDEX_MASK = (1 << _INDEX_BITS) - 1
_GEN_MAX = (1 << 31) - 1  # saturante: al llegar aquí el índice se retira


def pack(index: int, generation: int) -> Entity:
    return index | (generation << _INDEX_BITS)


def unpack(entity: Entity) -> tuple[int, int]:
    return entity & _INDEX_MASK, entity >> _INDEX_BITS


class EntityAllocator:
    """Free-list con generaciones saturantes (jamás ABA: el slot que agota su
    generación se retira en lugar de reciclarse)."""

    __slots__ = ("_free", "_generations", "retired")

    def __init__(self) -> None:
        self._generations: list[int] = []
        self._free: list[int] = []
        self.retired = 0

    def __len__(self) -> int:
        return len(self._generations)

    def alloc(self) -> Entity:
        if self._free:
            index = self._free.pop()
            return pack(index, self._generations[index])
        index = len(self._generations)
        self._generations.append(0)
        return pack(index, 0)

    def alloc_fresh_block(self, n: int) -> range:
        """Índices frescos consecutivos para carga masiva (``spawn_batch``);
        la free-list se ignora a propósito: el camino masivo es vectorizable
        solo con índices contiguos."""
        start = len(self._generations)
        self._generations.extend([0] * n)
        return range(start, start + n)

    def free(self, index: int) -> None:
        gen = self._generations[index] + 1
        if gen >= _GEN_MAX:
            self._generations[index] = _GEN_MAX
            self.retired += 1
            return
        self._generations[index] = gen
        self._free.append(index)

    @property
    def generations(self) -> list[int]:
        """Las generaciones, en orden de índice. **No se reconstruyen solas.**

        El panel contó 28.001 en el mundo del slice tras una partida: son
        historia, no estado derivable, y un mundo cargado sin ellas reutilizaría
        identificadores que el juego ya repartió.
        """
        return self._generations

    @property
    def free_list(self) -> list[int]:
        """Los índices libres, **en orden**. Es una pila: reordenarla cambia
        cuál se recicla primero, y con él la identidad de la siguiente
        entidad."""
        return self._free

    def restore(self, generations, free_list, retired: int) -> None:
        """Repuebla el asignador desde una foto. Solo para la carga."""
        self._generations = [int(g) for g in generations]
        self._free = [int(i) for i in free_list]
        self.retired = int(retired)

    def generation_of(self, index: int) -> int:
        return self._generations[index]

    def matches(self, entity: Entity) -> bool:
        index = entity & _INDEX_MASK
        if index >= len(self._generations):
            return False
        return self._generations[index] == (entity >> _INDEX_BITS)
