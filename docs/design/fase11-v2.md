# Fase 11 — La simulación cabe en el presupuesto (v2)

**Diseño v2. SUSTITUIDO por la [v3](fase11-v3.md)**, que amplía el alcance por
decisión del director: mismos cuatro subsistemas más las tres deudas de
instrumento que la Fase 10 dejó medidas y sin pagar. Este documento se conserva
porque su §1–§3 es la argumentación que justifica el cambio de objetivo, y la v3
la hereda entera.

Reescrito en su momento tras el rechazo del
[panel de jueces](fase11-v1-panel.md) a la [v1](fase11-v1.md).

La v1 proponía llevar la simulación a la GPU. El panel la rechazó con seis
bloqueantes, y el que los ordena todos es el primero: **el objetivo era
autoimpuesto**. Esta versión arregla el objetivo antes que la solución.

---

## 1. Qué cambia respecto a la v1

| | v1 (rechazada) | v2 |
|---|---|---|
| Objetivo | 20.000 agentes | **5.000** — el techo que declara la Constitución §4 |
| Vía | Estado residente en GPU | **Nivel C**, kernel fusionado (ADR-0002 enmienda 1) |
| Qué rompe | ECS como fuente de verdad, guardado, picking | **Nada**: mismas columnas, mismo ECS |
| Criterios | 8, dos de ellos incompatibles entre sí | 7, ninguno depende de otro |
| La GPU | el centro de la fase | **aplazada con su número** (§7) |

---

## 2. El problema, a la escala que el proyecto declara

`docs/00-CONSTITUCION.md:72`: «Lógica por-entidad en Python puro: **techo de
diseño ~5.000 entidades activas**». Ese es el objetivo, y no otro. Los 20.000 de
la v1 eran el **control positivo** de la Fase 6b —un sabotaje del instrumento,
elegido por desproporcionado— convertido en meta por una cita invertida.

Medido con la máquina en silencio, headless, 600 frames tras 30 de calentamiento:

| Agentes | `python_total` p50 | Física p50 | ¿Cabe en 6,0 ms? |
|---|---|---|---|
| 4.000 | 5,8088 ms | 3,1948 | **sí** |
| **5.000** | **8,0971 ms** | **4,5027** | **no, por 1,35×** |
| 20.000 (control positivo) | 27,0789 | 21,9207 | no, por 4,5× |

**El problema existe y es de 1,35×, no de 4,5×.** A 4.000 el motor ya cabe hoy
sin tocar nada; a 5.000 se sale, y 5.000 es el número que la Constitución
declara.

### De qué está hecho ese frame

Repartido por el panel (medido quitando `colisionar` del schedule, no restando):

| Partida | A 20.000 | Fracción |
|---|---|---|
| Colisión | 21,92 ms | 81 % |
| **`asignar_objetivos`** | **4,31 ms** | **65,5 % de lo no-físico** |
| `mover` | 0,98 | 15,0 % |
| `decidir` | 0,61 | 9,2 % |
| `recolectar` | 0,57 | 8,6 % |
| `necesidades` + `colorear` | 0,11 | 1,6 % |

Y dentro de la colisión, medido en S18: **el 34 % se va materializando una lista
de pares de 0,27 MiB** —16 MiB/s, o sea que no es ancho de banda sino coste por
operación de numpy—. Confirmado por el panel desde el otro lado: **con el solver
entero apagado la física sigue costando 15,6 ms**, así que el 72 % del coste es
construir la lista, no resolverla.

Eso es lo que hace que la vía sea un **kernel fusionado**: no gana por «ser
compilado», gana por no materializar nada.

---

## 3. La vía: Nivel C, y ya está medida

La [enmienda 1 del ADR-0002](../adr/ADR-0002-frontera-nativa.md) autoriza el
Nivel C cuando el banco demuestre que Python es el cuello. El banco existe
(S18), el kernel existe (`benchmarks/s19_colision_nativa/colision.c`) y está
medido:

| Agentes | numpy | **C, 4 hilos** | Cociente | Penetración residual (verificador honesto) |
|---|---|---|---|---|
| 4.000 | 4,3507 ms | **1,1242 ms** | 3,87× | 0,00001 / **0,00001** |
| 5.000 | 4,8771 ms | **1,2704 ms** | 3,84× | 0,00001 / **0,00001** |
| 20.000 | 12,19–18,14 | 2,93–3,45 | 3,4–3,9× | 2,2 × 10⁻⁵ / **2,2 × 10⁻⁵** |

**A 5.000 agentes: 1,27 ms de física contra 4,50 de numpy.** Sumado a los ~3,60
ms que no son física, el frame quedaría en **~4,87 ms** contra una puerta de 6,0.

> Ese 4,87 es una **suma, no una medición**, y el panel criticó exactamente ese
> tipo de estimación. Medirlo integrado es el criterio C1 y el primer trabajo de
> la fase, no su conclusión.

