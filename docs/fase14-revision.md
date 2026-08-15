# Fase 14 — revision adversarial

## Recuento

| Magnitud | Valor |
|---|---|
| Areas revisadas | 6 (acuse, bucle, bancos, lote, regresion, documentos) |
| Hallazgos emitidos | 60 |
| Con numero ejecutado | 58 de 60 (2 marcados como hipotesis: 52A-6 «grieta de reentrada», ACU-6 en su mitad de corrupcion) |
| Hallazgos pasados por refutador | 17 (2–4 por area, los de mayor gravedad declarada) |
| Tumbados por el refutador | **1** (L52B-1) |
| Gravedades movidas | 10 — **9 hacia abajo**, **0 hacia arriba**, 1 a «refutado» |
| Corruptores declarados que sobreviven como corruptores | **5** (ACU-1, ACU-2, ACU-3, ACU-4, N5-LAZO-VACIO en su forma silenciosa) |
| Corruptores/graves **sin pasar por refutador** | **10** — y hay que decirlo: ACU-4, ACU-5, ACU-6, N5-BRAZO-DEGRADADO-FALSO, N5-DISPERSION-POR-ORDEN-DE-HASH, N5-FLAKY, N5-LAZO-VACIO, L52B-4, DOC-3 (parcial), 52A-8. Su gravedad es la que declaro el area, no una gravedad arbitrada |

Sentido de los movimientos: **todos a la baja**. Ningun refutador subio una gravedad. Cinco de las nueve bajadas se apoyan en el mismo argumento ejecutado — *el defecto existe pero la bateria heredada de la Fase 13 lo caza cuando se muta el producto en vez del banco* — y ese argumento es correcto y esta medido (mutacion en `src/engine/net/client.py`, `delta.py`, `wire.py`, bateria de 11 ficheros `test_net_*`, rc=1). Las otras cuatro bajan por alcanzabilidad: el defecto no tiene camino desde el producto hoy.

Aviso de validez que afecta a **toda** el acta: tres areas independientes (acuse, bucle, regresion) documentaron que el arbol de trabajo estaba **mutado por otro agente durante la revision**. La regresion lo capturo mejor que nadie: tres corridas consecutivas de la misma bateria, mismo commit, orden fijo, dieron **0, 2 y 4 FAILED**. Las areas que repitieron sobre `git archive c1db4f4` (acuse, regresion, documentos) tienen numeros validos; los **absolutos de tiempo** del area bucle estan declarados no comparables por su propio autor.

---

## Los corruptores confirmados

