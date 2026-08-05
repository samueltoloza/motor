# Síntesis del panel de diseño — Fase 7 (`docs/design/fisica-v1.md`)

## Veredicto

**ACEPTADO CON ENMIENDAS, y con la escala declarada a la baja.** La fase tiene salida, pero no la que el documento supone. El riesgo que §4.2 y §7 enuncian —«si la generación de pares no se vectoriza, la fase no tiene salida»— está **refutado por dos lentes independientes y por mí**: se vectoriza, con salida verificada idéntica a fuerza bruta O(n²) en 12 escenas, sin ningún bucle proporcional a las celdas. Lo que no está refutado es lo contrario: **se vectoriza y aun así no cabe por encima de ~2.000 agentes**. Medí la física **entera** —rebuild + pares + narrow phase + 3 pasadas de separación— pareada contra un `engine.step()` real del slice, que es la medición que ninguna de las seis lentes hizo (L1 y L2 midieron solo broad phase; L5 midió solo relajación; L4 solo rebuild). Anclada al `sim` p50 documentado en §2: **0,89 ms a 2.000 agentes contra 1,17 disponibles (cabe), 1,45 ms a 3.000 contra 0,71 (2,0×), 1,98 ms a 5.000 contra 0,88 (2,2×)**. Y el número que decide la fase de verdad: en régimen de apelotonamiento —los 8 cúmulos alrededor de los montones, que es donde el slice se juega su conservación— a **2.000 agentes** los pares pasan de 851 a 19.404 (×22,8) y la física cuesta **4,30 ms contra 1,17 disponibles: 3,7×**.

Esto no devuelve el diseño, porque §7 ya declara que «no cabe a las escalas del slice es un resultado aceptable si se publica con la escala a la que sí cabe». El panel lo publica: **la escala es 2.000 agentes en régimen permanente, y ninguna escala medida en régimen de apelotonamiento**. Lo que sí obliga a enmendar es que §2 declara «quedan entre 0,6 y 1,2 ms» como si el presupuesto fuera una propiedad de la escala, cuando es una propiedad de la **densidad**: a igual n, el coste de la física varía ×4,8 entre régimen permanente y apelotonamiento. Un diseño que fija el presupuesto por número de agentes y no por carga de pares medida está fijando el umbral en el eje equivocado. Además el criterio D, tal como está escrito, **lo pasa una física que teletransporta a los 2.000 agentes 620 m fuera de un mundo de ±60 m** (reproducido por mí): un criterio que no puede fallar es exactamente lo que §5 prohíbe, y esa es la enmienda que el propio documento se obliga a aceptar.

---

## Hallazgos confirmados

Ordenados por lo que cambian. Marco con **[S]** lo que reproduje yo mismo.

### C1 — La física entera no cabe por encima de ~2.000 agentes, y no cabe a ninguna escala en el apelotonamiento `[S]`

**Gravedad: refunda-la-fase (en la escala, no en el enfoque).** Confirmado por **tres lentes independientes desde tres ángulos distintos** —L1 (generación de pares), L2 (broad phase completa), L4 (rebuild)— y cerrado por mí con la medición que faltaba: la física **completa**. Es el hallazgo mejor sostenido del panel.

Banco propio, un solo proceso, posiciones **reales** del slice tras 120 frames de `engine.step()`, alternando muestra a muestra con inversión del orden intra-par. Uso el rebuild barato que el refutador de L4 prescribió (`ndarray.sort()` in-place sobre clave combinada, sin `argsort` estable) y la expansión **por agente** que el refutador de L1 prescribió: es decir, mis números ya llevan puestas las dos optimizaciones que el panel descubrió, y aun así son estos.

```
n=2000  pasadas=3  sim p50 documentado = 1.83 ms
posiciones REALES del slice: celdas ocupadas=1875 k_max=3 pares=851 cota_previa=851
  NULO sim vs sim            coc B/A p10/p50/p90 = 0.190/0.875/1.640   [BANCO POBRE, lo declaro]
  NULO fisica vs fisica      coc B/A p10/p50/p90 = 0.813/0.994/2.071
  sim vs broad phase         coc = 0.146/0.389/1.467  -> anclado: 0.267 / 0.712 / 2.685 ms
  sim vs FISICA 3p           coc = 0.251/0.488/1.847  -> anclado: 0.459 / 0.893 / 3.380 ms

n=3000  sim p50 documentado = 2.29 ms      pares=1669 cota_previa=1669  k_max=3
  NULO sim vs sim            coc = 0.233/1.008/2.942
  NULO fisica vs fisica      coc = 0.704/1.001/2.376
  sim vs broad phase         coc = 0.187/0.378/1.169  -> anclado: 0.428 / 0.865 / 2.677 ms
  sim vs FISICA 3p           coc = 0.297/0.634/1.639  -> anclado: 0.680 / 1.452 / 3.753 ms

n=5000  sim p50 documentado = 2.12 ms      pares=3789 cota_previa=3789  k_max=4
  NULO sim vs sim            coc = 0.446/0.992/2.450
  NULO fisica vs fisica      coc = 0.561/1.003/2.713
  sim vs broad phase         coc = 0.338/0.574/1.174  -> anclado: 0.717 / 1.216 / 2.490 ms
  sim vs FISICA 3p           coc = 0.440/0.933/1.816  -> anclado: 0.933 / 1.978 / 3.850 ms

n=20000 sim p50 documentado = 5.67 ms      pares=49978  k_max=15
  NULO fisica vs fisica      coc = 0.775/0.993/1.191
  sim vs FISICA 3p           coc = 2.405/3.611/6.157  -> anclado: 13.637 / 20.476 / 34.911 ms
```

Contra el residuo que §2 declara (3,0 − `sim` p50): **2.000 → 0,89 de 1,17 ms, CABE; 3.000 → 1,45 de 0,71 ms, 2,0×; 5.000 → 1,98 de 0,88 ms, 2,2×**. A 20.000 la pregunta no se plantea: `sim` solo ya vale 5,67 sobre un techo de 3,0, y eso no es un hallazgo de la física.

El control nulo **física-contra-física aterriza en 0,993–1,003** en las tres escalas grandes: ese brazo mide. El nulo **sim-contra-sim es pobre a 2.000** (0,190/0,875/1,640) porque el paso de `sim` a esa escala es demasiado corto frente al jitter de esta máquina con seis jueces; lo declaro y por eso el «cabe» a 2.000 se lee como *marginal*, no como holgado. Es la misma limitación que L1 declaró y que le invalidó su banco a 2.000.

### C2 — El presupuesto no es función de la escala sino de la densidad: ×4,8 a igual n `[S]`

**Gravedad: refunda-la-fase.** Este es el hallazgo que ninguna lente cerró y que decide el diseño. L2 lo tocó de lado (midió el apelotonamiento con escenas sintéticas y sin anclar a `sim`); L1 midió la explosión por convergencia pero solo en generación de pares; L5 midió el residuo pero no el coste anclado. Lo cerré con el mismo banco de C1, mismo proceso, misma ancla, sustituyendo solo las posiciones por el apelotonamiento en 8 cúmulos (σ = 2,4, 80 % de la población), que es la aproximación de L2 al comportamiento alrededor de los montones:

```
n=2000  DENSO sigma=2.4  sim p50 documentado = 1.83 ms
posiciones: celdas ocupadas=1062 k_max=13 pares=19404 cota_previa=19404
  NULO fisica vs fisica      A p50= 6.920  B p50= 6.777   coc = 0.468/0.880/2.171
  sim vs broad phase         coc = 0.256/0.686/2.267  -> anclado: 0.469 / 1.256 / 4.148 ms
  sim vs FISICA 3p           A p50= 2.465  B p50= 6.481   coc = 0.866/2.349/8.721
      -> anclado al sim documentado (1.83 ms): 1.584 / 4.298 / 15.960 ms
```

A **igual número de agentes** (2.000), los pares pasan de 851 a 19.404 (**×22,8**) y la física de 0,89 a 4,30 ms anclados (**×4,8**), contra los mismos 1,17 ms disponibles. El cociente de medianas absolutas en el proceso, que no depende del ancla, es 6,481 / 2,465 = **2,63× el paso de `sim` entero**. La escena en la que el slice se juega su conservación es la que cuesta casi tres pasos de ECS.

Consecuencia de diseño, y es la enmienda E1: **fijar el presupuesto y la escala por número de agentes es fijarlos en el eje equivocado.** El umbral «(por medir)» del criterio B tiene que colgar de la **carga de pares por frame**, que es la magnitud de la que el coste depende y que además ya está disponible gratis antes de expandir nada (ver C3).

### C3 — La generación de pares sí se vectoriza, y la cota del criterio E es exacta y gratuita antes de expandir `[S]`

**Gravedad: alta (refuta el riesgo primero de §7).** Confirmado por L1, por su refutador, y reproducido por mí en un tercer banco independiente. Escribí el generador con expansión **por agente** (O(n), no O(celdas)), medio vecindario de 4 offsets más la celda propia por profundidad, y **verifiqué la salida antes de cronometrar** como manda la regla 5:

```
  uniforme  n=  500 pares_media=      22 media==3x3=True  cota_previa=      22==22:True  faltan_vs_O(n^2)=0 OK
  gauss     n=  500 pares_media=     587 media==3x3=True  cota_previa=     587==587:True  faltan_vs_O(n^2)=0 OK
  disco15   n=  500 pares_media=    1473 media==3x3=True  cota_previa=    1473==1473:True  faltan_vs_O(n^2)=0 OK
  linea     n=  500 pares_media=    1707 media==3x3=True  cota_previa=    1707==1707:True  faltan_vs_O(n^2)=0 OK
  borde     n=  500 pares_media=    1706 media==3x3=True  cota_previa=    1706==1706:True  faltan_vs_O(n^2)=0 OK
  fuera     n=  500 pares_media=     380 media==3x3=True  cota_previa=     380==380:True  faltan_vs_O(n^2)=0 OK
  uniforme  n= 2000 pares_media=     361 media==3x3=True  cota_previa=     361==361:True  faltan_vs_O(n^2)=0 OK
  gauss     n= 2000 pares_media=   10110 media==3x3=True  cota_previa=   10110==10110:True  faltan_vs_O(n^2)=0 OK
  disco15   n= 2000 pares_media=   23848 media==3x3=True  cota_previa=   23848==23848:True  faltan_vs_O(n^2)=0 OK
  linea     n= 2000 pares_media=   27399 media==3x3=True  cota_previa=   27399==27399:True  faltan_vs_O(n^2)=0 OK
  borde     n= 2000 pares_media=   27150 media==3x3=True  cota_previa=   27150==27150:True  faltan_vs_O(n^2)=0 OK
  fuera     n= 2000 pares_media=    6231 media==3x3=True  cota_previa=    6231==6231:True  faltan_vs_O(n^2)=0 OK
VERIFICACION GLOBAL: OK
```

Tres cosas quedan cerradas de golpe. (1) **Media rejilla y 3×3 completa con filtro `i<j` dan la misma lista canonizada** en las 12 escenas, incluidas las patológicas (todos en un borde, todos fuera de la rejilla). (2) **Ningún par realmente en contacto falta** contra fuerza bruta O(n²). (3) **La cota previa es exacta, total e incluye los cruzados**: `sum C(k,2)` intra-celda más `sum` de conteos vecinos coincide con el número materializado en las 12 escenas y en las cuatro escalas del ancla (851, 1.669, 3.789, 49.978, y 19.404 en el apelotonamiento). Es dos `bincount` y una suma, y ya están calculados. **El criterio E es ejecutable tal como está escrito**: lo que falta no es cambiar el criterio, es que la implementación cuente antes de expandir. Esto tumba la enmienda de L1 sobre E y confirma a su refutador.

### C4 — El criterio D lo pasa una física que teletransporta a los agentes fuera del mundo `[S]`

**Gravedad: alta.** Hallazgo de L6, que su lente no pasó por refutador. Lo reproduje con banco propio: física mínima real (rejilla + pares + separación) contra tres saboteadores, criterio D **literal** («penetración > tolerancia declarada al final de cualquier frame»), tolerancia 0,05 m sobre diámetro 1,0, mundo ±60 m, 2.000 agentes, 120 frames:

```
modo               pen_max  D veredicto  res_p50   fuera  |pos|max
sana                0.4432        FALLA      421       0      59.2
noop                0.9960        FALLA        0       0      59.2
cero_pares          0.9960        FALLA        0       0      59.2
teletransporte      0.0000         PASA        0    2000     620.0
```

Doble fallo, en los dos sentidos que §5 declara inaceptables. **No puede fallar**: el teletransporte deja a los 2.000 agentes en una rejilla regular 620 m fuera de un mundo de ±60 m, resuelve **cero** pares, y D lo firma con penetración 0,0000. **No puede pasar**: la física sana con 3 pasadas deja 0,4432 de peor frame a la densidad de mi escena. Nótese que `res_p50` (pares resueltos por frame) separa limpiamente lo sano (421) de los tres saboteadores (0): es el `draws_total` de esta fase, y hoy no existe.

Sobre el segundo fallo hay que ser honesto y es lo que corrige a L5: mi 0,4432 con 3 pasadas contra los 0,068 del refutador de L5 **no es una contradicción, es densidad**. Mi escena tiene 2.000 agentes en 120×120 m (0,139 ag/m²) contra sus 3.000 en 220×220 (0,062), o sea 2,2× más densa. Es exactamente la tesis del refutador de L5 y del hallazgo 6 de esa lente: **el número de pasadas no es universal, es válido a una densidad declarada**. El diseño no puede escribir «3 pasadas» sin escribir al lado a qué densidad.

### C5 — `SpatialGrid` no aporta reutilización en tiempo de ejecución, y compartir la instancia devuelve el objetivo equivocado en silencio

**Gravedad: alta.** Confirmado por **L2 y L4 desde ángulos independientes**, y el refutador de L4 lo reprodujo. Hecho estructural, no opinión: `gameplay.py:374` indexa `pos_rec.xyz` —**recursos**, no agentes—, `_RECONSTRUIR_CADA = 8` y la corrida real reporta `cell_size: 9.84` contra el diámetro 1,0 que la física necesita. Las tres dimensiones (qué indexa, cada cuánto, con qué celda) son incompatibles: reutilización efectiva **cero**. L4 lo cierra con el número: el rebuild de la física es 100 % aditivo al frame (+0,42 ms a 2.000, +0,60–0,78 a 5.000, +2,49 a 20.000 en su banco).

