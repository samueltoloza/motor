# Fase 17 — expediente de la escalada a Nivel C (Constitución §2)

**Frente U2. No entrega optimizador: entrega el requisito 1 del §2**, que es el
perfilado que descarta el rediseño algorítmico y la vectorización antes de pedir
el escalón nativo. Hasta hoy ese perfilado no existía escrito en ningún sitio del
repositorio, y sin él el Nivel C no se puede ni pedir.

Todo lo de aquí lo produce `benchmarks/s18_escalada.py` en una corrida. **No hay
un solo número citado de un informe**: el banco ejecuta los otros bancos y recoge
sus JSON. Citar sin reejecutar es como el «71,7 % que el §3 declara normativo»
entró en el diseño v1 de esta misma fase siendo falso.

---

## 1. Por qué U2 no escribió el optimizador

El diseño v1 proponía vectorizar el eje de clientes contra una puerta de 0,60. El
panel midió el **suelo** de esa técnica por ablación independiente:
**0,5979–0,6092 ideal** y **0,6636–0,6763 con relleno**. El mejor resultado
posible queda *en* el umbral o por encima, así que el criterio no podía aprobar
ni escribiéndolo bien.

Y el 0,60 era heredado: salía de la ablación de `argsort`/`searchsorted` que la
tabla inversa de la Fase 16 ya agotó. **Un solo número para tres mecanismos
distintos**, nunca re-derivado. El director cerró el frente con expediente.

---

## 2. P8 — los cuatro rediseños, con el número de hoy

| camino | fase | publicado | **hoy** | ¿reproduce? | puerta | ¿paga? |
|---|---|---|---|---|---|---|
| Lote (`BatchEncoder`) | 15 | 0,8798 [0,8087..0,9836] | **0,8766** | **sí** | 0,25 | **no** |
| Marcado por entidad (N2a) | 15 | 0,6640 [0,6101..0,7027] | **0,6536** | **sí** | 0,60 | **no** |
| Tabla inversa densa (P4) | 16 | 0,8482 | **0,7353** | **sí** | 0,60 | **no** |
| Vectorización del eje de clientes | 17 | 0,6092 [0,5979..0,6763] | *no implementada* | — | 0,60 | **no** |

**De los cuatro caminos, ninguno paga su peldaño con holgura — y «cero» era n = 1.**

La primera versión de este expediente publicaba «pagan cero» sobre una sola
corrida. La revisión midió que el número del marcado **cruza la puerta en 3 de 12
medidas** (0,6153 [0,5693..0,6536] contra 0,60), así que ni «cero» ni «uno» es
publicable: lo publicable es la frecuencia. Lo que el expediente afirma es que
**ninguno paga con margen**, no que ninguno pague nunca.

Los **tres** que se reejecutaron reproducen dentro de la tolerancia declarada.

Sobre esa tolerancia, y hay que decirlo porque es un defecto propio: **0,15 se
justifica como cociente y se aplica como diferencia**, y `0,6640 − 0,15 = 0,514`
queda por debajo de 0,60 — o sea que «reproduce» **nunca puede proteger a
«paga»**, y las dos columnas de la tabla son independientes por construcción. La
revisión midió además que la dispersión real de `m60` entre corridas es **0,0869,
un 58 % de la tolerancia**, así que 0,15 es holgada pero no absurda.

### Lo que no se reejecutó, y por qué

- **El lote sí se podía reejecutar, y la primera versión de este expediente lo
  declaró «no reejecutado» sin intentarlo.** Corre en segundos: **0,8766** contra
  el 0,8798 publicado. Sigue siendo cierto que `m52b_lote.py` no publica JSON y
  que ningún test del CI lo toca —deuda 26 del Estado del motor, viva desde la
  Fase 14—, pero eso no es motivo para no ejecutarlo.
- **La vectorización no existe**: su número es el suelo por ablación que midió el
  refutador del panel, no una implementación. Un suelo no es una medida del
  camino: es la cota de lo mejor que podría dar.

### Un defecto de este mismo expediente, medido y corregido

La primera versión del banco mapeaba «marcado» al campo `contra_columnas` de
`m60` —que es **la tabla medida contra otro denominador**, no el marcado— y
publicaba **«NO REPRODUCE» con 0,4693**. Comparaba dos cantidades distintas.

Lo destapó que el número saliera raro entre corridas (0,4693 con 40 rondas contra
3,3739 con 6) y mirarlo en vez de aceptarlo. Hoy cada número lo produce su banco:
`m56_diff` el marcado, `m60` la tabla.

---

## 3. P9 — el perfil que el §2 pide

El §2 exige perfilado «sobre presupuesto de frame real, con dispersión y estado
térmico». La pregunta que decide el frente es dónde está el coste: **en el trabajo
por par cliente-entidad, o en el número de llamadas.**