| id | Que corrompe | El numero | Arreglo |
|---|---|---|---|
| **ACU-1** | La autoridad del servidor no existe: la base del delta sale de un numero que escribe el cliente (`ack`/`ack_bits`). El cliente diverge en silencio y ningun contador se mueve. El refutador lo **agrando**: no hace falta atacante — basta con que el `write` del juego lance una vez | Cliente mentiroso: divergentes **21/300**, peor **1,165005 m**, viva 36 ticks despues en 4/5 semillas. Con tercero ciego y 20 % de perdida: **64/300**, peor **1,771065 m**. Vigilantes de N4 al reves: fotos 1 y 1, bytes **20.866 < 31.169**. Sin atacante ninguno, solo un `write` que falla: **21/300, 1,1650047302246094 m** | Testigo no predecible por datagrama (4 B de nonce o MAC truncado sobre la cabecera); y derivar la base de que ticks se **aplicaron**, no de que datagramas se **recibieron** (`Connection.receive:430` mete la secuencia en `_received` antes de reensamblar) |
| **ACU-2** | La sesion se indexa por una direccion que nadie autentica. Un tercero entra en la sesion de una victima y la deja muda | Un solo datagrama con `sequence = local+20.000`: **0 de 198** ordenes legitimas aceptadas, `stale_datagrams`=198. El refutador **corrigio el numero al alza**: la recuperacion son **20.002 secuencias (16,67 min)**, no 12.768 (10,6 min); peor caso de un unico datagrama **32.769 secuencias = 27,31 min** | `connection_id` de 8 B aleatorio emitido por el servidor; `source` solo para saber a donde contestar. Es el punto 13 de la revision de la Fase 13, sin hacer |
| **ACU-3** | La entrada esta aislada con try/except y la salida no. Un fallo en el bucle de envio congela `self.tick` mientras `self._step(dt)` sigue avanzando: mundos distintos con la misma etiqueta de tick, y `_drop_silent` no corre nunca | El disparador del revisor era inalcanzable; el refutador lo **sustituyo por uno del producto**: **197/200** llamadas a `step_once` lanzan `ProtocolError`, `srv.tick` congelado en 3 mientras el mundo avanza 200 pasos (10,0 s simulados), 2 sesiones vivas y 0 caducadas, **197 datagramas etiquetados tick=3 con estado distinto**, `acked_tick=None` para siempre. 5/5 repeticiones identicas. Con 2.000 intentos: `tick_of_sequence`=2.000 sobre 4 claves, `_forget_old` nunca se dispara | try/except por sesion en el bloque 320-334, contador `send_errors` en el `TickReport`, baja de sesion tras N ticks fallando. Y envolver `sendto` en `UdpLink.send` |
| **ACU-4** | Una foto completa por debajo del tamano normativo de la fase rebasa el tope de fragmentacion y tira el tick | Tope **301.410 B** = **17.731 entidades** con el esquema de los propios bancos (17 B/entidad), contra las **20.000** que el §3 declara normativas. `step_once` lanza y el tick se queda en 0. **Sin refutador** | Aislamiento por sesion (ACU-3) **y** declarar el tope como restriccion del 51 en el diseno, con test a 20.000 entidades |
| **N5-LAZO-VACIO** | En su forma silenciosa: si el saludo se pierde, `state_for` se llama **0 veces** y N5 firmaria divergencia 0,000000 sobre un lazo en el que no viajo un byte | **7 de 40 semillas (17,5 %)** dan lazo vacio: [3, 11, 25, 29, 32, 34, 36]. Hoy revienta con `ValueError`; las tres semillas del test (21, 33, 47) sobreviven por suerte. **Sin refutador** | Reintentar el saludo hasta que la sesion abra, y guarda explicita `if not fragmentos: raise AssertionError(...)` mas `assert sano['aplicados'] > 0` |

Bajados de corruptor a grave, con el numero que los baja:

- **52A-1** (dos brazos del seam divergen con NetId repetido): **1.075/2.500** paquetes divergentes y **1.775/2.500** estados de cliente corrompidos reproducidos — pero `within_radius` no puede repetir un indice, medido en **2.968.552 pares** y 19 configuraciones. Corruptor **latente**, no alcanzable. El docstring que llama a `removed_by_scan` «el oraculo de correccion» sigue siendo falso.
- **N5-CIEGO-A-LO-QUE-SOBRA**: mundo del cliente **17,0x / 20,6x / 18,8x** con divergencia 0,000000 en tres semillas — pero mutado el **producto** (`client.py:220`) en vez del test, la bateria de red lo caza con dos criterios de la Fase 13.
- **N5-NO-MIRA-ACCION**: cuatro mutantes reales en `src/` (client.py, delta.py, dos en wire.py) dan divergencia 0,000000 y N5 pasa — el mas incomodo es `_diff` comparando solo campos flotantes, que congela `accion` para siempre. Cazados por 2–3 tests heredados.
- **F-REG-01** (arbol compartido mutado): confirmado con evidencia mas fuerte que la del revisor (0/2/4 FAILED en tres corridas seguidas, tres ficheros mutando dentro de una sola invocacion de shell), bajado a grave por alcanzabilidad — es un corruptor del **proceso**, no del codigo.
- **L52B-2** (banda de N2 no publicable) y **DOC-1** (N4 mide fuera de regimen): ver seccion siguiente.

---

## Los criterios que no arbitran

Esta es la seccion que decide la fase. Cinco de los siete criterios tienen un problema medido.

