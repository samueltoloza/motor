# Diseño — Fase 8: Gargantua, lente gravitatoria de Schwarzschild

**Estado:** diseño **enmendado por el panel** ([síntesis](gargantua-v1-panel.md)),
listo para implementar. **Sale de:** una petición del propietario, no del slice.

Las catorce enmiendas del panel están incorporadas. Lo que está **medido** va con
su número; lo que es **hipótesis** va marcado como tal, y §9 lista lo que nadie
midió.

## 1. Por qué esta, y la salvedad de proceso

El roadmap dice que el orden de la Fase 8+ lo decide **lo que el slice demande**.
Esta fase no la demanda el slice: la pide el propietario. Se declara aquí en la
primera línea en vez de fabricarle una justificación de conveniencia.

Dicho eso, hay una razón técnica que la hace mucho mejor candidata de lo que
parece, y no es el aspecto visual: **en ocho fases este motor no ha tenido nunca
una carga GPU-bound.** Todo lo medido —ECS, IA, física, assets, render
instanciado— es CPU. Y la Fase 7 dejó dos afirmaciones sin adversario:

1. **«La CPU es casi gratis hasta que se acaba la holgura»**: 12,5 ms de CPU
   inyectada movieron la pared 0,23 ms, porque 14,7 de los 16,6 ms eran espera de
   vsync. Un raymarcher se come esa holgura **desde el lado de la GPU**, que es
   la única forma de comprobar si el hallazgo es una propiedad del frame o un
   artefacto de que la GPU no hacía nada.
2. **«GPU + driver + presentación = resto del frame»** (Constitución §4). Nunca
   se ha validado con la GPU haciendo trabajo de verdad.

Y un tercero: la Fase 4 midió que en esta iGPU la contención CPU/GPU multiplica
la simulación por ~4, con otra mezcla de trabajo. Con Gargantua dibujando y la
colonia simulando se mide ese factor en su caso peor.

Nada de esto justifica la fase por sí solo. La fase la pide el propietario; esto
es lo que se aprovecha mientras se hace.

### Sobre el nicho declarado

La Constitución §1 renuncia a «AAA fotorrealista y mundos abiertos». Esto no es
eso: es **visualización científica**, que está explícitamente dentro del nicho.
No se abre la puerta a un renderer PBR ni a nada de la lista renunciada.

## 2. Lo que se ve, y por qué es falsable

Un agujero negro de Schwarzschild no es un efecto artístico: **es geometría con
número cerrado**, y eso lo convierte en el sujeto más falsable que ha tenido este
proyecto.

- El **radio de la sombra** vale exactamente `b_crit = 3√3·GM/c² = (3√3/2)·r_s ≈
  2,598 r_s`. No 1,0 r_s (el horizonte), que es lo que sale si la curvatura está
  mal: la sombra es **2,6 veces más grande que el agujero**.
- La **esfera de fotones** está en 1,5 r_s.
- El **anillo de Einstein** y las imágenes secundarias del disco **salen de
  integrar las geodésicas o no salen**. No se pintan.

Por eso el criterio de corrección de esta fase no es «se ve bien»: es un número
medido sobre el fotograma con `read_texture`, **offscreen, con la ventana abierta
y sin presentar**.

**No existe `GraphicsContext` sin superficie en esta RHI**:
`create_graphics_context(window, …)` exige ventana y crea el `GPUCanvasContext`
incondicionalmente en el constructor. El propio sondeo que produjo la tabla de
§4.1 y el 2,6075 r_s **abrió una ventana de 320×240**. Consecuencias, escritas
aquí en vez de descubrirse implementando:

- **A, B, G y H se ejecutan bajo `check.ps1 -Hardware`, y el informe publica que
  corrieron, no solo su veredicto.** Hoy `conftest.py` salta los tests marcados
  `window`/`gpu` sin `--hardware`, y un criterio falsable que no se ejecuta es el
  modo de fallo que la Fase 7 ya pagó.
- **La línea base de la Fase 7 se rehace en otro régimen y se declara.**
  `CLAUDE.md` prescribe medir CPU siempre `--headless`; los criterios D y E
  exigen la GPU dibujando. Son incompatibles y el aparato no se reutiliza tal cual.

## 3. Lo que entra en v1

