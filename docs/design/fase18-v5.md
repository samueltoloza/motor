# Fase 18 — diseño v5

Sustituye a [fase18-v4.md](fase18-v4.md), enmendado por la **refutación** — cuarta
y última tanda del panel. Cinco cargos atacados con sesgo «refutado si hay duda»:
**tres CONFIRMADOS, uno NO DEMOSTRADO y uno REFUTADO**.

**Lo que el refutador tumbó es mío, y es un recorte:**

> **`U8` no costaba 800–1.500 líneas: su versión barata cabe en decenas.** La
> **cadencia por cliente** —a cada cliente le toca 1 de cada `k` ticks— parte por
> la mitad el número de llamadas, que es literalmente el frente. Yo recorté el
> frente entero con **la estimación de otro diseño**: la del formato nuevo de una
> llamada por tick. **Reejecutado por mí**, con acuse por cliente y el mundo de
> `m61`, dos corridas:

| `k` | llamadas/tick | B/tick | MB/s | C10 (10,0) | deltas | fallbacks |
|---|---|---|---|---|---|---|
| **1** (hoy) | 50,0 | 405.429 | **8,11** | CABE | 2.150 | 0 |
| **2** | **25,0** | 258.050 | **5,16** | CABE | 1.050 | **0** |
| 3 | 16,6 | 184.190 | 3,68 | CABE | 619 | 64 |
| 5 | 10,0 | 109.556 | 2,19 | CABE | 5 | 385 |

> **Bytes y llamadas idénticos entre corridas** (dispersión 0); los ms se mueven y
> se publican como direccionales. A `k=2` no hay ni un fallback.

---

## 0. Qué cambia respecto del v4

| Qué decía el v4 | Veredicto de la refutación |
|---|---|
| «`U8` no entra: 800–1.500 líneas» | **REFUTADO.** La estimación es de **otro diseño**. La cadencia entra: un parámetro en `ServerLoop`, una condición en `step_once` (`server.py:439`) y su validación |
| «La semilla 7 es una de las cinco que no divergen» | **El eje es la DENSIDAD, no la semilla.** En la escena de `tests/test_native.py` divergen **0 de 12**, la 7 incluida; a escala normativa **7 de 12**; a densidad de colonia **11 de 12, la 7 entre ellas** |
| «El C5 de la Fase 11» | **Es el C4** (`fase11-informe.md:83`). El C5 es el fallback y el conductual, y su banco usa semilla 3 |
| Banda de divergencia «1,5e-08 a 4,8e-07» | **7,5e-09 a 3,8e-06.** El v4 publicaba una banda más estrecha que la real |
| «El barrido con `PASSIVE` cabe en el 1,1 %» | **NO DEMOSTRADO.** El control nulo del refutador es **×1,07** (kernel) y **×1,20** (frame): un efecto del 1,1 % está por debajo de lo que el arnés resuelve |
| `P11`: el cociente **0,99934** | **Artefacto de ancla.** `_inverse_table` tiene suelo de 1.024 entradas; con otra ancla sale **1,066**, que invertiría el veredicto. Se retira la cifra, se conserva la prueba |
| `P5` sobrevivió a la purga de la regla 14 | **No debió.** Bytes con dispersión **cero** y margen del **11–19 %** en cinco semillas: el veredicto de C10 está decidido **antes de escribir código** |

**Y un defecto de método nuevo, que es el mío:** una estimación sirve para recortar
**lo que estima**. Recorté la cadencia con el coste de un formato que nadie iba a
escribir. Va como **regla 15**.

---

## 1. Capacidad

| fase | producción + instrumento, neto |
|---|---|
| 15 | **2.902** · 16 | **3.430** · 17 | **1.492** |

`git diff --shortstat <cierre anterior>..<cierre> -- src tests benchmarks games`.
Convención declarada: **cierre de fase a cierre de fase**.

---

## 2. U1 — La física no es determinista entre números de hilo

**Sigue siendo el primer frente, y la refutación lo confirmó por tres vías**, con
control nulo de dispersión **0**:

- **7 de 12 semillas divergen** a escala normativa, banda **7,5e-09 a 3,8e-06**.
- **El juego cambia**: `recolecciones` da **61.216 / 61.250 / 61.204 / 61.220** con
  1/2/4/8 hilos — **46 de 61.250, el 0,075 %**. Los cuatro números, exactos.