### Lo que ya está verificado del kernel

- **Es la misma física, no una parecida.** Mismo medio vecindario, mismo Jacobi,
  misma rejilla construida una vez por paso. Validado contra numpy **antes de
  compilar** con una transcripción en Python puro: 608 pares resueltos los dos,
  desviación máxima de posición **1,19 × 10⁻⁷** —un ulp de float32—.
- **Es determinista.** Desviación **0,0 exacta** entre 1, 2, 4 y 8 hilos, con los
  mismos 32.335 pares resueltos. El acumulador por hilo con reducción en orden
  fijo hace que el reparto no toque el resultado.
- **No asigna nada por frame** y lee el `(n,3)` del ECS con stride, sin copiar
  columnas.

---

## 4. Qué se construye

| # | Subsistema | Qué es |
|---|---|---|
| **16** | **`engine.native`** | La frontera: descubrimiento de la DLL, carga con `ctypes`, y **degradación limpia a Python puro si no está**. Es el módulo que hace que el Nivel C no sea una dependencia dura |
| **17** | **Colisión nativa** | El kernel de S19/S19b promovido a `src/`, detrás de la interfaz de `engine.physics.collision`, con selección por configuración |
| **18** | **Construcción** | Cómo se compila la DLL: script reproducible, artefacto fuera del control de versiones, y qué pasa en una máquina sin toolchain |
| **19** | **`asignar_objetivos` medido** | El panel dejó sin medir **su reparto interno** (consulta de rejilla contra lógica de reserva). Es el 56 % del presupuesto y nadie sabe de qué está hecho |

### Lo que NO entra

- **El estado no se mueve a la GPU.** Ni residencia, ni readback, ni frontera:
  el ECS sigue siendo la fuente de verdad y el guardado, el picking y el gameplay
  siguen funcionando como hoy.
- **No se optimiza `asignar_objetivos`.** Esta fase lo **mide** y publica su
  reparto. Optimizarlo sin saber de qué está hecho es adivinar, y el número que
  hace falta no existe todavía.
- **No se toca la IA.** Medida en la Fase 6: su coste es menor que el ruido del
  instrumento.

---

## 5. Unidades de diferimiento

| Unidad | Contenido | Se puede diferir |
|---|---|---|
| **U1** | 16 frontera + 17 colisión + 18 construcción | **No.** El kernel sin la frontera es una dependencia dura, y la frontera sin el kernel no sirve para nada |
| **U2** | 19 `asignar_objetivos` medido | **Sí**, y si se difiere se dice: la fase entregaría el presupuesto cumplido sin saber cuál es el siguiente techo |

---

## 6. Criterios de salida

Siete, todos falsables, todos con umbral y sabotaje. Ninguno depende de otro
—que es el defecto que el panel encontró en la v1, donde C1 y C2 no podían
aprobar a la vez—.

### C1 — El presupuesto a la escala declarada

**`python_total` p50 ≤ 6,0 ms con 5.000 agentes**, headless, mundo 220×220,
radio 0,5, recursos = 0,4·N, con estado térmico declarado y máquina en silencio.
Hoy: 8,0971 ms.

- **La física corre en TODOS los frames.** El panel encontró que con física cada
  4 frames el criterio aprueba (5,13 ms p50) sin que nadie gane nada: tres de
  cada cuatro frames no hacen nada y el residuo se duplica. Se publica
  `frames_con_fisica / frames` y tiene que valer 1,0.
- **Sabotaje**: forzar el camino de numpy con la misma escena tiene que
  **suspender** (8,0971 ms medidos).
- **La escala máxima que cumple se publica como resultado, barrida hasta que
  falle** — no como aprobado. 20.000 se mantiene como **control positivo**, que
  es el papel que le dio la Fase 6b.
- Se publica p50 (umbral), p99 (dispersión) y el suelo de plataforma.

### C2 — El kernel nativo resuelve la misma física

Contra el camino de numpy, misma escena y misma semilla, con el verificador
**honesto** (`penetracion_honesta`, el que no comparte código con el solver):

| Medida | Puerta |
|---|---|
| Penetración residual | dentro del 5 % de la de numpy |
| Pares resueltos | dentro del 1 % |
| Desviación de posición por agente, p99 | ≤ 1 % del radio |

- **Sabotaje**: un kernel que mire solo la celda propia —sin el medio vecindario—
  tiene que romper las tres puertas.
- **No se exige identidad bit a bit** contra numpy: el orden de acumulación no es
  el mismo y la suma en coma flotante no es asociativa. Exigirlo sería exigir que
  C se equivoque igual que numpy.

### C3 — Determinismo

Dos corridas del mismo escenario con la misma semilla dan el **mismo estado bit a
bit** tras 120 frames, **y el resultado no depende del número de hilos**.

