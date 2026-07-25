# ADR-0003 — Stack gráfico: wgpu-py tras una RHI de tres niveles; arquitectura GPU-driven

**Estado:** Propuesto · **Fecha:** 2026-07-25

## Contexto

El motor exige una RHI que abstraiga OpenGL/Vulkan/DX12/Metal/WebGPU, render graph, y soporte para técnicas modernas. Hay que elegir el primer backend real, la capa de ventana, el lenguaje de shaders y — lo más determinante — la arquitectura de emisión de comandos compatible con el coste por llamada de Python.

## Decisión

1. **wgpu-py (WebGPU vía wgpu-native/Rust) como primer y único backend durante 1–2 años**, siempre detrás de la RHI propia. Ningún tipo de `wgpu` sale de L0. Versiones con pin exacto. Plan B identificado sin implementar: SDL3 GPU API.
2. **glfw (pyGLFW) para ventana e input** en escritorio. SDL3 entra más adelante solo para lo que glfw no cubre (gamepad avanzado, haptics).
3. **Shaders: WGSL como lenguaje canónico hoy** (naga, embebido en wgpu-native, valida y traduce a SPIR-V/HLSL/MSL sin toolchain externo). **Slang (vía slangpy) como lenguaje de autoría del futuro material system.** La reflexión de la RHI (bind group layouts, vertex layouts) se define como **datos declarativos independientes del lenguaje** desde el día 1, para que esa migración no toque al resto del motor.
4. **RHI de tres niveles:** (a) *core* — semántica WebGPU estándar; (b) *feature bits* consultables — immediates/push constants, multi_draw_indirect, binding_array/bindless, timestamp queries, **mesh shading (bit reservado: wgpu lo expone como `EXPERIMENTAL_MESH_SHADER` desde v28; su mapeo en wgpu-py está pendiente de verificación)**; (c) *escape hatch* — handle nativo opaco por recurso, accesible solo desde render graph y módulos de features, jamás desde gameplay.
5. **Arquitectura GPU-driven con presupuesto duro de llamadas por frame (centenares).** La arquitectura mínima garantizada — confirmada en changelog de wgpu-py — es: instancing agresivo + render bundles pre-grabados re-emitidos O(1) + escritura de buffers en bloque desde columnas numpy. Las extensiones (multi-draw indirect, bindless, culling en compute) son rutas mejoradas activadas por feature bits tras el spike de verificación de Fase 1. La RHI **no expone** `draw(mesh)` como primitiva de uso masivo.

## Justificación

- **wgpu-py:** único binding Python con acceso moderno multi-API real (Vulkan/DX12/Metal), mantenimiento activo verificado (v0.31.x en 2026, tracking wgpu-native v27–v29), validación integrada, compute shaders, render bundles, timestamp queries (base del GPU profiler), y extensiones nativas fuera de la spec (immediates ≥128 bytes, multi-draw indirect). El modelo command-encoder de WebGPU ya agrupa trabajo en pocas llamadas gruesas — exactamente lo que Python necesita.
- **El aritmético que manda:** el coste relevante no es el FFI crudo (~0,1–1,5 µs según cffi/ctypes) sino la llamada completa de la API wgpu-py (wrapper + structs + validación, orden de µs). Con miles de draws × varias llamadas cada uno, la CPU Python consumiría el frame entero antes de que la GPU haga nada. Conclusión estructural: **la GPU decide qué dibuja la GPU** (culling y construcción de listas de draw migran a compute), y Python emite un número pequeño y estable de comandos gruesos. *(Corrección de la revisión adversarial: el cálculo original inflaba el coste FFI; el spike S2 de Fase 1 lo mide de verdad — con 0,3 µs reales el umbral de dolor sube ~5-10×, pero la conclusión arquitectónica no cambia.)*
- **Copias:** `queue.write_buffer` toma snapshot — **no existe zero-copy por esa vía**. La meta normativa es «exactamente una copia controlada por frame» (sin `tolist`, `astype`, ni concatenaciones en el camino), evaluando mapped buffers `copy=False` para los streams más pesados. *(Corrección adversarial sobre la afirmación original de «cero copias».)*
- **¿WebGPU como techo?** Análisis honesto: la spec no tiene mesh shaders ni bindless completo ni ray tracing (extensión experimental en wgpu). Pero la forma de no cerrarse puertas no es evitar WebGPU sino **abstraer al nivel correcto**: la RHI modela intenciones (passes, recursos transientes, dependencias, parámetros reflejados), no calca la API. WebGPU es un subconjunto disciplinado de Vulkan/DX12: si un día el perfilador justifica un backend nativo, los conceptos mapean limpio.
- **glfw:** wheels con DLL incluida, API mínima y estable, ruta canónica de integración con wgpu-py (HWND→surface). Superficie pequeña = menos FFI y menos bugs.

## Alternativas descartadas

- **PyOpenGL:** una llamada FFI por cambio de estado (el peor caso posible), sin compute portable, API congelada en macOS.
- **moderngl:** excelente ergonomía pero techo OpenGL — sin DX12/Vulkan/Metal, sin render bundles ni timestamps portables. Referencia de diseño, no base.
- **Bindings Vulkan (realitix) / kompute:** mantenimiento débil; una llamada Python por `vkCmd*` explota justo donde Vulkan exige miles de llamadas; kompute es solo compute.
- **PySDL3 GPU:** prometedor, pero beta (0.9.x), ctypes puro, descarga binarios en el primer arranque. Queda como candidato a segundo backend — lo que además forzará honestidad en la RHI.
- **RHI calcada de Vulkan «para no perder nada»:** ×10 llamadas FFI y complejidad sin backend que lo aproveche desde Python.
- **Implementar dos backends desde el inicio:** duplica trabajo antes de tener un frame en pantalla.

## Riesgos y mitigaciones

- wgpu-py es pre-1.0 con breaking changes documentados (push_constants→immediates) y comunidad pequeña (pygfx); es a la vez la dependencia más crítica y la menos madura → pin exacto, RHI absorbe renombres, plan B identificado. Es la conversión de un riesgo existencial en un riesgo de coste.
- Extensiones nativas no-spec no corren en navegador → irrelevante hoy (Windows es la plataforma); cada uso queda detrás de un feature bit con fallback.
- Los render bundles no heredan estado del pass → el diseño del render graph lo contempla desde v0.
- Toda RHI diseñada contra un solo backend acaba pareciéndose a él → mitigación parcial: modelar intenciones, revisar contra la API de SDL3 GPU al diseñar interfaces.

## Deuda de verificación (Fase 1, spike S2)

- µs reales por llamada wgpu-py en la máquina objetivo.
- Exposición efectiva desde Python de: multi_draw_indirect, binding_array, immediates, timestamps, mesh shading experimental.
- Compatibilidad wgpu-py con CPython 3.14 estándar (declara «3.11+»; casi seguro, sin CI público citado) y con `3.14t` (cffi bajo free-threading sin declaración explícita).
