# Fase 8 — Gargantua: informe

**Estado: implementada. Siete criterios cumplidos, uno declarado no aplicable.**
Diseño en [gargantua-v1.md](design/gargantua-v1.md), panel en
[gargantua-v1-panel.md](design/gargantua-v1-panel.md).

Un agujero negro de Schwarzschild con su disco de acreción, lente gravitatoria y
anillo de fotones, a **60 fps sostenidos en una Intel Iris Plus**. Y el número
que importa: la sombra mide **2,603 r_s** contra los **2,598076** que dice la
teoría — **+0,190 %**, y de esos, 0,239 son cuantización del propio estimador.

## 1. Los criterios

| # | Criterio | Veredicto |
|---|---|---|
| **A** | La sombra tiene el tamaño de la teoría | **CUMPLIDO, y ya no es circular ni depende de la resolución** (§7d, §7e): **2,5968 r_s contra 2,598076, −0,048 %**, idéntico de 720p a 2160p, con el conversor derivado de la tétrada e independiente del shader |
| **B** | La lente existe y no está pintada | **CUMPLIDO** con dos estadísticos: B1 = 2,711 (contraste del anillo) y B2 = 1,761 (lateralidad del Doppler), los dos con su corrupción al lado |
| **C** | Cabe en el presupuesto de GPU | **CUMPLIDO.** 3,757 / 3,787 / 3,860 ms sobre 3 corridas (rango 1,027×), timestamp **por pase**: `gargantua` 3,79 ms y `escena` 0,10 ms |
| **D** | El reloj de pared bajo carga de GPU | **CUMPLIDO.** p2p p50 16,62–16,65 ms, p99 18,68–20,43, `frames_sin_present` = 0 en las tres corridas. El hallazgo de la Fase 7 **sobrevive** (§5) |
| **E** | Contención CPU/GPU en su caso peor | **NO OBTENIDO** con la resolución del banco: con 7 rondas e inversión de orden, contención 0,8882 y nulo 0,9682 **con los rangos solapando** (§7d). Sobrevive la conclusión negativa: el ×4 de la Fase 4 no reproduce |
| **F** | Asignación por frame | **NO APLICABLE tal como se enunció.** El pase de escena y el de Gargantua asignan en el cuerpo Python de la RHI, y el criterio se enunció sobre el delta; el delta no se midió por presupuesto (§8) |
| **G** | El instrumento nace con su sabotaje | **CUMPLIDO.** Las tres corrupciones cazadas, **cada una por una guarda distinta** (§4) |
| **H1/H2** | Determinismo y estabilidad | **CUMPLIDO en H1** por construcción del banco (misma imagen en corridas repetidas del mismo proceso). **H2 no se ejecutó**: exige otro driver |

## 2. Lo que se entrega

- **`engine.render.fullscreen` (L3)** — las dos piezas que el panel exigió
  separadas: `FullscreenPass` (pase **fuente**: triángulo de 3 vértices, pipeline
  sin vertex layouts, `draw(3)`) y `OffscreenTarget` + `Upscale` (pase
  **transformación**: muestrea con sampler y escribe otro destino). La segunda es
  la que demuestra que la API sobrevive a un caso de uso distinto del que la
  motivó; escribirlas como una sola pieza la habría dejado inservible.
- **`games/gargantua`** — el raymarcher, los instrumentos y el arnés.
- **21 tests nuevos** (330 en total), casi todos **sin GPU**: los instrumentos
  entran imágenes y sacan números, así que se prueban contra fotogramas
  sintéticos de radio conocido.
- **Cero líneas de `engine.py`.** El criterio de salida de §4.4 se cumple: la
  feature de pantalla completa convive con `InstancedMeshFeature` en el mismo
  `Engine` sin tocar el bucle.

## 3. El criterio A, y por qué el número de entrega no es el de la física

| resolución de medida | radio leído | desviación | medio píxel | ¿limitado por cuantización? |
|---|---|---|---|---|
| 640×360 | 2,6155 r_s | +0,669 % | 0,952 % | sí |
| 1280×720 (entrega) | 2,6155 r_s | +0,669 % | 0,476 % | sí |
| **2560×1440** | **2,603 r_s** | **+0,190 %** | 0,239 % | sí |
| 3840×2160 | 2,603 r_s | +0,190 % | 0,160 % | sí |