- **Pase de pantalla completa, en dos piezas separadas** (§4.4): **(a)** triángulo
  de 3 vértices + pipeline sin vertex layouts + `draw(3)`; **(b)** target
  offscreen + blit muestreado con sampler configurable. Escribirlas como una sola
  pieza «raymarch de pantalla completa» la deja inservible para el upscale.
- **Escalado de resolución**: render a fracción sobre textura offscreen y upscale.
  `RenderPass` no expone `set_viewport` ni `set_scissor`, así que render a
  fracción **obliga** a textura offscreen + segundo pase.
- **Raymarcher de geodésicas nulas de Schwarzschild** en fragment shader.
- **Disco de acreción** con la emisividad y el corrimiento de abajo.
- **Fondo estelar procedural.** Sin assets.
- La instrumentación con su control nulo y su sabotaje, desde el primer día.

### 3.1 La formulación

**No se integran las cuatro coordenadas.** Schwarzschild es esféricamente
simétrico, así que **cada rayo vive en un plano** que contiene su dirección y el
centro. Se rota a ese plano y se integra la ecuación de la órbita en `u = 1/r`:

```
d²u/dφ² + u = (3/2) · r_s · u²
```

El término de la derecha **es** la relatividad general: con él a cero sale la
línea recta de Newton, y ese es el sabotaje G(i).

Cada paso decide entre tres finales: **captura** (`u → 1/r_s`), **cruce del
disco** o **escape** (`r → ∞`, se muestrea el fondo estelar).

**El cruce del disco no se evalúa en el extremo del paso**: se resuelve en forma
cerrada, y eso es parte de la formulación, no una optimización. El plano del
disco es `y = 0`, y en el plano del rayo `y(φ) = (cos φ·b1y + sin φ·b2y)/u` con
`u > 0` siempre, luego el cruce es exactamente la raíz del numerador:

```
φ_c = atan2(−b1y, b2y) + nπ
```

Un `atan2` **por rayo** —no por paso, fuera del bucle—, más un **Hermite cúbico
de `u`** en el paso que lo contiene, con `u` y `du/dφ` ya disponibles en los dos
extremos. Medido: con evaluación en el extremo del paso, N=64 clasifica mal el
**4,28 %** de los píxeles (disco sí/no) con `|dr|/r` p90 = 140 %; con el cruce
interpolado, N=64 clasifica mal **4 píxeles de 57.600** (0,01 %) con p90 =
0,0010 %. **El cruce interpolado a 64 pasos bate al extremo de paso a 1.024.**
Los cruces distan π en φ y dφ_max es 0,236 rad, así que «cruzar y volver dentro
del mismo paso» no puede ocurrir.

### 3.2 El disco de acreción

Emisividad bolométrica con la condición de borde de par nulo de
Shakura-Sunyaev/Novikov-Thorne, **no** el perfil de temperatura usado
directamente como brillo:

```
I_em ∝ (1 − √(r_in/r)) / r³        (T_em ∝ [(1 − √(r_in/r))/r³]^(1/4) para el color)
```

El máximo de brillo cae en **r ≈ 4,0 r_s** para `r_in = 3 r_s` —en (49/36)·r_in—
y **no** pegado al borde interior. Usar `(r_in/r)^0,75` como brillo eleva el disco
exterior **3,8× a r = 14 r_s**, y un disco exterior sobrebrillante agrava
exactamente el modo de fallo de §5.1 (la imagen lenteada recortando la región
negra).

**Corrimiento total, con beaming:**

```
I_obs = g⁴ · I_em      T_obs = g · T_em
g = √(1 − 3M/r) / (1 − Ω·b)      Ω = √(M/r³)      M = r_s/2
```

con `b` tomado **con signo** del rayo que se integra (`b² = 1/(du² + u² −
r_s·u³)`, signo por la proyección del eje de momento angular del fotón sobre el
del disco). **El sentido de rotación del disco es un uniform declarado**, porque
el sabotaje G(ii) consiste exactamente en voltearlo.

Control nulo de la fórmula, ejecutado: con Ω = 0 el `g` general da exactamente
`√(1 − r_s/r)` (igualdad a 1e−12 en r = 3, 6, 14, 30). O sea: el `√(1 − r_s/r)`
que el sondeo aplicaba **no es un `g` incompleto, es el `g` de un emisor en
reposo**, y su beaming es 0,00× por construcción donde la física da **81× en la
ISCO**.

## 4. Las cinco decisiones, resueltas por el panel

### 4.1 ¿Cabe en esta GPU? — **sí, y mi apuesta previa era falsa**