- **Es el reparto, no el kernel**: `hilos=1` contra el escalar, **12 de 12 bit a
  bit idénticas**. El mecanismo está en `colision.c:318-324` — la reducción suma
  `T` acumuladores por agente y la suma en float32 no es asociativa; con `T=1` hay
  un solo sumando y el orden es el del escalar.

### Lo que la refutación corrigió, y vale más que lo que había escrito

**El eje es la densidad de la escena, no la semilla.** Medido en tres escenas:

| escena | pares resueltos por paso | semillas divergentes |
|---|---|---|
| la de `tests/test_native.py` (n = 2.000) | ~200 | **0 de 12** (la 7 incluida) |
| escala normativa (n = 20.000) | ~26.000 | **7 de 12** |
| densidad de colonia (n = 4.000 en 64×64) | — | **11 de 12** (la 7 entre ellas) |

La Fase 11 **no aprobó «por la semilla que le tocó»**: aprobó porque su escena
resuelve dos órdenes de magnitud menos pares. Eso es más incómodo que lo que yo
había escrito, porque no es mala suerte: es que **el guardián mide en un régimen
que no es el del producto**.

**Y el guardián está verde hoy.** `tests/test_native.py::test_el_reparto_por_hilos_no_toca_el_resultado`
**pasa** — el motor tiene un test que afirma exactamente lo que este frente dice
que es falso. El v4 no lo nombraba.

`P1` — **el reparto deja de cambiar el resultado**, a hilos 1/2/4/8.
*Falla si*: diverge una sola de las 12 semillas a escala normativa, o si
`recolecciones` no da el mismo entero con los cuatro números de hilo.

`P2` — **el guardián se reescribe a un régimen que ve el defecto.**
*Falla si*: la escena nueva del test **no falla hoy** contra el kernel actual. Un
test que aprueba el defecto no es un guardián, y este frente no cierra sin tocarlo.

`P3` — **el coste del arreglo, publicado.** Si la reducción determinista cuesta
rendimiento, se publica el cociente pareado con su control nulo y decide el
director con el número delante.

**Mientras U1 no cierre, ningún criterio de esta fase pide «0,0 exacto» como
condición de aprobación**: los demás frentes miden identidad **a hilos fijos**.

---

## 3. U0 — La política de espera de OpenMP

**La mitad que aguanta**: sin `PASSIVE`, el barrido 1/2/4/8 abre **×2,21** (sim) y
**×2,09** (física) en la medición del refutador, contra un control nulo de
**×1,20** — el efecto supera su nulo y el ×1,95 del v3 reproduce por debajo.

**La mitad que no**: «con `PASSIVE` el barrido cabe en el **1,1 %**» queda
**NO DEMOSTRADO**, junto al titular que ya lo estaba. El control nulo del arnés es
**×1,07** (kernel) y **×1,20** (frame): un efecto declarado del 1,1 % está un orden
de magnitud por debajo de lo que la máquina resuelve. No se mide lo contrario —
**se mide que no se distingue de cero**, que es distinto y así se publica.

**Excepción metodológica declarada, y no es un olvido**: `OMP_WAIT_POLICY` la lee
el runtime de OpenMP al inicializarse, así que **dentro de un proceso no se puede
alternar**. El pareado intra-proceso que exige la Constitución §4.2 es **imposible
para este frente**: se mide entre procesos, con orden invertido en rondas impares,
y se dice.

**Y un confusor que hay que declarar**: dentro de un bloque, los cuatro puntos
bajan monótonamente (18,40 → 16,42 → 17,50 → 12,81) y la segunda ronda va entera
5–6 ms por debajo. Es deriva de secuencia del tamaño del efecto entero. **El
barrido de hilos bajo `PASSIVE` no es arbitrable en esta máquina.**

`P4` — **el frame contra el default de hoy**, entre procesos, orden invertido,
control nulo publicado.
*Falla si*: la mejora contra el default no supera el control nulo del arnés.

---

## 4. U2 — El delta, degradado a nota de informe

**La regla 14 se aplica también aquí, y el v4 no lo hizo.** El refutador midió que
los bytes de `m61` tienen **dispersión cero entre corridas** (544.638 / 554.488 /
405.429, idénticos) y que el veredicto de C10 **no se voltea en ninguna de cinco
semillas**, con margen del **11–19 %**:

| semilla | delta B=18 | foto | delta fresco |
|---|---|---|---|
| 13 | 10,89 | 11,09 | **8,11** |
| 1 / 2 / 3 / 4 | 11,06 / 11,67 / 10,97 / 11,29 | 11,28 / 11,92 / 11,19 / 11,54 | 8,24 / 8,69 / 8,19 / 8,45 |