Y el modo de fallo: si se comparte la instancia y los conteos coinciden, la guarda `RhiGridDesincronizada` **no dispara** y `nearest` devuelve índices calculados sobre el índice de agentes — 58 de 64 consultas erróneas en el banco de L4, 62 de 64 en el de su refutador, con la distancia mediana al objetivo elegido pasando de 2,583 a 11,188 (4,3×). Cero excepción, cero `-1`, cero log. El refutador bajó la gravedad a media con razón (exige tres coincidencias simultáneas y con `RECURSOS = 0,4 × AGENTES` es inalcanzable), pero la prescripción —dos instancias, prohibición explícita de compartir— cuesta dos frases y cierra la puerta.

### C6 — El rebuild se abarata a la mitad sin cambiar el algoritmo, y el `argsort` estable es el 60–91 % de su coste

**Gravedad: media.** Del refutador de L4, verificado bit a bit por él (`_orden`, `_inicio` y `_conteo` idénticos) y **usado por mí en todo el banco de C1 y C2**, que es la reproducción más fuerte que puedo dar: mis números de presupuesto ya salen con el rebuild barato puesto. `np.argsort(kind="stable")` cuesta 1,86×/2,51×/2,65× lo que el `argsort` por defecto, y un rebuild sobre clave combinada `celda*(n+1)+indice` con `ndarray.sort()` in-place corre a 0,774×/0,487×/0,446× del actual con salida bit-idéntica, y baja el pico de asignación de 153.624 a 21.309 B (n=2.000) y de 374.088 a 70.813 B (n=20.000). La afirmación de L4 de que «`np.argsort` no admite `out=`, luego un rebuild sin asignación exige cambiar el algoritmo» está **refutada ejecutando**: no cambia el algoritmo, cambia quién reserva la memoria.

### C7 — La acumulación del desplazamiento tiene tres formas malas, y la peor sale sola en este motor

**Gravedad: media.** L5 y su refutador coinciden en el mecanismo y difieren en la magnitud; me quedo con la del refutador, que es la conservadora. `np.add.at` **1-D con dtypes casados no es lento** (0,70–0,92× `bincount`): la creencia de «10×» está refutada por dos bancos. Pero la forma `(n,2)` de golpe cuesta 2,15× en régimen y 7,56–8,80× apelotonado, y **mezclar destino float32 con pesos float64 —que es lo que sale solo, porque las posiciones del motor son f32 y cualquier escalar de Python promociona— cuesta 8,91× en régimen y 30,41–40,67× apelotonado**. Los índices `int32` cuestan 1,07–1,33× en el banco de física, no los 6,32–10,21× que L5 alegó: esa parte se cae. Es una línea de prescripción, del mismo tipo que el layout del kernel de IA de la Fase 6.

### C8 — La atribución de la cola de pared no es una propiedad de la plataforma y no se puede heredar

**Gravedad: alta.** El único punto donde L3 y su refutador **coinciden** es el mecanismo, y es el que importa: `corr(cpu_python, esperas)` = −0,589 en el banco de L3 y −0,566/−0,599/−0,765 en el del refutador. La espera de driver es el **residuo elástico del periodo de vsync**, no una causa. Todo lo demás diverge según cuánta CPU coma el frame: `frac_esperas_p50` va de 0,054 (L3) a 0,734 (refutador) sobre el mismo binario y la misma escena, **un rango de 13,6×**, y `corr(cpu, p2p)` = +0,763 en un banco y +0,04 en el otro. La dicotomía que §1 plantea («si la cola está dominada por `acquire_wait`, el margen real no es el de la tabla») **no existe**: la respuesta depende de la carga, así que heredar la atribución como constante para derivar el presupuesto es un error de método.

De rebote, la tesis de L3 sobre el «almuerzo gratis» sobrevive **en la forma correcta**: la CPU extra es gratis mientras haya holgura de esperas —5,16 ms inyectados mueven la pared +0,006 ms— y deja de serlo cuando se agota. Pero el techo **no es 11,4 ms** (con 11,26 el refutador midió +6,68 ms) y la degradación **no es un escalón**: el 79 % de los frames cargados caen *entre* uno y dos periodos, con delta creciente en el exceso. El único número heredable es «la holgura de esperas de la propia corrida», y por eso hay que publicarla.

### C9 — El instrumento del criterio A no existe, pero cuesta ~15 líneas fuera del motor

**Gravedad: media.** Hecho estructural confirmado por L3 y por su refutador con grep propio: `FramePhaseStats` no lleva campos de espera, `engine.py:343-348` descarta `acquire_wait_ms`/`submit_wait_ms`/`present_wait_ms`, no hay marca present-to-present, y grep sobre `tests/ scripts/ games/` da cero. Pero la conclusión de L3 —«no es media hora, es media jornada»— está **refutada ejecutando**: el refutador produjo 6.000 frames con p50/p99, dispersión sobre 3 corridas y atribución con 4 líneas dentro del bucle leyendo `engine.gfx.last_frame_stats`, **cero cambios en el motor**, y el árbol ya tiene precedente (`examples/instanced_cubes.py:286`). §1 tiene razón: la medición cabe en media hora.

Lo que **sí** entra, y lo concede el propio refutador con evidencia accidental, es el **guardián**: con la ventana minimizada `begin_frame()` devuelve `None`, `last_frame_stats` se congela, y el banco publica esperas de 3,4186 ms idénticas al decimal en cuatro rondas dentro de frames de 2,69 ms de pared —aritméticamente imposible— sin que nada proteste. Es una condición (`stats.draws > 0`) más un contador de frames descartados.

---

## Hallazgos refutados

Esta sección es tan importante como la anterior: impide que el diseño se corrija contra fantasmas. En la Fase 6 los dos «refunda-la-fase» cayeron al reproducirlos; aquí caen tres.

**R1 — «La generación de pares cuesta 11,9 ms a 20.000 y la escala máxima está por debajo de 5.000» (L1, refunda-la-fase).** Refutado por su refutador y por mí. Los 11,9 ms son el coste de **una formulación**, la que expande **por celda** (recorriendo las 48.400 celdas con `divmod` en cada offset). Con expansión **por agente** y salida verificada idéntica, el mismo trabajo cuesta 0,45 ms a 2.000 y 0,91 a 5.000 en su banco; en el mío, la broad phase entera (rebuild incluido) vale 0,712 / 0,865 / 1,216 ms anclados a 2.000/3.000/5.000. La magnitud estaba equivocada entre 13× y 26×. **La conclusión de escala era correcta por accidente**: la escala sí está cerca de 2.000, pero por el coste de la física *completa* (C1) y por la densidad (C2), no por la generación de pares.

**R2 — «El criterio D no puede pasar porque la tolerancia implícita es cero» (L5, refunda-la-fase).** Refutado por lectura del propio texto: el criterio dice «penetración > **tolerancia declarada**», que es un parámetro como los umbrales «(por medir)» del §5. Todo el argumento se apoyaba en una tolerancia cero que no está en el diseño. Y la magnitud tampoco reprodujo: su peor frame con 5 pasadas era 0,1917 contra 0,034–0,072 del refutador, factor 3–6×. El refutador encontró además el mecanismo real de su meseta, y es un defecto de banco, no de Jacobi: **con `cell_size < diámetro` el vecindario pierde pares y el residuo mesetea en 0,3845 (celda 0,75) o 0,5111 (celda 0,50) haga las pasadas que haga**. Es la prescripción que sí entra.

