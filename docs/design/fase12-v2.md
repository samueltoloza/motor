# Fase 12 — El mundo (diseño v2, enmendado por el panel)

**La v1 no pasó el panel: diez bloqueantes, cuatro de ellos errores del propio
diseño.** Este documento los corrige. Panel: siete jueces —render, física y
terreno, red, animación, falsabilidad, alcance y arquitectura— todos con la regla
del proyecto: *un hallazgo sin número ejecutado es una hipótesis, no un hallazgo*.

Decisiones del director, vigentes:

- **Se completan todos los subsistemas** que el roadmap dejó en «Fase 12+».
- **El editor queda fuera**, y con él el visual scripting.
- **El terreno lleva física con altura.**
- **La red se construye por la base**, y la escala se decide después con números.

**Cambio de camino, no de destino (§10):** la red sale de esta fase y abre la
Fase 13 con el expediente que el panel ya midió. El objetivo de completar los
subsistemas no cambia; cambia en qué fase cae la red, y cambia **por evidencia**.

---

## 1. Qué corrigió el panel

| # | Bloqueante | El número que lo demuestra |
|---|---|---|
| **B1** | El «16× de margen» del servidor citaba el **barrido sintético**, no la escena | Escena real a 20.000 agentes: `sim` p50 **14,14 ms**, p99 **32,48**, máx **114,54**. Con snapshot + diff + interés: **19,52 ms p50** contra 50 ms de tick. **2,56×, no 16×** |
| **B2** | **M1 no es ejecutable** y además no decidía nada | No hay segunda máquina; `NPY_DISABLE_CPU_FEATURES` no degrada numpy 2.5.1. Lo ejecutable da **0/300 frames** de divergencia entre 3.14.6+GIL y 3.14.3 free-threaded |
| **B3** | **C7 está invertido** | El sabotaje (lerp por componente) pasa **200/200**; el slerp correcto falla **3/200**. Y «bit a bit» es imposible: renormalizar en float32 cambia **33,4 %** de componentes (≤3 ULP) |
| **B4** | **C8 lo suspende la implementación correcta** | Transición 0,5 s: sincronizada mediana **0,235**, sin sincronizar 1,099, umbral 0,10. Solo baja del 10 % con **≥ 2 s**. Falta *stride warping* |
| **B5** | **C9 pasa por accidente** | El clip del banco no desplaza la raíz: correcto `[0,0,0]`, sabotaje `[0,0,0]`. Error 0/0 |
| **B6** | **C18 falla en el camino sano** | Crear y destruir 20 entidades de otra zona cambia el checksum global: `f0ea23d6…` → `614c1e0f…` |
| **B7** | El **muestreo de altura no cabe** | Bilineal, 32.000 agentes, heightmap 1024²: **p50 3,79 ms** [2,58 … 7,11]. El presupuesto de simulación entero son 3 ms |
| **B8** | **Tres paquetes nuevos sin frontera de capa**, y `socket` es una **cuarta frontera de L0** | `test_layering.py` nombra 9 paquetes uno a uno; añadir uno nuevo no dispara ningún test. `grep socket src/` → **0** |
| **B9** | **El terreno mezcla dos capas** | Si el heightmap vive con la feature, `engine.physics` hereda `engine.rhi` y deja de medirse headless |
| **B10** | **`save()` no vale como formato de cable** | Suelo fijo de **786.444 B** de scratch: a 400 agentes es el **96,8 %** del fichero |

Y **cinco hipótesis del propio diseño refutadas a su favor**, que también son
resultado del panel:

- wgpu-py 0.31.1 **sí** soporta vistas de cubo, mips, `cube-array` y
  `texture_depth_cube` con comparador: **U1 no está bloqueada**.
- El IBL completo cabe en **~85 ms de arranque** (irradiancia 65,4 + especular
  18,3). No hace falta cocinado offline.
- Añadir la coordenada Y nula al solver es **bit a bit neutro**: 0 diferencias de
  12.000. C12 es alcanzable.
- `MAX_LIGHTS = 16` **no tiene ningún límite de hardware detrás**: 65.536 luces
  compilan y ejecutan. Lo que no escala es el **bucle por píxel** (4,25 ms con 16
  → 76 ms con 65.536 sobre un téxel), que es lo que Forward+ compra.
- C3 **no tiene piso de ruido**: dos corridas idénticas dan **0 bytes distintos**
  de 1.228.800.

---

## 2. Los subsistemas, recontados

La v1 declaraba diecisiete. El panel encontró **siete piezas no contadas** y
**una inflada**. Son **quince** en esta fase, más seis que abren la Fase 13.

