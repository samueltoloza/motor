# Fase 13 — informe

**Ocho subsistemas entregados de diez. Cuatro criterios obtenidos limpios, tres
obtenidos que no arbitran, uno no superado, uno cuya medición no es reproducible
en esta máquina, y uno obtenido pagando un precio declarado.**

La fase construyó la red por la base y la red funciona: un servidor autoritativo
tickea a 20 Hz, reparte por interés, manda deltas contra lo reconocido y un
cliente reconstruye el mundo con sus propios enteros. Lo que la fase **no**
consiguió es verificarse a sí misma: la revisión adversarial midió que **tres de
los criterios que publiqué en verde no arbitran el subsistema que dicen juzgar**,
y el peor de ellos —C6— mide un simulacro escrito dentro del propio banco.

Diseño: [fase13-v2.md](design/fase13-v2.md), enmendado por
[su panel de siete jueces](design/fase13-v1-panel.md) — 53 hallazgos, 23
bloqueantes, seis criterios reescritos. Revisión adversarial:
[fase13-revision.md](fase13-revision.md) — 45 hallazgos, **todos con número
ejecutado**, 24 confirmados tras refutación, **7 cerrados en esta fase**.

**1.462 tests** con `--hardware`, 1 saltado, 4 `xfail` declarados.
**2.734 líneas** nuevas en `engine.net` y `engine.serial.arena`.

Commits: `2dc5fa6..34f50ca`.

---

## 1. Qué se entregó

| # | Subsistema | Módulo | Criterio |
|---|---|---|---|
| 45b | Mapa de identidad red↔local | `engine.net.identity` | C1 ✅* |
| 45c | Scratch ligado a su `World` | `engine.serial.arena` | C9 ✅ |
| 46 | Transporte: protocolo y frontera | `engine.net.protocol`, `.link`, `.udp` | C6 ⚠ · C8 ✅* |
| 45 | Servidor autoritativo y bucle de tick | `engine.net.server` | (soporte de C4) |
| 48b | Formato de cable | `engine.net.wire` | C2 ✅* |
| 47 | Interés por cliente | `engine.net.interest`, `SpatialGrid.within_radius` | C5 ⚠ · **C10 ✅** |
| 48 | Replicación delta | `engine.net.delta` | C3 ⚠ |
| 49 | Cliente replicador | `engine.net.client` | **C4 ✗** · C7 medido |
| — | Frontera de capa | `_CHECK_NET` + AST | C8 |
| **—** | **Predicción y reconciliación** | — | **NO ENTREGADA** |
| **—** | **Streaming de zona** | — | **NO ENTREGADA** |

`✅` obtenido · `✅*` obtenido con hueco declarado · `⚠` obtenido y **no
arbitra** · `✗` no superado

**Las dos piezas que no se entregaron salieron del diseño v2, antes de empezar y
con su razón medida**, igual que el subsistema 44 en la Fase 12:

- **Predicción**: la simulación depende del **orden de fila** y el ECS borra con
  swap-remove — **45,47 m** de divergencia permutando filas sobre la misma
  escena. Un cliente no puede re-simular sobre eso.
- **Streaming de zona**: un proceso no puede hostear dos `World` — **10,85 m** de
  corrupción cruzada. El 45c abre la puerta; el 50 se decide después.

---

## 2. Los números

Máquina de referencia: i7-1065G7 + Iris Plus, portátil pasivo, **estado térmico
no controlado**. Los parámetros normativos de la fase, que acompañan a todo
número de escala: **20.000 entidades · 0,347 ent/m² · radio 24 m · tick 20 Hz ·
50 clientes de referencia**.

### C1 — La identidad sobrevive al reciclado y al cruce de proceso ✅*

| | colisiones |
|---|---|
| **índice crudo de 32 bits** (el sabotaje) | **59.800** |
| entero de entidad *(el sabotaje que declaraba la v1)* | **0** — por eso aquel criterio se aprobaba solo |
| **`NetId` monótono** | **0**, y 0 reemitidos |

Cruce de proceso: **450 de 450** `NetId` resueltos por un cliente en subproceso, y
**0** de sus enteros locales coinciden con los del servidor — ese es el control
sin el que el test no probaría nada.

