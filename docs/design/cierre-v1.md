# Diseño — Fase 6b: cierre del slice (GPU, presupuesto, release)

**Estado:** enmendado tras el panel de jueces ([informe](cierre-v1-panel.md):
16 agentes, 8 hallazgos confirmados, los ocho críticos y los ocho con número
ejecutado). **Precede a:** cualquier fase 7.

> **Qué cambió el panel.** Cinco de los siete criterios de salida estaban rotos
> por construcción: **A y E no podían pasar** con datos válidos, **B y C no
> podían fallar** cuando debían. El objetivo 2 estaba escrito contra un
> estadístico que en esta plataforma **no mide el motor**. Y el release estaba
> bloqueado por algo que el diseño ni miró. Los cuatro objetivos siguen en pie;
> el instrumental con el que se juzgan, no. Las secciones marcadas **[E*n*]**
> llevan la enmienda correspondiente del panel.

## 1. Por qué existe esta fase

El [roadmap](../02-ROADMAP.md) fija para la Fase 6 tres criterios de salida:

> slice jugable con **presupuesto completo en p99** publicado; separación
> motor/juego auditada; **primer release público** instalable (`pip install`).

El [informe de Fase 6](../fase6-informe.md) entrega el segundo y **no entrega los
otros dos**: publica medianas y máximos; y verifica que `pip install` funciona
contra un wheel local, que no es un release público. Esta fase no añade capacidad
al motor: **cierra lo que la 6 dejó abierto y mide lo que seis fases llevan sin
medir.**

Hay una tercera deuda, más grave que las dos anteriores, que la revisión
adversarial de la 6 dejó escrita:

> Ni un microsegundo de tiempo de GPU en toda la fase, otra vez.

Todo lo que este proyecto afirma sobre «cabe en el frame» es **CPU de Python**.
Si la GPU tarda más que el frame, el modelo de presupuesto está midiendo la mitad
del sistema y el número de agentes sostenible es ficción.

### [E14] El roadmap y la Constitución se contradicen, y manda la Constitución

El roadmap pide «presupuesto completo **en p99**». La Constitución §4, enmienda
1, dice lo contrario y dice por qué:

> Los presupuestos absolutos de la tabla se evalúan **sobre la mediana**, con la
> máquina fría y el estado térmico declarado. **Un p99 absoluto de una sola
> corrida mide el suelo de ruido de la plataforma, no el motor.**

El roadmap es anterior a esa enmienda. El panel midió cuál de los dos tiene
razón en esta máquina, y la respuesta no deja lugar a duda (§3). **Esta fase
cumple la Constitución y declara que el roadmap está desactualizado en ese
punto**, en vez de fingir que cumple las dos cosas.

## 2. Objetivo 1 — tiempo de GPU en el slice

### Lo que hay

`GraphicsContext.gpu_timings` devuelve un `GpuTimings(frame_index, ms)` con el
tiempo por label de pass del **último frame resuelto**. La resolución es
asíncrona con un anillo de 3 buffers de staging (`_TS_STAGING_RING = 3`) y una
latencia declarada de 1–3 frames.

### Las trampas del instrumento

La lección de la Fase 6 es que los defectos no estaban en el motor sino en los
instrumentos. Este instrumento tiene estas formas conocidas de mentir, y se
cierran **antes** de publicar un número:

1. **Muestras duplicadas.** `gpu_timings` devuelve el último frame resuelto, no
   el de ahora. Leerlo cada frame y acumularlo produce el mismo valor repetido
   2–3 veces: un p99 sobre muestras duplicadas está sesgado hacia la moda y
   subestima la cola. **Se deduplica por `frame_index`.**
2. **[E2] ~~Muestras ausentes por anillo agotado.~~ Medida y muerta.**
   `_take_free_staging()` devolvió `None` **0 veces en 3.780 encodes** (6
   corridas del slice a 4.000 agentes). Se conserva el contador; **se retira como
   riesgo esperado**, y con él el riesgo homónimo del §8. Era una trampa
   inventada: la real es la 5.
3. **Desbordamiento de passes.** Más de `MAX_TIMESTAMP_PASSES = 8` passes con
   label incrementa `timestamp_overflow`. **El slice emite un (1) pass
   etiquetado**, así que esta rama **no es ejercitable** y se declara como tal —
   un criterio que no puede fallar no cuenta como cobertura.
