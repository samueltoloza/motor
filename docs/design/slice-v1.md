# Diseño — Fase 6: vertical slice con IA por-entidad

**Estado:** v1.1 — **enmendado tras el panel de jueces** (13 agentes: 6 lentes,
refutación cruzada y síntesis).
**Veredicto del panel:** *aceptado con enmiendas*. El alcance es **una fase**.
**Fecha:** 2026-08-01
**Medición previa:** [`benchmarks/s11_ia.py`](../../benchmarks/s11_ia.py). Estado
térmico **no controlado**; el panel corrió seis jueces en paralelo sobre la misma
CPU e iGPU. **Ningún absoluto de este documento es normativo**: lo son los
cocientes pareados intra-proceso y los hechos de código.

## 0. Por qué esta fase existe

La Constitución §8 la declara obligatoria y temprana, y §4 dice por qué: el techo
de CPython para lógica por-entidad es el riesgo estructural del proyecto. Un
colony sim con miles de agentes decidiendo es **el caso que más lo tensiona**.

La fase entrega **patrones del motor** (utility AI por lotes, time-slicing,
consulta espacial) y **un juego que los usa** y demuestra la separación
motor/juego.

## 1. Lo que la medición cerró, y lo que el panel corrigió

### 1.1 El techo de la Constitución queda validado; el número vectorizado es un suelo

§4 fijaba «techo de diseño ~5.000 entidades activas» para lógica por-entidad en
Python puro y lo marcaba **pendiente de validación empírica**. Medido:

| Escala | Vectorizado (S11) | Escalar (Python puro) | Factor |
|---|---|---|---|
| 1.000 | 96,8 ns/agente | 710,1 ns/agente | 7,3× |
| 5.000 | 97,6 | 864,1 | 8,9× |
| 20.000 | 105,9 | 1.007,0 | 9,5× |
| 100.000 | 130,7 | 1.073,5 | 8,2× |

**En la partida de ECS de 3 ms caben 3.498–4.224 agentes escalares y ≥19.736
vectorizados.** El techo de 5.000 era correcto **para Python puro** y queda
validado.

**Enmienda E2 — la cifra vectorizada es un SUELO, no un techo.** Sale de la
formulación por pasadas de S11, que el panel midió **3,1× más cara que su
equivalente exacto** en esta misma forma (K=4, M=3), con BLAS a un hilo, salida
verificada idéntica antes de cronometrar y 25 rondas pareadas:

| N | K | M | S11 | GEMM | cociente |
|---|---|---|---|---|---|
| 12.500 | 4 | 3 | 85,2 ns | 30,7 ns | **0,325** |
| 12.500 | 20 | 6 | 476,1 | 66,8 | **0,143** |
| 100.000 | 4 | 3 | 130,2 | 45,6 | **0,343** |

Y hay un corolario que mata una alarma antes de que nazca: **a forma de colony
sim real (K=20, M=6) el kernel bueno cuesta 66,8 ns/agente, por debajo de los
85,2 de la maqueta K=4/M=3 de este diseño.** La tesis de que «con acciones y
consideraciones de verdad la IA cuesta 2,5–3,2× más» quedó refutada ejecutando.

### 1.2 El estado de IA **no puede ser un tag**

El ECS declara desde Fase 3 que añadir o quitar un tag *es* una mudanza de
arquetipo. El diseño obvio de un colony sim —un tag por estado— cae aquí, con el
20 % de los agentes cambiando por frame:

| Agentes | Estado en columna | Estado en tags | Factor (2 corridas) |
|---|---|---|---|
| 1.000 | 0,011–0,016 ms | 3,75–5,00 ms | **308–344×** |
| 5.000 | 0,026–0,039 ms | 19,4–25,9 ms | **656–741×** |
| 20.000 | 0,076–0,108 ms | 78,5–102,0 ms | **943–1.038×** |

**Decisión cerrada: el estado de IA es una columna `u8`.** Es el resultado más
robusto del spike y **el panel lo dejó intacto**: son tres órdenes de magnitud,
muy por encima de cualquier deriva de esta máquina.

### 1.3 El valle del time-slicing **no existe** (enmienda E3)

