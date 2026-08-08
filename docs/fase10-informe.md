# Fase 10 — informe

**Once subsistemas. Diez criterios obtenidos, uno no obtenido.** El que falla es
el cuarto subcriterio de C5, y falla por la razón por la que el panel lo exigió:
el mundo no es la partida. Está medido, localizado y declarado como deuda.

Diseño: [fase10-v2.md](design/fase10-v2.md), enmendado por
[su panel](design/fase10-v1-panel.md). Revisión adversarial:
[fase10-revision.md](fase10-revision.md), con sus **24 hallazgos cerrados**.
**636 tests** con `--hardware`.

---

## 1. Qué se entregó

| # | Subsistema | Módulo | Criterio |
|---|---|---|---|
| 0 | Pases y destino de escena | `engine.render.passes`, `engine.runtime` | C0 ✅ |
| 1 | Compute pipelines | `engine.rhi`, `engine.compute` | C1 ✅ |
| 2 | Picking | `engine.picking` | C2 ✅ |
| 3 | UI interactiva | `engine.ui` | C3 ✅ |
| 4 | Audio espacial | `engine.audio` + [ADR-0007](adr/ADR-0007-audio.md) | C4 ✅ |
| 5 | Guardado/carga | `engine.serial`, `World.snapshot()` | C5 **(a)(b)(c) ✅ · (d) ❌** |
| 6 | Sombras | `engine.render.shadow` | C6 ✅ |
| 7 | PBR | `engine.render.pbr` | C7 ✅ |
| 8 | Post-proceso / HDR | `engine.render.post` | C8 ✅ |
| 9 | Raymarcher del motor | `engine.render.raymarch` | C9 ✅ |
| 10 | Iluminación | `engine.light` | C10 ✅ |
| — | Presupuesto | — | C11a ✅ · C11b ✅ |

El diseño agrupaba en seis unidades de diferimiento. **No se difirió ninguna.**

---

## 2. Los números

Todos reproducidos el 2026-08-07 sobre la máquina de referencia (i7-1065G7 +
Iris Plus, portátil pasivo). Los deterministas salen clavados; los tiempos van
con su banda y su configuración.

### C0 — Pases y destino

El plan de pases declarado coincide con el ejecutado en el slice de cinco pases
(`picking`, `shadow`, `gargantua`, `scene`, `post`). El sabotaje —dos features
con las etapas intercambiadas— cambia el reparto del plan y lo caza tanto la
comparación declarado/ejecutado como la guarda de `render_in`.

Escena HDR verificada de punta a punta: `(4,0 · 2,0 · 0,5)` sobreviven en F16 y
el control en UNORM8 los colapsa ambos en 255. `MAX_TIMESTAMP_PASSES` sube de 8
a 16: doce pases en un frame se miden los doce, con el límite viejo se perdían
cuatro.

### C1 — Compute

| Medida | Valor |
|---|---|
| Error del kernel contra numpy en float64 | **1,905 × 10⁻⁷** |
| Control nulo (dos órdenes de suma de numpy) | **1,608 × 10⁻⁷** = 1,83 eps |
| Tolerancia declarada del kernel | 1 × 10⁻⁵ |
| Compute p50 (reducción de identificadores) | **2,03 ms** [1,63 … 2,26] |
| CPU p50 (buffer entero de 1280×720) | **3,58 ms** [3,45 … 5,00] |
| Cociente compute/CPU | **0,45** [0,41 … 0,65] |

El error del kernel es **menor que el desacuerdo entre dos sumas correctas de
numpy**: por eso la tolerancia es del kernel y no del eps del formato. El
compute gana ~1,8× y no dos órdenes de magnitud, porque `read_buffer` es
bloqueante y la sincronización se come lo que se ahorra en transferencia.

### C2 — Picking

512 clics, **0 desajustes**, contra el fotograma de color leído aparte. Los tres
sabotajes separan: desplazamiento de un píxel, buffer del frame anterior, y el
pase que corre sin escribir. Coste del pase: **+0,024 ms** de GPU
[+0,022 … +0,027] y **+0,106 ms** de encode [+0,060 … +0,167], 20 rondas pares
con inversión de orden.

### C3 — UI

