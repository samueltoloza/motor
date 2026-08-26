# Fase 21 — informe: que se vea

**Estado:** **CERRADA** el 2026-08-25 · cinco subsistemas · dos enmiendas a L0 · **los ocho criterios arbitran** · deuda declarada abajo
**Tests:** 1.894 · `EXIT = 0` con `-Hardware` · lint y formato limpios
**Diseño:** [v2](design/fase21-v2.md) · **Panel:** [acta](design/fase21-v1-panel.md) · **v1:** [conservado](design/fase21-v1.md)

La Fase 20 construyó un motor que sabe qué es una pared: malla de colisión,
consultas, movimiento resuelto, plataformas móviles, cámara. Y **nada de eso se
veía**. El nivel del slice era geometría escrita en Python, se dibujaba con la
misma ruta instanciada que las colonias, y el `.glb` que el motor sabía leer
entraba plano: sin grafo de nodos, sin materiales, sin colores.

Esta fase cierra ese hueco. Su resultado de fondo, sin embargo, no es el nivel
dibujado: es que **cinco de los seis criterios que escribí tenían un brazo que no
arbitraba**, y en cuatro de ellos la referencia salía del mismo sitio que la cosa
juzgada. La Fase 20 terminó con esa misma lección y la escribió como norma. La
Fase 21 volvió a incumplirla, y esta vez con la norma delante.

---

## 1. Qué entrega

| # | subsistema | dónde |
|---|---|---|
| **70** | Grafo de nodos del glTF, aplanado en el cocinado | `engine/assets/gltf.py` (`scene_instances`, `import_glb`) |
| **71** | Materiales del glTF hasta el shader | `engine/assets/gltf.py` (`import_materials`), `engine/render/materials.py` |
| **72** | Dibujo del nivel por submalla | `engine/render/level.py` |
| **73** | Matriz de la cámara de seguimiento | `engine/render/camera.py`, `engine/camera/follow.py` |
| **74** | El nivel del slice viene del `.glb` | `games/plataformas/cocinar_nivel.py`, `__main__.py` |
| **L0 (a)** | `draw_indexed` con rango: `first_index`, `base_vertex`, `first_instance` | `engine/rhi/_wgpu.py` |
| **L0 (b)** | `read_texture` lee profundidad (`aspect="depth-only"`) | `engine/rhi/_wgpu.py` |

**Capacidad, medida al cierre con el comando declarado** —`git diff --shortstat
<cierre anterior> <cierre> -- src games` frente a `-- tests benchmarks`, **líneas
netas**—: producción **+1.988**, instrumento **+5.275**, cociente **2,65×**.

Una corrección sobre lo que este mismo informe publicó a media fase: decía «+2.125
líneas netas» y **eso eran inserciones, no netas** —el neto es 2.125 − 137—, y el
instrumento estaba contado antes de los dos últimos commits. La cifra buena es la
de arriba.

**El 2,65× no es celo.** Más de la mitad del instrumento de esta fase se escribió
**después** de que el código estuviera hecho, arreglando criterios que no
arbitraban y cerrando el punto ciego de las puertas por absoluto. Es instrumento
que existe porque el instrumento anterior falló.

---

## 2. Los ocho criterios: qué arbitra cada uno

Los ocho pasan. Lo que sigue es **qué separó cada sabotaje**, porque un criterio
en verde sin esa cifra es un criterio sin rango dinámico conocido.

| criterio | qué ata | separación medida |
|---|---|---|
| `R1` | el grafo coloca la geometría donde dice la escena | ignorar al padre: **29,955 m** contra suelo 7,1e-06; normal por `M`: `ny` −0,999945 → **−0,689296**; winding sin invertir: **12 de 96** triángulos opuestos con los recuentos por clase quietos |
| `R2` | cada submalla con su material | intercambiar dos materiales en el importador: **37/37 verde → 10 rojos** |
| `R3` | el nivel se ve, leyendo **profundidad** y no color | control del triángulo gigante: SUSPENDE, que es lo que tiene que hacer |
| `R4` | la cámara apunta donde dice | `grid=None`: **350,54 → 166,66 px** y 371 → 0 frames acortados; `forward` girado: separa a **1, 5 y 15 grados** |
| `R5` | la malla que se ve y contra la que se choca son la misma | winding invertido en render: verde → **rojo, nombrando el defecto** |
| `R6` | el render del nivel cabe en el presupuesto | §3 de este informe |
| `R7` | el slice se ve y se juega | cinco observables, cada uno cero si su subsistema muere |
| `R8` | las fronteras siguen cerradas | paquete vacío sembrado: la batería se pone roja; borrar dos comprobaciones: **27 verdes → los cuatro cortes destapan** |

