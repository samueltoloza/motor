# Diseño: Frame loop, scheduler y extracción (Fase 4)

**Estado:** Aprobado con correcciones del panel (v1.1) · **Fecha:** 2026-07-26 · **Base:** ADR-0005, ADR-0006, ADR-0001 §GC, contratos de Fase 2 y 3

> **v1.1 — el borrador fue rechazado por los 3 jueces con reproductores ejecutados.** Cambios de calado: el ejecutor secuencial **también recorre etapas** (el punto de aplicación de comandos es el mismo en ambos, sin lo cual la equivalencia que vende el diseño es falsa en cuanto hay un despawn); los comandos estructurales serializan entre sí vía un **recurso sintético `Structural`** (conflictúan por entidad, no por tipo de componente — dos sistemas con sets disjuntos podían pisarse y divergir entre dev y perf); la **extracción sale del schedule** y pasa a ser una fase propia del Engine dentro del frame abierto (contabilidad en `RhiFrameStats`, seguridad de hilo, anclaje al final); un **único `draw_indexed` con offsets de `write_buffer`** en lugar de un draw por tabla (la RHI v1 no expone `offset` en `set_vertex_buffer` ni `first_instance`: el diseño original producía píxeles incorrectos con más de un arquetipo); **escalera de GC** completa (solo `collect(0)` deja gen1/gen2 inmortales: 8.008 objetos acumulados en 2.000 frames, medido); **timers de fase siempre activos** (el criterio no era medible: el dt del reloj incluye la espera de vsync); y **política de excepciones** (un sistema que lanza dentro de un query dejaba el generador suspendido y `_iter_depth` sin decrementar — el mundo quedaba envenenado en silencio).

## Objetivo

Unir las dos mitades del motor: un ECS que simula (Fase 3) y una RHI que dibuja (Fase 2), hoy sin nada entre ellas. Entrega: **scheduler declarativo** por read/write sets, **extracción ECS→GPU** de una copia por stream, un **`Engine`** que compone todo, **escalera de GC** operativa y **modos dev/perf** con invariante testeable.

**Criterio** (metodología enmendada, Constitución §4): escena de 10⁵ instancias simuladas por sistemas ECS reales y renderizadas, con las **tres partidas medidas por separado** (ECS ≤3 ms, render CPU ≤1,5 ms, resto ≤1,5 ms) sobre la **mediana con la máquina fría**, estado térmico declarado y p99 como contexto. Sin crecimiento monótono de memoria en 10.000 frames. El mismo binario arranca en dev y perf.

No-objetivos: render graph con recursos transientes, paralelismo intra-sistema, IOThread/assets (Fase 5), culling.

## 1. Scheduler (`engine.jobs`, L2)

### Sets de un sistema

Unión de: `comps` de sus queries (lecturas), `write=` de sus queries (escrituras) y los `reads=`/`writes=` explícitos del decorador. Los sistemas que usan `world.iter()`/`world.get()` **deben** declararlos a mano: esas rutas no son inspeccionables estáticamente.

`build()` **valida de forma cruzada** (hallazgo del panel: dos sitios de declaración sin verificación mutua): para cada query, `query.write ⊆ system.writes` y `query.comps ⊆ system.reads ∪ system.writes`. Error de construcción si no.

```python
@system(queries=[dict(comps=(Position, Velocity), write=(Position,))],
        reads=(Position, Velocity), writes=(Position,))
def integrate(ctx): ...

@system(reads=(Position,), writes=(Brain,), main_thread=False)
def think(ctx): ...        # sistema escalar: sets a mano, obligatorio
```

### Etapas

Dos sistemas **conflictúan** si uno escribe un componente que el otro lee o escribe (relación simétrica: cubre RAW, WAR y WAW). Asignación: `etapa(i) = 1 + max(etapa(j))` sobre los `j < i` en orden de registro que conflictúan con `i`.

*Verificado por el panel con fuerza bruta sobre 200.000 grafos aleatorios: ningún par conflictivo comparte etapa y todo par conflictivo conserva su orden relativo de registro.* Pero el teorema es sobre el grafo de componentes, y el estado del mundo no es solo columnas — de ahí las dos extensiones siguientes, sin las cuales la equivalencia es falsa.

**Recursos sintéticos** (extensión del mismo mecanismo, no un mecanismo nuevo):
- `Structural` — lo **escribe** todo sistema que grabe comandos. Consecuencia: los sistemas que mutan estructura se serializan entre sí, lo que (a) elimina los comandos que se pisan sobre la misma entidad y (b) hace determinista el orden de grabación y por tanto **los Entity id asignados**, incluso bajo el ejecutor paralelo.
- `MainThread` — lo escribe todo sistema con `main_thread=True`. Los aísla en etapas de un solo miembro: es la vía por la que un sistema puede tocar recursos no-ECS (GPU, ventana) sin corromper nada.

