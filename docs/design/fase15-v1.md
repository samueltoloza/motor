# Fase 15 — El trabajo por par, la seguridad y el instrumento (diseño v1)

El director abre la fase sobre **cinco frentes a la vez**: el trabajo por par
cliente-entidad, la seguridad de la red, un `sim` publicable, la deuda de la Fase
12 y el catálogo (UI y post-proceso).

**Y el primer resultado de este diseño es que uno de los cinco no es lo que
parecía.** Va antes que nada porque reordena la fase entera.

---

## 1. El hallazgo que reordena la fase antes de empezar

El §5 del informe de la Fase 14 publicó que N3a se emitía **sin veredicto**
porque `sim/suelo = 0,9203` contra el 1,5 que la regla exige, y lo leí como «el
suelo de plataforma no se distingue de la simulación en esta máquina».

**Es falso, y la causa está en el código, no en la máquina.** El estimador del
suelo se llama así (`games/colonia/__main__.py:505`):

```python
_suelo_de_plataforma(len(sim), statistics.median(total))
```

El segundo argumento es `objetivo_ms`, y el calibrador **ajusta las iteraciones
de su bloque hasta que el coste cae en la banda `0,9 ≤ coste/objetivo ≤ 1,1`**.
O sea: el suelo está construido para costar lo mismo que el frame.

**`sim/suelo = 0,9203` está dentro de esa banda.** No es una medición de nada: es
el calibrador diciendo que convergió. Una regla que compare `sim_p50` contra
`suelo_p50` no puede dar otra cosa que ~1,0, **jamás**, ni con un motor
instantáneo ni con uno mil veces más lento.

Y el suelo no se construyó para eso. Su función es publicar la **cola** —`p99 −
p50`— y `publicabilidad()` la usa bien: compara el **margen** del motor contra la
cola de la plataforma, con las colas p10 y p90 del propio suelo, y no emite
veredicto si cambia entre las dos. Eso sí es un listón independiente.

**La regla que escribí en el §5/N3a de la Fase 14 queda retirada por
inejecutable**, y el frente 3 deja de ser «hacer publicable el `sim`» para
convertirse en **«retirar los absolutos de `sim` de las puertas»**, que es lo que
la Constitución §4.2 ya prescribe y lo que esta fase tiene que terminar de
aplicar.

---

## 2. Los cinco frentes, y el aviso de alcance

Los cinco entran, porque los pide el director. Pero el número hay que ponerlo
delante: **siete subsistemas sobre cinco frentes sin relación entre sí**, cuando
la fase más grande del proyecto —la 13— tuvo ocho sobre uno solo, y la 14 tuvo
cinco. El §5 declara el **orden de recorte**, y la predicción falsable dice a
partir de dónde la fase deja de caber.

| Frente del director | Subsistemas | Unidad |
|---|---|---|
| 3 · el instrumento | 55 | **U1** |
| 1 · el trabajo por par | 56, 57 | **U2** |
| 2 · la seguridad | 58 | **U3** |
| 4 · la deuda de la Fase 12 | 59 | **U4** |
| 5 · el catálogo | 60, 61 | **U5** |

**El 3 va primero aunque el director lo listara tercero**, y no por gusto: las
puertas del frente 1 se miden contra un presupuesto, y mientras ese presupuesto
se exprese como fracción de un `sim` absoluto **cualquier criterio del 56 nace
sin veredicto**. Es exactamente lo que le pasó a N3a.

---

## 3. Los parámetros normativos

Se heredan los nueve de la Fase 14 §3 —20.000 entidades · 0,347 ent/m² · radio
24 m · tick 20 Hz · 50 clientes · latencia de acuse 2 · **F = 10** · **B = 18** ·
**71,7 % moviéndose**— y se añaden dos, los dos porque su ausencia dejaría un
criterio sin poder ejecutarse.

