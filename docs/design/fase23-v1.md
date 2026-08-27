# Fase 23 — La entrada al castillo · diseño v1

**Objetivo del director:** que se vea la entrada al castillo, y que se camine por
ella.

**Alcance decidido antes de escribir esto:** se ve y se camina. El personaje es
la cápsula, sin animación. La disposición se toma leyendo la geometría de
colisión de `n64decomp/sm64` como referencia de proporciones; la geometría la
generamos nosotros.

---

## 1. Los números de la referencia, leídos y no supuestos

De `levels/castle_grounds/areas/1/` del repositorio público:

| Qué | Medido |
|---|---|
| Malla de **colisión** | **785 triángulos**, 490 vértices |
| Malla **visual** | **889 triángulos**, 1.701 vértices |
| Caja del nivel | 16.383 × 9.450 × 14.898 unidades |
| Tipos de superficie declarados | **10** |

Y la escala, de `src/game/mario.c`: `hitboxHeight = 160.0f` de pie, 100 agachado.
Con nuestro `BODY_HEIGHT = 1.8`, **1 unidad = 0,01125 m**, así que la explanada
mide **184,3 × 106,3 × 167,6 m**. Es un mundo grande y vacío, no un pasillo.

Los diez tipos, con su reparto:

    SURFACE_DEFAULT             336      SURFACE_NOT_SLIPPERY        130
    SURFACE_NO_CAM_COLLISION    117      SURFACE_FLOWING_WATER        94
    SURFACE_VERY_SLIPPERY        78      SURFACE_NOISE_DEFAULT        52
    SURFACE_WATER                30      SURFACE_WALL_MISC            24
    SURFACE_NOISE_SLIPPERY       12      SURFACE_HANGABLE              6

## 2. Los dos hallazgos que deciden el diseño

### 2.1 La malla de colisión y la visual son **cosas distintas**, y `R5` las unificó

`R5` de la Fase 21 exige que «quien colisiona y quien dibuja usen el **mismo**
`MeshAsset`», y eso era correcto para lo que había: un nivel de 712 triángulos.
La referencia hace lo contrario, y el motivo se ve en cuanto se mira el objetivo.

Hoy los dos números son del mismo orden —785 y 889—, así que unificarlos no
cuesta nada. **Pero el objetivo del proyecto es «mejores gráficos».** Una versión
moderna de esa explanada tiene una malla visual de cientos de miles de
triángulos, y su colisión sigue siendo **la misma que hoy**: unos cientos. Con
`R5` puesto, la colisión hereda la densidad de la visual.

Medido, sobre una malla con la densidad desigual que tiene un castillo —fachada
densa, explanada vacía—:

    MAX_CELL_OCCUPANCY del motor: 30

     triangulos  cell_size    celdas  ocup. max  ocup. p50
            160     22.000       100         32          4
          4,736      0.833    58,081        200          2
         51,328      0.250   641,601        648          2

Tres cosas:

1. **La ocupación máxima llega a 648 contra un límite de 30** — ×21,6. El
   docstring de `MAX_CELL_OCCUPANCY` dice que por encima de 30 «la rejilla ya
   perdió contra un BVH».
2. **Nadie lo comprueba.** `max_occupancy` se publica como diagnóstico y no lo
   mira ningún criterio: la rejilla se construye y el juego corre con una
   estructura que el propio motor declara equivocada, **sin una línea de log**.
3. **La rejilla es casi toda aire.** 641.601 celdas con ocupación mediana 2,
   porque `suggest_cell_size` elige la celda con un percentil global: la fachada
   densa la encoge a 0,25 m y con esa celda se embaldosan 200×200 m de explanada.

**La medida anterior no lo vio, y decirlo importa.** Con terreno de densidad
uniforme el motor aguanta 204.800 triángulos al **25 % del presupuesto de
gameplay**. La rejilla uniforme brilla justo en el caso uniforme. Fue una medida
que confirmaba lo que yo quería creer.

**La consecuencia de diseño:** separar colisión de visual **puede hacer
innecesaria** cualquier estructura espacial nueva. Con la colisión en el orden de
cientos o miles de triángulos, la rejilla uniforme sobra. Eso convierte el
subsistema caro —BVH, rejilla de dos niveles— en algo que quizá no hay que
escribir. Es la clase de decisión que el panel tiene que atacar con números.

