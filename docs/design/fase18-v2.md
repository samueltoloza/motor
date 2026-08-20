# Fase 18 — diseño v2

Sustituye a [fase18-v1.md](fase18-v1.md), enmendado por su panel — **dos jueces,
5 bloqueantes, 9 graves**, y dos citas mías que no existen.

**El cambio de fondo: U0 ya no es «subir la escala normativa».** El panel midió
que esa vía no aguanta el peso que le puse, y encontró debajo una causa que no
estaba en ningún frente: **la física nativa corre a 4 hilos, y esos 4 hilos son a
la vez lo que hace el frame más lento y lo que contamina el suelo con el que se
mide.** El director decidió atacar eso.

---

## 0. Qué cambia respecto del v1, y por qué

Ocho cosas, y las ocho las decidió una medición del panel:

| Qué decía el v1 | Qué midió el panel |
|---|---|
| «Subir la escala hasta que el cociente signifique algo», con tope en 80.000 | El tope **aborta en el frame 1** (`CAPACITY = 32_768`), y la escala mínima donde el IC90 no cruza el umbral es **32.000** — a **768 agentes** del techo duro: la ventana en la que la puerta arbitra es del **2,3 %** |
| P1: «existe una escala a la que el cociente separa» | **No es falsable.** `PRESUPUESTO_MS` es un absoluto sin escala y `sim_p50(n)` es monótona: la escala que P1 busca es, por definición, **la primera a la que el motor incumple** |
| «un factor 8 sin explicar» en la física | Compara **10,3388 ms a 20.000 agentes** con **1,2704 ms a 5.000**: unas 4× del factor son escala. Y otra parte son los hilos (abajo) |
| «31 % del kernel C» | **Sustituido por 15,8 % (64 de 405 SLOC)** en el panel de la Fase 16. El v1 tomó de esa fuente la mitad corregida —los 143 tests— y la mitad derribada |
| «4 fallos reales en `test_physics.py`» | **No existe en ningún documento de la Fase 17.** La fuente real (`fase12-revision.md:111`) los declara **artefacto de la `.dll` no versionada**, EXIT = 0 sobre base limpia |
| Capacidad: 2.902 / 3.430 / 1.474 | **No reproduce con ninguna lectura.** Real: **2.762 / 2.810 / 1.333** |
| «Si U1 retira el delta, U2 pierde su objeto» | Contradice su fuente: con `force_baseline` siguen el `pack`, la copia de la foto pendiente y el `_prune` por llamada. **U2 no pierde su objeto: pierde su número** |
| U6 (prefabs) «fuera, con su pregunta de alcance» | **Recorte disfrazado**: el §0 promete no recortar, U6 es un frente del director, y esa pregunta no tiene predicado, orden ni dueño |

**Y el defecto de método que hay que nombrar**: el v1 citaba la deuda #35 del
Estado del motor —que dice literalmente «**no se arregla con otra vuelta de
instrumento**»— y proponía exactamente otra vuelta de instrumento.

---

## 1. La capacidad, con el número correcto

| fase | producción + instrumento, neto | de eso, `src/` |
|---|---|---|
| 15 | **2.762** | 549 |
| 16 | **2.810** | 196 |
| 17 | **1.333** | **0** |

«Siete frentes no caben» **se sostiene**, pero no por el argumento del v1: la
envolvente con la que lo justificaba **está hecha de instrumento**, y los frentes
que hay que dimensionar son de producción. `src/` lleva **una fase entera a cero**.

---

## 2. U0 — Los hilos de la física

**Lo que el panel midió**, pareado, 4 rondas invertidas y serializado, n = 20.000:

| comparación | cociente |
|---|---|
| Frame: **4 hilos contra 1 hilo** | **×1,267 [1,066..1,370]**, 4 de 4 pares — cuatro hilos son **más lentos** |
| Suelo: 4 hilos contra física apagada | **1,705 [1,363..1,931]** |
| Suelo: 4 hilos contra 1 hilo | **1,488 [1,230..1,620]** |

