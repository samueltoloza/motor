# Diseño — Fase 7: física de colisión vectorizada (`engine.physics`)

**Estado:** diseño **enmendado por el panel** ([síntesis](fisica-v1-panel.md)), listo para
implementar. **Sale de:** lo que el slice demanda.

Las enmiendas del panel están incorporadas en el texto. Lo que el panel **midió** va
con su número; lo que **no** midió va declarado como tal en §8. Ningún absoluto de
esta página es normativo: lo son los cocientes pareados intra-proceso.

## 1. Por qué esta y por qué ahora

El roadmap dice que el orden de la Fase 7 lo decide **lo que el slice pida**. El
slice pide esto y no otra cosa: en `games/colonia` los agentes **se atraviesan
entre sí y atraviesan los montones**. `mover` avanza en línea recta hacia el
destino y nada le lleva la contraria. Es el defecto visible más grande que queda,
y no hay ningún subsistema de la lista de la Fase 7+ que se note más.

Hay una segunda razón, de arquitectura, pero es más pequeña de lo que este
documento afirmaba antes del panel. La Fase 6 dejó **el patrón, no la broad
phase**: `engine.ai.spatial.SpatialGrid.nearest` está escrito con
`repeat`/`cumsum`/`lexsort`, que es exactamente lo que hace falta para generar
pares sin bucle por celda, y ese patrón ya demostró aquí que funciona — bajó
`nearest` de 5,07 a 2,29 ms **con salida bit-idéntica**.

Lo que **no** se reutiliza es nada en tiempo de ejecución. La rejilla del slice
indexa **recursos** con celda ~9,8 y se reconstruye 1 de cada 8 frames; la física
necesita **agentes**, con celda igual al diámetro, reconstruida cada frame. Las
tres dimensiones son incompatibles y el rebuild de la física es **100 % aditivo**
al frame. Compartir la instancia, además, es un modo de fallo silencioso: si los
conteos coinciden por casualidad la guarda `RhiGridDesincronizada` no dispara y
`nearest` devuelve el objetivo equivocado en el 91–97 % de las consultas, con
`sin_objetivo()` reportando cero.

### Y la deuda del reloj de pared se cierra aquí dentro, no en una fase aparte

Seis fases diciendo «cabe en el frame» sin haber medido nunca *present-to-present*.
La revisión de la 6b dejó una hipótesis que decía p99 de 18,9 a 42,4 ms contra
16,6 de presupuesto. **El panel la deja abierta, no confirmada**: un banco midió
p99 de 27,96–43,11 ms y otro 20,94–25,59 ms sobre la misma máquina y el mismo
binario. En contra hay otro dato ya observado: la nevada sostuvo **59.449 frames
en ~17 minutos**, o sea ~58 fps.

Lo que el panel **sí** resolvió es el mecanismo, y cambia el método: la espera de
driver **no es una causa, es el residuo elástico del período de vsync**
(`corr(cpu_python, esperas)` = −0,566 a −0,765 en dos bancos independientes). La
dicotomía que este documento planteaba —«si la cola está dominada por
`acquire_wait`, el margen real no es el de la tabla»— **no existe**: la atribución
depende de cuánta CPU coma el frame, y se midió entre 5,4 % y 73,4 % sobre el
mismo binario y la misma escena, un rango de 13,6×. Por tanto **la atribución no
se hereda como constante para derivar el presupuesto**. Lo único heredable es la
holgura de esperas de la propia corrida, y por eso el criterio A obliga a
publicarla.

Esto no merece una fase propia —el instrumento son ~15 líneas fuera del motor,
leyendo `engine.gfx.last_frame_stats` desde el bucle, con precedente en
`examples/instanced_cubes.py:286`— pero **sí es la primera tarea de esta**.

## 2. El problema de verdad: el presupuesto es función de la densidad, no de la escala

La tabla de la Constitución §4 no tiene una línea para física. El presupuesto de
ECS es **≤ 3,0 ms** y el slice ya consume, sobre la mediana y medido en 6b:

| agentes | `sim` p50 |
|---|---|
| 2.000 | 1,83 ms |
| 3.000 | 2,29 ms |
| 4.000 | 2,41 ms |
| 5.000 | 2,12 ms |
| 20.000 | 5,67 ms |

