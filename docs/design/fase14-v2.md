# Fase 14 — La red, de verdad (diseño v2, enmendado por el panel)

**La v1 no era implementable: 13 bloqueantes, y la premisa que sostenía el
subsistema principal la contradecía mi propio documento en la página anterior.**
Panel: seis jueces, 54 hallazgos, 53 con número ejecutado, 12 refutados o
degradados. Acta en [fase14-v1-panel.md](fase14-v1-panel.md).

El objetivo del director no cambia: **cerrar la deuda de red**. Lo que cambia es
qué es el muro, cómo se mide, y qué de lo que la v1 prometía resulta que ya no
hace falta prometer.

---

## 1. Qué corrigió el panel

| # | Bloqueante | El número que lo demuestra |
|---|---|---|
| **P1** | **«1 a 3 ticks base distintos» es falso: son 18.** Y lo implicaba el §51 de mi propia v1 —0,8⁹ = 0,1342— una página antes | Tres agentes independientes: **18 [17..18]**, **18 [12..24]**, **18 [10..23]** con fórmula cerrada E = 17,78. Y el cociente lote/bucle a B=18 es **0,549 [0,465..0,618]**, o **1,3104** en la lectura literal — el lote **pierde** — contra el ≤ 0,25 que el criterio pedía |
| **P2** | **Las altas se pierden en silencio.** Una entidad que no cambia pero **entra** en el interés tiene que viajar, y una máscara global no la ve | **7,42 %** de las altas (4.707 de 63.436), **3,36 por cliente y tick**, que el cliente no materializa **nunca** y ningún error nombra |
| **P3** | **Las bajas ordenadas rompen la igualdad byte a byte por construcción** | `within_radius` devuelve members **no ordenados en 50 de 50 clientes**. `_diff` da `[1188, 8777, 10428, 13419, 5828]`, `setdiff1d` da `[1188, 5828, 8777, 10428, 13419]`, y los dos paquetes de 40 B difieren |
| **P4** | **El muro no está donde la v1 señala** | `searchsorted` 1,8577 ms + sorts 0,6938 + bajas 1,3810 = **~4,6 de ~5,3 ms**. Reunir las columnas —lo que el §4/52(c) de la v1 optimiza— cuesta **0,0448 ms, el 0,8 %** |
| **P5** | **El presupuesto de N3 es negativo antes de tocar el delta**: el interés solo ya lo agota | Pareado intra-proceso, 48 muestras/brazo: **interés/sim = 0,8397 y 0,8103** contra un presupuesto **entero** de 0,35. Delta máximo admisible: **−9,32 ms** |
| **P6** | **La memoria del §52(a) está invertida**: comparé dos topes que ninguno alcanza | Régimen observado: foto de mundo **14,3 MiB mediana / 32,9 pico**; por-cliente **4,7 / 7,3**. **3,05× PEOR**, no 1,55× mejor |
| **P7** | **Tres criterios están invertidos**: N5 y N6 los pasa el sabotaje y los suspende el código correcto; N7 suspende al correcto por ruido | N6: correcto **0,9339** SUSPENDE, sabotaje **0,7320** PASA. N5: correcto **14,83 %**, sabotaje **21,00 %** — separación **0,71×**. N7: **60,0 %** de los clientes de esquina fuera del ±5 % siendo correctos |
| **P8** | **N4 está en rojo antes de empezar y no lo declaré**, al contrario que N6 | Latencia normativa 2, pérdida **0 %**, acuse veraz: `fallbacks` mediana **151** en el interior y **532** en el filo, de 15.000 pares. A latencia 0 da 0 |
| **P9** | **El alcance del acuse no llega a lo que el 51 le pide** | `ACK_WINDOW = 32` alcanza **3,67 ticks a F=9** y **1,83 a F=18**. El 51 encuentra base usable en **131,5/300 ticks**, contra 298/300 del camino de hoy |
| **P10** | **El número heredado de 14,2 ms está tomado en un régimen que no es el del producto** | Ese banco manda **800 B/tick para 50 clientes = 16,0 B/cliente = 0,9 filas de una vista de 631**. Con el mundo moviéndose, **387.467 B/tick** |
| **P11** | **La deuda gratis vale más que el lote entero** | `np.isin` → `searchsorted` en `delta.py:213`: **11,91 ms → 0,90 ms**. `ack_bits()` izado del bucle de fragmentos: **0,376×** |

