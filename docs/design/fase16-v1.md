# Fase 16 — diseño v1

**El par cliente-entidad con la escalada de la Constitución §3, las cuatro
puertas por absoluto, la deuda de la Fase 12 y el catálogo.** Cinco frentes por
decisión del director.

Este documento es el paso 1 del proceso. No hay una línea de código escrita, y no
la habrá hasta que el panel lo juzgue.

---

## 1. De dónde sale esta fase, y por qué ahora

La cadena está medida y cada eslabón corrigió al anterior:

| Fase | Qué dijo | Qué midió la siguiente |
|---|---|---|
| 13 | «el muro es un `encode` de Python por cliente y tick» — la **forma del bucle** | falso |
| 14 | el muro es el **trabajo por par cliente-entidad**: 73 % del coste es el diff, contra el 0,8 % de reunir columnas | agrupar llamadas compra **0,67–0,85×** contra una puerta de 0,25 |
| 15 | quitar la comparación de columnas con marcado por entidad | **0,6640×**, IC90 [0,6101..0,7027], puerta 0,60 → **NO SUPERADO**. Y el lote reabierto, **0,8798×** [0,8087..0,9836] contra 0,25 |

**Eso es exactamente lo que la Constitución §3 exige antes de bajar de nivel:**
un perfilado que descarte *el rediseño algorítmico* y *la vectorización*. Los dos
caminos algorítmicos están probados y medidos, con su intervalo y su control
nulo. Es la primera vez en dieciséis fases que el proyecto tiene derecho a
plantear la escalada, y el diseño no la da por hecha: §4.2 la ordena en tres
peldaños y **predice que el primero basta**.

Lo que sigue sin caber, para que el objetivo esté a la vista:

```
tick de 50 ms a 20 Hz, terna normativa, 50 clientes
  interes   4,7 ms  ·  delta 14,2 ms  ->  18,8 ms de red, 37 % del tick
  y la simulacion todavia sin correr
C4 (red/sim) = 13,67x contra una puerta de 0,35
```

---

## 2. Lo que esta fase NO puede repetir, y es normativo

La revisión de la Fase 15 midió que **sus cinco criterios nuevos aprobaban el
código sin el mecanismo que existían para medir**. Quitar la ficha del cable
dejaba la batería entera en `rc = 0`.

Por tanto, y sin excepción en esta fase:

> **Todo criterio entra con su mutante en `benchmarks/m59_mutantes.py`, y el
> mutante corre ANTES de dar el criterio por cerrado.** Un criterio cuyo mutante
> sobrevive no está entregado, aunque el mecanismo esté escrito y el test en
> verde.

Y las tres reglas que la 15 dejó en la Constitución §4 se aplican desde la
primera medición, no al revisarlas:

- La banda de un criterio es el **IC bootstrap de la mediana pareada**, no el
  p10-p90 de la muestra. El segundo no encoge al medir más y deja el criterio sin
  poder concluir por construcción.
- Un criterio se comprueba **contra el fallo**, no contra el mecanismo.
- Un registro escrito a mano no ata nada: quien publica veredicto **declara** su
  puerta y la declaración se contrasta con la constante que el código usa.

---

## 3. Parámetros normativos

Los mismos de la Fase 15, revalidados y con las dos correcciones que su revisión
obligó:

| Parámetro | Valor | Nota |
|---|---|---|
| Entidades | 20.000 | |
| Densidad | 0,347 ent/m² | lado 240 m, celda 12 m |
| Radio de interés | 24 m | |
| Clientes | 50 | |
| Frecuencia | 20 Hz — tick de 50 ms | |
| Fracción móvil | **71,7 %** | *no se ajusta para que el banco separe* (regla 11) |
| Bases distintas | B = 18 | de `0,8^F` con F = 10 |
| Pares cliente-entidad | **28.311/tick** medidos | |
| Datagramas | **336/tick** | 332 era la cuenta con la cabecera vieja |
| Fragmentos por cliente | F = 10 | |

**Máquina y estado térmico:** i7-1065G7, 16 GB, iGPU Iris Plus, Windows 10,
CPython 3.14.6 (GIL). Portátil pasivo, **térmica no controlada**. Deriva medida
en la fase anterior: hasta **2,0×** sobre el mismo commit. Por eso ningún
absoluto de esta fase es normativo por sí solo.

