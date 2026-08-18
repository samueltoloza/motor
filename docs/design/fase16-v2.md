# Fase 16 — diseño v2

**Cuatro frentes: el lazo de red de la colonia, el emparejamiento rediseñado en
Python, el suelo publicable con las puertas por absoluto, y la deuda de la
Fase 12.**

Sustituye a [fase16-v1.md](fase16-v1.md), enmendado por
[su panel de seis jueces](fase16-v1-panel.md) — **57 hallazgos, 55 con número
ejecutado, 25 bloqueantes**, y de 12 que pasaron por refutador **sobrevivieron
10**.

---

## 0. Qué cambia respecto del v1, y por qué

Cinco cosas, y las cinco las decidió un número:

| Qué decía el v1 | Qué midió el panel |
|---|---|
| «B = 18 bases distintas», agrupables en 18 llamadas | son **18 ticks-base**, y los pajares son **50 y casi disjuntos**: Jaccard medio **0,0204**, el par (0,18) con intersección **vacía** sobre 382 y 630 |
| «el peldaño 1 basta» (≤ 0,50) | el brazo agrupado es **1,55–1,88× MÁS LENTO**, IC90 [1,3196..1,9484], control nulo 0,91–1,03 |
| «los dos caminos algorítmicos están probados» → derecho a Nivel C | falta un tercero y **gana a todo lo medido**: tabla inversa densa **0,6044×** [0,5701..0,6268], byte a byte idéntica. Sin nativo |
| U1 son «dos piezas»: marcar y pasar `modified` | **no hay nada que cablear**: `engine.net` tiene **0 usos** fuera de `src/engine/net/`. El prototipo del juez costó **190 líneas** |
| U3 lo bloquea la máquina | lo bloquea **la definición del suelo**: el del 55 se recalibra hasta valer lo que el frame — `suelo_iteraciones` de 12 a **753..1594** |

**Y la cita estaba mal.** El v1 invocaba «Constitución §3» tres veces para la
escalada. §3 es *Runtime normativo*. La escalada a nativo es **§2 Nivel C**.

**El defecto propio, y conviene nombrarlo.** El peldaño 1 del v1 contaba
**llamadas** creyendo que contaba **trabajo**. Es exactamente el hallazgo 57-E de
la Fase 15 —«argsort lote 18 · bucle 50» cuenta llamadas, los dos brazos ordenan
28.265 elementos— escrito en el informe de esa fase y repetido en el diseño de la
siguiente.

**U5 (catálogo: UI y post) sale del alcance.** No por presupuesto: porque P11 es
inescribible tal como se planteó —un bloom de mips no tiene referencia gaussiana:
**21,35 %** de desviación contra el mejor gaussiano posible, cuando el C8 del que
se copió da **0,0594 %** con puerta de 0,5 %— y porque el panel destapó que `Ui`
tiene una compilación **cuadrática** (200 widgets → **35,084 ms**, más de dos
frames; 1.000 → 769 ms) que hay que arreglar antes de añadirle foco. Entra en el
Roadmap con esos números, no en esta fase.

---

## 1. De dónde sale esta fase

La cadena medida, con el eslabón que el panel añadió:

| Fase | Qué dijo | Qué midió la siguiente |
|---|---|---|
| 13 | el muro es la **forma del bucle** | falso |
| 14 | el muro es el **trabajo por par**: 73 % es el diff | agrupar llamadas compra 0,67–0,85× contra 0,25 |
| 15 | quitar la comparación de columnas con marcado | **0,6640×** IC90 [0,6101..0,7027] contra 0,60 → NO SUPERADO |
| **panel 16** | agrupar por tick-base | **1,55–1,88× más lento**. Y una cuarta vía sin probar: **0,6044×** |

**El derecho a la escalada de la Constitución §2 NO está ganado, y este diseño lo
retira.** §2 exige un perfilado que descarte el rediseño algorítmico; se habían
descartado dos rediseños *concretos* —el lote y el marcado— no la clase. El
panel encontró el tercero en una tarde y gana.

Lo que sigue sin caber, para tener el objetivo a la vista:

```
tick de 50 ms a 20 Hz, terna normativa, 50 clientes
  interes 4,7 ms  ·  delta 14,2 ms  ->  18,8 ms de red, 37 % del tick
C4 (red/sim) = 13,67x contra una puerta de 0,35
```

