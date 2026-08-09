# Fase 11 — informe

**Diecinueve subsistemas. Veintiún criterios obtenidos, dos que no arbitran.**
Los dos que no arbitran —C16 y C22— no fallan: es que su sabotaje no separa de
su camino sano, y un criterio cuyo sabotaje no separa no verifica nada. Está
medido y declarado en vez de resuelto eligiendo la corrida favorable.

Diseño: [fase11-v5.md](design/fase11-v5.md), enmendado por
[su panel](design/fase11-v4-panel.md). Revisión adversarial:
[fase11-revision.md](fase11-revision.md), con sus **23 defectos cerrados**.
**1.024 tests** con `--hardware`.

Commits: `3821e50..55c87e9`.

---

## 1. Qué se entregó

| # | Subsistema | Módulo | Criterio |
|---|---|---|---|
| 16 | Frontera nativa, carga y degradación | `engine.native` | C6 ✅ |
| 17 | Colisión nativa | `engine.native.colision` + `colision.c` | C3 ✅ · C4 ✅ · C5 ✅ |
| 18 | Construcción reproducible | `scripts/build_native.py` | C7 ✅ |
| 19 | `asignar_objetivos` medido por dentro | `games.colonia` | C8 ✅ |
| 20 | Consulta `nearest` nativa | `engine.native.vecino` + `nearest.c` | C9 ✅ · C1 ✅ |
| 21 | Transform completo (rotación y escala) | `engine.render.transform`, `.vertex` | C10 ✅ · C2 ✅ |
| 22 | Física de juego y raycast | `engine.physics.motion`, `engine.spatial.raycast` | C11 ✅ · C12 ✅ |
| 23a | Importador de esqueletos y clips | `engine.assets.skeleton` | C13 ✅ |
| 23b | Skinning en GPU | `engine.render.skinning` | C14 ✅ |
| 24 | Partículas GPU-driven | `engine.render.particles` | C15 ✅ |
| 33 | Dibujo indirecto en la RHI | `engine.rhi` | (soporte de C15) |
| 25 | Escenas y prefabs, `World.clear()` | `engine.ecs.prefab`, `.world` | C17 ✅ |
| 26 | Mando y mapeo de acciones | `engine.platform.gamepad` | C18 ✅ |
| 27 | Atenuación por distancia | `engine.audio.listener` | C19 ✅ |
| 28 | Tiempo de juego y pausa | `engine.core.gametime`, `engine.ecs.systems` | C20 ✅ * |
| 29 | Lectura de backbuffer | `engine.rhi`, `engine.runtime` | C21 ✅ |
| 30 | Readback asíncrono del picking | `engine.picking` | C22 **no arbitra** |
| 31 | Estado de módulo declarable | `engine.serial.scratch` | C23 ✅ |
| 32 | Barrido de escala y techo | `benchmarks/s27_barrido_escala.py` | M1 publicado |
| — | Presupuesto de GPU | `benchmarks/s25_presupuesto_gpu.py` | C16 **no arbitra** |

\* C20 obtenido **con su condición enunciada**. Ver §4, F1.

El diseño agrupaba en siete unidades de diferimiento. **No se difirió ninguna.**

---

## 2. Los números

Máquina de referencia: i7-1065G7 + Iris Plus, portátil pasivo, estado térmico no
controlado y declarado en cada banco. Los deterministas salen clavados; los
tiempos van con su banda.

### C1 — Presupuesto de simulación

Puerta: `python_total` p50 ≤ **6,0 ms** a 5.000 agentes, headless. Venía de
**8,0971 ms**.

| corrida | total p50 | física p50 |
|---|---|---|
| 1–4 (cierre de U1) | **4,8261 / 5,1865 / 5,0628 / 5,3868 ms** | 1,9254 / 1,9229 / 2,0346 / 2,0808 |
| numpy (el sabotaje) | 8,0971 ms | 4,5027 |

Sabotaje adicional exigido por el criterio: forzar física cada 4 frames baja el
p50 a 5,13 ms **y suspende igual**, porque `frames_con_fisica/frames` deja de
valer 1,0.

### C2 — Extracción con el transform puesto

Puerta sobre el **incremento**, no sobre el absoluto:

| n | base | completa | incremento | puerta |
|---|---|---|---|---|
| 5.000 | 0,1801 ms | 0,2481 | **+0,0583** | 0,10 |
| 20.000 | 0,2188 ms | 0,4092 | **+0,1672** | 0,25 |

