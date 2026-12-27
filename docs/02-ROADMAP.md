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

## Fase 5a — Assets, cocinado y hot reload ✅ (cerrada 2026-07-26 · [informe](fase5-informe.md) · [diseño](design/assets-v1.md))

Asset system v1: UUIDs y `.meta`, base de datos con invalidación **por hash de contenido**, grafo de dependencias con inverso, **pipeline de cocinado** (glTF → formato crudo memmapeable), IOThread asyncio con cruce de hilos especificado, handles con máquina de estados completa, y hot reload de assets **y de código con transacción y rollback**.

**Criterios de salida (falsables, ver diseño §7):** p50 ≤ 1 s de recarga de asset con la cadencia del vigilante declarada; recarga de código con estado del mundo idéntico entidad a entidad; carga sin bloquear medida **de forma pareada** (p50 no sube más de 0,5 ms).

### Enmienda de alcance y de arquitectura

El panel de diseño midió que **`json.loads` y `zlib.decompress` retienen el GIL de forma atómica** (68–71 ms para el JSON de una escena glTF realista; 64 ms solo para descomprimir un PNG). Consecuencia: en CPython, «cargar en un hilo de fondo» **no funciona** para formatos que exigen decodificación, y ningún presupuesto de integración puede arreglarlo porque el daño ocurre dentro del hilo de IO.

Por eso el **cocinado en tiempo de importación deja de ser un no-objetivo y pasa a ser el eje**: el runtime solo abre formatos crudos con `memmap` (1,6 ms para 16 MB, sin decodificar nada). Es el patrón de los motores comerciales, y ahora sabemos que aquí es obligatorio, no una optimización.

Además, **las texturas se difieren a 5b** con sus números ya medidos (un PNG 2048² con filtro Paeth cuesta 1.733 ms en Python puro; el mejor desfiltrado vectorizado que se encontró tiene un suelo de 391 ms). Exigen además soporte de muestreo en el renderer, que no existe todavía.

## Fase 5b — Mallas desde asset, entrada y deuda de assets ✅ (cerrada 2026-07-31 · [informe](fase5b-informe.md) · [diseño](design/textures-v1.md))

La feature de render consume un `AssetHandle` en vez de una malla construida a mano, con recreación de buffers en la recarga y aserción de forma; dos mallas distintas en pantalla agrupadas por arquetipo; entrada de teclado y ratón con cámara controlable; y la deuda de 5a que está en el camino (clave de cocinado versionada, poda por sufijo, `stat()` fuera del hilo del frame).

**Criterios de salida:** ver [diseño §8](design/textures-v1.md). Los dos que el panel tumbó del borrador quedan corregidos: el presupuesto de CPU **no** se valida con `Engine(headless=True)` (lanza `RuntimeError` en `add_feature`, así que el trabajo de la fase es inobservable), y `draws == 1` **no** es criterio de materiales (pasa con 16 materiales iguales y con cero instancias en pantalla).

### Enmienda de alcance: la fase eran dos

El panel de diseño (11 agentes, 429 ejecuciones) rechazó el alcance del borrador. La costura correcta es el **cambio de formato de vértice**: `VERTEX_FLOATS 6→8` envenena la caché cocinada (3/3 arranques en FAILED, permanente, con una variante silenciosa que devuelve geometría incorrecta sin error), y hacer ese cambio en el mismo commit que su arreglo es como se pierden los diagnósticos.

Hallazgo que decide el corte: **un `.glb` real ya renderiza hoy sin tocar el motor** — `import_glb` produce `(v, 6) float32`, que es el stride 24 que el pipeline consume; verificado por píxeles.

También quedó corregido el enunciado del eje arquitectónico: **no es «una sola llamada de dibujo» sino «`draws` de orden O(assets), no O(entidades)»**. Un cambio de malla cuesta 6,581 µs, o sea 227 mallas dentro del presupuesto de render; y dos mallas funcionan hoy con dos draws sin tocar la RHI. El enunciado viejo llevaba a fusionar mallas o abandonar el eje.

## Fase 5c — Texturas y materiales (diferida · [diseño](design/textures-v1.md))

Bump de formato de vértice y `TEXCOORD_0`, segundo tipo de asset en el cocinador (PNG vectorizado + TGA; QOI rechazado con número: 3.445 ms), los huecos de RHI —vistas de textura, dimensión de vista en el descriptor, `write_texture` completo, ciclo de vida—, textura array **por clases de tamaño** (reescalar a uniforme cuesta 3,94× de memoria) y BC1 en el cocinado offline.

## Fase 5d — Streaming y empaquetado (diferida)

Streaming de escenas mayores que la RAM y empaquetado distribuible. Sale de 5b, donde el roadmap original lo colocaba sin diseño que lo sostuviera.

## Fase 6 — Vertical slice: simulación con IA por-entidad

El juego-prueba que tensiona exactamente el punto débil demostrado: colony sim / estrategia con miles de agentes con decisiones (time-slicing de IA, LOD de simulación, utility AI vectorizada por lotes como patrones de primera clase del motor, no hacks del juego).

**Criterios de salida:** slice jugable con presupuesto completo en p99 publicado; separación motor/juego auditada (el juego solo usa API pública); primer release público instalable (`pip install`).

### Fase 6b — cierre del slice ([informe](fase6b-informe.md) · [diseño](design/cierre-v1.md) · [panel](design/cierre-v1-panel.md))

Cuatro criterios de siete. Lo que entrega: la RHI deja de perder muestras de GPU (`drain_gpu_timings`), el arnés publica p99, GC, warmup y suelo de plataforma, y el criterio 6 gana un quinto ataque —el camino de GPU desde el wheel, que nunca se había ejercido—.

**El veredicto que la fase existía para dar: manda la CPU.** La **dirección** está sostenida: la GPU no es el cuello de botella a esta escala, y seis fases presupuestando solo CPU estaban justificadas. La **magnitud no**. La banda «0,056–0,069, ~16×» que este documento publicó **está retractada** desde el §3 del informe de la 6b: la revisión midió 13 corridas y **ninguna cayó en esa banda**. El veredicto se decide sobre el **cociente de medianas**, no sobre dos p99 absolutos. La cifra corregida vive en [fase6b-informe.md](fase6b-informe.md) §3; esta línea llevaba la vieja desde el commit de cierre y **la revisión adversarial de la 6b la encontró aquí sin corregir** ([fase6b-revision.md](fase6b-revision.md)).

### Enmienda: «en p99» contradice a la Constitución §4.1, y manda la Constitución

Este criterio se escribió antes de la enmienda 1 del §4. Medido en la Fase 6b: en esta máquina **ninguna corrida cumple un p99 absoluto a ninguna escala**, incluida carga nula sin motor y un solo agente. Un p99 absoluto mide el suelo de ruido de la plataforma. **Los presupuestos absolutos se evalúan sobre la mediana**, con máquina fría y estado térmico declarado; el p99 se publica siempre, como dispersión y nunca como umbral.

**La fase 6 sigue abierta.** El número de agentes **no está resuelto**, y el «rango de 2.000 a 5.000» que este documento publicaba **está retractado**: no era un rango medido sino `min(ESCALAS)`–`max(ESCALAS)`, o sea los extremos del barrido. El barrido sale no monótono, pero la causa no es solo el ruido: la regla del criterio E es **anticonvergente** —su umbral es el rango de las corridas, que crece con `n` mientras el estadístico encoge, con potencia del 85,8 % a `n`=2 y del 0,1 % a `n`=50— y su control nulo descarta el barrido entero **un tercio de las veces por azar puro**. El 1,39 ms tampoco es un umbral estable: dos puntos de carga idéntica midieron 0,0950 y 0,2790 ms. Todo medido en [fase6b-revision.md](fase6b-revision.md). La escala que **sí** está declarada es la de la Fase 7: **1.000 agentes en un mundo de 220×220**. Y el release está bloqueado: **`motor` está ocupado en PyPI** (driver de MongoDB, 57 versiones), y la publicación está parada por decisión del usuario.

## Fase 7 — Física de colisión vectorizada (cerrada · [diseño](design/fisica-v1.md) · [panel](design/fisica-v1-panel.md) · [informe](fase7-informe.md))

La elige el slice, que es lo que este apartado dice que debe pasar: en
`games/colonia` los agentes **se atraviesan entre sí y atraviesan los montones**.
Broad phase sobre rejilla uniforme, narrow phase de círculos en XZ y resolución
por separación posicional.

El panel de diseño cambió el riesgo de sitio. La generación de pares **sí se
vectoriza** —verificado contra fuerza bruta O(n²) en 12 escenas— y el riesgo real
es el contrario: se vectoriza y aun así **la física completa no cabe por encima de
2.000 agentes, ni a ninguna escala en régimen de apelotonamiento**. El presupuesto
no es función del número de agentes sino de la **carga de pares por frame**: a
igual *n*, apelotonarse multiplica los pares por 22,8 y el coste por 4,8. **La
escala soportada de v1 es 1.000 agentes**, no 2.000: el slice real apelotona, y a
igual número de agentes su carga de pares es el doble que la de la escena
sintética con la que el panel estimó. A 1.000 la física cuesta 1,25 ms de los
1,68 disponibles; a 1.500 se pasa por 2,4× y `sim` ya rompe el presupuesto de ECS
por sí solo.

Quedan **dos criterios sin cumplir y declarados**: el pareado rejilla contra
sweep-and-prune no se rehizo (se heredó la decisión del panel, que dijo que no se
heredara), y la línea base del reloj de pared no es normativa porque el guardián
disparó — con la ventana sin foco, `begin_frame()` devuelve `None` en el 27,7 %
de los frames. Ese contador no existía en las seis fases anteriores.

Cierra dentro, como línea base y no como fase aparte, la deuda del **reloj de
pared**: seis fases afirmando «cabe en el frame» sin medir nunca
*present-to-present*.

## Fase 8 — Gargantua: lente gravitatoria de Schwarzschild ✅ (cerrada · [diseño](design/gargantua-v1.md) · [panel](design/gargantua-v1-panel.md) · [informe](fase8-informe.md))

**La pide el propietario, no el slice**, y se declara así en vez de fabricarle una
justificación. Lo que la hace buena candidata es otra cosa: **en ocho fases este
motor no ha tenido nunca una carga GPU-bound**, y la Fase 7 dejó sin adversario el
hallazgo de que la CPU es casi gratis mientras haya holgura de vsync. Un
raymarcher se come esa holgura desde el lado de la GPU.

Sondeo previo, en exclusiva y antes del panel: **cabe**. 5,35 ms de GPU a 720p con
la configuración normativa, que el panel corrigió de 256 pasos al **par
(N=128, φ_max=4,8π)** — porque la geometría no la compran los pasos sino el
presupuesto total de φ, y el documento publicaba una curva de convergencia que era
**el artefacto convergiendo**, no la geometría.

El panel encontró que **tres de los ocho criterios los pasaba un sistema roto**:
un círculo negro pintado pasa el criterio de la sombra con −0,44 %; el sabotaje
del Doppler es **invariante exacto** bajo todo estadístico global (separación
1,0000×); y «headless y sin ventana» era falso — no existe contexto gráfico sin
superficie en esta RHI, y los tests que lo necesitan se saltan en CI por defecto.

