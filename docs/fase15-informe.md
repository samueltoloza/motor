# Fase 15 — informe

**Cuatro subsistemas entregados y ninguno como se publicó.** La fase se abrió
con tres frentes; la revisión adversarial midió **64 hallazgos, 61 con número
ejecutado, y no tumbó ninguno de los 18 que pasaron por refutador**. Los once
bloqueantes están arreglados y la fase cierra con los criterios **rehechos**, no
con los que se escribieron.

Lo que esta fase acaba diciendo de sí misma: **los cinco criterios nuevos —N1 a
N5— no arbitraban**. Ninguno era falso; todos eran incomprobables o aprobaban el
código sin el mecanismo que existían para medir. La fase entregó mecanismo y
midió su propia sombra.

Diseño: [fase15-v2.md](design/fase15-v2.md), enmendado por
[su panel](design/fase15-v1-panel.md) — 19 bloqueantes. Revisión adversarial:
[fase15-revision.md](fase15-revision.md).

**CI local completo en verde**: `check.ps1 -Hardware` → **1.530 pasan, 1 saltado,
4 `xfail`** en 6:12 min, más los dos smokes. **+382 líneas de producción y +960
de instrumento**,
cociente **2,5×** — la mitad que el 9,8× de la Fase 14, y no por virtud: esta
fase tuvo que escribir producción para arreglar lo que la anterior dio por
cerrado.

Commits: `3d035ea..HEAD`.

---

## 1. Qué se entregó, y con qué criterio

| # | Subsistema | Módulo | Criterio |
|---|---|---|---|
| 55 | El instrumento | `games/colonia`, `m55_publicabilidad.py` | **N1 ✅ (rehecho)** |
| 56 | El marcado por entidad | `engine.net.delta` | **N2a ✗ NO SUPERADO** · N2b ⚠ |
| 57 | El lote reabierto | `m57_lote_con_marcado.py` | **✗ NO SE ENTREGA** |
| 58 | La sesión y la prueba | `engine.net.protocol`, `.server`, `.client` | **N3 ✅** · **N4 ✅** · **N5 ⚠** · **N6 ✅** |

`✅` obtenido · `⚠` sin veredicto, con el motivo · `✗` no superado

**N6 es nuevo y lo abrió la revisión**: agrupa los tres arreglos que estaban en
el código sin nadie que los ejercitara.

---

## 2. Los once bloqueantes, y qué se hizo con cada uno

### 2.1 Una sola autoridad sobre `acked_tick`

Era la raíz de tres hallazgos a la vez. El 58 añadió la prueba de recepción y
**no retiró el camino de cabecera**: `_absorb_acks` corría antes y solo podía
subir el valor, así que había dos autoridades sobre el mismo campo y ganaba la
que el cliente escribe. **ACU-1 de la Fase 14 seguía vivo dos fases después.**

Medido antes: `acked_tick = 9` con **cero ticks aplicados**, 5 de 5 semillas, y
el tick siguiente saliendo como delta de 59 B contra una base inexistente.

Hoy `_absorb_acks` escribe `delivered_tick` —*lo que el cliente dice*, que es
todo lo que un acuse de cabecera puede significar— y `acked_tick` lo decide solo
la prueba.

### 2.2 La prueba por XOR: una ficha por fragmento

La ficha del 58 era **por tick** y viajaba en la cabecera de los diez
fragmentos, así que un cliente que tirara todo `index != 0` la conseguía igual.
Medido por la revisión: **`acked_tick = 29 de 30` con cero mensajes
reensamblados**, y el coste del ataque **cae con la población** — 34,1 % del
tráfico a 200 entidades, 6,9 % a mil, **1,4 % a cinco mil**. Cuanto más
normativa la escena, más barato.

Hoy el servidor emite una ficha **por datagrama** y guarda el XOR; el cliente
devuelve el XOR de las del mensaje que aplicó. Falta un trozo, falta un sumando.
Cuesta los mismos 4 B y una llamada al CSPRNG por mensaje en vez de por
fragmento.

Reproducido con el cliente adversario: **30 de 90 datagramas aceptados (33,3 %),
0 mensajes reensamblados, `acked_tick = None`.**

### 2.3 El sabotaje de N3, con el código de hoy

