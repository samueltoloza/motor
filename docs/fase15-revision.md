# Fase 15 — revisión adversarial

> **Procedencia.** Seis áreas en paralelo sobre `3d035ea..c981b88`, con refutación
> ejecutada encima de los tres hallazgos de mayor daño de cada área. 25 agentes,
> 599 llamadas a herramienta, 51 min de reloj. Todo lo mutado corrió en
> `git worktree --detach` con `PYTHONPATH=<tmp>/src`; las seis áreas declaran el
> árbol limpio al terminar.
>
> **Recuento del arnés contra recuento del sintetizador.** El script contó **75**
> hallazgos y **25** corruptores/graves sin refutar; el sintetizador escribe **64**
> y **24** tras fundir los duplicados entre áreas (la fuga de fichas la midieron
> tres áreas por separado; ACU-1 vivo, dos). La cifra del arnés es la de emisión;
> la del sintetizador, la de hallazgos distintos. **Ninguno de los 18 que pasaron
> por refutador fue tumbado.**
>
> **Recorte declarado.** Las seis áreas emitieron 43 corruptores/graves y solo se
> refutaron 18 — tres por área, tope del presupuesto. Los 25 restantes quedan como
> *hallazgo no refutado*, no como hallazgo confirmado.

**Áreas:** 6 (instrumento/55, marcado/56, lote/57, sesión-seguridad/58, regresión, documentos).
**Hallazgos totales:** 64 — 61 con número ejecutado, 3 declarados hipótesis (55-H1, 57-K parcialmente, REG-FICHA-COLISIÓN; 58-REDIRECCIÓN-64-BITS se declara hipótesis **refutada** por su propio autor).
**Pasados por refutador que ejecuta:** 18 (los tres de mayor daño de cada área).
**Tumbados por el refutador:** 0. Ningún hallazgo fue refutado.
**Gravedades movidas:** 8, **todas a la baja**, ninguna al alza:

| id | de | a | por qué |
|---|---|---|---|
| 55-C1 | corruptor | medio | el desfase de 120 frames sesga +3,40 % mediano pero no cambia el arbitraje |
| 55-C2 | corruptor | grave | puerta cerrada, pero no corrompe estado |
| 55-C3 | corruptor | grave | ídem |
| F56-01 | corruptor | grave | `engine.net` no aparece en `sys.modules` tras 630 frames de colonia: no hay producción que corromper |
| F56-02 | corruptor | grave | el titular «0 líneas» era recorte de régimen (2 de 4 tests); el fichero completo ejecuta 59 líneas |
| F56-03 | corruptor | grave | corrupción real medida en el cliente, pero inalcanzable sin consumidor |
| 57-A, 57-B | corruptor | grave | mismo motivo: banco, no producto |
| 57-C | corruptor | leve | el sesgo del control mide 1,0193x pareado — dentro del ruido |
| 58-N3-FICHA-FRAGMENTO, 58-SESIÓN-SIN-RETORNO, 58-N4-SALUDO-CERO | corruptor | grave | ninguno corrompe estado de terceros; el de N4 es DoS/amplificación |
| REG-N4-NO-ARBITRA | corruptor | grave | testigo de poder nulo, pero no corruptor |
| DOC-1, DOC-2, DOC-3 | corruptor | grave | alcanzables y reproducidos, sin corrupción de estado ajeno |

**Corruptores y graves sin refutar:** 24 hallazgos de severidad corruptor o grave quedaron **sin refutar** — 18 pasaron por refutador y sobrevivieron los 18; 6 más (55-G1..G4, F56-05, F56-06, 57-D..F, REG-FUGA-FICHAS, REG-55-ZIP-DESFASE, REG-55-MENOS-VEREDICTO, REG-C10-CIEGO, REG-58-PREDECIBLE, 58-SESSION-POR-DIRECCIÓN-PISADA, DOC-6..DOC-9) no se sometieron a refutación por presupuesto y quedan como **hallazgo no refutado, no como hallazgo confirmado por refutador**. Uno solo mantiene la etiqueta corruptor tras refutación: **REG-N3-NO-ARBITRA**.

---

## Los corruptores confirmados

Ordenados por daño. Solo el primero conserva la etiqueta `corruptor` tras el refutador; los demás bajaron a `grave` por inalcanzabilidad o por no tocar estado ajeno, y se listan porque el mecanismo está reproducido.

