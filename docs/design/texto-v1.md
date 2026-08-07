# Diseño — Fase 9: texto y overlay de métricas (`engine.text`)

**Estado:** diseño **enmendado por el panel** ([síntesis](texto-v1-panel.md)),
listo para implementar. **Sale de:** lo que el slice pide.

Las catorce enmiendas están incorporadas. Lo que está **medido** va con su
número; lo que es hipótesis va marcado. **Ningún absoluto de este documento es
normativo**: los cuatro bancos del panel difirieron hasta 9× en los tiempos
absolutos de la misma clase de trabajo. Lo normativo son los cocientes pareados
con su control nulo y su suelo de detección.

## 1. Por qué esta

`games/colonia` **no puede decir nada**. Se observa por el color de los cubos, y
cada número de este proyecto se lee de un JSON **después** de la corrida. Eso
choca con el nicho que la Constitución §1 declara —*«REPL e introspección
completa dentro del juego en ejecución»*—: el hot reload existe desde la Fase 5a,
la introspección no puede existir sin texto en pantalla. Y para colony sims,
estrategia y roguelikes el texto **es el género**.

Tensiona además tres cosas que el motor nunca ha probado: **un asset generado en
caliente**, **contenido que cambia entero cada frame** y **muchos draws
pequeños**, que es donde la Constitución §4 pone el límite.

## 2. El problema que era: no había con qué rasterizar una fuente

La lista blanca del Nivel A está **cerrada** (Constitución §2) y no contiene
ninguna librería de fuentes; la stdlib tampoco. Ampliarla exige **enmienda
constitucional**.

**Resuelto sin tocarla.** El panel construyó el camino entero: 42 glifos, **46
líneas de datos de trazos** (207 segmentos) y **~90 de rasterizado y métricas**,
importando `numpy` y nada más. Cubre el HUD real del slice: 34 caracteres
distintos usados, **ninguno fuera de la fuente**.

## 3. Lo que entra en v1

- **Fuente y atlas** (L2): trazos en código, rasterizador de **campo de
  distancias por segmento**, métricas.
- **Batch de texto** (L3): cadena → geometría → **un solo draw**.
- **UI en modo inmediato mínima**: etiqueta, panel, barra.
- **Overlay de métricas del slice**, que es el consumidor y el criterio.
- La instrumentación con su control nulo y su sabotaje, desde el primer día.

**Y como primera tarea, la línea base en máquina fría** (criterio H), pendiente
desde la Fase 1.

## 4. Las cinco decisiones, resueltas por el panel

### 4.1 ¿De dónde salen los glifos? — **(c), fuente vectorial en código**

| camino | coste **medido** | qué renuncia |
|---|---|---|
| (a) Atlas cocinado fuera | cero código | un binario en el repo que nadie puede regenerar |
| (b) Mapa de bits embebido | ~55 líneas | un tamaño, un estilo; el atlas cuesta 20–45× menos, o sea 8 ms **una vez** |
| **(c) Vectorial en código + campo de distancias** | **46 líneas de trazos + ~90 de rasterizado**, no 150+150 | solo los glifos dibujados a mano |
| (d) Parser TTF propio | el parseo hasta contornos son **101 líneas de `struct`** que leen 397 de las 477 fuentes de `C:\Windows\Fonts` | ver abajo |

**El motivo de excluir (d) no es el que este documento escribía.** No son
«300–500 líneas de parser»: es **teselar cuadráticas y un rasterizador de relleno
con regla de winding**, que (c) no necesita porque los trazos no tienen interior.
Más el riesgo que no se nombraba: (d) obliga a depender de una fuente del sistema
en ejecución o a meter un TTF en el repo — **exactamente el binario opaco que se
le reprocha a (a)**.

**`scanline` se sustituye por `campo de distancias por segmento`, y no es un
detalle de implementación.** Con distancias, cobertura y SDF salen del mismo
array: `cobertura = clip(0,5 + (semianchura − d)·px)` y `sdf = semianchura − d`.
El scanline honesto —cada segmento a un cuadrilátero convexo, relleno por
intervalos de fila, vectorizado, salida verificada con IoU p50 0,984— es **1,6× a
2,3× más caro**. El rasterizador que regala el SDF es además el barato.

**El SDF no es un pase extra.** Su coste marginal medido es **1,03×–1,21× contra
un suelo de detección demostrado de 1,40×**: indistinguible de cero, **no cero**.
Por tanto el atlas **se construye una vez a un tamaño base y todos los cuerpos
salen de él**.

