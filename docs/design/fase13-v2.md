# Fase 13 — La red (diseño v2, enmendado por el panel)

**La v1 no era implementable: 23 bloqueantes y seis de ocho criterios que no
arbitraban.** Este documento los corrige. Panel: siete jueces, 53 hallazgos, 50
con número ejecutado. Acta en [fase13-v1-panel.md](fase13-v1-panel.md).

Objetivo del director, sin cambios: **juegos online, MMO.** Lo que cambia es qué
cabe en esta fase y qué se puede verificar, y las dos cosas cambian **por
evidencia medida**, no por rebaja de ambición.

---

## 1. Qué corrigió el panel

| # | Bloqueante | El número que lo demuestra |
|---|---|---|
| **P1** | **Seis criterios de ocho no arbitran** (C1, C3, C4, C5, C6, C8) | Cada uno con su número en §7. C1: el sabotaje da 0 colisiones, **exactamente el umbral**. C3: la premisa «≤10 % cambiando» es falsa — cambia el **71,7 %** |
| **P2** | **C8 es inimplementable en las dos lecturas** | `import asyncio` mete `socket` en `sys.modules`, y el §8 de la v1 exigía asyncio. Sin `socket` en la lista pasa el sabotaje; con él falla el camino correcto. **Ya pasa hoy** vía `assets/iothread.py` |
| **P3** | **La simulación SÍ es caótica** | Con `colisionar`: 1 ULP → **74,79 m** en 300 ticks a 20 Hz, ritmo **1,048×/tick**. Sin física: **4,96e−05 m**. La medida heredada de 7,63 µm se tomó **sin el sistema que amplifica** |
| **P4** | **La simulación depende del ORDEN DE FILA** y el ECS borra con swap-remove | Misma escena, filas permutadas: **45,47 m**, 1.887 de 2.000 agentes, `almacenado` 126 contra 141. Persiste sin física (43,11 m) y sin IA (46,47 m) |
| **P5** | **El estado que el servidor replicaría no es la partida** | ECS bit a bit idéntico, scratch fresco: **0,700023 m**, 112/400 agentes > 1 cm. **Control con scratch restaurado: 0,000000 m**, 400/400 idénticos |
| **P6** | **Un proceso no puede hostear dos `World`** | **10,849192 m**, 346 de 400 agentes afectados por el mero hecho de que exista otro mundo |
| **P7** | **El muro está mal identificado por 10–14×**: no es el interés, es el **envío**, que no estaba contado en ninguna partida | El interés a 1.000 clientes son **81–233 ms**, no 29–46. Y el envío llega a **507 MB/s** antes de que la CPU se rinda |
| **P8** | **El presupuesto en fracción de `tick − sim` es 1,83× MÁS inestable** que el absoluto que la v1 rechazaba | cv **10,6–11,5 %** contra 5,8–6,3 %, en dos corridas. El denominador es `50 − ruido`: amplifica en vez de cancelar |
| **P9** | **El radio de interés no estaba declarado**, y decide C4 y el techo de C7 | El coste por cliente se multiplica por **13** entre radio 3 y 96. Los 45,6 µs heredados solo salen a radio ~6: un cliente que ve **40 de 20.000** entidades |
| **P10** | **El margen 2,56× está caducado** | Medido pareado hoy: **1,15–1,25×**. Y en 1 de 4 corridas el **suelo de plataforma supera a `sim`** (28,23 contra 23,07 ms) |
| **P11** | **Faltan piezas contadas**: el cliente replicador, el formato de cable y el scratch por-`World` | Los siete subsistemas de la v1 eran **todos el servidor** |

Y **una afirmación falsa mía**, verificada por el panel: la v1 decía que los 17
hallazgos aplazados de la Fase 12 quedaban «listos para retomarse sin volver a
medir». **No tienen expediente.** Corregido en §10.

---

## 2. La arquitectura, ahora con la evidencia del lado correcto

**Replicación por estado, servidor autoritativo.** Sin lockstep.

La v1 tomaba esta decisión **a pesar de** la evidencia, y se disculpaba por ello:
heredaba que la simulación no era caótica —lo que abarata el lockstep— y elegía
lo contrario por no poder medir determinismo entre máquinas.

El panel invirtió el hecho. Con la física en el bucle, que es lo que la colonia
corre por omisión, **1 ULP crece a 74,79 m en 300 ticks**, a razón de 1,048× por
tick: de 1 ULP a 1 metro en 82 ticks. La medida heredada de 7,63 µm era correcta
para la configuración en que se tomó —sin `colisionar`— y se heredó como si
cubriera la escena entera.