| Parámetro | Valor | De dónde sale |
|---|---|---|
| **Pares cliente-entidad por tick** | **30.900** | Fase 14. Es la magnitud que decide el coste, no los clientes ni las entidades por separado |
| **Resolución de la cuantización** | **1 cm** (`int16`, escala 100) | Fase 13/C10, ya medido: 0,9995 cm de error máximo sobre ±300 m contra los 12,4847 del `float16` |

Y **una retirada**: el `sim` deja de ser denominador de ninguna puerta. Se sigue
publicando como contexto, con su comando y su suelo al lado, pero **ningún
criterio de esta fase se aprueba o suspende por su valor absoluto**.

---

## 4. Los subsistemas

### 55 — El instrumento: retirar los absolutos de `sim` (frente 3)

Tres cosas, y las tres son de instrumento, no de motor:

1. **Retirar la regla `sim/suelo ≥ 1,5`** del §5/N3a de la Fase 14 y de donde
   haya cuajado, con el motivo escrito: el suelo se calibra contra el frame, así
   que el cociente es ~1,0 por construcción.
2. **Reformular N3a como cociente pareado red-ON / red-OFF** en el mismo proceso,
   alternando muestra a muestra con inversión de orden. Es la forma que la
   Constitución §4.2 prescribe y no necesita que `sim` sea publicable en
   absoluto: el `sim` aparece en los dos brazos y se cancela.
3. **Un test de la propia regla de publicabilidad.** `publicabilidad()` es una
   función pura y ya tiene tests; lo que no tiene es un test que compruebe que
   **una regla mal formulada no puede pasar la revisión**: el mutante es
   precisamente la regla vieja, y tiene que morir.

### 56 — El diff por par (frente 1)

El muro medido de la Fase 14: **73 %** del coste de serializar, repartido en
`searchsorted` 1,86 ms, dos `argsort` 0,69 y las bajas 1,38, sobre 30.900 pares.
Tres ataques, y **se miden por separado antes de combinarlos**:

**(a) Quitar el `argsort` del camino caliente.** El lote ordena las claves de la
base *en cada diff*. Pero la base es una foto que ya se guardó: **se ordena una
vez al guardarla**, no una vez por cada cliente que la use de base. A B=18 esa
diferencia es de 18 ordenaciones a 1.

**(b) Sustituir `searchsorted` por tabla directa.** El emparejamiento va por
`NetId`, y los `NetId` vivos están acotados por las entidades vivas —no por la
historia—, así que una tabla indexada por índice de entidad da O(1) donde hoy
hay O(log n). El coste es un array de 20.000 `int32` = **80 KB**, que se reusa.

**(c) Comparar cuantizado.** Hoy se comparan `float32` de 12 B por posición; el
cable manda `int16` cuantizado a 1 cm (C10 ya lo exige para caber en el caudal).
Comparar **lo que se va a mandar** en vez de lo que se tiene ahorra 3× de ancho
de banda de memoria en la comparación **y arregla un defecto de fondo**: hoy una
entidad que se mueve 0,1 mm cuenta como cambiada y viaja, aunque su
representación en el cable sea idéntica.

**(c) cambia los bytes**, y eso hay que declararlo: el oráculo de igualdad deja
de ser el codificador actual y pasa a ser **el codificador actual con la
cuantización puesta**. Sin esa declaración, el criterio compararía dos productos
distintos — el error que la Fase 14 evitó con N1 y que aquí hay que volver a
evitar a mano.

### 57 — El lote, reabierto (frente 1)

Solo si el 56 cumple. El lote de la Fase 14 está **verificado byte a byte** y
espera en `benchmarks/m52b_lote.py`; lo que lo dejó fuera fue que el 73 % del
coste era el diff, y agrupar llamadas no lo tocaba. Con el diff más barato el
residuo por cliente pasa a pesar más, y el lote **vuelve a ser candidato con la
misma puerta que suspendió**: `lote / bucle ≤ 0,25`.