4. **Excepciones tragadas.** `_collect_timings` descarta la muestra con
   `_log.exception` y sigue. El contador de descartes del punto 5 lo caza.
5. **[E1] Ranura única sobrescrita. Esta es la trampa real, y el diseño no la
   vio.** `GpuTimings` vive en `self._timings`, **una sola ranura** que
   `_collect_timings` puede sobrescribir hasta `_TS_STAGING_RING` (=3) veces
   dentro de **una misma llamada**, mientras el consumidor solo observa un valor
   por frame. Con latencia de 1–3 frames, varias muestras resuelven juntas de
   forma rutinaria y las anteriores **se pierden aunque se hayan publicado**.
   Medido sobre 209 muestras perdidas: **196 (93,8 %) son sobrescritura**, 13
   (6,2 %) son el filtro `entry["frame"] > frame_index`, **0 (0,0 %) el anillo**.
   Consecuencia medida: el máximo publicado sale **7,82× corto** (6,51 contra
   50,90 ms reales) con una cobertura del 87–98 % que aprueba cualquier umbral.

### [E4] Esto obliga a tocar la RHI, y se dice

El §7 declaraba «no añade capacidad al motor». **Es falso para el objetivo 1.**
`_collect_timings` debe entregar **todas** las muestras resueltas —callback
`on_timings` o anillo de `GpuTimings`— más un **contador de descartes**. Sin eso
el criterio B no puede detectar su propio fallo por construcción. Es un cambio
de L0 acotado, y va con test.

### Cómo se valida que el instrumento no lee ceros

- **Prueba de escala.** `N` contra `4N` instancias, pareado intra-proceso,
  alternando muestra a muestra e invirtiendo el orden intra-par (Constitución
  §4.2), **≥3 rondas**. Ya ejecutada por el panel: cociente **3,74 / 3,75 / 3,90
  / 3,94**.
- **Control nulo `N` contra `N`.** Ya ejecutado: **0,981 / 0,997 / 1,008 /
  1,034**. Rangos disjuntos del anterior: el instrumento discrimina.
- **[E3] Cotas de cordura.** La versión anterior —`Σ ms de passes <` tiempo de
  pared del frame— **era falsa para datos válidos**: la GPU es asíncrona y
  encolada, un pass absorbe la espera de imagen del swapchain y **puede abarcar
  más pared que el frame de CPU que lo encoló**. Eso es correcto, no un periodo
  mal leído. Medido: la violan el **2,0–2,8 % de frames a 20k** y el **23,5–30,4 %
  a 120k**, con el instrumento pasando su propia prueba de escala a 4,124×, y
  bajo **las dos** lecturas posibles de «pared» (bloque de CPU y periodo del
  frame). Sustitución:
  - (a) `0 < ms` por pass. Caza el cero exacto y el periodo perdido. Medido: 0
    ceros exactos en 5 corridas, ningún falso positivo.
  - (b) Sobre la **corrida completa**, `ms de pass ≤ K × periodo p50 de
    presentación observado`, con **K declarado por escala medida** y el periodo
    tomado de la propia corrida, **no** el vsync nominal. Contra el nominal,
    K = 4 también auto-falla (máximo medido 126,48 ms = 7,62 × 16,6). Contra el
    periodo p50 observado, el K necesario medido fue **2,68 y 1,81**.
  - **No existe cota per-frame.** El factor de escala ya lo verifican
    `_timestamp_period` (52,0833 ns = 1/19,2 MHz, verificado) y la prueba de
    escala.

### Lo que se publica

`ms` por label de pass en **p50 y p99** con su dispersión sobre ≥3 corridas, el
contraste contra `python_total_ms` p50/p99, y **una frase que diga cuál manda**.

**Resultado preliminar del panel, a reproducir por la fase:** manda la CPU.
GPU p99 4,38–4,53 ms contra `python_total` p99 20,32–23,36 ms (**4,5–5,3×**); a
4.000 agentes, GPU p50 0,31–0,35 contra Python p50 5,12–7,18. Se anota aquí para
que la fase lo confirme o lo desmienta, **no como resultado adquirido**: el panel
midió con estado térmico no controlado.

## 3. Objetivo 2 — el presupuesto, reescrito entero

> **[E5–E10] Esta sección estaba mal planteada de raíz.** Decía «p99 en vez de
> mediana». El panel midió que en esta plataforma **el p99 no mide el motor**.

### Lo que se midió

