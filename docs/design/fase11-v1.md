# Fase 11 — La simulación vive en la GPU

**Diseño v1. RECHAZADO por el panel de jueces** (2026-08-08):
[fase11-v1-panel.md](fase11-v1-panel.md). Seis bloqueantes, y ninguno es un
riesgo de los que este documento declaraba — la escala objetivo es autoimpuesta y
contradice la Constitución §4, los criterios C1 y C2 son mutuamente
incompatibles, y el cuello de botella real no es la física sino
`asignar_objetivos`, que se come el 56 % del presupuesto él solo.

Los riesgos que sí declaraba (§6) se cerraron con número **a favor** de la GPU:
la rejilla en compute cuesta 0,1646 ms y la contención de bus sube el render un
2,2 %. Se conservan para cuando el slice pida esta vía de verdad.

**No se escribe código contra este documento.** La v2 está pendiente.

---

## 1. El problema, medido

La colonia a **20.000 agentes**, headless, 600 frames tras 30 de calentamiento:

| Medida | Valor | Presupuesto |
|---|---|---|
| `python_total` p50 | **27,0789 ms** | 6,0 ms |
| **`fisica` p50** | **21,9207 ms** | — |
| `fisica` p90 / p99 | 26,8954 / 38,4375 ms | — |
| Pares candidatos por corrida | 40.815.227 | — |
| Pares resueltos por corrida | 30.934.560 | — |

**El 81 % del frame es colisión.** No es la IA —eso quedó medido en la Fase 6:
el coste de la utility AI es menor que el ruido del instrumento—, no es el ECS y
no es el render. Es resolver treinta millones de pares por corrida en numpy.

Esta es la deuda más antigua y más grande del proyecto: viene de la Fase 6b,
lleva cinco fases declarada, y **ninguna cantidad de trabajo en CPU la va a
cerrar**. 27,08 ms contra una puerta de 6,0 es 4,5×.

### Y la otra mitad del problema: dónde hay holgura

La Fase 10 midió el cociente GPU/CPU del slice completo: **0,62**. Manda la CPU,
pero ya solo por 1,6× —en la Fase 6b eran 16×—. La lectura no es «la GPU se está
llenando»: es que **el único lado con holgura es la GPU**, y el motor tiene
desde la Fase 10 pipelines de compute con **un solo consumidor de juguete**, la
reducción del picking.

---

## 2. Los spikes que fijan el diseño

`benchmarks/s17_simulacion_gpu.py`, ejecutado en la máquina de referencia
(i7-1065G7 + Iris Plus, portátil pasivo, estado térmico no controlado).

### S17a — el mismo trabajo, en compute

Rejilla uniforme de 2.025 celdas, anillo de 3×3, empuje simétrico proporcional a
la penetración: **la misma forma que el kernel de CPU**, cambiando dónde corre.

| Medida | Valor |
|---|---|
| **Colisión de 20.000 agentes, GPU p50** | **1,4374 ms** |
| Lo mismo en CPU (medido arriba) | 21,9207 ms |
| **Cociente** | **15,3×** |
| Agentes movidos (control de que hace trabajo) | 14.513 de 20.000 |

Marginal por *dispatch* medido con bracketing 1 → 8 → 1: **1,4374 ms**, con los
dos bloques de control a 1,4373 y 1,4091 y una deriva del 14,06 % en el encode.
El coste escala **lineal** con el número de dispatches, que es lo que hay que
comprobar antes de creerse una medida de GPU.

> **Corrección de instrumento, y va escrita porque es la trampa de la casa:** el
> primer intento atribuía las muestras de `drain_gpu_timings` por orden de
> llegada y daba **10,10 ms para un dispatch contra 1,35 para ocho** — el
> resultado invertido. El profiler resuelve con 1–3 frames de latencia. Se
> corrigió recogiendo por bloque homogéneo.

### S17b — el estado puede no volver

Un buffer creado con `STORAGE | VERTEX`, escrito por compute y leído por la
etapa de vértice, **se admite**. Es la pieza que hace que esto valga la pena: la
posición de un agente puede nacer, moverse y dibujarse sin cruzar el bus hacia
la CPU ni una vez.

### S17c — y cuánto cuesta que vuelva

| Medida | Valor |
|---|---|
| Leer 20.000 posiciones (240 KB) | **1,0463 ms** p50 |

O sea: **un readback por frame se come el 17 % del presupuesto entero**. El
diseño no puede permitirse traer el estado cada frame; tiene que traer, como
mucho, **agregados y selecciones**.

