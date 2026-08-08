# Fase 11 — La simulación cabe, y el instrumento alcanza (v3)

**Diseño v3. SUSTITUIDO por la [v4](fase11-v4.md)**, que amplía el alcance a
diecisiete subsistemas: a los diez de rendimiento e instrumento se le suman los
siete de funcionalidad de juego. Este documento se conserva por su §2, que es el
inventario de deudas con su medición.

Con el alcance ampliado por el director. Sustituye a la
[v2](fase11-v2.md), que a su vez reescribió la [v1](fase11-v1.md) tras su
[panel](fase11-v1-panel.md). Estado: *pendiente de panel*.

- **v1** — «la simulación vive en la GPU». Rechazada: seis bloqueantes.
- **v2** — «la simulación cabe en el presupuesto». Correcta pero pequeña: cuatro
  subsistemas.
- **v3** — lo de la v2 **más** las tres deudas que llevan una fase entera
  declaradas y que esta fase puede pagar sin desviarse.

**Diez subsistemas en cinco unidades.** El alcance lo elige el director conociendo
el historial: la Fase 10 entregó once sin diferir ninguno.

---

## 1. La tesis de la fase

Dos frases, y la segunda es la que la amplía:

1. **La simulación tiene que caber en el presupuesto a la escala que el proyecto
   declara** — 5.000 agentes, Constitución §4. Hoy son 8,0971 ms contra 6,0.
2. **Y el instrumento tiene que alcanzar a lo que el motor hace.** La Fase 10
   cerró con tres huecos de instrumento medidos y ninguno se ha tocado: nadie
   puede mirar la imagen final, el picking bloquea el frame, y el subcriterio
   conductual del guardado sigue sin obtenerse.

Las dos van juntas porque **son el mismo tipo de trabajo**: la primera acelera lo
que el motor hace, la segunda hace observable lo que el motor hace. Y las tres
deudas del punto 2 tienen número medido, que es lo que las hace elegibles.

---

## 2. El problema, con los números que ya existen

### Presupuesto, a la escala declarada

| Agentes | `python_total` p50 | Física p50 | ¿Cabe en 6,0? |
|---|---|---|---|
| 4.000 | 5,8088 ms | 3,1948 | **sí** |
| **5.000** | **8,0971 ms** | **4,5027** | no, por **1,35×** |
| 20.000 (control positivo) | 27,0789 | 21,9207 | no, por 4,5× |

### De qué está hecho el frame

| Partida | A 20.000 | Fracción |
|---|---|---|
| Colisión | 21,92 ms | 81 % del frame |
| **`asignar_objetivos`** | **4,31 ms** | **65,5 % de lo no-físico · 56 % del presupuesto** |
| `mover` | 0,98 | 15,0 % de lo no-físico |
| `decidir` | 0,61 | 9,2 % |
| `recolectar` | 0,57 | 8,6 % |
| `necesidades` + `colorear` | 0,11 | 1,6 % |

**Dos partidas explican el 95 % del frame**, y las dos tienen la misma forma:
recorrer una rejilla uniforme por agente. La colisión ya tiene su kernel medido;
`asignar_objetivos` no.

### Las tres deudas de instrumento, con su medición

| Deuda | Número que la declara |
|---|---|
| **La imagen final no es observable** | La RHI no lee el backbuffer. La campaña de mutación del slice dejó viva `C17-tonemap-de-la-fuente-equivocada`: **ninguna prueba del proyecto puede detectarla** |
| **El picking bloquea el frame** | Encadenar consultas en un frame vacía el anillo de audio: **18 de 296 bloques** perdidos contra 6/379 con una por frame |
| **C5(d) sin obtener** | **15 de 400 agentes** divergen tras cargar; el estado ECS es bit-idéntico. Lo que queda es scratch de módulo del gameplay |

---

## 3. Qué se construye

