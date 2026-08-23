# Fase 18 — informe

**Qué arregla el motor esta fase**, que es de lo que va: era la de los defectos
que llevaban fases escondidos.

**El resultado que manda, y no lo pidió ningún frente del director:** la física
**no era determinista entre números de hilo**. `recolecciones` daba
**61.216 / 61.250 / 61.204 / 61.220** con 1, 2, 4 y 8 hilos — **46 partidas de
61.250**. Un motor así no puede prometer que una partida guardada se reproduzca,
y el §7 de la Constitución declara los modos de ejecución contrato de primera
clase. Hoy da **el mismo entero con los cuatro repartos**, y **0 de 12 semillas
divergen** en los tres regímenes probados.

**Y lo que lo tapaba durante siete fases no era mala suerte: era la escena del
guardián.** El test de determinismo medía con ~200 pares resueltos por paso
contra los ~26.000 de la escala normativa. En esa escena divergen **0 de 12**
semillas; a escala normativa, **7 de 12**; a densidad de colonia, **11 de 12**.
El guardián no aprobó por casualidad — **aprobaba en un régimen que no es el del
producto**.

---

## 1. Los cinco frentes, y lo que entregó cada uno

| frente | qué hizo |
|---|---|
| **U1 — el determinismo** | El carril de acumulación se ata a la fila (`cz % LANES`) y no al hilo. Idéntico bit a bit con **1..64 hilos** |
| **U0 — la política de espera** | `OMP_WAIT_POLICY=PASSIVE` antes de cargar la `.dll`. Frame **×1,2897** más rápido. **No resuelve la puerta** |
| **U8 — la cadencia por cliente** | 50 → **25,0 llamadas/tick** con **cero fallbacks**. Decenas de líneas |
| **U4 — la tabla inversa** | De **8.004.008 B** a un techo de memoria declarado. **×977** en el caso patológico |
| **U2 — el delta retirado** | El número que el §2 declaraba ausente: cuesta **~la mitad** que desactivarlo. **Entrega medición, no código** |

**U3 (subsistema 44) y U6 (prefabs) quedaron recortados**, y estaba escrito en el
diseño v5 §9 antes de empezar: son las dos unidades de recorte declaradas. El
corte de U3 tenía que decidirse «tras `P10`» y `P10` **no se ejecutó**: el frente
se recortó por predicción de alcance, no por su criterio. Se dice.

---

## 2. U1 — el determinismo, y por qué el guardián no lo veía

El kernel ya reducía **en orden fijo**; lo que no era fijo era **en qué carril
caía cada par**. Con un acumulador por hilo, el reparto decidía la agrupación de
los sumandos, y la suma en float32 no es asociativa.

| régimen | semillas divergentes, antes | hoy |
|---|---|---|
| escena de `tests/test_native.py` (n = 2.000, ~200 pares/paso) | **0 de 12** | 0 de 12 |
| escala normativa (n = 20.000, ~26.000 pares/paso) | **12 de 12** | **0 de 12** |
| densidad de colonia (n = 4.000 en 64×64) | **12 de 12**, peor 5,365 | **0 de 12** |

El control de discriminación se ejecutó contra el kernel anterior recompilado, no
se supuso. Y la revisión adversarial lo llevó más lejos de lo prometido: **12 de
12 configuraciones de hilos idénticas hasta 64**, con `max|Δ| = 0`.

**La atribución, corregida por la revisión**: el criterio de la Fase 11 sobre
hilos es el **C4**, no el C5. El C5 es el fallback y el conductual.

### Lo que costó, medido y no prometido

El pool pasa de seguir al número de hilos a ser fijo: `n × LANES × 8 B`.

- **Memoria: ×8 en el peor caso** — 1,28 MB con 20.000 agentes contra los 160 KB
  que costaba con un hilo, y otro tanto de `memset` por pasada.
- **Tiempo a escala normativa: no se distingue del control nulo** (0,9784 contra
  un nulo de 1,0460). A n = 100.000 sí: **×1,2153**, 10 de 12 pares.
- **Unificar las dos matemáticas costó** pasar de 5,7071 ms (kernel escalar) a
  6,1866 (multihilo con un hilo), **7 de 8 pares**. Antes `hilos=1` se desviaba al
  escalar; eso era tener dos matemáticas para el mismo juego.
- **El paralelismo efectivo queda acotado a 8 carriles.** Pedir 32 hilos es
  **×1,60 más lento** que pedir 8, así que el envoltorio recorta y publica lo
  pedido en `hilos_pedidos` en vez de aceptarlo en silencio.

---

## 3. U0 — la mitad que entrega y la mitad que no

**Lo que entrega**, entre procesos, 4 rondas con orden invertido:

| | mediana | |
|---|---|---|
| motor con `PASSIVE` | **17,3219 ms** | [15,5415..18,6229] |
| espera activa | **22,3061 ms** | [21,5844..23,2723] |
| **cociente** | **1,2897** | [1,2497..1,3888], 4/4 |
| control nulo | 1,0421 | [1,0199..1,0519] |

El efecto supera su nulo por un factor 7. **El titular «costaba un 29 %» está mal
denominado** y la revisión lo señaló: 4,98 ms sobre el frame con espera activa son
el **22,3 %**. El 29 % sale de dividir por el frame ya arreglado, que es el
denominador pequeño — el mismo patrón del «factor 8» que el panel corrigió en el
v1 de esta fase. **El número honesto es el cociente, 1,2897.**

**Lo que no entrega: la puerta sigue sin arbitrar.** 10 corridas, **veredicto
0/10**, deriva del suelo mediana **1,332** contra una guarda de 1,10. Con la CPU a
**1.298 de 1.498 MHz (87 %)**, parte de esa deriva es estado térmico de la máquina
y no contaminación del motor. **U0 no se declara resuelto.**

**Excepción metodológica declarada**: `OMP_WAIT_POLICY` la lee el runtime de
OpenMP al inicializarse, así que **dentro de un proceso no se puede alternar**. El
pareado intra-proceso que exige la §4.2 es imposible aquí; se mide entre procesos
y se dice. Y el «barrido de hilos bajo `PASSIVE` cabe en el 1,1 %» del diseño
sigue **NO DEMOSTRADO**: el control nulo del arnés (×1,07 kernel, ×1,20 frame) es
mayor que el efecto.

---

## 4. U8 — la cadencia, con su frontera

| `k` | llamadas/tick | B/tick | MB/s | deltas | fallbacks |
|---|---|---|---|---|---|
| 1 (hoy) | 50,0 | 405.429 | 8,11 | 2.150 | 0 |
| **2** | **25,0** | 258.050 | **5,16** | 1.050 | **0** |
| 3 | 16,6 | 184.189 | 3,68 | 619 | 64 |
| 4 | 12,5 | 142.034 | 2,84 | 80 | 420 |
| 5 | 10,0 | 109.555 | 2,19 | 5 | **385** |

Bytes y llamadas **idénticos entre corridas**, y los 0 fallbacks de `k=2` aguantan
**diez semillas**. **`k=2` es el único punto que no paga.**

**La fila de `k=5` estaba recortada en el mensaje del commit, y la revisión lo
señaló con razón**: 385 fallbacks son **menos** que los 420 de `k=4`, así que «a
partir de 3 el delta se degrada» **no es monótono**. La tabla completa lo enseña;
la recortada sugería una curva que no existe.

**Lo que cuesta y no es rendimiento**: la latencia por cliente pasa de 1 a `k`
ticks — de 50 a 100 ms a 20 Hz con `k=2`. Es decisión de producto, y por eso el
motor trae **cadencia 1 por omisión**: no la toma por nadie.

### El defecto con filo que encontró la revisión

La ranura se asignaba **al abrir la sesión**, antes de probar retorno de ruta. La
puerta que separa 13.485,6× de amplificación de 1× **no protegía el contador**:
con `k−1` saludos de 26 B con dirección falsificada por cada alta legítima, los 20
clientes caían en la misma ranura —**pico 20 contra un ideal de 5**— y la cadencia
pasaba de repartir a **multiplicar el pico**, que es justo lo que el frente quiere
evitar. Y el atacante fijaba de paso la latencia de entrada de quien se conectara.

Hoy la ranura se asigna **al confirmar** y es la **menos poblada**, con censo que
se decrementa al cerrar sesión — lo que arregla también la deriva del reparto con
altas y bajas (medida antes en 34/16, pico 1,36× el ideal).

---

## 5. U4 — la tabla inversa, y el arreglo que rompió otra cosa

| | antes | hoy |
|---|---|---|
| t = 1.000 ticks | 804.008 B | **8.192 B** |
| t = 10.000 ticks | **8.004.008 B** | **8.192 B** |
| por entidad viva | 13.340,01 B | **13,65 B** |

**×977, y ya no crece.** El control contra el código anterior reproduce exactos
los 8.004.008 B.

**Y el primer arreglo apagaba la tabla densa de la Fase 16 para el producto
entero.** El techo iba por cociente —«el tramo no puede pasar de 8 veces las
filas»— con la justificación escrita de que «en el producto el tramo es ~1,0× las
filas porque las entidades de un cliente se emiten juntas». **Las dos cosas eran
falsas**, y dos revisores lo midieron por caminos distintos:

- El tramo real de un cliente de la colonia es **32,6× las filas** (p05 30,4,
  p95 55,4 sobre 1.500 bases).
- Caía al oráculo el **100 % de las bases**, confirmado desde dentro del
  codificador: `m53` 500 de 500, `m57` 3.160 de 3.160.
