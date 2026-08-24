# Fase 20 — diseño: superficies

**La fase que abre un género.** Diecinueve fases construyeron un motor de
simulación: miles de agentes vectorizados sobre un plano, con colisión de
círculos en XZ y terreno de altura por columna. Todo lo que hay está medido, y
nada de ello sabe qué es una pared.

Esta fase construye lo que falta para que un cuerpo se mueva por geometría
arbitraria: **malla de colisión triangular, las consultas de suelo, techo y
pared, movimiento resuelto sin túneles, plataformas móviles, cámara de
seguimiento y sonido desde fichero**. Al terminar, el motor puede correr un
plataformas 3D en tercera persona. Escribir ese juego sigue siendo otra cosa.

**Por qué esta fase y no otra.** La lista de deuda del roadmap tiene doce puntos
y ninguno abre una capacidad: son instrumento, red y acabado. El director eligió
capacidad. Es coherente con el cierre de la Fase 19 — *«lo único que faltará para
tener un juego es hacer el juego»*—, y esta fase señala el punto donde aquella
frase era optimista: para un juego **de este género** faltaba un subsistema
entero.

---

## 0. El alcance, y lo que queda fuera con nombre

Seis subsistemas y un producto que los ejercita.

| entra | qué es | por qué |
|---|---|---|
| **63 — la malla y su rejilla** | Triángulos en SoA, clasificados por normal, indexados en celdas XZ | Es el sustrato. Sin él no hay ninguna de las consultas |
| **64 — las tres consultas** | `find_floor`, `find_ceiling`, `find_walls`, **por lotes** | Es lo que un personaje pregunta cada frame. Vectorizadas, no escalares: ver §2 |
| **65 — movimiento resuelto** | Integración con subpasos y resolución de penetración contra las tres clases | Sin esto, a velocidad de salto se atraviesan paredes |
| **66 — geometría dinámica** | Mallas con transformada propia; consulta en espacio local; transporte del cuerpo apoyado | Las plataformas móviles son la mitad del diseño de niveles del género |
| **67 — cámara de seguimiento** | Órbita amortiguada con colisión contra la malla | Hoy solo hay `FlyCamera`, que es de depuración |
| **68 — audio desde fichero** | Decodificador WAV sobre la biblioteca estándar | El mezclador es bueno y no tiene de qué comer |
| **69 — el slice** | `games/plataformas`: un nivel, un cuerpo, cámara y sonido | Es lo que hace falsables a los otros seis. Ver `S10` |

**Fuera, y con nombre:**

- **El controlador de personaje completo.** Las ~100 acciones del género —triple
  salto, pared, embestida, nado— son **código de juego**. El motor entrega lo que
  ellas necesitan (65, 66) y el slice demuestra tres: correr, saltar, apoyarse.
  Meter las cien aquí convierte la fase en un juego a medias.
- **OGG/Vorbis.** Exige una dependencia y la lista blanca del Nivel A es cerrada
  (Constitución §2). Se entrega WAV, que no pide nada. Abrir OGG es **enmienda
  constitucional y decisión del director**, no omisión de esta fase.
- **El kernel nativo de colisión.** La Constitución §2 lo permite *cuando el banco
  demuestre que Python es el cuello de botella*. Aquí no hay banco todavía porque
  no hay implementación. `S6` mide el presupuesto; si no cabe, la escalada se abre
  **con el número delante**, y por su orden: vectorizar el eje que no colapsa,
  luego Cython, luego C. Bajar a C el primer día porque «la colisión es lenta»
  repetiría el error que la optimización 3 de la Fase 11 documentó — se ganó
  **11,6×** sin salir de numpy, y quien iba a bajar a C ni había vectorizado.
- **El terreno de altura (subsistema 44).** Sigue retirado. Un heightmap es un
  caso particular de malla y **esta fase lo hace redundante para colisión**; lo
  que no toca es su malla de render por chunks.
- **La UI.** Ya no es deuda: la Fase 19 la dejó en **0,546 ms para 1.000 widgets,
  ×462**.

---

## 1. Sobre el panel: se hace, y estas son las tres preguntas

La Fase 19 se saltó el panel y lo argumentó: sus cinco frentes eran mecánicos y no
había diseño que juzgar. **Aquí lo contrario.** Hay tres decisiones con alternativa
real, cada una capaz de costar la fase si sale mal, y ninguna se resuelve
razonando bonito: se resuelven con un reproductor.

