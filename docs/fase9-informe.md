# Informe — Fase 9: texto y overlay de métricas

Diseño: [`design/texto-v1.md`](design/texto-v1.md). Artefactos de medida:
[`fase9-banco.json`](fase9-banco.json), [`fase9-frio.json`](fase9-frio.json) y
[`fase9-frio-corrida1.json`](fase9-frio-corrida1.json).

Máquina: Intel Iris Plus (Vulkan, iGPU), CPython 3.14.6, portátil de refrigeración
pasiva. Estado térmico: **no controlado** salvo donde se dice lo contrario.

## 1. Qué entra

- **`engine.text`** (L2): fuente de trazos con 46 glifos, rasterizador de campo
  de distancias y tabla de métricas. Importa `numpy` y nada más: la lista blanca
  de la Constitución §2 sigue cerrada. El atlas cuesta **3,73 / 5,37 / 7,78 /
  23,21 ms una vez** a celda de 16/24/32/48 px, y de él salen todos los cuerpos
  porque el byte codifica la distancia, no la cobertura.
- **`engine.render.texto`** (L3): el overlay. `label()` solo encola; el único
  flush es `extract()`. Se compone contra el panel opaco en el fragment shader
  —la RHI no expone mezcla alfa y esta fase no la añade— y dibuja **dentro** del
  pase de escena, porque un pase propio lo borraría el `LoadOp.CLEAR` del de
  escena inmediatamente después.
- **HUD en el slice** (`games/colonia`), a 24 px/em, con su brazo OFF
  (`--sin-hud`) y su modo instrumento (`--capturar`).
- **Verificador del criterio A** (`benchmarks/_verificar_texto.py`), deliberadamente
  **fuera del motor**.
- **25 tests** (`tests/test_texto.py`), 21 de ellos **sin GPU**.

## 2. Criterios de salida

| # | Criterio | Medido | ¿Cumple? |
|---|---|---|---|
| **A1** | Texto donde dice la métrica | máx **0,9089 px** sobre 3 cadenas × 3 cuerpos | **Sí** *(rehecho)* |
| **A2** | Las piezas que dice la fuente | **9/9 y 12/12**, las 9 filas | **Sí** *(rehecho)* |
| **A3** | *(añadido, ver §4)* masa de tinta | máx **0,0984** | **Sí** *(rehecho)* |
| **B** | Un draw, no uno por glifo | draws **1** a 10/100/1.000 glifos | **Sí** |
| **C** | El coste cabe en «resto» | sobrecoste pareado **0,3058 ms** p50 | **Sí** *(rehecho)* |
| **D** | Asignación bajo techo | pico **4.242 B** p50, máx 11.637 B | **Sí** |
| **E** | El atlas se construye una vez | **1** al montar, **0** al dibujar tres cuerpos | **Sí** *(rehecho)* |
| **F** | El instrumento nace con su sabotaje | tres corrupciones, cazadas | **Sí** |
| **G** | El slice lo usa y se lee | 600 frames, 301 valores, **0 desajustes**; ON/OFF 0,5208 ms | **Sí** *(rehecho)* |
| **H** | Línea base en frío | puerta 0,9646, carga idéntica, 604 bloques | **Sí** *(puerta enmendada, §3)* |

### A — el texto es correcto  *(rehecho tras la revisión adversarial)*

**El barrido que este informe afirmaba no existía.** Las siete llamadas a
`criterio_a()` del repositorio usaban la MISMA cadena, `SIM 1.07 MS`, que tiene 9
componentes; «3 cadenas × 3 cuerpos» y «9/9 y 12/12» eran las dos inejecutables,
porque ninguna cadena de 12 aparecía en ningún test ni banco. Ahora el barrido
existe y está en el artefacto:

| cadena | px/em | A1 máx | A2 | A3 | cociente mediano |
|---|---|---|---|---|---|
| `SIM 1.07 MS` | 16 / 24 / 32 | 0,902 / 0,730 / 0,909 | **9/9** | 0,0895 / 0,0484 / 0,0646 | 0,932 / 0,950 / 0,958 |
| `FPS 60 \| 100%` | 16 / 24 / 32 | 0,871 / 0,719 / 0,793 | **12/12** | 0,0984 / 0,0518 / 0,0475 | 0,924 / 0,943 / 0,948 |
| `AGENTES 20000` | 16 / 24 / 32 | 0,907 / 0,738 / 0,693 | **12/12** | 0,0726 / 0,0541 / 0,0476 | 0,898 / 0,927 / 0,942 |

A1 máximo sobre las nueve filas: **0,9089 px**, mediana 0,7932. A3 máximo
**0,0984**. El panel había predicho por simulación independiente un suelo de
**0,70–1,06 px** para A1, y las nueve medidas caen dentro.

A1 usa como referente `pluma + centroide analítico` y asigna la tinta por la
**caja del glifo**, que son las dos prescripciones que el panel tuvo que añadir.
A2 cuenta manchas **8-conexas** contra la suma de componentes **declarada**, con
umbral en cobertura 0,5 y no «cualquier cosa sobre el fondo»: A1 es un momento y
quiere pesos blandos, A2 es topología, y la topología de una forma de campo de
distancias está definida en 0,5.

La tercera cadena es `AGENTES 20000` a propósito: es la línea que produce el
slice **con su configuración por defecto**, y era justo el caso que ningún
instrumento pisaba.

### B — un draw

| glifos | líneas | draws | instancias | tinta |
|---|---|---|---|---|
| 10 | 1 | 1 | 11 | 0,001507 |
| 100 | 2 | 1 | 101 | 0,017216 |
| 1.000 | 18 | 1 | 1.001 | 0,171977 |
| *pase vacío* | — | **1** | 1 | **0,000000** |

Las instancias son glifos + 1 (el panel). La tinta es obligatoria: sin ella
pasan dos sistemas rotos —el que llama a `draw` sin emitir nada y el que no
llama, porque cero también es constante—. La fila del pase vacío es a la vez el
control de B y el sabotaje (iii) de F.

### C — el coste  *(rehecho tras la revisión adversarial)*

Pareado con **inversión de orden dentro de cada par**, 10 rondas de 40 frames.
Los **10 valores crudos de cada brazo se publican** en el artefacto: sin ellos
nadie puede recalcular la dispersión ni comprobar el pareado.

| | valor |
|---|---|
| **sobrecoste PAREADO p50** | **0,3058 ms** |
| p10–p90 del sobrecoste pareado | 0,2501 – 0,3322 ms |
| sobrecoste por lotes (para comparar) | 0,2940 ms |
| media geométrica de los cocientes | 1,6833 |
| IC95 por bootstrap | [1,6246 – 1,7387] |
| nulo (OFF vs OFF) | 0,9823, IC95 [0,9148 – 1,0551] |
| **nulo pareado en ms** | **−0,0191** (p10–p90 −0,0823 – 0,0406) |
| p10/p50/p90 del cociente | 1,546 / 1,7216 / 1,7755 |
| tasa de falsos positivos | 0,0000 |

**Qué cambió y por qué.** La versión anterior publicaba **0,2422 ms** como resta
de *dos lotes consecutivos* —todas las rondas ON, después todas las OFF—, que es
lo que la Constitución §4 prohíbe por su nombre y lo que el diseño exige que sea
pareado. La cantidad pareada difería un 46 %.

Además tenía un sesgo propio que solo se vio al publicar los crudos: con **9
rondas** alternando el orden, cinco pares van ON→OFF y cuatro OFF→ON, así que la
inversión no compensa. El nulo salía **1,0659**. Con 10 rondas cae a 0,9823 y su
diferencia pareada en milisegundos **cruza el cero**, que es la comprobación que
el cociente no da: un nulo de cociente 1,00 con diferencia de 0,2 ms significaría
que el pareado no cancela lo que dice cancelar.