La v1 de este diseño publicaba un valle: 1/4 y 1/8 a ~80 ns/agente contra 126 sin
trocear y 137 en 1/16, y proponía escribirlo como norma. **El panel lo refutó con
tres métodos independientes**: pareado 1/16 sobre 1/4 = 1,062 y 1,068; el propio
instrumento de S11 en tres procesos limpios = 1,02 / 0,92 / 1,15; y 21 procesos
limpios, uno por S = 1,06. **Era deriva entre bloques.**

Lo que sí se reproduce: el coste por agente es **plano dentro del ruido** entre
1/4 y 1/16, y ~20 % peor en los extremos (1/1 = 1,20×; 1/32 = 1,21–1,24×). El
coste **por frame** decrece monótonamente con S, que es lo que de verdad importa.

**El motor expone S y el juego lo elige por la latencia que tolera (criterio 2) y
por el pico del ciclo de rebanadas, no por un óptimo de coste del ±6 %.** Y una
nota de alcance: el valle era una propiedad de *decidir*, que en régimen
permanente es el **2,8–7,2 % del frame** — nunca fue una propiedad del frame.

**Norma metodológica cuantificada que sale de aquí:** en esta máquina, un efecto
menor que la deriva observada entre bloques (**1,6–2,2×**) no se sostiene con
medición por bloques seguidos y exige pareado intra-proceso. El control nulo del
panel —dos brazos bit a bit idénticos— aterrizó en 0,996 / 1,005 / 1,001 / 0,995
mientras el absoluto del mismo brazo derivaba +40 %.

## 2. Alcance

### 2.1 Patrones del motor (el entregable)

**1. Utility AI por lotes, con la formulación FIJADA y no libre** (enmienda E1).
Consideraciones apiladas en un buffer preasignado `(N, M)`, un `np.matmul` contra
la matriz de pesos `(M, K)` preasignada con `out=`, `np.argmax(..., out=)` y
`np.take_along_axis`. **Nunca** una pasada de numpy por consideración, **nunca**
un temporal `(N, K)` por consideración, **nunca** un `np.arange(N)` por frame —
los tres los hace el kernel de S11, que además violaba la regla de «sin construir
nada por frame» que este mismo apartado escribía. La matriz de puntuación va en
layout `(K, N)`.

- **Curvas de respuesta**: son parte del patrón, no un extra. Se evalúan una vez
  por (consideración, tipo de curva) en una tabla `(M·T, N)` y se combinan por
  producto. Con ese layout la IAUS completa cuesta **0,93×** de la suma
  ponderada, con salida bit-idéntica: **no hay que elegir entre semántica y
  velocidad**. La palabra no aparecía ni una vez en la v1.
- **Disponibilidad por acción**: también parte del patrón. Sin ella la matriz
  elige acciones imposibles — al 65 % de disponibilidad, **el 35 % de los agentes
  cambia de acción elegida** al aplicarla. Forma prescrita: columna de
  penalización preasignada `(K, N)` sumada a la matriz (**1,16–1,37×**, +26
  ns/agente). Quedan **prohibidas y documentadas como trampa**
  `np.copyto(where=)` (2,3–3,2×) y el filtrado por acción (2,3–4,5×).
- K, M, el tipo de combinación y la granularidad de las curvas son **parámetros
  declarados del patrón**, no constantes del spike.

**2. Time-slicing.** Reparte los agentes en S turnos y garantiza que **todos**
deciden en S frames, con contador de latencia de decisión. El trabajo se
**reparte**, no se concentra en el frame de rebanada: concentrar es 1,32× peor de
media y produce picos de 22–35× la mediana (repartido: 3,6–4,2×).

**3. Consulta espacial de objetivo** (enmienda E4, patrón nuevo). El slice
necesita «el recurso más cercano» y **el motor no tiene ninguna estructura
espacial**. Se declara: la estructura elegida, su **cota de candidatos por
agente**, su **política de reconstrucción** —el mantenimiento del índice es
O(celdas), independiente de N, y domina el frame si se reconstruye entero cada
frame; amortizado 1 de cada 8 baja a 0,20–0,94× el coste de decidir— y el
**fallback** cuando la vecindad se agota.

La reelección es **dirigida por evento**: un agente elige destino una vez y lo
conserva hasta llegar. En régimen permanente solo reeligen el 5–8 % por frame y
la consulta cae al **1,2–2,3 % del frame**. Modo de fallo declarado y con test:
*un agente no puede reportar «sin objetivo» existiendo un recurso libre dentro de
un radio R declarado* — una celda mal dimensionada dejó al **16,16 %** de los
agentes sin candidato, en silencio.

