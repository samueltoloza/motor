# Fase 22 — El cuerpo, el apoyo y la semántica del nivel · diseño v2

**Estado:** v2, escrito **después del panel**. Ninguna línea de producción escrita.
**Panel:** cinco jueces y tres refutadores, todos ejecutando. [Acta](fase22-v1-panel.md) · [v1 conservado](fase22-v1.md)

---

## 0. Lo que el panel cambió

El v1 no se corrige: **se sustituye**. Su frase organizadora era falsa, su alarma
medía el régimen equivocado, **ninguno de sus siete criterios arbitraba**, tres
de sus cinco supuestos de reutilización eran falsos y su orden de prioridades
estaba invertido.

**Los seis cambios que gobiernan este documento, cada uno con su número:**

1. **El orden se invierte.** El v1 hacía de la cápsula el plato fuerte y del
   `ScalarCollider` dinámico un secundario. Medido sobre el bucle real del
   producto: el frame está en **153,1 % del presupuesto de gameplay (ROJO)**, de
   los cuales **`DynamicWorld.step` es el 76,9 %** y las tres consultas el
   20,4 %. Poner el camino escalar lo deja en **33,0 % (VERDE)**. **El escalar
   dinámico no es una optimización: es lo único medido que devuelve el frame al
   presupuesto.**
2. **La alarma del v1 era del régimen equivocado, pero el rojo existe.** Separados
   los dos ejes: el conteo de triángulos aporta **×1,46** y los cuerpos ×5,71. Lo
   que manda son los **candidatos por punto**. Y `find_floor` a M=1.000 **sobre
   el nivel real del producto** mide 0,92 suelos contra una puerta de 0,7387:
   **rojo por ×1,25**. No es un rojo de banco, es un rojo de M=1.000. A M=32 hay
   ×3,85 de margen.
3. **El motor no tiene una noción de apoyo: tiene cuatro, y el juego usa la peor.**
4. **La cápsula no tiene un coste, tiene una banda** de ×1,015 a ×5,404 según el
   emplazamiento, y esa covariable no la publicaba nadie.
5. **Tres reutilizaciones que el v1 daba por hechas no existen**, y una que daba
   por inexistente sí existe.
6. **En esta máquina no se publica ningún absoluto en milisegundos.** La
   dispersión intrínseca medida durante el panel fue **2,04**, contra el 1,041
   caracterizado en la Fase 17 y el 1,30 que `S28` declara como frontera.

---

## 1. Las cuatro nociones de apoyo, que es el hallazgo de fondo

| noción | dónde | qué es |
|---|---|---|
| `find_floor` | `queries.py:132` | punto, contención XZ, **FLOOR hasta 89,43°** (`NORMAL_Y_FLOOR = 0.01`) |
| `DynamicWorld.support` | `dynamic.py:505` | geométrica, con radio y `SUPPORT_SKIN`, `ny >= 0,5` (60°) |
| `_deepest_contact` | `resolve.py:157` | geométrica pura, **sin clase ni ángulo** |
| `abs(v[1]) < 0.6` | `games/plataformas/__main__.py:440` | **la que el juego usa de verdad** |

Consecuencias medidas:

- Si el juego pregunta «¿tengo suelo?», `find_floor` **dice que sí en una pared
  de 89°**.
- El heurístico del juego dice «apoyado» durante **9 frames mientras el cuerpo ya
  cae** de un voladizo — permitiría saltar en el aire.
- **El motor no tiene ninguna regla de pendiente andable.** El v1 daba por hecho
  que sí. `SUPPORT_NY` no decide si una pendiente te sostiene: cruzar los 60°
  mueve el desplazamiento de 4,2986 a 4,4122 m, o sea **nada**. Lo que gobierna
  es el transporte.
- **`SUPPORT_NY` está exportado en `__all__` y reasignarlo NO HACE NADA** — el
  nombre público es una copia. Un mando que promete y no está conectado, la misma
  clase de defecto que el `by_grid` muerto que la Fase 20 retiró.

**Y el deslizamiento sin fricción NO es un defecto:** está documentado, y el
juego puede anularlo desde fuera del bucle. Medido, poniendo `v = 0` cada frame
sobre una rampa de 5°: de 3,4874 m a **0,0434 m, ×80,3**. Lo que queda son
0,36 mm/frame de discretización de primer orden, que se parte a la mitad al
partir `dt`. **Eso se declara con el número y no se arregla.**

