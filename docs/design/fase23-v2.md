# Fase 23 — La entrada al castillo · diseño v2

**Objetivo del director:** que se vea la entrada al castillo, y que se camine por
ella.

**Este v2 no es un parche del v1.** El panel lo destruyó: el v1 se equivocaba en
su decisión más cara, en su premisa central, en tres de sus números y en cuatro
de sus siete criterios. El acta está en [`fase23-v1-panel.md`](fase23-v1-panel.md)
y el v1 se conserva en [`fase23-v1.md`](fase23-v1.md) sin tocar.

**Las tres decisiones del director, tomadas sobre el acta:**

1. **La cápsula se cablea** al camino de simulación del producto.
2. **Rozamiento y umbral de pendiente entran en esta fase.** El v1 los declaraba
   «juego» y el panel demostró que la mitad es motor.
3. **Las constantes de movimiento se alinean con la referencia.**

---

## 1. Los números de la referencia, corregidos

De `levels/castle_grounds/areas/1/` del repositorio público:

| Qué | v1 decía | **Medido** |
|---|---|---|
| Malla de **colisión** | 785 tri | **879 tri**, 490 vértices |
| Malla **visual** | 889 tri | 872–889 tri |
| Caja del nivel | — | 16.383 × 9.450 × 14.898 u |
| Tipos de superficie **en el juego entero** | «10» | **126 vivos**, hasta **82 en un nivel** |

El 785 era un subconteo del 10,7 %: mi `grep` no contaba `COL_TRI_SPECIAL`, que
son exactamente los 94 `SURFACE_FLOWING_WATER`. **La tabla del propio v1 sumaba
879 mientras su titular decía 785** — el documento se contradecía y no lo vi.

**La escala:** `hitboxHeight = 160.0f` (`src/game/mario.c:1652`) y
`BODY_HEIGHT = 1.8` dan **1 u = 0,01125 m**, así que la explanada mide
**184,3 × 106,3 × 167,6 m**. Ese ancla sólo es legítimo **porque el subsistema 84
cablea la cápsula**: con el cuerpo de hoy —esfera de 1,0 m de diámetro— la
conversión sería 1 u = 0,00625 m y el nivel mediría 102,4 m. La decisión del
director fija la escala del mundo, no sólo la forma del cuerpo.

**Y el frame es 1/30 s en la referencia**, no 1/60 (dos vblanks por frame de
juego, `src/game/game_init.c:372-375`). Todas las conversiones de abajo lo usan.

## 2. Qué cambió respecto del v1, y por qué

### 2.1 El defecto de `R5` ya está vivo, en presente

    al pintor (estatica)      : 680 triangulos
    colisionan y NO se dibujan:  32 triangulos  (4,5 % de la escena)
    R5 compara mundo[malla] contra mundo[grid].mesh -> las DOS son la estatica

La plataforma móvil del subsistema 79 entra en el mundo de colisión y **no la
dibuja nadie**. El v1 escribió esto en futuro —«se vuelve posible con dos
mallas»— y es presente desde la Fase 22.

Así que separar las mallas **no rompe `R5`: lo obliga a crecer**. Hoy `R5` cubre
la malla estática y ninguna otra. La condición (c) —el mismo objeto— es
incompatible con nodos dinámicos desde el subsistema 79, y nadie lo declaró.

**Y el sustituto no puede ser una comparación de identidad.** Medido por el
panel: con dos mallas, un desfase de **25 cm** —medio `BODY_RADIUS`— pasa `S10`
entero en verde. El cuerpo camina por debajo del suelo que dibuja y no se mueve
un solo observable. Hace falta un criterio **geométrico**, no de identidad.

### 2.2 La rejilla: el límite rígido se sustituye por huella exacta

Con colisión **pura** de la referencia, 8 de 8 niveles superan el límite:

    MAX_CELL_OCCUPANCY = 30
    castle_grounds 879 tri -> 54 · bob 1060 -> 54 · wf 640 -> 47 · ttm 1392 -> 58
    hmc 2080 -> 49 · bbh 2150 -> 61 · ccm 1067 -> 56 · castle_inside 2019 -> 102

Y hay un **suelo que ninguna celda baja**: cuántas cajas XZ de triángulo cubren
un mismo punto. Con `cell_size → 0` la ocupación converge ahí.

    nivel            suelo por CAJA   por huella EXACTA   ganancia
    castle_grounds         16                 5            x3,20
    bob                    38                 6            x6,33
    castle_inside          25                 6            x4,17
    bbh                    30                12            x2,50