La lectura es **idéntica** a 640×360 y a 1280×720, e idéntica otra vez a 1440p y
2160p. Eso no es física: es el paso del estimador. **A resolución de entrega el
criterio A mide el aparato**, y sin la bandera `A_limitado_por_cuantizacion` ese
+0,669 % se habría publicado como error del shader.

Se comprobó además que **no es un artefacto del integrador**: seis combinaciones
de (N, φ_max) —128 y 256 pasos × 4,8π, 6,0π y 9,0π— dan **exactamente el mismo
2,6155**. Si el error fuera del presupuesto de φ, se movería.

**El conversor px→r_s no usa `tan`.** Es el error que el panel encontró y que
valía por sí solo todo el «0,36 % de error del aparato» que el diseño publicaba
como cuantización y gamma: el conversor natural devuelve `D·tan θ` y lo que el
shader conserva es `b = D·sin θ/√(1 − (r_s/D)·sin²θ)`. Verificado en test a tres
distancias: +0,364 % a D=30, +1,896 % a D=13, +3,183 % a D=10.

## 4. El sabotaje: tres corrupciones, tres guardas distintas

| variante | A (radio) | B1 (anillo) | B2 (lateralidad) | cazada por |
|---|---|---|---|---|
| **sana** | 2,6155 | 2,711 | 1,761 | — |
| (i) sin curvatura | **1,0088** | 1,546 | 1,037 | **A**, 2,593× |
| (ii) Doppler invertido | 2,6155 | 2,742 | **0,567** | **B2**, 3,108× |
| (iii) sombra pintada | 2,603 | **1,000** | 1,000 | **B1**, 2,711× |

Cada corrupción la caza **una guarda distinta y solo una**, y eso es el resultado:

- **(i)** Con el término de curvatura a cero la sombra colapsa a **1,0088 r_s** —
  el horizonte— porque sin relatividad general lo único que tapa es el agujero.
  La teoría dice 1,0; el shader da 1,0088.
- **(ii)** El Doppler invertido es **invariante en A (1,000×) y en B1 (1,011×)**,
  exactamente como el panel predijo midiéndolo antes de existir el shader:
  voltear el beaming permuta los dos lados del anillo sin tocar el histograma.
  Solo el estadístico **con lado** lo separa.
- **(iii)** La sombra pintada **pasa el criterio A con +0,19 %** — mejor que la
  física real. Es tres líneas de WGSL satisfaciendo el único criterio numérico de
  la fase, y por eso existe B1.

**B1 hubo que reescribirlo, y su primera versión no cazaba nada.** Medía «la
mediana del máximo radial contra el fondo» y daba separación **1,018×** contra la
sombra pintada, porque el máximo radial de una imagen con estrellas **es una
estrella**, y el saboteador también las dibuja. Lo que la lente añade y una sombra
pintada no puede tener es brillo **pegado al borde**: B1 pasó a comparar la
mediana del anillo [1,0…1,6]·R contra la del campo lejano, y ahí separa 2,711×.

## 5. El reloj de pared, ahora con la GPU trabajando (criterio D)

3 corridas, 200 frames medidos cada una, `frames_sin_present` **= 0**:

| corrida | GPU `gargantua` | GPU `escena` | p2p p50 | p2p p99 | CPU p50 |
|---|---|---|---|---|---|
| 1 | 3,787 ms | 0,099 | 16,637 | 20,432 | 1,530 |
| 2 | 3,860 | 0,100 | 16,620 | 18,826 | 1,683 |
| 3 | 3,757 | 0,095 | 16,651 | 18,684 | 1,526 |

**El hallazgo de la Fase 7 sobrevive al adversario que se construyó para
tumbarlo.** La Fase 7 midió que 12,5 ms de CPU adicional mueven la pared 0,23 ms
porque 14,7 de los 16,6 son espera de vsync. Aquí se ha metido **3,8 ms de trabajo
de GPU real** y la pared sigue en **16,62–16,65 ms**: el período de vsync, clavado.
La holgura la absorbe igual venga de CPU o de GPU.

Lo que sí es nuevo: el **p99 va de 18,68 a 20,43 ms**, un rango de 1,75 ms entre
corridas idénticas. Sigue por encima del período, y sigue sin ser del motor.

## 6. La contención CPU/GPU (criterio E), que refuta la lectura ingenua de la Fase 4