**R3 — «El criterio E es inalcanzable con cualquier política de cota: racha máxima 85/54/37 frames» (L5, alta).** Refutado. Con la misma cota de 6.000 el refutador midió racha máxima **7 / 1 / 1** y **55 / 0 / 0** agentes violando E, contra los 85/54/37 y 1.761/3.000/2.893 alegados: factor 12–54×. La diferencia es un parámetro que L5 eligió: su escena generaba ~74.000 candidatos y la mía ~21.000 con la misma descripción nominal, así que su cota era el 8 % de la carga y la del refutador el 29 %. Con la cota dimensionada al p90 de la carga medida, **E pasa con racha máxima 1 con cualquier política**, y en régimen del slice ni se alcanza. Y la inversión que justificaba reescribir el criterio —«E premia a la absorbente»— **no reprodujo en ningún régimen**: la absorbente sale igual o peor en los cuatro puntos medidos (55>0, 2.998>1.637, 2.999>2.948).

**R4 — «El MemoryError de 1,49 GiB es del patrón» (L1, alta, parcialmente).** Refutado: es de la formulación por inversión `sqrt` del índice triangular, que materializa un `arange` int64 y un `sqrt` float64 de 199.990.000 elementos. Con expansión triangular por `repeat`/`cumsum` no hay excepción: se materializan los 199.990.000 pares en 14,3 s y 1.525,8 MiB. Sigue siendo catastrófico, pero es un fallo de tiempo y de tamaño de salida, no una excepción en un temporal. **La explosión por densidad sí queda confirmada y con magnitud peor**: 48.336.973 pares y 1.108,6 MiB de pico a radio 3,0 (L1 declaró 734 MiB).

**R5 — «La cota debe evaluarse sobre `sum(k(k−1)/2)` intra-celda» (L1).** Refutado por su refutador y por mí: esa cota solo ve el 13 % de los pares reales a radio 3,0 (6.457.292 de 48.336.973). Una cota puesta ahí dejaría pasar la explosión entera. La cota correcta es el **total**, incluidos los cruzados, y es igual de barata (C3).

**R6 — «Los índices int32 tiran el camino rápido de `np.add.at`: 6,32–10,21×» (L5).** Refutado por ~5×: 1,07–1,33× en el banco de física y 1,65–2,84× aislado. Sigue siendo un castear-una-vez gratis, pero no es una prescripción que salve nada.

**R7 — «El motor ya asigna 0,44 MB por frame en el camino de IA» (L4).** Refutado por 2,2×: ese número sale de medir `nearest` con `cell_size=12,0`, la configuración que `gameplay.py:275-283` documenta como el defecto que hacía escalar el slice superlinealmente. Con la configuración real, el **frame completo** del slice a 5.000 agentes asigna 205.904 B de pico. El argumento correcto —que L4 no hizo— es que los 165.488 B del rebuild son el **80,4 %** de todo lo que asigna hoy un frame.

**R8 — «El instrumento del criterio A es media jornada» (L3).** Refutado ejecutando: ~15 líneas fuera del motor, cero cambios en `engine.py`. Ver C9.

**R9 — «El p99 de pared de la 6b (18,9–42,4 ms) queda confirmado en magnitud» (L3).** Refutado: el p99 del refutador sobre 6.000 frames es 20,94 / 25,59 / 21,29 ms. El extremo superior de la hipótesis de la 6b **no se reproduce**; la hipótesis queda **abierta**, no confirmada.

---

## Las cuatro decisiones de §4, resueltas

### 4.1 ¿Dónde vive la rejilla? — **RESUELTA: bajar a L2, con dos instancias separadas**

L4 ejecutó la mudanza sobre una **copia** del árbol: 6 ficheros, **+14/−8 líneas**, `268 passed` → `269 passed` (el +1 es su propio test de capas nuevo, que pasa: `engine.spatial` no arrastra nada de L3), 2 errores de ruff auto-corregibles, y coste de rendimiento **cero medido** (cociente L2/L3 p50 = 0,990 con control nulo 0,997, salida bit a bit idéntica verificada antes de cronometrar). La frase de §4.1 «es también lo que rompe imports existentes» está **refutada por medición**: solo hay tres sitios que importan `SpatialGrid`.

Lo que la decisión sí trae y el diseño no contabiliza: **crear `engine.spatial` y enmendar la tabla de capas de `docs/01-ARQUITECTURA.md` §5 y el grafo de §2**, porque L2 no tiene hoy entrada para estructuras espaciales. Sin esa enmienda el test de capas defendería un contrato que la arquitectura no declara.

Y por C5: **dos instancias, nunca una**. No hay ahorro de ejecución que preservar; lo que se reutiliza es la clase y el patrón, no el índice.

### 4.2 ¿Cómo se generan los pares? — **RESUELTA, y el riesgo estaba mal enunciado**

Se vectoriza (C3, verificado por L1, su refutador y yo). La prescripción, con todo medido:

- **Expansión por agente**, O(n), nunca por celda: L1 midió el factor entre las dos formulaciones en 0,053× (n=2.000) a 0,548× (n=20.000).
- **`cell_size = diámetro de contacto`**, no menor: con celda 0,75 o 0,50 el vecindario pierde pares y el residuo mesetea en 0,38–0,51 invariante al número de pasadas (refutador de L5). El tamaño de celda es un parámetro **declarado** de la fase, igual que `OBJETIVOS_POR_CELDA` en el slice.
- **Medio vecindario** (4 offsets + celda propia) por encima de ~5.000 agentes, **3×3 con filtro `i<j`** por debajo: L1 midió 0,64–0,69× a favor de media rejilla a 20.000 y la inversión a 1,86× en contra a 2.000. Mi banco confirma que las dos dan la misma lista canonizada en 12 escenas.
- **Filtro `i<j` obligatorio**: cuesta 3–14 % y divide por 2,54 el trabajo de la narrow phase.
- El objetivo se enuncia como «**sin bucle proporcional a las celdas ocupadas**», no «sin un bucle por celda»: L1 midió que un bucle acotado por la profundidad máxima **gana** a la formulación sin bucle alguno (0,39–0,81×), incluso con `k_max = 749`.
- **La cota se evalúa sobre el total de conteos antes de expandir** (C3): exacta, gratuita, y hace ejecutable el criterio E tal como está escrito.

### 4.3 ¿Rejilla o sweep-and-prune? — **RESUELTA a favor de la rejilla, pero por UNA sola lente**

L2 midió las dos en numpy vectorizado (SAP **también** se vectoriza con `searchsorted`+`repeat`/`cumsum`, así que ese riesgo cae), con salida verificada idéntica antes de cronometrar y control nulo 0,92–1,07 en los nueve escenarios. Cociente del frame completo rejilla/SAP: **0,200 (homogénea 5.000), 0,089 (homogénea 20.000), 0,500 (apelotonada 5.000), 0,031 (anisótropa 5.000)**. A 2.000 homogéneos los rangos se solapan (p90 = 1,386) y **el criterio C prohíbe declarar ganadora ahí**. SAP tiene además un modo de fallo que no es «degrada» sino «no ejecutable»: 89.114.778 candidatos a 20.000 agentes en banda, 57,8× los de la rejilla.