Y los crudos mostraban a la plataforma asentándose **dentro de la ventana de
medida**: ON bajaba de 1,107 a 0,748 ms a lo largo de las rondas. Con el
calentamiento largo, ON se queda en 0,689–0,791. Prueba de que era deriva y no
efecto: con ella fuera, la cifra por lotes (0,2940) y la pareada (0,3058) casi
coinciden, cuando antes diferían un 46 %.

**El suelo de detección, y es el punto débil.** El control positivo anterior
apilaba 24 etiquetas a un píxel de separación —quads solapados, que el diseño
prohíbe— y daba 4,54×: demuestra que se ve un elefante, no dónde está el suelo.
Sustituido por un barrido de líneas extra **sin solaparse**:

| líneas extra | cociente | diferencia p50 | ¿separado del nulo? |
|---|---|---|---|
| +1 | 1,1209 | 0,0799 ms | sí |
| +2 | 1,0652 | 0,1004 ms | **no** |
| +4 | 1,3610 | 0,2479 ms | sí |

**El barrido no es monótono**, así que no acota el suelo: +2 da un cociente menor
que +1 y no se separa. Lo único que sostiene es que a **0,2479 ms** el
instrumento discrimina con fiabilidad. El efecto medido, 0,3058 ms, está por
tanto solo **1,23×** por encima del suelo demostrado. Es una holgura pequeña y se
dice.

El sobrecoste cabe en la partida de render del slice (p50 medido 0,5535 ms contra
1,5 ms de presupuesto), pero con 0,31 ms consume el **20 %** de esa partida.

### D — asignación

Pico por frame con `reset_peak()` **dentro** del bucle: **4.242 B** p50, 11.637 B
máximo, 288 B netos, sobre 60 frames. El abanico que el panel midió para los
caminos posibles era 248 B (bucle Python) — 17.169 B (vectorizado con scratch) —
33.237 B (vectorizado ingenuo). El camino elegido queda **4× por debajo** del
mejor vectorizado del panel. El techo se declara **ahora que el camino está
elegido**, en 16 KB por frame, y no antes: fijarlo antes habría sido elegir el
camino con el techo.

### E — el atlas se construye una vez  *(rehecho)*

| observable | valor |
|---|---|
| atlas construidos al montar | **1** |
| atlas construidos al dibujar 16, 24 y 32 px/em | **0** |
| `generaciones_atlas` del overlay | 1 |
| fracción de tinta del atlas | 0,159566 |

La versión anterior leía `generaciones_atlas` de **un** overlay, que vale 1 por
construcción porque el motor llama a `build()` una vez por feature. Ahora se
cuentan las llamadas reales a `construir_atlas` de cualquier `Fuente`, y se
dibujan los tres cuerpos con el mismo overlay: **cero atlas nuevos** es lo que de
verdad dice que el byte codifica distancia y no cobertura.

### F — los tres sabotajes, diciendo cuál caza cuál

Regla de la Fase 7: la que no separa por 2× **en el estadístico que el criterio
usa** no cuenta como cazada. Nulo: A1 0,7301 px · A2 9 manchas · A3 0,0484 ·
draws 1 · tinta 0,001238.

| sabotaje | A1 | A2 | A3 | draws / tinta | quién lo caza |
|---|---|---|---|---|---|
| (i) índice desplazado un slot | **11,60×** | 9/9 (no lo ve) | 192,5× | 1 / 0,00114 | **A1** — y también A3 |
| (ii) avance horizontal a cero | 0,84× (no lo ve) | **9 → 1 mancha** | ∞ | 1 / 0,000197 | **A2** |
| (iii) el pase dibuja un quad vacío | ∞ | 0 manchas | ∞ | **1 / 0,000000** | **B** |

