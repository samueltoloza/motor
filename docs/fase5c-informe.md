# Informe de Fase 5c — Texturas, materiales y el bump de formato de vértice

**Fecha:** 2026-07-31 · **Estado:** cerrada (revisión adversarial incluida).
Máquina de referencia: i7-1065G7 + Iris Plus, Windows 10, CPython 3.14.6.
Deriva térmica **no controlada**: máquina pasiva, corridas seguidas; los rangos
publicados llevan ese ruido dentro (Constitución §4.1).

## 1. Lo que cierra esta fase

5b dejó un `.glb` en pantalla sin materiales. Aquí se cierran las tres piezas que
faltaban, en tres commits deliberadamente separados:

1. **La RHI gana texturas de verdad** — vistas, `write_texture` completo,
   compresión de bloques, sampler completo y ciclo de vida.
2. **El cocinado de imagen** — PNG, TGA, mipmaps, BC1 y el formato `.mtex`.
3. **El sistema de materiales** (este commit) — `TEXCOORD_0`, el bump de
   `VERTEX_FLOATS` 6→8, la textura como segundo tipo de asset, y la textura
   array por clases de tamaño con índice por instancia.

## 2. La costura de la fase, ejercitada de verdad

El panel de diseño partió 5b/5c justo por el **cambio de formato de vértice**,
con el argumento de que hacer el arreglo de la caché cocinada y el cambio que la
envenena en el mismo commit es como se pierden los diagnósticos.

Ese argumento se puede ahora comprobar en vez de creer. Con `VERTEX_FLOATS`
subido a 8 y `MESH_VERSION` a 3, sin tocar nada más:

- La clave de cocinado con la versión (5b) hace que el `.glb` se **re-cocine**
  aunque el fuente no haya cambiado. `visor_glb.py` arranca sobre su
  `.motor/cooked` preexistente con **los dos assets en `ready`**.
- La aserción de forma de `InstancedMeshFeature` (5b) **detectó el bump** en los
  tres tests de 5b que cargan mallas, con el mensaje que nombra la causa, en vez
  de dibujar geometría reinterpretada con el stride equivocado.

El test de 5b que metía una malla «ancha» de 8 floats en el pipeline de 6 sigue
existiendo **con los papeles cambiados**: ahora la rechazada es la de 6.

## 3. Criterios de salida

| Criterio | Resultado |
|---|---|
| 1. 16 materiales con `draws == 1` **y 16 colores distintos** leídos del render target | ✅ **1 draw, 16 instancias, 16 colores distintos** y cada uno **el suyo** (±2 por el redondeo a 8 bits) |
| 2. Recarga en caliente de textura punta a punta, con el formato declarado | ✅ **TGA p50 37,2 ms** (p90 40,2 · max 40,7 · dispersión 1,20× · n=15); **PNG p50 383,6 ms** (p90 540,5 · max 677,7 · dispersión 1,92× · n=15). Vía vigilante: 71,3 y 431,7 ms |
| 3. Memoria declarada como **RSS pico del proceso** | ✅ **371,5 MiB** de pico con 16 texturas 512² subidas; el delta de la subida es **+96,5 MiB sobre 21,3 MiB de téxeles (4,52×)** |
| 4. Factor de compresión conseguido | ✅ **8,00×** exacto sobre el fichero cocinado real (22.370.048 → 2.796.864 B, con cadena de mips completa) |
| 5. Equivalencia **bit a bit** del desfiltrado vectorizado contra el ingenuo | ✅ cerrado en el commit anterior, con los cinco tipos de filtro y una implementación ingenua escrita **aparte** |

El criterio 1 es el que el panel reescribió por inútil: el viejo (`draws == 1` a
secas) pasaba con cero código de la fase, con los 16 materiales **iguales** y con
**cero instancias en pantalla**. El de ahora comprueba las dos mitades y además
que **cada material es el suyo** — 16 colores distintos también los daría una
permutación, que es un fallo de indexación con cara de éxito.

## 4. El número que más caro salió: dimensionar las capas

