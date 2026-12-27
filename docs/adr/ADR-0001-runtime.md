# ADR-0001 — Runtime: CPython ≥3.14.5 estándar, GC gestionado, free-threading como upside

**Estado:** Propuesto · **Fecha:** 2026-07-25

## Contexto

El proyecto exige Python 3.14 exclusivamente y rendimiento prioritario. Python 3.14 ofrece: build free-threaded oficialmente soportado (PEP 779), subinterpretadores en stdlib (PEP 734, `concurrent.interpreters`), JIT experimental, y (en 3.14.0) un GC incremental. Hay que decidir sobre qué variante del runtime se funda el motor.

## Decisión

1. **Base: CPython 3.14.x estándar (con GIL), instalador oficial MSVC, fijado a `>=3.14.5`.**
2. **Free-threading (`3.14t`): no es fundamento.** Se valida en CI desde el día 1; el diseño evita estado global mutable para que la migración sea barata; ningún sistema depende de él.
3. **Subinterpretadores: vetados como infraestructura central.** Nicho opcional: workers 100 % puro-Python (parsing, sandbox de scripting) vía `memoryview`/`Queue`.
4. **JIT (`PYTHON_JIT=1`) y tail-call interpreter: upside futuro.** Se benchmarkean, jamás se asumen.
5. **GC gestionado manualmente** (detallado en Constitución §6): `gc.freeze()` tras la carga, `gc.disable()` en gameplay, `collect(0)` en puntos seguros, disciplina anti-ciclos, todo opt-in por configuración.
6. **asyncio confinado a un IOThread dedicado** con `TaskGroup` (assets, red, telemetría, watchers). El frame loop usa scheduler propio determinista; las corrutinas de gameplay multi-frame usan generadores, no asyncio.

## Justificación

- **Free-threading:** PEP 779 lo declara soportado *para CPython*, no para el ecosistema. Penalización single-thread ~5–10 % (techo 15 % en PEP 779; +15–20 % de memoria) que un motor mayormente single-thread pagaría cada frame sin cobrar el paralelismo todavía; wheels `cp314t` incompletos en el ecosistema; thread-safety de wgpu-py/glfw bajo free-threading no declarada; el soporte free-threaded de numpy es oficialmente experimental. Diseñar «como si no hubiera GIL» captura la opción de futuro sin pagar el riesgo hoy.
- **Subinterpretadores:** numpy no carga en ellos (`numpy._core._multiarray_umath does not support loading in subinterpreters`; numpy#24755, #27192) y `InterpreterPoolExecutor` lanza `NotShareableError` con arrays (cpython#143280). No es un bug pendiente: no está en el roadmap de NumPy. Eso elimina el caso de uso estrella (asset pipeline paralelo) — sería fundar el motor sobre una vía muerta.
- **JIT/tail-call:** el JIT viene desactivado en el instalador de Windows y es explícitamente experimental; el tail-call requiere Clang 19+ (`musttail`) y los binarios oficiales de Windows son MSVC — la mejora (~15 % estimado por el core team) llegaría con 3.15 y depende de una MSVC experimental. Nada de esto puede sostener un presupuesto de frame.
- **GC:** dato crítico verificado — **el GC incremental de 3.14.0 fue revertido en 3.14.5** (mayo 2026) por un umbral que podía volverse negativo y acumulaba ciclos sin recolectar disparando la memoria (análisis de Tim Peters; reintento hacia 3.16). Por eso: (a) se prohíben 3.14.0–3.14.4, (b) no se delega la latencia al GC del lenguaje. Con `gc.disable()`, el refcounting sigue liberando el ~95 % de la basura si el código evita ciclos; `gc.freeze()` inmuniza el arranque.
- **asyncio:** cooperativo y sin latencia acotada — incompatible con 16,6 ms deterministas; perfecto para IO con cancelación estructurada (cancelar todas las cargas de un nivel abandonado en un scope).

## Alternativas descartadas

- **3.14t como base hoy:** riesgo de data races en extensiones no auditadas + impuesto single-thread sin contrapartida actual.
- **multiprocessing para el job system:** serialización/copias y latencia incompatibles con el frame.
- **PyPy / compilar CPython propio con tail-call:** fuera del mandato «3.14 oficial»; fricción de ABI/toolchain.
- **Frame loop sobre asyncio:** jitter, sin orden/presupuesto por sistema, hostil al profiling.

## Riesgos y mitigaciones

- Ciclos creados en gameplay con `gc.disable()` = leaks hasta el próximo collect → modo debug con auditoría de ciclos por frame.
- Una dependencia que nunca publique wheels free-threaded bloquearía la migración → todas las deps nativas viven tras interfaces sustituibles (L0).
- `gc.freeze()` sube RSS permanente → se aplica solo en modo rendimiento (ADR-0006).

## Deuda de verificación (Fase 1)

- Medir en la máquina objetivo: coste real del bucle por-entidad, efecto real de `PYTHON_JIT=1`, p99 con la política GC activa.
- Comprobar wheels `cp314t` de numpy/wgpu-py/glfw en CI (informativo).

## Seguimiento en la fase 37c

La [comprobación de compatibilidad](../fase37c-informe.md) usa un grupo
aislado del lock y CPython 3.14t de la serie admitida. Verifica el GIL
al arrancar, tras cada importación, dentro del frame y al detenerse.
El trabajo independiente de Windows conserva el carácter informativo
de esta prueba. La base normativa sigue siendo CPython estándar.