El mutante `outgoing_token = 0` dejaba la batería en `rc = 0` con **cero
fallos**. Y el sabotaje escrito elegía `remote_sequence = 60_000`, un valor que
ningún atacante usaría: con los plausibles funcionaban **37 de 40**.

Hoy se barren las 40 secuencias con la ventana llena — **0 de 40 lo consiguen**,
y se publica al lado lo que el camino viejo le habría dado: `delivered_tick = 6`.

### 2.4 El testigo de N4, que tenía poder discriminante cero

`last_seen` se escribe **antes del `try` y antes de validar nada**. Con la sesión
indexada por dirección —el código exacto de antes del 58, el que la Fase 14 midió
en 0 de 198 órdenes aceptadas— el test decía 20 de 20 y pasaba.

El sabotaje ahora **corre** ese código, y los tres testigos se publican juntos:

| testigo | con `connection_id` | por dirección | ¿separa? |
|---|---|---|---|
| `last_seen` | 20 | 20 | **no** |
| `last_sequence` | 20 | 0 | sí |
| `stale_datagrams` | +0 | +20 | sí |

Arbitran los dos que separan. El primero se deja impreso para que se vea que no
vale.

### 2.5 El saludo: de amplificador a 0,867×

`connection_id = 0` era el generador gratis que el commit declaraba cerrado.
Medido por la revisión **sobre socket real**: un saludo de 26 B con dirección
falsificada sacaba **350.626 B en 301 datagramas — 13.485,6×** contra la víctima;
1.000 datagramas idénticos abrían 1.000 sesiones; y un primer mensaje fragmentado
abría **una sesión por fragmento**.

Tres cosas lo cierran: la sesión sin confirmar de una dirección **se reutiliza**,
un fragmento con `index != 0` **no abre nada**, y —la que importa— **no se manda
estado a quien no ha probado retorno de ruta**. Medido hoy: 200 saludos
falsificados → **1 sesión, 0 B de estado, 0,867× de amplificación**.

Eso cierra de paso la inundación de CPU que la revisión midió en **448,9×**
[354,3..517,4], con el presupuesto del tick agotándose a **11 saludos/tick =
5,7 KB/s**. Una sesión sin confirmar ya no entra en el bucle de producción.

**No es una cookie sin estado.** El estado por sesión sigue existiendo y por eso
hay `max_sessions = 200`. Una inundación desde muchas direcciones distintas sigue
gastando memoria hasta el tope. Se declara.

### 2.6 La fuga cuyo disparador era la conducta correcta

La poda de `tick_of_token` vivía **detrás de un `return` temprano** que mira
`missing_of_tick` — y un cliente honesto lo vacía en cuanto acusa. Medido:
crecimiento exactamente lineal, **1.000 fichas en 1.000 ticks, 960 podables sin
podar**, 100,2 B por entrada, **344 MiB por hora con 50 clientes**. Con pérdida
0,05 se quedaba en 42: **cuanto mejor iba la conexión, más fugaba**. Es la misma
inversión de régimen que NET-1 en la Fase 13.

Hoy la poda va antes del `return`. Medido con un cliente que recibe todo y habla
cada cinco ticks: **32 fichas vivas a los ticks 100, 200 y 400**, horizonte 40.

### 2.7 La colisión de pruebas, corruptor sin atacante

`tick_of_token[p] = tick` pisaba sin comprobar. Dos ticks con la misma prueba y
un acuse retrasado legítimo confirma el que no se aplicó — exactamente el fallo
que la prueba existe para impedir. Medido forzándolo: **adelanto de 33 ticks**.
Y la fuga anterior lo multiplicaba por **900**.

Hoy, cuando choca **se tiran las dos entradas** y se cuenta en
`token_collisions`. Perder una confirmación cuesta una foto completa; confirmar
el tick equivocado cuesta la partida. La prueba además **se consume** con `pop`,
lo que cierra de paso el reenvío de un datagrama capturado.

### 2.8 El camino de vuelta: una regresión que esta fase introdujo

El cliente adopta el `connection_id` una sola vez —tiene que ser así, si no un
tercero que salude desde su dirección le roba la sesión— y **no lo soltaba
nunca**. Medido pareado contra el commit padre `9a07f68`, idéntico en tres
semillas: HEAD daba 0 sesiones, 0 aplicados, **200 datagramas rancios** y ticks
hasta volver a jugar = **NUNCA**; el padre volvía en **1**.