Una textura array **no se redimensiona**: crecerla es crear otra y re-subirlo
todo. La primera implementación nacía con 4 capas y duplicaba, que es el reflejo
habitual y aquí es el equivocado. Reproductor pareado, mismo proceso, tres
variantes con todo lo demás igual:

| Variante | RSS delta, 16 texturas de 512² (21,3 MiB de téxeles) |
|---|---|
| Nace con 4 capas y duplica (4→8→16) | **+137,7 MiB** |
| Nace con las 16 que va a necesitar | **+21,6 MiB** |

**6,4×**, y lo que lo vuelve grave es la segunda medición: `destroy` devolvió
**0,0 MiB** al proceso en las tres variantes, así que cada recreación deja su
huella **para siempre**. No es un pico transitorio, es residuo.

La corrección tiene dos partes y ninguna es una constante mayor:

- `sync()` va en **dos pasadas**: primero recoge todo lo publicado, luego coloca.
  Con una sola, el primer material que llega crea la clase y los quince
  siguientes la hacen crecer cuatro veces.
- La capacidad inicial se **cuenta**, no se estima: los slots que ya esperan esa
  misma clase. Con el lote a la vista, el conteo es exacto.

Tras el arreglo, la variante que crecía mide **+23,5 MiB** — idéntica a la que
nace dimensionada, que es la prueba de que las recreaciones desaparecieron.

**Lo que no está aislado, y se dice:** el mismo escenario medido a través de
`.mtex` con memmap (S10) da **+96,5 MiB** en vez de los +23,5 del reproductor con
los assets ya en RAM. La diferencia (paginación del memmap, piscina de staging,
o ambas) **no la he separado**. El 4,52× de la tabla de criterios es el número
del camino completo, que es el conservador.

## 5. Cómo se resuelve un material

El índice que viaja por instancia es **lógico**; la traducción a `(clase, capa)`
vive en un storage buffer que **el fragment shader** lee. Tres decisiones con su
razón:

- **El índice es u32.** No hay `UINT8`/`UINT16` en `VertexFormat` y
  `write_buffer` exige múltiplo de 4: una columna u8 falla en 3 de cada 4
  recuentos de entidades.
- **La tabla la lee el fragment, no el vertex.** Los storage buffers en la etapa
  de vértice dependen de un límite del adaptador que no todos garantizan, y aquí
  no había nada que ganar pagando ese riesgo.
- **La indirección se paga a cambio de dos cosas:** una textura que cambia de
  tamaño en caliente mueve su capa sin tocar una columna del ECS, y el índice que
  el juego escribe en sus entidades es estable para siempre.

Las clases de tamaño son un binding cada una y una rama del `switch` del shader,
así que **el WGSL se genera** desde `MAX_SIZE_CLASSES`. Escribir el número en dos
sitios es escribirlo mal: un `switch` corto no da error, solo materiales blancos.

**Dos clases conviven en un solo draw** (verificado por píxeles): son bindings
del mismo bind group, no pipelines distintos. Es lo que hace viable la opción A
del diseño frente a reescalarlo todo a un tamaño común (512,6 MiB contra 129,9,
3,94× — números del panel, no re-medidos aquí).

## 6. El stream de color decorativo ha muerto

Hasta 5b cada instancia recibía un color aleatorio indexado por su **posición en
el buffer**. No identificaba a ninguna entidad: el slot depende del orden de
tablas y de la fila, y ambos cambian con cada swap-remove. El stream de material
lo sustituye siendo dato de verdad, y **el número de streams no sube**: sigue
habiendo dos por grupo (posición y material).

Sin componente de material no se escribe **nunca**: WebGPU garantiza que un
buffer nace a ceros, así que todas las instancias apuntan al material 0 sin
costar un `write_buffer` por frame. El stream de color sí costaba uno en cada
redimensionado.

Consecuencia declarada: los tests de 5b que distinguían dos mallas *por su color*
ya no pueden hacerlo, y ahora las distinguen **por su silueta**, que es lo que
debían haber comprobado desde el principio.

## 7. Un número heredado del diseño, refutado