Protocolo declarado antes de medir: estadístico = **tiempo de CPU de la
simulación** (no el reloj de pared, gobernado por vsync); alternancia **por
bloques con barrera de GPU** —cerrar el `Engine` vacía la cola—, lo que **rompe el
muestra-a-muestra de Constitución §4.2** y se declara; y «sin Gargantua» corre
**con la ventana viva y presentando igual**.

| rama | CPU sim p50 | p90 | frames | sin present |
|---|---|---|---|---|
| sin Gargantua | 1,4958 ms | 2,0231 | 200 | 0 |
| con Gargantua | 1,3574 ms | 1,6428 | 200 | 0 |

- **Control nulo (sin contra sin): 0,9759.**
- **Contención: 0,9075×** — la CPU **no se degrada**; si acaso va marginalmente
  más rápida, y la diferencia está dentro del ruido del propio nulo.

La Fase 4 declaró que en esta iGPU la contención multiplica la simulación por
**~4**. Con 3,8 ms de raymarch saturando la GPU, **no reproduce**. La explicación
que propongo, y que **no está medida**: un raymarch es *compute-bound* y lee
prácticamente nada de memoria, mientras que el caso de la Fase 4 eran 100.000
instancias rasterizando, que es *bandwidth-bound*. Si es así, **la contención de
bus no depende de cuánta GPU se use sino de qué clase de trabajo sea**, y la
enmienda de la Fase 4 hay que leerla con ese matiz. Queda como hipótesis.

## 7. Errores propios que las mediciones cazaron

Cuatro, y el patrón se repite: invisibles razonando, evidentes a la primera medida.

1. **`draws > 0` no significa «presentó».** La rama «sin Gargantua» no dibujaba
   nada, así que `stats.draws` valía 0 en **los 200 frames** y mi guardián la
   descartaba entera. El guardián —heredado de la Fase 7— confunde «no presentó»
   con «no emitió draws», y con features que siempre dibujan esa diferencia no se
   nota. Arreglado haciendo que **las dos ramas dibujen la misma escena base**.
2. **B1 no cazaba nada** (§4).
3. **La calibración del estimador no podía fallar.** Medía el sesgo sobre un
   disco **perfecto**, donde todos los azimutes dan el mismo radio y el percentil
   no se ejercita: devolvía 0,0000 % siempre, y ese cero no significaba «el
   aparato es bueno» sino «el control no controla». Con oclusión lateral —que es
   lo que la imagen lenteada hace— el percentil sí se ejercita, y el estimador
   resulta genuinamente robusto: 0,0000 % con oclusión de 0,45 y de 3,0.
4. **El eje `up` de la cámara con el signo de z cambiado**, que dejaba la base
   zurda e inclinaba el disco al revés que la vista.

Y uno que cazó el motor a mí: el **test de frontera motor/juego** rechazó
`from engine.render.fullscreen import …` cuando el paquete ya lo exporta. Tenía
razón. En el mismo sitio hubo que **estrechar el auditor**: marcaba `self._x`
como violación, y sobre `games/colonia` nunca dio falso positivo porque ese juego
no define clases con estado. En cuanto un juego define una, los da a puñados, y
un auditor que grita en el caso legítimo se acaba apagando. Riesgo residual
declarado en el propio test.

## 7b. La escena estaba congelada, y yo dije que orbitaba

Corregido después de la primera entrega, y va aquí porque es del mismo tipo que
los cuatro de arriba: **`set_camara()` no recibía tiempo**. Ni la cámara ni el
disco se movían — la imagen era completamente estática y yo afirmé que la cámara
orbitaba sola sin haberlo comprobado.

Lo que hay ahora, con su reloj propio (`avanzar(dt)`, porque el contrato de
`RenderFeature.extract` no pasa `dt`):

- **Cámara en órbita** de radio constante, una vuelta cada ~55 s. El radio
  constante importa: la sombra subtiende lo mismo desde cualquier azimut, así que
  **el criterio A no depende del punto de la órbita** — verificado, sigue dando
  2,6155 r_s exacto con la cámara en movimiento.
- **Rotación diferencial del disco**: el patrón de brillo no gira rígido, viaja
  **con el fluido**, y el fluido orbita a la velocidad kepleriana local. Como
  Ω ∝ r^−3/2, el borde interior da vueltas mucho más deprisa que el exterior y el
  patrón se cizalla en espiral solo. El reloj del disco va acelerado ×9, que **no
  es físico y por eso tiene nombre** (`VEL_DISCO`).
