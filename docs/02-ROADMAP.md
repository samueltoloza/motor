# Roadmap Maestro

**Estado:** Propuesta — pendiente de ratificación
**Fecha:** 2026-07-25

Reglas: ninguna fase se abre sin cerrar la anterior; los criterios de salida son medibles y se documentan con números reales, no estimaciones. Cada fase termina con una demo ejecutable y una revisión crítica escrita. Las duraciones son orientativas para un ritmo sostenido, no compromisos.

---

## Fase 0 — Fundación estratégica ✅ (esta fase)

Investigación verificada (runtime 3.14, stack GPU, ECS, precedentes) con revisión adversarial; Constitución; arquitectura global; este roadmap; ADRs 0001–0006.

**Criterio de salida:** ratificación por el propietario del proyecto de la Constitución y los ADRs. **Único punto pendiente.**

## Fase 1 — Verdad empírica y esqueleto del Core

La investigación dejó incertidumbres declaradas que son *deuda de verificación*: ningún número de la Constitución §4 se considera válido hasta medirlo en la máquina objetivo.

Entregables:

1. **Workspace profesional:** repo git, `pyproject.toml` (paquete `engine` con namespaces por capa), lockfile con pins exactos (CPython ≥3.14.5, wgpu-py, glfw, numpy), pytest + benchmark harness (pyperf), CI local que ejecute también el build `3.14t` (solo informativo), linting/typing estricto (ruff + pyright/mypy).
2. **Spike S1 — techo del intérprete:** microbenchmark del bucle por-entidad (transform+física simple idiomática) → entidades/4 ms reales en la máquina objetivo, con y sin `PYTHON_JIT=1`.
3. **Spike S2 — coste de la API gráfica:** medir µs por llamada real de wgpu-py (no FFI teórico); verificar exposición efectiva desde Python de `multi_draw_indirect`, `binding_array`, immediates/push constants, timestamp queries y el estado del feature bit de mesh shading (wgpu ≥v28 lo tiene experimental en Rust; su mapeo en wgpu-py está sin confirmar).
4. **Spike S3 — camino de datos:** columna numpy → `write_buffer` (una copia) vs mapped buffer `copy=False`; overhead fijo por llamada numpy y umbral escalar-vs-vectorizado por tamaño de tabla.
5. **Core L1 mínimo:** app lifecycle, logging estructurado, config, tiempo/clock de frame, event bus, registro de plugins.
6. **L0 mínimo:** ventana glfw + surface wgpu + clear screen a través de una RHI v0 (tipos propios, sin fugas de tipos wgpu).

**Criterios de salida:** tabla de números reales que confirme o corrija la Constitución §4 (si el techo escalar real es <1.000 entidades, la norma «todo sistema caliente es vectorizado» pasa de recomendación a obligación); ventana con clear a 60 fps estables con p99 medido; CI verde en ambos builds.

## Fase 2 — RHI v1 y primer render ✅ (cerrada 2026-07-25 · [informe](fase2-informe.md))

Buffers, texturas, samplers, pipelines, bind groups, render passes; shaders WGSL con reflexión declarativa (bind layouts como datos, independientes del lenguaje); attachments como descriptores con backbuffer perezoso; timestamps de GPU sin stalls; stats por frame. Render bundles quedaron fuera con datos (S2: solo ~30 % de mejora) hasta el render graph.

**Criterios de salida cumplidos:** 50.000 instancias con 1,33 ms de CPU de render (encode+submit, presupuesto 1,5 ms) y 100.000 a 60 fps con máquina fría; 18 llamadas RHI/frame constantes en `RhiFrameStats`; cero tipos wgpu fuera de L0 por test estático. Proceso: diseño juzgado por panel antes de implementar; revisión adversarial final con 10 hallazgos corregidos.

## Fase 3 — ECS v1 ✅ (cerrada 2026-07-26 · [informe](fase3-informe.md))

Arquetipos con columnas numpy, entity index con generaciones saturantes, swap-remove, command buffers diferidos, API dual `world.query()` (vistas numpy) / `world.iter()` (materializada), caché de matching compartida, change detection por versión de (tabla, componente), filtrado por tags, modo debug con vistas read-only.

**Criterio de salida:** el escenario (10⁵ vectorizadas + 5·10³ escalares, 1.000 frames sostenidos) corre en **p50 1,27–1,79 ms** según estado térmico, contra un presupuesto de 1,5 ms — cumplido en frío, rozado en caliente. El sobrecoste de la abstracción ECS frente al mismo cálculo escrito a mano con numpy, medido de forma pareada, es **+7 % vectorizado y +25 % escalar**. Suite de semántica estructural (44 tests) verde.

