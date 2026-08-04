# Panel de jueces — Fase 6b (`cierre-v1.md`)

**16 agentes · 5 lentes con refutación que ejecuta · 8 hallazgos confirmados, los
ocho críticos y los ocho con número ejecutado.**

Este documento es la salida del panel, sin editar salvo el encabezado. Las
enmiendas se aplican al diseño; aquí queda el porqué.

---

# 1. VEREDICTO

**NECESITA ENMIENDA — mayor.** Cinco de los siete criterios de salida (A, B, C, D→parcial, E, G) están rotos por construcción: A y E **no pueden pasar** con datos válidos, B y C **no pueden fallar** cuando deberían, G no puede fallar por lo único que rompe el release. El objetivo 1 (GPU) es viable y ya tiene respuesta medida; el objetivo 2 (p99) es **inejecutable tal como está escrito** y hay que reescribirlo, no ajustarlo. El diseño no es inviable: los cuatro objetivos siguen en pie con las enmiendas de abajo.

---

# 2. ENMIENDAS, SECCIÓN POR SECCIÓN

## §2 — Objetivo 1 (GPU)

**E1. Añadir la QUINTA trampa** (medida: explica el 93,8 % de la pérdida; atribución exacta 209/209 en 5 corridas). Redacción para insertar como punto 5:

> 5. **Ranura única sobrescrita.** `GpuTimings` vive en `self._timings`, una sola ranura que `_collect_timings` puede sobrescribir hasta `_TS_STAGING_RING` (=3) veces dentro de **una misma llamada**, mientras el consumidor solo observa un valor por frame (`gpu_timings` únicamente cambia en `begin_frame`). Con latencia de 1–3 frames varias muestras resuelven juntas de forma rutinaria y las anteriores se pierden **aunque se hayan publicado**. Medido: 196 de 209 muestras perdidas (93,8 %) son sobrescritura; 13 (6,2 %) son el filtro `entry["frame"] > frame_index`; **0 (0,0 %) son el anillo agotado**.

**E2. Declarar muerta la trampa 2.** `_take_free_staging()` devolvió `None` **0 veces en 3.780 encodes** (6 corridas del slice a 4.000 ag.). Se mantiene el contador, se retira como riesgo esperado y se retira del §8 el riesgo «la cobertura cae con vsync».

**E3. Sustituir «Cotas de cordura»** (la actual es falsa para datos válidos: la viola el 2,0–2,8 % de frames a 20k y el 23,5–30,4 % a 120k, con el instrumento pasando su propia prueba de escala a 4,124×). Redacción nueva:

> - **Cotas de cordura.** (a) `0 < ms` por pass — caza el cero exacto y el periodo perdido; medido: 0 ceros exactos en 5 corridas. (b) Sobre la corrida completa, `ms de pass ≤ K × periodo p50 de presentación observado`, con **K = 4 declarado** y el periodo medido en la propia corrida, no el vsync nominal. **No existe cota per-frame**: la GPU es asíncrona y encolada, un pass absorbe la espera de imagen del swapchain y puede abarcar más pared que el frame de CPU que lo encoló — eso es correcto, no un periodo mal leído. El factor de escala ya lo verifica `_timestamp_period` (52,0833 ns = 1/19,2 MHz, verificado) más la prueba de escala.

**E4. §7 debe declarar que el objetivo 1 TOCA LA RHI.** `_collect_timings` debe entregar **todas** las muestras resueltas (callback `on_timings` o anillo de `GpuTimings`) más un contador de descartes. Sin eso el criterio B no puede detectar el fallo por construcción.

## §3 — Objetivo 2 (p99): reescribir entero

**E5. Retirar «p99 ≤ 3,0 ms» como umbral de re-derivación.** Contradice Constitución §4.1 de frente. Evidencia acumulada del panel: **0 de 77 corridas** headless (41 + 36) cumplen p99(sim) ≤ 3,0 ms a ninguna escala, **incluida 200 agentes** (p50 0,67–1,30 ms) y **incluida carga nula sin motor** (bloque Python de coste fijo: p50 0,71 ms → p99 4,49 ms). Con **N=1 agente** el p99 ya vale 1,75–2,15 ms, el 58–72 % del presupuesto.