**El cuadrilátero y las UV se derivan del rectángulo en em de la celda, nunca de
una celda reconstruida en píxeles del destino.** Con remuestreo en coordenadas em
el relleno es irrelevante (errores idénticos con pad de 1 a 8 px y de 0,03 a 0,25
em) y basta 1 px. Con la celda reconstruida en píxeles, el mismo atlas pierde
40/35/13 glifos a 8/12/16 px **y el texto sigue pareciendo texto**.

**Cuerpo mínimo del HUD: 16 px_em** — el máximo de los dos suelos medidos (el
criterio A no discrimina por debajo de ~14–16 px; la legibilidad por 1-NN con
perturbación de medio píxel se rompe a 10 px). **Anchura de trazo con suelo de
1,0 px**, o a 8 px seis glifos (`E F H I L T`) nunca alcanzan cobertura 0,5.

**Coste del atlas, una vez al arrancar:** 4,08 / 6,56 / 9,94 / 29,04 ms a celda
de 16 / 24 / 32 / 48 px, con SDF incluido.

### 4.2 ¿Un draw o muchos? — la pregunta estaba mal planteada

La que este documento hacía —«¿a partir de cuántos glifos deja de compensar
reconstruir el buffer?»— **no tiene punto de cruce**: la caché por cadena empata
en el mejor caso y **pierde 6,997×** en el caso que el HUD es. Se cierra en §6.

**El presupuesto que se temía es trivialmente holgado**: el atlas de 96 glifos a
celda 48 px son 216 KiB en R8, y 500 glifos instanciados son **6.000 B** contra
los 448.064 B que el slice ya sube y los 2.097.152 de `MAX_BYTES_PER_FRAME`.

**La RHI no expone mezcla alfa** —`PipelineDesc` no tiene campo `blend`, y hay 0
apariciones de `blend` en todo `src/` y `games/`— **y esta fase no la añade**. El
texto se compone **en el fragment shader contra el panel opaco**:
`mix(color_panel, color_tinta, cobertura)` y sobrescribe. Error de centroide
0,013–0,020 px, contra 0,12–0,22 px del umbral duro con `discard`.

Dos consecuencias: **los quads de glifo no pueden solaparse** (sin mezcla, el
segundo borra la tinta antialiaseada del primero: 0 px de solape → 0,0011 px de
error; 3 px → 1,6148), lo cual con HUD monoespaciado y quad = celda de avance se
cumple por construcción; y **el verificador del criterio A resta el suelo de
cuantización a 8 bits** antes de calcular centroides, o el fondo sesga 0,2770 px.

**El overlay dibuja DENTRO del pase «escena», no en pase propio.** El pase de
escena abre su `ColorAttachment` sin `load=` y el defecto es `LoadOp.CLEAR`, así
que un pase propio abierto en `extract()` —el truco de la Fase 8— lo **borraría**
el pase de escena inmediatamente después. Va con
`DepthState(compare=ALWAYS, write=False)`.

**El orden de registro de features es normativo y el overlay va el último, con un
test que lo fije**: hoy `Engine.add_feature` son tres líneas sin docstring ni
orden, la arquitectura no lo menciona, y registrarlas al revés falla **en
silencio**.

### 4.3 ¿Dónde vive? — **como estaba escrito**

Fuente, atlas y métricas a **L2**; batch, pipeline y pase a **L3**. La enmienda
que subía el batch a L2 se rechaza por la regla que este mismo apartado impone:
**un consumidor, no dos** — y «pasa el chequeo de imports» no es «no está
acoplado»: el layout de vértice de L0 dicta orden de columnas, dtype y stride.

**El segundo consumidor está ejecutado, no es teórico**: `generate_mips` y
`write_texture_asset` de `engine.assets.images` corren hoy sobre un atlas de
glifos **sin GPU** (10 mips en 1,24 ms; `.mtex` de 436.920 B en 12,34 ms).

Dos prescripciones que salieron de ejecutarlo: **el atlas se cocina sin comprimir
y sin cadena de mips.** Con BC1 las manchas conexas del atlas pasan de 68 a 537 y
el borde del glifo se mueve hasta 4,60 px — el criterio A se cae solo — y los
mips mezclan celdas vecinas. **El camino por defecto del cocinado es comprimir**,
así que hay que decirlo.

El atlas de L2 devuelve un `ndarray` y **no nombra su `TextureFormat`**: el enum
vive en L0 y el chequeo de capas lo caza. Quien elige el formato es la feature de
L3, igual que `engine.assets` con `COOKED_RGBA8`. Es la convención vigente.

