# Diseño: ECS v1

**Estado:** Aprobado con correcciones del panel (v1.1) · **Fecha:** 2026-07-26 · **Base:** ADR-0004, números de Fase 1 y del panel

> **v1.1** — Revisado tras panel de 3 jueces (coste empírico con microbenchmarks ejecutados en la máquina de referencia, semántica ECS, evolución). Cambios de calado: `world.iter` **redefinido a materialización** (los proxies vivos medían 1.081 ns/ent = 5,4 ms para 5.000 entidades — 3× el presupuesto; la materialización `tolist()` + writeback vectorizado mide 191–217 ns/ent); **ComponentId anclado a nombre cualificado**, no a la clase (requisito de hot-reload ADR-0006); tags en la firma del arquetipo (enmienda a ADR-0004); `cmd.spawn` con reserva atómica de Entity; semántica normativa de `apply()`; separación QueryDef/QueryState; regla «un query no observa sus propios writes»; commit de versiones solo al agotamiento del generador; caso degenerado de swap-remove; `@system` mínimo para el scheduler de Fase 4; contrato de contigüidad de columnas; generaciones en lista Python y limitadas a 31 bits.

## Objetivo y no-objetivos

ECS de arquetipos con almacenamiento columnar numpy real, API dual (vectorizada/materializada), command buffers y change detection gruesa. Criterio de la fase: **10⁵ entidades en sistemas vectorizados + 5·10³ en lógica escalar**, sostenido 1.000 frames.

> **Forma del criterio (enmendada al cierre de la fase, [Constitución §4](../00-CONSTITUCION.md)):** el borrador exigía «≤3,0 ms p99», criterio que resultó no falsable en esta máquina (el p99 lo domina el suelo de ruido de la plataforma). Vigente: **p50 ≤ 1,5 ms con la máquina fría**, más la medición pareada del sobrecoste de la abstracción ([s5_ecs_overhead.py](../../benchmarks/s5_ecs_overhead.py)).

No-objetivos de v1: scheduler paralelo (Fase 4 — pero `@system` y `write=` ya dejan los sets declarados), relaciones/jerarquías, eventos reactivos, serialización (pero ver «puertas abiertas»), componentes con datos variables, recolección de tablas vacías (v1 solo las salta).

## Principios

1. **La moneda es operaciones interpretadas por frame.** Sin chunks; una tabla contigua por arquetipo.
2. **El hot path es por-tabla.** La ruta escalar NO indexa numpy por elemento — ninguna variante que lo haga cabe en el presupuesto (medido: `col[row]` 131 ns + aritmética np.float32 +56 ns/op).
3. **Estado en columnas, no en instancias**; identidad de componente por **nombre, no por clase** → los datos sobreviven el hot-reload.
4. **Cambios estructurales solo en puntos seguros** (command buffers durante iteración).

## API pública (resumen)

```python
from engine.ecs import World, component, tag, system, f32, f64, i32, i64, u32, u8, boolean, entity_ref

@component
class Position:
    x: f32
    y: f32
    z: f32

@component
class Target:
    who: entity_ref        # alias de i64 marcado en el schema (remapeo en Fase 5)

@tag
class Frozen: ...

world = World(debug=False)
e = world.spawn(Position(x=1.0, y=2.0, z=0.0))
ents = world.spawn_batch(100_000, Position(x=xs, y=ys, z=zs))   # → np.ndarray (n,) de Entity
world.despawn(e); world.add(e, Frozen()); world.remove(e, Position)  # SOLO fuera de iteración
world.alive(e); world.get(e, Position)      # proxy frío: re-resuelve por Entity en cada acceso

# --- ruta vectorizada (hot path) ---
q = world.query(Position, Velocity, write=(Position,))   # handle DE VIDA LARGA: crear 1 vez
for pos, vel in q:                    # una iteración por TABLA (count>0)
    pos.x += vel.x * dt               # ndarrays (n,) float32, C-contiguos, sin copia

q_vivos = world.query(Position, without_tags=(Frozen,))  # filtrado por tags (firma del arquetipo)
q_helados = world.query(Position, with_tags=(Frozen,))

# --- ruta escalar (materializada; gameplay frío) ---
for t in world.iter(Position, Health, write=(Position,)):
    px, hv = t.position_x, t.health_value   # LISTAS Python (snapshot tolist de la tabla)
    for i in t.rows():                       # range(n); t.entities[i] → Entity
        if hv[i] < 0.0:
            px[i] = 0.0                      # indexado de lista: ~32 ns, no numpy
# al avanzar a la siguiente tabla: writeback vectorizado de los campos en write=
# (una fila-objeto por entidad costaría ~450+ ns/ent en properties: no existe en la API)

# --- sistemas (registro mínimo; el scheduler de Fase 4 lee los sets sin ejecutar) ---
@system(queries=[dict(comps=(Position, Velocity), write=(Position,))])
def integrate(world, q_pos_vel, dt): ...

# --- command buffer ---
cmd = world.commands()
nuevo = cmd.spawn(Position(x=0.0, y=0.0, z=0.0))   # Entity REAL reservado; alive()=False hasta apply
cmd.add(nuevo, Frozen())                            # referenciable dentro del mismo buffer
cmd.despawn(e)
world.apply(cmd)
```

## Decisiones finas (normativas)

**Identidad de componente.** `@component`/`@tag` registran un `ComponentId` entero estable anclado a `module.qualname`. Re-registro con mismo nombre y schema idéntico → mismo id (tablas/queries/versiones intactos tras reload); schema distinto → `EcsValidationError` (hook de migración en fases futuras). Firmas de arquetipo, caché y versiones se indexan por id; la clase es azúcar de cara al usuario.