El diseño (§2) publicaba que el servidor **hashea el fuente 4–5 veces por
recarga**, que eso es el **50,1 %** de la latencia de un TGA grande, y que bajar
a 1 hash devolvería ~194 ms. Contado con un espía sobre `content_hash`:

| Camino | Hashes | Coste del hash |
|---|---|---|
| Ruta directa (re-cocinar un asset ya identificado) | **1** | 15,2 ms — 40,9 % (TGA) · 10,4 ms — 2,4 % (PNG) |
| Vía vigilante (guardar el fichero y que el motor se entere) | **3–4** | 18,7 ms — 26,5 % (TGA) · 16,2–114,6 ms — 3,8–28,4 % (PNG) |

El número dependía del **camino**, y el diseño no distinguía caminos. Y la
conclusión no se puede aplicar: de los 3–4 del vigilante, **dos son las
observaciones que exige el antirrebote** —que el propio diseño justifica con 6
lecturas incompletas de 7 al guardar— y el tercero es el que produce la clave del
cocinado. Reutilizar ese último sería cocinar unos bytes y nombrarlos con el hash
de otros: el envenenamiento de caché de §7 del diseño, por la puerta de atrás.

**La deuda queda cerrada por inexistente, no por arreglada.** El diseño lleva la
enmienda escrita.

## 8. Otras cosas que entran

**`TEXCOORD_0`, con su trampa.** `read_accessor` sabía leerlo desde 5a; lo que
faltaba era que alguien lo pidiera. La trampa es que glTF admite UV en **entero
normalizado** (u8/u16): leerlo sin dividir da coordenadas de hasta 65.535 en vez
de 0..1, y eso **no lanza nada** — con `REPEAT` sale una textura repetida miles
de veces, indistinguible de ruido. Hay test de los tres tipos.

**Los materiales del glTF avisan en WARNING.** Las tres formas de referenciar
imagen del estándar siguen soportadas al 0 %, pero ahora que la malla trae UV el
modelo se ve *con geometría correcta y una textura que no es la suya*, que es
peor que no verse. Antes las tres importaban sin un solo mensaje.

**El tipo de asset sale del sufijo.** `load()` cableaba `kind='mesh'`, que era lo
que impedía que hubiera un segundo tipo.

**Las opciones de cocinado entran en la clave del cocinado.** Es el mismo fallo
que la versión del cocinador: cambiar `compress` en el `.meta` no re-cocinaría
—el fuente no ha cambiado— y el `.mtex` RGBA8 anterior se leería **sin error
alguno**, así que el único síntoma sería la memoria. Y el `.meta` se lee ahora
**siempre**, también cuando el asset ya está en la base de datos: con el atajo por
ruta delante, las opciones persistidas de la sesión anterior ganaban al fichero
del disco, y editar el `.meta` no surtía efecto nunca, ni reiniciando.

**El ABC de la RHI se pone al día.** `mip_levels`, `array_layers`, `view_of`,
`destroy`, la firma completa de `write_texture` y los tipos ensanchados de
`create_bind_group` llevaban un commit implementados en el backend y ausentes del
contrato. Un ABC que va por detrás de su implementación no es un contrato.

## 9. Deuda declarada

- **El `.meta` se lee una vez por sesión.** Editarlo en caliente no dispara
  recocinado: el vigilante mira el fuente, no su metadato.
- **Las capas liberadas no se reutilizan.** Un material que cambia de clase de
  tamaño deja su capa vacía. Compactar obligaría a reescribir los índices de
  todos los materiales por encima; la fuga está acotada por `MAX_LAYERS` (256) y
  solo la alimenta el cambio de **tamaño** en caliente, no la recarga normal
  —que reutiliza su capa, y hay test de ello.
- **Un solo mapa por material (albedo).** Normal y ORM no entran: sin
  iluminación real —fuera de fase por diseño— serían tres arrays que nadie
  muestrea. El panel ya midió que serían **tres arrays forzosamente**, porque
  `create_view` rechaza reinterpretar el formato de un array.
- **`destroy` no devuelve RSS al proceso** (0,0 MiB medidos). Puede ser el
  allocator no devolviendo al SO, o el driver; **no lo he separado**.