Se escribió el raymarcher y se midió con los timestamps de la RHI, render
offscreen, en la Iris Plus:

| resolución | 64 pasos | 128 | 256 | 512 |
|---|---|---|---|---|
| 320×180 | 0,24 ms | 0,41 | 0,82 | 1,41 |
| 640×360 | 0,80 | 1,37 | 2,93 | 5,83 |
| 960×540 | 1,65 | 3,23 | 5,95 | 12,42 |
| **1280×720** | 2,88 | **5,35** | 10,21 | 20,56 |

Este documento afirmaba «mi apuesta declarada es que no cabe en 16,6 ms»: **es
falso y se corrige aquí**, que es para lo que servía medir antes.

A 720p con la **configuración normativa (N = 128, φ_max = 4,8π)**, los 5,35 ms de
GPU dejan **11,25 ms** para todo lo demás dentro del período de vsync. El
criterio E se mide además en una **configuración de estrés declarada por
separado** (720p / 256 pasos, 10,21 ms), porque el «caso peor de contención
CPU/GPU» que §1 promete no es la configuración de entrega, y confundirlos hace
que D y E midan cosas distintas de las que dicen.

### 4.1b La geometría no la compran los pasos: la compra el presupuesto total de φ

La serie 1,9216 / 1,8915 / 1,8814 / 1,8797 r_s que este documento publicaba **se
retira**: está medida **con el disco encendido**, es la misma familia del 1,87
r_s que §5.1 documenta como fallo del aparato, y no muestra la geometría
convergiendo sino **el artefacto convergiendo**.

Medido en CPU, `b_c` por bisección sobre la ODE, `r_s = 1`, teórico 2,598076211:

- **Con φ_max fijo (3,6π), N no mueve nada**: N=64 → 2,597950900 (−0,00482 %);
  N=4096 → 2,597954935 (−0,00467 %). Tres cifras entre 64 y 4096, y lo mismo en
  float32.
- **Con dφ congelado, φ_max lo mueve todo**: 1,8π → −1,297 %; 2,4π → −0,201 %;
  3,6π → −0,00467 %; 4,8π → −0,000108 %; 6,0π → −0,000003 %. **Cuatro órdenes de
  magnitud.** La causa es física: los rayos casi críticos se enrollan ~10 rad
  cerca de la esfera de fotones antes de caer, y un presupuesto de φ corto los
  declara «vivos» y los manda al fondo estelar.
- **A presupuesto fijo el error NO es monótono en φ_max**: el óptimo depende de N.
  A N=64 el óptimo es 4,8π (−0,00064 %) y 20π da −0,164 %, **260× peor**.

Por tanto **la configuración normativa es un PAR medido, no un número de pasos**:
**(N = 128, φ_max = 4,8π)** → `b_c` a −0,000135 % y anillo contaminado de 0,03 px.
La alternativa barata (64, 4,8π) es aceptable en `b_c` (−0,00064 %) pero deja
**0,69 px de anillo sucio justo en el borde de la sombra, donde mide el criterio
B**, y eso se declara. **Todo informe que publique un número de pasos publica el
par.**

### 4.2 ¿Fragment o compute? — **fragment, y sin puerta trasera**

274 líneas medidas con `ast` sobre los ficheros reales (216 a replicar del camino
de render + **58 a modificar** en el internado de BGL y el descriptor `Binding`).
Las 58 son el riesgo: la regla normativa del internado (`descriptors.py:236-255`)
exige que todo eje que WebGPU hornea en el BGL sea campo del descriptor, y una
storage texture añade `format` y `access`, que no lo son — reproducir el fallo
por **acierto** de caché que este repositorio ya pagó una vez.

Contra eso, cero ganancia: `workgroup`/`barrier`/`atomic`/`textureStore` aparecen
**0 veces** en el WGSL del sondeo, escribir a storage texture obliga igualmente a
un segundo pase para muestrearla, y renuncia al early-out por quad.

### 4.3 El integrador — **RK4 de paso fijo**

Paso fijo. Pero **la justificación por conteo de operaciones no se sostiene**: a
error igual o mejor, el adaptativo midió **51 RK4/rayo para 0,0595 px contra 64
para 0,0795 px — 1,25× a favor del adaptativo**. La decisión se sostiene por
**divergencia de warp en la iGPU**, que este panel **no midió**, y se declara como
el argumento que es. La semianalítica con integrales elípticas queda descartada
por §6.

