# Diseño: RHI v1

**Estado:** Aprobado con correcciones del panel (v1.1) · **Fecha:** 2026-07-25 · **Base:** ADR-0003, números de Fase 1

> **v1.1** — Revisado tras el panel de 3 jueces (realidad wgpu-py, overhead/hot-path, evolución futura). Cambios sustantivos respecto al borrador: timestamps con doble buffer resolve→staging y `map_async` + `map_state` (el borrador usaba `map_sync`, que siempre bloquea, y un buffer con usages imposibles); conversión ticks→ms vía `wgpuQueueGetTimestampPeriod` (poke privado de L0); `TextureUsage(Flag)` en lugar de `render_target: bool`; `write_texture` añadido; attachments como descriptores (`ColorAttachment`/`DepthAttachment`, multi-color, load/store ops) con `frame.backbuffer` explícito — habilita passes depth-only y el render graph de Fase 4 sin romper firmas; interning de bind group layouts por valor del desc; stats ampliadas (nº de escrituras, creaciones intra-frame, esperas de acquire/present, overflow de timestamps, frame_index); labels de pass únicos por frame; descriptores `kw_only`; validación de alineaciones (múltiplos de 4); contrato del hot path: cada método de pass = 1 llamada nativa pre-resuelta + contador, verificado por microbench.

## Objetivo y no-objetivos

RHI v1 debe permitir: crear recursos (buffers, texturas, samplers), pipelines desde WGSL con layouts declarativos, grabar frames con passes (color+depth), instancing masivo, timestamps de GPU y conteo de llamadas por frame. Criterio de la fase: 10⁴–10⁵ instancias con ≤1,5 ms p99 de CPU Python en render.

No-objetivos de v1 (llegan con el render graph en fases posteriores): compute passes, render bundles como API pública (medidos en Fase 1: solo ~30 % de mejora — se pospone hasta tener caso real), indirect drawing, escape hatch por backend, multi-ventana, mipmaps automáticos.

## Principios (dictados por los números de Fase 1)

1. **El camino caliente es por-frame, no por-objeto.** Cada llamada wgpu-py cuesta ~1,5 µs y cada llamada Python ~0,05–0,3 µs: la API no ofrece conveniencias que inviten a llamar por objeto (nada de `draw_mesh(mesh)`); ofrece `draw_indexed(..., instances=N)`.
2. **Descriptores inmutables, creación cara, uso barato.** Todo lo declarativo (`VertexLayout`, `BindGroupLayoutDesc`, `PipelineDesc`) son dataclasses frozen+slots que se construyen una vez fuera del frame. La validación ocurre al crear, jamás al dibujar.
3. **La reflexión es del motor, no del lenguaje de shaders.** Los bind group layouts y vertex layouts se declaran como datos Python (independientes de WGSL), preparando la migración a Slang (ADR-0003 §4) sin tocar usuarios.
4. **Cero tipos wgpu fuera de L0** (test estático existente lo cubre automáticamente para los módulos nuevos).
5. **Instrumentación de serie:** contador de llamadas RHI y bytes escritos por frame (criterio de salida), timestamps de GPU tras feature bit con degradación silenciosa a vacío.

## API pública (resumen)

```python
# — Descriptores (engine.rhi.descriptors, frozen+slots) —
TextureFormat: bgra8unorm | rgba8unorm | rgba16float | depth32float | r32uint …
BufferUsage(Flag): VERTEX | INDEX | UNIFORM | STORAGE | INDIRECT | COPY_DST | COPY_SRC
VertexFormat: float32x2/x3/x4, uint32, unorm8x4 …   (con .byte_size)
VertexAttribute(location, format, offset)
VertexBufferLayout(stride, attributes, per_instance=False)
BindingType: UNIFORM_BUFFER | STORAGE_BUFFER_RO | TEXTURE_2D | SAMPLER
Binding(slot, type, visibility=VERTEX|FRAGMENT)
BindGroupLayoutDesc(bindings)
DepthState(format=depth32float, compare=LESS, write=True)
PipelineDesc(shader_wgsl, vs_entry, fs_entry, vertex_layouts, bind_layouts,
             color_formats, depth=None, topology=TRIANGLE_LIST, cull=BACK)

# — Recursos (opacos, creados por el contexto) —
TextureUsage(Flag): SAMPLED | RENDER_TARGET | STORAGE | COPY_SRC | COPY_DST
ctx.create_buffer(size=…| data=…, usage=…) -> Buffer          # data: buffer protocol; size %4
ctx.create_texture(width, height, format, usage=SAMPLED|COPY_DST) -> Texture
ctx.create_sampler(SamplerDesc(filter=LINEAR)) -> Sampler   # erratas: estilo descriptor, coherente con kw_only
ctx.create_pipeline(PipelineDesc) -> Pipeline                  # compila WGSL; interna los BGL por valor
ctx.create_bind_group(layout_desc, entries) -> BindGroup       # mismo desc ⇒ mismo BGL nativo interno
ctx.write_buffer(buffer, data, offset=0)                       # offset %4, len %4 (validado)
ctx.write_texture(texture, data, bytes_per_row=…)              # contabilizado en bytes_written

# — Frame (attachments como descriptores; backbuffer explícito) —
frame = ctx.begin_frame()            # None si superficie 0x0 (minimizada)
frame.backbuffer                     # handle del swapchain, válido solo durante el frame
rp = frame.render_pass(
    colors=(ColorAttachment(target=frame.backbuffer, load=CLEAR, clear_value=(r,g,b,a)),),
    depth=DepthAttachment(texture=depth_tex, load=CLEAR, clear_value=1.0, store=DISCARD),
    label="scene")                   # label = clave de timestamp, ÚNICO por frame (validado)
rp.set_pipeline(p); rp.set_bind_group(0, bg)
rp.set_vertex_buffer(0, vb); rp.set_index_buffer(ib, IndexFormat.uint16)
rp.draw_indexed(index_count, instances=N)   /  rp.draw(vertex_count, instances=N)
rp.end()
frame.finish()                       # submit; presenta ⇔ el backbuffer fue adquirido
# colors=() + depth=…  ⇒ pass depth-only (shadow maps futuros) — expresable desde v1

# — Instrumentación —
ctx.last_frame_stats -> RhiFrameStats(frame_index, calls, draws, instances, passes,
                                      buffer_writes, bytes_written, creations_in_frame,
                                      acquire_wait_ms, present_wait_ms, timestamp_overflow)
ctx.gpu_timings      -> GpuTimings(frame_index, ms: dict[label, float])  # último frame RESUELTO
                                             # erratas: nombre final sin _ms (las unidades van en el campo .ms)

# — Verificación (tests) —
ctx.read_texture(texture) -> memoryview     # bloqueante, SOLO tests/debug; formatos de color
```

