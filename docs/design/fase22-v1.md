# Fase 22 — El cuerpo y la semántica del nivel · diseño v1

**Estado:** v1, **sin panel**. Ninguna línea de producción escrita.
**Objetivo del proyecto:** un plataformas 3D de recolección, con la
descompilación de referencia como especificación ejecutable.

---

## 0. Por qué esta fase existe, y qué NO es

La Fase 21 cerró con un nivel autorado fuera del repositorio, cargado y visible.
Lo que separa eso de un plataformas jugable son, **en el motor**, cinco cosas. El
resto —máquina de estados de movimiento, coleccionables, HUD, enemigos,
transiciones— es código de juego y **no entra en esta fase**.

Esta distinción es el alcance entero y conviene que el panel la ataque primero:
si alguno de los cinco resulta ser de juego y no de motor, sobra; si falta uno,
la fase siguiente empieza bloqueada.

**El motor te da la normal de la superficie; que una pendiente empinada te tire
es una regla del juego.** Esa frase decide todos los cortes de abajo.

---

## 1. El alcance: cinco subsistemas

| # | Subsistema | Dónde |
|---|---|---|
| **75** | Cuerpo de **cápsula** en las tres consultas y en la resolución | `engine.collision` |
| **76** | `ScalarCollider` con **variante dinámica** | `engine.collision` |
| **77** | **`extras` de glTF**: un nodo puede decir qué es | `engine.assets` |
| **78** | **Nodo dinámico** que sobrevive al cocinado | `engine.assets` + `engine.collision` |
| **79** | **Consulta de solape** con volúmenes (disparadores) | `engine.collision` |

### 1.1 Lo que NO entra, y por qué

- **La máquina de estados de movimiento.** Es juego. El motor expone
  `move_and_slide`, la normal del contacto y el ángulo de la superficie; saltar,
  encadenar saltos o deslizarse por una pendiente son reglas escritas encima.
- **Coleccionables, HUD, contadores, reaparición, pausa.** Juego.
- **Enemigos.** Juego, aunque `engine.ai` no sirva para pocos agentes
  autorados — eso es una carencia real y **se declara como deuda**, no se
  arregla aquí: abrir un segundo modelo de IA en la misma fase que el cuerpo
  mezcla dos fallos que no se podrían atribuir.
- **El arnés diferencial** contra la referencia. Es **instrumento**, va en
  `tests/` y `benchmarks/`, y merece su propia fase porque su pregunta —¿cuál es
  la tasa de divergencia admisible en float?— es de diseño de instrumento, no de
  motor.
- **Agua y medios de movimiento distintos.** Juego, apoyado en el 79.

---

## 2. El problema que hay que poner por delante

**La consulta de colisión ya está ROJA, y la cápsula la encarece.**

`S6` mide `consulta_1000` en **2,5549 suelos contra una puerta de 0,7387** —rojo
por ×3,46— sobre una malla de 51.200 triángulos. Sobre el nivel real de 680
triángulos cuesta 0,7083 ms, que cae casi exactamente sobre el listón de 0,73.

Y la cápsula **hace la consulta más cara por construcción**: hoy `find_walls`
resuelve **punto contra triángulo** (`closest_point_triangle`); con cápsula pasa
a **segmento contra triángulo**, que es estrictamente más trabajo.

### 2.1 H1, medida antes del panel: **es FALSA, y además estaba mal planteada**

> **H1, como se escribió:** el sobrecoste de segmento-triángulo frente a
> punto-triángulo se mantiene por debajo de ×2 en el camino vectorizado.

**Medido, 41 rondas intercaladas, N=20.000 pares, cociente pareado:**
punto-triángulo 8,1710 ms · segmento-triángulo **27,3536 ms** → **×3,35**.
H1 no se sostiene.

**Pero el número importante no es ése**, y descubrirlo es lo que hace que valga
la pena haberlo medido antes. El test fino es **una fracción variable** de la
consulta, medido dentro de `find_walls` sobre el nivel real de 680 triángulos:

| M | `find_walls` | test fino | la consulta subiría |
|---|---|---|---|
| 16 | 0,2998 ms | **60,1 %** | ×2,41 |
| 1.000 | 3,2469 ms | 23,7 % | ×1,56 |

A más cuerpos, **menos** pesa el test fino: lo que domina es la fase amplia. Así
que «¿cuánto cuesta la cápsula?» no tiene una respuesta, tiene una por régimen.

**Y el régimen que el producto visita es M=1, que es justo el que no está medido
aquí.** El intento dio **cero pares finos**: el cuerpo de prueba no tenía ninguna
pared a 0,5 m, así que el test fino ni se ejecutó y el 0,0893 ms es fase amplia y
sobrecoste de numpy. Es decir: **mi propio banco no visitó el régimen del
defecto**, en el mismo documento que lo prohíbe en su §9.