256 clics, **0 errores** sobre 200 widgets **con solapes**. `hit()` cuesta
**15,2 µs** por clic contra los 1.695,6 µs del readback: **111×**, del orden del
73× que midió el panel. El sabotaje —invertir el orden de resolución— cambia más
de un cuarto de las resoluciones con solapes y **cero** con widgets disjuntos, y
hay un test que lo demuestra: es la justificación ejecutada de por qué el banco
necesita solapes.

### C4 — Audio

| Medida | Valor |
|---|---|
| Azimut, peor error sobre `[−90°, +90°]` (37 puntos, del búfer) | **4,06 × 10⁻⁶°** |
| Potencia total de la ley sana | **0,000000 dB** |
| Agujero de la ley lineal (sabotaje) | **3,0103 dB** |
| *Underruns* con el motor alimentando | **0 de 226** (3 corridas) |
| *Underruns* del brazo nulo | **100 %** |
| Coste del hilo sobre la simulación (mediana) | +0,5 % a +5,4 % |

El coste sobre la simulación va con su matiz: en la mediana está en la
dispersión de la máquina, pero el **p90 se ensancha** (1,56–1,73 ms con audio
contra 1,19–1,35 sin él). El GIL se cruza 225 veces por segundo para copiar
2 KiB y eso se ve en la cola, no en el centro.

### C5 — Guardado y carga

Subcriterios (a), (b) y (c): **obtenidos**. Bit-idéntico por checksum, ciclo
convergente en el primer paso (fichero byte a byte igual), y orden de arquetipos
indiferente. Los tres sabotajes de la enmienda E5 —omitir un componente, las
versiones o la free-list— cambian la huella, más un cuarto que se añadió:
reordenar la free-list.

**Subcriterio (d): NO OBTENIDO.** Ver §4.

### C6 — Sombras

Escena analítica: con la luz a 45°, `x_sombra = p.x + p.y`, así que el borde cae
en **x = 3,0 exacto**. Medido por cruce del 50 % con resolución subpíxel:

| Configuración | Error de borde | Moteado |
|---|---|---|
| Sana | **−0,781 px** (puerta 1 px) | 0,00 % |
| Acné (sesgo 0 / 0) | **+140,515 px** | **57,63 %** |
| Despegue (0,05 / 0,5) | **−80,000 px** | 0,00 % |

Separación **180×** y **102×** contra el 2× que exige la regla. Hallazgo que
fijó el sesgo por omisión: **el sesgo de profundidad no mueve el borde** —0,0015
y 0,0030 dan +0,000 px los dos— porque desplaza el punto a lo largo de la luz, y
eso no cambia dónde proyecta; el de normal lo mueve **su propia magnitud**.

