# Constitución del Proyecto

**Estado:** Propuesta — pendiente de ratificación
**Fecha:** 2026-07-25
**Autoridad:** Este es el documento normativo supremo del proyecto. Ante conflicto entre documentos, la Constitución prevalece. Los [ADRs](adr/) contienen la justificación técnica de cada norma; este documento contiene las normas.

---

## 1. Misión y posicionamiento

Construir el motor de videojuegos más avanzado posible sobre Python 3.14, con calidad industrial, arquitectura modular comparable conceptualmente a Unreal Engine, y preparado para evolucionar durante años.

**Nicho competitivo declarado:** el motor de **iteración más rápida del mundo** para juegos de sistemas y simulación en PC (estrategia, colony sims, roguelikes, herramientas interactivas, visualización). Ventajas estructurales que Unreal/Unity no pueden copiar:

- Scripting = lenguaje del motor. Sin frontera C++/Blueprint ni dominio C#/nativo.
- Hot reload total del gameplay **y del motor mismo**.
- REPL e introspección completa dentro del juego en ejecución.
- Tests con pytest; asset pipeline con el ecosistema PyData completo.
- Extensibilidad estilo addons de Blender.

**Renuncias explícitas** (no negociables sin enmienda constitucional):

- AAA fotorrealista y mundos abiertos con streaming masivo.
- Consolas (CPython requiere ports propietarios y acuerdos con platform holders; barrera económica/legal fuera de alcance).
- Competitivos de alta frecuencia (240 Hz).

El rival real es Godot, no Unreal. Se compite en iteración, introspección y tooling; jamás en fillrate.

## 2. Política de frontera nativa (norma suprema de dependencias)

La regla original «solo Python puro hasta que el perfilador demuestre lo contrario» se formaliza en **tres niveles**. Justificación completa en [ADR-0002](adr/ADR-0002-frontera-nativa.md).

| Nivel | Qué es | Regla |
|---|---|---|
| **A — Frontera de plataforma** | Bindings inevitables con hardware/OS | Permitidos sin perfilador, pero **siempre aislados tras interfaces propias del motor** (RHI, Platform, AudioDevice). |
| **B — Lenguaje de datos** | numpy como sustrato columnar/vectorial | Permitido **solo en uso vectorizado por lotes**. Prohibido el acceso elemento-a-elemento en hot paths (numpy escalar es más lento que Python puro). |
| **C — Nativo first-party** | C/C++/Rust propio, **Cython, mypyc, numba** | **Permitido cuando el banco demuestre que Python es el cuello de botella** ([enmienda 1 del ADR-0002](adr/ADR-0002-frontera-nativa.md), 2026-08-08; antes: prohibido por defecto). Sigue exigiendo: (1) perfilado sobre **presupuesto de frame real**, con dispersión y estado térmico, que descarte rediseño algorítmico y vectorización; (2) **fallback Python puro mantenido como referencia y test**, que es lo que hace falsable al módulo nativo. La **GPU compute deja de ser precondición** y pasa a ser una alternativa a comparar con números de las dos vías. Cython/mypyc siguen siendo el primer escalón recomendado. |

**Lista blanca del Nivel A (cerrada; ampliarla exige enmienda a este documento):**

1. `wgpu-py` — acceso GPU (WebGPU vía wgpu-native).
2. `glfw` (pyGLFW) — ventana e input en escritorio.
3. `numpy` — almacenamiento columnar y matemática vectorizada (Nivel B en su uso).
4. `sounddevice` — dispositivo de audio (PortAudio). **Fijado en [ADR-0007](adr/ADR-0007-audio.md)**: la rueda es `py3-none-win_amd64`, pura de Python con la DLL dentro, así que no ata el motor al ABI de CPython — a diferencia de `miniaudio`, que resuelve a `cp314-cp314`.

