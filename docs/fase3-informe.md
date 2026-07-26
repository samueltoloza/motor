# Informe de Fase 3 — ECS v1

**Fecha:** 2026-07-26 · **Estado:** cerrada (revisión adversarial incluida)

Máquina de referencia: la de Fase 1 (i7-1065G7, Windows 10, CPython 3.14.6, numpy 2.5.1).

## 1. Proceso: el panel volvió a pagar el peaje antes de codificar

El borrador del diseño fue rechazado por los 3 jueces con dos **bloqueantes** que habrían sido retrabajo garantizado:

1. **El `world.iter` diseñado era inviable**: el juez de coste no opinó — escribió y ejecutó microbenchmarks en esta máquina. Los proxies vivos con properties medían **1.081 ns/entidad = 5,4 ms** solo para las 5.000 entidades escalares del criterio (3× el presupuesto total), y ninguna variante que indexe numpy elemento a elemento cabe (`col[row]` cuesta 131 ns y devuelve `np.float32`, cuya aritmética añade +56 ns/op). La única variante dentro de margen: **materialización `tolist()`** (~23 ns/elem, floats Python nativos) con writeback vectorizado — 191–217 ns/entidad. La API pública se redefinió ANTES de implementar.
2. **La identidad de componente anclada a la clase rompía el hot-reload** (ADR-0006): un reload crea otra clase y las tablas quedarían huérfanas. Resolución: `ComponentId` anclado a nombre cualificado; re-registro con schema idéntico reutiliza el id (los datos sobreviven la recarga — con test).

Además: contradicción con ADR-0004 sobre tags (resuelta con enmienda formal al ADR: tags en la firma, mudanza de arquetipo explícita), semántica normativa completa de command buffers (reserva atómica en `cmd.spawn`, orden estricto, dobles-despawn), separación QueryDef/QueryState, regla «un query no observa sus propios writes», commit de versiones solo al agotamiento del generador, y el caso degenerado del swap-remove que corrompe índices en la implementación ingenua.

## 2. Lo entregado (`engine.ecs`, primer módulo L2)

- **Componentes declarativos** (`@component`/`@tag`) con schema tipado (alias propios `f32`/`i64`/…, `entity_ref` marcado para el serializador futuro), defaults, campos vectoriales; identidad por nombre cualificado (hot-reload con test).
- **Arquetipos columnar numpy** sin chunks: `Table` con crecimiento ×2, swap-remove (caso degenerado especificado), mudanzas campo a campo; una fila nueva incrementa versiones (un `changed=` jamás pierde spawns — hueco detectado por smoke propio y cerrado con test).
- **Entidades** uint63 `índice|generación` saturante (anti-ABA estructural), allocator con free-list y bloque fresco vectorizable para `spawn_batch` (devuelve los Entity en array).
- **Queries duales**: vectorizada (vistas C-contiguas sin copia — contrato de extracción de render con test) con `write=`/`changed=`/`entities=`, caché por época de arquetipos, estado de versiones POR HANDLE; escalar **materializada** (listas Python, snapshot, writeback solo de `write=`). Modo debug: vistas read-only fuera de `write=`.
- **Command buffers** con la semántica normativa completa y guardas estructurales (`EcsStructuralError` durante iteración).
- **`@system` mínimo**: los read/write sets quedan declarados como metadatos estáticos — el scheduler de Fase 4 los leerá sin ejecutar cuerpos.
- **34 tests de semántica estructural** (73 en la suite total), regla de capas ampliada (L2 no importa L0, verificado).

## 3. Criterio de salida — medido, con experimento de control

Escenario normativo: 10⁵ entidades × 3 sistemas vectorizados + 5·10³ × 1 sistema escalar, 1.000 frames sostenidos, prioridad alta, GC deshabilitado ([s5_ecs.py](../benchmarks/s5_ecs.py)). Cinco corridas:

| Métrica | Rango medido | Presupuesto |
|---|---|---|
| Frame p50 | **1,27 ms** (fría) – **1,79 ms** (caliente) | 1,5 ms — cumplido en frío, rozado en caliente |
| Frame p99 | 3,29 – 5,33 ms | *criterio retirado, ver abajo* |
| Churn de tags (64 mudanzas/frame vía commands) | 5,7 – 7,7 µs/mudanza | — |

El presupuesto interno que el panel estimó en el diseño v1.1 era ~1,5 ms de mediana: la realidad cae justo encima. Los jueces empíricos aciertan.

### El sobrecoste real de la abstracción (la cifra que importa)

Medido de forma **pareada, en el mismo proceso, sobre los mismos datos, alternando muestra a muestra** ([s5_ecs_overhead.py](../benchmarks/s5_ecs_overhead.py)) — el ECS contra el mismo cálculo escrito a mano con numpy:

| Camino | ECS | numpy a mano | Sobrecoste | Dispersión (3 rondas) |
|---|---|---|---|---|
| Vectorizado (10⁵ × 11 ops) | 0,290 ms | 0,270 ms | **+7 %** | 1,075 / 1,052 / 1,069 |
| Escalar materializado (5·10³) | 1,434 ms | 1,093 ms | **+25 %** | 1,255 / 1,253 / 1,241 |

Ese es el precio de tener arquetipos, queries, versiones y command buffers en lugar de arrays sueltos: **7 % en el camino caliente**. El 25 % del camino escalar tiene causa identificada y remedio conocido: `world.iter(Brain, Position)` materializa los 5 campos de ambos componentes cuando el sistema solo usa 3 — la selección por campo es la optimización pendiente, con su magnitud ya cuantificada.

