# Fase 13 — La red (diseño v1, sin pasar por el panel)

**Objetivo del director: juegos online. MMO.** Esta fase construye la red por la
base y decide la escala **midiendo**, no prometiendo.

La red salió de la Fase 12 por evidencia, y salió **con expediente**: el panel de
aquella fase midió nueve cosas antes de recomendar el aplazamiento, y esas nueve
son el suelo de este documento. Empezar aquí sin usarlas sería tirar el trabajo
que justificó el aplazamiento.

> **Este documento no ha pasado el panel.** El paso 2 del proceso existe porque
> tres veces ha atrapado diseños inimplementables antes de la primera línea de
> código. Lo que sigue son propuestas con su evidencia declarada y su estado de
> verificación marcado en cada número.

---

## 1. Lo que ya está medido (expediente de la Fase 12)

Estos nueve números los ejecutó el panel de la Fase 12 y están en
[fase12-v2.md §10](fase12-v2.md). No se vuelven a suponer:

| Hallazgo | Número | Qué implica aquí |
|---|---|---|
| Presupuesto real del tick | sim + snapshot + diff + interés = **19,52 ms p50** a 20.000 agentes y 50 clientes, contra 50 ms de tick. Margen **2,56×** | El margen existe pero es de un dígito, no de dos |
| `checksum()` no sirve como métrica de divergencia | 1 ULP (**7,63 µm**) hace que difiera en **115 de 300 frames** | La divergencia se publica **en metros** |
| La simulación **no es caótica** | 1 ULP inyectado no se amplifica: error constante de 7,63 µm, nunca supera 1 cm en 300 frames | Es un argumento **a favor** del lockstep, y no se puede aprovechar todavía (§6) |
| `save()` no es formato de cable | Suelo fijo de **786.444 B**; a 400 agentes es el 96,8 % del fichero | El cable se construye sobre `snapshot()` |
| `snapshot()` sí lo es | **44,4 B por entidad**, lineal | Es el cimiento del formato |
| El delta cuesta lo que la foto | diff **1,379 ms** contra snapshot 1,476 a 20.000 agentes; ciclo completo **4,33 ms** | El delta no es gratis: cuesta casi lo mismo que la foto |
| El interés cuesta **por cliente** | **45,6 µs/cliente/tick** | Extrapolado: **1.000 clientes ≈ 29–46 ms/tick solo de interés**. Es el muro |
| `SpatialGrid` no tiene consulta por radio | Solo `nearest` con k=1 | Hay que escribirla, y va dentro del 47 |
| La identidad de entidad no cruza el proceso | **3 de 5** enteros colisionan denotando entidades distintas; **2 de 5** irresolubles tras dos despawns | El mapa de identidad es un subsistema, no un `dict` |

Verificado hoy contra el código: `grep -rl socket src/` da **0 ficheros**, y
`SpatialGrid` sigue exponiendo solo `nearest`. El expediente sigue vigente.

---

## 2. Lo que mido hoy, y por qué cambia el planteamiento

El 2,56× de margen se midió **antes de la Fase 12**. Corrido hoy, dos veces, con
`games.colonia 20000 --headless`:

| corrida | `sim` p50 | `sim` p99 | suelo de plataforma p50 |
|---|---|---|---|
| panel de la Fase 12 | **14,1351 ms** | 32,4838 | no publicado |
| hoy, 1ª | **21,5172 ms** | 39,1596 | **15,2566 ms** |
| hoy, 2ª | **20,2136 ms** | 29,6535 | **16,4633 ms** |

**No concluyo que la simulación se haya degradado un 50 %, y hay que decir por
qué:** el propio arnés estima el suelo de la plataforma en **15,3–16,5 ms**, o
sea que el suelo de hoy **supera lo que el panel midió como simulación entera**.
Las dos corridas van sobre una máquina que acababa de correr el CI completo;
estado térmico **no controlado y caliente**, que es justo la condición que la
Constitución §4.1 prohíbe para evaluar un absoluto.

Lo que sí concluyo, y es un requisito de diseño:

> **El presupuesto de red no se puede fijar como un número absoluto de
> milisegundos.** Entre la medida del panel y la de hoy hay **6–7 ms** de
> diferencia, más que el subsistema entero que esta fase construye. Si el diseño
> escribe «la red cabe en X ms», el veredicto lo decidirá la temperatura del
> portátil y no el motor.