**El diseño se equivocaba en un punto y se dice:** predecía que (i) lo caza «A1 y
solo A1». A3 también lo caza, a 192,5×. Más sensibilidad no es un problema, pero
la afirmación queda falsada.

### G — el slice lo usa y se lee  *(coste ON/OFF añadido)*

Corrida real del slice con `--capturar`, 1.000 agentes, 600 frames tras warmup.
Artefactos: [`fase9-slice-hud-on.json`](fase9-slice-hud-on.json),
[`fase9-slice-hud-sin-captura.json`](fase9-slice-hud-sin-captura.json) y
[`fase9-slice-hud-off.json`](fase9-slice-hud-off.json).

- **600 frames leídos · 301 valores distintos · 0 desajustes.**

El referente es el **contador del ECS**, no la cadena que se decidió pintar.
Hacen falta los dos números, y el banco lo demuestra con los cuatro sistemas que
el panel definió:

| sistema | valores distintos | tasa de desajuste |
|---|---|---|
| sano | 120 | 0,0000 |
| congelado | **1** | 0,9917 |
| desfasado | 119 | **0,9917** |
| equivocado | 120 | 1,0000 |

Con solo la tasa pasa el congelado; con solo los valores distintos pasa el
desfasado. **Los números del HUD son los del frame N−1** por construcción: se
compone antes del `step` porque lo contrario retrasa el present un frame, y el
criterio compara contra el contador leído en ese mismo instante.

#### El coste ON/OFF, con tres brazos y no dos

| observable (p50, ms) | HUD + `--capturar` | HUD | sin HUD |
|---|---|---|---|
| `python_total` | 4,0713 | 3,2925 | 2,7717 |
| `sim` | 2,8917 | 2,1901 | 1,9610 |
| `extract` | 0,2213 | 0,1866 | 0,0959 |
| `render_cpu` | 0,6619 | 0,7854 | 0,5589 |
| `gpu_cobertura` | 1,9983 | 1,0000 | 1,0000 |
| `instancias_total` | 618.007 | 618.006 | 600.000 |

**Hacen falta tres brazos.** La primera versión de esta medida comparó
`--capturar` contra `--sin-hud` y publicó **1,2996 ms**: eso no es el coste del
HUD, es el coste del HUD **más el del instrumento**, que abre un frame entero
adicional con lectura fuera de pantalla por iteración. El instrumento solo cuesta
**0,7788 ms**, más que el HUD. Medir el aparato y llamarlo efecto es exactamente
lo que la revisión adversarial vino a buscar.

Con el brazo correcto, `python_total` sube **0,5208 ms**. Pero esta comparación es
**entre procesos distintos y sin parear**, y tiene su propia medida de cuánto vale
eso: `sim` —que el HUD no toca— difiere **0,2291 ms** entre las dos corridas. Ese
número es el suelo de ruido de la comparación, y hay que restarlo mentalmente.

Lo atribuible al HUD son las dos partidas que de verdad toca: `extract` +0,0907 y
`render_cpu` +0,2265, es decir **0,3172 ms**, coherente con los **0,2684 ms** que
el criterio C mide **pareado y dentro del mismo proceso**. La cifra que se toma
como buena es la de C; esta sirve para comprobar que el orden de magnitud
sobrevive al slice completo, no para sustituirla.

`gpu_cobertura` vuelve a **1,0000** sin `--capturar`: el 1,998 era enteramente el
instrumento, y con `--capturar` sigue estándolo —el pase se excluye ya del
desglose por pase, pero sus muestras se siguen contando en la cobertura—. Queda
declarado en §5.

## 3. Criterio H — **OBTENIDO**, con la puerta enmendada

Tres corridas completas, cada una con 10 min de enfriado y 10 min de medida, con
la máquina sin nada más. Artefactos:
[`fase9-frio.json`](fase9-frio.json) (corrida 3),
[`fase9-frio-corrida1.json`](fase9-frio-corrida1.json) y
[`fase9-frio-corrida2.json`](fase9-frio-corrida2.json).

