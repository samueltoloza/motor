# Fase 13 — Revisión adversarial: informe de síntesis

> Documento de síntesis. No emite juicios nuevos: ordena los 45 hallazgos de la primera tanda y los 26 veredictos de refutación ejecutada.

---

## 1. Veredicto y recuento

**La Fase 13 no está cerrada: seis corruptores sobrevivieron a la refutación ejecutada, dos de ellos matan el tick del servidor desde un cliente cualquiera, y cinco de los diez criterios que la fase publica en verde (C2, C3, C5, C6, C8) resultan no arbitrar el subsistema que dicen juzgar.**

### Recuento global

| Tanda | Hallazgos | Pasaron por refutador | Confirmados | Refutados |
|---|---|---|---|---|
| Corruptores y graves | 26 | 26 (100 %) | 24 | 2 |
| Medios | 14 | 0 | — | **no refutados** |
| Leves | 5 | 0 | — | **no refutados** |
| **Total** | **45** | **26 (57,8 %)** | **24** | **2** |

### Recuento por gravedad, antes y después de la refutación

| Gravedad | Declarada en la 1.ª tanda | Tras refutación | Movimiento |
|---|---|---|---|
| Corruptor | 5 | **6** | +2 subidos (FAL-2, CABLE-4), −1 bajado (LAZO-1) |
| Grave | 21 | **10** | −8 bajados a medio, −2 refutados, +1 recibido de corruptor |
| Medio | 14 (no refutados) | 14 + **8 bajados** = 22 | los 8 bajados sí están refutados; los 14 originales no |
| Leve | 5 (no refutados) | 5 + **1** (INT-2, refutado) = 6 | |
| Refutados | — | **2** (FAL-3, INT-2) | |

**Los 19 medios y leves de la primera tanda NO pasaron por refutador.** Se publican en la sección 6 marcados como hipótesis con número ejecutado por su autor, pero sin adversario que intentara tumbarlos. No tienen el mismo estatus que lo anterior y no deben leerse como si lo tuvieran.

---

## 2. Los corruptores que sobrevivieron

Seis. Ordenados por lo que cuesta que ocurran.

### NET-1 — El reensamblador entrega mensajes Frankenstein cuando dos comparten `fragment_id` y conteo

`Reassembler.push` solo defiende la colisión de `fragment_id` cuando el número de fragmentos **difiere**. Con el mismo conteo —el caso normal, porque fotos consecutivas pesan parecido— los trozos del mensaje viejo rellenan los huecos del nuevo, `len(pieces) == count` se cumple y el mensaje sale entero y falso, sin excepción y con `dropped` en 0.

**El número:** el refutador intentó tumbarlo por alcance y el intento **agrandó el hallazgo**. Con enlace malo la entrada vieja se desaloja sola (pérdida 0,20 → 0 corruptos). Con enlace **bueno** no hay desalojo, las entradas incompletas se quedan como minas (hasta 63 pendientes) y cada una corrompe un mensaje en cada vuelta del `fid` u16:

```
nfrag=3  pérdida 0,00005 -> 285 corruptos | 0,0001 -> 469 | 0,0002 -> 380
nfrag=5  pérdida 0,00005 -> 519           | 0,0001 -> 478
```
469 mensajes corruptos por 1,2 M fragmentados a 1e-4 de pérdida: uno cada ~2.560, o **uno cada dos minutos a 20 Hz**. El régimen peligroso es la buena conexión.

**Qué hay que cambiar:** la identidad de un mensaje fragmentado no puede ser solo el `fragment_id`. Llevar la secuencia del primer fragmento (o una época) en el bloque FRAGMENT y descartar la entrada cuando no case; o caducar entradas por tick, que es lo que el docstring ya promete y no existe. Y un test que meta dos mensajes con el **mismo fid y el mismo conteo** — hoy `test_el_reensamblador_no_crece_sin_techo` usa `fragment_id` distinto en cada vuelta, así que el mutante `elif False` (borrar la única defensa) sobrevive a todo el banco.

### NET-3 — Reordenación y duplicación retroceden el mundo, y una foto duplicada mata al cliente

`server._on_datagram` asigna `session.last_message` sin condición; `client._apply` escribe columnas sin mirar `packet.tick` ni `header.sequence`. La cabecera ya trae con qué rechazarlo y los dos consumidores la tiran.

**El número:** el refutador confirmó el mecanismo (acked_tick 10 → 12 → **11**; cliente en x=10,0 con el servidor en 20,0, `unusable=0`) y encontró **media atenuante y una agravante**. La atenuante: el lazo se cura — 60 entidades, 40 ticks, inyección en el 20, error final 0,0000 m en los tres modos; el precio es una foto completa de más. La agravante, que lo mantiene en corruptor: una **foto completa vieja duplicada retira los NetId de todo lo nacido después**, y al tick siguiente `adopt` lanza `ValueError: NetId 6 esta retirado` desde dentro de `link.pump`, que en el lazo real sube por `Server.step_once`. Un solo datagrama duplicado —comportamiento legal de UDP— mata al cliente y al tick del servidor.

**Qué hay que cambiar:** descartar en ambos extremos lo que no sea más nuevo (`sequence_newer`, o comparar `packet.tick` con `last_applied_tick`), contando los descartes. Y meter `LocalLink(latency_ticks=…, reorder=True)` en al menos un test del lazo: `grep -rn reorder tests/` sigue dando **vacío**.

### LAZO-2 — C6 no transfiere al lazo real: la fragmentación multiplica la pérdida