### S17d — la CPU espera a la GPU

Encode marginal por dispatch **1,4572 ms** contra 1,4374 de GPU: los dos números
coinciden. En un bucle que abre y cierra un frame por paso, **`finish()` bloquea
esperando a la GPU**, así que el ahorro bruto de 20 ms no llega entero a la CPU.
Es un riesgo declarado, no una sorpresa que descubrir en la implementación (§6).

---

## 3. Qué se construye

Cinco subsistemas. El nombre del módulo nuevo es **`engine.sim`** (L3: usa la
RHI, no la ventana).

| # | Subsistema | Qué es |
|---|---|---|
| **11** | **Estado residente** | `SimState`: campos SoA en buffers de GPU, doble búfer explícito, descriptor de campos con su dtype, y la creación con `STORAGE \| VERTEX \| COPY_SRC` |
| **12** | **Plan de pasos** | `SimPass`/`SimSchedule`: la secuencia de kernels declarada y ejecutada, con sus etiquetas de *timestamp*. Es el subsistema 0 de la Fase 10 aplicado a compute: **el plan se declara y se compara con lo ejecutado** |
| **13** | **Rejilla en GPU** | Conteo, *prefix sum* y reordenación en compute. Sin esto la colisión es O(n²) y el spike no se sostiene: la rejilla del spike la armaba la CPU |
| **14** | **Colisión en GPU** | El kernel medido en S17a, con su equivalencia contra el de CPU |
| **15** | **La frontera** | Qué cruza a CPU, cuándo y a qué precio: agregados, selección del picking, y el guardado (que sí lee entero, **una vez**) |

### La decisión estructural: dónde vive la verdad

Hoy la verdad está en el ECS y el render la copia cada frame. Con esto, para los
campos que declare el `SimState`, **la verdad pasa a estar en la GPU** y el ECS
guarda el *descriptor*, no los datos.

Eso no es un detalle de implementación: rompe tres cosas que hoy funcionan, y
las tres tienen criterio propio en §5.

1. **El guardado** (`World.snapshot()`) leía columnas de numpy. Ahora tiene que
   leer de la GPU — una vez, al guardar, no por frame.
2. **El picking** resuelve identificador → entidad con una tabla que llena la
   extracción. Si la extracción ya no copia posiciones, esa tabla cambia de
   dueño.
3. **El gameplay en Python** no puede leer `pos.xyz` sin pagar 1,05 ms. La
   frontera se declara: lo que el juego necesita por frame se calcula **en la
   GPU** y vuelve reducido, o no vuelve.

### Lo que NO entra

- **La IA no se mueve.** Está medida y no es la restricción (Fase 6). Moverla
  sería trabajo sin número que lo justifique.
- **Nada de `atomics` para el empuje.** El kernel de S17a acumula por lectura,
  no por escritura atómica: es determinista por construcción y no depende del
  orden de planificación. Cambiar a atómicos exigiría su propio criterio.
- **No se toca el layout de vértices ni la tabla de materiales.** La Fase 10
  pagó eso; volver a abrirlo aquí mezcla dos fases.

---

## 4. Unidades de diferimiento

Se difiere por **unidad**, no por subsistema:

| Unidad | Contenido | Por qué no se puede partir |
|---|---|---|
| **U1** | 11 estado + 12 plan + 13 rejilla + 14 colisión | La colisión sin rejilla es O(n²) (400 M pares) y la rejilla sin estado residente exige el readback que este diseño existe para evitar |
| **U2** | 15 frontera (guardado, picking, agregados) | Se puede diferir: sin ella el motor simula en GPU y **no se puede guardar la partida**, que es un estado declarable pero no entregable |

Si hay que recortar, se recorta **U2 entera y se dice**, no media colisión.

---

## 5. Criterios de salida

Todos falsables, todos con umbral, todos con sabotaje. La regla de la casa: un
criterio sin número ejecutado es una hipótesis.

### C1 — El presupuesto, que es la razón de la fase

**La colonia a 20.000 agentes, headless, con la física en GPU: `python_total`
p50 ≤ 6,0 ms.** Hoy son 27,0789.

- **Sabotaje**: forzar el camino de CPU con la misma escena tiene que **suspender**
  el criterio (27,08 ms medidos). Si no suspende, no se está midiendo la física.
- Se publica p50 (umbral), p99 (dispersión), suelo de plataforma y estado
  térmico, como exige la Constitución §4.1.