**4. Dos prescripciones de coste** (enmienda E5). La relación agente→objetivo se
resuelve por **índice denso** en columna, o por un mapa entidad→fila reconstruido
con `query(..., entities=True)` (1,1× el índice denso). **`world.get()` por
agente es un proxy frío: 2,42 µs por llamada, 54,4× el índice denso a 5.000
agentes**, y el motor debe decirlo con el número, igual que dice el 308–1.038× de
los tags. El trabajo estructural va **por lotes**: `spawn_batch` y un único
`CommandBuffer` por frame, **21,5× más barato** que uno a uno.

### 2.2 El juego

Una colonia con agentes que tienen necesidades, eligen acciones, se mueven a un
destino y modifican el mundo. Cámara de 5b, materiales por estado de 5c.

### 2.3 Lo que **no** entra

- **LOD de simulación** (enmienda E6): baja de entregable a **pregunta que el
  slice contesta con número**. Las seis lentes del panel lo declararon recorte y
  ninguna lo midió; y la evidencia nueva lo hace menos necesario, porque con la
  formulación de §2.1.1 la decisión cuesta 30–67 ns/agente. Se construye solo si
  la medición demuestra que la decisión es la restricción activa (§8 de la
  Constitución: un subsistema se justifica porque el slice lo necesita).
- **Pathfinding con obstáculos**, **UI, texto y selección con ratón**, **audio,
  física, red**, **streaming y empaquetado** (Fase 5d).

### 2.4 Defectos del motor que la fase arregla

Descubiertos por el panel, los tres con reproductor:

- **`reload_gameplay` no puede añadir ni quitar sistemas, y dice `ok=True`**
  (`engine.py:396`: reconstruye desde `schedule.system_targets()`, la foto de
  *antes*). La Constitución §1 promete «hot reload total del gameplay» y la
  invariancia del conjunto de sistemas no está declarada en ningún sitio.
  **Enmienda mínima: `ReloadReport` compara los sistemas declarados por los
  módulos recargados contra los del schedule y no reporta `ok` si difieren.**
  Re-registrar es de cinco líneas con API pública: no hace falta subsistema.
- **`Engine.step()` no avanza el reloj de frames** (solo `clock.tick()` lo hace).
  Dos entradas públicas que hay que llamar en pareja, con un modo de fallo
  silencioso: un troceado que lea `ctx.frame` sin avanzarlo **no trocea nada** y
  el criterio 2 marcaría PASA con 0 agentes decidiendo.
- **`engine/__init__.py` no declara `__all__`**. Es una decisión de una línea que
  hay que tomar, no heredar, porque el criterio 4 se apoya en ella.

## 3. Metodología: dos correcciones al roadmap y una al propio diseño

El roadmap fija «p99 publicado» como criterio; la Constitución §4, **enmendada en
Fase 3 y de rango superior**, manda **mediana con estado térmico declarado**,
porque un p99 absoluto mide el suelo de ruido de la plataforma. Manda la
Constitución. Queda propuesta la corrección del roadmap.

**El presupuesto de CPU se valida headless** (§4.4). Pero la v1 citó solo media
frase: §4.4 dice «se validan headless **y el conjunto se mide aparte declarando
el tipo de GPU**». De ahí sale la partición del criterio 1 (E7).

**Enmienda E13 — no se importa ningún factor de contención.** La v1 escribía «la
misma simulación medía 1,07 ms y ~4,5 ms», que es de Fase 4, con 100.000
entidades y otra mezcla de trabajo. En este slice, el pareado intra-proceso bien
construido acota la contención en **1,056–1,073** a 20.000 agentes. La
comparación entre procesos da 1,27–1,55×, **pero no es atribuible**: el mismo
binario derivó +56 % entre corridas sin tocar la GPU. La conclusión sigue intacta
—el presupuesto de CPU se valida headless— y ningún factor se importa.

**Corolario obligatorio: toda corrida de este slice fija `dt`.** Con el reloj
libre, `dt` mediano fue 1,813 ms headless contra 16,631 ms con vsync (**9,2×**), y
el movimiento depende de `dt`: sin fijarlo, headless y con-GPU simulan mundos
distintos.