No es deuda heredada: la introdujo el 58, en el mismo commit cuyo mensaje
presumía de que el test cazaba un agujero.

Hoy, tras `reconnect_after` ticks de silencio el cliente tira la conexión entera
—secuencias, ventana y reensamblador, no solo el identificador— y vuelve a
saludar. Medido: corte de 35 ticks con plazo de servidor de 20 → **17 ticks
aplicados después**, 1 reconexión, 0 rancios.

**Y el arreglo tenía su propio agujero**, que encontró la campaña de mutantes al
escribir el test: el guardián llevaba `and self.connection.connection_id`, y como
`_reconnect` pone el identificador a 0, **disparaba una sola vez**. Un cliente
cuyo saludo de vuelta se perdiera no reintentaba jamás. Corregido, y con contador
propio (`handshake_retries`) para no confundir «se perdió una partida» con «aún
no había empezado».

### 2.9 N1 descubre puertas en vez de leer un literal

El registro era un diccionario escrito **dentro del propio test**; nada lo ataba
al código. La revisión metió en `m56_diff.py` un `UMBRAL = 8.0` en milisegundos
con veredicto por absoluto: el banco imprimió **«N2a: SUPERADO» aprobando por
milisegundos** y el test pasó **6 de 6 sin tocar**. Era la misma «verificación
leyendo» que el panel había refutado, mudada de AST a literal.

Hoy: se descubre qué ficheros **publican un veredicto** —propiedad trivial de
reconocer, a diferencia de «cómo comparan», que el panel midió en 0 y 6 hallazgos
según quién lo implementara—, se **importan**, y se les exige declarar `PUERTAS`.
Siete bancos descubiertos. Y el umbral declarado va **literal** para poder
discrepar de la constante que el banco usa: con la declaración derivada de la
constante el mutante sobrevivía, y así se descubrió.

### 2.10 N2a: el estadístico correcto, y el suspenso que tapaba

La «banda» era el **p10-p90 de la muestra**: dispersión poblacional, que **no
encoge al medir más**. Medido: anchura 0,383 con n=12 y 0,329 con n=40, y **11 de
11 corridas SIN VEREDICTO**. Un criterio que no puede concluir por construcción
no es un criterio.

Con el IC bootstrap de la mediana pareada (20.000 remuestreos, semilla fija) el
veredicto existe:

```
cociente 0,6640x  ·  IC90 [0,6101 .. 0,7027]  (anchura 0,0926)
p10-p90 por ronda [0,4292 .. 0,8434]  ·  cv 21,3 %
N2a: NO SUPERADO   (umbral 0,60)
```

**El suspenso estaba ahí desde el principio**, tapado por una banda mal elegida.
El informe no dice «no se pudo medir»: dice **no superado a 40 rondas**.

### 2.11 La holgura de C10, que tenía tres valores

2,74 MB/s en el diseño, 1,16 cableado a mano en el test, 0,95 contando la
cabecera. Factor **2,36×** entre los dos primeros, y el porcentaje que N5
publicaba era 6,55 % o 2,78 % según a quién se preguntara. Los tres se calculaban
suponiendo que el coste del propio 58 no existía.

La causa raíz: **C10 medía carga útil**, no cable. Por eso publicó **8,84 MB/s
idénticos antes y después** de que el 58 subiera la cabecera un 86 %. Hoy
`protocol.wire_bytes()` es la única aritmética de cable del repositorio, C10 la
usa y arbitra contra ella:

```
carga util  8,84 MB/s  ·  EN EL CABLE 9,08 MB/s  (umbral 10,0)
la cabecera se lleva el 2,71 % del trafico
HOLGURA de C10: 0,92 MB/s   <- el unico denominador
```

N5 ya no tiene denominador propio: publica la fracción que el 58 añade al cable
—**6,13 %** medido sobre un servidor real— y la puerta es C10, en su banco.

---

## 3. Los dos números publicados que no reproducen

Se corrigen aquí porque los mensajes de commit no se pueden reescribir.

