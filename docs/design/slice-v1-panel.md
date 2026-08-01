# Síntesis del panel de diseño — Fase 6 (`docs/design/slice-v1.md`)

## Veredicto

**ACEPTADO CON ENMIENDAS.** Ningún hallazgo confirmado refunda la fase: los dos que se declararon así —«elegir objetivo cuesta 5,45–7,20× decidir» y «la reserva es un punto fijo, 30–680×»— fueron refutados ejecutando, y en ambos casos el refutador midió el frame completo dentro del presupuesto que el diseño ya escribió. El hallazgo más grave que sobrevive cambia **números y una prescripción**, no el alcance: el kernel de utility AI que §2.1.1 está a punto de congelar como patrón de primera clase es **3,1× más caro que su equivalente exacto** en la propia forma del diseño, y es el kernel del que salen los 19.736–22.953 agentes de §1.1.

El alcance es **una fase**, no dos: el `pip install` y el test de separación se ejecutaron de punta a punta durante el panel y cuestan minutos. Lo que las enmiendas añaden (índice espacial, partir el criterio 1) se paga retirando el LOD del entregable, que ninguna de las seis lentes midió y que la evidencia nueva hace menos necesario.

---

## Hallazgos confirmados

Deduplicados y ordenados por lo que cambian. Marco con **[S]** lo que reproduje yo mismo como sintetizador.

### C1 — §2.1.1 congela la formulación lenta del kernel, y §1.1 publica sus números como techo `[S]`
**Gravedad: alta.** Confirmado por lente 3 en cuatro procesos independientes (dos intentos de refutación fallidos: ni el apilado de columnas ni los hilos de BLAS explican la ventaja), y reproducido por mí en un tercer banco, con **BLAS fijado a 1 hilo**, salida verificada idéntica antes de cronometrar (misma acción elegida; error relativo de puntuación 1,2e-7, que es el redondeo de f32), 25 rondas pareadas alternando con orden invertido intra-par:

| N | K | M | s11 (ns/agente) | gemm (ns/agente) | cociente gemm/s11 p50 [p10..p90] |
|---|---|---|---|---|---|
| 12.500 | 4 | 3 | 85,2 | 30,7 | **0,325** [0,246..0,447] |
| 12.500 | 20 | 6 | 476,1 | 66,8 | **0,143** [0,115..0,225] |
| 100.000 | 4 | 3 | 130,2 | 45,6 | **0,343** [0,296..0,430] |

Fila 1: K=4/M=3 es **la forma exacta de §1.1**. La formulación GEMM (consideraciones apiladas en `(N,M)` contra pesos `(M,K)` preasignados, `np.matmul(out=)`, `argmax(out=)`, `take_along_axis`) cuesta un tercio. Y el kernel actual (`benchmarks/s11_ia.py:114`) viola la norma que el propio §2.1.1 escribe —«preasignada, sin construir nada por frame»— con un temporal `(N,K)` por consideración y un `np.arange(N)` int64 por frame, sin que el documento lo note.

Consecuencia doble: (a) los 96,8–130,7 ns/agente y los 19.736–22.953 agentes de §1.1 son el techo de **una** formulación, no del camino vectorizado; (b) a forma de colony sim (K=20/M=6) el kernel bueno da **66,8 ns/agente, por debajo de los 85,2 de la maqueta K=4/M=3 del diseño** — lo que refuta de paso la tesis de que «con forma de colony sim cuesta 2,5–3,2× más».

Hermano del mismo hallazgo, confirmado por lente 3 y su refutador: la palabra **«curva de respuesta» no aparece en el documento** (0 ocurrencias) y **«disponibilidad/elegibilidad» tampoco** (0 ocurrencias). La IAUS completa (curva por par acción-consideración + producto) NO cuesta el 1,85× que se llegó a publicar: con la tabla de curvas `(M·T, N)` y la matriz de puntuación en layout `(K,N)` sale a **0,93×** de la versión pobre, con salida bit-idéntica. No hay disyuntiva con precio; hay una prescripción de layout que escribir.

### C2 — El criterio 1 es inejecutable tal como está: headless deja dos partidas en 0,0 por construcción `[S]`
**Gravedad: media.** Denunciado por las lentes 2 y 6 por separado; ambos refutadores confirmaron esta mitad. Lo reproduje en 20 líneas sobre el `Engine` real, 20.000 entidades, 60 frames:

```
gfx_es_None: true | window_es_None: true
events_ms 0.0  input_ms 0.0  assets_ms 0.0  sim_ms 0.0173
extract_ms 0.0  render_cpu_ms 0.0  instances 0  tables 0  python_total_ms 0.0173
add_feature -> RuntimeError: un Engine headless no admite features de render
```

Es estructural, no accidental: `engine.py:174-177` anula `gfx`/`window`/`input`, `:296` deja `extract_ms` y `render_cpu_ms` en el 0,0 con que se inicializan, y `:204` prohíbe features. Cuatro de los siete sumandos de `python_total_ms` son cero por construcción. El criterio 1 pide «el desglose de las tres partidas» en una corrida donde la partida de Render CPU (≤1,5 ms) **no puede existir**. Medido con GPU a 20.000 agentes, el trozo invisible headless es el **29,7 %** del frame.

