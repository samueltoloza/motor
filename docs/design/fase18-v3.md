# Fase 18 — diseño v3

Sustituye a [fase18-v2.md](fase18-v2.md), enmendado por la segunda tanda de su
panel — **dos jueces más y un refutador, 7 bloqueantes**, y siete hallazgos
arbitrados con la máquina limpia.

**Tres cambios de fondo:**

1. **U0 ya no son los hilos: es la política de espera de OpenMP.** El refutador
   midió que **el número de hilos no tiene señal** y la espera activa sí.
2. **Entra un frente nuevo que nadie pidió y que vale más que el resto: la física
   no es determinista entre números de hilo, y cambia el juego.**
3. **Se revierte una corrección del v2 que era falsa.** Las cifras de capacidad
   del v1 reproducían; el juez que las tumbó falló por cobertura.

---

## 0. Qué cambia respecto del v2

| Qué decía el v2 | Qué arbitró el refutador, máquina al 3,9 % |
|---|---|
| «4 hilos son más lentos que 1; U0 baja los hilos» | **El número de hilos no tiene señal.** Con `PASSIVE`, el barrido 1/2/4/8 cabe en **11,061–11,187 ms (1,1 %)**; sin él va de 11,284 a **21,958 (×1,95)**. No hay mínimo distinguible |
| «El suelo sigue a los hilos, no al trabajo» | **El trabajo SÍ escala con los hilos**: con cero pares resueltos el kernel cuesta **×1,2745** a 4 hilos, y `acc_pool` pasa de 156 a 1.250 KB. El desalojo de caché **no queda descartado** |
| «Los estáticos en numpy son el 65,2 %» | **Refutado.** En la colonia real, 567 frames: kernel C **48,3–51,8 %**, estáticos **47,8–51,4 %**, frontera **0,30 %**. El kernel es la partida mayor |
| «Si el kernel queda por debajo del 30 %, el 44 no se abre» | **El kernel supera el 30 % con cualquier número de hilos** (margen 18–29 pp): el criterio no decide nada |
| «La capacidad no reproduce con ninguna lectura: 2.762/2.810/1.333» | **Falso, y lo escribí sin verificarlo.** `git diff --shortstat -- src tests benchmarks games` da **2.902 exacto** y **3.430 exacto**; F17 da **1.492**. El juez que lo tumbó no incluyó `games/` en ninguna de sus seis lecturas |
| P2: «la identidad no cambia con el número de hilos» | **Ya es falsa**, y pasa de criterio a frente propio (§2) |

**El defecto de método, y es el mismo de la fase anterior:** acepté la corrección
de un juez y la escribí como hecho **sin reejecutarla**. El v2 denunciaba
exactamente eso del v1 con el «31 % del kernel».

---

## 1. Capacidad, con el número arbitrado

| fase | producción + instrumento, neto |
|---|---|
| 15 | **2.902** |
| 16 | **3.430** |
| 17 | **1.492** |

Comando: `git diff --shortstat <apertura>..<cierre> -- src tests benchmarks games`.
Incluir `games/` no es un detalle: ahí vive `partida_ecs_3ms`, la puerta del
peldaño 1.

---

## 2. U0 — La política de espera de OpenMP

**Lo que el refutador midió**, 8 de 8 pares, máquina al 3,9 %:

| `h4` contra `h4` con `OMP_WAIT_POLICY=PASSIVE` | |
|---|---|
| Frame | **×1,47 [1,23..1,75]** |
| Suelo intercalado | **×1,65 [1,54..1,83]** |
| Ocupación de CPU | **60,0 % → 26,5 %** |
| `recolecciones` | **61.204 idéntico** — el juego no cambia |

`colision.c:206` incluye `<omp.h>` y `:251` llama a `omp_set_num_threads`. La
espera activa de OpenMP mantiene los hilos girando entre pasadas: **es lo que
encarece el frame y lo que infla el suelo con el que se mide**.

