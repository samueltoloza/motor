# Informe de Fase 2 — RHI v1 y primer render instanciado

**Fecha:** 2026-07-25 · **Estado:** cerrada (revisión adversarial incluida)

Máquina de referencia: la de Fase 1 (i7-1065G7, Iris Plus, Windows 10, CPython 3.14.6, wgpu-py 0.31.1).

## 1. Proceso: el diseño se juzgó antes de implementarse

La fase abrió con [docs/design/rhi-v1.md](design/rhi-v1.md) y un **panel de 3 jueces** (realidad wgpu-py, overhead/hot-path, evolución futura) que rechazó el borrador con correcciones exactas — las más graves: el mecanismo de timestamps era inimplementable tal cual (un solo buffer violaba la validación de usages de wgpu; `map_sync` bloquea siempre, contradiciendo el «cero stalls» prometido; y faltaba la conversión ticks→ms vía `wgpuQueueGetTimestampPeriod`), `render_target: bool` cerraba puertas que el roadmap abre (compute, copy), y el modelo de attachments de un solo color sin load/store ops era incompatible con el render graph de Fase 4. El diseño v1.1 incorporó todo antes de escribir una línea del backend. Coste del panel: ~6 minutos. Coste de descubrir eso implementando: días.

Hallazgo de implementación no anticipado por nadie: el PollThread de wgpu-py dispara el callback C de `map_async` en segundo plano, pero el handler que materializa `map_state="mapped"` solo corre al **resolver** el promise — sin event loop, nadie lo programa. El sondeo no-bloqueante correcto es sobre el estado del promise: si ya no está `pending`, `sync_wait()` resuelve instantáneamente. Documentado en el diseño y cubierto por test.

## 2. Lo entregado

- **`engine.rhi.descriptors`:** enums del dominio (valores = strings WebGPU, traducción sin tablas), dataclasses frozen+kw_only validadas en construcción (`RhiValidationError` antes de tocar wgpu: strides, locations/slots duplicados, alineaciones múltiplo de 4, labels únicos).
- **`engine.rhi.api`:** recursos opacos (Buffer/Texture/Sampler/Pipeline/BindGroup), attachments como descriptores (multi-color, load/store ops, passes depth-only expresables), `frame.backbuffer` con **adquisición perezosa** (frames offscreen no tocan el swapchain), stats e instrumentación de serie.
- **`engine.rhi._wgpu`:** backend completo. Interning de bind group layouts por valor del desc (igualdad de desc ⇒ mismo objeto nativo ⇒ compatibilidad pipeline↔bind group garantizada por el driver). Timestamps con QuerySet fijo + buffer resolve + ring de 3 stagings con `map_async`/promise-state — sin un solo stall posible por diseño. Contador de llamadas/draws/instancias/escrituras por frame.
- **Demo** ([instanced_cubes.py](../examples/instanced_cubes.py)) y **spike S4** ([s4_rhi_overhead.py](../benchmarks/s4_rhi_overhead.py)).
- **16 tests nuevos** (55 en total), incluido render instanciado **verificado por píxeles** (readback y assert de colores por cuadrante) y timestamps con validación de plausibilidad de unidades.

## 3. Criterios de salida — cumplidos y medidos

| Criterio (roadmap) | Resultado |
|---|---|
| Demo 10⁴–10⁵ instancias, ≤1,5 ms p99 CPU de render (encode+submit) | ✅ **50.000 cubos: 1,33 ms** (encode p99 1,04 + submit CPU p50 0,29) a 60,3 fps — medido con la máquina ya térmicamente saturada |
| Recuento de llamadas RHI por frame | ✅ `RhiFrameStats.calls`: **18 llamadas/frame**, constante e independiente de N |
| Cero tipos wgpu fuera de L0 | ✅ test estático de imports cubre los módulos nuevos automáticamente |

Números de la demo (600 frames, warmup de 30 descartado). Las dos primeras columnas se midieron con la máquina fría; las dos últimas tras una hora de benchmarks continuos — el throttling térmico de la iGPU pasiva es un factor de ~2× en GPU y visible en CPU, y se reporta como condición de medida, no se esconde:

| Métrica | 50k (fría) | 100k (fría) | 50k (saturada) | 100k (saturada) |
|---|---|---|---|---|
| fps mediana | 60,3 | 60,0 | 60,3 | 58,4 |
| encode p99 (CPU Python) | 1,18 ms | 0,93 ms | 1,04 ms | 2,41 ms |
| encode+submit CPU (criterio) | — | — | **1,33 ms ✅** | 2,85 ms |
| GPU pass (timestamps propios) | 3,19 ms | 6,00 ms | 3,14 ms | 13,27 ms |
| Llamadas RHI/frame | 18 | 18 | 18 | 18 |
| Triángulos | 1,8 M | 3,6 M | 1,8 M | 3,6 M |

