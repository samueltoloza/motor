"""Almacenamiento columnar por arquetipo (L2).

Una ``Table`` por firma de arquetipo: columnas numpy contiguas por
(componente, campo), sin chunks (ADR-0004: la moneda es operaciones
interpretadas, no cache misses). Crecimiento ×2, borrado por swap-remove.

Contrato público de columnas (Fase 4, extracción de render): todo slice
entregado es C-contiguo del dtype declarado — verificado por test.
"""

import numpy as np

from engine.ecs.components import ComponentId, ComponentMeta

_INITIAL_CAPACITY = 64


class Table:
    __slots__ = ("capacity", "columns", "count", "entities", "metas", "signature", "versions")

    def __init__(
        self, signature: frozenset[ComponentId], metas: dict[ComponentId, ComponentMeta]
    ) -> None:
        self.signature = signature
        self.metas = metas  # solo componentes con campos (los tags no almacenan)
        self.capacity = _INITIAL_CAPACITY
        self.count = 0
        self.entities = np.zeros(_INITIAL_CAPACITY, dtype=np.int64)
        self.columns: dict[ComponentId, dict[str, np.ndarray]] = {
            cid: {
                f.name: np.zeros((_INITIAL_CAPACITY, *f.shape), dtype=f.dtype.np_dtype)
                for f in meta.fields
            }
            for cid, meta in metas.items()
        }
        self.versions: dict[ComponentId, int] = dict.fromkeys(metas, 0)

    def _grow_to(self, needed: int) -> None:
        new_capacity = self.capacity
        while new_capacity < needed:
            new_capacity *= 2
        entities = np.zeros(new_capacity, dtype=np.int64)
        entities[: self.count] = self.entities[: self.count]
        self.entities = entities
        for fields in self.columns.values():
            for name, col in fields.items():
                new_col = np.zeros((new_capacity, *col.shape[1:]), dtype=col.dtype)
                new_col[: self.count] = col[: self.count]
                fields[name] = new_col
        self.capacity = new_capacity

    def clear(self) -> None:
        """Deja la tabla sin filas **conservando su capacidad**.

        No borra las columnas: `count = 0` ya las hace invisibles —todo el
        motor lee `[: count]`— y reasignarlas tiraría memoria que la escena
        siguiente casi seguro vuelve a pedir. Lo que sí sube es la versión de
        cada componente: un consumidor que detecte cambios por versión tiene
        que ver que aquí pasó algo, o seguirá creyendo que su vista sirve.
        """
        self.count = 0
        for cid in self.versions:
            self.versions[cid] += 1

    def push(self, entity: int, values: dict[ComponentId, dict[str, object]]) -> int:
        """Añade una fila (ruta fría). Devuelve el índice de fila.

        Una fila nueva cuenta como escritura de TODOS sus componentes: sin
        este bump, un query con ``changed=`` jamás vería entidades recién
        spawneadas (violaría el «jamás pierde un cambio» del diseño).
        """
        if self.count == self.capacity:
            self._grow_to(self.count + 1)
        row = self.count
        self.entities[row] = entity
        for cid, fields in self.columns.items():
            component_values = values.get(cid, {})
            for name, col in fields.items():
                if name in component_values:
                    col[row] = component_values[name]
        self.count = row + 1
        for cid in self.versions:
            self.versions[cid] += 1
        return row

    def push_batch(
        self, entities: np.ndarray, values: dict[ComponentId, dict[str, object]]
    ) -> range:
        """Añade n filas con asignaciones vectorizadas (carga masiva)."""
        n = len(entities)
        if self.count + n > self.capacity:
            self._grow_to(self.count + n)
        start = self.count
        end = start + n
        self.entities[start:end] = entities
        for cid, fields in self.columns.items():
            component_values = values.get(cid, {})
            for name, col in fields.items():
                if name in component_values:
                    col[start:end] = component_values[name]  # escalar (broadcast) o array (n,)
        self.count = end
        for cid in self.versions:
            self.versions[cid] += 1
        return range(start, end)

    def swap_remove(self, row: int) -> int | None:
        """Borra la fila; devuelve la Entity que se movió a ``row`` (para
        actualizar el índice denso) o ``None`` si no hubo movimiento.

        Caso degenerado especificado por el panel: si la fila borrada es la
        última, solo se decrementa ``count`` — sin swap ni toque del índice
        (la implementación ingenua re-escribiría el índice de una entidad
        recién muerta con datos frescos).
        """
        last = self.count - 1
        if row == last:
            self.count = last
            return None
        moved_entity = int(self.entities[last])
        self.entities[row] = moved_entity
        for fields in self.columns.values():
            for col in fields.values():
                col[row] = col[last]
        self.count = last
        return moved_entity

    def copy_row_to(self, row: int, target: Table, target_row: int) -> None:
        """Copia los componentes compartidos de una fila a otra tabla
        (mudanza de arquetipo), campo a campo."""
        for cid, fields in self.columns.items():
            target_fields = target.columns.get(cid)
            if target_fields is None:
                continue
            for name, col in fields.items():
                target_fields[name][target_row] = col[row]

    def bump_version(self, cid: ComponentId) -> int:
        version = self.versions[cid] + 1
        self.versions[cid] = version
        return version