`P1` — **la política de espera pasa a PASSIVE y se declara dónde.**
*Umbral*: frame y suelo mejoran contra el default de hoy con IC90 que **no cruce
1,00**, sobre ≥ 8 pares invertidos y con la máquina declarada.
*Sabotaje*: la misma política en los dos brazos. Tiene que dar 1,00 ± el nulo.
*Control nulo obligatorio*: `h1` con y sin la variable —misma función C, **sin
OpenMP dentro**—. El refutador midió ese nulo en **0,7973 [0,7547..0,9914]**, o
sea **mayor que el efecto contra 1 hilo**, y por eso lo que se afirma es lo de
arriba y **no** «PASSIVE iguala 4 hilos a 1», que quedó **NO DEMOSTRADO**.

`P2` — **el número de hilos deja de ser una palanca declarada.** Con `PASSIVE`, el
barrido 1/2/4/8 cabe en el 1,1 %.
*Falsable*: si algún número de hilos separa del resto con IC90 que no cruce, el
hallazgo cae y `HILOS_POR_OMISION` sí es una palanca.

**Lo que este frente NO promete**: arreglar el cociente de la puerta. La ventana
del 2,3 % antes de `CAPACITY = 32_768` sigue ahí. Lo que promete es que **el
denominador deje de estar contaminado por el propio motor**.

---

## 3. U1 — La física no es determinista entre números de hilo

**No lo pidió nadie. Es el hallazgo mayor del panel y es un defecto del motor.**

*Medido por el refutador, 12 semillas:*

| | |
|---|---|
| Semillas que divergen | **7 de 12** (1,5e-08 a 4,8e-07) |
| Tras diez pasos | **6 de 12**, hasta **7,6e-06** |
| Efecto en el juego | `recolecciones` **61.216 / 61.250 / 61.204 / 61.220** por 1/2/4/8 hilos — **46 de 61.250, el 0,075 %** |
| `_fn_mt(hilos=1)` contra `_fn` | **bit a bit idéntico, 12 de 12** |

**Lo que rompe es el reparto, no la función.** Y el detalle que explica por qué
lleva siete fases sin verse: **la semilla 7 —la que usó la Fase 11— es una de las
cinco que NO divergen.** El criterio C5 de aquella fase aprobó por la semilla que
le tocó.

`P3` — **la física da el mismo resultado con 1, 2, 4 y 8 hilos, sobre ≥ 12
semillas.**
*Umbral*: **0 semillas divergentes de 12**, bit a bit, y `recolecciones` idéntico
en las cuatro configuraciones.
*Sabotaje*: la reducción en el orden en que terminen los hilos. Tiene que
divergir en ≥ 8 de 12.
*Y el criterio de la Fase 11 se reemite con su alcance corregido*: «0,0 exacto»
era **sobre una semilla**; el criterio nuevo declara cuántas.

`P4` — **la causa, atribuida.** `colision.c:257` hace `memset` de `n × hilos × 2`
por pasada y la reducción de `:318` va en orden fijo *a propósito* —el comentario
lo dice—, así que la divergencia no está donde el propio código creía. Se publica
**qué operación** rompe el orden, medido, no supuesto.

**Este frente pasa a ser el primero de la fase.** Un motor cuya simulación depende
del número de hilos no puede prometer partidas guardadas reproducibles, y el §7 de
la Constitución declara los modos de ejecución como contrato de primera clase.

---

## 4. U2 — El delta: medir `force_baseline`

Sin cambios respecto del v2, con una precisión que el panel obligó a escribir:
`force_baseline` conserva `pack`, la copia de la foto pendiente y el `_prune`
(`delta.py:218-253`), así que **mide «delta desactivado», no «delta retirado»**.
Las dos preguntas son distintas y el criterio dice cuál contesta.