- **Cláusula que impide el autoengaño:** el criterio se mide con la **misma
  escena y la misma regla** que la Fase 6b — 20.000 agentes, mundo 220×220,
  radio 0,5, 8.000 recursos. Bajar agentes o quitar recursos lo invalida.

### C2 — El estado no vuelve por frame

**Bytes leídos de GPU a CPU por frame en régimen: exactamente 0**, con contador
publicado (`sim_readback_bytes`).

- **Sabotaje**: una lectura por frame de las posiciones tiene que hacer que el
  contador deje de ser cero **y** que C1 suspenda (1,0463 ms medidos × 60 = 17 %
  del presupuesto).
- El guardado sí lee: se mide aparte y se declara su coste.

### C3 — La GPU resuelve la misma física, no otra

Contra la implementación de CPU sobre **la misma escena y la misma semilla**:

| Medida | Puerta |
|---|---|
| Penetración máxima tras N pasos | ≤ 1,05 × la de CPU |
| Fracción de agentes con solape residual | ≤ 1,05 × la de CPU |
| Desviación de posición por agente, p99 | ≤ 1 % del radio |

- **Sabotaje**: un kernel que solo mira **la celda propia** (sin el anillo de
  3×3) tiene que romper las tres puertas. Es el error plausible que produce una
  física que *parece* funcionar.
- **Por qué no bit a bit**: el orden de acumulación de vecinos en la GPU no es el
  de numpy y la suma en coma flotante no es asociativa. Exigir identidad exacta
  sería exigir que la GPU se equivoque igual.

### C4 — La rejilla en GPU es la misma rejilla

`inicio` y la partición por celda tienen que coincidir **exactamente** con las
que calcula numpy sobre las mismas posiciones (son enteros: aquí sí se exige
identidad).

- **Sabotaje**: quitar el *prefix sum* y dejar los conteos crudos tiene que
  fallar la comparación y, además, romper C3.

### C5 — El render dibuja del buffer de simulación, sin copia

**Bytes extraídos por frame para posiciones: 0**, y la imagen tiene que ser la
misma que con el camino de copia dentro de la tolerancia de C3.

- **Sabotaje**: dibujar del buffer del frame anterior (el defecto crítico que la
  revisión de la Fase 10 encontró en el picking) tiene que ser detectable — un
  frame con un *spawn* enseña posiciones viejas.

### C6 — La partida sigue viajando

El criterio C5 de la Fase 10 se mantiene con el estado en GPU: **checksum
bit-idéntico** al guardar y cargar, y el ciclo converge en el primer paso.

- Se publica el **coste de guardar** con el estado en GPU (el readback completo).
- **Sabotaje**: guardar sin leer la GPU —quedándose con las columnas del ECS,
  que ya no son la verdad— tiene que cambiar la huella.

### C7 — La GPU no se come el frame gráfico

Esto es la enmienda §4.4 de la Constitución hecha criterio: **en una iGPU la CPU
y la GPU comparten bus**, y la fase mueve trabajo justo a ese bus.

- Con simulación en GPU y **con ventana**, el coste de los pases de **render**
  (escena, sombra, post) no puede subir más de un **20 %** contra la misma
  escena con la simulación en CPU.
- Se publica el veredicto `manda` y el cociente GPU/CPU, como en C11b de la
  Fase 10 (donde ya pasó de 0,06 a 0,62).
- **Este criterio puede suspender aunque C1 apruebe**, y esa es su razón de ser:
  ganar 20 ms de CPU perdiendo el render no es ganar.

### C8 — Determinismo declarado

Dos corridas del mismo escenario con la misma semilla, **en la misma máquina y
el mismo driver**, tienen que dar el mismo estado bit a bit tras 120 frames.

- Es alcanzable porque el kernel **no usa atómicos** y el orden de recorrido de
  vecinos lo fija la rejilla, que es determinista por C4.
- Si **no** se obtiene, se publica la magnitud de la divergencia y se declara —
  no se baja la puerta. El proyecto ya tiene un criterio no obtenido publicado
  como tal (C5(d) de la Fase 10) y eso es preferible a un criterio ablandado.

---

## 6. Riesgos declarados