Memoria: el mapa se queda en **10.000 entradas** donde el histórico son 69.800.
Los tres estados se contestan con una comparación de rango, **sin recordar a los
muertos**: guardarlos costaría 32 KB/s, 2,7 GB al día.

**El hueco declarado (ID-2)**: la mitad «generación» del mapa no la mide nadie —
tres mutantes sobreviven a 120 tests.

### C2 — El cable es lineal y no hereda lastre ✅*

| | |
|---|---|
| bytes por entidad, a 1.000 / 10.000 / 20.000 | **25,00** — plano (umbral 60) |
| suelo del paquete vacío | **16 B** (umbral 1.024) |
| sabotaje: `World.snapshot()` serializado | **62,36 B/entidad** y **1.827 B** de suelo |

**La escena es parte del criterio, y costó tres mediciones descubrirlo**: con dos
componentes inventados el mismo sabotaje **aprueba los dos umbrales** (28,54
B/entidad y 561 B). Hay un test que lo ejecuta para dejar constancia.

Y el sabotaje que declaraba el diseño v1 —`save()`— no era inútil sino
**inestable**: 262 B en subproceso limpio contra **787.149 B** con
`games.colonia` importada. **El veredicto lo decidía el orden de los imports.**

**El hueco declarado (CABLE-3 / FAL-5)**: el suelo se mide sin el bloque de
scratch que C9 declara que viaja con el estado. Hoy nadie manda scratch por el
cable, así que el número es correcto; falta escribir el alcance en el criterio.

### C3 — El delta pesa menos que la foto ⚠ **obtenido, no arbitra**

```
un cliente moviéndose, 60 ticks, radio 24 m, 71,7 % del mundo cambiando
  CORRECTO (delta contra lo reconocido): 0,7367   (umbral 0,85)
  SABOTAJE (foto completa cada tick):    1,0000
  separación: 1,357×
```

El panel predijo 1,07× y salió 1,357×. La diferencia está en **dónde** ahorra el
delta: no en los campos quietos —en esta escena casi todo se mueve— sino en las
entidades que **entran y salen del interés**.

**Por qué no arbitra**, y son dos cosas medidas por la revisión:

- **Solo separa con latencia cero.** A retraso de acuse 2 el delta ya pesa
  **0,9356**, por encima del umbral, y el §3 del diseño **no declara la latencia
  como parámetro normativo**.
- **El brazo de sabotaje vale 1,0000 por álgebra**: no puede fallar con ningún
  código. C3 descansa entero en el brazo sano.

*(El tercer defecto —CABLE-2, un cliente forzando ratio 1,0948— quedó **cerrado**
en la tanda B: si el delta pesa más que la foto, se manda la foto.)*

### C4 — El coste de red es una fracción de la simulación ✗ **NO SUPERADO**

```
cociente pareado red/sim · 20.000 entidades · 50 clientes · radio 24 m
                      máquina tranquila     máquina cargada
  sim p50                 1,7510 ms            4,5160 ms
  red p50                26,5717 ms          112,5607 ms
  RAZÓN red/sim            15,17×               24,92×      (umbral 0,35)
  DESGLOSE: el delta se lleva el 77 %          el 77 %
```

**Se publican las dos condiciones porque la máquina se movió durante la fase**, y
el contraste es en sí un resultado: los absolutos cambiaron **4,2×** y el
cociente pareado **1,64×**. Es exactamente lo que el panel predijo al derribar la
forma de la v1 —el cociente entre dos magnitudes que covarían con la máquina es
más estable— y no es inmunidad, es amortiguación. **Lo único idéntico en las dos
es el reparto: 77 % el delta**, y ese es el número que decide qué arreglar.

La `sim` de este banco es **sintética** —mover 20.000 posiciones y reconstruir la
rejilla— y se dice: contra la colonia real (20,2–31,1 ms medidos) la razón sería
**1,06× a 4,50×** según la condición. Sigue siendo **3× a 13× el umbral**.

**El desglose corrige al diseño v1 sobre cuál es el muro**, que era el hallazgo
del panel: no es el interés, es la serialización. Y la causa está localizada —un
`encode` de Python **por cliente**, 50 llamadas por tick, o sea el patrón cuyo
techo la Constitución §4 fija en ~5.000.