`P5` — **el camino sin delta contra los otros dos**, pareado, rondas invertidas,
IC90 bootstrap de la mediana pareada, en el régimen normativo y en uno de fracción
móvil baja.
*Umbral*: `foto / mejor_delta ≤ 1,00` en el régimen normativo → el delta pasa a
opcional.
*Sabotaje*: forzar el fallback siempre en el brazo del delta; los dos brazos
tienen que coincidir.

`P6` — **qué instrumento queda sin objeto**, con recuento ejecutable contrastado
contra la lista de criterios que citan el delta.
*Falsable*: si el recuento y la lista no coinciden, el expediente está incompleto.

---

## 5. U3 — Física con terreno (subsistema 44)

**El perfil, arbitrado en la colonia real** (567 frames, no en un arnés):

| partida | 4 hilos | 1 hilo |
|---|---|---|
| Kernel C | **48,3–51,8 %** | 58,8 % |
| Estáticos en numpy | 47,8–51,4 % | 40,9 % |
| Frontera Python | **0,30 %** | 0,23 % |

**El 65,2 % de estáticos del v2 queda refutado**, y con él la reformulación que
hice del frente: el kernel es la partida mayor en las dos configuraciones.

**Y el umbral del 30 % del v2 no decide nada**: el kernel lo supera con cualquier
número de hilos, con margen de 18–29 puntos. Era, además, arbitrario — sin fuente
en el repositorio y cayendo justo entre las dos definiciones candidatas.

`P7` — **el criterio de apertura, re-derivado y falsable.** El 44 se abre solo si,
**tras U0 y U1**, el coste de física a la escala normativa deja **≥ 1,0 ms de
holgura** bajo el presupuesto del §4 — que es lo que el muestreo de altura costó
en la Fase 12 (0,46–1,16 ms).
*Falsable, y hoy dispararía*: la física llana cuesta **10,3388 ms** contra 3,0.
*Y esto es lo que el v2 no tenía*: un umbral con fuente —el coste medido del
muestreo— en vez de un porcentaje inventado.

`P8` — **C12: la broad phase conserva el orden de los pares.**
*Corrección obligada*: el par «307.818 con relieve / 0 en llano» que el v2 citaba
**no tiene receta ni script en el repositorio**, y según la lectura da 229.680
también en llano o 0 en todo terreno por álgebra. **El sabotaje se re-deriva y se
publica con su script**, o el criterio no entra.

`P9` — **C13: re-medición con y sin biblioteca nativa**, con la palanca para
forzar la degradación como parte del frente. Los «4 fallos» que el v1 citaba son
artefacto de la `.dll` no versionada, verificado.

`P10` — **los 143 tests de la premisa del plano**, con recuento por fichero. El
kernel afectado es el **15,8 % (64 de 405 SLOC)**, y **las 4 funciones exportadas
cambian de ABI**, que pesa más que el porcentaje.

**Primera unidad de recorte**, corte decidido tras P7.

---

## 6. U4, U5 y U7 — los frentes acotados

Sin cambios de fondo respecto del v2, con los predicados que el panel declaró no
falsables **reescritos o retirados**. El panel midió que **6 de 16 seguían sin
poder fallar** pese a que el §7 del v2 decía haberlos retirado; los que quedan
llevan aquí su condición de fallo escrita:

`P11` — `_inverse_table` no crece con la edad de la sesión.
*Falla si*: con altas continuas 10.000 ticks, la memoria por codificador crece más
que O(entidades vistas).

`P12` — las altas por tick, parámetro normativo del §3.
*Falla si*: ningún banco existente lo ejerce, o el número de alguno **no cambia**
respecto de hoy — que es la señal de que el parámetro no gobierna nada.

`P13` — los criterios de la Fase 17 que viven fuera del CI entran.
*Falla si*: un mutante del suelo **sobrevive** la batería.