Y **dos afirmaciones mías que el panel refutó a mi favor**, que también hay que
escribir: la igualdad byte a byte **sí es alcanzable** (control nulo 2.400/2.400
paquetes idénticos con la base inyectada), y el residuo por cliente **no domina**
—0,8 % a 6,1 % en cuatro mediciones independientes—, con lo que la segunda
predicción falsable de la v1 queda **cerrada antes de escribir código**.

---

## 2. Las dos decisiones que el panel fuerza

### Decisión 1: el bucle se arregla ANTES de compararse con él

P11 mide que dos cambios locales —una llamada y un izado— valen más que todo lo
que el lote prometía. Y P10 mide que el 14,2 ms heredado se tomó en un banco que
manda 16 B por cliente, o sea que cronometra el coste de decir «no ha cambiado
nada».

Comparar una arquitectura nueva contra una línea base **que sé que tiene dos
defectos locales** es medir mi propia ventaja. Así que el orden se invierte:

> **Primero se arregla el bucle y se re-mide. El lote se juzga contra el bucle
> arreglado, en el régimen normativo, o no se juzga.**

Esto puede dejar a la fase sin lote, y es un resultado aceptable: si el bucle
arreglado cabe en el presupuesto, la arquitectura nueva no hace falta y se dice.

### Decisión 2: el 47 no entra, y N3 se parte en dos

P5 mide que el interés solo vale **0,84 × sim**, o sea **2,4× el presupuesto
entero** con el delta en cero. Ningún trabajo sobre la serialización puede
superar N3 tal como estaba escrito.

Caben tres salidas y elijo la tercera:

1. Meter el 47 en el alcance — duplica la fase y repite el error de la Fase 12,
   que descubrió a mitad que una pieza no estaba contada.
2. Bajar N3 a «red/sim con el interés descontado» — un criterio que se define
   restando justo la partida que más pesa. Es cómo se aprueba un presupuesto
   quitándole la nómina.
3. **Partirlo**: una **puerta** sobre la partida que la fase cambia, y una
   **medición sin veredicto** del total, declarada en rojo y con el 47 nombrado
   como el muro siguiente y su número delante.

La tercera es la que la Fase 11 ya usó con M1 y la 13 con C7. **El 47 sale de la
fase como salieron el 44 en la 12 y la predicción en la 13: antes de empezar y
con el número.**

---

## 3. Los parámetros normativos

Los cinco de la Fase 13, más **cuatro nuevos, los cuatro porque su ausencia hizo
que un criterio no arbitrara o que una premisa fuera falsa**.

| Parámetro | Valor | De dónde sale |
|---|---|---|
| Entidades | 20.000 | Fase 13 |
| Densidad | 0,347 ent/m² | Fase 13 |
| Radio de interés | 24 m | Fase 13 |
| Tick | 20 Hz (50 ms) | Fase 13 |
| Clientes de referencia | 50 | Fase 13 |
| **Latencia de acuse** | **2 ticks** | Fase 14. Es donde C3 dejaba de arbitrar |
| **Fracción que cambia por tick** | **71,7 %** | **NUEVO (P10)**. Sin él, un banco puede mandar 16 B/cliente y llamarlo el caso normal |
| **Fragmentos por paquete `F`** | **10** | **NUEVO (P4 del panel)**. Medido con el codificador real: 10.675–11.116 B. La v1 escribía «≥ 9» y el cálculo a mano daba 14 |
| **Bases distintas `B`** | **18** | **NUEVO (P1)**. Consecuencia de `F` y de la pérdida, no un supuesto. Todo cociente del lote se publica **en función de B** |

**El `sim` se fija por comando, no por nombre** (P5). El §3 de la v1 decía «la
colonia real» y las configuraciones que existen difieren **3,2× a 5,9×**:

```
sim normativo = games.colonia 20000 --headless, física ON,
                unidad = tick de red de 50 ms (no frame de 60 Hz)
                y se publica  suelo_p50_ms  al lado
```

**Con dos avisos que van pegados al número:**

- El suelo de plataforma es el **70 %, 93 % y 105 %** del `sim` en tres corridas.
  En una, **suelo 26,057 > sim 24,743**. Si `sim / suelo < 1,5`, el criterio se
  emite **sin veredicto**.