---

## 2. El alcance: seis subsistemas, en orden de lo que arregla el frame

La numeración del v1 queda **superada**.

| # | Subsistema | Por qué está y en qué orden |
|---|---|---|
| **75** | **`ScalarCollider` dinámico** | Devuelve el frame de 153,1 % a 33,0 %. Es el único con esa propiedad medida |
| **76** | **Consultas escalares con radio** (`find_floor`/`find_ceiling`/`find_walls`) | Hoy **no existen**: `ScalarCollider` expone un solo método. El jugador paga numpy por una respuesta que además es errónea en los bordes |
| **77** | **El contacto de apoyo, publicado** | Una definición, no cuatro, disponible por los tres caminos, con su piel y su ángulo declarados |
| **78** | **`extras` de glTF** | La marca ya viaja en el fichero; solo falta leerla |
| **79** | **Nodo dinámico vivo** | Necesita el 78, y necesita `export_glb` multi-nodo, que hoy no existe |
| **80** | **Cápsula** | El más caro y el que menos arregla del frame. Va al final **a propósito** |

### 2.1 Lo que sale del alcance, y por qué

- **El solape con volúmenes (el 79 del v1) se retira.**
  `engine.spatial.SpatialGrid.within_radius` ya devuelve **el conjunto** dentro
  de un radio en CSR, que es literalmente el requisito, y las capas lo permiten
  —`test_layering` sitúa `spatial` y `collision` las dos en L2—. El docstring que
  lo descartaba argumenta sobre **triángulos**, y un volumen es un punto con
  radio. Limitaciones reales: es XZ y punto contra punto, así que el brazo Y y el
  AABB quedan como deuda **con su nombre**, no como subsistema.
  Y su coste medido no lo justificaba: a 150 volúmenes el motor compraría
  **18 µs/frame, el 1,2 % del presupuesto**.
- **La máquina de estados de movimiento, coleccionables, HUD, enemigos,
  transiciones**: juego.
- **`engine.ai` para pocos agentes**: queda fuera, y **el motivo del v1 era
  falso**. No es que cueste —41 µs para un agente, el 0,25 % de un frame—, es que
  la **forma** no encaja: puntuación por utilidad contra una máquina de estados
  autorada.
- **El arnés diferencial** contra la referencia: instrumento, y su propia fase.

---

## 3. El presupuesto, medido sobre el bucle real del producto

El bucle de `games/plataformas/__main__.py` hace, cada frame, `DynamicWorld.step`
**con la plataforma móvil** y **las tres** consultas. Eso se leyó del código, no
se supuso — el v1 midió el camino estático y dos consultas, y por eso su reparto
estaba mal.

| | suelos | % de los 1,5 ms |
|---|---|---|
| **frame del producto (step + 3 consultas)** | **2,3235** | **153,1 % — ROJO** |
| — `DynamicWorld.step` con plataforma | 1,9751 | **76,9 % del frame** |
| — las tres consultas | 0,5002 | 20,4 % del frame |
| — `move_and_slide` escalar | 0,0135 | 0,9 % |
| **frame con el move escalar** | **0,5004** | **33,0 % — VERDE** |

**La plataforma móvil multiplica `step` por ×3,77** (1,9751 contra 0,5235), y ahí
es donde no había mirado nadie. Quitar dos consultas deja el frame **rojo**
(128,5 %); poner el escalar lo pone **verde**.

### 3.1 El cruce escalar/vectorizado: el ×32,6 heredado está refutado

| régimen | cociente numpy/escalar |
|---|---|
| ráfaga con caché caliente | ×23,96 [15,91 · 29,46] |
| una llamada por muestra | ×13,78 [7,89 · 20,08] |
| 1 MiB ensuciado entre llamadas | ×3,46 [2,04 · 4,37] |
| **frame del producto** | **×1,70 [1,38 · 2,22]** |

**El ×32,6 queda fuera de los cuatro.** La variable está aislada: **cuánta
memoria toca el resto del frame entre dos llamadas de física**. Las listas del
`ScalarCollider` ocupan 343 KiB, en la frontera de L2, y el cociente va monótono
de ×24,8 a ×4,2 según se ensucie la caché.

**Al v2 entra ×1,70 en el frame del producto** —lo que la fase puede prometer— y
×13,8 por llamada aislada como diagnóstico. Escribir la puerta desde el ×32,6
suspendería al código sano.

