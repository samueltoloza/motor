# Fase 14 — informe

**Cuatro subsistemas entregados de cinco. Tres criterios limpios, uno con el
alcance recortado y dicho, dos SIN VEREDICTO y uno no superado — el que la fase
había prometido como su razón de ser.**

La fase se abrió para cerrar la deuda de red de la Fase 13: que los bancos midan
el producto, y que el producto quepa en el tick. Lo primero se consiguió. Lo
segundo **no**, y la razón es que la tesis con la que se abrió era falsa: el muro
no era la forma del bucle.

Diseño: [fase14-v2.md](design/fase14-v2.md), enmendado por
[su panel de seis jueces](design/fase14-v1-panel.md) — 54 hallazgos, 13
bloqueantes. Revisión adversarial: [fase14-revision.md](fase14-revision.md) —
**61 hallazgos**, 58 con número ejecutado, **5 corruptores confirmados**, y de
17 que pasaron por refutador **solo 1 quedó tumbado**.

**1.493 tests** con `--hardware`, 1 saltado, 4 `xfail`.
**294 líneas nuevas de producción y 2.870 de instrumento** — un cociente de
**9,8×** que describe la fase entera mejor que cualquier frase.

Commits: `b0ee541..cb7c9c5`.

---

## 1. Qué se entregó

| # | Subsistema | Módulo | Criterio |
|---|---|---|---|
| 52a | El bucle arreglado | `engine.net.delta`, `.protocol` | (línea base de N2) |
| 54 | Barrido de mutantes de la 13 | `tests/test_net_barrido.py`, `benchmarks/m54_mutantes_red.py` | — |
| 51 | El acuse cableado | `engine.net.server`, `.protocol` | **N4 ✅** |
| 53 | Los bancos, sobre el producto | `tests/test_net_producto.py`, `engine.net.interest` | **N5 ✅** · N6 ⚠ · **N7 ✅** |
| **52b** | **Codificación por lotes** | `benchmarks/m52b_lote.py` | **N2 ✗ — NO SE ENTREGA** |
| — | El presupuesto de red | `benchmarks/m53_presupuesto_red.py` | N3a ⚠ · N3b (medición) |

`✅` obtenido · `⚠` sin veredicto, con el motivo · `✗` no superado

**El 52b sale por la puerta que el diseño le dejó abierta.** El §6 de la v2
escribió, antes de tocar una línea: *«`52b / 52a` ≤ 0,25 … si no se cumple, la
52b no se entrega»*. Salió **0,67×–0,85×**. El código es correcto y está
verificado byte a byte, así que no se borra —vive en `benchmarks/` con su
medición— pero no entra en producción.

---

## 2. Los números

Máquina de referencia: i7-1065G7 + Iris Plus, portátil pasivo, **estado térmico
no controlado**. Parámetros normativos de la fase (§3 del diseño v2): **20.000
entidades · 0,347 ent/m² · radio 24 m · tick 20 Hz · 50 clientes · latencia de
acuse 2 ticks · F = 10 fragmentos · B = 18 bases distintas · 71,7 % moviéndose**.

Los tres últimos son nuevos, y los tres entraron porque **el panel midió que sin
ellos un criterio se aprobaba solo**.

### N1 — El lote y el bucle producen los mismos bytes ✅*

**0 divergencias** sobre 8 ticks × 50 clientes a B=18, con la base inyectada y el
orden de las bajas canonizado. Los caminos se ejercitan: 11.433 altas, 11.216
bajas, y 350 de 350 pares con al menos una baja.

**El hueco declarado**: el enunciado pide 300 ticks × 50 clientes = 15.000 pares
y se ejecutan **400** — 1/37 del alcance—, y de esos el **52,3 %** son fotos
completas donde los dos brazos coinciden trivialmente. La igualdad sobre el
camino delta descansa en **191 paquetes**. Lo midió la revisión adversarial.

### N2 — El coste de serializar ✗ **NO SUPERADO**

```
cociente pareado lote / bucle ARREGLADO, B = 18, 71,7 % moviendose
  BUCLE (con el 52a dentro):  13,2753 ms
  LOTE:                        8,8889 ms
  cociente:                    0,6696x - 0,8523x segun corrida  (umbral 0,25)
  control nulo:                0,9832x
```

Y el desglose, que es el resultado de verdad de la fase:

| partida | ms | % |
|---|---|---|
| **diff vectorizado** | 85,13 | **73 %** |
| conversión en lote | 10,56 | 9 % |
| rebanado por cliente | 11,24 | 10 % |
| vuelta atrás a la foto | 6,06 | 5 % |

*(La revisión corrigió el instrumento: los `perf_counter` cuestan el 0,056 % y el
trabajo sin cronometrar el 1,9 %, así que el 73 % es un **73,9 %** real. La
atribución sobrevive.)*

### N3a — La puerta ⚠ **SIN VEREDICTO**, y N3b la medición

```
sim normativo: games.colonia 20000 --headless (fisica ON), fijado POR COMANDO
  sim   p50: 19,1703 ms
  suelo p50: 20,8315 ms   ->  sim/suelo = 0,9203   (la regla exige >= 1,5)
  interes:       4,9000 ms
  serializacion:12,0319 ms

  N3a (PUERTA)   serializacion/sim = 0,6276x   contra 0,35  ->  SIN VEREDICTO
  N3b (MEDICION) red/sim = 0,8832x · interes/sim 0,2556x
```

**Lo que impide publicar la puerta es la regla del §4 —el suelo de plataforma no
se distingue de la simulación— y no la aritmética.** Con el `sim` fijado por
comando el interés vale **0,2556×**, no los 0,84× con los que el panel declaró la
puerta matemáticamente imposible. Las dos cosas se dicen: el panel acertó al
partir el criterio en dos, y su número no reproduce.

**Y esto no se ejecutó hasta la revisión adversarial**, que midió que N3a —la
**única puerta** de la fase— no existía en ningún test ni banco. Se escribió
después, y por eso está aquí.

### N4 — La base la decide el servidor ✅

```
cliente que acusa siempre el tick 0 · 60 ticks · 71,7 % moviendose
  SABOTAJE (base del mensaje del cliente, camino de la F13): 310.370 B · 56 fotos
  CON EL 51 (base de los acuses del servidor):               226.043 B ·  1 foto
  bytes 1,37x  ·  fotos 56x
```

**El vigilante es la fracción de fotos completas**, restituido tal como el panel
lo había propuesto. Ver el §5: el motivo por el que llegué a escribir que no
servía es el hallazgo más incómodo de la fase.

**El hueco declarado, y es grande**: el 51 quita el camino *por la carga*; el de
la **cabecera** sigue abierto porque `ack` y `ack_bits` los escribe el cliente. Y
no hace falta un atacante — basta con que el `write` del juego falle una vez:
**21 de 300 ticks divergentes**, peor error **1,165005 m**, con la sesión viva 36
ticks después en 4 de 5 semillas. Lo cierra un testigo no predecible, que esta
fase **no** implementa.

### N5 — C6 sobre el producto ✅

```
lazo real (servidor + transporte + cliente), 300 ticks, 20 % de perdida,
mediana 9 fragmentos por paquete — no el simulacro de uno
  CORRECTO   aplicados 38 · divergencia 0,000000 m · inservibles 0
  SABOTAJE   aplicados 66 · divergencia INFINITA
  DEGRADADO  aplicados 37 · divergencia 0,000000 m, ratio peor
```

**El separador es la divergencia y no la tasa**, y el banco publica por qué: el
sabotaje **aplica más ticks que el correcto** —37,3 % contra 29,0 %— porque manda
deltas más pequeños, caben en menos fragmentos y sobreviven mejor a la pérdida.
El estadístico que C6 usaba premiaba mandar menos, y mandar mal es mandar menos.

### N6 — C3 con latencia y pérdida ⚠ **SIN VEREDICTO**

```
  CORRECTO: 0,9382     SABOTAJE: 0,7327     (umbral heredado 0,85)
```

El sabotaje **pesa menos** que el camino correcto, porque calcular el delta
contra una base que el cliente no tiene produce paquetes más pequeños
precisamente por estar mal. Mover el umbral no arregla el signo. Se emite como
medición, y el mecanismo lo juzga N5 por divergencia. Reproduce el número del
panel casi exacto (0,9339 / 0,7320).

*(La revisión comprobó que no depende de la semilla: 8 semillas útiles, 0/8
fallan, margen +0,2055 … +0,2518.)*

### N7 — C5 en el borde ✅

