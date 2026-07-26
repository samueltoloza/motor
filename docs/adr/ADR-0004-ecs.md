# ADR-0004 — ECS: arquetipos sin chunks con columnas numpy SoA y API de queries dual

**Estado:** Aceptado · **Fecha:** 2026-07-25 · **Enmienda 2026-07-26:** la decisión 6 («componentes-tag como bitmasks fuera de tablas») se sustituye por **tags en la firma del arquetipo** (estilo Flecs/Bevy): `add/remove` de tag es una mudanza de arquetipo, apta para estados de baja frecuencia; el churn alto usa campos booleanos o columnas de validez. Motivo: el bitmask externo rompía la semántica de queries por firma y duplicaba el matching; el coste de mudanza queda vigilado por benchmark de churn. Detalle en docs/design/ecs-v1.md (panel de Fase 3).

## Contexto

El proyecto exige un ECS de arquetipos data-oriented inspirado en Unity DOTS/Bevy/EnTT/Flecs. Pero la premisa física de esos diseños (cache lines, SIMD, monomorfización) no existe en CPython: cada float boxeado pesa ≥32 bytes (24 + puntero) disperso en el heap, y el coste dominante es el **bytecode por operación (~decenas de ns)**, no los cache misses (~ns). Un «SoA con listas de Python» es SoA lógico, no físico. El filtro de diseño correcto es: ¿esta optimización ataca cache misses/codegen (irrelevante aquí) o ataca *número de operaciones interpretadas por frame* (oro puro)?

## Decisión

1. **Almacenamiento columnar: numpy** como backend canónico (arrays planos float32/int32 por campo). `array.array`+`memoryview` solo como fallback stdlib en herramientas/tests.
2. **Arquetipos sin chunks:** una tabla por firma (`frozenset[ComponentId] → Table`); cada tabla = columnas numpy contiguas con capacity y crecimiento geométrico ×2; borrado por swap-remove; entity index denso (arrays paralelos `entity → (archetype, row)`) con **generaciones**; **command buffers** que difieren todo cambio estructural al fin de la etapa.
3. **API de queries dual y explícita:**
   - `world.columns(Pos, Vel)` → vistas numpy por arquetipo (slices `[:count]` sin copia) para sistemas vectorizados — la única ruta que alcanza 10⁵+ entidades.
   - `world.iter(Pos, Vel)` → proxies ligeros (`__slots__`) entidad-por-entidad, **solo** para gameplay frío. `world.iter` en sistemas del núcleo es un smell auditable por grep.
   - Firmas de query compiladas y cacheadas (lista de tablas coincidentes; invalidación al crear arquetipos).
4. **Change detection gruesa:** un contador de versión por (tabla, componente), incrementado al escribir — permite a un sistema saltarse tablas enteras no tocadas (elimina llamadas numpy completas). No change detection por entidad.
5. **Reglas de vida útil:** las vistas numpy mueren al terminar el sistema (tras swap-remove/realloc apuntan a memoria reciclada). Modo debug: vistas read-only (`writeable=False`) fuera de la fase de escritura declarada. **Prohibido `dtype=object`** en columnas.
6. **Componentes-tag como bitmasks** fuera de tablas, para no fragmentar arquetipos.

## Justificación

- **Comparativa de almacenamiento real:** lista de PyObject — 32+ B/float dispersos, cero vectorización, el GC rastrea cada objeto. `array.array` — compacto y buffer protocol, pero sin matemática vectorizada: iterar boxea igual que una lista. `bytearray`+`struct` — el peor coste por elemento. numpy — compacto (4 B/float32), SIMD en C, slicing sin copia, y **exactamente lo que consume la RHI** (`write_buffer` acepta buffer protocol con datos contiguos). El acceso por-elemento a numpy es el más caro de todos — aceptable porque el diseño lo prohíbe en hot paths.
- **Sin chunks:** los chunks de 16 KB de DOTS alinean con caché y paralelizan intra-sistema — capas que Python no controla. Aquí solo fragmentarían las vistas y añadirían bucles. Una columna contigua por arquetipo **maximiza el tamaño de cada llamada vectorizada**, que es lo que amortiza el overhead fijo (~µs) por llamada numpy.
- **Arquetipos > sparse sets:** la moneda de Python es «operaciones interpretadas por frame». Los arquetipos entregan columnas enteras listas para vectorizar; el sparse set obliga a gather por entidad (bucle interpretado o fancy-indexing con copia).
- **Presupuesto honesto (razonado, no benchmark):** update por-entidad idiomático ≈ 100–300 bytecodes × 10–30 ns ⇒ con 4 ms: ~10³–10⁴ entidades escalares. Vectorizado, `pos += vel*dt` sobre float32 procesa 10⁸–10⁹ elem/s en C; el límite pasa a ser la suma de overheads fijos de las decenas-cientos de llamadas numpy por frame ⇒ 10⁵–10⁶ elementos. De ahí la API dual: prometer «millones como DOTS» sería falso (DOTS lo logra con Burst/SIMD/jobs).
- **Qué se traslada de los ECS de referencia y qué no:** SÍ — query caching, scheduling por read/write sets, command buffers, entity generations, dirty-versioning grueso (todos reducen operaciones interpretadas). NO — chunks y Burst-codegen (atacan hardware que Python no ve), sparse-set-per-component, relaciones estilo Flecs en v1 (explosionan arquetipos → columnas pequeñas → numpy desamortizado), change detection por entidad (un write extra por acceso duplica el hot path).

## Alternativas descartadas

- `dict[Entity] → Component` pythónico clásico: máximo boxeo, máximo GC.
- Tabla única global con máscaras por entidad: filtrado por entidad, anti-vectorización.
- ECS reactivo/por eventos como núcleo: el dispatch por evento cuesta más que iterar la columna.
- Copiar Bevy 1:1: sus capas de abstracción asumen monomorfización de coste cero; en Python cada capa es dispatch interpretado — la versión Python debe ser más plana.

## Riesgos y mitigaciones

- **Fragmentación de arquetipos** (más dañina que en C++: columnas pequeñas no amortizan numpy) → métrica «entidades por arquetipo» en el profiler; tags como bitmask; umbral por tamaño de tabla para elegir ruta vectorizada vs bucle escalar (con <100 filas un bucle Python puede ganar a numpy).
- **Mudanza de arquetipo cara** (copia fila entre tablas) → command buffers agrupan; componentes opcionales vía columna de validez donde el churn sea alto.
- **Vistas colgantes** → norma de vida útil + modo debug read-only.
- **Swap-remove invalida orden** → ningún sistema puede asumir orden estable de filas (documentado en el contrato de la API).

## Deuda de verificación (Fase 1, spikes S1/S3)

- Techo escalar y vectorizado reales en la máquina objetivo; si el escalar real es <1.000, «todo sistema caliente es vectorizado» pasa de recomendación a norma.
- Overhead fijo real por llamada numpy y calibración del umbral escalar-vs-vectorizado.