---

## 4. La forma

### 4.1 El 75 — `ScalarCollider` dinámico

**El supuesto del v1 era falso.** «Con las listas de Python que ya usa» no basta:
casi todo lo de `DynamicWorld` es numpy. Medido, solo el álgebra de matrices si
el escalar consume `DynamicMesh` tal cual: con **4 plataformas cuesta el 273,6 %
del coste escalar entero**, y con 16 el 1041 %.

**La forma correcta, medida:** el álgebra de la rígida se reescribe **en Python
puro sobre 12 floats** (`Rᵀ` y `−Rᵀt`). Medido: **×3,2 a favor de Python puro**
sobre numpy, y el paso completo escalar dinámico sale a **×1,27** sobre el
estático. `DynamicMesh` gana un accesor de matriz como tupla, o el escalar cachea
`transform.tolist()` cuando cambia. **Ningún `ndarray` cruza el camino caliente.**

**Y un contrato que hay que reproducir, no descubrir:** `DynamicWorld.step`
transporta con el soporte del **frame anterior**. Un escalar ingenuo que
transporte desde el frame 1 diverge **3,3 cm — un frame de delta exacto**, que no
es ruido de float y ninguna tolerancia honesta cubre.

### 4.2 El 76 — las consultas escalares, con radio

`ScalarCollider` expone **un solo método público**. No hay `find_floor`,
`find_walls` ni `find_ceiling` escalares: el jugador a M=1 paga numpy.

**Y llevan radio, no «el punto desplazado».** El v1 decía «suelo desde el casquete
inferior, más el radio como tolerancia»; medido, **consultar desde el casquete da
exactamente el mismo resultado que desde el centro**. La banda ciega no se
mueve.

**Lo que la banda es de verdad, refinado por el refutador:** `DynamicWorld.support`
cubre 0,4330 de los 0,5000, así que la banda donde **nadie** sostiene mide
**0,0670 m**, no 0,5. Pero lo que sobrevive es peor que la banda:

- Caminando hacia el filo a 1 m/s hay **22 frames consecutivos (0,367 s)** con
  `find_floor` ciego.
- Y con `max_drop = inf` no responde «sin suelo»: responde **h = −0,000**, el
  suelo **4,5 m por debajo** del triángulo que el cuerpo está tocando. **Una
  respuesta equivocada, no una ausencia.**

Coste medido del `find_floor` escalar con radio: **×2,13–3,11** sobre la versión
de punto, y sigue siendo **×4,8 más barato** que el `find_floor` de numpy.

### 4.3 El 77 — el contacto de apoyo, publicado

Una definición y un sitio: normal, ángulo, fuente (estático o `source_id`),
distancia, disponible desde `move_and_slide`, `ScalarCollider` y `DynamicWorld`.
Hoy el motor **calcula** el contacto de apoyo en `DynamicWorld._support_contact` y
**lo tira**; `support` publica el `source_id` y nunca el ángulo.

`SUPPORT_NY` pasa a **parámetro**, y **o se conecta o se retira de `__all__`**:
hoy está exportado y reasignarlo no hace nada.

**El umbral de pendiente andable lo pone el juego.** El motor reporta `ny`.

### 4.4 El 78 — `extras`: el nodo dice qué es

`parse_glb` ya los conserva intactos, **verificado**. Y `scene_instances` **no
cambia de forma**: ya devuelve el índice de nodo, así que los `extras` se leen del
`gltf` que el llamante tiene. Cambiar la forma de la instancia rompería **6
sitios de desempaquetado**, y no hace falta.

**El muro real es `import_glb`**, que devuelve `MeshAsset` —tres campos, ningún
sitio por nodo— y tira el dict al salir. Tiene **~30 llamantes enumerados**. Por
tanto: **función nueva** (`import_scene`), no retorno cambiado.

Guardas obligatorias, con el precedente de `read_image_bytes`: `extras` que no sea
objeto, claves no textuales, valores no serializables, profundidad acotada.

### 4.5 El 79 — el nodo dinámico vivo

**El riesgo del v1 apuntaba al sitio equivocado.** `scene_instances` sale intacto.
Lo que se rompe es **el oráculo de `R1`**: medido, suspende en cuanto un nodo sale
del nivel estático (motor 20 contra referencia 24), y arreglarlo choca con la
regla «ninguna referencia comparte código ni datos con lo que juzga».