- **La subida sigue ocurriendo en el hilo principal.** El diseño ya declaró que
  es «donde este diseño acabará queriendo ponerla», y sigue sin medirse.
- **El sombreado es el mismo de 5b** (un producto escalar contra una luz fija en
  el shader). Los materiales dan color, no iluminación.

## 10. Estado de las mediciones

Los números de este informe se tomaron en **proceso limpio** y con la dispersión
publicada, salvo donde se dice lo contrario. Son normativos: las latencias de
recarga (n=15), el factor de compresión, los conteos de hash, y el reproductor
pareado de RSS por capas.

**No son normativos y se heredan del panel de diseño sin re-medir:** los 512,6 /
129,9 MiB del reescalado uniforme frente a clases de tamaño, el +4 % de trocear
con K=16, los 4,6 ms de una 2048² dentro de un frame, y las cifras de calidad de
BC1 en dB.

**No medido, dicho para que el recorte no se lea como cobertura:** el coste GPU
de muestrear cuatro arrays frente a uno; el comportamiento con texturas de 2048²
reales en el camino completo (todo lo de 2048² es **extrapolación** desde 512²);
la subida desde un hilo distinto del principal; y el reparto exacto de los
+96,5 MiB de RSS entre paginación del memmap y piscina de staging.

## 11. Tests

**264 tests con `--hardware`**, ruff y formato limpios. Los once nuevos de
`test_materiales.py` cubren los criterios 1 y 2 por píxeles, las clases de
tamaño, el crecimiento con re-subida, el troceado por presupuesto y los dos modos
de fallo que **no pueden matar el frame** (quedarse sin clases, y que el error se
registre una vez y no en cada frame).

## 12. La revisión adversarial

13 agentes: 6 lentes independientes, refutación **cruzada** (los hallazgos de
cada lente los verifica un agente distinto del que los encontró, con sesgo
«refutado si hay duda») y síntesis. 23 hallazgos brutos → **12 defectos
confirmados**, 10 exagerados y 1 refutado. **Los 23 traían reproductor
ejecutado**: ninguno se aceptó por razonamiento.

**Cinco de los doce estaban en `materials.py`, escrito el mismo día**, y los dos
críticos también. Es exactamente para lo que existe el paso.

### Los dos críticos

**`_crecer_clase` re-subía el asset *vigente* de cada ocupante, no el que estaba
en la capa.** Lo introduje al arreglar el RSS: la segunda pasada de `sync()`
deja el asset nuevo en todos los slots recargados, así que al crecer se
re-encolaba un asset de otro tamaño dentro del array viejo. Bastaban **dos**
texturas re-exportadas con cambio de tamaño entre dos frames. Y lo grave no era
que lanzase, sino que `_pendientes.pop(0)` solo corría al completar la subida:
la envenenada **nunca salía de la cola** y `extract()` fallaba en todos los
frames siguientes. El bucle de render muerto, no un frame.

*Corrección:* el asset se ancla a la capa (`_Ocupante`), no se lee del slot. Y
`_crecer_clase` pasa a ser transaccional: nada se publica, se destruye ni se
descarta hasta que todas las re-subidas están preparadas.

**`write_texture` hacía inescribible todo nivel de mip de formato de bloque con
tamaño lógico ≥4 no múltiplo de 4.** El límite se calculaba con
`max(ancho, bw)`, que solo redondea cuando el nivel es *menor* que un bloque. Un
nivel de 6×6 ocupa 8×8 físicos: declarar (8,8) se rechazaba por «se sale del
nivel» y (6,6) por no ser múltiplo de bloque — **inescribible por las dos vías**.
Consecuencia: cualquier material BC1 que no fuese potencia de dos moría
(640×480, 1920×1080). Los tests no lo cogían porque usan 128×128. Verificado que
no era limitación de wgpu: la llamada nativa acepta ese extent.

### Los demás