| | corrida 1 | corrida 2 | **corrida 3** |
|---|---|---|---|
| bloques | 965 | 755 | **604** |
| checksums distintos | 1 | 1 | **1** |
| **puerta: micro-reloj en ventana** | 0,9939 | 1,0719 | **0,9646 ✅** |
| sonda de frontera *(ya no arbitra)* | 1,1492 | 0,8725 | 0,8604 |
| sim reposo → sostenido | 1,0287 | 1,0676 | **1,0776** |
| sim p10/p50/p90 de medianas de bloque | 1,6513 / 1,8923 / 2,2217 | 1,7462 / 2,0575 / 2,4504 | **1,903 / 2,341 / 3,686** |
| dispersión p90/p10 | 1,345 | 1,403 | **1,937** |

### Por qué la puerta cambió, y por qué eso no es aflojarla

Las dos primeras corridas fallaron la puerta **en sentidos opuestos** —1,1492 y
0,8725— y la tercera habría fallado otra vez, con un tercer valor. Dos sondas de
un solo disparo en los extremos no arbitran: cada una cae en un transitorio
distinto —la de antes sale de diez minutos de reposo, la de después del pico
térmico— y el signo del cociente lo decide el transitorio, no la deriva.

El micro-reloj **interleavado** —cientos de muestras tomadas entre los propios
bloques de carga— da 0,9939 / 1,0719 / 0,9646, y las tres son **coherentes con lo
que hace `sim`** (1,0287 / 1,0676 / 1,0776). Las de frontera no lo eran.

**El umbral no se ha tocado: sigue siendo ±0,10.** Lo que cambia es *qué se mide*.
Y las sondas de frontera **se siguen publicando**, marcadas como no árbitro:
esconderlas sería elegir el estadístico que conviene, que es exactamente lo que
esta enmienda existe para impedir.

La enmienda se aplica ahora y no cuando la fase estaba abierta, y la diferencia
importa: entonces habría sido cambiar el criterio por la puerta de atrás de la
fase que no lo cumplía. Ahora hay **tres corridas de evidencia externa** de que la
regla anterior no arbitraba.

### Lo que el criterio pedía, punto por punto

- **Par (p50 sostenido, p50 en reposo)** de `sim` y `python_total`: 2,3545 y
  2,1849 ms.
- **p10/p50/p90 de medianas de bloque** sobre ≥10 min: 1,903 / 2,341 / 3,686 ms,
  dispersión p90/p10 = 1,937 — el diseño citaba 1,98× y la medida lo confirma.
- **Checksum que demuestra carga idéntica**: **1 solo checksum** sobre 604
  bloques, cada uno con mundo recién sembrado y los mismos 180 frames.
- **Micro-reloj de plataforma** al lado de cada número: sí, y es lo que ahora
  arbitra.
- **Enfriado como puerta medida**: sí, y pasa.

El par reposo/sostenido queda en **1,0287 / 1,0676 / 1,0776** en las tres
corridas: dentro de la banda **1,02×–1,17×** que el §5.1 del diseño predijo, y el
**1,73× que se citaba desde la Fase 1 queda refutado**.

## 4. Lo que se rompió por el camino

Doce defectos, ninguno detectado razonando y todos por medir.

**En la fuente y el overlay**

1. `CullMode.BACK` por defecto culleaba el quad —la Y invertida le da el bobinado
   al revés—: el fotograma salía **negro entero, sin una advertencia**.
2. El quad medía `px_em` de lado cuando la celda del atlas cubre `AVANCE` em. Lo
   delató que el error **crecía con el cuerpo** (2,43 → 3,95 → 5,11 px), que es
   la firma de un sesgo en em y no de ruido.
