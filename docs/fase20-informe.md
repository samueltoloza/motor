# Fase 20 — informe: superficies

**Estado:** subsistemas entregados · **`S6` sin veredicto** · deuda declarada abajo
**Tests:** 1.785, `EXIT = 0` · lint y formato limpios
**Diseño:** [v2](design/fase20-v2.md) · **Panel:** [acta](design/fase20-v1-panel.md) · **v1:** [conservado](design/fase20-v1.md)

Diecinueve fases construyeron un motor de simulación: miles de agentes
vectorizados sobre un plano, colisión de círculos en XZ y terreno de altura por
columna. **Nada de eso sabía qué es una pared** — un heightmap no puede
representar un voladizo, una pared vertical ni un techo, por construcción.

Esta fase lo arregla, y su resultado de fondo no es el código: es que **el motor
salió razonablemente sano y el aparato que lo verifica no**. El panel derribó los
diez criterios del diseño antes de escribir una línea; la revisión adversarial
encontró que seis mutantes sembrados en el motor pasaban la batería en verde.

---

## 1. Qué entrega

| # | subsistema | dónde |
|---|---|---|
| **63** | Malla de colisión y rejilla de triángulos | `engine/collision/mesh.py`, `grid.py` |
| **64** | Las tres consultas y el raycast | `engine/collision/queries.py`, con su oráculo en `brute.py` |
| **65** | Movimiento resuelto, camino doble | `engine/collision/resolve.py` |
| **66** | Plataformas móviles y transporte | `engine/collision/dynamic.py` |
| **67** | Cámara de seguimiento con colisión | `engine/camera/follow.py` |
| **68** | Decodificador WAV | `engine/audio/decode.py` |
| **69** | El slice | `games/plataformas/` |

**Capacidad, medida con `git diff --shortstat`:** producción **+3.499 líneas
netas**, instrumento **+2.561**. El cociente es **0,73×**, muy por debajo del
3,33–8,3× de las fases recientes, y **no significa que se haya medido poco**: el
oráculo de fuerza bruta (269 líneas) vive en `src/` porque la Constitución §2 lo
quiere conservado como referencia, y los docstrings del motor cargan la evidencia
del panel. Contado donde le toca, el instrumento pesa más de lo que dice la cifra.

La estimación del diseño era 14.700–19.000 líneas totales; el real ronda las
6.100. **La estimación se pasó ~2,5×**, y su base —comparar con `engine.physics`
+ `engine.spatial`— no era mala: lo que sobró fue el multiplicador de flujo, que
se aplicó a una fase cuyo instrumento vive en parte dentro de la producción.

---

## 2. Dos correcciones antes que nada

**El mensaje del commit `59f29ad` declara arreglado un defecto que no lo estaba.**
Dice que la velocidad que crecía sin cota quedó corregida al integrar con el 65.
No se arregló: se **acotó**. Pasó de −98 m/s a −30 m/s porque `clamp_velocity` la
topa, no porque el deslizamiento funcionara. El defecto real —`DynamicWorld.step`
deslizaba una vez por frame y solo contra el contacto más cercano, mientras
`move_and_slide` lo hace en cada pasada— siguió vivo hasta la revisión. Es el
patrón de la entrada 13 de la Fase 19: deuda declarada que esconde un corruptor.

**`S6` pasa a SIN VEREDICTO.** Se publicó como una puerta en verde y otra en rojo.
Con el banco corregido no puede emitir veredicto en esta máquina, y el §4.1 dice
por qué: un absoluto medido con la máquina sucia no es publicable.

---

## 3. Los criterios

| | veredicto | el número |
|---|---|---|
| `S1` clasificación | **cumplido** | partición exhaustiva y disjunta sobre 202.000 normales, con 2.000 en el borde exacto; el sabotaje (`>=`) las mete en **dos clases** |
| `S2` suelo | **cumplido** | 0 discrepancias contra fuerza bruta, 20 semillas × 3 tamaños de celda; sabotaje por centroide **375–554 por 1.000** |
| `S2b` paredes | **cumplido** | mismo multiconjunto que el oráculo, `r/cs` de 0,1 a 2,0; **1.852 a 174.964** pares verdaderos publicados; la celda suelta pierde desde `r/cs = 0,10` |
| `S3` techo | **cumplido** | dos plantas distinguidas, 0 discrepancias; sabotaje «el máximo global» separa |
| `S4` túnel | **cumplido** | 0 fugas con ρ ≥ 1,2; sabotaje a **ρ = 0,50** con ≥ 5 por 1.000; brazo de caída libre y control por fuerza bruta |
| `S5` penetración | **cumplido** | **7,75e-07 m** con 3 pasadas (puerta 1e-5); 1 pasada da 4,45e-01 |
| **`S6` presupuesto** | **SIN VEREDICTO** | dispersión del suelo **1,789** contra un límite de 1,30 |
| `S7a` transporte | **cumplido** | camino correcto **0,00082 cm** (puerta 0,1); sabotajes **287,679** y **6,820 cm** |
| `S7b` apoyo | **publicado** | con sus dos controles: plataforma quieta **0,00000 cm**, placa sin teselar 0,0009 |
| `S7c` dos plataformas | **cumplido** | C1, C2 y C3; el resolvedor secuencial da **1,68e-03 m** contra una puerta de 1e-4 |
| `S8` cámara | **cumplido** | 0 frames bloqueados; el acortado contra su oráculo, **4,2e-06 y 1,7e-06 m** |
| `S9` audio | **cumplido** | identidad contra referencia independiente; sabotaje de orden de bytes separa |
| `S10` slice | **cumplido** | siete observables sobre su suelo, los tres corregidos verificados con mutante |
| `S11` capas | **cumplido** | `engine.collision` y `engine.camera` con su entrada propia |

