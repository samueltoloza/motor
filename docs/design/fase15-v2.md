# Fase 15 — El trabajo por par, la seguridad y el instrumento (diseño v2)

**La v1 no era implementable: 71 hallazgos, 19 bloqueantes, 11 en pie.** Panel de
seis jueces, 70 hallazgos con número ejecutado, 5 tumbados por refutación. Acta
en [fase15-v1-panel.md](fase15-v1-panel.md).

**El director recorta dos frentes**: el catálogo (UI y post) y la deuda de la
Fase 12. Quedan tres frentes y **cuatro subsistemas**, dentro de los cinco que la
aritmética del panel dice que caben.

Y de lo que queda, el panel derribó **las tres piezas centrales a la vez**: el
ataque del 56 no llega a su umbral, el testigo del 58 no cierra su ataque, y el
§1 —que reordenaba la fase— acierta en el acto y falla en la razón, bendiciendo
de paso lo más roto del documento.

---

## 1. Qué corrigió el panel

| # | Bloqueante | El número que lo demuestra |
|---|---|---|
| **P1** | **El inventario del muro describe el 40 % del problema.** La partida mayor es la **comparación de columnas**, no `searchsorted`; y «bajas 1,38 ms» es anterior al 52a, que ya cerró esa partida | Reparto de HOY, 12 rondas pares × 3 corridas: **columnas 59,1/60,0/59,0 %** —dentro, `cmp_pos` el 42,1–42,5 %—, searchsorted 21,0/20,6/21,1 %, argsort 16,2/16,4/16,3 %, **bajas 3,9/3,9/3,8 %** |
| **P2** | **Los tres ataques de la v1 no llegan a 0,35×**, prototipados por el juez y por un refutador independiente | Juez 0,9445 / 0,9284 / 0,7233× · refutador (3 semillas × 16 rondas pares) 0,6405 / 0,7464 / 0,8995×. Suelo del emparejamiento gratis: **0,45–0,60×**. Fallo por factor **1,8×–2,6×** |
| **P3** | **El testigo del 58 no cierra el ataque (b), y no por criptografía: por modelo de amenaza.** El atacante *es* el cliente de la sesión, o sea el titular legítimo de la clave. Firma su propia mentira | Dos clientes en un `Server` real, 30 ticks, 5 corridas, dispersión cero: **30/30 MACs falsificados aceptados**, `acked_tick` del atacante **29** contra **28** del honesto. Y con clave de sesión y **cero** ticks recibidos: 300/300 aceptados, `acked_tick` **65.535** |
| **P4** | **P3 la pasa su sabotaje y la suspende el código correcto** | Con el códec real —que **trunca**, `wire.py:228`— y σ = 0,6 m/tick, 5 semillas: **correcto 1,0000 cm SUSPENDE · sabotaje 0,9705 [0,9438..0,9804] PASA**. Separación 0,97× |
| **P5** | **`publicabilidad()` no es un listón independiente**, y el §1 de la v1 lo bendecía | True en **2 de 8** y **3 de 9** corridas sobre **código idéntico**, con motivo «estable» en **8 de 8**: el guardián no disparó nunca. Su margen es la resta de **dos p99 absolutos** —lo que la Constitución §4.1 prohíbe— y barre **132,54 ms** |
| **P6** | **La cota del §1 es otra**, y la razón escrita es falsa | `sim ⊆ python_total`, y en headless son **idénticos** (1,0000 en 3 de 3 corridas). Luego `sim/suelo ≡ 1/suelo_ajuste`, y como el calibrador converge a 0,9–1,1× del frame, **`sim/suelo ≤ 1,111` por construcción** — no «~1,0 jamás». Medido hoy: 1,0677 |
| **P7** | **`suelo_calibracion_convergio` certifica la SONDA, no el suelo publicado** | La banda se comprueba sobre 15 bloques de calibración; `suelo_p50_ms` se remide **después** sobre 600 y nadie vuelve a mirar. Medido: `suelo_ajuste` **fuera de banda en 17 de 32** con `convergio = True` en **32/32** |
| **P8** | **El ataque (a) no ahorra: es neutro** | «De 18 ordenaciones a 1» es falso en el bucle por cliente — son 50 fotos y 50 diffs, **1:1**. Ordenar al guardar cuesta 1,23–2,44 ms/tick contra los 1,68–2,68 que quita: **neto ~0,98×** |
| **P9** | **El ataque (b) no se puede indexar por índice de entidad** | `_diff` solo ve `NetId`, e `identity.py:186-190` declara por escrito que un array indexado por `NetId` «crece con la historia y no con lo vivo». Cota real: **312 KB a 15 s, 55 MB a 1 h** |
| **P10** | **El ataque (c) sale más caro y no ahorra filas** | Ahorro de ancho 2×, no 3×; comparación medida **B/A = 1,3114 [1,0240..1,8429]** (nulo 1,0000). Filas ahorradas en la escena normativa: **8 de 143.399 = 0,0056 %** |
| **P11** | **Dos errores de hecho sobre el propio proyecto** | La fase más grande **no es la 13** sino la **11** (16.359 líneas, 19 subsistemas); la 13 es la cuarta. Y los pares por tick son **28.340 [28.305..28.456]**, no 30.900 (−8,3 %) |