Las cuatro reglas normativas que la Fase 20 dejó escritas —sabotaje ejecutado
antes de publicarse; observable que no escriba el banco ni el asset; referencia
que no comparta código con lo juzgado; banco que visite el régimen del defecto—
**se incumplieron otra vez**, y el §4 lo detalla.

---

## 3. `R6`: el número, y el instrumento que hizo falta rehacer

**El render del nivel cabe, con margen ×4,6.** Medido en frío, 147 rondas, tres
brazos intercalados con la posición rotada cada tres rondas:

| | |
|---|---|
| nivel | 131.072 triángulos · 16 submallas · 5 emisiones en 2 pasadas |
| suelo del régimen (5.760.000 flops, con la GPU dibujando) | p50 **1,3771 ms** |
| brazo vacío / brazo con nivel | 0,2690 / 0,5926 ms |
| **incremental** | **p50 0,3256 ms** [0,1703 .. 0,5602] |
| en suelos del régimen, pareado por ronda | **0,2372** contra puerta **1,0892** |
| IC95 de la señal (bootstrap sobre rondas completas) | [0,2234 .. 0,2570] — anchura **14,1 %**, límite 40 % |
| llamadas nativas | **125** (puerta 165) · 80 draws · 80 B por frame |
| coste por emisión de geometría | 0,0651 ms × 5 |
| estado térmico | **no controlado, portátil pasivo** |

Diagnósticos publicados, que no son puertas: control nulo `vacío B − vacío A`
**+0,0285 ms = 8,8 %** de la señal; dispersión entre giros **17,0 %**; suelo por
brazo **1,3874 · 1,3842 · 1,3407 ms**.

### Por qué el instrumento se rehizo tres veces

El banco de `R6` se publicó, la revisión lo midió y **no era correcto, contra lo
que su propio commit afirmaba**:

1. **La puerta declarada no participaba del veredicto.** `PUERTAS` decía
   `UMBRAL_EN_SUELOS` y `publicar()` lo recalculaba a mano. El test de N1 —que
   existe precisamente para impedir declaraciones decorativas— no lo veía porque
   comparaba la constante consigo misma.
2. **El denominador se medía en el instante más caro**, justo tras el `finish()`
   del frame del nivel: inflado **×1,30** y siempre a favor de aprobar. Ahora hay
   un bloque de suelo tras **cada** brazo y se toma la mediana.
3. **`PASES_ABIERTOS` era constante muerta.** Ahora el veredicto la comprueba.
4. **Modelaba 5 pasadas donde el motor abre 2**, inventando 0,34 ms — el 23 % del
   presupuesto— y poniendo el banco en rojo por su propia forma.
5. **El absoluto del §4 se retiró con una identidad falsa.** Afirmé que
   `mediana(d) <= 1,5` y `mediana(d/s) <= 1,5/mediana(s)` eran la misma puerta.
   Se comprueba en tres números que no: con `d=[5,2,3]` y `s=[10,1,1]` el
   absoluto da 3,0 y el cociente 2,0 — **un 33 % más laxo**. Era un
   auto-indulto por otra vía. El absoluto está **retirado diciéndolo**, y el
   incremental en milisegundos se publica como informativo.

### Y la banda de deriva, retirada

El protocolo era de dos corridas: una caracterizaba el suelo, otra juzgaba contra
él con una banda de `0,90 ≤ deriva ≤ 1,10` en los dos lados. Medido en frío, con
el instrumento ya arreglado y **las tres puertas en verde**, la corrida salió
**SIN VEREDICTO por deriva 1,1653**: la referencia se tomó a 1,4558 ms al
principio y el veredicto midió ~1,70 diez minutos después.

No fue mala suerte. Bajo trabajo sostenido de GPU esta máquina **se calienta de
forma monótona**, así que una referencia tomada en el momento más frío y un
veredicto tomado después derivan hacia arriba **siempre**. El protocolo pedía una
estabilidad que la plataforma no tiene, y ninguna recaracterización lo arregla:
es una carrera contra el calentamiento. Hoy la corrida juzga contra **el suelo
que ella misma midió**, pareado ronda a ronda.