- La colonia a 20.000 **agentes** simula **28.001 entidades en 220×220 (0,578
  ent/m²)** contra las 20.000 en 240×240 (0,347) del banco de red: **1,40× de
  población y 1,67× de densidad entre numerador y denominador**. Se declara; no
  se disimula.

**Y los absolutos de la Fase 13 quedan retirados como referencia**: hoy el interés
mide 13,16–14,27 ms contra los 4,7 heredados (**2,8–3,0×**) y el delta 43,38–46,76
contra 14,2 (**3,1–3,3×**), con el `sim` **dentro** de su banda. No es que la red
haya empeorado: es que **ningún absoluto de esa fase reproduce**. Todo criterio de
ésta es cociente pareado, igualdad byte a byte o cuenta.

---

## 4. Los subsistemas, recontados

Cinco. La v1 tenía cuatro y el orden estaba invertido.

| # | Subsistema | Capa | Cambio respecto a la v1 |
|---|---|---|---|
| **51** | **El acuse cableado** | L2 | **Se rejustifica**: no compra bytes. Ver abajo |
| **52a** | **El bucle arreglado** | L2 | **NUEVO (Decisión 1)**. Era «deuda gratis» en el acta y pasa a ser la primera unidad |
| **52b** | **Codificación por lotes** | L2 | Rediseñado: la máscara va **sobre el CSR**, no sobre las 20.000; altas y bajas; orden canónico |
| **53** | **Los bancos, sobre el producto** | — | Cuatro criterios reescritos, no tres |
| **54** | **Barrido de mutantes de la 13** | — | Sin cambios |

### 51 — El acuse cableado, con su justificación corregida

La v1 lo vendía como el arreglo de NET-2 **y** como mejora de la base del delta.
Lo segundo es falso y está medido por dos refutadores:

```
cociente de bytes  51 / hoy,  cliente HONESTO
  6 rondas alternando con inversión de orden, 200 ticks, 50 clientes
    1,0000022 [1,0000011 .. 1,0000031]
  y con matriz de pérdida compartida entre brazos:
    diferencia 0,000000 en las 5 semillas,  C/B = 1,000000
```

**El 51 es exactamente neutro para un cliente honesto**, y la razón la encontró el
refutador: `client.py:245` acusa `last_applied_tick`, y un tick solo se aplica
cuando el reensamblador juntó **todos** sus fragmentos. «Último aplicado» y «todas
las secuencias acusadas» **son la misma frase por construcción**. Mi «mejora» era
un control nulo disfrazado.

Lo que el 51 sí compra, y es lo único que se le pide:

| | |
|---|---|
| **Autoridad** | la base la nombra el servidor. CABLE-2 se cierra en el origen, no con una vuelta atrás que trata el síntoma |
| **NET-2** | los ocho mutantes destructivos dejan de sobrevivir, porque el mecanismo pasa a tener consumidor |
| **Precio declarado** | contra el cliente **mentiroso**, **+6,41 %** de bytes (1,0641 [1,0636..1,0647]). Ése es el coste de la autoridad y se publica |

**Y una restricción de la que la v1 no se enteró (P9)**: `ACK_WINDOW = 32` alcanza
**3,67 ticks hacia atrás a F=10**. Con la regla «todas las secuencias» el 51
encuentra base usable en **131,5 de 300 ticks**, contra 298/300 del camino de hoy.
O se amplía la ventana —y se dice el coste en cabecera y en memoria por sesión— o
el 51 se declara con su tasa de foto forzada medida. **El alcance del acuse entra
como parámetro del subsistema, medido, no heredado.**

### 52a — El bucle arreglado

Dos cambios, los dos con número del panel, los dos dentro del código que ya hay:

| Qué | Antes | Después |
|---|---|---|
| `np.isin` → `searchsorted` en `delta.py:213` (30.900 elementos) | **11,91 ms [9,29..58,92]** | **0,90 ms [0,87..1,41]** |
| `ack_bits()` izado del bucle de fragmentos de `Connection.send` | — | cociente **0,376× [0,203..0,476]** |

El segundo es un defecto con nombre: `ack_bits()` se recalcula **32 veces por
fragmento**, y a 477 fragmentos por tick son 15.264 recálculos de lo mismo.