Y **cinco hallazgos que el panel tumbó**, que también hay que escribir: la
afirmación de que P2 nunca podría emitir veredicto (usaba el rango min-max como
si fuera la banda del estimador; con la mediana pareada que P2 define, el peor
emparejamiento da 0,3430 y **sí hay veredicto**), y cuatro más del acta.

---

## 2. Qué queda en la fase, y qué se recortó

| Frente | Subsistemas | Estado |
|---|---|---|
| El instrumento | **55** | Entra, **y crece**: se lleva `publicabilidad()`, que el panel midió roto |
| El trabajo por par | **56**, **57** | Entra, con **otro ataque**: los tres de la v1 están medidos y no valen |
| La seguridad | **58** | Entra, con **otro testigo**: el de la v1 no cierra su ataque |
| ~~El catálogo (UI, post)~~ | — | **Recortado por el director** |
| ~~La deuda de la Fase 12~~ | — | **Recortado por el director** |

Los dos recortes tienen además número del panel que los respalda: el bloom **no
es «ampliar `post.py`»** sino un cambio de grafo de frame —12 pases con destino
propio contra 1 compartido, con C0 y 85 tests de secuencia en el radio— y el
expediente de los 17 hallazgos de la Fase 12 **no es barato**: es una segunda
revisión adversarial completa sobre 3.641 líneas congeladas, con **28–70
hallazgos previstos** por densidad histórica.

**Cuatro subsistemas sobre tres frentes.** El §5 mantiene el orden de recorte,
ahora con un listón que cuenta lo que hay que contar.

---

## 3. Los parámetros normativos

Se heredan los nueve de la Fase 14 §3, **con dos correcciones medidas por el
panel**, y se añaden dos.

| Parámetro | Valor | Nota |
|---|---|---|
| Entidades · densidad · radio · tick · clientes | 20.000 · 0,347 ent/m² · 24 m · 20 Hz · 50 | Fase 13 |
| Latencia de acuse · F · B · fracción móvil | 2 ticks · 10 · 18 · 71,7 % | Fase 14 |
| **Pares cliente-entidad por tick** | **28.340 [28.305..28.456]** | **Corregido**: la v1 decía 30.900, un 8,3 % de más |
| **Datagramas por tick** | **332**, no 500 | **Corregido**: la carga real a F = 10 y 50 clientes |
| **Cuantización** | `int16`, escala 100, **truncado hacia cero** | **Corregido**: `wire.py:228` trunca, no redondea — la celda del cero mide **2 cm**, no 1. Sobre: **±327,67 m**, con **saturación** por `np.clip`, no envolvimiento |
| **Reparto del coste del diff** | columnas **59–60 %** · searchsorted **20–21 %** · argsort **16–19 %** · bajas **3,8–3,9 %** | **NUEVO.** Se publica en porcentajes y no en milisegundos: los ms derivan **1,57×** entre corridas y los porcentajes reproducen a **±1,5 puntos** |