**La evidencia apoya la replicación por estado.** Se borra el remordimiento de la
v1 y la fila del expediente que decía lo contrario.

**Y hay una segunda razón, estructural y peor que el caos** (P4): la simulación
depende del **orden de fila**, y `World._remove_from_table` borra con swap-remove,
así que cada despawn permuta filas. Un lockstep sobre esto es imposible aunque la
coma flotante fuera exacta.

Consecuencias que este documento asume, en vez de descubrirlas luego:

- **El 48 conserva su «última foto reconocida» como BYTES.** No se re-deriva
  simulando, porque una re-derivación tras un despawn da otra partida.
- **La predicción sale de la fase.** No es implementable mientras el desempate
  dependa de la fila. Es razón **medida**, no «decisiones no tomadas» (§5).

---

## 3. Los parámetros normativos de la fase

La v1 citaba «45,6 µs/cliente/tick» como si fuera una constante del motor. No lo
es: depende del radio, y el radio no estaba escrito en ninguna parte (P9).

**Todo número de escala de esta fase se publica como terna
`(entidades, densidad, radio)`.** Un techo de clientes sin esas tres cosas no es
un dato.

| Parámetro | Valor normativo | De dónde sale |
|---|---|---|
| Entidades | **20.000** | La escena de la colonia, que es la única que existe |
| Densidad | **0,347 ent/m²** (20.000 en 240×240 m) | Medida |
| **Radio de interés** | **24 m** | Medido: **579 vistas/cliente**, el 2,9 % del mundo. Es el menor radio que sigue siendo jugable — a radio 6 el cliente ve 40 de 20.000 entidades, el 0,2 %, y su campo de visión es 1/40 del ancho del mapa |
| Tick del servidor | **20 Hz** (50 ms) | — |
| Clientes de referencia | **50** | El único punto que el expediente midió dentro de presupuesto |

**El coste del interés a esos parámetros, medido, no heredado**: 171,1–210,2
µs/cliente en bucle de Python, 109,9–154,5 µs/cliente vectorizado. El 45,6 µs del
expediente **solo se reproduce a radio 6** y queda retirado.

---

## 4. Los subsistemas, recontados

La v1 declaraba siete y **eran todos el servidor**. Son **nueve** aquí, y dos
salen de la fase.

| # | Subsistema | Capa | Cambio respecto a la v1 |
|---|---|---|---|
| 45 | Servidor autoritativo y bucle de tick | L3 | Declara **un `World` por proceso** como restricción medida (P6) |
| 45b | Mapa de identidad red↔local (`NetId`) | L2 | — |
| **45c** | **Scratch replicable y por-`World`** | L2 | **NUEVO (P5, P6)**: hoy el scratch es de módulo y queda fuera de `snapshot()`. Sin esto la replicación no replica la partida, y no estaba contado en ningún subsistema |
| 46 | Transporte: frontera de socket + protocolo | **L0 + L2** | El **envío** pasa a ser partida propia del presupuesto (P7) |
| 47 | Interés por cliente | L2 | Incluye la consulta por radio de `SpatialGrid`. El panel midió que **sí cabe** dentro del 47 |
| 48 | Replicación delta | L2 | Su «última foto» se conserva como **bytes** y no se re-deriva (§2) |
| **48b** | **Formato de cable** | L2 | **NUEVO (P11)**: era un inciso del 48 y es pieza propia. `snapshot()` tiene un suelo fijo de **319.200 B** que el cable no puede heredar |
| **49** | **Cliente replicador** | L2/L3 | **NUEVO (P11)**: sin cliente no hay nada que verificar de extremo a extremo. **Ocupa el número que tenía la predicción** |
| — | Fronteras de capa de la fase | — | `_CHECK_NET` **y** la comprobación por AST del §7/C8 |

**Fuera de la fase, con razón medida:**

| Pieza | Por qué sale |
|---|---|
| **Predicción y reconciliación** (era el 49) | No es implementable mientras el desempate dependa del orden de fila: **45,47 m** de divergencia permutando filas (P4). Exige eliminar la dependencia desempatando por `NetId`, que toca `games.colonia` y no es trabajo de red |
| **Streaming de zona** (era el 50) | Un proceso no puede hostear dos `World`: **10,85 m** de corrupción cruzada (P6). El 45c abre la puerta; el 50 se decide **después**, con el 45c medido |

Salen como salió el 44 en la Fase 12: **antes de empezar y con el número
delante**, no a mitad de implementación.

---

## 5. Dependencias y unidades

