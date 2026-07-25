# ADR-0005 — Concurrencia: scheduler declarativo por read/write sets con ejecutores intercambiables

**Estado:** Propuesto · **Fecha:** 2026-07-25

## Contexto

El motor necesita un job system, pero la base de runtime es CPython 3.14 estándar con GIL (ADR-0001), con free-threading como upside no garantizado. La mutación concurrente de arrays numpy compartidos **no está protegida** ni siquiera bajo free-threading (la documentación de NumPy exige lectura-solo o locking propio; su soporte free-threaded es experimental). Locks por acceso en el hot path son inasumibles en Python (coste por operación interpretada).

## Decisión

1. **Cada sistema ECS declara sus read/write sets por tipo de componente.** El scheduler construye un DAG de conflictos (W-W y W-R sobre el mismo componente) y agrupa sistemas sin conflicto en etapas.
2. **Ejecutores intercambiables detrás de una abstracción `JobScheduler`:**
   - **Secuencial determinista — el modo por defecto y contractual hoy.** Todo presupuesto de rendimiento se calcula sobre este modo. Facilita debugging y replay determinista.
   - **ThreadPool (build estándar):** rinde solo donde se suelta el GIL — secciones numpy pesadas, IO, futuros kernels compute. Experimental, medido.
   - **Free-threaded (3.14t):** paralelismo real entre-sistemas cuando el ecosistema lo permita. Validado en CI, jamás requerido.
3. **Exclusión por construcción, cero locks en el hot path:** dos sistemas nunca escriben la misma columna concurrentemente porque el scheduler no los coloca en la misma etapa. Los joins entre etapas establecen happens-before; las escrituras de una etapa son visibles en la siguiente sin sincronización adicional.
4. **Cambios estructurales solo vía command buffers per-thread**, aplicados en un punto de sincronización single-thread al fin de cada etapa.
5. **Sistemas que mienten en su write-set = corrupción silenciosa** → en modo debug, el scheduler alterna `writeable` en las vistas numpy según la declaración de cada sistema, convirtiendo la mentira en excepción inmediata.
6. **IOThread aparte** (ADR-0001): asyncio con TaskGroup para IO; frontera con el frame por colas de mensajes inmutables o de propiedad transferida; backpressure con colas acotadas y prioridades.

## Justificación

- El scheduling declarativo reduce «operaciones interpretadas por frame» (el recurso escaso real): cero locks, cero verificación dinámica en release, y además **documenta las dependencias de datos** de cada sistema — valor arquitectónico incluso en modo secuencial. Es el mismo diseño de Bevy, elegido aquí por razones distintas.
- La revisión adversarial detectó que el diseño original del ECS presentaba el free-threading como sustrato del scheduler, contradiciendo la decisión de runtime. Esta formulación lo corrige: el paralelismo es una *propiedad del ejecutor*, no del diseño. El presupuesto de entidades se calcula para el modo secuencial.
- El «~4× de speedup multi-hilo» reportado para free-threading proviene de benchmarks embarazosamente paralelos (fibonacci, hashing), no de cargas tipo motor: columnas compartidas sufren contención de refcount en objetos calientes. **Prohibido usar 4× en cualquier presupuesto**; el speedup real se medirá con el scheduler real.
- CPython free-threaded garantiza no-corrupción del intérprete, pero nada sobre datos de usuario; el modelo de memoria observable entre hilos sin sincronización no está formalmente especificado — este diseño no depende de él (usa joins como barreras).

## Alternativas descartadas

- **Lock por columna/tabla:** overhead por operación interpretada, riesgo de deadlock, innecesario con scheduler.
- **multiprocessing + shared_memory:** copias/serialización y latencias hostiles a un frame de 16 ms.
- **Subinterpretadores:** numpy no carga en ellos (ADR-0001).
- **Paralelismo intra-sistema** (partir columnas en rangos): válido más adelante; entre-sistemas es más simple y suficiente primero.
- **Confiar en atomicidad aparente de escrituras a arrays:** data race real sin GIL.

## Riesgos y mitigaciones

- Diseño dual (secuencial/paralelo) = coste de mantenimiento y riesgo de que el modo paralelo nunca se pruebe de verdad → CI ejecuta la suite en ambos ejecutores desde que el ThreadPool exista.
- Declaraciones read/write incorrectas → modo debug con `writeable` + tests de contrato por sistema.
- Grano de etapa demasiado grueso (sistemas serializados innecesariamente por conflictos amplios) → métricas del scheduler (anchura de etapa, ocupación) en el profiler desde v1.