## 4. Criterios de salida

**1a — CPU headless.** Partida de ECS ≤ 3,0 ms sobre la mediana de ≥600 frames,
con dispersión y estado térmico. **Se declara explícitamente que `extract_ms` y
`render_cpu_ms` valen 0,0 por construcción** (`engine.py:174-177` y `:296`;
`add_feature` lanza en headless), que esa corrida cubre el **70,3 %** del frame y
que **no valida** la partida de Render CPU.

> Esto es el mismo error que el panel de 5b tumbó —un criterio medido con un
> instrumento ciego— y la v1 de este diseño lo repetía: pedía «el desglose de las
> tres partidas» en una corrida donde una de ellas **no puede existir**. Cuatro
> de los siete sumandos de `python_total_ms` son cero por construcción.

**1b — el conjunto, con GPU, en corrida aparte.** Render CPU ≤ 1,5 ms, resto ≤
1,5 ms y Python total ≤ 6,0 ms, publicando `extract_ms` y `render_cpu_ms` del
mismo `FramePhaseStats` y declarando el adaptador.

**Se declara antes de medir**, junto al resultado: número de agentes, S, K, M, la
formulación del kernel, y la **composición de escena** —grupos de malla,
arquetipos y tablas por query—, porque con los **mismos** 20.000 agentes la
partida de render varía **1,51–1,90×** entre 1 y 8 grupos de malla.

**Se publica el rango de tres medianas de corridas alternadas**, no una mediana:
el mismo binario midió 2,5149 y 3,9296 ms (+56 %) en la misma sesión.

**Se publica además el máximo dentro del ciclo de S frames**, y debe quedar bajo
16,6 ms: la mediana no ve el pico del troceado.

**2 — Todos los agentes deciden dentro de su ventana.** Instrumento:
`max(frame_actual − último_frame_de_decisión)` sobre **todos** los agentes, con
centinela distinguible del frame 0, y **recuento de agentes que nunca decidieron
igual a cero**. Se publica el `frame_index` final junto a la latencia máxima
(ver §2.4: `step()` no avanza el reloj).

**3 — La IA cambia el mundo, de forma observable y verificable.** El invariante
de conservación **no basta**: lo satisface por construcción un mundo congelado —
medido, 600 frames con 0 recolecciones y conservación exacta. Es el `draws == 1`
de 5b otra vez, y otra vez lo escribí yo. Segundo instrumento, obligatorio:
(a) fracción de agentes con destino reservado, suelo ≥ 80 % sobre la mediana de
≥600 frames; (b) tasa de recolección por frame estrictamente positiva y estable,
con dispersión. Discriminan: 92,0–94,8 % y 125–477 recolecciones/frame en mundo
sano contra 0,0 % y 0 en mundo agotado. El test de ≥1.000 frames incluye **una
recarga en caliente en medio**.

**4 — Separación motor/juego auditada.** El auditor cubre también el **acceso a
atributos privados en tiempo de ejecución** (`obj._x`), no solo imports: con esa
cláusula caza 8 de 8 roturas sembradas y 0 falsos positivos sobre un juego real
de 303 líneas; sin ella, **4 de 8**. El `__all__` de `engine` y de cada
subpaquete **se congela antes de escribir la primera línea del slice**, y todo
nombre añadido después se registra en el informe como «hueco de API descubierto
por el slice». Sin eso el oráculo lo mueve el evaluado: ocho nombres inyectados
en `engine.__all__` bajaron de 23 violaciones a 0.

**5 — El coste de la IA, pareado contra su ausencia.** Instrumento: **dos
`Schedule` sobre un único `World`**, uno con el sistema de decisión y otro sin
él, alternando frame a frame con inversión intra-par, midiendo
`FramePhaseStats.sim_ms` (no el reloj de pared de `step()`, que incluye GC y
assets). Costura declarada: los dos brazos tienen distinto número de etapas, así
que el delta incluye una frontera de etapa. Medido con este instrumento: cociente
**1,516 y 1,565** entre corridas cuyos absolutos se movieron ×2,9.