Y hacen falta dos piezas que el v1 no nombraba:

- **`export_glb` está cableado a un solo nodo** —`"nodes": [{"name":…, "mesh":0}]`—
  y no sabe emitir transformadas ni `extras`.
- **`import_glb` funde los nodos**: medido, dos nodos con la misma malla dan
  **1.360 triángulos en un solo `MeshAsset`**, sin sitio donde separar el dinámico.

**Lo que sí está entregado y medido:** `DynamicMesh`/`DynamicWorld` transportan de
verdad, verificado con control de plataforma quieta y sabotaje, en traslación
(3,966664 m contra 0,000000) y en rotación fuera de eje. **Eso vale para el camino
vectorizado; para el escalar del 75 es código nuevo**, y el v1 invitaba a leerlo
al revés.

### 4.6 El 80 — la cápsula

**No tiene un coste: tiene una banda**, función monótona de cuántas pruebas finas
ejecuta la llamada — la covariable que nadie publicaba:

| régimen | pruebas finas / llamada | cápsula/esfera |
|---|---|---|
| campo abierto, sin pared en rango | 0 | ×1,015 |
| **ponderado por el nivel** | mediana 37 | **×4,20 [3,74 · 5,08]** barata · **×4,75** completa |
| techo, núcleo aislado | — | ×5,05 |

Los ×2,02 y ×3,832 de dos jueces **caben los dos dentro de la banda**: no se
contradecían, medían emplazamientos distintos.

**Las dos salidas del v1, decididas con número:**

- **(a) dos esferas: descartada.** Su hueco con h=1,8 es **0,200 m = 40 % del
  radio** —el 0,143 publicado corresponde a h=1,70—, y su coste en el camino que
  el producto recorre es **×1,27 ponderado**, no ×1,031: ese número mide el
  camino de numpy, cuya llamada cuesta 0,348 ms. Y hay un motivo estructural: el
  criterio exige que la cápsula **difiera** de la esfera, y las dos esferas
  difieren de la cápsula justo ahí.
- **(b) recorte por caja XZ: adoptada.** Exacta por construcción —**cero pares
  perdidos** en los cuatro emplazamientos— y corta el sobrecoste a la mitad.

**La prueba de cruce se conserva.** Cuesta **×1,07–1,12**, no el ×1,90 que se
sospechaba. Quitarla compra un 7 % y regala una distancia errónea en **4.592 de
4.592** cruces. Y si alguna vez se quitara, **`h < 4r` pasa a invariante
comprobado** — el v1 no fijaba `h` en ninguna parte.

**`h` y `r` se declaran aquí:** `r = 0,5` (el `BODY_RADIUS` del repo), `h = 1,8`.

---

## 5. Los criterios

**Los siete del v1 están retirados: ninguno arbitraba.** Lo que sigue nace de lo
que el panel midió, y cada uno lleva la covariable que le faltaba al anterior.

**`U1` — El frame del producto vuelve al presupuesto.**
*El criterio que gobierna la fase.* Falla si el frame `step + 3 consultas` con la
plataforma móvil no baja del 100 % del presupuesto de gameplay, medido en
**suelos intercalados** y publicando la descomposición por pieza.
*Referencia*: el frame de hoy, **2,3235 suelos / 153,1 %**, medido antes de tocar
nada. *Sabotaje*: desviar el camino escalar al vectorizado — tiene que volver al
rojo.

**`U2` — El escalar dinámico no toca numpy en el camino caliente.**
**Brazo de mecanismo, no de reloj**, porque el reloj no llega: medido, la fuga de
numpy más barata da un cociente de **[0,890 · 2,011]**, que **cruza 1,0**. Un
cronómetro a M=1 no distingue una fuga del ruido.
*Cómo*: sustituir `numpy` en los globales del módulo por una trampa que lance en
cualquier acceso, y correr un paso. **Ejecutado en el panel**: el código de hoy
pasa; la versión con fuga queda **cazada**. Discriminación binaria.