Lo que sí es una decisión medida del integrador es **el cruce del disco en forma
cerrada** (§3.1), que deja de ser optimización opcional y entra en la formulación.

### 4.4 ¿Dentro del pase de escena, o pase propio?

La pregunta no era «`engine.render` o el demo»: **las dos formas corren hoy sin
tocar una línea de `engine.py`**, verificado ejecutando el bucle real de
`Engine.step`. `WgpuFrame.render_pass` no tiene guarda de un-solo-pase, el
backbuffer se adquiere **perezosamente** y `MAX_TIMESTAMP_PASSES = 8`.

**Decisión: pase propio abierto en `extract(frame)`**, porque el escalado de
resolución lo exige y porque así lleva timestamp propio para el criterio C. El
encode no se fuga del presupuesto: `WgpuFrame._t0` se fija en el constructor del
frame, así que `render_cpu_ms` sigue contabilizando el pase offscreen. Lo que hay
que arreglar es el **contrato documentado** de `extract()` («sube al GPU lo que
este frame necesita; devuelve bytes escritos»), que ya no describe lo que hace.

**El segundo caso de uso está dentro de esta fase**, no en el roadmap: el
raymarch es un pase **fuente** (no muestrea nada, escribe una textura) y el
upscale es un pase **transformación** (muestrea con sampler, escribe otro
destino) — que es exactamente la forma de un tone mapping o un bloom. El coste en
llamadas no es un riesgo: 11 llamadas RHI por frame contra 6, frente a las
«centenares, no decenas de miles» de la Constitución §4.

Dos prescripciones más: si el upscale dibuja en el pase «escena» **comparte su
`DepthAttachment`**, así que su `PipelineDesc` debe declarar
`DepthState(compare=ALWAYS, write=False)` aunque no use profundidad —verificado
que el descriptor lo admite; **que wgpu lo acepte en tiempo real es hipótesis
abierta**—. Y **el orden de features pasa a ser semántico** (Gargantua antes que
la colonia, o la tapa), que hoy no está declarado en ningún sitio.

**Criterio de salida de esta decisión:** la feature de pantalla completa convive
con `InstancedMeshFeature` en el mismo `Engine` **sin tocar `engine.py`**.

### 4.5 ¿Cómo se degrada? — tres ejes, no dos

- **φ_max**: 1,8π —valor razonable si alguien piensa «vuelta y media basta»— da
  **−1,297 %** en `b_c`, que **PASA el umbral del 2 %**: geometría rota
  certificada como buena. **φ_max no es un eje de degradación: se congela, en par
  con N.**
- **N**: barato de degradar (la geometría es plana), *siempre que el cruce del
  disco esté interpolado*. Sin la interpolación, bajar N destroza el disco.
- **Resolución**: es el eje bueno, pero **la lectura del aparato deriva con
  ella** — medio píxel vale 0,48 % a 720p y 1,92 % a 320×180. El criterio A se
  mide a **resolución nativa fija declarada**, no en el escalón degradado.

**Pendiente y se mide en la fase, en exclusiva:** cuál de N o resolución degrada
mejor *a igual ahorro de ms*. Exige medir GPU y el panel lo tenía prohibido.

## 5. Criterios de salida