**Y la discriminación que descarta las explicaciones alternativas:** pasar de
física apagada a 1 hilo multiplica el frame **×5,71** y mueve el suelo un **15 %**;
pasar de 1 hilo a 4 multiplica el frame **×1,27** y el suelo un **49 %**. **El
suelo sigue a los hilos, no al trabajo** — lo que descarta desalojo de caché y
coste de frame. La explicación térmica quedó refutada con datos existentes: el
suelo *baja* con la posición en las dos rondas invertidas.

Con física encendida, las puertas del §4 dan **SIN VEREDICTO 10 de 10**.

`P1` — **el número de hilos que minimiza el frame, medido.** Barrido de
`hilos ∈ {1, 2, 4, 8}` en `engine.native.colision`, pareado intra-proceso con
control nulo y rondas pares invertidas, a 20.000 agentes con física ON.
*Falsable*: **si 4 hilos resulta el mínimo, el frente se cierra** y el ×1,267 del
panel queda como artefacto de su arnés.
*Sabotaje*: el mismo número de hilos en los dos brazos. Tiene que dar 1,00 ± el
ruido publicado.

`P2` — **la identidad no cambia con el número de hilos.** La Fase 11 midió
determinismo **0,0 exacto** entre 1, 2, 4 y 8 hilos; con el valor nuevo tiene que
seguir siendo 0,0 exacto, o el cambio no es de rendimiento sino de semántica.
*Sabotaje*: el kernel con reducción no determinista. Tiene que romperlo.

`P3` — **con el valor nuevo, la puerta vuelve a poder medir el producto.**
*Umbral declarado antes de medir*: con física ON a la escala normativa,
`partida_ecs_3ms` emite veredicto —ni None— en **≥ 8 de 10 corridas**, contra las
**0 de 10** de hoy.
*Si no llega a 8 de 10*: el frente **no se declara resuelto**, y lo que se publica
es el número —cuántas de diez— y la conclusión de que el suelo intercalado no es
un denominador utilizable con física, que es información y no un fracaso.

**Lo que este frente NO promete**: arreglar el cociente. La ventana del 2,3 % y el
techo de `CAPACITY` siguen ahí, y el brazo del cociente puede seguir sin arbitrar.
Eso se mide en P3 y se dice.

---

## 3. Lo que la escala compra sin ser un frente

El panel midió dos consecuencias de subir la escala que **no necesitan frente
propio**, y se recogen aquí para que no se pierdan:

- A 32.000 agentes, `p99_publicable` pasa a **True estable en 11 de 13** — cierra
  el P12 que la Fase 17 dejó abierto **sin escribir código**.
- Subir la escala **cambia el régimen del juego**: la tasa de fallback del delta
  pasa de **0,1346 a 0,8053**, determinista e idéntica en dos lotes de carga
  distinta. Cualquier número de red medido a 32.000 **no es comparable** con los
  medidos a 20.000, y eso hay que escribirlo donde se publique.

---

## 4. U1 — El delta: medir `force_baseline`

Sin cambios de fondo respecto del v1, con una corrección: **`force_baseline` no
elimina el trabajo por llamada.** Siguen el `pack`, la copia de la foto pendiente
y el `_prune`, por llamada y por cliente.

`P4` — **el camino sin delta, medido contra los otros dos**, pareado
intra-proceso, rondas pares con inversión, IC90 bootstrap de la mediana pareada,
en el régimen normativo y en uno de fracción móvil baja donde el delta debería
ganar.
*Umbral declarado*: si `foto / mejor_delta ≤ 1,00` en el régimen normativo, el
delta pasa a camino opcional y la foto al default.
*Sabotaje*: forzar el fallback siempre en el brazo del delta; los dos brazos
tienen que coincidir.

`P5` — **qué instrumento queda sin objeto si el delta se retira.** Recuento
ejecutable: qué criterios (C3, C10, N6, P1/bytes) y cuántos tests dejan de medir
algo. **Falsable**: el recuento se compara con la lista de criterios que citan el
delta, y si no coinciden, el expediente está incompleto.

---

## 5. U2 — Reducir el número de llamadas

**Corregido**: el v1 decía que U2 «pierde su objeto» si el delta se retira. Su
propia fuente lo desmiente — el 69,6 % por llamada **no escala con los pares**, así
que sigue ahí con o sin delta. **Lo que U2 pierde si el delta se va es su
denominador**, no su motivo.