Y lo que el mejor resultado medido recupera, para que nadie espere de más:
**~2,7–5,1 ms de esos 18,8**, lo que dejaría C4 en **~11–12×**. Es hipótesis
—mide `_diff`, no el `encode` entero— y va escrita aquí porque cambia la
conversación sobre si vale la pena bajar de nivel.

---

## 2. Lo que es normativo en esta fase

Hereda las tres reglas que la Fase 15 dejó en la Constitución §4 —la banda es el
**IC bootstrap de la mediana pareada**; un criterio se comprueba **contra el
fallo**; un registro escrito a mano no ata nada— y añade dos que el panel obligó:

> **1. Todo criterio entra con su mutante en `benchmarks/m59_mutantes.py`, y el
> mutante corre antes de dar el criterio por cerrado.** El fichero no existe: se
> crea en esta fase. Cada criterio declara **contra qué bancos** corre su mutante,
> porque el coste medido de `m58` es **67,75 s por mutante** y lanzarlos contra la
> batería entera serían **~49 min**.
>
> **2. Todo banco que publica veredicto sale con `rc ≠ 0` si no es SUPERADO**,
> incluido **SIN VEREDICTO**. Hoy salen con `rc = 0` **8 de 8**, así que el arnés
> de mutantes —que juzga por `returncode`— **no puede ver fallar ningún criterio
> de tiempo**. Sin esto, P4 y P6 entran en el informe como cerrados sin que ningún
> mutante los haya tocado.

Y una tercera que el panel dedujo de sí mismo:

> **3. Un criterio sin mutante posible no es un criterio.** El P9 del v1 —«la
> revisión rehecha, con expediente escrito»— tiene **0 mutantes posibles**: las 7
> ocurrencias de `docs/` en `tests/*.py` están todas en docstrings, con 0 asserts.
> Sale de la lista de criterios y entra en el §7 como entregable de proceso.

---

## 3. Parámetros normativos

Los de la Fase 15, con las tres correcciones que el panel midió:

| Parámetro | Valor | Nota |
|---|---|---|
| Entidades | 20.000 | |
| Densidad | 0,347 ent/m² | lado 240 m, celda 12 m |
| Radio de interés | 24 m | |
| Clientes | 50 | |
| Frecuencia | 20 Hz — tick de 50 ms | |
| Bases | **18 ticks-base · 50 pajares disjuntos** | Jaccard medio **0,0204**; 0 de 46 pares con pajar idéntico |
| Pares cliente-entidad | **28.190/tick** medidos | ver la nota |
| Datagramas | 336/tick | |
| Fragmentos por cliente | F = 10 | |

> **Corrección tras la revisión adversarial.** El v2 declaró 34.084,5 pares/tick
> y **el código da 28.190**. La revisión midió que ese número solo sale cambiando
> **dos parámetros a la vez** —radio 25 y clientes colocados en el interior— y que
> **el 28.311 del v1, que el panel «corrigió», era el bueno**: cae al 0,4 % de lo
> medido. Se corrige a 28.190 con el radio (24 m) y la colocación (uniforme sobre
> el lado) anotados, que es lo que faltaba.

**Las dos fracciones móviles, cada una con su etiqueta**, porque el panel midió
que no son la misma y el v1 las confundía:

- **71,7 %** — banco sintético del 56. Es donde se midió el reparto del diff, y
  **no se ha revalidado** contra la otra.
- **100 % por unión / 98,84 % solo posición** — la colonia medida. Casi todo el
  estado replicado cambia cada tick.

Esa diferencia no es cosmética: en el régimen del juez (100 % móvil) el delta no
ahorra un byte y el fallback dispara en 550/550; en el normativo (71,7 %) ahorra
**4,3750 %** con **238 de 550** deltas reales. **Cualquier número de esta fase
declara en cuál de las dos se midió.**

**Máquina y estado térmico:** i7-1065G7, 16 GB, iGPU, Windows 10, CPython 3.14.6
(GIL). Portátil pasivo, **térmica no controlada**; deriva medida por el panel
sobre el mismo commit: `sim` **25,49–33,02 ms**, y un brazo p50 de 8,81 a 5,53 ms
entre corridas. **Medir CPU siempre `--headless`.**