En `bob` y `bbh` el suelo está en o por encima de 30: **ninguna parametrización
de rejilla uniforme puede cumplir la puerta, nunca**. Pero la columna derecha
dice que la causa **no es la geometría, es la política de inserción**.

`MAX_CELLS` es además un muro literal, no una degradación:

    celda 0.0879 -> 3.998.979 celdas, ocup 35
    celda 0.0800 -> ValueError  ->  el nivel NO CARGA

**Y la puerta vieja medía la magnitud equivocada.** Medido en serie:

    escena                     tri   celda  ocup  cand p50  cand p95  cand max
    nivel del slice (hoy)      680   1.500    24        18        40        64
    castle_grounds (ref.)      879   5.535    54         6        27       123
    bob (ref.)                1060   3.087    54         8        42       167
    bbh (ref.)                2150   1.159    61        12        96       192

**`castle_grounds` falla la puerta vieja y consulta MÁS BARATO que el nivel de
hoy** — 27 candidatos p95 contra 40. Una puerta que rechaza un nivel más barato
que el que ya corre no protege nada.

### 2.3 La cápsula cabe, y ése era el riesgo de la fase

    MEDICION EN SERIE · 21 rondas intercaladas · M=1
      suelo fijo intercalado: p50 1,0259 ms · dispersion 2,088
      frame con ESFERA  (hoy)            0,2046 suelos = 13,5 % del presupuesto
      frame con CAPSULA (cota superior)  0,4754 suelos = 31,3 %
      sobrecoste: x2,32                  VEREDICTO: CABE

`U6` publicó que la consulta de cápsula cuesta **×9,83** sobre la de esfera, así
que el riesgo real era que cablearla reventara el §4. **No lo revienta**: ×2,32
sobre el frame entero, porque la resolución es una parte del frame y no todo.

Es una **cota superior**: el arnés paga el `step` de esfera *más* las consultas de
cápsula que la resolución haría (`substeps × RESOLVE_PASSES`). El coste real, con
la esfera sustituida en vez de sumada, es menor.

**Dispersión 2,088 contra la frontera de 1,30**, declarada. El cociente es
pareado e intercalado, así que el ruido común se cancela; el absoluto no es
normativo.

### 2.4 Sin rozamiento ni umbral de pendiente, la explanada no tiene topología

    deriva SIN entrada, 3 s:
      0,2 grados ->  0,282 m      2,0 grados ->  2,816 m     9,5 grados -> 13,142 m

    pendiente que el cuerpo SUBE andando a 6 m/s:
      30 -> SUBE    60 -> SUBE    80 -> SUBE    86 -> bloqueado

`NORMAL_Y_FLOOR = 0.01` hace suelo a todo lo que no sea vertical, y **no hay un
segundo umbral de gameplay**. En la referencia, `mario_floor_is_steep` compara
contra cos(30°) y **267 de 462 suelos de la explanada (57,8 %) lo superan**.

Consecuencias sobre los 184 m, medidas y no argumentadas:

- **La escalinata sería decorado**: se sube la colina en línea recta por la
  ladera de 61,5° que tiene al lado.
- **No se podría estar quieto**: el césped real de la referencia tiene 0,2°.
- **Y el subsistema 82 quedaría vacío**: `VERY_SLIPPERY` (78 tri) y
  `NOT_SLIPPERY` (130) no se distinguen cuando el mundo entero ya es hielo. Sería
  transportar una etiqueta que ningún llamante puede honrar — el subsistema 48
  otra vez.

**Por eso 85 entra en esta fase.** No por completitud: porque sin él, 82 y 86 no
tienen sentido.

### 2.5 Las constantes están al 44–56 % de la referencia

| Magnitud | Referencia | fichero | Nuestro | ratio |
|---|---|---|---|---|
| Velocidad de carrera | 10,800 m/s | `mario_actions_moving.c:439` | `VELOCIDAD` 6,0 | **0,556** |
| Salto vertical v₀ | 14,175 m/s | `mario.c:818`, `:765` | `SALTO` 8,0 | **0,564** |
| Gravedad | 40,500 m/s² | `mario_step.c:576` | `GRAVEDAD` 18,0 | **0,444** |
| Altura de salto / cuerpo | **1,250** | derivada | **0,969** | 0,775 |
| Pendiente que resbala | 30° | `mario.c:653` | **ninguna** | — |
| Umbral pared/suelo | ny > 0,01 | `surface_load.c:113` | `NORMAL_Y_FLOOR` 0,01 | **1,00** |