C6 publica «242 de 300 aplicados con 20 % de pérdida», medido sobre un contador escalar y dos `Connection` a pelo — **un datagrama por tick**. En el lazo real el paquete fragmenta y `Reassembler` no pide retransmisión: perder un trozo pierde el mensaje entero.

**El número:** el refutador lo corrió a la **población normativa que C5 declara** (618 vistas por cliente), no a los tamaños arbitrarios del juez. 10.522 B/paquete = 9 fragmentos, y la tasa aplicada cae al **10,0–14,3 %** en tres semillas contra el 81 % que C6 publica. La teoría cuadra: (1−0,2)⁹ = 13,4 %. A 1 fragmento sale 79,7–80,3 %, que es exactamente el número de C6: **el separador entre banco y producto es la fragmentación, nada más**. A 1.200 entidades (18 fragmentos) el cliente aplica **0 de 101** en ambas semillas y la sesión muere en el tick 100 sin poder reconectar (`sesiones=0`, 200 ticks hablándole a nadie). `unusable` = 0 en las doce corridas.

**Qué hay que cambiar:** C6 se ejecuta sobre `Server`+`Client` con un paquete que fragmente, y se publica la tasa por número de fragmentos. En producto: reensamblado con plazo y NACK por trozo, o foto completa forzada tras N ticks sin acuse; y latido del cliente para no morir por plazo.

### LAZO-3 — `_apply` no es «todo o nada», y el fallo del cliente mata el tick del servidor

El docstring dice literalmente «Todo o nada». No hay try, ni transacción, ni rollback.

**El número:** reproducido al entero. Con `write` lanzando a mitad del primer paquete: **60 filas creadas y 60 NetId adoptados**, `stats.spawned=60`, `applied=0`, `unusable=0`, `last_applied_tick=None`. Sesenta entidades comprometidas de un paquete que el cliente declara no aplicado, y el contador que el docstring vende como delator se queda a cero. La excepción atraviesa `LocalLink.pump` y mata `Server.step_once`.

**Lo que el refutador SÍ tumbó, y hay que decirlo:** el hallazgo afirmaba que se pierden los datagramas restantes «incluidos los de otros clientes». **Falso.** `pump` itera cola por cola y solo vacía la del destino en curso; el segundo cliente recibe sus 60 filas en el pump siguiente. Lo que sí se pierde en silencio son los datagramas restantes **de la misma dirección** (2 de 4 medidos), y `stats.delivered` no cuenta ni los entregados antes de la excepción. El alcance es un cliente, no la tanda.

**Qué hay que cambiar:** o `_apply` se hace atómico de verdad (calcular altas/bajas/escrituras en local y tocar mundo y registro detrás de un único punto de fallo), o se borra la frase del docstring. `_on_datagram` debe capturar alrededor de `_apply` y contar en `unusable`. `LocalLink.pump` debe aislar cada `deliver`.

### FAL-2 — Una entidad que sale del interés y vuelve a entrar mata al cliente y al tick del servidor · **SUBIDO de grave a corruptor**

El 48 retira el NetId al salir del interés; el 45b prohíbe readoptar un retirado para siempre. Volver a entrar en el radio —que es *exactamente el ahorro que el 47 y el 48 declaran como su razón de ser*— lanza `ValueError` desde `adopt`, fuera del try de `_on_datagram`.

**El número, y por qué sube:** el refutador probó una temporización distinta esperando que el defecto no apareciera. Apareció tres ticks más tarde y destapó una **segunda cara peor**: entre el tick 2 y el 3 el cliente se queda con la entidad reentrante **ausente en silencio** (`netid10->None`, `filas=9` con las 10 en interés, `unusable=0`). Y al morir a mitad de `_apply` quedan 10 filas creadas con **1 huérfana sin una sola columna**, `applied` congelado en 5, y el servidor **sin avanzar el tick** (la excepción sale antes de `self.tick += 1`). Estado corrompido en los dos extremos + contadores mudos + tick muerto, jugando normal.

**Qué hay que cambiar:** separar «retirado por muerte» de «fuera de mi interés» — la baja por interés no puede retirar el NetId en el registro del cliente, solo despawnear la entidad local. Y envolver `_apply` en el try, que es lo que el docstring ya promete.

### CABLE-4 — `_diff` revienta con `IndexError` cuando la base reconocida es una foto vacía · **SUBIDO de grave a corruptor**

`delta.py:174`: `known = (len(base_ids) > 0) & (base_ids[pos] == ids)`. El `&` es bit a bit, **no cortocircuita**, así que `base_ids[pos]` se evalúa siempre. El guardia está escrito para este caso exacto y no lo evita.

**El número, y por qué sube:** el refutador lo llevó al **lazo real 45+49** y la excepción no se queda en el codificador: sube por `Server.step_once` (server.py:275, `payload = self._state_for(session, self.tick)`, sin try) y **mata el tick del servidor entero, para todos los clientes**, no solo para el que provocó el caso.

```
tick 0 ok, cliente ve 0
EL TICK DEL SERVIDOR MURIO: IndexError index 0 is out of bounds for axis 0 with size 0
  File "src\engine\net\server.py", line 275, in step_once
```
El disparador es juego normal: **un cliente que en un tick no ve a nadie en su radio** —una esquina vacía del mapa—, acusa ese tick, y el delta siguiente revienta. El caso simétrico (base llena → ids vacíos) funciona: es específicamente la base vacía.

**Qué hay que cambiar:** dos líneas. `if base_ids.size == 0: known = np.zeros(len(ids), bool)` antes de indexar, o `np.isin`. Y el caso al banco: hoy la ruta está descubierta.

---

