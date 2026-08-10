# Fase 12 — El mundo, y quién lo sirve (diseño v1)

**Estado: borrador para el panel.** No se escribe una línea de código hasta que
el panel lo juzgue (proceso de fase, paso 2).

Decisiones del director ya tomadas y no reabiertas por este documento:

- **Se completan los subsistemas** que el roadmap dejó en «Fase 12+».
- **El editor queda fuera**, y con él el visual scripting: un grafo de nodos sin
  superficie donde editarlo es un formato de datos sin usuario.
- **El terreno lleva física con altura**, no es decorativo.
- **La red se construye por la base**: servidor autoritativo, protocolo e
  *interest management*, medidos con clientes simulados. **La escala se decide
  después, con esos números delante** y no ahora.

---

## 1. La tesis, y hasta dónde llega

La Fase 11 cerró con el motor capaz de mover 32.000 agentes al 18,7 % del
presupuesto de frame. Lo que no puede hacer es **que ese mundo exista fuera de
una máquina**, y no le falta rendimiento: le falta la mitad servidor.

Esta fase entrega esa mitad, y con ella las tres piezas de mundo que un juego de
rol masivo da por supuestas y este motor no tiene: **iluminación de entorno**,
**terreno con relieve** y **personajes que mezclan animaciones**.

**Lo que esta fase NO es.** No es un MMORPG. Un MMORPG es un motor **más** un
backend —persistencia en base de datos, autenticación, sesiones, sharding,
operaciones— **más** un juego —inventario, progresión, botín, misiones, chat—.
Esta fase construye lo que es del motor y **declara el resto como fuera de
alcance**, para que nadie lea «servidor autoritativo» como «producto».

---

## 2. Los subsistemas

Contados por piezas reales, como manda el precedente de la Fase 11: son
**diecisiete**, del mismo orden que las diecinueve de la fase anterior.

| # | Subsistema | Unidad |
|---|---|---|
| **34** | Vistas de cubo en la RHI (`ViewDimension.CUBE`, muestreo, mips) | U1 |
| **35** | IBL difusa: convolución de irradiancia | U1 |
| **36** | IBL especular: prefiltrado por rugosidad + integración con el `BrdfLut` | U1 |
| **37** | Clustering de luces (Forward+) | U1 |
| **38** | Sombras en cascada para la direccional | U1 |
| **39** | Sombras de punto (cubemap de profundidad) | U1 |
| **40** | Mezcla de clips por peso | U2 |
| **41** | Grafo de animación: estados y transiciones | U2 |
| **42** | Root motion | U2 |
| **43** | Terreno: heightmap cocinado y malla por chunks con LOD | U3 |
| **44** | **Física con altura** — rehace `engine.physics` | U3 |
| **45** | Servidor autoritativo con tick fijo, headless | U4 |
| **46** | Transporte y protocolo | U4 |
| **47** | *Interest management* sobre `SpatialGrid` | U4 |
| **48** | Replicación **delta y por cliente** | U4 |
| **49** | Predicción del cliente y reconciliación | U4 |
| **50** | Streaming de zonas (cargar y descargar sin vaciar el mundo) | U4 |

### Lo que ya está y no se rehace

Verificado en el árbol, no supuesto:

- El `BrdfLut` **existe y está medido**: la mitad *split-sum* del IBL especular
  ya está resuelta (`render/pbr.py:247`).
- `SpatialGrid` es exactamente la estructura del *interest management*.
- `World.snapshot()` da una foto **canónica** —ordenada por firma de arquetipo y
  por nombre de campo— así que dos mundos con el mismo contenido dan la misma
  foto. Es la base de la replicación, y ya está.
- El motor **corre headless** sin GPU: un servidor no dibuja, y ese modo lleva
  once fases probándose, no es un apaño de esta.
- `checksum()` bit-idéntico y `ModuleScratch` cierran el estado que no vive en
  el ECS.

### Lo que hay que romper, dicho aquí

- **`ViewDimension` solo tiene `D2` y `D2_ARRAY`.** No hay vista de cubo: el
  subsistema 34 amplía L0, con todo lo que eso implica de validación.
