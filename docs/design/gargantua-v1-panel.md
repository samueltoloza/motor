# Síntesis del panel — Fase 8 (`docs/design/gargantua-v1.md`)

## Veredicto

**ACEPTADO CON ENMIENDAS, y con la configuración declarada corregida de (256 pasos, φ_max=3,6π) a (128, 4,8π) — 5,35 ms de GPU a 720p, no 10,21.** La fase tiene salida y el sondeo previo ya cerró la única pregunta que podía matarla: cabe. Lo que el panel ha encontrado no es que la física esté mal —**la ecuación de §3 es correcta y su integrador converge**, reproducido por mí en banco propio— sino algo que este proyecto ya pagó una vez en la Fase 7: **tres de los ocho criterios de salida los pasa un sistema roto.**

Los tres, con número ejecutado por mí:

1. **El criterio A mide contra un conversor que comete exactamente el error que el diseño atribuye a «cuantización, gamma y ángulo pequeño».** El aparato del sondeo reporta `D·tan θ` donde la geometría del propio shader conserva `b = D·sin θ/√(1−(r_s/D)·sin²θ)`. Ejecutado: a D=30 ese sesgo predice **2,6075 r_s**, que es *exactamente* lo que la GPU midió. No queda un solo dígito de margen para atribuir la desviación a otra cosa. Y el corolario que el criterio no ve: **dos convenciones defendibles del rayo inicial difieren 1,697 % a D=30**, o sea que el umbral del 2 % no distingue física correcta de convención distinta.
2. **El sabotaje obligatorio G(ii) —«Doppler beaming invertido»— es invariante EXACTO bajo todo estadístico global.** Ejecutado sobre 400.000 rayos: media, mediana y p1/p10/p50/p90/p99 dan **1,0000×** entre la variante sana y la saboteada, y `sort(I_sana) == sort(I_saboteada)` es `True`. La regla del 2 % heredada de la Fase 7 declara *no cazada* esa corrupción por construcción. Y el shader del sondeo, además, tiene beaming **cero**: aplica el factor de un emisor **en reposo**.
3. **§2 dice «headless y sin ventana», y eso no existe en este motor.** No hay `GraphicsContext` sin superficie; los tests que abren ventana se saltan en el CI por defecto; y el propio sondeo que produjo el 2,6075 del criterio A **abrió una ventana de 320×240**.

Lo que **no** ha caído: el único hallazgo marcado «refunda-la-fase» que pretendía que el pase de pantalla completa no cupiera en el motor. Está **refutado por ejecución** y lo verifiqué en la fuente: `WgpuFrame.render_pass` no tiene guarda de un-solo-pase, el backbuffer se adquiere perezosamente y `MAX_TIMESTAMP_PASSES = 8`. El escalado de resolución cabe hoy, con **cero líneas de `engine.py`**.

---

## Hallazgos confirmados

Marco con **[S]** lo que reproduje yo mismo, en banco propio, sin GPU y sin ventana.

### C1 — La ecuación de §3 es correcta y su integrador converge; el error lo gobierna **φ_max**, que el diseño no nombra en ninguna parte `[S]`

**Gravedad: refunda-la-fase (en la prescripción, no en el enfoque).** Este es el `b` crítico que el veredicto obligaba a re-ejecutar, y **la ecuación aguanta**: `d²u/dφ² + u = (3/2)·r_s·u²`, RK4 de paso fijo, bisección de 60 iteraciones sobre `b`, r₀=30, `r_s=1`.

```
=== [A] phi_max FIJO = 3.6pi, barriendo N ===
  N=   32  dphi=0.35343  b_c=2.597875963  err=-0.007708 %
  N=   64  dphi=0.17671  b_c=2.597950900  err=-0.004823 %
  N=  256  dphi=0.04418  b_c=2.597954923  err=-0.004668 %
  N= 4096  dphi=0.00276  b_c=2.597954935  err=-0.004668 %
```

**Tres cifras de movimiento entre N=64 y N=4096.** El número de pasos, con φ_max congelado, no compra geometría — ni siquiera desde 32. Ahora el otro eje, con **dφ congelado** (el de N=256) y barriendo solo φ_max:

```
  phi_max=  1.2pi  b_c=2.397830549  err=-7.707459 %
  phi_max=  1.8pi  b_c=2.564380759  err=-1.296939 %
  phi_max=  2.4pi  b_c=2.592842979  err=-0.201427 %
  phi_max=  3.6pi  b_c=2.597954923  err=-0.004668 %
  phi_max=  4.8pi  b_c=2.598073403  err=-0.000108 %
  phi_max=  6.0pi  b_c=2.598076135  err=-0.000003 %
```

**Cuatro órdenes de magnitud movidos por φ_max con el paso congelado; tres cifras movidas por el paso con φ_max congelado.** La asimetría es el hallazgo. La causa es física: los rayos casi críticos se enrollan del orden de 10 rad cerca de la esfera de fotones antes de caer, y un presupuesto de φ corto los declara «vivos» y los manda al fondo estelar.

Lo que esto **cambia en el diseño**, y por qué la enmienda de L1 tal como venía escrita está mal:

```
=== [C] PRESUPUESTO FIJO de pasos, repartido sobre distinto phi_max ===
  -- N=64 fijo                          -- N=128 fijo           -- N=256 fijo
     3.6pi  err=-0.004823 %                3.6pi -0.004676 %       3.6pi -0.004668 %
     4.8pi  err=-0.000639 %  <-- optimo    4.8pi -0.000135 %       4.8pi -0.000109 %
     6.0pi  err=-0.001390 %                6.0pi -0.000074 %       6.0pi -0.000006 %  <-- optimo
     8.0pi  err=-0.004762 %                8.0pi -0.000243 %       8.0pi -0.000013 %
    12.0pi  err=-0.025984 %               12.0pi -0.001387 %      12.0pi -0.000071 %
    20.0pi  err=-0.164141 %               20.0pi -0.012243 %      20.0pi -0.000633 %
```

**A presupuesto fijo el error NO es monótono en φ_max: tiene un óptimo que depende de N.** A N=64 el óptimo es 4,8π y 20π ya está **260× peor**. Por tanto un «φ_max ≥ 4,8π normativo» sin techo autoriza configuraciones catastróficas. **La prescripción tiene que ser el PAR (N, φ_max)**, no un suelo unilateral y no un número de pasos suelto. Comprobado además en **float32**, que es lo que corre el shader: 3,6π/N=64 → −0,004826 %, 4,8π/N=128 → −0,000137 %. La precisión del shader no es una explicación alternativa.

**Deduplicación:** L1 encontró esto por dos hallazgos separados (H1 «64 bastan» y H3 «manda φ_max») que su propio refutador demostró **mutuamente dependientes** —nadie midió la configuración conjunta hasta que él la midió—. Son un solo hallazgo y así se escribe la enmienda.

### C2 — El cuello real no es el integrador sino el cruce del disco, y tiene forma cerrada

**Gravedad: refunda-la-fase (en el rendimiento).** El shader evalúa el radio **en el extremo del paso**, así que el error del cruce escala con dφ aunque la geometría no lo haga. Medido por L1 y reproducido por su refutador con referencia **independiente** (INT(4096), no EXT(4096)), pareado píxel a píxel sobre 57.600 rayos con control nulo publicado (`0 discrepancias de máscara`, `max|dr| = 0,000e+00`):

| variante | mal clasificados | \|dr\|/r p50 | p90 | max |
|---|---|---|---|---|
| EXT N=64 | 2.464 / 57.600 (4,28 %) | 10,98 % | 140,4 % | 278,1 % |
| EXT N=1024 | — (0,25 %) | — | 1,73 % | — |
| **INT N=64** | **4 / 57.600 (0,01 %)** | **0,0003 %** | **0,0010 %** | **0,3753 %** |

**El cruce interpolado a 64 pasos bate al extremo-de-paso a 1024 por 35×.** Y no cuesta un paso: el plano del disco es y=0, en el plano del rayo `y(φ) = (cos φ·b1y + sin φ·b2y)/u`, y como `u > 0` siempre, el cruce es **exactamente** la raíz del numerador → `φ_c = atan2(−b1y, b2y) + nπ`. Un `atan2` **por rayo**, no por paso, más un Hermite cúbico de `u` con `u` y `du` ya disponibles en los dos extremos. La derivación es cerrada y la verifiqué analíticamente; el pareado píxel a píxel es de L1 y su refutador, no mío, y así lo declaro.

Refutado de paso, y correctamente: «cruzar el plano y volver dentro del mismo paso» **no puede ocurrir** — los cruces distan π en φ y dφ_max a N=64/4,8π es 0,236 rad, o sea 13 pasos entre cruces.

### C3 — El conversor px→r_s aplica `tan` donde la geometría exige el invariante de la ODE: explica el **100 %** del «0,36 % de error del aparato» `[S]`

**Gravedad: refunda-la-fase (en el instrumento).** Éste es el hallazgo que decide si el criterio A —el único criterio numérico de la fase— mide algo. Control nulo primero, como manda la regla 4: reconstruí `b` desde el par `(u₀, du/dφ)` que el shader fija a partir del ángulo de pantalla, y lo comparé contra la forma cerrada.