`P6` — **una llamada por tick en vez de una por cliente**, con identidad byte a
byte por cliente y el camino de hoy de oráculo.
*Umbral*: se **re-deriva antes de medir** — el panel de la Fase 17 midió que el
0,60 heredado venía de una ablación que la tabla inversa agotó. La receta y el
número se escriben en el v3 de este documento **antes** de la primera medición, o
el criterio no entra.
*Sabotaje*: `float16`→`float32` en el camino nuevo; discrepancia en el primer tick.

---

## 6. U3 — Física con terreno (subsistema 44)

**El déficit real, sin el factor inflado del v1**: la física llana cuesta
**10,3388 ms a 20.000 agentes** contra los 3,0 del §4; la cifra de la Fase 11
—1,2704 ms— es **a 5.000 agentes**, así que **comparar las dos es comparar
escalas**. Y el panel midió que **parte del exceso son los 4 hilos** (×1,267).

`P7` — **de dónde salen los 10,34 ms, a la misma escala.** Perfilado con control
nulo, atribuyendo por partida —kernel nativo, materialización de pares, rejilla,
frontera Python— **a 20.000 agentes y con el número de hilos que U0/P1 elija**.
*Predicción de alcance, escrita antes de medir*: **si tras U0 el kernel nativo
sigue por debajo del 30 % del coste de física, el subsistema 44 no se abre**, y lo
que se entrega es el perfil. Añadir altura multiplica la parte que no es kernel.

`P8` — **C12: la broad phase conserva el orden de los pares**, y la física en
llano es bit a bit idéntica a la de la Fase 11.
*Sabotaje, con su régimen declarado*: acumular `dy²` en float64 **sobre relieve**,
donde la Fase 17 midió que mueve **307.818 de 1.000.000** valores. **En llano mueve
0 de 1.000.000** —`dy` es exactamente 0—, así que el sabotaje en llano no separa y
declararlo sin el terreno sería un criterio vacío.

`P9` — **C13: re-medición con y sin biblioteca nativa.** F11-C3, C4, C5 y C11
siguen verdes por los dos caminos.
*Corrección del v1*: los «4 fallos en `test_physics.py`» que el v1 citaba **son un
artefacto de la `.dll` no versionada**, no un defecto: sobre base limpia dan
EXIT = 0. Lo que sí falta y es parte del frente es **la palanca** para forzar la
degradación sin renombrar ficheros.

`P10` — **los 143 tests de la premisa del plano**, con recuento por fichero:
cuántos se reescriben sobre relieve y cuántos se quedan en llano a propósito.
*Nota de alcance corregida*: el kernel afectado es el **15,8 % (64 de 405 SLOC)**,
no el 31 % que el v1 citaba — pero **las 4 funciones exportadas cambian de ABI**,
que es el dato que el v1 omitió y que pesa más que el porcentaje.

**Primera unidad de recorte**, con el corte decidido tras P7.

---

## 7. U4, U5 y U7 — los frentes acotados

`P11` — **`_inverse_table` deja de crecer con la edad de la sesión**: con altas
continuas durante 10.000 ticks, la memoria por codificador no crece más que
O(entidades vistas). *Sabotaje*: volver al dimensionado por mayor NetId.

`P12` — **las altas por tick, parámetro normativo del §3.** Los cuatro bancos que
deberían ver el defecto congelan el conjunto: 0 de 4 mueven el contador.
*Falsable*: con el parámetro declarado, **al menos un banco existente lo ejerce** y
su número cambia respecto de hoy.

`P13` — **los criterios que viven fuera del CI entran, o el CI declara por qué
no.** P4, P5 y P6 de la Fase 17 viven en `benchmarks/s17_suelo.py`.
*Falsable*: un mutante del suelo **muere en la batería**, no solo en el banco.

`P14` — **los dos criterios que cambian de veredicto bajo carga lo declaran**, con
la salida escrita: SIN VEREDICTO cuando la máquina no está en condiciones.
*Falsable*: con carga sintética inducida, los dos emiten SIN VEREDICTO en lugar de
un booleano — hoy emiten booleano.