- **`wgsl_lighting` genera un buffer plano de `MAX_LIGHTS + 1` vec4** con la
  suma sobre todas las luces activas. Forward+ **reescribe ese generador**; no
  es un parámetro nuevo.
- **La física hace `pos[:, ::2]`**: trabaja sobre X y Z e ignora Y *por
  construcción*. La altura no es una opción de `CollisionWorld`, es un
  subsistema que lo rehace — y arrastra al kernel nativo `colision.c`, al
  raycast y a sus criterios C3, C4, C5 y C11, que habrá que **volver a medir**.
- **`Scene.load` vacía el mundo entero.** El streaming de zonas es lo contrario:
  cargar y descargar trozos con el resto vivo.

---

## 3. Dependencias

```
34 (cubo RHI) ──> 35 (irradiancia) ──┐
              └─> 36 (prefiltrado) ──┴─> WGSL de PBR
              └─> 39 (sombras de punto)

37 (clustering) ─> reescribe wgsl_lighting ─> lo consumen 35, 36, 38, 39

40 (mezcla) ──> 41 (grafo) ──> 42 (root motion)

43 (terreno) ──> 44 (física con altura) ──> re-medir C3, C4, C5, C11

45 (servidor) ──> 46 (protocolo) ──> 47 (interés) ──> 48 (delta) ──> 49 (predicción)
                                              └─────> 50 (streaming)
```

**El orden de U1 no es negociable**: 34 antes que todo lo demás del render, y 37
antes de tocar el WGSL, o se reescribe dos veces.

**El experimento de determinismo cruzado es prerrequisito de U4** y va *antes*
del diseño de red, no dentro (ver §6, M1).

---

## 4. Unidades y orden de recorte

Se difiere por unidad, no por subsistema.

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1** | 34–39: entorno, luces y sombras | La última: es la que todo juego usa |
| **U2** | 40–42: animación | Tercera |
| **U3** | 43–44: terreno y física con altura | Segunda |
| **U4** | 45–50: red | **La primera en caer** |

**U4 es la primera candidata a recorte y hay que decirlo aquí**, no descubrirlo a
mitad de fase: seis subsistemas, ninguno con precedente en este proyecto, y el
único cuya dificultad no está acotada por algo ya medido. Si el historial de once
fases manda, U4 cae entera o se queda en 45–47.

**U3 arrastra una re-medición completa de la física.** No es «añadir Y»: los
criterios C3 (misma física), C4 (determinismo), C5 (el fallback vive) y C11
(raycast) están medidos sobre círculos en un plano, y con altura **dejan de
valer**. Ese trabajo va dentro de U3 y no fuera.

---

## 5. Los números que ya tenemos a favor

El presupuesto del servidor no es el del cliente, y eso juega a favor:

| Dato medido | Fase | Qué implica para el servidor |
|---|---|---|
| **32.000 agentes en 3,12 ms** headless | 11 | Un tick a 20 Hz da 50 ms: **16× de margen** |
| Determinismo entre 1, 2, 4 y 8 hilos: **0,0 exacta** | 11 | El tick puede paralelizarse sin perder reproducibilidad |
| `checksum` bit-idéntico tras guardar y cargar | 10 | Un snapshot se puede verificar, no solo enviar |
| Raycast a **1,6 µs** por rayo | 11 | La validación de disparos en servidor cabe |

**El dato que NO tenemos** es el que decide la arquitectura de red, y por eso es
la medición M1 de esta fase.

---

## 6. Criterios de salida

Todos con umbral y **sabotaje que tiene que suspender**. Un criterio cuyo
sabotaje no separa no verifica nada — la Fase 11 cerró con dos así (C16 y C22) y
no se repite el patrón sin decirlo.

### U1 — Entorno, luces y sombras

**C1 — El IBL difuso conserva la energía.** Una esfera blanca lambertiana bajo un
entorno de radiancia constante `L` devuelve `L` en todos sus téxeles, con error
**≤ 1 %** sobre la mediana de la esfera.
*Sabotaje*: olvidar el factor `π` de la convolución de irradiancia — el error
clásico, que da un resultado plausible y oscuro. Tiene que dar ≥ 3× de error.