| # | Subsistema | Unidad | Cambio respecto a la v1 |
|---|---|---|---|
| 34 | `ViewDimension.CUBE` en la RHI | U1 | **Degradado a fleco**: es un miembro de enum, 0 líneas de `view_of` |
| 35 | IBL difusa: convolución de irradiancia | U1 | — |
| 36 | IBL especular: prefiltrado por rugosidad | U1 | — |
| **36b** | **Generador de esfera** (`sphere_mesh`) | U1 | **NUEVO**: `engine.render` solo exporta `cube_mesh`; C1 no se puede montar hoy |
| 37 | Clustering de luces (Forward+) | U1 | **Alcance corregido**: reescribe el *bucle*, no el buffer. Empieza por quitar el default congelado de `LightSet` |
| 38 | Sombras en cascada | U1 | — |
| 39 | Sombras de punto | U1 | Desbloqueado: el camino de profundidad de cubo existe |
| 40 | Mezcla de clips por peso | U2 | — |
| **40b** | **Anotación de contacto y fase por clip** | U2 | **NUEVO**: sin nodo de apoyo ni intervalos de *stance*, C8 no es ejecutable |
| **40c** | **Banco de dos clips** (caminar/correr, zancadas distintas, raíz que desplaza) | U2 | **NUEVO**: hoy hay **un clip con un canal**; con uno solo, «transicionar» es A→A |
| 41 | Grafo de estados con transiciones | U2 | Incluye *stride warping* (B4) |
| 42 | Root motion | U2 | — |
| 43 | Terreno: datos (heightmap, muestreo, gradiente, chunks) | U3 | **Partido en dos por capas (B9)**: esto es **L2** |
| **43b** | **`TerrainFeature`** (dibujo) | U3 | **NUEVO por partición**: vive en `engine.render`, L3 |
| **43c** | **Heightmap como cuarto tipo cocinado** | U3 | **NUEVO**: `_SUFIJO_COCINADO` tiene tres tipos y toca 6 puntos de `server.py` |
| 44 | Física con altura | U3 | **Alcance corregido**: 3 de las 4 funciones del `.dll`, 31 % de `colision.c`, y **138 de 830 tests** referencian la premisa del plano |
| — | **Fronteras de capa de la fase** | U1–U3 | **NUEVO (B8)**: `_CHECK_TERRAIN` y `_CHECK_ANIM` en `test_layering.py`, en el mismo commit que su paquete |

**A la Fase 13**, con su expediente medido: 45 servidor · 46 transporte (partido
en L0/L3 por B8) · 47 interés (**amplía la API de `SpatialGrid`**, que hoy no
tiene consulta por radio) · 48 replicación delta · 49 predicción · 50 streaming ·
más **el mapa de identidad red↔local**, que no estaba contado.

---

## 3. Dependencias, corregidas

```
34 (enum CUBE) ──> 35, 36, 39
37 (clustering) ──> reescribe wgsl_lighting ──> lo consume render/instanced.py
                    (NO pbr.py: no importa wgsl_lighting)
36b (esfera) ──> C1
40 ──> 40b ──> 41 ──> 42          (40b antes que 41: sin contacto no hay C8)
43 (L2) ──> 43b (L3) y ──> 44 ──> re-medir F11-C3, F11-C4, F11-C5, F11-C11
43c (cocinado) ──> 43
```

**37 va antes que 35 y 36**, confirmado por el panel: si no, el bucle de luces
que 37 sustituye entero se toca dos veces, y con él el bloque de composición de
`instanced.py`.

---

## 4. Unidades y orden de recorte

| Unidad | Contenido | Se recorta |
|---|---|---|
| **U1** | 34–39 + 36b: entorno, luces y sombras | La última |
| **U2** | 40–42 + 40b, 40c: animación | Segunda |
| **U3** | 43, 43b, 43c, 44: terreno y física con altura | **Primera** |

**U3 pasa a ser la primera candidata a recorte**, no U2. Razón medida: arrastra
la reescritura de **31 % del kernel C** en tres ficheros nativos, **138 tests**
repartidos por nueve ficheros, y un bloqueante de presupuesto sin resolver (B7).

**Si U3 cae, el segundo corte es 39** (sombras de punto): es el único de U1 que
depende de 34 sin ser prerrequisito de nadie.

---

## 5. El presupuesto, con los números correctos

La v1 citaba «32.000 agentes en 3,12 ms» del **barrido sintético**. Los números
de la **escena real** (arnés `games.colonia --headless`, 600 frames, 30 de
calentamiento):