**Pregunta 1 — ¿rejilla uniforme o BVH?**
La propuesta es rejilla, y el argumento es de reutilización: [`SpatialGrid`](../../src/engine/spatial/grid.py)
ya tiene `order`/`start`/`counts` medidos, y [`ray.c`](../../src/engine/native/ray.c)
ya trae el DDA de Amanatides–Woo **con el tratamiento del anillo**, que es la
trampa que costó 34 discrepancias por cada 1.000 rayos en la Fase 11. El contra:
una rejilla uniforme degrada con geometría de densidad desigual —un nivel con un
interior detallado y un exterior vacío—, y ahí un BVH no degrada. **Lo que el
panel tiene que atacar**: si la degradación aparece dentro del rango de un nivel
real o solo en un caso construido. Se decide midiendo las dos sobre la misma
malla, no discutiendo.

**Pregunta 2 — ¿subpasos o barrido analítico?**
La propuesta es **subpasos** acotados por la velocidad máxima declarada, con la
resolución de penetración después de cada uno. Es mucho menos código que un
barrido de cápsula contra triángulo, que es el trozo de matemática más delicado de
toda la fase (los tres casos cara/arista/vértice y sus degeneraciones). El contra:
los subpasos cuestan tiempo lineal en la velocidad, y `S6` es donde eso se paga.
**Lo que el panel tiene que atacar**: si el número de subpasos que `S4` va a exigir
cabe en el presupuesto de `S6`. Si no cabe, la fase cambia de forma y conviene
saberlo antes.

Y una observación que el panel debe pesar: el juego de referencia **no hace
barrido** —resuelve por posición después de mover—, y de ahí salen sus atravesados
de pared más famosos. Copiar ese diseño heredaría sus defectos. Es la primera vez
en este proyecto que la referencia externa es un antimodelo, y conviene decirlo en
voz alta.

**Pregunta 3 — plataformas móviles: ¿transformar la consulta o reindexar la malla?**
La propuesta es transformar el punto de consulta al espacio local de la plataforma
por la inversa de su matriz, y devolver el resultado al espacio mundo. Cuesta O(1)
por plataforma y la malla se indexa **una vez**. La alternativa —reinsertar sus
triángulos en la rejilla global cada frame— es más simple de razonar y cuesta O(T)
por plataforma y frame. **Lo que el panel tiene que atacar**: si la primera se
sostiene cuando un cuerpo toca dos plataformas a la vez, que es el caso que rompe
las implementaciones ingenuas.

---

## 2. La forma: dónde vive cada cosa

Paquete nuevo **`engine.collision`**, en **L2** — motor puro, sin plataforma. No
cuelga de `engine.physics` (que es L3 y es *dinámica de agentes*, otra cosa) ni de
`engine.spatial` (que indexa puntos, no superficies). Identificadores en inglés,
como manda la Constitución §5b.

```
engine/collision/
    mesh.py        63  CollisionMesh: SoA de triángulos + clasificación
    grid.py        63  TriangleGrid: celdas XZ con rango Y por celda
    queries.py     64  find_floor / find_ceiling / find_walls, por lotes
    resolve.py     65  move_and_slide: subpasos + resolución
    dynamic.py     66  DynamicMesh: matriz propia, consulta en local
```

**La representación es SoA y el precómputo es lo que decide el coste.** Por
triángulo: los tres vértices, la normal, la constante del plano, la caja XZ y la
clase. Todo en arrays paralelos `float32` C-contiguos, que es el contrato que el
ECS ya cumple con el render.

**Las consultas son por lotes, y esto no es un detalle de estilo.** La forma
natural del género es escalar —un personaje pregunta por su suelo—, y en este motor
esa forma está prohibida en hot paths por la Constitución §2 Nivel B: *numpy
escalar es más lento que Python puro*. La firma es `find_floor(points)` con
`points` de forma `(M, 3)`, y un personaje solo es `M = 1`. Así el mismo código
sirve a quinientos enemigos, que es donde este motor gana y donde el juego de
referencia, atado a su hardware, no podía.

**La clasificación por normal** parte los triángulos en tres clases por la
componente Y de su normal, con un umbral declarado como constante del módulo. La
partición tiene que ser **exhaustiva y disjunta**: es la condición que `S1`
verifica y el sitio exacto donde un `>=` en vez de un `>` mete un triángulo en dos
clases y produce un fallo que solo se ve seis meses después, en una rampa concreta.

---

## 3. Los criterios

