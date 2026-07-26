"""El mundo ECS (L2): arquetipos, queries, command buffers.

Semántica normativa en docs/design/ecs-v1.md (v1.1, aprobada por panel).
Las decisiones no obvias llevan referencia a su regla.
"""

import numpy as np

from engine.core.log import get_logger
from engine.ecs.components import ComponentId, ComponentMeta, meta_of
from engine.ecs.entity import Entity, EntityAllocator, unpack
from engine.ecs.errors import EcsStructuralError, EcsValidationError, EntityNotAlive
from engine.ecs.storage import Table

_log = get_logger("ecs")


def _values_from_carriers(carriers: tuple[object, ...]) -> tuple[frozenset[ComponentId], dict]:
    """Extrae (firma, valores por componente) de portadores @component/@tag."""
    ids: set[ComponentId] = set()
    values: dict[ComponentId, dict[str, object]] = {}
    for carrier in carriers:
        meta = meta_of(type(carrier))
        if meta.id in ids:
            raise EcsValidationError(f"componente duplicado en spawn/add: {meta.qualified_name}")
        ids.add(meta.id)
        if not meta.is_tag:
            values[meta.id] = {f.name: getattr(carrier, f.name) for f in meta.fields}
    return frozenset(ids), values


class ComponentProxy:
    """Acceso escalar frío a un componente de UNA entidad.

    Guarda la Entity (no la fila): re-resuelve tabla/fila en cada acceso y
    verifica la generación — tras un ``apply()`` con despawns, un proxy que
    capturase la fila escribiría silenciosamente en la entidad equivocada
    (regla del panel). Lee con ``.item()``: devuelve tipos Python nativos.
    """

    __slots__ = ("_cid", "_entity", "_fields", "_world")

    def __init__(self, world: World, entity: Entity, meta: ComponentMeta) -> None:
        object.__setattr__(self, "_world", world)
        object.__setattr__(self, "_entity", entity)
        object.__setattr__(self, "_cid", meta.id)
        object.__setattr__(self, "_fields", {f.name: f for f in meta.fields})

    def _resolve(self) -> tuple[Table, int]:
        world: World = self._world
        entity: Entity = self._entity
        index, _ = unpack(entity)
        if not world.alive(entity):
            raise EntityNotAlive(f"entidad {entity} no está viva")
        table = world._entity_table[index]
        if self._cid not in table.columns:
            raise EcsValidationError("la entidad ya no tiene este componente")
        return table, world._entity_row[index]

    def __getattr__(self, name: str):
        if name not in self._fields:
            raise AttributeError(name)
        table, row = self._resolve()
        col = table.columns[self._cid][name]
        if col.ndim == 1:
            return col.item(row)
        return tuple(col[row].tolist())

    def __setattr__(self, name: str, value: object) -> None:
        if name not in self._fields:
            raise AttributeError(name)
        table, row = self._resolve()
        table.columns[self._cid][name][row] = value
        table.bump_version(self._cid)