| Riesgo | Qué se sabe ya | Mitigación |
|---|---|---|
| **La CPU espera a la GPU** y el ahorro no llega entero | Medido: encode marginal 1,4572 ms ≈ GPU 1,4374 ms | C1 mide `python_total`, que **incluye** la espera. Si el solapamiento no ocurre, el criterio lo dice |
| **Contención de bus en iGPU** | La enmienda §4.4 midió **~4×** de penalización en la simulación con la GPU dibujando | C7, y todas las medidas de CPU en `--headless` |
| **El ECS deja de ser la verdad** | Rompe guardado, picking y gameplay | C6 y C2; U2 declarada como unidad diferible con su consecuencia escrita |
| **Determinismo en GPU** | Sin atómicos es alcanzable; con ellos no | C8, y la prohibición explícita de atómicos en §3 |
| **La rejilla en GPU es el trabajo real** | El spike la armaba en CPU: el número de 1,4374 ms **no la incluye** | Es el primer subsistema que se implementa, y su coste se publica sumado al de la colisión antes de creerse C1 |
| **20.000 puede no ser alcanzable** | 27,08 → 6,0 exige quitar 21 ms y la física solo son 21,92 | Si C1 no se obtiene, se publica **a qué escala sí** se obtiene: el número es el resultado, no el aprobado |

---

## 7. Lo que este diseño promete y lo que no

**Promete** que la colisión de 20.000 agentes deja de costar 21,92 ms de CPU,
porque eso ya está medido en 1,4374 ms de GPU y el factor es 15,3×.

**No promete** que el frame entero baje a 6,0 ms: quedan 5,16 ms de simulación
que no son física, más lo que cueste la rejilla en GPU, más la espera. C1 es la
apuesta, y si sale que no, el informe publicará la escala a la que sí sale.

**No promete** determinismo bit a bit entre máquinas. C8 lo exige en la misma
máquina y el mismo driver, y eso es lo que se puede sostener.

---

## 8. Enmienda del director (2026-08-08): el Nivel C deja de ser el último recurso

La [enmienda 1 del ADR-0002](../adr/ADR-0002-frontera-nativa.md) permite escribir
C **cuando el banco demuestre que Python es el cuello de botella**, y quita la
precondición de haber agotado antes la vía de GPU compute.

Eso no es un matiz para este diseño: **es su premisa**. La Fase 11 se abrió con
«la CPU es el cuello, luego hay que ir a la GPU». Bajo la enmienda, la segunda
mitad de esa frase ya no se deduce de la primera.

### Lo que el banco dice de dónde está el techo

`benchmarks/s18_techo_de_python.py`, misma configuración que el slice (20.000
agentes, semilado 110, radio 0,5, cota 65.536, 3 pasadas), escena estática:

| Partida | p50 | % |
|---|---|---|
| Rejilla (`rebuild`) | 0,8338 ms | 7 % |
| Conteo de vecinas | 1,4872 ms | 12 % |
| **Expandir la lista de pares** | **4,3149 ms** | **34 %** |
| Resto (solver de 3 pasadas + estáticos) | 5,9259 ms | 47 % |
| **Total** | **12,5618 ms** | |

Y el número que decide la lectura: esa expansión de 4,31 ms produce
**0,27 MiB** — 16,2 MiB/s a 60 Hz. **No es ancho de banda.** Es el coste de unas
decenas de llamadas a numpy con sus temporales, en un bucle de nueve
desplazamientos, para materializar una lista que un bucle fusionado **no
necesitaría construir**.

O sea: el techo aquí es de la **segunda** clase de las dos que distingue el
banco. Python es el cuello, pero no por el intérprete: por materializar
resultados intermedios que solo existen porque numpy trabaja por operación y no
por elemento.

### Y eso pone las dos vías a competir por lo mismo

| | GPU compute (S17) | C nativo fusionado |
|---|---|---|
| Cómo gana | No materializa la lista: recorre la rejilla dentro del kernel | Igual: un bucle fusionado sin temporales |
| Medido | **1,4374 ms** para 20.000 agentes | **sin medir** (no hay toolchain) |
| Suelo fijo | Sí: ~1,4 ms, y la CPU **espera** (encode marginal 1,4572 ≈ GPU 1,4374) | No |
| Contención de bus en iGPU | Sí (§4.4 midió ~4×) → criterio C7 | No |
| Determinismo | Entre drivers, no garantizado → criterio C8 | Del lado que ya se sabe controlar |
| Estado residente | Rompe ECS, guardado y picking (U2 entera) | No rompe nada: mismas columnas |
| Coste de entorno | Ninguno, ya está | **Toolchain nativa por instalar** (no hay `cl`, `gcc`, `clang`, Cython ni Rust) |

**El tamaño del problema es lo que hace la comparación interesante**: 35–65 mil
pares por frame es *pequeño* para una GPU. Los 1,4374 ms medidos son en buena
parte suelo, no trabajo, y ese suelo no baja aunque el problema encoja.