```
45b (NetId) ──> 45, 47, 48
45c (scratch por-World) ──> 48b, y desbloquea el futuro 50
46 (transporte) ──> 45
47 (interés) ──> amplía SpatialGrid ──> 48
48b (formato) ──> 48 ──> 49 (cliente)
```

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1 — cimientos** | 45b, 45c, 46, 45 | La última. Sin esto no hay fase |
| **U2 — replicación** | 48b, 47, 48 | Segunda |
| **U3 — extremo a extremo** | 49 | **Primera** |

**Predicción falsable:** si el techo de clientes de C7 sale por debajo de **50** a
los parámetros normativos del §3, U3 cae y la fase entrega un servidor que
replica pero sin cliente que lo consuma. El panel ya midió que el tick se rompe
entre **179 y 681 clientes**, y **entre 38 y 192 bajo el criterio de coste**: el
límite inferior de esa banda está por debajo de 50, así que la predicción no es
retórica.

---

## 6. El presupuesto, reformulado

La v1 identificó bien el problema —la deriva térmica supera al subsistema que se
mide— y propuso la peor de las tres soluciones disponibles. Medido por el panel,
pareado en el mismo proceso, alternando muestra a muestra:

| formulación | cv | max/min |
|---|---|---|
| absoluta, en ms | 5,8–6,3 % | 1,19–1,22× |
| **`red/sim`, cociente pareado** | **1,7–3,4 %** | **1,05–1,10×** |
| `red/(tick − sim)` — **la de la v1** | 10,6–11,5 % | 1,38–1,46× |

**El presupuesto de red se expresa como `red/sim`**, que es además la forma que la
Constitución §4.2 ya prescribe para todo overhead: dos magnitudes que covarían con
la máquina, medidas en el mismo proceso. La lectura «cabe en el tick» se publica
**al lado y como informativa**, nunca como puerta.

**Las partidas del ciclo de red**, ahora completas — la v1 dejaba fuera la más
cara:

| partida | estado |
|---|---|
| `snapshot` | Medido: **1,33–1,77×** lo que decía la v1 |
| `diff` | Heredado, a re-medir |
| `interés` | Medido, §3 |
| serialización | Medido |
| **envío** | **NUEVO. Es la partida más cara** y no estaba contada (P7) |

**El margen 2,56× queda retirado** por caducado: medido pareado hoy da **1,15–1,25×**.
Y con él, una advertencia que el documento tiene que llevar escrita: en 1 de 4
corridas el suelo de plataforma que el propio arnés estima **supera a `sim`**
(28,23 contra 23,07 ms). Cuando eso pasa, `sim` **no es una magnitud publicable en
absoluto en esta máquina**, y todo criterio que la use queda condicionado a ese
hecho.

---

## 7. Criterios de salida, reescritos

Los seis que el panel derribó llevan aquí su enunciado nuevo **y el número con el
que se derribó el anterior**.

**C1 — La identidad sobrevive al reciclado y al cruce de proceso.** Servidor y
cliente en **procesos distintos**; el cliente reconstruye su `World` y sus enteros
locales no son los del servidor. Tras 300 ticks con 200 despawn + 200 spawn por
tick: dado un `NetId` cualquiera visto por el cliente, el servidor responde
inequívocamente **VIVO / RETIRADO / NUNCA_EMITIDO**, y **ningún `NetId` retirado
se reemite**.
*Sabotaje*: el **índice crudo de 32 bits** (`entity & 0xFFFFFFFF`). **Medido:
60.000 reciclados y 60.000 colisiones.**
*Por qué cambió*: el sabotaje anterior era «el entero de entidad del ECS», que
`EntityAllocator` **jamás recicla** —generación saturante, el slot se retira—, así
que daba **0 colisiones: exactamente el umbral que el criterio exige**. Tres
jueces lo ejecutaron por separado. Y «irresoluble» no estaba definido de forma que
el camino correcto no lo cumpliera también: cualquier esquema que no recicle
acumula 60.000 identificadores muertos en 300 ticks.

**C2 — El cable es lineal y no hereda el lastre de `snapshot()`.** Bytes por
**entidad replicada** (denominador declarado) ≤ **60 B** a 1.000, 10.000 y 20.000
entidades, y **suelo fijo del paquete vacío ≤ 1 KiB**.
*Sabotaje*: mandar `snapshot()` serializado tal cual.
**Medido: `snapshot()` tiene un suelo fijo de 319.200 B**, 312× el umbral. El
sabotaje de la v1 (`save()`) no servía: aprueba los dos umbrales si el banco no
importa `games.colonia` — 48 B de suelo y 20,0 B/entidad.
*Margen real*: 28,4 B/entidad medidos + 4 B de `NetId` dejan **11 B** de cabecera,
no los 15,6 que la v1 suponía.