**El 1,0519× del 57 es falso.** Queda fuera del rango entero de 22 corridas de
dos revisores independientes. Reejecutado hoy con 32 rondas:

```
cociente lote/bucle 0,8798x  ·  IC90 [0,8087 .. 0,9836]  ·  control nulo 0,9151x
57: NO SUPERADO   (umbral 0,25)
```

La frase «el 56 se comió la ventaja del lote» **no se sostiene**. La conclusión
de fondo sí, y es más limpia: el lote compra ~0,88×, muy lejos de la puerta 0,25.
**No se entrega**, por la misma razón que en la Fase 14.

Y el «argsort lote 18 · bucle 50» cuenta **llamadas**, no trabajo: los dos brazos
ordenan 28.265 elementos por tick y el lote mueve 2,00× más bytes. El 18 es
`min(tick, B)`, no una propiedad del lote.

**El «la regla vieja no se contradice» del 55 tampoco.** Dos áreas de la revisión
reprodujeron al panel y no a mí; mis seis corridas contra un binario con p≈0,2 no
eran un desmentido. Reejecutado hoy, 8 corridas del mismo commit:

```
REGLA VIEJA: True 2 · False 2 · sin veredicto 4   -> CONTRADICE
REGLA NUEVA: True 0 · False 3 · sin veredicto 5   -> coherente
EL SUELO NO ESTABA EMPAREJADO en 5 de 8 corridas
```

Y el «de 8 de 8 fuera de banda a 3 de 6» era artefacto del denominador: contra su
propia ventana el desemparejamiento sale **5 de 8** hoy, y 11 de 11 en la medida
del refutador.

---

## 4. La campaña de mutantes

**Expediente ejecutable: [`benchmarks/m58_mutantes_sesion.py`](../benchmarks/m58_mutantes_sesion.py).**
Va al repositorio a propósito: esta misma fase reprocha a la 12 haber afirmado
«4 mutantes, 0 sobreviven» sin dejar con qué reproducirlo.

Doce mutantes, cada uno en un `git worktree --detach` con `PYTHONPATH` al `src` de
la copia y **con el árbol de trabajo volcado encima** — sin ese volcado la
campaña mide el commit anterior, que es como salieron «no aplica» los doce en la
primera corrida.

| mutante | veredicto | quién lo caza |
|---|---|---|
| `ficha-cero` | MUERE | el control del cliente honesto |
| `ficha-constante` | MUERE | la base no retrocede |
| `acu-1-resucitado` | MUERE | N3 con las 40 secuencias |
| `prueba-por-fragmento` | MUERE (9 fallos) | N3 y el acuse entero |
| `sesion-por-direccion` | MUERE | N4 |
| `saludo-generador` | MUERE | N4 con `connection_id = 0` |
| `fuga-de-fichas` | MUERE | N6 |
| `colision-pisa` | MUERE | N6 |
| `sin-reconexion` | MUERE | N6 |
| `n1-umbral-por-absoluto` | MUERE | N1 tras poner el umbral literal |
| `n1-sin-declarar` | MUERE | N1 por descubrimiento |
| `CONTROL-inocuo` | sobrevive | — (es el control) |

`git status` idéntico antes y después.

---

## 5. Deuda declarada

Lo que **no** se arregla, con su número.

- **El 56 no tiene productor en producción.** `DeltaEncoder(` = 0 en `src/` y
  `games/`; `engine.net` no aparece en `sys.modules` tras 630 frames de colonia;
  contadores `{'init': 0, 'encode': 0}`. El 59-60 % que el 56 dice haber quitado
  **no está quitado en el producto**. Es la forma de NET-2 un piso más abajo: o
  se cablea, o se declara prototipo de banco.
- **El contrato del 56 exige orden de fase** —«marcar **antes de serializar**»— y
  no está escrito ni comprobado. Medido: 10 entidades marcadas tras el `encode`
  del tick base dan **0 enviadas contra 10 por columnas y 10 divergentes
  permanentes**; con 300 mutadas tarde, 200 divergen para siempre si no se
  vuelven a mover. Mientras no haya productor no puede dispararse; en cuanto lo
  haya, es corruptor.