Y **la retirada que la v1 ya proponía, ahora con la razón correcta**: ningún
criterio de esta fase usa un absoluto de `sim` como denominador. No porque el
suelo «no se distinga» —eso era falso— sino porque **`sim/suelo ≤ 1,111` por
construcción** y una puerta con esa cota no puede arbitrar nada.

---

## 4. Los subsistemas

### 55 — El instrumento, y ahora también `publicabilidad()`

La v1 declaraba tres cosas de instrumento. El panel encontró que **la que el
documento daba por buena es la que está rota**, así que el subsistema crece:

**(a) Retirar la regla `sim/suelo ≥ 1,5`**, con la cota correcta escrita:
`sim ⊆ python_total`, en headless son idénticos, luego el cociente es
`1/suelo_ajuste` y **no puede pasar de 1,111**. Es aritmética, no muestreo.

**(b) Arreglar `publicabilidad()`.** Da **True en 2 de 8** corridas sobre código
idéntico y declara «estable» en **8 de 8**: el guardián que existe para no emitir
veredictos inestables no dispara nunca. La causa está a la vista y es la que el
propio docstring dice haber arreglado en la Fase 6b: **el margen es la resta de
dos p99 absolutos**, y barre 132,54 ms sobre código idéntico. Se reformula como
**cociente pareado**, que es lo que la Constitución §4.2 prescribe.

**(c) Que `suelo_calibracion_convergio` diga la verdad.** Hoy certifica la
**sonda** —15 bloques— y el suelo se remide después sobre 600 sin volver a
comprobar la banda: **fuera de banda 17 de 32 veces con `convergio = True` en
32/32**. O se recomprueba sobre lo publicado, o el campo se renombra a lo que es.

**(d) El `_Quemador` de `s15_pared.py`**, que el panel encontró de paso:
conserva el calibrador **unidireccional** que la Fase 6b sustituyó e inyecta
hasta **1,882× su carga declarada** (objetivo 5 ms → 9,41 conseguidos), sin
publicar convergencia.

### 56 — El diff por par, con el ataque que toca la partida grande

**Los tres ataques de la v1 quedan retirados, los tres con su número** (P8, P9,
P10 del §1). Atacaban el 37 % del coste —y uno de ellos, las bajas, una partida
que el 52a ya había cerrado—.

**La partida grande es la comparación de columnas: 59–60 %.** Y lo que la hace
cara no es cuánto compara, es **que compara**: con B = 18 la base tiene ~9 ticks,
y a 71,7 % moviéndose por tick, para cuando se compara **casi todo ha cambiado**.
El diff hace 28.340 filas de trabajo para descubrir que ~99 % cambió.

**El ataque nuevo: no preguntar, que te lo digan.** Un `modified_tick` por
entidad, escrito por quien muta el estado, convierte la comparación en

```
cambió  <=>  modified_tick[e] > base_tick
```

Un entero contra un entero, en vez de 21 B de columnas por fila. Es la misma
forma que los dos hallazgos grandes del proyecto —`nearest` no era por candidato
sino por **materializar candidatos**; `global_poses_many` no era por hueso sino
**por llamada**— y aquí es: **el coste no es comparar, es no saberlo ya**.

El precio va declarado: alguien tiene que escribir `modified_tick`, y eso es
trabajo **O(entidades)** por sistema que muta, no O(pares). A la terna, 20.000
contra 28.340 — y una sola escritura vectorizada por sistema.

**Los riesgos de este ataque, dichos antes de medir:**

- **Un sistema que muta y no marca deja al cliente con estado viejo y sin
  error.** Es el corruptor de esta fase, y el criterio N2b existe para eso.