**Resultado: la sombra mide 2,603 r_s contra 2,598076 de teoría (+0,190 %)**, a
60 fps sostenidos con 3,79 ms de GPU. Las tres corrupciones sembradas quedan
cazadas, **cada una por una guarda distinta**, y una de ellas —la sombra
pintada— **pasa el criterio numérico principal con +0,19 %**, mejor que la física
real: es la demostración de por qué un criterio no basta.

Y el adversario funcionó al revés de lo esperado: **el hallazgo de la Fase 7
sobrevive** (3,8 ms de GPU real dejan la pared clavada en 16,62–16,65 ms), y la
contención CPU/GPU **no reproduce el ~4× que declaró la Fase 4** — sale 0,9075×
con control nulo 0,9759. Hipótesis declarada y sin medir: la contención depende
de si el trabajo de GPU es *compute* o *bandwidth*, no de cuánto sea.

Cierra dentro la deuda de la Fase 7: el **criterio C ya está cerrado por el panel**
(la rejilla era la elección correcta, pero por robustez frente al régimen
anisótropo, donde SAP se derrumba 21,7× — no por velocidad: a 1.000 agentes
homogéneos SAP es 2,0× más rápido).

## Fase 9 — Texto y overlay de métricas ✅ (cerrada 2026-08-07 · [informe](fase9-informe.md) · [diseño](design/texto-v1.md) · [panel](design/texto-v1-panel.md) · [revisión](fase9-revision.md))

**Los diez criterios cumplidos**, el último —la línea base en frío, deuda desde la Fase 1— con la puerta enmendada y tres corridas de evidencia de que la anterior no arbitraba. La revisión adversarial encontró 54 defectos, casi todos en instrumentos; los graves están cerrados y el resto declarado.

La elige el slice, que es lo que este apartado dice que debe pasar: 
**no puede decir nada**. Se observa por el color de los cubos, y cada número del
proyecto se lee de un JSON *después* de la corrida. Eso choca con el nicho que la
Constitución §1 declara —«REPL e introspección completa dentro del juego en
ejecución»—: el hot reload existe desde la Fase 5a, la introspección no puede
existir sin texto en pantalla. Y para colony sims, estrategia y roguelikes el
texto no es un adorno: es el género.

**El riesgo estructural es de dónde salen los glifos.** La lista blanca del Nivel
A está **cerrada** (Constitución §2) y no contiene ninguna librería de fuentes;
la stdlib tampoco. Así que la fase no puede empezar por «cargamos una fuente»:
cuatro caminos posibles, ninguno obvio, y ampliarla exigiría enmienda
constitucional. Es el equivalente al GIL de  de la Fase 5.

Tensiona además tres cosas que el motor nunca ha probado: **un asset generado en
caliente** (todo lo que hay pasa por el cocinado), **contenido que cambia entero
cada frame** (hasta ahora solo columnas del ECS) y **muchos draws pequeños**,
que es donde la Constitución §4 pone el límite.

Cierra dentro, como primera tarea, la **línea base en máquina fría**: lleva ocho
fases pendiente, y sin ella todos los presupuestos absolutos del proyecto están
medidos en caliente, contra lo que exige la Constitución §4.1.

## Fase 10 — «El jugador entra en el slice» ✅ (cerrada 2026-08-07 · [informe](fase10-informe.md) · [diseño v2](design/fase10-v2.md) · [panel](design/fase10-v1-panel.md) · [revisión](fase10-revision.md))

**Once subsistemas**, alcance elegido por el director conociendo el historial de
fases grandes. El panel encontró **tres bloqueantes** antes de escribir una línea:
el pase de escena no tenía nada detrás (sombras, PBR y post-proceso no tenían
dónde ejecutarse), seis de diez criterios no tenían umbral, y el criterio de
presupuesto tenía el veredicto predeterminado. Los tres están enmendados en la v2,
que además añade dos subsistemas que la v1 omitía: **pases y destino de escena**, y
**iluminación** —la única luz del motor era una constante dentro de un string WGSL—.

Se difiere por **unidad**, no por subsistema: `U1 = {pases, sombras, PBR,
post-proceso, iluminación}` comparte pipeline y no se puede partir.

## Fase 11 — La simulación cabe en el presupuesto ✅ (cerrada 2026-08-09 · [informe](fase11-informe.md) · [diseño v5](design/fase11-v5.md) · [panel v4](design/fase11-v4-panel.md) · [panel v1](design/fase11-v1-panel.md) · [revisión](fase11-revision.md))

**Diecinueve piezas entregadas, ninguna diferida. Veintiún criterios obtenidos y dos que NO ARBITRAN** —C16 y C22—: no fallan, es que su sabotaje no separa de su camino sano. La predicción falsable de la §9 del diseño («si el historial manda, U3 cae entera y la fase cierra con 15 piezas o menos») **se cumplió al revés**: el historial no mandó.

C1 pasa de **8,0971 a 4,83–5,39 ms** y el techo **no se encontró**: el barrido llegó a 32.000 agentes con el frame al 19 % del presupuesto. Enmienda a la Constitución §4 —de «~5.000» a «≥ 32.000 medido»— **ratificada por el director al abrir la Fase 13** y ya aplicada. El «~5.000» se conserva acotado a lógica por-entidad en bucle de Python, que es lo que aquella medida cubría.

Revisión adversarial: 23 defectos, **todos cerrados**. 1.024 tests.

El slice lo demandó con un número: la colonia a 20.000 agentes gasta **21,92 ms
p50 de física sobre 27,08 de simulación** —el 81 % del frame, 30,9 M pares
resueltos por corrida— contra un presupuesto de 6,0 ms. Es la deuda más antigua
viva, de la Fase 6b, y ninguna cantidad de trabajo en CPU la cierra.

**El panel rechazó la v1 con seis bloqueantes**, y el primero los ordena todos:
la escala objetivo era autoimpuesta. La Constitución §4 declara un **techo de
diseño de ~5.000 entidades**, la Fase 6 ya había descartado los 20.000 y la
Fase 6b los usaba como **control positivo** — un sabotaje del instrumento
convertido en meta por una cita invertida.

A la escala declarada el problema es de **1,35×**, no de 4,5×: 8,0971 ms contra
6,0. Y el kernel nativo que la enmienda 1 del ADR-0002 autoriza ya está medido:
**4,8771 → 1,2704 ms a 5.000 agentes (3,84×)**, con la misma física verificada
contra numpy y determinismo bit a bit entre 1, 2, 4 y 8 hilos.

La vía GPU **se aplaza con su número en el expediente** (física completa en
compute: 0,7129 ms; contención de bus: +2,2 %): funciona, pero no existía el
problema que justificara romper el ECS como fuente de verdad.

**Alcance final (v5): diecinueve piezas y veintitrés criterios**, 1,73× la Fase
10 — mantenido por el director **contra la evidencia del historial**, que va
escrita en la §9 del diseño con una predicción falsable: si el historial manda,
U3 cae entera y la fase cierra con 15 piezas o menos. La tesis no es el rendimiento: es que **hoy este motor no puede hacer un
videojuego, y no por lento sino porque nada puede girar** — verificado en
`src/engine/render/vertex.py:47`, donde una instancia lleva tres floats y ni
rotación ni escala. Sobre esa carencia se apilan las demás: la animación no tiene
dónde aplicarse, las partículas no pueden orientarse y la física no puede tener
normales de contacto. La fase entrega **transform completo, física de juego con
raycast, animación esquelética, partículas GPU-driven, escenas y prefabs, entrada
con mando y audio con atenuación** — sin salirse del presupuesto y con el
instrumento para comprobarlo.

**Alcance previo (v3): diez subsistemas en cinco unidades.** A
la vía nativa se le suman las tres deudas de instrumento que la Fase 10 dejó
medidas y sin pagar —la imagen final no es observable (la mutación
`C17-tonemap-de-la-fuente-equivocada` sobrevivió por eso), el picking bloquea el
frame (18 de 296 bloques de audio perdidos al encadenar consultas) y C5(d) sigue
sin obtenerse (15 de 400 agentes divergen)— más el ataque a `asignar_objetivos`,
que es el 56 % del presupuesto y tiene la misma forma que la colisión.

## Fase 12 — El mundo ✅ (cerrada 2026-08-12 · [informe](fase12-informe.md) · [diseño v2](design/fase12-v2.md))

**Quince subsistemas de dieciséis. Once criterios obtenidos y DOS NO SUPERADOS**
—C4 y C14—, declarados `xfail` con su razón. No fallan por un error de
implementación: fallan porque la revisión adversarial descubrió que **se estaban
midiendo a medias**, y al medir la ruta completa el número se sale.

Entrega **entorno, luces y sombras** (IBL difuso y especular, Forward+ clustered,
cascadas, sombras de punto), **animación** (mezcla por peso, grafo con *stride
warping*, root motion con foot locking) y **terreno** (heightmap, malla por
chunks, cuarto tipo cocinado).

**El subsistema 44 (física con altura) no se hizo**, y con él C12 y C13 quedan
sin ejecutar. Recorte previsto por el diseño con su razón medida: arrastra el
**31 % del kernel C** y **138 tests** que codifican la premisa del plano.

**La fase descubre una disyuntiva que el diseño no podía saber**: C10 y C14 no se
cumplen a la vez con esta arquitectura. La caché que el diseño imaginaba —guardar
la altura— da **19,9992 cm** de error, veinte veces el umbral de C10 y el doble
que el sabotaje que ese criterio descalifica; la correcta da 0,000133 cm y
**0,57–1,16 ms** contra un presupuesto de 0,5.

Revisión adversarial: **33 confirmados de 34**, 16 cerrados. Ocho de ellos eran
**criterios que no arbitraban** — y uno lo había falseado yo cambiando el
estadístico de C14 cuando el número no salía. 1.309 tests.

## Fase 13 — La red: juegos online y MMO ✅ (cerrada 2026-08-14 · [informe](fase13-informe.md) · [diseño v2](design/fase13-v2.md) · [panel](design/fase13-v1-panel.md) · [revisión](fase13-revision.md))

**Ocho subsistemas de diez. Cuatro criterios limpios, TRES QUE NO ARBITRAN, uno
no superado, uno cuya medición no es reproducible y uno con precio declarado.**

La red hace lo que tiene que hacer: servidor autoritativo a 20 Hz, identidad
`NetId` que cruza el proceso, transporte con acuses y fragmentación, interés por
radio, replicación delta contra lo reconocido, y un cliente que reconstruye el
mundo con sus propios enteros. **2.734 líneas**, 1.462 tests.

**El modo de fallo dominante cambió de sitio, y ese es el hallazgo de la fase.**
En la Fase 12 eran bancos que elegían el caso donde su defecto era indetectable.
Aquí son **bancos que miden un simulacro del producto en vez del producto**: C6
reimplementa el delta dentro del test —llevado al lazo real la tasa aplicada cae
de 242/300 al 10–14 %, y con 18 fragmentos a **0 de 101**— y el mapa de acuse del
subsistema 46 **no lo llama ningún módulo de producción**, con ocho mutantes
destructivos sobreviviendo al banco.

**Predicción y streaming salieron del diseño antes de empezar**, con razón
medida: la simulación depende del **orden de fila** (45,47 m permutando filas) y
un proceso no puede hostear dos `World` (10,85 m de corrupción cruzada).

**El muro está identificado y es uno solo: la serialización por cliente**, un
`encode` de Python por cliente y tick. Lo dicen tres números a la vez —C4 con el
delta llevándose el 77 %, el techo de C7 roto por el delta, y C10 que no cierra
sin cuantizar la posición—, y es exactamente donde el panel dijo que estaría al
derribar el diseño v1 por situarlo en el interés.