Dos precauciones que el panel debe escribir. La primera, metodológica y contraintuitiva: **la comparación se hace sobre mantenimiento + emparejamiento juntos**, porque el mantenimiento aislado da la respuesta contraria (SAP mantiene su índice 1,43–1,70× más barato). Medir solo el mantenimiento habría elegido SAP. La segunda, de honestidad del panel: **nadie reprodujo esta lente**. Su refutador no llegó a estos hallazgos y yo tampoco los re-ejecuté. La decisión es sólida por el tamaño de los cocientes y por el argumento estructural, pero el criterio C obliga a rehacer el pareado en la implementación, no a heredarlo de aquí.

### 4.4 ¿Cuántas pasadas? — **RESUELTA PARCIALMENTE: 3 a la densidad de régimen; NO resuelta para el apelotonamiento**

A densidad de régimen del slice, **3 pasadas** son el codo de la curva: el refutador de L5 midió peor frame 0,068–0,092 del diámetro con 3, 0,034–0,072 con 5 y 0,033–0,065 con 8, o sea que a partir de 3 la mejora del peor frame se agota. El coste es **lineal exacto** en el número de pasadas (cocientes 1,00/1,99/3,01/4,97/8,01) y 3 pasadas cuestan 0,32–0,33 ms a n=3.000 en régimen. Con **corte temprano** (`if not (pen > 0).any(): break`) los frames tranquilos ahorran 19–48 %.

Lo que el panel **no** puede resolver: cuántas pasadas hacen falta en el apelotonamiento. La evidencia dice que la pregunta está mal planteada. El hallazgo 6 de L5 lo mide: en un montón denso la relajación no converge con pasadas sino con **frames** —20 pasadas dejan 89 % de penetración donde 300 frames dejan 8 %—, porque Jacobi transporta agentes hacia fuera a razón de medio solape por pasada y el número necesario escala con el **radio del montón en diámetros**. Mi propia corrida lo corrobora desde el otro lado: a 2,2× la densidad del banco de L5, 3 pasadas dejan 0,4432 de peor frame (C4). **El residuo alto en el montón es el comportamiento correcto, no un fallo**, y el criterio D no puede exigir la misma tolerancia ahí.

Contrapartida buena y medida: la separación posicional es **disipativa** —`sum(v²)` cae de 2,379 a 0,000227 en 300 frames, y el caso simétrico exacto da desplazamiento 0,000000 sin jitter—, así que el riesgo de «explosión de energía» que justificaría impulsos con restitución no existe y §3 hace bien en descartarlos.

---

## Enmiendas al documento

### E1 — §2 y §7: la escala y el eje del presupuesto `[C1, C2]`

**Dice:** «Es decir: **quedan entre 0,6 y 1,2 ms para toda la física**, a las escalas donde el slice cumple. Ese es el riesgo estructural de esta fase y lo que existe para tensionar. No se resuelve pidiendo más presupuesto: o cabe, o se declara a qué escala deja de caber.»

**Debe decir:** «Es decir: **quedan entre 0,6 y 1,2 ms para toda la física** sobre las medianas, a las escalas donde el slice cumple. El panel de diseño midió la física completa —rebuild + pares + narrow phase + 3 pasadas— pareada intra-proceso contra un `engine.step()` real y anclada a esta tabla, y **declara la escala aquí, antes de implementar**:

| régimen | agentes | pares/frame | física p50 anclada | disponible | ¿cabe? |
|---|---|---|---|---|---|
| permanente | 2.000 | 851 | 0,89 ms (p10/p90 0,46/3,38) | 1,17 ms | **sí, marginal** |
| permanente | 3.000 | 1.669 | 1,45 ms (0,68/3,75) | 0,71 ms | no, 2,0× |
| permanente | 5.000 | 3.789 | 1,98 ms (0,93/3,85) | 0,88 ms | no, 2,2× |
| apelotonado | 2.000 | 19.404 | 4,30 ms (1,58/15,96) | 1,17 ms | **no, 3,7×** |

**El presupuesto no es función del número de agentes sino de la carga de pares por frame**: a igual n, el apelotonamiento multiplica los pares por 22,8 y el coste por 4,8. Por tanto el umbral del criterio B se declara **sobre pares por frame**, no sobre agentes, y la escala soportada de v1 es **2.000 agentes en régimen permanente**. En régimen de apelotonamiento la física no cabe a ninguna escala medida, y eso es un resultado publicado, no un defecto oculto: v1 lo declara y la mitigación es la cota del criterio E, no más presupuesto.»

Y en §7, sustituir el primer riesgo: **«La generación de pares no se vectoriza»** → **«La generación de pares sí se vectoriza —el panel lo verificó contra fuerza bruta O(n²) en 12 escenas—, y el riesgo real es el contrario: se vectoriza y aun así el coste de la física completa excede el residuo por encima de 2.000 agentes y en todo régimen de apelotonamiento.»**

### E2 — §4.2: la prescripción de la generación de pares `[C3, 4.2]`

**Dice:** «El camino propuesto es el que ya funcionó en `nearest`: ordenar por celda con `lexsort`, obtener los inicios con `cumsum`, y expandir los pares dentro de cada celda con `repeat` sobre los conteos.»

**Debe decir:** «El camino, prescrito y medido por el panel: ordenar por celda, inicios con `cumsum`, y **expandir por agente, no por celda** — la expansión por celda recorre `n_celdas` en cada offset y cuesta entre 1,8× y 19× más. El objetivo no es «sin un bucle por celda» sino **sin bucle proporcional a las celdas ocupadas**: un bucle acotado por la ocupación máxima es legítimo y de hecho es el más rápido (0,39–0,81× contra la formulación sin bucle alguno). Se declaran como parámetros de la fase: **`cell_size` = diámetro de contacto** —con celda menor el vecindario pierde pares y el residuo mesetea en 0,38–0,51 haga las pasadas que haga—, **medio vecindario** (4 offsets + celda propia) por encima de 5.000 agentes y **3×3 con filtro `i<j`** por debajo, y el **filtro `i<j` obligatorio** (cuesta 3–14 %, divide por 2,54 el trabajo de la narrow phase). **La cota de pares se evalúa sobre el total de conteos —intra-celda más vecinos— antes de expandir nada**: es exacta, son dos `bincount` ya calculados, y verificada contra el número materializado en 12 escenas y 5 escalas. Una cota evaluada solo sobre `sum C(k,2)` intra-celda ve el 13 % de los pares bajo estampida y deja pasar la explosión. La acumulación del desplazamiento se hace con dos `np.bincount(..., minlength=n)` **por eje**; si se usa `np.add.at` es obligatorio que sea 1-D y con identidad exacta de dtype entre destino y pesos: mezclar destino float32 con pesos float64 cuesta de 9× a 41× y la forma `(n,2)` de golpe de 2× a 9×.»

### E3 — §4.1: cerrar la decisión `[4.1, C5, C6]`

**Dice:** «**Bajarla es lo que parece correcto y es también lo que rompe imports existentes**: hay que decidirlo con el coste de la mudanza sobre la mesa, no por elegancia.»