**Lo que queda pendiente para el panel, y es la pregunta de verdad:**

> **H1′:** en el camino **escalar** con un solo cuerpo pegado a la geometría —el
> régimen del producto—, ¿cuánto sube la consulta al pasar de esfera a cápsula?
>
> A M=1 la consulta está dominada por coste fijo, no por el test fino, así que
> **es plausible que la cápsula salga casi gratis ahí** y que todo el ×3,35 sea
> irrelevante para este juego. **Plausible no es medido**, y hasta que se mida no
> se escribe ningún umbral.

Las salidas preparadas si H1′ tampoco se sostiene: (a) resolver la cápsula como
**dos consultas de esfera** en los centros de los casquetes más una corrección
—más barato, menos exacto—; (b) recortar candidatos antes del test fino. Cuál se
toma es decisión del panel con el número delante.

**Y hay una segunda cara.** Un cuerpo de un solo personaje corre por el camino
escalar, no por el vectorizado, así que el número que gobierna el producto es el
del 76 —hoy 0,61 ms contra los 0,019 posibles, ×32,6—. **Los dos caminos hay que
medirlos por separado**, y el criterio de tiempo tiene que decir cuál juzga. Un
banco que mida solo el vectorizado estaría midiendo un régimen que este juego no
visita, que es el defecto catalogado «el banco no visita el régimen del defecto».

---

## 3. Lo que hay hoy, leído del código y no supuesto

| Pieza | Estado real |
|---|---|
| `find_floor` / `find_ceiling` | Toman **puntos**, sin radio. El cuerpo es un punto para suelo y techo |
| `find_walls` | Toma `radius`: el cuerpo es una **esfera** solo aquí |
| `move_and_slide` | Un `radius` escalar, `_deepest_contact`, deslizamiento retirando solo la componente entrante |
| `ScalarCollider` | Camino de Python puro para `M < M_CROSSOVER`. Copia malla e índice a listas. **Solo estático**: su `__init__` toma un `TriangleGrid` y nada más |
| `DynamicWorld` | Sí soporta mallas móviles: `add(DynamicMesh)` con `source_id` y transformada rígida. **Lo que falta no es el motor de plataformas móviles: es el camino de autoría** |
| `import_glb` | Lee `name` de materiales. Los `extras` **se ignoran**, y hay un test que lo fija: un modelo con extras carga igual, «solo que sin ellos» |
| El cocinado del slice | Reordena triángulos por clase de superficie en submallas contiguas. **Aplana el grafo entero** |
| Solape con volúmenes | **No hay nada público.** Solo helpers privados de triángulo (`_contains_xz`) |

**Supuesto S1, VERIFICADO antes del panel: es cierto.** `parse_glb` devuelve el
nodo con sus `extras` intactos —`{'tipo': 'moneda', 'valor': 5}` sobre un `.glb`
construido a mano—, así que ignorarlos es una decisión del importador y no una
pérdida del parseo. **El 77 es tan pequeño como parecía**: la información ya
está ahí. Riesgo R5 retirado.

---

## 4. La forma

### 4.1 El 75 — la cápsula

Una cápsula vertical es un **segmento** `[p + (0, r, 0), p + (0, h − r, 0)]` con
radio `r`. Las tres consultas cambian así:

- **Suelo**: desde el casquete inferior. Es la consulta de hoy desplazada, más el
  radio como tolerancia — la parte barata.
- **Techo**: desde el casquete superior. Simétrica.
- **Paredes**: **segmento contra triángulo**. Es el trabajo de verdad y es donde
  vive H1.

`move_and_slide` gana la altura como parámetro. **La firma vieja no se conserva
por compatibilidad**: un `radius` suelto que ahora significa otra cosa es
exactamente cómo se propaga un defecto en silencio.

**Lo que la cápsula compra, y hay que poder demostrarlo:** una esfera no
distingue «el borde me llega al pecho» de «el borde me llega a los pies». El
criterio tiene que separar esos dos casos, no solo comprobar que la cápsula «no
atraviesa».

### 4.2 El 76 — `ScalarCollider` dinámico

Hoy `DynamicWorld` orquesta estático + móviles por el camino vectorizado.
`ScalarCollider` solo conoce un `TriangleGrid` estático.

**La decisión de diseño, y es la que el panel debe atacar:** ¿se le enseña a
`ScalarCollider` a hablar con `DynamicWorld`, o se escribe un `DynamicWorld`
escalar? Lo primero arriesga meter numpy en el camino caliente —que es
justamente lo que ese objeto existe para evitar—; lo segundo duplica la lógica de
transporte, que es la que la Fase 20 tuvo **completamente muerta publicando su
observable idéntico bit a bit**.