**Lección de instrumento, aplicable a todas las fases siguientes**: sobre esta
clase de máquina un **techo absoluto no es publicable** —C7 dio una banda de 20×
contra la varianza de 1,52× esperada— pero los **cocientes pareados y las
atribuciones sí**: los absolutos se movieron 4,2× y el cociente de C4 solo 1,64×,
con el reparto idéntico. La Constitución §4 ya lo dice para los presupuestos;
esta fase lo extiende a los techos.

Revisión adversarial **en dos tandas** —áreas primero, refutadores después,
porque de una sola vez el panel se quedó sin sesión y la refutación es lo primero
que se pierde—: 45 hallazgos **todos con número ejecutado**, 24 confirmados, 2
refutados, **7 cerrados** (los seis corruptores y un grave).

## Fase 14 — La deuda de red ✅ (cerrada 2026-08-15 · [informe](fase14-informe.md) · [diseño v2](design/fase14-v2.md) · [panel](design/fase14-v1-panel.md) · [revisión](fase14-revision.md))

**Cuatro subsistemas de cinco. Tres criterios limpios, uno con el alcance
recortado y dicho, DOS SIN VEREDICTO y uno no superado — el que la fase había
prometido como su razón de ser.**

Fase de deuda, elegida por el director sobre el subsistema 44 de la Fase 12 y
sobre frente nuevo. No trae funcionalidad: **294 líneas de producción contra
2.870 de instrumento**, un cociente de 9,8× que la describe entera. 1.493 tests.

Se entregaron el **bucle arreglado** (52a: `np.isin` → marcado, 0,586×; y
`ack_bits()` izado, 16.000 recorridos por tick contra 1.600), el **barrido de
mutantes** de la 13 (54), el **acuse cableado** (51: el servidor deriva la base
del delta de sus propios acuses, y el vigilante de fotos separa 56 a 1) y los
**bancos sobre el producto** (53: N5 por divergencia, N7 con oráculo de fuerza
bruta y banda derivada, 0 de 30 semillas fuera).

**La codificación por lotes (52b) NO se entregó**, y salió por la puerta que el
diseño le dejó escrita antes de medir: exigía `lote/bucle ≤ 0,25` y dio
**0,67–0,85×**. Vive verificada byte a byte en `benchmarks/m52b_lote.py`.

**El muro NO era la forma del bucle, y ese es el hallazgo de la fase.** El
desglose del lote: **73 % el diff** —trabajo por *par cliente-entidad*— contra el
**0,8 %** de reunir columnas, que era justo lo que el diseño optimizaba. La
analogía con `global_poses_many` era falsa: allí el eje colapsaba, aquí no.

**Y el modo de fallo dominante no mutó: RETROCEDIÓ.** La Fase 13 dijo que había
pasado de «el banco elige el caso donde su defecto es indetectable» a «el banco
mide un simulacro del producto». Esta fase arregló lo segundo y cometió lo
primero: N4 se publicó en 7,09× midiendo al 10 % de fracción móvil, y al 71,7 %
normativo son **1,373×**. Un parámetro normativo no se ajusta para que el banco
separe.

Panel de seis jueces: 54 hallazgos, **13 bloqueantes**, y la premisa central del
diseño derribada con una cifra que el propio documento escribía una página antes.
Revisión adversarial: **61 hallazgos**, 5 corruptores, y de 17 que pasaron por
refutador **solo 1 quedó tumbado**. Los nueve bloqueantes se arreglaron antes del
informe. Campaña de mutación: **25 mutantes, ninguno sobrevive**, sobre árbol
aislado.

**Dos defectos de proceso, los dos propios y con la misma forma —un resultado que
solo existió en la sesión que lo produjo—**: las campañas de mutación corrían
sobre el árbol compartido (0, 2 y 4 fallos en tres corridas del mismo commit) y
un commit afirmó una campaña sin expediente escrito, que es el reproche que esta
misma fase le hace a la Fase 12.

---

## Fase 15 — El par, la seguridad y el instrumento ✅ (cerrada 2026-08-16 · [informe](fase15-informe.md) · [diseño v2](design/fase15-v2.md) · [panel](design/fase15-v1-panel.md) · [revisión](fase15-revision.md))

**Cuatro subsistemas entregados y NINGUNO como se publicó. La revisión midió que
los cinco criterios nuevos —N1 a N5— no arbitraban: ninguno era falso, todos
aprobaban el código sin el mecanismo que existían para medir.**

Tres frentes de los cinco que el director propuso; el catálogo y la deuda de la
12 se sacaron del alcance por decisión suya. **+382 líneas de producción y +960
de instrumento** —cociente 2,5×, la mitad que el 9,8× de la 14, y no por virtud:
esta fase tuvo que escribir producción para arreglar lo que la anterior dio por
cerrado—. CI local: **1.530 pasan, 1 saltado, 4 xfail**.

Se entregaron el **instrumento** (55: `publicabilidad()` como cociente pareado y
el suelo intercalado con los frames), el **marcado por entidad** (56), el **lote
reabierto** (57) y la **sesión con prueba de recepción** (58).

**El lote NO se entrega, por segunda fase consecutiva.** Corregido el número que
el commit publicó: no es 1,0519× sino **0,8798× [0,8087..0,9836]**, contra una
puerta de 0,25. La frase «el 56 se comió la ventaja del lote» es falsa.

**N2a emite veredicto por primera vez, y es NO SUPERADO.** Su banda era el
p10-p90 de la muestra —dispersión poblacional, que no encoge al medir más: 0,383
con n=12 y 0,329 con n=40, y 11 de 11 corridas sin veredicto—. Con el IC
bootstrap de la mediana pareada: **0,6640×, IC90 [0,6101..0,7027]**. El suspenso
llevaba ahí desde el principio, tapado por el estadístico equivocado.

**La seguridad de red se cierra en tres de sus cuatro frentes.** La prueba pasó
de ser una ficha por tick —falsificable tirando fragmentos, y **más barata cuanto
más normativa la población**: 1,4 % del tráfico a cinco mil entidades— a una
ficha por datagrama con prueba por XOR. Y el saludo pasó de **13.485,6× de
amplificación medida sobre socket real a 0,867×**, porque ya no se manda estado a
quien no ha probado retorno de ruta. Queda fuera el atacante *on-path*.

**Y ACU-1 de la Fase 14 seguía vivo dos fases después.** El 58 añadió la ficha
sin retirar el camino de cabecera: dos autoridades sobre `acked_tick` y ganando
la que el cliente escribe —`acked_tick = 9` con cero ticks aplicados, 5 de 5
semillas—.

Revisión adversarial: **64 hallazgos**, 61 con número ejecutado, y de 18 que
pasaron por refutador **ninguno quedó tumbado** — el peor resultado de las cinco
revisiones del proyecto. Los once bloqueantes se arreglaron antes del informe.

**El defecto de proceso, y es el tercero seguido con la misma forma:** el
mecanismo se escribe, el banco se escribe, y el banco se escribe **contra el
mecanismo que uno acaba de poner en vez de contra el fallo que podría cometer**.
NET-2 en la 13, ACU-1 en la 14, los cinco criterios en la 15. La defensa que esta
fase añade es la **campaña de mutantes obligatoria antes de cerrar**
(`benchmarks/m58_mutantes_sesion.py`): doce mutantes, once mueren, un control
inocuo sobrevive. Tres de los arreglos de esta fase la sobrevivieron a la
primera, porque el código estaba arreglado y el test no estaba escrito.

---

## Fase 16 — El lazo, el emparejamiento, el suelo y la deuda de la 12 ✅ (cerrada 2026-08-17 · [informe](fase16-informe.md) · [diseño v2](design/fase16-v2.md) · [panel](design/fase16-v1-panel.md) · [revisión](fase16-revision.md))

**Cuatro frentes de los cinco abiertos, y el quinto no se implementó porque una
predicción de alcance escrita antes de medir disparó sobre una medida.** Es la
primera vez en el proyecto que un criterio de alcance decide en vez de
racionalizarse después: el v2 declaró que si el emparejamiento por tabla no bajaba
del 0,60 del de ordenación no se abría la escalada a Nivel C; **P4 midió 0,8482**
y U4 quedó fuera sin discusión.

Se entregaron el **lazo de red de la colonia** (U1: 50 clientes sobre `LocalLink`,
uno verificador real y 49 espejos), el **emparejamiento por tabla inversa densa**
(U2), el **suelo de plataforma con trabajo fijo** (U3) y el **expediente que la
Fase 12 nunca escribió** (P9, `docs/fase12-revision.md`).

**+792 líneas netas de producción contra +2.638 de instrumento** —cociente
**3,3×**, medido con `git diff --shortstat 95ff8a4 49274b5 -- src games` frente a
`-- tests benchmarks`—. CI local con `-Hardware`: **1.600 pasan, 1 saltado, 4
xfail**, EXIT = 0; la 15 cerró con 1.514, así que la 16 añade **86 tests**.

**El testigo de replicación certificaba el 0,72 % del estado.** `divergencia`
comparaba **una columna de cinco**: un servidor que corrompiera `accion`,
`fatiga`, `carga` y `objetivo` —el 80 % del esquema— daba **0 divergencias de 52**,
y **0 de 814** en régimen normativo, con el peor error de posición idéntico al del
servidor honesto. Hoy recorre `ESQUEMA` entero con tolerancia por tipo de cable y
acumula tick a tick; el mismo sabotaje da **349 por columna**. Arreglarlo destapó
dos defectos más: el desglose «por columna» sumaba en las cinco a la vez, y el
sabotaje de `carga` era **vacío** —nace en `np.zeros` y ponerla a cero no cambiaba
ni un valor—.

**Las dos puertas de la colonia se habían aflojado 1,7–2,1×.** Los umbrales 15,6 y
31,2 salían de dividir por un suelo de 0,1925 ms **sin corrida publicada**, cuando
el denominador real mide 0,33–0,40 ms: presupuesto efectivo **6,21 ms** donde la
Constitución §4 dice 3,0. Y el suelo del 55 no era un suelo —se recalibraba contra
la mediana del frame hasta valer lo que el frame, `suelo_iteraciones` de 12 a
**753..1594** entre corridas del mismo commit—. Hoy el bloque hace trabajo fijo y
declarado (`SUELO_MUESTRA` × `SUELO_ITERACIONES` × 2 = **720.000 flops**, identidad
comprobada en el CI) y separa **11,39×** donde el suelo-espejo separaba 1,02×; las
puertas son **conjunción** de cociente y de presupuesto efectivo ≤ el absoluto
del §4.

**El registro de puertas por absoluto (P8) se colaba por cinco vías distintas**,
todas con EXIT = 0, y el barrido AST encontró **46 ficheros fuera de los 12**
publicando veredicto con otra palabra. El indulto es hoy por la pareja
**(fichero, constante)** comprobada por AST contra el código, y el nombre de una
puerta registrada solo puede vivir en su fichero — que es lo que cerró el caso que
ampliar carpetas no arreglaba: `examples/ecs_cubes.py` publicaba la clave
`partida_ecs_3ms` sin imprimir ninguna palabra de veredicto.

**Y un banco de esta fase destapó lo que ninguno de los cinco frentes buscaba: el
subsistema de delta no produce ni un delta en la colonia.** `deltas = 0`, **251 de
301** encodes caen al fallback de foto completa, y por eso el criterio de bytes de
P1 **no podía fallar** —el fallback acota `bytes_delta <= bytes_foto` por
construcción: rango dinámico completo del criterio, **0,14 %**—. No invalida el
subsistema; invalida la afirmación de que la colonia lo ejercita.