El resultado está decidido por la **edad de base declarada**, que es un parámetro,
no una medición. Y la condición de fallo que el v4 escribió —«falla si se resuelve
sin decir cuál de los dos regímenes manda»— **falla solo si el autor olvida
escribir una frase**, y `m61` ya imprime esa frase desde antes de abrir la fase.

**Lo que queda como criterio es una sola cosa, y es la que nadie ha medido:**

`P5` — **el coste del delta RETIRADO**: `schema.pack` a secas, sin `_pending`, sin
la copia de la foto pendiente y sin `_prune`, contra `force_baseline`.
*Oráculo*: **bytes idénticos** entre los dos brazos.
*Falla si*: los bytes no coinciden — no se está midiendo la misma salida.
*Estado del número*: el juez de la tercera tanda midió **0,4835×** pero su
reproductor vivía en el scratchpad. Por la **regla 13** entra como **hipótesis con
receta**; el frente lo re-deriva con su script **publicado en el repositorio**.

**Todo lo demás de U2 va al informe**, no a la lista de salida: el par 8,11 / 11,09,
las cinco semillas, y el recuento de instrumento (`grep -rn "DeltaEncoder" tests/`
→ 64 usos en 8 ficheros).

---

## 5. U8 — Reducir el número de llamadas: **entra, en su versión barata**

**El v4 lo recortó entero, y el recorte estaba mal argumentado.**

**Lo que entra: la cadencia por cliente.** A cada cliente le toca 1 de cada `k`
ticks — `if (tick + i) % k: continue`. Superficie: un parámetro en el constructor
de `ServerLoop`, una condición en el bucle de `step_once` (`server.py:439`), y su
validación. **Decenas de líneas.**

`P6` — **`k=2` parte por la mitad las llamadas sin degradar el delta.**
*Umbral, con los números re-derivados hoy*: **25,0 llamadas/tick** contra 50,0, y
**cero fallbacks**. Los bytes y las llamadas son **deterministas entre corridas**;
son ellos los que arbitran, no los ms.
*Falla si*: aparece un solo fallback a `k=2`, o si las llamadas no bajan a la mitad
exacta.
*Y la frontera está medida*: a `k=3` aparecen **64 fallbacks** y a `k=4` son **420**
— la base envejece y el delta se degrada. **`k=2` es el único punto que no paga.**

`P7` — **el acuse se lleva por cliente, y esto es un defecto que la cadencia
destapa.** En mi primera corrida, con el acuse global —el que el banco usa hoy— la
cadencia deja **0 deltas y 0 fallbacks**: cada encode se convierte en foto completa
porque el acuse apunta a un tick que el cliente nunca recibió. 276.902 B en vez de
258.050.
*Falla si*: con cadencia puesta, `deltas + fallbacks` no suma el número de encodes.

**Lo que la cadencia cuesta, y se declara**: la latencia por cliente pasa de 1 a `k`
ticks — **50 → 100 ms a 20 Hz**. Es una decisión de producto, no de rendimiento, y
la toma el director con el número delante.

**Lo que sigue fuera, ahora con la estimación correcta**: el **formato nuevo** de
una llamada por tick, con oráculo e identidad byte a byte sobre 50 clientes × 60
ticks × varias semillas — **800–1.500 líneas, hipótesis, no medida**. Eso es lo que
no cabe. La palanca que no necesita formato nuevo, sí.

**Numeración**: había **tres `U2` distintos** vivos en el repositorio. Este frente
es `U8` y el Roadmap se corrige al cerrar la fase.

---

## 6. U4 — `_inverse_table`

`P8` — **la memoria por codificador no crece con la edad de la sesión.**
*Falla si*: crece más que **O(|base actual|)** con el conjunto vivo **constante**.
*La prueba, reproducida por el refutador con conjunto vivo fijo en 600*: la tabla
llega a **8,00 MB** a NetId 1.000.000 —exacto— y a **13.340,01 B por entidad
viva**, mientras el defecto crece **Θ(entidades vistas)** a 8,00 B por entidad.
*Y la cifra que se retira*: el cociente **0,99934** del v4 es **artefacto de ancla**
—`_inverse_table` tiene suelo de 1.024 entradas y con otra ancla sale **1,066**, que
invertiría el veredicto—. La conclusión aguanta; la cifra no viaja.

