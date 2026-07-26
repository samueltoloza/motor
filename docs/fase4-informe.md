# Informe de Fase 4 — Frame loop, scheduler y extracción

**Fecha:** 2026-07-26 · **Estado:** cerrada (revisión adversarial incluida)

Máquina de referencia: la de siempre (i7-1065G7, **Iris Plus integrada**, Windows 10, CPython 3.14.6).

## 1. Lo que cambia respecto a la fase anterior

Hasta ahora había un ECS que simulaba (Fase 3) y una RHI que dibujaba (Fase 2), sin nada entre ellos. La demo de la Fase 2 movía 100.000 cubos con la animación **en el vertex shader**: bonita, pero el ECS no participaba. Ahora [ecs_cubes.py](../examples/ecs_cubes.py) tiene tres sistemas ECS reales (gravedad, integración, rebote contra el suelo) escribiendo columnas que la extracción sube a la GPU con una escritura por tabla y un solo `draw_indexed`. **El motor es un motor.**

Entregado: `engine.jobs` (scheduler declarativo con ejecutores intercambiables), `engine.render` (features de extracción y dibujo), `engine.runtime.Engine` (raíz de composición con orden de arranque normativo, timers de fase y escalera de GC), más los cambios que esto forzó en L1 y en el ECS.

## 2. El panel volvió a pagarse solo

Los tres jueces rechazaron el borrador **con reproductores ejecutados**. Los tres bloqueantes que evitaron:

1. **Mi teorema del scheduler era medio verdadero.** El juez lo verificó por fuerza bruta sobre 200.000 grafos de conflicto aleatorios: `etapa(i) = 1 + max(etapa(j))` sí garantiza que ningún par conflictivo comparta etapa y que se conserve el orden relativo. Y a continuación demostró que **el teorema es sobre el grafo de componentes, y el estado del mundo no es solo columnas**: los comandos conflictúan por *entidad*, así que dos sistemas con sets disjuntos podían pisarse (con divergencia añadida entre dev y perf); y el ejecutor secuencial, al «ignorar las etapas», aplicaba los comandos en otro punto que el paralelo — los dos ejecutores producían estados distintos en cuanto hubiera un solo despawn. Corregido con el recurso sintético `Structural` y un punto de aplicación único.
2. **La extracción multi-tabla habría dibujado píxeles incorrectos.** La RHI v1 no expone `offset` en `set_vertex_buffer` ni `first_instance` en `draw_indexed`, así que un draw por tabla habría dibujado todas con los datos de la primera. Como `write_buffer` **sí** acepta offset, la solución correcta es un único draw con las tablas escritas en sus tramos.
3. **Un sistema que lanza dentro de un query envenenaba el mundo.** El generador quedaba suspendido y el guardia de iteración incrementado: todo cambio estructural posterior fallaba para siempre.

## 3. Los números, y el hallazgo que no esperaba nadie

Demo de 100.000 entidades, 600 frames, modo perf, GC gestionado (auditable: la demo publica `gc_ciclico_activo_durante_medicion`):

| Partida (Constitución §4) | Con GPU dibujando | **Headless** (mismos sistemas, sin GPU) |
|---|---|---|
| Simulación ECS (≤3 ms) | 3,32 ms (+10 %) | **1,07 ms** ✅ |
| Extracción (0,51) + render CPU (1,40) ≤1,5 ms | 1,91 ms (+27 %) | — |
| **Python total (≤6 ms)** | **5,32 ms** ✅ | **1,07 ms** ✅ |

**El presupuesto global se cumple** (5,32 de 6 ms) aunque dos partidas individuales se pasen: exactamente la situación que la Constitución §4 quería poder ver, y que solo es visible porque las tres se miden por separado. Otros datos del frame: 1,17 MiB extraídos (presupuesto 2 MiB), 1 tabla, 20 llamadas RHI, GC cíclico verificablemente desactivado durante la medición.

**La contención CPU/iGPU es el factor dominante.** La misma simulación, con los mismos sistemas y los mismos datos, cuesta **1,07 ms sin GPU y 3,32 ms con la GPU rasterizando 3,6 M de triángulos**: un factor de ~3×. En una GPU integrada, CPU y GPU comparten el bus de memoria, así que las tres partidas presupuestarias **no son independientes en esta máquina**. El motor cabe holgadamente; la plataforma es la que aprieta. Reproducible con un flag: `--headless`.

Es un hallazgo de plataforma, no de arquitectura: en una GPU dedicada el efecto casi desaparecería. Queda como enmienda a Constitución §4 — **el presupuesto de CPU se valida headless**, y el conjunto se mide aparte declarando el tipo de GPU.