- **La granularidad es por entidad, no por campo.** Una entidad que cambia
  `accion` manda también su `pos`. Se mide cuántos bytes de más son.

### 57 — El lote, reabierto

Sin cambios respecto a la v1: **no se implementa nada**. El lote de la Fase 14
está verificado byte a byte en `benchmarks/m52b_lote.py`, y lo que lo dejó fuera
fue que el 73 % del coste era el diff. Con el diff más barato se vuelve a medir
contra la misma puerta que lo suspendió, `lote / bucle ≤ 0,25`, y si sigue sin
cumplir se cierra el asunto.

*(Aviso del panel que hay que escribir: el 73 % se midió sobre el `BatchEncoder`,
que la Fase 14 **no entregó**, mientras que el reparto del §3 y la puerta se
miden sobre el `DeltaEncoder`. Son dos codificadores, y el criterio dice sobre
cuál.)*

### 58 — La sesión y la ficha

**El testigo de la v1 queda retirado**, y la razón no es criptográfica: el
atacante del segundo ataque **es el cliente de la sesión**, o sea quien tiene la
clave. Un MAC con clave de sesión le deja **firmar su propia mentira** — medido,
30/30 falsificaciones aceptadas y un `acked_tick` **por delante** del cliente
honesto.

Lo que sí cierra ese ataque es que el cliente **no pueda producir lo que no
recibió**:

| Pieza | Qué cierra | Cómo |
|---|---|---|
| **`connection_id` de 8 B** | Un tercero que **no ve el tráfico** entra en la sesión de una víctima | Lo emite el servidor en el primer contacto y viaja en la cabecera; `source` queda solo para saber a dónde contestar |
| **Ficha por tick** | El cliente reclama ticks que no recibió | El servidor manda una ficha de 4 B **no predecible** con cada tick; el cliente la devuelve. Sin haberla recibido no puede producirla |
| **Base sobre lo APLICADO** | `protocol.py:442` mete la secuencia en `_received` **antes de reensamblar**, así que un tick a medias cuenta como recibido | El acuse se deriva de los ticks que el cliente **aplicó**, no de los datagramas que llegaron |

**El modelo de amenaza va escrito en el enunciado, no implícito:** esto protege
contra **un tercero que no ve el tráfico** y contra **un cliente que miente sobre
lo que recibió**. **No protege contra un atacante on-path**, que ve la ficha y el
`connection_id` en claro. Eso exige cifrado y sale de la fase.

**El primitivo va por nombre y con su número**, que el panel midió: `blake2s` con
clave cuesta **1,4064 ms** por 500 datagramas contra los **6,2806 ms
[2,66..17,45]** de `hmac-sha256` — **4,47× más barato**. Y el testigo se aplica
**solo en la dirección de entrada** (~50 datagramas por tick): **0,1679 ms**, el
0,34 % del tick.

El coste en bytes se publica **contra la holgura, no contra el presupuesto
entero**: +12 B sobre **332** datagramas por tick son 4,0 KB/tick = **79,6 KB/s**
contra los **2,74 MB/s** de holgura que C10 deja.

---

## 5. Dependencias, unidades y orden de recorte

```
55 (instrumento) ──> 56, 57   (sin el, sus puertas nacen sin veredicto)
56 (modified_tick) ──> 57     (el lote solo vuelve si el diff baja)
58 (sesion y ficha) ── independiente
```

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1 — el instrumento** | 55 | La última |
| **U2 — el muro** | 56, 57 | Segunda |
| **U3 — la seguridad** | 58 | **Primera** |

**El listón cuenta lo que hay que contar**, que es la corrección P11: **líneas
entregadas** (`src` + `tests` + `benchmarks`), no de producción. Las 294 de la
Fase 14 eran el **9,3 %** de su trabajo real, y con ese listón el ranking correcto
es F11 16.359 / 19 subsistemas · F10 13.637 / 11 · F12 10.224 / 15 · F13 6.617 / 8
· F14 3.164 / 4.