**El arreglo conocido**: codificar los N clientes a la vez. Es alcance nuevo.

*Nota metodológica*: la forma de este criterio la reescribió el panel. La v1 lo
expresaba como fracción de `tick − sim`, y midió que esa forma es **1,83× más
inestable** que el absoluto que rechazaba, porque el denominador es `50 − ruido`.
El cociente pareado `red/sim` es lo que la Constitución §4.2 ya prescribe.

### C5 — El interés no manda lo que no se ve ⚠ **obtenido, no arbitra en el borde**

| | |
|---|---|
| entidades fuera del radio enviadas | **0** |
| entidades dentro del radio omitidas | **0** |
| vistas por cliente | **617,7** medidas contra **627,9** que predice la terna → **1,62 %** |
| sabotaje: radio infinito | **969.114** entidades de fuera |
| sabotaje: solo el vecino más próximo | 0 fuera *(pasaría la primera mitad)*, **30.836** de dentro omitidas |

El segundo sabotaje lo añadió el panel, y aquí se ve por qué: a radio pequeño un
cliente del extremo ve **una** entidad.

**Por qué no arbitra (INT-1)**: el banco coloca a los clientes **lejos del
borde**, y dos implementaciones ciegas en el filo pasan 250 tests. El defecto vale
105.814–115.565 vistas fuera de la muestra. La mitad «0 fuera / 0 omitidas» sigue
intacta; lo que no cubre es el **36,7 % del mundo**.

### C6 — El transporte recupera, alineado en el tiempo ⚠ **obtenido sobre un simulacro**

```
300 ticks · pérdida declarada 20 % · 3 semillas
  CORRECTO: aplicados [242, 233, 236] de 300 · con el estado equivocado: 0
  SABOTAJE (delta contra la última ENVIADA): aplicados [1, 3, 0] · divergencia 300
```

**Este es el criterio que peor sale de la revisión, y el diagnóstico es
incómodo: su banco reimplementa el delta dentro del test.** Llevado al lazo real
con la población normativa (618 vistas ⇒ 9 fragmentos), la tasa aplicada cae a
**10,0–14,3 %**; con 18 fragmentos, a **0 de 101**, y la sesión muere sin poder
reconectar. La teoría cuadra: (1 − 0,2)⁹ = 13,4 %.

**El separador entre el banco y el producto es la fragmentación, nada más.** A un
fragmento el lazo real da 79,7–80,3 %, que es exactamente el número que C6
publica.

Y de ahí cuelga **NET-2**, el hallazgo de arquitectura de la fase: `was_acked`,
`latest_acked`, `FLAG_ACK` y `sequence_newer` **no los llama ningún módulo de
producción**. El servidor lee el tick reconocido de la carga que escribe el
cliente, no del mapa de bits. **Ocho mutantes destructivos sobreviven** al banco
de cliente + servidor + delta.

*Lo que sí quedó refutado*: FAL-3 decía que el umbral de C6(a) —1e−3 m— era
inalcanzable. **Se alcanza exactamente: 0,0 m en ocho semillas.**

### C7 — El techo de clientes ⚠ **medido, y NO reproducible en esta máquina**

```
terna (20.000 entidades, 0,347 ent/m², radio 24 m) · tick 50 ms

máquina tranquila                        máquina cargada
   10 cli:   1,7 +   2,7 =   4,4 ms         10 cli:  11,5 +  67,3 =  78,8 ms  ROMPE
   50 cli:   4,7 +  14,2 =  18,8 ms         50 cli:  51,6 + 149,3 = 200,9 ms  ROMPE
  100 cli:   8,8 +  29,1 =  37,9 ms        100 cli: 118,6 + 253,6 = 372,2 ms  ROMPE
  200 cli:  17,1 +  60,8 =  78,0 ms ROMPE  200 cli: 137,2 + 610,0 = 747,2 ms  ROMPE
  400 cli:  35,5 + 122,1 = 157,7 ms ROMPE  400 cli: 255,1 +1096,4 =1351,6 ms  ROMPE
```