### Ejecutores — el punto de aplicación es el mismo

**Ambos ejecutores recorren etapas y aplican los command buffers en la misma barrera: el final de cada etapa, en orden de registro de los sistemas.** El secuencial no «ignora las etapas» (eso hacía que los dos ejecutores produjeran estados distintos en cuanto hubiera un despawn — reproducido por el panel); lo único que ignora es el paralelismo.

- `SequentialExecutor` — **el contrato**: dentro de cada etapa ejecuta en orden de registro. Determinista, base de todos los presupuestos.
- `ThreadPoolExecutor` — experimental (ADR-0005): los miembros de una etapa en paralelo, barrera entre etapas, pool creado en `build()`. Bajo GIL solo rinde donde numpy lo suelta: **se mide y se publica el número, no se asume**.

**Equivalencia (enunciado preciso):** ejecutar por etapas con cualquiera de los dos ejecutores produce el mismo estado de componentes y la misma asignación de entidades, siempre que todo sistema declare sus sets con verdad y que los sistemas que tocan recursos no-ECS los declaren. Un test de la suite compara el estado completo de dos mundos tras N frames con ambos ejecutores, incluyendo spawns y despawns.

**Visibilidad de los comandos (normativo, en dos mitades — ambas deterministas y cubiertas por test):** quien **comparte etapa** con el grabador ve el estado **previo** a sus comandos; quien está en una **etapa posterior** ve el efecto. Para forzar que un sistema observe los comandos de otro hay que crear un conflicto real de componentes: es la única dependencia que el DAG modela. `Structural` serializa a los grabadores **entre sí**, no frente a los lectores.

### Contexto y errores

`SystemContext` (`__slots__`, uno por sistema, reutilizado): `world`, `dt`, `frame`, `queries` (handles ligados en `build()`), `commands`. **No lleva `gfx`**: L2 no conoce L0 (la extracción no es un sistema, ver §2).

**Política de excepciones** (hallazgo bloqueante): el schedule envuelve cada llamada. Ante excepción: cierra los generadores de query vivos del sistema (`world.reset_iteration_guard()`), **descarta** su command buffer liberando los Entity reservados (`CommandBuffer.discard()` — sin esto se fugaba un índice por frame fallido), registra el error con `traceback.clear_frames()` y re-lanza. Sin esto, un `for` interrumpido dentro de un query deja `_iter_depth` incrementado para siempre y todo cambio estructural posterior falla.

**Validación de sets en dev** (cierra las 3 rutas de escritura, no solo una): el schedule publica `world._current_system` alrededor de cada llamada; en modo dev, `world.query()/iter()/get()` verifican que lo pedido cabe en los sets declarados y lanzan si no.

### Stats

`ScheduleStats` (frozen): `systems`, `stages`, `stage_widths`, `commands_applied`, `entities_spawned/despawned`, y `ms_por_sistema` **solo en dev**.

## 2. Extracción ECS→GPU (`engine.render`, L3) — fase propia, no sistema

El panel demostró que meterla en el schedule rompe tres cosas a la vez: queda invisible para `RhiFrameStats` (los contadores del backend solo cuentan con un frame abierto), no hay forma de anclarla al final (las etapas se calculan por orden de registro), y el ejecutor paralelo podría llamar a wgpu desde un hilo worker. **Se convierte en una fase del Engine, entre `begin_frame()` y el render.**

`InstancedMeshFeature` es un objeto **L3** que recibe el `gfx` en su constructor (L3→L0 es dependencia descendente, legal) y expone `extract(frame)` + `render(pass)`.

**Un solo draw para todas las tablas.** La RHI v1 no expone `offset` en `set_vertex_buffer` ni `first_instance` en `draw_indexed` (deuda declarada de Fase 2), así que un draw por tabla dibujaría todas las tablas con los datos de la primera. Solución correcta con la API actual: escribir cada tabla en su offset del mismo buffer (`write_buffer` **sí** acepta offset) y emitir **un** `draw_indexed(instances=Σn)`.

```python
offset = 0
for (tr,) in self._query:                     # tr.xyz: ndarray (n,3) f32 C-contiguo
    gfx.write_buffer(self._vb, tr.xyz, offset=offset * 12)
    offset += len(tr.xyz)
rp.set_vertex_buffer(1, self._vb); rp.draw_indexed(36, instances=offset)
```

**Zero-copy verificado por el panel:** `col[:n]` de un `(capacity, 3)` float32 es C-contiguo, `memoryview()` da ndim=2 y wgpu-py lo acepta — también read-only, así que el modo dev no rompe la paridad. Se añade a `rhi.write_buffer` una comprobación de contigüidad con error propio (coste: 0,3 µs).