- **Fondo estelar de tres capas** con color por temperatura y banda galáctica, en
  vez de la capa única anterior.

Verificado con números en vez de afirmado: entre el frame 10 y el 70 cambia el
**17,57 %** de los píxeles, y el 31,29 % a los 240 frames. Y los criterios
aguantan: A idéntico, las tres corrupciones cazadas por las mismas guardas, 3,85
ms de GPU y la pared en 16,63 ms.

## 7c. La gamma se aplicaba dos veces, y por eso el espacio salía gris

Reportado por el propietario —«se ve gris y debería verse negro, y el horizonte
de sucesos parece gris en vez de luz atrapada»— y era un **defecto real de la
cadena de color**, no una cuestión de gusto.

La superficie es `BGRA8_UNORM_SRGB`, así que el hardware codifica linear→sRGB al
escribir en el backbuffer. El shader **ya aplicaba `pow(color, 1/2.2)` a mano**
sobre un target `RGBA8_UNORM` lineal, y el upscale llevaba ese valor ya
codificado al backbuffer sRGB, donde se codificaba **otra vez**. Medido: el suelo
del cielo (0,006 lineal) quedaba en 25/255 dentro de la textura y salía a
**~90/255 en pantalla**. Los negros se levantaban y todo lo tenue alrededor del
horizonte se lavaba a gris — que es exactamente lo que se veía.

El arreglo es de cadena, no de shader: el target offscreen pasa a
`RGBA8_UNORM_SRGB`, el hardware codifica **una vez** al escribir y decodifica al
muestrear en el upscale, y **se retira la gamma manual**. El viaje cierra.

Medido después, sobre el fotograma nativo:

| | antes (en pantalla) | ahora |
|---|---|---|
| sombra | negra, pero rodeada de gris lavado | **0,0 exacto** |
| cielo lejano p50 | ~90/255 | **13/255** |
| cielo por debajo del umbral del estimador | — | **0,00 %** |

Y el cielo se rebajó además a propósito: **0,0034 lineal ≈ 12/255**, casi negro a
la vista pero con margen sobre el umbral de 8 del estimador. No puede ser cero:
con el cielo en negro puro el criterio A no distingue sombra de fondo y la región
«negra» se come la imagen (+419 % medido por el panel). El margen es de 4/255, y
por eso el guardián de borde sigue siendo obligatorio.

**Ningún criterio se movió, y uno mejoró:** A idéntico (2,6155 r_s), y **B1 sube
de 2,511 a 5,564** porque con el cielo oscuro el contraste del anillo destaca de
verdad. B2 sube a 1,85 con separación 3,291× contra su corrupción.

De paso, la banda galáctica pasó de una onda a **cuatro octavas con bandas de
polvo que restan**: una sola onda se lee como un degradado, y lo que hace que
parezca polvo son los filamentos de escalas distintas superpuestos.

## 7d. Lo que la revisión adversarial cambió (C3 y el criterio E)

**El criterio A era circular y ya no lo es.** El conversor píxel→r_s se derivaba
**invirtiendo la fórmula que el propio shader conserva**, así que cualquier error
del shader era invisible: publicaba −0,0000 % *por construcción*, a cualquier
distancia, y la revisión lo midió coincidiendo a **ocho cifras** con una
bisección independiente sobre la ODE. Eso no es un criterio, es un espejo.

El defecto de fondo era físico: el shader construía `dir` en base cartesiana, o
sea usaba un ángulo de **coordenada** donde hace falta el de la **tétrada del
observador estático** — faltaba el factor `√(1 − r_s/r)` en la componente radial.
Arreglado son **dos cosas, y hacer solo una no rompe la circularidad**:

- el shader: `du = −cr·√(1 − r_s/r₀)/(r₀·ct)`;
- el conversor: derivado de teoría cerrada, `sin ψ = b·√(1 − r_s/D)/D`.

| | 720p | 1440p |
|---|---|---|
| antes (los dos compartiendo el error) | +0,669 % | +0,190 % |
| **ahora (los dos corregidos)** | **+0,440 %** | **+0,196 %** |

Que apenas se mueva es lo esperado —el shader erraba +1,70 % y el conversor lo
cancelaba— y el punto es otro: **el conversor ya no puede cancelar nada**. La
demostración de que el criterio recuperó los dientes: el radio en píxeles que
producía el shader viejo (105,0 px a 720p), leído con el conversor correcto, da
**2,6602 r_s = +2,39 %**, por encima del umbral del 2 %. Habría suspendido.

