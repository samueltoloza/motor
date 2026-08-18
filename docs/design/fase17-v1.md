# Fase 17 — diseño v1

**Tres frentes, elegidos por el director: el instrumento, el muro y la deuda de
la Fase 12.**

Este documento se escribe **antes de la primera línea de código** y existe para
que el panel de jueces pueda derribarlo. Todo criterio de salida lleva aquí su
umbral, su sabotaje y el mutante que lo verificará; los umbrales se declaran
**antes de medir**, que es la única defensa que la Fase 16 demostró que funciona.

---

## 0. De dónde sale esta fase

La cadena, con lo que cada fase midió y lo que la siguiente le desmintió:

| Fase | Qué dijo | Qué midió la siguiente |
|---|---|---|
| 13 | el muro es la **forma del bucle** | falso: agrupar llamadas compra 1,2–1,5× |
| 14 | el muro es el **trabajo por par**: 73 % es el diff | el lote da 0,88× contra una puerta de 0,25 |
| 15 | quitar la comparación de columnas con marcado | **0,6640×** contra 0,60 → NO SUPERADO |
| 16 | tabla inversa densa | **0,8482×** contra 0,60 → NO SUPERADO, y U4 no se abrió |
| **16, sin buscarlo** | — | **el delta no produce ni un delta**: 2.851 de 2.901 encodes caen al fallback |

Y el instrumento con el que se juzga todo eso tiene su propia cadena: la Fase 15
puso un suelo que **se recalibraba hasta valer lo que el frame**; la 16 lo cambió
por trabajo fijo y le dejó el defecto contrario, **un listón 195,6× más corto**
que lo que vigila.

---

## 1. Lo que el director dejó fuera, y el riesgo que eso crea

**El frente del delta no entra en esta fase.** Es decisión suya y el diseño la
acata. Pero hay que escribir el riesgo, porque **U2 depende de él**:

Medido hoy sobre `benchmarks/s16_lazo_colonia.py`, régimen normativo de la
colonia, EXIT = 0:

```
marcado:  2.901 fotos · 0 deltas · 2.851 fallbacks · ratio 1,0000
coste del tick de red: marcado 109,69 ms · columnas 117,43 · foto 97,52
```

**El camino de la foto es el más rápido de los tres**, por **1,1249×**. U2 existe
para abaratar un emparejamiento que, en el único juego que el motor tiene, **se
calcula y se tira 2.851 veces de 2.901**.

Esto no cierra U2: puede que el trabajo por par sí exista en un régimen que la
colonia no representa. Lo que hace es **convertir esa pregunta en el primer
criterio del frente** (P5), medido **antes** de escribir el optimizador, con una
predicción de alcance que dispara sola. Si dispara, U2 no entrega un optimizador:
entrega el expediente de por qué no debía escribirse.

---

## 2. Los tres frentes

| id | frente | subsistemas | por qué ahora |
|---|---|---|---|
| **U1** | El instrumento: el último absoluto y el suelo | 61, 62 | Sin un suelo publicable, **cualquier** criterio que use `sim` de denominador queda sin veredicto por construcción. Bloquea a los otros dos |
| **U2** | El muro: el trabajo por par cliente-entidad | 63 | 73 % del coste de serializar, tres rediseños medidos y ninguno paga. Es lo último que queda por descartar antes del §2 |
| **U3** | La deuda de la Fase 12: física con altura | 44 | Lleva cinco fases pendiente. Arrastra el 31 % del kernel C y **138 tests** que codifican la premisa del plano |

**U1 va primero, y no por comodidad**: P6 y P10 se miden contra el suelo que U1
define. Medirlos con el listón de hoy sería repetir el defecto que la Fase 15
cometió y la 16 destapó.

---

## 3. U1 — el instrumento

### Subsistema 61 — `PRESUPUESTO_MS` deja de ser un absoluto

Decisión de dirección del 2026-08-18, ya registrada en
`tests/test_publicabilidad.ABSOLUTOS_HEREDADOS`: la enmienda al §4 **no se hace**
—el «~5.000» está acotado por escrito a lógica en bucle de Python puro y el techo
global ya se enmendó a ≥ 32.000 en la Fase 11—, y lo que se retira es el absoluto
de la puerta.