**La campaña de mutantes que el §2 del propio v2 declaró obligatoria no existía.**
Creada (`benchmarks/m59_mutantes.py`): **7 mutantes muertos de 7, 2 controles
vivos, EXIT = 0**. Llegar ahí exigió arreglar **cuatro defectos del arnés**, y tres
se leían como cobertura — entre ellos que `games` no vive en `src` y el mutante
editaba una copia que nunca se importaba, y que `git worktree add HEAD` saca el
último commit y no el árbol de trabajo (**tercera vez** que esa trampa cobra).

Panel de seis jueces sobre el diseño: **57 hallazgos, 25 bloqueantes**, y de 12
que pasaron por refutador **sobrevivieron 10** — derribó la hipótesis central del
v1 y le retiró el derecho a bajar a Nivel C. Revisión adversarial: **76 hallazgos,
76 con número ejecutado**, uno tumbado por el refutador, **siete gravedades movidas
y las siete a la baja**; los 13 bloqueantes se arreglaron antes del informe.
**16 de 33 hallazgos corruptores o graves no pasaron por refutador** y su gravedad
no está arbitrada.

**Deuda declarada, sin maquillar:** `_inverse_table` crece con la **edad de la
sesión** —8,00 MB por codificador a NetId 1.000.000, 800 MB a 100.000.000— y los
**cuatro bancos de U2 congelan el conjunto de entidades**, así que ninguno podía
verlo; el suelo volvió a 12 iteraciones fijas, un listón 195,6× más corto que el
frame; el delta sin deltas; y `PRESUPUESTO_MS` con salida «enmienda» esperando
decisión de dirección.

---

## Fase 17 — El instrumento ✅ (cerrada 2026-08-18 · [informe](fase17-informe.md) · [diseño v2](design/fase17-v2.md) · [panel](design/fase17-v1-panel.md) · [revisión](fase17-revision.md) · [expediente §2](fase17-expediente-u2.md))

**Un frente implementado de los tres que se abrieron, y los otros dos retirados
por medición ANTES de escribir código.** Es la primera vez que pasa: la Fase 12
recortó el subsistema 44 a mitad de implementación, y esta lo descartó con el
número delante —la física llana ya cuesta **10,3388 ms** contra los 3,0 del §4, y
`HeightCache` tiene **0 llamantes**—.

**El resultado que manda, y no lo pedía ningún criterio: en esta máquina la puerta
que decide el presupuesto NO la decide el motor.** El brazo del cociente no llegó
a arbitrar en **48 de 48 corridas** (1,29–2,61 contra un umbral de 3,03); lo que
mueve el veredicto es la deriva térmica del denominador. La fase deja la puerta
honesta —si el suelo se va, dice SIN VEREDICTO— pero el fondo es que **el
instrumento tiene más resolución que señal**.

**Lo que queda medido.** La regla de la puerta vivía en **tres sitios** y
`veredicto()` **leía el suelo cero veces**; hoy es una función embarcada que las
tres llaman, con los dos brazos del §4 y una guarda de validez. El banco sale
**rojo cuando no aprueba** —no tenía ni una rama con `rc != 0`—. El suelo pasa de
720.000 a **5.760.000 flops** por muestra, mide en el **30–39 %** del presupuesto
del §4, **separa 2,71–2,90×** entre 3.000 y 20.000 agentes, y **no contamina el
frame que mide**: `0,9999 [0,9858..1,0163]`, que cierra la deuda 23 del Estado del
motor —la Fase 15 la dejó en `0,9650 [0,6297..1,2983]`, un intervalo **diez veces
más ancho**—.

**Tres números de la máquina que ahora son constantes del proyecto:** dispersión
intrínseca del suelo **1,041**, sensibilidad a contención ajena **×3,09**, y **el
suelo no depende de la escala** del frame que acompaña (0,8817 ms a 2.000 agentes
contra 0,8888 a 20.000). El tercero es el que legitima dividir por él; el segundo
tiene consecuencia operativa: **no medir ni correr el CI con agentes trabajando**.

**U2 cierra con expediente en vez de optimizador**, porque el suelo de su técnica
queda *en* el umbral (0,5979–0,6763 contra 0,60). Lo que entrega es el requisito 1
de la Constitución §2 —el perfilado que descarta el rediseño algorítmico— que **no
existía escrito en ninguna parte**: cuatro caminos medidos, **ninguno paga su
peldaño**, y el coste repartido en **69,6 % por llamada contra 30,4 % por par
cliente-entidad**. Con eso, «el trabajo por par» —el nombre del frente desde la
Fase 14— describe el **30 %** del coste, no el 73 % que aquella fase le atribuyó.

**La revisión adversarial dejó 68 hallazgos y 9 corruptores, y los tres peores
eran defectos del propio instrumento que la fase escribía:** meter una tolerancia
dentro de la conjunción **aflojaba el §4 un 40 %** —aprobaba 16 de 40 corridas
donde la regla anterior aprobaba 0—; el criterio de contaminación medía un
**aliasing de 8 frames** con precisión creciente; y el trinquete ataba un
**producto** (los flops), sobre el que dos cambios que se cancelan mueven el suelo
**×3,538** con la batería en verde. Los tres arreglados dentro de la fase, y dos de
ellos **con el arreglo que trajo el refutador medido y con sus mutantes muertos**
—la primera vez que eso pasa en el proyecto—.

**Deuda declarada:** el brazo del cociente que no arbitra; `p99_publicable`, que no
se rompió sino que **cambió de pregunta** y necesita rederivar su listón; P4, P5 y
P6 viviendo en un banco que el CI no corre; P8, P9 y P10 **sin mutante, declarado
en el arnés**; **54 de los 68 hallazgos sin refutar**; dos criterios que cambian de
veredicto bajo carga; y la recarga en caliente por PNG, que **no cumple el segundo
a 2048²** (6.726,7 ms) —descubierto al decidir la salida de una puerta que llevaba
fuera del registro desde la Fase 5c—.

**+159 líneas netas de producción contra +1.315 de instrumento** (cociente 8,3×, el
más alto desde la Fase 14), medido con `git diff --shortstat 03dea7a d43ffc8`. CI
local con `-Hardware` y la máquina en reposo: **1.617 pasan, 1 saltado, 4 xfail**.

---

## Fase 18 — Los defectos escondidos ✅ (cerrada 2026-08-23 · [informe](fase18-informe.md) · [diseño v5](design/fase18-v5.md) · [panel v3](design/fase18-v3.md) · [panel v2](design/fase18-v2.md))

**Cinco frentes entregados, dos recortados con su línea escrita.** Pero el
resultado que manda **no lo pidió ningún frente del director**: la física **no era
determinista entre números de hilo**. `recolecciones` daba **61.216 / 61.250 /
61.204 / 61.220** con 1, 2, 4 y 8 hilos — **46 partidas de 61.250**. Un motor así
no puede prometer que una partida guardada se reproduzca, y el §7 declara los
modos de ejecución contrato de primera clase.

**Y lo que lo tapaba durante siete fases era la escena del guardián.** El test de
determinismo medía ~200 pares resueltos por paso contra los ~26.000 de la escala
normativa: en esa escena divergen **0 de 12** semillas, a escala normativa **7 de
12**, y a densidad de colonia **11 de 12**. No aprobó por casualidad — **aprobaba
en un régimen que no es el del producto**. Hoy el carril de acumulación se ata a
la fila y no al hilo, y el resultado es idéntico bit a bit **con 1 a 64 hilos**.

**Lo demás que entrega:** `OMP_WAIT_POLICY=PASSIVE` antes de cargar la `.dll` deja
el frame **×1,2897** más rápido —la espera activa quemaba CPU en la barrera—; la
**cadencia por cliente** parte las llamadas de red por la mitad con **cero
fallbacks** a `k=2`; la **tabla inversa** deja de crecer con la edad de la sesión
(**8.004.008 → 8.192 B**, ×977); y el §2 recupera el número que declaraba ausente:
**retirar el delta cuesta ~la mitad que desactivarlo**, con los bytes idénticos.

**Lo que NO consiguió, y está publicado:** `PASSIVE` **no arregla la puerta** —
sigue en **0 de 10** veredictos, con la deriva del suelo en 1,332 contra una guarda
de 1,10 y la CPU al 87 % de su reloj. U0 **no se declara resuelto**.

**La revisión adversarial fue la más dura del proyecto: ~30 hallazgos y 3
bloqueantes**, y uno de ellos era que el arreglo de la tabla inversa **apagaba en
silencio la tabla densa de la Fase 16 para el 100 % del producto** — el techo iba
por cociente y el número que lo justificaba lo escribí sin medirlo. Cuatro formas
de defecto nuevas quedan en el informe, y la peor no es de código: **el trinquete
del idioma era ciego a todas las constantes del motor**, y lo destapó una falta
mía.

## Fase 19 — Que el motor se pueda usar ✅ (cerrada 2026-08-23 · [informe](fase19-informe.md) · [diseño](design/fase19-v1.md))

**La fase de acabado, y la primera sin panel de jueces**, con el motivo escrito en
el diseño: el panel protege de riesgos de **diseño**, y aquí tres frentes eran
mecánicos, uno era una decisión ya tomada, y el único con incertidumbre real
—empaquetar wgpu y glfw— es un riesgo **empírico** que no reduce un panel de
lectores, lo reduce intentarlo.

**Lo que entrega es lo que separaba «biblioteca» de «aplicación»:** un `.exe` de
**67,1 MB** que arranca en una máquina sin Python, con GPU, verificado **desde
fuera del repositorio y con `PATH=""`**; y `games/plantilla`, el esqueleto del que
copiar, **en un solo fichero**. Además, la UI deja de compilar en cuadrático
(1.000 widgets, de **252,287 ms a 0,546** — ×462) y un `modified` desalineado deja
de corromper al cliente en silencio (**del 25,7 % permanente a cero**).

**Y la quinta pieza salió mal, que es el resultado que manda.** U5 cerró 24
entradas de deuda por declaración para cortar un bucle real —tres fases seguidas de
instrumento, con la lista creciendo más rápido de lo que se cerraba—. Su propia
revisión adversarial demostró que **la entrada 13 escondía dos corruptores de
estado**: `WireSchema.pack` no valida rango antes de `astype(int16)` —400 m pasan a
−255,36 con el esquema exacto de la colonia— y `Server.advance` no guarda contra
NaN, así que un solo `advance(nan)` congela el servidor para siempre. Cerrar sin
medir era defendible mientras el riesgo fuera desconocido; **dejó de serlo en
cuanto alguien miró, y nadie había mirado en seis fases.** Las dos están hoy con su
número y su entrada propia.

**La lección de método, nueva en esta forma:** los tres bloqueantes de código eran
**correcciones mías que introducían un defecto nuevo** — no descuidos, sino arreglos
que atacan el defecto real y fallan por el otro lado. El más caro: mi detector del
marcado era simétrico y confundía *marcar de más* —que es legal y es lo que la
colonia hace— con *marcado roto*, así que habría apagado el subsistema 56 en
producción con **cero entidades mal en el cliente**.