## Decisiones finas

- **Timestamps (mecanismo corregido por el panel):** un único `QuerySet` de timestamps con capacidad fija (`MAX_TIMESTAMP_PASSES = 8` → 16 queries; los passes excedentes no reciben timestamps y se cuentan en `timestamp_overflow`). Dos clases de buffer: uno de **resolve** (`QUERY_RESOLVE | COPY_SRC`) y un **ring de 3 de staging** (`COPY_DST | MAP_READ`) — la validación de wgpu prohíbe combinar `MAP_READ` con `QUERY_RESOLVE` en un mismo buffer. En `finish()`: `resolve_query_set` + `copy_buffer_to_buffer` a un staging libre dentro del mismo encoder, submit, y `map_async` (jamás `map_sync`: bloquea siempre). En frames siguientes se sondea el **estado del promise** devuelto por `map_async` (hallazgo de implementación: el PollThread de wgpu-py dispara el callback C en segundo plano, pero el handler que materializa `map_state="mapped"` solo corre al *resolver* el promise — sin event loop nadie lo programa): si el promise ya no está `pending`, `sync_wait()` resuelve instantáneamente sin esperar → `read_mapped` + `unmap` + publicar `GpuTimings`; si sigue `pending` → se salta, cero stalls. Conversión ticks→ms con `wgpuQueueGetTimestampPeriod` vía el ffi de wgpu-py (poke privado asumido por L0, mismo estatus que `GPUCanvasContext`), cacheado; test valida las unidades contra tiempo de pared. Sin feature `TIMESTAMP_QUERY`: timings vacíos.
- **Puntos de medición del criterio de la fase:** el presupuesto de 1,5 ms es **encode+submit** (desde después del acquire hasta antes del present). `acquire_wait_ms` y `present_wait_ms` se reportan aparte en stats: son esperas de driver/vsync, no CPU Python del motor.
- **Contrato del hot path:** cada método de pass es exactamente `self._native.método(args pre-resueltos)` + `contador += 1`. Los recursos exponen su nativo como atributo slot plano resuelto en creación. Sin dicts por llamada, sin traducciones, sin guardas condicionales en release. Verificado por microbench (`benchmarks/s4_rhi_overhead.py`, objetivo ≤0,5 µs de overhead sobre wgpu desnudo).
- **Presupuesto de passes:** con 141 µs de coste fijo por pass+submit medidos en Fase 1, v1 asume ≤3–4 passes por frame en la máquina de referencia; `passes` está en stats para vigilarlo.
- **Depth:** v1 solo `depth32float` (usage `RENDER_TARGET`); el resize del depth es del dueño (la demo lo recrea en `on_resize`).
- **`begin_frame()` devuelve `None` al estar minimizado**; `frame.backbuffer` se adquiere perezosamente — un frame 100 % offscreen no toca el swapchain y `finish()` no presenta.
- **Errores:** descriptores inválidos lanzan `RhiValidationError` antes de tocar wgpu (strides vs formatos, locations/slots duplicados, entries vs layout, alineaciones: tamaños y offsets múltiplos de 4, labels de pass duplicados); errores de driver/naga se propagan envueltos con el label del recurso.
- **Formato de superficie:** `ctx.surface_format`; los pipelines que van a pantalla lo usan (no se adivina).
- **Descriptores `kw_only=True`:** añadir campos jamás rompe call sites (lección del juez de evolución para el futuro backend SDL3, que exigirá shader blob alternativo como campo aditivo).

## Riesgos conocidos

- El interning de BGL por valor del desc garantiza compatibilidad pipeline↔bind group a nivel de driver (mismo desc ⇒ mismo objeto nativo); un desc *semánticamente* compatible pero desigual crea otro BGL — documentado: la igualdad estructural del desc es el contrato.
- `read_texture` es bloqueante por diseño (herramienta de test, prohibido en frame loop, grep-able) y limitado a formatos de color: el readback de depth exige aspecto depth-only que wgpu-py 0.31 no expone.
- El coste Python de `set_*`/`draw` se paga por llamada; con instancing el número de llamadas por frame es O(10). Si un usuario emite 10⁴ draws o 10⁴ `write_buffer` pequeños, `calls`/`buffer_writes` lo delatan — la API no lo esconde.
- La resolución de timings tiene latencia de 1–3 frames (ring de staging): es un profiler, no un contador en tiempo real; `GpuTimings.frame_index` explicita a qué frame pertenece.