**Presupuestos medidos que el diseño ahora declara:**
- **Bytes por frame ≤ 2 MiB** (a 73 µs/MiB medidos ≈ 0,15 ms). Con 10⁵ × 12 B = 1,14 MiB se cumple; un stream de 4 MB midió p99 de 24 ms — prohibido sin trocear.
- **Tablas por stream ≤ 8**: cada `write_buffer` extra cuesta 12–20 µs medidos (no los 1,5 µs de un draw: la fragmentación se paga en escrituras, no en draws). `buffer_writes` es métrica de primera clase.
- El buffer de instancias se dimensiona por `table.capacity` (que ya crece ×2 en el ECS), no por `n`: los dos crecimientos quedan sincronizados y el pico de `create_buffer` (p99 271 µs medido) deja de depender del recuento vivo.

**Campos vectoriales y ruta escalar.** La regla «los componentes de GPU usan campos vectoriales» tiene un coste medido en la ruta escalar del ECS: `tolist()` de una columna `(n,3)` cuesta 2,3× lo de tres `(n,)`, y el writeback **8,1×**. Norma de v1: **los componentes destinados a GPU se escriben desde sistemas vectorizados (`world.query`), no desde `world.iter`**. Desempaquetar campos vectoriales en la ruta escalar queda como deuda con su número ya medido.

**Partida presupuestaria:** la extracción imputa a **render CPU**, no a ECS. Se expone como línea propia en las stats.

## 3. `Engine` (raíz de composición, L3)

**Orden normativo de arranque** (hallazgo bloqueante: `Application.start()` congelaba el GC antes de que existiera la escena):

```
window → gfx → world → registro de plugins y sistemas → schedule.build(world)
       → carga/spawn de escena → apply_gc_policy() [freeze aquí] → clock.resync() → run()
```

Cambios en L1 que esto exige: `Application.start(context=None)` pasa el contexto a los plugins (hoy pasa `self`, y un plugin nunca vería `world`/`schedule`/`gfx`), y la política de GC sale de `start()` a un `apply_gc_policy()` explícito que el Engine invoca **tras** poblar el mundo.

**Ciclo del frame** (implementa Arquitectura §4, con las cuatro fases cronometradas siempre):

```
1. poll        window.poll_events()
2. sim         schedule.run(world, dt)
3. begin       frame = gfx.begin_frame()          → None si minimizado: saltar 4-6
4. extract     feature.extract(frame)             → write_buffer dentro del frame abierto
5. render      feature.render(pass) + frame.finish()
6. fin         stats, escalera de GC
```

**Telemetría** (el criterio no era medible con el dt del reloj, que incluye la espera de vsync): 4 pares de `perf_counter` ≈ 0,8 µs/frame, siempre activos. `FramePhaseStats` publica las tres partidas de Constitución §4 por separado; render CPU se evalúa con `RhiFrameStats.encode_ms` como fijó Fase 2, no con el reloj de pared.

**Escalera de GC** (con `gc.disable()`, `collect(0)` solo promueve: gen1/gen2 quedarían inmortales — medido, 8.008 objetos en 2.000 frames):

| Nivel | Cuándo | Puerta |
|---|---|---|
| `collect(0)` | fin de frame, oportunista | `gc.get_count()[0] > umbral` (estado, no tiempo — la holgura temporal no existe: la espera de vsync cae dentro de `submit`), nunca dos frames seguidos, garantizado uno cada N |
| `collect(1)` | puntos seguros reales (cambio de nivel, menú, fade) | explícito |
| `collect(2)` + `freeze` | carga | explícito |

Coste y objetos liberados de cada collect van a stats. En dev, vigilante de crecimiento con umbral que hace fallar un test de larga duración.

**Modos y paridad (ADR-0006).** El invariante se acota a lo que es cierto y testeable: **para programas que no violan contrato**, dev y perf producen la misma secuencia de estados con dt fijo. La divergencia declarada (add/remove sobre entidad muerta: dev lanza, perf cuenta) se prueba explícitamente como comportamiento esperado, no se esconde. Para poder escribir el test: `Engine(headless=True)` (sin ventana ni gfx) y `engine.step(dt)` público, más `world.snapshot()` canónico (ordenado por Entity) adelantado desde Fase 5.

## 4. Riesgos declarados

- El ThreadPool bajo GIL puede ser más lento que el secuencial: se publica el número medido. Es la validación que ADR-0005 exige antes de apostar por free-threading.
- `Structural` serializa todos los sistemas que graban comandos: correcto pero conservador. Si el perfilador demuestra que duele, la vía es declarar los arquetipos afectados y afinar el conflicto.
- La extracción fuera del schedule significa que no participa en el DAG: es correcta por construcción (corre cuando toda la simulación ha terminado), pero pierde la posibilidad de solaparse con simulación en el futuro.
- `write_buffer` toma snapshot: «una copia por frame» es el suelo real.