| | |
|---|---|
| Techo, sobre **cuatro barridos** | **entre 10 y 200 clientes** |
| La partida que lo rompe | **el delta**, en los cuatro — 3,5× a 4,4× el interés |
| A los 50 clientes de referencia, fracción del tick | **37 % … 400 %** |

**El techo no es reproducible dentro de un orden de magnitud, y eso hay que
decirlo antes que el número.** El panel había medido 1,52× de variación térmica y
el criterio obliga a publicar banda por eso; lo que sale es **20×**.

Se comprobó que **no lo causaron los arreglos de la revisión**: el mismo ciclo
sobre el árbol anterior (`2bb2365`) y sobre el actual da 116/116 ms contra 105/107
ms de delta — el árbol nuevo es **algo más rápido**. Es la máquina.

**Lo que sí sobrevive a la variación, y es lo que hay que leer:**

1. **La partida culpable no cambia**: el delta, en los cuatro barridos.
2. **A los 50 clientes declarados, la red se lleva del 37 % al 400 % del tick con
   la simulación todavía sin correr.** Incluso en la condición más favorable el
   margen para simular es de dos tercios de tick.

El número absoluto de clientes que caben en esta máquina **no es publicable**.
Lo que la fase puede afirmar es que el muro es la serialización y que a la escala
declarada ya aprieta.

### C8 — La frontera del socket, por uso y no por import ✅*

```
socket en sys.modules tras importar:
  asyncio        True   <- y la Constitución §3 exige asyncio
  engine.assets  True   <- ya pasa hoy en el repositorio
  engine.ecs     False  <- control: la fuga no es general
```

**No existe lista de prohibidos que separe**: sin `socket` pasa el sabotaje, con
`socket` falla el camino correcto. La frontera se verifica por **AST**, nunca por
expresiones regulares (§5b), y el mutante que mete la llamada en un módulo L2 se
caza.

**El hueco declarado (NET-4)**: C8 comprueba **dónde vive** el socket y eso no
miente, pero **ningún test abre un socket** y tres mutantes que dejan `UdpLink`
inservible sobreviven. El refutador escribió el test que falta y midió que el
camino feliz funciona.

### C9 — La unidad de replicación es la partida ✅

```
400 agentes · 60 frames · un proceso por brazo
  SABOTAJE (solo el ECS): máx 0,700023 m · 112/400 > 1 cm · idénticos 288/400
  con el scratch:         máx 0,000000 m ·   0/400        · idénticos 400/400

el mismo mundo, solo contra acompañado por otro:
  SIN arena: máx 10,849192 m · 346/400 > 1 cm
  CON arena: máx  0,000000 m ·   0/400 · idénticos 400/400
```

El **cero exacto** es lo que hace valer la medida: separa «falta esta pieza» de
«hay ruido de coma flotante». Los brazos corren en **procesos separados**, porque
compartiendo intérprete se contaminarían por el mismo estado de módulo que el
criterio juzga.

Coste del intercambio de arena: **0,0766 ms** para 786.440 B, el **0,15 %** de un
tick. *(AR-1, bajado a medio por el refutador: con 10 MB de scratch sería el
28 % — el coste no escala y hay que decirlo.)*

### C10 — El ancho de banda está acotado ✅

```
50 clientes · 20 Hz · radio 24 m
  estado completo cada tick:   15,81 MB/s
  con delta:                   11,61 MB/s   -> reduce 1,36× y NO basta
  delta + posición cuantizada:  8,84 MB/s   (umbral 10,0)  <- el arreglo
  precio: 1 cm de resolución en la posición
```

**El delta solo no cierra C10**, y eso corrige una afirmación mía anterior. Lo que
lo cierra es cuantizar la posición a `int16` con escala 100: **0,9995 cm** de
error máximo sobre ±300 m, contra **12,4847 cm** del `float16` al mismo coste,
porque el error del entero está acotado y el del flotante crece con la magnitud.

El banco mide el camino **sin** cuantizar a propósito, con un aserto que falla si
algún día el delta solo llegara a cerrarlo: así el precio de la decisión no queda
enterrado en un esquema por omisión.

*El exploit que la revisión encontró —un cliente acusando el tick 0 subía el
caudal a **17,21 MB/s** sin autenticar nada— quedó **cerrado** en la tanda B.*

---

## 3. La revisión adversarial