| Agentes | `sim` p50 | p99 | máximo | dispersión |
|---|---|---|---|---|
| 500 | 1,3674 ms | 2,5340 | 2,8646 | 3,93 |
| 2.000 | 2,0598 ms | 3,8804 | 6,0199 | 5,68 |
| 20.000 | **14,1351 ms** | **32,4838** | **114,5422** | 14,41 |

**Lo que esto significa para U3.** El muestreo de altura (B7) mide 3,79 ms para
32.000 agentes, sobre un presupuesto de simulación de 3 ms del que la física ya
gasta 2. **El subsistema 44 no puede muestrear todos los agentes cada frame.**

Antes de escribir el kernel en C, el diseño exige medir **la cadencia**: el
terreno no cambia y un agente cruza un téxel cada muchos frames, así que hay que
publicar cuántos agentes cruzan téxel por frame en la colonia y qué cuesta
cachear la altura e invalidarla al cruzar. **Un kernel nativo para un trabajo que
no hay que hacer es la escalada por el orden equivocado**, y la Constitución fija
que primero se vectoriza y antes que eso se evita.

---

## 6. Criterios de salida, reescritos

Los que el panel derribó llevan aquí su enunciado nuevo **y el número con el que
se derribó el anterior**.

### U1 — Entorno, luces y sombras

**C1 — El IBL difuso conserva la energía.** Esfera lambertiana de albedo 1 bajo
entorno de radiancia constante **L ≥ 0,5**, medida en el target
**`RGBA16_FLOAT`** de escena (nunca en el backbuffer): mediana de la esfera
dentro del **1 %** de L.
*Sabotaje*: olvidar el factor π. **Medido: 0,0100 % contra 68,17 %, separación
6.789×.**
*Por qué el enunciado cambió*: en el backbuffer `bgra8unorm-srgb`, **un solo
nivel de 255 con L = 0,2 vale 1,96 %** — el doble del umbral. C1 suspendía por el
formato de lectura, no por el shader.

**C2 — El IBL especular converge al difuso.** Con `roughness = 1` la respuesta
especular y la difusa coinciden dentro del **2 %**, sobre un entorno de **alto
contraste declarado (media esfera a 10:1)**; con `roughness = 0` el reflejo es el
entorno sin filtrar dentro del 1 %.
*Sabotaje*: muestrear siempre el mip 0.
*Por qué cambió*: con entorno constante el sabotaje separa **0,00 %**, y con
gradiente **0,41 %** — bajo el umbral del 2 %. **No arbitraba.**

**C3 — Forward+ da el mismo píxel que el forward con 16 luces**, dentro de **1
nivel de 255**.
*Ruido medido*: **0 bytes distintos de 1.228.800** entre corridas idénticas, en
cinco corridas. El umbral tiene margen infinito.
*Se parte*: la comparación a 256 luces pasa a ser **M2, medición**, porque el
camino viejo no puede expresarla y por tanto no hay contra qué comparar.

**C4 — El coste crece con las luces VISIBLES.** Con 256 luces de las que 8 tocan
la vista, el pase de escena cuesta **≤ 1,3×** lo que con 8 declaradas, **medido
con A/B intercalado dentro de un proceso**, ≥ 100 frames por bloque, y
publicando `gpu_timestamp_overflow == 0` y `gpu_timings_dropped == 0`.
*Por qué cambió*: el umbral era el mismo, **el método no estaba**. El arrastre
entre procesos idénticos es **1,38×** y se comía el umbral de 1,3×. Con A/B
intercalado el suelo de repetibilidad es **0,34 %**: 88× de margen.

**C5 — Las cascadas no tienen costura.** Diferencia de luminancia ≤ **2 niveles
de 255** en la frontera, sobre una superficie plana continua declarada, **y con
el ruido del propio camino sano publicado en esa misma frontera**.
*Sabotaje*: sin solape entre cascadas.
*Pendiente*: el ruido de PCF en la frontera **no está medido**; si supera 2
niveles, el umbral sube con el dato delante.

**C6 — Las sombras de punto cierran.** Una luz dentro de una caja cerrada ilumina
**≤ 4 téxeles** por encima de **2 niveles de 255** fuera de ella.
*Por qué cambió*: «ni un solo téxel» es infalsable en el camino sano, porque el
bias de sombra filtra siempre algo en HDR.

### U2 — Animación