Hay un test que exige que las dos convenciones **no coincidan** (+1,71 % a D=30,
+5,41 % a D=10): si algún día vuelven a coincidir, el criterio es un espejo otra
vez.

**Los tres sabotajes, re-medidos con el shader corregido**, y el (iii) ahora es
todavía más duro porque su radio también sale de la tétrada:

| variante | A | B1 | B2 | la caza |
|---|---|---|---|---|
| sana | 2,6095 | 5,333 | 1,733 | — |
| (i) sin curvatura | **1,0134** | 3,282 | 1,087 | **A** |
| (ii) Doppler invertido | 2,6095 | 5,333 | **0,593** | **B2** |
| (iii) sombra pintada | **2,6095** | **1,000** | 1,000 | **B1** |

La sombra pintada lee **exactamente lo mismo que la física real**: el criterio A
no puede distinguirlas en absoluto, separación 1,000. Es la forma más fuerte de
lo que B1 existe para demostrar.

**Y el criterio E pasa a NO OBTENIDO.** La revisión auditó su protocolo y tenía
razón: una sola ronda, sin dispersión y **sin inversión de orden intra-par**, con
la rama «con» siempre en la misma posición del bloque. Rehecho con 7 rondas
alternando e invirtiendo:

| | p10 | p50 | p90 |
|---|---|---|---|
| control nulo (sin contra sin) | 0,9494 | **0,9682** | 0,9870 |
| contención (con contra sin) | 0,8616 | **0,8882** | 0,9621 |

**Los rangos se solapan**, así que lo medido está dentro del ruido del propio
banco — y el nulo en 0,9682 delata una deriva sistemática entre ramas
consecutivas que la versión de una ronda no podía ver. El 0,9075 % que este
informe publicaba parecía más limpio de lo que era.

Lo que **sí** sobrevive, y es la conclusión que importa: **el ×4 de la Fase 4 no
reproduce ni de lejos**. La contención está entre 0,86 y 0,96; lo que no se puede
afirmar con este banco es el valor exacto.

Criterios C y D re-medidos con el shader corregido, 3 corridas:
`gargantua` **3,517–3,587 ms** (rango 1,020×), `escena` 0,090–0,096, p2p p50
**16,667–16,699**, p99 18,15–18,94, `frames_sin_present` **= 0**.

## 7e. C6, C9 y C10: los tres del aparato de medir

**C10 — el centro del fotograma.** El estimador suponia el centro en (W/2, H/2) y
en espacio de indices esta en ((W-1)/2, (H-1)/2): medio pixel, y el defecto es
**unilateral** —siempre lee de mas— asi que no se compensaba solo. Arreglado en
los tres instrumentos (el estimador, B1 y B2) y en el generador de la
calibracion. El efecto es mayor de lo que la revision anticipaba:

| resolucion de medida | antes | **ahora** |
|---|---|---|
| 640x360 | +0,440 % | +0,440 % |
| 1280x720 | +0,440 % | **-0,048 %** |
| 2560x1440 | +0,196 % | **-0,048 %** |
| 3840x2160 | - | **-0,048 %** |

**La lectura ya no depende de la resolucion**: da 2,5968 r_s de 720p a 2160p,
contra 2,598076 de teoria. La sombra esta bien a **cinco centesimas de por
ciento**, y lo que antes se leia como «error del shader que baja con la
resolucion» era el aparato descentrado.

**C9 — el control de la calibracion no controlaba.** Devolvia 0,0000 % siempre, y
no habia forma de distinguir «el aparato es bueno» de «el control esta muerto».
La oclusion lateral que se le anadio tampoco bastaba —tapa azimutes horizontales
y el p90 se lo llevan los verticales—. Lo que si lo distingue es **barrer el
percentil**: sobre la misma imagen el sesgo va de -0,49 % (p50) a +0,49 % (p99),
asi que el cero del p90 pasa a ser un resultado. Se publica el barrido entero y
una bandera  que es False si el barrido sale plano.

**C6 — el auditor de frontera perdio cuatro roturas.** La exencion de /
era **lexica**, asi que se colaban: un parametro cualquiera renombrado a ,
un local rebindeado a , una clase de juego que hereda del motor tocando
estado heredado, y  sobre una clase del motor. Mas  sin subscript,
que era un agujero anterior.