**Lo que se pierde con eso, dicho:** el escalado uniforme sí queda cubierto —en
una máquina lenta el suelo sube y la puerta se estrecha—, pero el **escalado
desigual no**: si la contención de GPU castiga la emisión del nivel más que a los
flops de numpy, el cociente sube sin que el suelo lo compense. Es una limitación
declarada del banco, no una propiedad que se pueda afirmar.

### La regla del SIN VEREDICTO, y que esta vez no hizo falta

En la Fase 20, `S6` salió SIN VEREDICTO y la fase se cerró igual: una puerta que
no bloquea nada es un informe. Este banco fijó **antes de medir** que SIN
VEREDICTO bloquea el cierre. La corrida final arbitró, así que la regla no se
ejercitó — pero queda escrita y con código 2.

---

## 4. La revisión adversarial: seis revisores, ~60 hallazgos, ~29 serios

El histórico del proyecto son 10–24 defectos confirmados por fase. **Esta se sale
por arriba**, y en la dirección peor: el grueso no estaba en el motor, estaba en
el aparato que dice si el motor funciona.

### 4.1 Cinco fallos mudos del motor

1. **`LevelFeature` no sincronizaba la tabla de materiales y el nivel salía
   NEGRO**: tres draws, cero excepciones, cero logs, todos los píxeles a
   (0,0,0). `InstancedMeshFeature` sí lo hacía, así que una escena mixta
   funcionaba **por accidente**. Peor que el fallo: los tres consumidores
   llamaban a `sync()` a mano, así que los criterios pasaban porque el banco
   hacía el montaje que le tocaba al motor. Los tres `sync()` externos están
   fuera; si la feature deja de sincronizar, el banco se cae.
2. **`if instances:` confundía «sin `scenes`» con «escena vacía»** y cargaba la
   biblioteca de mallas entera en espacio local, huérfanas incluidas — la
   geometría fantasma que ese mismo bloque decía impedir, entrando por la puerta
   de al lado. Lo encontró un fuzz diferencial de **300 escenas**: 2 divergencias,
   las dos por esto.
3. **`base_vertex` quedaba fuera de la guarda.** El comentario prometía «con los
   tres a cero» y el `or` miraba dos. Y es el único de los cinco parámetros que
   ni la RHI ni el driver validan: `base_vertex=4` dibuja otra banda y `1000` no
   dibuja nada, **las dos con éxito**. Acotarlo desde esta capa no se puede
   —haría falta el stride, y `WgpuPipeline` solo guarda los layouts—, así que
   queda **declarado** en vez de prometido.
4. **`readback_bytes` era ciego a `read_texture`.** `C15` exige que valga cero
   durante 60 frames, y la enmienda de leer profundidad **de esta misma fase**
   acababa de volver ese camino barato de escribir: una regresión que leyera por
   frame dejaba `C15` en verde. Ahora suma en los tres sitios.
5. **Una submalla sin material se pintaba con el material 0.** El comentario
   decía «el slot 0 es blanco mientras nadie lo registre», y esa condición no se
   cumple nunca. Ahora es `SIN_MATERIAL = -1`, una marca y no un slot, y la
   feature **lanza** si nadie dice con qué pintarla.

Además, la premisa con la que justifiqué la validación de rango era **falsa**:
`wgpu-core` sí valida `firstIndex + indexCount` en `finish()` —medido, «Index 19
extends beyond limit 18»— y tira el frame entero. La guarda no evita un fallo
mudo: evita perder el frame y da el mensaje antes. Texto corregido en el código.

### 4.2 El grafo era exponencial

Los visitados eran **por camino**, así que un nodo alcanzable por *k* caminos se
recorría *k* veces. Con una cadena de rombos:

| nodos | antes | ahora |
|---|---|---|
| 25 | 256 instancias en 7,3 ms | 1 en 0,3 ms |
| 37 | 4.096 en 104,8 ms | 1 en 0,3 ms |
| 43 | 16.384 en 392,4 ms | 1 en 0,3 ms |