- **El p99 no discrimina la carga.** p99 de `sim_ms` a **200 agentes es igual o
  mayor que a 5.000**. ρ(escala, p99) = **+0,471**, contra ρ(escala, p50) =
  **+0,836**; sobre p50 el barrido discrimina en **37 de 40 pares** con rangos
  casi disjuntos ([2,071–2,730] contra [2,433–3,784] ms).
- **Ninguna escala cumple `p99 ≤ 3,0 ms`. Ninguna.** 0 de 77 corridas headless,
  incluida **200 agentes**, incluido **N = 1 agente** (p99 1,75–2,15 ms, el
  58–72 % del presupuesto) e incluida **carga nula sin motor** (p50 0,71 ms →
  p99 4,49 ms). El p99 absoluto aquí es el suelo de la plataforma, exactamente
  lo que la Constitución §4.1 dice.

### [E6] Cómo se re-deriva el número sostenible

Sobre la **mediana**, con **máquina fría** y **estado térmico declarado**
(Constitución §4.1), barriendo 2.000 / 3.000 / 4.000 / 5.000, y **con control
nulo `N`-vs-`N` en la misma sesión**. Si el rango del control nulo se solapa con
el del par `N`-vs-`2N`, lo que se publica es un **rango**, no un número.

### [E7] Qué papel juega entonces el p99

Se publica **siempre**, como **dispersión y nunca como umbral**, acompañado de:

- **control nulo del instrumento** en la misma sesión (escala despreciable, N≈1–10),
- **suelo de plataforma** medido con carga de coste constante **sin motor**,
- y una regla de publicabilidad: *un p99 cuya distancia al suelo sea menor que la
  dispersión entre corridas no es publicable.*

Más `gc_ms` p99, el número de frames con `gc_ms > 0`, `N`, y el **warmup
declarado en la salida** — el arnés descarta 30 frames y publica `frames: 600`,
callando que hubo 630. (El panel midió además que **`WARMUP = 30` no alcanza el
régimen permanente**, que llega hacia el frame ~119: queda como deuda declarada,
no se enmienda en esta fase.)

### [E8] Predicción registrada, esta vez falsable

La anterior —«el número baja de 4.000»— **se auto-confirma bajo cualquier ruido**:
se cumpliría con el motor sustituido por `pass`. La escribí para no poder
racionalizar el resultado y no servía. Sustitución:

> Sobre la **mediana** con máquina fría, el número sostenible contra 3,0 ms se
> mantiene en **3.000–5.000 agentes**. **Falla** si cae fuera de ese rango, o si
> el control nulo 2.000-vs-2.000 se solapa con el par 2.000-vs-4.000.

### [E9] El tercer desenlace

El diseño contemplaba «baja» o «no baja». El real, medido, es un tercero:
**ninguna escala pasa el criterio tal como estaba escrito**. Queda escrito para
que no se lea como sorpresa si vuelve a salir.

### [E10] Limitación declarada del pareado

El pareado intra-proceso **entre escalas** (§4.2) **no es implementable** sin
tocar `games/colonia/gameplay.py`: el estado vive en singletons de módulo
dimensionados a `CAPACIDAD = 32768` (`_brain`, `_turnos`, `_features`,
`_scratch_bool`, `_destinos`, `_grid`, `_elegidos`, `_pedidos`,
`_sin_candidato`). *(Hipótesis fuerte por lectura de código; el panel no la
ejecutó.)* Sustituto aceptado: **control nulo `N`-vs-`N` en procesos separados**
como salvaguarda, con su limitación dicha.

## 4. Objetivo 3 — el criterio 6, verificado por quien no lo escribió

`scripts/verificar_instalacion.py` lo ejecuté yo al implementarlo. Eso no es
verificación. Se somete a un tercero que **no lo escribió**, con encargo de
romperlo. **[E11] El tercero entrega salida ejecutada pegada al informe**; sin
ella, el criterio F no se da por cumplido.

1. ¿El wheel lleva los **shaders y los assets cocinados**, o solo los `.py`?
2. ¿Lleva `games.colonia`? **Ya ejecutado por el panel: lleva 0 de 4 ficheros de
   `games/`, y `python -m games.colonia` desde instalación limpia da
   `ModuleNotFoundError`.** El ataque sobrevive: hay que arreglarlo.
3. ¿Corre desde un directorio donde el repositorio **no** es importable, o el
   `sys.path` de la CWD lo estaba salvando?
4. ¿`requires-python` y las dependencias nativas (§2 de la Constitución) se
   resuelven en un venv limpio, o arrastra algo del entorno de desarrollo?