Es decir: **quedan entre 0,6 y 1,2 ms para toda la física** sobre las medianas, a
las escalas donde el slice cumple. **Esa tabla no resuelve entre 2.000 y 5.000 y
su propio informe lo declara**: el salto 3.000→4.000 (+0,127 ms) está por debajo
del ruido del control nulo de esa misma serie (0,279 ms de ancho), y de 4.000 a
5.000 el coste *baja*. El extremo inferior del residuo, 0,28 ms, es 1,01× el ruido
del aparato que produjo la tabla. El presupuesto se lee con esa advertencia puesta.

El panel midió la física **completa** —rebuild + pares + narrow phase + 3 pasadas
de separación— pareada intra-proceso contra un `engine.step()` real con posiciones
reales del slice, y anclada a esta tabla. **La escala se declara aquí, antes de
implementar:**

| régimen | agentes | pares/frame | física p50 anclada | disponible | ¿cabe? |
|---|---|---|---|---|---|
| permanente | 2.000 | 851 | 0,89 ms (p10/p90 0,46/3,38) | 1,17 ms | **sí, marginal** |
| permanente | 3.000 | 1.669 | 1,45 ms (0,68/3,75) | 0,71 ms | no, 2,0× |
| permanente | 5.000 | 3.789 | 1,98 ms (0,93/3,85) | 0,88 ms | no, 2,2× |
| apelotonado | 2.000 | 19.404 | 4,30 ms (1,58/15,96) | 1,17 ms | **no, 3,7×** |

**El presupuesto no es función del número de agentes sino de la carga de pares por
frame**: a igual *n*, el apelotonamiento multiplica los pares por 22,8 y el coste
por 4,8. Por tanto el umbral del criterio B se declara **sobre pares por frame**,
no sobre agentes, y la escala soportada de v1 es **2.000 agentes en régimen
permanente**.

En régimen de apelotonamiento la física no cabe a **ninguna** escala medida. Eso
es un resultado publicado, no un defecto oculto: v1 lo declara y la mitigación es
la cota del criterio E, no más presupuesto. El «sí, marginal» de 2.000 se lee como
marginal de verdad: el control nulo `sim`-contra-`sim` a esa escala fue pobre
(0,190/0,875/1,640), porque el paso de `sim` es demasiado corto frente al jitter
de esta máquina.

## 3. Lo que entra en v1

Deliberadamente pequeño. Un motor de física completo es una fase que fracasa.

- **Broad phase** sobre rejilla uniforme propia de la física (§4.1, §4.3).
- **Narrow phase de círculos en XZ** (el slice es un mundo plano): distancia
  contra suma de radios. Sin cajas, sin polígonos, sin 3D.
- **Resolución por separación posicional**, no por impulsos: los agentes de un
  colony sim no rebotan, se estorban. **Tres pasadas de relajación con corte
  temprano**, a la densidad declarada (§4.4).
- **Colisión contra estáticos** (los montones), que es el otro caso que el slice
  necesita. **Ninguna lente del panel lo midió** — es el hueco declarado en §8.1 y
  la primera tarea de medición de la implementación, porque su aritmética es
  distinta (solo se mueve un lado, empuje completo en vez de medio) y los estáticos
  están justo donde ocurre el apelotonamiento de §2.
- La instrumentación, con su control nulo y su sabotaje, desde el primer día.

**Parámetros declarados de la fase** (el panel obliga a fijarlos antes de
implementar, porque de ellos dependen todos sus números):

| parámetro | valor | por qué |
|---|---|---|
| **radio de agente** | **por declarar en la primera tarea** | el slice no lo declara hoy: solo existe `RADIO_LLEGADA = 1,5`, que es otra cosa. El panel midió con R = 0,5 por su cuenta. **Todos los conteos de pares crecen como R²**, así que ningún número de §2 se sostiene sin fijarlo |
| **`cell_size`** | **= diámetro de contacto** | con celda menor el vecindario pierde pares y el residuo mesetea en 0,38–0,51 haga las pasadas que haga |
| **pasadas** | 3, con corte temprano | §4.4 |
| **cota de pares** | p90 de la carga candidata medida | §5, criterio E |

## 4. Las cuatro decisiones, resueltas por el panel

### 4.1 ¿Dónde vive la rejilla? — **Decidido: baja a L2 como `engine.spatial`**