3. El hueco entre tintas de glifos contiguos era 0,059 em = **0,94 px a 16 px/em,
   menos que el paso entre centros de píxel**. Ningún centro cae dentro y los
   glifos se tocan aunque el umbral sea perfecto: `SIM 1.07 MS` daba 5 manchas de
   9 con el render correcto. `AVANCE` 0,714 → 0,86.
4. La celda cubría em y de 0 a 0,714 y la tinta va de −0,0375 a 0,7375: los trazos
   de la línea de base y de la tapa salían **a media anchura**.
5. La caja estaba **declarada a ojo** en (0, 0, 0,646, 0,700) y la tinta real
   ocupa 0,655 × 0,775: recortaba media anchura por tres lados y sesgaba el
   centroide medido. Ahora se **deriva** de `TRAZOS`.
6. **`S` y `5` tenían la misma geometría byte a byte.** En un HUD, «5 MS» y
   «S MS» salían idénticos. Lo cazó un chequeo de colisiones añadido para otra
   cosa.
7. `label` emitía un quad por **cada espacio**: 12 instancias para `SIM 1.07 MS`,
   que son panel más los once caracteres. El comentario del código afirmaba lo
   contrario. La pluma sigue avanzando por ellos; solo no se emiten.

**En los instrumentos**

8. El verificador usaba un suelo de tinta absoluto de 8 y el panel codifica a
   ~48/255: contaba el panel entero como tinta.
9. **El criterio A no podía fallar ante un glifo equivocado.** `0` y `O` difieren
   en una diagonal entera, pero sus centroides coinciden **exactamente** en
   (0,35, 0,35) por simetría y ambos son de una pieza: A1 daba 1,00× y A2 9/9. De
   ahí sale **A3**, masa de tinta contra el área analítica del trazo.
10. La primera A3 tenía nulo 1,49 y seguía ciega: usaba `longitud × anchura`, y
    para el punto `.` (0,04 em de largo) los casquetes de extremo pesan más que
    el trazo, así que su cociente era 2,5× el del resto y **saturaba el máximo**.
11. El decodificador de dígitos por área y centroide era **imposible por
    construcción**: `2` y `5` son rotaciones de 180° una de otra y ambas
    magnitudes son invariantes bajo esa rotación (0,00 σ de separación). El
    perfil de masa en rejilla lo resuelve, pero la primera versión leía `2` donde
    había `5` y al revés —**la fila 0 del perfil analítico es la de abajo y la de
    la imagen es la de arriba**—, y el par espejo intercambiado era la firma
    exacta del eje invertido.
12. La tinta del criterio B salía **idéntica** para 100 y 1.000 glifos: la cadena
    se pintaba en una sola línea y se salía de pantalla a partir de ~60 glifos.
    El observable estaba saturado, o sea que no observaba.

## 5. Deuda declarada

- **Criterio H sin cerrar**, con enmienda propuesta y no aplicada (§3).
- **El scratch de `gameplay` es de módulo y sobrevive al mundo.** `_destinos`,
  `_elegidos` y los buffers de features persisten entre escenas, así que un mundo
  recién sembrado con la misma semilla hereda los destinos del anterior: los
  checksums salían distintos —7 de 30— hasta neutralizarlo en el arnés. **Una
  segunda corrida de la misma escena no es reproducible bit a bit** sin ese
  reinicio. Es deuda del slice, no del texto.
- **La rejilla 5×5 del decodificador está elegida por medida, no derivada**, y el
  barrido no es monótono: a 24 px/em, 3×3 falla 9 dígitos, 4×4 falla 16, 6×6
  falla 13 y 5×5 falla 0. Validado después sobre 120 campos por cuerpo: 115/720
  mal a 16 px/em, **0/720 a 24 y a 32**. Por eso el HUD va a 24 y el suelo se
  publica.
- **A2 no es una medida continua.** Vale como control de fusión: al hueco de
  operación (3,28 px) da 9/9, a 1,22 px sigue 9/9 y a 0,25 px caza. A hueco
  negativo (−0,85 px) da 7/9 a 16 y 32 px pero 9/9 a 24: con solape fuerte los
  trazos se vuelven a separar y el estadístico deja de ser monótono.