| # | Criterio | Falla si |
|---|---|---|
| **A** | **La sombra tiene el tamaño que dice la teoría** | el radio de la sombra medido sobre el fotograma —`read_texture`, **percentil azimutal del último negro contiguo al centro, con el percentil y el número de azimutes declarados y su corrección de medio píxel restada**— se desvía de **2,598 r_s** más del umbral compuesto de §5.2. Se mide con **D = 30 r_s, 1280×720 nativos, sobre el target offscreen antes del upscale**, y se publica el radio medido |
| **B** | **La lente existe y no está pintada** | no se publican **los dos estadísticos numéricos** y su comportamiento bajo las corrupciones de G: **(B1) contraste del perfil radial de brillo** = mediana del máximo por azimut dividida por el nivel de fondo, que separa la imagen con física de un círculo pintado; **(B2) cociente lateralizado de brillo** = mediana de `g⁴` en el semiplano de `b_eff > 0` contra el de `b_eff < 0`, **restringido a r < 4,5 r_s**. Se publican además la imagen secundaria y el anillo, pero **la inspección visual no es el criterio** |
| **C** | **Cabe en el presupuesto de GPU declarado** | no se publica el tiempo de GPU con `timestamp` **por cada uno de los dos pases** (raymarch offscreen y upscale), con dispersión sobre ≥3 corridas, **al par (N, φ_max) y la resolución declarados**; **o** la configuración declarada **no es la misma que pasó el criterio A**, cuyo radio se publica junto al tiempo de GPU; **o** se declara una configuración que no alcanza 60 fps sin decir a cuál sí llega |
| **D** | **El reloj de pared, bajo carga de GPU** | no se rehace la línea base de la Fase 7 con Gargantua dibujando, **en la configuración que pasó el A**, con `frames_sin_present` en cero; **o** no se contrasta contra el hallazgo de la Fase 7 (12,5 ms de CPU movían la pared 0,23 ms) diciendo si sobrevive o cae |
| **E** | **La contención CPU/GPU, en su caso peor** | no se publica el pareado de la simulación de la colonia con Gargantua dibujando contra la misma condición sin Gargantua, con control nulo, y con lo de §5.3 escrito **antes** de medir |
| **F** | **Asignación por frame bajo techo** | el pico por frame medido con `reset_peak()` **dentro del bucle** cruza el techo derivado del control nulo **con los dos pases dentro**. El criterio se enuncia sobre el **delta respecto al nulo**, no sobre el absoluto: «cero asignación» es inalcanzable por construcción — el cuerpo Python de `WgpuFrame.render_pass` asigna **~881 B por pase y por frame**, y el segundo pase lo lleva a **1.633 B (1,853×)** antes de que Gargantua escriba una línea |
| **G** | **El instrumento nace con su sabotaje** | no se ejecutan y publican **tres** corrupciones sembradas, con la regla de la Fase 7 (una corrupción que no separa por 2× en el estadístico que el criterio usa **no cuenta como cazada**): **(i)** término de curvatura a cero —la sombra colapsa de 2,598 a 1,0 r_s—; **(ii)** Doppler beaming invertido (`b → −b`), evaluado **exclusivamente sobre B2**; **(iii)** sombra pintada —sustituir el raymarch por un test de radio en pantalla—, que **el criterio A no puede cazar por construcción** (mide −0,44 % y pasa) y que caza B1 |
| **H1** | **Determinismo intra-proceso** | dentro del mismo proceso y dispositivo, N fotogramas con uniformes idénticos no dan **bytes idénticos** |
| **H2** | **Estabilidad entre procesos** | entre procesos, reinicios o versiones de driver, el **estadístico del criterio A** no coincide a ≤0,05 %, o `máx\|Δ\| > 1 LSB` fuera del fondo estelar. **No bit a bit** |

### 5.1 El instrumento del criterio A ya falló dos veces

**La primera:** en el sondeo, el radio dio **1,87 r_s** contra 2,598 — un 28 % de
error que parecía física y no lo era. Con el disco encendido, la región negra
conexa al centro está **recortada por la imagen lenteada del disco**, así que el
aparato medía el hueco entre los brazos y no la sombra.

**La segunda, que encontró el panel:** el conversor px→r_s aplica
`px_por_rs = (res_y/2)/(FOV·D)`, es decir devuelve `D·tan θ`, mientras la ODE que
el shader integra conserva

```
b = D·sin θ / √(1 − (r_s/D)·sin²θ)
```

Ese sesgo vale **+0,364 % a D=30**, o sea lectura **2,6075 r_s** — *exactamente*
el número que el sondeo midió en GPU. **No queda margen para atribuir la
desviación a cuantización, gamma ni ángulo pequeño: el sesgo la explica entera.**
Y crece al acercar la cámara (+1,896 % a D=13, +3,183 % a D=10, +8,866 % a D=6):
**cruza el 2 % en D = 12,653 r_s**, así que mover la cámara de 30 a 10 r_s
—decisión de encuadre, no de física— suspendería el criterio A.

**La condición «o se mide con el disco encendido» se retira**, porque el
estimador cambia: el de área se desploma a 1,8731 r_s (−27,9 %) con el disco
encendido, pero el **azimutal devuelve 104,750 px idéntico con el disco encendido
y apagado**, porque la oclusión solo puede *recortar* la región negra y un
percentil alto sobre azimutes es robusto por construcción. Medir con el disco
apagado obligaría a validar una imagen distinta de la que se publica, y además no
cubre todos los casos: el anillo de fotones recorta igual con el disco apagado.