- Y el cociente **no predice el intercambio**: de factor 1 a 32 el coste relativo
  se queda plano en 1,02–1,03. Lo que manda es `n`.

Hoy el techo va en **octetos y derivado de la medición**: la tabla del régimen
normativo mide **159.568–159.960 B** —el rango entero de `NetId` del mundo— y el
caso patológico pide 8.000.000. `MAX_TABLE_BYTES = 524.288` deja **3,28× de
margen**, devuelve el producto a la tabla densa y acota 50 clientes en 25 MB en
vez de los 400 MB que el defecto permitía.

---

## 6. U2 — el delta retirado, y la conclusión que no esperaba

Con los **bytes como oráculo** —50 de 50 clientes idénticos antes de cronometrar—:

| corrida | retirado/desactivado | control nulo |
|---|---|---|
| 1 | 0,4699 [0,4205..0,5218] | 0,9019 |
| 2 | 0,5358 [0,5062..0,5990] | 0,8788 |

**La mitad del brazo «foto» de `m61` es maquinaria de delta** que `force_baseline`
conserva. Dispersión entre corridas del 14 %, así que lo publicable es «en torno a
la mitad». Y un aviso del arnés: el control nulo bajó a **0,1114** en una ronda —
la mediana lo absorbe, una media no lo habría hecho.

**La conclusión, corregida por la revisión.** El commit de este frente escribió
que el delta «es lo único que mantiene la red dentro de C10». **Eso escoge la
única columna verde de su propia tabla.** A la edad de base que el §3 declara,
`m61` dice literalmente **«no cabe con delta ni sin él»** (10,89 y 11,09 contra
10,0). El verde solo existe **con base fresca**: ahí el delta da 8,11 (cabe) y la
foto 11,09 (no cabe).

Lo afirmable es: **el delta no paga en CPU —su maquinaria es la mitad del coste—
y solo salva C10 con base fresca.** A la edad normativa C10 está roja de todas
formas. La decisión —ancho de banda contra CPU, y qué régimen manda— es del
director, y ahora tiene los tres números delante.

---

## 7. Lo que la revisión adversarial encontró

**Tres revisores, ~30 hallazgos, 3 bloqueantes**, y tres confirmados por dos
revisores independientes. El detalle está en los commits; lo que conviene retener
es la **forma** de los defectos, porque cuatro de ellos son nuevos en el proyecto:

1. **Un arreglo puede apagar en silencio el entregable de una fase anterior.** El
   techo por cociente de U4. Y el número que lo justificaba lo escribí yo sin
   medirlo.
2. **Un brazo de control puede no controlar nada.** Tres tests de U4 llegaban al
   oráculo *parcheando la constante*, así que con la rama muerta **comparaban la
   tabla contra sí misma**. Se lee igual que un test bueno.
3. **Un test de coartada.** `hasattr(lib, "colision_resolver")` mantenía «vivo» un
   kernel al que se le podía poner `return;` como primer statement con la batería
   entera en verde.
4. **Un guardián puede quedarse hueco por un cambio ajeno.** `TestN3` vigilaba un
   desbordamiento de pila que U1 eliminó sin proponérselo, y siguió pasando.

Y un defecto del propio instrumento, que es el que más lejos llega: **el trinquete
del idioma era ciego a todas las constantes del motor.** Su troceador desmenuzaba
los identificadores TODO_EN_MAYÚSCULAS en letras sueltas, así que `PASADAS` no
casaba con la raíz `pasadas`. Lo destapó mi propia falta —metí `CARRILES` y
`POLITICA_DE_ESPERA` en `src/engine` sin que saltara nada—; al arreglarlo
aparecieron **quince constantes castellanas heredadas en once módulos**, que
quedan declaradas como deuda y **no se renombran en esta fase**: son de otras, y
tocar once módulos ajenos al frente sería el recorte al revés.

---

## 8. Los criterios del diseño, uno a uno