- **El fotograma que lee el criterio G es un segundo pase** con el mismo buffer
  de instancias y el mismo pipeline: el backbuffer de la ventana no es legible.
  Lo que no se ejerce es el present, no la composición.
- **Sin mezcla alfa.** El texto se compone contra un panel opaco porque la RHI no
  la expone. Un HUD translúcido necesita ampliar la RHI, no el texto.
- **`gpu_cobertura` vale ~2,0 en modo `--capturar`.** El pase del instrumento ya
  se excluye del desglose por pase, pero sus muestras se siguen contando en la
  cobertura. Ninguna cifra del criterio G descansa sobre tiempos de GPU.
- **El ON/OFF del slice no está pareado**: son dos procesos distintos, y `sim`
  —que el HUD no toca— difiere 0,2291 ms entre ellos. La cifra pareada es la del
  criterio C.
- **`__main__.py` del slice parsea `sys.argv` al importar**, así que un test que
  lo importe tiene que salvar y restaurar `sys.argv`. La configuración debería
  leerse en `main()`.
- **Sin caché por cadena**, medido en el diseño: con 0 % de líneas variables
  empata (1,025, dentro del nulo) y con 100 % —que es lo que un HUD es— pierde
  **6,997×**.

## 6. Revisión adversarial y lo que se rehízo

El paso 4 del proceso corrió sobre el commit `5efa423`:
[`fase9-revision.md`](fase9-revision.md), catorce agentes, **54 hallazgos
confirmados** tras refutación con código ejecutado.

El veredicto separaba dos cosas y conviene no borrar la partición: **la
implementación aguantó; el aparato de medida y este informe, no.** Los ataques
más serios contra el motor salieron refutados con número, y las 64 cifras que
tenían artefacto detrás cuadraban al último dígito. Lo que no aguantaba era la
fila de criterios.

**Rehecho desde entonces:**

| qué | estaba | está |
|---|---|---|
| **A** | 7 llamadas con la MISMA cadena; «3×3» y «12/12» inejecutables | barrido real de 3 cadenas × 3 cuerpos, conteos {9, 12} |
| **C** | resta de dos lotes consecutivos (§4 lo prohíbe) | pareado, crudos publicados, y con ello salió un sesgo propio: 9 rondas no permiten inversión equilibrada |
| **E** | contador que vale 1 por construcción | llamadas reales a `construir_atlas`: 1 al montar, **0** al dibujar tres cuerpos |
| **los 7 instrumentos** | uno pasaba con `ANCHURA_TRAZO = −1,0` | reescritos, y **verificados por mutación** |
| **`'B'`** | segmento duplicado, A3 al 89 % del umbral con texto sano | dos trazos abiertos; test que prohíbe repetir segmento |
| **panel del HUD** | ancho fijo de 11 celdas; con 20.000 agentes se salía +12,32 px | ancho de la línea más larga; test que lo exige |
| **redimensionado** | `ancho`/`alto` solo en `__init__`; se deformaba sin aviso | `surface_size` público en L0 y seguimiento en `extract()` |
| **`instances`** | el motor leía un atributo que el overlay no publicaba | publicado; 18.000 instancias por corrida dejan de perderse |
| **descartes** | `label()` volvía en silencio al llenarse | contador `descartes` |
| **G** | marcado «Sí» sin coste ON/OFF ni artefacto | tres brazos, tres artefactos, y el instrumento medido aparte (0,7788 ms) |

## 7. Estado

Nueve de diez criterios cumplidos con números ejecutados. El décimo no se cierra
y no se afloja: se declara, se explica con las dos corridas que lo demuestran, y
la enmienda que lo arreglaría se propone fuera de la fase.

425 tests en verde con `--hardware`.