---

## 4. El panel: el diseño no pasó

Cuatro jueces, tres rondas **en serie** —medir tres a la vez en esta máquina, con
su ×3,09 de sensibilidad a contención, habría dado números inservibles—, y **cero
líneas de producción escritas**.

**De los diez criterios del v1, ninguno sobrevivió intacto**: cuatro no podían
suspender, dos dependían de constantes que el documento no declaraba, dos tenían
el sabotaje roto, uno medía el objeto equivocado y uno cazaba el fallo
equivocado.

Y las tres preguntas de diseño se respondieron con números, **las tres
confirmando la dirección propuesta y tumbando el argumento con que se defendía**:

- **Rejilla**, pero porque es 3,2–4,2× más rápida a M=1 y construye 14,9× más
  barato — no porque `SpatialGrid` se reutilice, que era falso: indexa un
  elemento en una celda y un triángulo necesita entre 2,5 y 186 entradas.
- **Subpasos**, pero el riesgo no son ellos —escalan lineal— sino que una ronda
  de `move_and_slide` cuesta **5,63×** una consulta. De ahí `M_MOVE = 16`.
- **Transformada al espacio local**, pero el caso de dos plataformas no es de
  consulta sino de **transporte**: acumular deltas manda al cuerpo cientos de
  metros y promediar deja el cuerpo a mitad de camino entre dos respuestas
  correctas.

---

## 5. La revisión adversarial: el aparato no arbitraba

Tres revisores con lentes distintas. **Del orden de cuarenta hallazgos, nueve
bloqueantes**, tres de ellos confirmados por dos revisores independientes. La
batería de 1.777 tests estaba en verde con todos dentro.

**24 mutantes sembrados, 18 supervivientes.** El que resume la fase: sustituir
`transport()` por `return positions` —transporte de plataformas completamente
muerto— dejaba el observable de `S10` en **4,838771203651044, idéntico bit a
bit** al motor intacto. Porque medía la traslación que el guion escribía, no el
desplazamiento del cuerpo. Es el modo de fallo del subsistema 48 dentro del
criterio escrito contra el subsistema 48.

Seis mutantes que sobrevivían **hoy caen**, cada uno comprobado ejecutándolo:

| mutante | antes | ahora |
|---|---|---|
| `transport()` muerto | 4,8387712036… idéntico | **0,0 / 1,0** |
| decodificador en silencio | 845, verde | **0 / 100** |
| un solo subpaso | 2.400, constante | **560 / 1.000** |
| `INT16_SCALE` = 1000 | 19 tests en verde | **cae** |
| resolvedor secuencial | 0,000e+00 | **1,68e-03 m** |
| descarte de caras traseras | sin efecto | **1,306 m** |

Y doce defectos de código, dos de ellos corruptores vivos: el **delta pegajoso**
—un metro de movimiento se convertía en cinco si la plataforma dejaba de
moverse— y el **deslizamiento** de arriba.

### El diagnóstico que hubo que rehacer

El brazo 1 de `S8` sobrevivía al mutante de caras traseras, y el primer
diagnóstico —heredado del revisor— fue «margen estructural ×5,07». Era otro, y se
midió: sobre 4.000 rayos, la caja cerrada del banco da **2.161 impactos con y sin
mutante, cero diferencias**; el nivel del slice, **2.023 contra 1.477, 652
diferentes**. En la caja cerrada el mutante es **semánticamente equivalente**,
porque todas sus caras se golpean por el lado que conserva. El banco medía sobre
la única geometría del repositorio donde ese defecto no puede manifestarse.

---

## 6. Lo que NO se consiguió, con su número

