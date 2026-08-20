# Fase 18 — diseño v1

**Siete frentes elegidos por el director, más una decisión de dirección que los
condiciona a todos: subir la escala normativa de las puertas.**

Este documento se escribe **antes de la primera línea de código** para que el
panel pueda derribarlo. Y empieza por lo que el panel va a mirar primero, porque
escribirlo después sería esconderlo.

---

## 0. La capacidad, dicha antes que nada

| fase | producción + instrumento |
|---|---|
| 15 | 2.902 líneas netas |
| 16 | 3.430 |
| 17 | 1.474 |

**Siete frentes no caben en una fase.** El subsistema 44 solo arrastra el **31 %
del kernel C** y **143 tests** que codifican la premisa del plano; la Fase 12
gastó **10.224 líneas** y aun así lo recortó. Streaming salió de la Fase 13 con
dos bloqueantes medidos que siguen vivos.

Lo que este diseño hace **no es recortar por su cuenta** —eso es decisión del
director— sino **ordenar por dependencia** y declarar las unidades de recorte, con
el criterio de corte medido en vez de decidido a mitad de implementación. Si el
panel dice que no cabe, el orden ya está escrito y el corte cae solo.

---

## 1. La decisión que condiciona el resto: subir la escala normativa

La Fase 17 midió que **el brazo del cociente de las puertas no arbitra en 48 de 48
corridas** (1,29–2,61 contra un umbral de 3,03): a 2.000 agentes el motor cuesta
**menos que el bloque de referencia** —0,588 contra 0,816 ms—, así que el cociente
no puede significar nada. El director decide **subir la escala normativa hasta que
signifique algo**.

**U0 — la escala a la que las puertas se ejercen.**

`P1` — **existe una escala a la que el cociente separa.** Barrido de escalas
—20.000, 32.000, 50.000, 80.000— con el suelo intercalado, rondas pares con
inversión, y se publica **la escala mínima a la que `sim/suelo` supera el umbral
con su IC90 sin cruzarlo**.
*Predicción de alcance, escrita antes de medir*: **si a 80.000 agentes el cociente
no separa, no se sube la escala: se declara en el §4 que en esta máquina el
presupuesto de frame no es publicable como puerta**, que era la tercera salida que
el director no eligió. Subir la escala hasta que salga el número **sería elegir la
escena por su resultado** —la regla 7—, y por eso el tope se fija ahora.
*Sabotaje*: motor sustituido por `pass` a la escala nueva. El cociente tiene que
colapsar.

`P2` — **la escala nueva no rompe lo que ya estaba medido.** Los presupuestos del
§4 se reejecutan a la escala nueva y se publica **qué criterios cambian de
veredicto**. Un criterio que cambia porque la escala subió no es una regresión: es
información, y hay que escribirla en vez de descubrirla en la fase siguiente.

**Y la consecuencia que hay que decir aquí:** subir la escala **empeora** el
problema del subsistema 44 (U3). Hoy la física llana cuesta **10,3388 ms** a
20.000 agentes contra los 3,0 del §4; a 32.000 o más, más. Los dos frentes están
acoplados y el orden no es negociable.

---

## 2. U1 — El delta: medir `force_baseline`

**Es la medida que puede disolver tres frentes de golpe**, y por eso va la
primera de las de red.

El banco del lazo mide que el delta **no produce ni un delta** en la colonia
—2.851 de 2.901 encodes caen al fallback— y que `force_baseline` **es el camino
más rápido de los tres**. Ese coste **nunca se ha medido de frente**.

`P3` — **el camino sin delta, medido contra los otros dos.** Pareado
intra-proceso, rondas pares con inversión, IC90 bootstrap de la mediana pareada,
en el régimen normativo del juego y en uno con fracción móvil baja donde el delta
debería ganar.
*Umbral declarado antes de medir*: si `foto / mejor_delta ≤ 1,00` **en el régimen
normativo**, el delta pasa a camino opcional y la foto al default.
*Sabotaje*: forzar el fallback siempre en el brazo del delta. Los dos brazos
tienen que dar lo mismo, y si no, el brazo del delta no estaba ejerciendo el
delta.

`P4` — **lo que cuesta mantenerlo.** Si el delta se retira a opcional, se publica
qué criterios quedan sin objeto (C3, C10, N6, P1/bytes) y **cuánto instrumento
deja de tener sentido**. Retirar un subsistema sin contar su instrumento es como
la Fase 15 dejó el lote: medido y sin decidir.

---

## 3. U2 — Reducir el número de llamadas

El expediente del §2 midió el reparto: **69,6 % por llamada [65,6..70,7] contra
30,4 % por par [29,3..34,4]**. Las Fases 14 y 15 probaron **agrupar** llamadas
—y chocaron con los conjuntos casi disjuntos, Jaccard 0,0204—; **reducirlas** no
lo ha probado nadie.