5. **[E11] Quinto ataque, el que faltaba y el que importa:** arrancar el slice
   **con ventana** desde el wheel instalado y **dibujar un frame**. Hoy el
   criterio 6 solo ejerce el camino headless: la ruta de GPU desde una
   instalación limpia **nunca ha dibujado nada**.

## 5. Objetivo 4 — release: hasta dónde llego y dónde paro

**Preparo el release; no lo publico.** Publicar en un índice es una acción
externa e irreversible —un número de versión en PyPI no se reutiliza jamás— y
exige un token que no debo manejar. El último comando lo ejecutas tú.

### [E12] Primero el nombre, después la versión

**`motor` está ocupado en PyPI:** 50 versiones instalables, la última la **3.7.1**,
57 entradas de release, 89 ficheros — es el **driver asíncrono de MongoDB**.
`pip install motor` entrega MongoDB, no este motor. **El criterio del roadmap es
inalcanzable como está escrito.** Decidir el nombre de distribución es el primer
entregable de este objetivo, y la verificación —`pip index versions <nombre>`—
va **pegada al informe**, con su salida.

*(El nombre de importación `engine` no necesita cambiar por PyPI: el proyecto
homónimo existe pero tiene 0 distribuciones. Si se toca, es por colisión de
módulo de primer nivel, que es un argumento distinto y menor.)*

### Lo que esta fase entrega

- **Nombre de distribución libre y verificado**, y solo después la versión.
- **[E13] `LICENSE`** — se declara MIT en `pyproject.toml` y **el fichero no
  existe**.
- **[E13] `py.typed`** — el motor está anotado y el wheel no lo lleva.
- **[E13] `long_description` arreglado**: el README tiene 18 enlaces relativos
  que se rompen en PyPI.
- **`games/` dentro del wheel**, o la decisión explícita de no distribuirlo y el
  criterio 6 reescrito en consecuencia.
- `CHANGELOG.md` con lo que hay y **con la deuda declarada**.
- Artefactos construidos y verificados, y un procedimiento de publicación de un
  solo comando para que lo ejecutes tú.

## 6. Criterios de salida

Falsables **en los dos sentidos**: un criterio que no puede fallar no es un
criterio, y uno que no puede pasar tampoco.

| # | Criterio | Falla si |
|---|---|---|
| **A** | El instrumento de GPU discrimina carga | el cociente de 4× (pareado intra-proceso, ≥3 rondas con orden invertido) **se solapa** con el rango del control nulo `N`-vs-`N`; o algún `ms` de pass es `≤ 0`; o algún `ms` de pass supera `K = 4 ×` el **periodo p50 de presentación observado en la misma corrida**. **No se evalúa cota per-frame contra la pared de CPU** (§2) |
| **B** | Ninguna muestra de GPU resuelta se pierde | `muestras publicadas ≠ muestras resueltas` en la RHI, medido con el contador de descartes; o `timestamp_overflow > 0` sin marcarlo como parcial. La cobertura `únicas/frames` se publica como **diagnóstico, no como umbral** |
| **C** | El veredicto CPU/GPU está publicado y justificado | no se publica GPU p50/p99 por label contra `python_total_ms` p50/p99 a la escala del slice; **o** el cociente `GPU p99 / python_total p99` no se publica con su dispersión sobre ≥3 corridas; **o** ese cociente supera 1,0 sin re-derivar la escala |
| **D** | p99 de los cuatro tramos, headless y con GPU | falta cualquiera de los cuatro (declarando que headless da `extract_ms = render_cpu_ms = 0,0` por construcción), o falta `gc_ms` p99, el nº de frames con GC, `N`, el warmup declarado, o **el suelo de ruido de plataforma medido con carga nula en la misma sesión** |
| **E** | Número sostenible re-derivado **sobre la mediana** (Constitución §4.1) | se re-deriva contra un p99 absoluto; o se publica sin dispersión sobre ≥3 corridas, sin estado térmico declarado o sin máquina fría; o no se ejecuta el **control nulo `N`-vs-`N`**; o el rango del control nulo se solapa con el del par `N`-vs-`2N` y aun así se publica un número en vez de un **rango** |
| **F** | Criterio 6 verificado por un tercero con encargo de romperlo | los **cinco** ataques de §4 no se ejecutan; o alguno penetra y se cierra la fase sin arreglo ni deuda declarada; o el tercero no entrega salida ejecutada pegada al informe |
| **G** | Release preparado y verificado, sin publicar | los artefactos no se construyen; **o el nombre de distribución no está libre en el índice destino, verificado con `pip index versions` y la salida pegada al informe**; o falta `LICENSE`; o el `CHANGELOG` no declara la deuda |