**C3 — El delta pesa menos que la foto, en la escena que existe.** En la colonia a
20 Hz y 20.000 agentes, el paquete delta contra la última foto reconocida por
cliente pesa **≤ 85 %** del paquete completo.
*Sabotaje*: mandar el completo cada tick → **100 %**.
*Separación declarada: 1,07×, y es floja.* Se dice en voz alta.
*Por qué cambió*: la v1 pedía «≤25 % con el ≤10 % de las entidades cambiando». **En
la colonia cambia el 71,7 % y el delta pesa el 93,1 %**, así que la premisa nunca
se cumple y el criterio no se podía ejecutar ni a favor ni en contra. Para que el
delta bajara al 25 % haría falta que cambiara el **≤21,9 %**, 3,3 veces menos de
lo que cambia. Un criterio flojo y honesto arbitra; uno estricto sobre una escena
inexistente, no.

**C4 — El coste de red es una fracción de la simulación.** `snapshot + diff +
interés + serialización + envío` ≤ **0,35 × `sim`**, medido **pareado red-ON /
red-OFF en el mismo proceso**, alternando muestra a muestra e invirtiendo el orden
intra-par, a los parámetros normativos del §3.
*Sabotaje*: recalcular el interés de todos los clientes cada tick sin caché.
*Por qué cambió*: la forma en fracción de `tick − sim` de la v1 **importa la deriva
entera por el denominador**: mismo numerador al 0,06 %, veredicto **0,241 contra
0,286** entre dos corridas del mismo código. Y el punto de empate caía en
`sim = 31,80 ms`, o sea que con la máquina caliente **C4 lo suspendía una red que
costara CERO**.
*Regla de publicabilidad*: si el veredicto cambia entre las colas p10 y p90 de
`sim` de la corrida, se emite **sin veredicto** con el motivo — la misma regla que
el arnés ya implementa en `games/colonia/__main__.py:139`.

**C5 — El interés no manda lo que no se ve, ni deja de mandar lo que sí.** Con el
radio normativo de **24 m** declarado: el cliente recibe **0** entidades fuera del
radio y **todas** las de dentro, y el número de vistas está dentro del **±5 %** de
las **579** que la terna del §3 predice.
*Sabotaje*: radio infinito (mandar el mundo entero) **y** mandar solo el vecino
más próximo.
*Por qué cambió*: sin radio declarado el criterio no era ejecutable, y **a radio
pequeño el cliente del extremo ve UNA entidad**, así que el sabotaje de mandar
solo el vecino más próximo pasaba **60/60**.

**C6 — El transporte recupera, alineado en el tiempo.** Dos partes:
(a) el estado del cliente en el tick T contra el estado del servidor **en el tick
T** —no contra el actual— con error máximo **≤ 1e−3 m**;
(b) con **20 % de pérdida** simulada, no 5 %.
*Sabotaje*: delta contra la última foto **enviada** en vez de la **reconocida**,
que sí acumula error tras una pérdida.
*Por qué cambió*: con 5 % iid, la probabilidad de que exista siquiera una racha de
más de 3 pérdidas en 300 ticks es **0,002** — el umbral «≤3 ticks» lo concedía la
estadística, y el sabotaje de la v1 («UDP sin fiabilidad») pasaba el **99,8 %** de
las veces. Al 20 % la probabilidad sube a ~0,8 y el banco decide en una corrida.
Y «vuelve a 0» era inalcanzable contra el estado actual: a 100 ms el cliente va 2
ticks por detrás y los agentes se mueven **0,294 m/tick**.
*Se publica la potencia del test junto al umbral.*

**C7 — El techo de clientes está publicado como terna.** Barrido hasta romper el
tick de 20 Hz, publicando `(entidades, densidad, radio)`, **qué partida se rompe**
—interés, serialización o envío—, la dispersión y el estado térmico.
*No es una puerta: es una medición*, como M1 en la Fase 11.
*Condición nueva*: el techo **varía 1,52× solo con el estado térmico**, así que se
publica la banda de al menos tres corridas, no un número.
*Referencia del panel, ya medida*: el tick se rompe entre **179 y 681 clientes**, y
bajo el criterio de coste entre **38 y 192**.