**Ningún factor de escala del mundo arregla salto y velocidad a la vez**: por
salto habría que encoger la explanada a 142,8 m, por velocidad a 102,4. El
desajuste está en las constantes.

Los valores que cuadran las tres razones con la explanada de 184,3 m:
**`GRAVEDAD = -40.5`, `SALTO = 13.5`, `VELOCIDAD = 10.8`.** Con ellas el alcance
del salto sale 7,20 m — el mismo que el salto en carrera de Mario (640 u) — y `ρ`
sigue sano: `substeps_for` da k=2 y ρ=2,0 ≥ 1,2.

**El umbral pared/suelo coincide exactamente con la referencia**, y eso decide la
arquitectura del subsistema 82: ver §3.

## 3. La norma que gobierna el subsistema 82

**El identificador de superficie no puede implicar una clase. La clase la decide
la normal, y sólo la normal.**

Es lo que hace la referencia, y no es una coincidencia de estilo:

```c
// surface_load.c:113 — la CLASE
if (surface->normal.y >  0.01) listIndex = SPATIAL_PARTITION_FLOORS;
else if (surface->normal.y < -0.01) listIndex = SPATIAL_PARTITION_CEILS;

// mario.c:583 — el TIPO sólo mueve el umbral que se aplica a la normal
case SURFACE_VERY_SLIPPERY: normY = 0.9848077f;  // ~cos(10°)
case SURFACE_NOT_SLIPPERY:  normY = 0.0f;
return m->floor->normal.y <= normY;
```

**El identificador nunca puede ganarle a la normal porque nunca responde a la
misma pregunta.** Eso convierte «dos fuentes de verdad» —que el panel demostró
que el producto **ya tiene**: `cocinar_nivel.py:141` escribe la clase en el
material y el producto la recalcula de la normal— en «una fuente y un parámetro».

## 4. Subsistemas

| # | Qué | Depende de |
|---|---|---|
| **81** | Malla de **colisión** y malla de **render** separadas, marcadas por `extras`, y `R5` ampliado a **todos** los cuerpos de colisión | — |
| **82** | **Identificador de superficie** por triángulo: `uint8` de tipo + parámetro `uint16`, por submalla **sobre la malla de colisión** | **81** |
| **83** | `TriangleGrid` inserta por **huella exacta** (rasterización conservadora SAT 2D) y la celda se dimensiona contra **candidatos por consulta** | — |
| **84** | La **cápsula cableada** en `ScalarDynamicWorld.step` | — |
| **85** | **Rozamiento** y **umbral de pendiente** parametrizados por el tipo de 82 | 82, 84 |
| **86** | El **generador de la explanada** → `.glb`, con las proporciones de §1 | 81, 82 |
| **87** | El producto la carga y **se camina** por ella | todos |

**82 depende de 81, y el v1 los listaba como independientes.** El canal de 82 usa
el campo de submalla que hoy es el **material**, y el material es la granularidad
de draw: 1,9 µs por submalla × 82 tipos de `castle_inside` = ~156 µs, el **10,4 %
del presupuesto de render**, por un dato que no se dibuja. Sobre la malla de
colisión no se paga nada de eso.

**Lo que 81 necesita del motor, y el v1 daba por cableado.** El mecanismo de
`extras` del subsistema 78 no basta, y son tres cosas con su línea:

1. `SceneNode.marked()` prueba **presencia de clave**, no rol
   (`gltf.py:1167-1169`). Un nodo `{"motor": {"collision": True}}` cae hoy en el
   filtro de dinámicos y el consumidor muere con `KeyError: 'source_id'`.
2. `import_glb` funde la escena entera y **no sabe de `extras`**. Tiene **61
   referencias en 15 ficheros**, entre ellas el cocinado del servidor de assets,
   que además **cachea** el resultado.
3. `MeshAsset` exige `VERTEX_FLOATS = 8`. Una malla de colisión sólo necesita
   posiciones: **10.200 B de 16.320 (62 %) son normales y UV que no se usan**.

## 5. Criterios de salida

**Ninguna puerta por absoluto de tiempo.** Todo cociente contra el suelo fijo
intercalado, y **toda medida de tiempo se toma en serie** — nunca con otro
proceso midiendo, porque en esta máquina la dispersión llega a 2,09 contra una
frontera de 1,30.