| id | qué corrompe | el número | arreglo |
|---|---|---|---|
| **REG-N3-NO-ARBITRA** (corruptor, confirmado) | El criterio N3 aprueba el código **sin** el mecanismo que existe para medirlo. Y el ataque que N3 dice cerrar está abierto en el código intacto. | Mutante `outgoing_token = 0` (la ficha desaparece del cable): `pytest tests/test_net_*.py` rc=0, **cero fallos**; los tres tests de TestN3 imprimen lo mismo que con el mecanismo puesto. Mutantes ACU-1 y ficha-constante: rc=0 también. Y sin mutar nada: cliente que solo usa `Connection.receive()`/`send()` consigue **acked_tick=6 con 0 ticks aplicados**. | Que `_absorb_acks` deje de tocar `acked_tick` (ficha como única autoridad), y que el sabotaje de N3 sea el código de hoy sin ficha, no una `Connection` con `remote_sequence=60_000`. |
| **REG-ACU-1-VIVO / DOC-1** (grave) | ACU-1 de la Fase 14 **no está arreglado**: el 58 añadió la ficha sin retirar el camino de cabecera. `_absorb_acks` corre antes que `_absorb_token` y solo puede subir el valor. El servidor manda deltas contra una base que el cliente nunca tuvo. | 5 semillas, dispersión **cero**: aplicados=0, `acked_tick`=9 (N3 exige None), tick siguiente sale como **delta de 59 B**, `fue_foto=False`, `dropped_bases=0`. Ataque entero por `link.send`/`link.pump`, API pública. Barrido: **37 de 40** valores de `remote_sequence` en 0..39 avanzan `acked_tick`; con el 60.000 del test, None. | Una sola autoridad sobre `acked_tick`. Y retirar de `protocol.py:226-237` y `server.py:111-113` la frase «no lo escribe el cliente». |
| **58-SESIÓN-SIN-RETORNO** (grave) | **Regresión introducida por el 58**: el cliente adopta el `connection_id` una vez y no lo suelta jamás. Tras caducar la sesión (5 s de silencio) no vuelve a jugar **nunca**. | Pareado contra el padre 9a07f68, mismo script, 3 semillas (3/7/11), idéntico en las tres: HEAD c981b88 → 0 sesiones, 0 aplicados, **200 stale_datagrams**, ticks hasta volver = NUNCA. Padre → 199 aplicados, **1 tick**. | Camino de reconexión: tras K ticks sin recibir (K < timeout_ticks), `connection_id=0`, reset y volver a saludar. Y un criterio que hoy no existe: «tras un corte de S s el cliente vuelve a aplicar en ≤ T ticks». |
| **58-N4-SALUDO-CERO** (grave) | `connection_id=0` es el generador gratis que el commit dice haber cerrado. `_abrir(source)` crea estado sin probar retorno de ruta ni consultar `_sessions`. Amplificación y reflexión contra una dirección falsificada. | **Sobre UDP real (UdpLink)**: 1 saludo de 26 B → 350.626 B en 301 datagramas = **13.485,6x**. 200 saludos: 5.200 B → 70.125.200 B, 60.200 datagramas, misma amplificación, 5 semillas, **dispersión cero**. Barrido N=1..2.000: 227,9x..134.293,3x, siempre >1x. 1.000 datagramas idénticos de un source → 1.000 sesiones. *(El revisor publicó 10.216x y 15.150 datagramas; el refutador no reproduce esas dos cifras y las suyas salen mayores — ver contradicciones.)* | Cookie de handshake sin estado: `HMAC(secreto, source, época)` y **cero estado** hasta que vuelva la cookie. Mínimo inmediato: `_abrir` reutiliza `_sessions.get(source)` si hay sesión joven, y N4 necesita un caso con `connection_id = 0`. |
| **58-INUNDACIÓN-CPU** (corruptor, sin refutar) | Cada sesión fantasma entra en `step_once` y recibe `state_for` + `send` completos durante los 100 ticks del timeout. El plazo de silencio acota la vida de cada sesión, no el número de sesiones. | 6 muestras pareadas intra-proceso, rondas pares con inversión: 1 sesión mediana **0,112 ms** [0,085..0,202]; 1.000 fantasmas **45,635 ms** [39,249..103,870]; cociente **448,9x** [354,3..517,4]. 0,0455 ms/sesión → el presupuesto de 50 ms se agota con **11 saludos/tick = 5,7 KB/s**, y eso con 200 entidades, no 20.000. Portátil pasivo; la cola de 103,87 ms es térmica y por eso se publica el rango. | `max_sessions` con desalojo de la más joven no confirmada; una sesión que nunca devolvió ficha válida no entra en el bucle de producción. Publicar el número de sesiones en `TickReport`. |
| **REG-FUGA-FICHAS / 58-FICHA-FUGA / DOC-2** (corruptor→grave; tres áreas lo midieron por separado) | `tick_of_token` **no se poda nunca con un cliente honesto**: `_forget_old` sale por `if len(missing_of_tick) <= ack_horizon: return` antes de llegar a la poda. El disparador de la fuga es la conducta correcta — la misma inversión de régimen que NET-1 en la Fase 13. | Cliente honesto: 100/300/600/1000 entradas a los ticks 100/300/600/1000, crecimiento exactamente lineal, `missing_of_tick`≤1 todo el rato. De 1.000 fichas, **960 son podables y no se podan**. tracemalloc: **7.047,77 KiB/sesión/hora**, 100,2 B/entrada → **344,13 MiB** con 50 clientes. **Régimen que el revisor no publicó**: con pérdida sí queda acotado — pérdida 0,00 → 1.000 fichas; 0,05 → 42; 0,20 → 41. | Sacar la poda fuera del `return` temprano, o un anillo de `ack_horizon` posiciones indexado por `tick % ack_horizon`. Test: `len(tick_of_token) <= ack_horizon` tras N ticks con cliente que acusa todo. |
| **58-FICHA-COLISIÓN** (corruptor, sin refutar) | Ficha de 32 bits, `tick_of_token[token] = tick` **pisa sin comprobar**. Una ficha repetida hace que un acuse retrasado legítimo confirme un tick que no se aplicó — el fallo que N3 existe para impedir, sin atacante. La fuga anterior lo multiplica por 900. | Forzando la colisión: cliente aplica hasta el tick 6, queda sordo, devuelve la ficha del 6 → **acked_tick=39**, adelanto de **33 ticks**. Fichas vivas a los 720 ticks: 720 (se esperaban ≤40). Colisiones/sesión/hora: **0,6035 con fuga vs 0,000671 con poda = 900x**; 30,2/hora con 50 clientes. | Podar, y además `while token in tick_of_token: token = randbits(32) or 1` — o consumir con `.pop`, que cierra también el reenvío. El `or 1` sesga la ficha 1 al doble: usar `| 1`. |
| **F56-03 / DOC-3** (grave, dos áreas) | El contrato del 56 no es «quien muta, marca» sino «quien muta, marca **antes de serializar**». Mutación posterior al `encode` del tick base con marca de ese tick: `T > T` es falso y esas filas **no viajan nunca**. Los dos caminos no son equivalentes. | Aplicando los paquetes y comparando estado en el cliente: 10 entidades marcadas tras el encode del tick 0 → **0 enviadas por marcado contra 10 por columnas, 10 divergentes permanentes**; base=3 → 15 marcadas, 0 enviadas. Con N=1.000 y 300 mutadas tarde: columnas 300 filas/5.116 B, marcado 0 filas/16 B, byte-a-byte **False**; ticks 2-4 no recuperan nada. Si 100 de las 300 vuelven a mutar, quedan **200 divergentes permanentes** — se autocura para las móviles, es permanente para las quietas. | Escribir el orden en el contrato y añadir a N2b un brazo de sabotaje con mutación tardía; o marcar con `tick+1` cuando la mutación ocurre tras la serialización. Alternativa robusta: `modified` como contador monótono de mutación, no como tick. |
| **DOC-4** (corruptor, sin refutar) | Todo datagrama con `connection_id == 0` llama a `_abrir`. Un primer mensaje fragmentado abre **una sesión por fragmento**. El hueco que el commit declara cerrado sigue vivo por otra puerta. | Mensaje de 4.000 B → 4 datagramas → `len(srv.sessions) == 4` del mismo cliente. Determinista. `LocalLink` contesta instantáneo y por eso el test no lo ve. | No abrir sesión desde un fragmento con `index != 0`; índice de saludos pendientes por dirección durante la RTT. Test con enlace de latencia ≥2 ticks y primer mensaje fragmentado. |
| **F56-05** (grave, sin refutar) | Desalineación de `modified` por **orden** con el mismo tamaño: pasa en silencio y corrompe el conjunto enviado. (La desalineación por tamaño sí revienta con IndexError — esa mitad queda refutada.) | 600 filas, permutación del interés, 200 cambios reales: viajan 200 igual que en el caso correcto, pero **133 de menos y 133 de más → 66,5 % del conjunto enviado es erróneo**, sin excepción ni contador. El propio banco escribe `modified[conjunto.members]` para alinearlo. | `encode` valida `modified.shape[0] == ids.size` explícitamente, y un modo de verificación activable que calcule también el conjunto por columnas y afirme igualdad. |

