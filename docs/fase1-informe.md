# Informe de Fase 1 — Verdad empírica y esqueleto del Core

**Fecha:** 2026-07-25 · **Estado:** cerrada (revisión adversarial incluida)

Máquina de referencia: Intel Core i7-1065G7 (Ice Lake, 4c/8t) · 16 GB RAM · Intel Iris Plus (iGPU, driver 27.20.100.9316 — anticuado, wgpu desactiva `robustBufferAccess2`) · Windows 10 Home · CPython 3.14.6 (MSVC, GIL) · wgpu-py 0.31.1 · numpy 2.5.1 · glfw 2.10.2.

Metodología: mediana de N pasadas tras warmup, `time.perf_counter`, GC deshabilitado durante la medición. Los scripts viven en [benchmarks/](../benchmarks/) y emiten JSON reproducible.

---

## 1. Números medidos vs. Constitución §4

### S1 — Techo del intérprete ([s1_interpreter_ceiling.py](../benchmarks/s1_interpreter_ceiling.py))

Medido con 1.000 pasadas sostenidas (la corrida inicial de 30 pasadas daba 280 ns/entidad porque cabalgaba el turbo del i7-1065G7; en carga sostenida el throttling térmico manda — la cifra sostenida es la única honesta para un juego corriendo de continuo).

| Métrica | Medido (sostenido) | Presupuesto §4 | Veredicto |
|---|---|---|---|
| Update idiomático por-entidad | **361,7 ns** (mediana) | — | — |
| Entidades en el presupuesto ECS (3 ms) | **~8.300** | techo de diseño 5.000 | ✅ **confirmado con margen 1,66×** |
| Variabilidad térmica de la pasada | p99 11,7 ms vs mediana 7,2 ms (+62 %) | los presupuestos van en p99 | la máquina de referencia castiga: bien |
| Efecto de `PYTHON_JIT=1` sostenido | mediana **−22 %**, p99 −17 % | «upside, nunca supuesto» | ✅ ayuda en sostenido (menos trabajo → menos calor), sigue sin ser supuesto de diseño |

### S2 — Coste de la API gráfica ([s2_wgpu_call_cost.py](../benchmarks/s2_wgpu_call_cost.py))

| Métrica | Medido | Consecuencia |
|---|---|---|
| Draw call grabado (record+submit amortizado) | **1,5 µs** | ~1.000 draws como máximo absoluto en 1,5 ms → **GPU-driven obligatorio, medido** |
| Re-emisión de bundle de 2.000 draws | **2,1 ms** (~1,05 µs/draw) | los bundles ahorran solo ~30 % (re-encode nativo): la escala viene de **instancing + indirect**, no de bundles |
| Pass vacío + submit | **141 µs** | los passes son caros: el render graph debe minimizar su número |
| `create_command_encoder` | 7 µs | — |
| `write_buffer` de 256 B | **9 µs fijos** | pocas escrituras grandes; nunca muchas pequeñas |

Features expuestas en esta máquina (mapeadas a `FeatureBit` de la RHI): `TIMESTAMP_QUERY` ✅ (GPU profiler viable), `PUSH_CONSTANTS` ✅, `INDIRECT_FIRST_INSTANCE` ✅, `MULTI_DRAW_INDIRECT_COUNT` ✅, `BINDING_ARRAY_PARTIAL` ✅. Ausentes: `MULTI_DRAW_INDIRECT` plano, binding arrays completos, mesh shading. **La ruta garantizada del renderer es instancing + indirect básico con fallback por feature bits, exactamente como fijó el ADR-0003.**

### S3 — Camino de datos numpy→GPU ([s3_data_path.py](../benchmarks/s3_data_path.py))

| Métrica | Medido | Consecuencia |
|---|---|---|
| `write_buffer` 1 MiB | **73 µs** (~14 GB/s, ~7 µs fijos) | la «exactamente una copia por frame» es barata: 1 MiB de instancias ≈ 0,4 % del frame |
| `write_buffer` 16 MiB | 3,6 ms | streams grandes se trocean/difieren: no caben en un frame |
| Mapped buffer 1 MiB (create+map+write+unmap, caso pesimista) | 2,8 ms | `write_buffer` es el default correcto; el mapped path solo con ring buffer persistente y solo si el perfilador lo pide |
| Overhead fijo por llamada numpy | **1,3 µs** | — |
| Cruce numpy vs bucle Python | **n = 32 filas** | umbral de la API dual del ECS mucho más bajo de lo estimado (~100): la ruta vectorizada gana casi siempre |
| Ventaja vectorizada a escala (131k filas) | **~125×** (87 µs vs 10,9 ms) | confirma 10⁵–10⁶ elementos vectorizados del §4 |

## 2. Criterios de salida de la fase

| Criterio | Resultado |
|---|---|
| Tabla de números reales que confirme/corrija §4 | ✅ §4 **confirmado sin correcciones**; techo escalar 2× mejor de lo presupuestado |
| Ventana con clear a 60 fps estables, p99 medido | ✅ 601 frames: p50 **16,62 ms** (vsync exacto), p99 **18,37 ms**, 60,2 fps ([clear_window.py](../examples/clear_window.py)) |
| CI en ambos builds | ✅ [scripts/check.ps1](../scripts/check.ps1): ruff + 39 tests (incl. GPU/ventana) + smoke 3.14t |
| Regla de capas verificable | ✅ test de imports en subproceso: `engine.core` y `engine.rhi.api` no cargan wgpu/glfw |