**C7 — Mezclar un clip consigo mismo no lo altera.** Dos partes:
(a) `blend(A, A, w)` da A dentro de **4 ULP por componente** para
`w ∈ {0, ¼, ⅓, ½, ¾, 1}` sobre **cuaterniones aleatorios**, no sobre la pose de
reposo; y (b) la **norma del cuaternión mezclado** se mantiene ≥ 1 − 1e−6 al
mezclar poses separadas **≥ 90°** a pesos 0,1 … 0,9.
*Sabotaje*: interpolar por componente sin renormalizar — falla (b) con norma
**0,7071** a 90° y peso ½.
*Por qué cambió*: el enunciado anterior estaba **invertido**. El sabotaje daba A
bit-idéntico 200/200 y el slerp correcto fallaba 3/200; y con la pose de reposo
del banco **el criterio pasaba igual**, ocultando el problema. La parte (b) es el
estadístico que de verdad distingue lerp de slerp.

**C8 — La transición no produce paso deslizante.** Con el nodo de apoyo y los
intervalos de *stance* **declarados por el clip** (subsistema 40b), y una
transición de **0,5 s declarada**, la **mediana** de la velocidad del pie de
apoyo respecto al suelo se mantiene **≤ 30 %** de la velocidad del personaje.
*Sabotaje*: transición sin sincronizar la fase. **Medido: mediana 0,235 contra
1,099 — separación 4,67×.**
*Por qué cambió tres veces*: el estadístico era `max` y **no lo pasa nadie**
(pico en el cambio apoyo→vuelo); la duración de transición **decide el resultado**
y no estaba declarada; y el umbral de 10 % **lo suspendía la implementación
correcta**. Con mediana, 0,5 s y 30 %, el criterio separa y es alcanzable.

**C9 — Root motion mueve al personaje lo que dice el clip**, dentro del **0,5 %**,
sobre un clip con **‖Δraíz‖ ≥ 1,0 declarado — y el test falla si es 0**.
*Sabotaje*: dejar el desplazamiento también en la pose. **Medido: 2,000 contra
4,000, error 100 %.**
*Por qué cambió*: con el clip del banco, camino correcto y sabotaje dan los dos
`[0,0,0]`. **El criterio pasaba por accidente.**

### U3 — Terreno y física con altura

**C10 — El agente camina sobre el relieve.** Altura del agente contra el
heightmap dentro de **1 cm**, en 10.000 posiciones, con **téxel de 1,0 m y
pendiente del 20 % declarados en el banco**.
*Sabotaje*: vecino más cercano. **Medido con esos parámetros: 0,00 cm contra 25,00
cm de máximo, 9.610/10.000 posiciones fuera de umbral.**
*Por qué cambió*: el error del sabotaje es `pendiente × téxel / 2`. Con téxel 1 m
y 2 % de pendiente da **exactamente 1,00 cm** y no separa. Los parámetros son
parte del criterio.

**C11 — La pendiente máxima se respeta**, con banda: sube **todas** las pendientes
≤ θ − 0,5° y **ninguna** ≥ θ + 0,5°, sobre ocho pendientes declaradas.
*Sabotaje*: usar la normal del triángulo en vez del gradiente bilineal. **Medido:
difieren p95 50,3°, máx 72,9°.**

**C12 — La broad phase conserva el orden de los pares**, y con ella la física en
llano es **bit a bit idéntica** a la de la Fase 11.
*Sabotaje*: acumular `dy²` en float64.
*Por qué cambió*: la bit-identidad **es alcanzable** —con `dy = 0`,
`(dx²+dy²)+dz²` es bit-idéntico a `dx²+dz²` en float32, verificado en las dos
asociaciones— pero el riesgo real no es el float32: es **el orden de
acumulación**. Permutar los mismos pares da **122–142 valores distintos de
12.000** con `np.add.at`. El sabotaje anterior («cualquier cambio de orden») era
el mismo mecanismo que rompería una implementación honesta: **no separaba
sabotaje de implementación correcta.** Ahora la precondición es verificable el
primer día y no el último.

**C13 — Re-medición.** Los criterios **F11-C3, F11-C4, F11-C5 y F11-C11** de la
Fase 11 siguen verdes con la física nueva, **con biblioteca nativa y sin ella**,
y sus números se publican otra vez.
*Coste medido*: 128 tests, **21,6 s**; con el vecindario que arrastra la premisa,
**40,0 s**. Lo que cuesta no es correrlos: es reescribir los **138 tests** que
codifican el plano.

**C14 — El muestreo de altura cabe en el presupuesto.** El coste añadido por el
terreno a la simulación es **≤ 0,5 ms p50** a 32.000 agentes, con dispersión
publicada y **la cadencia declarada** (cuántos agentes muestrean por frame y por
qué).
*Sabotaje*: muestrear los 32.000 cada frame. **Medido: 3,79 ms — el 126 % del
presupuesto de simulación entero.**
*Criterio nuevo*: sin él, B7 se descubre a mitad de implementación.