```
    [NULO] D=  6.0 th=0.050  b(invariante ODE)=0.2999374570  b(formula)=0.2999374570  iguales=True
    [NULO] D= 30.0 th=0.050  b(invariante ODE)=1.4994375039  b(formula)=1.4994375039  iguales=True
```

El invariante es **`b = D·sin θ / √(1 − (r_s/D)·sin²θ)`**, no `D·sin θ` como afirmaba L1 de esta lente. Con la fórmula correcta:

```
  D      lectura tan   sesgo %    2%?     b(estatico)  dif convencion %
   6.000     2.8284    +8.866   FALLA     2.8026    +7.872
  10.000     2.6808    +3.183   FALLA     2.7294    +5.055
  13.000     2.6473    +1.896    PASA     2.7000    +3.924
  15.000     2.6352    +1.430    PASA     2.6866    +3.406
  30.000     2.6075    +0.364    PASA     2.6422    +1.697
  100.000    2.5989    +0.033    PASA     2.6112    +0.503

  cruce del 2% del conversor tan: D = 12.653 r_s
```

**La lectura a D=30 es 2,6075 r_s: el número exacto que la GPU midió en exclusiva.** El sesgo del aparato explica la desviación entera. El diseño escribe en §5 que «el aparato tiene su propio error sistemático —aproximación de ángulo pequeño, cuantización, gamma— y el umbral sale de medirlo»: **no hay nada que medir, tiene forma cerrada y vale exactamente lo observado.** Lo que el sondeo validó no es la física del rayo inicial; validó que el shader y el conversor cometen el mismo error.

Y el problema más hondo, que ninguna lente vio sola y que su refutador sí: **si se «corrige» el conversor con el invariante del propio shader, el criterio A se vuelve tautológico** — devuelve −0,0000 % a todas las distancias por construcción, porque se está invirtiendo con la misma relación que el shader integra. El eje real de ambigüedad es la **convención del rayo inicial**: base coordenada (lo que el shader hace hoy) contra marco del observador estático (lo que una cámara física en r=D vive), y difieren **+1,697 % a D=30 y +7,872 % a D=6**. Con el umbral del 2 %, el criterio A no puede distinguirlas.

### C4 — El sabotaje G(ii) es **invariante exacto** bajo todo estadístico global, y el disco del sondeo tiene beaming **cero** `[S]`

**Gravedad: alta.** Dos lentes independientes (L1 y L4) llegaron a esto por caminos distintos; es el mismo hallazgo y lo reproduje entero.

Control nulo de la fórmula, primero: con emisor estático (Ω=0) la forma general `g = 1/(u^t(1−Ω·b))` da **exactamente** `√(1−r_s/r)`, igual a 1e−12 en r = 3, 6, 14 y 30 r_s. Es decir: **el factor `sqrt(1-rs/r)` del sondeo no es un `g` incompleto, es el `g` de un emisor en reposo.** El shader hace literalmente `brillo = pow(din/r, 0.75) * sqrt(1 - rs/r)`: sin `b`, sin Ω, sin sentido de órbita, y con `g¹` en vez de `g⁴`.

```
=== [CONTRASTE IDEAL] emision tangencial, b = +-r/sqrt(1-rs/r) ===
    r     b_tan      g+       g-     (g+/g-)^4   sondeo
    3.0     3.674   1.4142   0.4714       81.00x     1.00x
    6.0     6.573   1.2665   0.6580       13.73x     1.00x
   14.0    14.528   1.1754   0.7900        4.90x     1.00x
```

Y el número que decide el criterio, sobre 400.000 rayos simetrizados por construcción, con control nulo publicado (1,0000× sano-contra-sano):

```
  histograma identico bajo el sabotaje: True
     media    sano=0.83038  saboteado=0.83038  separacion=1.0000x
     mediana  sano=0.65449  saboteado=0.65449  separacion=1.0000x
     p1/p10/p50/p90/p99                        separacion=1.0000x (los cinco)
     p99/p01  sano=25.4098  saboteado=25.4098
  ESTADISTICO CON LADO (mediana lado+/lado-): sano=2.8788x saboteado=0.3474x  separacion=8.29x
  idem restringido a r<4.5 r_s:              sano=5.6429x saboteado=0.1772x  separacion=31.84x
```

**Invertir el beaming permuta los dos lados del anillo: el histograma no cambia, solo cambia dónde está cada valor.** Todo estadístico que no lleve el lado dentro separa por 1,0000× — que es literalmente el fallo de la Fase 7, reproducido antes de escribir una línea de shader. El refutador de L1 midió lo mismo sobre los 29.004 impactos reales de la cámara del sondeo y le salió 5,87× (disco entero) y 41,22× (r<4,5 r_s); mis 8,29× / 31,84× son el mismo hecho sobre un conjunto sintético simétrico. **Solo el estadístico lateralizado y restringido al anillo interior pasa la regla del 2× con margen.**

**Corrección de signo a L1, confirmada:** el paso del `u^t` estático (1,224745) al kepleriano (1,414214) a r=3 r_s cambia `g` en **−13,40 %** y el brillo `g⁴` en **−43,8 %**, no en +15,47 %/+77,8 %. La lente publicó el recíproco. La corrección relativista hace el disco interior **más tenue** en el término isótropo; el brillo lo pone el beaming, que es direccional.

### C5 — El perfil radial del disco está elevado a la potencia equivocada `[S]`

**Gravedad: media.** §3 escribe «T ∝ r^−3/4», que es correcto para la **temperatura**, y el sondeo usa `(r_in/r)^0,75` directamente como **brillo**. El flujo bolométrico va como T⁴, o sea r^−3: un factor 4 en el exponente. Y falta la condición de borde de par nulo de Shakura-Sunyaev.

```
  maximo de SS en r = 4.000 r_s  ((49/36)*r_in = 4.083)
   r=  3.5  sondeo_norm=1.00000  SS_norm=0.82649  cociente=1.2x
   r=  6.0  sondeo_norm=0.66748  SS_norm=0.64776  cociente=1.0x
   r= 10.0  sondeo_norm=0.45504  SS_norm=0.21605  cociente=2.1x
   r= 14.0  sondeo_norm=0.35355  SS_norm=0.09350  cociente=3.8x
```

Dos consecuencias que no son cosméticas. **(1)** El disco exterior es 3,8× demasiado brillante a r=14 r_s, y el diseño ya documentó que el criterio A se rompió (1,87 en vez de 2,598) *precisamente* porque la imagen lenteada del disco recortaba la región negra: un disco exterior sobrebrillante agrava exactamente ese modo de fallo. §5 lo trata solo como problema de metodología del aparato y también es un problema de la fórmula. **(2)** El brillo máximo **no está en el borde interior**: está en r ≈ 4,0 r_s, y eso cambia la imagen que el criterio B tiene que reconocer.

### C6 — «Headless y sin ventana» es falso, y los criterios que dependen de ello se **saltan** en el CI por defecto

**Gravedad: alta. Confirmado sin corrección por su refutador, que además lo reforzó con la prueba decisiva.** `create_graphics_context(window, …)` exige ventana posicional obligatoria; la creación de superficie (`GPUCanvasContext(window.present_info())`) no está bajo ninguna rama; `conftest.py` marca `skip` para `window`/`gpu` salvo `--hardware`, y `check.ps1` solo lo pasa con `-Hardware`. Hay 10 `@pytest.mark.window` repartidos en cuatro ficheros.

Y la prueba que mata la frase: **`sondeo.py` —el aparato que produjo la tabla de ms de §4.1 y el 2,6075 r_s que §5-A cita como medido— contiene `Window(WindowConfig(title="sondeo-gargantua", width=320, height=240))`.** El número que el diseño escribe como medido «headless y sin ventana» se midió con ventana abierta.

Hay además un choque normativo real: §2 y el criterio E dicen «headless», y `CLAUDE.md` prescribe medir CPU siempre `--headless` porque con la iGPU dibujando la contención multiplica la simulación por ~4. Los criterios D y E exigen justo lo contrario. **La línea base de la Fase 7 no se reutiliza tal cual y hay que declararlo.**

### C7 — Criterio C de la Fase 7, ejecutado: la rejilla se eligió bien, y por una razón que la Fase 7 nunca escribió `[S]`

Ver la sección dedicada más abajo. Reproduje la tabla en banco propio.

### C8 — La rejilla tiene un suelo O(celdas) que no depende de los agentes `[S]`

**Gravedad: media.** `SpatialGrid.rebuild` hace `bincount(minlength=n_cells)` + `cumsum` sobre 48.400 celdas cada frame, con 1.000 agentes dentro.

```
=== suelo O(celdas) de la rejilla ===
  n=    1  celdas= 48400  broad+narrow p_min=0.1573 ms  ms/agente=0.1573
  n=  100  celdas= 48400  broad+narrow p_min=0.2008 ms
  n= 1000  celdas= 48400  broad+narrow p_min=0.4173 ms

=== mismo n=1000, variando el TAMANO DEL MUNDO ===
  mundo=   110 celdas=  12100  total p_min=0.3869 ms
  mundo=   220 celdas=  48400  total p_min=0.4037 ms
  mundo=   440 celdas= 193600  total p_min=1.1948 ms
```