## 3. Los graves que sobrevivieron, por subsistema

### Protocolo (46)

**NET-2 — Toda la maquinaria de acuse y orden del 46 está desconectada del producto.** `grep -rn "was_acked|latest_acked|_absorb_acks|FLAG_ACK|sequence_newer" src/` da **solo** protocol.py y las reexportaciones de `__init__.py`: cero en client.py, server.py, delta.py, wire.py, link.py, udp.py. Ocho mutantes destructivos (secuencia ingenua, FLAG_ACK siempre puesto, `_absorb_acks` que no absorbe, `was_acked` siempre False, ack_bits corrido, ventana 1, sin magic, fragmentación al máximo) **sobreviven al banco de client+server+delta** y 7 de 8 los caza solo su propio banco. El refutador rehízo la campaña con un arnés en memoria distinto (para no caer en el falso positivo del `.pth` editable que CABLE-7 documenta) y salió lo mismo. *El 46 es infraestructura sin consumidor, y C6 mide un simulacro.*

### Lazo (45 + 49)

**LAZO-1 — Reconectar con la misma dirección deja al cliente con medio mundo, para siempre y sin error** · *bajado de corruptor a grave*. `_on_datagram` reutiliza la `Session` por dirección y con ella `last_message` (el acuse viejo del cliente muerto): el cliente nuevo recibe deltas contra una base que nunca tuvo. Medido: **30 de 60 entidades (las quietas) nunca llegan**, `unusable=0`, `applied=40/40`, `last_applied_tick=57` — el cliente se cree al día. `needs_baseline` es campo muerto confirmado: dos líneas en todo el repo, la declaración y un assert del valor por omisión. **Lo que el refutador tumbó:** solo se alcanza si el cliente reconectado *recibe antes de mandar nada*; si se anuncia como hacen los tres bancos, la corrupción desaparece entera (60/60). La ventana es «socket UDP reabierto en el mismo puerto que empieza a consumir sin decir nada», no «reconectar» a secas.

**LAZO-4 — El banco no puede detectar que el servidor entregue el paquete al cliente equivocado.** Mutante: `session.address` → dirección de la primera sesión. Banco verde, **23 passed** con el defecto dentro. `grep -rn "Client(" tests/test_net_{client,server,protocol}.py` da **una sola coincidencia en todo el banco de red**. Con un cliente la mutación es literalmente la identidad: no es que el banco no lo detecte, es que la escena que monta no puede distinguir las dos versiones. El 47 (interés por cliente) se va a integrar encima de esto.

### Falsabilidad

**FAL-1 — C6 no arbitra: su sabotaje declarado, metido en el código de producción, pasa entero.** `TestC6` no importa `DeltaEncoder`, ni `WireSchema`, ni `Client`: reimplementa el delta dentro del propio test (líneas 293-402). El refutador metió el sabotaje que el §7 declara **dentro de `delta.py::DeltaEncoder.encode`** y el banco de red completo pasó con exit=0. Una variante más agresiva sí cae, pero en un unitario del codificador — **nunca en C6**.

**FAL-6 — Si se pierde el saludo del cliente, el 49 no reintenta nunca: 0 de 300 paquetes, sin error y sin contador.** `Client` no tiene ningún método de conexión; `ack()` devuelve 0 mientras `last_applied_tick` sea `None`. `ClientStats` no tiene contador de «sin noticias del servidor». Sale **1 de cada 8 semillas** a la pérdida del 20 % que C6 declara normativa (`aplicados: [242, 239, 0, 243, 229, 240, 241, 239]`). Es literalmente el modo de fallo que la cabecera de client.py declara cerrado.

### Cable (48 / 48b)

**CABLE-1 — C3 solo arbitra con latencia CERO.** El banco llama siempre con `acked_tick=t-1`, que solo ocurre con `latency_ticks=0` (el valor por omisión de `LocalLink`). El refutador midió en el lazo real la relación **retraso = latency_ticks + 1**, y con un solo tick de latencia C3 da 0,9356 contra un umbral de 0,85. Tres semillas idénticas. **Corrección al hallazgo:** el adjetivo «lag 2 es el mínimo físico de cualquier red real» está sobredicho — una LAN da lag 1 y C3 pasa legítimamente. Pero el §3 del diseño **no declara latencia ni retraso de acuse entre sus parámetros normativos**, así que el 0,7367 publicado no tiene régimen declarado.

**CABLE-2 — El «delta» llega a pesar más que la foto completa (1,0948) y un cliente lo fuerza a voluntad.** `encode` elige delta siempre que la base exista, sin comparar nunca tamaños. `acked_tick_of` devuelve `int.from_bytes(message[:4],'little')` **sin ninguna validación**: nadie comprueba que el tick sea emitido, pasado ni propio.

| Política de acuse | ratio | C3 | MB/s (C10 ≤ 10) | amplificación |
|---|---|---|---|---|
| honesto t−1 | 0,7367 | pasa | 11,58 | 1,000× |
| sabotaje declarado | 1,0000 | suspende | 15,72 | 1,357× |
| acusa futuro | 1,0000 | suspende | 15,72 | 1,357× |
| **acusa tick 0** | **1,0948** | suspende | **17,21** | **1,486×** |

El camino «acusar tick 0» **supera al sabotaje declarado** y revienta C10. Segundo camino, `_prune`: acusando siempre el tick 0, a partir del tick 81 todo son fotos completas (220 baselines de 300, 219 `dropped_bases`) y `_pending` come 1,16 MB/cliente → **57,9 MB con 50 clientes**.

### Identidad (45b)