## 7. Lo que esta fase NO hace

Se dice para que un recorte no se lea como cobertura:

- **No reproduce los cocientes del kernel** de §3 y §5 del informe de Fase 6
  (1,50–2,26× del layout, 0,93× de las curvas, el 1,175 del coste de la IA).
  Siguen sin verificación independiente y siguen siendo deuda.
- **No toca spawn/despawn de `Recurso` en caliente**, declarado por la revisión
  como el escenario más probable de corrupción restante.
- **[E4] Sí toca el motor, y en L0.** `_collect_timings` tiene que entregar todas
  las muestras resueltas. La versión anterior de este diseño decía «no añade
  capacidad al motor» y era falso.
- **No arregla `WARMUP = 30`**, que el panel midió insuficiente (el régimen llega
  hacia el frame ~119). Deuda declarada.
- **No arregla `WindowConfig.vsync`**, que es un *knob* muerto: la RHI configura
  la superficie sin `present_mode`. Registrado, fuera de alcance.
- **No abre la Fase 7.** El orden de la 7 depende de lo que esta fase mida.

## 8. Riesgos del propio plan

- **La GPU manda y el modelo de presupuesto queda tocado.** Es el resultado que
  esta fase busca poder tener. El panel apunta a lo contrario (manda la CPU por
  4,5–5,3×), pero midió sin control térmico: se reproduce, no se hereda.
- **La iGPU de la máquina de referencia no es representativa**, y además CPU y
  GPU comparten bus de memoria. Lo que aquí se decide es el *orden de magnitud
  relativo*, y solo eso viaja.
- **[E2] ~~La cobertura de muestras cae con vsync.~~** Retirado: 0 fallos de
  anillo en 3.780 encodes. El riesgo real era la ranura única (§2.5).
- **El estado térmico de esta máquina es el riesgo dominante de toda medición**:
  el panel midió una deriva de **2,91× en p50** a configuración fija y **+114 %**
  entre la primera y la cuarta corrida de un mismo experimento. Por eso el
  criterio E exige máquina fría, y por eso ningún absoluto es normativo.

## 9. Lo que el panel NO cubrió

Se hereda como deuda de esta fase, no como cobertura:

- **Estado térmico: no controlado en ninguna lente.** Ningún absoluto del panel
  es normativo; lo que viaja son cocientes pareados intra-corrida y solapamientos.
- Prueba de escala y control nulo de GPU **con la geometría del slice** (se
  usaron cubos: mismo instrumento, otra carga).
- **Barrido con máquina fría**, que es justo lo que §4.1 exige. Todos los
  absolutos del panel están inflados.
- **`present_wait_ms` / `acquire_wait_ms`**: leídos en `RhiFrameStats`, magnitud
  nunca publicada. Es el control cruzado natural del criterio C.
- **Reloj de pared *present-to-present* y fps sostenidos.** Nadie ha medido si el
  frame cabe en pared: «cabe» sigue siendo una suma de p50 de CPU.
- **`pytest tests -q` no se ejecutó en ninguna lente**, así que no se descartó
  regresión como causa de los 4,48 ms del arnés a 4.000 agentes frente a los
  2,98 del informe de Fase 6 (con simulación bit-idéntica: 12.708 recolecciones).
- **Muestras extremas de GPU sin explicar** (50,90 y 147,44 ms): no se separó si
  son tiempo real o basura del instrumento.
- Desbordamiento de `MAX_TIMESTAMP_PASSES`, ruta sin `TIMESTAMP_QUERY`,
  atribución con 2+ labels simultáneos: ninguna rama ejercitada.
- **El wheel nunca ha dibujado un frame**; `twine upload` contra TestPyPI no se
  ejecutó (el 403 por nombre ocupado es inferencia de política).
- Solo Windows 10 + CPython 3.14.6. El wheel es `py3-none-any` pero `wgpu` y
  `glfw` traen binarios por plataforma.

**Y lo más importante: al cerrar esta fase, la Fase 6 del roadmap seguirá
abierta.** «Slice jugable» y «primer release público» siguen sin cerrarse, el
segundo por el nombre de distribución.