**6 — Instalable.** `uv build` → `python -m venv` → `pip install <wheel>` → el
slice arranca fuera del repositorio. **Ejecutado de punta a punta durante el
panel, dos veces por lentes distintas.** El wheel publica **únicamente**
`src/engine`, así que «el slice arranca desde esa instalación» significa copiar
sus `.py` fuera del repo. Anotado fuera del criterio: la distribución se llama
`motor` en `pyproject.toml` y **ese nombre podría estar ocupado en PyPI** (el
panel no tuvo red); comprobar antes de cualquier publicación. El criterio no
exige publicar.

### 4.1 «Jugable»

Sin UI, sin texto y sin selección con ratón, lo entregable es un **simulador
observable y controlable**. Es una **rebaja declarada** del criterio del roadmap.

El panel **no midió el precio de subir el alcance** —cero lentes tocaron atlas de
fuentes o picking—, así que la rebaja se acepta **por ausencia de medición del
lado caro, no por haberlo comparado**. Queda dicho para que nadie lea esto como
que se evaluaron las dos opciones.

## 5. Las seis preguntas de la v1, contestadas por el panel

1. **¿Una fase o dos? → UNA.** Contestada construyendo el entregable sospechoso:
   la rueda se instala en un venv limpio y el slice arranca sin el repo; el test
   estático son 60 líneas más 6. El presupuesto de las enmiendas se financia
   retirando el LOD del entregable.
2. **¿Cuántos agentes? → No se fija número; se fija el protocolo de declararlo**
   (criterio 1). Lo medido: la IA es **1,459×** el `sim` pareado a 20.000 agentes
   con S=4 (~31 % del sim, no el 49 % que se llegó a publicar restando procesos
   distintos), y el frame completo con objetivo + reserva + movimiento cabe en
   **3,5–4,7 ms headless a 20.000**.
3. **¿El valle se sostiene? → No.** Ver §1.3.
4. **¿El LOD paga? → SIN RESPUESTA.** El panel no lo midió, y no se rellena. Baja
   a pregunta del slice (E6).
5. **¿Qué falta en la API pública? → Al nivel de import, nada.** Un colony sim de
   303 líneas escrito desde fuera tuvo **cero roturas**. Lo que falta es
   ergonomía y documentación: los tres defectos de §2.4 más el coste de
   `world.get` (§2.1.4).
6. **¿El `pip install` entra? → Sí.** Ver criterio 6.

## 6. Estado de las mediciones

**Ningún absoluto de este documento es normativo.** El panel corrió seis jueces
en paralelo sobre la misma CPU e iGPU de un portátil pasivo; las dispersiones van
de 1,1 a 15,8 y el mismo binario derivó +56 % entre corridas.

Son utilizables: los **cocientes pareados intra-proceso** (con su control nulo
publicado), los **cruces estructurales** (0,0 contra >0) y los **hechos de
código**. En particular: el 308–1.038× de los tags (§1.2), el 0,325/0,143/0,343
del kernel (§1.1), el 54,4× de `world.get` (§2.1.4) y el 21,5× del churn.

**No medido** (enmienda E15), y dicho para que el recorte no se lea como
cobertura:

- **El LOD: cero mediciones en las seis lentes.**
- **GPU**: cinco de las seis lentes midieron solo CPU de Python. Nadie midió un
  microsegundo de tiempo de GPU. Que el frame quepa en 6 ms de Python no dice que
  quepa en 16,6 ms de pared.
- **La interacción con el render de 5c**: nadie verificó que la columna
  `Material.slot` escrita por la IA llegue al stream de instancias, ni el coste de
  `MaterialTable.sync()` dentro de `extract` contra la partida de 1,5 ms.
- **Varios arquetipos de agente**: todas las mediciones se hicieron con **una**
  tabla. Es la grieta que más de una lente señaló y ninguna cerró: el coste fijo
  por llamada de numpy se multiplica por chunk, y **el criterio 2 con `[turno::S]`
  deja de ser trivialmente cierto** cuando hay que repartir el turno entre tablas.
- **Multi-hilo**: todo secuencial. Solo se midió el *coste* del reparto en etapas
  (3,2–3,6 %), nunca su beneficio.
- **Memoria**: los MB de la matriz de puntuación se calcularon aritméticamente,
  no se midieron con el asignador.
- **Escalado por encima de 20.000 agentes con el slice completo.**
- **Churn estructural**, **curvas de respuesta y disponibilidad en el slice
  real**, **recursos de capacidad > 1 y varios tipos de objetivo**, **reload con
  cambio de schema**, y **el nombre de la distribución en PyPI**.