**ID-1 — Un datagrama duplicado o retrasado tumba al cliente.** Reproducido por API 100 % pública: el mundo local pasa de 59 a **60 filas** con `stats.unusable=0` — el paquete que se declara no aplicado deja rastro y ni el contador delator se mueve. El refutador cerró las tres vías de escape: `Connection.receive` **no dedupica** por secuencia (protocol.py:332-345), reentregar un datagrama es lo que hace un UDP real, y `self._apply(packet)` está **fuera** de los dos try. *Nota de novedad:* comparte raíz con FAL-2 y LAZO-3; lo que aporta es el disparador que no necesita interés por cliente.

**ID-2 — La mitad «generación» del mapa no la mide nadie.** Tres mutantes (`net_id_of` y `net_ids_of` sin la guarda de generación, `retire` sin la guarda de propiedad) sobreviven a un banco **más ancho que el del juez**: 120 tests, siete ficheros de red más la arena, rc=0 los tres. Y el defecto que la guarda tapa está en la ventana normal del tick (server.py simula primero y hace `sync` después): 200 de 200 índices reciclados devuelven **el NetId de un muerto** sin la guarda, 200/200 ceros con ella.

### Interés (47)

**INT-1 — C5 no arbitra en el 36,7 % del mundo.** `_clientes()` genera clientes solo en [25,215]², el 62,7 % del área; la rama `borde=True` sigue **declarada y sin invocar** (grep: solo las líneas 48, 50 y 52 de su propia definición). Dos mutantes ciegos en el borde pasan **250 tests**. El coste medido: **105.814–115.565 vistas omitidas** en el mundo entero y **exactamente 0** en la población que el banco genera; M15 deja a 200 de 200 clientes a cero. El código real es correcto en el borde (0 omitidas contra fuerza bruta): **el defecto es del criterio, no del producto**.

> **Nota metodológica que el refutador de INT-1 publicó y merece leerse:** su arnés produjo **dos falsos resultados** antes de ser válido — una sustitución que cayó en `nearest` en vez de `within_radius` por texto idéntico (habría dado «refutado» falso), y excepciones recreadas al reejecutar el fuente que hacían «morir» a los mutantes por avería del instrumento (habría dado «confirmado» falso). Los publicó. Ese es el estándar.

---

## 4. Los que CAYERON en refutación

Dos de veintiséis. Que la revisión tumbe sus propios hallazgos es parte del resultado, no una nota al pie.

### FAL-3 — «El umbral de C6(a) es inalcanzable por el código correcto: 1,89 m contra 1e−3 m» · **REFUTADO**

**Razón: el reproductor medía otra cosa que la que el criterio declara.** El §7 (fase13-v2.md:246-248) dice literalmente «el estado del cliente en el tick T contra el estado del servidor **en el tick T** —no contra el actual—». El reproductor del juez comparaba contra el estado del servidor **en el tick de reloj en curso**, que es precisamente lo que el criterio excluye por escrito.

Corrido el mismo escenario (300 ticks, 200 entidades, 20 % de pérdida, 8 semillas, mismo código de producción) guardando la historia de fotos del servidor y midiendo el estadístico del §7:

```
peor error ALINEADO EN EL TIEMPO (§7): [0.0]*8   -> umbral 1e-3 m PASA con margen infinito
peor error contra el ACTUAL (FAL-3):   [1.89, 1.6794, 0.0, 1.7742, 1.5788, 1.782, 2.2724, 1.9695]
```
La segunda fila reproduce cifra a cifra la evidencia del hallazgo: **el escenario sí se reproduce, el estadístico es el prohibido**. La premisa «el umbral es inalcanzable por el código correcto» es falsa: se alcanza exactamente. Y lo que el banco mide (error 0 en los ticks aplicados) no es una sustitución furtiva: es la lectura literal de «alineado en el tiempo».

*Queda en pie una crítica menor que este hallazgo no formulaba: el §7 habla de metros y el banco mide un contador entero. Eso es FAL-1, no esto.*

### INT-2 — «El banco de la fase está ROJO en main: TestBarrido falla 6 de 7 corridas» · **REFUTADO, residuo leve**

**Razón: era cierto y ya está arreglado en el árbol actual.** 20 corridas de `TestBarrido`, **0 fallos**. El arreglo cambia el estadístico de `max/min` del coste por cliente a *recorrido entre extremos* (`totales[-1]/totales[0] > 3,0`) más `marginal > 0`, y degrada la monotonía punto a punto a un aviso impreso.

El refutador intentó romper el nuevo estadístico por dos vías y no cedió:
- **Reposo, 10 corridas:** cociente entre 9,23× y 33,7× contra umbral 3,0; margen mínimo 3,1×. Las dos peores corridas son aquellas en que la ráfaga cayó sobre el punto de 10 clientes —el único por el que el aserto se puede romper— y ahí solo lo multiplicó por 2,3–2,6×.
- **Rompimiento inducido, 12 y 16 procesos quemando CPU:** la serie se desfiguró por completo (50 clientes a 101,97 ms contra 500 a 164,01 ms, no monótona en dos puntos) y **el aserto siguió pasando** con cociente 20,0×, porque una ráfaga en el medio no toca los extremos. Es exactamente lo que el comentario del arreglo dice buscar.

**Residuo, gravedad leve:** el aserto es rompible en principio (una ráfaga sostenida sobre las 9 muestras del punto de 10 clientes que lo multiplique por >3×), y no se pudo inducir ni con 16 procesos compitiendo. Y el residuo del ajuste que se publica al lado **se pasea entre 0,9 % y 47,2 %**: vale como aviso, no como cota.