**E6. Re-derivar sobre la MEDIANA (§4.1), máquina fría, estado térmico declarado.** El p50 **sí** discrimina: 4000 > 2000 en 37/40 pares con rangos casi disjuntos ([2,071–2,730] vs [2,433–3,784] ms); ρ(escala, p50) = +0,836 contra ρ(escala, p99) = +0,471.

**E7. El p99 se publica como DISPERSIÓN, nunca como umbral,** y siempre acompañado de:
- **control nulo del instrumento** en la misma sesión (misma escala, escala despreciable N≈1–10),
- **suelo de plataforma** con carga de coste constante sin motor,
- regla de publicabilidad: *un p99 cuya distancia al suelo sea menor que la dispersión entre corridas no es publicable.*

**E8. Sustituir la predicción registrada.** «El número baja de 4.000» **se auto-confirma bajo cualquier ruido** — se cumpliría con el motor sustituido por `pass`. No es falsable. Predicción nueva, falsable:

> Predicción registrada: sobre la **mediana** con máquina fría, el número sostenible contra 3,0 ms se mantiene en 3.000–5.000 agentes. Falla si cae fuera de ese rango o si el control nulo 2.000-vs-2.000 se solapa con el par 2.000-vs-4.000.

**E9. Añadir un tercer desenlace al §3.** El diseño solo contempla «baja» / «no baja»; el real medido es «ninguna escala pasa». Debe estar escrito.

**E10. Declarar la limitación del pareado.** El pareado intra-proceso entre escalas (§4.2) **no es implementable** sin tocar `games/colonia/gameplay.py`: el estado vive en singletons de módulo dimensionados a CAPACIDAD=32768 (`_brain`:154, `_turnos`:155, `_features`:156, `_scratch_bool`:158, `_destinos`:260, `_grid`:288, `_elegidos`:287, `_pedidos`/`_sin_candidato`:315-316). *(Hipótesis fuerte por lectura de código, no ejecutada.)* Sustituto: **control nulo N-vs-N en procesos separados** como salvaguarda.

## §4 — Objetivo 3

**E11.** El ataque 2 sobrevive como ataque válido (el wheel lleva **0 de 4** ficheros de `games/`; `python -m games.colonia` desde instalación limpia → `ModuleNotFoundError`), pero **el guion debe decir qué evidencia devuelve el tercero** y qué es «pasar». Añadir un quinto ataque, no cubierto y el único que importa: **arrancar el slice CON ventana desde el wheel instalado y dibujar un frame.** Hoy el criterio 6 solo ejerce el camino headless.

## §5 — Objetivo 4 (release)

**E12. Decidir NOMBRE DE DISTRIBUCIÓN antes que versión.** `motor` está ocupado en PyPI: 50 versiones instalables, LATEST **3.7.1**, 57 entradas de release, 89 ficheros — driver async de MongoDB. `pip install motor` entrega MongoDB, no este motor. Verificación obligatoria y pegada al informe: `pip index versions <nombre>`.
*(El nombre de importación `engine` NO necesita cambiar por PyPI — el proyecto homónimo existe pero tiene 0 distribuciones. Si se toca, es por colisión de módulo top-level, argumento distinto y menor.)*

**E13.** Añadir al entregable: fichero **LICENSE** (se declara MIT y no existe), **`py.typed`** (el motor está anotado y el wheel no lo lleva), y arreglar el `long_description` (README de cuatro fases, 18 enlaces relativos que se rompen en PyPI).

---

# 3. TABLA §6 — REDACCIÓN EXACTA NUEVA