El cambio **no es gratis y se declara**: el azimutal sobremuestrea el borde en
~+0,5 px (**+2,592 % a 320×180 con 1 spp: falla el 2 % con física perfecta**;
+0,434 % a 720p), la elección de percentil mueve el resultado de +0,189 % (p75) a
+0,902 % (p99), y **colapsa a −31,9 % con un 3 % de moteado interior**. El
estimador lleva **endurecimiento contra moteado** (racha mínima de negro o cierre
morfológico) con su número publicado, o cambia un modo de fallo por otro.

### 5.2 Lo que el criterio A fija en su enunciado

1. **D = 30 r_s y resolución nativa 1280×720.** Sin las dos, «2 %» significa
   cosas distintas en cada medición.
2. **La convención del rayo inicial**, que es el eje real de ambigüedad: base
   coordenada (lo que el shader hace) contra marco del observador estático
   (`b = D·sin ψ/√(1 − r_s/D)`), que difieren **+1,697 % a D=30 y +7,872 % a
   D=6**. El umbral del 2 % **no distingue las dos**, así que sin fijarla el
   criterio no valida la formulación del rayo inicial: solo comprueba que el
   shader y el conversor cometen el mismo error.
3. **Que la comparación no se haga con el invariante del propio shader.**
   Corregir con él vuelve el criterio **tautológico**: da −0,0000 % a toda
   distancia por construcción.
4. **El umbral de negro se deriva del suelo del cielo codificado y se publica**,
   con un **guardián que falle si la mancha toca el borde de la imagen**. El
   barrido está medido: plano de `<1` a `<8`, cruza en `<32` (el fondo estelar
   tiene luminancia media 32,3/255). Y **sin gamma** (target lineal o RGBA16F) la
   inundación se come la imagen entera: **+419 % en silencio**, salvo por el
   guardián.
5. **Se mide sobre el target offscreen nativo, antes del upscale**: el
   antialiasing del escalado cuesta −1,744 % a 320×180 y −0,290 % a 720p.

Con D, resolución y convención fijadas, el umbral se compone: **medio píxel
irreducible del estimador (0,48 % a 720p) más el margen que se decida por
encima.** No se baja a 0,5 %: ese número es exactamente el medio píxel y no deja
margen para el propio aparato.

### 5.3 Lo que el criterio E escribe antes de medir

**(a)** El estadístico es el **tiempo de CPU de la simulación** con `perf_counter`
alrededor del sistema, **no el reloj de pared del frame**, publicado junto a
`frames_sin_present`.
**(b)** La alternancia es **por bloques separados por una barrera de
sincronización de GPU**, declarando que eso rompe el «muestra a muestra» de
Constitución §4.2 y **por qué**: a 5,35–10,21 ms el trabajo de GPU del frame N
sigue en vuelo durante el N+1, así que la rama de control está contaminada por la
de tratamiento. **La magnitud de esa contaminación es hipótesis no medida** y se
declara como tal hasta que se mida en la fase.
**(c)** «Sin Gargantua» significa **con la ventana viva y presentando igual**:
comparar una rama gobernada por el vsync contra otra libre no mide contención de
bus, mide la presencia del vsync.

## 6. Lo que esta fase NO hace

- **Nada de Kerr.** Sin rotación, sin arrastre de marcos, sin sombra asimétrica.
  El Gargantua de la película tiene espín 0,6; este no, y la diferencia se declara
  en el informe con una imagen.
- **Sin compute pipelines en la RHI. Punto, y con el coste declarado** (§4.2). La
  salvedad anterior —«salvo que §4.2 lo mida necesario»— era **circular**:
  condicionaba un no-objetivo a una medición que exige construir primero
  exactamente lo que el no-objetivo veta.
- **Sin `GraphicsContext` sin superficie.** Medir sin ventana es un subsistema
  nuevo de la RHI y no entra en esta fase.
- **Sin PBR, sin tone mapping HDR completo, sin bloom.** El disco emite y ya.
- **Sin renderer espectral.** El color es cuerpo negro evaluado en el cruce; B2 se
  define sobre `g⁴` bolométrico.
- **Sin assets**: fondo estelar procedural.
- **Sin lentes de objetos que no sean el agujero.**
- **No arregla la deuda de la Fase 7** salvo lo que los criterios D y E obligan.
- **No se explora el espacio de integradores** (RKF45, Dormand-Prince). Si el paso
  fijo no cupiera, se reabre con número; hoy cabe.