`P15` — **el ejecutor con `phases` da el mismo resultado que el secuencial**, bit a
bit, con su cociente de coste y control nulo. Deuda 7, viva desde la Fase 11.
*Falsable*: si no coincide bit a bit, es un corruptor que lleva siete fases
escondido.

**Los deberes de publicación que el v1 llamaba criterios se han retirado.** El
panel midió que **9 de 16 predicados no eran falsables** — eran obligaciones de
escribir algo. Lo que queda publicable sin ser criterio va al informe, no a la
lista de salida.

---

## 8. U6 — Prefabs, morph targets y CUBICSPLINE

**Entra, y con predicado.** El v1 lo dejaba fuera con una «pregunta de alcance», y
el panel lo llamó por su nombre: recorte disfrazado de aplazamiento sobre un
frente que el director eligió.

`P16` — **qué del glTF que el motor ya carga queda sin soportar, contado sobre
ficheros reales.** Recuento ejecutable sobre los assets del repositorio y sobre el
subconjunto de la especificación que el importador declara: jerarquía de prefabs,
morph targets y `CUBICSPLINE` —que hoy **se rechaza en vez de aproximarse**—.
*Falsable*: el recuento existe y es reproducible, o no hay alcance que dimensionar.
*Y es la condición de entrada del resto del frente*: sin ese número, cualquier
criterio sobre prefabs sería una promesa sin tamaño.

**Última unidad de recorte**, y se dice: es el único frente sin criterios escritos
en ninguna fase anterior.

---

## 9. El orden, corregido

El v1 ponía U0 primero y en la misma lista escribía que U5 «lo necesitan los demás
para medirse». El panel lo marcó: **U0/P1 usaba la puerta que U5/P12 repara**.

Con U0 convertido en el frente de los hilos, la dependencia se invierte y el orden
sale solo:

1. **U0 — los hilos.** Arregla el motor y el instrumento a la vez, y su resultado
   condiciona el perfil de U3.
2. **U5/U7 — el instrumento y `phases`.** Baratos, y los demás los necesitan.
3. **U1 — `force_baseline`.** Puede cambiar el denominador de U2.
4. **U4 — `_inverse_table`.** Acotado, sin dependencias.
5. **U2 — reducir llamadas**, con el umbral re-derivado antes de medir.
6. **U3 — subsistema 44.** Primera unidad de recorte; corte tras P7.
7. **U6 — prefabs.** Última unidad de recorte; empieza por P16.

**Predicción de alcance de la fase, con la capacidad corregida (1.333–2.810
líneas):** entran U0, U5 y U7. U1 y U4 si U0 cierra rápido. **U2, U3 y U6 son las
unidades de recorte**, y si el panel las deja dentro tendrá que decir de dónde sale
el presupuesto.

---

## 10. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **U0 no arregla el cociente**, solo el denominador | Está escrito en §2: P3 mide si la puerta emite veredicto, no si aprueba. La ventana del 2,3 % y el techo de `CAPACITY` siguen ahí |
| **Bajar los hilos empeora otra cosa** | P2 fija la identidad bit a bit; y el barrido de P1 publica el frame completo, no solo la física |
| **U3 se abre sobre un déficit mal atribuido** | P7 se mide **a la misma escala** y **después** de U0, y su predicción puede cerrar el frente |
| **El sabotaje de C12 no separa en llano** | Declarado con su terreno: 307.818 de 1.000.000 con relieve, 0 en llano |
| **U6 sin tamaño** | P16 es su condición de entrada, no un anexo |
| **La máquina** | Dispersión intrínseca 1,041 y sensibilidad a contención **×3,09** — y ahora se sabe que **parte de esa contención la produce el propio motor**. Los bancos que midan tiempo se serializan, y los que midan con física declaran los hilos |

---

## 11. Metodología

Las once del v1 —las ocho de la Fase 17 más las cuatro de su revisión— y una
duodécima que este panel obliga a añadir:

12. **Un criterio de la forma «existe un X tal que…» sobre una función monótona no
    es falsable.** `P1` del v1 buscaba «la escala a la que el cociente separa»,
    que sobre `sim_p50(n)` monótona y un umbral absoluto es **la primera escala a
    la que el motor incumple**: el criterio se cumplía por construcción y su
    resultado no era información sobre el instrumento sino sobre el motor.