- **`modified` desalineado por orden pasa mudo**: 600 filas permutadas → viajan
  200 igual que en el caso correcto, pero **133 de menos y 133 de más, el 66,5 %
  del conjunto enviado erróneo**, sin excepción ni contador. (La desalineación
  por *tamaño* sí revienta con `IndexError`; esa mitad quedó refutada.)
- **N2b no caza su corruptor**: el mutante que hace que `encode` ignore
  `modified` en silencio pasa los 1.514 tests. El sabotaje es un `marcar=False`
  del propio banco, no un fallo que ninguna línea de `src` pueda cometer.
- **Tres puertas por absoluto de tiempo siguen vivas** —`partida_ecs_3ms`,
  `python_total_6ms`, `PRESUPUESTO_MS`— más `TICK_MS` en `test_net_client.py`,
  que **corre en el CI**. Cuatro declaradas, ninguna arreglada. Una decide el N
  sostenible del proyecto.
- **C14 publica 5,20×, que no reproduce** (5 corridas: 4,09..4,28). Y por la
  regla que esta fase impone a N2a quedaría sin veredicto: su banda por ronda
  cruza el umbral 2,0. Hoy la banda arbitra en N2a y no en C14.
- **C2 no ve la cabecera**: publica un suelo de 16 B y el suelo real en el cable
  pasó de 30 a **42 B (+40 %)**.
- **La foto completa de 20.000 entidades no cabe**: el tope real es
  255 × 1.170 = **298.350 B ≈ 17.545 entidades**, y no cabía tampoco antes del
  58. El número publicado (301.410 / 17.731) llevaba una fase obsoleto.
- **`sim_p50` de esta fase no es comparable** con el de las anteriores por el
  bloque de suelo intercalado. Si contamina el frame que mide **quedó SIN
  VEREDICTO**: cociente 0,9650 [0,6297..1,2983] en 14 rondas pares con inversión,
  con dispersión intra-brazo de 1,90× sobre el mismo commit.
- **El coste de CPU del 58 quedó SIN VEREDICTO**: `step_once` con prueba / sin
  prueba, 50 clientes, 16 rondas → **1,0522 [0,8710..1,2873]**, banda que cruza
  1,0.
- **Atacante on-path e inundación desde muchas direcciones**: fuera de alcance,
  escrito en el modelo de amenaza del banco. Lo primero exige cifrar el canal; lo
  segundo, una cookie con `HMAC(secreto, source, época)`.
- **`m52b_lote.py` se importa por ruta y ningún test del CI lo toca**
  (`grep BatchEncoder tests/*.py` = 0). El 57 apoya su conclusión sobre él.
- **Los controles nulos del 56 y del 57 corren siempre en última posición**,
  fuera de la inversión de orden. Barren 0,88-1,10 alrededor de un 1,00 teórico.
- **El §9 del diseño está mal atribuido** —cuenta cuatro artefactos de
  instrumento y son tres— y **la predicción falsable de alcance del §5 se
  retiró** al recortar los frentes: se cumplió de forma vacía.
- **La deuda de la Fase 12** (subsistema 44 y sus 17 hallazgos sin expediente)
  sigue intacta: se sacó del alcance por decisión del director.

---

## 6. Qué dice esta fase del proceso

Tres fases seguidas han terminado con la revisión adversarial encontrando que el
criterio **no medía lo que decía medir**: NET-2 en la 13, ACU-1 en la 14, y en la
15 los cinco a la vez. El patrón es siempre el mismo y ya tiene nombre propio:

**el mecanismo se escribe, el banco se escribe, y el banco se escribe contra el
mecanismo que uno acaba de poner en vez de contra el fallo que podría cometer.**

Lo que esta fase añade como defensa es la **campaña de mutantes obligatoria antes
de cerrar**: doce mutantes, cada uno un fallo concreto que el código podría
cometer, y un control inocuo que no debe morir. Tres de los arreglos de esta
fase —la fuga, la colisión, la reconexión— sobrevivieron a su primera campaña
porque **arreglé el código y no escribí el test**. Sin la campaña habrían entrado
en el informe como cerrados.

Y el arreglo de la reconexión llevaba dentro su propio agujero, que solo apareció
al escribir el test que faltaba. Un mecanismo sin sabotaje ejecutado no está
verificado, aunque lo haya escrito quien conoce el fallo.