**No se implementa nada nuevo**: se vuelve a medir lo que ya existe, contra el
bucle nuevo. Si sigue sin cumplir, se dice y se cierra el asunto.

### 58 — `connection_id` y el testigo (frente 2)

Dos piezas, y resuelven dos ataques distintos que hoy están los dos abiertos:

| Pieza | Qué cierra | El número de hoy |
|---|---|---|
| **`connection_id` de 8 B** | La sesión se indexa por una dirección que nadie autentica: un tercero entra en la sesión de una víctima y la deja muda | **0 de 198** órdenes legítimas aceptadas; recuperación **27,31 min** en el peor caso de un solo datagrama |
| **Testigo no predecible** | El cliente escribe `ack` y `ack_bits`, así que puede hacer que el servidor confirme ticks que no recibió | Sin atacante ninguno, un `write` que falla una vez da **21/300 divergentes**, peor error **1,165005 m** |

El `connection_id` lo emite el servidor en el primer contacto y viaja en la
cabecera; `source` queda solo para saber a dónde contestar. El testigo es un MAC
truncado sobre la cabecera con una clave por sesión: **no es criptografía
seria y no se va a vender como tal** — es lo que impide que un cliente reclame
recepciones que no tuvo, que es lo único que el 51 necesita para que su
autoridad sea real.

**El coste va declarado y medido, no estimado**: +8 B de `connection_id` y +4 del
testigo sobre **500 datagramas por tick** son 6 KB/tick = **120 KB/s** a 20 Hz,
contra el presupuesto de 10 MB/s de C10 — el 1,2 %. Y el coste en CPU del MAC por
datagrama es lo que hay que medir antes de creérselo.

### 59 — La deuda de la Fase 12 (frente 4)

Dos mitades muy distintas, y conviene no confundirlas:

**(a) El expediente de los 17 hallazgos.** No existe: la Fase 12 publicó el
recuento por gravedad —2 graves, 10 medios, 5 leves— y la afirmación de que
ninguno falseaba criterios, pero **no qué eran**. Retomarlos exige volver a
levantarlos, y eso es una revisión adversarial sobre código de hace dos fases.
Es acotado y barato en comparación con (b).

**(b) El subsistema 44 — física con altura.** Nunca se hizo, y con él C12 y C13
sin ejecutar. Arrastra el **31 % del kernel C** y **138 tests que codifican la
premisa del plano**. Esto no es una deuda: es un subsistema entero.

**Se propone entregar (a) y declarar (b) fuera**, con su número. Si el director
quiere (b), es la fase entera y los otros cuatro frentes salen.

### 60 y 61 — El catálogo (frente 5)

Los dos existen ya, en su forma mínima y medida, desde la Fase 10:

| Pieza | Lo que hay | Lo que falta |
|---|---|---|
| **60 · UI** | `engine.ui`, 230 líneas: widgets inmediatos y hit-test en CPU con `z` declarado — 23,30 µs p50 sobre 200 widgets con solapes, **73×** el readback | *Layout*, foco, teclado, scroll, tematizado |
| **61 · Post** | `engine.render.post`, 325 líneas: HDR en `RGBA16_FLOAT` y curva de tono **analítica**, verificada contra su fórmula en float64 al 0,5 % | Bloom, antialiasing, gradación de color |

**El editor y el visual scripting NO entran**, y no por presupuesto: el propio
Roadmap deja el editor detrás de que el runtime demuestre su presupuesto, y el
registro de riesgos nombra el *scope infinito sin usuarios* como el asesino nº 1.
Las dos son herramientas para usuarios que este motor todavía no tiene.

---

## 5. Dependencias, unidades y orden de recorte