**C2 — El IBL especular converge al difuso con rugosidad 1.** Con `roughness =
1`, la respuesta especular y la difusa coinciden dentro del **2 %**; con
`roughness = 0` el reflejo es el entorno sin filtrar dentro del **1 %**.
*Sabotaje*: muestrear siempre el mip 0 (sin prefiltrado). Suspende por el primero.

**C3 — Forward+ da el mismo píxel que el forward con 16 luces.** Con 16 luces, la
imagen del camino clustered es **idéntica dentro de 1 nivel de 255** a la del
camino de hoy. Y con **256 luces** el forward actual no puede siquiera
expresarse, así que ahí se publica el coste, no la comparación.
*Sabotaje*: un clúster de más en el barrido de profundidad — deja luces sin
aplicar en una franja y el diff supera 20 niveles.

**C4 — El coste crece con las luces VISIBLES, no con las declaradas.** Con 256
luces de las que 8 tocan la vista, el pase de escena cuesta **≤ 1,3×** lo que
con 8 luces declaradas.
*Sabotaje*: iterar todas las luces por píxel — el coste sube linealmente.

**C5 — Las cascadas no tienen costura visible.** En la frontera entre cascadas,
la diferencia de luminancia es **≤ 2 niveles de 255** sobre una superficie
continua.
*Sabotaje*: sin solape entre cascadas, la costura pasa de 20 niveles.

**C6 — Las sombras de punto cierran.** Una luz dentro de una caja cerrada no
ilumina un solo téxel fuera de ella.
*Sabotaje*: no muestrear una de las seis caras — se ilumina una pared entera.

### U2 — Animación

**C7 — Mezclar un clip consigo mismo es la identidad.** Mezclar A con A a
cualquier peso da la misma pose que A, **bit a bit**.
*Sabotaje*: interpolar las rotaciones por componente en vez de por slerp; a peso
0,5 entre dos poses opuestas la longitud del cuaternión cae y la pose se encoge.

**C8 — La transición no produce paso deslizante.** Al transicionar entre caminar
y correr, la velocidad del pie de apoyo respecto al suelo se mantiene **≤ 10 %**
de la velocidad del personaje.
*Sabotaje*: transición sin sincronizar la fase del ciclo — el pie patina y el
estadístico se dispara. **Este criterio es el que hace útil a U2**: sin él,
«mezcla» significa cualquier cosa que no lance.

**C9 — Root motion mueve al personaje exactamente lo que dice el clip.** La
posición tras un ciclo completo coincide con el desplazamiento acumulado del
hueso raíz dentro del **0,5 %**.
*Sabotaje*: aplicar el desplazamiento **y** dejarlo en la pose — el personaje
avanza el doble.

### U3 — Terreno y física con altura

**C10 — El agente camina sobre el relieve.** Sobre un terreno con pendiente
conocida, la altura del agente coincide con la del heightmap bajo él dentro de
**1 cm**, en 10.000 posiciones aleatorias.
*Sabotaje*: interpolar la altura por vecino más cercano en vez de bilineal — el
error salta al tamaño del téxel.

**C11 — La pendiente máxima se respeta.** Un agente no sube una pendiente por
encima del ángulo declarado, y **sí** sube todas las que están por debajo.
*Sabotaje*: comparar contra la normal del triángulo en vez del gradiente
interpolado — falla en los bordes de téxel.

**C12 — La física con altura sigue siendo la misma física en el plano.** Sobre
terreno llano, `CollisionWorld` da resultados **bit a bit idénticos** a los de la
Fase 11.
*Sabotaje*: cualquier cambio de orden en el solver. **Este criterio es la red que
protege once fases de trabajo medido.**

**C13 — Re-medición: C3, C4, C5 y C11 de la Fase 11 siguen verdes** con la física
nueva, y sus números se publican **otra vez**, no se citan.

### U4 — Red

**M1 — Determinismo entre máquinas (medición, no criterio).** Se corre la misma
simulación en dos entornos distintos —al menos otro numpy y otro sistema— y se
publica la **tasa de divergencia por frame**. No puede fallar: decide la
arquitectura. Con determinismo cruzado el lockstep es viable; sin él, la
replicación por estado es obligatoria.

