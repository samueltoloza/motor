# ADR-0006 — Modos de ejecución desarrollo/rendimiento como contrato de primera clase

**Estado:** Propuesto · **Fecha:** 2026-07-25

## Contexto

La revisión adversarial de Fase 0 detectó la tensión estratégica más importante del proyecto, no abordada por ningún informe individual: **cada disciplina de rendimiento erosiona la propuesta de valor del nicho**. El nicho es «el motor de iteración más rápida del mundo» (hot reload total, REPL en vivo, todo el estado inspeccionable). Pero:

- `__slots__` rompe monkey-patching y rigidiza exactamente lo que el REPL quiere tocar.
- `gc.freeze()` inmuniza objetos que tras un reload referencian clases viejas → leaks.
- `gc.disable()` convierte los ciclos creados en una sesión interactiva en leaks.
- Los pools de objetos y buffers preasignados asumen formas estables que la recarga invalida.
- Las políticas process-global (`gc.disable/freeze`, IOThread propio, control del main loop) son hostiles para el uso del motor como biblioteca dentro de una aplicación anfitriona.

Sin resolver esto, la promesa del nicho y el plan de rendimiento son incompatibles en el mismo binario.

## Decisión

1. **Dos modos de ejecución de primera clase**, seleccionados al arrancar el Engine:
   - **Modo desarrollo:** GC activo (sin freeze/disable), clases de gameplay recargables, capa de gameplay sin `__slots__` (o con slots opcionales generados), REPL/consola en vivo habilitados, validaciones de contrato activas (vistas read-only, auditoría de write-sets, contadores de ciclos). Rendimiento: objetivo secundario; corrección e introspección: primarios.
   - **Modo rendimiento:** todas las disciplinas de Constitución §5–§6 activas (slots, freeze, disable, pools, validaciones fuera). Hot reload y REPL desactivados o degradados explícitamente.
2. **Contrato de recargabilidad por capa:** cada capa/módulo declara qué es recargable en caliente y en qué modo. Regla base: L0–L2 (frontera, core, runtime) no son recargables en caliente; L3+ (sistemas de dominio, gameplay, plugins) sí lo son en modo desarrollo. Los datos del ECS (columnas numpy) **sobreviven a la recarga de código por diseño**: el estado vive en tablas, no en instancias de clases — una ventaja estructural del ECS columnar que este ADR eleva a garantía.
3. **Toda política process-global es opt-in:** `Engine(gc_policy=..., owns_process=...)`. Modo «motor posee el proceso» (recomendado para juegos) vs «huésped educado» (biblioteca embebida: no toca gc global, no secuestra el main loop, IOThread opcional).
4. **La paridad semántica entre modos es un invariante testeable:** la suite de tests corre en ambos modos; una divergencia de comportamiento (no de rendimiento) entre modos es un bug de severidad máxima.

## Justificación

- Es la misma dicotomía Development/Shipping de Unreal o Editor/Player de Unity, pero con una diferencia crítica: aquí el modo desarrollo no es «el mismo motor con checks», sino **la propuesta de valor entera del producto**. Por eso se diseña como contrato de primera clase y no como flag de build.
- Separar el estado (columnas ECS) del código (sistemas/clases) es lo que hace el hot reload *barato y correcto*: recargar un sistema es re-registrar una función sobre datos intactos. Los motores que guardan estado en instancias de clases de gameplay (el modelo GameObject) hacen del reload un problema de migración de objetos — este diseño lo esquiva estructuralmente.
- El opt-in de políticas globales preserva la meta de distribución como biblioteca componible (Constitución §8) sin renunciar al modo dueño-del-proceso que un juego real necesita.

## Alternativas descartadas

- **Un solo modo «equilibrado»:** paga los dos costes y no cumple ninguna de las dos promesas (ni p99 estable ni REPL pleno).
- **Modo dev como build separado del motor:** duplica mantenimiento y garantiza divergencia; los modos deben ser configuración del mismo binario.
- **Hot reload también del núcleo (L0–L2):** coste/beneficio ruinoso — la recarga del runtime bajo el frame en vuelo es una fuente inagotable de estados imposibles; reiniciar el proceso en cambios de núcleo es aceptable.

## Riesgos y mitigaciones

- **Divergencia dev/perf** (bugs que solo aparecen en un modo) → suite en ambos modos en CI; invariante de paridad semántica.
- **El modo perf nunca se usa durante el desarrollo diario y sus regresiones pasan inadvertidas** → los benchmarks de presupuesto (Constitución §4) corren siempre en modo perf en CI.
- **Slots opcionales en gameplay** complican la metaclase/decorador de componentes → los componentes ECS son datos columnares (no instancias), así que el problema queda confinado a los pocos objetos de orquestación de gameplay.

## Enmienda 1 (Fase 18) — `OMP_WAIT_POLICY` es una excepción declarada al punto 3

La Fase 18 fija `OMP_WAIT_POLICY=PASSIVE` en el entorno del proceso antes de
cargar la biblioteca nativa (`engine/native/__init__.py`). **Eso es una política
process-global y el punto 3 de esta decisión exige que toda política
process-global sea opt-in.** La revisión adversarial lo señaló, y aquí se declara
en vez de dejarlo en un comentario del módulo.

**Por qué se acepta la excepción.** El runtime de OpenMP lee la variable *al
inicializarse*, y se inicializa al cargar la `.dll` — mucho antes de que exista
ningún `Engine(...)`. Un opt-in que llegue después no puede aplicarla: la
alternativa real no es «opt-in contra por omisión», es «esta política o ninguna».
Y lo que cuesta ninguna está medido: el frame de la colonia va **×1,2897
[1,2497..1,3888]** más lento con la espera activa, 4 de 4 pares, contra un control
nulo de ×1,0421.

**Lo que la excepción conserva del espíritu del punto 3:**

- Se usa `setdefault`: **una política puesta por el anfitrión manda**. El motor no
  pisa lo que el proceso ya decidió.
- Solo se toca cuando el motor **carga su propia biblioteca nativa**. Un anfitrión
  que nunca construye física nativa no ve la variable cambiada.
- El valor está en `WAIT_POLICY`, público y legible, y `reason()` lo publica.

**Lo que la excepción NO cubre, y queda como riesgo declarado:** un anfitrión que
no fijó la variable y que cargue *después* otro runtime de OpenMP —scipy,
scikit-learn, un plugin nativo— se lo encontrará en `PASSIVE` porque el motor se
lo cambió. Verificado que en el entorno de este proyecto numpy **no** carga
runtime de OpenMP por su cuenta, así que hoy no hay colisión; pero eso es una
propiedad del entorno, no del diseño. **Si el motor se distribuye como biblioteca
embebida, esta excepción hay que revisitarla**, y la revisión adversarial de la
Fase 18 dejó escrita la alternativa: atarla a `Engine(owns_process=True)` y, en
modo huésped, leerla y publicarla sin tocarla.