### 4.4 ¿Inmediato o retenido? — **inmediato, y el retenido no empata: pierde**

Contra un inmediato **vectorizado** y a la tasa de cambio real del HUD (**90,6 %
de los widgets a 20, 96,9 % a 60, 99,1 % a 200**), el retenido cuesta **7 % a
29 % más**, y solo gana por debajo del ~15 % de cambio, régimen que un HUD de
contadores no visita.

**El eje que sí mueve el número no es inmediato/retenido: es por-widget contra
una pasada por frame.** Por eso el contrato se escribe aquí: **`label(x, y,
texto)` solo ENCOLA, y hay un único `flush()` al final del frame.** Componer
etiqueta a etiqueta cuesta **4,16×** y **+0,144 ms, el 9,6 % de la partida
«resto»**.

**El `flush()` no tiene por qué ser vectorizado.** El efecto vive en el coste
fijo por llamada de numpy con lotes de 15 elementos: un bucle Python puro sobre
los mismos 176 glifos, verificado idéntico, cuesta **0,094 ms (6,3 % de la
partida) y asigna 248 B/frame**, por debajo de los ~881 B de un pase RHI.
Prescribir la vectorización forzaría además el camino que más asigna.

### 4.5 ¿Cómo se mide que el texto es correcto? — con tres prescripciones que faltaban

La intuición era correcta y **las tres decisiones que la hacen funcionar estaban
mal o ausentes**:

1. **El referente no puede ser `pluma + avance/2`.** Sobre 12 cadenas del HUD a
   16/24/32 px y con las dos reglas de asignación posibles: cociente F(i)/nulo
   **p50 0,56–0,99**, **0 de 36 casos** alcanzan el 2×, y en la mitad de las
   rondas **el texto corrupto puntúa mejor que el correcto**. La causa es
   estructural: el centroide depende de la **forma**, y `avance/2` no sabe nada
   de ella. Se sustituye por **`pluma_i + centroide analítico del glifo`**,
   geometría cerrada sobre los datos de trazo, que entra en la tabla de métricas.
2. **La regla de asignación de tinta a glifo decide el instrumento, y no estaba
   escrita.** Con la banda `[pluma, pluma+avance)` el suelo del nulo es 3,06–6,16
   px y caza 5–7 de 12; con **la caja del glifo declarada en las métricas,
   ensanchada media anchura de trazo**, el mismo referente y la misma imagen dan
   nulo **0,70–0,78 px** y cazan **12 de 12 con cociente p50 7,79 / 13,25 /
   16,20×**. Las cajas de glifos contiguos no se solapan por construcción
   (0,646 em contra 0,714 de avance).
3. **La no-circularidad no se demuestra publicando un nulo bajo: se demuestra
   inyectando un defecto en el rasterizador.** Con la celda del atlas espejada en
   x, el centroide analítico separa **7,81× en 12/12**; una tabla de offsets
   rasterizada con el mismo rasterizador da **1,00× en 0/12** — ciega por
   construcción. Y sobre F(i) las dos referencias funcionan igual, así que **F(i)
   no distingue un instrumento honesto de un espejo**.

## 5. Criterios de salida