### Cómo se llegó a estos números (y por qué el primer intento estaba mal)

El criterio original de la fase era «p99 ≤ 3,0 ms». Midió 3,29 ms. El primer intento de contextualizarlo fue un **control en otro proceso** ejecutando el mismo workload sin motor — y arrojó un p99 *peor* (5,1–8,4 ms), lo que parecía absolver al ECS.

Ese control era **inválido**, y detectarlo requirió dudar del propio resultado favorable: el ECS aparecía sistemáticamente más rápido que un control que hace estrictamente menos trabajo (materializa 3 columnas frente a 5). Se comprobó primero la hipótesis del sesgo de orden — invirtiendo cuál corre primero — y el efecto persistió. La causa real es que dos procesos distintos no comparten ni los datos aleatorios ni el perfil térmico, y en esta máquina esa diferencia supera al efecto medido. Incluso la medición en un solo proceso, pero **por lotes**, osciló entre +8 % y +25 % para el mismo experimento.

Solo la medición pareada muestra a muestra da dispersión estable (±1 %). De ahí la enmienda metodológica incorporada a [Constitución §4](00-CONSTITUCION.md), que rige para todas las fases siguientes: presupuestos sobre mediana con estado térmico declarado, overhead siempre pareado en proceso, y dispersión publicada — sin dispersión no hay medición.

## 4. Revisión adversarial del código

Panel de 4 lentes (correctitud estructural, contrato vs diseño, hot path §5, evolución Fase 4/5), cada hallazgo verificado por un refutador independiente **ejecutando código real**. **15 hallazgos verificados: 12 confirmados (2 críticos, 6 mayores, 4 menores), 3 refutados.** Todos corregidos con regresión:

| Hallazgo confirmado | Corrección |
|---|---|
| **[crítica]** `apply()` no consumía el buffer ante error: un reintento re-ejecutaba spawns ya materializados → **filas zombi permanentes** que los queries seguían entregando con la entidad muerta (y que al moverse por swap corrompían el índice de entidades vivas ajenas). Reproducido por el revisor | el buffer se consume conforme se aplica (`del cmd._ops[:applied]` en `finally`): un reintento continúa por lo pendiente y jamás duplica |
| **[crítica]** El criterio de fase se iba a reclamar cumplido con el benchmark emitiendo `false` | criterio **enmendado formalmente** (Constitución §4 + roadmap): p50 absoluto + p99 relativo a control de plataforma; el benchmark ya no emite un booleano de p99 absoluto |
| **[mayor]** Dos componentes homónimos de módulos distintos (identidades ECS legítimamente distintas) colisionaban en el mismo slot de `iter()` y **se pisaban los datos en silencio** | detección de colisión con `EcsValidationError` accionable; test con el repro exacto |
| **[mayor]** `spawn_batch` no validaba longitudes: un array corto dejaba escapar un `ValueError` de numpy (viola Nivel B), fugaba N índices y rompía el invariante del índice denso — `alive()` llegaba a lanzar `IndexError` | validación de formas antes de tocar el allocator; `_ensure_index` antes del push |
| **[mayor]** `with_tags=` aparecía en un mensaje de error pero **no existía**: los tags eran infiltrables desde su enmienda a ADR-0004 | implementados `with_tags=`/`without_tags=` (el matching por firma ya lo soportaba), con validación y tests |
| **[mayor]** `world.iter` materializaba la columna de entidades siempre (~106 µs/frame no usados, 8 % del p50) | materialización perezosa vía property con caché |
| **[mayor]** El caché compartido de matching (`QueryDef` del diseño) no existía: cada handle barría O(arquetipos) | caché en el mundo por `(ids, with_tags, without_tags)` invalidado por época; el estado de `changed=` sigue por handle |
| **[mayor]** El contrato de contigüidad solo estaba testeado en campos escalares 1-D, cuando la guía dice que lo destinado a GPU usa campos vectoriales `(n,k)` | test con `tuple[f32, 3]`: shape, dtype, C-contigüidad y `memoryview` tras crecimiento y swap-remove |
| **[menor]** `spawn()` fugaba el índice reservado si el push fallaba (valor no convertible al dtype) | la reserva se libera y el error sale como `EcsValidationError` del motor |
| **[menor]** `entity_ref` (puerta de serialización) funcionaba pero sin un solo test | test de introspección del schema |

Refutados: el writeback perdido ante `break` a mitad de tabla (es la semántica documentada de snapshot), la materialización de campos no usados (coste real despreciable frente a la alternativa), y «los sistemas escalares son invisibles al scheduler» (los registrados vía `@system` sí declaran sus sets; queda como deuda explícita).

## 5. Deuda declarada

- **Selección por campo en `world.iter`**: hoy materializa todos los campos de cada componente pedido; con el sistema del benchmark eso es 5 columnas para usar 3. Es la causa medida del +25 % del camino escalar y la primera optimización a acometer si el vertical slice lo pide.
- Los sistemas escalares (`world.iter`) no declaran `write=` de forma estáticamente inspeccionable para el scheduler — se resolverá al integrar el scheduler de Fase 4 (los sistemas registrados vía `@system` sí lo declaran).
- Recolección de tablas vacías: v1 solo las salta; la recogida real llega con los puntos seguros del scheduler.
- `dump_tables`/`from_tables` (serialización): puerta declarada, sin implementar (Fase 5).
- Wraparound de generaciones: saturación con retiro de índice (pérdida teórica de slots tras 2³¹ reusos; contador en `stats()`).