| # | Criterio | Falla si |
|---|---|---|
| **A** | El instrumento de GPU discrimina carga | el cociente de 4× (pareado intra-proceso, ≥3 rondas con orden invertido) **se solapa** con el rango del control nulo N-vs-N; o algún `ms` de pass es `≤ 0`; o algún `ms` de pass supera `K = 4 ×` el periodo p50 de presentación observado en la misma corrida. **No se evalúa cota per-frame contra la pared de CPU** (véase §2) |
| **B** | Ninguna muestra de GPU resuelta se pierde | `muestras publicadas ≠ muestras resueltas` en la RHI, medido con el contador de descartes; o `timestamp_overflow > 0` sin marcarlo como parcial. La cobertura `únicas/frames` se publica como diagnóstico, **no como umbral** |
| **C** | El veredicto CPU/GPU está publicado y justificado | no se publica GPU p50/p99 por label contra `python_total_ms` p50/p99 a la escala del slice; **o** el cociente `GPU p99 / python_total p99` no se publica con su dispersión sobre ≥3 corridas; **o** ese cociente supera 1,0 sin re-derivar la escala |
| **D** | p99 de los cuatro tramos, headless y con GPU | falta cualquiera de los cuatro (declarando que headless da `extract_ms = render_cpu_ms = 0,0` por construcción), o falta `gc_ms` p99, el nº de frames con GC, N, el warmup declarado, o **el suelo de ruido de plataforma medido con carga nula** en la misma sesión |
| **E** | Número sostenible re-derivado sobre la **mediana** (Constitución §4.1) | se re-deriva contra un p99 absoluto; o se publica sin dispersión sobre ≥3 corridas, sin estado térmico declarado, o sin máquina fría; o no se ejecuta el **control nulo N-vs-N**; o el rango del control nulo se solapa con el del par N-vs-2N y aun así se publica un número en vez del **rango** |
| **F** | Criterio 6 verificado por un tercero con encargo de romperlo | los **cinco** ataques de §4 no se ejecutan; o alguno penetra y se cierra la fase sin arreglo ni deuda declarada; o el tercero no entrega salida ejecutada pegada al informe |
| **G** | Release preparado y verificado, sin publicar | los artefactos no se construyen; **o el nombre de distribución no está libre en el índice destino, verificado con `pip index versions` y la salida pegada al informe**; o falta LICENSE; o el CHANGELOG no declara la deuda |

---

# 4. UMBRALES A RECALIBRAR, CON SU NÚMERO

| Umbral actual | Nuevo | Número que lo justifica |
|---|---|---|
| `Σ ms passes < pared del frame` (per-frame) | retirado; `0 < ms` + `ms ≤ 4 × periodo p50 observado` | 2,0–2,8 % de frames violan a 20k y 23,5–30,4 % a 120k, con instrumento válido (escala 4,124× sobre 4× de carga, período 52,0833 ns exacto). K=4 contra **vsync nominal** también falla (max 126,48 ms = 7,62 × 16,6); contra **periodo p50** el K necesario medido fue 2,68 y 1,81 |
| Cobertura ≥ 80 % | `publicadas == resueltas` | Cobertura 0,8730–0,9841 **aprueba** el 80 % mientras el max real sale 7,82× corto (50,90 vs 6,51 ms) y el criterio C se voltea 1 de 6 corridas (p99 real 20,19 publicado como 15,13, contra umbral 16,6) |
| `timestamp_overflow > 0` | se mantiene, declarado como no ejercitable | el slice emite **1** pass etiquetado, `MAX_TIMESTAMP_PASSES = 8`: esa mitad de B no puede fallar |
| GPU p99 > 16,6 ms | cociente `GPU p99 / python_total p99 > 1,0` | GPU p99 en el slice: 4,38–4,53 ms (20k) contra `python_total` p99 20,32–23,36 ms → **manda la CPU por 4,5–5,3×**. A 4.000 ag.: GPU p50 0,31–0,35 vs python p50 5,12–7,18 ms. El umbral de 16,6 no puede dispararse nunca a esta escala |
| p99(sim) ≤ 3,0 ms para re-derivar N | **mediana(sim) ≤ 3,0 ms**, máquina fría | 0/77 corridas cumplen p99 ≤ 3,0 a ninguna escala; carga nula sin motor da p99 4,45–6,44 ms; N=1 agente da p99 1,75–2,15 ms |
| Barrido 2.000/3.000/4.000/5.000 | se mantiene **para la mediana**; se añade control nulo 2.000-vs-2.000 | sobre p50 el barrido discrimina (37/40 pares); sobre p99 no (5 parejas adyacentes solapadas, ρ=+0,471, inversión 1.000→2.000 y 2.000↔5.000) |
| Gravedades | «criterio B aprueba con instrumento sesgado» → **alto**, no crítico; «nombre PyPI ocupado» → **grave**, no crítico | sesgo mediano de p99 = 0,0 % en 6 corridas (peor −25,1 %); el daño reproducible es el **máximo** (7,82×) y el volteo de C (1/6). El release no se publica en esta fase: el fallo aparece en el último comando del usuario |

