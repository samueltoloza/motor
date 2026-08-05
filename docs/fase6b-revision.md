# Revisión adversarial — Fase 6b (commit `0c11f67`)

**19 agentes · 6 lentes con refutación que ejecuta · 72 hallazgos brutos → 8
defectos confirmados, 2 refutados ejecutando y 61 sin refutar por presupuesto.**

Ningún crítico sobrevivió: el refutador bajó los cinco que las lentes marcaron
como tales. **Los ocho confirmados están en instrumentos de autoverificación y
ninguno en el motor**, y los ocho los introdujo esta fase.

Salida del panel sin editar salvo este encabezado.

---

# SÍNTESIS ADVERSARIAL — FASE 6b (commit 0c11f67)

## 1. RECUENTO

| | crítico | alto | medio | bajo | TOTAL |
|---|---|---|---|---|---|
| Brutos reportados | 8 | 21 | 25 | 18 | **72** |
| **Confirmados** (gravedad post-refutación) | 0 | 5 | 3 | 0 | **9 → 8 tras dedupe** |
| Refutados ejecutando | 2 | 0 | 0 | 0 | **2** |
| Sin refutar (siguen siendo hipótesis) | 2 | 16 | 22 | 21 | **61** |

Confirmados en bruto: 9. Cinco venían marcados "crítico" por las lentes; **el refutador bajó los cinco** (4 a alto, 1 a medio). Ningún crítico sobrevive. Dedupe: 9 → **8 defectos distintos** (dos pares eran el mismo defecto visto por dos lentes).

Cobertura de la refutación: 11 de 72 (15 %). El 85 % restante no se refutó por presupuesto y **no se cuenta**.

---

## 2. DEFECTOS CONFIRMADOS (deduplicados, por gravedad)