**Campaña de mutación posterior** ([informe](fase10-mutacion-shadow.md)): 11 de
20, hoy **16 de 20**. Se le escapaban el eje U del mapa —invisible porque el
oclusor estaba en z = 0, la simetría de la escena— y el **signo** del sesgo de
normal, que mueve el borde 1,48 px y cabe dos veces bajo la puerta de 1 px. Y
dejó un resultado que no favorece: los dos sesgos son **redundantes** en todo lo
que el banco mide (deuda #6).

### C7 — PBR

Horno blanco, α ∈ [0,05 … 1,0], 1.024 muestras por punto:

| α | Compensado | Sin compensar (sabotaje) |
|---|---|---|
| 0,052 | 1,00000 (0,0000 %) | 0,99756 (**0,2441 %**) |
| 0,501 | 0,99951 (0,0488 %) | 0,68652 (31,3477 %) |
| 0,998 | 0,99463 (0,5371 %) | 0,30762 (**69,2383 %**) |

Error máximo del sano: **0,5366 %** contra una puerta del 1,5 %. Y el número que
hay que leer dos veces: a α=0,05 el sabotaje se desvía 0,2441 %, **por debajo de
la propia puerta**. Medido solo ahí, un BRDF sin compensación multi-rebote
aprobaría — por eso el barrido de rugosidad no es un adorno del criterio, es el
criterio.

**Campaña de mutación posterior** ([informe](fase10-mutacion-pbr.md)): el banco
de este criterio cazaba **10 de 20** defectos plausibles. El horno mide energía
integrada, y el muestreo por importancia **cancela la D analíticamente**, así que
`ndf_ggx` no llegaba a ejecutarse por el camino del criterio; y con F0 = 1
Schlick devuelve 1 sea cual sea su exponente. Se añadieron seis sondas contra
valores cerrados —la del espejo vale **0,25/(π·α²)** exacto— y hoy caza **19 de
20**, con el superviviente medido: quitar el filtrado bilineal de la tabla lleva
el error de 0,5366 % a 0,6311 %, aún a menos de la mitad de la puerta.

**Y el PBR pasa a ser por material** (deuda #2, pagada): dos rugosidades en una
sola llamada de dibujo, 0,036 contra 1,087. Los parámetros de escena se quedan
como respaldo de los materiales que no declaran el suyo.

### C8 — Post-proceso / HDR

| Medida | Valor | Puerta |
|---|---|---|
| Curva una vez, F16 | **0,0594 %** | 0,5 % |
| Curva dos veces (sabotaje) | **46,8750 %** | separación 789× |
| Destino sRGB8 vs `srgb(curva(x))·255` | **0,65 niveles** | ≤ 1,5 |
| Doble gamma forzada (sabotaje) | **73,14 niveles** | separación 112× |

Se entregan **dos** curvas declaradas —Reinhard extendido y ACES—, cada una con
su referencia analítica, y el criterio barre las dos.

### C9 — Raymarcher

`games/gargantua/gargantua.py` baja de **566 a 116 líneas**, con cero WGSL, cero
creación de pipeline y cero apertura de pase, verificado contando sobre el
fuente y por AST. Radio de sombra a 1280×720 sobre el fotograma nativo:
**2,5968 r_s**, desviación **−0,0475 %** contra una puerta de ±0,49 % — y el
suelo del estimador (medio píxel) es 0,4878 %, o sea que la desviación está diez
veces por debajo de lo que el instrumento resuelve.

El segundo raymarcher —SDF de esferas, uniforme de 4 f32 contra los 28 de
Schwarzschild— vive en el test **sin tocar `engine.render`**. Es lo único que
distingue una generalización de un renombrado.

### C10 — Iluminación

`E·d²` sobre una década (256 puntos, 1,0 → 10,0):

| Modelo | Desviación máxima |
|---|---|
| `1/d²` | **0,0950 %** (puerta 1 %) |
| `1/d` (sabotaje) | **894,9171 %** |

El 0,0950 % **coincide con el suelo de cuantización de F16**: el error del
modelo está por debajo de lo que el instrumento distingue. Separación 9.420×.

### C11a — Presupuesto absoluto de Python

Brazo **headless**, escala declarada de la Fase 7 (1.000 agentes, mundo 220×220,
física on), 400 frames tras 30 de calentamiento:

| Corrida | `python_total` p50 | p99 | Suelo p50 |
|---|---|---|---|
| 1 | **1,6348 ms** | 5,6422 | 1,8171 |
| 2 | **1,5067 ms** | 5,7874 | 1,7768 |

**Puerta: ≤ 6,0 ms sobre la mediana. Obtenido con 3,7× de margen.** El p99 se
publica como dispersión y no como umbral (Constitución §4.1).

Qué queda fuera de este brazo por no correr sin GPU, como exige la cláusula:
sombras, PBR, post/HDR, picking, el raymarcher y el pase de identificadores.
Todos ellos son trabajo de GPU y ninguno consume presupuesto de CPU en headless.

**El slice a 20.000 agentes sigue fuera de presupuesto (35,90–42,87 ms). Es
deuda heredada de la Fase 6b y así se declara, no resultado de esta fase.**

### C11b — Cociente GPU/CPU y veredicto `manda`

Dos configuraciones, las dos sin el raymarcher, las dos con las guardas del
instrumento limpias (`gpu_timestamp_overflow = 0`, `gpu_timings_dropped = 0`,
cobertura 1,0 — todos los pases abiertos fueron medidos):

**Slice de la colonia** (1.000 agentes, con ventana, un pase de escena):

| Corrida | CPU p50 | GPU total p50 | Cociente | Veredicto |
|---|---|---|---|---|
| 1 | 2,7805 ms | 0,2148 ms | 0,0773 | cpu |
| 2 | 2,8416 ms | 0,2227 ms | 0,0784 | cpu |
| 3 | — | 0,2207 ms | 0,0793 | cpu |

**Slice completo de la Fase 10** (1280×720, cinco pases, sin contar `gargantua`
ni la generación de la tabla BRDF, que es de arranque):

| Corrida | CPU p50 | GPU sin raymarcher | Cociente | Veredicto |
|---|---|---|---|---|
| 1 | 1,7085 ms | 1,0547 ms | 0,6173 | cpu |
| 2 | 1,7007 ms | 1,0572 ms | 0,6217 | cpu |

Desglose por pase de la segunda: `scene` 0,669 · `post` 0,272 · `picking` 0,050 ·
`shadow` 0,040 · `picking-reduce` 0,027 ms.

**MANDA LA CPU, en las dos configuraciones y en las cinco corridas.** Pero el
número se ha movido de sitio: en la Fase 6b el cociente era 0,056–0,069 y ahora,
con cinco pases y el camino HDR, es **0,62**. Sigue mandando la CPU, y sigue
mandando por un factor 1,6 en vez de por 16. **El riesgo que el diseño declaró
—«la GPU pasa a mandar»— no se ha materializado, pero se ha acercado un orden de
magnitud.** El raymarcher, medido en su banco, cuesta 3,91 ms él solo: con él
dentro el veredicto se invierte, que es exactamente por lo que el panel exigió
sacarlo de esta cláusula.

---

## 3. El slice: los once juntos

`games/gargantua/completo.py` compone los once subsistemas sobre la misma
escena, y `tests/test_slice_completo.py` comprueba la integración: la secuencia
declarada se ejecuta, cada subsistema deja su contador distinto de cero en el
mismo frame, el clic en un botón no llega al mundo, seleccionar un cuerpo mueve
el azimut del audio, y la partida sobrevive al viaje.

**Cuatro defectos que solo salieron al juntarlos**, ninguno visible desde su
criterio aislado:

1. La profundidad del anillo de audio la ata **el productor**, no el consumidor:
   4 bloques daban 5,79 % de *underruns*, 8 dan 0,00 %. El ADR-0007 §4 queda
   enmendado con la medición.
2. Abrir el flujo de audio antes de `engine.start()` cuenta la compilación de
   pipelines y la tabla BRDF como *underruns* del frame loop: 7,77 % que era el
   arranque.
3. Un readback bloqueante en el frame loop mata el audio: 21/296 bloques contra
   2/282 usando el camino de compute.
4. Encadenar varias consultas `pick_id` en un frame hace lo mismo: 18/296 contra
   6/379 con una por frame.

Y el auditor de frontera del slice cazó que el juego tocaba `_pbr_dirty`: se
añadió `InstancedMeshFeature.set_pbr()`, que además permite **apagarlo**, cosa
que antes no se podía.

### Modo cine

`games/gargantua/cine.py` añade acumulación temporal con jitter de Halton, ACES
y dither. Coste medido con **la cámara de ese módulo** (D = 34 r_s, incl. 0,16):

| Objetivo | N | GPU p50 del raymarch |
|---|---|---|
| 1440p nativo | 128 | **14,69 ms** |
| 4K nativo | 256 | **58,50 ms** |

Convergencia de la acumulación (RMSE contra referencia de 256 spp, en % de su
media): 1 spp **7,03** · 4 spp 4,01 · 16 spp 1,36 · 64 spp **0,43**.

---

## 4. Lo que NO se obtuvo

### C5 subcriterio (d): el comportamiento tras cargar diverge

Banco: `benchmarks/c5_conductual.py`, artefacto en
[fase10-c5d.json](fase10-c5d.json). 400 agentes del slice de la colonia, 60
frames, guardar, 120 frames más. **El estado ECS cargado es idéntico al
guardado** (checksum `07df05a86abe004f`, verificado antes de simular).
Determinista en tres corridas.

| Brazo | Divergen | Desplaz. máx | Acciones distintas |
|---|---|---|---|
| Motor de hoy (`Engine.load_game()`) | **15 / 400 (3,75 %)** | 1,169 | **0** |
| Sin restaurar el reloj (`load()` de L2) | 21 / 400 (5,25 %) | 5,250 | 2 |
| Scratch **reiniciado** | **216 / 400 (54,00 %)** | 19,831 | 9 |

Dos culpables, **ninguno en el mundo**:

1. **El contador de frame del `Engine`.** `asignar_objetivos` reconstruye la
   rejilla con `ctx.frame % N` y `decidir` trocea por turnos marcando con
   `int(ctx.frame)`. Un mundo cargado empezaba en el frame 0 y ejecutaba otra
   fase del troceado. Explicaba el **29 %** de la divergencia. **Corregido**:
   ver §4.1.
2. **El scratch de módulo del gameplay**, que es el resto. Y el control enseña
   algo que no esperaba: **reiniciarlo lo empeora diez veces**. El scratch no es
   basura que convenga limpiar: es estado del que la simulación depende, y ni
   conservarlo ni borrarlo reproduce el brazo vivo.

**El formato de guardado no tiene defecto.** Lo que falla es la premisa de que
el mundo sea la partida — exactamente lo que el panel predijo, y por lo que
exigió un subcriterio conductual en vez de conformarse con el checksum. Es el
único de los cuatro que puede fallar, y falla.

### 4.1 — El contador de frame ya viaja (enmienda posterior al cierre)

El formato pasa a **W02**: el índice de frame va al final del fichero, y como es
un sufijo, los W01 se siguen montando (con frame 0, que es lo que significaban).
`engine.serial` sigue siendo L2 —`save(world, ruta, *, frame_index=0)` recibe el
contador, no lo va a buscar—, y `Engine.save_game()` / `load_game()` son el par
que lo rellena y lo restaura solo. `FrameClock.restore()` coloca el contador
**sin tocar `_last` ni `start_time`**: el rato que costó cargar no puede entrar
en el dt del siguiente frame ni en el p99.

Efecto medido sobre el mismo banco: **21 → 15 agentes de 400**, y las **acciones
distintas caen de 2 a 0**. El subcriterio (d) **sigue sin obtenerse**: el 3,75 %
restante es scratch de módulo del gameplay, y no lo puede arreglar el motor.

El banco del arreglo (`tests/test_serial.py::TestContadorDeFrame`) tiene brazo de
control obligatorio: el mismo mundo cargado con `load()` a pelo **tiene que
divergir**, o el test estaría aprobándose a sí mismo. Y ahí salieron los casos
noveno y décimo de banco que esconde su propia mutación: con 60 frames antes de
guardar los dos brazos caen en el mismo turno del troceado, y con 120 después
cada entidad se mueve 40 veces empiece donde empiece. **Dos veces seguidas el
banco aprobaba sin el arreglo.** Ahora son 61 y 121, y por escrito.

---

## 5. Revisión adversarial

[Informe completo](fase10-revision.md). Panel de 13 agentes: seis buscadores con
ángulos distintos, un refutador por ángulo con sesgo «refutado si hay duda», y
una síntesis. **24 hallazgos confirmados**, ninguno intacto: el refutador tumbó
la mitad grave de siete, corrigió cinco números y bajó nueve gravedades.

La clase de defecto que domina no es el fallo ruidoso: es **el observable que
miente sin lanzar**.

**Corregidos: el crítico y los tres altos.**

- **Crítico** — `PickingFeature` leía los recuentos de instancias del frame
  anterior. La causa raíz no estaba en el picking: el `Engine` extrae en orden
  de **registro** y dibuja en orden de **etapa**. Medido: el primer frame
  escribía **0 téxeles de 65.536** con ocho cuerpos en pantalla, y en el frame
  de un spawn el 4,05 % del búfer resolvía a *otra entidad viva y plausible*.
  Corregido escribiendo los identificadores base en `render()`, que ocurre
  después de todas las extracciones por construcción.
- **Alto** — `executed_passes` conservaba el frame anterior cuando
  `begin_frame()` devuelve `None`: C0 podía dar **verde sobre un frame que no
  ocurrió**.
- **Alto** — `read_texture_region` devolvía píxeles de otra columna cerca del
  borde derecho. Ahora recorta el bloque alineado y devuelve la región pedida.
- **Alto** — la ceguera del primer frame, subcaso del crítico.

### Diez bancos que escondían su propia mutación

Es el patrón de esta fase, y hay que decirlo entero. Cuatro los encontré yo
durante la implementación —`N = 2²⁰` múltiplo del workgroup, escena de un solo
grupo de malla, capacidades de tabla coincidentes, y un test de resize que leía
el búfer equivocado— y **cuatro más los encontró el panel**: `x = 600` sobre
1280 (el único que no entra en la rama de realineado), z iguales en el test de
bordes de la UI, `test_audio` importando las constantes del dominio que dice
verificar, y el control de `test_serial` usando un arquetipo de la misma firma.
**Y dos más al arreglar el contador de frame** (§4.1), ya con el patrón
identificado y buscándolo a propósito: 60 frames antes de guardar y 120 después,
los dos múltiplos del troceado, los dos haciendo converger el brazo de control.

Diez veces no es mala suerte: es que **elegir el caso cómodo es el modo por
defecto**. La regla que queda escrita: al montar un banco, elegir el caso que
hace que el defecto se note, y escribir por qué ese caso y no otro.

### Y dos números publicados que eran irreproducibles

Ninguno de los quince números de GPU era incorrecto, pero dos no se podían
reproducir: el coste del raymarcher estaba medido **con otra cámara** (15,79 ms
con la del demo de la Fase 8, 14,64 con la del módulo de cine), y C1 se publicó
**sin dispersión** (el 0,5432 cae dentro del rango medido [0,41 … 0,65], pero un
número de una sola corrida en esta máquina es lo mismo que no tener número).

**Regla que esto añade a la Constitución §4.3**: un tiempo sin la configuración
que lo produce es tan irreproducible como uno sin banda.

---

## 6. Deuda declarada

**De esta fase:**

1. **C5(d) no obtenido**, aunque más pequeño: 15 de 400 agentes tras hacer
   viajar el contador de frame (§4.1). Lo que queda es **scratch de módulo del
   gameplay**, que no es enumerable desde el motor —`_limpiar_scratch()` del
   banco lo enumera a mano, y esa enumeración a mano *es* el hallazgo—. Cerrarlo
   pide que el gameplay declare su estado, no que el formato guarde más cosas.
2. ~~PBR con parámetros de escena, no por material.~~ **Pagada**, y sin tocar el
   `u32` de `clase|capa`: la solución no era hacerle sitio sino **no meterlo
   ahí**. `MaterialTable` gana una tabla **paralela** de
   `(metalicidad, rugosidad, declarado, relleno)` por material lógico, indexada
   con el mismo slot. Las dos entradas tienen vidas distintas —`clase|capa` la
   reescribe `sync()` cada vez que una textura acaba de cargar; el acabado lo
   pone el juego una vez— y compartir palabra significaba que recolocar una
   textura pisara el material, un fallo que solo aparece con carga asíncrona.

   El shader elige `select(escena, material, declarado)`: **la escena sigue
   siendo el respaldo**, así que declarar el acabado de un material no obliga a
   declarar los dieciséis. Criterio: dos rugosidades distintas en **una sola
   llamada de dibujo** (0,036 contra 1,087, treinta veces), con dos brazos de
   control —sin declarar nada salen iguales, e intercambiando las rugosidades el
   brillo cambia de lado— y **campaña de mutación propia: 7 de 7**
   ([artefacto](fase10-mutacion-material-pbr.json)). El slice lo usa con seis
   acabados, del hierro pulido al polvo. Coste: 16 B por material, 256 B para
   los dieciséis del criterio.
3. **El readback del picking es bloqueante.** La enmienda E4 del panel pedía
   región **y** asincronía con anillo; se entrega la región y el compute, no la
   asincronía. Coste medido de la deuda: encadenar consultas en un frame vacía
   el anillo de audio (18/296 bloques).
4. ~~20 hallazgos de la revisión sin corregir.~~ **Pagada** (2026-08-08): los
   **24 están arreglados**, cada uno con su test
   ([tabla de cierre](fase10-revision.md#cierre-de-los-19-restantes-2026-08-08-antes-de-abrir-la-fase-11)).
   Las cuatro guardas que documentaban invariantes que el código no imponía ya
   las impone: `compose_sequence` compara también contra `scene`/`post`,
   `pick_id` fuera de rango devuelve VACÍO, `LightSet` solo acepta la capacidad
   que el WGSL respalda y `SumReduction` exige potencia de dos.
5. ~~Campañas de mutación pendientes.~~ **Pagada.** Las tres:
   [`test_pbr`](fase10-mutacion-pbr.md) **10/20 → 19/20**,
   [`test_shadow`](fase10-mutacion-shadow.md) **11/20 → 16/20**,
   [`test_slice_completo`](fase10-mutacion-slice.md) **10/20 → 17/20**. Todos los
   supervivientes quedan justificados con medición, no con argumento.
   Lo que sigue vivo de ahí: **la imagen final no la puede mirar nadie**, porque
   la RHI no tiene lectura del backbuffer y POST escribe ahí. Un tone mapping
   leyendo la fuente equivocada es indetectable para este proyecto entero.
6. **Ninguno de los dos sesgos de sombra por omisión está justificado por
   separado.** Medido: `DEFAULT_DEPTH_BIAS` a cero deja el borde **idéntico a
   cuatro decimales** y sin moteado, también sobre un plano a 5° del rasante; y
   `DEFAULT_NORMAL_BIAS` a cero deja el borde **mejor**. Lo que el criterio C6
   mide es que no sean **ambos** cero. Los valores siguen puestos —quitarlos a
   ciegas sería cambiar un número explicado por otro sin explicar— pero su
   necesidad individual es deuda, no resultado.
7. ~~`AccumulateFeature` sin `resize()` y `RaymarchBlit` con el target
   capturado.~~ **Pagada.** El acumulador recrea destinos y bind groups, y el
   blit sigue el ping-pong por identidad — **en `render()` y no en `extract()`**,
   porque el acumulador escribe su muestra durante su propio pase y bindear
   antes cambiaba un parpadeo por otro.

**Heredada, y sigue viva:** el slice a 20.000 agentes está 6–7× fuera de
presupuesto de CPU (Fase 6b).

---

## 7. Lo que esta fase cambió de fondo

**El `Engine` dejó de tener un pase.** Antes componía uno fijo contra el
backbuffer y entregaba un formato a todas las features. Sombras, PBR y
post-proceso no tenían dónde ejecutarse — no porque faltara código, sino porque
no había un sitio. El subsistema 0 no añadió una función: añadió un lugar.

**El motor dejó de tener una luz constante dentro de un string.** Y con ella
llegó lo demás: un BRDF que conserva energía, sombras cuyo borde cae donde la
geometría dice, y un tone mapping que se aplica una sola vez.

**Y el proyecto aprendió a desconfiar de su propio banco.** Diez veces en una
fase. Ese es el hallazgo transversal, y vale más que cualquiera de los once
subsistemas: un criterio con umbral, sabotaje y mutación **sigue sin valer nada**
si el caso elegido hace que el defecto no se note. Las dos últimas son las que
más enseñan, porque salieron **después** de escribir esa frase, buscándolo a
propósito, y aun así hubo que ejecutarlo para verlas.

---

## 8. Estado para abrir la Fase 11

La Fase 10 queda **cerrada**: diseño, panel, implementación, revisión con sus 24
hallazgos corregidos, cuatro campañas de mutación, informe y commits. Lo que
cruza a la Fase 11 va aquí, con lo que se sabe de cada cosa.

**Deuda pagada desde el informe original:** el contador de frame viaja en la
partida, las tres campañas de mutación, el PBR por material, y los 19 hallazgos
medios y bajos que quedaban.

**Lo que cruza, y por qué no se ha arreglado:**

| Qué | Por qué sigue abierto |
|---|---|
| **C5(d)**: 15 de 400 agentes divergen tras cargar | Lo que queda es **scratch de módulo del gameplay**, no del motor. Cerrarlo pide que el juego declare su estado, y eso es diseño de gameplay con criterio propio |
| **Readback asíncrono del picking** (media enmienda E4) | Es un anillo de lecturas en L0 con su propio criterio de latencia. Coste medido de no tenerlo: encadenar consultas en un frame vacía el anillo de audio (18/296 bloques) |
| **La imagen final no se puede observar** | La RHI no tiene lectura del backbuffer y POST escribe ahí. Un tone mapping leyendo la fuente equivocada es indetectable para el proyecto entero — lo demostró la campaña del slice |
| **Los dos sesgos de sombra, sin justificar por separado** | Es un **resultado medido**, no un fallo: cada uno solo ya evita el acné. Cambiar los valores a ciegas sería sustituir un número explicado por otro sin explicar |
| **20.000 agentes fuera de presupuesto de CPU** | Heredado de la Fase 6b, 6–7× por encima. Es trabajo de arquitectura de simulación, no de esta fase |

Los tres primeros son candidatos naturales a criterio de la Fase 11; los dos
últimos son deuda declarada con su número, que es distinto de deuda olvidada.