**Ruta escalar (`world.iter`).** Contrato de **materialización**: por tabla, `tolist()` de los campos pedidos (~23 ns/elem, desboxeo en C), iteración con floats/ints Python nativos, y al agotar la tabla, writeback vectorizado (`col[:n] = lista`) solo de campos declarados en `write=`. Los valores son **snapshot del inicio de la tabla** — no vistas vivas (semántica documentada). La ruta entrega SIEMPRE tipos Python nativos (numpy no se filtra: Nivel B). Los proxies vivos quedan solo en `world.get()` (frío): guardan el Entity, re-resuelven (tabla, fila) + generación en cada acceso (`EntityNotAlive` si murió), y leen con `col.item(row)` (91 ns, float Python).

**Tags.** Van en la firma del arquetipo (sin columna). `add/remove` de tag ES mudanza de arquetipo — para estados de baja frecuencia; churn alto → campo booleano o columna de validez. **Enmienda a ADR-0004** (que decía bitmask fuera de tablas) registrada en el propio ADR. El benchmark de fase incluye churn de tags.

**Entity.** uint64 lógico empaquetado `índice (32) | generación (31, saturante)`; expuesto como int de Python. Generaciones y `_table`/`_row` en **listas Python** (medido: 217 vs 353 ns con numpy). Free-list de índices; generación satura en 2³¹−1 → índice retirado (jamás ABA). Test de round-trip int↔np.int64/uint64.

**Tabla.** Columnas numpy por (component_id, campo), crecimiento ×2, swap-remove. **Caso degenerado especificado:** si `row == count−1`, decrementar `count` sin swap ni toque del índice denso. Mudanza de arquetipo copia solo componentes compartidos, campo a campo.

**Queries.** `QueryDef` (matching por clave `(ids, write, changed, entities)`) se cachea y comparte; `QueryState` (versiones vistas) vive en **cada handle** devuelto por `world.query()` — crear el handle una vez por sistema y retenerlo; en modo dev, recrear un handle con `changed=` y la misma clave emite warning. Iteración salta tablas `count == 0` antes de vistas y versiones. Componente duplicado o `write ⊄ comps` → `EcsValidationError`.

**Versiones/`changed=`.** `write=` incrementa la versión de (tabla, comp) al entregar la tabla; el handle registra como vista la versión **posterior** a su propio incremento (un query no observa sus propios writes). Las versiones vistas se comitean **solo al agotamiento normal del generador**: `break`/excepción → nada se comitea, la pasada siguiente re-entrega (falso positivo seguro). Sin commit en `GeneratorExit`. Test con `break` a mitad.

**Command buffer y `apply()`.** Orden de aplicación = orden de grabación, estricto (cualquier agrupación interna debe ser observacionalmente equivalente). `cmd.spawn` reserva el Entity en el allocator al grabar (alive()=False hasta apply; operaciones directas sobre él → `EntityNotAlive`; comandos posteriores del buffer sí pueden usarlo). `despawn` de entidad ya muerta = no-op contado en `stats()` (+warning en dev). `add/remove` sobre muerta = skip en release, error en dev. Sin rollback: best-effort en orden, el error se propaga tras aplicar lo previo (documentado).

**Casos borde estructurales (tabla normativa).** `add` de componente ya presente → `EcsValidationError`. `remove` de componente ausente → `EcsValidationError`. `remove` del último componente → legal (arquetipo de firma vacía; entidad-marcador viva). `despawn` de la única/última fila → cubierto por el caso degenerado. Operar sobre entidad muerta → `EntityNotAlive`.

**Contrato de columnas (extracción de render, Fase 4).** Toda columna entregada por query es un `ndarray` **C-contiguo del dtype declarado**, apto para `memoryview`/`rhi.write_buffer` sin copia — garantizado por test incluso tras crecimiento ×2 y swap-remove. Guía: componentes destinados a GPU usan campos vectoriales `(n, k)`.

**Puertas abiertas (sin implementar, declaradas).** Serialización Fase 5: `world.dump_tables()`/`World.from_tables()` con restauración del allocator; `entity_ref` en schema marca qué remapear. Scheduler Fase 4: lee los sets de `@system` sin ejecutar cuerpos.

## Presupuesto interno (números del panel, medidos en la máquina)

| Partida | Mediana | p99 |
|---|---|---|
| 3 sistemas vectorizados (~9 ops numpy × 10⁵) | ~0,4 ms | ~1,0 ms |
| Overhead de queries (~1–2 µs por tabla: slices + vistas) | ~0,1 ms | ~0,1 ms |
| Sistema escalar materializado (5·10³ × ~200 ns) | ~1,0 ms | ~2,4 ms |
| **Frame ECS completo (criterio)** | **~1,5 ms** | **≈3 ms — justo: el benchmark manda** |

## Riesgos conocidos

- El p99 del criterio queda sin holgura demostrada (throttling ~2×): si el benchmark sostenido falla, el primer recorte es el workload escalar del escenario (5·10³ → justificar contra juego real en Fase 6), no la arquitectura.
- Vistas colgantes tras `apply()`/realloc: norma de vida útil; protección solo en modo dev.
- Fragmentación de arquetipos: `world.stats()` expone entidades/arquetipo y tablas vacías; la materialización escalar es insensible a la fragmentación (medido), la vectorizada no.
- Wraparound de generación: saturación con retiro del índice — pierde índices tras 2³¹ reusos del mismo slot (aceptado y documentado).