**N4 — mide en el unico regimen donde su conclusion es cierta.** Barrido de `FRACCION_MOVIL` sobre el propio banco del 51, reproducido cifra a cifra por el refutador con **dispersion cero** en cinco repeticiones:

| fraccion movil | fotos F13 / con-51 | separan | cociente |
|---|---|---|---|
| 0,100 (el entregado) | 1 / 1 | **NO** | 7,0856x |
| 0,200 | 37 / 1 | SI | 4,3340x |
| 0,300 | 47 / 1 | SI | 3,0535x |
| 0,500 | 52 / 1 | SI | 1,9209x |
| **0,717 (normativo §3)** | **56 / 1** | **SI** | **1,3731x** |
| 0,900 | 58 / 1 | SI | 1,1088x |

El `assert fotos_13 == fotos_51` congela el artefacto, y el docstring del propio banco dice «si eso pasa, el vigilante del diseno v2 vale y hay que volver a ponerlo». El 7,09x publicado es **5,2x** el que sale en el regimen que el §3 declaro normativo precisamente para impedir esto. Ademas los dos vigilantes de N4 apuntan al reves ante ACU-1 (bytes que **bajan** con el ataque).

**N5 — arbitra 1 de sus 3 sabotajes con su separador declarado.** El brazo degradado da divergencia **0,000000 en 5 de 5 semillas**, identica al sano; lo unico que lo separa es el `ratio` (**0,9999** contra 0,9387), que es el estadistico que el mismo commit declara sin veredicto en N6. La asercion lo permite con un `or`. Causa medida: `acuse-3` casi nunca resuelve y el codificador cae a foto entera — el «tercer brazo plausible» que pidio el panel ejerce «mandar siempre la foto», trivialmente correcto. A esto se suman: el estadistico depende del **orden de hash** (`aplicados` = {33, 82, 87, 88, 91, 241} sobre 80 PYTHONHASHSEED, **rango 7,3x**, publicado como «87 — 29,0 %» sin dispersion), el test **falla intermitentemente en su propia semilla** (4 fallos en 59 corridas, `diverge inf m` — el sintoma exacto del P2 del panel), y corre a **F=5** contra el F=10 normativo.

**N7 — suspende al codigo correcto.** Esquina, 10 semillas: rango **[-8,09 .. +5,90] %** contra tolerancia +-5 %, **3/10 fallan**. El refutador lo amplio a 30 semillas con oraculo analitico exacto: **6/30 fallan (20 %)**, rango **[-9,48 .. +9,11] %**, casi el doble de la tolerancia. Causa medida: 50 clientes colapsan en **38 posiciones unicas** por el `np.clip`, asi que la media promedia ~4 muestras, no 50 (sigma observada 4,22 % contra 1,12 % binomial predicha). El panel creyo arreglarlo pasando de «por cliente» a «la media»; **no lo arreglo**. Refutada la sospecha alternativa: la cuadratura tiene error maximo **0,081 %**, margen 62x — el oraculo no es el problema.

**N3a y N3b — no se han ejecutado en ningun sitio.** 0 coincidencias en `tests/`, `benchmarks/` y en los cinco mensajes de commit; `grep -i "suelo|colonia|0\.35|red_off|sim\b"` sobre los tres bancos devuelve **cero lineas**. N3a es la **unica puerta** de la fase. El refutador anadio el dato que cambia la lectura: ejecuto el `sim` normativo y dio **sim/suelo = 0,9450**, por debajo del 1,5 que la propia regla exige — es decir, **la puerta no seria publicable aunque se ejecutara**. Sigue habiendo que declararlo.

**N1 — cumplido a 1/37 del alcance.** 400 pares ejecutados contra los **15.000** que pide el enunciado (300 ticks x 50 clientes). Y el **52,3 %** de esos 400 son fotos completas donde los dos brazos coinciden trivialmente: la igualdad sobre el camino delta se apoya en **191 paquetes**. A 26 ticks empeora: **71,6 %** fotos. Lo que si aguanta y hay que decirlo: 0 divergencias en 400, 1.300, 1.000 y 25.000 pares, y los caminos se ejercitan (11.433 altas, 11.216 bajas, 350/350 pares con al menos una baja).