Se hizo en **dos tandas**, y la decisión fue correcta: el panel de esta misma
fase murió por límite de sesión con los tres refutadores y la síntesis sin
correr. Partiéndola, los cinco refutadores corrieron enteros.

| | |
|---|---|
| Hallazgos | **45**, todos con número ejecutado, **cero hipótesis** |
| Pasaron por refutador | 26 (los corruptores y graves) |
| Confirmados | **24** |
| Refutados | **2** — FAL-3 e INT-2 |
| Gravedades corregidas | 8 bajadas, **2 subidas a corruptor** |
| **Cerrados en esta fase** | **7** (6 corruptores + 1 grave) |

Los refutadores **movieron gravedades en los dos sentidos**, que era la mitad del
encargo. Y en un caso el intento de refutación **agrandó el hallazgo**: NET-1
resultó peligroso en la **buena** conexión, no en la mala, porque sin pérdidas las
entradas incompletas no se desalojan y quedan de minas — **469 mensajes corruptos
por 1,2 millones**, uno cada dos minutos a 20 Hz.

### Los siete cerrados

| id | qué pasaba | arreglo |
|---|---|---|
| **CABLE-4** | `_diff` reventaba con `IndexError` si la base reconocida era una foto vacía. `(len > 0) & (...)` **no cortocircuita**: numpy evalúa las dos ramas | guarda explícita |
| **LAZO-3** | el cliente mataba el tick del servidor: el enlace lo llama desde dentro del `pump` | `_apply` envuelto + cada entrega aislada, con contadores |
| **ID-1** | un datagrama duplicado tumbaba al cliente con `ValueError` sin capturar | ídem |
| **NET-1** | el reensamblador entregaba mensajes Frankenstein cuando dos compartían `fragment_id` **y** conteo | identidad = **secuencia del primer trozo**, derivada de cualquier fragmento; más caducidad |
| **FAL-2** | una entidad que salía del interés y **volvía a entrar** mataba al cliente | `release` en vez de `retire` |
| **NET-3** | reordenación y duplicación **retrocedían el mundo** | descartar lo viejo en los dos extremos |
| **CABLE-2** | un cliente acusando el tick 0 hacía que el delta pesara **más** que la foto | vuelta atrás a la foto |

**Dos de los arreglos salieron distintos de lo que el acta proponía**, y los dos
a mejor:

- **NET-1 salió gratis.** El acta proponía llevar una época en el bloque
  `FRAGMENT` —romper el formato—. La identidad correcta es la secuencia del
  primer trozo, y `sequence − fragment_index` la reconstruye desde *cualquier*
  fragmento: no hace falta mandar un byte más.
- **FAL-2 era más profundo.** Empecé añadiendo un `release` junto al `retire` y
  me quedaron **idénticos**, lo cual destapó lo de verdad: la guarda de
  readopción **era invención mía y estaba en la capa equivocada**. El ABA lo
  evita el emisor, que reparte de un contador monótono y jamás reemite; un
  receptor que rehúsa readoptar no añade seguridad y rompe el caso normal.

### Y tres tests míos que no ejercitaban su defecto

De los nueve mutantes de las tandas A y B, **tres no los cazaba nadie al
principio**. El de NET-1 iba por `Connection.send`, que incrementa el
`fragment_id` entre mensajes: el escenario que probaba era **imposible**. El de
NET-3 tenía código muerto y nunca reinyectaba el paquete viejo. Y el del acuse
viejo del servidor **no existía**.

---

## 4. Deuda declarada