## Fase 20 — Superficies ✅ (cerrada 2026-08-25 · [informe](fase20-informe.md) · [diseño v2](design/fase20-v2.md) · [panel](design/fase20-v1-panel.md) · [diseño v1](design/fase20-v1.md))

**Los seis subsistemas y el slice están entregados; `S6` queda SIN VEREDICTO** y
la deuda está declarada en el informe. Lo que la fase enseña no es el código —el
motor salió razonablemente sano— sino que **el aparato que lo verifica no lo
estaba**: el panel derribó los diez criterios del diseño antes de escribir una
línea, y la revisión adversarial encontró **seis mutantes sembrados en el motor
que pasaban la batería en verde**, entre ellos el transporte de plataformas
completamente muerto publicando su observable **idéntico bit a bit**.

**La primera fase de capacidad después de cinco de instrumento, red y acabado, y
la eligió el director.** Diecinueve fases construyeron un motor de simulación:
miles de agentes vectorizados sobre un plano, colisión de círculos en XZ, terreno
de altura por columna. Nada de eso sabe qué es una pared — un heightmap **no
puede** representar un voladizo, una pared vertical ni un techo, por construcción.

**Seis subsistemas y un producto que los ejercita:** la malla de colisión
triangular con su rejilla (63), las tres consultas por lotes —suelo, techo,
paredes— (64), movimiento resuelto por subpasos (65), geometría dinámica y
plataformas móviles (66), cámara de seguimiento con colisión (67), audio desde
fichero WAV (68), y `games/plataformas` como slice (69).

**Fuera con nombre:** el controlador de personaje completo (es código de juego),
OGG/Vorbis (exige enmienda al §2, la lista blanca del Nivel A es cerrada), y el
kernel nativo de colisión (el §2 lo condiciona a un banco que todavía no puede
existir).

**El panel de jueces se hizo, y el diseño v1 no pasó.** Cuatro jueces, tres rondas
en serie —porque medir tres a la vez en esta máquina, con su ×3,09 de sensibilidad
a contención, habría dado números inservibles—, **cero líneas de producción
escritas**. De los diez criterios del v1, **ninguno sobrevivió intacto**: cuatro no
podían suspender, dos dependían de constantes que el documento no declaraba, dos
tenían el sabotaje roto, uno medía el objeto equivocado y uno cazaba el fallo
equivocado.

**Las tres preguntas se respondieron con números, y las tres confirman la dirección
propuesta corrigiendo el argumento con que se defendía.** Rejilla, sí — pero porque
es **3,2–4,2× más rápida a M=1** y su construcción cuesta **14,9× menos**, no
porque `SpatialGrid` se reutilice (no se reutiliza: indexa un elemento en una celda
y un triángulo necesita entre 2,5 y 186 entradas). Subpasos, sí — pero el riesgo no
son los subpasos, que escalan lineal, sino que **una ronda de `move_and_slide`
cuesta 5,63× una consulta**, y a 1.000 cuerpos con k=2 son **7,93 ms**, 1,3× el
presupuesto de Python entero. Transformada al espacio local para las plataformas,
sí — pero el caso de dos no es de consulta sino de **transporte**, y sin política
declarada acumular los deltas manda al cuerpo **402 metros en 10 segundos**.

**De ahí sale la decisión de alcance del v2: `M_MOVE = 16`.** El v1 escribía «1.000
cuerpos» por inercia del resto del motor, que mueve 32.000 agentes vectorizados
sobre un plano; un plataformas 3D mueve al jugador y un puñado de cuerpos contra
malla, y el resto sigue sobre el plano con la física cerrada en la Fase 11.

**Tres hallazgos que ningún criterio del v1 podía ver**: resolver contra dos
plataformas en secuencia deja **12,6 cm de dependencia del orden con penetración
residual exactamente cero**; el sabotaje de transporte **no separa** cuando el
cuerpo se apoya sobre el eje de giro (0,0000 contra 0,0000); y a M=1 el camino de
Python puro gana a numpy **×21,7**, que es lo que hace que el slice quepa — con la
Constitución §2 Nivel B diciendo exactamente eso y el v1 citándola al revés.

## Fase 21 — Que se vea ✅ (cerrada 2026-08-25 · [informe](fase21-informe.md) · [diseño v2](design/fase21-v2.md) · [panel](design/fase21-v1-panel.md) · [diseño v1](design/fase21-v1.md))

**El hito se cumple sin matices: un nivel hecho fuera del repositorio, cargado y
visible.** Cinco subsistemas (70–74), dos enmiendas a `engine.rhi` y **los ocho
criterios arbitrando**, con 1.894 tests en verde y `R6` en 0,2372 suelos contra
una puerta de 1,0892 — margen ×4,6.

**Y lo que la fase enseña no es el nivel dibujado.** Es que **cinco de los seis
criterios que se escribieron tenían un brazo que no arbitraba**, y en cuatro de
ellos la referencia salía del mismo sitio que la cosa juzgada. La Fase 20 terminó
con esa misma lección y la dejó escrita como cuatro reglas normativas; el diseño
de esta fase las tenía en la primera línea de su §5 y **las incumplió las cuatro**.
La revisión adversarial encontró **~60 hallazgos, unos 29 en la banda seria o
crítica** — el histórico del proyecto son 10–24, y esta se sale por arriba.

Los cinco fallos mudos de motor están en el informe. El más caro: `LevelFeature`
no sincronizaba la tabla de materiales y **el nivel salía negro** —tres draws,
cero excepciones, cero logs— mientras los criterios pasaban porque **los tres
consumidores llamaban a `sync()` a mano**, haciendo el montaje que le tocaba al
motor. El más silencioso: el recorrido del grafo era **exponencial** —un `.glb`
de 3,3 KB colgaba el importador—, **y el oráculo tenía el mismo defecto**, así que
`R1` no podía arbitrarlo jamás.

**El instrumento de `R6` se rehízo tres veces**, y de ahí salió una lección de
plataforma que gobierna a todos los bancos: el protocolo de dos corridas —una
caracteriza el suelo, otra juzga— **pide una estabilidad que esta máquina no
tiene**. Bajo GPU sostenida se calienta de forma monótona, así que la referencia
tomada en frío y el veredicto tomado después derivan hacia arriba **siempre**. La
banda de deriva está retirada; cada corrida juzga contra el suelo que ella misma
midió.

**Dos cierres que no estaban en el alcance** y salieron del propio cierre: la
dirección retiró el `CONSULTA_MS` inventado de `S6` (0,3 → 0,73 medido, y la
puerta sigue roja por ×3,46, así que no indulta nada), y se cerró el **punto ciego
de `TestN1` sobre `tests/`** — el trinquete que mata puertas por absoluto
reconoce un banco por lo que **imprime**, y un `assert` no imprime. Así sobrevivió
`C14` seis fases, hasta que el CI de este cierre pasó a XPASS sin que nadie tocara
el terreno.

**El panel derribó el diseño v1**: seis de sus ocho criterios no arbitraban, cuatro
de sus cinco sabotajes no separaban, y **los tres supuestos de reutilización que
declaraba como «sin verificar» eran falsos**. Cero líneas de producción escritas.

**Lo que cambió el alcance:** el material de `InstancedMeshFeature` viaja **por
instancia**, `MeshAsset.submeshes` es un **campo muerto**, y el presupuesto de
render no da por el camino propuesto —K=16 submallas cuestan **1,421 ms** contra
1,5—. La salida está medida y probada en este adaptador: exponer `first_index` y
`first_instance` baja el coste a **1,9 µs por submalla contra 15**, entre ×7,1 y
×8,5. Eso mete una **enmienda a `engine.rhi` (L0)** en el alcance del 72, que el v1
no contemplaba en ningún sitio.

Y el importador crece: la **escala negativa invierte el winding** y `CollisionMesh`
clasifica por orientación, así que un suelo autorado con espejo se vuelve techo —
**4 de 4 mal**— mientras **los recuentos por clase salen idénticos**.

**La fase que saca el contenido del código.** La Fase 20 entregó un motor que sabe
qué es una pared y un slice que corre la simulación entera **sin dibujar nada**.
Hoy quedan dos límites que bloquean a todos los géneros por igual: `import_glb`
**ignora el grafo de nodos** —un `.glb` autorado llega con las mallas apiladas en
el origen— y **no importa materiales**, que se avisan en WARNING y se asignan a
mano desde el código.

**Cinco subsistemas y el slice:** el grafo de nodos (70), los materiales desde el
asset (71), dibujar la malla del nivel (72), la cámara conectada (73) y
`games/plataformas` con ventana (74). El hito no admite matices: **un nivel hecho
fuera del repositorio, cargado y visible**.

**La cápsula NO entra**, aunque agrupe con esto de forma natural: invalida los
números de la Fase 20 —`S4`, `S5` y `S7` están medidos con esfera— y obliga a
re-medirlos. Mezclarla haría que un fallo no se pudiera atribuir. Va después,
sola, con input y animación.

**El panel se hace, y con siete cosas que atacar**: tres decisiones con
alternativa real y **cuatro supuestos sin verificar** — si `InstancedMeshFeature`
sirve para una malla grande, si `MaterialTable` admite materiales sin textura, si
`MeshAsset.submeshes` llega hasta el renderer, y si el presupuesto de render CPU
del §4 da para un nivel completo. La Fase 20 pagó caro dar por reutilizables tres
piezas que no lo eran.

Y esta fase **paga la deuda 7 de la anterior**: el meta-guardián de capas que hace
fallar la batería cuando un paquete de `engine` no tiene comprobación propia.

## Fase 22 — El cuerpo, el apoyo y la semántica del nivel ✅ (cerrada 2026-08-26 · [informe](fase22-informe.md) · [revisión](fase22-revision.md) · [diseño v2](design/fase22-v2.md) · [panel](design/fase22-v1-panel.md) · [diseño v1](design/fase22-v1.md))

**Los cinco huecos de MOTOR que separan la Fase 21 de un plataformas jugable.** El
resto —máquina de estados de movimiento, coleccionables, HUD, enemigos— es código
de juego y queda fuera con su razón escrita.

**El panel derribó el v1 entero**, y con más daño que en las dos fases
anteriores: su frase organizadora era falsa en las dos direcciones, **ninguno de
sus siete criterios arbitraba**, tres de sus cinco supuestos de reutilización
eran falsos y su orden de prioridades estaba invertido. Cinco jueces y tres
refutadores, todos ejecutando; la refutación **tumbó siete afirmaciones de los
propios jueces**.

**La inversión, medida sobre el bucle real del producto:** el frame está al
**153,1 % del presupuesto de gameplay**, de los cuales `DynamicWorld.step` es el
76,9 % y las tres consultas el 20,4 %. La plataforma móvil multiplica `step` por
**×3,77**. Poner el camino escalar lo deja en **33,0 %**. Así que el
`ScalarCollider` dinámico **no es una optimización: es lo único medido que
devuelve el frame al presupuesto**, y pasa a ser el primer subsistema. La cápsula
—el plato fuerte del v1— va la última, y es el recorte elegido de antemano.

**El hallazgo de fondo:** el motor tenía **cuatro nociones de apoyo** y el juego
usaba la peor —`abs(v[1]) < 0.6`, que dice «apoyado» en el vértice del salto y
durante 9 frames de caída por un voladizo—. `find_floor` devuelve FLOOR **hasta
89,43°**, y **el motor no tiene ninguna regla de pendiente andable**, que es justo
lo que el v1 daba por hecho que sí tenía. Y `SUPPORT_NY`, exportado en `__all__`,
**no se podía cambiar**: el nombre público es una copia del enlace.