**P1 — la puerta del N sostenible es una conjunción.** `benchmarks/s13_cierre.py`
decide con **cociente sobre el suelo fijo Y presupuesto efectivo ≤ el absoluto del
§4**, igual que `partida_ecs_3ms` y `python_total_6ms`. Publica
`presupuesto_efectivo_ms` al lado del veredicto.
*Sabotaje*: multiplicar el suelo por 4. Con la puerta vieja eso **abría** la
puerta; con la nueva tiene que cerrarla.
*Umbral declarado*: con el sabotaje aplicado, el veredicto cambia en **4 de 4**
corridas. Sin él, no cambia en ninguna.
*Mutante*: `p1-presupuesto-absoluto` — devolver la comparación a `p50 <= 3.0`.

**P4 — ninguna puerta por absoluto de tiempo queda sin salida decidida.** Las dos
que el barrido ampliado destapó en la Fase 16 —`s9_texturas/UMBRAL_CADENA_MS` y
`s10_materiales/UMBRAL_CADENA_MS`, ambas contra 1.000 ms— salen de `descubierta` a
una salida real, y el registro lo comprueba **por AST contra el código**.
*Umbral declarado*: **0** entradas con `salida == "descubierta"` al cerrar la fase,
y el barrido descubridor sigue encontrando los mismos bancos que hoy (15).
*Mutante*: `p4-salida-decorativa` — declarar `cociente` sin denominador.

### Subsistema 62 — el suelo deja de ser un listón corto

Hoy: `SUELO_ITERACIONES = 12`, `suelo_p50` **0,1848 ms** contra un frame de 36,14
ms —**195,6×**— y la cola relativa **empeorando**, `p99/p50` de 1,90 a **3,25**.
Un listón que el motor supera siempre no separa nada.

**P2 — el suelo mide en la ventana del frame normativo.** El bloque hace trabajo
fijo y declarado, con la identidad `iteraciones × 2 × muestra == flops` ya
comprobada en el CI, y su mediana cae en una ventana del orden de los **3,0 ms**
que el §4 declara para el ECS.
*Umbral declarado, antes de medir*: `suelo_p50 ∈ [0,5 … 2,0] ms` con **n ≥ 20**
muestras intercaladas, y `p99/p50 ≤ 2,0`.
*Sabotaje*: volver a las 12 iteraciones de hoy. Tiene que suspender el criterio.
*Mutante*: `p2-suelo-corto`.

**P3 — el suelo no contamina el frame que mide.** Es la deuda 23 del Estado del
motor, que la Fase 15 dejó **SIN VEREDICTO** con el estadístico equivocado:
`0,9650 [0,6297..1,2983]`, una banda que no decide nada.
*Criterio*: `sim_p50` con bloque intercalado contra sin bloque, **IC90 bootstrap
de la mediana pareada** (20.000 remuestreos, semilla fija), tiene que **contener
1,0** con **anchura ≤ 0,10**.
*Por qué la anchura entra en el criterio*: sin ella, «contiene 1,0» lo cumple
cualquier banda ancha, que es exactamente cómo la 15 aprobó sin decidir.
*Sabotaje*: intercalar el bloque **dentro** de la medición de `sim` en vez de entre
frames. Tiene que sacar el intervalo de 1,0.
*Mutante*: `p3-suelo-dentro-del-sim`.

**Riesgo propio de P2, y va escrito**: subir el suelo de 0,18 a ~1 ms multiplica
por cinco lo que el bloque roba a la corrida. Si P3 suspende por culpa de P2, la
salida **no es bajar el suelo hasta que P3 pase** —eso sería elegir el parámetro
por su resultado, la regla 11— sino **retirar el bloque intercalado** y medir el
suelo en corrida aparte con su propia declaración térmica.

---

## 4. U2 — el muro

### P5 — el predicado de entrada, y se mide ANTES de implementar

**Pregunta**: ¿existe el trabajo por par en un régimen donde el producto use el
delta, o el delta es coste puro también fuera de la colonia?

*Cómo*: tres regímenes de fracción móvil —el **71,7 %** que el §3 declara
normativo, un 30 % y un 5 %—, con los tres caminos (`marcado`, `columnas`,
`force_baseline`) pareados intra-proceso, rondas pares con inversión de orden, y
el ratio de bytes publicado junto al de tiempo.

**Predicción de alcance, escrita antes de medir:**

> **Si en el régimen normativo del §3 el camino de foto completa no es más caro
> que el mejor camino de delta —cociente `delta/foto ≥ 1,00`— U2 NO se abre.**
> En su lugar entrega el expediente de retirada: qué régimen tendría que darse
> para que el delta pagara, medido, y qué cuesta mantenerlo mientras tanto.

Hoy, en la colonia, ese cociente es **1,1249**. La predicción está a un lado de la
frontera antes de empezar, y eso es deliberado: si el frente sobrevive, será
porque otro régimen lo salvó, no porque nadie miró.