**Predicción falsable del muro**, reescrita con el suelo medido:

> **`diff_nuevo / diff_actual` ≤ 0,60**, pareado, a los parámetros normativos.

El 0,35 de la v1 queda retirado: el panel midió que **el suelo del emparejamiento
gratis es 0,45–0,60×**, o sea que ni haciendo la comparación de columnas
instantánea se llega a 0,35 mientras `searchsorted` y `argsort` sigan ahí. Un
umbral por debajo del suelo no es exigente: es inejecutable.

**Y la tercera rama que la v1 no tenía**: si el criterio sale **sin veredicto**,
la conclusión **no** es «hay que bajar a C». Es que no se pudo medir, y se dice.

---

## 6. Criterios de salida

**N1 — Ningún banco de esta fase se aprueba por un absoluto.** Cada banco publica
su `denominador` y su `umbral` en un diccionario, y **un test los recorre y falla
si alguno es un absoluto de tiempo**.
*Por qué cambió*: la v1 decía «verificado recorriendo los bancos», y el panel
midió que por AST **dos implementaciones razonables del mismo enunciado dan 0 y 6
hallazgos** sobre 54 ficheros, y **ninguna coge `m53_presupuesto_red.py:144`** —
justamente la regla que N1 existe para retirar. Un criterio que se comprueba
leyendo no es ejecutable.
*Y las tres puertas por absoluto que siguen vivas y la v1 no nombraba*:
`partida_ecs_3ms` (hoy **False**, con `sim` a 30,2264 ms — **10,1×** el umbral),
`python_total_6ms`, y `PRESUPUESTO_MS = 3.0` en `s13_cierre.py`, que decide el N
sostenible del proyecto. Entran en el alcance o se declaran fuera con su número.

**N2a — El diff por par baja.** Cociente pareado intra-proceso
`diff_nuevo / diff_actual` ≤ **0,60**, con control nulo publicado, alternando
muestra a muestra con inversión de orden, a los parámetros normativos y B = 18.
*Se publica el reparto en porcentajes*, antes y después, porque lo que decide la
fase siguiente es **qué partida queda arriba**.
*Regla de publicabilidad*: si la banda cruza el umbral, **sin veredicto** — y la
conclusión entonces no es «bajar a C».

**N2b — Ningún sistema muta sin marcar.** *El criterio que caza al corruptor de
este subsistema.* Sobre 300 ticks de la colonia, el conjunto de entidades cuyo
estado replicado cambió y el conjunto de las que tienen `modified_tick` nuevo son
**el mismo conjunto**, con **0** diferencias.
*Sabotaje*: un sistema que muta y no marca — el cliente se queda con estado viejo
**y ningún error lo nombra**, que es exactamente el fantasma al revés que la Fase
14 midió con las altas.

**N3 — La ficha no se puede fabricar.** Un cliente que **tiene la clave de sesión
y no ha recibido el tick** no consigue que su `acked_tick` avance.
*Sabotaje*: el testigo de la v1 —MAC con clave de sesión—, que hoy da **300/300
falsificaciones aceptadas** y `acked_tick` **65.535 con cero ticks recibidos**.
*Y el segundo sabotaje*: el tick con fragmentos a medias, que `protocol.py:442`
cuenta como recibido antes de reensamblar.

**N4 — Un tercero que no ve el tráfico no entra en la sesión ajena.** Conociendo
la dirección de la víctima: **0** datagramas aceptados en su sesión, y la víctima
sigue recibiendo su estado.
*Sabotaje*: el camino de hoy, que indexa por dirección — **0 de 198** órdenes
legítimas aceptadas tras un solo datagrama hostil.
*El modelo de amenaza va en el enunciado*: **el atacante on-path queda fuera**, y
el §8 lo declara.

**N5 — El precio de la seguridad, publicado.** Coste de CPU del primitivo por
tick y bytes añadidos, **contra la holgura de C10 (2,74 MB/s)**, no contra el
presupuesto entero. No es una puerta: es el número que la decisión necesita.