---

## 5. Gravedades corregidas por los refutadores

### Al alza (2)

| Id | De → a | Por qué |
|---|---|---|
| **FAL-2** | grave → **corruptor** | Segunda cara descubierta: agujero silencioso (10 en interés, 9 replicadas, `unusable=0`) antes del crash, más 1 fila huérfana sin columnas y el tick del servidor sin avanzar |
| **CABLE-4** | grave → **corruptor** | La `IndexError` no se queda en el codificador: sube por `Server.step_once` sin try y mata el tick para **todos** los clientes; disparador = un radio de interés vacío un tick |

*Y aunque no cambia de casilla, NET-1 sale con el **alcance corregido al alza**: el juez citó el horizonte de la vuelta del `fid`; el refutador midió la tasa (469 corruptos por 1,2 M) y descubrió que el régimen peligroso es la buena conexión, no la mala.*

### A la baja (9)

| Id | De → a | Por qué |
|---|---|---|
| **LAZO-1** | corruptor → grave | Solo se alcanza si el cliente reconectado recibe antes de mandar nada; con saludo, 60/60 |
| **LAZO-5** | grave → medio | El mecanismo aguanta; **el número no**: baselines=1 y dropped_bases=1, y el control con acuse legítimo da **exactamente lo mismo** (310.800 B byte a byte). El coste medido del saludo falso es **cero**; el segundo filo depende de código que aún no existe |
| **NET-4** | grave → medio | C8 no afirma que el socket funcione, sino dónde vive (comprobado por AST): hay hueco de cobertura, no criterio mintiendo. Y el camino feliz **se midió correcto** (pump no bloquea, 10/10 ida y vuelta, 6 fragmentos reensamblados idénticos) |
| **NET-5** | grave → medio | **No se pierde nada**: los 20 datagramas se entregan enteros en el pump siguiente (0+20+0). El refutador intentó *sostenerlo* —20 ticks contra puerto muerto, y contra puerto muerto rotativo— y solo **1 tick de 20** pierde el drenaje, en dos corridas. No se encadena ni se acumula |
| **FAL-4** | grave → medio | El código **no está mal bajo ninguna pareja**: acierta el 628 analítico con clientes interiores (+1,62 %) y el 579 medido con uniformes (+0,39 %). Lo que falla es el texto del §7. La mitad que de verdad arbitra C5 (0 fuera, 0 omitidas) está intacta |
| **FAL-5** | grave → medio | Reachability medida: **ningún montaje de partida manda scratch**; `Server` no lo pasa nunca. El paquete que sale tiene el suelo de 16 B que C2 mide. Y el banco **nombra** su configuración («paquete sin entidades ni scratch») |
| **CABLE-3** | grave → medio | Misma razón, medida aparte. Además la contradicción C2/C9 no es dura: C9 no dice con qué frecuencia viaja el scratch, y el propio arreglo alternativo (scratch solo en la foto completa) cierra C9 sin tocar C2 |
| **CABLE-5** | grave → medio | El instrumento **no miente hoy** en ninguna medida publicada. Sin scratch el denominador es exacto al byte (1.616 = 16 + 100·16). *Y el número publicado, 117,5594, no se reproduce sin el esquema que el juez no publicó: con otro esquema sale 123,9288* |
| **AR-1** | grave → medio | **Tres de sus números no se reproducen**: 19,0–20,8 % del tick a 10 MB (no 28,1–29,7 %); 90,9–93,8 % a 50 MB (**no supera** el tick, contra el 201–216 % publicado); y el «ni a tamaño colonia lo reproduzco» cae dentro de la dispersión (0,20 % / 0,29 % / 0,40 % / 2,74 % en cuatro corridas, recorrido 13×) — eso es AR-2, no AR-1. Además la superlinealidad se agota: de 10 a 50 MB es lineal (5× de bytes por 4,4–4,6× de tiempo) |

**Duplicados detectados por los refutadores, señalados por ellos mismos:** CABLE-3 y FAL-5 son **el mismo hallazgo** (mismos 786.581 B, misma tesis), contado dos veces; CABLE-5 comparte raíz con ambos. Son tres entradas sobre un solo hueco: el scratch no está contado en el lado sintético del formato.

---

## 6. Los 19 medios y leves — **NO REFUTADOS**

> Ninguno de estos pasó por un refutador. Sus números fueron ejecutados por su autor, pero nadie intentó tumbarlos. **Léanse como hipótesis con evidencia, no como hallazgos confirmados.** Los 8 hallazgos bajados a medio en la sección 5 **sí** están refutados y no aparecen aquí.