### 2.2 Diez tipos de superficie contra tres clases

El motor tiene `SurfaceClass`: FLOOR, WALL, CEILING, y **la deriva de la normal**.
Así que un suelo resbaladizo y uno normal son el mismo suelo, y el agua no
existe.

De los diez tipos de la referencia, **cinco cambian el movimiento**
(`VERY_SLIPPERY`, `NOT_SLIPPERY`, `WATER`, `FLOWING_WATER`, `HANGABLE`) y **uno
cambia la cámara** (`NO_CAM_COLLISION`, 117 triángulos — las paredes del castillo
que la cámara tiene que atravesar).

Los tres de la explanada que un jugador nota en el primer minuto: el foso es
`WATER`, las cuestas de la colina son `VERY_SLIPPERY`, y sin `NO_CAM_COLLISION`
la cámara se pega a la fachada en cuanto te acercas.

**La doctrina ya está escrita y es de la Fase 22:** el motor **transporta** la
semántica y no la interpreta. Qué significa «resbaladizo» es del juego. Lo que
falta es el canal — un identificador por triángulo que venga del `.glb` y llegue
al llamante, igual que los `extras` de nodo llegan hoy.

## 3. Subsistemas

| # | Qué | Por qué |
|---|---|---|
| **81** | El cocinado emite **malla de colisión** y **malla de render** por separado, marcadas con los `extras` del subsistema 78 | §2.1. Sin esto la colisión hereda la densidad de la visual y el objetivo del proyecto la multiplica |
| **82** | **Identificador de superficie por triángulo**, transportado del `.glb` al llamante | §2.2. Cinco de los diez tipos cambian el movimiento |
| **83** | El **generador de la explanada** → `.glb`, con las proporciones de §1 | Es el contenido. Sin geometría no hay nada que ver |
| **84** | El producto la carga y **se camina** por ella, con la cámara detrás | Es el criterio del director |

**El subsistema que NO se abre, y por qué:** una estructura espacial nueva —BVH o
rejilla de dos niveles—. Si 81 deja la colisión en cientos de triángulos, la
rejilla uniforme sobra y escribirla sería resolver un problema que el diseño
acaba de quitar. **Queda condicionado a que 81 se mida y no baste**, y esa medida
es el criterio `V3`.

## 4. Criterios de salida, falsables

Cada uno con el sabotaje que tiene que separarlo. **Ninguna puerta por absoluto
de tiempo**: todo cociente contra el suelo fijo intercalado.

### `V1` — se ve, y se lee profundidad

La explanada dibujada. **No «píxeles no nulos»**: eso vale 100 % con alpha 1,0
dibuje lo que dibuje, y es el defecto que `R3` ya pagó en la Fase 21. Se lee el
buffer de **profundidad** y se exige rango.

*Sabotaje:* no emitir la malla del nivel. Si el criterio no se pone rojo, mide el
fondo y no el nivel.

### `V2` — se camina, y el recorrido es del motor

Un recorrido guionizado que cruza la explanada, sube la escalinata y llega a la
puerta. Se publica: frames con suelo, relieve recorrido, metros recorridos
**sumados frame a frame desde la posición**, y `contacts_resolved`.

*Sabotaje:* el cuerpo clavado. Los metros tienen que caer a cero — es el defecto
del observable `66` de la Fase 20, que salía igual con el transporte muerto.

*Precondición escrita como brazo:* el recorrido tiene que **llegar** al final. Un
guion que no llega publica ceros y aprueba por omisión, y eso ya me pasó dos
veces en la Fase 22.

### `V3` — la colisión NO hereda la densidad de la visual

Con el nivel real cocinado:

- `max_occupancy` de la rejilla de colisión **≤ `MAX_CELL_OCCUPANCY`** (30).
- El cociente `triángulos de colisión / triángulos de render` se **publica**.

*Sabotaje:* cocinar con la malla unificada, que es lo que hace `R5` hoy. Tiene
que separar — y si no separa a la escala del nivel entregado, **el subsistema 81
no estaba justificado y hay que decirlo**, no fingir que sí.