`P14` — los dos criterios inestables bajo carga declaran su estado.
*Falla si*: con carga sintética inducida siguen emitiendo booleano en vez de SIN
VEREDICTO.

`P15` — el ejecutor con `phases` da el mismo resultado que el secuencial.
*Falla si*: no coincide bit a bit — y tras U1, esto ya no es una hipótesis remota.

---

## 7. U6 — Prefabs, morph targets y CUBICSPLINE

`P16` — **el recuento de lo que el importador rechaza hoy, sobre ficheros
reales.**
*Falla si*: el recuento no es reproducible con un comando, o si resulta que el
motor ya soporta lo que se le atribuye como deuda.
*Es la condición de entrada del frente*: sin ese número, cualquier criterio sobre
prefabs es una promesa sin tamaño.

---

## 8. La escala normativa, que el v2 dejó huérfana

El panel lo marcó como bloqueante: el v2 **cobraba** los 32.000 —el
`p99_publicable` que se arregla solo y el cambio de régimen del delta— **sin
frente, sin predicado y sin peldaño**.

Se resuelve así: **la escala no sube en esta fase**. Los dos efectos medidos se
recogen como **observaciones del panel**, no como entregas:

- A 32.000, `p99_publicable` pasaría a True estable en 11 de 13.
- A 32.000, la tasa de fallback del delta pasa de **0,1346 a 0,8053**, así que
  ningún número de red medido ahí es comparable con los de 20.000.

Y la ventana medida —**2,3 %** entre los 32.000 y el techo duro `CAPACITY =
32_768`— entra en el Roadmap como lo que es: **la razón por la que subir la escala
no es una salida viable** para la puerta del presupuesto.

---

## 9. El orden

1. **U1 — el determinismo de la física.** Es un corruptor del motor y condiciona
   cualquier medida de física posterior.
2. **U0 — la política de espera.** Arregla el denominador con el que se mide todo
   lo demás.
3. **U5 y U7** — el instrumento y `phases`, baratos.
4. **U2 — `force_baseline`.**
5. **U4 — `_inverse_table`.**
6. **U3 — subsistema 44.** Primera unidad de recorte; corte tras P7.
7. **U6 — prefabs.** Última unidad de recorte; empieza por P16.

**Predicción de alcance, con la capacidad arbitrada (1.492–3.430 líneas):** entran
**U1, U0, U5 y U7**. U2 y U4 si U1 cierra rápido. **U3 y U6 son las unidades de
recorte.**

---

## 10. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **`PASSIVE` no iguala 4 hilos a 1** | Declarado: quedó **NO DEMOSTRADO** porque el control nulo (0,7973) es mayor que el efecto. Lo que se afirma es la mejora contra el default de hoy, 8 de 8 |
| **El determinismo puede no arreglarse sin coste** | P3 exige 0 de 12 semillas divergentes; si el arreglo cuesta rendimiento, se publica el cociente y se decide con el número delante |
| **U3 sobre un presupuesto gastado** | P7 tiene umbral con fuente —la holgura de 1,0 ms del muestreo de altura— y hoy dispararía |
| **El sabotaje de C12 sin receta** | Se re-deriva con script publicado, o el criterio no entra |
| **La máquina** | Sensibilidad a contención **×3,09**, y el propio motor la produce con la espera activa. Los bancos que midan tiempo se serializan; el que mida física declara hilos **y** política de espera |

---

## 11. Metodología

Las doce del v2, y una decimotercera que esta tanda obliga a añadir:

13. **Una corrección de un revisor es una hipótesis hasta que se reejecuta.** El
    v2 escribió como hecho que las cifras de capacidad «no reproducen con ninguna
    de seis lecturas»; el arbitraje midió que **reproducen exactas** y que el juez
    había fallado por cobertura. Aceptar una corrección sin ejecutarla es el mismo
    defecto que citar un informe sin reejecutarlo — y el v2 denunciaba eso mismo
    del v1 en su primera página.