**Son nueve y no siete.** El v1 tenía siete y el panel obligó a partir uno (`V6`)
y a añadir dos subsistemas que no existían (85 y su criterio). Decirlo es más
honesto que meter dos cosas dentro de un criterio para que la cuenta cuadre.

### `V1` — se ve, y el saboteador es el triángulo gigante

**Corregido: el v1 le atribuía a `R3` un defecto que `R3` no tiene.** `R3` ya lee
profundidad, y el brazo que el v1 proponía —profundidad con rango— es el que `R3`
**midió y publicó como no discriminante**: cobertura 51,54 % (nivel) contra
69,55 % (un triángulo gigante). **El control cubre más.**

Lo único que separa son los **saltos internos de profundidad con vecinos
escritos**: 1,0647 % contra 0,0000 %. Ése es el brazo que `V1` hereda.

*Sabotaje:* **el triángulo gigante**, no la malla ausente. La malla ausente la
caza hasta el criterio de color que `R3` rechaza.

*Y una trampa que a 184 m se agrava:* con `far = 200` el nivel entero cae en el
0,3 % del rango de `z`. `NEAR`/`FAR` y `SALTO_MINIMO_Z` **se rederivan para este
nivel** o el criterio mide la proyección.

### `V2` — se camina, y los frames salen del recorrido

**Corregido: el v1 no podía llegar al final.** 1.200 frames a 6 m/s son 120 m y
la explanada mide 184,3. Y `FRAMES_POR_TRAMO = 220` son 22,0 m por tramo, así que
en un mapa de 184 m casi todos los tramos avanzarían **por caducidad**.

- Frames mínimos **derivados**: `Σ longitud de tramos / VELOCIDAD × 60`, no una
  constante.
- `FRAMES_POR_TRAMO` derivado del tramo más largo.
- **Un brazo que suspende si algún tramo avanzó por caducidad**, publicando cuál.
  Sin él la precondición es prosa — y el propio fichero del slice documenta haber
  sufrido ya ese defecto.

Se publica: frames con suelo, relieve recorrido, metros recorridos **sumados
frame a frame desde la posición**, y `contacts_resolved`.

*Sabotaje:* el cuerpo clavado. Los metros caen a cero.

### `V3` — la colisión no hereda la densidad, y la puerta son CANDIDATOS

**Corregido dos veces.** El v1 medía `max_occupancy` absoluta contra 30, y eso
(a) suspende al motor sano —8 de 8 niveles reales fallan con colisión pura— y
(b) mide la magnitud equivocada: `castle_grounds` falla la puerta y consulta más
barato que el nivel de hoy.

Tres brazos:

1. **Candidatos por consulta**, `p95 ≤ 40` — el número que el nivel de hoy
   publica, medido en serie. `castle_grounds` da 27 y pasaría; `bbh` da 96 y no.
   Se mide **sobre las posiciones que el recorrido de `V2` visita**, no sobre una
   retícula de la caja vacía.
2. **El cociente de separación**: `max_occupancy(colisión) / max_occupancy(unificada)`
   con su suelo declarado. Así el criterio mide **lo que el subsistema 81
   entrega**, no la calidad absoluta de la rejilla, que 81 no promete arreglar.
   Medido para el saboteador: unificada por subdivisión ×4ᵏ da 88 → 222 → 643.
3. **La huella exacta gana lo que dice ganar**: el suelo de ocupación por huella
   contra el suelo por caja, sobre los niveles de la referencia. Puerta: ≥ ×2,5,
   que es el peor de los cuatro medidos (`bbh`).

*Sabotaje:* cocinar con la malla unificada, que es lo que hace `R5` hoy.

*Y una puerta que hoy no existe:* construir una rejilla por encima de
`MAX_CELL_OCCUPANCY` **tiene que avisar**. Hoy no avisa — el único uso de la
constante en toda la batería es `assert grid.max_occupancy > 0`.

**Declarado:** el umbral 30 **nunca se ha validado**. Viene del docstring —«por
encima la rejilla ya perdió contra un BVH»— y este proyecto no tiene BVH con el
que comparar. Por eso ninguna puerta de esta fase cuelga de él.

### `V4` — el frame del producto cabe **con la cápsula cableada**

Es el criterio que gobierna la fase, como `U1` en la 22. Medido en serie antes de
escribir esto: **0,4754 suelos = 31,3 %** del presupuesto, cota superior.