---

## 4. Los cuatro frentes

### U1 — El lazo de red de la colonia

**El v1 lo llamaba precondición de dos piezas. Es un subsistema.** Medido:
`engine.net` fuera de `src/engine/net/` en `games/`, `examples/`, `src/` y
`scripts/` = **0 ocurrencias**; `DeltaEncoder(` fuera = **0**; un `Server(` de red
construido fuera de tests = **0**. **No hay producción que cablear: hay que
construirla.** El prototipo mínimo del juez costó **190 líneas**.

Alcance: interés + `NetId` + `Server` + enlace + un cliente que aplique de
verdad, sobre la colonia. Va en **arnés aparte**, no en `__main__.py`: ese fichero
publica `sim_p50` y meterle el lazo dentro haría incomparable el número con las
quince fases anteriores.

**Quién puede marcar, por sistema**, y el número que mata la frase «marcar es
gratis»:

| sistema | entidades tocadas | ¿sabe quiénes? |
|---|---|---|
| `necesidades` | 20.000 | **no** — columna entera |
| `mover` | 19.977 | **no** — columna entera |
| `colisionar` | 17.203 | **no** — kernel nativo sin índices de salida |
| `decidir` | 9 | sí |
| `recolectar` | 10 / 1 | sí |

La marca **estrecha** —la que serviría— cuesta **265,80 µs** contra **6,60 µs**
de la ancha: **40,3×**. O sea que marcar es barato exactamente donde no aporta.
Consecuencia de diseño: **el 56 se cablea con marca ancha por columna**, y su
valor real se mide, no se supone.

**El tercer camino, que el v1 no contemplaba y el panel midió:** forzar foto
completa. En el régimen de la colonia el delta cuesta **18,601 ms/tick** contra
**2,594 ms** de la foto —cociente pareado **6,7681** [6,0571..7,1670], reproducido
en **6,7783**— con los mismos bytes. En el normativo el delta sí gana. **Entra
como control obligatorio de U2**: un rediseño del emparejamiento que no supere a
«no emparejar» no vale nada.

**Criterios:**

- **P1 — se mide la ENTREGA, no la invocación.** El testigo del v1 —«contadores
  de `encode` ≥ 1 por cliente y tick»— **no separa**, medido en seis brazos
  deterministas: `15.000/15.000` encodes y `engine.net` en `sys.modules` = True
  en todos, incluido el que manda **0 B al cable con 3.500/3.500 divergentes**.
  Lo que separa son **bytes al cable** (42.554.289 / 0 / 2.015.275) y
  **divergentes cliente-servidor** (0 / 33.915 / 33.170).
  P1 exige: divergentes = **0** sobre un cliente que aplique, y el cociente
  `bytes_delta / bytes_foto` publicado. **Y se publican al lado los testigos que
  NO separan**, como la Fase 15 tuvo que hacer con `last_seen` en N4.
- **P2 — el orden de fase, condicionado al recuento.** «Marcar después de
  serializar» corrompe: 300 mutadas tarde → viajan **0**, **300 divergentes
  permanentes**. Pero sobre la colonia de hoy, con deltas = 0 y fotos = 6.000,
  **no puede fallar**: el sabotaje deja 498 divergentes de 33.855 y **0
  permanentes**. Por tanto: **P2 queda SIN VEREDICTO mientras el recuento
  delta/foto sea 0**, y ese recuento se publica antes que el veredicto.
  Su mutante vive en **`games/`**, no en `src/` — se declara, porque de los 12
  mutantes de `m58` **ninguno toca `games/`** y ese fue el pie del que cojeó N2b.
- **P3 — el modo de verificación encendido, con contador.** La validación de
  forma que el v1 pedía aporta **0 de 1** casos nuevos: la desalineación por
  tamaño **ya revienta hoy** con `IndexError`, y contra la de **orden** el
  testigo `modified.shape[0] == ids.size` da **True** con el vector permutado,
  **832 de menos y 832 de más** (69,3 % en cada sentido) y paquetes del mismo
  tamaño. P3 exige el modo que calcula también el conjunto por columnas y
  **publica el contador de discrepancias**, con sabotaje de permutación.