**Números que NO deben citarse en el informe** (no reproducen): el −52 % de sesgo de p99 (mediana real 0,0 %); los 2,0885 ms de suelo a 100 agentes (otra sesión da 11,43 ms, 5×); la dispersión 9,5× a n=2000 (medido 2,48×); «wheel = 47 entradas» (49 desde HEAD); «no hay proyecto `engine` en PyPI» (sí lo hay, sin distribuciones).

---

# 5. LO QUE EL PANEL NO CUBRIÓ

**Estado térmico: NO controlado en ninguna lente.** Portátil pasivo, corridas consecutivas, hasta 69 % de carga de fondo y CPU a 1298/1498 MHz. Deriva medida: 2,91× en p50 a config fija, +114 % de r0 a r3 dentro de un experimento. **Ningún absoluto de este panel es normativo**; lo que viaja son cocientes pareados intra-corrida, rangos y solapamientos.

No ejecutado, por presupuesto o por bloqueo:
- **Prueba de escala GPU con la geometría del slice** (se usó `instanced_cubes`). El instrumento es el mismo, la carga no.
- **Control nulo GPU N-vs-N con la escena del slice**; el que existe es sobre cubos.
- **Pareado intra-proceso entre escalas de CPU** — bloqueado por singletons de módulo; el diagnóstico es lectura de código, no ejecución.
- **Barrido con máquina fría** — que es exactamente lo que §4.1 exige. Todos los absolutos del panel están inflados.
- **Variante offscreen del pass GPU**, que probaría directamente que la cola del pass es espera de presentación (evidencia hoy indirecta: 2,38 ms p50 vs 36,58 ms max con cámara fija y geometría idéntica).
- **Desbordamiento de `MAX_TIMESTAMP_PASSES`** y **fallback sin `TIMESTAMP_QUERY`**: ninguna rama ejercitada.
- **Atribución por 2+ labels de pass simultáneos**: verificada con un solo label.
- **`present_wait_ms` / `acquire_wait_ms`**: campos leídos en `RhiFrameStats`, magnitud nunca publicada. Es el control cruzado natural del criterio C.
- **Reloj de pared present-to-present y fps sostenidos**: nadie midió si el frame cabe en pared; «cabe» sigue siendo suma de p50 de CPU.
- **`twine upload` contra TestPyPI**: el 403 por nombre ocupado es inferencia de política, no ejecución. No se comprobó si `motor` está ocupado en TestPyPI.
- **Wheel con ventana**: la ruta GPU desde la instalación limpia solo se probó a nivel de import y petición de adapter; **nunca ha dibujado un frame**.
- **Otras plataformas**: solo Windows 10 + CPython 3.14.6. El wheel es `py3-none-any` pero `wgpu`/`glfw` traen binarios por plataforma.
- **`pytest tests -q` no se ejecutó** en ninguna lente: no se descartó regresión como causa del 4,4773 ms del arnés a 4.000 ag. frente a los 2,98 ms del informe de Fase 6 (simulación bit-idéntica: 12.708 recolecciones, 3.177,0 almacenado).
- **Muestras extremas de GPU sin explicar** (50,90 y 147,44 ms): no se separó si son tiempo de GPU real o basura del instrumento. Deuda abierta.
- **`WARMUP = 30` no alcanza el régimen** (llega hacia el frame ~119): medido, no enmendado en este diseño.
- **`WindowConfig.vsync` es un knob muerto** (la RHI configura la superficie sin `present_mode`): fuera de alcance de esta fase, se registra.
- **Criterio 5 (coste de la IA), cocientes del kernel de §3/§5 y spawn/despawn de `Recurso`**: fuera de alcance por §7, siguen siendo deuda.
- **Al cerrar la 6b, la Fase 6 del roadmap NO queda cerrada**: «slice jugable» y «primer release público» siguen abiertos, el segundo por el nombre.