La mudanza se ejecutó sobre una copia del árbol durante el panel: **6 ficheros,
+14/−8 líneas, cero tests rotos**, y coste de rendimiento **cero medido pareado**
(cociente L2/L3 p50 = 0,990 con control nulo 0,997, salida bit-idéntica verificada
antes de cronometrar). La frase «es también lo que rompe imports existentes»
quedó refutada por medición: solo hay tres sitios que importan `SpatialGrid`.

La fase contabiliza dos partidas que la mudanza sí trae y que no son elegancia:
**enmendar la tabla de capas de `docs/01-ARQUITECTURA.md` §5 y el grafo de §2**,
que hoy no tienen entrada para estructuras espaciales, y **un test de capas para
el paquete nuevo** (L2 no importa L3), ocho líneas.

**Física e IA usan dos instancias separadas y está prohibido compartirlas** (§1).

Al bajarla se sustituye `np.argsort(kind="stable")` por un `ndarray.sort()`
in-place sobre clave combinada `celda*(n+1)+indice`: salida bit a bit idéntica
verificada, **1,3–2,2× más rápido y 3,7–7,2× menos pico de asignación** (de
153.624 a 21.309 B a n=2.000; de 374.088 a 70.813 B a n=20.000). No cambia el
algoritmo: cambia quién reserva la memoria.

### 4.2 La generación de pares — **se vectoriza; el riesgo estaba mal enunciado**

Verificado por tres bancos independientes contra fuerza bruta O(n²) en 12 escenas,
incluidas las patológicas (todos en un borde, todos fuera de la rejilla): no falta
ningún par en contacto y media rejilla y 3×3-con-filtro dan la misma lista
canonizada. La prescripción, con todo medido:

- **Expansión por agente**, O(n), **nunca por celda**: la expansión por celda
  recorre `n_celdas` en cada offset y cuesta entre 1,8× y 19× más. Los «11,9 ms a
  20.000 agentes» que se llegaron a publicar eran esa formulación, no el patrón.
- El objetivo se enuncia como **«sin bucle proporcional a las celdas ocupadas»**,
  no «sin un bucle por celda»: un bucle acotado por la ocupación máxima es
  legítimo y de hecho es **el más rápido** (0,39–0,81× contra la formulación sin
  bucle alguno), incluso con `k_max = 749`.
- **`cell_size` = diámetro de contacto**, nunca menor (§3).
- **Medio vecindario** (4 offsets + celda propia) por encima de ~5.000 agentes;
  **3×3 con filtro `i<j`** por debajo. Medido: 0,64–0,69× a favor de media rejilla
  a 20.000, y la inversión a 1,86× en contra a 2.000.
- **Filtro `i<j` obligatorio**: cuesta 3–14 % y divide por 2,54 el trabajo de la
  narrow phase.
- **La cota de pares se evalúa sobre el total de conteos —intra-celda más
  vecinos— antes de expandir nada.** Es exacta (verificada contra el número
  materializado en 12 escenas y 5 escalas), son dos `bincount` ya calculados, y
  hace ejecutable el criterio E tal como está escrito. Una cota evaluada solo
  sobre `sum C(k,2)` intra-celda ve el **13 %** de los pares bajo estampida y
  dejaría pasar la explosión entera.
- **Acumulación del desplazamiento**: dos `np.bincount(..., minlength=n)` **por
  eje**. Si se usa `np.add.at`, obligatoriamente **1-D y con identidad exacta de
  dtype** entre destino y pesos. La creencia de «`add.at` es 10× más lento» está
  refutada (1-D con dtypes casados: 0,70–0,92× `bincount`), pero las dos formas
  malas son caras y **una sale sola en este motor**: la forma `(n,2)` de golpe
  cuesta 2,15× en régimen y 7,56–8,80× apelotonado, y mezclar destino float32 con
  pesos float64 —lo que ocurre solo, porque las posiciones son f32 y cualquier
  escalar de Python promociona— cuesta **8,91× en régimen y 30,41–40,67×
  apelotonado**.

### 4.3 ¿Rejilla o sweep-and-prune? — **Decidido: rejilla uniforme**