**El número arbitrado**, medido por el refutador con base coherente y el camino
del producto, 5 procesos × 12 repeticiones, control nulo 1,053:

| | fracción del coste |
|---|---|
| **por llamada** | **69,6 % [65,6..70,7]** |
| **por par cliente-entidad** | **30,4 % [29,3..34,4]** |
| razón 50 llamadas / 5 llamadas | **2,68 [2,48..2,80]** |

### El 91,2 % que este expediente publicó primero era el arnés

La primera ablación fijaba **una base de 20.000 entidades** que `_diff` barre
entera en cada llamada, cuando en el producto la base del cliente son **607,5**:
inflación **32,9×**. Y las particiones no hacían el mismo trabajo — 980.000 bajas
con k=50 contra 80.000 con k=5. Con cada codificador viendo solo su trozo, como
en el producto, **19,8 de los 91 puntos desaparecen**.

Corregido el arnés, este banco mide hoy **82,4 % por llamada con un control nulo
de 1,3212**, o sea 32 % de ruido propio bajo carga: **no distingue su número del
arbitrado**, y por eso publica el del refutador y no el suyo.

### Lo que esto cambia, y lo que no

**Matiza el nombre del frente, no lo derriba.** «El trabajo por par
cliente-entidad» describe el **30 %** del coste, no el 73 % que la Fase 14
atribuyó al diff — pero tampoco el 9 % que este expediente llegó a publicar. El
factor de exageración fue **3,3×**.

**No cambia** que el lote se probó dos veces y no pagó: agrupar llamadas choca con
que los conjuntos visibles son casi disjuntos (Jaccard medio 0,0204).

### Los límites de esta medida

- La ablación parte **el conjunto de entidades** en `k` llamadas; el producto hace
  una llamada **por cliente**. La granularidad es parecida pero **no es el mismo
  experimento**.
- Mide `encode` entero, no solo `_diff`: incluye empaquetado, cabecera y scratch.
- `benchmarks/m52b_lote.py` mide **76,8 %** de diff sobre pares en su propio
  reparto, que **no es el mismo experimento** —es el codificador por lotes,
  repartido por etapas— y queda como tercera lectura sin conciliar.
- Con control nulo entre 1,05 y 1,32 según la carga, **nada por debajo del 5 % es
  publicable con este arnés, y nada por debajo del 32 % bajo carga**.

## 4. P10 — lo que NO se ha descartado

El §2 exige descartar el rediseño algorítmico **y** la vectorización. Lo que este
expediente puede afirmar es que **cuatro rediseños concretos no pagan**, y eso no
es lo mismo que haber descartado la clase. Queda sin atacar, con su estimación:

1. **Reducir el número de llamadas.** El **69,6 %** del coste no escala con los
   pares, así que ningún rediseño del diff lo quita. Ninguna fase lo ha atacado
   directamente: la 14 y la 15 probaron **agrupar** llamadas —que es otra cosa— y
   chocaron con los conjuntos disjuntos. Lo que no se ha probado es **reducirlas**:
   menos clientes por tick, cadencia por cliente, o un formato que permita una
   llamada por tick en vez de una por cliente.
2. **Retirar el delta.** El banco del lazo mide que `force_baseline` —mandar la
   foto siempre— es **el más rápido de los tres caminos** en la colonia, y que el
   delta no produce ni un delta: 2.851 de 2.901 encodes caen al fallback. El coste
   del camino con el delta retirado **no está medido**, y es la comparación que
   falta antes de optimizar nada.
3. **La vectorización real**, no su suelo. Lo que hay es una cota por ablación.

**Con esto, el derecho al Nivel C sigue sin ganarse**, y ahora está escrito por
qué: no porque falte esfuerzo, sino porque quedan dos vías más baratas sin medir
y una de ellas —retirar el delta— apunta a que el problema podría no existir.

---

## 5. Estado térmico y reproducibilidad

Portátil pasivo, **no controlado**. Deriva del suelo medida en el subsistema 62:
**1,370** entre frío y carga sostenida. Todos los números de §2 son cocientes
pareados intra-proceso con rondas pares invertidas e IC90 bootstrap de la mediana
pareada; los de §3 llevan su control nulo publicado.

Reproducir el expediente entero:

```bash
.venv\Scripts\python.exe benchmarks\s18_escalada.py 40
```

Sale con `rc != 0` si no puede medir, que es la regla que la Fase 16 declaró
normativa y que esta fase convirtió en criterio: al empezar la cumplía **1 de 5**
bancos, y `s13_cierre`, `m60_emparejamiento` y `m56_diff` se arreglaron aquí.