5. `cryptography` — enmienda de Fase 35. Primitivas estándar de canal seguro
   aisladas tras `engine.net.SecureLink`, sin exponer la biblioteca a los juegos.
   Véase [ADR-0019](adr/ADR-0019-plataforma.md).

6. `soundfile` y libsndfile para Ogg Vorbis y Opus en engine.audio.
7. `lupa` y `wasmtime` para ejecutar Lua y WebAssembly en engine.scripting.
8. `Babel` como datos lingüísticos y reglas CLDR en engine.i18n.

Enmienda de fase 37. Los códecs, los intérpretes y los datos CLDR se admiten
como fronteras de interoperabilidad. Se cargan al usar cada API. Cada instancia
pertenece a su hilo de ejecución y los juegos no dependen de sus tipos.
Véanse ADR-0023, ADR-0024 y ADR-0025.

Criterios de admisión que toda entrada cumple: es frontera hardware/OS o primitiva de datos estándar del ecosistema; publica wheels binarios oficiales para Windows; suelta el GIL en operaciones largas o documenta su thread-safety; es sustituible detrás de una interfaz del motor.

## 3. Runtime normativo

Justificación en [ADR-0001](adr/ADR-0001-runtime.md).

- **CPython 3.14.x estándar (con GIL), fijado a `>=3.14.5`.** Las versiones 3.14.0–3.14.4 están **prohibidas**: su GC incremental fue revertido en 3.14.5 por un bug de acumulación de ciclos y crecimiento de memoria residente.
- El build free-threaded (`3.14t`) **no es fundamento, es upside**: se valida en CI desde el día 1, pero ningún sistema puede depender de él. Cifras normativas para cualquier análisis: penalización single-thread ~5–10 % (techo de aceptación 15 % según PEP 779), +15–20 % de memoria.
- **Subinterpretadores: vetados como columna vertebral.** numpy no carga en subinterpretadores (numpy#24755, cpython#143280) y no está en su roadmap. Solo admisibles para workers 100 % puro-Python con comunicación por `memoryview`/`Queue`.
- **JIT y tail-call: upside gratuito, nunca supuesto de diseño.** El JIT viene desactivado en el instalador de Windows; el intérprete tail-call no existe en los binarios MSVC de 3.14.
- **asyncio confinado a un IOThread dedicado** (assets, red, telemetría, watchers) con `TaskGroup`. Prohibido en el frame loop.

## 4. Presupuestos de rendimiento (normativos, medidos en p99)

Presupuesto jerárquico único — resuelve la contradicción detectada en la investigación entre presupuestos parciales. Objetivo: 60 fps = 16,6 ms/frame.

| Partida | Presupuesto p99 |
|---|---|
| **Python total por frame** | **≤ 6,0 ms** |
| — ECS (iteración de sistemas) | ≤ 3,0 ms |
| — Render CPU (render graph + RHI + emisión) | ≤ 1,5 ms |
| — Gameplay, eventos, colas IOThread, resto | ≤ 1,5 ms |
| GPU + driver + presentación | resto del frame |

Presupuestos de escala (órdenes de magnitud razonados, **pendientes de validación empírica en Fase 1**):

- Entidades activas: **≥ 32.000 medido** (enmienda de Fase 11, ratificada por el director al abrir la Fase 13). El barrido M1 llegó a 32.000 con el frame al **18,7 %** del presupuesto y **no encontró el techo**: el número que se escribe es hasta dónde se midió, no hasta dónde se cree que llega. El «~5.000 entidades en Python puro» que decía esta línea era de la Fase 6b, cuando `asignar_objetivos` era el 56 % del frame y todo era Python; sigue siendo cierto **para lógica por-entidad en bucle de Python**, que es lo que aquella medida cubría, y por eso se conserva abajo en vez de borrarse. Citar el techo global sin la enmienda produce una escala autoimpuesta por una cita invertida — el error que el panel de la Fase 11 rechazó.
- Lógica por-entidad **en bucle de Python puro** (no vectorizada): techo de diseño **~5.000 entidades activas**. Es el número de la Fase 6b y solo aplica a ese patrón.
- Sistemas vectorizados (numpy SoA): **10⁵–10⁶ elementos**.
- Llamadas a la API gráfica por frame: **centenares, no decenas de miles** (arquitectura GPU-driven obligatoria).

Se mide p99, no promedio: las pausas de GC son el asesino de latencia específico de CPython y solo el percentil las captura.

**Metodología de medición obligatoria** (enmienda de Fase 3, aprendida a base de equivocarse). En esta clase de máquina — portátil de refrigeración pasiva — la deriva térmica entre dos ejecuciones supera al efecto que se quiere medir. Normas:

1. **Los presupuestos absolutos de la tabla se evalúan sobre la mediana**, con la máquina fría y el estado térmico declarado junto al número. Un p99 absoluto de una sola corrida mide el suelo de ruido de la plataforma, no el motor.
2. **Todo overhead se mide pareado**: mismo proceso, mismos datos, alternando las dos variantes muestra a muestra e invirtiendo el orden intra-par. Comparar dos procesos, o dos lotes consecutivos, es inválido — en Fase 3 el mismo experimento arrojó desde 8 % hasta 25 % según el lote, y una comparación entre procesos llegó a mostrar el subsistema medido como *más rápido* que su propio control.
3. **Una medición sin dispersión reportada no es una medición.** Se publican los cocientes por ronda; si no son estables (±pocos por ciento), la conclusión no se sostiene.
4. **El presupuesto de CPU se valida sin GPU compitiendo** (enmienda de Fase 4). En una GPU integrada, CPU y GPU comparten el bus de memoria: la misma simulación midió 1,07 ms headless y ~4,5 ms con la GPU rasterizando. Las partidas de la tabla de arriba **no son independientes** en esa clase de máquina, así que se validan headless y el conjunto se mide aparte declarando el tipo de GPU.

## 5. Reglas de código en hot paths

Prohibido en cualquier código que se ejecute por-frame o por-entidad:

- Dicts como registros; tuplas/listas temporales por iteración; formateo de strings; closures que capturan estado por frame.
- Acceso elemento-a-elemento a arrays numpy.
- Creación de ciclos de referencia (`weakref` para back-references padre-hijo); `__del__`.
- Locks en el hot path: la exclusión la garantiza el scheduler por construcción ([ADR-0005](adr/ADR-0005-concurrencia.md)).
- Copias no contabilizadas: el objetivo del camino CPU→GPU es **exactamente una copia controlada por frame** (`queue.write_buffer` toma snapshot; no existe zero-copy por esa vía — evaluar mapped buffers `copy=False` para los streams más pesados).

Obligatorio: `__slots__` / `dataclass(slots=True)` en estructuras calientes del núcleo (con la excepción del modo desarrollo, [ADR-0006](adr/ADR-0006-modos-ejecucion.md)); buffers preasignados y reutilizados; `struct.Struct` precompilado para serialización binaria.

## 5b. Idioma del código (normativa)

**Los identificadores del motor (`src/engine/**`) se escriben en INGLÉS.** Nombres
de módulo, clase, función, método, atributo, parámetro, constante y variable
local, más los identificadores dentro del WGSL y del C que el motor genera o
compila.

**Los comentarios, los docstrings y la documentación se escriben en ESPAÑOL.**
Los mensajes de error y de registro, también: los lee una persona, no un
compilador.

Fuera de `src/engine/**` —`tests/`, `benchmarks/`, `games/`, `scripts/`— el
idioma de los identificadores es libre; lo único que se exige es que un fichero
sea coherente consigo mismo.

Por qué se escribe aquí y no se deja al criterio de cada día: la regla es de
2026-08-07 y **la Fase 11 entera se escribió incumpliéndola** —siete subsistemas
y unos cuarenta identificadores— porque no estaba en ningún sitio que se
consultara al empezar un módulo. Corregirlo después costó un commit de
renombrado que tocó 38 ficheros y que rompió tres mensajes de error por el
camino.

**Al renombrar, se usa el tokenizador de Python y no expresiones regulares.** Un
`re.sub` sobre `rotar` también reescribe la palabra «rotar» dentro de un
comentario o de un mensaje; el tokenizador distingue un token `NAME` de una
cadena y de un comentario, y es la diferencia entre un renombrado y un
estropicio. Está medido en el commit de corrección de la Fase 11: la pasada con
regex dejó «no hay library nativa» en tres sitios.

**La regla tiene puerta**: `tests/test_idioma.py`. Es un **trinquete**, no un
muro: lleva la foto de los 268 identificadores castellanos que quedaban al
escribirla y falla si un módulo gana uno nuevo. Quitarlos siempre se puede; la
lista solo encoge. Existe porque esta regla se escribió, se incumplió durante
una fase entera, se corrigió con un commit de 38 ficheros **y se volvió a
incumplir en el commit siguiente**: una regla que se salta dos veces seguidas no
tiene un problema de memoria, tiene un problema de mecanismo.

**Deuda viva, declarada:** las Fases 3 y 7–10 conservan identificadores en
español en su API pública (`CollisionWorld(capacidad=, cota_pares=, pasadas=)`,
`PhysicsStats.pares_candidatos`, `SpatialGrid.inicio/orden/conteo`). No están
exentas de esta norma: están **pendientes**, y barrerlas es trabajo con su
propio commit porque cambia superficie pública y arrastra sus tests y bancos.

## 6. Estrategia de GC normativa

1. Tras cargar assets/escena: `gc.collect()` completo + `gc.freeze()`.
2. Durante gameplay: `gc.disable()`; `gc.collect(0)` manual solo en puntos seguros (cambio de nivel, menús, fades, presupuesto sobrante de fin de frame).
3. La basura acíclica muere por refcounting (siempre activo); la disciplina anti-ciclos del §5 hace el resto.
4. Modo debug con auditoría de ciclos por frame (`gc.set_debug` + contadores).

**Toda la política GC es opt-in por configuración** (`Engine(gc_policy=...)`): el motor debe poder usarse como biblioteca «huésped educado» sin secuestrar el proceso anfitrión.

## 7. Modos de ejecución (contrato de primera clase)

La promesa del nicho (hot reload, REPL) y las disciplinas de rendimiento (§5, §6) son incompatibles en la misma configuración. Por ello existen dos modos de primera clase, definidos en [ADR-0006](adr/ADR-0006-modos-ejecucion.md):

- **Modo desarrollo:** GC activo, sin freeze, clases recargables, capa de gameplay sin slots, REPL habilitado.
- **Modo rendimiento:** todas las disciplinas de §5/§6 activas.

Cada capa del motor declara su contrato de recargabilidad. Un sistema no puede reclamar los dos modos con la misma implementación sin declarar la diferencia.

## 8. Proceso de desarrollo

- Trabajo por fases ([Roadmap](02-ROADMAP.md)). Ninguna fase se abre sin cerrar la anterior con sus criterios de salida medidos.
- Cada fase incluye: diseño, arquitectura, implementación, pruebas, benchmarks, perfilado, documentación y revisión crítica.
- **Vertical slice obligatorio y temprano:** un juego de simulación con IA por-entidad (el caso que más tensiona el techo de CPython), con presupuesto de frame medido en p99. A partir de la fase 37, un subsistema se justifica por una necesidad del juego o por una capacidad general que solicite el director para el motor. Cada capacidad exige un consumidor ejecutable y pruebas propias.
- Toda decisión arquitectónica significativa se registra como ADR (contexto, decisión, alternativas, riesgos, deuda de verificación).
- Releases públicas tempranas y frecuentes; el motor es instalable como biblioteca componible (`pip install`), no solo como framework monolítico. La supervivencia de un motor es un problema social, no solo técnico.