`P5` — **una llamada por tick en vez de una por cliente**, con el mismo resultado
byte a byte por cliente. El camino de hoy se conserva de oráculo.
*Umbral*: `nuevo / actual ≤ 0,60`, con IC90 que no cruce, **y** identidad byte a
byte en 50 clientes × 60 ticks × 5 semillas.
*Por qué 0,60 y no otro*: es el umbral que el §2 exige batir para que el rediseño
algorítmico cuente como descartado, y **esta vez se re-deriva**: el panel de la 17
midió que el 0,60 venía de una ablación que la tabla inversa agotó. Si la
re-derivación da otro número, se escribe **antes** de medir el resultado.

**Dependencia declarada**: si P3 retira el delta, **U2 pierde su objeto** y se
cierra sin implementar. Es la segunda unidad de recorte.

---

## 4. U3 — Física con terreno (subsistema 44)

La deuda más antigua viva: **C12 y C13 sin ejecutar desde la Fase 12**, y la
física sigue trabajando sobre el plano.

**El bloqueante que la Fase 17 midió y que sigue ahí**: la física llana cuesta
**10,3388 ms** p50 a 20.000 agentes contra los 3,0 ms del §4 —`partida_ecs_3ms`
sale False **hoy, sin terreno**— y la Fase 11 la dejó en **1,2704 ms** con kernel
nativo a 4 hilos. **Hay un factor 8 sin explicar**, y abrir el 44 encima de eso es
construir sobre un presupuesto ya gastado.

`P6` — **de dónde salen los 10,34 ms.** Perfilado del camino de física de hoy con
control nulo, atribuyendo por partida: kernel nativo, materialización de pares,
rejilla, y frontera Python. **Se mide antes de escribir una línea del 44.**
*Predicción de alcance*: si el kernel nativo sigue costando ~1,3 ms y el resto son
**7 ms de frontera**, el 44 no se abre hasta que eso baje — porque añadir altura
multiplica exactamente esa parte.

`P7` — **C12: la broad phase conserva el orden de los pares**, y con ella la
física en llano es bit a bit idéntica a la de la Fase 11.
*Sabotaje*: acumular `dy²` en float64. **La Fase 17 midió que en terreno llano ese
sabotaje mueve 0 de 1.000.000 valores** —`dy` es exactamente 0— así que el
criterio hay que ejercerlo **con relieve**, donde mueve 307.818 de 1.000.000. El
sabotaje se declara con su terreno o no separa.

`P8` — **C13: re-medición con y sin biblioteca nativa.** F11-C3, C4, C5 y C11
siguen verdes con la física nueva por los dos caminos. Y **la Fase 17 midió que
hoy no hay palanca para forzar la degradación** —solo renombrar el `.dll`— y que
forzada aparecen **4 fallos reales** en `test_physics.py`. La palanca es parte del
frente.

`P9` — **los 143 tests que codifican la premisa del plano.** Se publica el
recuento por fichero: cuántos se reescriben sobre relieve, cuántos se quedan sobre
el plano **a propósito** y por qué. Sin ese recuento, «U3 entregado» no es
verificable.

**Primera unidad de recorte**, y el corte se decide **tras P6**, no a mitad de
implementación.

---

## 5. U4 — `_inverse_table` y las altas por tick

`_inverse_table` se dimensiona al mayor NetId, que sale de un contador monótono
que jamás reemite: **8,00 MB por codificador a NetId 1.000.000 y 800 MB a
100.000.000**; ×50 clientes, 40 GB. Latente en la colonia, inmediato con altas, y
el codificador es **de motor**.

`P10` — **la memoria deja de crecer con la edad de la sesión.** Crecer
geométricamente o dimensionar por rango de la base.
*Umbral*: con altas continuas durante 10.000 ticks, la memoria por codificador
**no crece más que O(entidades vistas)**, medido, y el cociente contra el camino
de hoy se publica.
*Sabotaje*: volver al dimensionado por mayor NetId. Tiene que dispararse.

`P11` — **las altas por tick, como parámetro normativo del §3.** Los cuatro bancos
que deberían haber visto este defecto **congelan el conjunto de entidades**: 0 de
4 mueven el contador. Sin el parámetro declarado, el defecto vuelve.

---

## 6. U5 — Cerrar el instrumento a medias

Lo que la Fase 17 dejó abierto, y es el frente más barato de los siete:

`P12` — **`p99_publicable` rederiva su listón** para el suelo nuevo. Hoy da False
estable a 2.000 agentes y SIN VEREDICTO a 20.000, con el cociente 2,396 entre la
cola p10 del suelo (2,3156) y la p90 (3,0095). No se rompió: **cambió de
pregunta**.

`P13` — **los criterios que viven fuera del CI entran o se declaran.** P4, P5 y P6
de la 17 viven en `benchmarks/s17_suelo.py`, que el CI no corre.

`P14` — **P8, P9 y P10 de la 17 reciben mutante**, o el arnés declara por qué no
pueden tenerlo.