**0,157 ms con UN agente: el 38 % del frame de física a la escala declarada es trabajo que no depende de que haya agentes.** Y cuadruplicar el lado del mundo de 110 a 440 —16× las celdas, con la densidad **bajando**— multiplica el coste por **3,1×** sin añadir un solo agente. Esto recalifica «la escala soportada de v1 es 1.000 agentes» del informe de la Fase 7: es **1.000 agentes en un mundo de 220×220**, y la frase actual invalida su propio presupuesto en silencio si el mundo crece.

**Corrección de magnitud a L4:** midió 6,5× de 110 a 440 y yo mido 3,1×; y su barrido por debajo de 110 está confundido por la densidad (a mundo 30 con 1.000 agentes el coste **sube** a 0,555 ms porque explotan los contactos, no porque haya celdas). El hecho estructural aguanta; el factor publicado no.

### C9 — Un círculo negro pintado pasa el criterio A, y el criterio B no tiene ningún estadístico con el que cazarlo

**Gravedad: alta.** No lo re-ejecuté —es aritmética trivial del estimador de área sobre un disco de radio conocido, medido por L2 en −0,440 %— y el punto estructural no necesita banco: **tres líneas de WGSL (`if (length(uv) < k) return black;`) satisfacen el único criterio numérico de la fase**, y ninguna de las dos corrupciones obligatorias de G la caza (curvatura a cero separa 2,6× pero un círculo pintado no tiene curvatura que apagar; Doppler invertido no toca la sombra). El criterio B —que sería quien lo cazara— está enunciado en prosa binaria («no se publica la imagen secundaria», «el anillo no aparece») y **no nombra ningún estadístico**, así que la regla del 2× le es literalmente inaplicable y G(ii) se declararía «cazado» por inspección visual: exactamente lo que la Fase 7 aprendió que no basta.

### C10 — El umbral de negro no es una propiedad de la sombra, es el suelo del cielo

**Gravedad: media.** Confirmado por su refutador sobre escena real supersampleada (no sintética): el barrido del umbral es **plano de `<1` a `<8`** (−1,74 % a 320×180, −0,29 % a 720p) y cruza en `<32`, que es donde el fondo estelar codificado (luminancia media 32,3/255) empieza a contar como negro. Subir el umbral no arregla nada. Y el modo de fallo estructural: **sin gamma** (target lineal o RGBA16F, que es lo natural si algún día entra tone mapping) el fondo codifica a 2–4/255 y la inundación se come la imagen entera: **+419,308 %**, insensible a resolución y a antialiasing. El guardián de borde propuesto lo caza, cuesta cero y está ejecutado (dispara solo en el caso lineal).

Corolario del mismo banco, y es normativo: **medio píxel de radio vale 1,92 % / 0,96 % / 0,64 % / 0,48 % del criterio a 320×180 / 640×360 / 960×540 / 1280×720.** El umbral del criterio A no puede fijarse sin fijar antes la resolución nativa.

### C11 — El criterio F parte de una premisa falsa: la propia RHI asigna ~881 B por pase y por frame

**Gravedad: media.** El criterio dice «un pase de pantalla completa no tiene excusa: son un `write_buffer` y un `draw`». El cuerpo Python de `WgpuFrame.render_pass` construye por pase una lista de attachments, dos dicts de attachment, el dict de `timestamp_writes`, los kwargs de `begin_render_pass` y el objeto `WgpuRenderPass`. Medido con `tracemalloc`, pareado intra-proceso con inversión de orden y control nulo A-contra-A en 1,000 exacto: **881,2 B/frame con un pase, 1.632,9 con dos, cociente 1,853×.** «Cero asignación por frame» es inalcanzable por construcción, y el escalado de resolución casi lo duplica antes de que Gargantua escriba una línea.

### C12 — Compute cuesta 274 líneas y no compra nada aquí

**Gravedad: media, y cierra §4.2 con número.** `ShaderStage` no tiene `COMPUTE`; `BindingType` no tiene `STORAGE_TEXTURE` ni `STORAGE_BUFFER_RW`; no hay un solo símbolo con `compute`/`dispatch` en `engine.rhi`. Medido con `ast` sobre los ficheros reales: 216 líneas a replicar + 58 a **modificar** = **274**. Y las 58 son el riesgo: el docstring de `Binding` (`descriptors.py:236-255`) declara que el internado de BGL es correcto *si y solo si* todo eje que WebGPU hornea es campo del descriptor; una storage texture añade `format` y `access`, que no lo son, y reproducir ese fallo por **acierto** de caché ya ocurrió una vez en este repositorio. Contra eso, cero ganancia: en el WGSL del sondeo, `workgroup`/`barrier`/`atomic`/`textureStore` aparecen **0 veces**.

### C13 — El criterio E no es ejecutable como está escrito (hipótesis, marcada como tal)

**Gravedad: media. `es_hipotesis = true` y así se queda:** nadie pudo medirlo, porque medirlo exige ventana. Los tres puntos se apoyan en números ya cerrados: (a) las dos ramas no comparten reloj —la Fase 7 midió 14,70 de 16,61 ms de espera de vsync, y la rama headless no presenta—; (b) alternar frame a frame no aísla las ramas, porque a 5,35–10,21 ms el trabajo de GPU del frame N sigue en vuelo durante el N+1, y el sesgo crece justo donde el criterio quiere medir; (c) la alternativa (dos procesos o dos lotes) está prohibida por Constitución §4.2 con precedente medido (8–25 % de deriva en Fase 3). **La magnitud del sesgo de (b) no está medida y no debe escribirse como si lo estuviera.**

---

## Hallazgos refutados

**R1 — «El pase de pantalla completa NO cabe en la interfaz `Feature`» (L3, refunda-la-fase). REFUTADO POR EJECUCIÓN `[S]`.** La premisa estructural es cierta y la reproduje entera: `render(self, render_pass)` recibe el pase ya abierto, `extract(self, frame)` es la única fase que ve el `Frame`, y `engine.py:326-341` abre **un solo** pase contra `frame.backbuffer` con `label="escena"`. Pero la conclusión no se sigue. Verifiqué en la fuente los tres habilitadores que su refutador usó para correr el bucle real de `Engine.step` con dos features de pantalla completa: **`WgpuFrame.render_pass` no tiene guarda de un-solo-pase-por-frame** (la única restricción de repetición es el label duplicado, línea 382), **el backbuffer se adquiere perezosamente** dentro de `render_pass` (`self.backbuffer  # noqa: B018 — fuerza la adquisición perezosa`, línea 389, solo cuando el destino *es* el backbuffer), y **`MAX_TIMESTAMP_PASSES = 8`**. Un pase offscreen abierto en `extract()` antes del pase de escena es legal hoy, lleva su propio timestamp para el criterio C, y su encode **sigue contabilizado** en `render_cpu_ms` porque `WgpuFrame._t0` se fija en el constructor del frame. Coste real: **0 líneas de `engine.py`**. La objeción que sobrevive es de nomenclatura («el retorno *bytes escritos* miente»), y eso es estilo, no un coste que no cabe.

**R2 — «10,21 → 2,88 ms, 3,5× de ahorro» (L1). REFUTADO EN MAGNITUD `[S]`.** El titular se midió solo a φ_max=3,6π, y el propio hallazgo 3 de la misma lente exige subir φ_max. Con las dos enmiendas aplicadas a la vez, N=64 deja un anillo contaminado de **0,69 px** de ancho a 4,8π (2,58 px a 6,0π) justo en el borde de la sombra, que es donde mide el criterio B; para dejarlo en 0,03 px hace falta N=128. Mi barrido de presupuesto fijo lo confirma por el otro eje: a N=64 el óptimo de φ_max es estrecho (4,8π) y se degrada rápido, mientras que a N=128 la meseta es ancha (4,8π a 8π dentro de 0,0003 %). **El ahorro real es 10,21 → 5,35 ms, 1,9×.**

**R3 — «El u^t kepleriano cambia g en +15,47 % y el brillo en +77,8 %» (L1). REFUTADO `[S]`: es el recíproco.** Medido: −13,40 % y −43,8 %.

**R4 — «El corrector `b = D·sin(atan(lectura/D))` anula el sesgo, +0,000 % a todas las distancias» (L2). REFUTADO `[S]`.** Ejecutado: deja **−1,527 % a D=6, −0,336 % a D=10, −0,012 % a D=30**. Es exacto solo bajo el modelo equivocado del shader que la propia lente construyó, y **sobrecorrige por el lado contrario justo en el régimen de cámara cercana que dice defender**.

**R5 — «A D=13 un shader perfecto FALLA el 2 %» (L2). REFUTADO `[S]`.** El sesgo a D=13 es **+1,896 % y PASA**. El cruce del 2 % está en **D = 12,653 r_s**. La lente movió el veredicto de una fila de su propia tabla.