---

## Los criterios que no arbitran

Cinco de los cinco criterios nuevos de la fase tienen un problema medido. Ninguno separa el código correcto del código roto en el eje que dice medir.

**N1 — el registro de puertas. No arbitra. Dos áreas lo demuestran por caminos distintos.**
El test recorre `PUERTAS_DE_LA_FASE`, un **diccionario literal escrito dentro del propio test**; nada lo ata al código. Mutante en worktree: `m56_diff.py` con `UMBRAL = 8.0 ms` y veredicto por absoluto → el banco imprime **«N2a: SUPERADO» aprobando por milisegundos** y `tests/test_publicabilidad.py` pasa **6 de 6 sin tocar** (DOC-5). Barriendo el árbol hay **al menos seis puertas por absoluto de tiempo vivas** que no están declaradas — una en el mismo fichero a una línea de las dos declaradas, y una (`tests/test_net_client.py:632`, TICK_MS=50,0) **corre en el CI** (55-G2). De los 4 casos parametrizados, 3 se saltan y solo 1 asserta. Es la misma «verificación leyendo» que el panel refutó, mudada de AST a literal.

**N2a — el cociente del diff. No puede emitir veredicto, y la etiqueta esconde un suspenso.**
La «banda del estimador pareado» es `quantiles(por_ronda, n=10)[0]` y `[-1]`: el **p10-p90 de la muestra**, que es dispersión poblacional y no encoge con n. Anchura **0,383 a n=12 y 0,329 a n=40** — prácticamente la misma con 3,3x más muestras. **11 de 11 corridas SIN VEREDICTO.** Con el IC bootstrap de la mediana pareada (20.000 remuestreos), el estadístico que corresponde: **[0,6793..0,7332], [0,6409..0,7064], [0,6087..0,6863] a n=40, umbral 0,60 → NO SUPERADO en 3 de 3** (F56-04). Además el banco cronometra `encode()`, no el diff, y **el 72,5 % de las llamadas empaquetan dos veces** (1.559 fallbacks de 2.150), trabajo idéntico en los dos brazos que diluye el efecto hacia 1,0 (F56-06). Y el reparto en porcentajes «antes y después» que N2a promete publicar **no aparece en ningún entregable**: 0 ocurrencias (DOC-11).