*(La v1 tenía ocho criterios; P6, P7 y P8 se van con los frentes recortados, y
P3 —la divergencia en centímetros— **se retira**: el panel midió que la pasa su
sabotaje y la suspende el código correcto, porque el disparador de envío es el
propio cuantizado y la divergencia queda acotada por el ancho del bin en los dos
brazos. Lo que ese criterio quería comprobar lo comprueba N2b, por conjuntos.)*

---

## 7. Riesgos declarados

| Riesgo | Estado | Mitigación |
|---|---|---|
| **`modified_tick` es un contrato que alguien tiene que cumplir** | Es el corruptor de la fase | N2b lo mide por conjuntos, no por confianza |
| **La granularidad por entidad manda campos de más** | Sin medir | Se publica cuántos bytes, y si es mucho la conclusión es que hace falta por campo |
| **El suelo de 0,45–0,60× puede no alcanzarse** | Medido por el panel | El umbral se fijó **en** el suelo, no por debajo. Si no se llega, hay veredicto de suspenso, no ambigüedad |
| **La ficha añade estado por sesión y por tick** | Sin medir | Entra en la cuenta de memoria del 51, que ya se corrigió una vez (3.957 KiB, no 30 KB) |
| **El atacante on-path queda fuera** | Declarado en N4 y §8 | Se dice qué ataque cierra y cuál no, en vez de vender autenticación |
| **`publicabilidad()` lleva roto desde la Fase 6b** | Medido: 2/8 y 3/9 sobre código idéntico | Entra en el 55. Es reincidencia de un fallo que un docstring afirma haber arreglado |
| **La máquina dispersa más de lo que el §7 de la v1 decía** | Medido: **2,1×** entre corridas consecutivas del mismo commit, **3,2×** contra la fase anterior | Ninguna puerta de esta fase es un absoluto de tiempo. La v1 afirmaba eso y era falso: tenía uno pareado de ocho |

---

## 8. Lo que queda fuera, dicho

- **El catálogo (UI y post)** y **la deuda de la Fase 12**, recortados por el
  director. Los dos con número que lo respalda: el bloom es un cambio de grafo de
  frame (12 pases contra 1) y el expediente de los 17 es una revisión adversarial
  entera (28–70 hallazgos previstos sobre 3.641 líneas).
- **El atacante on-path.** Ve la ficha y el `connection_id` en claro. Cerrarlo
  exige cifrado del canal, y eso es otra fase.
- **El subsistema 44 de la Fase 12**, con C12 y C13.
- **Predicción y streaming de zona**, por la razón medida de la Fase 13.
- **Las tres puertas por absoluto que N1 destapa** (`partida_ecs_3ms`,
  `python_total_6ms`, `PRESUPUESTO_MS`) si no caben: se declaran con su número en
  vez de arreglarse a medias.

---

## 9. La nota de proceso

La v1 abrió citando que la Fase 14 había aprendido a no ajustar un parámetro para
que el banco separe. El panel encontró que la v1 hacía algo peor y más difícil de
ver: **bendecir un instrumento sin ejecutarlo**. El §1 escribió que
`publicabilidad()` «sí es un listón independiente» — y da veredictos distintos
sobre el mismo código dos de cada ocho veces.

Es la cuarta vez que un número publicado resulta ser artefacto de su instrumento:
el `114,2×` de la Fase 11 que ningún banco producía, el suelo subestimado 4,96×
de la 6b, el cociente que valía ~1,0 por construcción de la 14, y ahora un
guardián de estabilidad que no dispara. La forma se repite y ya se puede nombrar:

> **Un instrumento que se cita sin ejecutarlo se hereda con sus defectos.** La
> regla 13 de la Fase 14 —un resultado que solo existió en su sesión no cuenta—
> tiene esta gemela: **una garantía que no se ha visto disparar no es una
> garantía.**