**N2 — no publicable a RONDAS=8.** Ver seccion siguiente.

**52A-2 — el test que no puede fallar.** `despues * fragmentos == antes` con las tres variables definidas tres lineas antes: identidad algebraica. **0 de 3 mutantes matados**, y con `fragment()` neutralizado el test imprime «factor: 1x menos» — el ahorro entero del subsistema reducido a cero — y sigue en verde con `returncode=0`.

**52A-3 — inversion de orden que no invierte.** `barrer`, el denominador del cociente publicado, ocupa la posicion 2 en **12 de 12 rondas** (0 % de rotacion) contra 50/50 de los otros dos. El refutador midio el sesgo que el revisor declaro «no acotado»: con tres brazos identicos, pos1/pos2 = **0,93–1,15**, es decir el sesgo existe pero no explica un cociente de 0,59. Bajado a leve; el arreglo (6 permutaciones x 2) es correcto y cuesta cero.

**ACU-8 — cota que es el numero del escenario.** `ack_horizon * 64`: el 64 no sale de ningun sitio (`MAX_FRAGMENTS` es 255). Con el maximo que el protocolo permite: **10.200 entradas** contra las 2.560 que el test admite. Pasa hoy porque el escenario manda ~4 fragmentos.

---

## Lo que quedo refutado

**L52B-1 — TUMBADO.** El unico hallazgo derribado, y por tres vias ejecutadas. El revisor afirmo que el banco del 52b mide un regimen no normativo (edades de base 1..18 en vez de la latencia 2 del §3) y que su arreglo daria B=18 con edades 2..3. Es **aritmeticamente imposible**: en un tick dado, `edad = tick - base`, luego B bases distintas exigen B edades distintas. Medido sobre su propia receta: `latencia 2 +-1` da **B mediana 3,0 [3..3]**, no 18. Y el mecanismo normativo simulado (latencia 2, F=10, perdida 20 %, 5 semillas x 400 ticks) da **B mediana 21,0 [14..29], edad mediana 8,0, max 93** — o sea que el `_bases` entregado (edades 1..18, mediana 9,0) **reproduce el regimen normativo y ademas lo subestima en la cola**. El regimen que el revisor proponia cubre solo el **20,5–25,2 %** de la distribucion real de edades. El veredicto de N2 (`<= 0,25`) no depende del regimen en ninguno de los casos.

**REFUTADO-CUADRATURA.** La sospecha de que la cuadratura 2000x2000 no diera precision para el +-5 % de N7: error maximo **0,0809 %** contra la formula analitica, incluida la esquina exacta (0,0). Margen **62x**. Un arreglo dirigido al oraculo no moveria el criterio ni un 0,1 %.

**REFUTADO-N6-SOLO-EN-LA-47.** El «sin veredicto» de N6 no depende de la semilla: barrido 45..52 da sabotaje siempre por debajo del sano, margen **+0,2055 .. +0,2518**, **0/8 fallan**. Salvedad: la semilla 53 revienta con el `ValueError` de N5-LAZO-VACIO, asi que son 8 semillas utiles de 10.

**ACU-10 — el vuelco del u16 no es alcanzable.** Cota ejecutada de secuencias vivas **10.455** contra las 65.536 del espacio. Pero el margen es accidental: `ack_horizon` tiene un techo no declarado de **257**, y el §51 del diseno invita a ampliar la ventana. Forzado a 1.000: **4.464 secuencias con dos duenos**, tick viejo inconfirmable para siempre.

**L52B-8 — dos hipotesis de instrumento, las dos refutadas.** Los `perf_counter` cuestan **0,056 %** del reparto (307,8 ns/llamada [287,2..361,4], 608 llamadas) y el trabajo sin cronometrar es el **1,9 %** [0,377..2,462 ms sobre 35,365]. Corregido, el 75,3 % publicado del diff es un **73,9 %** real: la atribucion del muro al trabajo por par cliente-entidad **sobrevive**.