```
55 (instrumento) ──> 56, 57  (sin el, sus puertas nacen sin veredicto)
56 (diff por par) ──> 57 (el lote solo vuelve si el diff baja)
58 (seguridad)   ── independiente
59a (expediente) ── independiente
60, 61 (catalogo)── independientes
```

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1 — el instrumento** | 55 | La última. Sin esto ninguna puerta de U2 arbitra |
| **U2 — el muro** | 56, 57 | Cuarta |
| **U3 — la seguridad** | 58 | Tercera |
| **U4 — el expediente de la 12** | 59a | Segunda |
| **U5 — el catálogo** | 60, 61 | **Primera** |

**Predicción falsable de alcance**, y va con número para que se pueda comprobar:
la Fase 13 entregó 8 subsistemas y **2.734 líneas** de producción; la 14 entregó
4 de 5 y **294**. Esta fase declara siete. **Si al cerrar U3 el recuento de
subsistemas entregados es menor que cinco, U5 no se abre** y se dice — en vez de
abrir siete frentes y dejar cinco a medias, que es lo que la Constitución llama
costura.

**Y una segunda predicción, sobre el muro:** si el 56 no baja el diff a **≤ 0,35×**
del actual, el trabajo por par no es atacable por estos tres caminos y la
conclusión de la fase será que **hay que bajar a C** —que es lo que la
Constitución §4 manda cuando lo vectorizado ya no da más—, con el número que lo
justifique.

---

## 6. Criterios de salida

**P1 — Ninguna puerta se aprueba por un absoluto de `sim`.** Verificado
recorriendo los bancos: ningún criterio de esta fase compara `sim_p50` contra un
umbral ni contra el suelo.
*Sabotaje*: la regla retirada (`sim/suelo ≥ 1,5`) aplicada a un caso sano — tiene
que emitir SIN VEREDICTO igual, demostrando que no dependía del motor.
*El número que la retira*: el calibrador del suelo apunta a la mediana del frame
y corta en la banda **0,9–1,1**; el 0,9203 publicado está dentro. La regla no
podía dar otra cosa.

**P2 — El diff por par baja.** Cociente pareado intra-proceso `diff_nuevo /
diff_actual` ≤ **0,35** a los parámetros normativos y **B = 18**, alternando
muestra a muestra con inversión de orden y control nulo publicado.
*Y las tres partidas por separado*: sin `argsort`, con tabla directa, y con
comparación cuantizada — porque si una sola de las tres lleva el peso, eso es lo
que hay que saber para la fase siguiente.
*Regla de publicabilidad*: si la banda del cociente cruza el umbral, **sin
veredicto**.

**P3 — La cuantización no cambia lo que el cliente ve, más allá de su
resolución declarada.** Divergencia del mundo del cliente contra el del servidor
≤ **1 cm**, que es la resolución que C10 ya paga.
*Sabotaje*: comparar cuantizado y **mandar sin cuantizar** — el descuadre que
haría que una entidad no viajara nunca.
*Y el oráculo se declara*: la igualdad byte a byte es contra el codificador
actual **con la cuantización puesta**, no contra el de hoy.

**P4 — Un tercero no entra en la sesión ajena.** Conociendo la dirección de la
víctima y mandando datagramas bien formados: **0** aceptados en su sesión, y la
víctima sigue recibiendo su estado sin interrupción.
*Sabotaje*: el camino de hoy, que indexa por dirección — **0 de 198** órdenes
legítimas aceptadas tras un solo datagrama hostil.

**P5 — El servidor no confirma un tick que el cliente no recibió.** Un cliente
que fabrica `ack`/`ack_bits` no consigue que su `acked_tick` avance más allá de
lo que de verdad le llegó.
*Sabotaje*: el 51 tal como está hoy.
*Y el precio va publicado*: bytes por datagrama y coste de CPU del testigo,
contra el presupuesto de C10.

**P6 — Los 17 hallazgos de la Fase 12 tienen expediente.** Cada uno con su
gravedad, su reproductor y su número, o la declaración de que ya no aplica y por
qué. *No es una puerta de rendimiento: es que dejen de ser un recuento sin
contenido.*

