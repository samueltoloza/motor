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
| Lote (`BatchEncoder`) | 15 | 0,8798 [0,8087..0,9836] | *no reejecutado* | — | 0,25 | **no** |
| Marcado por entidad (N2a) | 15 | 0,6640 [0,6101..0,7027] | **0,6709** | **sí** | 0,60 | **no** |
| Tabla inversa densa (P4) | 16 | 0,8482 | **0,8637** | **sí** | 0,60 | **no** |
| Vectorización del eje de clientes | 17 | 0,6092 [0,5979..0,6763] | *no implementada* | — | 0,60 | **no** |

**De los cuatro caminos, pagan su peldaño: cero.**

Los dos que se reejecutaron **reproducen** dentro de la tolerancia declarada
(0,15 en cociente, derivada de la deriva de esta máquina medida en el subsistema
62: 1,370 entre frío y carga sostenida).

### Lo que no se reejecutó, y por qué

- **El lote** vive en `benchmarks/m52b_lote.py`, que no publica JSON y que
  ningún test del CI toca —deuda 26 del Estado del motor, viva desde la Fase 14—.
  Se declara sin reejecutar en vez de copiar su número como si se hubiera medido.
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

El mismo trabajo total, partido en `k` llamadas:

| llamadas | tiempo del MISMO trabajo |
|---|---|
| 5 | **3,5339 ms** |
| 10 | 5,2184 ms |
| 25 | 10,1476 ms |
| 50 | **19,7227 ms** |

**Coste por llamada: 17,99 ms de 19,72 = 91,2 %.** Control nulo (la misma
partición dos veces): **1,1342×** de ruido propio, o sea que el efecto —5,6×
entre los extremos— es cuarenta veces mayor que el ruido del arnés.

### Lo que esto cambia, y lo que no

**Cambia el nombre del frente.** «El trabajo por par cliente-entidad» describe el
9 % del coste, no el 73 % que la Fase 14 atribuyó al diff. Lo que domina es la
**granularidad**: 50 llamadas pequeñas cuestan 5,6× lo que 5 grandes con el mismo
trabajo dentro.

**No cambia** que el lote ya se probó dos veces y no pagó. Agrupar llamadas por
cliente choca con que los conjuntos visibles son casi disjuntos —Jaccard medio
0,0204, medido por el panel de la Fase 16—, así que agrupar obliga a materializar
o a recortar, y eso es lo que las Fases 14 y 15 midieron en 0,88×.

### Los límites de esta medida, dichos aquí y no después

- La ablación parte **el conjunto de entidades** en `k` llamadas; el producto hace
  una llamada **por cliente** con su conjunto visible. La granularidad es
  parecida —400 entidades por llamada contra las ~563 reales— pero **no es el
  mismo experimento**.
- Mide `encode` entero, no solo `_diff`: incluye empaquetado, cabecera y scratch.
- El control nulo da 1,1342, que es ruido alto. La conclusión aguanta porque el
  efecto es 5,6×, pero **cualquier afirmación de precisión por debajo del 13 % no
  es publicable con este arnés**.
- Una sola semilla, un solo régimen de fracción móvil.

---

## 4. P10 — lo que NO se ha descartado

El §2 exige descartar el rediseño algorítmico **y** la vectorización. Lo que este
expediente puede afirmar es que **cuatro rediseños concretos no pagan**, y eso no
es lo mismo que haber descartado la clase. Queda sin atacar, con su estimación:

1. **Reducir el número de llamadas.** El **91,2 %** del coste no escala con los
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