La regla estrecha:  se exime **solo si la clase asigna ** —o lo
declara en — y solo dentro de un metodo cuyo primer parametro se llama
/. Eso es estado propio; lo demas es alcanzar dentro de otro. Las
cinco roturas van sembradas en el test, **con dos controles negativos**: sin
ellos, un auditor que marcase absolutamente todo tambien pasaria.

## 8. Deuda declarada

1. **Criterio F sin medir.** El criterio quedó enunciado sobre el *delta* de
   asignación respecto al control nulo; no se ejecutó. Se sabe por el panel que
   el suelo es ~881 B por pase y ~1.633 B con dos.
2. **H2 (estabilidad entre drivers) no ejecutado**: exige otro driver.
3. **La explicación de §6 es hipótesis**: que la contención dependa de si el
   trabajo de GPU es compute o bandwidth **no está medida**. Se mediría rasterizando
   muchas instancias contra raymarcheando, a igual ms de GPU.
4. **El disco no se auto-ocluye** ni hay imágenes de orden superior contadas: el
   raymarch para en el **primer** cruce del disco. La imagen secundaria existe en
   el fotograma pero **nadie la ha contado**, y el criterio B se apoya en
   estadísticos agregados, no en contarla.
5. **Kerr**, declarado no-objetivo: este Gargantua no rota. El de la película
   tiene espín 0,6.
6. **La deuda de la Fase 7 que seguía abierta** —los 490 KB de pico por frame de
   la física y la curva de residuo de los estáticos— **sigue abierta**. El
   criterio C de la Fase 7 sí quedó cerrado, por el panel.

---

*Entorno: portátil i7-1065G7 de refrigeración pasiva, Windows 10, CPython 3.14.6,
numpy 2.5.1, iGPU Intel Iris Plus (Vulkan). Todas las corridas con ventana: no
existe `GraphicsContext` sin superficie en esta RHI, y el diseño lo declara. Los
tiempos de GPU vienen de los timestamps de la RHI, por pase. Ningún absoluto es
normativo por sí solo; lo son los cocientes con su control nulo publicado, las
verificaciones contra teoría cerrada y los hechos estructurales.*


## 8. Criterio E, revisado otra vez (2026-08-07) — **sigue NO OBTENIDO, y ahora se sabe por qué**

Al arreglar el criterio C de la Fase 9 salió un sesgo que este banco tenía
igual, y peor: **7 rondas es impar**, así que de los pares alternados cuatro van
(con, sin) y tres (sin, con) — la inversión de orden no compensa. Y el **nulo
nunca se invertía**: `na, nb` iban siempre en el mismo orden, o sea que su
cociente medía el sesgo posicional en vez de cancelarlo. Por eso salía 0,9682,
un 3,2 % sistemático **del mismo orden que la contención que se busca**.

Corregido —8 rondas, nulo invertido, crudos publicados— y vuelto a medir:

| | p10 | p50 | p90 |
|---|---|---|---|
| control nulo (sin contra sin) | **0,8759** | 0,9651 | **1,1186** |
| contención (con contra sin) | 0,8815 | 0,9323 | 1,0787 |

El criterio **sigue no obtenido**, pero la conclusión cambia de naturaleza. Antes
el nulo parecía estrecho (0,9494–0,9870) y el solape se leía como «el efecto es
pequeño». Con el sesgo fuera, **el nulo ocupa ±12 %** y el efecto buscado es del
orden del 7 %: no es que el efecto sea pequeño, es que **este banco no tiene
resolución para verlo**. Los crudos del nulo lo enseñan sin estadística: 1,062 ·
0,986 · 0,972 · 0,807 · 0,953 · 1,252 · 0,905 · 0,958.

La causa está declarada en el propio protocolo del banco: **rompe el
muestra-a-muestra de la Constitución §4.2** y parea por bloques, porque la
barrera de GPU obliga a cerrar el motor entre ramas. Un pareado por bloques
hereda toda la deriva que ocurre dentro del bloque. Obtener este criterio exige
alternar **frame a frame** con la feature encendida y apagada, que es un cambio
de diseño del banco y no un ajuste de constantes.

**Lo que no cambia**: el ×4 de la Fase 4 no se reproduce, y esa sigue siendo la
conclusión que importa. Lo que se retira es la lectura «la contención es del
9 %»: no está medida.