Un `.glb` de **3,3 KB** colgaba el importador, y sin malicia: basta con que un
exportador emita un grafo compartido. La justificación que había escrito —«un DAG
legítimo sigue emitiendo sus dos instancias»— partía de una **lectura equivocada
del formato**: glTF exige que la jerarquía sea un **árbol**, y lo que instancia es
varios nodos apuntando a la misma malla.

**Y el oráculo tenía el mismo defecto**, así que `R1` —que compara los dos— no
podía arbitrarlo jamás. Un punto ciego compartido es exactamente lo que una
referencia independiente existe para evitar.

### 4.3 Las cuatro guardas que `read_image_bytes` no tenía

En el mismo fichero que `read_accessor`, en la función de al lado, y la primera es
literalmente el defecto que aquel docstring llama «el peor fallo posible»:

| entrada | antes |
|---|---|
| `bufferView` del buffer 1 | 75 B que **no** son el PNG, sin error |
| `byteLength` 10× el real | 196 B de 10⁶ pedidos, sin error |
| `bufferView` negativo | otra imagen, sin error |
| `data:` base64 corrupto | `binascii.Error`, no `AssetError` |

Las cuatro con su test **y con un control**: sin él, cuatro guardas que rechazaran
todo también pasarían.

### 4.4 La biblioteca muerta rebajaba la textura que se dibuja

`load_gltf_textures` no aceptaba `used`: era el mismo defecto sin arreglar un
nivel más abajo. Un `.glb` con un solo material usado (256²) más dieciséis de
biblioteca dejaba esa única textura en **128²**, y costaba **46,29 ms contra
4,56 — ×10,2**, porque `plan_size_classes` contaba frecuencia sobre las imágenes
del **fichero** y la clase 256² perdía el voto contra cuatro clases que nadie usa.

### 4.5 Los criterios que no arbitraban

**Cinco de seis.** Todos verificados **por mutación**, no por verde:

- **`R2` no tenía oráculo**: el reparto y la referencia salían del mismo
  `mesh.submeshes`, así que (a) y (b) se reducían a «`slots` es inyectiva» y (c)
  comparaba `colores[slots[m]]` contra `esperados[m]` con el mismo `m`. La
  referencia sale ahora de `materiales_por_primitiva` y `colores_de_materiales`,
  que leen el JSON con `struct` y `json.loads`. Y corre sobre **dos regímenes**:
  el asset viejo daba a cada primitiva sus propios accessors, así que la caché de
  bloque **no acertaba ni una vez** — 0 fallos con el asset viejo, 1 con el
  nuevo. El defecto vivía en el camino que carga el juego.
- **`R4` no ataba `forward` a `eye`/`target`**, que es justo lo que afirmé al
  publicarlo.
- **`R5` medía sobre una réplica** que el banco fabricaba, no sobre lo que el
  slice arma. Y mi primer arreglo **seguía siendo tautológico**: el inspector
  informaba de `malla_del_nivel`, la variable local que la mutación reasigna.
  Ahora informa de `mundo_del_nivel["malla"]`.
- **`R8` no cubría lo que decía cubrir**: el meta-guardián contaba como cubiertos
  los paquetes **nombrados en la prosa de un docstring**. Lo encontré al intentar
  sembrarle su propio sabotaje.
- **`R6`**, el §3 entero.

---

## 5. Deuda declarada

| deuda | número | por qué no se arregla aquí |
|---|---|---|
| **N materiales que comparten imagen gastan N capas** | **8,0× de VRAM** con 8 materiales sobre una 256² única (2.731 KiB contra 349.524 B) y 72 subidas en vez de 9 | Compartir capa exige **contar referencias** en `_liberar`, que vive en el camino de recarga en caliente de la Fase 5c — el único trozo de `materials.py` que la revisión declaró **no** haber auditado. Cambiar ahí la propiedad de un recurso al cierre de una fase es como se rompen las cosas en silencio. Escrito en el código. |
| **`base_vertex` sin acotar** | `base_vertex=1000` no dibuja nada, con éxito | Haría falta el stride del buffer de vértices; `WgpuPipeline` solo guarda los layouts de enlace. Declarado en el docstring de `draw_indexed`. |
| **El nodo dinámico se aplana como estático** | — | El cocinado colapsa el grafo; un nodo que quiera moverse en tiempo de ejecución no tiene dónde. |
| **El slice no corre sobre el bucle de `Engine`** | — | `correr()` conduce su propio bucle. |
| **`read_texture_region` y `_read_backbuffer`, alineación** | preexistente | Defecto anterior a esta fase, confirmado por la revisión y no tocado. |
| **`CONSULTA_MS` de `S6`** | **RESUELTA.** 0,3 retirado, 0,73 medido en su lugar | Decisión de la dirección del **2026-08-25**; ver §7. |
| **La suma de los subpresupuestos de `S6` se pasa del §4** | 1,0 + 0,73 = **1,73 ms contra 1,5** | Hueco abierto por la decisión anterior. Los dos brazos miden escalas distintas y el banco no los suma, así que no es una puerta que falte — es un hueco declarado. §7. |