| Id | Gravedad | Qué dice | Número que aporta |
|---|---|---|---|
| LAZO-6 | medio | `advance` pierde ticks en silencio si `step_once` lanza; NaN/inf envenenan el acumulador para siempre | 2 de 10 ticks corridos, `skipped=0`; tras `advance(nan)` el servidor no vuelve a tickear jamás |
| LAZO-7 | medio | Ninguna medida de extremo a extremo corre con latencia: se puede desactivar entera y 45 y 49 siguen verdes | Único fallo del mutante `sin_latencia`: el autotest del propio instrumento |
| FAL-7 | medio | El brazo de sabotaje de C3 vale 1,0000 **por álgebra**: no puede fallar con ningún código | 1,0 idéntico a n = 0, 1, 17, 618, 20.000 |
| FAL-8 | medio | La aritmética del anillo no la mide nadie: todos los radios del banco son múltiplos de la celda | Mutante `ceil→floor`: 0 bajas en el banco; a r=20 m faltan 3.156 de 21.434 (14,7 %) |
| CABLE-6 | medio | La cuantización int16×100 desborda en silencio a partir de ±327,67 m, con cambio de signo | 400 m → −255,36 m; error máx 1.310,72 m; el banco prueba a ±300, justo por debajo del borde |
| CABLE-7 | medio | Cuatro mutantes sobreviven al banco de red completo, y tres son las salvaguardas que el autor declara haber añadido | `sorted(pieces)`, las dos piezas de `keep` en `_prune`, y `MAX_PENDING` entero |
| NET-6 | medio | Un datagrama mayor que RECV_BUFFER se pierde en silencio (WSAEMSGSIZE tragado) y corta el drenaje | El grande desaparece sin contador; pump #1: 5, #2: 5, #3: 0 |
| NET-7 | medio | `_prune` mide la memoria de acuses en secuencias, no en ticks: con fotos fragmentadas el acuse dura 150 ms | 1 datagrama/tick → 40 ticks; 17/tick → 3 ticks (150 ms), contra RTT de 200 ms normal |
| NET-8 | medio | `_prune` se lleva el 87 % del coste de `Connection.receive` | p50 77,35 µs → 8,73 µs sin `_prune` (8,9×); cv > 30 %, dispersión publicada |
| AR-2 | medio | El banco de coste publica p99 y max de **una** corrida, y la cola varía 61× entre corridas | max 0,8366 ms publicado contra 51,0441 ms medido: un swap se come el tick entero |
| ID-3 | medio | `adopt()` no guarda la dirección entidad→NetId: dos NetId sobre una entidad dejan el registro incoherente sin lanzar | `len(r)=2` con 1 entidad local; el oráculo de tres estados de C1 contesta VIVO sobre un id que no denota a nadie. *Su autor declara que no lo alcanzó desde el 45 ni el 49* |
| INT-3 | medio | `within_radius` materializa 40,1 B de pico transitorio por cada 4 B entregados, cada tick | 12,28 MB de basura por tick a la terna normativa con 500 clientes; 139,34 MB a radio 96. **No revienta**: sin MemoryError ni a 390,70 MB |
| INT-4 | medio | El desperdicio (2,01×) que el banco publica no está arbitrado en valor absoluto | `candidates += total*2` sobrevive; `candidates += 0` muere |
| INT-5 | medio | La celda declarada (12 m) no es el óptimo medido, y `waste` no sirve para elegirla | Celda 8 gana a celda 12 por 1,08–1,31× en p50; `waste` anti-correlacionado con el tiempo a celda pequeña |
| CABLE-8 | leve | El bloque de scratch pierde la forma de los arrays 0-d y escapa con `struct.error` en vez de `WireError` | Reachability hoy: **ninguna** (medido). Fuzzing aparte: **45,2 % de paquetes corruptos se aceptan en silencio**; no hay CRC en ningún módulo |
| MEM-1 | leve | **CONFIRMATORIO.** La memoria del registro va con lo vivo, no con la historia | +128 B (0,0056 %) en 2.020.000 emisiones, dos corridas |
| AR-3 | leve | **CONFIRMATORIO.** La arena aguanta todo lo que se le tire; su banco mata 13 de 13 mutantes | 5.000 ticks alternando dos mundos, mezcla = NO |
| ID-4 | leve | Línea muerta en `retire()`: limpiar `_gen_by_index` no lo observa nadie (**mutante equivalente**, no agujero) | `_gen_by_index[i]` solo se lee bajo `_net_by_index[i] != 0`, y `retire` deja ese 0 |
| INT-6 | leve | **CONFIRMATORIO.** La extrapolación de C10 de 1 a 50 clientes es legítima (0,4–1,0 % de error) | 8,84 MB/s extrapolado contra 8,80 / 8,75 medidos. *Pero mide una flota sin nadie en el borde (sesgo de INT-1), y el C10 de test_net_interest.py está `xfail(strict=False)`* |

---

## 7. Los criterios afectados