Y dos números para el presupuesto: a `encode` viaja **`modified[members]`**, no
el array global (`delta.py:263`), y ese *gather* cuesta **0,34 ms/tick** a 50
clientes. Cambiar la firma de `state_for` **no hace falta** —es un `Callable`
pasado como closure y puede leer el mundo capturado—; si se tocara, son **8 tests
y 0 bancos**.

### U2 — El emparejamiento, rediseñado en Python

**El peldaño 1 del v1 está REFUTADO con número y se retira**: agrupar por
tick-base da **1,55–1,88×** más lento (IC90 [1,3196..1,9484], n=12/20/30, cv
14,0 %, control nulo 0,91–1,03), y el caso límite de una sola llamada global
—todo lo que la vectorización puede dar por ahí— da **1,26–1,41×**. Lo refutado
es **agrupar por tick-base**, no *vectorizar*: la corrección de vocabulario es del
refutador y se recoge.

**El peldaño 0, que el panel encontró y midió:** *tabla inversa densa*.
`netid → fila` en un array denso, sin ordenar y sin buscar. **0,6044×**
[0,5701..0,6268] cv 11,1 %, y **0,6093×** en la segunda tanda, con
`np.array_equal` contra el `_diff` real en los 50 clientes = **True**. Python y
numpy.

**Y el objetivo estaba mal elegido.** El reparto del v1 ponía `searchsorted`
primero. Remedido **por ablación** —no con `perf_counter` dentro de `_diff`, cuyo
caveat la propia revisión de la 15 declaró con desviación máxima 4,4 puntos—:

| partida | por ablación | desglose independiente |
|---|---|---|
| `argsort` | **35,3–36,5 %** | **41,0 %** del emparejamiento (3,2986 ms/tick) |
| `searchsorted` | 25,6–38,6 % | 19,2 % |
| `clip` | — | 20,0 % |

**`argsort` pesa igual o más**, y la tabla inversa densa lo elimina entero, que es
por qué gana.

**La escalada, reescrita:**

```
peldano 0  tabla inversa densa (Python + numpy)        MEDIDO: 0,6044x
peldano 1  agrupar por tick-base                       REFUTADO: 1,55-1,88x
peldano 2  Cython o mypyc, con el modulo puro conservado
peldano 3  Nivel C (Constitucion §2), con el puro de oraculo
```

**La predicción falsable, corregida:**

> **El peldaño 0 basta.** Si `nuevo / actual` ≤ 0,60 con IC90 que no cruce, la
> fase **no baja de nivel** y U2 se cierra ahí. Solo se sube al peldaño 2 si el
> resultado es peor, y se publica el número que obligó.

**Criterios:**

- **P4 — el cociente, con el denominador NOMBRADO.** El v1 no lo definía y las
  dos lecturas dan veredictos opuestos: contra el diff *por columnas*, el marcado
  del 56 ya vale **0,6640×** de regalo; contra el diff *con marcado*, el suelo
  está en **0,6136–0,7441**. Las dos difieren **1,51×** sobre el mismo trabajo.
  > **P4 mide `_diff` CON MARCADO del subsistema 56, pareado, mismo tick, mismo
  > conjunto de entidades, contra el mismo `_diff` con el emparejamiento nuevo.**
  Se declara en `PUERTAS` con su constante, literal.
  **Puerta: ≤ 0,60**, y sale de la ablación: con `searchsorted` costando **cero**
  el diff solo baja a **0,6136 / 0,6941 / 0,7441**; con `argsort` *y*
  `searchsorted` regalados, a **0,3839 / 0,3622 / 0,3462**. El 0,50 del v1 exigía
  borrar **≥ 77 %** del emparejamiento entero: estaba por debajo del suelo del
  mecanismo, que es el mismo error que el panel de la Fase 15 corrigió en N2a
  moviendo el umbral de 0,35 a 0,60.
  **Tres ramas, no dos.** El v1 solo contemplaba ≤0,50 y >0,50, y trataba el sin
  veredicto como un «>» implícito. **SIN VEREDICTO no es no superado: es que no se
  pudo medir**, y con este banco pasa de verdad — el veredicto **cambió en 2 de 8
  corridas del mismo commit**, con zona ciega medida en **[0,45..0,55]**.
  **Mínimo 40 rondas**, porque la semianchura del IC es **0,0233** a 40 y
  **0,1539** a 4: con cuatro rondas P4 no puede arbitrar nunca.
  Y **se cronometra `_diff`, no `encode`**: en la corrida del panel el **55,4 %**
  de las llamadas a `encode` empaquetan dos veces (438 baselines, 262 deltas, 388
  fallbacks), trabajo idéntico en los dos brazos que diluye el cociente hacia 1,0.
  Si se midiera `encode`, se publica la fracción de fallbacks.