*Sabotaje:* **cocinar con la malla unificada** — el mismo que `V3`, para que las
dos puertas midan la misma decisión desde los dos lados: `V3` la estructura, `V4`
el frame. El camino de numpy, que era el saboteador del v1, es el de la fase
pasada y no ejercita nada de ésta.

*Precondición:* que el cuerpo simulado sea **de verdad** una cápsula. Hoy
`closest_contact_capsule` tiene **cero llamantes en `games/`**, así que el brazo
comprueba el llamante y no sólo el número.

### `V5` — el tipo de superficie llega, y NO implica una clase

Un triángulo marcado en el `.glb` sale con su identificador por
`ScalarCollider`/`SupportContact`, con su **parámetro de 16 bits** cuando lo
lleve. El motor **no lo interpreta**.

Tres brazos:

1. **Llega.** La escena tiene ≥ 3 tipos distintos y > 1 triángulo cada uno — el
   defecto que `U8` ya pagó: con un solo tipo, «devolver siempre el mismo»
   acierta por casualidad.
2. **No implica clase.** Sobre el nivel entregado se contrasta id × clase y se
   publica la tabla. *Sabotaje:* un id que implique clase —un `HANGABLE` sobre un
   triángulo cuya normal apunta arriba— tiene que ponerlo rojo.
3. **El índice no se descoloca.** Un degenerado insertado **delante** de un
   triángulo marcado: el id tiene que seguir cayendo en su triángulo, y
   `degenerate_dropped > 0` para que el brazo ejerza. `CollisionMesh` compacta y
   no publica la máscara, así que el id entra **por su constructor**, no como
   array paralelo del llamante.

**`SupportContact` no lleva índice de triángulo**, así que 82 lo añade — y el par
tiene que ser **(fuente, triángulo)**: con fuentes dinámicas, el índice suelto no
identifica nada.

*Fuera de `V5`, declarado:* `NO_CAM_COLLISION` **no es carga útil, es un modo de
consulta**. La referencia **excluye** esos triángulos cuando consulta para la
cámara. Reportarlo después no sirve de nada, y la cámara es otra fase.

### `V6` — se llega a la puerta del castillo

**El v1 era tautológico**: comparaba la caja del nivel contra tres números del
mismo fichero del que el generador iba a copiarlos.

Se parte en dos y sólo el segundo es criterio de esta fase:

- **La caja** (informativo, honesto): el cocinado no altera la escala del `.glb`.
- **La alcanzabilidad** (criterio): el recorrido guionizado, corriendo en el
  motor, **llega a la puerta del castillo** publicando el desnivel superado.
  Medido en la referencia: **14,78 m** de césped (−5,75 m) a puerta (9,03 m).

*Sabotaje:* quitar la escalinata. Si se sigue llegando, la topología no existe —
que es exactamente lo que pasa hoy sin el subsistema 85.

### `V7` — el asset atado a su receta, y con contenido

Se hereda de la Fase 22 (`tests/test_asset_cocinado.py`) y **crece**, porque como
está es ciego al riesgo nuevo: si el cocinado deja de emitir la malla de
colisión, **recocina igual de mal y sigue verde**.

- El brazo heredado: bytes contra recocinado, con su precondición de determinismo.
- **El brazo nuevo, de contenido:** triángulos de colisión > 0 **y** ≠ triángulos
  de render en el asset entregado.
- **El determinismo pasa a ser precondición explícita**, no heredada: un
  simplificador de malla que recorra un `set` o sume en orden no determinista lo
  rompe, y el fichero diría «el asset está viejo» cuando lo que pasa es otra cosa.

### `V8` — el cuerpo se para, y no sube cualquier cosa

El criterio del subsistema 85, y no existía en el v1.

- **Se para.** En la pendiente del césped de la referencia (0,2°), la deriva sin
  entrada tiene que ser **< 0,01 m en 3 s**. Hoy son **0,282 m**: ×28.
- **No sube cualquier cosa.** El cuerpo **no** sube andando una pendiente por
  encima del umbral. Hoy sube 80°.
- **El umbral es del tipo, no una constante**: `VERY_SLIPPERY` y `NOT_SLIPPERY`
  tienen que dar umbrales distintos sobre la **misma** geometría. Es lo que ata
  85 a 82 y lo que impide que 82 sea una etiqueta sin llamante.

*Sabotaje:* rozamiento cero, que es el motor de hoy. Tiene que separar por ×28 en
el primer brazo.