| Criterio | Estado publicado | Estado tras la revisión | Qué lo mueve |
|---|---|---|---|
| **C1** — identidad y memoria | verde | **arbitra a medias** | ID-2: la mitad «generación» no la mide nadie (3 mutantes vivos sobre 120 tests). ID-3 (no refutado): el oráculo de tres estados puede contestar VIVO sobre un id que no denota a nadie. MEM-1 aporta el número que faltaba, favorable |
| **C2** — suelo del paquete ≤ 1 KiB | verde, 16 B | **verde, con alcance que hay que escribir** | FAL-5 / CABLE-3 (bajados a medio): mide sin scratch, y hoy **nadie manda scratch por el cable**, así que el número es el correcto. Falta declarar el alcance en el criterio, no solo en el docstring |
| **C3** — el delta pesa menos | verde, 0,7367 | **NO ARBITRA fuera de latencia cero** | CABLE-1: a retraso de acuse 2 da 0,9356 contra umbral 0,85, y el §3 **no declara la latencia como parámetro normativo**. CABLE-2: un cliente fuerza 1,0948 acusando el tick 0, por encima del sabotaje declarado. FAL-7 (no refutado): el brazo de sabotaje vale 1,0000 por álgebra, así que C3 descansa **entero en un solo lado** |
| **C4** | verde | **sin adversario específico** | Solo lo roza NET-3 al señalar que C3, C4, C6, C7 y el lazo del 49 corren todos con latencia cero y sin reordenación |
| **C5** — interés: 0 fuera, todas dentro, ±5 % | verde | **NO ARBITRA en el 36,7 % del mundo** | INT-1: dos implementaciones ciegas en el borde pasan 250 tests; el defecto vale 105.814–115.565 vistas fuera de la muestra y 0 dentro. FAL-4 (bajado a medio): la mitad del ±5 % mide la elección de población y de oráculo, no el código. FAL-8 (no refutado): todos los radios del banco son múltiplos de la celda. **La mitad «0 fuera / 0 omitidas» sigue intacta** |
| **C6** — replicación con 20 % de pérdida | verde, 242/300 | **NO ARBITRA el subsistema que dice juzgar** | FAL-1: el banco reimplementa el delta dentro del test; el sabotaje declarado, metido en producción, pasa. LAZO-2: al lazo real y a la población normativa la tasa cae a 10,0–14,3 %, y a 18 fragmentos a 0,0 %. NET-2: el mecanismo del 46 que C6 justifica no lo llama nadie. **FAL-3 refutado: el umbral 1e−3 m sí es alcanzable y se alcanza exactamente (0,0 m en 8 semillas)** |
| **C7** — coste del interés | verde (con INT-2 pendiente) | **verde; el instrumento arreglado aguanta** | INT-2 **refutado**: 20 corridas, 0 fallos, incluidas 5 bajo carga inducida. Residuo leve: el residuo del ajuste que se publica al lado se pasea 0,9–47,2 % y vale como aviso, no como cota. NET-8 e INT-3 (no refutados) empujan el presupuesto del tick |
| **C8** — frontera del socket | verde | **verde con hueco de cobertura declarado** | NET-4 (bajado a medio): C8 comprueba **dónde vive** el socket, por AST, y eso no miente. Pero ningún test abre un socket y tres mutantes que dejan `UdpLink` inservible sobreviven. El camino feliz se midió correcto |
| **C9** — el scratch replica la partida | verde | **en tensión con C2, sin consecuencia hoy** | CABLE-3 (bajado a medio): C9 no dice con qué frecuencia viaja el scratch; el arreglo «scratch solo en la foto completa» cierra C9 sin tocar C2. Hay que escribirlo |
| **C10** — caudal ≤ 10 MB/s | verde, 8,84 | **verde para el cliente honesto; reventable por el cliente** | CABLE-2: acusando el tick 0 sube a **17,21 MB/s** sin autenticar nada. CABLE-5 (bajado a medio): el instrumento se rompería con scratch, pero hoy no viaja. INT-6 (no refutado): el C10 de test_net_interest.py está `xfail(strict=False)` y no arbitra; el único que decide es el de test_net_delta.py, y su flota no tiene a nadie en el borde |

---

## 8. Orden de arreglo propuesto

Ordenado por *daño evitado por hora de trabajo*, no por gravedad nominal.

### Tanda A — Las tres líneas que paran los tres crashes (≈ 1 hora)

| # | Arreglo | Cierra | Coste |
|---|---|---|---|
| 1 | `if base_ids.size == 0: known = np.zeros(len(ids), bool)` antes de indexar en `delta.py:174` | CABLE-4 | **2 líneas**, más un test de base vacía |
| 2 | Envolver `self._apply(packet)` en el try de `Client._on_datagram`, contando `unusable` | ID-1, mitad de LAZO-3, mitad de FAL-2 | **3 líneas** |
| 3 | Aislar cada `deliver` en `LocalLink.pump` y en el bucle del servidor, para que un consumidor no mate el tick | LAZO-3, y la ruta de escape de FAL-2 y NET-3 | **~10 líneas** |

*Con estas tres, ningún cliente puede parar el servidor. Es lo primero porque hoy tres hallazgos distintos convergen en el mismo crash.*

### Tanda B — Los corruptores silenciosos (≈ 1 día)

| # | Arreglo | Cierra | Coste |
|---|---|---|---|
| 4 | Identidad completa del mensaje fragmentado (secuencia del primer fragmento o época) + caducidad por tick | NET-1 | Formato del bloque FRAGMENT + `Reassembler`; **medio día**, toca el cable (rompe compatibilidad de formato) |
| 5 | Separar «retirado por muerte» de «fuera de mi interés» en el registro del cliente | FAL-2 completo (incluido el agujero silencioso) | **~20 líneas** en `identity.py` + `client.py`; decisión de diseño, no solo código |
| 6 | Descartar en ambos extremos lo que no sea más nuevo (`sequence_newer` / `packet.tick`), contando descartes | NET-3 | **~15 líneas**; la información ya está en la cabecera |
| 7 | Validar `acked_tick`: rechazar ticks no emitidos, futuros o ajenos a `_pending`; y si `len(delta) >= len(baseline)`, mandar la baseline | CABLE-2, y el segundo filo de LAZO-5 | **~20 líneas**; `dropped_bases` ya lo detecta, falta que alguien lo mire |

### Tanda C — Los criterios que no arbitran (≈ 2 días, es trabajo de banco)