La Constitución §4.4 ya tiene la solución escrita —«se validan headless **y el conjunto se mide aparte declarando el tipo de GPU**»— y §3 del diseño citó solo la primera mitad. **Rechazadas** las dos enmiendas caras propuestas alrededor (backend RHI nulo, suelo de 5.000 agentes): la primera es un subsistema que el slice no necesita (§8), y la segunda deja 44× de holgura sobre el camino que la fase propone, o sea es un número bonito.

### C3 — El criterio 1 no fija la composición de escena, y eso mueve la partida de render 1,5–1,9×
**Gravedad: media.** Con los **mismos 20.000 agentes**, solo cambiando de 1 a 8 grupos de malla / tablas de arquetipo, y con G=1 y G=8 corridos alternados (cinco corridas): extract ×2,21–2,82, render_cpu ×1,35–1,67, partida de render completa **×1,51–1,90**, sim ×1,13–1,31. Dos mediciones igual de honestas del «mismo slice» difieren casi 2× en una partida según una variable que el criterio no obliga a declarar. El cruce del umbral de 1,5 ms **no** reproduce (de cuatro corridas de G=8, una cabe), así que se adopta la declaración, no un cambio de presupuesto.

### C4 — Ningún veredicto absoluto de una sola corrida se sostiene en esta máquina
**Gravedad: media (de reporte).** El **mismo binario**, misma escena, 20.000 agentes headless: 2,5149 ms y 3,9296 ms en la misma sesión (**+56 %**). El mismo `mallas.py` G=8: 1,4518 a 1,7049 ms. Un «≤6,0 ms cumplido» sobre la mediana de una corrida es honesto y frágil a la vez. Corolario metodológico que sí quedó resuelto: el **pareado intra-proceso es inmune** a esa deriva —el control nulo (dos brazos bit a bit idénticos) aterrizó en 0,996 / 1,005 / 1,001 / 0,995 en cuatro corridas mientras el absoluto del mismo brazo derivaba +40 %—, así que la regla de §4.2 no solo es correcta: es lo único que aguanta esta máquina.

### C5 — El diseño no nombra ninguna estructura espacial, y el slice la necesita
**Gravedad: media.** Lo que sobrevive de los hallazgos 1 y 5 de la lente 1, tras una refutación que los desmontó en magnitud: «elegir el recurso más cercano» **no cuesta 5,45–7,20× decidir** —una tabla celda→mejor-recurso precomputada es 54–72× más barata que el escaneo 3×3 medido, y el agente mediano camina la distancia óptima—, y en régimen permanente con reelección dirigida por evento la consulta es el **1,2–2,3 % del frame**. Pero §2.1 lista tres patrones y ninguno es la consulta espacial, y la etapa que sí domina el frame del refutador es el **mantenimiento del índice** (66,5–83,4 %, amortizable a 0,20–0,94× decidir reconstruyendo 1 de cada 8 frames). Lo que falta en el documento es la **estructura, su cota de candidatos, su política de reconstrucción y su fallback** cuando la vecindad se agota — un modo de fallo real: la tabla con celda mal dimensionada dejó al 16,16 % de los agentes sin candidato, en silencio.

### C6 — El criterio 3 lo pasa una colonia congelada
**Gravedad: media.** Confirmado y reproducido por el refutador con un mundo agotado: 600 frames con **0,0 % de agentes con destino y 0 recolecciones**, y `recolectado + en_mundo` exactamente constante. Un invariante de conservación es una propiedad lógica que satisface por construcción cualquier sistema que no mueva nada. Es el `draws == 1` de 5b otra vez. Los dos instrumentos de progreso propuestos sí discriminan, medidos: fracción con destino reservado 92,0–94,8 % (mundo sano) contra 0,0 % (mundo muerto); recolecciones por frame 125 y 477 contra 0.

### C7 — La disponibilidad por acción no está modelada, y la forma intuitiva es la cara
**Gravedad: media.** Sin ella la matriz elige acciones imposibles: al 65 % de disponibilidad, el **35,0 % de los agentes cambia de acción elegida** al aplicarla. El orden de las variantes se reproduce en dos procesos independientes; las magnitudes que quedan tras refutación son: columna de penalización preasignada **1,16–1,37×**, `np.copyto(where=)` **2,29–3,17×**, filtrado por acción **2,33–2,81×**, recálculo del subconjunto **4,54×**. En absoluto, la forma correcta cuesta **+26 ns/agente**. Es el mismo tipo de trampa que §1.2 documenta para los tags: natural y cara.

