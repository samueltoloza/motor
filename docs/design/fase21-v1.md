# Fase 21 — diseño: que se vea

**La fase que saca el contenido del código.** La Fase 20 entregó un motor que
sabe qué es una pared, y un slice que corre la simulación entera **sin dibujar
nada**. Hoy el motor tiene dos límites que bloquean a todos los géneros por igual,
no solo al plataformas:

- **Ningún juego puede cargar un nivel hecho fuera del código.** `import_glb`
  ignora el grafo de nodos, así que un `.glb` autorado llega con todas las mallas
  apiladas en el origen.
- **Ningún asset trae sus materiales.** El importador los avisa en WARNING y no
  los lee; el material se asigna a mano desde el código con `MaterialTable`.

Esta fase cierra las dos y dibuja el nivel. **El hito es comprobable y no admite
matices: un nivel hecho fuera del repositorio, cargado y visible.**

**Por qué estas dos juntas y no por separado.** Un importador sin render entrega
mallas que nadie puede comprobar mirando, y un render sin importador solo puede
enseñar geometría escrita en Python. Se ejercitan mutuamente y comparten el mismo
slice.

**Y por qué la cápsula no entra**, aunque el director la agrupara con esto: la
cápsula **invalida los números de la Fase 20** —`S4`, `S5` y `S7` están medidos
con esfera, incluido el umbral de 2 mm del contacto doble— y obliga a re-medir
esos criterios. Mezclarla aquí haría que un fallo no se pudiera atribuir: ¿fue la
cápsula o el renderer? Va en la fase siguiente, sola y con su re-medición.

---

## 0. El alcance

Cinco subsistemas y el slice que los ejercita.

| entra | qué es | por qué |
|---|---|---|
| **70 — el grafo de nodos** | `scenes`/`nodes` de glTF, composición de matrices, aplanado | Sin él, ningún nivel autorado llega bien. Es deuda declarada de la Fase 20 |
| **71 — materiales desde el asset** | `materials` e imágenes de glTF, conectados a `MaterialTable` | Hoy el material se asigna desde el código: un artista no puede decidir cómo se ve nada |
| **72 — dibujar la malla del nivel** | Una malla estática grande, con submallas y materiales distintos | El renderer dibuja cubos instanciados y terreno por chunks; **nunca ha dibujado un nivel importado** |
| **73 — la cámara conectada** | `FollowCamera` → matriz de vista del frame | El subsistema 67 entrega `eye`/`target` y **nadie los usa** |
| **74 — el slice visible** | `games/plataformas` con ventana | Lo que hace falsable a los cuatro anteriores |

**Fuera, y con nombre:**

- **La cápsula**, por lo dicho arriba. Y con ella la re-medición de `S4`, `S5` y `S7`.
- **Input y animación.** Existen desde las Fases 10 y 12 y siguen sin conectar;
  son la fase siguiente junto a la cápsula. El slice de aquí sigue con guion.
- **Animaciones y skins de glTF.** El importador ya las avisa como ignoradas.
  Entra la geometría y sus materiales, no el esqueleto.
- **Iluminación nueva.** Hay luces, IBL, Forward+, sombras con cascadas y sombras
  de punto desde la Fase 10, todas medidas. Esta fase **las usa**, no las toca.
- **El lote por instancia del subsistema 66**, que sigue siendo deuda de la 20 con
  su ×39,81 medido y no implementado.

---

## 1. Sobre el panel: se hace, y estas son las preguntas

La Fase 20 enseñó lo que cuesta saltárselo mal: sus diez criterios cayeron
enteros, y **tres de las cosas que su diseño daba por reutilizables eran falsas**
—`SpatialGrid`, `FlyCamera` y el `penetracion_residual` de L3—. Aquí hay tres
decisiones con alternativa real y **cuatro supuestos que no he verificado**, y el
panel tiene que atacar los siete.