class Query:
    """Handle de vida larga (regla del panel: crear UNA vez por sistema).

    El matching de tablas se refresca por época de arquetipos; el estado de
    ``changed=`` (versiones vistas) pertenece a ESTE handle — dos sistemas
    con la misma firma jamás comparten estado.
    """

    __slots__ = (
        "_changed",
        "_entities_flag",
        "_epoch",
        "_ids",
        "_seen",
        "_tables",
        "_view_order",
        "_with_tags",
        "_without_tags",
        "_world",
        "_write",
    )

    def __init__(
        self,
        world: World,
        comps: tuple[type, ...],
        write: tuple[type, ...],
        changed: tuple[type, ...],
        entities: bool,
        with_tags: tuple[type, ...] = (),
        without_tags: tuple[type, ...] = (),
    ) -> None:
        metas = [meta_of(c) for c in comps]
        ids = tuple(m.id for m in metas)
        if len(set(ids)) != len(ids):
            raise EcsValidationError("componente duplicado en query")
        write_ids = frozenset(meta_of(c).id for c in write)
        changed_ids = frozenset(meta_of(c).id for c in changed)
        if not write_ids <= set(ids):
            raise EcsValidationError("write ⊄ comps en query")
        if not changed_ids <= set(ids):
            raise EcsValidationError("changed ⊄ comps en query")
        for m in metas:
            if m.is_tag:
                raise EcsValidationError(
                    f"{m.qualified_name} es un tag: filtra con with_tags=, no entrega columnas"
                )
        with_ids = frozenset(meta_of(t).id for t in with_tags)
        without_ids = frozenset(meta_of(t).id for t in without_tags)
        for t in (*with_tags, *without_tags):
            if not meta_of(t).is_tag:
                raise EcsValidationError(
                    f"{meta_of(t).qualified_name} no es un tag: with_tags/without_tags "
                    f"solo aceptan @tag"
                )
        if with_ids & without_ids:
            raise EcsValidationError("un mismo tag en with_tags y without_tags")
        self._world = world
        self._ids = ids
        self._write = write_ids
        self._changed = changed_ids
        self._with_tags = with_ids
        self._without_tags = without_ids
        self._entities_flag = entities
        self._tables: list[Table] = []
        self._epoch = -1
        self._seen: dict[tuple[int, ComponentId], int] = {}
        self._view_order = tuple(metas)

    def _refresh(self) -> None:
        world = self._world
        # Matching compartido entre handles con la misma firma (QueryDef del
        # diseño): el barrido O(arquetipos) se paga una vez por época.
        key = (self._ids, self._with_tags, self._without_tags)
        cached = world._match_cache.get(key)
        if cached is None or cached[0] != world._archetype_epoch:
            required = set(self._ids) | self._with_tags
            excluded = self._without_tags
            tables = [
                t for sig, t in world._tables.items() if required <= sig and not (excluded & sig)
            ]
            cached = (world._archetype_epoch, tables)
            world._match_cache[key] = cached
        self._tables = cached[1]
        self._epoch = world._archetype_epoch

    def __iter__(self):
        world = self._world
        if self._epoch != world._archetype_epoch:
            self._refresh()
        debug = world.debug
        pending_seen: dict[tuple[int, ComponentId], int] = {}
        world._iter_depth += 1
        try:
            for table in self._tables:
                n = table.count
                if n == 0:
                    continue  # regla del panel: ni vistas ni versiones sobre tablas vacías
                if self._changed:
                    versions = table.versions
                    if not any(
                        versions[cid] > self._seen.get((id(table), cid), -1)
                        for cid in self._changed
                    ):
                        continue
                # write= incrementa la versión al ENTREGAR la tabla…
                for cid in self._write:
                    table.bump_version(cid)
                # …y el propio query registra la versión POSTERIOR a su
                # incremento: un query no observa sus propios writes.
                for cid in self._changed:
                    pending_seen[(id(table), cid)] = table.versions[cid]

                views: list[object] = []
                if self._entities_flag:
                    views.append(table.entities[:n])
                for meta in self._view_order:
                    view = world._column_view(meta, table, n)
                    if debug and meta.id not in self._write:
                        for f in meta.fields:
                            getattr(view, f.name).flags.writeable = False
                    views.append(view)
                yield tuple(views)
            # Commit SOLO al agotamiento normal: break/excepción no comitea y
            # la pasada siguiente re-entrega (falso positivo seguro).
            self._seen.update(pending_seen)
        finally:
            world._iter_depth -= 1


class CommandBuffer:
    """Cambios estructurales diferidos. Orden de aplicación = orden de grabación."""

    __slots__ = ("_ops", "_world")

    def __init__(self, world: World) -> None:
        self._world = world
        self._ops: list[tuple] = []

    def spawn(self, *carriers: object) -> Entity:
        """Reserva un Entity REAL al grabar (regla del panel): utilizable en
        comandos posteriores del mismo buffer; ``alive()`` es False hasta
        ``apply()``."""
        entity = self._world._reserve_entity()
        self._ops.append(("spawn", entity, carriers))
        return entity

    def despawn(self, entity: Entity) -> None:
        self._ops.append(("despawn", entity))

    def add(self, entity: Entity, carrier: object) -> None:
        self._ops.append(("add", entity, carrier))

    def remove(self, entity: Entity, component: type) -> None:
        self._ops.append(("remove", entity, component))

    def __len__(self) -> int:
        return len(self._ops)