Las dos se midieron vectorizadas —**sweep-and-prune también se vectoriza** con
`searchsorted` + `repeat`/`cumsum`, así que ese riesgo no existe— con salida
verificada idéntica y control nulo 0,92–1,07 en nueve escenarios. Cociente del
frame completo rejilla/SAP: **0,200** (homogénea 5.000), **0,089** (homogénea
20.000), **0,500** (apelotonada 5.000), **0,031** (anisótropa 5.000). SAP tiene
además un modo de fallo que no es «degrada» sino **«no ejecutable»**: 89.114.778
candidatos a 20.000 agentes en banda, 57,8× los de la rejilla.

**A 2.000 agentes homogéneos los rangos se solapan (p90 = 1,386) y no se declara
ganadora ahí**, como exige el criterio C.

Dos precauciones que se escriben porque el panel las descubrió:

1. **La comparación se hace sobre mantenimiento + emparejamiento juntos.** El
   mantenimiento aislado da la respuesta **contraria** (SAP mantiene su índice
   1,43–1,70× más barato): medir solo el mantenimiento habría elegido SAP.
2. **Esta decisión viene de una sola lente y no fue reproducida.** El criterio C
   se sigue ejecutando en la implementación; no se hereda de aquí.

### 4.4 ¿Cuántas pasadas? — **Decidido: 3 con corte temprano, a la densidad declarada**

El coste es **lineal exacto** en el número de pasadas (cocientes medidos
1,00/1,99/3,01/4,97/8,01) y a partir de 3 la mejora del peor frame se agota:
0,068–0,092 del diámetro con 3, 0,034–0,072 con 5, 0,033–0,065 con 8. Tres pasadas
cuestan 0,32–0,33 ms a n=3.000 en régimen. El **corte temprano**
(`if not (pen > 0).any(): break`) ahorra 19–48 % en los frames tranquilos y es
obligatorio.

**El número de pasadas no es universal: es válido a una densidad declarada.** A
2,2× la densidad de régimen, 3 pasadas dejan 0,443 de peor frame.

Y en un montón denso la pregunta está mal planteada: **la relajación no converge
con pasadas sino con frames.** Veinte pasadas dejan 89 % de penetración donde 300
frames dejan 8 %, porque Jacobi transporta a razón de medio solape por pasada y el
número necesario escala con el **radio del montón en diámetros**. El residuo alto
en el montón es el comportamiento **correcto**, no un fallo, y el criterio D lo
excluye explícitamente.

Contrapartida buena y medida: la separación posicional es **disipativa**
—`sum(v²)` cae de 2,379 a 0,000227 en 300 frames, y el caso simétrico exacto da
desplazamiento 0,000000 sin jitter—, así que no necesita amortiguación ni límite
de velocidad, y §3 hace bien en descartar los impulsos con restitución.

## 5. Criterios de salida

Falsables en los dos sentidos: un criterio que no puede fallar no sirve, y uno
que no puede pasar tampoco. **Los umbrales marcados «(por medir)» se fijan tras
la línea base del criterio A y quedan escritos antes de implementar.**