| # | Subsistema | Unidad |
|---|---|---|
| **16** | **`engine.native`** — descubrimiento y carga de la biblioteca, con degradación limpia a Python puro si no está | U1 |
| **17** | **Colisión nativa** — el kernel de S19/S19b promovido a `src/`, detrás de la interfaz de `engine.physics` | U1 |
| **18** | **Construcción** — script reproducible, artefacto fuera del control de versiones, fallo con mensaje útil | U1 |
| **19** | **`asignar_objetivos` medido** — su reparto interno, que nadie conoce | U2 |
| **20** | **Consulta `nearest` nativa** — la misma técnica del kernel fusionado, aplicada al 56 % del presupuesto | U2 |
| **21** | **Lectura de backbuffer** — la RHI gana el camino que hoy no existe | U3 |
| **22** | **Readback asíncrono del picking** — la mitad de la enmienda E4 que la Fase 10 no entregó | U3 |
| **23** | **Estado de módulo declarable** — el gameplay declara su scratch para que el guardado lo alcance | U4 |
| **24** | **Barrido de escala** — la escala máxima que cumple, hasta que falle | U5 |
| **25** | **El techo, enmendado o confirmado** — con número, no con suposición | U5 |

### Por qué el 20 es el subsistema que justifica ampliar

`asignar_objetivos` gasta sus 4,31 ms consultando `SpatialGrid.nearest`: por cada
agente, recorrer los anillos de celdas alrededor de su posición hasta encontrar
recurso. **Es la misma forma que la colisión** —recorrido de rejilla por agente—
y por tanto la misma técnica: un kernel fusionado que no materializa candidatos.

No es una idea nueva de esta fase: es la técnica que ya está medida, aplicada a
la partida que queda. Y **no se puede hacer sin el 19**: atacar sin el reparto
interno es adivinar cuál de las cuatro cosas que hace el sistema es la cara.

### Lo que NO entra

- **El estado no se mueve a la GPU.** El ECS sigue siendo la fuente de verdad.
- **La IA no se toca.** Medida en la Fase 6: su coste es menor que el ruido.
- **El scratch de módulo no se elimina, se declara.** Reescribir el gameplay para
  que no tenga estado es otro proyecto; que el motor pueda *alcanzarlo* es esta
  fase.
- **La GPU sigue aplazada**, con sus números en el expediente (§8).

---

## 4. Unidades de diferimiento

| Unidad | Contenido | ¿Diferible? |
|---|---|---|
| **U1** | 16 + 17 + 18 — frontera, colisión, construcción | **No.** El kernel sin frontera es dependencia dura; la frontera sin kernel no sirve |
| **U2** | 19 + 20 — `asignar_objetivos` medido y atacado | **No entre sí**: atacar sin medir es adivinar. Sí como bloque |
| **U3** | 21 + 22 — instrumento: backbuffer y picking asíncrono | Sí, cada uno por su lado |
| **U4** | 23 — el scratch declarable | Sí |
| **U5** | 24 + 25 — barrido y techo | **No.** El techo sin barrido es una opinión |

Si hay que recortar se recorta **por unidad entera y se dice**, empezando por el
final: U5, U4, U3. **U1 y U2 son la fase.**

---

## 5. Criterios de salida

Doce. Todos falsables, todos con umbral y sabotaje, ninguno depende de otro — que
es el defecto que el panel encontró en la v1.

### C1 — El presupuesto a la escala declarada

**`python_total` p50 ≤ 6,0 ms con 5.000 agentes**, headless, mundo 220×220, radio
0,5, recursos = 0,4·N, estado térmico declarado y máquina en silencio. Hoy:
8,0971 ms.

- **La física corre en TODOS los frames**: se publica `frames_con_fisica/frames`
  y vale 1,0. Sin esta cláusula el criterio se pasa con física cada 4 frames
  (5,13 ms p50 medidos) sin que nadie gane nada.
- **Sabotaje**: forzar el camino de numpy suspende (8,0971 ms medidos).
- Se publica p50 (umbral), p99 (dispersión) y el suelo de plataforma.