Todos falsables, todos con sabotaje que **tiene que romperlos**, y todos medidos
con la metodología del §4 de la Constitución: mediana, dispersión publicada, estado
térmico declarado, `--headless`.

`S1` — **La clasificación es exhaustiva y disjunta.**
Sobre una malla con normales barriendo todo el rango, cada triángulo cae en
exactamente una clase.
*Falla si*: alguno cae en dos o en ninguna.
*Sabotaje*: cambiar una comparación estricta por no estricta en el umbral. Tiene
que producir solapamiento en el borde exacto.
*Y publica* cuántos triángulos caen a menos de 1e-3 del umbral — la banda donde la
clasificación es frágil, que sin publicarla se lee como que no existe.

`S2` — **`find_floor` devuelve lo mismo que la fuerza bruta. Cero discrepancias.**
10.000 puntos aleatorios × 20 semillas, sobre malla real importada por glTF, con
voladizos y suelos superpuestos.
*Falla si*: una sola discrepancia.
*Sabotaje*: quitar el anillo de celdas vecinas. En la Fase 11 el mismo defecto dio
**34 de 1.000**; aquí tiene que dar un número parecido o el criterio no está
mirando donde dice.
Este es el criterio central de la fase. Está calcado del `C11` de la Fase 11 porque
aquél funcionó.

`S3` — **`find_ceiling` distingue plantas.**
Un punto entre dos pisos devuelve el techo de **su** piso, no el del otro.
*Falla si*: una discrepancia contra fuerza bruta sobre una malla de dos plantas.
*Por qué existe aparte de `S2`*: es exactamente lo que un heightmap no puede
representar, así que es la prueba de que la fase entregó lo que decía.

`S4` — **Un cuerpo no atraviesa una pared.**
Recorrido de 10.000 frames con dirección aleatoria a la velocidad máxima declarada,
dentro de una caja cerrada de triángulos. Salir de la caja es medible sin
ambigüedad.
*Falla si*: una sola salida.
*Sabotaje*: desactivar los subpasos. Tiene que producir fugas, **y se publica
cuántas** — ese número es lo único que justifica que el subsistema 65 exista.
*Y publica* el número de subpasos que hizo falta, que es la entrada de `S6`.

`S5` — **La penetración residual se publica, con muestra honesta.**
Como ya hace [`penetracion_residual`](../../src/engine/physics/collision.py) y su
variante honesta. No hay puerta de aprobado: hay número publicado. Una penetración
de la que no se dice el máximo es una que nadie ha mirado.

`S6` — **Las consultas caben en el presupuesto.**
*Listón declarado antes de medir*: **1.000 cuerpos consultando suelo y paredes cada
frame en ≤ 1,0 ms**, mediana, headless, sobre una malla de ≥ 50.000 triángulos.
El §4 da 1,5 ms a gameplay; se pide menos que eso porque el gameplay tiene que
hacer algo más que preguntar dónde está el suelo.
*Se mide pareado contra la fuerza bruta*, alternando muestra a muestra e
invirtiendo el orden intra-par, y se publica el factor de la rejilla con su
dispersión.
*Si no se cumple*: no se baja a C. Se abre la escalada del §2 por su orden y con el
perfil delante.

`S7` — **Un cuerpo apoyado en una plataforma que se mueve y gira se queda donde
estaba.**
600 frames sobre una plataforma con traslación y rotación simultáneas.
*Falla si*: la posición relativa deriva más de 1 cm.
*Sabotaje*: aplicar solo el delta de traslación y no el de rotación. Tiene que
producir una deriva grande y creciente.
*Y el caso que rompe a los ingenuos*: dos plataformas tocándose a la vez, que es la
pregunta 3 del panel.

`S8` — **La cámara no entra en la geometría.**
Recorrido guionizado por el nivel del slice.
*Falla si*: un solo frame con el punto de vista dentro de un sólido.
*Y publica lo que el criterio tapa*: en cuántos frames la cámara tuvo que acercarse
para evitarlo, y cuánto. Sin ese segundo número, «no atraviesa» no distingue una
cámara buena de una que vive pegada a la nuca. Es la lección del *foot locking*,
que pasaba con 2,068 % de deslizamiento mientras **tapaba un 33,178 %**.

`S9` — **Un WAV suena.**
Decodificado bit-idéntico contra una referencia, mezclado por el anillo existente.
*Falla si*: hay un solo underrun en 600 frames del slice, o si las muestras no son
idénticas.
*Sabotaje*: desalinear el índice de lectura en una muestra. Tiene que romper la
identidad.