`P9` — **las altas por tick**, con documento y sección: el parámetro es del **§4 de
la Constitución** (presupuestos y escalas), no del §3, que es Runtime normativo.
*Falla si*: ningún banco existente lo ejerce, **o** el número del banco nombrado no
se mueve más que la dispersión entre corridas de ese banco — **7–20 % en `m60`**,
medido, no cero.

---

## 7. Lo que se retira del alcance, y por qué

| criterio del v3 | qué pasó |
|---|---|
| **`P13`** — los criterios fuera del CI | **Vacío**: `m63` da **4 de 4 mutantes del suelo muertos** y el control nulo sobrevive. Queda como deuda con su motivo: meter cronómetros en `pytest` empeora lo que la F17 §8 declara roto |
| **`P15`** — `phases` bit a bit | **Cerrado por medición.** Idéntico en las tres configuraciones, con **control de discriminación** (el filtro sí cambia el resultado). Y el mecanismo lo explica: un sistema `Structural` queda aislado en etapa de un miembro, y las etapas de un miembro se ejecutan **en línea**. La deuda 7 se cierra midiendo, no implementando |
| **`P14`** — SIN VEREDICTO bajo carga | **Cosmético**: `test_net_client.py:833` ya declara que SIN VEREDICTO es fallo, no skip, así que el CI queda igual de rojo. Nota de informe |
| **El recuento del delta** | Es un `grep`, no un criterio |

**Y se publica lo que se retira con su número**, porque un recorte silencioso se
lee como cobertura: **0 sistemas de producto declaran `PRESENTATION`** y **0 usan
`ThreadPoolExecutor`** fuera de los reexports.

---

## 8. U3 y U6 — las unidades de recorte

Sin cambios respecto del v4. `U3` (subsistema 44): kernel C **48,3–51,8 %**, y
`P10` lo abre solo si tras U1 y U0 queda **≥ 1,0 ms de holgura** bajo el §4 —fuente:
el coste medido del muestreo de altura en la Fase 12, 0,46–1,16 ms—; hoy dispararía
(física llana **10,3388 ms** contra 3,0). El sabotaje de C12 **se re-deriva con
script publicado** o no entra. `U6` (prefabs): `P11`, el recuento de lo que el
importador rechaza, es su **condición de entrada**.

---

## 9. El orden

1. **U1 — el determinismo**, con su guardián reescrito.
2. **U0 — la política de espera.**
3. **U8 — la cadencia por cliente.** Sube: es el frente más barato con efecto
   medido y determinista.
4. **U4 — `_inverse_table`.**
5. **U2 — el delta retirado**, lo único que queda del frente.
6. **U3 — subsistema 44.** Primera unidad de recorte; corte tras `P10`.
7. **U6 — prefabs.** Última unidad de recorte.

**Predicción de alcance (capacidad 1.492–3.430 líneas):** entran **U1, U0, U8 y
U4**. U2 si U1 cierra rápido. **U3 y U6 son las unidades de recorte.**

---

## 10. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **Un criterio vuelve a estar vacío** | Regla 14. Esta tanda mató tres más: `P5` del v4, y ya antes `P13` y `P15` |
| **La cadencia degrada el delta** | Medido: `k=2` **cero fallbacks**, `k=3` **64**, `k=4` **420**. `k=2` es el único punto que no paga |
| **La cadencia empeora la latencia** | **50 → 100 ms a 20 Hz**, declarado. Decisión de producto, la toma el director |
| **El barrido bajo `PASSIVE` no es arbitrable** | **NO DEMOSTRADO** y publicado con su control nulo y su deriva de secuencia |
| **`OMP_WAIT_POLICY` no admite pareado** | Excepción a la §4.2 **declarada**, no omitida: se mide entre procesos |
| **El 0,4835 del delta retirado** | **Hipótesis con receta**; su script se publica antes de usarse |
| **La máquina** | ×3,09 de sensibilidad a contención, y el motor la produce con la espera activa. El refutador midió con `_Total` entre **1 y 28 %** y declaró carga con cada número |

---

## 11. Metodología

Las catorce del v4, y una decimoquinta:

15. **Una estimación sirve para recortar lo que estima.** El v4 retiró `U8` entero
    con el coste de un **formato nuevo de una llamada por tick** (800–1.500
    líneas), cuando dentro del mismo frente había una palanca —la cadencia por
    cliente— que cabe en decenas y que parte las llamadas por la mitad. Recortar
    un frente exige estimar **la opción más barata del frente**, no la más cara; si
    no, el recorte no se argumenta: se justifica.