```
50 clientes en el filo y en la esquina, oraculo de FUERZA BRUTA O(n·k)
  camino sano:            0 de mas / 0 de menos
  radio infinito:   991.633 / 0
  solo el mas proximo:    0 / 8.317
  CIEGO EN EL FILO:  20.405 / 2.410   <- sobrevive a la bateria de la Fase 13
```

Y la banda **derivada, no heredada**: ±5 % en el filo (sigma 1,29 %) y ±9 % en la
esquina (sigma 2,75 %), con **0 de 30 semillas fuera** en las dos escenas.

El ±5 % uniforme suspendía al código correcto en 6 de 30, y por **dos** razones
—solo una la vio el panel—: las posiciones colapsaban por un `np.clip`, y sobre
todo **los 20.000 entes son la misma realización para todos los clientes**, así
que promediar clientes no cancela la fluctuación del mundo.

---

## 3. El panel y la revisión

| | panel del diseño | revisión adversarial |
|---|---|---|
| Hallazgos | 54, 53 con número | **61**, 58 con número |
| Bloqueantes / corruptores | 13 | 5 corruptores confirmados |
| Pasaron por refutador | 12 | 17 |
| **Tumbados** | 9 refutados o degradados | **1** |
| Sin refutar por recorte | 20 | 10 |

**Que la revisión solo tumbara uno de diecisiete significa que los hallazgos eran
sólidos**, y contrasta con la Fase 13, donde los refutadores tumbaron 2 de 26 y
movieron gravedades en los dos sentidos. Aquí las nueve gravedades movidas fueron
**todas a la baja**, y ninguna al alza.

**Los cinco corruptores, y los nueve bloqueantes, están arreglados** antes de
este informe. Los dos que más pesaban:

- **El envío no estaba aislado por sesión.** La entrada sí lo estaba desde la
  Fase 13, y por eso el defecto se leía como cerrado. Un `state_for` que lanza
  congelaba `self.tick` mientras el mundo seguía avanzando: **197 de 200 ticks
  perdidos**, 197 datagramas con la misma etiqueta y estados distintos, y
  sesiones inmortales porque `_drop_silent` no llegaba a correr.
- **La foto completa a 20.000 entidades no cabe en el tope de fragmentación**
  (17.731 con 17 B/entidad) y tiraba el tick.

**Campaña de mutación: 25 mutantes, ninguno sobrevive**, sobre un árbol aislado.

---

## 4. Deuda declarada

| # | Deuda | Por qué |
|---|---|---|
| 1 | **N2 no superado**: 0,67–0,85× contra 0,25 | El lote no entra en producción. Vive medido en `benchmarks/m52b_lote.py` |
| 2 | **N3a sin veredicto**: `sim/suelo` = 0,9203 | El suelo de plataforma no se distingue del `sim`. Sin un `sim` publicable no hay puerta que medir |
| 3 | **N6 sin veredicto**: el sabotaje pesa menos que el correcto | Un umbral sobre bytes no puede juzgar esto, y moverlo no arregla el signo |
| 4 | **El 51 no autentica**: `ack`/`ack_bits` los escribe el cliente | Un `write` que falla una vez da 21/300 divergentes. Falta un testigo no predecible |
| 5 | **`connection_id` de 8 B** | Un tercero deja muda a una víctima **27,31 minutos** con un solo datagrama. Es el punto 13 de la revisión de la Fase 13, aplazado por segunda vez |
| 6 | **N1 se ejecuta a 1/37 de su alcance** | 400 pares de 15.000, y el 52,3 % son fotos donde los brazos coinciden trivialmente |
| 7 | **`was_acked` y `latest_acked` siguen sin consumidor** | API pública muerta. Hay un test que lo fija hasta que se cablee o se borre |
| 8 | **N5 no comprueba lo que SOBRA en el cliente** | El mundo del cliente puede crecer 17–20× con divergencia 0,000000. Lo caza la batería heredada, no N5 |
| 9 | **`_record_sent` pisa en vez de añadir**, y `tick_of_sequence` no se acota por tamaño propio | 1.990 secuencias huérfanas de 2.000 en el caso medido |
| 10 | **`ack_horizon` sin validar**: techo accidental de 257 | Forzado a 1.000, hay 4.464 secuencias con dos dueños y ticks inconfirmables |
| 11 | **Las cotas y regímenes de varios tests siguen fuera de la normativa** | C7 mide a 16,4 B/cliente/tick, el mismo régimen que el panel derribó |
| 12 | **19 hallazgos medios y leves de la revisión sin refutar** | No pasaron por adversario y no tienen el mismo estatus |
| 13 | **La deuda de la Fase 13 que esta fase no asumió** | `_apply` atómico, las 4 decisiones de escribir, el techo irreproducible de C7 |
| 14 | **La deuda entera de la Fase 12** | Subsistema 44, C4 y C14, y sus 17 hallazgos sin expediente |