| # | Criterio | Falla si |
|---|---|---|
| **A** | **Línea base del reloj de pared**, publicada antes de tocar nada | no se publica *present-to-present* p50/p99 con su dispersión sobre ≥3 corridas **en procesos frescos**, con `acquire_wait_ms`, `submit_wait_ms` y `present_wait_ms`, **con la atribución esperas/CPU y su dispersión entre corridas**, y con la **holgura de esperas p50** de cada corrida; **o** se hereda esa atribución como constante para derivar el presupuesto (§1); **o** la corrida tiene `frames_sin_present > 0`. `dt` va fijo también en la línea base |
| **B** | La física cabe en lo que queda del presupuesto | el sobrecoste, medido **pareado intra-proceso** (física-ON contra física-OFF, alternando muestra a muestra con inversión intra-par y con su control nulo ON-vs-ON publicado), supera **(por medir)** ms **a la carga de pares por frame declarada** (§2); **o** `sim` total pasa de 3,0 ms sobre la mediana con máquina fría; **o** el control nulo no aterriza en 1,00 ± 0,10; **o** el sobrecoste no separa sus rangos del nulo. **El presupuesto no se deriva restando de la tabla de 6b** (§2) |
| **C** | La broad phase se elige midiendo | no se publica el pareado rejilla contra sweep-and-prune con su control nulo, o se elige la ganadora con rangos solapados. El pareado se hace sobre **escenas sintéticas sin estado de módulo** (§8.1) |
| **D** | Corrección: los agentes dejan de solaparse | sobre los frames ≥ *warmup* de la corrida entera: **(1)** la penetración máxima al final de algún frame supera la tolerancia declarada, expresada como **fracción del diámetro** y a la **densidad declarada** —el apelotonamiento se mide aparte, en *frames hasta disolver*, no en penetración instantánea—; **o (2)** la mediana de pares resueltos por frame es **0**; **o (3)** algún agente termina fuera del AABB del mundo; **o (4)** el desplazamiento máximo por frame supera la cota declarada. Los cuatro se publican por separado. Se cuenta aparte `pares con |d| < eps` (agentes exactamente coincidentes: punto fijo real del solver, aún no observado en el slice). El verificador es el **barato** —reutilizar la lista de pares del frame, 2,4–9,5 % del paso—, válido mientras `cell_size` ≥ diámetro y el desplazamiento por pasada ≤ radio |
| **E** | La cota de pares tiene fallback contable y **no absorbente** | se alcanza la cota y no se publica; **o** un agente que la alcanza queda sin resolver dos frames seguidos. **La cota se dimensiona contra la carga medida (p90 de pares candidatos por frame)**, no contra un número redondo, y se evalúa **antes de expandir** (§4.2). La política de descarte es aleatoria sin reemplazo o rotatoria, **nunca «los primeros N»** (racha máxima medida: 7 contra 1 con cota holgada, 74 contra 17 con cota apretada). Se publica la **racha máxima** y el histograma de racha por agente (18 µs/frame a n=3.000), y un **umbral de pico de memoria**: bajo convergencia sobre el almacén se midieron 48.336.973 pares y 1.108,6 MiB de pico en un solo frame |
| **F** | Asignación por frame bajo techo declarado | no se mide `tracemalloc.reset_peak()` **dentro del bucle, una vez por frame**, publicando pico por frame p50/p90/máx sobre ≥200 frames **con el neto al lado**; **o** el techo no se deriva del control nulo (frame con la física sustituida por `pass`); **o** el p90 por frame cruza el techo. **El crecimiento del pico sobre la corrida entera no es una medida válida**: es invariante en el número de frames (48.552 B tanto para 1 frame como para 10.000 que asignan 480 MB) |
| **G** | El instrumento nace con su sabotaje | los benchmarks no traen control nulo **y** al menos dos corrupciones sembradas que el criterio tenga que cazar, ejecutadas y publicadas. **Una corrupción cuyo cociente de separación contra la física sana sea < 2× en el estadístico que el criterio usa no cuenta como cazada**: el factor 0,5 perdido —una de las dos que este documento propone sembrar— da 0,96× en el residuo p50, o sea ligeramente *mejor* que la física sana, y solo se separa por el desplazamiento, que es la guarda (4) del criterio D |
| **H** | El slice lo usa y se ve | `games/colonia` no consume la física; **o** el JSON del arnés no publica `pares_candidatos_total`, `pares_resueltos_total`, `penetracion_max_frame` y `frames_con_penetracion_sobre_tolerancia`; **o** `pares_resueltos_total == 0`; **o** el número de agentes sostenible no se re-publica con el coste añadido, medido pareado ON/OFF |

El criterio **G** no viene del roadmap: viene de que las dos últimas revisiones
adversariales encontraron **26 defectos y ninguno en el motor**. Todos estaban en
los aparatos de medir. El panel lo confirmó una tercera vez: **el criterio D, tal
como estaba redactado, lo pasaba una física que teletransporta a los 2.000 agentes
620 m fuera de un mundo de ±60 m resolviendo cero pares**, con penetración 0,0000.
Las guardas (2) y (3) son las que lo cazan.

Los contadores del criterio H **no son alcance nuevo**: son los mismos que el
criterio B necesita para el pareado ON/OFF y que el criterio D necesita para su
guarda (2). Es un trabajo, no tres.

## 6. Lo que esta fase NO hace

- **Nada de 3D.** Círculos en XZ. El slice es plano.
- **Sin rotación, sin cuerpos rígidos, sin restricciones, sin *continuous
  collision*.** Un agente rápido puede atravesar una pared fina y se declara.
- **Sin masas ni fuerzas.** Separación posicional, no dinámica.
- **Sin rebanado de la colisión por frame.** Rechazado por el panel: rebanar
  decisión es barato porque un agente que no reelige sigue yendo a algún sitio,
  pero **un par sin resolver se atraviesa**, que es el defecto exacto que la fase
  existe para arreglar.