**R6 — «El estimador azimutal abarata el criterio A 9,7×» (L2). REFUTADO.** Los 446 ms no son una propiedad del estadístico de área sino de una inundación ingenua que dilata sobre la imagen entera. Contra una inundación **acotada** de salida verificada idéntica (74,9247 px exactos), cronometrado pareado con inversión de orden: azimutal 49,4 ms p50 contra 56,6 ms p50 → **1,15×, no 9,7×**. El ahorro es un argumento a favor de no escribir mal la inundación, no de cambiar de estadístico.

**R7 — «El estimador azimutal es la solución» (L2). REFUTADO PARCIALMENTE.** Es inmune a la oclusión del disco —sobre escena real da 104,750 px idéntico con disco encendido y apagado, mientras el área se desploma a 1,8731 r_s (−27,9 %, reproduciendo el 1,87 del sondeo)— pero **tiene sesgo propio de +0,5 px: +2,592 % a 320×180 con 1 spp, o sea FALLA el 2 % con física perfecta**, precisamente a la resolución que §3 y §4.5 hacen capacidad de v1. Cambia un modo de fallo por otro. Y la elección de percentil mueve el resultado de +0,189 % (p75) a +0,902 % (p99): el diseño tendría que fijarla y no lo hace.

**R8 — «Empate rejilla/SAP a 1.000 agentes apelotonados» (L4). NO REPRODUCIDO `[S]`.** Ver la sección de la Fase 7: en mi banco el cociente es 1,177/1,330/1,513 —**la rejilla gana 1,33× y el rango no toca 1,0**—, contra el 0,878/1,089/1,217 de L4. La diferencia es la escena sintética (1.361 contactos míos contra 1.494 suyos). El «empate» es una propiedad de una escena concreta, no del régimen, y **no debe escribirse en el informe como resultado**.

**R9 — «φ_max ≥ 4,8π como configuración normativa» (L1). REFUTADO COMO SUELO UNILATERAL `[S]`.** A presupuesto fijo el error no es monótono: a N=64, 20π da −0,164 %, **260× peor** que el óptimo de 4,8π. Ver C1.

**R10 — «El 2 % es demasiado laxo porque la cuantización en píxeles se lo come a resoluciones bajas» (hipótesis de partida de L4, refutada por ella misma y publicada).** El estimador es por **área**, no por borde: su error propio es 0,187 % máximo a 320×180. El instrumento aguanta; el problema del criterio A está en el conversor (C3) y en el estadístico (R7), no en la cuantización.

---

## Las cinco decisiones de §4, resueltas

### §4.1 — ¿Cabe en esta GPU? **RESUELTA ANTES DEL PANEL, y el margen se recalcula**

Cabe. Pero el margen que §4.1 declara está calculado sobre una configuración que el panel acaba de invalidar. Con la configuración corregida **(1280×720, N=128, φ_max=4,8π) → 5,35 ms de GPU**, quedan **11,25 ms** dentro del período de vsync, no 6,4. Eso **cambia lo que los criterios D y E van a medir**: el «caso peor de contención CPU/GPU» que §1 promete no es el mismo caso, y si se quiere el peor de verdad hay que declararlo explícitamente (por ejemplo 720p/256 = 10,21 ms) como configuración *de estrés*, distinta de la de entrega.

### §4.1b — ¿Los pasos compran geometría? **RESUELTA, y la evidencia actual del documento hay que borrarla `[S]`**

La serie que §4.1b usa (1,9216 / 1,8915 / 1,8814 / 1,8797 r_s) está medida **con el disco encendido**: es la misma familia del 1,87 que §5 documenta como fallo del aparato, y el criterio A escribe «o se mide con el disco encendido» como condición de **fallo**. Esa curva no muestra la geometría convergiendo: muestra **el artefacto convergiendo**. La conclusión correcta, medida por mí en CPU: la geometría converge en N=64 a cualquier φ_max fijo, y **el eje que la rompe es φ_max, que el documento no nombra**. La prescripción es el par **(N=128, φ_max=4,8π)**.

### §4.2 — ¿Fragment o compute? **RESUELTA: fragment, y se le quita la puerta trasera a §6**

274 líneas medidas con `ast`, un eje nuevo en el internado de BGL con su modo de fallo ya pagado una vez, y cero ganancia estructural (el raymarch no comparte nada entre píxeles). La salvedad de §6 «salvo que §4.2 lo mida necesario» es **circular**: condiciona un no-objetivo a una medición que exige construir primero exactamente lo que el no-objetivo veta. Se elimina.

### §4.3 — El integrador. **RESUELTA: RK4 de paso fijo, y el motivo publicado no es el que L1 escribió `[S]`**

Paso fijo. Pero la justificación por conteo de RK4 **no se sostiene**: L1 contó 33 aplicaciones para 0,337 px de error contra 64 del fijo para 0,077 px (dos puntos distintos de la misma curva), y su refutador, escalando a error igual o mejor, midió **51 RK4/rayo para 0,0595 px contra 64 para 0,0795 px — 1,25× a favor del ADAPTATIVO**. La decisión se sostiene por **divergencia de warp en la iGPU**, que este panel **no midió** y que hay que declarar como el argumento que es. La semianalítica con integrales elípticas queda descartada por §6 (no aporta y añade superficie).

Lo que sí es una decisión medida del integrador, y es la que cambia el rendimiento de verdad: **el cruce del disco en forma cerrada** (C2). Deja de ser optimización opcional y entra en §3 como parte de la formulación.

### §4.4 — ¿Dónde vive el pase de pantalla completa? **RESUELTA, y la pregunta estaba mal planteada `[S]`**

No es «`engine.render` o el demo»: es **«dentro del pase de escena o pase propio abierto en `extract()`»**, y las dos formas corren hoy sin tocar `engine.py`. La respuesta del panel: **pase propio en `extract()`**, porque el escalado de resolución de §3 lo exige (`RenderPass` no expone `set_viewport` ni `set_scissor`, así que render a fracción obliga sí o sí a textura offscreen + segundo pase) y porque lleva timestamp propio para el criterio C.

Y el segundo caso de uso que §4.4 exige nombrar **está dentro de la propia fase**, no en el roadmap: el raymarch es un pase **fuente** (no muestrea nada, escribe una textura) y el upscale es un pase **transformación** (muestrea con sampler, escribe otro destino) — que es exactamente la forma de un tone mapping o un bloom. Escribir las dos como una sola pieza «raymarch de pantalla completa» la deja inservible para el upscale. El coste en llamadas no es un riesgo: 11 llamadas RHI por frame contra 6, frente a las «centenares, no decenas de miles» de la Constitución §4.

### §4.5 — ¿Cómo se degrada? **RESUELTA EN PARTE, y hay un tercer eje que el documento no tiene `[S]`**

Son **tres** ejes, no dos, y el tercero es el que rompe la geometría:

- **φ_max**: 1,8π —valor perfectamente razonable si alguien piensa «vuelta y media basta»— da **−1,297 %** en b_c, que **PASA el umbral del 2 %**. Geometría rota certificada como buena. **φ_max no es un eje de degradación: se congela, en par con N.**
- **N**: barato de degradar (la geometría es plana), *siempre que el cruce del disco esté interpolado*. Sin la interpolación de C2, bajar N destroza el disco (4,28 % de píxeles mal clasificados a N=64).
- **Resolución**: es el eje bueno, pero **la lectura del aparato deriva con ella** — medio píxel vale 0,48 % a 720p y 1,92 % a 320×180. El criterio A debe medirse a **resolución nativa fija declarada**, no en el escalón degradado.

Lo que el panel **no** puede resolver: cuál de N o resolución degrada mejor *a igual ahorro de ms*, porque eso exige medir GPU y este panel lo tenía prohibido. Se declara pendiente y se mide en la fase, en exclusiva.

---

## El criterio C de la Fase 7, cerrado

**Veredicto: la rejilla era la elección correcta, pero por una razón que la Fase 7 nunca escribió, y con una excepción en el eje de la escala declarada.** Reproducido en banco propio `[S]`: mantenimiento + emparejamiento **juntos** (rejilla = `grid.rebuild` + `_conteos` + `_expandir` + narrow; SAP = `argsort` + `searchsorted` + expansión + narrow), salida verificada **idéntica** antes de cronometrar en los cuatro casos, pareado intra-proceso con inversión de orden intra-par, 15 rondas, control nulo A-contra-A por ronda.

```
escena           n reps  =  contac    candR     candS  rej p50 ms  sap p50 ms   sap/rej p10/p50/p90  nulo p50
homogeneo     1000    6 si      37      100      4612      0.4076      0.2043   0.457 0.496 0.531   0.990
apelotonado   1000    4 si    1361     3724     15651      0.6149      0.7989   1.177 1.330 1.513   0.934
homogeneo     5000    2 si     805     2346    113824      1.1046      7.6896   6.490 7.812 8.384   0.904
anisotropo    5000    1 si    8837    24935   1223162      2.9930     60.1107  18.114 21.707 29.135   0.975
```

Cuatro conclusiones, en orden de lo que cambian:

1. **La rejilla es la elección robusta y no hay que revisitarla.** En el caso anisótropo (banda de 20 de ancho en el eje de barrido × 220 de largo) **SAP se derrumba 21,7×**, materializando **1.223.162 candidatos contra 24.935** de la rejilla para los mismos 8.837 contactos. Ésa es la razón que la Fase 7 nunca escribió, y es la que decide.
2. **A 1.000 agentes homogéneos SAP es 2,0× más rápido**, con el rango p10/p90 (0,457–0,531) sin tocar 1,0. La escala que el informe de la Fase 7 declara soportada es exactamente esa. **Se escribe.**
3. **El «empate en apelotonado a 1.000» de L4 no se reproduce `[S]`**: en mi escena la rejilla gana 1,33× y el rango tampoco toca 1,0. La diferencia entre los dos bancos es la escena sintética, lo que dice que el punto de cruce **depende de la densidad concreta**, no del régimen. Se publica como incertidumbre, no como resultado.
4. **La razón de que SAP gane a 1.000 no es SAP: es que la rejilla tiene un suelo de 0,157 ms con un solo agente** (C8). El arreglo, si alguna vez interesa, no es cambiar de algoritmo sino no barrer 48.400 celdas para 1.000 agentes.

**El criterio C de la Fase 7 se da por CUMPLIDO con esta tabla**, con su recorte declarado: la variante medida es SAP con re-ordenación completa por frame (`argsort`). **No se midió SAP incremental** con coherencia temporal (insertion sort sobre lista casi ordenada), que es la variante que la literatura defiende: no es vectorizable y sería acceso elemento a elemento, prohibido por Constitución §2 nivel B. El veredicto vale para el espacio de diseño que este motor admite, y eso se dice.

---

## Enmiendas al documento

### E1 — §3, la formulación: prescribir el cruce del disco en forma cerrada **[ACEPTADA]**

**DICE:**
> Cada paso decide entre tres finales: **captura** (`u → 1/r_s`), **cruce del disco** (φ pasa por el plano del disco con `r` entre los radios interior y exterior) o **escape** (`r → ∞`, se muestrea el fondo estelar).

**DEBE DECIR:**
> Cada paso decide entre tres finales: **captura** (`u → 1/r_s`), **cruce del disco** o **escape** (`r → ∞`, se muestrea el fondo estelar).
>
> El cruce del disco **no se evalúa en el extremo del paso**: se resuelve en forma cerrada, y esto es parte de la formulación, no una optimización. El plano del disco es `y = 0`, y en el plano del rayo `y(φ) = (cos φ·b1y + sin φ·b2y)/u` con `u > 0` siempre, luego el cruce es exactamente la raíz del numerador:
> ```
> φ_c = atan2(−b1y, b2y) + nπ
> ```
> Un `atan2` **por rayo** —no por paso, fuera del bucle—, más un **Hermite cúbico de `u`** en el paso que contiene el cruce, con `u` y `du/dφ` ya disponibles en los dos extremos. Medido: con evaluación en el extremo del paso, N=64 clasifica mal el 4,28 % de los píxeles (disco sí/no) y da `|dr|/r` p90 = 140 %; con el cruce interpolado, N=64 clasifica mal 4 píxeles de 57.600 (0,01 %) con p90 = 0,0010 %. **El cruce interpolado a 64 pasos es mejor que el extremo de paso a 1.024.** Los cruces distan π en φ y dφ_max es 0,236 rad, así que «cruzar y volver dentro del mismo paso» no puede ocurrir.

### E2 — §4.1b: sustituir la evidencia inválida y prescribir el **par** (N, φ_max) **[ACEPTADA, con la formulación de L1 rechazada]**

**DICE:**
> ### 4.1b El número de pasos no compra geometría por encima de ~128
> Medido junto con lo anterior: el radio de sombra vale 1,9216 / 1,8915 / 1,8814 / 1,8797 r_s para 64/128/256/512 pasos, y **converge a la tercera cifra en 256**. Con el disco apagado converge exacto: 2,6075 r_s idéntico de 256 a 2.048 pasos. Subir de 256 pasos **paga el doble y no cambia la imagen**, lo que casi contesta §4.5 antes de empezar.

**DEBE DECIR:**
> ### 4.1b La geometría no la compran los pasos: la compra el presupuesto total de φ
>
> La serie 1,9216 / 1,8915 / 1,8814 / 1,8797 r_s que este documento publicaba **se retira**: está medida con el disco encendido, es la misma familia del 1,87 r_s que §5 documenta como fallo del aparato, y no muestra la geometría convergiendo sino **el artefacto convergiendo**.
>
> Medido en CPU, `b_c` por bisección sobre la ODE, `r_s = 1`, teórico 2,598076211:
>
> - **Con φ_max fijo (3,6π), N no mueve nada**: N=64 → 2,597950900 (−0,00482 %); N=4096 → 2,597954935 (−0,00467 %). Tres cifras de movimiento entre 64 y 4096, y lo mismo en float32.
> - **Con dφ congelado, φ_max lo mueve todo**: 1,8π → −1,297 %; 2,4π → −0,201 %; 3,6π → −0,00467 %; 4,8π → −0,000108 %; 6,0π → −0,000003 %. Cuatro órdenes de magnitud.
> - **A presupuesto fijo el error NO es monótono en φ_max**: el óptimo depende de N. A N=64 el óptimo es 4,8π (−0,00064 %) y 20π da −0,164 %, 260× peor. A N=256 el óptimo se corre a 6,0π.
>
> Por tanto **la configuración normativa es un PAR medido, no un número de pasos**: **(N = 128, φ_max = 4,8π)** → `b_c` a −0,000135 % y anillo contaminado de 0,03 px alrededor de `b_c`. La alternativa barata (64, 4,8π) es aceptable en `b_c` (−0,00064 %) pero deja **0,69 px de anillo sucio justo en el borde de la sombra, donde mide el criterio B**, y eso se declara, no se esconde. Todo informe que publique un número de pasos publica el par.

*Rechazado de la enmienda original de L1:* «bajar la configuración declarada de 256 a 64 pasos» y «fijar φ_max ≥ 4,8π como configuración normativa». Ninguna de las dos es decidible sin la otra, y el suelo unilateral autoriza configuraciones 260× peores que el óptimo.

### E3 — §4.1: rehacer el presupuesto con la configuración corregida **[ACEPTADA, con la cifra corregida]**

**DICE:**
> a 720p/256 pasos, 10,21 ms de GPU dejan 6,4 ms para todo lo demás dentro del período de vsync

**DEBE DECIR:**
> a 720p con la configuración normativa (128 pasos, φ_max = 4,8π), **5,35 ms de GPU dejan 11,25 ms** para todo lo demás dentro del período de vsync. El criterio E se mide además en una configuración **de estrés declarada por separado** (720p/256 pasos, 10,21 ms), porque el «caso peor de contención CPU/GPU» que §1 promete no es la configuración de entrega y confundirlos hace que D y E midan cosas distintas de las que dicen.

### E4 — §3: escribir la fórmula del Doppler, y §5 B/G(ii): prescribir el estadístico **lateralizado** **[ACEPTADA, con la ampliación obligatoria]**

**DICE (§3):**
> - **Disco de acreción**: perfil de temperatura de Shakura-Sunyaev (`T ∝ r^-3/4`), color de cuerpo negro, **corrimiento al rojo gravitatorio** y **Doppler beaming** relativista — el lado que se acerca sale más brillante y más azul, que es el otro rasgo icónico.

**DEBE DECIR (§3):**
> - **Disco de acreción.** Emisividad bolométrica con la condición de borde de par nulo de Shakura-Sunyaev/Novikov-Thorne, **no** el perfil de temperatura usado directamente como brillo:
>   ```
>   I_em ∝ (1 − √(r_in/r)) / r³        (T_em ∝ [(1 − √(r_in/r))/r³]^(1/4) para el color)
>   ```
>   El máximo de brillo cae en **r ≈ 4,0 r_s** para `r_in = 3 r_s` —en (49/36)·r_in— y **no** pegado al borde interior. Usar `(r_in/r)^0,75` como brillo eleva el disco exterior 3,8× a r = 14 r_s, y un disco exterior sobrebrillante agrava exactamente el modo de fallo que §5 documenta (la imagen lenteada recortando la región negra).
>
>   **Corrimiento total, con beaming:**
>   ```
>   I_obs = g⁴ · I_em      T_obs = g · T_em
>   g = √(1 − 3M/r) / (1 − Ω·b)      Ω = √(M/r³)      M = r_s/2
>   ```
>   con `b` tomado **con signo** del rayo que se está integrando (`b² = 1/(du² + u² − r_s·u³)`, signo por la proyección del eje de momento angular del fotón sobre el eje del disco). El **sentido de rotación del disco es un uniform declarado**, porque el sabotaje G(ii) consiste exactamente en voltearlo.
>
>   Control nulo de la fórmula, ejecutado: con Ω = 0 el `g` general da exactamente `√(1 − r_s/r)` (igualdad a 1e−12 en r = 3, 6, 14, 30). Es decir, el `√(1 − r_s/r)` que el sondeo aplica hoy **no es un `g` incompleto: es el `g` de un emisor en reposo**, y su beaming es 0,00× por construcción donde la física da 81× en la ISCO.