**Esta unidad se mide sola y se publica sola.** Si el bucle arreglado cabe en el
presupuesto de la partida, la 52b no se implementa y la fase lo dice con el
número, igual que la Fase 12 declaró que la física en compute funcionaba y no
hacía falta.

### 52b — Codificación por lotes, rediseñada

Lo que sobrevive de la v1, lo que cambia y lo que se retira:

**(a) La foto pendiente.** ~~«80 × 20.000 filas contra 50 × 80 × 618, una
reducción»~~ — **retirado**: comparaba dos topes que ninguno alcanza, y en el
régimen observado la foto de mundo es **3,05× peor** (14,3 MiB mediana contra
4,7). La razón es la poda: un `_pending` por cliente se vacía cuando **ese**
cliente acusa; una foto de mundo no se tira hasta que **ninguno** la necesite.

El argumento que sobrevive a la medida es **el otro medio de la frase**: la
memoria pasa a ser **independiente del número de clientes**. Se publica a la
profundidad **observada**, no al tope, con la regla de poda escrita: *una foto de
mundo se libera cuando todos los clientes vivos tienen una base usable
posterior*. Y su `MAX_PENDING` (80 ticks = **38,15 MiB** con el esquema real) es
un número de esta fase, no algo heredado de `delta.py` sin mirarlo.

**(b) La máscara de cambio va sobre el CSR, no sobre las 20.000.** Es la
corrección de P1, y el propio panel midió el control: la variante que recorre solo
los miembros es **casi insensible a B** (0,7988 → 0,8430 entre B=1 y B=18),
mientras que la que recorre el mundo entero pasa de 0,675 a **1,31**.

**B = 18 es parámetro normativo (§3), y todo cociente se publica en función de B.**

**(c) Reunir columnas.** Sobrevive intacto —una llamada por campo para los 50
clientes— pero **con su tamaño en su sitio**: cuesta **0,0448 ms, el 0,8 %**. La
v1 lo presentaba como el corazón del arreglo. No lo es.

**(d) Altas Y bajas, del mismo mecanismo.** La diferencia de los dos CSR produce
**las dos direcciones** (P2):

```
  altas = vista_actual \ vista_base      <- lo que la v1 no mandaba: 7,42 %
  bajas = vista_base   \ vista_actual
  filas a mandar = changed[members] | altas
```

Con tres cosas que el panel midió y que van escritas:

- **La implementación se nombra**: máscara booleana global **0,282–0,356 ms**.
  Las alternativas: `searchsorted` 0,863–1,067, `isin` 4,278–5,662, `setdiff1d`
  **18,354–25,339** — la ingenua se pasa **7,6–10,6×** del presupuesto ella sola.
- **El orden de las bajas se restituye al de la base** (P3), con un `argsort` de
  vuelta sobre las posiciones del CSR base, y ese sort se contabiliza. El CSR **no
  viene ordenado**.
- **La clave se fuerza a `int64`**: no desborda por la fórmula sino porque el
  `owner` sale de `np.repeat(np.arange(K))`. `(int32) * (int 20000)` da **int32**
  en numpy 2.5.1 y desborda a **107.374 clientes**.

**(e) El residuo por cliente son TRES partidas, no dos.** La v1 contaba rebanadas
y `join`. Falta la que el §51 conserva: **la vuelta atrás a la foto** se decide
comparando `len(data)` contra `full_size` **después** de armar el paquete, y
cuando salta hay que re-empaquetar la foto completa de **ese** cliente, con su
`astype` y su `tobytes` fuera del lote. Salta en el **1,01 %** de los pares
cliente-tick en el interior y el **3,55 %** en el filo.

*(El residuo de rebanado y `join` queda medido y cerrado: **0,8 % a 6,1 %** en
cuatro mediciones independientes. No domina, y no hace falta volver a preguntarlo.)*

**Y una cota que hay que decir antes de creerse ningún cociente**: el prototipo
del panel indexa la foto de mundo **por posición**, y el `_diff` real hace
`argsort`+`searchsorted` por cliente **precisamente porque el ECS borra con
swap-remove**. El coste del remapeo global no se midió. **Todos los cocientes de
lote publicados hasta hoy son cotas optimistas en un mundo con bajas.**

### 53 — Los bancos, sobre el producto

Sin cambios de intención respecto a la v1, con los enunciados del §5 corregidos.