**C8 — La frontera de red se verifica por USO, no por import.** Dos mitades:
(a) `_CHECK_NET` con la lista enumerada de siempre para `wgpu`, `glfw`,
`engine.rhi`, `engine.render`, `engine.runtime` y `engine.platform`;
(b) **por AST y no por regex** (Constitución §5b): ningún módulo de `engine.net`
fuera del módulo de frontera declarado contiene una llamada a
`socket.socket` / `bind` / `connect` / `sendto` / `recvfrom`.
*Sabotaje*: insertar esa llamada en un módulo L2, y el test tiene que cazarla.
*Por qué cambió*: `import asyncio` mete `socket` en `sys.modules`, y el diseño
exige asyncio. **Sin `socket` en la lista el sabotaje pasa; con él, el camino
correcto falla.** No existe lista que separe, y ya ocurre hoy vía
`assets/iothread.py`. Se retira además la afirmación de que `socket` es «cuarta
frontera de L0» al estilo de `wgpu`: es stdlib arrastrada por una dependencia ya
permitida.

**C9 — La unidad de replicación es la partida, no el `World`.** *Criterio nuevo,
del hallazgo P5.* Un cliente que recibe `World + scratch declarado + contador de
frames` reproduce el estado del servidor con divergencia **0,000 m** a 60 frames.
*Sabotaje*: replicar solo `snapshot()`.
**Medido: sabotaje 0,700023 m máximo, 112 de 400 agentes > 1 cm; control con
scratch restaurado 0,000000 m, 400/400 idénticos.** Separación infinita, y el
control descarta el confundidor obvio (el contador de frames por sí solo da
0,000000 m).
*Por qué existe*: ningún criterio de la v1 podía verlo. C6 mide divergencia
posicional, y bajo replicación por estado el servidor pisa `Pos` cada tick, así
que la divergencia vive en el estado de **decisión** —destinos, elegidos, turno
del `SliceScheduler`— que solo se manifiesta en las piezas que ahora salen de la
fase.

**C10 — El ancho de banda está acotado.** *Criterio nuevo, del hallazgo ESC-6.*
A los parámetros normativos del §3 y con 50 clientes, el caudal de salida se
mantiene **≤ 10 MB/s**.
*Sabotaje*: sin interés (mandar el mundo a todos).
**Medido sin acotar: 507 MB/s** antes de que la CPU se rinda. Ningún criterio de
la v1 miraba los bytes que salen.

---

## 8. Riesgos declarados

| Riesgo | Estado | Mitigación |
|---|---|---|
| **El envío es el muro y no está medido por partidas** | Medido en agregado: 507 MB/s | C10 lo acota y C7 dice cuál se rompe |
| **`sim` puede no ser publicable en esta máquina** | Medido: en 1 de 4 corridas el suelo supera a `sim` | C4 lleva regla de publicabilidad por colas; si no hay veredicto, se dice |
| **C3 tiene separación 1,07×** | Declarado en su enunciado | Es lo que la única escena existente permite. Un criterio flojo y honesto arbitra |
| **El determinismo entre máquinas sigue sin poder medirse** | Sin cambios | Ya no importa para la decisión: P3 y P4 la resuelven desde dentro de una máquina |
| **El 45c toca `engine.serial.scratch`, que es código vivo** | Nuevo trabajo, contado | Va en U1 y no al final. La Fase 12 enseñó lo que cuesta descubrir a mitad que una pieza no estaba contada |
| **Nueve subsistemas sobre un motor con 0 líneas de red** | El panel lo señaló | U3 es una sola pieza y cae primera; la predicción falsable del §5 tiene número |

---

## 9. Lo que queda fuera, dicho

- **Predicción y streaming**, con su razón medida (§4).
- **Matchmaking, lobbies y cuentas.** No es motor.
- **Cifrado y anti-trampas.** El servidor autoritativo es la mitad estructural;
  la otra mitad es producto.
- **NAT traversal.** Se asume servidor con IP alcanzable.
- **Eliminar la dependencia del orden de fila** desempatando por `NetId`. Toca
  `games.colonia`, no `engine.net`. Queda declarado como **prerrequisito de la
  predicción**, no como deuda difusa.

---

## 10. El estado que esta fase hereda, corregido

La v1 decía que el subsistema 44 y los 17 hallazgos de revisión de la Fase 12
quedaban «listos para retomarse sin volver a medir». **El panel comprobó que es
falso: los 17 hallazgos no tienen expediente escrito.** Lo que existe es el
recuento por gravedad —2 graves, 10 medios, 5 leves— y la afirmación, verificada
entonces, de que ninguno falsea criterios ni corrompe estado.

Se corrige aquí y se declara como deuda de la Fase 12 que esta fase **no** asume:
retomarlos exigirá volver a levantarlos, y ese coste no está contado en ningún
sitio.