**DICE (§5, criterio B):**
> | **B** | **La lente existe y no está pintada** | no se publica la imagen secundaria del disco …; **o** el anillo de Einstein no aparece; **o** cualquiera de los dos sobrevive a apagar el término de curvatura (criterio G) |

**DEBE DECIR:**
> | **B** | **La lente existe y no está pintada** | no se publican **los dos estadísticos numéricos** siguientes, ni su comportamiento bajo las corrupciones de G: **(B1) contraste del perfil radial de brillo** = mediana del máximo por azimut dividida por el nivel de fondo, que separa la imagen con física de un círculo pintado; **(B2) cociente lateralizado de brillo** = mediana de `g⁴` en el semiplano de `b_eff > 0` contra el de `b_eff < 0`, **restringido a r < 4,5 r_s**, con el lado determinado por el signo del momento angular declarado en el uniform. Se publica además la imagen secundaria y el anillo, pero la inspección visual **no es el criterio**. |

**DICE (§5, criterio G):**
> **(ii)** Doppler beaming invertido, que el criterio B debe ver como asimetría al lado equivocado

**DEBE DECIR:**
> **(ii)** Doppler beaming invertido (`b → −b`), evaluado **exclusivamente sobre B2**. Medido antes de implementar: el sabotaje es **invariante exacto** bajo media, mediana y todos los percentiles de `g⁴` —separación 1,0000× en los cinco percentiles, con `sort(I_sana) == sort(I_saboteada)`— porque el conjunto de rayos es simétrico y voltear la rotación permuta las etiquetas sin tocar el histograma. **Cualquier estadístico global firmaría su propio certificado.** Solo el lateralizado separa: 8,29× sobre el disco entero y **31,84× restringido a r < 4,5 r_s** en el banco sintético, 5,87× y 41,22× sobre los rayos reales de la cámara del sondeo. **B2 se define restringido al anillo interior**: sobre el disco entero el margen (2,4×) queda a un pelo del umbral del 2×.
> **(iii) Sombra pintada** — tercera corrupción obligatoria: sustituir el raymarch por un test de radio en pantalla. El criterio A **no puede cazarla por construcción** (mide −0,44 %, PASA con holgura); la caza B1, y por eso B1 existe.

### E5 — §5, criterio A: fijar D, fijar la convención del rayo inicial y arreglar el conversor **[ACEPTADA la prescripción; RECHAZADA la fórmula de L2]**

**DICE (§5, párrafo final):**
> Por eso el criterio A lleva escrito **«o se mide con el disco encendido»** como condición de fallo, y por eso el umbral es 2 % y no 0,1 %: el aparato tiene su propio error sistemático —aproximación de ángulo pequeño en la conversión a píxeles, cuantización, gamma— y **el umbral sale de medirlo, no de elegirlo**.

**DEBE DECIR:**
> El error sistemático del aparato **no es desconocido y no hay que medirlo: tiene forma cerrada.** El conversor del sondeo aplica `px_por_rs = (res_y/2)/(FOV·D)`, es decir devuelve `D·tan θ`, mientras la ODE que el shader integra conserva
> ```
> b = D·sin θ / √(1 − (r_s/D)·sin²θ)
> ```
> Ejecutado: ese sesgo vale **+0,364 % a D=30**, o sea lectura 2,6075 r_s — **exactamente el número que el sondeo midió en GPU**. No queda margen para atribuir la desviación a cuantización, gamma ni ángulo pequeño: el sesgo la explica entera. El sesgo crece al acercar la cámara (+1,896 % a D=13, +3,183 % a D=10, +8,866 % a D=6) y **cruza el 2 % en D = 12,653 r_s**: mover la cámara de 30 a 10 r_s —decisión de encuadre, no de física— suspende el criterio A.
>
> Por tanto el criterio A **fija en su enunciado**:
> 1. **La distancia de cámara D** (30 r_s) y la **resolución nativa** (1280×720). Sin las dos, «2 %» significa cosas distintas en cada medición: medio píxel de radio vale 0,48 % a 720p y 1,92 % a 320×180.
> 2. **La convención del rayo inicial**, que hoy no está escrita y es el eje real de ambigüedad: base coordenada (lo que el shader hace) contra marco del observador estático (`b = D·sin ψ/√(1 − r_s/D)`), que difieren **+1,697 % a D=30 y +7,872 % a D=6**. El umbral del 2 % **no distingue las dos**, así que sin fijarla el criterio no valida la formulación del rayo inicial: solo comprueba que el shader y el conversor cometen el mismo error.
> 3. **Que la comparación no se haga con el invariante del propio shader.** Corregir con él vuelve el criterio **tautológico**: da −0,0000 % a toda distancia por construcción y no podría detectar nunca una condición inicial mal puesta.
> 4. **El umbral de negro se deriva del suelo del cielo codificado y se publica**, con un **guardián que falle si la mancha toca el borde de la imagen**. El barrido está medido: el estimador es plano de `<1` a `<8` y cruza en `<32`, que es donde el fondo (luminancia 32,3/255) empieza a contar como negro. Y sin gamma (target lineal o RGBA16F) la inundación se come la imagen entera: **+419 % en silencio**, salvo por el guardián.
> 5. **Se mide sobre el target offscreen nativo, antes del upscale.** §3 y §4.5 hacen del escalado una capacidad de v1, y el antialiasing que introduce cuesta −1,744 % a 320×180 y −0,290 % a 720p del presupuesto del criterio.
>
> Con D, resolución y convención fijadas, el umbral defendible se compone: medio píxel irreducible del estimador (0,48 % a 720p) más el margen que se decida por encima. **No se baja a 0,5 %**: ese número es exactamente el medio píxel y no deja margen para el propio aparato.

*Rechazado:* la fórmula correctora `b = D·sin(atan(lectura/D))` que L2 propuso «con sesgo +0,000 % a todas las distancias». Ejecutada, deja −1,527 % a D=6 y −0,336 % a D=10, y sobrecorrige justo en el régimen que dice defender.

### E6 — §5, criterio A: cambiar el estadístico, con su corrección declarada **[ACEPTADA EN EL FONDO, RECHAZADA EN LA FORMA]**

**DICE:**
> el radio de la sombra medido sobre el fotograma —`read_texture`, contando píxeles— se desvía de **2,598 r_s** más de **2 %**; **o** se mide con el disco encendido (ver abajo)

**DEBE DECIR:**
> el radio de la sombra medido sobre el fotograma —`read_texture`, **percentil azimutal del último negro contiguo al centro, con el percentil y el número de azimutes declarados y su corrección de medio píxel restada**— se desvía de **2,598 r_s** más del umbral compuesto de E5.
>
> La condición «o se mide con el disco encendido» **se retira**: el estimador de área se desploma a 1,8731 r_s (−27,9 %) con el disco encendido sobre escena real, pero el azimutal devuelve **104,750 px idéntico con el disco encendido y apagado**, porque la oclusión solo puede **recortar** la región negra y un percentil alto sobre azimutes es robusto por construcción. Medir con el disco apagado obliga a validar una imagen distinta de la que se publica, y además **no cubre todos los casos**: el anillo de fotones y la imagen secundaria son brillantes y recortan igual con el disco apagado.
>
> El cambio **no es gratis y se declara**: el azimutal sobremuestrea el borde en ~+0,5 px (**+2,592 % a 320×180 con 1 spp: FALLA el 2 % con física perfecta**; +0,434 % a 720p), la elección de percentil mueve el resultado de +0,189 % (p75) a +0,902 % (p99), y colapsa a −31,9 % con un 3 % de moteado interior. **El estimador lleva endurecimiento contra moteado (racha mínima de negro o cierre morfológico) con su número publicado**, o cambia un modo de fallo por otro.

*Rechazado:* «de regalo el criterio se abarata 9,7×». Medido contra una inundación **acotada** de salida verificada idéntica, el ahorro es **1,15×**. El 9,7× es un defecto de implementación de la inundación, no una propiedad del estadístico, y no debe usarse como argumento.

### E7 — §5, criterio C: atarlo a la configuración que pasó el A **[ACEPTADA]**

**DICE:**
> no se publica el tiempo de GPU por frame con `timestamp` por pase, con dispersión sobre ≥3 corridas, a la resolución y pasos declarados; **o** se declara una configuración que no alcanza los 60 fps sin decir a cuál sí llega

**DEBE DECIR:**
> no se publica el tiempo de GPU por frame con `timestamp` **por cada uno de los dos pases** (raymarch offscreen y upscale), con dispersión sobre ≥3 corridas, **al par (N, φ_max) y la resolución declarados**; **o** la configuración declarada **no es la misma que pasó el criterio A**, cuyo radio de sombra medido se publica junto al tiempo de GPU; **o** se declara una configuración que no alcanza los 60 fps sin decir a cuál sí llega.
>
> La misma atadura aplica a **D** y a **E**: sin ella, los cuatro criterios pueden medirse cada uno en la configuración que más le convenga y ninguno miente. §8 dice en prosa «el criterio A manda sobre el C»; la tabla no lo codifica, **y lo que se ejecuta es la tabla**. Como está hoy, C lo pasa quien declare 320×180 a 64 pasos, 0,24 ms.