---

## 5. Qué aprendió esta fase

### La tesis con la que se abrió era falsa, y el desglose lo dice

El §2 del diseño decía: *«50 clientes deben serializarse con las mismas llamadas
que uno»*, por analogía con `global_poses_many` de la Fase 11. Pero allí el eje
**colapsaba** —cien personajes se posan con las mismas 16 llamadas— y aquí no:
el **73 %** del coste es el **diff**, o sea trabajo por **par cliente-entidad**, y
agrupar llamadas no lo quita. Reunir las columnas —lo que el diseño optimizaba—
cuesta el **0,8 %**.

El muro no es la forma del bucle. Es el trabajo por par, y ahí es donde tiene que
apuntar la fase siguiente.

### El modo de fallo dominante no mutó: RETROCEDIÓ

La Fase 13 cerró diciendo que el modo de fallo había pasado de *«el banco elige el
caso donde su defecto es indetectable»* (hasta la 11) a *«el banco mide un
simulacro del producto»* (la 13). Esta fase arregló lo segundo — y cometió lo
primero.

**N4 se publicó en 7,09× midiendo con el 10 % de las entidades moviéndose.** En
el 71,7 % que el §3 declara normativo sale **1,373×**. Y el vigilante de fotos
que declaré «tampoco separa» **sí separa** ahí: 56 contra 1, así que la
«corrección medida al panel» que el commit del 51 celebraba era **mía y estaba
mal**.

Es la regla 7 de la Constitución —*la escena es parte del criterio*— incumplida
por quien la estaba citando en el mismo fichero. No hizo falta mala fe: elegí la
fracción «para que el delta valiera», que es exactamente cómo se elige una escena
por su resultado sin darse cuenta.

**La lección operativa**: un parámetro normativo no se ajusta para que el banco
separe. Si a la fracción normativa el criterio no separa, el resultado es que no
separa.

### Dos defectos de proceso, los dos míos

- **Las campañas de mutación corrían sobre el árbol compartido.** Tres corridas
  de la misma batería en el mismo commit dieron **0, 2 y 4 fallos**, y un agente
  dejó `udp.py` mutado al morir por timeout — un `finally` no sobrevive a un
  `kill`. Ahora el barrido levanta su propio `git worktree` y comprueba que no
  tocó el repositorio.
- **El commit del 52a afirmaba «4 mutantes, 0 sobreviven» sin expediente.** Corrí
  la campaña desde un directorio temporal y no la guardé. Es literalmente el
  reproche que esta fase le hace a la Fase 12 con sus 17 hallazgos sin escribir,
  cometido en la misma fase que lo denuncia.

Los dos comparten forma: **un resultado que solo existió en la sesión que lo
produjo**. Es el mismo error que el paso 7 del proceso arregló para los commits
—una fase que solo existe en una máquina no está cerrada— aplicado ahora a las
mediciones.

### Lo que sí funcionó, y conviene repetir

- **La igualdad byte a byte contra el código que ya está en producción** (N1). Es
  lo que permitió comparar dos codificadores sabiendo que eran el mismo
  codificador, y sin ella el 0,85× de N2 no significaría nada.
- **Publicar la predicción falsable antes de medir.** El §6 escribió el umbral y
  la consecuencia —«si no se cumple, no se entrega»— y cuando salió que no, la
  decisión ya estaba tomada y no hubo que negociarla con el resultado delante.
- **Poner los dos brazos en el módulo y no en el test** (`removed_by_scan`,
  `visible_blind_at_edge`). Un criterio no puede reescribir la función que juzga.
- **La revisión en un solo pipeline con la refutación dentro.** La Fase 13 la
  partió en dos tandas porque los refutadores se perdían al final; aquí van
  interleaved por construcción y corrieron los 17.