**L52B-5 — la semantica de `_prune` no diverge en bytes.** 500 ticks x 50 clientes: **0/25.000** divergencias, **359.399.659 = 359.399.659 bytes**, mismas 20.131 vueltas atras. La divergencia es solo de memoria.

**F-REG (los siete arreglos de la Fase 13).** Reintroducidos uno a uno en su sitio original sobre copia aislada: CABLE-4, LAZO-3 (sus dos mitades), ID-1, NET-1, FAL-2, NET-3, CABLE-2 — **siete mutantes, cero supervivientes**, restauracion verificada byte a byte. Seis mutantes mas sobre la maquinaria nueva del 51: **seis muertos**. C1, C2, C9 y C10 reproducen el informe de la Fase 13 **digito a digito**. El 51 es **neutro en bytes** para el cliente honesto (identidad byte a byte en 3 condiciones x 5 semillas) y **sin coste medible en el tick**: ON/OFF pareado **1,06 [0,54..1,73]**, sin veredicto por debajo del 10 %.

Contradiccion entre areas, y cual ejecuto mejor: el area *documentos* cifra la memoria del registro del 51 en **2.646 KiB (88x el declarado)** por tracemalloc sobre 50 sesiones; el area *acuse* la cifra en **3.957 KiB (132x)**, tambien por tracemalloc, con **tres corridas y dispersion publicada (0,08 %)**, mas un contraste por `getsizeof` recursivo (4.540 KiB). **Prevalece el numero del area acuse**: es el unico con dispersion y con dos instrumentos independientes. En cualquiera de las dos lecturas, el docstring de `DEFAULT_ACK_HORIZON` («unos 30 KB con 50 clientes») esta mal por dos ordenes de magnitud.

---

## Lo que la revision NO pudo medir

Se declara para que no se lea como cobertura completa.

- **La capacidad de corromper del mutante M2** (ACU-6). Su **supervivencia a la bateria completa es un numero ejecutado** (control verde, M1/M3/M4/M5/M6 cazados, M2 vivo; `acked_tick` 29 sano contra 28 con M2 en 5/5 semillas). Su capacidad de producir divergencia **no se consiguio**: la vuelta atras a foto completa cura el estado. Queda como **hipotesis**.
- **La causa del fallo intermitente de N5** (4 en 59 corridas). La ocurrencia esta medida; la causa no. Los 80 hashseeds fijos 0..79 pasan los 80, asi que el orden de hash **no la explica por si solo**. Hipotesis abierta: si los netids ausentes son altas, el defecto esta en `server.py`/`delta.py` y no en el banco — es lo que P2 predice.
- **El sesgo de posicion de 52A-3 en la medicion entregada**. Se midio con brazos identicos (0,93–1,15) pero **no es separable** dentro de las 10 corridas del banco tal cual.
- **Tiempos en el area acuse**: no se midio ninguno, porque ningun hallazgo de esa area es de latencia. Todas sus cifras son cuentas y bytes deterministas.
- **Absolutos de tiempo del area bucle**: declarados **no comparables** por su autor (8 procesos python concurrentes, mutante vivo de otro agente en `protocol.py:458`). Solo sus cocientes pareados valen.
- **Absolutos de tiempo del area lote y regresion**: maquina ~2,5x mas lenta que la del informe (BUCLE 28–48 ms contra 13,3 ms publicado), estado termico no controlado, portatil pasivo. Solo cocientes pareados.
- **La parte (a) de ACU-2** (64/300 divergentes, 1,771065 m): el refutador declara que **no la verifico** — esas cifras son prestadas de ACU-1 y necesitan el lazo delta+cliente. Solo se confirmo el mecanismo.
- **Cinco fallos fuera de la bateria de red** (`test_native`, `test_physics::TestN2`): artefacto de la copia aislada (`git archive` no lleva `motor_native.dll`), **no son regresion**.
- **El area documentos dejo `udp.py` mutado** una vez al matarla un timeout; restaurado con `git checkout`, arbol limpio al terminar. Es exactamente el riesgo que el docstring de `m54_mutantes_red.py` declara («un finally no sobrevive a un kill»).

---