**Mi propuesta, sin medir:** transformar el punto al espacio local de cada malla
móvil con las listas de Python que ya usa, y reutilizar el mismo test. El
transporte se calcula con la transformada anterior e inversa, como el vectorizado.
Alternativa viva si el panel la prefiere.

### 4.3 El 77 — `extras`: el nodo dice qué es

Un nodo del `.glb` lleva `extras` con al menos: **tipo** (marca de juego), y un
diccionario libre. El importador los expone en la instancia; **no los interpreta**
— qué significa «moneda» es del juego.

**El corte importante:** el motor define el *transporte* de la semántica, no la
semántica. Un motor que sepa qué es una moneda es un motor con un juego dentro.

**Guardas obligatorias**, porque `read_image_bytes` acaba de enseñar lo que cuesta
no tenerlas: `extras` que no sea un objeto, claves no textuales, valores no
serializables, y profundidad acotada.

### 4.4 El 78 — el nodo dinámico vivo

Hoy `scene_instances` aplana el grafo y el cocinado colapsa todo a submallas por
clase. Un nodo marcado como dinámico tiene que salir del cocinado **con su malla
propia y su transformada inicial**, no fundido en el nivel.

Encaja con el 77: la marca viaja en `extras`. Y encaja con `DynamicMesh`, que ya
existe y ya transporta.

**Riesgo declarado:** esto toca `scene_instances`, que es el código que la Fase 21
arregló de exponencial a lineal, y su oráculo. Cualquier cambio ahí **vuelve a
pasar por `R1`**, y `R1` tiene que seguir separando sus cuatro sabotajes.

### 4.5 El 79 — solape con volúmenes

Consulta: dado un conjunto de volúmenes (esfera y AABB) y un cuerpo, qué
volúmenes solapa. Devuelve el **conjunto**, no el primero — misma razón que
`find_walls`: quedarse con uno esconde cuáles se perdieron.

Es la pieza pequeña. **No lleva estado de disparo** —«entró», «salió», «sigue
dentro»—: eso es juego.

---

## 5. Los criterios de salida

Reglas normativas, heredadas y **incumplidas en las dos últimas fases**: todo
sabotaje se ejecuta antes de escribirse y se publica cuánto separó; ningún
observable lo escribe el banco ni el asset; ninguna referencia comparte código
con lo que juzga; el banco visita el régimen del defecto.

**`T1` — La cápsula distingue lo que la esfera no puede.**
*Falla si*: (a) sobre un escalón de altura `a`, con la cápsula de altura `h > a`,
el cuerpo se apoya donde debe mientras la **esfera del mismo radio** da otro
resultado — y el criterio exige que **los dos resultados difieran**, porque si no
difieren la cápsula no compra nada y la fase no hace falta; (b) el conjunto de
pares `(cuerpo, triángulo)` de pared difiere del oráculo de fuerza bruta
segmento-triángulo; (c) un techo bajo detiene el ascenso a la altura correcta.
*Referencia*: fuerza bruta sobre todos los triángulos, escrita aparte, sin usar
`TriangleGrid` ni `closest_point_triangle`.
*Sabotajes a ejecutar*: colapsar la cápsula a su centro (tiene que separar);
usar solo el casquete inferior; invertir el orden de los casquetes.

**`T2` — El coste de la cápsula está medido en los dos caminos.**
Publica **vectorizado y escalar por separado**, cada uno contra el suelo fijo
intercalado, con dispersión y estado térmico. **No es una puerta de aprobado
hasta que el panel vea H1 medida**: fijar el umbral antes de conocer el
sobrecoste sería inventarlo, que es lo que costó el `CONSULTA_MS` de la Fase 20.
*Lo que sí es puerta desde ya*: el **cociente cápsula/esfera** en el mismo
régimen, con el número publicado.

**`T3` — El camino escalar dinámico da lo mismo que el vectorizado.**
*Falla si*: sobre la misma escena y las mismas entradas, las trayectorias de
`ScalarCollider` dinámico y de `DynamicWorld` divergen más de una tolerancia
declarada, **medida y no elegida**.
*Y el brazo que hace falta*: el transporte tiene que **existir** — un cuerpo sobre
una plataforma que se mueve termina desplazado. La Fase 20 tuvo ese transporte
muerto publicando su observable idéntico bit a bit, así que el criterio compara
contra **plataforma quieta**, no contra sí mismo.
*Sabotaje*: desactivar el transporte; usar la transformada actual en vez de la
anterior.

**`T4` — El coste del camino escalar cae como se prometió.**
*Falla si*: a M=1 el cociente escalar/vectorizado no baja del umbral declarado.
La deuda dice ×32,6 medido por el panel de la Fase 20; **ese número se
remide aquí antes de convertirse en puerta** — es exactamente el error del
`CONSULTA_MS`.