### `V9` — las constantes están en proporción con la referencia

- Altura de salto / altura del cuerpo: **1,250 ± 5 %** (hoy 0,969).
- Alcance del salto en carrera: **7,20 m ± 5 %**.
- Y `ρ` sigue sano con las constantes nuevas: `substeps_for` tiene que dar ρ ≥ 1,2.

**No es un criterio de arte.** Con las constantes de hoy, el desnivel de 14,78 m
hasta la puerta son **8,5 saltos** y el salto deja de ser un verbo del juego.

*Sabotaje:* las constantes de hoy. Tienen que fallar el primer brazo por 0,775.

## 6. Fuera de alcance, con su razón

- **Animación de Mario.** Decidido por el director: la cápsula anda. Le pondrá el
  primer llamante a `engine.anim` la fase siguiente — 1.041 líneas con **cero
  juegos** usándolas, y conviene que sea una fase para ella sola.
- **La cámara.** `NO_CAM_COLLISION` es un **modo de consulta** y no carga útil
  (ver `V5`); implementarlo es la fase de la cámara.
- **El bucle de `Engine`.** Deuda 60, viene de la Fase 20.
- **El arnés diferencial** contra la referencia: instrumento, y su propia fase.
- **Interior del castillo, estrellas, enemigos, HUD.** Juego.
- **Los 96 tipos de superficie de la cola** (< 1 % de los triángulos, 1–2
  ficheros cada uno). 82 transporta el `uint8` entero; qué significa cada valor
  es del juego.

## 7. Deuda que esta fase declara y no paga

- **`nbytes_estimate` subestima hasta ×4,99**: no cuenta `_counts` y cobra 8 B
  por entero donde CPython cobra ~36. «La copia es el precio, y se declara»
  declara la quinta parte.
- **`y_bounds_of` tiene cero llamantes.** Los arrays `_y_low`/`_y_high` cuestan
  8 B × celdas y no los usa nadie: el subsistema 48 dentro de la propia rejilla.
  O se conecta a `find_floor`/`find_ceiling` y se mide, o se retira.
- **`suggest_cell_size` no lo llama el producto**: `CELDA_DEL_NIVEL = 1.5` y
  `cell_size=1.25` están escritos a mano. El subsistema 83 lo arregla para el
  nivel nuevo; los dos valores a mano siguen ahí.
- **`bbh` no pasa con ninguna rejilla uniforme**, ni con huella exacta: 37 desde
  `cs = 0,5794` hasta 0,0724. Existe geometría de la referencia para la que hace
  falta otra estructura, y esta fase no la escribe.
- **El cociente colisión/render varía ×3,3 entre niveles reales y en las dos
  direcciones** (lll 2,264 · hmc 0,691). El subsistema 81 sirve igual, pero la
  razón que el v1 daba —«la visual crece y la colisión no»— es falsa.

## 8. Riesgos que quedan vivos

1. **La cota superior de la cápsula (×2,32) no es el coste real.** El arnés suma
   consultas de cápsula al `step` de esfera en vez de sustituirlas. El coste real
   es menor, pero **el reparto entre resolución y consulta cambia**, y con él qué
   parte del frame domina. Hay que remedirlo con el 84 escrito.
2. **La rasterización conservadora es un prototipo del panel, no código del
   motor.** Se verificó ocupación y entradas; **no** se verificó que preserve las
   0 discrepancias en 40.000 consultas que el panel de la Fase 20 exigió. Eso es
   implementación y su propio sabotaje.
3. **Cambiar `GRAVEDAD`, `SALTO` y `VELOCIDAD` mueve todos los observables de
   `S10`** y puede poner en rojo criterios de fases anteriores que no tienen nada
   que ver con ésta. Hay que correr el CI completo **antes** de tocar el nivel,
   para separar el efecto de las constantes del efecto de la geometría.
4. **El generador del 86 decide si el canal de 82 es barato.** El mapa por
   submalla cuesta 0,046 B/tri **si los triángulos salen agrupados por tipo**; si
   salen entrelazados, degrada a 4 B/tri — peor que un `uint8` por triángulo. Es
   una restricción sobre el 86 que hay que escribir en su implementación.
5. **`V3` se mide sobre el recorrido de `V2`, que no existe hasta el 87.** El
   orden de implementación no puede ser el de la tabla del §4: 86 y 87 tienen que
   estar antes de que `V3` pueda arbitrar de verdad.
