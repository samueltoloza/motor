# Fase 7 — Física de colisión vectorizada: informe

**Estado: cerrada con dos criterios sin cumplir, declarados.** Diseño en
[fisica-v1.md](design/fisica-v1.md), panel en [fisica-v1-panel.md](design/fisica-v1-panel.md).

Los agentes de `games/colonia` ya no se atraviesan. La fase entrega
`engine.spatial` (L2) y `engine.physics` (L3), 46 tests nuevos, dos bancos, y la
respuesta que el diseño se obligaba a dar: **a qué escala cabe**.

La respuesta no es la que el panel estimó. **Son 1.000 agentes, no 2.000.**

## 1. Los criterios, uno a uno

| # | Criterio | Veredicto |
|---|---|---|
| **A** | Línea base del reloj de pared | **NO CUMPLIDO.** La línea base existe y su hallazgo principal es sólido, pero el guardián disparó: un brazo de tres perdió 681 frames sin presentar. La corrida hay que repetirla con la ventana en primer plano garantizado |
| **B** | La física cabe en el presupuesto | **NO CUMPLIDO por encima de 1.000 agentes**, y eso es el resultado publicado, no un fallo oculto (§3) |
| **C** | La broad phase se elige midiendo | **NO EJECUTADO.** Se heredó la decisión del panel (rejilla) sin rehacer el pareado contra sweep-and-prune, que es justo lo que el panel prohibió heredar. Deuda declarada (§6) |
| **D** | Los agentes dejan de solaparse | **CUMPLIDO** con las cuatro guardas, y con los tres saboteadores estructurales suspendidos (§4) |
| **E** | Cota con fallback no absorbente | **CUMPLIDO**, y con la política absorbente reproduciendo el modo de fallo de la Fase 6 al lado (§4.3) |
| **F** | Asignación por frame bajo techo | **CUMPLIDO con techo alto declarado**: 490 KB de pico por frame contra un nulo de 224 B. Es mucho y se dice (§5) |
| **G** | El instrumento nace con su sabotaje | **CUMPLIDO**, y encontró dos agujeros en el propio instrumento el primer día (§4.4) |
| **H** | El slice lo usa y se ve | **CUMPLIDO**, y de paso cazó una regresión que mataba la colonia (§4.5) |

## 2. Lo que se entrega

- **`engine.spatial` (L2)** — `SpatialGrid` bajó de `engine.ai`. 6 ficheros
  tocados, cero tests rotos, test de capas propio. El `rebuild` pasó a in-place
  sobre clave combinada, **verificado bit a bit idéntico** al `argsort` estable
  en 15 configuraciones de tamaño y celda. Se expone `celda_de_punto`, que es lo
  que permite que la física sea O(n) y no O(celdas).
- **`engine.physics` (L3)** — broad phase de medio vecindario con expansión por
  agente, narrow phase de círculos en XZ, separación posicional de 3 pasadas con
  corte temprano, colisión contra estáticos sobre índice dilatado, cota de pares
  no absorbente, y dos verificadores independientes.
- **`benchmarks/s15_pared.py`** — línea base del reloj de pared, con guardián.
- **`benchmarks/s16_fisica.py`** — la física contra sus criterios, con sabotaje.
- **46 tests** (315 en total, 50 saltados). Ruff limpio.

## 3. El presupuesto: la escala es 1.000 agentes

Medido **por descomposición dentro del frame real del slice** —no restando dos
corridas ruidosas, que es de donde venía la tabla que el panel declaró no
resuelta—. `sim OFF` es el slice sin el sistema de física; «disponible» es
3,0 − `sim OFF`.

| agentes | pares/frame | `sim` OFF | física p50 | disponible | ¿cabe? | `sim` ON |
|---|---|---|---|---|---|---|
| 750 | 271 | 1,032 | **1,044** | 1,968 | **sí** | 2,025 |
| 1.000 | 511 | 1,323 | **1,250** | 1,677 | **sí** | 2,527 |
| 1.500 | 1.089 | 2,307 | 1,655 | 0,693 | no, 2,4× | 3,329 |
| 2.000 | 1.733 | 2,086 | 1,708 | 0,914 | no, 1,9× | 3,235 |
| 3.000 | 3.135 | 2,727 | 2,759 | 0,273 | no, 10,1× | 5,483 |
| 5.000 | 7.070 | 5,205 | 5,050 | −2,205 | no | 8,969 |