---

## 6. Lo que esta fase dice del proceso

**El trinquete del idioma cobró siete veces.** `indices`, `crudas`, `valores`,
`vistos`, `carga`, `indice`, `inicio`, `salida`, `arriba`, `filas0/1`, `aspecto`,
`indice_vista`, `vistas`. El patrón ya no admite otra lectura: el primer borrador
sale en castellano y solo se corrige cuando algo para. La §5b se sostiene por el
trinquete, no por disciplina.

**Tres verificaciones inválidas seguidas**, todas mías: corté un test sin sus
decoradores y el `parametrize` huérfano se pegó al método siguiente; busqué un
nombre de test que estaba en mi propio docstring; y corrí una mutación que nunca
se cargó, porque Python resuelve `games` desde el CWD antes que desde
`PYTHONPATH`. Ninguna la detectó el verde: las tres las detectó mirar el número.

**Y la que más importa:** la Fase 20 terminó escribiendo cuatro reglas normativas
sobre cómo se escribe un criterio, precisamente porque seis mutantes habían
pasado su batería en verde. La Fase 21 las tenía en el §5 de su propio diseño, en
la primera línea, y **las incumplió las cuatro**. Una norma escrita no sustituye a
un sabotaje ejecutado. Lo único que ha atrapado algo en este proyecto es ejecutar
el defecto y mirar cuánto separa.

---

## 7. Decisión de la dirección: `CONSULTA_MS` pasa de 0,3 a 0,73

**Tomada el 2026-08-25, y cierra una deuda abierta desde la Fase 20.**

El 0,3 lo escribí yo en el v2 de la Fase 20 **con la medida que lo contradecía ya
sobre la mesa**: el panel había medido **0,73 ms** para esa misma consulta
—`find_floor` a M=1.000 sobre 50.000 triángulos— en la ventana limpia del juez 1.
Escribir un listón contra la única evidencia disponible es inventarlo.

**De dónde sale el 0,73, con su procedencia entera.** Es el ancla del juez 1, y
las tres ventanas del panel se anclaron entre sí con ella: el juez 2 dio 1,41 ms
(inflación ×1,93) y el juez 3 dio 0,80 (×1,14). Es el menos contaminado de los
tres, no uno cualquiera. **Y lo que el acta advierte de sí misma va con el
número, no aparte:** «todo absoluto de este acta está inflado en un factor de 1,1
a 1,9 y hay que remedirlo con la máquina quieta antes de convertirlo en puerta».
El 0,73 entra como **cota indicativa ascendida a listón por decisión**, no como
número caracterizado en este banco. Sustituye a un número peor —uno inventado— y
no pretende ser el definitivo.

### Lo que había que comprobar antes de subir un listón: que no indulte nada

Subir una puerta que deja pasar lo que antes no pasaba es un auto-indulto, y este
proyecto ya se ha pillado uno esta misma fase (§3.5). **Éste no lo es, y va con
el número:**

Ejecutado con la constante ya cambiada, `consulta_1000` sobre la malla grande:

| | puerta | mide | resultado |
|---|---|---|---|
| cociente sobre el suelo, contra 0,3 | 0,3036 | 2,5549 | falla ×8,4 |
| cociente sobre el suelo, **contra 0,73** | **0,7387** | **2,5549** | **falla ×3,46** |

**La consulta sigue roja.** La decisión corrige una constante inventada; no
rescata una medida. El absoluto de esa corrida —1,8416 ms contra 0,73— apunta a
lo mismo, pero **no se publica como evidencia**: la dispersión del suelo salió
1,696 y el banco declara sus absolutos no publicables por encima de 1,30. La
corrida entera salió S/V por eso, como la de la Fase 20 y por la misma razón.

### Dónde cae el 0,73 respecto del juego