**N2b — el marcado. No mira el producto y no caza su corruptor.**
Mutante que hace que `encode` **ignore `modified` en silencio** (`delta.py:188`): pasa los **1.514 tests del repositorio, 0 FAILED** (F56-02, refutador). Los dos tests que el criterio nombra ejecutan **0 de 314 líneas** de `delta.py`; el fichero completo ejecuta 59, pero el sabotaje es un `marcar=False` del propio test, no un fallo que ninguna línea de `src` pueda cometer. El enunciado dice «sobre 300 ticks de la colonia» y se entrega sobre un `_Mundo` sintético de 2.000 entidades y 5 ticks que **muta y marca en la misma línea**, por construcción antes de codificar — de ahí que no vea F56-03.

**N3 — la ficha. Falsificado dos veces, y aprueba el código sin el mecanismo.**
(a) La ficha viaja en la cabecera de **todos** los fragmentos, así que un cliente adversario que tira todo `index != 0` consigue **acked_tick=29 de 30 con 0 mensajes reensamblados**. Barrido de régimen — y el régimen del revisor era el conservador, no el favorable: 200 ent → el atacante necesita 34,1 % del tráfico; 1.000 ent → 6,9 %; 5.000 ent → **1,4 %**. Cuanto más normativa la población, más barato. El arreglo intermedio propuesto (ficha solo en el último fragmento) **también cae, medido** (58-N3-FICHA-FRAGMENTO).
(b) El camino viejo sigue abierto: `outgoing_token = 0` deja la batería entera en rc=0 (REG-N3-NO-ARBITRA), y el sabotaje del test elige `remote_sequence=60_000`, un valor que ningún atacante usaría — con el plausible, **37 de 40** funcionan (DOC-1).

**N4 — el tercero. El testigo tiene poder discriminante cero.**
El test mide «orden aceptada» como `sesion.last_seen == srv.tick - 1`, y `_on_datagram` escribe `last_seen` **antes del try y antes de validar nada**. Con la sesión indexada por dirección — el código pre-58 exacto, el que la Fase 14 midió en 0 de 198 órdenes aceptadas — el test acepta **20 de 20** y rc=0. Separación medida de los tres testigos sobre el mismo escenario: `last_seen` **20 vs 20 (no separa)**; `last_sequence` **20 vs 0 (separa)**; `stale_datagrams` **+0 vs +20 (separa)** (REG-N4-NO-ARBITRA). Y el enunciado pide «0 datagramas hostiles aceptados en la sesión de la víctima»: eso no se mide ni se imprime, y el escenario manda 1 datagrama hostil en vez de los 198 (DOC-17).