**Por tanto el presupuesto de esta fase se expresa como fracción de lo que queda
del tick tras la simulación, medida en la misma corrida y pareada** — que es lo
que la Constitución §4.2 ya exige para todo overhead y que aquí pasa de norma
metodológica a forma del criterio.

El primer trabajo de la fase, antes que ningún subsistema, es **una corrida fría
declarada** que fije `sim` p50 sobre esta máquina. Sin ella, todo lo demás mide
la plataforma.

---

## 3. La arquitectura, y la decisión que no se puede tomar todavía

**Replicación por estado, servidor autoritativo.** No lockstep determinista.

Y esto es incómodo, porque la evidencia apunta al revés: el panel midió que la
simulación **no es caótica** —1 ULP inyectado da un error constante de 7,63 µm
que en 300 frames nunca supera el centímetro—, y eso es exactamente la propiedad
que hace viable el lockstep, que a su vez es lo que hace baratos los MMO de miles
de entidades.

No se toma esa vía por una razón material declarada: **el determinismo entre
máquinas no se puede medir con una sola máquina.** M1 se retiró de la Fase 11 por
esto mismo. Comprobar que dos CPU distintas, dos SO y dos versiones de numpy
producen la misma simulación exige **una segunda máquina como recurso
declarado**, y no la hay.

| | |
|---|---|
| **Supuesto no medido** | La replicación por estado es el camino correcto |
| **Lo que lo derribaría** | Una segunda máquina disponible + M1 reescrito con divergencia **en metros** dando < 1 cm a 300 frames |
| **Coste de equivocarse** | Alto pero acotado: el servidor autoritativo y el mapa de identidad sirven igual en las dos arquitecturas. Lo que se tiraría es el delta (48) y parte de la predicción (49) |

Se declara así y no se disimula. Si aparece la segunda máquina durante la fase,
**se mide antes de escribir el 48**.

---

## 4. Los subsistemas

| # | Subsistema | Capa | Qué es |
|---|---|---|---|
| **45** | Servidor autoritativo y bucle de tick | L3 | El tick a 20 Hz, desacoplado del frame. Un mundo, N clientes, sin render |
| **45b** | **Mapa de identidad red↔local** | L2 | `NetId` estable que sobrevive a despawn y reciclado de índice. **No estaba contado en el roadmap** |
| **46** | Transporte | **L0 + L2** | El socket es frontera de L0 (hallazgo B8); el protocolo —secuencia, fiabilidad selectiva, fragmentación— es L2 |
| **47** | Interés por cliente | L2 | Qué entidades ve cada cliente. **Incluye la consulta por radio de `SpatialGrid`, que no existe** |
| **48** | Replicación delta | L2 | Formato de cable sobre `snapshot()`, diff contra la última foto reconocida por cliente |
| **49** | Predicción y reconciliación | L2 | El cliente simula por delante y corrige cuando llega la verdad |
| **50** | Streaming de zona | L2/L3 | Cargar y descargar mundo según dónde estén los clientes |

**Fronteras de capa (obligatorio, hallazgo B8 de la Fase 12):** `test_layering.py`
nombra los paquetes **uno a uno**, así que un paquete nuevo sin su `_CHECK_*` no
dispara ningún test. `_CHECK_NET` entra **en el mismo commit** que
`engine.net`, y `socket` se declara como **cuarta frontera de L0** junto a
`wgpu`, `glfw` y el sistema de ficheros.

---

## 5. Dependencias y unidades

```
45b (identidad) ──> 45, 47, 48        # sin identidad estable no se replica nada
46 (transporte) ──> 45
47 (interés) ──> amplía SpatialGrid ──> 48
48 (delta) ──> 49
45 + 46 + 48 ──> 50
```

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1 — cimientos** | 45b, 46, 45 | La última. Sin esto no hay fase |
| **U2 — replicación** | 47, 48 | Segunda |
| **U3 — jugabilidad en red** | 49, 50 | **Primera** |

**U3 es la primera candidata a recorte** por la misma razón que U3 lo fue en la
Fase 12: la predicción exige que el cliente pueda simular un subconjunto del
mundo por su cuenta, y eso arrastra decisiones sobre qué sistemas son
reproducibles fuera del servidor que **no están tomadas**. Si el recorte cae, la
fase entrega un cliente que **observa** y no uno que predice, que sigue siendo un
juego online jugable en un MMO de baja latencia.