`P15` — **los dos criterios que cambian de veredicto bajo carga lo declaran**: el
P6 de `test_net_client` y el C7 de la Fase 13. Con el número que lo explica —
**×3,09** de sensibilidad a contención ajena — y con la salida escrita: SIN
VEREDICTO cuando la máquina no está en condiciones de medir.

---

## 7. Los dos frentes que el director añadió y este diseño no sabe dimensionar

**Se dicen aparte porque no tengo número para ellos**, y meterlos con los demás
como si lo tuviera sería exactamente lo que este proyecto castiga.

**U6 — Prefabs, morph targets y CUBICSPLINE.** Deuda 6, viva desde la Fase 11: no
hay jerarquía de prefabs, no hay morph targets, y `CUBICSPLINE` **se rechaza en
vez de aproximarse**. Es capacidad nueva, no deuda de medición, y **no tiene
criterio de salida escrito en ninguna fase anterior**. Necesita su propio diseño
antes de tener criterios; aquí solo puede entrar la **pregunta de alcance**:
¿cuánto del glTF que el motor ya carga queda sin soportar hoy, contado sobre
ficheros reales?

**U7 — El ejecutor paralelo con `phases`.** Deuda 7, viva desde la Fase 11: el
ejecutor existe pero **todo F1 se comprobó con el secuencial**. Lo que falta es
una medición, no una implementación, y por eso puede entrar barato:

`P16` — **el ejecutor con `phases` da el mismo resultado que el secuencial**, bit
a bit, y se publica su cociente de coste con control nulo. Si no lo da, es un
corruptor que lleva siete fases escondido.

---

## 8. El orden, y dónde cae el corte

Por dependencia medida, no por preferencia:

1. **U0** (la escala) — condiciona a U3 y cambia los presupuestos de todos.
2. **U1** (`force_baseline`) — puede disolver U2 entero.
3. **U5** (cerrar el instrumento) — barato, y lo necesitan los demás para medirse.
4. **U7** (`phases`) — barato, es medición pura.
5. **U4** (`_inverse_table`) — acotado, sin dependencias.
6. **U2** (reducir llamadas) — **se cierra solo si U1 retira el delta**.
7. **U3** (subsistema 44) — **primera unidad de recorte**, y el corte se decide
   tras P6.
8. **U6** (prefabs) — **fuera de esta fase**: sin criterios escritos, entra con un
   diseño propio.

**Predicción de alcance de la fase entera, escrita antes de empezar**: con la
capacidad medida de las tres últimas —1.474 a 3.430 líneas—, **entran U0, U1, U5 y
U7**. U4 entra si U1 cierra rápido. **U2 y U3 son las dos unidades de recorte**, y
si el panel las deja dentro tendrá que decir de dónde sale el presupuesto.

---

## 9. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **Subir la escala hasta que el número salga** | El tope está fijado antes de medir: si a 80.000 no separa, se declara no publicable en el §4 |
| **U3 se abre sobre un presupuesto ya gastado** | P6 se mide antes de escribir una línea del 44, y su predicción puede cerrar el frente |
| **El sabotaje de C12 no separa en llano** | Medido por la Fase 17: 0 de 1.000.000 en llano contra 307.818 con relieve. El criterio declara su terreno |
| **U6 entra sin criterios** | Queda fuera con su pregunta de alcance escrita |
| **La máquina** | Dispersión intrínseca 1,041 y sensibilidad a contención **×3,09**: los bancos que midan tiempo **se serializan**, y el CI no se corre con agentes trabajando (regla 25) |

---

## 10. Metodología, normativa para esta fase

Las ocho de la Fase 17, más las cuatro que su revisión añadió:

1. Cociente pareado intra-proceso con control nulo en posición sorteada.
2. Número par de rondas con inversión de orden.
3. IC90 bootstrap de la mediana pareada, 20.000 remuestreos, semilla fija.
4. Estado térmico **y carga de la máquina** declarados en toda corrida publicada.
5. Todo banco sale con `rc != 0` si no es SUPERADO, incluido SIN VEREDICTO.
6. Todo criterio entra con su mutante en `benchmarks/m64_mutantes.py`, sobre
   `git worktree` aislado, y **cada mutante nombra el test que lo mata o declara
   que no lo tiene**.
7. Un sabotaje se valida contando los valores que movió, **y declarando el régimen
   en el que los mueve**.
8. **Antes de estrechar un intervalo, se comprueba con qué periodicidad del
   sistema medido está resonando el muestreo** (regla 22).
9. **Se atan los factores, no el producto** (regla 23).
10. **Ninguna tolerancia va dentro de una conjunción**: la salida de «no se puede
    medir» es SIN VEREDICTO, no un techo más alto (regla 24). Y los umbrales
    derivados se redondean **hacia abajo**.
11. **Los bancos que miden tiempo se serializan** (regla 25).