- **P5 — el oráculo.** Igualdad **byte a byte** contra el camino de hoy sobre 300
  ticks con B = 18 y 20 % de pérdida, **publicando cuántos de esos paquetes son
  delta y cuántos foto**. Sin ese recuento la igualdad puede estar cubriendo el
  camino que no importa: la revisión de la 15 midió 7 de 8 deltas y tuvo que
  comprobarlo.
- **P6 — C4 baja de 13,67×.** El v1 lo declaraba «NO es una puerta», o sea que no
  podía fallar. Reescrito como puerta que sí puede: se exige que `red/sim` mejore
  y se publica cuánto. **C7 sale de P6**: está declarado no publicable en esta
  máquina —banda de 10 a 200 clientes, **20×** de dispersión contra 1,52×
  esperada— y republicar una banda de 20× no informa a nadie.

### U3 — El suelo publicable, y luego las puertas

**El orden del v1 estaba invertido.** No se puede decidir nada sobre las cuatro
puertas mientras el suelo no sea un suelo, y hoy no lo es:
`games/colonia/__main__.py:513-516` fija `objetivo_suelo = median(total)` y ajusta
hasta caer en [0,95..1,05], así que **el suelo se recalibra para valer lo que el
frame**. `suelo_iteraciones` va de 12 a **753..1594** (2,1× entre corridas), y
`sim/suelo` da mediana **1,0879** [0,9042..1,1977], **0 de 6 por encima de 1,5**.
Con un suelo libre —carga de coste fijo— el cociente es **2746,7×** contra motor
vacío y **80,89×** contra un bloque numpy fijo.

**Ese es el bloqueante de U3, y lo entregué yo en la Fase 15.** Mientras esté, la
salida «convertir la puerta en cociente contra el suelo del 55» **no es una salida
válida**: sobre `PRESUPUESTO_MS` el salto que el absoluto ve en **5,82×** el
cociente lo ve en **0,12×** —el rango del caso positivo queda contenido entero en
el del nulo—, o sea que **apaga el instrumento justo en la puerta que decide el N
del proyecto**. En régimen enfriado el refutador midió el salto **negativo**:
20.000 agentes puntuando *mejor* que 2.000.

**Y hay una tercera salida que el v1 negaba que existiera.** `PRESUPUESTO_MS`
ejecutado hoy da `escalas_que_cumplen = [2000, 3000, 4000]`: a 5.000 agentes el
p50 es **3,0922 ms** contra un umbral de 3,0 — falla por **0,0922 ms** con un
ruido nulo de **0,7415 ms**, que es **8,0×** el margen. La Constitución §4
declara ~5.000 en su línea 73. Así que:

> **Tercera salida: la puerta, al ejecutarse, contradice a la Constitución, y lo
> que se decide es el número de la Constitución.**

**Y las puertas por absoluto no son cuatro: son ≥ 8.** El barrido AST del panel
encontró `s27_barrido_escala.py:152`, `test_terrain.py:300` (`UMBRAL_MS = 0,5 ms`,
hoy p50 **1,3525 ms = 270 %**, en `xfail`), `test_scratch_arena.py:435` y
`test_lifecycle.py:72`, estos dos con `assert` duro.

**Criterios:**

- **P7 — un suelo publicable.** Carga de **coste fijo declarado**, no recalibrada
  contra el frame que mide. Se comprueba con dos sabotajes: el motor vacío
  (2746,7×) y el bloque numpy fijo (80,89×) tienen que dar cocientes distintos y
  estables entre corridas. Y `suelo_iteraciones` no puede moverse 2,1× entre
  corridas del mismo commit.