### C8 — `reload_gameplay` no puede añadir ni quitar sistemas, y reporta `ok=True`
**Gravedad: media.** Confirmado con un sistema de nivel de módulo: tras editar y recargar, el informe dice `ok=True, systems_resolved=6` mientras el módulo declara 7. Causa en `engine.py:396`: `targets = self.schedule.system_targets()` es la foto de **antes**, y `build_schedule()` solo reconstruye a partir de ella. La invariancia del conjunto de sistemas **no está declarada** en `docs/design/assets-v1.md §6`, así que no es un recorte conocido, y la Constitución §1 promete «hot reload total del gameplay». **Rechazado** el subsistema de re-registro: la capacidad ya se alcanza con API pública en cinco líneas (construir un `Schedule` nuevo desde el módulo recargado y asignar `engine.schedule` / `engine.context.schedule`, que es lo que hace el propio motor en `engine.py:418`) — ejecutado y verificado, con el estado del mundo intacto. Lo que hay que arreglar es el **silencio**.

### C9 — `Engine.step()` no avanza el reloj de frames `[S]`
**Gravedad: baja.** Verificado en mi propia sonda: `frame_index_tras_60_step = 0`, y el propio lifecycle registra «detenida tras **0 frames**». `step()` lee `self.app.clock.frame_index` pero solo `clock.tick()` lo avanza. `engine.run(frames=N)` funciona y los tres ejemplos del repo emparejan `tick()+step()`, así que **no es un fallo del motor**: es una ergonomía con dos entradas públicas que hay que llamar en pareja y un modo de fallo silencioso. Importa aquí porque un programador de rebanadas que lea `ctx.frame` y confíe no trocea nada, y el criterio 2 mal instrumentado da PASA con el subsistema apagado (medido: latencia_max = 7 ≤ S = 8 con 0 de 4.000 agentes decidiendo).

### C10 — La vía pública natural para «modificar el mundo» cuesta 54,4× la buena, y nada lo dice `[S]`
**Gravedad: baja-media.** Ejecuté el pareado que quedó sin veredicto (5.000 agentes, 200 nodos, 7 rondas alternando con orden invertido, gc cíclico desactivado):

| Vía (todas públicas) | p50 (ms/frame) | dispersión | × sobre la mejor |
|---|---|---|---|
| `world.get()` por agente | 28,3778 | 1,18 | **54,4×** |
| `world.iter()` (ruta escalar materializada) | 0,9409 | 1,19 | 1,8× |
| mapa entidad→fila reconstruido por frame con `query(entities=True)` | 0,5605 | 1,24 | **1,1×** |
| índice denso `u32` | 0,5216 | 1,16 | 1,0× |

`world.get` cuesta 2,42 µs por llamada y 0,942 µs por acceso al proxy. Esto **refuta** la enmienda que pedía un primitivo nuevo de gather o prohibir `entity_ref`: la reconstrucción por frame del mapa con API pública cuesta un 7 % más que el índice denso. Lo que falta es una frase de documentación y una línea de prescripción en §2.1.

### C11 — El criterio 1 mide la mediana y el time-slicing produce picos que ni el criterio 1 ni el 2 ven `[S]`
**Gravedad: media.** Ejecuté el pareado (5.000 agentes, 240 frames, 5 rondas alternando):

| Variante | p50 | máx | máx/p50 | media | latencia_max |
|---|---|---|---|---|---|
| trabajo **concentrado** en el frame de rebanada | 0,457 ms | 11,92 ms | **22,4–34,9×** | 1,525 ms | 7 (PASA) |
| trabajo **repartido** (lo que §2.1.2 realmente prescribe) | 0,943 ms | 3,72 ms | 3,6–4,2× | 1,057 ms | 7 (PASA) |

Concentrar es además **1,32× peor de media** y 2,65–3,42× peor en el máximo, así que la patología es evitable. Pero **ningún criterio la distingue**: el 1 mira la mediana (0,457 «cumple» mejor que 0,943) y el 2 da latencia_max = 7 en los dos casos. Y aun repartiendo bien, máx/p50 es 3,6–4,2×.

### C12 — El churn estructural no está en ninguna partida, y el patrón correcto es 21,5× más barato
**Gravedad: baja.** `spawn()` uno a uno 6,83 µs/op, `despawn()` por `CommandBuffer` 2,40 µs/op, `spawn_batch(K)` 0,32 µs/op → **cociente 21,5×**, reproducido. A una tasa plausible (5 pares/frame) es ~1 % del presupuesto; a la tasa absurda que se usó para el titular (200 pares/frame = rotar la población entera cada 25 frames) es 3,26 ms uno a uno y 0,70 ms por lotes. **Rechazadas** la partida presupuestaria propia y la prohibición de churn; se adopta la prescripción y una línea en §6.

### C13 — El instrumento del criterio 4 solo mira imports
**Gravedad: baja.** La buena noticia va primero y es medida: **cero violaciones por import** en un colony sim de 303 líneas escrito contra el motor desde fuera, y cero al arrancar el slice desde el wheel sin repo. Pero el auditor estático propuesto caza 4 de 8 roturas sembradas; con **seis líneas** de `ast.Attribute` caza 8 de 8 con cero falsos positivos sobre el juego real. Además, verificado: `engine/__init__.py` **no tiene `__all__`** (solo `__version__` y el docstring), así que un test que exija «exportado en un `__all__`» declara que el paquete raíz no exporta nada. Y el oráculo es movible por el evaluado: inyectando ocho nombres en `engine.__all__` **en memoria**, las 23 violaciones que el instrumento encuentra hoy sobre `examples/` bajan a 0.

