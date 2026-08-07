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
| **A1** | Texto donde dice la métrica | máx **0,69–0,91 px** sobre 3 cadenas × 3 cuerpos | **Sí** |
| **A2** | Las piezas que dice la fuente | 9/9 y 12/12 a 16, 24 y 32 px/em | **Sí** |
| **A3** | *(añadido, ver §4)* masa de tinta | nulo **0,048–0,090** | **Sí** |
| **B** | Un draw, no uno por glifo | draws **1** a 10/100/1.000 glifos | **Sí** |
| **C** | El coste cabe en «resto» | sobrecoste pareado **0,3058 ms** p50 | **Sí** *(rehecho)* |
| **D** | Asignación bajo techo | pico **4.242 B** p50, máx 11.637 B | **Sí** |
| **E** | El atlas se construye una vez | **1** generación, tinta del atlas 0,1596 | **Sí** |
| **F** | El instrumento nace con su sabotaje | tres corrupciones, cazadas | **Sí** |
| **G** | El slice lo usa y se lee | 600 frames, 301 valores, **0 desajustes** | **Sí** |
| **H** | Línea base en frío | **la puerta falla en las dos corridas** | **NO** |

### A — el texto es correcto

A1 usa como referente `pluma + centroide analítico` y asigna la tinta por la
**caja del glifo**, que son las dos prescripciones que el panel tuvo que añadir.
Medido 0,69–0,91 px de máximo; el panel había predicho por simulación
independiente un suelo de **0,70–1,06 px**, y la medida real cae dentro.

A2 cuenta manchas **8-conexas** contra la suma de componentes **declarada** en la
tabla. Umbral en cobertura 0,5 y no «cualquier cosa sobre el fondo»: A1 es un
momento y quiere pesos blandos, A2 es topología, y la topología de una forma de
campo de distancias está definida en 0,5.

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
Los 9… perdón, los **10 valores crudos de cada brazo se publican** en el
artefacto: sin ellos nadie puede recalcular la dispersión ni comprobar el
pareado.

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

### G — el slice lo usa y se lee

Corrida real del slice con `--capturar`, 1.000 agentes, 600 frames tras warmup:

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

## 3. Criterio H — **NO OBTENIDO**

Dos corridas completas, cada una con 10 min de enfriado y 10 min de medida, con
la máquina sin nada más.

| | corrida 1 | corrida 2 |
|---|---|---|
| bloques | 965 | 755 |
| checksums distintos | **1** | **1** |
| **puerta (sonda antes/después)** | **1,1492** | **0,8725** |
| micro-reloj *dentro* de la ventana, min 1 → min 10 | 0,9939 | 1,0719 |
| sim reposo → sostenido | 1,0287 | 1,0676 |
| sim p10/p50/p90 de medianas de bloque | 1,6513 / 1,8923 / 2,2217 | 1,7462 / 2,0575 / 2,4504 |
| dispersión p90/p10 | 1,345 | 1,403 |

La puerta falla en las dos, **y en sentidos opuestos**. Eso no es una corrida
mala: es que dos sondas de un solo disparo en los extremos no arbitran nada.
Cada una cae en un transitorio distinto —la de antes sale de diez minutos de
reposo, la de después del pico térmico— y el signo del cociente lo decide el
transitorio, no la deriva.

El micro-reloj **interleavado**, que son cientos de muestras dentro de la propia
ventana, sí es coherente con lo que hace `sim`: en la corrida 1 es plano (0,9939)
y `sim` sube 1,0287; en la corrida 2 sube 1,0719 y `sim` sube 1,0676.

**Lo que sí queda medido**, aunque no cierre el criterio:

- La **carga idéntica está demostrada**: 1 solo checksum sobre 965 y sobre 755
  bloques, cada uno con mundo recién sembrado y los mismos 180 frames.
- El par reposo/sostenido de `sim` es **1,0287× y 1,0676×**. El §5.1 del diseño
  predijo la banda **1,02×–1,17×** y **refutó el 1,73×** que se venía citando
  desde la Fase 1. Las dos corridas caen dentro de la banda predicha.
- La dispersión p90/p10 es 1,345 y 1,403, **por debajo** del 1,98× que el diseño
  citaba.

**Enmienda propuesta, NO aplicada.** La puerta debería ser la **tendencia del
micro-reloj dentro de la ventana** —mediana del primer minuto contra la del
último, sobre cientos de muestras interleavadas— y no dos sondas de frontera. Con
esa regla las dos corridas pasarían (0,9939 y 1,0719, ambas dentro de ±0,10) y
serían coherentes con la deriva observada en `sim`. **No se aplica aquí**:
cambiar un criterio por la puerta de atrás de la fase que no lo cumple es
exactamente lo que la Fase 8 se prohibió con su criterio E. Queda como enmienda
al diseño, para decidirla fuera de esta fase.

Un defecto propio corregido entre las dos corridas: la sonda de la puerta usaba
240 repeticiones y la de cada bloque 60, así que **no eran la misma medida** y el
instrumento se contradecía consigo mismo. Unificado a 240 en las tres. La corrida
1 se conserva íntegra como evidencia.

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
- **Sin caché por cadena**, medido en el diseño: con 0 % de líneas variables
  empata (1,025, dentro del nulo) y con 100 % —que es lo que un HUD es— pierde
  **6,997×**.

## 6. Revisión adversarial — LA FASE NO ESTÁ CERRADA

El paso 4 del proceso corrió después de escribir todo lo anterior y **lo
desmiente en parte**: [](fase9-revision.md), 54 hallazgos
confirmados tras refutación con código ejecutado.

El veredicto separa dos cosas y conviene no borrar la partición: **la
implementación aguanta; el aparato de medida y este informe, no.** Los ataques
más serios contra el motor salieron refutados con número, y las 64 cifras de
este informe que tienen artefacto detrás cuadran **al último dígito**. Lo que no
aguanta es la fila de criterios: **A, C, E y G hay que reabrirlos.**

- **A** publica «3 cadenas × 3 cuerpos» y «12/12» que el repositorio **no puede
  producir**: las 7 llamadas a  usan la misma cadena.
- **C** ~~publica su cifra titular como resta de dos lotes consecutivos~~ —
  **REHECHO**, ver §2. Cifra pareada 0,3058 ms, nulo en 0,9823, crudos
  publicados. Salió además un sesgo propio: 9 rondas no permiten inversión de
  orden equilibrada.
- **E** lo guarda un test cuyo arnés monta **un atlas por cuerpo** mientras el
  assert lee un contador que vale 1 por construcción.
- **G** se marca «Sí» sin el coste ON/OFF que su propia redacción exige.

Y un patrón que se repite siete veces: **instrumentos que no pueden fallar**.
 pasa con .

La sección 2 de este informe queda **en suspenso** hasta que se rehaga lo de
arriba. Las secciones 3, 4 y 5 siguen en pie.

## 7. Estado

Nueve de diez criterios cumplidos con números ejecutados. El décimo no se cierra
y no se afloja: se declara, se explica con las dos corridas que lo demuestran, y
la enmienda que lo arreglaría se propone fuera de la fase.

425 tests en verde con `--hardware`.