### D1 — ALTO · `_resumen_gpu` emite «MANDA LA CPU» con cero muestras de GPU
- **Fichero:** `games/colonia/__main__.py:337-385` (veredicto en :384, impresión en :433-438). Código **nuevo** de 0c11f67.
- **Número:** 4/4 corridas con ventana, 2.000 ag, 630 frames, quitando `"timestamp-query"` de `_FEATURE_MAP:56` (camino real de un adaptador sin la feature, no un mock): `gpu_muestras=0 · gpu_descartadas=0 · gpu_ceros_exactos=0 · gpu_total_p99=0.0 · cociente_gpu_cpu_p99=0.0 · manda='cpu' · gpu_periodo_ns=1.0`. Controles sanos, 3/3: `600 muestras · periodo 52,083332 ns · cociente p99 0,043/0,053/0,055`. **Ninguna longitud de corrida lo caza**: con `_ts_staging=[]` nada llega a `_timings_pending`, así que `gpu_descartadas` se queda en 0 para siempre.
- **En silencio:** parcialmente. La misma línea imprime «0 muestras» y `periodo_ns` cae a 1.0 → un humano lo ve. El **JSON no lleva marca de cobertura nula**, y el JSON es lo que consume una máquina. Es fallo de no-enforcement, no de ocultación.
- **Arreglo:** en `_resumen_gpu`, `if not vistos: return {"gpu_muestras": 0, "gpu": "NO MEDIDA", "manda": None}`; no emitir `manda`/`cociente_*`/`gpu_total_*`; publicar `gpu_cobertura = gpu_muestras / frames`; que el print no escriba «MANDA LA X» con `manda is None`; elevar `gpu_muestras == 0` en modo ventana a fallo duro.
- *(Dedupe: lente `rhi` #2 + lente `arnes` #3 son el mismo defecto. Recortado por ambos refutadores: el criterio A lo arbitra `s14_gpu.py`, que **aborta** con `RuntimeError: una rama se quedó sin muestras (0/0)` — ejecutado; y `verificar_instalacion.py:171` ya tiene `if gpu["gpu_muestras"] <= 0:` — verificado literal. Solo queda expuesto el criterio C y la aportación del slice a B.)*

### D2 — ALTO · El criterio A de S14 es una moneda al aire: lo decide un máximo absoluto con 4,8× de dispersión
- **Fichero:** `benchmarks/s14_gpu.py:229,243,258` · `docs/fase6b-informe.md:28`. Fichero **nuevo** de 0c11f67 (`git log` = un solo commit).
- **Número:** `K_max_observado` en 8 corridas del script **intacto**: 1,505 / 2,978 / 7,181 / 5,808 / 2,971 / 5,626 / 2,708 / 5,440 contra techo `K_CORDURA=4,0` → **PASA 4, FALLA 4 (50 %)**. Segunda sesión independiente: 5,108/3,189/1,884/3,444/2,380 → 1 de 5. Tercera: 3 de 5. **El informe publica «K máximo observado 0,39» sin dispersión; el mínimo en 18 corridas es 1,505 → 3,9× por encima.** En las 4 corridas que fallan, `rangos_solapan=False` y `ceros_exactos=0`: el único término que voltea el veredicto es `k_max <= K_CORDURA`. **El máximo que dispara el fallo sale del CONTROL NULO** en 3 de 4 casos: 115,681 ms contra p50 propio de 1,75 ms (66× su mediana). El cociente 4x publicado (3,140-3,296) tampoco reproduce: medido 3,235-4,414 en tres sesiones, **rango disjunto**.
- **En silencio:** NO. El script imprime «CRITERIO A: FALLA» y publica `K_max_observado`. El defecto es que el informe registró una sesión afortunada como ✅.
- **Arreglo:** sustituir `max()` por percentil y **re-derivar el techo con ≥3 corridas publicadas**. Medido: con p99 o p999, 0 de 18 rondas superan 4,0 — pero el margen de p999 contra 4,0 es solo 1,17× y su dispersión sigue siendo 27×, así que fijar 4,0 con p999 repite el pecado de fijar K sobre 2 muestras. Alternativa medida como estable: cota sobre la **mediana por rama** (1,20-1,95 ms base / 5,34-7,89 ms rama 4x en 12 rondas). O retirar la cota (b) y bajar la fila A del informe a ❌.
- *(Dedupe: lentes `bench`, `ciego` e `informe` — tres reproducciones independientes, tres sesiones, mismo defecto.)*

### D3 — ALTO · El criterio A no tiene cota inferior: pasa con el instrumento recuperando el 12 % de la señal
- **Fichero:** `benchmarks/s14_gpu.py:239,258` — `solapa = not (min(ce) > max(cn) or min(cn) > max(ce))`; `criterio_a = (not solapa) and ceros == 0 and k_max <= K_CORDURA`. No hay cota sobre la magnitud del cociente ni sobre `|nulo − 1|`, ni en el código, ni en `cierre-v1.md §6`.
- **Número:** corrupción `atribucion_previa` (mover la atribución **antes** de `frame.finish()`, el off-by-one que el propio comentario de `:189-192` advierte): cociente 4x se derrumba de 3,235-4,273 a **1,166-1,716** (señal recuperada 6-27 %, mediana 14 %) y el script imprime **CRITERIO A: PASA en 3/3**. El control nulo es estructuralmente ciego a esto (con a==b la mala atribución es inocua): sigue en 0,965-1,018. Corrupción `carga_b` (+50 % instancias solo en la rama b del nulo): el nulo se va a **1,444-1,503** — un control que fabrica 44-50 % de señal donde no hay carga — y los rangos siguen disjuntos 3/3.
- **En silencio:** SÍ. Veredicto PASA idéntico al sano.
- **Arreglo:** dos umbrales, **hay que poner el par entero**. `|nulo − 1| <= 0,10` (caza `carga_b` 3/3, determinista; es el que hace el trabajo). Banda de cociente 4x (caza `atribucion_previa` 6/6 rondas). **Ojo con el suelo:** una lente propuso 3,0 sobre sus 15 rondas sanas (3,319-4,414), pero el refutador midió rondas sanas bajando a **3,235** y una repetición corrupta de `carga_b` dando 3,350-3,501 — dentro de la banda. Un suelo por encima de ~3,2 produce falsos fallos en esta máquina.
- **Nota cruzada con D2:** el criterio A tiene hoy **los dos defectos opuestos a la vez** — pasa cuando debe fallar (sin cota inferior) y falla cuando no debe (K con la cola de esta iGPU, 50 % de falso fallo sobre datos sanos). Arreglar solo uno deja el otro en pie.

### D4 — ALTO · El quinto ataque no comprueba que se dibuje: pasa con 0 draw calls
- **Fichero:** `scripts/verificar_instalacion.py:163-174`. Ataque 5 entero **nuevo** en 0c11f67.
- **Número:** mutante realista — slice **real** (400 ag, 630 frames, con ventana) con `InstancedMeshFeature.render` convertido en no-op. 3 corridas mutante vs 3 sanas, intercaladas: mutante `draws=0, instancias=0` → **`_ataque5_falla=False` en 3/3**, `modo='gpu'`, `gpu_muestras=600/601/600`, `gpu_descartadas=0`. Sano: `draws=630, instancias=252.000` en 3/3, **mismos tres veredictos**. Sensibilidad del ataque 5 al hecho de dibujar = **cero**. Mecanismo: `engine.py:322-335` abre el pass «escena» incondicionalmente antes de iterar features; `instanced.py:641-647` retorna sin emitir nada si no hay grupos dibujables.
- **En silencio:** SÍ. `rc=0` y «OK: el slice corre desde la instalación» con la pantalla en el clear (0.02,0.02,0.04).
- **Arreglo (medido, sin umbral que calibrar):** publicar `draws` e `instances` de `RhiFrameStats` (`descriptors.py:390-391`, ya existen) en el JSON de `games/colonia/__main__.py:258-330`, y exigir en el ataque 5 `draws > 0` e `instances == AGENTES`. Separa los brazos de forma binaria: 0 vs 630, 0 vs 252.000. **NO usar el tiempo de GPU como criterio** (0,0296 vs 0,0760 ms: separa, pero son décimas de µs en una iGPU con deriva). Lectura de framebuffer: es la única prueba real de píxeles, no ejecutada → hipótesis.
- **Corregir además:** la frase «El wheel dibuja. Es la primera vez.» (`docs/fase6b-informe.md:138`) y el mensaje de commit. El hecho **es cierto** (medido: 630 draws), lo falso es que el ataque 5 lo demuestre. Cuarto hueco medido: en el brazo mutante `manda=='cpu'` igual → el veredicto estructural de la fase se produce con cero draws.

### D5 — ALTO · El cociente GPU/CPU p99 del informe no reproduce y su dispersión declarada (±10 %) es falsa
- **Fichero:** `docs/fase6b-informe.md:43-53` (tabla §3, criterio C). Todo nuevo de 0c11f67.
- **Número:** n=13 corridas con ventana a 2.000 ag (7 propias del refutador + 6 de otras lentes). Cociente p99: **0,0060-0,0550, mediana 0,0330, rango 9,17×**. Informe: 0,056/0,060/0,069, rango 1,23×, «±10 %». **0 de 13 caen dentro de la banda del informe** — el mínimo del informe queda por encima del máximo medido. `python_total p99`: medido 5,097-49,769 ms (rango 9,77×) contra 5,232-6,101 publicado (1,17×). **Lo que SÍ reproduce es justo lo que la Constitución §4.1 predice:** GPU p50 informe 0,2102-0,2170, medido 0,1733-0,2186 (rango 1,26×). Cociente p50: 0,0300-0,0610, rango 2,03× contra 9,17× del p99.
- **En silencio:** SÍ, doble. El número es texto estático que nada regenera; y `manda` se decide con `suma_p99 > cpu_p99`, así que el umbral binario del criterio C está gobernado por el ruido de plataforma.
- **Arreglo:** re-derivar el criterio C sobre el **cociente de medianas**, que el arnés ya emite (`cociente_gpu_cpu_p50`) y la tabla §3 no publica. **Cuidado:** la propuesta original («0,2119/5,542 ≈ 0,038») es aritméticamente errónea — divide GPU p50 entre CPU p99. El informe **no publica `python_total p50`**, así que el cociente de medianas no es recomputable desde el documento: hay que volver a medirlo. Medido: 0,030-0,061 → la CPU manda por 16,4×-33,3×, mediana **22,7×**, no ~16×. Y publicar la dispersión real sobre ≥6 corridas.
- **Contradicción interna confirmada:** el criterio C se marca ✅ sobre un cociente de dos p99 **absolutos** mientras el mismo documento declara en cabecera «ningún absoluto de este informe es normativo», en §9 «0 de 77 corridas cumplían un p99 absoluto», y el propio arnés escribe en comentario «el p99 va al lado como dispersión, NUNCA como umbral».
- **La conclusión NO cae, se refuerza:** «manda la CPU» se cumple 13/13.

### D6 — MEDIO · El test que sostiene el criterio B compara un contador acumulativo contra 0 absoluto
- **Fichero:** `tests/test_rhi_v1.py:468`, con fixture `gfx` **scope=module** en `:144`. Ambos tests nuevos en 0c11f67.
- **Número:** orden inverso (2 node-ids): **FALLA 3/3**, `AssertionError: 38 muestras resueltas se perdieron; assert 38 == 0`. Orden de fichero: PASA 3/3. Fichero entero con `--ff` (flag estándar, sin plugins) tras un fallo previo de `test_no_drenar`: FALLA 1/1, mismo 38. El 38 no es ruido: `_TS_PENDING_MAX=256`, el bucle previo corre 296 frames, ~2 quedan sin resolver → 296−256−2 = 38. Dispersión **cero** en 9 mediciones. Causa verificada en fuente: `_timings_dropped` se inicializa una sola vez (`_wgpu.py:575`) y `drain_gpu_timings` (`:637-645`) vacía `_timings_pending` pero **no toca el contador**.
- **En silencio:** NO — y la dirección importa: es **ROJO FALSO**. Un `assert == 0` absoluto es más estricto que el delta, así que **nunca puede enmascarar una pérdida real del motor**; solo puede acusar al motor de pérdidas que causó otro test. Esto lo separa del patrón de la Fase 6 y es lo que baja la gravedad.
- **Arreglo:** `base = gfx.gpu_timings_dropped` al empezar y asertar el **delta** — exactamente como ya hacen el test de al lado (`:493`) y `benchmarks/s14_gpu.py:155` (`base_perdidas`). El autor conocía el patrón y no lo aplicó en el único sitio donde sostiene un criterio.
- **El criterio B en sí es VERDADERO:** delta = 0 en 3/3 corridas fuera de pytest, con 60/60 y 61/61 muestras drenadas únicas. Defecto 100 % en el instrumento, 0 % en el motor. El CI actual (`check.ps1`, orden de fichero) no lo dispara hoy.

### D7 — MEDIO · El suelo de plataforma mide un bloque 19-39× más corto que el frame
- **Fichero:** `games/colonia/__main__.py:124-151` (`_suelo_de_plataforma`, `for _ in range(12)` sobre 30.000 float32). Nace entero en 0c11f67, **junto con la regla [E7] que neutraliza y el criterio D que lo exige**.
- **Número (contraexperimento propio, el que decide):** mismo código, mismos arrays, solo cambia el número de iteraciones; round-robin 12/24/48/96/184 con orden invertido en rondas impares, 4 rondas × 600 muestras, `gc.disable()`. El **exceso p99−p50 crece monótonamente** con la duración del bloque: 0,96 → 1,80 → 2,81 → 5,08 → 4,77 ms. Rangos de 12 iters [0,673-2,118] y de 184 iters [4,623-5,232] **disjuntos**. La cola no es constante de plataforma: es función de la ventana de exposición. Factor **4,96×** de subestimación. Pareado contra el slice, 3 corridas headless: distancia del p99 del motor al suelo del arnés +26,94/+10,67/+7,79 ms (siempre «publicable»); al suelo **calibrado** +6,93/−9,42/−1,33 ms — **en 2 de 3 corridas la carga nula sin motor tiene MÁS cola que el motor**, y la dispersión entre corridas (ancho 16,35 ms) supera a la distancia en las tres.
- **En silencio:** SÍ. Se publica junto a `python_total_p99_ms` etiquetado como «suelo de ruido» e informa 0,1-0,3 ms donde el control honesto informa 9-21 ms.
- **Arreglo:** calibrar iteraciones en runtime hasta que la mediana del bloque iguale la mediana de `python_total_ms` de **esa misma corrida**, y publicar `suelo_p50_objetivo_ms` junto al conseguido. No es cosmético: la calibración misma es ruidosa bajo deriva (apuntó a 4,02 ms y consiguió 6,81), y publicar objetivo+conseguido es lo que hace auditable el emparejamiento.
- **Consumidores del número malo:** `__main__.py:236-237,317-318`, `benchmarks/s13_cierre.py:103,118`, y `tests/test_slice.py:353-355` cuyo único aserto es `suelo_p50_ms > 0.0` — no puede cazarlo.
- **Causa alternativa no separada (declarado):** el crecimiento del exceso podría ser throttling en vez de preempción. Da igual para el hallazgo: sea lo que sea, un frame real de 3-8 ms lo paga y un bloque de 0,2 ms no lo ve.

### D8 — MEDIO · Con `--sin-gpu` el verificador aprueba un wheel sin el paquete `engine/render` entero
- **Fichero:** `scripts/verificar_instalacion.py:84-96,148-149`.
- **Número:** matriz de sabotaje sobre el wheel real (56 entradas, 51 .py), un venv limpio por variante, CWD neutro, sin PYTHONPATH. **V0** intacto → todo rc=0, 2.454 recolecciones [control nulo sano]. **V1** sin `gameplay.py` → headless rc=1 CAZADO. **V3** sin `ecs/world.py` → rc=1 CAZADO. **V2 sin `engine/render/*` entero (51 entradas)** → ataque1 rc=0, import rc=0, headless rc=0, **2.454 recolecciones bit-idénticas al wheel intacto: NO CAZADO**. Verificador real con el wheel V2: `--sin-gpu` **rc=0 en 3/3**, imprimiendo «51 entradas; games/, py.typed y LICENSE presentes» y «OK: el motor se instala y el slice corre desde la instalación»; **sin la bandera, rc=1 en 2/2** con `ModuleNotFoundError: No module named 'engine.render'`. El manifiesto comprueba **3 de 56 entradas (5,4 %)** y su línea de salida se lee como inventario cuando es un muestreo. Causa: el camino headless nunca importa `engine.render` (las dos importaciones están dentro de `if not HEADLESS`, `__main__.py:182` y `:400`).
- **En silencio:** el **código de salida** sí, que es lo único que lee un CI. El script imprime dos declaraciones explícitas de que omite la GPU.
- **Arreglo:** (a) que el manifiesto recorra `engine.*` y `games.*` e importe **todos** los módulos declarados en el venv limpio, en vez de comprobar 3 nombres a mano; (b) que `--sin-gpu` devuelva código de salida ≠ 0, o que el informe no cuente el criterio 6 como cumplido si se usó.
- **Mitigaciones medidas (por las que baja a medio):** la invocación por defecto **sí** lo caza (2/2 con hardware); `grep` sobre todo el repo (`*.ps1 *.yml *.py *.md`) **no encuentra ni un call site de `--sin-gpu`** — no lo usa `check.ps1`, ni CI, ni ningún test; el informe **no** apoya el criterio 6 en una corrida `--sin-gpu`; y **no es regresión** — antes de 6b la cobertura de `engine/render` era 0 % incondicionalmente.

---

### DEFECTO INDEPENDIENTE ENCONTRADO POR EL REFUTADOR (no venía de ninguna lente)
**`verificar_instalacion.py:100-104` — el «intérprete BASE» del ataque 4 es el propio `.venv` del proyecto.** El código dice construir el venv limpio desde «el intérprete BASE, no el del proyecto», pero `sysconfig.get_config_var('BINDIR')` dentro de un venv devuelve el `Scripts` del **propio** venv. Medido: la expresión devuelve `C:\Users\PCP53\Documents\Motor\.venv\Scripts\python.exe` (existe, así que el fallback a `sys.base_prefix` nunca se toma), y la traza real del paso 2 confirma `$ ...\.venv\Scripts\python.exe -m venv ...`. El comentario del código dice que si el venv se crea desde otro venv «entonces esto no probaría nada»: es literalmente lo que ocurre en cada corrida. La lente `release` lo listó por separado como no-refutado de gravedad media; el refutador lo **verificó ejecutando**. Trátese como confirmado, gravedad media.

---

## 3. CRITERIOS DE SALIDA COMPROMETIDOS

| Criterio | Estado en el informe | Defectos que lo comprometen | Veredicto tras la revisión |
|---|---|---|---|
| **A** — el instrumento de GPU discrimina carga | ✅ | **D2, D3**, D1 (parcial) | **❌ NO SOSTENIBLE.** El tick verde es irreproducible al 50 % (D2, 18 corridas, 3 sesiones) y el número publicado (K=0,39) no aparece ni una vez. Además el criterio no puede fallar por lo que importa (D3). La **cláusula de discriminación** (rangos disjuntos) sí aguanta 8/8 + 5/5 + 5/5 — el criterio tiene una mitad sana y una mitad rota. |
| **B** — drenar no pierde muestras | ✅ | **D6**, D1 (la aportación del slice: `publicadas==resueltas` se evalúa 0==0) | **⚠️ VERDADERO PERO MAL VERIFICADO.** El hecho está medido (delta=0, 3/3 fuera de pytest; 0 pérdidas en 30 rondas de S14 y 1.800 muestras del slice). La única evidencia automatizada depende del orden de colección de pytest. |
| **C** — manda la CPU | ✅ | **D5** (número y dispersión), **D1** (se emite con 0 muestras), D7 (la regla de publicabilidad que lo protegía) | **⚠️ CONCLUSIÓN SÍ, NÚMERO NO.** «Manda la CPU» aguanta 13/13 + 18/18 + 9/9 y sale **reforzado** (22,7× mediana sobre p50 contra el ~16× publicado). Lo que cae: el 0,056-0,069, el «±10 %», y el hecho de marcarlo ✅ sobre un p99 absoluto que el mismo documento prohíbe. |
| **D** — suelo de plataforma publicado | ✅ | **D7** | **⚠️ EL TICK SOBREVIVE, LA SALVAGUARDA NO.** D exige *presencia* del suelo, no exactitud, así que seguiría en verde. Pero la regla [E7] («un p99 cuya distancia al suelo sea menor que la dispersión no es publicable») **no puede disparar nunca**. El informe además no publica ni uno de los cuatro p99 que D exige (hipótesis sin refutar). |
| **E** | ❌ ya en rojo | — | Sin cambio. |
| **F** | ⚠️ | (hipótesis sin refutar: el diseño es binario y su condición de fallo se cumple) | No verificado en esta revisión. |
| **G** — nombre PyPI | ✅ | — | Sin defecto confirmado. |
| **Criterio 6** — el wheel se instala y corre | ✅ «El wheel dibuja» | **D4, D8**, +defecto independiente | **⚠️ EL HECHO ES CIERTO, LA VERIFICACIÓN NO LO DEMUESTRA.** Medido que el slice sano dibuja (630 draws, 252.000 instancias, 3/3), pero desde el repo, **no desde el wheel instalado** — que es exactamente el hueco. El instrumento tiene sensibilidad cero al dibujo (D4) y cobertura del 5,4 % del manifiesto (D8). |

**Patrón:** 8 de 8 defectos confirmados están en **instrumentos de autoverificación**, cero en el motor. Los 8 son **introducidos por 0c11f67** (verificado por diff / `git log` en cada caso), ninguno preexistente. Es el patrón de la Fase 6 repetido en la fase que decía haberlo corregido.

---

## 4. REFUTADOS

1. **«El criterio C se voltea: 2 de 9 corridas dan MANDA LA GPU»** (crítico, lente `informe`) — 18 corridas del arnés publicado a 2.000/4.000/20.000 ag, round-robin con orden invertido: cociente p99 nunca pasó de **0,202** (4,95× por debajo del umbral), `manda="cpu"` **18/18**. Tasa afirmada del 22 % descartada a p=0,0115. Sus absolutos son irreconciliables: 19,02 ms de GPU p99 a 4.000 ag contra 0,478-0,930 ms medidos en 6 corridas. El reproductor citado no está en el repositorio ni es el arnés sobre el que C está redactado. *Matiz que sí queda: el informe §3 publica una sola escala y el cociente crece 4× hasta 20.000 agentes.*
2. **«El test de regresión de `drain_gpu_timings` no detecta el defecto que existe para detectar»** (crítico, lente `bench`/`ciego`) — mutante exacto (semántica de ranura única) monkeypatcheado, cuerpo **literal** del test (`:445-470`), alternando real/mutante con contexto nuevo por repetición, **24 repeticiones pareadas**: el mutante **muere 21 de 24** (sobrevive 12,5 %), por el aserto `len(drenadas) >= frames-3`. Sus números son imposibles: reporta el mutante entregando 58-60 muestras, igual o **más** que el drenaje real en esta máquina (57-59), cuando la foto es por construcción un subconjunto de lo drenado (confirmado `n_foto <= n_drenadas` 24/24). O midió otro mutante, o el suyo seguía drenando. El test real pasa 3/3 con `--hardware`.

---

## 5. LO QUE LA REVISIÓN NO CUBRIÓ

### 5.1 — Cobertura de refutación
**61 de 72 hallazgos (85 %) no pasaron por el refutador.** Siguen siendo **hipótesis** y no deben citarse como defectos: 2 críticos, 16 altos, 22 medios, 21 bajos. Los de mayor riesgo:

- **CRÍTICOS sin refutar (2, ambos lente `bench`, ambos sobre S13):** el «RANGO 2.000-5.000» es `min(ESCALAS)-max(ESCALAS)` hardcoded, no un resultado (se publicaría igual con 5.000 fabricado a 500 ms); y el veredicto «no resuelve» es idéntico al que sale con el motor sustituido por `pass` — la conclusión publicada **no distingue «hay efecto tapado por ruido» de «no hay efecto»**. Si se confirman, comprometen todo el §4 del informe. **Prioridad 1 para la siguiente ronda.**
- **ALTOS sin refutar, seleccionados:** el frame en **pared** se mide hoy con 4 líneas y **no cabe** (present-to-present p99 18,9-42,4 ms contra 16,6 de presupuesto, con `acquire_wait` p99 20,7-29,0 ms dominante) — «manda la CPU» solo explicaría el 20-25 % del p99 real; `gpu_timestamp_period_ns` devuelve **1,0** sin TIMESTAMP_QUERY y se publica como «cota de cordura» (1 GHz es plausible: la cota no detecta su propia ausencia); `gc_p99_ms=0,0` y `frames_con_gc=1` son **constantes del largo del bucle**, no medidas (con FRAMES=300 bajan a 0; con presión cíclica real suben a 299 y 0,2786); `--dev` publica un JSON **indistinguible** del PERF normativo; el informe §8 **elimina cinco deudas** que el diseño §9 heredaba del panel, y una es la que invalida su número estrella; con `RONDAS=3` (el default y el valor publicado) la inversión del round-robin **no equilibra la posición** y la deriva por ranura (−0,250 / +0,444 ms/ranura, signo invertido entre corridas) es del tamaño del efecto; el entregable **[E13]** del diseño §5 no se hizo y no se declara como recorte.

### 5.2 — Huecos de medición comunes a las seis lentes
- **MÁQUINA FRÍA: cero mediciones en toda la revisión.** Las seis lentes y todos los refutadores lo declaran. Deriva observada dentro de un mismo experimento: `frame_p50` 8,10 → 4,02 → 2,21 ms en tres corridas consecutivas del mismo binario (3,7×); `python_total p99` de 8,96 a 23,01 ms en la misma config. **Ningún absoluto de esta revisión es normativo.** Lo que viaja son cocientes, rangos, solapamientos y conteos deterministas (0 vs 600 muestras, periodo 1,0 vs 52,083332).
- **Escala:** casi todo se midió a **2.000 agentes**, la mitad de la escala del slice de la Fase 6 y la décima parte del default del arnés. El cociente depende de la escala por ~14×.
- **Plataforma:** solo Windows 10 + CPython 3.14.6 + Intel Iris Plus. Cero cobertura de otras plataformas, otro Python, sdist, o reproducibilidad/hashes del wheel.

### 5.3 — Ramas nunca ejercitadas
`MAX_TIMESTAMP_PASSES` (>8 passes etiquetados); ruta sin TIMESTAMP_QUERY en hardware que **realmente** carezca de la feature (se simuló por el mapa de features); 2+ labels simultáneos (con uno solo, `gpu_total_p50` = suma de p50 por label es indistinguible del p50 de la suma); excepción real dentro de `_collect_timings`; variante offscreen del pass; S14 con la geometría del slice (siguen siendo cubos); S13 con `RONDAS` par.

### 5.4 — La deuda que decide y que nadie cerró
**El origen de las muestras extremas de GPU** (30-147 ms sobre p50 de 0,17-1,83). Cuatro lentes independientes la declararon fuera de presupuesto. Nadie separó «tiempo de GPU real» de «basura del instrumento». **Sin eso, la cota K de D2 no tiene interpretación física y el criterio C no es publicable.** Es la misma deuda que el panel de diseño dejó abierta (`cierre-v1-panel.md:113`) y que el informe §8 **borró**. Necesita su propia sesión.

### 5.5 — No verificado, heredado
Los cocientes del kernel de IA (1,50-2,26× / 0,93× / 1,175), el criterio 5, el spawn/despawn en caliente, y la afirmación «cinco de mis siete criterios estaban rotos por construcción»: sin verificación independiente **desde la Fase 6**. `present_wait_ms` / `acquire_wait_ms` siguen sin publicarse — es el control cruzado natural del criterio C y lo que separaría «el pass mide dibujo» de «el pass absorbe la espera del swapchain», que es justo lo que la cota K no distingue. Y no se consultó ningún índice real de PyPI (`pip index versions`): el criterio G se leyó, no se reprodujo.

---

**RECOMENDACIÓN AL CTO:** no publicar el release. Los defectos son todos reparables y ninguno toca el motor, pero **cuatro de los ocho invalidan el tick verde de un criterio de salida** (A por partida doble, C, criterio 6) y los dos críticos sin refutar apuntan al §4 completo. Orden sugerido: D3+D2 juntos (mismo fichero, defectos opuestos), D1, D4, D5, luego refutar los dos críticos de S13 antes de tocar el §4.