## Que hay que arreglar antes de cerrar la fase

### Bloquea el cierre

1. **Aislar el arbol de las campanas de mutacion** (F-REG-01, 52A-8). Ningun numero de esta fase es creible mientras `git status --porcelain` pueda estar sucio a mitad de corrida: 0/2/4 FAILED en tres corridas seguidas del mismo commit. Toda campana sobre `git worktree add` o `git archive`, y el harness verifica limpieza antes y despues de cada agente. **Esto va primero porque condiciona la validez de todo lo demas.**
2. **Aislar por sesion el bucle de envio de `step_once`** (ACU-3, ACU-4). Es el unico defecto que congela el reloj del servidor dejando el mundo en marcha: 197/200 ticks perdidos, 197 datagramas con la misma etiqueta y estado distinto, sesiones inmortales. try/except por sesion, `send_errors` en el `TickReport`, baja tras N ticks.
3. **Reemitir N4 en el regimen normativo** (DOC-1). Publicar **1,373x** a `FRACCION_MOVIL = 0,717`, no 7,09x a 0,10. Sustituir `assert fotos_13 == fotos_51` por `assert fotos_13 > fotos_51` y **restituir el vigilante de fotos** que el diseno v2 proponia (1 contra 56 separa de sobra). Reconciliar o retirar el «+6,41 % precio de la autoridad».
4. **Retirar las dos frases falsas del 51** (ACU-1). «Sin creerse ningun numero escrito por el cliente» (`protocol.py:180-198`) y «El cliente ya no nombra ningun tick que el servidor se crea» (`test_net_acuse.py`) son falsas tal como estan escritas: sin atacante ninguno, un `write` que falla una vez produce 21/300 divergentes. Como minimo, declarar que N4 protege contra el payload y **no** contra la cabecera.
5. **Arreglar N7 o declararlo no arbitrante** (N7-MEDIA-SUSPENDE). Suspende al codigo correcto en 6 de 30 semillas. Muestreo que no colapse las posiciones, o banda derivada del propio oraculo.
6. **Cerrar el `or` de N5 y el lazo vacio** (DOC-4, N5-LAZO-VACIO). Quitar `or degradado["ratio"] > sano["ratio"]` — aprueba con el estadistico que la misma fase acaba de retirar — y anadir la guarda `if not fragmentos: raise` mas `assert sano['aplicados'] > 0`, porque el 17,5 % de las semillas produce un lazo en el que no viaja un byte.
7. **Declarar N3a y N3b** (DOC-2). O se ejecutan con `suelo_p50_ms` al lado, o se declaran recortados con el numero de lo que falta. La unica puerta de la fase no puede quedar en silencio. Dato para la decision: **sim/suelo = 0,9450**, por debajo del 1,5 exigido, asi que hoy no seria publicable — decirlo tambien.
8. **Renombrar los siete identificadores castellanos** (F-REG-02): `primera`, `secuencias`, `faltan`, `viejo` (server.py), `origen`, `lado`, `dentro` (interest.py). El §7 del propio diseno lo predijo y confio en una lectura manual que no se hizo. Trinquete: 0 de 7 cazados, EXIT=0.
9. **Corregir los numeros publicados que no reproducen**: memoria del registro del 51 (**3.957 KiB**, no «unos 30 KB» — 132x); vuelco de `sequence_newer` (**6,07 min** a 9 secuencias/tick, no 54,6 min — el margen publicado es 9x mayor que el real, y una partida real si llega); ventana del acuse (**4,0 ticks** a F=10, el 3,67 es el numero de F=9 arrastrado); y los 477/15.264 de `protocol.py` que deben ser **500/16.000**.

### Deuda declarable en el informe