### Refutados — no deben entrar en el informe de fase
El coste de «elegir objetivo» a 5,45–7,20× decidir y su 53–61 % del frame · la reserva como punto fijo a 30–680× y el 40,8 %/90,1 % de agentes sin destino · «el índice de capacidad fija pierde 13.275 de 20.000 agentes» (su rejilla solo indexaba 3.200 recursos, y su contador de asignados contaba 3.713 duplicados) · el valle del time-slicing de 71 % · «con forma de colony sim la IA cuesta 2,5–3,2× más» y los 6.148–7.150 agentes derivados · «curvas por par cuestan 1,85× y rompen el GEMM» · «el factor de contención de esta máquina es 1,27–1,55×» (pareado intra-proceso bien construido: 1,056 y 1,073; el montaje de dos engines reportaba el signo invertido, 0,909/0,954, contra un nulo de 0,995) · «fusionar sistemas no compra rendimiento» (compra 3,2–3,6 %, resuelto siete veces sobre el ruido del nulo) · «el criterio 5 no tiene instrumento posible» (dos `Schedule` sobre **un** `World`, alternando frame a frame: cociente 1,516 y 1,565 mientras los absolutos se movían ×2,9) · «el hot reload borra el estado de juego» (un componente en una entidad singleton sobrevive intacto: `{12500.0, 0, 7, 0}` antes y después) · «el criterio 6 nombra un instrumento que no existe» (ejecutado de punta a punta: `uv build` → `python -m venv` con ensurepip → `pip install` del wheel → slice headless corriendo fuera del repo).

---

## Las seis preguntas del diseño, contestadas

**1. ¿El alcance es una fase o son dos? → UNA.** Es la única pregunta que se contestó **construyendo el entregable sospechoso**: la rueda se construye e instala en un venv limpio y el slice arranca desde ella sin el repositorio presente (verificado por dos lentes, independientemente); el test estático del criterio 4 son 60 líneas más 6. Ninguno de los dos justifica una fase propia. **Si el panel forzara una costura, está en el criterio 6**, y no por coste sino porque es el único entregable cuyo trabajo restante es **política** (nombre de distribución, versionado, qué se publica) y no medición — pero se evita redactando el criterio 6 como «artefacto construido + venv temporal», que es exactamente lo que ya funciona. El presupuesto de las enmiendas se equilibra retirando el LOD del entregable (ver pregunta 4).

**2. ¿Cuántos agentes, y con qué mezcla? → No se fija un número; se fija el protocolo de declararlo.** Lo medido: la IA es **1,459×** el `sim` pareado a 20.000 agentes con S=4 (control nulo 0,996–1,005), es decir ~31 % del sim, no el 49 % que se llegó a publicar restando procesos distintos; el frame completo con objetivo + reserva + movimiento cabe en **3,5–4,7 ms headless a 20.000**; la partida de render varía **1,5–1,9×** según los grupos de malla; y el mismo binario derivó **+56 %** entre corridas. Con C1 encima, el techo de §1.1 es un **suelo**, no un techo. Por tanto el criterio 1 debe exigir que junto al número de agentes se declaren **S, K, M, la formulación del kernel, los grupos de malla, los arquetipos y las tablas por query**, y que el resultado sea un **rango de tres medianas alternadas**.

**3. ¿Se sostiene el valle del time-slicing? → NO como está escrito; sí, muy poco profundo.** Tres métodos independientes: pareado 1/16 sobre 1/4 = **1,062 y 1,068**; el propio instrumento de S11 (`_perfil`, bloques seguidos) en tres procesos limpios = **1,02 / 0,92 / 1,15**; 21 procesos limpios uno por S = 1,06. El 1,71 era deriva entre bloques. Lo que sí existe: los extremos cuestan ~20 % más por agente (1/1 = 1,200 y 1,203; 1/32 = 1,205 y 1,243), con el p25 fuera de 1,0 en tres de cuatro casos. **¿Debe el motor elegir S solo? No.** Un óptimo del ±6 % no manda; S se elige por la latencia que el juego tolera (criterio 2) y por el pico del ciclo de rebanadas (C11). Y además: el valle es una propiedad de `decidir`, que en régimen permanente es el **2,8–7,2 % del frame**, así que nunca fue una propiedad del frame.

**4. ¿El LOD paga lo que cuesta? → SIN RESPUESTA. El panel no lo midió.** Las **seis** lentes lo declararon recorte explícito; cero reproductores. No relleno la respuesta. La evidencia indirecta la empeora: con la formulación correcta la decisión cuesta **30–67 ns/agente**, así que el problema que el LOD resuelve está más lejos aún que cuando §5.4 lo puso en duda. **Recomendación: retirar el LOD del entregable de §2.1** y dejarlo como pregunta que el slice conteste con número — es lo que financia las enmiendas C2, C5 y C11.