**N5 — el precio de la seguridad. Se publica media pregunta contra un denominador que nadie fija.**
Pide «coste de CPU del primitivo por tick **y** bytes añadidos»; se entregan solo bytes. **No hay primitivo**: la ficha es `secrets.randbits(32)`, y `blake2s` aparece **0 veces en src/** pese a que el §4 publica 1,4064 ms y 0,1679 ms por su nombre. Medido de verdad: `step_once` con ficha / sin ficha, 50 clientes, 16 rondas pares con inversión → **1,0522 [0,8710..1,2873], la banda cruza 1,0 → SIN VEREDICTO**. Y el denominador tiene **tres valores en circulación**: 2,74 MB/s (diseño §4 y §6, dos veces), 1,16 MB/s (`10.0 - 8.84` cableado a mano en el test) y **0,95 MB/s** contando la cabecera que C10 no ve. Cociente entre los dos primeros: **2,362x**; el porcentaje publicado sería 6,55 % o 2,78 % según a quién se pregunte (58-N5-DENOMINADOR, REG-N5-MEDIA, DOC-9). Además los 332 datagramas/tick son la cuenta **con la cabecera vieja**: medido con la de hoy son **336** [334..337] (58-N5-DATAGRAMAS-332).

**Criterios heredados que quedaron ciegos al cambio de esta fase:**
**C10** publica 8,84 MB/s, idéntico a la Fase 13, porque mide `stats.bytes_sent` — **carga útil, cero bytes de cabecera** — y la cabecera acaba de crecer un 86 % (14→26 B). Contando: **9,05 MB/s reales**, la cabecera es el 2,19 % del tráfico sobre un Server real (20 clientes, 50 ticks, 18.620 datagramas). N5 se cobra contra una holgura calculada suponiendo que su propio coste no existe (REG-C10-CIEGO).
**C2** publica un suelo de 16 B; el suelo real en el cable pasó de 30 a **42 B (+40 %)** y el criterio no puede verlo (REG-C2-SUELO).
**C14** publica «4,12 / 5,20 / 4,25x»: el **5,20 no reproduce** (5 corridas: 4,09..4,28, mediana 4,14) y por la regla que la propia fase impone a N2a quedaría **sin veredicto en 5 de 5**, porque la banda por ronda baja a 1,23-2,15 y cruza el umbral 2,0. El mismo documento suspende un cociente de 0,63 por banda ancha y aprueba uno de 4,14 con banda que cruza (DOC-12).

---

## Lo que quedó refutado

Ningún hallazgo fue tumbado entero. Lo refutado son **piezas dentro de hallazgos** y **afirmaciones de los commits**.

**Refutado dentro de hallazgos:**

- La sospecha de que `modified` desalineado por **tamaño** corrompe en silencio: **revienta con IndexError** («size of axis is 2000 but size of corresponding boolean axis is 600»). Hay guarda de facto. Solo la desalineación por **orden** pasa muda (F56-05).
- La sospecha de que el test de igualdad byte a byte no cubre el camino delta: **sí lo cubre**, 7 de 8 paquetes son DELTA.
- El tamaño del `connection_id`: **son 2^64 de verdad**. `secrets.randbits(64)` del CSPRNG, sin derivación de la dirección, y un id inexistente devuelve **0 datagramas** — no hay oráculo remoto. 50 sesiones vivas → 2,71e-18 por intento, ~2^58 esperados. La redirección por `session.address = source` **no es explotable a ciegas** (58-REDIRECCIÓN-64-BITS, hipótesis declarada refutada por su propio autor).
- El titular «N2b ejecuta CERO líneas de src» es **falso en régimen normativo**: era recorte a 2 de los 4 tests de `TestN2b`; el fichero completo ejecuta **59 líneas**, incluidas 254 y 263. El fondo aguanta con un número más duro (el mutante de `delta.py:188` pasa los 1.514 tests), pero el número publicado estaba mal.
- El número de M1 del revisor: dice 1 FAILED, **son 2**.
- El arreglo propuesto para 57-A está **medido como falso**: verificando tras el rodaje (ticks 24..29, 18 bases vivas) el mutante sale **0/300 en las diez semillas**, seed 13 incluida — el arreglo del revisor haría la puerta *más* ciega, no menos.
- El sesgo temporal de 57-C: la mitad estructural se reproduce clavada (+46 bases perdidas, `{28}` ausente de `_pending`), pero la **consecuencia en tiempo no separa**: cociente pareado control-roto/control-arreglado **1,0193 [0,8685..1,0734]** en 6 corridas de 32 rondas. Baja a leve.

**Afirmaciones de commits que no reproducen:**

- **«cociente 1,0519x — el 56 se comió la ventaja del lote».** No reproduce y queda **fuera del rango entero** de 11+11 corridas independientes de dos revisores: [0,8523..0,9882] y [0,7931..0,9692] a 16 rondas; [0,8824..0,9286] y [0,8659..0,9335] a 64. El régimen exacto del commit (16 rondas, sin argumento) tampoco lo produce. Y se contradice consigo mismo: sus propias medianas publicadas (BUCLE 6,2905 · LOTE 6,0948) dan **0,9689x**, una línea por encima del 1,0519 (57-B, 57-D, DOC-7).
- **«el lote sale peor que el control nulo».** Se invierte: lote 0,8867/0,8993 contra control 0,9707/0,9550 a 64 rondas; el lote queda por debajo en **5 de 5** corridas pareadas.
- **«la regla vieja no se contradice — 0 True»** (subsistema 55). **Reproduce el panel, no el commit**: 1 True/7 False en 8 corridas (área instrumento) y 5T/1F/2N + 4T/1F/3N en 2 tandas de 8 (área documentos). Dos áreas independientes contradicen al implementador. Un «no reproduce» sobre 6 corridas de un binario con p≈0,2 no es un desmentido.
- **«de 8 de 8 fuera de banda a 3 de 6»** (55). Artefacto del denominador: el ajuste **real** contra su propia ventana sale fuera **11 de 11** (refutador) y **8 de 8** (revisor), idéntico al «1,109..2,117 en 8 de 8» que el commit declara *previo* al arreglo.
- **«se retira la regla sim/suelo ≥ 1,5 de m53».** Solo cambió el docstring. Ejecutado hoy: `sim/suelo = 1,0360` → salida literal «**SIN VEREDICTO** · motivo: por debajo del 1.5 que la regla exige» (55-G1).
- **«el cv pasó de 18,2 % a 29,4 % al subir de 16 a 40 rondas».** El cv es **plano dentro del ruido**: 19,6 % a 12 rondas (n=8), 18,8 % a 16 (n=3), 20,5 % a 40 (n=6); los tres solapan por completo. Es un par de corridas sueltas tomadas por efecto (F56-07).
- **«argsort lote 18 · bucle 50» como medida de trabajo.** Cuenta **llamadas**; el trabajo es idéntico: los dos brazos ordenan **28.265 elementos/tick**, y el lote mueve **2,00x más bytes** (226.122 vs 113.061 B/tick, int64 contra uint32). El ahorro real es 0,40-0,51 ms/tick sobre 15-25 ms, ~2 %. Y el 18 es `min(tick, B)`, no una propiedad del lote (57-E).
- **«el 0,5557x» del 56.** Fuera del rango de 7 corridas [0,5990..0,8002], mediana 0,6874 — un 9 % por encima de la del commit.
- **El §9 cuenta cuatro artefactos y son tres.** «El cociente que valía ~1,0 por construcción de la 14» no es de la Fase 14: `fase15-v1.md:332` lo escribe como «y AHORA un cociente que valía ~1,0», o sea el §1 de esta misma fase (hallazgo P6 del panel). El v1 contaba tres; el v2 reetiqueta uno (DOC-14).
- **La predicción falsable de alcance** («si al cerrar U3 el recuento es menor que cinco, U5 no se abre») **no existe en el v2**: vive solo en `fase15-v1.md:221`, y U4/U5 se recortaron *antes* de abrir U3. El panel ya lo había medido: «dispara siempre y U5 queda cerrado por construcción». Se cumple de forma vacía (DOC-15).

---

## Contradicciones entre áreas

**58-N4 — la magnitud de la amplificación.** El área *seguridad* publicó **10.216x** con 53.121.100 B y «15.150 datagramas de 101 sesiones»; su refutador **no reproduce esas cifras** y las suyas salen mayores: **13.485,6x**, 70.125.200 B, 60.200 datagramas, 200 sesiones, dispersión cero en 5 semillas — y medido **sobre UdpLink con socket real**, no solo LocalLink. **Ejecutó mejor el refutador**: camino de producto en vez de banco, y el propio revisor coincide con él en el caso de un solo saludo (13.484,6 vs 13.485,6x). Tómese **13.485,6x**.

**55-C1 — el sesgo del desfase.** El revisor publica medianas 0,8432 contra 0,8042 (sesgo +4,8 %, rango [-2,6 %..+8,7 %]); el refutador, 0,6539 contra 0,6203 (**+3,40 %, rango [-1,81 %..+10,75 %]**). El mecanismo coincide al 100 % (desfase exacto = 120, 480 pares de 600, 8/8). Los niveles absolutos difieren por régimen térmico. **Ejecutó mejor el refutador**: pareado exacto dentro de la misma corrida. Tómese **+3,40 % mediano**.

**55-C3 — el ajuste real.** Revisor: fuera de banda 8 de 8, mediana 1,212 [0,785..2,179]. Refutador: **11 de 11**, mediana 1,552 [1,360..2,080] en el lote A y 3/3 en el lote B. Coinciden en el sentido; el refutador tiene más n y publica los campos `dbg_` sin tocar la lógica. Tómese **11 de 11**.

**F56-01 — el recuento de `DeltaEncoder(`.** Revisor: 34 totales, 18 en tests, 16 en benchmarks. Refutador: **37 totales, 27 en tests, 10 en benchmarks**. La cifra que carga el hallazgo — **0 en src/ y games/** — reproduce exacta en ambos. **Ejecutó mejor el refutador**, que además instrumentó `__init__`/`encode` y corrió la colonia 630 frames: **`{'init': 0, 'encode': 0}`**, y `engine.net` **no aparece en `sys.modules`**.

**58-SESIÓN-SIN-RETORNO — el padre.** Revisor dice 0 ticks hasta recuperar; refutador mide **1 tick**. Corrección menor, el sentido es idéntico.

**DOC-2 vs REG-FUGA-FICHAS vs 58-FICHA-FUGA — la misma fuga, tres cifras.** 87 B/ficha y 6,0 MiB/h/sesión (seguridad), 187,2 KiB/sesión a 100 s (regresión), **100,2 B/entrada y 344,13 MiB con 50 clientes** (documentos, con tracemalloc y refutador). Convergen en el mecanismo y en el orden de magnitud. Tómese la del refutador de DOC-2, que es la única que publica el régimen contrario: **con pérdida ≥0,05 el mapa sí queda acotado en ~41 fichas**.

**DOC-1 — el comando del revisor no da su número.** Barriendo solo `remote_sequence` sobre una `Connection` recién creada salen **0 de 40**, no 37: hace falta además llenar la ventana `_received`. El 37/40 sale con la ventana llena y reproduce exacto. El hallazgo se sostiene; **el comando publicado estaba incompleto**.

---

## Lo que la revisión NO pudo medir

Se dice entero, porque un recorte silencioso se lee como cobertura completa.

**Hipótesis declaradas, no disparadas:**

- **55-H1** — si el bucle de calibración del `_Quemador` agota sus 10 vueltas sin converger, `conseguido_ms` describe una carga distinta de la inyectada. **No reproducido**: 20 de 20 construcciones convergieron, la rama de agotamiento no se ejecutó nunca.
- **REG-FICHA-COLISIÓN** — medido el crecimiento (2.000 fichas vivas tras 2.000 ticks, **0 colisiones a esa escala**); **calculado, no ejecutado**, n²/2/2^32 = 0,60 colisiones/sesión/hora. El área *seguridad* sí consiguió forzar el daño (adelanto de 33 ticks), pero forzándolo, no observándolo ocurrir.
- **57-K** — `np.argsort` se parchea globalmente sin `try/finally`. El hecho es literal en las líneas 196-200; **no se encontró entrada que haga fallar `por_lotes`** en el tick del conteo. Impacto = hipótesis.

**Recortes de cobertura declarados:**

- **20.000 entidades no corre** en el escenario de N3: la foto completa pasa el tope de fragmentación. Todo el barrido de fragmentos se hizo a 200/1.000/5.000. Y el tope real (255 × 1.170 = **298.350 B ≈ 17.545 entidades**) queda **por debajo de las 20.000 normativas** — la foto completa del escenario normativo **no cabe, ni antes ni después del 58** (58-TOPE-FOTO-DESACTUALIZADO).
- **CI completo (`check.ps1 -Hardware`, ~4 min) no consta ejecutado** en ninguna de las seis áreas. Lo que se ejecutó es `pytest tests/test_net_*.py` (EXIT=0) y, en un caso, los 1.514 tests del repositorio contra un mutante.
- **DOC-10** lleva caveat de su propio autor: la partición del coste del diff se midió con instrumentación propia (`perf_counter` por partida dentro de `_diff`), que **infla las partidas pequeñas**. Con esa reserva, tres de las cuatro bandas normativas del §3 caen fuera: columnas 54,8-57,4 % (banda 59-60), searchsorted 16,2-17,0 (banda 20-21), argsort 13,5-15,0 (banda 16-19), desviación máxima **4,4 puntos contra los ±1,5 prometidos**.
- **55-M2** — si el bloque de suelo intercalado contamina el frame que mide **queda SIN VEREDICTO**: 14 rondas pares con inversión, cociente 0,9650 **[0,6297..1,2983]**, la banda cruza 1,0. La dispersión **dentro** del brazo sin suelo es 1,90x sobre el mismo commit — el instrumento de esta máquina no separa un efecto de ese tamaño. No avala el intercalado; dice que no se puede decidir aquí.
- **REG-COLONIA-SIM** — `sim_p50` sube (cociente 1,0854 [0,9657..1,1781]) pero la banda cruza 1,0: **sin veredicto**. Lo que sí está cerrado: todos los campos deterministas del juego son idénticos en 7 rondas — el instrumento no cambió la simulación.
- **Estado térmico no controlado en todas las áreas** (portátil pasivo, sin control de frecuencia). Deriva medida: BUCLE 18,48→28,80 ms en cinco corridas seguidas (**1,56x**), y 20,47→10,27 ms en otra tanda (**2,0x**). Por eso todo lo comparativo va en cocientes pareados y no en milisegundos absolutos.

---

## Qué hay que arreglar antes de cerrar la fase

### Bloquea el cierre

1. **`_absorb_acks` deja de escribir `acked_tick`.** Es la raíz de REG-ACU-1-VIVO, REG-N3-NO-ARBITRA y DOC-1 a la vez, y hace que ACU-1 de la Fase 14 siga vivo tras dos fases. Hoy hay dos autoridades sobre el mismo campo y gana la débil. Número: acked_tick=9 con 0 ticks aplicados, 5/5 semillas, delta de 59 B contra base inexistente.
2. **Rehacer el sabotaje de N3 con el código de hoy sin ficha**, no con `remote_sequence=60_000`. Mientras `outgoing_token = 0` deje `pytest tests/test_net_*.py` en rc=0 con cero fallos, N3 no certifica nada.
3. **Cambiar el testigo de N4** de `last_seen` a `last_sequence` o `stale_datagrams`. Separación medida: 20 vs 20 (no separa) contra 20 vs 0 y +0 vs +20 (separan). Y añadir el caso `connection_id = 0`, que es el generador gratis que el commit declara cerrado.
4. **Cookie de handshake sin estado**, o como mínimo reutilizar `_sessions.get(source)` y no abrir sesión desde fragmentos con `index != 0`. Amplificación medida sobre UDP real: **13.485,6x**; presupuesto de tick agotado con **5,7 KB/s**.
5. **Sacar la poda de `tick_of_token` del `return` temprano de `_forget_old`.** Fuga cuyo disparador es la conducta correcta: 344 MiB/hora con 50 clientes, y es la que multiplica por 900 la colisión de ficha. Test que lo cierre: `len(tick_of_token) <= ack_horizon` tras N ticks con cliente que acusa todo.
6. **Camino de reconexión en el cliente.** Es una **regresión que esta fase introduce** contra su propio padre: 1 tick → NUNCA. No es deuda heredada.
7. **N1 tiene que descubrir puertas, no leer un literal.** Que cada banco exporte su `PUERTAS` a nivel de módulo y el test importe por descubrimiento sobre `benchmarks/` y `tests/`. Hoy un mutante que aprueba por absoluto de 8,0 ms pasa 6 de 6, y hay ≥6 puertas por absoluto sin declarar, una de ellas en el CI.
8. **N2a: sustituir la banda por el IC bootstrap de la mediana pareada** y republicar. Con el estadístico correcto el veredicto existe y es **NO SUPERADO** (IC90 [0,6087..0,7332] contra umbral 0,60). El informe debe decir «NO SUPERADO a 40 rondas», no «no se pudo medir».
9. **Corregir el número del 57 en el commit y en el informe.** El 1,0519x no reproduce en 22 corridas de dos revisores. Redacción defendible: «el lote compra ~0,89-0,93x, muy lejos de la puerta 0,25 → NO SE ENTREGA». La frase «el 56 se comió la ventaja» es falsa.
10. **Corregir el párrafo de no-reproducibilidad del 55.** Dos áreas independientes reproducen al panel y no al implementador. Y republicar el desemparejamiento real: **11 de 11 fuera de banda**, no «3 de 6».
11. **Fijar la holgura de C10 en un solo número con el banco del que sale.** Hoy hay tres (2,74 / 1,16 / 0,95 MB/s) y N5 publica un porcentaje que cambia 2,36x según cuál se lea.

### Deuda declarable — se escribe en el informe con su número, no bloquea

- **El 56 no tiene productor en producción.** `DeltaEncoder(` = 0 en `src/` y `games/`; `engine.net` no aparece en `sys.modules` tras 630 frames de colonia; contadores `{'init': 0, 'encode': 0}`. El 59-60 % que el 56 dice haber quitado **no está quitado en el producto**. Es la forma de NET-2, un piso más abajo. O se cablea, o se declara prototipo de banco — lo que no vale es presentarlo como entregado.
- **El contrato del 56 exige orden de fase** («marcar antes de serializar»), y hoy no está escrito ni comprobado. Mientras no haya productor esto no puede dispararse; en cuanto lo haya, es corruptor.
- **El marcado defensivo anula el delta**: 1,3675x peor que las columnas (1.000.320 B contra 731.470 B), es la implementación más fácil de escribir y es **correcta para N2b**. No hay ningún assert sobre `DeltaStats.fallbacks`.
- **C2 y C10 no ven la cabecera.** Declarar el alcance por escrito: C2 mide el suelo del esquema (16 B) y no el del cable (42 B, +40 %); C10 mide carga útil y no datagrama (8,84 vs 9,05 MB/s).
- **C14 publica 5,20x, que no reproduce** (rango 4,09-4,28 en 5). Y decidir un solo criterio de publicabilidad para toda la fase: hoy la banda arbitra en N2a y no en C14.
- **El §3 no reproduce a ±1,5 puntos** (desviación máxima 4,4), con el caveat de instrumentación del medidor.
- **`sim_p50` de esta fase no es comparable con el de las anteriores** por el bloque intercalado. Y publicar el brazo OFF en el propio arnés.
- **Idioma (Constitución §5b):** `_abrir`, `_absorb_token`, `tick_of_token`, `cambia` entraron en `src/engine/net`, un paquete con **0 entradas en `DEUDA`**, y el trinquete no coge ninguno — `abrir`, `cambia`, `ficha` y `sesion` no están en las 110 raíces. Renombrar los dos identificadores y añadir las cuatro raíces.
- **El §9 está mal atribuido** (tres artefactos contados como cuatro) y **la predicción de alcance del §5 se retiró**: el informe debe decirlo, no dejar creer que se cumplió.
- **La foto completa de 20.000 entidades no cabe** (tope 17.545), y los dos números publicados sobre el tope están obsoletos desde que creció la cabecera.
- **`m52b_lote.py` se importa por ruta sin verificación alguna** y se modificó en esta misma fase; `grep BatchEncoder tests/*.py` = 0. El 57 apoya su conclusión sobre código que ningún test del CI toca.
- **Los controles nulos del 56 y el 57 corren siempre en última posición**, fuera de la inversión de orden. Barren 0,88-1,10 y 0,88-1,16 alrededor de un valor que por construcción debería ser 1,00. Un control con sesgo de posición del 12 % no certifica un efecto del 35 %.
- **Hipótesis abiertas** que se cierran con dos líneas cada una: remedir tras salir del bucle del `_Quemador` (55-H1) y `try/finally` en el parcheo de `np.argsort` (57-K).