| # | Deuda | Por qué |
|---|---|---|
| 1 | **C4 no superado**: 15,17× contra 0,35 | Un `encode` de Python por cliente. Arreglarlo exige codificar los N a la vez: alcance nuevo |
| 2 | **C6 mide un simulacro** (FAL-1, LAZO-2) | Su banco reimplementa el delta. Al lazo real la tasa cae a 10–14 %, y a 18 fragmentos a **0 de 101** |
| 3 | **NET-2: el mapa de acuse del 46 no lo llama nadie** | O se cablea al servidor, o se declara que el 46 es infraestructura sin consumidor. **Ocho mutantes destructivos sobreviven** |
| 4 | **C3 solo arbitra con latencia cero** (CABLE-1) | A retraso 2 da 0,9356 contra 0,85. Falta declarar la latencia como parámetro normativo |
| 5 | **C5 no arbitra en el borde** (INT-1) | El banco coloca a los clientes lejos del filo. Dos implementaciones ciegas pasan 250 tests |
| 6 | **C1: la mitad «generación» sin medir** (ID-2) | Tres mutantes sobreviven a 120 tests |
| 7 | **C8: ningún test abre un socket** (NET-4) | Tres mutantes que dejan `UdpLink` inservible sobreviven. El test está escrito y sin integrar |
| 8 | **`_apply` no es atómico** | Ya no lo promete el docstring, pero el mundo local puede quedar a medias. Exige un único punto de fallo |
| 9 | **19 medios y leves sin refutar** | No pasaron por adversario y el acta lo dice. No tienen el mismo estatus |
| 10 | **4 decisiones de escribir** (tanda D) | ¿Viaja el scratch por el cable y con qué frecuencia? ¿`needs_baseline` se consume o se retira? |
| 11 | **El techo de C7 no es reproducible** | Banda de 10 a 200 clientes en cuatro barridos, contra la varianza de 1,52× que el panel esperaba. El número absoluto no es publicable en esta máquina |
| 12 | **La deuda de la Fase 12, intacta** | C4 y C14 de aquella fase, el subsistema 44, y sus 17 hallazgos — que **no tienen expediente escrito**, corregido en el §10 del diseño |

---

## 5. Qué aprendió esta fase

**El modo de fallo dominante cambió de sitio.** En la Fase 12 fueron bancos que
elegían el caso donde su defecto era indetectable. Aquí ha sido otra cosa, peor:
**bancos que miden un simulacro del producto en vez del producto**.

C6 es el caso puro —reimplementa el delta dentro del test— pero no es el único:
NET-2 midió que ocho mutantes destructivos sobre el subsistema 46 sobreviven al
banco de cliente + servidor + delta, porque **el mecanismo que C6 justifica no lo
llama nadie**. Un criterio verde cuyo mecanismo se puede borrar entero sin que el
producto se entere no está verificando el producto.

Lo que lo destapó fue, otra vez, **el mutante**: no razonar sobre el diseño sino
romper el código y mirar quién se queja. Y lo que lo hizo posible fue **cerrar el
lazo**: hasta que no hubo un cliente que consumiera lo que el servidor manda, no
había forma de saber que el banco y el producto habían dejado de ser lo mismo.

**Tres números que apuntan al mismo sitio.** C4 con el delta llevándose el 77 %;
el techo de C7 roto por el delta a 3,5–4,4× el interés en los cuatro barridos; y
C10 que no cierra sin cuantizar. No es mala suerte: **es que el panel tenía razón
cuando derribó al diseño v1 por situar el muro en el interés.** El muro es la
serialización por cliente, y está en un bucle de Python.

**Y una lección sobre el instrumento que esta fase pagó dos veces.** Escribiendo
este informe, la máquina resultó estar ~7× más lenta que cuando se midió C7, y
hubo que comprobar —contra el árbol anterior— que no lo habían causado los
arreglos de la revisión. Los absolutos se movieron **4,2×** y el cociente pareado
de C4 solo **1,64×**: la forma que el panel impuso amortigua, aunque no inmuniza.

Lo que **no** se movió en ninguna condición es el **reparto** —77 % el delta— y
la **atribución** —el delta rompe el tick en los cuatro barridos—. La conclusión
práctica es que sobre esta clase de máquina un techo absoluto no es publicable, y
que lo que sí lo es son los cocientes y las atribuciones. La Constitución §4 ya
lo dice para los presupuestos; esta fase lo extiende a los techos.

**Y una corrección de estadístico que costó tres intentos.** El barrido del 47
usaba el cociente de µs/cliente, que baja con `k` por pura aritmética; luego el
residuo del ajuste, que sobre esta máquina lo domina el ruido (4,6 % a 51,0 % en
siete corridas); y por fin el recorrido entre extremos, que aguanta. Es el mismo
error que el umbral absoluto de T2 en la Fase 12 con otra cara: **un estadístico
que no mide lo que su nombre dice**.