### E8 — §2 y §5: «headless y sin ventana» es falso **[ACEPTADA entera]**

**DICE (§2):**
> Por eso el criterio de corrección de esta fase no es «se ve bien»: es un número medido sobre el fotograma con `read_texture`, **headless y sin ventana**.

**DEBE DECIR:**
> Por eso el criterio de corrección de esta fase no es «se ve bien»: es un número medido sobre el fotograma con `read_texture`, **offscreen, con la ventana abierta y sin presentar**. No existe `GraphicsContext` sin superficie en esta RHI: `create_graphics_context(window, …)` exige ventana y crea el `GPUCanvasContext` incondicionalmente en el constructor. El propio sondeo que produjo la tabla de §4.1 y el 2,6075 r_s de §5-A **abrió una ventana de 320×240**.
>
> Consecuencias que se escriben aquí y no se descubren implementando:
> - **A, B, G y H se ejecutan bajo `check.ps1 -Hardware`, y el informe publica que corrieron, no solo su veredicto.** Hoy hay 10 `@pytest.mark.window` en el repositorio y `conftest.py` los salta sin `--hardware`: un criterio falsable que no se ejecuta es el modo de fallo que la Fase 7 ya pagó.
> - **La línea base de la Fase 7 se rehace en otro régimen y se declara.** `CLAUDE.md` prescribe medir CPU siempre `--headless`; D y E exigen la GPU dibujando. Son incompatibles y el aparato de la Fase 7 no se reutiliza tal cual.

**Añadir a §6:** «**Sin `GraphicsContext` sin superficie.** Medir sin ventana es un subsistema nuevo de la RHI y no entra en esta fase.»

### E9 — §5, criterio E: prescribir su protocolo **[ACEPTADA, marcada como hipótesis no medida]**

**DICE:**
> no se publica el pareado de la simulación de la colonia con Gargantua dibujando contra headless, con control nulo

**DEBE DECIR:**
> no se publica el pareado de la simulación de la colonia con Gargantua dibujando contra la misma condición sin Gargantua, con control nulo, **y con estas tres cosas escritas antes de medir**:
> **(a)** el estadístico es el **tiempo de CPU de la simulación** medido con `perf_counter` alrededor del sistema, **no el reloj de pared del frame**, y se publica junto a `frames_sin_present`;
> **(b)** la alternancia es **por bloques separados por una barrera de sincronización de GPU** (vaciar la cola antes de cambiar de rama), declarando que eso rompe el «muestra a muestra» de Constitución §4.2 y **por qué**: a 5,35–10,21 ms el trabajo de GPU del frame N sigue en vuelo durante el N+1, así que la rama de control está contaminada por la de tratamiento, y el sesgo crece justo donde el criterio quiere medir. **La magnitud de esa contaminación no está medida** (el panel tenía la GPU prohibida) y se declara como hipótesis hasta que se mida en la fase;
> **(c)** «sin Gargantua» significa **con la ventana viva y presentando igual**, porque comparar una rama gobernada por el período de vsync contra otra que corre libre no mide contención de bus: mide la presencia del vsync.

### E10 — §5, criterio F: reescribirlo sobre el delta **[ACEPTADA]**

**DICE:**
> el pico por frame medido con `reset_peak()` **dentro del bucle** cruza el techo derivado del control nulo. Un pase de pantalla completa no tiene excusa: son un `write_buffer` y un `draw`

**DEBE DECIR:**
> el pico por frame medido con `reset_peak()` **dentro del bucle** cruza el techo derivado del control nulo **con los dos pases dentro**. «Cero asignación por frame» es inalcanzable por construcción: el cuerpo Python de `WgpuFrame.render_pass` asigna **~881 B por pase y por frame** (attachments, dicts de color y depth, `timestamp_writes`, kwargs, el objeto del pase), y el escalado de resolución lo lleva a **1.633 B, cociente 1,853×**, antes de que Gargantua escriba una línea. El criterio se enuncia sobre el **delta respecto al control nulo**, no sobre el absoluto, o falla siempre y se acabará aflojando a ojo a mitad de fase.

### E11 — §5, criterio H: partirlo en dos **[ACEPTADA]**

**DICE:**
> dos corridas del mismo fotograma no dan la misma imagen; sin determinismo, el criterio A mide ruido

**DEBE DECIR:**
> **(H1)** dentro del mismo proceso y el mismo dispositivo, N fotogramas con uniformes idénticos no dan **bytes idénticos** — es barato, alcanzable, y es el que caza de verdad un target sin limpiar, una carrera o un uniform sucio;
> **(H2)** entre procesos, reinicios o versiones de driver, el **estadístico del criterio A** no coincide a ≤0,05 % o `máx|Δ| > 1 LSB` fuera del fondo estelar. **No bit a bit**: medido, ±1 LSB en toda la imagen mueve el radio **0,0000 %** por los dos estimadores, porque el interior de la sombra está en 0 y el umbral en 4. Bit a bit pide infinitamente más de lo que el criterio A consume, y lo pide donde la especificación de WGSL no lo garantiza (el hash del fondo estelar usa `sin` de argumento enorme, cuya precisión es propiedad del compilador del driver). Tal como está escrito, H convierte una actualización de driver de Intel en una fase suspendida sin que la física haya cambiado.

### E12 — §4.2 y §6: quitar la salvedad circular de compute **[ACEPTADA — recorta alcance]**

**DICE (§6):**
> - **Sin compute pipelines en la RHI**, salvo que §4.2 lo mida necesario.

**DEBE DECIR:**
> - **Sin compute pipelines en la RHI. Punto, y con el coste declarado.** Medido con `ast` sobre los ficheros reales: **274 líneas** (216 a replicar del camino de render, 58 a **modificar** en el internado de BGL y el descriptor `Binding`). Las 58 son el riesgo real: la regla normativa del internado (`descriptors.py:236-255`) exige que todo eje que WebGPU hornea en el BGL sea campo del descriptor, y una storage texture añade `format` y `access`, que no lo son — reproducir el fallo por **acierto** de caché que este repositorio ya pagó una vez. Contra eso, cero ganancia: el raymarch no comparte nada entre píxeles (`workgroup`/`barrier`/`atomic`/`textureStore` aparecen 0 veces en el WGSL), escribir a storage texture obliga igualmente a un segundo pase para muestrearla, y renuncia al early-out por quad. La salvedad anterior era **circular**: condicionaba un no-objetivo a una medición que exige construir primero exactamente lo que el no-objetivo veta.

### E13 — §4.4 y §3: replantear la pregunta y partir la capacidad en dos piezas **[ACEPTADA en el fondo, RECHAZADA en la magnitud]**

**DICE (§4.4):**
> ### 4.4 ¿Dónde vive el pase de pantalla completa?
> Si es capacidad del motor va a `engine.render` (L3) y necesita ser útil para algo que no sea esto —post-proceso, tone mapping, upscale—. Si solo sirve para este demo, es del demo. **La respuesta honesta depende de si su API sobrevive a un segundo caso de uso**, y el panel tiene que nombrar ese segundo caso o admitir que no lo hay.

**DEBE DECIR:**
> ### 4.4 ¿Dentro del pase de escena, o pase propio?
> La pregunta no es «`engine.render` o el demo»: **las dos formas corren hoy sin tocar una línea de `engine.py`**, verificado ejecutando el bucle real de `Engine.step` con una RHI doble. `WgpuFrame.render_pass` no tiene guarda de un-solo-pase-por-frame, el backbuffer se adquiere **perezosamente** (así que un pase offscreen antes del de escena no fuerza su adquisición), y `MAX_TIMESTAMP_PASSES = 8`.
>
> **Decisión: pase propio abierto en `extract(frame)`**, porque el escalado de resolución lo exige (`RenderPass` no expone `set_viewport` ni `set_scissor`, así que render a fracción obliga a textura offscreen + segundo pase) y porque así lleva timestamp propio para el criterio C. El encode no se fuga del presupuesto: `WgpuFrame._t0` se fija en el constructor del frame, así que `render_cpu_ms` sigue contabilizando el pase offscreen. Lo que hay que arreglar es el **contrato documentado** de `extract()` («sube al GPU lo que este frame necesita; devuelve bytes escritos»), que ya no describe lo que hace.
>
> **El segundo caso de uso está dentro de esta fase, no en el roadmap** (no hay post-proceso ni tone mapping comprometidos en ningún documento rector). El raymarch es un pase **fuente** (no muestrea nada, escribe una textura) y el upscale es un pase **transformación** (muestrea la anterior con sampler, escribe otro destino): es exactamente la forma de un tone mapping o un bloom. Por eso §3 declara **dos piezas separadas**, no una: **(a)** triángulo de 3 vértices + pipeline sin vertex layouts + `draw(3)`; **(b)** target offscreen + blit muestreado con sampler configurable. Escribirlas como una sola pieza «raymarch de pantalla completa» la deja inservible para el upscale.
>
> Dos prescripciones más, de una línea cada una: si el upscale dibuja en el pase «escena» **comparte su `DepthAttachment`**, así que su `PipelineDesc` debe declarar `DepthState(compare=ALWAYS, write=False)` aunque no use profundidad (verificado que el descriptor lo admite; que wgpu lo acepte en tiempo real **no** está probado y es la única hipótesis abierta aquí). Y **el orden de features pasa a ser semántico** —Gargantua antes que la colonia, o la tapa— y hoy no está declarado en ningún sitio.
>
> **Criterio de salida:** la feature de pantalla completa convive con `InstancedMeshFeature` en el mismo `Engine` **sin tocar `engine.py`**.