### Lo que esto le pide al panel

El panel de jueces **no debe auditar solo el diseño GPU**. Tiene que juzgar el
fork, y para eso hace falta un número que hoy no existe:

> **S19 (pendiente): el mismo kernel de colisión, fusionado, en C.** Misma
> escena, misma semilla, mismas tres pasadas, con el fallback de numpy vivo como
> referencia y como test (ADR-0002, requisito que la enmienda **no** relaja).

Sin S19, elegir la GPU sería elegir por inercia del diseño ya escrito, que es
exactamente lo que el panel existe para impedir. **Y con S19 puede pasar que la
respuesta sea C y que esta fase cambie de nombre**; el diseño se ha escrito para
que eso sea un resultado aceptable y no una derrota.

**Bloqueante de entorno declarado:** S19 no se puede ejecutar hoy. El entorno no
tiene compilador de C ni Cython ni Rust, así que la comparación exige instalar
una toolchain nativa —decisión del director, con su coste de descarga y de
mantenimiento por plataforma, que es justo el coste que el ADR-0002 protege.

---

## 9. S19 ejecutado: el fork tiene número (2026-08-08)

Toolchain instalada (`Microsoft.VisualStudio.2022.BuildTools` con el workload de
C++), kernel en `benchmarks/s19_colision_nativa/colision.c`, banco en
`benchmarks/s19_techo_nativo.py`. Misma escena, misma semilla, mismas tres
pasadas, medición pareada muestra a muestra con inversión intra-par y 60 rondas.

### El resultado

| Corrida | numpy p50 | **C p50** | numpy/C | C / GPU(3 pasadas) |
|---|---|---|---|---|
| 1 | 18,1351 ms | **5,2172 ms** | 3,48× | 8,06× |
| 2 | 17,3782 ms | **4,8334 ms** | 3,60× | 7,47× |
| 3 | 12,1928 ms | **3,6334 ms** | 3,36× | 5,61× |

**Los absolutos derivan y el cociente no**: numpy se mueve un 49 % entre
corridas y `numpy/C` se queda en **3,36–3,60×**. Eso es exactamente para lo que
sirve la medición pareada, y es la razón de que el veredicto se lea del cociente
y no del reloj.

### Equivalencia: es la misma física

| Medida | numpy | C |
|---|---|---|
| Pares candidatos | 35.411 | **35.411** |
| Pares resueltos | 24.403 | 24.422 (**+0,08 %**) |
| Penetración residual (verificador honesto) | 2,2 × 10⁻⁵ | **2,2 × 10⁻⁵** |
| Agentes solapados sobre tolerancia | 0 | **0** |

El 0,08 % de diferencia en pares resueltos es orden de suma en coma flotante, no
otra física: el validador previo, sobre 500 agentes, dio **608 contra 608** y una
desviación máxima de posición de **1,19 × 10⁻⁷** — un ulp de float32.

### Y aun así, la GPU gana

| Vía | Coste | Qué incluye |
|---|---|---|
| numpy | 12,19–18,14 ms | rejilla + lista de pares + 3 pasadas |
| **C fusionado** | **3,63–5,22 ms** | rejilla + 3 pasadas, sin lista |
| **GPU compute** | **0,2412 ms** una pasada · **0,647 ms** estimadas tres | 3 pasadas, **sin la rejilla** |

**C / GPU = 5,6–8,1×** a favor de la GPU. Con el matiz que hace honesta la
tabla: el número de GPU **no incluye construir la rejilla**, que en el spike la
arma la CPU y que en el diseño es el subsistema 13. El de C sí la incluye.

### Tres correcciones de instrumento, y las tres cambiaban el veredicto

1. **La celda del spike de GPU estaba mal.** Usaba 4,92 —la celda de la rejilla
   de *objetivos* de la colonia— cuando la física usa celda = diámetro = 1,0.
   Con la celda gorda cada agente escanea ~89 vecinos en vez de ~3: la GPU
   resolvía un problema **28× más grande**. Corregido, su coste cae de 1,4374 a
   **0,2412 ms**, y el número que este diseño publicó en §2 era pesimista.
2. **El envoltorio del kernel en C medía sus propias copias.** Extraer las dos
   columnas de un `(n,3)` con `ascontiguousarray` costaba **4,4 ms de los 7,81**
   medidos — más que el kernel entero. Se pasa `stride` a C y el `(n,3)` del ECS
   se lee tal cual.