| # | Criterio | Falla si |
|---|---|---|
| **A1** | **El texto está donde dice la métrica** | el centroide de tinta de algún glifo se desvía de `pluma + centroide analítico` más de **(por medir)** px, **con la tinta asignada por la CAJA del glifo** (§4.5); **o** no se publica el **defecto inyectado** —celda del atlas espejada— demostrando que la referencia lo ve. Sin esa inyección, un nulo bajo no prueba nada |
| **A2** | **El texto tiene las piezas que dice la fuente** | el número de manchas de tinta **8-conexas** no coincide con la **suma por glifo de componentes declarada en la tabla de métricas**, a **≥16 px_em**. El conteo contra «glifos no vacíos» **lo falla un render perfecto** en cuanto la cadena lleva `:` o `%` (6 de 6 cadenas, a los cuatro tamaños). La conectividad vale 3,6–3,75× y se declara. Por debajo de ~14 px el estadístico **no es monótono** (9→20, 10→22, 11→12, 12→15, 13→11) y no admite umbral. **El número de componentes se DECLARA y se VERIFICA contra el render sano, no se deriva del contorno**: dos bancos del panel midieron lo contrario sobre fuentes distintas |
| **B** | **Un draw, no uno por glifo** | `draws` crece con el número de glifos; **o** las instancias emitidas no coinciden con los glifos no vacíos; **o** la tinta del pase no es > 0. Se publican **draws, llamadas RHI, instancias y tinta** para 10, 100 y 1.000 glifos. Con la redacción anterior pasaban dos sistemas rotos: el que emite 0 quads pero llama a `draw` (draws [1,1,1], tinta [0,0,0]) y el que no llama (draws [0,0,0] — **cero también es constante**). Los 1.000 glifos son margen de 5,7× sobre el HUD real, no la carga |
| **C** | **El coste cabe en la partida de «resto»** | el sobrecoste ON/OFF pareado con inversión de orden supera **(por medir)** ms; **o** el nulo no aterriza en 1,00 ± 0,10; **o** el **IC al 95 % por bootstrap de la media geométrica** de los cocientes por ronda solapa con el del nulo. Se publican p10/p50/p90 **como dispersión, no como test**, la tasa de falsos positivos, y el **suelo de detección demostrado** con un control positivo publicado antes del resultado |
| **D** | **Asignación por frame bajo techo declarado** | el pico por frame con `reset_peak()` dentro del bucle cruza el techo, con el neto al lado. **El techo NO sale del control nulo** —el nulo de asignación es 0 B y cualquier overlay lo cruza— y **no se fija antes de elegir el camino de composición**. Abanico medido: **248 B** (bucle Python, indistinguible del control negativo) — **17.169 B** (vectorizado con scratch y `out=`) — **33.237 B** (vectorizado ingenuo). Preasignar la salida no resuelve: el 100 % del pico son temporales |
| **E** | **El atlas se construye una vez** | `generaciones_totales_de_atlas` distinto de **1** tras el calentamiento; **o** la fracción de tinta del atlas es 0,0000; **o** no se publica. `regeneraciones == 0` **lo satisface un atlas que no se construye nunca**, y ese sistema entrega texto invisible |
| **F** | **El instrumento nace con su sabotaje** | no se ejecutan y publican tres corrupciones con la regla de la Fase 7 (**la que no separa por 2× en el estadístico que el criterio usa no cuenta como cazada**): **(i)** índice de glifo desplazado un slot —**la caza A1 y solo A1**, con el referente analítico—; **(ii)** avance horizontal a cero —la caza A2, 14,50× en 12/12—; **(iii)** el pase dibuja un quad vacío, `draws > 0` con cero tinta —la caza B—. Publicar «tres cazadas» sin decir **cuál caza cuál** es lo que la Fase 8 tuvo que corregir |
| **G** | **El slice lo usa y se lee** | sobre ≥N frames, se **decodifica el valor de la imagen** y se compara **con el contador leído del ECS**, no con la cadena que se decidió pintar. Falla si la tasa de desajuste es > 0, si los valores distintos leídos son 1, o si no se publica el coste ON/OFF. Con la redacción anterior pasaban **cuatro** sistemas: sano, congelado, desfasado y el que pinta otro contador. El observable los separa (sano 562 valores / 0 desajustes; congelado 1 valor; desfasado 561 valores pero 0,9350 de desajuste; equivocado 600 valores y 1,0000) — **hacen falta los dos números**. Y el referente es el contador: comparar contra la cadena pintada da 0,0000 de desajuste **en las cuatro**, que es la trampa de la Fase 8 reproducida por accidente. **Los números del HUD son los del frame N−1** por construcción, y hay que decirlo |
| **H** | **La línea base en frío**, deuda de ocho fases | no se publica el **par (p50 sostenido, p50 en reposo)** de `sim` y `python_total` con sus **p10/p50/p90 de medianas de bloque** sobre ≥10 min, el **checksum que demuestre carga idéntica**, y el **micro-reloj de plataforma** junto a cada número; **o** el enfriado no es una **puerta medida** |

### 5.1 Por qué el criterio H necesita procedimiento y no reloj

«Máquina fría» **no es un estado que se declare mirando el reloj**. Medido: tras
cesar la carga, el p50 del mismo bloque vale 1,0869 / 1,8905 / 2,3980 / 1,8664 /
1,0964 / 1,9839 / 2,3985 ms en minutos consecutivos **con el proceso dormido** —
cinco de siete **por encima** de la mediana bajo carga. El pico térmico va
**retrasado** (2,4391× a los 2,5 min de cesar) y el retorno tarda ~9 min, con
rebote a 1,2409× un minuto después.