10. **`connection_id` de 8 B** (ACU-2). Es el punto 13 de la revision de la Fase 13, ya aplazado una vez. Mientras no exista, escribir que el 51 supone un cliente que colabora y que un tercero puede dejar muda a una victima **27,31 minutos** con un solo datagrama.
11. **Cerrar la igualdad de N5 por los dos lados y sobre las dos columnas** (N5-CIEGO-A-LO-QUE-SOBRA, N5-NO-MIRA-ACCION). Baja prioridad **solo** porque la bateria heredada caza el equivalente en producto; el criterio sigue firmando «no diverge» sobre un cliente cuyo mundo crece 20,6x.
12. **`_record_sent` pisa en vez de anadir** (ACU-5): `setdefault(...).update(...)`, y acotar `tick_of_sequence` por su propio tamano. 1.990 secuencias huerfanas de 2.000 en el caso medido.
13. **Test de contenido de lo anotado** (ACU-6): comparar `missing_of_tick[T]` con las secuencias que `Connection.send` devolvio, igualdad de conjuntos. Diez lineas, cierra los tres mutantes de aritmetica. Y meter M2 en `m54_mutantes_red.py`.
14. **Cotas y regimenes de los tests** (ACU-8, N5-REGIMEN-BAJO-EL-NORMATIVO, F-REG-05): cota del mecanismo en vez del `64` magico; cliente que rebote en vez de clavarse contra el borde (hoy F=5 contra F=10 normativo, 158 vistos contra 628); `FRACCION_MOVIL` normativo en C7, que sigue midiendo a **16,4 B/cliente/tick** — el mismisimo regimen que P10 derribo.
15. **Escribir o retirar la campana de mutacion del 52a** (DOC-3). El commit afirma «4 mutantes, 0 sobreviven» y no existe el fichero. Es literalmente el reproche que esta fase le hace a la 12.
16. **Retirar la afirmacion de invarianza del reparto** (F-REG-04). El 77 % de la Fase 13 se movio a **63-64 %** y la atribucion de C7 de 3,5-4,4x a **1,43-1,76x**, y esta medido pareado que lo movio el **codigo** (cociente 52a/F13 = 0,54-0,60), no la maquina. Lo que sobrevive de aquella leccion es mas modesto: los cocientes pareados aguantan la maquina, no un cambio de codigo.
17. **Corregir el expediente del 52b**: `lote.stats.reset()` entre rodaje y rondas (11 rondas publicadas como 8; la vuelta atras pasa del 5 % al **7,2 %**); residuo con la definicion del §4/52(e) — tres partidas, **15-16,5 %**, que **desmiente** la banda 0,8-6,1 % del panel en vez de confirmarla; banda de N2 republicada con >=32 rondas (a 8 rondas el assert es flaky 1/30 y las bandas solapan; **a 32 rondas no solapan y falla 0/10**); y retirar la frase «independiente del numero de clientes» del §52b(a), que es falsa: **1,106 MiB por cliente, lineal**, y 8,00x mas memoria retenida que el bucle mandando bytes identicos.
18. **Precondicion o correccion del seam del delta** (52A-1). Latente hoy (`within_radius` no repite indices, medido en 2.968.552 pares) pero `DeltaEncoder.encode` es API publica sin precondicion declarada. Como minimo, quitar la palabra «oraculo» del docstring de `removed_by_scan` o hacerla cierta.
19. **Validar `ack_horizon` en `__init__`** (ACU-10): dos lineas que convierten un margen accidental (techo 257) en una restriccion declarada, antes de que alguien acepte la invitacion del §51 a ampliar la ventana.
20. **Erratas de expediente**: `last_message` sin consumidor de produccion (F-REG-03 — la forma de NET-2 reaparecida en el commit que la cerraba); docstring de `adopt` que promete el corruptor FAL-2 (F-REG-08); motivo del xfail de C4 con un 95 % que no sostiene nada (F-REG-07); «catorce mutantes» sobre una lista de 21 (DOC-13); «los tres criterios que la Fase 13 publico en verde» cuando su informe los publico con marca de aviso (DOC-15); «divergencia INFINITA» que es un centinela y sale en 2 de 5 semillas (DOC-16); absolutos del 52a publicados con banda contra la prohibicion del §3 y que no reproducen (**63,9 [41,1..74,5] ms** contra 25,39 [19,84..34,79] — 2,5x sin solape, mientras el **cociente reproduce clavado**: 0,5869 contra 0,5860).