**Debe decir:** «**Decidido: baja a L2 como `engine.spatial`.** La mudanza se ejecutó sobre una copia del árbol durante el panel: 6 ficheros, +14/−8 líneas, cero tests rotos, y coste de rendimiento cero medido pareado con salida bit-idéntica. No rompe imports: solo tres sitios importan `SpatialGrid`. La fase contabiliza dos partidas que la mudanza sí trae y que no son elegancia: **enmendar la tabla de capas de `docs/01-ARQUITECTURA.md` §5 y el grafo de §2**, que hoy no tienen entrada para estructuras espaciales, y **un test de capas para el paquete nuevo** (L2 no importa L3), ocho líneas. **Física e IA usan dos instancias separadas y está prohibido compartirlas**: indexan cosas distintas (agentes contra recursos), con celda distinta (diámetro contra ~9,8) y cadencia distinta (cada frame contra 1 de cada 8). No hay ahorro de ejecución que preservar —el rebuild de la física es 100 % aditivo— y compartir instancia con conteos coincidentes hace que `nearest` devuelva el objetivo equivocado **en silencio**, sin excepción y sin `-1`. Al bajarla se sustituye `np.argsort(kind="stable")` por un `ndarray.sort()` in-place sobre clave combinada: salida bit a bit idéntica verificada, 1,3–2,2× más rápido y 3,7–7,2× menos pico de asignación.»

### E4 — §4.3: cerrar la decisión con su salvedad `[4.3]`

**Dice:** «Con radio uniforme y densidad razonablemente homogénea, la rejilla debería ganar. Pero «debería» no es un número. Se mide pareado, y si sweep-and-prune gana, se usa sweep-and-prune.»

**Debe decir:** «**Decidido: rejilla uniforme con `cell_size` = diámetro.** El panel midió las dos vectorizadas —sweep-and-prune **también** se vectoriza con `searchsorted` + `repeat`/`cumsum`, así que ese riesgo no existe— con salida verificada idéntica y control nulo 0,92–1,07 en nueve escenarios: la rejilla gana por 2,0–11,3× a las escalas del slice y hasta 32× en el caso anisótropo, y SAP no es lento sino **inejecutable** cuando la población se extiende perpendicular al eje de barrido (89.114.778 candidatos a 20.000 agentes en banda, 57,8× los de la rejilla). **A 2.000 agentes homogéneos los rangos se solapan (p90 = 1,386) y no se declara ganadora ahí**, como exige el criterio C. La comparación se hace sobre **mantenimiento + emparejamiento juntos**: el mantenimiento aislado da la respuesta contraria (SAP 1,43–1,70× más barato de mantener) y medirlo solo habría elegido SAP. El criterio C se sigue ejecutando en la implementación: la decisión del panel viene de una sola lente y no fue reproducida.»

### E5 — §4.4: pasadas contra densidad declarada `[4.4, C4, R2]`

**Dice:** «Una pasada deja solapamientos residuales; tres cuestan tres veces. El número sale de medir el residuo, no de elegirlo.»

**Debe decir:** «**Decidido: 3 pasadas con corte temprano, a la densidad de régimen declarada.** El coste es lineal exacto en el número de pasadas (cocientes medidos 1,00/1,99/3,01/4,97/8,01) y a partir de 3 la mejora del peor frame se agota: 0,068–0,092 del diámetro con 3, 0,034–0,072 con 5, 0,033–0,065 con 8. El corte temprano (`if not (pen > 0).any(): break`) ahorra 19–48 % en los frames tranquilos y es obligatorio. **El número de pasadas no es universal: es válido a una densidad declarada.** A 2,2× la densidad de régimen, 3 pasadas dejan 0,443 de peor frame. Y en un montón denso la relajación **no converge con pasadas sino con frames**: 20 pasadas dejan 89 % de penetración donde 300 frames dejan 8 %, porque Jacobi transporta a razón de medio solape por pasada y el número necesario escala con el radio del montón en diámetros. El residuo alto en el montón es el comportamiento **correcto** y el criterio D lo excluye explícitamente (E6). Como contrapartida medida: la separación posicional es **disipativa** —`sum(v²)` cae tres órdenes de magnitud en 300 frames y el caso simétrico exacto no vibra—, así que no necesita amortiguación ni límite de velocidad y §3 hace bien en descartar los impulsos con restitución.»

### E6 — Criterio D: las cuatro guardas `[C4]` — **obligatoria, el criterio no puede fallar sin ellas**

**Dice:** «**D** | Corrección: los agentes dejan de solaparse | queda algún par con penetración > tolerancia declarada al final de cualquier frame de la corrida, medido **sobre la corrida entera y no al final**»

**Debe decir:** «**D** | Corrección: los agentes dejan de solaparse | sobre los frames ≥ *warmup* de la corrida entera, falla si: **(1)** la penetración máxima al final de algún frame supera la tolerancia declarada, expresada como **fracción del diámetro** y a la **densidad declarada** —el régimen de apelotonamiento se mide aparte, en *frames hasta disolver*, no en penetración instantánea—; **o (2)** la mediana de pares resueltos por frame es **0**; **o (3)** algún agente termina fuera del AABB del mundo; **o (4)** el desplazamiento máximo por frame supera la cota declarada. Los cuatro se publican por separado. El verificador es el **barato** —reutilizar la lista de pares del frame y recalcular distancias, 2,4–9,5 % del paso— y no el honesto, que duplica el frame y por tanto alguien lo apagará; los dos coincidieron en 180/180 frames con subestimación 0,00000, y la equivalencia vale solo mientras `cell_size` ≥ diámetro y el desplazamiento por pasada ≤ radio.»

**Razón, no negociable:** el criterio actual, ejecutado literalmente, **lo pasa una física que teletransporta a los 2.000 agentes 620 m fuera de un mundo de ±60 m resolviendo cero pares**. Las guardas (2) y (3) son las que lo cazan; sin ellas D no puede fallar, y §5 dice que eso lo invalida.

### E7 — Criterio F: techo en bytes y medición por frame `[L6-3, C6, R7]` — **obligatoria**

**Dice:** «**F** | Cero asignación por frame | `tracemalloc` mide crecimiento del **pico**, no neto, y sube por encima del techo declarado»

**Debe decir:** «**F** | Asignación por frame bajo techo declarado | se mide `tracemalloc.reset_peak()` **dentro del bucle, una vez por frame**, y se publica el pico por frame p50/p90/máx sobre ≥ 200 frames, con el **neto** al lado (es lo único que caza una fuga retenida). El techo se deriva del control nulo —un frame con la física sustituida por `pass`— y se declara **después** de fijar `cell_size`, porque la asignación crece con el número de celdas (×6,9 entre celda gruesa y fina) aunque el tiempo apenas se mueva. Falla si no se publican las dos lecturas, si el techo no sale del nulo, o si el p90 por frame cruza el techo. **El crecimiento del pico sobre la corrida entera no es una medida válida: es invariante en el número de frames** — 48.552 B tanto para 1 frame como para 10.000 que asignan 480 MB de verdad.»

**Razón:** «cero asignación» es inalcanzable con listas de pares de tamaño variable, y el instrumento que el texto actual describe no detecta lo que el criterio quiere detectar. Referencia dimensional medida: el frame completo del slice a 5.000 agentes asigna hoy 205.904 B de pico, de los que el `rebuild` de la física sería el 80,4 % con `argsort` estable y el 22 % con el rebuild in-place de E3.

### E8 — Criterio E: dimensionar la cota contra la carga medida `[R3, C3]`

**Dice:** «**E** | La cota de pares tiene fallback contable y **no absorbente** | se alcanza la cota y no se publica; **o** un agente que la alcanza queda sin resolver dos frames seguidos»