**5. ¿Qué le falta a la API pública? → Al nivel de import, nada.** Un colony sim de 303 líneas escrito desde fuera (6 componentes, 6 sistemas, utility AI vectorizada, time-slicing, movimiento, extracción, material por estado) tuvo **cero roturas por import**; el mismo slice arranca desde el wheel sin repo. Lo que falta es **ergonomía y documentación**, cuatro cosas medidas: (a) `step()` no avanza el reloj de frames (C9); (b) `world.get` es un proxy frío a 2,42 µs/llamada y nada lo dice en la superficie pública (C10); (c) `reload_gameplay` no re-registra sistemas y dice `ok=True` (C8); (d) el estado de juego que no es por-entidad **funciona** en una entidad singleton y sobrevive a la recarga, pero nadie lo ha escrito. Añádase que `engine/__init__.py` no declara `__all__` (C13), lo cual es una decisión de una línea que hay que tomar, no heredar.

**6. ¿El `pip install` entra en esta fase? → SÍ.** Ejecutado de punta a punta durante el panel, dos veces por lentes distintas: `uv build` produce sdist y wheel (hatchling se resuelve en el entorno de build aislado de uv), `python -m venv` crea un entorno **con pip** vía ensurepip, `pip install <wheel>` sale con código 0, y un smoke escrito **fuera del repo** con `PYTHONPATH` vacío monta un `Engine` headless con componentes y sistemas propios y ejecuta 10 frames. Dos precisiones de texto: el wheel publica **únicamente `src/engine`** (no hay paquete de juego ni `[project.scripts]`), así que «el slice arranca desde esa instalación» significa copiar sus `.py` fuera del repo; y `pyproject.toml` declara `name = "motor"` — **si algún día se publica en PyPI ese nombre está ocupado** por el driver asíncrono de MongoDB. *No verificado por ejecución: el panel no tuvo red. Queda como comprobación pendiente antes de cualquier subida, no como hallazgo.*

---

## Enmiendas propuestas

**E1 — §2.1.1, la prescripción del kernel (bloquea la implementación).**
Dice: «Utility AI por lotes — matriz de puntuación `(agentes × acciones)` a partir de columnas de consideraciones, `argmax` y escritura de la decisión en una columna. Preasignada, sin construir nada por frame (§5).»
Debe decir: *«Utility AI por lotes, con la formulación fijada y no libre: consideraciones apiladas en un buffer preasignado `(N, M)`, un `np.matmul` contra la matriz de pesos `(M, K)` preasignada con `out=`, `np.argmax(..., out=)` y `np.take_along_axis` — nunca una pasada de numpy por consideración, nunca un temporal `(N,K)` por consideración, nunca un `np.arange(N)` por frame. Medido pareado con BLAS a un hilo y salida idéntica: la formulación por pasadas cuesta 3,1× a K=4/M=3 y 7,0× a K=20/M=6. La matriz de puntuación va en layout `(K, N)`. Las **curvas de respuesta** son parte del patrón: se evalúan una vez por (consideración, tipo de curva) en una tabla `(M·T, N)` y se combinan por producto; con ese layout la IAUS completa cuesta 0,93× de la suma ponderada, así que no hay que elegir entre semántica y velocidad. La **disponibilidad por acción** es parte del patrón: columna de penalización preasignada `(K, N)` sumada a la matriz (1,16–1,37×); quedan prohibidas y documentadas como trampa `np.copyto(where=)` (2,3–3,2×) y el filtrado por acción (2,3–4,5×). K, M, el tipo de combinación y la granularidad de las curvas son **parámetros declarados del patrón**, no constantes del spike.»*

**E2 — §1.1, retirar el techo.**
Dice: «En la partida de ECS de 3 ms caben 3.498–4.224 agentes escalares y 19.736–22.953 vectorizados.»
Debe decir: *«…caben 3.498–4.224 agentes escalares y ≥19.736 vectorizados. La cifra vectorizada es **un suelo, no un techo**: sale de la formulación por pasadas de S11, que el panel midió 3,1× más cara que su equivalente exacto en esta misma forma (K=4, M=3). Con la formulación de §2.1.1 el mismo trabajo cuesta 30,7 ns/agente. Re-medir antes de usar cualquiera de estos números como presupuesto.»*

**E3 — §1.3, el valle.**
Dice: «Trocear no solo divide: hasta 1/8 también abarata el agente (80 ns contra 126) […] 1/16 es peor por agente que 1/4. Consecuencia de diseño: el reparto no es "cuanto más, mejor".»
Debe decir: *«El valle de 1,71× no se reproduce: ni pareado (1/16 sobre 1/4 = 1,062 y 1,068), ni con el propio instrumento de S11 en proceso limpio (1,02 / 0,92 / 1,15), ni en 21 procesos limpios (1,06). Era deriva entre bloques. Lo que sí se reproduce es un valle poco profundo: el coste por agente es plano dentro del ruido entre 1/4 y 1/16, y ~20 % peor en los extremos (1/1 = 1,20×, 1/32 = 1,21–1,24×); el coste **por frame** decrece monótonamente con S. El motor expone S y el juego lo elige **por la latencia de decisión (criterio 2) y por el pico del ciclo de rebanadas**, no por un óptimo de coste del ±6 %. Nota de alcance: este valle es una propiedad de `decidir`, que en régimen permanente es el 2,8–7,2 % del frame; no es una propiedad del frame. Norma metodológica cuantificada: un efecto menor que la deriva observada entre bloques en esta máquina (1,6–2,2×) no se sostiene con medición por bloques seguidos y exige pareado; §1.2 (308–1.038×) queda intacto porque son tres órdenes de magnitud.»*