**La escala soportada de v1 es 1.000 agentes en el slice.** A 1.000 la física
cabe y `sim` total se queda en 2,53 de los 3,0 de ECS; a 1.500 se pasa por 2,4×
y `sim` **ya rompe el presupuesto de ECS por sí solo**.

Dos advertencias sobre esta tabla, porque sin ellas miente:

1. **`sim OFF` no es monótono** (2,307 a 1.500 contra 2,086 a 2.000). Es la misma
   no-monotonía que el panel encontró en la tabla de la 6b y que la invalidaba
   como fuente de un presupuesto. El coste de la **física** sí es monótono en los
   pares (1,04 / 1,25 / 1,66 / 1,71 / 2,76 / 5,05), así que el ruido está en el
   denominador, no en el numerador. Por eso el límite se declara como
   **1.000–1.500 con la frontera borrosa**, y no como un número exacto.
2. **El slice apelotona.** A 2.000 agentes su carga real es de 1.733 pares/frame
   contra los 851 que el panel midió en una escena sintética uniforme: **2,0×**.
   Por eso la estimación del panel (0,89 ms, cabe marginalmente) salió optimista.
   El coste no es función de los agentes sino de los pares, y el panel tenía
   razón en eso — la que no era representativa era su escena.

## 4. Corrección

### 4.1 El residuo, y de dónde sale el «3 pasadas»

Peor frame **tras 90 de warmup** (el criterio dice «frames ≥ warmup»), en
fracción del diámetro. Tolerancia 0,02.

| régimen | n | 1 pasada | 2 | 3 | 5 | 8 |
|---|---|---|---|---|---|---|
| permanente | 2.000 | 0,0000 | 0,0000 | 0,0000 | 0,0000 | 0,0000 |
| permanente | 5.000 | 0,0000 | 0,0000 | 0,0000 | 0,0000 | 0,0000 |
| apelotonado | 2.000 | 0,2259 | 0,0526 | **0,0149** | 0,0013 | 0,0001 |
| apelotonado | 5.000 | 0,7151 | 0,4346 | 0,3147 | 0,1550 | 0,0556 |

**El «3» no se eligió: cruza la tolerancia exactamente ahí.** Con 2 pasadas el
residuo es 0,0526 (2,6× la tolerancia) y con 3 es 0,0149 (0,75×). En régimen
permanente basta 1 pasada; en apelotonamiento a 5.000 **no basta ninguna**, lo
que confirma con número lo que el panel dijo: en el montón se converge por
frames, no por pasadas.

Un defecto del banco que hay que contar porque casi publica lo contrario: la
primera versión no implementaba el warmup y medía el peor frame **incluyendo el
frame 0**, que trae el solape con que nace la escena. La curva mesetaba en 0,21
con 2, 3, 5 y 8 pasadas y parecía que el solver no convergía. Medía la condición
inicial.

### 4.2 La lista de pares es exacta

Contra fuerza bruta O(n²), en 7 escenas × 3 escalas (incluidas las patológicas:
todos en un borde, todos fuera de la rejilla, todos coincidentes, todos apilados
en un punto) y verificado también fuera de los tests en 12 escenas más:

- **cero contactos perdidos**,
- **cero pares duplicados**,
- **la cota previa coincide exactamente** con el número materializado, incluido
  el caso degenerado de 2.000 agentes en el mismo punto (1.999.000 pares).

Esto es lo que autoriza a usar el medio vecindario: cada par de celdas aparece
una sola vez y no hace falta filtrar `i<j` después.

### 4.3 La cota y su fallback

n=5.000, cota dimensionada contra la carga p90 medida, 180 frames:

| régimen | cota | política | frames con cota | racha máx | ¿viola E? | residuo final |
|---|---|---|---|---|---|---|
| permanente | p90 = 2.284 | **rotatoria** | 3 | **1** | **no** | 0,0000 |
| permanente | p90 = 2.284 | absorbente | 3 | 3 | sí | 0,0000 |
| permanente | mitad = 1.142 | rotatoria | 180 | 2 | sí | 0,0000 |
| permanente | mitad = 1.142 | absorbente | 180 | **180** | sí | **0,9387** |
| apelotonado | p90 = 52.259 | **rotatoria** | 5 | **1** | **no** | 0,1023 |
| apelotonado | p90 = 52.259 | absorbente | 5 | 5 | sí | 0,1002 |
| apelotonado | mitad = 26.129 | rotatoria | 31 | 3 | sí | 0,1109 |
| apelotonado | mitad = 26.129 | absorbente | 32 | **32** | sí | **1,0000** |

**Con la cota dimensionada a la carga, la política rotatoria pasa el criterio E
con racha máxima 1.** Y la absorbente reproduce el modo de fallo de la Fase 6 en
su forma pura: con la cota apretada deja a un agente sin atender **los 180 frames
de la corrida**, con residuo 0,9387 — o sea solapado casi el diámetro entero,
para siempre, sin que ningún invariante de conservación se entere.

La rotación va sobre la **identidad del agente**, no sobre su posición en la
lista: `orden` se reordena cada frame y una ventana indexada por posición no
acota la racha de nadie.

En el slice **la cota no se alcanzó nunca** y la racha máxima fue 0.

### 4.4 El sabotaje, y los dos agujeros que encontró en su propio instrumento

Cinco saboteadores contra la física sana (2.000 agentes, 60 frames):

| variante | residuo | residuo honesto | ¿coinciden? | pares resueltos | fuera del mundo |
|---|---|---|---|---|---|
| sana | 0,00001 | 0,00001 | sí | 13.473 | 0 |
| corrupción: permutación de pares | −0,00000 | 0,95478 | **no** | 96 | 0 |
| corrupción: factor 0,5 perdido | −0,00035 | −0,00035 | sí | 331 | 0 |
| estructural: no-op | 0,95478 | 0,95478 | sí | 0 | 0 |
| estructural: cero pares | 0,00000 | 0,95478 | **no** | 0 | 0 |
| estructural: teletransporte | 1,00000 | 1,00000 | sí | 0 | 4.000 |

Los cinco quedan cazados, pero **no por donde se esperaba**, y esa es la lección:

1. **El residuo no separa ninguna de las dos corrupciones sembradas.** Ni la
   permutación (que sale *mejor* que la sana) ni el factor perdido. Lo que las
   separa es `pares_resueltos`: **140×** y **41×**. El estadístico del criterio G
   tiene que ser ese, no el residuo — que es exactamente lo que el panel
   predijo para el factor 0,5 y que aquí se confirma también para la permutación.
2. **El verificador barato comparte camino con lo que verifica.** Con la broad
   phase forzada a cero pares, `penetracion_residual` publica 0,0 de penetración
   y cero pares sobre tolerancia: **la corrupción firma su propio certificado**.
   De ahí nació `penetracion_honesta`, que es fuerza bruta sobre una muestra y no
   comparte una línea de código con la broad phase. Su divergencia contra el
   barato es lo único que ve esos dos casos.

Es la tercera revisión consecutiva en que el defecto está en el aparato de medir
y no en el motor. Esta vez lo encontró el propio aparato, el primer día, que es
para lo que el criterio G existe.

### 4.5 El slice, y la regresión que casi pasa

`games/colonia` consume la física. Publicado en su JSON:
`fisica_pares_candidatos_total`, `fisica_pares_resueltos_total`,
`fisica_estaticos_resueltos_total`, `fisica_penetracion_max_frame`,
`fisica_frames_con_cota_alcanzada`, `fisica_racha_max_frames` y los percentiles
de `fisica_ms`.