**`U3` — El escalar dinámico reproduce el contrato del vectorizado.**
Falla si la trayectoria diverge por encima de una tolerancia **con horizonte
declarado en frames** — medido, el suelo de divergencia crece **×200 entre el
frame 1 y el 600**, así que una tolerancia sin horizonte no es un número.
Y falla si **el transporte usa el soporte del frame actual** en vez del anterior:
esa diferencia vale **3,3 cm**, es estructural y ninguna tolerancia la cubre.
*Y compara también `support`*, no solo posición: un escalar mudo en apoyo pasaría
un criterio de trayectoria y dejaría a la máquina de estados sin `grounded`.
*Control*: plataforma **quieta**, no sí mismo. *Sabotaje*: transporte desactivado.

**`U4` — La consulta de suelo responde en el borde.**
Falla si, con el cuerpo apoyado en la arista de un borde, la consulta dice «sin
suelo» **o responde un suelo que no es el que toca**. El caso medido: `max_drop =
inf` devuelve el suelo **4,5 m por debajo** del triángulo en contacto.
*El brazo que hace falta*: barrido de la banda con su **anchura publicada**, y
contra un **oráculo geométrico**, no contra la esfera — hoy esfera y cápsula
fallan **igual** aquí, así que compararlas no arbitra.
*Régimen*: recorrido caminando hacia el filo, donde hay **22 frames ciegos**.

**`U5` — Hay una sola definición de apoyo, y es alcanzable.**
Falla si dos de los caminos (`move_and_slide`, `ScalarCollider`, `DynamicWorld`)
dan respuestas distintas sobre la misma escena, o si el umbral de pendiente no se
puede cambiar desde fuera del motor.
*Sabotaje ejecutado en el panel*: reasignar `engine.collision.SUPPORT_NY` **no
hace nada hoy** — el criterio tiene que cazar eso.
*Y un brazo contra el producto*: el heurístico `abs(v[1]) < 0.6` del slice dice
«apoyado» en **9 frames de caída**; con la definición nueva tiene que dejar de
decirlo.

**`U6` — El coste de la cápsula se publica con su covariable.**
**Falla si `pruebas_finas_por_llamada` vale cero** — es la única forma de que el
banco visite el régimen del defecto. Medido en el panel: con el conjunto de
cuerpos de `S28`, el test fino corre sobre **cero triángulos de clase pared**,
así que **el código de la cápsula nunca se ejecuta ahí** y cualquier cociente
medido es máquina. El propio §2.1 del v1 confesó ese error y otro banco lo
repitió.
*Publica*: cociente **y** pruebas finas por llamada, en **campo abierto** (×1,015)
y **ponderado por el nivel** (×4,20), con dispersión y estado térmico.
*Puerta*: el frame del producto con cápsula sigue bajo el 100 % (`U1`).

**`U7` — La cápsula distingue lo que la esfera no puede, sobre geometría autorada.**
*El escalón del v1 se retira*: medido, esfera y cápsula dan **el mismo resultado
en 11 de 11 alturas**. Subir un escalón es código de juego.
*Lo que sí separa, medido*: **paneles verticales en bandas de altura**. Panel a la
altura de la cabeza — esfera pasa de largo (x=10,0), cápsula bloqueada (x=0,7):
**9,30 m**.
*Y el nivel del slice no sirve*: **cero cruces en 4.900 emplazamientos y cero
divergencias en 3.600** — sus paredes son verticales y de altura completa. **La
geometría del criterio se autora**: un poste corto a la altura de la cintura y una
losa de más de `2r` de canto.
*Sabotaje retirado*: «invertir el orden de los casquetes» separa **0,000e+00** —
la distancia a un segmento es invariante al orden de sus extremos. Es un no-op,
no un sabotaje. En su lugar: **desplazar el casquete superior a `h` en vez de a
`h − r`**.
*Y el oráculo*: tiene que resolver el **cruce** segmento-triángulo con un caso que
lo ejerza. El oráculo ingenuo da **1,000000 m donde la distancia real es 0,0**, y
firmaría en verde un cuerpo que atraviesa la pared.
*Y no puede compartir el filtro de clase con lo que juzga*: hoy `find_walls`
filtra `surface == WALL` y el oráculo del v1 también, de modo que el criterio no
podía suspender por una superficie de suelo/techo que corta el tronco.

**`U8` — La semántica del nodo llega del fichero al consumidor.**
*El asset del v1 no servía*: de las once escenas **una sola** lleva `extras`, con
**un** nodo, **un** tipo y **ningún hijo marcado** — así que «devolver siempre el
mismo tipo» y «perder los extras de los hijos» **no pueden separar**.
*El asset sube a*: **dos nodos marcados con tipos distintos**, uno **hijo de
otro**, y un tercero sin `extras`.
*Control*: **uno por guarda, en la frontera aceptante** — medido, un caso válido
plano deja **una de las cuatro guardas sin cubrir** (caza 3/4); anidado en la
frontera caza 4/4.
*Referencia*: `json.loads` sin importar nada de `engine.assets`.