---

## 6. La escala, y cómo se decide

**El objetivo no es «soportar 1.000 clientes». El objetivo es encontrar el techo
y publicarlo**, igual que hizo el barrido M1 de la Fase 11 — que llegó a 32.000
entidades sin encontrarlo.

La extrapolación del panel dice dónde está el muro: **45,6 µs/cliente/tick de
interés** son 29–46 ms/tick a 1.000 clientes, o sea el tick entero. Así que:

| Escala | Estado |
|---|---|
| **50 clientes** | **Medido por el panel dentro de presupuesto** (los 19,52 ms incluyen 50) |
| 200 clientes | Extrapolado: ~9 ms solo de interés. Plausible, sin medir |
| 1.000 clientes | Extrapolado: **29–46 ms solo de interés**. El muro |

El criterio de escala de esta fase es un **barrido** que sube clientes hasta
romper el tick, con el número publicado y la partida que lo rompe identificada.
Prometer 1.000 sin medirlo sería exactamente el error de la «escala autoimpuesta
por una cita invertida» que el panel de la Fase 11 rechazó.

**El techo de la Constitución §4, ratificado al abrir esta fase.** Decía
**~5.000 entidades activas** desde la Fase 6b, cuando todo era Python y
`asignar_objetivos` era el 56 % del frame; el barrido M1 llegó a **32.000 con el
frame al 18,7 % del presupuesto y no encontró el techo**. El director ratificó la
enmienda antes de que este documento fuera al panel, así que la escala de la fase
se apoya en **≥ 32.000 medido** y no en una cita invertida.

El «~5.000» **no se borró**: se acotó a lógica por-entidad **en bucle de Python
no vectorizado**, que es lo que aquella medida cubría y para lo que sigue siendo
cierto. Importa aquí porque el bucle de interés por cliente es exactamente ese
patrón, y por tanto **el techo que le aplica es el viejo, no el nuevo**.

---

## 7. Criterios de salida

Cada uno con umbral, sabotaje declarado y **estado de la evidencia**. Los
marcados «sin medir» son deuda que el panel tiene que cerrar o derribar: un
umbral sin número detrás no arbitra nada, y esta fase ya sabe lo que cuesta
descubrirlo tarde.

**C1 — El mundo cruza el proceso sin perder identidad.** Un cliente que se
conecta, ve 10.000 entidades, sufre **200 despawn y 200 spawn**, y sigue
denotando cada entidad viva con el mismo `NetId`: **0 colisiones y 0
irresolubles** en 300 ticks.
*Sabotaje*: usar el entero de entidad del ECS como identidad de red.
**Medido por el panel: 3 de 5 colisionan, 2 de 5 irresolubles tras dos
despawns.** El sabotaje separa desde el primer día.

**C2 — El formato de cable es lineal y no lleva lastre.** Los bytes por entidad
del paquete de estado completo se mantienen **≤ 60 B** a 1.000, 10.000 y 20.000
entidades, y el **suelo fijo del paquete vacío ≤ 1 KiB**.
*Sabotaje*: usar `save()`. **Medido: suelo de 786.444 B, el 96,8 % del fichero a
400 agentes.**
*Base*: `snapshot()` da 44,4 B/entidad, lineal. El margen a 60 es el que paga la
cabecera de red.

**C3 — El delta paga lo que promete.** Con el **≤ 10 % de las entidades
cambiando** entre ticks, el paquete delta pesa **≤ 25 %** del paquete completo.
*Sabotaje*: mandar el estado completo cada tick.
*⚠ Sin medir, y es el criterio más frágil de la lista*: el panel de la Fase 12
derribó el C16 de aquella fase por esto mismo — **en la colonia se mueve el ~100 %
de las entidades y el delta pesa el 66 %**. El «10 % cambiando» **no es el caso de
la colonia**, así que el criterio necesita una escena declarada donde de verdad
se mueva poco, o no arbitra. **El panel tiene que fijar esa escena o derribar el
criterio.**