**E4 — §2.1, cuarto patrón: consulta espacial de objetivo (nuevo).**
No dice nada. Debe añadirse: *«**Consulta espacial de objetivo** — el slice necesita "el recurso más cercano" y el motor no tiene ninguna estructura espacial. Se declara: la estructura elegida, su **cota de candidatos por agente**, su **política de reconstrucción** (el mantenimiento del índice es O(celdas), independiente de N, y domina el frame si se reconstruye entero cada frame: amortizado 1 de cada 8 baja a 0,20–0,94× el coste de decidir), y el **fallback** cuando la vecindad se agota. La reelección de objetivo es **dirigida por evento** —un agente elige destino una vez y lo conserva hasta llegar—, no recalculada por rebanada: en régimen permanente solo reeligen el 5–8 % de los agentes por frame y la consulta cae al 1,2–2,3 % del frame. Modo de fallo declarado y con test: un agente no puede reportar "sin objetivo" existiendo un recurso libre dentro de un radio R declarado (medido: una celda mal dimensionada dejó al 16,16 % de los agentes sin candidato, en silencio).»*

**E5 — §2.1, dos prescripciones de coste que el documento no tiene.**
Añadir: *«La relación agente→objetivo se resuelve por **índice denso** en columna, o por un mapa entidad→fila reconstruido con `query(..., entities=True)` (1,1× el índice denso). `world.get()` por agente es un proxy frío: 2,42 µs por llamada, **54,4×** el índice denso a 5.000 agentes, y el motor debe decirlo con el número, igual que dice el 308–1.038× de los tags. El trabajo estructural del slice va **por lotes**: `spawn_batch` y un único `CommandBuffer` por frame, medido 21,5× más barato que uno a uno (0,32 µs/op contra 6,83).»*

**E6 — §2.1.3, LOD: bajar de entregable a pregunta.**
Dice: «**LOD de simulación** — nivel por entidad en columna […]».
Debe decir: *«**LOD de simulación** — queda **fuera del entregable de esta fase** y se convierte en pregunta que el slice contesta con número: se construye solo si la medición del slice demuestra que la decisión es la restricción activa. El panel no midió el LOD (recorte declarado por las seis lentes) y la evidencia nueva lo hace menos probable: con la formulación de §2.1.1 la decisión cuesta 30–67 ns/agente. Regla de §8: un subsistema se justifica porque el slice lo necesita.»*

**E7 — §4, criterio 1: partirlo en 1a/1b y ponerle las variables que hoy deja libres.**
Dice: «Presupuesto de CPU con el slice completo corriendo, headless, sobre la mediana de ≥600 frames […]: Python total ≤ 6,0 ms, con el desglose de las tres partidas de §4.»
Debe decir: *«**1a — CPU headless.** Partida de ECS ≤ 3,0 ms sobre la mediana de ≥600 frames, con dispersión y estado térmico. Se declara explícitamente que `extract_ms` y `render_cpu_ms` valen 0,0 **por construcción** (`engine.py:174-177` y `:296`; `add_feature` lanza en headless), que esa corrida cubre el 70,3 % del frame y que **no valida** la partida de Render CPU.
**1b — el conjunto, con GPU, en corrida aparte** (Constitución §4.4: "el conjunto se mide aparte declarando el tipo de GPU"): partidas de Render CPU ≤ 1,5 ms y resto ≤ 1,5 ms, y Python total ≤ 6,0 ms, publicando `extract_ms` y `render_cpu_ms` del mismo `FramePhaseStats` y declarando el adaptador y la contención.
**Se declara junto al resultado, antes de medir:** número de agentes, S, K, M, la formulación del kernel, y la **composición de escena** —grupos de malla, arquetipos y tablas por query— porque con los mismos 20.000 agentes la partida de render varía 1,51–1,90× entre G=1 y G=8.
**Se publica el rango de tres medianas de corridas alternadas**, no una mediana: el mismo binario midió 2,5149 y 3,9296 ms (+56 %) en la misma sesión.
**Se publica además el máximo dentro del ciclo de S frames** y debe quedar bajo 16,6 ms: la mediana no ve el pico del troceado (medido: máx/p50 = 22–35× concentrando el trabajo en el frame de rebanada, 3,6–4,2× repartiéndolo, y el criterio 2 da PASA en los dos casos). No se instala un suelo de agentes: el número sale de medir, no de escribirlo hoy.»*