El brazo con puerta consulta sobre una malla de **51.200 triángulos**. Sobre el
nivel del slice —**680 triángulos**— la misma consulta cuesta **0,7083 ms**: el
listón nuevo queda casi exactamente encima de lo que la consulta cuesta de verdad
en el producto. No es una puerta y no se usa como tal, pero es la razón por la
que 0,73 se parece a un presupuesto y 0,3 no se parecía a nada.

### El hueco que la decisión abre, declarado

`MOVIMIENTO_MS` vale 1,0. Con la consulta en 0,73 los dos subpresupuestos suman
**1,73 ms contra los 1,5 que el §4 le da a gameplay**. El comentario que
justificaba el par —«se pide menos, porque el gameplay hace algo más que
preguntar dónde está el suelo»— **ya no es cierto** y está reescrito en el código
diciendo esto mismo.

No se cierra aquí inventando una tercera constante. Los dos brazos miden escalas
distintas —16 cuerpos moviéndose, 1.000 consultando— y el banco no los suma, así
que **no es una puerta que falte: es un hueco declarado**. Quien lo cierre tendrá
que decidir de dónde sale la diferencia, y eso es otra decisión de dirección, no
un ajuste.

---

## 8. `C14`: la puerta por absoluto que el trinquete no podía ver

El CI del cierre pasó de **4 xfailed** a **3 xfailed + 1 xpassed** sin que nadie
tocara el terreno. El xpass era `test_terrain.py::TestC14`, y la causa no era el
motor: la pasada iba rápida. El suelo fijo salió **0,7208 ms** contra una
referencia de 0,9882 en esa misma sesión, y `C14` comparaba **milisegundos contra
0,5 sin denominador**. Un criterio que cambia de color con la velocidad de la
máquina no dice nada sobre el motor.

**Por qué sobrevivió seis fases.** `TestN1` de `test_publicabilidad` reconoce un
banco **por lo que imprime**, y un `assert` dentro de la batería no imprime
veredicto. Las cuatro puertas por absoluto que el panel de la Fase 15 destapó
estaban todas en `benchmarks/`; el descubridor no puede ver las que viven dentro
de `tests/`. Es un punto ciego del trinquete, no un descuido de una fase.

### El arreglo, y la medida que lo demuestra

`UMBRAL_SOBRE_SUELO = 0,5 / 0,9882 = 0,5060` — el mismo número dividido por la
unidad que sigue a la máquina, que es la forma que el §4.2 admite. **No se
afloja**, y **el estadístico no se toca**: sigue siendo el p50 global que el
criterio nombra, porque cambiar el estadístico cuando el número no sale es lo que
este proyecto prohíbe y ya le costó una refutación a este mismo test.

**Ocho corridas, con la máquina moviéndose sola entre ellas:**

| | rango | oscila |
|---|---|---|
| suelo fijo de la máquina | 0,6897 .. 1,0337 ms | **×1,50** |
| los mismos datos en ms (puerta vieja) | 0,4411 .. 0,7536 | **×1,71** |
| **cociente (puerta nueva)** | **0,6046 .. 0,7290** | **×1,21** |

| | XPASS |
|---|---|
| puerta vieja, 0,5 ms | **3 de 8** |
| puerta nueva, 0,5060 suelos | **0 de 8** |

Misma realidad medida, mismos ficheros de datos. La puerta vieja flapeaba; la
nueva sale roja las ocho veces, entre el 119 % y el 144 %.

**Y por eso el `xfail` pasa a `strict=True`.** El `strict=False` estaba ahí
porque la puerta era inestable por máquina; con denominador ya no lo es, así que
si `C14` llega a pasar algún día es una noticia sobre el motor y el CI tiene que
decirlo. Con `strict=False` no la dijo: salió XPASS en silencio.

### Lo que el arreglo NO arregla, dicho

La dispersión del suelo sigue saliendo entre **1,38 y 2,41** con el calentamiento
puesto. Escribí en el código que el arranque en frío la inflaba y **medirlo lo
desmintió**: la infla que este portátil pasivo no está quieto. Por eso se publica
como diagnóstico y no gobierna nada — si gobernara, `C14` no arbitraría casi
nunca, y el cociente sí arbitra.