### Enmienda metodológica (aplica a todas las fases futuras)

El criterio original («p99 ≤ 3,0 ms») resultó **no falsable en esta máquina** y el primer intento de rescatarlo — un control ejecutado en otro proceso — resultó **inválido**: llegó a mostrar el ECS como más rápido que su propio control, que hace estrictamente menos trabajo. La causa es la deriva térmica de un portátil pasivo, que entre dos ejecuciones supera al efecto medido.

Norma del proyecto (detalle en [Constitución §4](00-CONSTITUCION.md)): presupuestos absolutos sobre la **mediana con estado térmico declarado**; todo overhead medido **pareado en el mismo proceso, alternando muestra a muestra**; y **dispersión siempre publicada** — sin ella no hay medición.

## Fase 4 — Frame loop integrado y job system ✅ (cerrada 2026-07-26 · [informe](fase4-informe.md))

Scheduler declarativo por read/write sets con etapas y ejecutores intercambiables (secuencial determinista como contrato, ThreadPool experimental), extracción ECS→GPU de una escritura por tabla, `Engine` como raíz de composición con orden de arranque normativo, timers de fase y escalera de GC, modos dev/perf.

**Criterios de salida:** escena de 10⁵ entidades simuladas por sistemas ECS reales y renderizadas, con las tres partidas de §4 medidas por separado sobre la mediana en frío. **Resultado: el presupuesto de CPU se cumple con holgura headless (1,07 ms de 6); con la GPU integrada dibujando, la contención de memoria multiplica la simulación por ~4 y el conjunto queda al límite.** Ver la enmienda de abajo.

### Enmienda: la contención CPU/GPU integrada invalida las partidas independientes

La misma simulación mide **1,07 ms sin GPU y ~4,5 ms con la GPU rasterizando** — en una iGPU, CPU y GPU comparten bus de memoria. Las tres partidas de Constitución §4 (ECS / render / resto) **no son independientes en esta clase de máquina**.

Norma desde ahora: **el presupuesto de CPU se valida headless** (`--headless` en las demos, sin GPU compitiendo) y el conjunto se mide aparte declarando el tipo de GPU. Un presupuesto de CPU medido con una iGPU trabajando mide la plataforma, no el motor — el mismo error que la Fase 3 corrigió con el p99.

## Fase 5 — Assets e iteración

Asset system v1: UUIDs, base de datos, grafo de dependencias, importación (glTF primero), cache, hot reload de assets y de código de gameplay; IOThread asyncio con TaskGroup y colas acotadas con prioridades; primer importador de texturas con streaming básico.

**Criterios de salida:** editar un asset o un sistema de gameplay y verlo en el juego corriendo sin reiniciar, <1 s; carga de escena sin bloquear el frame (medido).

## Fase 6 — Vertical slice: simulación con IA por-entidad

El juego-prueba que tensiona exactamente el punto débil demostrado: colony sim / estrategia con miles de agentes con decisiones (time-slicing de IA, LOD de simulación, utility AI vectorizada por lotes como patrones de primera clase del motor, no hacks del juego).

**Criterios de salida:** slice jugable con presupuesto completo en p99 publicado; separación motor/juego auditada (el juego solo usa API pública); primer release público instalable (`pip install`).

## Fase 7+ — Expansión por plugins (orden según lo que el slice demande)

Física 2D/3D propia (broad/narrow phase vectorizados), audio espacial, animación + graph, partículas GPU-driven, UI, render avanzado (Forward+/clustered, sombras, PBR/IBL, post-proceso), networking, editor (el editor llega **después** de que el runtime demuestre su presupuesto: un editor sobre un runtime sin validar es el modo de muerte clásico), visual scripting, terrain.

Cada subsistema abre con su propio ADR y cierra con benchmarks contra los presupuestos de la Constitución.

---

## Registro de riesgos vivos

| Riesgo | Mitigación estructural |
|---|---|
| Scope infinito sin usuarios (asesino nº1 de motores hobby) | Vertical slice en Fase 6, releases tempranas, cada subsistema justificado por el slice |
| wgpu-py pre-1.0 rompe API o se estanca | RHI aísla todo en L0; pins exactos; plan B identificado (SDL3 GPU) sin implementar |
| Techo de rendimiento real < presupuesto | Fase 1 lo mide antes de construir encima; escalada Nivel C (Cython→Rust) solo con perfilador |
| Free-threading nunca llega a ser viable en el stack | Nada depende de él; scheduler degrada a secuencial |
| Bus factor = 1 | Documentación exhaustiva desde Fase 0, ADRs, releases públicas, motor componible |