**E8 — §4, criterio 2: instrumento y guarda de encendido.**
Añadir: *«El contador se mide contra **ground truth por entidad** —`max(frame_actual − último_frame_de_decisión)` sobre **todos** los agentes, con un centinela distinguible del frame 0— y el criterio exige que el **recuento de agentes que nunca decidieron sea cero**. Se publica el `frame_index` final junto a la latencia máxima: `Engine.step()` no avanza el reloj (solo `clock.tick()` lo hace), y un troceado que lea `ctx.frame` sin avanzarlo no trocea nada mientras el criterio marca PASA con 0 de 4.000 agentes decidiendo.»*

**E9 — §4, criterio 3: añadir progreso al invariante.**
Añadir: *«Segundo instrumento, obligatorio, porque un invariante de conservación lo satisface por construcción un mundo congelado (medido: 600 frames con 0 recolecciones y conservación exacta): (a) fracción de agentes con destino reservado, suelo declarado ≥ 80 % sobre la mediana de ≥600 frames; (b) tasa de recolección por frame estrictamente positiva y estable, con su dispersión. Medido: 92,0–94,8 % y 125–477 recolecciones/frame en mundo sano contra 0,0 % y 0 en mundo agotado. El test de ≥1.000 frames incluye **una recarga en caliente en medio**.»*

**E10 — §4, criterio 4: cerrar el oráculo y la mitad que falta.**
Añadir: *«El auditor cubre también el **acceso a atributos privados en tiempo de ejecución** (`obj._x`), no solo imports: con esa cláusula caza 8 de 8 roturas sembradas y 0 falsos positivos sobre un juego real de 303 líneas; sin ella, 4 de 8. El `__all__` de `engine` y de cada subpaquete se **congela antes de escribir la primera línea del slice**, y todo nombre añadido después se registra en el informe de fase como "hueco de API descubierto por el slice" — así el criterio 4 responde la pregunta §5.5 en vez de ser un trámite, y deja de ser un oráculo que el evaluado puede mover (verificado: ocho nombres inyectados en `engine.__all__` bajan de 23 violaciones a 0). Decisión previa pendiente: `engine/__init__.py` no declara `__all__` hoy. Se apoya en el patrón de `tests/test_layering.py` (subproceso limpio).»*

**E11 — §4, criterio 5: nombrar el instrumento y su costura.**
Añadir: *«Instrumento: **dos `Schedule` sobre un único `World`**, uno con el sistema de decisión y otro sin él, alternando frame a frame con inversión intra-par, midiendo `FramePhaseStats.sim_ms` (no el reloj de pared de `step()`, que incluye GC y assets). Reasignar `engine.schedule` / `engine.context.schedule` es API pública y es lo que hace el propio motor en `engine.py:418`. Costura declarada: los dos brazos tienen distinto número de etapas, así que el delta incluye una frontera de etapa. Medido con este instrumento: cociente 1,516 y 1,565 entre corridas cuyos absolutos se movieron ×2,9 — que es exactamente lo que §4.2 manda publicar.»*

**E12 — §4, criterio 6: precisión de texto.**
Añadir: *«El wheel publica **únicamente** `src/engine`: el slice se verifica copiando sus `.py` fuera del repositorio y ejecutándolos contra la instalación. Cadena nombrada, ejecutada durante el panel: `uv build` para el artefacto, `python -m venv` + `pip install <wheel>` para el entorno limpio. Fuera del criterio, pero anotado: la distribución se llama `motor` en `pyproject.toml` y ese nombre podría estar ocupado en PyPI; comprobarlo antes de cualquier publicación real. El criterio no exige publicar.»*

**E13 — §3, no importar el factor de contención.**
Dice: «Con la iGPU dibujando, la misma simulación medía 1,07 ms y ~4,5 ms.»
Debe decir: *«…medía 1,07 ms y ~4,5 ms **con 100.000 entidades y otra mezcla de trabajo (Fase 4)**. En este slice, el pareado intra-proceso bien construido (mismo Engine, mismo mundo, frames dibujando contra frames con el render pass vacío, atribuyendo la sim del frame k a la carga de GPU del frame k−1) acota la contención en 1,056–1,073 a 20.000 agentes. La comparación **entre procesos** da 1,27–1,55×, pero no es atribuible: el mismo binario derivó +56 % entre corridas sin tocar la GPU. Conclusión intacta —el presupuesto de CPU se valida headless— y ningún factor de contención se importa como normativo. Corolario metodológico: cualquier corrida headless/GPU de este slice debe **fijar `dt`**; con el reloj libre, `dt` mediano fue 1,813 ms headless contra 16,631 ms con vsync (9,2×), y el movimiento depende de `dt`.»*

**E14 — §2.1.4 / hot reload y estado de juego.**
Añadir: *«El estado de juego que no es por-entidad —acumuladores, órdenes de teclado, contadores de rebanada— vive en **una entidad singleton con su componente** o en un módulo de datos que no se pasa a `reload_gameplay`; ambas vías son públicas y sobreviven a la recarga (verificado). No se añade un almacén de recursos del `World`. Lo que sí es un defecto del motor y entra en la fase: `reload_gameplay` reconstruye el schedule a partir de `schedule.system_targets()` —la foto de antes— así que **añadir o quitar un sistema se ignora y el informe dice `ok=True`**. Enmienda mínima: `ReloadReport` compara los sistemas declarados por los módulos recargados contra los del schedule y **no reporta `ok`** si difieren. Re-registrar es de cinco líneas con API pública y no necesita subsistema nuevo.»*