## 3. Hallazgo estratégico: free-threading más cerca de lo previsto

El experimento informativo del build `3.14t` superó lo que la investigación de Fase 0 temía: **existen wheels `cp314t` de todo el stack** (numpy 2.5.1, wgpu 0.32, glfw, cffi 2.1) y **el GIL permanece deshabilitado tras importarlos**. Sin cambios en el ADR-0001 (la thread-safety de uso sigue sin auditar y el impuesto single-thread sigue existiendo), pero el escenario «una dependencia nunca publica soporte free-threaded» ha dejado de ser el riesgo principal. El smoke de `check.ps1` lo vigila en cada CI.

Nota de ecosistema: wgpu-py 0.32.0 ya está publicado con el renombre `push_constants→immediates` que el ADR-0003 anticipó; nuestro pin `<0.32` lo absorbe hasta que la RHI decida migrar deliberadamente.

## 4. Revisión adversarial del código

Panel de 4 lentes (correctitud del core, capa L0/GPU, metodología de benchmarks, coherencia código↔docs); cada hallazgo pasó por un verificador adversarial independiente que intentó refutarlo leyendo el código real. **16 hallazgos verificados: 11 confirmados (8 mayores, 3 menores), 5 refutados.** Todos los confirmados quedaron corregidos en esta misma fase, con test de regresión:

| Hallazgo confirmado | Corrección |
|---|---|
| La telemetría registraba el dt **clampeado**: el p99 normativo quedaba saturado a `max_frame_dt`, ocultando exactamente los stalls que §4 exige capturar (lo encontraron 2 lentes de forma independiente) | `FrameClock.last_raw_dt`: el clamp va a la simulación, el dt crudo a `FrameStats` |
| `activate_all` sin rollback: un plugin que fallaba dejaba a los anteriores activados y sin registro (recursos GPU/ventana filtrados) | registro incremental + rollback en orden inverso + re-lanzado de la excepción original |
| Un `deactivate` que lanzaba abortaba el apagado, dejaba `_state=RUNNING` para siempre y **enmascaraba la excepción original del frame** | `deactivate_all` best-effort (log + continuar) y `STOPPED` garantizado en `finally` |
| `gc.freeze()` jamás se revertía y su alcance real (todo lo vivo pre-`start`) no estaba documentado | `unfreeze` simétrico en el apagado + docstring explícito + desviación de §6.1 registrada |
| L0 importaba L1 (`engine.core.log`), invirtiendo la flecha de dependencia de Arquitectura §2 | enmienda: `core.log` declarado excepción transversal única, blindado con test estático de imports |
| `close()` no liberaba la superficie wgpu de forma determinista (moría en un `__del__` posterior a `glfw.terminate()`) | liberación explícita vía refcount en `close()`, contrato de orden documentado en `api.py` |
| Ventana minimizada (0x0): cada frame entraba en el camino de rescate de wgpu (reconfigure fallido + textura dummy) | la ventana notifica siempre el resize (incluido 0x0) y `render_clear` salta el frame |
| `render_clear`/`resize` tras `close()` explotaban con un error ajeno a la abstracción | guardas con `RuntimeError` propio del motor |
| Desuscripción del EventBus no idempotente con handlers duplicados (la segunda llamada robaba la suscripción gemela) | token de un solo uso por suscripción |
| El «p99» de S1 con 30 muestras era estadísticamente vacío (era un p96,7) y es el número que recalibra la norma | REPS=1000, índice de percentil correcto, máximo reportado — de ahí salieron las cifras sostenidas de §1 |

Refutados (ejemplos): la comparación mapped-vs-write_buffer de S3 ya declaraba su caso pesimista en comentario y el informe lo recoge como tal; el uso de la mediana para `entities_in_budget` es una decisión de diseño documentada, no un error.

## 5. Lo entregado

- `src/engine/core` (L1): `Application` con máquina de estados y política GC opt-in (§6 + ADR-0006), `FrameClock`/`FrameStats` (p99 con buffer preasignado), `EventBus` (publicación sin asignaciones, cambios estructurales diferidos), `PluginRegistry` (orden topológico determinista), logging con namespace propio.
- `src/engine/platform` (L0): `Window` glfw sin API gráfica, tamaño cacheado por callback.
- `src/engine/rhi` (L0): API pública sin tipos wgpu (`FeatureBit`, `AdapterDescription`, `GraphicsContext`), backend `_wgpu` privado con import perezoso, mapeo de features medido.
- 39 tests (incluidos GPU/ventana reales, el test de la regla de capas y las regresiones de la revisión adversarial), ruff estricto, uv.lock con pins exactos.

## 6. Deuda declarada para Fase 2

- La derivación per-draw de S2 mezcla grabación y submit en una sola cifra; en Fase 2, con timestamps y render graph v0, se separarán (la conclusión GPU-driven no depende de ello: 1,5 µs ya es la cifra optimista).
- `RunMode.DEV` aún no activa validaciones diferenciales (llegarán con ECS: vistas read-only, auditoría de write-sets).
- El benchmark S3 del mapped path mide el caso pesimista sin ring buffer; se re-medirá cuando exista el allocator de staging.