**Seis subsistemas:** 75 `ScalarCollider` dinámico · 76 consultas escalares con
radio · 77 el contacto de apoyo publicado · 78 `extras` de glTF · 79 nodo
dinámico vivo · 80 cápsula.

**Cerrada con los nueve criterios arbitrando y 2.002 tests.** El frame del
producto pasa del **208–307 %** del presupuesto de gameplay al **16–21 %**, y lo
paga el producto de verdad: `games/plataformas/__main__.py` corre por el camino
escalar, que es lo que `U1` no medía.

**La revisión adversarial encontró tres criterios verdes sobre defectos reales**,
incluido `U1` —estaba en verde midiendo **una réplica escrita en el banco**—, y
un descalce de **0,5391 m** entre los dos caminos de colisión con `U3`
declarando 2,5e-05 de tolerancia. Siete arreglos medidos uno a uno, cinco guardas
del importador que existían y no corrían, y una campaña de mutantes que destapó
dos huecos más: uno donde **ningún banco visitaba el régimen del defecto** y otro
donde el criterio leía **lo que el guion escribía**. El acta está en
[`fase22-revision.md`](fase22-revision.md) y la campaña en
`benchmarks/u10_mutantes.py`.

## Continuidad del juego de plataformas

| Fase | Entrega | Estado |
| --- | --- | --- |
| [23](fase23-informe.md) | Huella exacta, cápsula y rozamiento | Cerrada con alcance revisado |
| [24](fase24-informe.md) | Sólidos, topología y vista previa | Cerrada |
| [25](fase25-informe.md) | Valle del Arco, nivel jugable con dos mallas y física por superficie | Cerrada. [Medición en PC](fase25-prueba-pc.md) pendiente |

## Fase 26 — Tiempo y controles del Valle del Arco · cerrada

Apertura local indicada por el director. El objetivo es llegar al mismo
punto de la simulación aunque varíe la frecuencia de dibujo. La demo sigue
siendo `python -m games.plataformas.jugar_valle --manual`.

| Bloque | Criterio observable |
| --- | --- |
| 96 · Reloj | Diez segundos a 30, 60, 120 y 144 Hz producen 600 pasos. La ruta termina en el paso 585 y el exceso de demora se publica |
| 97 · Controles | Salto único, pausa y reinicio sin tiempo acumulado. Entrada y salida antes de mover el personaje |
| 98 · Verificación | Traza por paso, pruebas de ventana y coste medido frente al recorrido directo |
| 99 · [Interrupciones](design/fase26-bloque99-v1.md) | La partida manual se detiene al perder el foco o minimizar. P nuevo para continuar. [Comprobación local en PC](fase26-bloque99-pc.md) |
| 100 · [Mando](design/fase26-bloque100-v1.md) | Palanca y cruceta reproducen el avance del teclado. Pausa al desconectar y reanudación con P o Start. [Prueba del dispositivo en PC](fase26-bloque100-pc.md) |
| 101 · [Cámara lenta y paso suelto](design/fase26-bloque101-v1.md) | B alterna entre velocidad normal y ¼. X avanza un paso en pausa voluntaria. Se conserva la trayectoria física. [Prueba en PC](fase26-bloque101-pc.md) |
| 102 · [Marca de práctica](design/fase26-bloque102-v1.md) | C o LB marca y Z o RB vuelve en pausa. Desde la balsa, la cámara y el personaje repiten la trayectoria hasta la meta. [Prueba en PC](fase26-bloque102-pc.md) |
| 103 · [Cadencia de dibujo](design/fase26-bloque103-v1.md) | `--cadencia` mide intervalos completados y distingue cero, uno o varios pasos por intervalo. Separa las velocidades y excluye las pausas. [Prueba en PC](fase26-bloque103-pc.md) |
| 104 · [Estabilidad y rendimiento](design/fase26-bloque104-v1.md) | C14 supera el criterio con 32.000 agentes y alturas exactas. Un diagnóstico lento permite que otras cargas terminen. [Prueba en PC](fase26-bloque104-pc.md) |
| 105 · [Auditoría de cierre](design/fase26-bloque105-v1.md) | 586 posturas contrastadas hasta el paso 585 con práctica en la balsa, informes cruzados y apagado de recursos. [Verificación en PC](fase26-bloque105-pc.md) |

[Diseño](design/fase26-v1.md) · [Panel](design/fase26-v1-panel.md) ·
[Enmiendas](design/fase26-v2.md) · [ADR-0009](adr/ADR-0009-tiempo-valle.md) ·
[ADR-0010](adr/ADR-0010-diagnosticos-recursos.md) · [Informe de cierre](fase26-informe.md).

Queda pendiente la comprobación con GPU y mando físicos.

## Fase 27 — Movimiento visual del Valle del Arco · cierre local

El valle sigue a 60 pasos de física por segundo. La opción `--interpolar`
presenta juntos la cámara, la balsa y el personaje. La mezcla se descarta
cuando la línea de visión puede cruzar una pared, en pausa, en los cambios
de partida y al recuperar una marca. La presentación directa sigue siendo
la predeterminada por el coste de respuesta de un paso.

La cámara anticipa paredes, acorta el brazo si hace falta y mantiene en
cuadro la esfera de la cabeza en los 529.200 dibujos de 98 giros. Se
reprodujeron los siete hitos en 585 pasos. El cierre del servidor deja
pendientes la evaluación humana con GPU y mando y la publicación.

[Diseño](design/fase27-v1.md) · [Criterios de cierre](design/fase27-cierre.md) ·
[Panel](design/fase27-cierre-panel.md) · [ADR-0011](adr/ADR-0011-interpolacion-valle.md) ·
[Revisión](fase27-revision.md) · [Informe](fase27-informe.md) ·
[Prueba en PC](fase27-pc.md).

## Fase 28 — Ventana adaptable del Valle del Arco · cierre local

El jugador puede elegir el tamaño inicial, cambiarlo durante una partida
y recuperar el encuadre al restaurar la ventana. La profundidad y las
tres matrices siguen los píxeles físicos sin modificar el paso de juego.
Se corrigieron las lecturas del borde derecho de texturas y superficie
y se añadió el registro de tamaños a los informes de cadencia.

Los 98 giros se comprueban en seis formatos, junto con los siete hitos
en 585 pasos y el regreso al tamaño inicial con la misma imagen. Quedan
pendientes la experiencia con GPU y mando físicos y la publicación.

[Diseño](design/fase28-v1.md) · [Panel](design/fase28-panel.md) ·
[ADR-0012](adr/ADR-0012-ventana-valle.md) · [Revisión](fase28-revision.md) ·
[Informe](fase28-informe.md) · [Prueba en PC](fase28-pc.md).

## Fase 29 — Resolución interna del Valle del Arco · cierre local

El valle permite elegir la resolución de escena sin alterar la ventana,
el encuadre ni el paso de simulación. Se mantiene el dibujo directo al
100 % y se amplía en luz lineal para escalas de 25 a 99 %. Los ensayos
comparan la escena con el dibujo directo a sus mismas dimensiones,
contrastan la captura con un filtro independiente y miden la espera
de la cola y el pase adicional. La elección de escala en GPU física
queda para la comprobación en PC.

[Diseño](design/fase29-v1.md) · [Panel](design/fase29-panel.md) ·
[ADR-0013](adr/ADR-0013-resolucion-valle.md) · [Revisión](fase29-revision.md) ·
[Informe](fase29-informe.md) · [Prueba en PC](fase29-pc.md).

## Fase 30 — Ciclo y presentación del núcleo · cierre local

El motor conduce el paso completo, acepta un intervalo fijo opcional y
conserva la telemetría del reloj real. El presupuesto de iteraciones es
relativo, también tras cargar una partida. La superficie de escena se
gestiona en render. Se distinguen simulación, suspensión y presentación
y se cancelan las grabaciones fallidas. La integración de referencia
de 1.200 pasos usa el ciclo público de `Engine` y cierra la deuda 60.

[Diseño](design/fase30-v1.md) · [Panel](design/fase30-panel.md) ·
[ADR-0014](adr/ADR-0014-ciclo-motor.md) · [Revisión](fase30-revision.md) ·
[Informe](fase30-informe.md) · [Pruebas en PC](fase30-pc.md).

## Fase 31 — Simulación fija y presentación independiente · cierre local

Integración opcional de `GameClock` y `SystemPhase` en el ciclo de
`Engine`. El núcleo permite cero o varios pasos fijos y una presentación
por iteración. El índice persistido identifica la última simulación
confirmada. Se comprueban pausa, escala temporal, avance suelto, cambio
de cadencia, restauración y fallos de recarga con el mundo ECS real.

[Diseño](design/fase31-v1.md) · [Panel](design/fase31-panel.md) ·
[ADR-0015](adr/ADR-0015-simulacion-fija.md) · [Revisión](fase31-revision.md) ·
[Informe](fase31-informe.md) · [Pruebas en PC](fase31-pc.md).

## Registro histórico de pendientes al terminar la fase 22

Tres bloques: lo que deja la Fase 21, lo que dejó la Fase 20 —con **tres entradas
ya cerradas y con evidencia**— y lo que sigue acumulado de antes.

**El punto que no se movía en cuatro fases sí se ha movido, y conviene decir cómo.**
Era que ningún banco de presupuesto conseguía arbitrar en esta máquina: la Fase 20
lo confirmó por segunda vía cuando su `S6` salió SIN VEREDICTO. La Fase 21 sacó
`R6` **arbitrando y en verde**, y no fue por suerte ni por aflojar: hizo falta
medir el **incremental** en vez del total —el ruido del régimen vale 2,823 de
dispersión con nada dibujado, está en los dos brazos y al restar se cancela—,
tres brazos intercalados con la posición rotada, un bloque de suelo por brazo, y
**retirar la banda de deriva** porque pedía una estabilidad térmica que esta
máquina no tiene. Lo que no se ha movido es `S6` en sí: sigue sin arbitrar, con su
dispersión de suelo en 1,696 sobre un límite de 1,30.

### Lo que la Fase 20 deja, con su número

Todo esto está en [su informe](fase20-informe.md) y **ninguna entrada se cierra
por declaración**: la Fase 19 ya enseñó lo que cuesta hacerlo — cerró 24 en bloque
y su propia revisión demostró que una escondía dos corruptores de estado.

1. **El lote por instancia del subsistema 66: medido y no implementado.** El panel
   midió **×39,81** con 64 plataformas (7,8205 ms → 0,2144). El código consulta
   una vez por instancia. La primera versión traía un `by_grid` que agrupaba y
   luego iteraba el grupo llamando una vez por cada una —código muerto con un
   docstring que afirmaba la ganancia, cazado por dos revisores por separado—; se
   **retiró**, y el docstring lo dice como deuda en vez de fingirla.
2. **`ScalarCollider` no tiene variante dinámica**, así que el slice —con **un
   solo cuerpo**— corre por el camino de numpy: **0,61 ms donde podría pagar
   0,019**, un factor **×32,6** medido, y un 40 % del presupuesto de gameplay
   gastado en lanzar numpy sobre arrays de un elemento.