**E15 — §6, ampliar la lista de no medido.**
Añadir a la lista: *churn estructural (crear/destruir entidades); las curvas de respuesta y la disponibilidad por acción; el LOD; la interacción CPU/GPU de este slice a su escala real; y varios arquetipos de agente — con una tabla de una sola tabla, `[turno::S]` hace el criterio 2 trivialmente cierto; con N arquetipos hay que repartir el turno **entre** tablas y el criterio 2 deja de salir gratis.*

**Sobre §4.1 («jugable»):** el panel no midió el precio de subir el alcance con UI mínima —cero lentes tocaron atlas de fuentes o picking—, así que **no hay evidencia para recomendar subirlo**. Se acepta la rebaja declarada («simulador observable y controlable»), y se hace explícito que se acepta por ausencia de medición del lado caro, no por haberlo comparado.

---

## Lo que el panel NO cubrió

Recortes declarados por cada lente, más los míos. Esto no es cobertura.

- **LOD de simulación: cero mediciones, en las seis lentes.** Es la pregunta 4 del propio diseño y se queda sin contestar. Ninguna lente escribió una variante con niveles por entidad.
- **GPU:** cinco de las seis lentes midieron solo CPU de Python. Nadie midió un microsegundo de tiempo de GPU. Que el frame quepa en 6 ms de Python no dice que quepa en 16,6 ms de pared. La única lente que abrió ventana lo hizo con otros jueces sobre la misma iGPU.
- **La interacción con el render de 5c:** nadie verificó que la columna `Material.slot` escrita por la IA llegue al stream de instancias, ni el coste de `MaterialTable.sync()` dentro de `extract` contra la partida de 1,5 ms.
- **Varios arquetipos de agente:** todas las mediciones de IA se hicieron con **un** arquetipo (una tabla, un chunk contiguo). Es la grieta que más de una lente señaló y ninguna cerró: el coste fijo por llamada de numpy se multiplica por chunk, y el criterio 2 con `[turno::S]` deja de ser trivialmente cierto cuando hay que repartir el turno entre tablas.
- **Multi-hilo:** todo secuencial. Nadie midió si el reparto en etapas compra algo con `ThreadPoolExecutor`; solo se midió su **coste** (3,2–3,6 %).
- **Memoria:** los MB de la matriz de puntuación se calcularon aritméticamente, no se midieron con el asignador. No hay hallazgo de explosión de memoria porque nadie la midió bien.
- **Escalado por encima de 20.000 agentes con el slice completo:** las corridas de conjunto llegan a 20.000; los 100.000/200.000 son de la decisión aislada.
- **Recursos de capacidad > 1, varios tipos de objetivo (comida / almacén / cama), y varios arquetipos de recurso:** no probados. Multiplicar los tipos de objetivo multiplica la consulta espacial de E4 y ninguna medición lo refleja.
- **Reload con cambio de schema de componente:** rechazado explícitamente por el motor («la migración de schema en caliente no está soportada en v1»), pero nadie verificó que la reversión deje el mundo intacto.
- **La parte del juego fuera del hot reload:** de las 303 líneas del colony sim escrito desde fuera, las 103 del montaje (materiales, cámara, bucle) no las toca `reload_gameplay`. Observación estructural, sin experimento que cuantifique su coste de iteración.
- **El nombre de la distribución en PyPI:** el panel no tuvo red. Es la única afirmación de este documento que no está respaldada por ejecución, y va marcada como tal.
- **Estado térmico y contención, en todo el panel:** portátil de refrigeración pasiva, sin control térmico, y **seis jueces ejecutando en paralelo sobre la misma CPU e iGPU** durante horas. Las dispersiones publicadas van de 1,1 a 15,8 y el mismo binario derivó +56 %. **Ningún absoluto de este panel es normativo**, incluidos los míos; lo son los cocientes pareados intra-proceso, los cruces estructurales (0,0 contra >0) y los hechos de código.
- **Mis propios recortes como sintetizador:** re-ejecuté cuatro cosas —la formulación del kernel en tres configuraciones, la sonda estructural de headless, el pareado de vías de acceso entidad→fila y el pareado concentrado/repartido del troceado—. No re-ejecuté los pareados de contención CPU/GPU, ni los de curvas y disponibilidad, ni la cadena del wheel; los acepto sobre el trabajo de las lentes y sus refutadores, que en esos tres casos publicaron control nulo o proceso independiente.

*El árbol de trabajo quedó intacto (`git status --porcelain` vacío). Mis reproductores: `…\scratchpad\panel6\sintesis\{s1_gemm.py, s2_headless.py}`, más las re-ejecuciones de `…\scratchpad\panel6\refutador\{rf2_gather.py, rf3_rebanada.py}`.*