**Pregunta 1 — ¿`InstancedMeshFeature` sirve para dibujar el nivel, o hace falta
una feature nueva?** Existe (`render/instanced.py`, 1.580 líneas), dibuja
`MeshData` con `MaterialTable` y la colonia la usa con `cube_mesh()`. La propuesta
es usarla con **una sola instancia**. **No lo he verificado**: no sé si admite una
malla de decenas de miles de triángulos, ni si su tabla de materiales opera por
submalla o por instancia. Si es por instancia, un nivel con cinco materiales
necesita otra cosa, y eso cambia la fase.

**Pregunta 2 — ¿Los materiales de glTF caben en `MaterialTable` tal como está?**
La tabla «reparte capas de textura array» y su ejemplo asigna un slot por
entidad. Un nivel importado trae materiales con color base, y puede que sin
textura. **No he verificado** si la tabla admite un material sin imagen ni cómo
se mapea `baseColorFactor`. Si no cabe, el 71 crece.

**Pregunta 3 — ¿El aplanado del grafo de nodos se hace en el cocinado o en el
runtime?** La propuesta es **en el importador**, dejando `MeshAsset` ya en espacio
de mundo: es lo que hace que la malla de colisión y la de render coincidan sin
que nadie transforme dos veces. El contra: se pierde la jerarquía, y una
plataforma móvil autorada necesita saber cuál era su nodo. **El panel decide si
el 70 conserva los nodos que el nivel marque como dinámicos.**

Y los supuestos que hay que comprobar antes de escribir código: que
`MeshAsset.submeshes` llega hasta el renderer (existe en el formato, no sé si
alguien lo consume); que una `RenderFeature` puede dibujar sin instanciación;
que el slice puede abrir ventana con la plantilla de la Fase 19 sin reescribirla;
y que el presupuesto de render CPU del §4 —**1,5 ms**— da para un nivel completo
en esta máquina.

---

## 2. Lo que hay hoy, verificado

Escrito aparte y con la ruta, porque el error caro de la fase anterior fue
afirmar reutilizaciones sin mirar.

| pieza | estado | comprobado en |
|---|---|---|
| `MeshAsset` con `submeshes` | **existe** | `assets/formats.py:49-59` |
| `import_glb` | lee POSITION y UV, **ignora nodos y materiales** | `assets/gltf.py:203`, `_warn_unsupported:297` |
| Materiales de glTF | **0 % importado**, avisado en WARNING | `gltf.py:310` |
| `MaterialTable` | reparte capas de textura array; el slot se asigna **desde el código** | `render/materials.py:128` |
| `InstancedMeshFeature` | dibuja `MeshData` instanciado con materiales | `render/instanced.py:535` |
| `RenderFeature` | `build`/`extract`/`render` con etapas | `render/feature.py:24` |
| `FollowCamera` | devuelve `eye`/`target`/`up`, **no matrices**, y vive en L3 | `camera/follow.py` |
| `look_to` / `perspective` | existen desde la Fase 2 | `render/camera.py:61,21` |
| Luces, IBL, cascadas, Forward+ | cerrados y medidos desde la Fase 10 | `docs/03-ESTADO-DEL-MOTOR.md` |

---

## 3. La forma

**El 70 y el 71 viven en `engine.assets`**, que es donde vive el cocinado. El 72
en `engine.render`. El 73 **no**: la cámara sigue en `engine.camera` (L3) y quien
compone la matriz es el juego o una función de `engine.render`, porque
`engine.camera` no puede importar render sin arrastrar la RHI — eso está atado
por `test_layering` desde la Fase 20.

**El aplanado deja el `MeshAsset` en espacio de mundo** (sujeto a la pregunta 3).
Un nodo marcado como dinámico conserva su transformada aparte, para que el
subsistema 66 pueda montarlo como `DynamicMesh` sin deshacer nada.

**La misma malla alimenta colisión y render.** `CollisionMesh` toma posiciones e
índices; `MeshData` toma `(v, 8)` e índices. Si el importador entrega uno solo, el
nivel de colisión y el nivel que se ve **son el mismo por construcción** — y esa
es una propiedad que un criterio puede comprobar, no una esperanza.

---

## 4. Los criterios

Con las reglas que la Fase 20 pagó caras, y que aquí son normativas:

- **Todo sabotaje se ejecuta antes de escribirlo en el criterio**, y se publica
  cuánto separó. Seis de diez sabotajes del v1 anterior no rompían nada.
