# Fase 14 — La red, de verdad (diseño v1)

La Fase 13 construyó la red y la red funciona. Lo que no consiguió fue
**verificarse a sí misma**, y dejó un muro localizado con su número. Esta fase
tiene un solo objetivo y se puede decir en una frase:

> **Que los bancos midan el producto, y que el producto quepa en el tick.**

No hay funcionalidad nueva. Es una fase de **deuda**, elegida por el director
sobre las otras dos opciones (el subsistema 44 de la Fase 12, o frente nuevo del
catálogo), y el motivo es que la red de hoy está en el peor estado posible: un
subsistema **creído** correcto. Tres criterios en verde no arbitran, ocho
mutantes destructivos sobreviven, y el techo de clientes no es reproducible.

---

## 1. Qué hereda esta fase, con el número delante

De la [deuda declarada de la Fase 13](../fase13-informe.md#4-deuda-declarada),
las siete filas que esta fase asume:

| # | Deuda heredada | El número |
|---|---|---|
| **D1** | **C4 no superado**: `red/sim` = 15,17× contra un umbral de 0,35 | El delta se lleva el **77 %**, en las dos condiciones térmicas |
| **D2** | **C6 mide un simulacro**: su banco reimplementa el delta dentro del test | Al lazo real la tasa aplicada cae de 242/300 al **10–14 %**; con 18 fragmentos, **0 de 101** |
| **D3** | **NET-2: el mapa de acuse del 46 no lo llama nadie** | **Ocho mutantes destructivos** sobreviven al banco de cliente + servidor + delta |
| **D4** | **C3 solo arbitra con latencia cero** | A retraso de acuse 2 da **0,9356** contra un umbral de 0,85. Y su sabotaje vale **1,0000 por álgebra** |
| **D5** | **C5 no arbitra en el borde** | Dos implementaciones ciegas en el filo pasan **250 tests**. Sin cubrir: el **36,7 %** del mundo |
| **D6** | **C1: la mitad «generación» sin medir** (ID-2) | Tres mutantes sobreviven a 120 tests |
| **D7** | **C8: ningún test abre un socket** (NET-4) | Tres mutantes que dejan `UdpLink` inservible sobreviven. El test **está escrito** y sin integrar |

**No asume** las filas 8 a 12 —`_apply` atómico, los 19 medios sin refutar, las 4
decisiones de escribir, el techo irreproducible de C7, y la deuda entera de la
Fase 12—. Se dice aquí para que no se lea como cobertura completa.

---

## 2. La tesis: el muro es uno solo, y los tres números apuntan a él

No es una hipótesis: son tres mediciones independientes de la fase anterior que
señalan la misma línea de código.

| Medición | Qué dijo |
|---|---|
| C4, desglose por partidas | el delta es el **77 %** del coste de red, idéntico en las dos condiciones térmicas |
| C7, cuatro barridos | **la partida que rompe el tick es el delta** en los cuatro, a 3,5×–4,4× el interés |
| C10, caudal | el delta solo reduce **1,36×** y no cierra: hizo falta cuantizar |

Y la causa está localizada: `DeltaEncoder.encode` es **un `encode` de Python por
cliente y tick**, o sea 50 recorridos de `WireSchema.pack` sobre arrays de ~618
filas. Es exactamente el patrón cuyo techo la Constitución §4 fija en ~5.000
elementos —el que la enmienda de la Fase 13 conservó acotado a «lógica
por-entidad en bucle de Python»— aplicado al eje equivocado: **se recorre en
Python el eje que se quiere escalar**.

Es la misma forma que tuvieron los dos hallazgos grandes del proyecto:

- **`nearest` (Fase 11)**: el coste no era por candidato, era **materializar
  candidatos**.
- **`global_poses_many` (Fase 11)**: el coste no era por hueso, era **por llamada
  a numpy**. Cien personajes se posan con las **mismas 16 llamadas** que uno.

Aquí es idéntico: el coste no es por entidad replicada, es **por cliente**,
porque cada cliente paga su propio peaje de llamadas a numpy sobre 618 filas.
**50 clientes deben serializarse con las mismas llamadas que uno.**

---

## 3. Los parámetros normativos

Se heredan los cuatro de la Fase 13 §3 y **se añaden dos**, los dos porque su
ausencia hizo que un criterio no arbitrara.

| Parámetro | Valor | De dónde sale |
|---|---|---|
| Entidades | **20.000** | Fase 13 |
| Densidad | **0,347 ent/m²** | Fase 13 |
| Radio de interés | **24 m** | Fase 13 |
| Tick | **20 Hz** (50 ms) | Fase 13 |
| Clientes de referencia | **50** | Fase 13 |
| **Latencia de acuse** | **2 ticks** (100 ms RTT) | **NUEVO (D4)**. Es el punto donde C3 dejaba de arbitrar, así que entra como condición y no como excusa |
| **Fragmentos por paquete** | **≥ 9** (población normativa) | **NUEVO (D2)**. Es el único separador entre el banco de C6 y el producto |

Y **un cambio de denominador que hay que declarar antes de medir nada**: el `sim`
de C4 en la Fase 13 era **sintético** —mover 20.000 posiciones y reconstruir la
rejilla, 1,75 ms— contra los **20,2–31,1 ms** de la colonia real. Un cociente
`red/sim` sobre el denominador sintético es 12× más exigente que sobre el real, y
publicar los dos como si fueran el mismo número es la trampa que esta fase existe
para no repetir.

**`sim` normativo de esta fase = la colonia real a 20.000 agentes**, con su banda
publicada. El sintético se conserva **como control**, nunca como denominador.

---

## 4. Los subsistemas

Cuatro. Ninguno es funcionalidad nueva.

| # | Subsistema | Capa | Qué cierra |
|---|---|---|---|
| **51** | **El acuse cableado** | L2 | D3, y quita al cliente la autoría de la base del delta |
| **52** | **Codificación por lotes** | L2 | D1 — el muro |
| **53** | **Los bancos, sobre el producto** | — | D2, D4, D5 |
| **54** | **Barrido de mutantes de la 13** | — | D6, D7, y los ocho de D3 |

### 51 — El acuse cableado

Hoy el servidor lee el tick reconocido **de la carga que escribe el cliente**
(`acked_tick_of(session)`), y el mapa de acuses del transporte —`was_acked`,
`latest_acked`, `FLAG_ACK`, `sequence_newer`— no lo llama nadie. Dos
consecuencias medidas: los ocho mutantes de D3, y que la base del delta la
**elige el cliente** (el exploit CABLE-2, cerrado con una vuelta atrás a la foto
que trata el síntoma).

El diseño correcto invierte quién lo dice:

```
servidor manda el tick T  ->  fragmentos con secuencias  S..S+k
                              registra  {S..S+k} -> T
cliente acusa               ->  bitfield del 46
servidor:  T es base usable  <=>  TODAS sus secuencias están acusadas
           base del delta = el mayor T usable
```

**«Todas sus secuencias» es la parte que importa**, y es justo lo que el banco de
C6 no podía ver: a **un** fragmento «el tick llegó» y «el datagrama llegó» son la
misma frase, y por eso el simulacro coincidía con el producto. A nueve
fragmentos, con 20 % de pérdida, la probabilidad de que un tick entero llegue es
0,8⁹ = **13,4 %** — el número que la revisión midió al llevarlo al lazo real. Un
mecanismo que solo acusa datagramas no puede replicar contra ticks.

Consecuencias que este diseño asume:

- **`acked_tick` deja de venir del cliente.** El campo se retira del formato del
  49 y con él la clase entera de CABLE-2 — un cliente no puede volver a nombrar
  una base que no recibió.
- **La vuelta atrás a la foto (`fallbacks`) se conserva** como red de seguridad,
  pero su contador debe caer a cero en el camino sano. Si no cae, el acuse no
  está diciendo la verdad, y ese es su test.
- **El plazo de 13,4 % es real y no se arregla acusando mejor.** Se arregla
  mandando menos bytes (52) o admitiendo que la base útil está más atrás. El
  criterio C6 nuevo mide la tasa **sobre el producto**, con lo que salga.

### 52 — Codificación por lotes

El corazón de la fase. Hoy:

```python
for session in sessions:            # 50 vueltas de Python
    encoder.encode(...)             # ~12 llamadas numpy sobre 618 filas
```

Lo que se propone, y **el eje que se recorre en Python pasa a ser el de los ticks
base, no el de los clientes**:

**(a) La foto pendiente es del mundo, no del cliente.** Hoy cada `DeltaEncoder`
guarda hasta 80 fotos de sus 618 filas: 50 × 80 × 618 = **2,47 M filas**. Se
sustituye por **una foto de mundo por tick pendiente**: 80 × 20.000 = **1,6 M
filas**, y —lo que de verdad importa— **independiente del número de clientes**.

**(b) El «qué cambió» es del mundo, no del cliente.** Que la entidad *e* cambiara
entre el tick T₀ y el T₁ no depende de quién la mire. Se computa **una máscara
global por tick base**, vectorizada sobre las 20.000, y el número de ticks base
distintos entre los N clientes está acotado por la dispersión del RTT —típicamente
**1 a 3**, no 50—. Ése es el eje que sí se puede recorrer en Python.

**(c) El interés ya viene en CSR**, que es la estructura correcta y ya existe:
`members` es la concatenación de lo que ve cada cliente, ~30.900 índices para 50
clientes. Entonces:

- reunir columnas: `columns[name][members]` — **una llamada por campo, para los
  50 clientes**, en vez de 50;
- escala y conversión de tipo: **una** `astype` sobre el CSR entero;
- la selección de filas a mandar: `changed[members]`, una máscara sobre el CSR.

**(d) Las bajas se sacan comparando dos CSR, no cliente a cliente.** Lo que un
cliente deja de ver es `vista_base \ vista_actual`. Con los pares
`(cliente, entidad)` codificados en una clave `int64` —`i * n_entidades + e`— la
diferencia de los dos conjuntos completos es **una operación vectorizada sobre
~62.000 elementos**, no 50 operaciones sobre 618.

**(e) Lo único que queda por cliente es cortar y pegar bytes.** El formato de
cable es **por columnas dentro del paquete**, así que el buffer del cliente *i*
no es un tramo contiguo del lote: hay que concatenar el tramo de *i* de cada
columna. Eso son `nº de campos + 2` rebanadas de `memoryview` y un `b"".join`
por cliente — **cero llamadas a numpy y cero trabajo por elemento**.

Ese residuo por cliente es irreducible sin cambiar el formato, y se declara
como tal: la fase **no** propone cambiar el formato de cable para hacerlo
contiguo, porque el formato por columnas es lo que da los 25,00 B/entidad planos
que C2 mide, y romperlo para ganar unos microsegundos de `join` sería pagar el
criterio bueno por el malo.

**Presupuesto que este diseño se pone**, y es la predicción falsable de la fase:
de los **14,2 ms** de delta a 50 clientes (máquina tranquila), bajar a **≤ 2,4 ms**
—un **6×**—, que es lo que hace falta para que C4 quepa con el `sim` real.

### 53 — Los bancos, sobre el producto

| Banco | Qué cambia | Por qué |
|---|---|---|
| **C6** | corre el **lazo real** —servidor + transporte + cliente— con la población normativa, ≥ 9 fragmentos, 20 % de pérdida | D2: hoy reimplementa el delta dentro del test |
| **C3** | latencia de acuse **2 ticks** (§3), y el brazo de sabotaje deja de ser el que vale 1,0000 por álgebra | D4: el criterio descansaba entero en el brazo sano |
| **C5** | los clientes se colocan **en el borde**, cubriendo el 36,7 % del mundo que el banco evitaba | D5: dos implementaciones ciegas en el filo pasan 250 tests |

**El sabotaje de C3 hay que rehacerlo, no retocarlo.** «Mandar la foto completa
cada tick» da ratio 1,0000 por definición de la fracción: no puede fallar con
ningún código, así que no mide nada. El sabotaje nuevo tiene que ser un delta
**mal calculado pero plausible** —contra la última **enviada** en vez de la
reconocida, que es el que C6 ya usa y sí tiene que perder.

### 54 — Barrido de mutantes de la 13

Los ocho de D3 más los tres de D6 y los tres de D7. **No es una revisión: es una
campaña de mutación declarada**, con el mutante escrito, ejecutado, y el test que
lo caza. El test de D7 ya está escrito por el refutador de la fase anterior y
solo falta integrarlo.

---

## 5. Dependencias y unidades

```
51 (acuse cableado) ──> 52 (necesita saber qué base es usable)
52 (lotes) ──────────> 53/C4, C6
53 (bancos) ─────────> mide 51 y 52
54 (mutantes) ───────> independiente
```

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1 — el muro** | 51, 52 | La última. Sin esto la fase no existe |
| **U2 — el instrumento** | 53 | Segunda |
| **U3 — el barrido** | 54 | **Primera** |

**Predicción falsable de la fase:** si el lote no baja el delta a **≤ 2,4 ms** a
50 clientes, **C4 no se supera tampoco esta vez** ni siquiera con el `sim` real
como denominador, y la fase entrega el instrumento arreglado sobre un producto
que sigue sin caber. Se dirá con esas palabras.

**Y una segunda, más incómoda:** si el residuo por cliente del punto (e) resulta
dominante —o sea si el `join` y las rebanadas cuestan más que el trabajo
vectorizado que quitan— el lote no compra nada y **el muro no era el que digo
que es**. El banco tiene que separar las dos partidas desde el primer día, no al
final.

---

## 6. Criterios de salida

Siete. Los cuatro primeros son de esta fase; los tres últimos son criterios de
la Fase 13 **re-emitidos** porque su banco no los arbitraba.

**N1 — El lote y el bucle producen los MISMOS bytes.** Sobre 300 ticks, 50
clientes, 20 % de pérdida y acuses con la latencia normativa, el paquete que sale
del codificador por lotes es **byte a byte idéntico** al del codificador por
cliente, para los 50 clientes y los 300 ticks.
*Sabotaje*: el lote que corta el CSR sin rehacer la disposición por columnas
dentro del paquete —el error natural de esta refactorización—.
*Por qué es el primero*: sin él, cualquier ganancia de N2 es indistinguible de
mandar menos cosas.

**N2 — El coste de serializar deja de crecer con el número de clientes.**
Cociente pareado intra-proceso `lote / bucle`, alternando muestra a muestra e
invirtiendo el orden intra-par, a los parámetros normativos: **≤ 0,25** a 50
clientes.
*Control nulo*: el mismo codificador contra sí mismo → **1,00 ± dispersión**.
*Y se publica el desglose en dos partidas* —trabajo vectorizado contra residuo
por cliente— porque es lo que falsa la segunda predicción del §5.

**N3 — El coste de red cabe en el tick, con el `sim` que existe.** `red/sim`
≤ **0,35** con `sim` = **la colonia real** (§3), 50 clientes, medido pareado
red-ON / red-OFF en el mismo proceso.
*Se publica al lado, y como informativo, el mismo cociente contra el `sim`
sintético*, para que la comparación con la Fase 13 sea posible y para que quede
constancia de que el denominador cambió.
*Regla de publicabilidad*: si el veredicto cambia entre las colas p10 y p90 de
`sim`, se emite **sin veredicto** con el motivo (Constitución §4, y la regla que
la Fase 13 §7/C4 ya llevaba).

**N4 — La base del delta la decide el servidor, no el cliente.** Ningún módulo
lee un tick de acuse escrito por el cliente. Un cliente que mienta —acusando un
tick que no recibió, o el tick 0 para siempre— **no cambia los bytes que salen**
más allá de lo que le corresponde por su pérdida real.
*Sabotaje*: el camino de hoy —`acked_tick_of(session)`—, que subía el caudal a
**17,21 MB/s** sin autenticar nada.
*Y el contador que lo vigila*: `fallbacks` = **0** en el camino sano de 300
ticks. Si no es cero, el acuse no está diciendo la verdad.

**N5 — C6 sobre el producto.** El lazo real —servidor, transporte, cliente— con
la población normativa (**≥ 9 fragmentos**), 20 % de pérdida y 300 ticks: se
publica la **tasa de ticks aplicados** y el error máximo contra el estado del
servidor **en ese tick**, ≤ 1e−3 m.
*Sabotaje*: delta contra la última foto **enviada**.
*El umbral de la tasa no se fija aquí*: la teoría dice 13,4 % a nueve fragmentos
y ese suelo es del canal, no del código. **Lo que el criterio exige es que el
número publicado sea el del producto**, con su banda, y que el sabotaje quede por
debajo con separación declarada. Fijar un umbral antes de medir sería repetir el
error de la v1 de la Fase 13 —una premisa falsa que hacía el criterio
inejecutable—.

**N6 — C3 con latencia.** El delta pesa **≤ 85 %** del paquete completo **a
retraso de acuse 2 ticks** (§3).
*Sabotaje nuevo*: delta contra la última **enviada** — que sí puede fallar, al
contrario que el de hoy, que vale 1,0000 por álgebra.
*Nota*: hoy a retraso 2 da **0,9356**. **Este criterio está declarado en rojo
antes de empezar**, y superarlo depende de que 51 mejore la base usable. Si sale
que no, se publica el número y se dice que no se superó.

**N7 — C5 en el borde.** El cliente recibe **0** entidades fuera del radio y
**todas** las de dentro, con los clientes colocados en el **filo del mundo** —el
36,7 % que el banco de la 13 no cubría—, y las vistas dentro del ±5 % de lo que
la terna predice **corregida por el recorte del borde** (un cliente del filo ve
medio círculo, y compararlo contra el círculo entero suspendería al código
correcto).
*Sabotajes*: los dos de la Fase 13 —radio infinito y solo el vecino más
próximo— más el tercero que la revisión encontró: la implementación **ciega en el
filo**.

---

## 7. Riesgos declarados

| Riesgo | Estado | Mitigación |
|---|---|---|
| **N3 puede ser inalcanzable aunque el lote funcione** | Con el `sim` sintético lo era: el interés solo (4,7 ms) ya vale 2,7× | Por eso el denominador cambia **antes** de medir y se declara en §3, no después de ver el resultado |
| **N6 está en rojo antes de empezar** | Medido: 0,9356 contra 0,85 | Declarado en su enunciado. Si no se supera, se publica |
| **El residuo por cliente puede dominar** | Sin medir | El banco separa las dos partidas desde el primer día (§5, segunda predicción) |
| **Reescribir el delta puede romper lo que la 13 arregló** | Siete arreglos vivos: CABLE-4, LAZO-3, ID-1, NET-1, FAL-2, NET-3, CABLE-2 | N1 es byte a byte contra el camino viejo, y los siete tests siguen corriendo contra los dos codificadores |
| **La foto de mundo por tick cambia el perfil de memoria** | Calculado: 1,6 M filas contra 2,47 M, pero **el pico ya no depende de los clientes** | Se mide, no se calcula. Va en el informe con su número |
| **Ninguna de las dos partes toca la iGPU** | La fase es CPU pura | Todo `--headless`, como manda el proceso |
| **La máquina no fue reproducible en la fase anterior** | C7 dio banda de 20× | Ningún criterio de esta fase es un **techo absoluto**: los siete son cocientes pareados, igualdades byte a byte o cuentas |

---

## 8. Lo que queda fuera, dicho

- **La predicción y el streaming de zona.** Siguen fuera por la razón medida de
  la Fase 13 (45,47 m por orden de fila; 10,85 m por dos `World`). El 45c ya
  existe y desbloquea el 50, pero **abrirlo no es esta fase**.
- **`_apply` atómico** (deuda 8 de la 13). Exige un único punto de fallo en el
  cliente y es rediseño del 49, no del muro.
- **Los 19 hallazgos medios y leves sin refutar** (deuda 9). No se refutan aquí:
  hacerlo es una revisión, no una fase.
- **Las 4 decisiones de escribir** (deuda 10) — ¿viaja el scratch por el cable y
  con qué frecuencia?—. Se contestarán cuando exista el 50.
- **El techo de C7.** No se vuelve a medir: la Fase 13 ya estableció que **sobre
  esta máquina un techo absoluto no es publicable**. Lo que esta fase publica es
  el cociente antes/después, que sí lo es.
- **La deuda entera de la Fase 12**, incluido el subsistema 44 y sus 17 hallazgos
  sin expediente. El director la aplazó al elegir el alcance de esta fase.
- **Cifrado, anti-trampas, NAT, matchmaking.** Igual que en la 13: no es motor.

---

## 9. La nota de proceso que esta fase lleva escrita

La Fase 13 aprendió que el modo de fallo dominante mutó a **bancos que miden un
simulacro del producto**. Esta fase se abre para arreglar precisamente eso, lo
cual la deja expuesta a la versión recursiva del mismo error: **escribir un banco
nuevo que mida un simulacro del banco viejo**.

La defensa concreta, y es N1: **el criterio de corrección de la fase es una
igualdad byte a byte contra el camino que ya está en producción**, no una
propiedad que yo declare. Un lote que produzca otros bytes falla aunque parezca
más correcto que el bucle.

Y la segunda defensa es el §5: **las dos predicciones falsables están escritas
antes de medir**, con número, y una de ellas dice cómo se comprobaría que estoy
equivocado sobre cuál es el muro.