- Ya medido en el spike: desviación 0,0 exacta entre 1, 2, 4 y 8 hilos.
- **Sabotaje**: sustituir el acumulador por hilo por escrituras compartidas tiene
  que romperlo.

### C4 — El fallback en Python puro vive y se prueba

Requisito del ADR-0002 que la enmienda **no** relaja: la implementación de numpy
se mantiene **como referencia y como test**.

- El banco corre **las dos** implementaciones y compara (es C2).
- Existe una forma declarada de elegir camino, y el camino de numpy es el que se
  usa si la DLL no está.
- **Sabotaje**: borrar la DLL no puede romper ni un test que no sea el del propio
  camino nativo.

### C5 — La frontera nativa está aislada

El motor **arranca y pasa la suite entera sin la DLL**, en una máquina sin
toolchain.

- Se mide: `pytest tests -q` con la DLL borrada tiene que dar el mismo número de
  tests pasados, salvo los que declaren `requires_native`.
- Ningún módulo fuera de `engine.native` importa `ctypes` ni conoce la ruta de la
  biblioteca.
- **Sabotaje**: un `import` de `ctypes` en `engine.physics` tiene que fallar el
  test de capas, como ya hace con wgpu y glfw.

### C6 — La construcción es reproducible y está documentada

- Un script construye la DLL desde cero en una máquina con MSVC, y **falla con un
  mensaje que dice qué falta** si no lo hay.
- El artefacto (`.dll`, `.obj`, `.lib`) **no entra en el control de versiones**.
- Se publica el tiempo de compilación y los flags, y **por qué** cada flag: `/O2`
  sí, `/fp:fast` **no** —reasociar sumas en coma flotante cambiaría lo que C2
  compara—.

### C7 — `asignar_objetivos`, medido por dentro

El panel midió que cuesta el **56 % del presupuesto** y dejó explícitamente sin
medir **de qué está hecho**. Esta fase lo publica:

- Reparto interno: reconstrucción de rejilla (1 de cada 8 frames), consulta
  `nearest`, re-derivación de `_destinos`, y desempate de reserva.
- Su fracción del presupuesto a 5.000 agentes.
- **No se le pone puerta de rendimiento**: sin el reparto, cualquier umbral sería
  inventado. La puerta es que **exista el número**.

---

## 7. La GPU: aplazada, con su número en el expediente

El panel midió la vía GPU mejor de lo que la v1 la había medido, y esos números
no se tiran:

| Medida | Valor |
|---|---|
| Rejilla uniforme completa en compute | **0,1646 ms** |
| Colisión, 3 pasadas | 0,5567 ms |
| **Física completa en GPU** | **0,7129 ms** (repetida al final: 0,7178, deriva 0,7 %) |
| Contención de bus (criterio C7 de la v1) | **+2,2 %** sobre el render, umbral 20 % |
| Readback de 20.000 posiciones | 1,0463 ms |

**La vía funciona.** Lo que no existía era el problema que justificaba pagar su
coste arquitectónico. El día que el slice pida partículas, multitudes o cualquier
cosa por encima del techo de ~5.000, esta fase ya está medida y el diseño v1
sigue siendo su punto de partida — con sus seis bloqueantes corregidos.

---

## 8. Riesgos declarados

| Riesgo | Qué se sabe | Mitigación |
|---|---|---|
| **El 4,87 ms es una suma, no una medida** | 1,27 medido + 3,60 derivado por resta | C1 mide `python_total` integrado. Si no cabe, se publica a qué escala sí |
| **La toolchain nativa es una dependencia de desarrollo nueva** | MSVC son varios GB y no está en todas las máquinas | C5 y C6: el motor funciona sin ella y el fallo dice qué falta |
| **Dos implementaciones que divergen con el tiempo** | Es el coste real del Nivel C: cada cambio en la física hay que hacerlo dos veces | C2 corre en el banco y las compara en cada suite |
| **`asignar_objetivos` es el siguiente techo** | 56 % del presupuesto, sin reparto conocido | C7 lo mide. La fase siguiente decidirá con ese número |
| **La aceleración multihilo es 1,7×, no 4×** | Medido: el kernel está limitado por memoria, y con 8 hilos lógicos empeora | 4 hilos es la configuración declarada; el número se publica con su dispersión |

---

## 9. Lo que este diseño promete y lo que no

**Promete** que la colisión de 5.000 agentes baja de 4,88 a 1,27 ms, porque ya
está medido en un banco con la misma física verificada contra numpy.

**No promete** que el frame entero baje de 6,0 ms: quedan ~3,60 ms que no son
física y que esta fase no toca. C1 es la apuesta; si sale que no, el informe
publicará la escala a la que sí sale, que es el resultado igualmente.

**No promete** nada por encima de 5.000 agentes. Ese techo lo declara la
Constitución, y subirlo es una decisión de producto que hoy no está tomada — con
su enmienda y su justificación, no con un valor por omisión de `argv`.