| agentes | recolecciones ON | recolecciones OFF | conservación rota |
|---|---|---|---|
| 2.000 | 6.075 | 6.290 | 0 frames |
| 3.000 | 9.102 | 9.544 | 0 frames |
| 5.000 | 15.060 | 15.598 | 0 frames |

La caída del 3–4 % es lo esperable: los agentes ahora se estorban.

**Y aquí la fase estuvo a punto de entregar una colonia muerta.** Con el radio de
montón que puse a ojo (1,2), la física separaba al agente a 1,7 del centro
mientras `recolectar` exige estar dentro de `RADIO_LLEGADA = 1,5`: recolectar se
volvía **geométricamente imposible** y las recolecciones caían de **6.290 a 4**,
con la conservación intacta y sin ninguna excepción. Es el modo de fallo que este
proyecto ya conoce —conservación intacta, colonia muerta— y lo cazó el contador
de progreso, no el invariante.

El radio correcto es **0,5**, y no es una elección: es el semilado del cubo que
el shader dibuja (`instanced.py:94` escala el cubo de ±1 por 0,5), igual que el
del agente. Hay ahora un `assert` que ata `RADIO_AGENTE + RADIO_MONTON <
RADIO_LLEGADA`, porque el acoplamiento no es evidente y volvería a morderse.

## 5. Asignación por frame (criterio F)

`tracemalloc.reset_peak()` **dentro del bucle**, 200 frames, con el neto al lado:

| régimen | n | pico p50 | pico p90 | pico máx | neto/200 frames | nulo |
|---|---|---|---|---|---|---|
| permanente | 2.000 | 490.408 B | 493.691 B | 494.328 B | 9.080 B | 224 B |
| permanente | 5.000 | 522.659 B | 525.942 B | 526.579 B | 5.331 B | 224 B |
| apelotonado | 2.000 | 486.659 B | 489.942 B | 490.579 B | 5.331 B | 224 B |
| apelotonado | 5.000 | 730.401 B | 1.010.002 B | 1.825.350 B | 5.331 B | 224 B |

**El techo declarado es 1 MB por frame en régimen y 2 MB en apelotonamiento**, y
es alto: ~490 KB contra un nulo de 224 B. El neto es plano (5–9 KB sobre 200
frames), así que **no hay fuga**: es tránsito, no acumulación.

De dónde sale: los `repeat`/`cumsum`/`concatenate` de la expansión de pares
asignan proporcionalmente a los pares. **El camino de reducción está claro y no
se tomó**: preasignar los buffers de pares a la cota y expandir dentro de ellos.
Queda como deuda con su número al lado, no como algo que nadie miró.

El `rebuild` sí quedó limpio: el test verifica que su pico por frame no crece
tras el primer calentamiento.

## 6. El reloj de pared (criterio A) — el hallazgo sobrevive, la corrida no

3 corridas en procesos frescos, 1.200 frames cada una, `dt` fijo, iGPU Intel Iris
Plus. Inyectando CPU en escalones sobre la misma escena:

| CPU inyectada | CPU p50 | esperas p50 | **p2p p50** | p2p p99 | fracción de espera |
|---|---|---|---|---|---|
| 0 ms | 1,38 | 14,70 | **16,61** | 31,51 (19,53–38,21) | 0,891 |
| 2 ms | 3,24 | 12,74 | **16,64** | 20,38 | 0,772 |
| 5 ms | 6,23 | 12,28 | **16,63** | 20,90 | 0,742 |
| 9 ms | 10,18 | 9,06 | **16,58** | 26,03 | 0,543 |
| 13 ms | 13,89 | 0,34 | **16,84** | 32,10 | 0,018 |

**Doce milisegundos y medio de CPU adicional mueven la pared 0,23 ms.** La espera
es el residuo elástico del período de vsync, exactamente como el panel dijo, y
aquí está medido de punta a punta. La **atribución esperas/CPU varía 51,5×**
sobre el mismo binario y la misma escena: heredarla como constante para derivar
un presupuesto es un error de método, y ahora está demostrado y no solo
argumentado.