**C4 — El ciclo de red cabe en lo que queda del tick.** `snapshot + diff +
interés + serialización` ≤ **35 %** de `tick − sim`, medido **pareado en el mismo
proceso** y con `sim` de la misma corrida, a 20.000 entidades y 50 clientes.
*Sabotaje*: recalcular el interés de todos los clientes cada tick sin caché.
*Por qué en fracción y no en milisegundos*: §2. Entre dos corridas del mismo
código hay 6–7 ms de diferencia térmica, más que el subsistema que se mide.
*Base*: el panel midió el ciclo completo en **4,33 ms** y el interés en 45,6
µs/cliente.

**C5 — El interés no manda lo que no se ve.** Un cliente en el extremo del mapa
recibe **0 entidades** fuera de su radio declarado, y **todas** las de dentro.
*Sabotaje*: radio infinito (mandar el mundo entero).
*Control obligatorio*: que el cliente reciba **algo**. Un interés que no manda
nada pasa la primera mitad perfectamente, y es el mismo modo de fallo que dejó
C6 de la Fase 12 aprobando una sombra que apagaba todo.

**C6 — El transporte sobrevive a una red mala.** Con **5 % de pérdida y 100 ms de
latencia simulados**, el cliente reconstruye el estado sin divergencia
permanente: la **divergencia posicional en metros** vuelve a **0** en ≤ 3 ticks
tras cada pérdida.
*Sabotaje*: UDP sin capa de fiabilidad para el estado que la necesita.
*Estadístico*: **metros, no checksum**. El panel midió que 1 ULP (7,63 µm) hace
diferir el checksum en 115 de 300 frames — un oráculo que dice «distinto» cuando
la diferencia es de micras no arbitra nada.

**C7 — El techo de clientes está publicado.** Barrido de clientes hasta que el
tick de 20 Hz se rompe, con el número, la partida que lo rompe (interés,
serialización o envío) y la dispersión publicados.
*No tiene sabotaje porque no es una puerta: es una medición*, como M1 en la
Fase 11. Lo que sí tiene es la obligación de decir **qué** se rompió, no solo
cuándo.

**C8 — La frontera de red declara su capa.** `engine.net` (L2) no importa
`wgpu`, `glfw`, `engine.rhi`, `engine.render`, `engine.runtime` ni
`engine.platform`; el socket vive detrás de la frontera L0. Verificado en
**subproceso limpio**, en el mismo commit que el paquete.
*Sabotaje*: un `import socket` en `engine.net` fuera de la frontera.

**Deferidos a la Fase 14, declarados**: predicción con reconciliación medida
(C9) y streaming de zona sin costura (C10) — sus criterios se escriben si U3
sobrevive al recorte, y no antes.

---

## 8. Riesgos declarados

| Riesgo | Estado | Mitigación |
|---|---|---|
| **El interés es el muro y es lineal en clientes** | Medido: 45,6 µs/cliente/tick | C7 lo publica en vez de esquivarlo. Si el techo sale bajo, la mitigación es interés incremental por zona, y se decide con el número |
| **C3 puede no arbitrar** | Sabido antes de escribirlo | El panel fija la escena declarada o derriba el criterio. **No se implementa el 48 antes de eso** |
| **El determinismo entre máquinas no se puede medir** | Declarado, §3 | Se asume replicación por estado y se dice que es supuesto |
| **El presupuesto absoluto lo decide la temperatura** | Medido hoy: 6–7 ms de deriva entre corridas | Todo criterio temporal va en fracción y pareado. Corrida fría declarada antes de nada |
| **La §4 de la Constitución cita un techo falso** | Pendiente del director desde la Fase 11 | Ratificar la enmienda **antes** del panel |
| **`asyncio` está prohibido en el frame loop** | Constitución §3 | El transporte vive en el IOThread con `TaskGroup`, como assets. No es una excepción nueva |

---

## 9. Lo que queda fuera, dicho

- **Matchmaking, lobbies y cuentas.** No es motor.
- **Cifrado y anti-trampas.** El servidor es autoritativo, que es la mitad
  estructural del problema; la otra mitad es producto.
- **NAT traversal.** Se asume servidor con IP alcanzable.
- **El subsistema 44 (física con altura) y los 17 hallazgos de revisión de la
  Fase 12.** Siguen abiertos y **no entran aquí**: la red es el objetivo de la
  fase y no se diluye. Su expediente está en
  [fase12-informe.md](../fase12-informe.md) §3 y §5, listo para retomarse sin
  volver a medir.