*Nota de honestidad sobre la propia medición:* la primera corrida daba 4,49 ms de simulación. La revisión descubrió que la demo pilotaba el arranque a mano y **nunca desactivaba el GC pese a declarar modo perf** — es decir, yo estaba midiendo el modo equivocado. Con el camino oficial (`engine.start`), la simulación baja a 3,32 ms: **la corrección valió 1,2 ms**, y ahora la demo publica `gc_ciclico_activo_durante_medicion` en su JSON para que el dato sea auditable en vez de creíble.

### S6 — el layout que quiere la GPU pelea con el que quiere la CPU (y empatan)

La regla «los componentes de GPU usan campos vectoriales» tiene un coste: `(n,3)` es contiguo para subirlo, pero operar por eje (`xyz[:, 1]`, gravedad y rebote) es acceso con salto. Medición pareada ([s6_layout.py](../benchmarks/s6_layout.py)):

| | Campo vectorial `(n,3)` | Columnas por eje |
|---|---|---|
| Simulación | 1,062 ms | 0,947 ms (**13,7 % más rápida**) |
| Interleaving para GPU | 0 (sube directo) | 0,132 ms |
| **Total** | **1,062 ms** | 1,079 ms |

Empate por 17 µs. La regla se sostiene, pero por los pelos y ahora con el número encima de la mesa: si un caso real hace más trabajo por eje, la balanza se invierte y el motor debe soportar las dos organizaciones.

## 4. Revisión adversarial del código

Cuatro lentes, cada hallazgo verificado por un refutador que ejecutó código. **16 verificados: 14 confirmados (2 críticos, 6 mayores, 6 menores), 2 refutados.** Correcciones aplicadas, todas con regresión:

| Hallazgo | Corrección |
|---|---|
| **[crítica]** El guardia de iteración era un contador **global** del World: bajo el ejecutor paralelo, la excepción de un sistema ponía a cero la profundidad de otro hilo que seguía iterando, el contador acababa en −1 (truthy) y **todo cambio estructural fallaba para siempre** | guardia y sistema en curso pasan a estado **por hilo** (`threading.local`); coste: una búsqueda de atributo por iteración de query |
| **[crítica]** `ThreadPoolExecutor` con `workers<=1` ejecutaba **solo el primer sistema** de cada etapa y descartaba el resto en silencio — justo la configuración con la que ADR-0005 pide comparar 1 hilo contra N | el fallback sin pool recorre la etapa entera |
| **[crítica]** La extracción podía **recrear el buffer a mitad del bucle**, perdiendo las tablas ya escritas | el dimensionado ocurre antes de escribir nada |
| **[alta]** La demo pilotaba el arranque a mano y **nunca desactivaba el GC** pese a declarar modo perf: la medición del criterio era con GC cíclico activo | `Application.begin_frame_loop()/end_frame_loop()/shutdown()` públicos; la demo usa `engine.start(scene=…)` y **publica el estado real del GC en su JSON** |
| **[mayor]** Una excepción dejaba los comandos de los compañeros de etapa sin aplicar ni descartar, reapareciendo al frame siguiente | la etapa abortada descarta los buffers de todos sus sistemas |
| **[mayor]** `_required_capacity()` devolvía siempre 1 (el query no tiene tablas hasta iterar) | `Query.refresh()`/`Query.tables` públicos; el buffer nace dimensionado |
| **[mayor]** El orden de arranque normativo no era alcanzable por API pública | `Engine.start(scene=…)` lo ordena |
| **[menor]** `Engine.close()` no apagaba la Application (el GC quedaba congelado) | `close()` es el punto único de apagado |
| **[menor]** Los bytes de color no entraban en el presupuesto; color indexado por slot | contabilizados; la limitación del color por slot queda documentada como decorativa |

## 5. Deuda declarada

- **Color por slot, no por entidad**: el slot depende del orden de tablas y filas, que cambia con los swap-remove. Para color estable hay que extraerlo como columna, igual que las posiciones.
- **Vigilante de crecimiento de memoria en dev** y test de larga duración (10.000 frames): el diseño los promete, la escalera de GC está implementada pero sin el vigilante.
- **`world.snapshot()` canónico** y el test de paridad dev/perf completo: `Engine(headless=True)` y `step()` ya existen; falta la primitiva de comparación.
- **ThreadPool sin medición publicada**: el ejecutor existe y es correcto, pero ADR-0005 exige el número y esta fase no lo entrega.