**C14 — El servidor es autoritativo de verdad.** Un cliente que envía una
posición imposible —teletransporte, velocidad sobre el máximo— **no la ve
aplicada**, y el servidor lo publica en un contador.
*Sabotaje*: confiar en la posición del cliente. El test lo detecta comparando la
posición del servidor con la enviada.

**C15 — El interés recorta lo que se envía.** Con 500 entidades y un radio que
cubre 20, el cliente recibe el estado de **20 ± 2**, no de 500.
*Sabotaje*: enviar el mundo entero — el tráfico sube 25×.

**C16 — La replicación delta manda solo lo que cambió.** En un frame en que se
mueve el 5 % de las entidades visibles, el paquete pesa **≤ 15 %** del snapshot
completo.
*Sabotaje*: mandar el snapshot entero cada tick.

**C17 — La reconciliación converge.** Con 150 ms de latencia simulada y pérdida
del 2 %, la posición del cliente converge a la del servidor en **≤ 3 ticks** tras
cada corrección, sin salto visible por encima de un umbral declarado.
*Sabotaje*: aplicar la corrección sin re-simular la entrada pendiente — el
personaje da un tirón hacia atrás en cada paquete.

**C18 — El streaming no vacía el mundo.** Cargar y descargar una zona mantiene
vivas las entidades de las otras, y `checksum()` de las no afectadas **no
cambia**.
*Sabotaje*: usar `Scene.load` con `clear=True`, que es lo que hay hoy.

---

## 7. Riesgos declarados

| Riesgo | Mitigación |
|---|---|
| **U4 no cabe.** Seis subsistemas sin precedente en el proyecto | Es la primera unidad de recorte, declarado en §4. Corte natural: quedarse en 45–47 y dejar predicción y streaming para la 13 |
| **La física con altura invalida once fases de mediciones** | C12 y C13 existen justo para eso: la equivalencia en el plano es bit a bit y los criterios viejos se reejecutan |
| **El WGSL se reescribe dos veces** si 37 llega después de 35/36 | El orden de U1 está fijado en §3 |
| **La escala del servidor no está decidida** | Es deliberado. U4 la mide con clientes simulados y la decisión se toma con los números delante |
| **`ViewDimension.CUBE` toca L0**, la capa más delicada | Los tests de frontera de `test_layering.py` siguen siendo la red; el cambio es aditivo |

---

## 8. Lo que promete y lo que no

**Promete**: que un mundo con relieve, iluminado por su entorno y con personajes
que mezclan animaciones puede correr en un servidor autoritativo al que varios
clientes se conectan, con el tráfico recortado por interés y medido.

**No promete**: persistencia en base de datos, autenticación, sesiones,
sharding, traspaso entre servidores, cola de login, chat, inventario,
progresión, botín ni misiones. Nada de eso es motor, y esta fase no lo toca.

**Tampoco promete una escala.** Publicará cuántos clientes simulados aguanta un
proceso con los subsistemas de esta fase, y ese número —no una aspiración— es lo
que decidirá la Fase 13.

---

## 9. La decisión de alcance, contra la evidencia

El historial de este proyecto dice que una fase de diecisiete piezas difiere
alguna, y el director la ha mantenido conociéndolo. Queda escrito aquí con una
**predicción falsable**, igual que hizo la v5 de la Fase 11:

> Si el historial manda, **U4 se difiere entera o se queda en los subsistemas
> 45–47**, y la fase cierra con once o doce piezas.

La Fase 11 hizo esta misma predicción y **la incumplió**: entregó las diecinueve.
Así que la predicción no es un pronóstico, es un instrumento — si vuelve a
fallar, es que el historial ya no describe a este proyecto y hay que dejar de
citarlo.

Y una segunda, sobre el dato que la Fase 11 dejó medido y esta fase no corrige:
**once APIs de la fase anterior siguen sin un solo llamante**. Ninguno de los
diecisiete subsistemas de arriba las ejercita. Si la Fase 13 no es un juego, la
próxima revisión adversarial volverá a encontrar la mitad de sus defectos en
código que nadie llama.