- **Sin mecanismo de desempate para agentes exactamente coincidentes.** El punto
  fijo del solver es real y está ejecutado (10.610 pasadas, distancia 0,0), pero
  con la regla literal de `mover` los pares coincidentes fueron **0 en 180 frames
  y tres densidades**. Se cuenta (criterio D); no se resuelve.
- **No arregla la deuda heredada**: cocientes del kernel de IA, criterio 5,
  spawn/despawn de `Recurso` en caliente y máquina fría siguen abiertos, salvo lo
  que los criterios A y B obliguen a medir en frío.
- **No reabre el release.** Sigue parado por decisión, y bloqueado por el nombre.

## 7. Riesgos

- **~~La generación de pares no se vectoriza~~.** Refutado: se vectoriza, y el
  panel lo verificó contra fuerza bruta O(n²) en 12 escenas. **El riesgo real es
  el contrario**: se vectoriza y aun así el coste de la física completa excede el
  residuo por encima de 2.000 agentes y en **todo** régimen de apelotonamiento.
- **La colisión contra estáticos no está medida por nadie** y entra en v1. Su
  aritmética es distinta y los estáticos son los montones, o sea justo donde
  ocurre el apelotonamiento que ya no cabe. Es el riesgo mayor que queda vivo.
- **La densidad hace estallar los pares** alrededor de los montones, que es donde
  el slice se juega su conservación: ×22,8 pares y ×4,8 coste a igual *n*. La cota
  y su fallback son la mitigación y son criterio de salida, no un detalle. El modo
  de fallo peor no es de tiempo sino de **memoria**: 1.108,6 MiB de pico en un
  frame bajo convergencia sobre el almacén.
- **El radio del agente no está declarado** y todos los conteos de pares crecen
  como R². Se fija en la primera tarea o los números de §2 no significan nada.

## 8. Deuda de verificación declarada

### 8.1 Huecos que el panel no cubrió

1. **Colisión contra estáticos**: cero medición en las seis lentes (§3, §7).
2. **Rebuild incremental** (mover solo los agentes que cruzan de celda): la salida
   obvia al coste del índice, sin medir.
3. **Máquina fría**: sigue sin existir una sola medición en frío en el proyecto.
4. **Gauss-Seidel o coloreado contra Jacobi**: sin medir. No se puede afirmar que
   Jacobi sea la elección correcta, solo que tiene la curva publicada.
5. **Hot reload** con una rejilla de física como global de módulo.
6. **El arrastre de estado de módulo de `gameplay.py`** (`_turnos`, `_grid` y los
   contadores de fallback sobreviven a `engine.close()`): dos corridas en el mismo
   proceso divergen con `max|dif| = 39,08` aunque el código sea idéntico. **Rompe
   el pareado del criterio C** si los dos brazos se montan sobre el slice en un
   solo proceso — de ahí la prescripción de escenas sintéticas en C.
7. **La decisión de §4.3** viene de una sola lente, sin reproducir.
8. **La descomposición exacta de la espera de pared** solo se puede medir hoy con
   vsync puesto: `WindowConfig.vsync` no lo lee nadie y `_wgpu.py:567` configura la
   superficie sin `present_mode`.

### 8.2 Estado del aparato durante el panel

Portátil i7-1065G7 de refrigeración pasiva (1.298 de 1.498 MHz al arrancar),
Windows 10, CPython 3.14.6, numpy 2.5.1, BLAS a 1 hilo, **todo headless** salvo la
lente del reloj de pared, con **seis jueces en paralelo** sobre la misma CPU e
iGPU. La inflación está medida y es grande: el `sim` del motor salió entre 1,3× y
5,9× su p50 documentado según la lente, y a 2.000 agentes una lente midió el mismo
slice entre 3,90 y 28,05 ms.

**Ningún absoluto de este documento es normativo.** Lo son los cocientes pareados
intra-proceso con su control nulo publicado, los hechos estructurales del código y
las verificaciones de salida. Los milisegundos anclados de §2 son cocientes
multiplicados por la tabla de 6b y heredan toda su incertidumbre. La línea base en
frío del criterio A **sigue sin existir y hay que hacerla**.