**Debe decir:** «**E** | La cota de pares tiene fallback contable y **no absorbente** | se alcanza la cota y no se publica; **o** un agente que la alcanza queda sin resolver dos frames seguidos. **La cota se dimensiona contra la carga medida (p90 de pares candidatos por frame), no contra un número redondo**, y se evalúa sobre el total de conteos **antes de expandir** (§4.2). La política de descarte es aleatoria sin reemplazo o rotatoria, **nunca «los primeros N»**: medido, la absorbente da racha máxima 7 contra 1 con cota holgada y 74 contra 17 con cota apretada. Se publica además, como instrumento junto al umbral y no en su lugar, la **racha máxima** y el histograma de racha por agente (el contador cuesta 18 µs por frame a n=3.000), y un **umbral de pico de memoria**: bajo convergencia sobre el almacén se midieron 48.336.973 pares y 1.108,6 MiB de pico en un solo frame, que es un fallo distinto y peor que pasarse de tiempo.»

**Razón:** el umbral de dos frames **sí es alcanzable** —lo alegado en contra se cayó por un factor 12–54× al reproducirlo— y el criterio distingue absorbente de no absorbente exactamente donde importa. Lo que faltaba no era el criterio, era decir contra qué se dimensiona la cota.

### E9 — Criterio A: atribución con dispersión, guardián, y holgura `[C8, C9]`

**Dice:** «**A** | **Línea base del reloj de pared** … | no se publica *present-to-present* p50/p99 con su dispersión sobre ≥3 corridas, `acquire_wait_ms` y `present_wait_ms`; **o** no se resuelve la hipótesis de la revisión (18,9–42,4 ms) confirmándola o refutándola con número»

**Debe decir:** «**A** | **Línea base del reloj de pared**, publicada antes de tocar nada | no se publica *present-to-present* p50/p99 con su dispersión sobre ≥3 corridas en procesos frescos, con `acquire_wait_ms`, `submit_wait_ms` y `present_wait_ms`, **con la atribución esperas/CPU y su dispersión entre corridas**, y con la **holgura de esperas p50** de cada corrida; **o** se hereda esa atribución como constante para derivar el presupuesto —está medida entre 5,4 % y 73,4 % sobre el mismo binario y la misma escena, un rango de 13,6×, porque **la espera es el residuo elástico del periodo de vsync y depende de cuánta CPU coma el frame, no de la plataforma**—; **o** la corrida tiene `frames_sin_present > 0`: un frame en que `begin_frame()` devuelve `None` congela `last_frame_stats` y el banco publica esperas de 11,85 ms dentro de frames de 4,90 ms de pared sin que nada proteste. La guarda es `stats.draws > 0` más el contador de frames descartados. `dt` va fijo también en la línea base. La descomposición exacta de la espera **queda abierta y se declara**: hoy solo se puede medir con vsync puesto, porque `WindowConfig.vsync` no lo lee nadie y `_wgpu.py:567` configura la superficie sin `present_mode`. El instrumento no exige tocar el motor: se lee `engine.gfx.last_frame_stats` desde el bucle, ~15 líneas, con precedente en `examples/instanced_cubes.py:286`.»

**Sobre la hipótesis de la 6b:** el panel la deja **abierta**, no confirmada. Un banco midió p99 de 27,96–43,11 ms y otro 20,94–25,59 ms sobre la misma máquina y el mismo binario. §1 debe decir que sigue abierta.

### E10 — Criterio H: los contadores de física `[C4, L6-5]`

**Dice:** «**H** | El slice lo usa y se ve | `games/colonia` no consume la física, o la consume y el número de agentes sostenible no se re-publica con el coste añadido»

**Debe decir:** «**H** | El slice lo usa y se ve | `games/colonia` no consume la física; **o** el JSON del arnés no publica `pares_candidatos_total`, `pares_resueltos_total`, `penetracion_max_frame` y `frames_con_penetracion_sobre_tolerancia`; **o** `pares_resueltos_total == 0`; **o** el número de agentes sostenible no se re-publica con el coste añadido, medido pareado física-ON contra física-OFF. Estos contadores son el `draws_total` de esta fase: sin ellos una física no-op pasa H y B a la vez, y el propio `__main__.py` lleva escrito en un comentario que el ataque 5 de la instalación «pasaba 3 de 3 con `render` convertido en no-op porque no existía este número».»

**No es alcance nuevo:** son los mismos contadores que el criterio B necesita para el pareado ON/OFF y que el criterio D necesita para su guarda (2). Es un trabajo, no tres.

### E11 — §1: retirar la reutilización que no existe `[C5]`

**Dice:** «la Fase 6 ya construyó media broad phase sin llamarla así.»

**Debe decir:** «la Fase 6 dejó **el patrón**, no la broad phase: `SpatialGrid.nearest` está escrito con `repeat`/`cumsum`/`lexsort`, que es exactamente lo que hace falta para generar pares sin bucle por celda, y ese patrón ya demostró aquí que funciona (bajó `nearest` de 5,07 a 2,29 ms con salida bit-idéntica). Lo que **no** se reutiliza es nada en tiempo de ejecución: la rejilla del slice indexa recursos con celda ~9,8 y se reconstruye 1 de cada 8 frames; la física necesita agentes, con celda igual al diámetro, reconstruida cada frame. El rebuild de la física es 100 % aditivo al frame.»

### E12 — Criterio B: pareado ON/OFF, no resta `[C1, C2, L6-2]`

**Dice:** «**B** | La física cabe en lo que queda del presupuesto | la mediana de `physics_ms` supera **(por medir)** ms a la escala declarada, **o** `sim` total pasa de 3,0 ms sobre la mediana con máquina fría»

**Debe decir:** «**B** | La física cabe en lo que queda del presupuesto | el sobrecoste de la física, medido **pareado intra-proceso** (física-ON contra física-OFF, alternando muestra a muestra con inversión del orden intra-par, con su control nulo ON-vs-ON publicado), supera **(por medir)** ms **a la carga de pares por frame declarada** (§2), **o** `sim` total pasa de 3,0 ms sobre la mediana con máquina fría, **o** el control nulo no aterriza en 1,00 ± 0,10, **o** el sobrecoste medido no separa sus rangos del nulo. **El presupuesto no se deriva restando de la tabla de 6b**: esa tabla no resuelve entre 2.000 y 5.000 y su propio informe lo declara —el salto 3.000→4.000 (+0,127 ms) está por debajo del ruido del control nulo de esa misma serie (0,279 ms de ancho), y de 4.000 a 5.000 el coste *baja*. Sobre los rangos publicados el residuo va de 0,28 a 1,21 ms, y el extremo inferior es 1,01× el ruido del aparato que produjo la tabla.»

### Enmiendas **RECHAZADAS**