*Mutante*: `p5-un-solo-regimen` — medir solo al 5 % de fracción móvil, el único
régimen donde el delta gana. Tiene que romper el criterio (regla 11: un parámetro
normativo no se ajusta para que el banco separe).

### P6 — vectorizar el eje que no colapsa

Solo si P5 no dispara. El coste es **por par cliente-entidad**: 50 clientes con
conjuntos casi disjuntos —Jaccard medio **0,0204**, medido por el panel de la
Fase 16—, así que el eje de clientes no colapsa y agrupar por él ya se probó dos
veces sin pagar.

*Criterio*: `nuevo / actual ≤ 0,60`, con **IC90 bootstrap de la mediana pareada
que no cruce 0,60**, sobre 50 clientes y 60 ticks.
*Control nulo*: el mismo camino contra sí mismo, que tiene que barrer 1,00 ± el
ruido publicado, **y corre en posición sorteada**, no siempre el último (deuda 27).
*Mutante*: `p6-sin-control-nulo`.

### P7 — el oráculo

El camino de hoy se conserva y **produce los mismos bytes**: 50 clientes, 60
ticks, 5 semillas, **0 discrepancias byte a byte**. Es lo que el §2 exige de
cualquier sustitución del camino caliente, y es lo que hizo creíble a la tabla
inversa de la Fase 16.
*Sabotaje*: cambiar un campo de `float16` a `float32` en el camino nuevo. Tiene
que dar discrepancia en el primer tick.
*Mutante*: `p7-oraculo-mudo`.

**El derecho al Nivel C (§2) no se pide en esta fase.** Si P6 falla, lo que la
fase entrega es el perfil sobre presupuesto de frame real con dispersión y estado
térmico —el requisito 1 del §2— y **ahí se para**. Pedir el escalón con el
perfilado en la mano es trabajo de la siguiente.

---

## 5. U3 — la deuda de la Fase 12: física con altura (subsistema 44)

Los tres criterios ya estaban escritos y falsados en
[fase12-v2.md](fase12-v2.md) §U3. **No se reescriben: se reemiten tal cual**, que
es lo que su expediente (P9 de la Fase 16) dejó comprobado que sigue vigente.

**P8 — C12: la broad phase conserva el orden de los pares**, y con ella la física
en llano es **bit a bit idéntica** a la de la Fase 11.
*Sabotaje*: acumular `dy²` en float64.
*Precondición ya verificada por el diseño de la 12*: con `dy = 0`, `(dx²+dy²)+dz²`
es bit-idéntico a `dx²+dz²` en float32. El riesgo real es **el orden de
acumulación**: permutar los mismos pares da **122–142 valores distintos de
12.000** con `np.add.at`.
*Mutante*: `p8-orden-permutado`.

**P9 — C13: re-medición.** F11-C3, F11-C4, F11-C5 y F11-C11 siguen verdes con la
física nueva, **con biblioteca nativa y sin ella**, y sus números se republican.
*Coste medido por la 12*: 128 tests, 21,6 s; con el vecindario que arrastra la
premisa, 40,0 s.
*Mutante*: `p9-solo-con-dll` — correr únicamente el camino nativo. Tiene que
romper el criterio, porque la degradación sin `.dll` es justo lo que C13 vigila.

**P10 — C14: el muestreo de altura cabe, y la cadencia se declara.** Coste añadido
por el terreno **≤ 0,5 ms p50 a 32.000 agentes**, con dispersión publicada y
**cuántos agentes muestrean por frame y por qué**.
*Sabotaje*: muestrear los 32.000 cada frame. **Medido por la Fase 12: 3,79 ms**, el
126 % del presupuesto de simulación entero.
*Estado de partida honesto*: este criterio existe hoy como `xfail` con **0,46–1,16
ms** contra un umbral de 0,5, y **su veredicto cruza el umbral según la
temperatura**. Por eso entra con una salida declarada de antemano:

> **Si con la cadencia declarada el p50 sigue cruzando el umbral entre corridas
> frías y calientes, C14 se reemite como cociente pareado contra el suelo de U1 —
> no se ajusta la cadencia hasta que el absoluto pase.**

*Mutante*: `p10-cadencia-a-medida`.

**Los 138 tests.** No son daño colateral: son el trabajo. Entrega declarada —
cuántos se reescriben sobre relieve, cuántos se quedan sobre el plano **a
propósito** y por qué, contado por fichero. Sin ese recuento, «U3 entregado» no
es verificable.

---

## 6. Lo que NO entra, y por qué