- **Ningún observable lo escribe el banco.** Tres de los siete de `S10` medían lo
  que el guion había puesto; con el subsistema muerto publicaban el mismo número.
- **Ninguna referencia comparte constante con el código que juzga.** La de `S9` se
  cancelaba consigo misma y cualquier escala pasaba.
- **El banco tiene que visitar el régimen del defecto.** Cayó cinco veces.

`R1` — **El grafo de nodos coloca la geometría donde dice la escena.**
Un `.glb` con nodos anidados —al menos tres niveles, con rotación y traslación en
cada uno— produce vértices que coinciden con la composición de matrices calculada
**aparte, en float64 y sin usar el importador**.
*Falla si*: un solo vértice se desvía más de 1e-4 de la referencia.
*Sabotaje*: ignorar la transformada del nodo padre. Tiene que separar, y se
publica cuánto — con el nivel del slice, el desplazamiento esperado es del orden
de la extensión del nivel.
*Y publica*: cuántos nodos tenía la escena y cuántos se aplanaron. Un «0
discrepancias» sobre una escena de un solo nodo no mide nada.

`R2` — **Cada submalla se dibuja con su material.**
Un `.glb` con **al menos tres materiales distintos** produce tres slots y cada
submalla apunta al suyo.
*Falla si*: dos submallas con materiales distintos en el asset comparten slot.
*Sabotaje*: asignar todo al slot 0. Tiene que separar.
*Y publica*: cuántos materiales traía el asset y cuántos llegaron a la tabla — si
el asset traía uno, el criterio no ejerce nada.

`R3` — **El nivel se ve, y se ve lo que es.**
Se dibuja el nivel del slice y se comprueba sobre el **framebuffer leído**, no
sobre el estado del renderer.
*Falla si*: la cobertura de píxeles no nulos cae por debajo de un umbral
declarado, **o** si las submallas de materiales distintos no producen colores
distinguibles.
*Sabotaje*: dibujar solo la primera submalla. Tiene que bajar la cobertura, y se
publica cuánto.
*Control obligatorio*: la misma escena con la cámara mirando al cielo tiene que
dar cobertura ~0. Sin ese brazo, «se ve algo» no distingue el nivel de un fondo.

`R4` — **La cámara apunta a donde dice.**
Con `FollowCamera` conectada, el objetivo cae en el centro del frame.
*Falla si*: el objetivo proyectado se desvía más de un número declarado de píxeles
del centro, en un recorrido guionizado.
*Sabotaje*: usar `up` mundial en vez del de la cámara, o invertir el orden de
`look_to`. Tiene que separar.

`R5` — **La malla que se ve y la malla contra la que se choca son la misma.**
El cuerpo colisiona contra `CollisionMesh` y el renderer dibuja `MeshData`; los
dos salen del mismo `MeshAsset`.
*Falla si*: el número de triángulos difiere, o si un vértice de uno no está en el
otro.
*Por qué existe*: es el modo de fallo clásico de los motores —la geometría de
colisión y la visible se separan— y aquí es barato impedirlo porque **hay un solo
asset**. Si algún día dejan de ser el mismo, este criterio lo dice el primer día.

`R6` — **El render del nivel cabe en el presupuesto.**
`R6` es de tiempo, así que va **como cociente contra el suelo fijo**, con la
conjunción que la Fase 16 estableció: cociente sobre el suelo **y** absoluto del
§4 (**render CPU ≤ 1,5 ms**). Y **no emite veredicto con la máquina sucia**, con
el detector de dispersión que el banco de `S6` ya tiene escrito.
*Publica el desglose*: extracción, emisión y número de llamadas RHI. La tesis
GPU-driven del ADR-0003 dice **centenares de llamadas, no decenas de miles**, y
este es el primer nivel que la pone a prueba con geometría de artista.

`R7` — **El slice se ve y se juega.**
`games/plataformas` abre ventana, carga el nivel desde un `.glb` **que no está
escrito en Python**, lo dibuja y lo recorre.
*Falla si*: alguno de los cinco subsistemas no tiene un observable con suelo
distinto de cero en la corrida, con umbrales escritos antes.
*Y se comprueba ejecutándolo.*