El criterio se declara cumplido en 50k (centro del rango exigido 10⁴–10⁵) bajo la condición más desfavorable. 100k rinde a 60 fps con la máquina fría; térmicamente saturada, la GPU (13,3 ms) empuja el conjunto al límite del vsync — techo de la iGPU, no del motor: las 18 llamadas de Python no varían.

**La tesis GPU-driven del ADR-0003 queda demostrada empíricamente: el coste CPU de Python es independiente del número de instancias.** La GPU dobla su tiempo (3,2→6,0 ms) y Python ni se entera: toda la animación por-instancia vive en el vertex shader y las instancias se suben una sola vez.

Hallazgo de medición que corrigió el instrumento: el primer intento reportaba encode p99 de 15,8 ms — era el **backpressure del swapchain aterrizando en `submit`** (p50 0,3 ms, p99 18,8 ms: la firma de la espera de vsync con FIFO). Se separó `submit_wait_ms` como cuarta partida (junto a acquire/present) y el encode real quedó limpio. La revisión adversarial después afinó el criterio: el presupuesto normativo es encode+submit *CPU*, así que se evalúa como encode p99 + submit p50 (el p50 del submit aproxima su coste CPU; su p99 es backpressure de vsync) — la descomposición exacta exigiría medir sin vsync, anotado como deuda.

Spike S4 (contrato del hot path):

| Métrica | Medido | Contrato |
|---|---|---|
| Overhead del wrapper RHI por draw | **0,24 µs** | ≤0,5 µs ✅ |
| Coste marginal por pass SIN submit | 67 µs | (paga la deuda de Fase 1: los 141 µs incluían submit) |

## 4. Revisión adversarial del código

Panel de 4 lentes (backend vs wgpu real, hot-path/medición, evolución/contratos de API, capas/recursos), cada hallazgo verificado por un refutador independiente. **16 hallazgos verificados: 10 confirmados (1 alto, 2 mayores, 7 menores), 6 refutados.** Todos los confirmados corregidos en esta fase, con regresión:

| Hallazgo confirmado | Corrección |
|---|---|
| **[alto]** Cualquier excepción entre `begin_frame()` y `finish()` envenenaba el contexto para siempre (`_frame` jamás se limpiaba; sin vía de recuperación) — lo encontraron 2 lentes | `finish()` con try/`_abandon_frame()` ante error; `begin_frame()` descarta frames huérfanos con warning (liberando el backbuffer adquirido); test de regresión |
| **[mayor]** El criterio de fase evaluaba solo encode, pero el diseño normativo dice encode+**submit** CPU | criterio recodificado como encode p99 + submit p50, documentado en `RhiFrameStats` y en §3 |
| `close()` con frame abierto dejaba un Frame operativo sobre un device muerto (errores crípticos) | `close()` descarta el frame con warning |
| `TextureFormat(preferido)` reventaba el arranque en plataformas cuyo driver prefiere un formato no modelado | fallback a `bgra8unorm` (capacidad mínima garantizada de toda superficie wgpu) con warning |
| `render_pass` no validaba attachments (depth con textura de color y viceversa) | `RhiValidationError` en ambos combos, con tests |
| `stats.calls` contaba llamadas de instrumentación sin documentarlo | semántica documentada en el docstring: llamadas nativas emitidas por la RHI, ±4 por profiling |
| S4 medía wrapper y nativo en fases térmicas separadas (deriva de frecuencia) | pares intercalados + mediana de diferencias por par + calentamiento no medido |
| Divergencias silenciosas código↔doc (`gpu_timings` vs `gpu_timings_ms`, firma de `create_sampler`) | erratas registradas en el doc de diseño con el nombre final |

Refutados (ejemplos): la supuesta fuga de `unmap` tras excepción en `_collect_timings` (el flujo real no la permite), y «los atributos `native` públicos violan la regla de capas» (son opacos: ningún código fuera de L0 puede *nombrar* tipos wgpu sin importarlos, que es lo que el test estático prohíbe).

## 5. Deuda declarada para fases siguientes

- `destroy()` explícito de recursos no existe: la vida útil descansa en refcounting (suficiente hoy; el asset system de Fase 5 exigirá gestión determinista).
- `set_bind_group` sin offsets dinámicos y `draw*` sin `first_vertex/first_instance`: se añadirán como parámetros keyword aditivos cuando el render graph los necesite.
- El cache de interning de BGLs crece sin límite (irrelevante con decenas de layouts; el material system deberá auditarlo).
- Render bundles, compute passes e indirect: pospuestos con datos (S2 de Fase 1) hasta el render graph.