| criterio | veredicto |
|---|---|
| `P1` (U1) — el reparto deja de cambiar el resultado | **Cumplido**, y más allá: 12 de 12 configuraciones hasta 64 hilos |
| `P2` (U1) — el guardián se reescribe a un régimen que ve el defecto | **Cumplido**: la escena nueva falla contra el kernel anterior, verificado recompilándolo |
| `P3` (U1) — el coste del arreglo, publicado con cociente pareado | **Cambiado sin declararlo, y aquí se declara**: lo publicado son compilaciones distintas, que **no es pareado y no puede serlo**. U0 declaró su excepción a la §4.2; U1 no lo hizo |
| `P4` (U0) — la mejora supera el control nulo | **Cumplido** (1,2897 contra 1,0421) |
| — (U0) — «no se declara resuelto» si la puerta no arbitra | **Cumplido**: 0/10 publicado con deriva, estado térmico y frecuencia |
| `P5` (U2) — delta retirado, bytes idénticos, script publicado | **Cumplido**: `m65_delta_retirado.py` |
| `P6` (U8) — `k=2` parte las llamadas y cero fallbacks | **Cumplido**, tras dos correcciones: el banco tenía una tolerancia del 1 % dentro de una conjunción (regla 10) y **aprobaba sin ejercer una línea del motor** |
| `P7` (U8) — el acuse por cliente | **Cumplido, con el criterio enmendado**: la cuenta que cuadra es `deltas + fallbacks + fotos_iniciales == encodes`, y el v5 nunca se enmendó |
| `P8` (U4) — la memoria no crece con la edad de la sesión | **Cumplido**, tras rehacer el techo y los tres tests |
| `P9` (U4) — las altas por tick, documentadas en el §4 y ejercidas por un banco | **NO CUMPLIDO Y NO DECLARADO** hasta esta línea. Ningún commit toca la Constitución y `m60` no ejerce altas |
| `P10` (U3), `P11` (U6) | **No ejecutados**; los dos frentes son las unidades de recorte pre-declaradas en el v5 §9 |
| **regla 13** — receta publicada | **Cumplida por U2 y U8, incumplida por U1, U0 y U4**: sus cifras no tienen banco en el repositorio, solo tests |
| **regla 14** — ejecutar el criterio contra el estado de hoy | **No aplicada a la propia fase**: el veredicto de `P6` ya estaba medido y publicado en el §0 del v5 antes de escribir U8 |
| **regla 10** — ninguna tolerancia dentro de una conjunción | **Incumplida y corregida** en `m64` |

---

## 9. Deuda declarada

- **`P9` no se entregó.** Las altas por tick siguen sin parámetro normativo ni
  banco que las ejerza.
- **U1, U0 y U4 publican cifras sin banco en el repositorio.** Tienen tests, que
  atan la conducta, pero no un reproductor que publique el número. U2 y U8 sí.
- **La puerta del §4 sigue sin arbitrar: 0 de 10.** Lo que la mueve es la deriva
  del denominador, y `PASSIVE` no la arregla.
- **`OMP_WAIT_POLICY` es una política process-global sin opt-in**, contra el punto
  3 del ADR-0006. Declarada como enmienda con su medición y su riesgo: si el motor
  se distribuye embebido, hay que revisitarla.
- **El paralelismo efectivo está acotado a 8 carriles**, y `HILOS_POR_OMISION = 4`
  **no se ha revalidado** tras cambiar la descomposición. En el barrido de la
  revisión 8 salió mejor que 4 en las dos escalas, pero con la máquina al 53 % eso
  **no es arbitrable**: hace falta rehacerlo en reposo.
- **La memoria del pool creció ×8 con un hilo** y el frame monohilo con ella
  (5,7071 → 6,1866 ms, 7/8).
- **Quince constantes castellanas heredadas** en once módulos, que el trinquete
  arreglado destapó.
- **`needs_baseline` es inerte**: se declara `True`, nadie la escribe y nadie la
  lee. Un cliente que entra a mitad de partida espera hasta `k−1` ticks por su
  primera foto sin que nada lo trate distinto.
- **El recuento de batería del commit de U4 y U2 decía 1.386 y son 1.389.** Los
  *skipped* y *xfailed* casaban; los *passed* no.
- **Dígitos que bailaban** entre el diseño, los commits y los bancos: 184.190
  contra 184.189, y 109.556 contra 109.555. El banco manda.

---

## 10. Estado térmico y CI

Portátil pasivo, **no controlado**, y esta fase midió lo que eso cuesta: la CPU
estuvo a **1.298 de 1.498 MHz (87 %)** durante buena parte del trabajo, y la
revisión corrió con carga entre el 13 % y el 76 % por tener tres agentes en
paralelo. **Ningún absoluto de tiempo de este informe se apoya en una corrida con
la máquina cargada**; los cocientes van con su control nulo y los que no se
pudieron arbitrar están marcados como tales.

`.\scripts\check.ps1 -Hardware` con la máquina en reposo: **1.646 passed · 1
skipped · 4 xfailed** en 239,90 s, **EXIT = 0, «CI local: todo verde»**. La Fase 17
cerró con 1.617. Los dos bancos de la fase, `m64_cadencia` y `m65_delta_retirado`,
salen **rc = 0**.

**Y el CI se paró en el formateo la primera vez**, con cinco ficheros míos sin
formatear. Es la segunda vez en esta fase que doy por verde lo que no lo estaba:
la anterior fue publicar «batería en verde» citando `pytest`, que no es el CI. El
paso 7 del proceso dice «con el CI local en verde primero», y el CI es
`check.ps1`, no la parte de él que me apetece correr.