| # | Arreglo | Cierra | Coste |
|---|---|---|---|
| 8 | C6 se ejecuta sobre `Server`+`Client`+`DeltaEncoder`+`Connection`+`LocalLink`, con paquete que fragmente, publicando la tasa por número de fragmentos | FAL-1, LAZO-2 | **Reescribir TestC6**; medio día. Es el criterio con más peso de la fase |
| 9 | `_clientes(borde=True)` en `TestC5::test_cero_fuera_y_todas_dentro`, y fijar en el criterio la pareja (población, oráculo) | INT-1, FAL-4 | **Una llamada + una decisión escrita**; barato y cierra dos |
| 10 | Segundo cliente con estado distinto en el banco del 49, afirmando que cada mundo casa con lo que se le mandó a él | LAZO-4 | **Un test**; imprescindible antes de integrar el 47 |
| 11 | Test de generación en la ventana real (consulta antes del `sync`) y de `retire` sobre índice ajeno | ID-2 | **Dos tests** |
| 12 | Correr C3 con `latency_ticks >= 1` **o** declarar el retraso de acuse como parámetro normativo del §3 con umbral por retraso | CABLE-1 | **Decisión de diseño** + una corrida; el 0,7367 publicado es el mejor caso posible |
| 13 | `connect()` explícito en `Client` + byte de TIPO en el mensaje de cliente (que `acked_tick_of` devuelva `None` para lo que no sea acuse) + reanuncio hasta la primera foto + contador «sin noticias» | FAL-6, LAZO-5, y de paso LAZO-1 | **Medio día**; sin esto el 49 no tiene primer contacto |
| 14 | Test de dos sockets en localhost (ida y vuelta, fragmentación, pump no bloqueante) | NET-4 | **Un test, ya escrito** por el refutador; solo hay que meterlo |

### Tanda D — Decisiones que hay que escribir, no código

| # | Decisión | Afecta |
|---|---|---|
| 15 | ¿El scratch viaja por el cable de estado, y con qué frecuencia? Resolver de una vez C2 / C9 / `fixed_overhead` / `DeltaStats.ratio` | CABLE-3 = FAL-5, CABLE-5 — **tres entradas sobre un solo hueco** |
| 16 | O se cablea el mapa de acuse del 46 al servidor, o se declara en el informe que el 46 es infraestructura sin consumidor | NET-2 |
| 17 | Retirar `needs_baseline` o consumirlo de verdad. Un campo muerto documentado como vivo es peor que no tenerlo | LAZO-1 |
| 18 | Escribir en el §7 que C3 descansa entero en el brazo sano, porque el de sabotaje vale 1,0000 por álgebra | FAL-7 (no refutado) |

---

## 9. Lo que esta revisión NO cubrió

Se dice porque un recorte silencioso se lee como cobertura completa.

1. **19 de 45 hallazgos (42 %) no pasaron por refutador.** Los 14 medios y los 5 leves llevan número ejecutado por su autor, pero nadie intentó tumbarlos. Sabemos por los 26 que sí pasaron que **2 caen enteros y 9 cambian de gravedad** —o sea, el 42 % de lo arbitrado se movió—. No hay razón para creer que los medios y leves sean más sólidos.

2. **No se re-corrió el CI local completo (`scripts\check.ps1 -Hardware`) tras la revisión.** Se corrieron bancos de red, arena, física, IA y movimiento (hasta 250 tests en las campañas más anchas), pero el criterio del paso 7 de la fase sigue sin verificarse de extremo a extremo.

3. **Ninguna medida sobre red real.** Todo el lazo se midió con `LocalLink`; `UdpLink` solo se probó con dos sockets en `127.0.0.1`, en **Windows**, un solo proceso. Los ICMP, WSAECONNRESET y WSAEMSGSIZE medidos son comportamiento de Winsock: **no sabemos qué hace este código en Linux**, y la fase es de juegos online.

4. **No se midió con jitter de latencia.** `LocalLink` entrega en orden y con latencia uniforme; su parámetro `reorder` no reordena nada cuando llega un datagrama por pump (medido: 0/40 semillas). Los tres hallazgos de reordenación (NET-3, ID-1) se reprodujeron **inyectando el datagrama a mano**, que es fiel al UDP real pero no es una campaña estadística.

5. **Nada corrió bajo `.venv-t` (free-threaded).** Prohibido por Constitución §3 para comportamiento, y no se hizo ni siquiera la comprobación de compatibilidad de ecosistema.

6. **La tolerancia térmica no se controló en ninguna medida de tiempo.** Portátil pasivo, corridas consecutivas, varias de ellas justo después de campañas de mutación que dejan la máquina caliente. Donde hubo tiempos se publicó dispersión (AR-1 con recorrido 13× a tamaño colonia, NET-8 con cv > 30 %, INT-2 bajo carga inducida). **AR-1 se bajó a medio precisamente porque tres de sus números no sobrevivieron a esa dispersión** — y AR-2, que es el hallazgo *sobre* la dispersión, no pasó por refutador.

7. **Tres hallazgos son el mismo hallazgo.** CABLE-3 y FAL-5 son idénticos (mismos 786.581 B); CABLE-5 comparte raíz. Los propios refutadores lo señalaron. El recuento de 45 está inflado en al menos 2, y probablemente más: ID-1, FAL-2 y LAZO-3 comparten la raíz «`adopt` lanzando desde un `_apply` desnudo» con tres disparadores distintos.

8. **No se auditó el cliente malicioso más allá de `acked_tick`.** CABLE-2 muestra que el cliente escribe la elección de base sin validación. Nadie miró qué más del estado del servidor controla el cliente: tamaño de fragmento, `fragment_id`, secuencia. El fuzzing de CABLE-8 (45,2 % de paquetes corruptos aceptados en silencio, sin CRC en ningún módulo) **no pasó por refutador** y es la puerta más ancha que quedó sin medir.

9. **No se midió la integración con `games/colonia`** más allá de leer su bloque de scratch. Que ningún módulo mande scratch por el cable hoy (lo que bajó tres hallazgos a medio) es un hecho medido sobre `src/` y `games/`; **cambiará en cuanto alguien escriba el `state_for` que el diseño supone**, y entonces CABLE-3, CABLE-5 y FAL-5 vuelven a grave sin que nada avise.