**Medir CPU siempre `--headless`.** Con la iGPU dibujando, la contención de bus
multiplica la simulación por ~4 y se mide la plataforma.

---

## 4. Los cinco frentes

### U1 — El 56, cableado en producción (**precondición**)

La revisión de la Fase 15 lo midió: `DeltaEncoder(` = **0** en `src/` y `games/`,
`engine.net` **no aparece en `sys.modules`** tras 630 frames de colonia, y los
contadores de `__init__`/`encode` marcan `{0, 0}`. **El 59-60 % que el 56 dice
haber quitado no está quitado en el producto.** Es la forma de NET-2 un piso más
abajo.

Optimizar el par sin cerrar esto sería optimizar un banco, así que va primero y
bloquea a U2.

Dos piezas:

1. **Un productor de marcas en la colonia.** Los sistemas que mutan posición,
   acción, fatiga y carga escriben `modified[quienes] = tick`. Se hace en el
   sistema, no en un barrido posterior: un barrido que compare columnas para
   deducir quién cambió es exactamente el coste que el 56 vino a quitar.
2. **El servidor pasa `modified` a `state_for`.** Hoy el `Server` no lo conoce.

**El contrato que hay que escribir y comprobar**, y que hoy no existe: no es
«quien muta, marca», es **«quien muta, marca ANTES de serializar»**. Medido por
la revisión: 10 entidades marcadas tras el `encode` del tick base dan **0
enviadas contra 10 por columnas y 10 divergentes permanentes**; con 300 mutadas
tarde quedan **200 divergentes para siempre** si no vuelven a moverse. Hoy no
puede dispararse porque no hay productor; en cuanto lo haya, es corruptor.

**Criterios de salida:**

- **P1 — el marcado corre en el producto.** Con `games.colonia 20000 --headless`
  durante 300 ticks: `engine.net` en `sys.modules`, y los contadores de
  `DeltaEncoder.encode` ≥ 1 por cliente y tick. **Sabotaje:** un mutante que hace
  que el juego no marque tiene que dejar entidades divergentes en el cliente —se
  publica cuántas—, no simplemente pasar más lento.
- **P2 — el orden de fase se comprueba.** Un sabotaje que mute **después** del
  `encode` con la marca del tick base tiene que fallar el criterio. Publicar las
  divergentes permanentes y las que se autocuran al volver a moverse.
- **P3 — `modified` desalineado no pasa mudo.** La revisión midió que
  desalinearlo **por orden** —mismo tamaño, permutado— manda el **66,5 % del
  conjunto erróneo** sin excepción ni contador. `encode` valida forma, y hay un
  modo de verificación que calcula también el conjunto por columnas y afirma
  igualdad.

### U2 — El par cliente-entidad, con la escalada §3

**El requisito previo está cumplido y se cita, no se supone**: §1 de este
documento. Los dos caminos algorítmicos están medidos, con IC y control nulo.

**Qué queda dentro del diff cuando el marcado ya funciona.** El reparto medido en
la Fase 15 (con el caveat de instrumentación de su propia revisión: la
instrumentación por partida infla las pequeñas, y tres de cuatro bandas cayeron
fuera de los ±1,5 puntos prometidos, con desviación máxima 4,4):

| partida | % del diff |
|---|---|
| comparar columnas | 54,8–57,4 % ← **lo que el 56 quita** |
| `searchsorted` (emparejar ids con la base) | 16,2–17,0 % |
| `argsort` | 13,5–15,0 % |
| el resto | ~12 % |

O sea: quitado el 56, **lo que queda es el emparejamiento**, y eso es trabajo por
par que no colapsa en un eje.

**La escalada, en tres peldaños y en este orden.** Se sube uno solo si el
anterior no llega:

1. **Vectorizar el eje que no colapsa.** Hoy son 50 llamadas a `searchsorted`
   por tick, una por cliente, sobre 50 bases distintas. La hipótesis es que las
   18 bases distintas —no 50— permiten **una llamada por base** con los ids de
   todos sus clientes concatenados, y que el reparto posterior es un `split` por
   offsets. Si la hipótesis vale, son 18 llamadas y no 50, y sobre arrays 2,8×
   más largos.