La unidad vive ahora en `tests/suelo_fijo.py`, en un solo sitio. Era la quinta
copia a mano del mismo bloque, y el proyecto ya pagó una vez por reinventarla:
`s28` escribía 0,8817 donde la colonia fija 0,9882 —12,08 % de presupuesto
regalado en dos puertas, por copiar mal un número—.

**Queda abierto:** el punto ciego de `TestN1` sobre `tests/`. `C14` está
arreglado; el descubridor que debería haberlo cazado sigue sin poder mirar ahí.

---

## 9. Las otras dos puertas por absoluto, y el guardián que cierra el punto ciego

El §8 dejó abierto que el descubridor de `TestN1` no puede mirar dentro de
`tests/`. Barrido completo con un detector de AST: **dos más**, y ninguna en
`games/`, `examples/` ni `scripts/`.

| puerta | mide | umbral | margen |
|---|---|---|---|
| `C14` (§8) | 0,4411 .. 0,7536 ms | 0,5 ms | **×1,3 — volteaba** |
| `test_backbuffer.py` `C22`, ×2 | 0,0040 .. 0,0084 ms | 0,1 ms | ×11,9 y ×22,7 |
| `test_scratch_arena.py` `45c` | 0,0598 ms | 2,5 ms | ×41,8 |

**`C14` era la única que podía voltear.** Las otras dos son el mismo defecto de
forma con márgenes de ×12 y ×42: absolutos dormidos, no absolutos que mientan.
Las dos están convertidas —el mismo número dividido por la unidad, sin aflojar—
y publican ahora suelo, dispersión, deriva y estado térmico, que antes no
publicaban nada.

La de `test_backbuffer` traía su absoluto **justificado por escrito**: «en
absoluto y no como cociente… lo que importa es que el coste sea despreciable
frente al frame de 16,67 ms». El argumento tenía una mitad buena —la deadline del
frame es reloj de pared y no escala con la máquina— y otra falsa: **lo que hay
que normalizar no es la deadline, es la medida**. Es la misma corrección que la
colonia aplicó al techo del §4, que también es reloj de pared y también se
publica como cociente.

### El detector, y por qué su primer resultado era mentira

**La primera versión dio cero sobre todo el repositorio**, y me lo creí durante
un minuto. No propagaba la marca a través de `muestras.append(t)` —una llamada,
no una asignación—, que es el patrón más común de todos. Se descubrió al
probarla contra un positivo conocido: el `C14` de antes del arreglo.

De ahí salieron los tres agujeros que se cerraron, los tres medidos:

1. **No veía a través de funciones.** Marcaba como defecto el *arreglo* de `C14`,
   cuyo cociente sale de `en_suelos()`. Y si no ve una llamada que devuelve un
   cociente, tampoco ve una que devuelve un tiempo: falsos **negativos**.
2. **`assert medir() < 2.0` no asigna nada**, así que la función salía entera del
   barrido. La puerta era invisible.
3. **Un `==` contaba como presupuesto.** Un presupuesto es una desigualdad.

Y los tres descartes, cada uno con su prueba ejecutada: un cociente de dos
tiempos contra una constante es la **forma correcta**; un umbral en **cero** es
invariante de escala; `len(t) == RONDAS` es una longitud.

### El guardián

`tests/puertas_absolutas.py` (el detector) y `tests/test_puertas_absolutas.py`
(el guardián), **sin lista de excepciones y a propósito** — el descubridor de
`TestN1` ya lleva escrito que «un descubridor con excepciones es un descubridor
con agujeros». El número es cero: cuando aparezca una nueva, se arregla.

La mitad del fichero son sabotajes, y no es ceremonia: **este detector ya me
mintió una vez**. Fija el positivo conocido, el negativo conocido, los tres
descartes, los dos agujeros de propagación, y **las tres puertas históricas en su
forma de antes** — tres formas distintas: umbral literal, umbral como producto de
constantes (`tick_ms * 0.05`, el disfraz con el que un absoluto se lee como si
tuviera denominador), y un tiempo devuelto por subíndice. Sin eso, un cero podría
significar ceguera en vez de limpieza.

**Lo que el guardián no puede ver, dicho:** sólo mira `assert` con comparación,
así que una puerta expresada con `pytest.approx` o dentro de un helper que lanza
es invisible; un umbral que sea una **llamada** (`t < presupuesto()`) lo descarta
por no-constante; y no ve tiempos leídos de un JSON en vez de un reloj.