### 54 — Barrido de mutantes de la 13

Sin cambios: los ocho de NET-2, los tres de ID-2 y los tres de NET-4, con el
mutante escrito, ejecutado y el test que lo caza. El de NET-4 ya está escrito.

---

## 5. Criterios de salida, reescritos

Los siete de la v1 llevan aquí su enunciado nuevo **y el número con el que se
derribó el anterior**.

**N1 — El lote y el bucle producen los mismos bytes.** Sobre 300 ticks, 50
clientes y la latencia normativa: los paquetes del lote son **byte a byte
idénticos** a los del bucle, **con la base inyectada** —mismo tick base, mismas
columnas, mismo conjunto de interés en los dos brazos— y **con el orden de las
bajas canonizado al de la base**.
*Sabotaje*: el lote que corta el CSR sin rehacer la disposición por columnas.
*Por qué cambió*: sin inyectar la base, N1 medía 51-OFF contra 51-ON y no lote
contra bucle —divergencia **61,3 %**—; y sin canonizar el orden, fallaba por
construcción (P3). Con las dos cosas es ejecutable: **2.400/2.400 idénticos**.
*Y lo que N1 NO cubre, dicho*: la ruta de CABLE-4 (base vacía). A los parámetros
normativos hay **0 vistas vacías en 3.000 pares cliente-tick** —mínimo 554 en el
interior, 149 en el filo—, así que N1 la ejercitaría **exactamente 0 veces**. La
cubre un test propio contra `offsets[i] == offsets[i+1]`.

**N2 — El coste de serializar baja.** Cociente pareado intra-proceso
`lote / bucle_arreglado`, alternando muestra a muestra con inversión de orden, en
el régimen normativo (**71,7 % moviéndose, B = 18, F = 10**): **≤ 0,25**.
*Control nulo*: el mismo codificador contra sí mismo.
*Tres partidas publicadas*: trabajo vectorizado, residuo de rebanado/`join`, y
re-empaquetado por vuelta atrás.
*Regla de publicabilidad*: el control nulo mide **0,9967 [0,9436..1,1847]** y
**1,0604 [0,6744..1,4088]** — dispersión de ±18 % a ±40 %. **Si la banda del
cociente cruza el umbral, se emite SIN VEREDICTO.**
*Por qué cambió*: la v1 decía «deja de crecer con el número de clientes», y está
medido que **sigue creciendo lineal**: 10 → 2,498 ms · 50 → 12,516 · 100 → 22,238
· 200 → 59,974, o sea 0,250 / 0,250 / 0,222 / 0,300 ms por cliente. La analogía
con `global_poses_many` del §2 de la v1 **queda retirada**: allí el eje colapsaba,
aquí no. Es lo que `interest.py` ya lleva escrito en su cabecera.

**N3a — La partida que la fase cambia cabe.** *Puerta.* Cociente pareado
`serialización / sim` ≤ **0,35** con el `sim` del §3, 50 clientes, red-ON /
red-OFF en el mismo proceso.
*Regla de publicabilidad*: sin veredicto si cambia entre las colas p10 y p90 de
`sim`, o si `sim / suelo < 1,5`.

**N3b — El coste de red total.** *Medición sin veredicto, como C7 en la 13.* Se
publica `red / sim` completo y **su desglose por partidas**, con esta frase
delante y su número: **el interés solo vale 0,84 × sim, o sea 2,4× el presupuesto
entero con el delta en cero, y el 47 no está en el alcance de esta fase.**
*Por qué cambió*: la N3 de la v1 era una puerta **matemáticamente inalcanzable**
—delta máximo admisible **−9,32 ms**— y no lo decía.

**N4 — La base la decide el servidor.** Ningún módulo lee un tick de acuse escrito
por el cliente. Un cliente que mienta no cambia los bytes que salen más allá de lo
que le corresponde por su pérdida real.
*Sabotaje*: el camino de hoy, que subía el caudal a **17,21 MB/s** sin autenticar.
*Vigilante nuevo*: **fracción de paquetes que salen como foto**, y `dropped_bases`.
*Por qué cambió*: «`fallbacks` = 0 en el camino sano» estaba **en rojo antes de
empezar** —mediana **151** en el interior y **532** en el filo, con cero pérdida y
acuse veraz (P8)—, y además `fallbacks` **cae 720× mientras la fracción de fotos
sube 7 puntos**: se movía en la dirección opuesta al daño. El umbral pasa a ser una
**tasa** medida a la latencia normativa y con la colocación de N7.