3. ~~**El listón de `consulta_1000` de `S6` está mal puesto.**~~ **CERRADA por
   decisión de la dirección el 2026-08-25**, y no por declaración: el 0,3 está
   retirado y en su lugar va el **0,73 medido** —el ancla del juez 1, la menos
   contaminada de las tres ventanas del panel (las otras dos iban infladas ×1,93
   y ×1,14)—. **No indulta nada, que era la comprobación que hacía falta antes de
   subir un listón:** ejecutado con la constante nueva, `consulta_1000` da
   cociente **2,5549 contra una puerta de 0,7387**, roja por ×3,46, donde contra
   0,3036 fallaba por ×8,4. Deja un **hueco abierto y declarado**: 1,0 + 0,73 =
   **1,73 ms contra los 1,5** que el §4 da a gameplay.
4. ~~**`import_glb` ignora las transformadas de nodo.**~~ **CERRADA por el
   subsistema 70**, con `R1` y sus cuatro sabotajes ejecutados: ignorar la
   transformada del padre separa **29,955 m** contra un suelo de 7,1e-06;
   transformar la normal con `M` en vez de `M⁻ᵀ` mueve `ny` de −0,999945 a
   **−0,689296**; no invertir el winding con `det < 0` deja **12 de 96**
   triángulos con la normal opuesta **mientras los recuentos por clase no se
   mueven**. La referencia lee el JSON con `json.loads` y no importa nada de
   `engine.assets`.
5. **El cuerpo es esfera, no cápsula.** Todo lo medido —incluido el umbral de 2 mm
   a partir del cual el contacto doble deja de existir— es de esfera y **no se
   extrapola**.
6. **Solo transformadas rígidas** en las plataformas. Ahora con guarda (`NotRigid`)
   en vez de supuesto mudo —la revisión midió 6 m de error de ida y vuelta con una
   escala de 2×—, pero la capacidad sigue fuera.
7. ~~**`test_layering` no tiene meta-guardián.**~~ **CERRADA por `R8`**, y con su
   sabotaje ejecutado: se siembra un **paquete vacío** en `src/engine/` y la
   batería tiene que ponerse roja. Borrando dos comprobaciones, **27 verdes → los
   cuatro cortes destapan**. Los nueve paquetes sin entrada la tienen. El propio
   meta-guardián traía un defecto que salió al intentar sembrarle su sabotaje:
   contaba como cubiertos los paquetes **nombrados en la prosa de un docstring**.

### Lo que la Fase 21 deja, con su número

Todo en [su informe](fase21-informe.md), y aquí vale la misma regla: **ninguna se
cierra por declaración**.

1. **N materiales que comparten imagen gastan N capas de textura.** **8,0× de
   VRAM** medido con 8 materiales sobre una 256² única (2.731 KiB contra 349.524 B)
   y 72 subidas en vez de 9. Duele porque es el caso que el encabezado del módulo
   pone como motivación —«veinte materiales comparten un atlas»—, en el eje que las
   clases de tamaño no cubren. No se arregló a propósito: compartir capa exige
   **contar referencias** en `_liberar`, que vive en el camino de recarga en
   caliente de la Fase 5c — el único trozo de `materials.py` que la revisión
   declaró **no** haber auditado.
2. **El hueco de 1,73 contra 1,5.** `MOVIMIENTO_MS` 1,0 más `CONSULTA_MS` 0,73
   pasan del techo de gameplay del §4. Los dos brazos miden escalas distintas y el
   banco no los suma, así que **no es una puerta que falte: es un hueco declarado**.
   De dónde sale la diferencia es decisión de dirección.
3. **`base_vertex` no se puede acotar desde la capa RHI.** Es el único de los cinco
   parámetros de `draw_indexed` que ni la RHI ni el driver validan: medido,
   `base_vertex=4` dibuja otra banda y `1000` no dibuja nada, **las dos con éxito**.
   Acotarlo necesita el stride del buffer de vértices y `WgpuPipeline` solo guarda
   los layouts de enlace. **Declarado en el docstring en vez de prometido.**
4. **El nodo dinámico se aplana como estático.** El cocinado colapsa el grafo, así
   que un nodo que quiera moverse en tiempo de ejecución no tiene dónde.
5. **El slice no corre sobre el bucle de `Engine`**: `correr()` conduce el suyo.
6. **`read_texture_region` y `_read_backbuffer`, alineación.** Defecto anterior a
   esta fase, confirmado por la revisión y no tocado.
7. **El guardián de puertas por absoluto tiene su alcance declarado.** Cierra el
   punto ciego de `TestN1` sobre `tests/` —cero puertas, sin lista de excepciones—
   pero solo mira `assert` con comparación: una puerta expresada con
   `pytest.approx` o dentro de un helper que lanza es invisible, un umbral que sea
   una **llamada** (`t < presupuesto()`) lo descarta por no-constante, y no ve
   tiempos leídos de un JSON en vez de un reloj.
8. ~~**`docs/03-ESTADO-DEL-MOTOR.md` está congelado en la Fase 19.**~~
   **CERRADA el 2026-08-25**: remedido entero contra el repositorio —motor 36.981
   líneas, 1.894 tests, la proporción instrumento/motor del 34 % al **38 %**— con
   la serie de capacidad completada (18–21), `R6` y `S6` en el §4, los ocho
   criterios de la 21 en el §5, y catorce entradas de deuda nuevas. De paso
   corrigió dos números míos: la unidad mezclada en la serie de hallazgos del §7
   y el «+2.125 líneas netas» del informe de la 21, que eran inserciones.

### El candidato para la Fase 22

No es deuda: es capacidad, y la elección es del director.

- **Cápsula, input y animación.** Es lo que separa un cuerpo que rueda de un
  personaje. Las tres piezas existen sueltas —`Gamepad` y `ActionMap` desde la
  Fase 10, `AnimGraph` con skinning y root motion desde la 12— y **ninguna está
  atada al movimiento**.

### Lo que sigue acumulado de antes

1. **La puerta del presupuesto no la decide el motor, y eso es una decisión de
   dirección antes que de código.** El brazo del cociente no arbitró en **48 de 48
   corridas** (1,29–2,61 contra un umbral de 3,03): lo que mueve el veredicto es la
   deriva térmica del denominador. Tres fases han ido puliendo ese instrumento y
   sigue sin poder decidirse por el motor. Las salidas, con lo que cada una
   costaría: **(a)** subir la escala normativa hasta que el cociente signifique
   algo —hoy el motor cuesta *menos* que el bloque de referencia a 2.000 agentes—;
   **(b)** retirar esa puerta y medir otra cosa; **(c)** aceptar que en esta
   máquina el presupuesto no es publicable y decirlo en el §4. Lo que no cabe es
   otra vuelta de instrumento.
2. **El delta: la medida ya está, falta la decisión — y es del director.** La
   Fase 18 midió lo que faltaba (`m65_delta_retirado.py`): **retirar** el delta
   cuesta **~la mitad** que desactivarlo, con los bytes idénticos, así que la
   mitad del coste del brazo «foto» es maquinaria de delta. Y el cruce con C10
   deja el compromiso desnudo: **a la edad de base que el §3 declara (B = 18) C10
   está roja con delta y sin él** (10,89 y 11,09 contra 10,0); solo con **base
   fresca** el delta cabe (8,11) y la foto no (11,09). O sea: **el delta no paga
   en CPU y solo salva C10 en un régimen que el §3 no declara**. Lo que queda es
   decidir qué régimen manda y si el subsistema 48 sigue. Lo demás sigue igual:
   `games/colonia/red.py` emite **0 deltas** y el juego ejecutable no importa
   `engine.net`.
3. **Reducir el número de llamadas: la palanca barata está puesta, el formato
   sigue sin probar.** La Fase 18 entregó la **cadencia por cliente** —50 → **25,0
   llamadas/tick** con **cero fallbacks** a `k=2`, en decenas de líneas— y midió su
   frontera: a `k=3` aparecen 64 fallbacks y a `k=4`, 420, o sea que más allá de 2
   se ahorran llamadas **comprando bytes**. Cuesta latencia: de 50 a 100 ms a
   20 Hz, decisión de producto, y por eso el motor trae cadencia **1** por omisión.
   **Lo que sigue fuera es el formato nuevo** —una llamada por tick en vez de una
   por cliente, con oráculo e identidad byte a byte—, estimado en 800–1.500 líneas
   y **sin implementación de la que sacar la estimación**. Con eso pendiente, el
   derecho al Nivel C (§2) **sigue sin ganarse**.
4. **Las altas por tick siguen sin ser parámetro normativo.** La mitad de este
   punto la cerró la Fase 18: `_inverse_table` ya **no crece con la edad de la
   sesión** —de 8.004.008 a 8.192 B, ×977— porque la tabla se acota por un techo de
   memoria declarado (`MAX_TABLE_BYTES`) y por encima se ordena. La otra mitad
   **no se entregó y la fase no lo declaró hasta su informe**: los cuatro bancos
   que deberían ejercer las altas siguen congelando el conjunto de entidades, y el
   parámetro no está escrito en el §4 de la Constitución, que es donde viven las
   escalas —el diseño decía «§3» y el §3 es Runtime normativo—.
5. **El instrumento que la Fase 17 dejó a medias**: `p99_publicable` necesita
   rederivar su listón para el suelo nuevo —no se rompió, cambió de pregunta—;
   **P4, P5 y P6 viven en un banco que el CI no corre**; P8, P9 y P10 no tienen
   mutante; y **dos criterios cambian de veredicto bajo carga** (el P6 de red y el
   C7 de la Fase 13) sin declararlo. Con el número que lo explica: **×3,09** de
   sensibilidad a contención ajena.
6. **Lo que la Fase 18 dejó abierto de sí misma.** Cuatro cosas, y ninguna es
   grande por separado: **(a)** `HILOS_POR_OMISION = 4` **no se ha revalidado**
   tras cambiar la descomposición a carriles — en el barrido de la revisión 8 salió
   mejor que 4 en las dos escalas, pero con la máquina al 53 % eso no es
   arbitrable; **(b)** el paralelismo efectivo está **acotado a 8 carriles** y el
   pool cuesta ×8 con un hilo; **(c)** `OMP_WAIT_POLICY` es una política
   process-global **sin opt-in**, declarada como enmienda al ADR-0006 y a revisitar
   si el motor se distribuye embebido; **(d)** U1, U0 y U4 publican cifras **sin
   banco en el repositorio** — tienen tests, que atan la conducta, pero no un
   reproductor que publique el número.

7. **Quince constantes castellanas heredadas en once módulos**, que el trinquete
   del idioma no veía porque su troceador desmenuzaba los identificadores
   TODO_EN_MAYÚSCULAS en letras sueltas. El trinquete está arreglado y las quince
   están declaradas; renombrarlas es trabajo mecánico que no cabía en la Fase 18
   sin convertirla en otra cosa.

8. **La deuda de la Fase 12** sigue abierta para el subsistema 44 con C12
   y C13 y para C4. C14 superó las ocho mediciones del servidor en el
   [bloque 104](fase26-informe.md). La fase 17 aplazó el subsistema 44
   al medir la física llana en **10,3388 ms** frente a los 3,0 del §4 y
   verificar que nadie llamaba a `HeightCache`. Abrirlo exige antes aclarar **por qué la
   física llana cuesta 10,34 ms** cuando la Fase 11 la dejó en 1,27 con kernel
   nativo.
9. **El atacante on-path y la cookie sin estado.** Lo primero exige cifrar el
   canal; lo segundo, `HMAC(secreto, source, época)` para que una inundación desde
   muchas direcciones no gaste memoria hasta `max_sessions`.