Pasa con margen, y **la predicción del panel era optimista**: había estimado
+0,032 a +0,052. El sabotaje entrelazado cuesta 75× y 174× más CPU.

### C3, C4, C5 — El kernel nativo es la misma física

A 5.000 agentes y 10 pasos, **desviación 0,0 exacta** entre los dos caminos:
2.383 candidatos y 1.215 resueltos en ambos, penetración idéntica. C3 pedía 5 % y
1 %. Determinismo (C4): 0,0 exacta entre 1, 2, 4 y 8 hilos.

### C7 — Construcción reproducible

Dos construcciones consecutivas dan el mismo hash **solo con `/Brepro`**: sin él,
MSVC estampa la hora en la cabecera PE y daban `e78b29d3dab9eabb` contra
`451cc72057525095`. El criterio exigía *definir* «reproducible», y sin ese flag no
se cumplía.

### C8, C9 — `asignar_objetivos`

Reparto a 5.000 agentes, con la suma cerrando el total al **0,44 %** (C8 pedía
5 %): `nearest` 83,8 %, `depositar` 7,1 %, `rederivar_destinos` 3,1 %, desempate
2,1 %, rebanada 1,5 %, rejilla y preludio 1,2 % cada uno.

### C10 — La entidad rotada está donde la geometría dice

Silueta dentro de **1 px** a 0, 30, 45, 90 y 137°. El ancla está **calculada a
mano** —cubo con escala (2, 1, 0,5) girado 90°: 160 px de ancho y 640 de alto—
porque comparar la GPU contra la CPU es tautológico si comparten el error de
orden. Con el sabotaje, 240 px de error.

### C11 — El raycast acierta lo que la fuerza bruta

Índices idénticos a la fuerza bruta. Tras **RAY-1** (§4) el banco corre **20
semillas** en vez de una, más una escena de muro pegado al borde:

| escena | discrepancias |
|---|---|
| 20 semillas × 1.000 rayos | **0** |
| muro al borde, 500 rayos, camino de C | **0 / 500** |
| ídem, camino de Python | **0 / 500** |
| n = 5.000 y n = 20.000 | **0 / 1.000** cada una |

Coste (`s23_raycast`, 5.000 entidades, máquina cargada tras la suite):
nativo **1,6143 µs/rayo** [1,0412 … 2,9910], Python 88,823 µs, cociente **55,0×**
sobre esa corrida. Con la máquina ociosa el cociente sube a ~110×; ese factor dos
entre estados térmicos es la razón de que el número viva en el banco con su banda
y no en un docstring (ver R-c en §4).

**Diferencia declarada:** el índice es idéntico, la distancia **no**. C calcula en
float32 y Python promueve a float64: 77,73592 contra 77,73865, o sea 3,5e-5
relativo.

### C12 — La caída libre cae como la física dice

`dt = 1/60`, 60 pasos, contra `h = ½·g·t² = 4,90332`:

| integrador | altura | error |
|---|---|---|
| Euler explícito (el *sabotaje*) | 4,82160 m | **1,667 %** |
| Euler semi-implícito (el *declarado por el diseño*) | 4,98505 m | **1,667 %** |
| **Verlet de velocidad** (el implementado) | 4,90332 m | **0,000 %** |

El diseño v5 declaraba semi-implícito, que **yerra la misma magnitud que su
propio sabotaje** con el signo cambiado: el criterio era infalsable en los dos
sentidos a la vez y el panel lo dio por bueno sin ejecutarlo.

### C13, C14 — Esqueletos y skinning

C13: identidad exacta contra el `.glb` construido por el propio banco. El
sabotaje —ignorar al padre— deja la `mano` 3,0 unidades fuera de sitio.

C14: error por debajo de **1e-4 relativo a la diagonal** de la caja envolvente, a
cuatro instantes del clip. Tras **G1** (§4) el banco ejerce además **escala en el
hueso**, que no ejercía: con `diag(1,4,1) @ Rz(30°)` la normal correcta está a
**60,945°** de la que daban GPU y oráculo, que coincidían entre sí a 2,98e-8.

### C15 — Partículas GPU-driven

100.000 partículas con emisión, integración y dibujo indirecto, **cero bytes de
readback por frame**. Tras **X2** el contador vive en la RHI y no en el método que
hace la lectura, así que cuenta readbacks y no llamadas a un método.

Tras **G3**, la emisión lleva acumulador de resto. Antes:

| tasa | 60 frames, antes | ahora |
|---|---|---|
| 600/s a 60 fps | 600 | 600 |
| 59/s | **0** | 59 |
| 30/s | **0** | 30 |
| 100/s a 144 fps | **0** | 41 |
| 1.000/s | 960 (−4 %) | 1.000 |

### C16 — Presupuesto de GPU: **no arbitra**

| partículas | corrida A | corrida B | dentro de 1,5× |
|---|---|---|---|
| base | 1,1043 ms | 1,2456 ms | — |
| 25.000 | 1,34× | 1,19× | sí / sí |
| **50.000** | **1,56×** | **1,46×** | **NO / SÍ** |
| 1.000.000 (sabotaje) | 14,90× | 15,67× | no / no |

La línea base se mueve un 13 % entre corridas y el margen a 50.000 es del 4 %: **la
dispersión de la máquina es mayor que lo que se mide**. Lo que sí queda
establecido es el presupuesto de **25.000 partículas** a 800×500 con tamaño 0,08,
donde las dos corridas coinciden, y que el sabotaje suspende por 14–15×.

### C17 — Cargar y descargar cien veces no acumula

100 ciclos de crear y destruir 5.000 entidades: de **500.000 ranuras** a **5.000**
— las del ciclo 1, igualdad exacta. `alloc_fresh_block` ignoraba la free-list
«porque el camino masivo es vectorizable solo con índices contiguos»: la premisa
era falsa, lo que exigía contigüidad era **una línea**.

### C18, C19 — Mando y audio

C18: la misma acción desde teclado y desde mando produce la misma secuencia
completa pulsar–mantener–soltar. **Limitación declarada**: en glfw el mando es
sondeo, así que una pulsación sub-frame no se puede recuperar; C18 vale para ≥ 1
frame y el sub-frame se declara incumplible en vez de fingirse.

C19: ley `(d₀/d)²` acotada dentro de `d₀ = 1,0`, error del **búfer de salida** por
debajo del 1 % sobre la década. Reconciliado con C4 de la Fase 10: la potencia se
conserva al barrer azimut **normalizada** a la ganancia de distancia.

### C20 — El tiempo de juego se detiene

60 frames de pausa, checksum bit-idéntico. El sabotaje `dt = 0` **no es una
pausa**: los datos no se mueven ni un bit —se comprueba— y el checksum cambia,
porque declarar `write=` incrementa la versión de la tabla y las versiones viajan
en el checksum (versiones 2 → 62).

Escala: 120 frames a 0,5 producen **los mismos 60 pasos** que 60 a 1,0, bit a bit,
porque la escala actúa sobre el acumulador y no sobre el paso.

Tras **F1**, el criterio va enunciado con su condición. Ver §4.

### C21 — La imagen final es observable

Verificado **por color**: un clear a (0,25 0,5 0,75) da el BGRA (225, 187, 137,
255) que predijo el panel, entregado ya como RGBA (137, 187, 225, 255). La
codificación sRGB se fija con un número: 0,5 lineal son **188**, no 128.

Con esto cae la mutación `C17-tonemap-de-la-fuente-equivocada`, que sobrevivió a
la campaña entera del slice de la Fase 10 por falta de este camino.

### C22 — El picking no bloquea el frame: **no arbitra**

Tres repeticiones de 300 frames, tasa de bloques de audio perdidos:

| caso | p50 | rango |
|---|---|---|
| una asíncrona | 0,0 % | 0 – 0,41 % |
| cinco asíncronas | 0,0 % | 0 – 1,04 % |
| cinco **bloqueantes** (el sabotaje) | 0,0 % | 0 – 0,16 % |

La puerta literal —cinco ≤ una— se cumple y **el sabotaje no separa**: los tres
rangos se solapan. A 640×400 y con el anillo de 8 bloques (21,3 ms), cinco
`read_buffer` de 8 B caben en el plazo. Subir la carga hasta que separe sería
elegir el banco por su resultado.

Latencia del camino asíncrono: **2,0 frames** p50, la declarada.

### C23 — C5(d) de la Fase 10, obtenido

| caso | divergen | checksum igual |
|---|---|---|
| motor de hoy (`load_game` con scratch) | **0 de 400** | **sí** |
| sin restaurar el reloj | 14 de 400 (3,5 %) | no |
| con el scratch reiniciado | 216 de 400 (54,0 %) | no |

Cierra el hallazgo más incómodo de la Fase 10: **el mundo no era la partida**.
Guardar y cargar el `World` daba checksum idéntico —`07df05a86abe004f`— y 21 de
400 agentes se comportaban distinto. El formato no tenía defecto; fallaba la
premisa.