**P7 — La UI compone.** *(U5, primera en recortarse.)* Un panel con *layout*
declarado, foco y navegación por teclado: el hit-test sigue costando ≤ 30 µs p50
sobre 200 widgets con solapes —el número de la Fase 10— y el foco recorre el
orden declarado, no el de emisión.
*Sabotaje*: foco por orden de emisión, que da un recorrido distinto en cuanto el
layout reordena.

**P8 — El post no rompe la curva.** *(U5.)* Con bloom y antialiasing puestos, la
salida sigue dentro del **0,5 %** de la curva analítica que C8 declara sobre las
zonas no afectadas, y el bloom no altera el suelo del negro.
*Sabotaje*: aplicar la curva dos veces, que es el defecto de doble gamma que la
Fase 8 ya pagó una vez.

---

## 7. Riesgos declarados

| Riesgo | Estado | Mitigación |
|---|---|---|
| **Cinco frentes sin relación es más de lo que ninguna fase ha llevado** | Declarado, con número: la 13 llevó 8 subsistemas sobre **un** frente | Orden de recorte del §5 y predicción falsable de alcance |
| **El 56 puede no bajar el diff** | Sin medir | Es la segunda predicción falsable: si no baja, la conclusión es «hay que bajar a C» con su número |
| **La cuantización cambia los bytes** | Cierto por construcción | P3 declara el oráculo nuevo antes de medir, no después |
| **El testigo no es criptografía seria** | Declarado en el §4/58 | Se dice qué ataque cierra y cuál no. Un MAC truncado con clave por sesión no protege de un atacante que vea el tráfico |
| **La deuda de la Fase 12 (b) no cabe** | Declarado: 31 % del kernel C y 138 tests con la premisa del plano | Sale de la fase con su número, como salieron el 44 en la 12 y la predicción en la 13 |
| **U5 amplía piezas de la Fase 10 que nadie ha vuelto a tocar** | `engine.ui` 230 líneas, `post.py` 325 | Van las últimas, y sus criterios se apoyan en los números que aquella fase ya publicó |
| **La máquina sigue sin control térmico** | Sin cambios | Ninguna puerta de esta fase es un absoluto: las ocho son cocientes pareados, igualdades o cuentas |

---

## 8. Lo que queda fuera, dicho

- **El subsistema 44 de la Fase 12** (física con altura), con C12 y C13. Arrastra
  el 31 % del kernel C y 138 tests. Es una fase entera.
- **El editor y el visual scripting.** El Roadmap deja el editor detrás de que el
  runtime demuestre su presupuesto; el visual scripting es herramienta para
  usuarios que no existen. El riesgo nº 1 del registro es *scope infinito sin
  usuarios*.
- **Predicción y streaming de zona**, por la razón medida de la Fase 13.
- **`_apply` atómico**, los 19 medios sin refutar de la 14 y los 10
  corruptores/graves que no vieron refutador.
- **Criptografía de verdad y anti-trampas.** El servidor autoritativo y el testigo
  son la mitad estructural; la otra mitad es producto.

---

## 9. La nota de proceso

La Fase 14 cerró con tres reglas nuevas, y esta fase nace probando la primera:
**un parámetro normativo no se ajusta para que el banco separe**. Aquí el aviso
es simétrico y va escrito antes de empezar — el §1 de este documento es un
criterio que **no podía disparar nunca**, y no se descubrió midiendo mejor sino
**leyendo cómo se construía el listón**.

Es la tercera vez en el proyecto que un número publicado resulta ser un artefacto
de su propio instrumento: el `114,2×` de la Fase 11 que ningún banco producía, el
suelo subestimado 4,96× de la Fase 6b, y ahora un cociente que valía ~1,0 por
construcción. La forma se repite: **el instrumento se comprueba leyendo lo que
mide, no solo ejecutándolo**.