| # | Defecto | Fichero | Cómo falla |
|---|---|---|---|
| 3 | `_crecer_clase` no era atómico: un fallo a mitad dejaba en **negro permanente** a materiales que nadie tocó, y el log culpaba al equivocado | `materials.py` | sin excepción |
| 4 | Un `_submit` rechazado por cola llena daba la edición por vista: se perdía (44 de 300 medidas) | `server.py` | sin excepción ni log |
| 5 | `extensionsRequired` no se miraba: un `.glb` con Draco importaba como **malla de ceros con handle READY**, y se cocinaba así | `gltf.py` | sin excepción ni log |
| 6 | `register()` no refrescaba `kind`: un `.glb` renombrado a `.png` devolvía READY con un `MeshAsset`, y un `kind` equivocado se persistía **sin forma de corregirlo** | `database.py` | sin excepción |
| 7 | `read_accessor` sobre-leía `byteOffset` bytes; y no respetaba `byteLength`, así que un `count` excesivo leía del bufferView vecino | `gltf.py` | con y sin excepción |
| 8 | `_descartar_cocinado` no borraba nada con un consumidor vivo: `.motor/cooked` crecía un fichero por recarga durante toda la sesión | `server.py` | sin excepción ni log |
| 9 | `_capacidad_para` no contaba a los que recargan cambiando de tamaño: la patología de +26,2 MiB volvía por la puerta de la recarga | `materials.py` | sin excepción |
| 10 | El techo real de capas no era `MAX_LAYERS` sino el del primer lote, y el mensaje mentía; además una recarga que no cabía tiraba su capa válida | `materials.py` | sin excepción |
| 11 | Los attachments consumían `texture.view` (todos los mips), **al revés de lo que el diseño exige**: `view_of` era inalcanzable desde un attachment | `_wgpu.py` | con excepción, tarde |
| 12 | Un `compress` no reconocido en el `.meta` se ignoraba: typo → 8× más téxeles y el único síntoma era la memoria | `server.py` | sin excepción |

**Nueve de los doce fallan sin lanzar nada.** Es el patrón de este proyecto y la
razón de que la lente de «fallos silenciosos» siga siendo la más rentable.

### Atribución honesta

Tres no son de esta fase. El **7** es deuda de 5a, pero **el bump 6→8 la empeoró
de forma medible**: la cola necesaria pasó de 12 a 24 bytes, así que mallas
entrelazadas que cargaban en 5b dejaron de cargar en 5c. El **5** y el **6** son
preexistentes. Los otros nueve son míos, y siete de ellos nacieron en el commit
de materiales.

### Verificación de las correcciones

**20 tests nuevos**, y ninguno se dio por bueno con «los tests pasan»: los 14 de
regresión se ejecutaron contra un *worktree* del commit anterior y **los 14
fallan allí**, cada uno con el síntoma que el defecto describe. Dos de ellos no
reproducían en su primera versión —el del crítico nº 1 y el colateral del nº 10—
y hubo que rehacerlos: un test de regresión que pasa con el código roto no es un
test, es un adorno.

264 tests con `--hardware`.

### Lo que la revisión NO cubrió

Declarado por las propias lentes, porque un recorte silencioso se lee como
cobertura completa:

- **Nadie corrió la suite completa** durante la revisión (contención de GPU entre
  seis revisores en paralelo). La suite sí se corrió al aplicar las correcciones.
- **El troceado en formatos de bloque no está verificado por píxeles**, y todas
  las texturas de prueba eran de **color liso**: un desfase de fila dentro de una
  capa habría sido invisible. Es el punto ciego más serio y sigue abierto.
- **BC5 y BC7 no se crearon nunca en GPU.** El arreglo del crítico nº 2 les
  aplica por construcción, no por ejecución.
- No se probó el hot reload de **código** contra los componentes de esta fase, ni
  `read_texture` sobre arrays o mips, ni la rama `comparison` del internado.
- Hipótesis declaradas y no ejecutadas: el temporal de nombre fijo de
  `write_mesh`/`write_texture_asset` con dos cocinados concurrentes del mismo
  destino, y `_descartar_cocinado` borrando el cocinado **vigente** en POSIX
  (en Windows no se pudo convertir en daño observable).