### M1 — El techo (medición, no criterio)

Reejecutado hoy, ya con los arreglos de la revisión dentro:

| agentes | p50 | del presupuesto | dispersión |
|---|---|---|---|
| 2.000 | 0,6048 ms | 3,6 % | [0,5817 … 0,6279] |
| 5.000 | 0,8407 ms | 5,0 % | [0,7852 … 0,8962] |
| 20.000 | 1,9861 ms | 11,9 % | [1,8010 … 2,1713] |
| 32.000 | **3,1160 ms** | **18,7 %** | [2,7095 … 3,5225] |

(La corrida de cierre de U7, con más rondas, dio 0,767 / 1,229 / 3,326 / 3,998 ms.
Las dos coinciden en lo que importa: el techo no aparece.)

**EL TECHO NO SE ENCONTRÓ**, y decirlo importa. El barrido llegó a 32.000 —la
capacidad declarada de la colonia— con el frame al 19 % del presupuesto. Lo que se
agotó fue la escena, no el motor. «32.000 caben» y «32.000 es el máximo» son
afirmaciones distintas.

**Enmienda propuesta a la Constitución §4**, con lo medido y no con la
extrapolación: el techo declarado es ~5.000 entidades activas y está medido que
caben **al menos 32.000**. Ese ~5.000 es de la Fase 6b, cuando `asignar_objetivos`
era el 56 % del frame y todo era Python; los subsistemas 17 y 20 lo bajaron a C.

---

## 3. Lo que se midió porque el director preguntó

A mitad de fase el director preguntó por qué no había vuelto a usar C desde U1.
La respuesta honesta era la segunda de las dos que ofreció: **no había medido**.
Medido entonces, lo que la Fase 11 añadió y corre por frame:

| ruta | coste | del frame |
|---|---|---|
| raycast, 1.000 rayos | **77,86 ms** | 4,7× el frame entero |
| animación, 100 personajes | **30,73 ms** | 1,8× el frame |
| integrar 20.000 cuerpos | 0,300 ms | 1,8 % |
| rotar 20.000 vectores | 0,505 ms | 3,0 % |
| atenuación de 64 voces | 0,036 ms | 0,2 % |

Los tres últimos estaban vectorizados y caben. Los dos primeros no, y eran
justamente los dos que nunca puse en un banco.

**La animación bajó 11,6× sin tocar C** (30,73 → 1,24 ms a 30 huesos × 100
personajes; 6,5× a 60 huesos). La Constitución fija el orden de escalada
—vectorizar primero— y ahí ni siquiera había hecho lo primero. El paso que lo
resolvió no fue el obvio: componer por nivel **empeoró** con 5 huesos (13,36
contra 10,17 ms), y ese fallo fue el que reveló que el coste es **por llamada a
numpy**, no por hueso. `global_poses_many` posa m personajes con las mismas 16
llamadas que uno solo.

**El raycast sí era un caso de C** (`ray.c`): un DDA es un recorrido escalar con
salida temprana por rayo y no se vectoriza sin materializar candidatos.

---

## 4. La revisión adversarial, y los 23 defectos

Panel de 14 agentes en siete dimensiones. 28 hallazgos brutos → **23 defectos
únicos**: 14 confirmados sin matiz, 13 matizados, 1 refutado. Informe completo en
[fase11-revision.md](fase11-revision.md).

**La frase honesta del panel:** esta vez no dominó el fallo de cálculo, dominó *lo
que no tiene quién lo mire*. De los 23, **5 eran el aparato de medir en sí**, **11
eran trampas latentes en API pública sin un solo llamante en el árbol** y solo **7
tocaban un camino que el motor recorre hoy**.

Todos cerrados en `5ffa153`, `f3b2bc4` y `55c87e9`. Los que cambian algo que este
informe afirma:

| id | qué era | el número |
|---|---|---|
| **T1** | Las 16 ranuras del picking asíncrono compartían un uniforme: N consultas de un frame devolvían la del **último** punto | 1 de 2 mal en los dos órdenes → 0 de 2 |
| **RAY-1** | El raycast no alcanzaba impactos con el contacto fuera de la caja exacta. **C y Python fallaban idéntico**, así que la comprobación cruzada era ciega por construcción | 458/500 con muro al borde; 3 de 20 semillas suspendían |
| **N2** | `_step_nativo` copiaba `pos` no contiguo y resolvía sobre la copia | numpy 800 agentes movidos, nativo **0**, contadores idénticos |
| **G3** | `int(tasa · dt)` sin acumulador | 59/s → 0 partículas para siempre |
| **SCR-1** | `restore_all` era asimétrico: faltar una pieza era error, faltar un módulo entero era silencio | 15 de 400 agentes divergiendo con `load()` sin lanzar |
| **G1** | El oráculo de C14 repetía el error de la GPU en la normal | GPU y oráculo a 2,98e-8 entre sí y a **60,945°** de lo correcto |
| **T2** | La división por la escala no la verificaba nada | la mutación `n/s → n·s` sobrevivía a los 953 tests |
| **N4** | `out_cells` contaba pasos del DDA, no celdas abiertas | coste ×21,8 con el contador marcando **12 en los dos casos** |
| **R-b** | El guardián de C5 corría solo en C desde que existe el Nivel C | reintroducido el defecto original, los 107 tests seguían verdes |
| **F1** | C20 decía «bit-idéntico» a secas y su banco eligió un sistema de solo lectura | 2 de 4 formas de sistema PRESENTATION rompen la bit-identidad |
| **R-c** | El «114,2× / 0,694 ms» **no lo producía ningún banco** del repositorio | ver C11 arriba |

**F1 no se arregla: se enuncia.** La pausa garantiza bit-identidad **si y solo si
los sistemas de presentación no mutan el mundo**, ni en datos ni en estructura. No
es una limitación del schedule —`phases` filtra exactamente lo que se le pide—: es
la definición de «presentación». El banco tiene ahora los cuatro casos medidos,
**incluidos los dos que no cuadran**: una cámara que itera una vista de escritura
(datos idénticos, versiones 1 → 61) y un spawn+despawn de saldo cero
(generaciones 0 → 60).

**R-c es la lección de la Fase 9 por tercera vez.** El número no era falso —cae en
la dispersión de tres corridas ociosas—; falsa era la forma de publicarlo: una
sola corrida, sin banda, desde un script que borré. El arreglo no fue cambiar la
cifra sino que el banco la mida.

---

## 5. Deuda declarada

1. **C16 y C22 no arbitran.** Ninguno de los dos tiene hoy un banco cuyo sabotaje
   separe. Subir la carga hasta que separe sería elegir el banco por su
   resultado, así que se dejan como están y se dice.
2. **Los WGSL siguen con identificadores en castellano.** La Constitución §5b y su
   puerta (`test_idioma.py`) cubren identificadores **de Python**. `cam.arriba` y
   `cam.derecha` viven dentro de cadenas WGSL y quedan fuera; es incoherente y
   está sin pagar.
3. **La puerta del idioma sigue siendo una lista a mano** (X4). Se le añadieron
   las cuatro raíces que el refutador midió como agujero real, pero la categoría
   —raíz castellana fuera de la lista pasa como inglés— no se cierra añadiendo
   palabras. Lo que la hace útil es el trinquete, y ese sí funciona: `derecha`
   salió de la DEUDA porque el test lo exigió.
4. **`SkeletonAsset` no tiene jerarquía de prefabs ni morph targets**, y
   `import_skeleton` rechaza `CUBICSPLINE` en vez de aproximarlo.
5. **Lo que la revisión recortó por presupuesto** está listado en su §5 y no se ha
   auditado desde entonces: la cadena de compilación, el ancho de banda de los
   dos streams nuevos, `dispatch_indirect`, el ejecutor **paralelo** con `phases`
   (todo F1 se midió con el secuencial), y la recarga en caliente de verdad.
6. **Seis hipótesis sin ejecutar** en la §4 de la revisión. No cuentan como
   hallazgos y no se han convertido en ninguno.

---

## 6. Lo que esta fase enseñó, en tres líneas

**Un banco que elige el caso donde su propio defecto es indetectable es el modo de
fallo dominante de este proyecto.** Van once fases. Esta vez fueron seis: C11 con
una sola semilla, C15 con 600/s a 1/60 (= 10,0 exacto), C14 con un oráculo que
repetía el error de la GPU, C10 con mallas de normales axiales, C20 con un sistema
de solo lectura, y C5 con un guardián que llevaba dos fases sin ejecutar la línea
que vigilaba.

**Y tres veces, arreglándolos, mi propio banco tampoco discriminaba** —H2, H3 y
S22-4—, lo cual dice que la campaña de mutación no es una formalidad del proceso:
es la única parte que comprueba el resto.