### Fronteras

**C15 — Los paquetes nuevos declaran su capa.** `engine.terrain` (L2) no importa
`wgpu`, `glfw`, `engine.rhi`, `engine.platform`, `engine.render`,
`engine.physics` ni `engine.runtime`; `engine.anim` (L2) tampoco. Verificado en
**subproceso limpio**, en el mismo commit que el paquete.
*Sabotaje*: un `import engine.rhi` en `engine.terrain` — que es exactamente el
daño que dejaría a `engine.physics` sin poder medirse headless.

---

## 7. Riesgos declarados

| Riesgo | Mitigación |
|---|---|
| **U3 no cabe** (31 % del kernel C, 138 tests, B7 sin resolver) | Es la primera unidad de recorte. El corte se decide **tras medir la cadencia** del §5, no a mitad de implementación |
| **C5 tiene un umbral sin ruido medido** | Declarado como pendiente en su propio enunciado: el número sube con el dato delante |
| **`LightSet` congela `MAX_LIGHTS` en un default** evaluado al importar | 37 empieza por ahí. Medido: subir la constante hace que el propio default sea rechazado, y falla en **todos** los llamantes |
| **El banco de U2 no existe** | 40c es pieza declarada, no descubrimiento |
| **La física con altura podría romper C5 de la Fase 11** (degradación sin `.dll`) | C13 exige reejecutar **sin biblioteca** además de con ella |

---

## 8. Lo que promete y lo que no

**Promete**: un mundo con relieve por el que se camina, iluminado por su entorno
con IBL y muchas luces, con personajes que mezclan animaciones sin patinar, y con
las mediciones que lo demuestran.

**No promete**: red, servidor, persistencia, ni nada de MMORPG. Eso es la Fase 13
y su expediente está en el §10.

---

## 9. La predicción falsable

La v1 predijo «U4 se difiere entera o se queda en 45–47, y la fase cierra con
once o doce piezas». El panel demostró que **la segunda rama no existía** —el
interés sin replicación no produce nada medible y arrastra igual el mapa de
identidad— y que el conteo se autoconcedía margen.

Nueva predicción, con lo que el panel midió:

> **U3 se difiere entera o se queda en 43 + 43c** (datos de terreno y su
> cocinado, sin física con altura), y la fase cierra con **once piezas**.

Y una segunda, que esta fase **sí** corrige respecto a la anterior: el subsistema
41 será el primer llamante de `GameClock`, una de las once APIs que la Fase 11
dejó huérfanas. **Las otras diez siguen sin llamante y esta fase no las toca.**

---

## 10. La red: expediente para la Fase 13

La red sale de esta fase **por evidencia, no por rebaja de ambición**. Lo que el
panel midió y la Fase 13 hereda:

| Hallazgo | Número |
|---|---|
| El presupuesto real del tick | sim + snapshot + diff + interés = **19,52 ms p50 / 30,9 p90** a 20.000 agentes y 50 clientes. Margen **2,56×**, no 16× |
| `checksum()` no sirve como métrica de divergencia | 1 ULP (**7,63 µm**) hace que difiera en **115 de 300 frames**. La divergencia hay que publicarla **en metros** |
| La simulación **no es caótica** | 1 ULP inyectado no se amplifica: error constante de 7,63 µm en 300 frames, nunca supera 1 cm. **Es un argumento a favor del lockstep** |
| `save()` no es formato de cable | Suelo fijo de **786.444 B**. `snapshot()` sí: **44,4 B por entidad**, lineal |
| El delta cuesta lo que la foto | diff **1,379 ms** contra snapshot 1,476 a 20.000 agentes; ciclo completo **4,33 ms** |
| El interés cuesta **por cliente** | **45,6 µs/cliente/tick**. Extrapolado: **1.000 clientes ≈ 29–46 ms/tick solo de interés** |
| `SpatialGrid` no tiene consulta por radio | Solo `nearest` con k=1. Hay que escribirla |
| La identidad de entidad no cruza el proceso | **3 de 5** enteros colisionan denotando entidades distintas; **2 de 5** irresolubles tras dos despawns |
| C16 mal planteado | En la colonia se mueve el ~100 % y el delta pesa **66 %**; en el caso descrito sale 5,1 % contra un umbral de 15 % |

**M1 se retira como estaba y se reescribe para la Fase 13**: necesita una
**segunda máquina declarada como recurso** —otra CPU, otro SO, otra versión de
numpy— y su estadístico es la **divergencia posicional en metros**, no el
checksum. Sin esa máquina, la Fase 13 asume replicación por estado **y lo declara
como supuesto no medido**, en vez de fingir que lo midió.