**`T5` — La semántica del nodo llega desde el fichero hasta el consumidor.**
*Falla si*: (a) un `.glb` con nodos marcados no produce las marcas; (b) las
marcas no coinciden con lo que el JSON dice, leído por una referencia con
`json.loads` que **no importa nada de `engine.assets`**; (c) un nodo sin `extras`
produce una marca en vez de ninguna.
*Sabotajes*: devolver siempre el mismo tipo; perder los extras de los nodos
hijos; aceptar un `extras` malformado sin lanzar.
*Y el control que hace falta*: **cuatro guardas que rechacen todo también
pasarían** las pruebas de rechazo, así que va un caso válido que tiene que pasar.

**`T6` — El nodo dinámico sale vivo del cocinado, y `R1` sigue separando.**
*Falla si*: (a) un nodo marcado dinámico se funde en la malla del nivel; (b) su
transformada inicial no coincide con la de la escena; (c) **`R1` deja de separar
cualquiera de sus cuatro sabotajes** — esto es una condición de no-regresión y es
la mitad del criterio; (d) el conteo de triángulos del nivel estático más los de
las mallas dinámicas no cuadra con el total.
*Sabotaje*: ignorar la marca y aplanar; emitir la malla dinámica **también** en el
nivel estático (geometría fantasma, que es el defecto que la Fase 21 encontró
entrando por la puerta de al lado).

**`T7` — El solape devuelve el conjunto y no el primero.**
*Falla si*: el conjunto difiere del oráculo de fuerza bruta; o si con volúmenes
solapados entre sí devuelve uno solo.
*Sabotaje*: quedarse con el primero; comparar contra el centro en vez de contra
el cuerpo.

### 5.1 Lo que estos criterios NO cubren, declarado

Ninguno de los siete dice nada sobre si el movimiento **se siente bien**. Eso es
del arnés diferencial, que es otra fase. Un criterio que dijera «la cápsula se
comporta como la referencia» aquí sería una promesa que este alcance no puede
cumplir.

---

## 6. El orden

1. **El 77** (`extras`), que es pequeño y del que depende el 78.
2. **El 78** (nodo dinámico), con `R1` corriendo en cada paso.
3. **El 75** (cápsula), el grande, con `T1` y su oráculo escritos **antes**.
4. **El 76** (escalar dinámico), que necesita el 75 decidido para no escribirse
   dos veces.
5. **El 79** (solape), el más pequeño, al final.

**H1′ se mide antes del paso 3**, con un prototipo tirado a la basura después. Un
número que decide la forma de la fase no se descubre a mitad de implementarla —
y H1, medida así, ya cambió el diseño antes del panel.

---

## 7. Riesgos declarados

| # | Riesgo | Qué lo dispara |
|---|---|---|
| R1 | ~~**H1 falsa**~~ **CONFIRMADA falsa antes del panel: ×3,35.** Y mal planteada: el régimen del producto (M=1, escalar) sigue sin medir — ver §2.1. **H1′ es ahora el riesgo vivo** | Medir H1′ antes del paso 3 |
| R2 | **Tocar `scene_instances` rompe el arreglo de la Fase 21** | `R1` en cada paso del 78 |
| R3 | **`ScalarCollider` dinámico mete numpy en el camino caliente** y pierde su razón de ser | `T4` lo caza si se mide de verdad |
| R4 | **La consulta ya está roja** y esta fase la encarece | El §2. Puede acabar en una decisión de dirección sobre el presupuesto |
| ~~R5~~ | ~~**S1 falso**~~ **Retirado: S1 verificado cierto** | — |
| R6 | La cápsula **no separa de la esfera** en el criterio que se escriba, y entonces no se sabe si compra algo | `T1`(a) exige que difieran |

---

## 8. Capacidad

**Estimación: producción +1.200 a +1.800 líneas, instrumento ×2 a ×3.** Base: la
Fase 20 metió `engine.collision` entero en +3.630, y esto son cinco piezas más
pequeñas sobre código que ya existe.

**La estimación de este proyecto se ha pasado ×2,5 de forma sistemática**, así
que va declarada como lo que es: una cota que el panel debe corregir, no un plan.

---

## 9. Las reglas que esta fase no puede volver a incumplir

Las cuatro de la Fase 20, incumplidas por la 21 **con la lista delante**:

1. Todo sabotaje **se ejecuta antes de escribirlo** y se publica cuánto separó.
2. Ningún observable lo escribe el banco ni el asset.
3. Ninguna referencia comparte código ni datos con lo que juzga.
4. El banco **visita el régimen del defecto** — aquí: el camino escalar a M=1,
   que es el que el producto recorre.

Y una quinta, que sale de esta misma fase:

5. **Ningún umbral de tiempo se escribe antes de medir el régimen.** El
   `CONSULTA_MS` inventado costó dos fases y una decisión de dirección. `T2` y
   `T4` declaran sus umbrales **después** de la primera medida, y lo dicen.