**`S6` no arbitra en esta máquina.** La corrida registrada da dispersión del suelo
**1,789** contra un límite de 1,30. Los cocientes valen; el veredicto no se emite.
Lo que sí se ve con la conjunción puesta:

```
  S/V  movimiento_16_cuerpos   1,1036 / 1,0119 (cociente)  ·  0,9311 ms / 1,00
  S/V  consulta_1000_cuerpos   2,5065 / 0,3036 (cociente)  ·  2,1147 ms / 0,30 (absoluto)
```

El movimiento falla el cociente por poco y **pasa el absoluto**; la consulta falla
los dos y por mucho. Esto confirma para superficies lo que la Fase 17 concluyó
para la colonia: **a estas escalas la puerta del presupuesto no la decide el
motor**.

**Y el listón de la consulta estaba mal puesto por mí.** Escribí 0,3 ms en el v2
cuando el panel ya había medido **0,73 ms** para esa misma consulta en su ventana
limpia. La única medida disponible contradecía el listón y lo escribí igual.
Rederivarlo o retirarlo con motivo es trabajo de la fase siguiente; **no se ha
tocado para que pase**.

**El número de los 402 m no reproduce.** El panel midió que acumular deltas
desplaza al cuerpo 402,409 m contra 3,834 del camino correcto — un cociente de
105×. Esta implementación mide **4,34 contra 1,08, cociente 4,01×**. La causa está
identificada: la realimentación exponencial necesita que el cuerpo siga sostenido
por la placa que gira mientras se aleja, y aquí la que traslada se lo lleva fuera
a los pocos segundos. **El listón se fijó sobre lo medido aquí, y queda declarado
que se fijó después de medir las dos ramas.**

**El slice no dibuja.** La Fase 20 es superficies: ninguno de sus seis subsistemas
es de render. La cámara entrega `eye`/`target` de verdad; falta quien los use.

**El slice no usa `ScalarCollider`.** `DynamicWorld` no tiene variante escalar, así
que el jugador solo corre por el camino de numpy: **0,61 ms donde podría pagar
0,019**, un factor **32,6×** medido, y un 40 % del presupuesto de gameplay gastado
en lanzar numpy sobre arrays de un elemento.

---

## 7. Deuda declarada

1. **El lote por instancia del 66 está medido y no implementado.** El panel midió
   ×39,81 con 64 plataformas; el código consulta una vez por instancia. La primera
   versión tenía un `by_grid` que agrupaba y luego iteraba el grupo —código muerto
   con un docstring que afirmaba la ganancia—; se retiró, y el docstring ahora lo
   dice como deuda.
2. **`ScalarCollider` sin variante dinámica**, con el ×32,6 de arriba.
3. **`S6` y su listón de consulta**, arriba.
4. **`import_glb` ignora las transformadas de nodo**, así que un nivel autorado se
   importaría apilado en el origen. Por eso toda la geometría de la fase es
   procedimental. Es la puerta de entrada a cualquier contenido hecho fuera del
   código.
5. **El cuerpo es esfera, no cápsula.** Todo lo medido —incluido el umbral de 2 mm
   del contacto doble— es de esfera y no se extrapola.
6. **Solo transformadas rígidas.** Ahora con guarda (`NotRigid`) en vez de supuesto
   mudo, pero la capacidad sigue fuera.
7. **`test_layering` no tiene meta-guardián.** Se cerró `S11` añadiendo dos
   entradas a mano; el agujero que el criterio nombra sigue abierto para la Fase
   21, con diez paquetes sin entrada.

---

## 8. Lo que esta fase enseña sobre el método

**Un banco que no visita el régimen del defecto pasa en verde sin medir nada, y
es el error más fácil de repetir.** Cayó cinco veces en esta fase, cada una con su
disfraz: puntos uniformes lejos de las paredes; paredes más grandes que la celda;
placas de las que el cuerpo se cae; probar la política de promediar con las dos
placas moviéndose **igual**, donde la media de dos deltas idénticos es ese delta;
y medir el descarte de caras traseras sobre la única malla donde es
semánticamente equivalente.

**Un sabotaje se ejecuta antes de escribirlo en el criterio.** Seis de diez
sabotajes del v1 no rompían nada, y dos de los que sí lo hacían separaban por el
motivo equivocado — los de `S7a` publicaban 357,6 y 408,6 cm porque transportaban
dos veces, cuando el defecto declarado da 287,67 y 6,82.

**Un observable que el banco escribe no observa el motor.** Tres de los siete de
`S10` medían lo que el guion había puesto: la traslación de la plataforma, los
empujes al anillo y `k × frames`.

**Y una referencia compartida con el código juzgado no es una referencia.** La de
`S9` usaba la constante del propio módulo, así que el viaje de ida y vuelta la
cancelaba y cualquier escala pasaba.