### C2 — El kernel nativo resuelve la misma física

Contra numpy, misma escena y semilla, con el verificador **honesto**:
penetración residual dentro del 5 %, pares resueltos dentro del 1 %, desviación
de posición p99 ≤ 1 % del radio.

- **Sabotaje**: un kernel que mire solo la celda propia rompe las tres puertas.
- **No se exige identidad bit a bit contra numpy**: el orden de acumulación no es
  el mismo y la suma en coma flotante no es asociativa.

### C3 — Determinismo

Mismo estado bit a bit tras 120 frames entre corridas, **y el resultado no
depende del número de hilos**. Ya medido: desviación 0,0 exacta entre 1, 2, 4 y 8.

- **Sabotaje**: sustituir el acumulador por hilo por escrituras compartidas.

### C4 — El fallback en Python puro vive y se prueba

Requisito del ADR-0002 que la enmienda **no** relaja. El banco corre las dos
implementaciones y las compara (es C2); el camino de numpy es el que se usa si la
biblioteca no está.

- **Sabotaje**: borrar la biblioteca no puede romper ningún test que no declare
  `requires_native`.

### C5 — La frontera nativa está aislada

El motor arranca y pasa la suite entera **sin la biblioteca**, en una máquina sin
toolchain. Ningún módulo fuera de `engine.native` importa `ctypes`.

- **Sabotaje**: un `import ctypes` en `engine.physics` falla el test de capas,
  como ya pasa con wgpu y glfw.

### C6 — La construcción es reproducible

Un script construye desde cero y **falla diciendo qué falta** si no hay
toolchain. El artefacto no entra en control de versiones. Se publican los flags
y **por qué** cada uno: `/O2` sí, `/fp:fast` **no** —reasociar sumas cambiaría lo
que C2 compara—.

### C7 — `asignar_objetivos`, medido por dentro

Reparto publicado: reconstrucción de rejilla (1 de cada 8 frames), consulta
`nearest`, re-derivación de `_destinos`, desempate de reserva. Con su fracción
del presupuesto a 5.000 agentes.

- **Sin puerta de rendimiento, a propósito**: sin el reparto, cualquier umbral
  sería inventado. La puerta es que **exista el número**, y es requisito de C8.

### C8 — La consulta `nearest` nativa da los mismos objetivos

Los índices que devuelve el kernel nativo son **exactamente los mismos** que los
de numpy (son enteros y la consulta es determinista: aquí sí se exige identidad),
y el sistema baja **≥ 2×** a 5.000 agentes.

- **Sabotaje**: un kernel que recorra un anillo de menos tiene que cambiar los
  índices **y** empeorar la fracción de agentes con destino, que la colonia ya
  publica (`fraccion_con_destino`, hoy 0,957).
- **Cláusula anti-autoengaño**: si el reparto de C7 dice que `nearest` no es la
  partida dominante dentro del sistema, este criterio **se sustituye** por el de
  la partida que sí lo sea, y se dice.

### C9 — La imagen final es observable

La RHI gana lectura de backbuffer, y con ella **un test que caza el defecto que
hoy nadie puede ver**: el tone mapping leyendo la fuente equivocada.

- **Sabotaje declarado y ya identificado**: es `C17-tonemap-de-la-fuente-equivocada`
  de la campaña de mutación del slice, que **sobrevivió** por falta de este
  camino. El criterio se cumple cuando esa mutación pasa a estar cazada.
- Se publica el coste de la lectura y se declara que es de test, no de frame.

### C10 — El picking no bloquea el frame

Encadenar **cinco** consultas de picking en un frame no puede perder más bloques
de audio que una sola.

- Medido hoy: **18 de 296** bloques encadenando, contra 6/379 con una por frame.
- **Sabotaje**: volver al camino bloqueante reproduce los 18/296.
- Se publica la latencia añadida: un readback asíncrono responde N frames más
  tarde, y ese N es parte del resultado, no un detalle.