3. **El kernel en C no hacía la misma física** en su primera versión: aplicaba
   los empujes en el sitio (Gauss-Seidel) y reconstruía la rejilla en cada
   pasada, cuando numpy acumula (Jacobi) y expande la lista **una vez**. Lo cazó
   un validador en Python puro sobre 500 agentes **antes de compilar nada**.

### Qué queda por saber antes de que el panel decida

- **El C es de un solo hilo y escalar.** Cuatro núcleos y SIMD son un factor
  plausible de 3–6× que nadie ha medido. Si se materializara, C quedaría en el
  mismo orden que la GPU **sin** romper el ECS ni pagar el readback.
- **La rejilla en GPU no está medida.** Es el subsistema 13 y el riesgo ya
  declarado en §6; hasta que exista, el 0,647 ms es un suelo, no un total.
- **El presupuesto no lo cierra ninguna de las dos por sí sola.** La física baja
  de 21,92 ms a ~4,8 (C) o ~0,65 (GPU), pero el frame son 27,08 y quedan 5,16 ms
  de simulación que no es física. C1 sigue siendo la apuesta, no el resultado.

---

## 10. S19b: C multihilo NO cierra el presupuesto (2026-08-08)

La incógnita que §9 dejó abierta —«el C es de un solo hilo y escalar, 3–6×
plausible sin medir»— ya está medida. `benchmarks/s19b_c_multihilo.py`, OpenMP
sobre bandas de filas de celdas con un acumulador por hilo, `/openmp /arch:AVX2`,
tres corridas de 40 rondas alternando configuraciones.

| Hilos | Corrida 1 | Corrida 2 | Corrida 3 | Aceleración |
|---|---|---|---|---|
| 1 | 4,8824 ms | 4,749 ms | 5,193 ms | 1,00× |
| 2 | 3,1001 | 3,343 | 3,321 | 1,42–1,57× |
| **4** | **2,9284** | 3,445 | **3,027** | **1,38–1,72×** |
| 8 | 3,4251 | 3,590 | 3,914 | 1,32–1,43× |

**La aceleración es 1,7× sobre cuatro núcleos, no 3–6×.** Y con ocho hilos
lógicos **empeora**: el hyperthreading no ayuda a un kernel que ya está limitado
por memoria. AVX2 tampoco aportó nada medible, lo cual era esperable con ~2
vecinos por agente: no hay anchura que vectorizar.

**Determinismo, y este número sí es redondo:** la desviación máxima contra el
kernel de un hilo es **0,0 exacta** con 2, 4 y 8 hilos, con los mismos 32.335
pares resueltos. El acumulador por hilo con reducción en orden fijo hace que el
reparto no toque el resultado — que es justo lo que la vía GPU tiene que
demostrar en su criterio C8 y aquí sale gratis.

### El veredicto del fork

| Vía | Física | Frame estimado (+5,16 ms que no es física) | ¿Cierra los 6,0? |
|---|---|---|---|
| numpy (hoy) | 21,92 ms | 27,08 ms | **no**, 4,5× fuera |
| C 1 hilo | 4,75–5,19 | ~10 ms | no |
| **C 4 hilos** | **2,93–3,45** | **8,09–8,50 ms** | **no**, 35 % fuera |
| **GPU (3 pasadas)** | **0,647** | **~5,81 ms** | **sí, por poco** |

**C nativo, exprimido, se queda a 8,1 ms contra una puerta de 6,0.** No es un
fracaso de C —pasa de 21,92 a 2,93, un 7,5×— es que el presupuesto de esta fase
no lo fija la física sino la suma, y quedan 5,16 ms que no son física.

Advertencia sobre esa última columna: **el frame estimado es una suma, no una
medición**. Supone que quitar la física no cambia el resto, y en la vía GPU
supone además que la rejilla en compute sale gratis y que la espera de la CPU se
solapa. Los dos supuestos son los riesgos ya declarados en §6, y C1 existe
precisamente para medirlos en vez de sumarlos.

### Lo que esto le deja al panel

El fork ya no es «GPU u opinión». Es esto:

- **La GPU es la única vía medida que cabe en el presupuesto**, y cabe por poco.
- **C es 7,5× sobre numpy, determinista, sin readback, sin romper el ECS y sin
  contención de bus** — pero no llega.
- Queda una tercera opción que ninguno de los dos spikes ha explorado y que el
  panel debería considerar: **atacar los 5,16 ms que no son física**. Si esa
  partida bajara, C entraría en presupuesto y la fase costaría una fracción de
  lo que cuesta romper el ECS.