Por tanto: **(1)** ≥10 min sin carga y nada más corriendo; **(2)** una sonda de
coste constante antes y después, con su cociente publicado — si se separa de
1,00 ± 0,10 la corrida se descarta por deriva; **(3)** p10/p50/p90, porque con
p90/p10 ≈ 1,98× una mediana sola no dice nada; **(4)** declarar que **90 s de
carga bastan para mover la plataforma 2,44×**, o sea que el propio calentamiento
del motor invalida la condición de frío para la corrida siguiente.

**La magnitud es 1,02×–1,17×, no 1,73×**: medido pareado desde el arranque del
banco —que es la condición que H de verdad crea— los primeros 200 ms son 0,8526×
del sostenido y a partir de t>2 s el cociente es 0,9797×. El 1,73× corresponde a
un ciclo de trabajo del 0,4 % que ningún banco reproduce. **H no es inejecutable:
es media hora y una redacción.**

## 6. Lo que esta fase NO hace

- **Sin ampliar la lista blanca.** Ninguna dependencia nueva.
- **Sin parser TTF** (§4.1).
- **Sin caché por cadena.** Medido: con 0 % de líneas variables empata (1,025,
  dentro del nulo); con 100 % —que es lo que un HUD es— **pierde 6,997×** y
  acumula 2.480 entradas en 620 frames, o sea fuga además de coste. Es la caché
  de la Fase 6 otra vez.
- **Sin retención.** No por simplicidad: es **7–29 % más cara**.
- **Sin mezcla alfa en la RHI.** No se toca `PipelineDesc` (§4.2).
- **El atlas se cocina sin comprimir y sin mips** (§4.3).
- **Sin minúsculas en v1.** El HUD del slice es todo mayúsculas; con minúsculas
  la fuente pasa de 42 a ~68 glifos, el atlas sube ~58 % y los pares duros
  (`a/o`, `l/I`, `c/e`) no se han medido.
- **Sin internacionalización, sin layout automático, sin foco, sin REPL.**
- **No arregla la deuda anterior** salvo lo que el criterio H obliga.

## 7. La deuda que se cierra aquí dentro

- **La línea base en frío** (criterio H), pendiente desde la Fase 1.
- **El criterio E de la Fase 8**, que quedó *no obtenido*. **No se declara
  inmedible: se arregla cambiando el estadístico.** El test por solape de
  percentiles poblacionales tiene un suelo asintótico que **no se estrecha
  añadiendo rondas** (1,0505× con el ruido del nulo, 1,1409× con el de la rama);
  frente al efecto observado (1,126×) su potencia con 7 rondas es **0,549**, y
  con media geométrica + IC bootstrap sube a **0,899**. Y **el nulo tiene que
  correr en las mismas posiciones de la secuencia que el par medido y sufrir la
  misma inversión**: hoy ocupa siempre las posiciones 3 y 4, así que mide la
  deriva 3→4 con signo fijo mientras el cociente arrastra la 1→2 más el efecto.

### Deuda que se nombra y NO se toca

**Constitución §4.1 dice «con la máquina fría» y el informe de la Fase 1 dice que
«la cifra sostenida es la única honesta para un juego corriendo de continuo».**
El conflicto es real y merece su propio trámite: **una enmienda constitucional no
entra por la puerta de atrás de una fase.**

Y el **formateo de cadenas por frame contra Constitución §5**, que lo prohíbe
explícitamente en código por-frame. La caché de enteros **no resuelve** (1.054 B
contra 1.076 B, con p99 peor por el crecimiento del dict): la única salida limpia
es un camino `int → dígitos` que escriba índices de glifo en un buffer
preasignado sin crear `str`. **Si no se decide antes de implementar, se
implementa con f-strings y la revisión adversarial lo devuelve.**

## 8. Riesgos

- **El criterio A se mide sobre una imagen**, y la Fase 8 demostró dos veces que
  ahí se esconden los errores. Este diseño nace con tres prescripciones que el
  panel tuvo que añadir porque sin ellas el instrumento no discriminaba.
- **«Un solo draw» no está verificado.** Nadie abrió ventana en el panel. Que el
  quad instanciado produzca `draws` constante es un razonamiento sobre la RHI
  existente, **no una medición**. Pendiente de verificación en serie.
- **La legibilidad no es un número.** El criterio mide posiciones y componentes,
  no calidad percibida: **esta fase no demuestra que el texto sea bonito.**
- **El alcance se estira solo.** Layout, widgets, foco, i18n y REPL están a un
  paso cada uno, y §6 existe para que ese paso sea explícito.