- **P8 — el registro de puertas, ejecutable y monótono.** El P7 del v1 era un
  **indulto de autoservicio**: el mutante metió `UMBRAL_MS = 8.0` sin denominador
  en `m56_diff.py`, lo declaró en `ABSOLUTOS_HEREDADOS` con motivo y fecha, y
  pasó **25 tests con EXIT = 0**. Y el `assert len(...) == 4` **castiga la
  honestidad**: declarar una quinta puerta rompe el CI.
  P8 exige: registro `{fichero, constante, salida, denominador, fase, mutante}`
  verificado por AST; lista **monótona** (`len <= 4` y subconjunto de las cuatro
  de la Fase 15); veredicto por **cuántas salieron** —puerta declarada antes:
  **≥ 2 de 4**—; y descubrimiento ampliado para alcanzar `s13_cierre.py`, que hoy
  **no aparece** entre los 6 bancos descubiertos porque publica «sostenible sobre
  la mediana» y no la palabra que el descubridor busca.

### U4 — La deuda de la Fase 12

**Empieza por la revisión, no por el 44**, porque es lo único que no depende de
él y porque es lo que lleva cuatro fases sin expediente.

**El radio de explosión que el v1 declaraba como riesgo es falso, y a la baja:**
no son 138 tests sino **143 en 10 ficheros, 0 con relieve**, y el radio real de
introducir la altura es **0 tests de 1.535** — el refutador borró la columna `y`
en cada `step` y siguió en 0/1.535. El kernel C no es el 31 % sino **64 SLOC de
405 (15,8 %)** con el segundo eje del plano y **0 con altura** — pero **4 de 4
funciones exportadas** quedan afectadas, o sea **cambio de ABI** en las cuatro
entradas del `.dll`.

**El bloqueante real no aparecía en el v1: es la deuda #9.** Muestrear altura de
20.000 agentes por frame cuesta **+4,2893 ms** pareado, rango [+3,0910..+4,7713],
cociente 1,7871×, n = 8 rondas pares. El umbral de C14 es **0,5 ms**: son
**8,6×**, y 1,4× el presupuesto de simulación entero. C10 y C14 no se cumplen a
la vez con esta arquitectura, y eso está declarado desde la Fase 12.

> **La deuda #9 es precondición escrita de P10.** Antes de tocar código hay que
> elegir por escrito uno de los tres caminos que la Fase 12 §3 dejó planteados.
> **Si no se elige, U4 se recorta a P9 y se dice.**

**Y C12 es infalsable hoy.** Sobre una rampa real de **83,995 m** con 19.986
alturas distintas, el resultado XZ es **bit a bit idéntico** al del llano en los
dos caminos, `max|delta| = 0,000e+00`, candidatos 29.784 contra 29.784;
`grep "\[:, *1\]" collision.py` = **0 aciertos**. O sea que **C12 ya pasa por
vacío con relieve de 84 metros**. Además `C13 no tiene sabotaje declarado`
(`fase12-v2.md:257-262`), mientras C12 y C14 sí. Y la «superficie real» que el v1
exigía **no existe**: `grep -rn terrain games/` = **0**.

**Criterios:**

- **P9 — la revisión de la superficie de la Fase 12, rehecha y con expediente.**
  Superficie: **3.900 líneas vivas**; previsión por densidad histórica (1 hallazgo
  por 52–131 líneas): **30–75 hallazgos**. Arranca con los **16 identificadores
  cerrados** que el panel recuperó de los cuerpos de commit — o sea que el v1 se
  equivocaba al decir que no quedaba nada. No pretende recuperar los 17: los
  **sustituye**, y se dice. Corregir `fase12-informe.md:357`, que afirma que los
  informes de aquella revisión existen.
  **No es un criterio con puerta** (§2, regla 3): es entregable de proceso, y va
  el primero del orden de trabajo.
- **P10a — el subsistema 44 existe y la altura se lee.** Un mutante que ignore la
  altura tiene que dejar divergencia; hoy da `0,000e+00` y pasa.
- **P10b — C12 sobre el 44**, con la escena de relieve declarada como **pieza
  entregable con nombre**, porque hoy no hay ninguna. Y la mitad ejecutable de
  C13 —F11-C3/C4/C5/C11 con y sin `.dll`— anotando que el oráculo de la Fase 11
  es **`55c87e9` y no hay que reconstruirlo**: `git diff 55c87e9 HEAD -- collision.py native/`
  da **salida vacía**, es el mismo fichero.

---

## 5. La predicción falsable de alcance