| # | Enmienda | Lente | Por qué se rechaza |
|---|---|---|---|
| X1 | «Colisionar solo un subconjunto por frame (rebanadas, como `decidir` con S=8)» | L1 | **Alcance nuevo y semánticamente roto.** Rebanar decisión es barato porque un agente que no reelige sigue yendo a algún sitio; rebanar colisión no lo es: **un par sin resolver se atraviesa**, que es el defecto exacto que la fase existe para arreglar. Y no lo paga ningún recorte. |
| X2 | «Reescribir §4.2 y re-derivar el criterio B antes de implementar porque los pares cuestan 11,9 ms» | L1 | El coste no existe: era una formulación por celda. Ver R1. Lo que sí entra es la prescripción de E2. |
| X3 | «Reescribir D en D1/D2 porque con tolerancia cero no puede pasar» | L5 | **Premisa falsa por lectura del propio texto**: el criterio dice «tolerancia declarada». Ver R2. Lo que entra de D es E6, por otra razón (no puede *fallar*). |
| X4 | «Reescribir E sobre la racha máxima, con el umbral fijado contra la cota que L1/L2 acabe eligiendo» | L5 | Un criterio cuyo umbral depende de un parámetro que se fija después es justo lo que §5 llama **un criterio que no puede fallar**. La racha máxima entra como instrumento junto al umbral (E8), no en su lugar. |
| X5 | «Declarar que la escala máxima soportada es 2.000 agentes **por el coste del rebuild**» | L4 | El rebuild no lo justifica: cold-normalizado son 0,22–0,26 ms a 2.000, y 0,15 con el rebuild in-place. **La conclusión de escala entra igualmente (E1) pero por la física completa y la densidad, no por el rebuild.** Corregir la razón importa: si se implementa contra la razón equivocada se optimiza el sitio equivocado. |
| X6 | «Contabilizar media jornada para ampliar `FramePhaseStats` como precondición del criterio A» | L3 | Refutado ejecutando: ~15 líneas fuera del motor, cero cambios en `engine.py`. Ampliar `FramePhaseStats` es higiene deseable, no precondición; venderlo como bloqueante infla la fase. Ver R8/C9. |
| X7 | «El criterio B debe partirse en un umbral de pared con fallo en escalón de 16,6 ms» | L3 | El escalón está refutado a nivel de frame: el 79 % de los frames cargados caen *entre* uno y dos periodos y el delta crece con el exceso. Lo que sobrevive —publicar la holgura p50— entra en E9. |
| X8 | «Cuatro corrupciones sembradas obligatorias en el criterio G» | L6 | **Aceptada solo en parte**, y por eso figura aquí: G se queda en «al menos dos», pero se añade una frase —«una corrupción cuyo cociente de separación contra la física sana sea < 2× en el estadístico que el criterio usa **no cuenta como cazada**»—, que es lo que resuelve el caso medido (el factor 0,5 perdido da 0,96× en el residuo p50 y solo se separa por el desplazamiento, que es la guarda (4) de E6). Elevar el mínimo a cuatro no lo paga ningún recorte. |
| X9 | «Prescribir una normal derivada de un hash de (i,j) para el caso de agentes exactamente coincidentes» | L5 | **Aplazada, no rechazada de fondo.** El punto fijo del solver es real y está ejecutado (10.610 pasadas, distancia 0,000000e+00). Pero la propia lente declara que con la regla literal de `mover` los pares coincidentes fueron **0 en 180 frames y en tres densidades**: el slice de hoy no lo dispara. Entra como una línea del criterio D —contar `pares con |d| < eps` como categoría propia, que cuesta una comparación— y **no** como prescripción de un mecanismo de desempate que nadie ha medido. |

---

## Lo que el panel NO cubrió

Esto no es cobertura, y decirlo es normativo.

**Recortes míos como sintetizador.** No re-ejecuté la lente de broadphase (§4.3): la decisión sobre sweep-and-prune descansa en **una sola lente sin refutar ni reproducir**, y por eso E4 obliga a rehacer el pareado del criterio C en la implementación. No re-ejecuté la lente de pared: C8 y C9 salen de la coincidencia entre L3 y su refutador, no de banco propio. No medí **colisión contra estáticos**, que §3 mete en v1 y que es el hueco más grande del panel entero (ver abajo). Mis pasadas de relajación son 3 en todo el ancla: no barrí el número de pasadas contra el presupuesto anclado. Mi aritmética es float64 y el motor usa float32 en posiciones. Fijé el radio de agente en R=0,5 porque el slice no lo declara en ningún sitio (solo existe `RADIO_LLEGADA=1,5`, que es otra cosa): **todos los conteos de pares del panel dependen de esa elección y crecen como R²**, y el diseño debe declarar el radio antes de implementar.

**Huecos que ninguna lente cubrió.** (1) **Colisión contra estáticos**: cero medición en las seis lentes. La aritmética cambia (un solo lado se mueve, empuje completo en vez de medio) y muy probablemente cambia la curva de residuo, porque un agente empujado contra un estático no tiene a dónde ir — y los estáticos son los montones, o sea justo donde ocurre el apelotonamiento de C2. (2) **Rebuild incremental** (mover solo los agentes que cruzan de celda), que es la salida obvia al coste del índice y que nadie midió. (3) **Máquina fría**: sigue sin existir una sola medición en frío en todo el proyecto. (4) **Gauss-Seidel o coloreado** contra Jacobi: nadie lo midió, así que no se puede afirmar que Jacobi sea la elección correcta, solo que tiene la curva publicada. (5) **Hot reload** con una rejilla de física como global de módulo. (6) El **arrastre de estado de módulo** de `gameplay.py` (`_turnos`, `_grid`, contadores de fallback sobreviven a `engine.close()`): dos corridas en el mismo proceso divergen con `max|dif| = 39,08` aunque el código sea idéntico, lo que **rompe el pareado del criterio C** si los dos brazos se montan sobre el slice en un solo proceso. El diseño debe prescribir que el pareado de C se haga sobre escenas sintéticas sin estado, o quitarle el estado de módulo a `gameplay.py`.

**Estado térmico.** Portátil i7-1065G7 de refrigeración pasiva (1.298 de 1.498 MHz al arrancar), Windows 10, CPython 3.14.6, numpy 2.5.1, BLAS fijado a 1 hilo, **todo headless**, con **seis jueces ejecutando en paralelo** sobre la misma CPU e iGPU durante todo el panel. La inflación está medida y es grande: el `sim` del motor salió entre 1,3× y 5,9× su p50 documentado según la lente y el momento, y a 2.000 agentes una lente midió el mismo slice entre 3,90 y 28,05 ms. Mis controles nulos física-contra-física aterrizaron en 0,993–1,003 en las escalas grandes (ese brazo mide), pero el nulo sim-contra-sim fue pobre a 2.000 (0,190/0,875/1,640) y ancho en todas las escalas: **el «cabe» de 2.000 agentes se lee como marginal, no como holgado**.

**Ningún absoluto de este panel es normativo.** Lo que vale son los cocientes pareados intra-proceso con su control nulo publicado, los hechos estructurales del código, y las verificaciones de salida. Los milisegundos anclados de E1 son cocientes multiplicados por la tabla de §2 y heredan toda su incertidumbre, que el propio informe 6b declara sin resolver entre 2.000 y 5.000. La línea base en frío del criterio A **sigue sin existir y hay que rehacerla en silencio**.

---

`git status --porcelain` → **vacío: el árbol quedó intacto.** Mis reproductores, todos bajo `C:\Users\PCP53\AppData\Local\Temp\claude\C--Users-PCP53-Documents-Motor\739e4198-39c3-48a8-9a65-47b16590b640\scratchpad\panel7\sintesis\`: `fisica.py` (rejilla con rebuild in-place, generador de pares por agente, separación por bincount), `verifica.py` (regla 5: media==3×3, cota previa exacta, fuerza bruta O(n²) en 12 escenas), `ancla.py` (pareado sim contra física completa, con `DENSO` para el régimen de apelotonamiento) y `criterioD.py` (saboteadores del criterio D).