*Y una puerta que hoy no existe:* que construir una rejilla por encima de
`MAX_CELL_OCCUPANCY` **avise**. Hoy no avisa, y eso es el hallazgo de §2.1.3.

### `V4` — el frame del producto sigue en el presupuesto del §4

El bucle real sobre la geometría real, M=1, contra `1,5 / suelo` suelos. Es el
`U1` de esta fase y **gobierna igual que él**.

*Sabotaje:* el camino de numpy, que ya separó a 208–307 % en la Fase 22.

### `V5` — el tipo de superficie llega del fichero al llamante

Un triángulo marcado en el `.glb` sale con su identificador por
`ScalarCollider`/`SupportContact`. El motor **no lo interpreta**.

*Sabotaje:* devolver siempre el mismo identificador. Exige que la escena tenga
**al menos tres tipos distintos y en más de un triángulo cada uno** — el defecto
que `U8` ya pagó: con un solo tipo, «devolver siempre el mismo» acierta por
casualidad.

### `V6` — la disposición es la de la referencia, en proporción

Se publica la caja del nivel cocinado contra los **184,3 × 106,3 × 167,6 m** de
§1, y el error relativo. No es un criterio de arte: es la comprobación de que la
escala del mundo y la del cuerpo son coherentes, que es lo que decide si un salto
de `SALTO = 8.0` alcanza la escalinata o no.

*Sabotaje:* generar la explanada a otra escala. Tiene que separar.

### `V7` — el asset sigue atado a su receta

Se hereda de la Fase 22 (`tests/test_asset_cocinado.py`) y hay que comprobar que
**sigue vivo** con el cocinado nuevo, que ahora emite dos mallas.

## 5. Fuera de alcance, con su razón

- **Animación de Mario.** Alcance decidido por el director: la cápsula anda. Le
  pondrá el primer llamante a `engine.anim` la fase siguiente, y conviene que sea
  una fase para ella sola: son 1.041 líneas con **cero juegos** usándolas.
- **El bucle de `Engine`.** Deuda 60, viene de la Fase 20. Portar el slice sería
  reescribirlo con los observables en el aire, y esta fase ya toca el cocinado y
  la colisión.
- **La cámara de SM64.** La actual sigue al cuerpo con acortado. `NO_CAM_COLLISION`
  se **transporta** en `V5` pero **no se interpreta**: quien decide qué hace la
  cámara con él es el juego, y eso es la fase de la cámara.
- **El arnés diferencial contra la referencia.** Instrumento, y su propia fase —
  ya declarado fuera en el diseño v2 de la Fase 22.
- **Interior del castillo, estrellas, enemigos, HUD.** Juego.

## 6. Riesgos que el panel tiene que atacar

1. **`R5` es un criterio vigente y el subsistema 81 lo rompe a propósito.**
   Amendarlo o argumentar por qué su condición (c) sigue valiendo con dos mallas
   es trabajo de este diseño, no un detalle de implementación. Si `R5` cae, hay
   que decir qué lo sustituye — porque el defecto que `R5` existe para impedir
   —dibujar una cosa y chocar contra otra— **se vuelve posible** en cuanto haya
   dos mallas.
2. **`V3` puede no separar.** Si la explanada entregada es pequeña, la malla
   unificada también pasa y el subsistema 81 queda sin justificar por el
   producto. Hay que decidir **antes de medir** qué se hace en ese caso.
3. **El canal del subsistema 82 no está elegido.** Atributo de vértice, mapa por
   submalla o `extras` por primitiva: los tres caben y tienen costes distintos en
   el importador y en el frame. Sin medida, elegir es adivinar.
4. **La escala del cuerpo contra la del mundo.** `BODY_RADIUS = 0.5` y
   `BODY_HEIGHT = 1.8` salen de un nivel de 40 m. En 184 m con una escalinata de
   proporciones de la referencia, los saltos y los escalones pueden no encajar, y
   eso no se ve hasta que se camina.
5. **La densidad desigual sigue ahí aunque 81 funcione.** La colisión de un
   castillo tiene la fachada más densa que la explanada aunque sea de 800
   triángulos. Que 785 quepan no dice que la rejilla esté bien **repartida**.