La del v1 tenía dos valores de verdad a la vez, porque no definía qué es «entregado
con veredicto» para un criterio que ella misma declaraba que no era puerta. El
refutador demostró que **sí podía dispararse** —P6 puede quedarse sin veredicto
por la mitad de C7, que está declarada no publicable— pero el defecto de
redacción se corrige colgándola de **una sola variable, la que de verdad decide la
fase**:

> **Si P4 sale SIN VEREDICTO o por encima de 0,60, U4 no se abre** y la fase
> entrega U1, U2 y U3. Se dice en el informe como predicción cumplida, no como
> sorpresa.

Y la segunda, sobre el trabajo: **el peldaño 0 basta y la fase no baja de nivel**
(§4.2). Si sale falsa se sube al peldaño 2 y se publica el número que obligó.

**Se declara además, antes de empezar, que ya se recortó un frente**: U5 salió
del alcance en este mismo documento y con el número que lo justifica. La
predicción del v1 —«al menos uno se recorta»— se cumplió **antes de escribir una
línea de código**, que es exactamente donde el proceso quiere que se cumpla.

---

## 6. Riesgos declarados

1. **U2 toca el camino más caliente del motor.** El camino de hoy no se borra: su
   igualdad byte a byte es P5, y si se llegara al peldaño 3 sería el oráculo que
   la Constitución §2 exige.
2. **U1 y U2 comparten instrumento.** El lazo de red de la colonia es el banco
   sobre el que U2 se mide; si U1 sale mal, U2 se queda midiendo el banco
   sintético del 56 —al 71,7 %— y hay que decirlo en vez de disimularlo.
3. **U3 puede terminar en «se retiran dos puertas» o en «se enmienda la
   Constitución».** Los dos son resultados. Lo que no es un resultado es dejarlas
   declaradas una cuarta fase.
4. **Si U2 bajara al peldaño 3, U2 y U4 competirían por el mismo presupuesto de
   trabajo nativo**, y U4 arrastra cambio de ABI en las cuatro funciones
   exportadas. Es una razón más para que el peldaño 0 baste.
5. **`.venv-t` sigue prohibida por Constitución §3** salvo compatibilidad de
   ecosistema.
6. **La térmica no se controla.** Deriva medida por el panel sobre el mismo
   commit: `sim` 25,49–33,02 ms. Todo cociente va pareado intra-proceso con
   rondas pares e inversión, y con su IC.

---

## 7. Orden de trabajo

```
P9 (la revision de la 12)  ->  U1  ->  U2  ->  U3  ->  U4
```

P9 va primero: no depende de nada, lleva cuatro fases pendiente, y es lo único
del frente 4 que se puede cerrar sin decidir la deuda #9.

La comprobación de alcance del §5 se ejecuta **al cerrar U2**.

---

## 8. Lo que este diseño NO cubre

- **U5 — catálogo.** Fuera, con sus números en el §0. Lo que el Roadmap tiene que
  recoger para cuando vuelva: **P11 necesita decidirse por escrito** —oráculo
  numpy del mismo algoritmo, o bloom separable a una resolución, que sí converge
  (0,335–0,554 % L2 en 4–64 pasadas)— y **`Ui` tiene compilación cuadrática**
  (200 widgets 35,084 ms [31,295..37,360]; 1.000 → 769 ms; 21,9× de tiempo para
  5× de tamaño). Y dejar de llamar «vectorizado» al hit-test sin acotar el
  régimen: **18,1× a favor** con 200 puntos y **2,24× en contra** con un cursor.
- **El atacante on-path y la cookie sin estado** de la Fase 15.
- **C2 sigue publicando un suelo de 16 B** cuando el del cable son 42.
- **La foto completa de 20.000 entidades sigue sin caber** (tope 17.545).
- **La cadencia real de acuses (k)** no se puede medir con el banco de hoy: el
  modelo `_bases` fija **k = 1 por construcción** —reutilización de tick-base
  entre ticks consecutivos **397 de 4.950 = 8,0 %**, y **0 % en régimen**—, así
  que cualquier caché de emparejamiento entre ticks tendría acierto cero **porque
  el banco no la deja existir**, no porque se haya medido que no funciona. Si
  alguien quiere explorar esa vía, lo primero es arreglar el banco.