## 7. La deuda de la Fase 7

- **Criterio C de la Fase 7: CERRADO por el panel de esta fase**, con tabla
  ejecutada (salida verificada idéntica, pareado intra-proceso, control nulo por
  ronda). **La Fase 7 eligió bien, pero por una razón que nunca escribió**: SAP se
  derrumba **21,7×** en régimen anisótropo, materializando **1.223.162 candidatos
  contra 24.935** de la rejilla para los mismos contactos. La excepción se
  publica: a **1.000 agentes homogéneos —la escala que la Fase 7 declara
  soportada— SAP es 2,0× más rápido**, y el punto de cruce en apelotonado depende
  de la densidad concreta (un banco dio empate, otro la rejilla ganando 1,33×).
  Recorte declarado: la variante medida es SAP con re-ordenación completa; la
  incremental por coherencia temporal no es vectorizable (Constitución §2 nivel B).
- **Deuda nueva, declarada y NO trabajo de esta fase:** la rejilla tiene un
  **suelo O(celdas) de 0,157 ms con un solo agente** (48.400 celdas para 1.000
  agentes), y cuadruplicar el lado del mundo de 110 a 440 multiplica el coste por
  **3,1×** sin añadir un agente. Por tanto «la escala soportada de v1 es 1.000
  agentes» del informe de la Fase 7 se reescribe como **«1.000 agentes en un mundo
  de 220×220»**.
- **Los 490 KB de pico por frame** de la física, con el camino de reducción
  identificado (preasignar los buffers de pares a la cota). **No toca la partida
  del suelo de celdas**: es CPU, no asignación.
- **La curva de residuo de la colisión contra estáticos**, que sigue abierta: el
  panel no la tocó.

## 8. Riesgos

- **El criterio A se mide sobre una imagen**, y ya falló dos veces (§5.1). El
  umbral sale de componer errores medidos, no de elegirlo.
- **El muestreo del fondo estelar a paso grueso.** El shader estima la dirección
  de salida con `normalize(pos2 − pos)` entre dos pasos consecutivos —una
  diferencia finita, no la dirección asintótica—. Está medido para `b_c`, para la
  deflexión y para el cruce del disco; **no para el fondo estelar**, y es el
  riesgo abierto de bajar N.
- **La deriva térmica.** Todo cociente va pareado intra-proceso con control nulo.
- **El alcance se estira solo.** Kerr, bloom, tone mapping y lentes múltiples
  están a un paso cada uno, y §6 existe para que ese paso sea explícito.

## 9. Lo que el panel NO cubrió

- **Nadie midió GPU en el panel, por diseño.** Cuatro lentes, cuatro refutadores y
  la síntesis: cero ventanas, cero `GraphicsContext`, cero ms de shader. Todo
  juicio de rendimiento descansa sobre el **sondeo previo**, hecho en exclusiva.
  Cuatro jueces en paralelo sobre una Iris Plus habrían medido la contención entre
  ellos.
- **El shader WGSL real no se ejecutó** en el panel: las lentes reimplementaron la
  física en numpy. El float32 se comprobó para `b_c`, **no** para el cruce del
  disco ni el Hermite.
- **El criterio B no se midió como imagen.** Nadie contó el anillo de Einstein ni
  las imágenes secundarias; el barrido llega al **primer** cruce. El umbral de B1
  está medido sobre imagen **sintética** y hay que rehacerlo sobre fotograma real.
- **El endurecimiento del estimador azimutal contra moteado no está implementado
  ni medido.** Se identificó el modo de fallo (−31,9 % con 3 % de moteado) pero no
  la mitigación.
- **`DepthState(ALWAYS, write=False)` contra el `DepthAttachment` del pase escena
  es hipótesis**: solo está verificado que el descriptor se construye.
- **El sesgo de contaminación del criterio E es hipótesis sin magnitud.**
- **La asignación del criterio F se midió con dobles**, no contra un device real.
  Lo que asigne wgpu-py por debajo solo puede sumar.
- **Las 274 líneas de compute son un proxy estructural**, no una implementación.
- **La comparación rejilla/SAP usa escenas sintéticas**, no la carga real de
  `games/colonia`, que apelotona 2,0× más. Y no se midió el pico de asignación de
  SAP contra el de la rejilla.