| fuera | motivo |
|---|---|
| **El delta: existir o retirarse** | Decisión del director. Su riesgo sobre U2 está escrito arriba y convertido en el criterio P5 |
| **`_inverse_table` crece con la edad de la sesión** | Va con el frente del delta. Sigue vivo en la deuda: 800 MB por codificador a NetId 100.000.000 |
| **Atacante on-path y cookie sin estado** | Exige cifrar el canal; fase propia |
| **El catálogo (UI, post)** | La compilación cuadrática de `Ui` —200 widgets **35,084 ms**— hay que arreglarla antes de añadirle nada, y eso no cabe con U3 dentro |

---

## 7. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **U2 optimiza algo que el producto no usa** | P5 se mide primero y su predicción dispara sola. Hoy está del lado que cierra el frente |
| **U3 no cabe** — 31 % del kernel C, 138 tests, y ya se recortó una vez en la Fase 12 | Es **la primera unidad de recorte**, y el corte se decide tras medir la cadencia de P10, no a mitad de implementación |
| **P2 y P3 se estorban**: un suelo más largo roba más frame | Escrito arriba: si chocan, se retira el bloque intercalado. No se baja el suelo hasta que P3 pase |
| **La máquina** | Portátil pasivo, no controlado. Deriva medida en la Fase 16: **1,96×** sobre `sim_p50` en 6 corridas. Ningún veredicto de esta fase se apoya en un absoluto de tiempo salvo los del §4, y esos van en conjunción |
| **16 hallazgos graves de la 16 sin refutar** | No se cierran aquí. Se dice que siguen sin medir |

---

## 8. Metodología, normativa para esta fase

Sale de la Constitución §4 y de las 21 reglas del Estado del motor. Se escribe
aquí porque la Fase 16 midió que declararla en el diseño **y no comprobarla** deja
el fichero de mutantes sin existir:

1. **Cociente pareado intra-proceso**, muestra a muestra, con control nulo en
   **posición sorteada**.
2. **Número par de rondas con inversión de orden.**
3. **IC90 bootstrap de la mediana pareada** (20.000 remuestreos, semilla fija).
   Nunca el p10–p90 de la muestra: no encoge al medir más.
4. **Estado térmico declarado** en toda corrida publicada.
5. **Todo banco sale con `rc != 0` si no es SUPERADO**, incluido SIN VEREDICTO.
   La Fase 16 declaró esta regla y su propio `m60` la incumplió devolviendo 0 en
   las tres ramas.
6. **Todo criterio entra con su mutante en `benchmarks/m63_mutantes.py`**, y la
   campaña corre **sobre `git worktree` aislado** comprobando `git status`
   idéntico antes y después.
7. **Todo mutante lleva su control**, y un control que no sobrevive invalida la
   corrida entera igual que uno que no muere.
8. **Un sabotaje se valida contando los valores que movió.** Es la regla 17, y
   nace de que corromper una columna que nace en `np.zeros` no cambiaba nada.

---

## 9. Criterios de salida, en una tabla

| id | frente | qué decide | umbral declarado |
|---|---|---|---|
| P1 | U1 | la puerta del N sostenible | veredicto cambia en 4 de 4 con el sabotaje |
| P2 | U1 | el suelo mide en la ventana del frame | `suelo_p50 ∈ [0,5 … 2,0] ms`, `p99/p50 ≤ 2,0`, n ≥ 20 |
| P3 | U1 | el suelo no contamina el frame | IC90 contiene 1,0 con anchura ≤ 0,10 |
| P4 | U1 | ninguna puerta sin salida | 0 entradas `descubierta` |
| P5 | U2 | **si U2 se abre** | `delta/foto ≥ 1,00` en el §3 → no se abre |
| P6 | U2 | la vectorización paga | `≤ 0,60` con IC90 que no cruza |
| P7 | U2 | el oráculo | 0 discrepancias byte a byte |
| P8 | U3 | orden de pares y bit-identidad | 0 valores distintos de 12.000 |
| P9 | U3 | re-medición con y sin `.dll` | los 4 criterios de la 11, verdes en ambos |
| P10 | U3 | el muestreo cabe | ≤ 0,5 ms p50 a 32.000, cadencia declarada |

---

## 10. Lo que promete y lo que no

**Promete**: un instrumento con el que los presupuestos del §4 se puedan juzgar
sin que el denominador regale margen, una respuesta medida a si el trabajo por par
merece optimizarse, y la física con altura que lleva cinco fases pendiente.

**No promete**: que U2 entregue un optimizador —su primer criterio puede cerrarlo—
ni que U3 entre entero. Y no toca el delta, que es donde el hallazgo más grande de
la Fase 16 sigue vivo.