2. **Cython o mypyc**, con el módulo puro conservado.
3. **C**, con la frontera en `engine.native` —la única autorizada a `ctypes`— y
   el camino puro **conservado como oráculo**, no borrado.

**La predicción falsable de este frente, escrita antes de medir:**

> **El peldaño 1 basta.** Si `vectorizado / actual` ≤ 0,50 pareado, la fase **no
> baja de nivel** y U2 se cierra ahí. Si sale > 0,50, se sube al peldaño 2 y se
> publica el número que lo obligó.

Lo pongo por escrito porque el sesgo de esta fase es querer bajar a C: es el
trabajo más interesante y el que más se parece a un logro. Un cociente de 0,50
sin bajar de nivel vale más que uno de 0,30 con 600 líneas de C que mantener.

**Criterios de salida:**

- **P4 — el cociente.** `nuevo / actual` sobre el diff completo, pareado
  intra-proceso, rondas pares con inversión, **IC90 bootstrap de la mediana
  pareada** y control nulo publicado. Puerta: **≤ 0,50**. Si el IC cruza 0,50 se
  emite **sin veredicto** con el motivo, y no se llama entrega.
- **P5 — el oráculo.** Igualdad **byte a byte** contra el camino puro sobre 300
  ticks con B = 18 y 20 % de pérdida, contando cuántos de esos paquetes son
  **delta** y cuántos foto completa — la revisión midió que 7 de 8 lo eran, y sin
  ese recuento la igualdad puede estar cubriendo el camino que no importa.
- **P6 — C4 y C7 republicados.** El techo de clientes y `red/sim` con el número
  nuevo. **No es una puerta**: C4 está en 13,67× contra 0,35 y ningún factor
  alcanzable lo cierra. Lo que se exige es que el número se republique, no que
  pase.

### U3 — Las cuatro puertas por absoluto de tiempo

Llevan tres fases declaradas y sin tocar. Una de ellas decide el N sostenible del
proyecto entero.

| Puerta | Dónde | Hoy |
|---|---|---|
| `partida_ecs_3ms` | `games/colonia` | **False**, sim a 30,2264 ms — 10,1× su umbral |
| `python_total_6ms` | `games/colonia` | mismo problema |
| `PRESUPUESTO_MS` | `benchmarks/s13_cierre.py` | decide el N sostenible |
| `TICK_MS` | `tests/test_net_client.py` | **corre en el CI** |

Cada una tiene dos salidas y hay que elegir una **por escrito**: convertirla en
cociente pareado contra el suelo calibrado del 55, o **retirarla** con el motivo.
No hay tercera: dejarla declarada una fase más es lo que se ha hecho tres veces.

**El obstáculo, y hay que decirlo ahora:** convertirlas exige un suelo
publicable, y el 55 dejó eso a medias — `sim/suelo = 1,0360` contra el 1,5 que la
regla pide. Mientras la simulación no se distinga del suelo de plataforma,
cualquier cociente con `sim` de denominador queda sin veredicto por construcción.
**Puede que la respuesta honesta para dos de las cuatro sea retirarlas.**

- **P7 — `ABSOLUTOS_HEREDADOS` queda vacío**, o cada superviviente tiene motivo
  escrito, fecha y la fase en que se decide. Y el test de N1 lo comprueba.

### U4 — La deuda de la Fase 12

El **subsistema 44** (física con altura) no se hizo, y con él **C12 y C13** sin
ejecutar. Arrastra el 31 % del kernel C y 138 tests que codifican la premisa del
plano.

Y los **17 hallazgos de revisión sin expediente escrito**. Aquí hay que ser
exacto sobre qué se puede y qué no: **no se recuperan**. Existe el recuento por
gravedad y la comprobación de que ninguno falsea criterios, y nada más.
Reconstruirlos de memoria sería inventarlos. Lo honesto es **rehacer la revisión
adversarial de esa superficie** y publicar los hallazgos de hoy, diciendo que no
son los de entonces.

- **P8 — C12 y C13 ejecutados** con su sabotaje declarado, sobre la superficie
  real y no sobre un mundo de mentira.
- **P9 — la revisión de la superficie de la 12 rehecha**, con expediente escrito
  en `docs/`, y declarando que sustituye —no recupera— a los 17.

### U5 — El catálogo: UI y post-proceso

Los dos existen y los dos son un cimiento, no una casa:

**UI** (`engine.ui`, 519 líneas con `compute`) es hoy un **hit-test vectorizado
de rectángulos** con despacho de click. No hay layout, ni foco, ni teclado, ni
texto editable, ni scroll. Un juego no puede hacer un menú con esto.

**Post** (`engine.render.post`) es **tonemap + gamma**, con la curva analítica
como referencia — que es la parte bien hecha y la que da el patrón a seguir. No
hay bloom, ni antialiasing, ni adaptación de exposición.

Alcance propuesto, deliberadamente estrecho: **foco y teclado en UI**, **bloom en
post**. Dos piezas, no dos catálogos.

- **P10 — el foco es determinista y su orden se declara.** El foco recorre los
  widgets en el orden **declarado**, no en el de creación. Sabotaje: ordenar por
  índice de creación tiene que dar un recorrido distinto sobre una escena donde
  los dos ordenes difieren — y esa escena es parte del criterio.
- **P11 — el bloom se compara contra una referencia analítica**, igual que C8
  hizo con la curva: el desenfoque contra un gaussiano en float64, dentro de un
  umbral que el diseño fija antes de medir. Un bloom «que se veía bien» no se
  puede comparar contra nada. Y el coste en el frame se publica con su banda.

---

## 5. La predicción falsable de alcance

La de la Fase 15 se cumplió **de forma vacía** —vivía en el v1, los frentes se
recortaron antes de poder dispararla, y su propio panel lo había medido—. Esta
tiene que poder fallar:

> **Cinco frentes en una fase no ha salido nunca en dieciséis intentos.** La
> predicción es que **al menos uno se recorta o se entrega sin veredicto**, y que
> el candidato más probable es U5 por ser el último en el orden de trabajo.
>
> Se comprueba así: al cerrar **U2** se cuenta cuántos de sus criterios (P4, P5,
> P6) quedaron entregados con veredicto. **Si son menos de dos, U4 y U5 no se
> abren** y el informe lo dice como predicción cumplida, no como sorpresa.

Y una segunda, sobre el trabajo en sí, ya escrita en §4.2: **el peldaño 1 de la
escalada basta**. Si sale falsa, se sube y se publica el número que obligó.

---

## 6. Riesgos declarados

1. **U2 toca el camino más caliente del motor.** El oráculo puro no se borra ni
   se «conserva de momento»: es parte del entregable y su igualdad byte a byte es
   P5. La Constitución §3 lo exige y la razón es que un kernel nativo sin oráculo
   no se puede depurar en la máquina de un jugador.
2. **`.venv-t` (free-threaded) sigue prohibida por §3.** Un kernel nativo no se
   valida ahí; solo compatibilidad de ecosistema.
3. **El suelo de plataforma puede impedir U3.** Está dicho en §4.3 y puede acabar
   en «se retiran dos puertas», que es un resultado y no un fracaso.
4. **La deuda de la 12 arrastra 138 tests que codifican la premisa del plano.**
   Tocarla puede abrir más superficie de la que U4 cierra; si pasa, se recorta y
   se dice con el número de tests afectados.
5. **Cinco frentes.** Ver §5. El riesgo no es no terminar: es **terminar cinco a
   medias y presentarlos como cinco**.

---

## 7. Orden de trabajo

```
U1  ->  U2  ->  U3  ->  U4  ->  U5
```

U1 bloquea a U2 por la razón de §4.1. El resto va en orden de peso medido. La
comprobación de alcance de §5 se ejecuta **al cerrar U2**, no al final.

---

## 8. Lo que este diseño NO cubre

Se dice aquí para que el panel no tenga que descubrirlo:

- **El atacante on-path** y la **cookie de handshake sin estado**. Lo primero
  exige cifrar el canal; lo segundo, `HMAC(secreto, source, época)`. Fuera.
- **C2 y C10 y su ceguera parcial**: C10 ya cuenta el cable desde la Fase 15;
  **C2 sigue publicando un suelo de 16 B cuando el del cable son 42**. Queda.
- **Visual scripting y editor.** El editor llega después de que el runtime
  demuestre su presupuesto, y el presupuesto es justo lo que U2 ataca.
- **La foto completa de 20.000 entidades sigue sin caber** (tope 17.545
  entidades). No se toca en esta fase; el número está publicado.