**N5 — C6 sobre el producto.** El lazo real —servidor, transporte, cliente— con la
población normativa (**F = 10**), 20 % de pérdida y 300 ticks. El separador es la
**divergencia acumulada** contra el estado del servidor en ese tick, ≤ 1e−3 m; la
tasa de ticks aplicados **se publica aparte, como medición**.
*Sabotajes*: **tres** — delta contra la última enviada, el brazo degradado (base =
acuse − 3), y el que la v1 ya traía.
*Por qué cambió*: con la tasa como separador el criterio estaba **invertido** —
correcto **14,83 % [11,33..20,33]**, sabotaje **21,00 % [18,67..26,67]**,
separación **0,71×**— porque el sabotaje manda deltas más pequeños, caben en 7
fragmentos en vez de 10 y sobreviven mejor a la pérdida. **El estadístico premiaba
mandar menos, y mandar mal es mandar menos.** Y el brazo degradado quedaba
**100 % dentro de la banda del correcto**.

**N6 — C3 con latencia y con pérdida.** El delta pesa ≤ **85 %** del paquete
completo a retraso de acuse 2 ticks **y con el 20 % de pérdida normativa dentro**.
*Sabotaje*: delta contra la última enviada.
*Por qué cambió*: en la condición de la v1 el criterio estaba **invertido** —
correcto **0,9339 [0,9332..0,9351] SUSPENDE**, sabotaje **0,7320 [0,7295..0,7338]
PASA**, con `fallbacks` = 0 en los dos brazos—. Y cambiar el sabotaje no bastaba:
**sin pérdida la tasa aplicable vale 1,0000 contra 1,0000**. Con el 20 % dentro,
los brazos separan **49×** (0,8305 contra 0,0168).
*Sigue declarado en rojo de partida*, y ahora se sabe por qué no lo arregla el 51:
**el 51 es neutro, diferencia 0,000000**. La frase de la v1 «superarlo depende de
que 51 mejore la base usable» era **falsa** y queda retirada.

**N7 — C5 en el borde.** El cliente recibe **0** entidades fuera del radio y
**todas** las de dentro, con los clientes en el filo del mundo. Las vistas dentro
del **±5 % sobre la media de los k clientes**, contra un oráculo de **conteo por
fuerza bruta O(n·k)** sobre las mismas posiciones.
*Sabotajes*: los dos de la 13 más la implementación ciega en el filo.
*Por qué cambió*: el ±5 % **por cliente** suspende al código correcto —**60,0 %**
de los clientes de esquina y **39,2 %** de los de filo quedan fuera, con sd 0,0753
y 0,0554— porque **es ruido binomial irreducible**. En agregado el correcto se
desvía **+1,54 %** y **+0,89 %**. Y `expected_views` ni siquiera toma la posición
del cliente: el oráculo tenía que ser el conteo exacto, no la fórmula.

---

## 6. Dependencias y unidades

```
52a (bucle arreglado) ──> es la línea base de 52b, y puede hacerla innecesaria
51  (acuse cableado)  ──> 52b (qué base es usable), N4
52b (lotes)           ──> N1, N2, N3a
53  (bancos)          ──> mide 51, 52a y 52b
54  (mutantes)        ──> independiente
```

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1 — el suelo** | **52a**, 54 | La última. Son las dos cosas medidas que se sabe que valen |
| **U2 — la autoridad** | 51, N4 | Tercera |
| **U3 — el instrumento** | 53 | Segunda |
| **U4 — el lote** | 52b | **Primera** |

**El lote es lo primero que se recorta**, y eso es un cambio de la v1, donde era el
corazón. La razón es que **es lo único que el panel no pudo confirmar** y las otras
tres unidades tienen su número.

**Predicción falsable, en cociente pareado porque los absolutos no reproducen:**

> **`52b / 52a` ≤ 0,25 en el régimen normativo (71,7 % moviéndose, B = 18).**

Si no se cumple, **la 52b no se entrega**, y la fase publica que el lote no
compra nada sobre un bucle arreglado. Es un resultado, no un fracaso: significaría
que el muro nunca fue la forma del bucle sino el trabajo por par cliente-entidad,
que es lo que P4 ya insinúa con su desglose.