**Sobre la hipótesis de la 6b (p99 de 18,9 a 42,4 ms):** se confirma en magnitud.
El p99 medido va de 19,25 a 47,20 ms contra 16,6 de presupuesto. Pero **no está
dominada por CPU**: con la CPU en reposo, 14,70 de los 16,61 ms son espera. La
cola de pared es de la plataforma, no del motor.

**Por qué el criterio A no se da por cumplido.** El guardián disparó: un brazo de
tres (9 ms inyectados) perdió **681 frames que no presentaron**. Y en un
diagnóstico aparte, con la ventana sin foco, `begin_frame()` devolvió `None` en
el **27,7 %** de los frames — con `tables == 0` confirmando que las features ni
se llaman y `last_frame_stats` congelándose. Una línea base normativa necesita
una ventana en primer plano garantizada durante veinte minutos, y eso no se pudo
garantizar aquí. Los números de arriba son informativos; **no son normativos**.

Vale la pena decir lo que esto implica hacia atrás: **seis fases midieron el
frame sin este contador**. No se sabe cuántos de sus frames presentaron.

## 7. Deuda declarada

1. **Criterio C sin ejecutar.** La rejilla se eligió heredando el panel. El
   pareado contra sweep-and-prune sigue sin rehacerse, y el panel dijo
   explícitamente que no se heredara: su decisión venía de una sola lente sin
   reproducir.
2. **Criterio A sin cerrar**, por lo de §6.
3. **490 KB de pico por frame** (§5), con el camino de reducción identificado.
4. **La colisión contra estáticos no tiene curva de residuo propia.** Se
   implementó y se midió su coste, pero su convergencia no se barrió contra el
   número de pasadas como la de agente-agente.
5. **Máquina fría:** sigue sin existir una sola medición en frío en el proyecto.
6. **Gauss-Seidel o coloreado contra Jacobi:** sin medir.
7. **Rebuild incremental** (mover solo quien cruza de celda): sin medir.
8. **El estado de módulo de `gameplay.py`** sigue ahí y sigue rompiendo el
   pareado intra-proceso sobre el slice. Los bancos de esta fase lo esquivan con
   una escena propia sin estado (`benchmarks/_escena_pared.py`), que es un rodeo,
   no un arreglo.
9. **`RhiGridDesincronizada`** conserva un nombre equivocado —no tiene nada que
   ver con la RHI— en un módulo que ya no está donde nació.

## 8. Los tres errores propios que las mediciones cazaron

Se listan porque el patrón importa más que los errores: **los tres eran
invisibles al razonamiento y evidentes a la primera medición.**

1. **Estáticos por fuerza bruta densa.** Escribí «los estáticos son decenas, no
   miles» en un comentario. En el slice son 800 contra 2.000 agentes: 1,6 M de
   entradas materializadas por frame y `sim` en **38,3 ms**. Con rejilla e índice
   dilatado, **1,5 ms** — 25× menos, con los tres contadores idénticos.
2. **`id()` como firma de invalidación.** El llamante natural pasa una vista
   nueva cada frame (`montones[:, ::2]`), así que la firma cambiaba siempre y el
   índice se recalculaba siempre: **2,6 → 12,6 ms**, cinco veces peor por una
   optimización. Una invalidación que el llamante no controla no funciona; ahora
   es API explícita (`set_estaticos`).
3. **El radio del montón a ojo**, §4.5.

Y uno que cazó el motor a mí: el test de frontera motor/juego rechazó que
`gameplay` tocara `_est_gen`. Tenía razón; de ahí salió `tiene_estaticos`.

---

*Entorno: portátil i7-1065G7 de refrigeración pasiva, Windows 10, CPython 3.14.6,
numpy 2.5.1, iGPU Intel Iris Plus. CPU medida siempre headless salvo §6. Ningún
absoluto de este informe es normativo por sí solo; lo son los cocientes pareados
con su control nulo publicado, las verificaciones de salida y los hechos
estructurales.*