class World:
    """Mundo ECS: arquetipos con columnas numpy, queries cacheadas, commands."""

    __slots__ = (
        "_allocator",
        "_archetype_epoch",
        "_changed_query_keys",
        "_entity_row",
        "_entity_table",
        "_iter_depth",
        "_match_cache",
        "_stats_skipped_commands",
        "_tables",
        "_view_classes",
        "debug",
    )

    def __init__(self, *, debug: bool = False) -> None:
        self.debug = debug
        self._allocator = EntityAllocator()
        self._entity_table: list[Table | None] = []
        self._entity_row: list[int] = []
        self._tables: dict[frozenset[ComponentId], Table] = {}
        self._archetype_epoch = 0
        self._iter_depth = 0
        self._view_classes: dict[ComponentId, type] = {}
        self._match_cache: dict[tuple, tuple[int, list[Table]]] = {}
        self._changed_query_keys: set[tuple] = set()
        self._stats_skipped_commands = 0

    # -- infraestructura interna ------------------------------------------

    def _table_for(self, signature: frozenset[ComponentId]) -> Table:
        table = self._tables.get(signature)
        if table is None:
            from engine.ecs.components import meta_by_id

            metas = {cid: meta_by_id(cid) for cid in signature if not meta_by_id(cid).is_tag}
            table = Table(signature, metas)
            self._tables[signature] = table
            self._archetype_epoch += 1
        return table

    def _ensure_index(self, index: int) -> None:
        while len(self._entity_table) <= index:
            self._entity_table.append(None)
            self._entity_row.append(0)

    def _reserve_entity(self) -> Entity:
        entity = self._allocator.alloc()
        index, _ = unpack(entity)
        self._ensure_index(index)
        self._entity_table[index] = None
        return entity

    def _column_view(self, meta: ComponentMeta, table: Table, n: int):
        cls = self._view_classes.get(meta.id)
        if cls is None:
            cls = type(
                f"{meta.cls.__name__}Columns",
                (),
                {"__slots__": tuple(f.name for f in meta.fields)},
            )
            self._view_classes[meta.id] = cls
        view = cls.__new__(cls)
        fields = table.columns[meta.id]
        for name, col in fields.items():
            setattr(view, name, col[:n])
        return view

    def _guard_structural(self) -> None:
        if self._iter_depth:
            raise EcsStructuralError(
                "cambio estructural durante una iteración: usa world.commands()"
            )

    # -- entidades ---------------------------------------------------------

    def spawn(self, *carriers: object) -> Entity:
        self._guard_structural()
        signature, values = _values_from_carriers(carriers)
        entity = self._reserve_entity()
        try:
            self._place(entity, signature, values)
        except Exception as exc:
            # Un valor no convertible al dtype (str en un f32) reventaría con
            # el índice ya reservado: se devuelve a la free-list y el error
            # sale como error del motor, no de numpy (Nivel B).
            index, _ = unpack(entity)
            self._entity_table[index] = None
            self._allocator.free(index)
            raise EcsValidationError(f"spawn: valores inválidos para el schema ({exc})") from exc
        return entity

    def _place(self, entity: Entity, signature: frozenset[ComponentId], values: dict) -> None:
        table = self._table_for(signature)
        row = table.push(entity, values)
        index, _ = unpack(entity)
        self._entity_table[index] = table
        self._entity_row[index] = row

    def spawn_batch(self, n: int, *carriers: object) -> np.ndarray:
        """Carga masiva vectorizada. Devuelve los Entity (n,) en el orden de
        los datos de entrada (el orden de FILAS futuro no está garantizado)."""
        self._guard_structural()
        if n <= 0:
            raise EcsValidationError(f"spawn_batch: n inválido {n}")
        signature, values = _values_from_carriers(carriers)
        # Validar ANTES de tocar el allocator: un array de longitud errónea
        # dejaba escapar un ValueError de numpy tras reservar n índices,
        # rompiendo el invariante del índice denso (hallazgo de la revisión).
        from engine.ecs.components import meta_by_id

        for cid, fields in values.items():
            meta = meta_by_id(cid)
            shapes = {f.name: f.shape for f in meta.fields}
            for name, value in fields.items():
                length = getattr(value, "__len__", None)
                if length is None:
                    continue  # escalar: broadcast
                expected = (n, *shapes[name])
                actual = tuple(getattr(value, "shape", (len(value),)))
                if actual != expected:
                    raise EcsValidationError(
                        f"spawn_batch: {meta.qualified_name}.{name} tiene forma "
                        f"{actual}, se esperaba {expected} (o un escalar)"
                    )
        block = self._allocator.alloc_fresh_block(n)
        # Generación 0 en bloque fresco: pack(i, 0) == i, vectorizable.
        entities = np.arange(block.start, block.stop, dtype=np.int64)
        table = self._table_for(signature)
        self._ensure_index(block.stop - 1)  # antes del push: invariante del índice denso
        rows = table.push_batch(entities, values)
        for index, row in zip(block, rows, strict=True):
            self._entity_table[index] = table
            self._entity_row[index] = row
        return entities

    def alive(self, entity: Entity) -> bool:
        if not self._allocator.matches(entity):
            return False
        index = entity & 0xFFFFFFFF
        return self._entity_table[index] is not None

    def _check_alive(self, entity: Entity) -> int:
        if not self.alive(entity):
            raise EntityNotAlive(f"entidad {entity} no está viva")
        return entity & 0xFFFFFFFF

    def despawn(self, entity: Entity) -> None:
        self._guard_structural()
        index = self._check_alive(entity)
        self._remove_from_table(index)
        self._entity_table[index] = None
        self._allocator.free(index)

    def _remove_from_table(self, index: int) -> None:
        table = self._entity_table[index]
        row = self._entity_row[index]
        moved = table.swap_remove(row)
        if moved is not None:
            moved_index, _ = unpack(moved)
            self._entity_row[moved_index] = row

    def add(self, entity: Entity, carrier: object) -> None:
        self._guard_structural()
        index = self._check_alive(entity)
        meta = meta_of(type(carrier))
        old_table = self._entity_table[index]
        if meta.id in old_table.signature:
            raise EcsValidationError(
                f"add de componente ya presente: {meta.qualified_name} "
                f"(escribe campos vía get() o columnas)"
            )
        new_signature = old_table.signature | {meta.id}
        values = (
            {}
            if meta.is_tag
            else {meta.id: {f.name: getattr(carrier, f.name) for f in meta.fields}}
        )
        self._move_entity(index, entity, new_signature, values)

    def remove(self, entity: Entity, component: type) -> None:
        self._guard_structural()
        index = self._check_alive(entity)
        meta = meta_of(component)
        old_table = self._entity_table[index]
        if meta.id not in old_table.signature:
            raise EcsValidationError(f"remove de componente ausente: {meta.qualified_name}")
        new_signature = old_table.signature - {meta.id}
        # Firma vacía legal: entidad-marcador viva (tabla normativa de bordes).
        self._move_entity(index, entity, new_signature, {})

    def _move_entity(
        self, index: int, entity: Entity, new_signature: frozenset[ComponentId], new_values: dict
    ) -> None:
        old_table = self._entity_table[index]
        old_row = self._entity_row[index]
        target = self._table_for(new_signature)
        new_row = target.push(entity, new_values)
        old_table.copy_row_to(old_row, target, new_row)
        self._remove_from_table(index)
        self._entity_table[index] = target
        self._entity_row[index] = new_row

    def get(self, entity: Entity, component: type) -> ComponentProxy:
        self._check_alive(entity)
        meta = meta_of(component)
        if meta.is_tag:
            raise EcsValidationError(f"{meta.qualified_name} es un tag: no tiene campos")
        return ComponentProxy(self, entity, meta)

    def has(self, entity: Entity, component: type) -> bool:
        index = self._check_alive(entity)
        return meta_of(component).id in self._entity_table[index].signature

    # -- queries -----------------------------------------------------------

    def query(
        self,
        *comps: type,
        write: tuple[type, ...] = (),
        changed: tuple[type, ...] = (),
        entities: bool = False,
        with_tags: tuple[type, ...] = (),
        without_tags: tuple[type, ...] = (),
    ) -> Query:
        q = Query(self, comps, write, changed, entities, with_tags, without_tags)
        if changed and self.debug:
            key = (q._ids, q._write, q._changed, entities)
            if key in self._changed_query_keys:
                _log.warning(
                    "query con changed= recreado con la misma firma %s: el estado de "
                    "versiones empieza virgen — crea el handle UNA vez y retenlo",
                    key,
                )
            self._changed_query_keys.add(key)
        return q

    def iter(self, *comps: type, write: tuple[type, ...] = ()):
        """Ruta escalar MATERIALIZADA (contrato del panel): listas Python por
        tabla (snapshot), writeback vectorizado de ``write=`` al avanzar.
        Jamás indexa numpy por elemento — no cabría en el presupuesto."""
        metas = [meta_of(c) for c in comps]
        ids = tuple(m.id for m in metas)
        if len(set(ids)) != len(ids):
            raise EcsValidationError("componente duplicado en iter")
        write_ids = frozenset(meta_of(c).id for c in write)
        if not write_ids <= set(ids):
            raise EcsValidationError("write ⊄ comps en iter")
        for m in metas:
            if m.is_tag:
                raise EcsValidationError(f"{m.qualified_name} es un tag: no entrega columnas")
        required = set(ids)
        tables = [t for sig, t in self._tables.items() if required <= sig]
        cls = _materialized_class(tuple(metas))
        self._iter_depth += 1
        try:
            for table in tables:
                n = table.count
                if n == 0:
                    continue
                mt = cls.__new__(cls)
                mt._n = n
                mt._entities_src = table.entities
                mt._entities_cache = None
                for meta in metas:
                    fields = table.columns[meta.id]
                    for f in meta.fields:
                        setattr(mt, f"{_flat(meta)}_{f.name}", fields[f.name][:n].tolist())
                yield mt
                for meta in metas:
                    if meta.id not in write_ids:
                        continue
                    fields = table.columns[meta.id]
                    for f in meta.fields:
                        fields[f.name][:n] = getattr(mt, f"{_flat(meta)}_{f.name}")
                    table.bump_version(meta.id)
        finally:
            self._iter_depth -= 1

    # -- commands ----------------------------------------------------------

    def commands(self) -> CommandBuffer:
        return CommandBuffer(self)

    def apply(self, cmd: CommandBuffer) -> None:
        """Aplica en orden de grabación estricto. Despawn de muerta = no-op
        contado; add/remove sobre muerta = skip en release, error en debug.

        Sin rollback, pero el buffer se CONSUME conforme se aplica (hallazgo
        crítico de la revisión): si un comando falla, los ya aplicados salen
        del buffer — un reintento de ``apply()`` continúa por el pendiente y
        jamás re-ejecuta un spawn ya materializado (duplicaría la fila).
        """
        self._guard_structural()
        if cmd._world is not self:
            raise EcsValidationError("command buffer de otro mundo")
        applied = 0
        try:
            for op in cmd._ops:
                self._apply_one(op)
                applied += 1
        finally:
            del cmd._ops[:applied]

    def _apply_one(self, op: tuple) -> None:
        match op:
            case ("spawn", entity, carriers):
                signature, values = _values_from_carriers(carriers)
                self._place(entity, signature, values)
            case ("despawn", entity):
                if self.alive(entity):
                    self.despawn(entity)
                else:
                    self._stats_skipped_commands += 1
                    if self.debug:
                        _log.warning("despawn de entidad ya muerta: %d", entity)
            case ("add", entity, carrier):
                if self.alive(entity):
                    self.add(entity, carrier)
                elif self.debug:
                    raise EntityNotAlive(f"add sobre entidad muerta: {entity}")
                else:
                    self._stats_skipped_commands += 1
            case ("remove", entity, component):
                if self.alive(entity):
                    self.remove(entity, component)
                elif self.debug:
                    raise EntityNotAlive(f"remove sobre entidad muerta: {entity}")
                else:
                    self._stats_skipped_commands += 1

    # -- introspección -----------------------------------------------------

    def stats(self) -> dict[str, float | int]:
        alive = sum(t.count for t in self._tables.values())
        non_empty = [t for t in self._tables.values() if t.count]
        return {
            "entities": alive,
            "archetypes": len(self._tables),
            "empty_tables": len(self._tables) - len(non_empty),
            "entities_per_archetype": alive / len(non_empty) if non_empty else 0.0,
            "skipped_commands": self._stats_skipped_commands,
            "retired_indices": self._allocator.retired,
        }