`R8` — **Las fronteras de capas siguen cerradas.**
`engine.camera` sigue sin importar `engine.render`; los paquetes nuevos tienen su
entrada propia en `test_layering`.
*Y esta fase paga la deuda 7 de la Fase 20*: el **meta-guardián** que hace fallar
la batería cuando un paquete de `engine` no tiene comprobación de capas. Hoy hay
diez sin entrada, y el agujero lo nombra el propio criterio que lo dejó abierto.

---

## 5. El orden

1. **70, el grafo de nodos**, con `R1` y su oráculo en float64 escrito **antes**.
2. **71, los materiales**, con `R2`.
3. **72, dibujar**, con `R3` y su control de la cámara al cielo.
4. **73, la cámara**, con `R4`. Va después porque necesita algo que mirar.
5. **74, el slice**, que crece desde el paso 3 —un triángulo en pantalla ya es
   slice— y se termina al final.
6. **`R6` se mide dos veces**: al terminar el 72, para saber pronto si el
   presupuesto aguanta, y al cerrar con el slice montado.
7. **`R8` y el meta-guardián**, en cualquier momento: es barato y protege al resto.

---

## 6. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **`InstancedMeshFeature` no sirve para una malla grande** | Pregunta 1 del panel, decidida **leyendo el código y probándolo**, no razonando |
| **`MaterialTable` no admite materiales sin textura** | Pregunta 2. Si no, el 71 crece y hay que decirlo antes |
| **El presupuesto de render CPU no da** | `R6` medido pronto (§5.6). Si no cabe, se declara y **no se abre la escalada dentro de esta fase** |
| **No hay `.glb` de prueba con nodos y materiales** | Hay que **crearlo**, y es trabajo real: el repositorio solo tiene un cubo de 12 triángulos y una pirámide de 5. Está dentro del alcance del 70 |
| **La tentación de arreglar la cámara «ya que estamos»** | El §0 deja fuera input, animación y cápsula **por nombre** |
| **Que el criterio de imagen no arbitre** | Es el riesgo específico de esta fase: comparar framebuffers es fácil de hacer mal. `R3` lleva control nulo (cámara al cielo) y sabotaje con su número |
| **La máquina** | ×3,09 de sensibilidad a contención, y hoy el suelo dispersa 1,789. `R6` no emite veredicto con la máquina sucia |

---

## 7. Capacidad estimada, y de dónde sale

La Fase 20 estimó 14.700–19.000 líneas y salieron **~6.100**: se pasó ×2,5 al
aplicar un cociente de flujo a una fase cuyo instrumento vive en parte dentro de
la producción. Aquí se corrige el método.

Por comparación con lo que existe: `engine.assets` son 3.673 líneas y
`engine.render` 8.193. El 70 y el 71 son cientos de líneas cada uno —el aplanado
de un grafo es aritmética de matrices, y los materiales son mapeo—; el 72 es el
grande y depende de la pregunta 1. **Estimación: 1.200–2.000 líneas de producción
y 2.000–3.500 en total.** Se declara como lo que es: una comparación, no una
medida, y con el precedente de haberme pasado ×2,5 la vez anterior.

**La línea de corte, escrita antes de empezar:** si hay que recortar, cae primero
el **71** —el nivel se ve con un material por omisión y los materiales quedan para
después—, y luego el **73**, dejando la cámara del slice fija. **Nunca los
criterios ni el slice.**

---

## 8. Lo que esta fase hereda de la anterior

No como prosa, como reglas:

1. **Un sabotaje se ejecuta antes de escribirlo en el criterio.**
2. **Un observable que escribe el banco no observa el motor.**
3. **Una referencia que comparte constante con el código juzgado no es una
   referencia.**
4. **Un banco que no visita el régimen del defecto pasa en verde sin medir nada.**
5. **Una puerta de tiempo va como conjunción de cociente y absoluto, y no se emite
   con la máquina sucia.**
6. **Una reutilización se comprueba leyendo el código antes de escribirla en el
   diseño** — tres de las de la Fase 20 eran falsas.