10. **La recarga en caliente por PNG no cumple el segundo a 2048²**: 6.726,7 ms,
   6,7× por encima. Descubierto en la Fase 17 al decidir la salida de una puerta
   que llevaba fuera del registro desde la Fase 5c.
11. Lo que quedaba del catálogo: **`Ui` compila en cuadrático** —200 widgets
   **35,084 ms**, 1.000 widgets **769 ms**—, que hay que arreglar antes de añadirle
   foco; el criterio de bloom es **inescribible** tal como se planteó (21,35 % de
   desviación contra el mejor gaussiano posible); y detrás, visual scripting y
   editor.
12. **Los hallazgos duros sin arbitrar**: **~30 en la Fase 18 con 3 refutadores,
    54 de 68** en la Fase 17, 16 de 33 en la
    16, 25 de 43 en la 15. No están cerrados: están **sin medir**.

Cada subsistema abre con su propio ADR y cierra con benchmarks contra los presupuestos de la Constitución.

---

## Plan compacto de cierre y evolución (Fases 32–36)

En lugar de abrir una fase por deuda suelta, los pendientes de rendimiento nativo,
render, UI, plataforma, producto y extensiones opcionales se agrupan en
**cinco fases compactas** (cada una con entregables coherentes que comparten
código y banco de prueba).

### Fase 32 — Migración del *Valle del Arco* a `Engine` y validación física

**[Estado de la entrega](fase32-informe.md)** · Ruta de 585 pasos y siete hitos validada en servidor. La prueba física queda preparada para el PC por indicación del director.

**Objetivo:** cerrar el bucle de las Fases 30–31 con un juego real encima y
validar en hardware físico los pendientes de PC.

- Migrar *Valle del Arco* a `Engine(game_clock=GameClock())` + `RenderSurface`,
  eliminando el bucle ad-hoc de `games/plataformas/__main__.py` y aprovechando
  directamente simulación fija, interpolación y escala interna.
- Ejecutar y archivar las mediciones pendientes en PC con **GPU y mando físicos**:
  Fase 25 (en frío), Fase 29 (escalas y ventana), Fase 30 (`RenderSurface`) y
  Fase 31 (interpolación en `Engine`).
- Seguir de cerca `submit_wait_ms` del driver / GPU frente a la CPU activa
  (ya en `~1,17 ms p99` tras `camera_ext.c`).

**Criterio de salida:** *Valle del Arco* corre íntegro sobre `Engine` con la
misma ruta determinista (585 pasos, 7/7 hitos, 0 underruns de audio) y acta de
validación en GPU y mando físicos.

### Fase 33 — Rendimiento nativo y colisión (C o Rust, `METH_FASTCALL`)

**[Estado de la entrega](fase33-informe.md)** · 15 recargas de 2048² por debajo de 1 s en el servidor. La referencia Python sigue disponible.

**Objetivo:** atacar en un solo bloque los cuellos de botella de CPU buscando
explícitamente la optimización en **C o Rust** (extensión nativa CPython con
`METH_FASTCALL`, evitando `ctypes`), donde la ganancia real está entre 10× y 100×.

**Regla de implementación para esta fase:** en cada frente listado abajo,
implementar o evaluar **C o Rust** (comparando ambos con benchmark pareado en
el mismo proceso cuando haya duda, y dejando el que mejor se comporte en
velocidad, precisión y mantenimiento). Como referencia ya existente en el repo
están `src/engine/native/camera_ext.c` (`METH_FASTCALL`, doble precisión en los
cálculos intermedios) y `scripts/build_native.py`. Todo kernel nativo debe
conservar su *fallback* en Python puro para que el motor funcione sin toolchain.

- **Decodificador / desfiltrado PNG nativo (C o Rust):** bajar la recarga en
  caliente de PNG 2048² de `6,7 s` a `< 1 s` (objetivo: decenas de ms) sin
  retener el GIL en Python puro.
- **Colisión y consultas calientes (C o Rust):**
  - Lote por instancia para plataformas móviles (panel de Fase 20: hasta
    `×39,8` con 64 plataformas, `7,82 ms → 0,21 ms`).
  - Variante escalar/dinámica de `ScalarCollider` para pocos cuerpos (`×32,6`
    potencial al evitar el *dispatch* de NumPy sobre arrays de 1 elemento).
  - Barrido de línea de visión (`engine/collision/sweep.py`) acelerado si el
    número de cámaras/cuerpos lo exige, y soporte opcional de transformadas no
    rígidas en plataformas (hoy rechazadas por `NotRigid`).
- **Herramientas `engine.geometry` (evaluar C o Rust):** kernels nativos
  opcionales para operaciones pesadas sobre mallas grandes (`weld_vertices`,
  `ear_clip_2d`, `slice_plane`, `render_preview`) cuando el editor lo demande.
- **Frontera explícita:** no reescribir en C/Rust `render_pass`, `draw_indexed`
  ni `submit_wait_ms`, ya que atraviesan `wgpu-native` (escrito en Rust) y el
  coste restante es del driver/GPU.

**Criterio de salida:** recarga PNG 2048² `< 1 s`; cada kernel nuevo con
comparativa pareada (Python vs C/Rust) y su control nulo, precisión verificada
y *fallback* Python funcional sin toolchain.

### Fase 34 — Render unificado, materiales y UI utilizable

**[Estado de la entrega](fase34-informe.md)** · Comprobaciones de píxeles y navegación simulada. La medición en PC sigue separada.

**Objetivo:** cerrar los huecos visuales y de interfaz en un solo frente de L3.

- **Sombreado unificado en `LevelFeature`:** recibir sombras en cascada y pasar
  por PBR/IBL compartiendo el camino de `InstancedMeshFeature` (sin duplicar el
  shader).
- **Culling espacial visual en `LevelFeature`:** frustum / partición espacial
  para no dibujar siempre todas las submallas.
- **Deduplicación de texturas en `MaterialTable`:** conteo de referencias al
  liberar/recargar para que N materiales sobre la misma imagen no consuman N
  capas de textura (hasta `8×` de VRAM).
- **`Ui` lineal y utilizable:** corregir la compilación cuadrática (`35 ms` con
  200 widgets, `769 ms` con 1.000) a `O(n)` y, encima, añadir foco, navegación
  con teclado/mando y texto editable (si el empaquetado de vértices sigue
  pesando tras pasar a `O(n)`, evaluar bajarlo a C).

**Criterio de salida:** `LevelFeature` recibe sombras/PBR y descarta fuera de
frustum; `MaterialTable` reutiliza capas en texturas compartidas; `Ui` compila
en `O(n)` con foco y navegación por mando verificados.

### Fase 35 — Plataforma, red segura, distribución y herramientas

**[Estado de la entrega](fase35-informe.md)** · Instalación y 39 pruebas de paquete y RHI en verde en Windows y Linux. La matriz de GitHub añade macOS. Sin publicación en PyPI.

**Objetivo:** preparar el motor para uso real fuera de la máquina de desarrollo.

- **Streaming y empaquetado (Fase 5d):** carga progresiva de escenas mayores
  que la RAM, wheel distribuible y decisión del nombre en PyPI (`motor` está
  ocupado).
- **Seguridad en `engine.net`:** cifrado del canal contra atacante *on-path* y
  cookies sin estado (`HMAC(secreto, source, época)`).
- **Multiplataforma:** validar build, tests y RHI en Linux y macOS además de
  Windows 10 + CPython 3.14.
- **Herramientas de autoría:** editor de escenas/niveles y *visual scripting*
  apoyados en `engine.geometry` y la `Ui` ya lineal.

**Criterio de salida:** paquete instalable bajo nombre definitivo, streaming
probado con límite de memoria, canal de red cifrado/HMAC, CI verde en más de un
SO y primer flujo de edición reproducible.

### Fase 36 — Subsistemas avanzados y repetición de partidas

**[Estado de la entrega](fase36-informe.md)** · La repetición cubre el caso de diagnóstico del Valle. El director amplió el alcance en la Fase 37.

La fase 36 priorizó las necesidades de los juegos del repositorio.
Desde la fase 37 también se incorporan capacidades generales por encargo
del director, evaluando **C o Rust
(`METH_FASTCALL`)** en los que tengan coste de CPU significativo (física,
navegación, decodificación de audio) y conservando *fallback* en Python:

- **Física de cuerpos rígidos 3D completa:** rotaciones, tensor de inercia,
  *joints*/restricciones y *ragdolls* (más allá de la colisión actual de
  cápsula/esfera contra malla).
- **Navegación (`NavMesh` / `pathfinding` A\*):** generación de malla navegable
  y búsqueda de rutas alrededor de obstáculos (integrada con `engine.ai`).
- **Audio avanzado:** reverberación/oclusión por geometría y *streaming* de
  formatos comprimidos (OGG/Opus) además de WAV.
- **Efectos de render avanzados:** *bloom* (criterio pendiente), SSAO/TAA, niebla
  volumétrica, *decals* y reflejos en tiempo real (SSR).
- **Ecosistema comercial:** localización (i18n), accesibilidad, *replay* y
  telemetría de partidas, y scripting embebido para *mods* (Lua/WASM).

La fase 36 cerró la repetición con un caso de uso en el Valle, ADR,
benchmark pareado y pruebas propias.

### Fase 37 — Subsistemas de propósito general

**[Estado de la entrega](fase37-informe.md)** · Una misma demostración
ejecuta las cinco capacidades solicitadas sin depender de los juegos.

- Navegación sobre suelo triangulado y rejillas con NavMesh y A*.
- Cuerpos rígidos 3D, inercia, contactos, uniones y figura articulada.
- Lectura progresiva de Ogg Vorbis y Opus con el mezclador existente.
- Traducción de mensajes, números y plurales por idioma.
- Módulos Lua 5.4 y WebAssembly para lógica de juego.

Cada subsistema tiene una interfaz pública, ejemplo, ADR, medición pareada
y pruebas de regresión. La extensión de impulsos C es opcional y se
contrasta con Python. El trabajo de audio de esta entrega cubre los
códecs solicitados. La reverberación, oclusión, efectos de render,
accesibilidad y telemetría de partidas mantienen alcance propio.

### Fase 37b — Presupuesto de física 3D

[Verificación del paso completo](fase37b-informe.md). La figura articulada
de referencia cumple el presupuesto de 1,5 ms en mediana y p99 con el
módulo nativo recompilado en el servidor. El banco compara el paso nuevo
con el solucionador de impulsos de la fase 37 en el mismo proceso.

### Fase 37c — Compatibilidad con CPython sin GIL

[Comprobación de arranque y cierre](fase37c-informe.md). El entorno
opcional usa las dependencias del archivo de bloqueo y verifica el estado
del GIL durante un frame del núcleo en Windows.

---

## Registro de riesgos vivos

| Riesgo | Mitigación estructural |
|---|---|
| Scope infinito sin usuarios (asesino nº1 de motores hobby) | Vertical slice en Fase 6, releases tempranas, cada subsistema justificado por el slice |
| wgpu-py pre-1.0 rompe API o se estanca | RHI aísla todo en L0; pins exactos; plan B identificado (SDL3 GPU) sin implementar |
| Techo de rendimiento real < presupuesto | Fase 1 lo mide antes de construir encima; escalada Nivel C (Cython→Rust) solo con perfilador |
| Free-threading nunca llega a ser viable en el stack | Nada depende de él; scheduler degrada a secuencial |
| Bus factor = 1 | Documentación exhaustiva desde Fase 0, ADRs, releases públicas, motor componible |