def _flat(meta: ComponentMeta) -> str:
    return meta.cls.__name__.lower()


_materialized_classes: dict[tuple[ComponentId, ...], type] = {}


def _materialized_class(metas: tuple[ComponentMeta, ...]) -> type:
    key = tuple(m.id for m in metas)
    cls = _materialized_classes.get(key)
    if cls is None:
        slots = ["_n", "_entities_src", "_entities_cache"]
        seen: dict[str, str] = {}
        for meta in metas:
            prefix = _flat(meta)
            for f in meta.fields:
                slot = f"{prefix}_{f.name}"
                # Dos componentes homónimos de módulos distintos (legal: la
                # identidad es el nombre CUALIFICADO) colisionarían en el
                # mismo slot y Python lo aceptaría en silencio, pisando los
                # datos de uno con los del otro (hallazgo de la revisión).
                if slot in seen:
                    raise EcsValidationError(
                        f"colisión de nombres en iter(): {meta.qualified_name} y "
                        f"{seen[slot]} producen el mismo atributo {slot!r}. "
                        f"Renombra una de las clases para desambiguar."
                    )
                seen[slot] = meta.qualified_name
                slots.append(slot)

        def rows(self) -> range:
            return range(self._n)

        def entities(self):
            """Materialización perezosa: solo se paga si el sistema la usa
            (medido: ~106 µs/frame con 5.000 entidades)."""
            cache = self._entities_cache
            if cache is None:
                cache = self._entities_cache = self._entities_src[: self._n].tolist()
            return cache

        cls = type(
            "MaterializedTable",
            (),
            {"__slots__": tuple(slots), "rows": rows, "entities": property(entities)},
        )
        _materialized_classes[key] = cls
    return cls