*(La segunda predicción de la v1 —«si el residuo por cliente domina, el muro no
era el que digo»— **queda cerrada por el panel antes de empezar**: el residuo es
el 0,8–6,1 %. No se vuelve a abrir.)*

---

## 7. Riesgos declarados

| Riesgo | Estado | Mitigación |
|---|---|---|
| **La 52b puede no comprar nada sobre la 52a** | Es la predicción falsable del §6 | Orden de unidades invertido: la 52a va primero y se mide sola |
| **N6 y N3b están en rojo de partida** | Medido: 0,9339 contra 0,85; interés 0,84×sim | Declarados en su enunciado. Si no se superan, se publica el número |
| **Todos los cocientes de lote son cotas optimistas** | El remapeo fila→`NetId` con swap-remove no se midió | Entra en el primer banco de la 52b como partida propia, antes que ningún cociente |
| **El alcance del acuse puede no dar** | `ACK_WINDOW=32` alcanza 3,67 ticks; base usable 131,5/300 | Parámetro medido del 51. Si hay que ampliar la ventana, se dice el coste en cabecera y memoria |
| **Reescribir el delta puede romper lo que la 13 arregló** | Cinco de los siete arreglos **no los toca** (viven en `client.py`, `protocol.py`, `server.py`). CABLE-2 sobrevive pero se cuela en el residuo; **CABLE-4 queda sin cubrir** | `DeltaEncoder` **se conserva** —es el oráculo de N1 y el brazo A de N2, no puede borrarse—. Alcance real: **30 tests de 31** en dos ficheros, 14 vía el ayudante `_montar`. `test_una_base_vacia_no_revienta` se reescribe contra la rebanada vacía |
| **El `sim` puede no ser publicable** | Suelo de plataforma **70–105 %** del `sim`; en una corrida lo supera | Regla explícita: sin veredicto si `sim / suelo < 1,5` |
| **La §5b no la cubre el trinquete** | `n_entidades`, `vista_base`, `clave`, `lote`, `bajas`, `cambiado`: **ninguno detectado** por `test_idioma.py` | El pseudocódigo de este documento va en inglés (`key = client * n_entities + entity`, `base_view`, `current_view`) y aquí la §5b **se verifica leyendo**, no ejecutando |

---

## 8. Lo que queda fuera, dicho

- **El subsistema 47 (interés)**, con su número: **0,84 × sim**, 2,4× el
  presupuesto entero. Es el muro siguiente y lo dice N3b.
- **La predicción y el streaming de zona**, por la razón medida de la Fase 13.
- **`_apply` atómico**, los **19 hallazgos medios y leves sin refutar** y las **4
  decisiones de escribir** de la Fase 13.
- **El techo de C7**: sobre esta máquina un techo absoluto no es publicable.
- **La deuda entera de la Fase 12**, incluido el 44 y sus 17 hallazgos sin
  expediente.
- **Los 20 hallazgos de gravedad alta del panel que no vieron refutador.** Se
  aplican los que tocan al diseño; los demás quedan **con su estatus dicho**.
- **Cifrado, anti-trampas, NAT, matchmaking.** No es motor.

---

## 9. La nota de proceso, corregida

La v1 escribía que su defensa contra «medir un simulacro» era la igualdad byte a
byte de N1. **La defensa era buena y el documento que la contenía falló por otro
sitio**: la premisa de B, que mi propio §51 contradecía una página antes. Ningún
banco lo habría cogido, porque no era un error de medición sino de **lectura de mi
propio documento**.

Y hubo un segundo fallo, de instrumento y mío: **trunqué el JSON que recibía el
sintetizador del panel**, así que el acta del juez que encontró tres de los siete
bloqueantes —las altas perdidas, el orden de las bajas y la memoria invertida— **no
llegó a la síntesis**. Se recuperó del diario. Es exactamente el modo de fallo que
esta fase existe para arreglar, cometido montando el instrumento que iba a
arreglarlo.

De las dos cosas sale la regla que esta fase se lleva escrita:

> **Un documento de diseño se contrasta consigo mismo antes de mandarlo a nadie.**
> Las dos premisas que el panel tumbó —B y la memoria— eran contradicciones
> internas con un número ya escrito en otra sección del mismo fichero.