**`U9` — El nodo dinámico sale vivo, y `R1` no se rompe.**
*Reescrito*: el brazo de no-regresión del v1 **no podía fallar**. Medido: roto
`scene_instances` de tres formas, **0 de 4 sabotajes de `R1` dejan de separar**,
porque el brazo de sabotajes reimplementa el aplanado sobre el oráculo.
*Ahora*: `tests/test_gltf_grafo.py` **entero** en verde, y el `_saboteado` de `R1`
pasa a construirse **encima de `scene_instances`**.
*Y el conteo*: el total de triángulos tiene que salir de **los accessors del
`.glb` leídos aparte**, no del propio cocinado, o es tautológico.
*Sabotaje*: emitir la malla dinámica **también** en el nivel estático.

### 5.1 Lo que ningún criterio de esta fase cubre

Que el movimiento **se sienta bien**. Eso es del arnés diferencial contra la
referencia, y es otra fase.

---

## 6. El orden

1. **El 75** (`ScalarCollider` dinámico). Es lo que devuelve el frame al verde.
2. **El 77** (contacto de apoyo). El 75 lo necesita para que `U3` compare `support`.
3. **El 76** (consultas escalares con radio). Cierra el 46,5 %… que medido es el
   20,4 %, y arregla la banda ciega.
4. **El 78** (`extras`), pequeño y del que depende el 79.
5. **El 79** (nodo dinámico), con `tests/test_gltf_grafo.py` en verde en cada paso.
6. **El 80** (cápsula), al final, con el recorte (b) dentro desde el principio.

---

## 7. Riesgos declarados

| # | Riesgo | Estado |
|---|---|---|
| A | El oráculo de `R1` tiene que aprender la regla del nodo dinámico, y eso roza la regla de independencia | **Vivo.** Es el riesgo real del 79; el del v1 apuntaba a `scene_instances`, que sale intacto |
| B | `export_glb` no sabe emitir varios nodos | **Vivo**, y no estaba presupuestado en el v1 |
| C | La máquina no da ventana quieta: dispersión **2,04** contra el 1,30 de la frontera | **Vivo.** Ningún absoluto es publicable; todo cociente pareado |
| D | El nivel del slice **no puede ejercer** ni el cruce ni el hueco de la cápsula | **Vivo.** `U7` autora su geometría |
| E | ~~H1 falsa~~ | **Resuelto**: la cápsula es una banda, no un número |
| F | ~~S1 falso~~ | **Retirado**: `parse_glb` conserva los `extras` |

---

## 8. Capacidad

**Estimación: producción +1.400 a +2.000 líneas, instrumento ×2 a ×3.** Sube
sobre el v1 porque entran dos piezas que no estaban —las consultas escalares y el
contacto de apoyo— y sale una —el solape con volúmenes—.

La estimación de este proyecto se pasa **×2,5 de forma sistemática**. Va como
cota, no como plan. **El recorte elegido de antemano, si hace falta: el 80**, que
es el que menos arregla del frame y el que más cuesta.

---

## 9. Las reglas que esta fase no puede incumplir

Las cuatro de la Fase 20, incumplidas por la 21 y **por el v1 de ésta**:

1. Todo sabotaje se ejecuta antes de escribirlo y se publica cuánto separó.
2. Ningún observable lo escribe el banco ni el asset.
3. Ninguna referencia comparte código ni datos con lo que juzga.
4. El banco **visita el régimen del defecto** — y aquí eso tiene número:
   `pruebas_finas_por_llamada > 0`, y `U6` falla si vale cero.

Y las que salen de este panel:

5. **Ningún umbral de tiempo se hereda.** El `CONSULTA_MS` costó dos fases; el
   ×32,6 está refutado en cuatro regímenes y habría suspendido al código sano.
6. **Todo cociente se publica con su covariable.** El del emplazamiento de la
   cápsula recorre ×1,015 a ×5,404 y sin ella dos jueces midieron «lo mismo» y
   dieron números incompatibles.
7. **Ningún absoluto en milisegundos mientras la dispersión pase de 1,30.**