### C11 — C5(d), obtenido

**0 de 400 agentes divergen** tras guardar y cargar, sobre el slice real de la
colonia, con el scratch de módulo declarado por el gameplay y restaurado por el
motor. Hoy: 15/400.

- **Sabotaje**: no declarar una de las piezas del scratch tiene que reproducir la
  divergencia. Es lo que hace que la lista declarada sea verificable en vez de
  una promesa.
- **Riesgo declarado**: el control de la Fase 10 midió que **reiniciar** el
  scratch empeora diez veces (216/400). Restaurarlo mal es peor que no tocarlo.

### C12 — El techo, con número

Se barre la escala **hasta que falla** y se publica la máxima que cumple, con su
dispersión. Si supera los ~5.000 que declara la Constitución §4, se propone la
enmienda **con el número**; si no llega, se dice igual.

- **La escala máxima es un resultado, no un aprobado.** 20.000 se mantiene como
  **control positivo**, que es el papel que le dio la Fase 6b.

---

## 6. Riesgos declarados

| Riesgo | Qué se sabe | Mitigación |
|---|---|---|
| **El ~4,87 ms es una suma, no una medida** | 1,27 medido + 3,60 derivado por resta | C1 mide `python_total` integrado |
| **Dos implementaciones que divergen** | Es el coste real del Nivel C: cada cambio hay que hacerlo dos veces | C2 las compara en cada suite |
| **La toolchain es una dependencia de desarrollo nueva** | MSVC son varios GB | C5 y C6 |
| **La aceleración multihilo es 1,7×, no 4×** | Medido: el kernel está limitado por memoria; con 8 hilos empeora | 4 hilos es la configuración declarada, con dispersión publicada |
| **`nearest` puede no ser la partida dominante** | No medido — es justo lo que C7 va a decir | C8 tiene cláusula de sustitución |
| **El scratch declarado puede quedar incompleto** | La enumeración a mano **es** el defecto que la Fase 10 encontró | C11 exige el sabotaje de omitir una pieza |
| **La lectura de backbuffer puede no existir en wgpu** | Hipótesis no verificada: el swapchain puede no admitir `COPY_SRC` | **Spike de apertura de U3**: si no se puede, U3 se recorta y se dice |
| **El alcance es grande** | Diez subsistemas; la Fase 10 entregó once sin diferir | Unidades ordenadas por prioridad de recorte (§4) |

---

## 7. Lo que este diseño promete y lo que no

**Promete** que la colisión de 5.000 agentes baja de 4,88 a 1,27 ms: ya está
medido, con la misma física verificada contra numpy y determinismo entre hilos.

**No promete** que `asignar_objetivos` baje. C7 lo mide y C8 lo ataca **con
cláusula de sustitución**, porque el reparto interno no existe todavía y
prometer sobre lo que no se ha medido es lo que el panel acaba de castigar.

**No promete** el backbuffer: puede que wgpu no deje leer el swapchain. Va con
spike de apertura y con recorte declarado.

**No promete** nada por encima del techo que salga de C12. Subirlo es decisión de
producto, con su enmienda y su justificación — no un valor por omisión de `argv`.

---

## 8. La GPU, en el expediente

Medida por el panel y guardada para cuando el slice la pida de verdad:

| Medida | Valor |
|---|---|
| Rejilla uniforme completa en compute | 0,1646 ms |
| Colisión, 3 pasadas | 0,5567 ms |
| **Física completa en GPU** | **0,7129 ms** (repetida: 0,7178, deriva 0,7 %) |
| Contención de bus sobre el render | **+2,2 %**, umbral 20 % |
| Readback de 20.000 posiciones | 1,0463 ms |

La vía funciona. Lo que no existía era el problema que justificaba pagar su coste
arquitectónico — romper el ECS como fuente de verdad para alcanzar una escala 4×
por encima del techo declarado.