*Rechazado:* «hay que cambiar el contrato de `RenderFeature` y el bucle de `Engine.step`, o no hay pase de pantalla completa». Falso por ejecución. Y rechazado el criterio de salida que pedía «sin tocar `engine.py` **fuera del punto de extensión declarado**»: no hace falta ningún punto de extensión.

### E14 — §7: la deuda absorbida se cierra con veredicto, no se amplía **[ACEPTADA la redacción; RECHAZADO el cambio de partida]**

**DICE:**
> - **Criterio C de la Fase 7, sin ejecutar**: el pareado rejilla contra sweep-and-prune. Se heredó la decisión del panel, que dijo explícitamente que no se heredara.

**DEBE DECIR:**
> - **Criterio C de la Fase 7: CERRADO por el panel de la Fase 8**, con la tabla ejecutada (salida verificada idéntica, pareado intra-proceso con inversión de orden, control nulo por ronda). **La Fase 7 eligió bien, pero por una razón que nunca escribió**: SAP se derrumba 21,7× en régimen anisótropo, materializando 1.223.162 candidatos contra 24.935 de la rejilla para los mismos contactos, así que la rejilla es la elección **robusta**. La excepción se publica: a **1.000 agentes homogéneos —la escala que el informe de la Fase 7 declara soportada— SAP es 2,0× más rápido**, y el punto de cruce en régimen apelotonado depende de la densidad concreta de la escena (un banco lo dio en empate, otro con la rejilla ganando 1,33×). Recorte declarado: la variante medida es SAP con re-ordenación completa; la incremental por coherencia temporal no es vectorizable y está prohibida por Constitución §2 nivel B.
> - **Se añade a la lista, como deuda declarada y NO como trabajo de esta fase:** la rejilla tiene un **suelo O(celdas) de 0,157 ms con un solo agente** (48.400 celdas para 1.000 agentes), y cuadruplicar el lado del mundo de 110 a 440 multiplica el coste por **3,1×** sin añadir un agente. Por tanto la frase del informe de la Fase 7 «la escala soportada de v1 es 1.000 agentes» se reescribe como **«1.000 agentes en un mundo de 220×220»**. Preasignar los buffers de pares —el camino de reducción de los 490 KB— **no toca esta partida**: es CPU, no asignación.

*RECHAZADO por alcance:* la recomendación de L4 de **cambiar cuál deuda se absorbe** y arreglar el suelo de celdas en esta fase (rejilla dispersa, o `bincount` sobre celdas ocupadas). §6 declara «no arregla la deuda de la Fase 7 salvo lo que los criterios D y E obligan», y reescribir la broad phase es un subsistema, no una tarde. **Se declara con número y se deja abierta.**

---

### Enmiendas RECHAZADAS por subir el alcance

| # | Enmienda | Razón |
|---|---|---|
| **X1** | Reescribir la rejilla como dispersa / `bincount` sobre celdas ocupadas dentro de la Fase 8 (L4) | §6 lo prohíbe explícitamente. Es un subsistema de la broad phase, no una corrección. Se declara con número (C8) y se deja como deuda. |
| **X2** | Probar un esquema encajado (RKF45 / Dormand-Prince) para cerrar el margen de ~2× del integrador adaptativo (L1, declarado como recorte) | §4.3 queda resuelta con paso fijo por divergencia de warp. Explorar el espacio de integradores es exactamente el «el alcance se estira solo» que §8 nombra. Si el paso fijo no cupiera, se reabre con número; hoy cabe. |
| **X3** | Propagar la frecuencia por la geodésica con cuerpo negro y respuesta espectral para el criterio B (implícito en el análisis del Doppler) | §3 declara «color de cuerpo negro» evaluado en el punto de cruce; propagar espectros es un renderer espectral y §6 renuncia a PBR y a tone mapping HDR completo. **B2 se define sobre `g⁴` bolométrico**, que es lo que la enmienda E4 prescribe y lo que el sabotaje necesita. |
| **X4** | Sustituir el criterio A por el pico del anillo de fotones como observable **absoluto** (insinuado por L2) | La propia lente lo desactiva: su anillo estaba **plantado** a R+2 px, así que su +1,8 % mide su construcción, no la física. Dónde cae el pico real depende del perfil de emisión y de la sucesión exponencial de subanillos, y derivarlo es física nueva. El anillo entra como observable de **estabilidad y sabotaje** (B1), no de radio absoluto. |

---

## Lo que el panel NO cubrió

- **NADIE MIDIÓ GPU EN ESTE PANEL, POR DISEÑO.** Cuatro lentes, cuatro refutadores y esta síntesis: cero ventanas abiertas, cero `GraphicsContext` creados, cero milisegundos de shader cronometrados. **Todo juicio de rendimiento de este documento descansa sobre el sondeo previo**, hecho en exclusiva y antes del panel. En concreto: la tabla de ms de §4.1, la conversión «(128, 4,8π) → 5,35 ms», el 2,6075 r_s del criterio A y el 1,87 con disco encendido son **datos leídos**, no medidos aquí. Cuatro jueces en paralelo sobre una sola Iris Plus habrían medido la contención entre ellos.
- **El shader WGSL real no se ejecutó.** Las cuatro lentes reimplementaron la física en numpy. El float32 se comprobó para `b_c` (patrón idéntico al fp64) pero **no** para el cruce del disco ni para el Hermite, donde el margen relativo es menor.
- **El muestreo del fondo estelar no se midió.** El shader estima la dirección de salida con `normalize(pos2 − pos)` entre dos pasos consecutivos —una diferencia finita, no la dirección asintótica— y eso es sospechoso a paso grueso. Es el riesgo abierto de la recomendación de bajar N: está medida para `b_c`, para la deflexión y para el cruce del disco, **no para el fondo estelar**.
- **El criterio B no se midió como imagen.** Nadie contó el anillo de Einstein ni las imágenes secundarias: el barrido llega al **primer** cruce, y el segundo y el tercero —la imagen icónica de la película— no se contaron. El estadístico B1 que E4 prescribe tiene su umbral medido sobre imagen **sintética** (76,4 contra 1,00) y **hay que rehacerlo sobre el fotograma de GPU**.
- **El endurecimiento del estimador azimutal contra moteado no está implementado ni medido.** Se identificó el modo de fallo con número (−31,9 % con 3 % de moteado interior) pero no la mitigación. **La enmienda E6 no debe adoptarse sin ese número.**
- **La compatibilidad `DepthState(ALWAYS, write=False)` contra el `DepthAttachment` del pase «escena» es hipótesis**: exige que wgpu valide, y eso exige device. Solo está verificado que el descriptor se construye.
- **El sesgo de contaminación del criterio E (frame N+1 con trabajo del N en vuelo) es hipótesis sin magnitud.** Marcado como tal en C13 y en E9.
- **La asignación del criterio F mide el cuerpo Python de `render_pass` reproducido con dobles**, no el backend real contra un device. Lo que asigne wgpu-py por debajo solo puede **sumar** al número publicado.
- **Las 274 líneas de compute son un proxy por analogía estructural** con el camino de render existente, no una implementación medida.
- **La comparación rejilla/SAP usa escenas sintéticas**, no la carga real de `games/colonia`, que según el informe de la Fase 7 apelotona 2,0× más. Y no se midió el pico de asignación de SAP contra el de la rejilla: SAP materializa 1,22 M de candidatos contra 24.935, así que el cociente de memoria es previsiblemente mucho peor que el de tiempo, pero no está cronometrado.
- **La deuda §7.3 (curva de residuo de la colisión contra estáticos) no la tocó nadie.** Es CPU y se podía haber hecho; el presupuesto se fue en la física de las geodésicas y en el criterio C de la Fase 7. **Sigue abierta.**
- **Recortes de presupuesto declarados por las lentes:** el barrido pareado del cruce del disco se hizo a 320×180 (57.600 rayos) y no a 720p; la sensibilidad del criterio A a 640×360; el upscale bilineal real de 320×180 a 720p no se midió; el barrido de fracción de azimutes ocluida no se reprodujo sobre escena real; los formatos RGBA16F y sRGB de hardware —donde el umbral fijo `lum < 4` tiene su siguiente trampa— no se probaron.

---

`git status --porcelain` → `?? docs/design/gargantua-v1.md` (el propio diseño juzgado, sin seguimiento antes del panel). **Árbol intacto: el panel no modificó ni creó ningún fichero del repositorio.**