`S10` — **El slice existe, se juega, y ejercita los seis subsistemas.**
`games/plataformas`: un nivel con rampas, un voladizo, dos plantas, una plataforma
móvil; un cuerpo que corre, salta y se apoya; cámara y sonido.
*Falla si*: alguno de los seis subsistemas no tiene un llamante dentro del
ejecutable del slice.
*Por qué este criterio manda sobre los otros*: el modo de fallo mejor documentado
de este proyecto es entregar un subsistema que ningún producto ejercita. El
subsistema 48 emitió **0 deltas** en la colonia durante cuatro fases mientras sus
criterios pasaban en verde, y el criterio que debía cazarlo **no podía fallar** —
rango dinámico del 0,14 %. `S10` es el seguro contra eso, y se comprueba
**ejecutando el juego**, no leyendo imports.

---

## 4. El orden

1. **63, la malla y la rejilla.** Todo lo demás la necesita. Y trae la pregunta 1
   del panel, que decide si el resto se construye sobre rejilla o sobre BVH.
2. **64, las consultas, con `S2` desde el primer día.** El oráculo de fuerza bruta
   se escribe **antes** que la rejilla, no después: es lo que hizo que el raycast
   de la Fase 11 saliera correcto y es diez líneas.
3. **65, el movimiento**, y con él la pregunta 2. Aquí es donde la fase se puede
   torcer: si `S4` exige más subpasos de los que `S6` tolera, hay que saberlo con
   tiempo para cambiar a barrido analítico.
4. **68, el audio.** Se mete aquí a propósito, en mitad de lo difícil: es corto,
   independiente, y da un frente terminado mientras el grande respira.
5. **66, las plataformas móviles.** Después del movimiento, porque necesita que la
   resolución funcione en estático antes de moverle el suelo debajo.
6. **67, la cámara.** Consume 64; va después.
7. **69, el slice.** Crece desde el paso 2 —un cubo cayendo sobre un triángulo ya
   es slice— y se termina al final. **No se deja para el último día**: un producto
   que aparece al final es un producto que no gobernó ninguna decisión.

---

## 5. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **El presupuesto se lo comen los subpasos** | Es el riesgo real de la fase. `S4` publica cuántos hicieron falta y `S6` los paga; la pregunta 2 del panel lo ataca antes de escribir código |
| **La rejilla degrada con densidad desigual** | Pregunta 1 del panel, decidida con las dos implementaciones sobre la misma malla, no por argumento |
| **La tentación de bajar a C el primer día** | Prohibido por §2 sin banco. Y el precedente: la animación ganó **11,6×** sin salir de numpy |
| **La tentación de traducir la referencia externa** | Se usa como especificación de comportamiento y de constantes; el código se escribe aquí. Además su modelo de resolución es un **antimodelo** para `S4` |
| **El slice se queda en demo técnica** | `S10` exige que se juegue y que los seis tengan llamante en el ejecutable. Es el seguro contra el fallo del subsistema 48 |
| **La fase se llena de «ya que estamos»** (las 100 acciones) | El alcance de arriba deja fuera el controlador completo **por nombre**. Lo que aparezca se anota, no se hace |
| **La máquina** | Deriva térmica de factor 2 en GPU, **×3,09** de sensibilidad a contención ajena. Todo pareado, con control nulo, serializado, y sin otros procesos trabajando (§4) |

---

## 6. Capacidad estimada, y de dónde sale

**No hay implementación de la que sacar una estimación, y este proyecto tiene el
precedente de publicar una sin base** —las 800–1.500 líneas del formato de red—.
Así que se da por comparación con lo que ya existe y se declara como tal:

`engine.physics` y `engine.spatial` juntos son **1.825 líneas** y hacen menos que
esto: círculos contra círculos y puntos en celdas. Un módulo de superficies con
tres consultas, resolución por subpasos y geometría dinámica es **del orden de
2.000–3.000 líneas de motor**, más cámara y audio, más el slice.

Con el cociente de instrumento del proyecto —hoy **1,34×**, y por encima de 3× en
las fases recientes— el total real de la fase estará entre **8.000 y 12.000
líneas**. Es una fase grande, del tamaño de la 11.

**La línea de corte, escrita antes de empezar y no cuando aprieta:** si hay que
recortar, se recorta por el final del orden del §4 —cámara (67) primero, luego
plataformas móviles (66)—, **nunca los criterios ni el slice**. Un subsistema menos
es una fase más corta; un criterio menos es una fase que no sabe si funcionó.
