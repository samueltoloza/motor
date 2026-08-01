# Diseño — Mallas desde asset, texturas, materiales y entrada

**Estado:** v1.1 — enmendado tras el panel de jueces (11 agentes, 429 ejecuciones).
**Veredicto del panel:** *rechazado* el alcance y los criterios de salida;
*aceptado con enmiendas* el contenido técnico. La fase se parte en **5b** y **5c**.
**Fecha:** 2026-07-31

## 0. Alcance, después del corte

El borrador metía cuatro cosas en una fase. El panel demostró que son dos, y
que la costura correcta es **el cambio de formato de vértice**, porque
`VERTEX_FLOATS 6→8` es exactamente lo que envenena la caché cocinada (§7).

Hacer el arreglo de la caché y el cambio que la rompe en el mismo commit es
como se pierden los diagnósticos.

### Fase 5b — Mallas desde asset, entrada y deuda de assets

Hallazgo que decide el corte: **un `.glb` real ya renderiza hoy sin tocar el
motor.** `import_glb` produce `(v, 6) float32`, que es literalmente el stride 24
que el pipeline actual consume. El panel lo verificó por píxeles. Lo que falta
no es el render: es el cableado, la recarga y la deuda que hay debajo.

1. La feature consume un `AssetHandle`, no una `MeshData` construida a mano,
   con recreación de buffers en la recarga y **aserción de forma** en `build()`.
2. **Dos mallas distintas en pantalla**, agrupadas por arquetipo.
3. **Entrada** de teclado y ratón, más cámara controlable.
4. Deuda de 5a que está en el camino (§7).

No toca `VERTEX_FLOATS`, no toca `MESH_VERSION`, no toca la RHI.

### Fase 5c — Texturas y materiales

Bump de formato de vértice, `TEXCOORD_0`, segundo tipo de asset en el cocinador,
los huecos de RHI de §6, textura array por clases de tamaño, y BC1 offline.

Fuera de las dos: streaming, empaquetado e iluminación real.

## 1. El invariante estaba mal enunciado

Escribí que el eje del motor es «una sola llamada de dibujo». **Es falso, y el
enunciado es peligroso**: cualquier implementador que se encuentre con dos
mallas concluye que debe fusionarlas o abandonar el eje.

El invariante real es **`draws` de orden O(assets), no O(entidades)**.

Medido por el panel: un cambio de malla completo cuesta **6,581 µs**, o sea que
**227 mallas caben en el presupuesto de render de 1,5 ms**. Y dos mallas
distintas funcionan **hoy**, con dos draws, sin `first_instance` y sin tocar la
RHI — verificado por píxeles, 4 de 4 instancias correctas.

Esto merece una nota de proceso: el juez de arquitectura declaró bloqueante que
la RHI necesitaba `first_instance`. **El sintetizador lo refutó ejecutando**: el
reproductor del juez fusionaba las dos mallas en un vertex buffer y compartía un
buffer de instancias, y por eso el segundo draw reempezaba en la instancia 0. La
alternativa —un stream de instancias por grupo de malla— es justo lo que la
extracción por arquetipo ya produce.

### Mallas distintas

Agrupación **por arquetipo**, un stream de instancias por grupo.

Lo que muere con número: **meter la malla como columna del ECS**. Agrupar 10⁵
instancias por malla cuesta **1,205 ms con 8 mallas** (80 % del presupuesto de
render) y **8,147 ms con 128** (543 %).

### Materiales: opción A con clases de tamaño

Se mantiene la textura array 2D con índice de capa por instancia, pero **cae la
premisa de que el cocinado absorbe la restricción de tamaño reescalando**:

| Estrategia | RSS medido, 16 materiales de mezcla realista |
|---|---|
| Reescalar todo a 2048² | **512,6 MiB** (dos procesos limpios: 512,6 y 512,2) |
| Un array por clase de tamaño | **129,9 MiB** |

**3,94× de diferencia**, reproducible a 0,4 MiB. Se adoptan **clases de tamaño**:
un array por potencia de dos, y el índice codifica `(clase, capa)` en un u32.

Con varios mapas por material son **tres arrays, forzosamente**: una textura
array tiene un solo formato y `create_view` rechaza reinterpretarlo (tres
`GPUValidationError` ejecutados) — un albedo BC1 y una normal BC5 no pueden
compartir array. Cuesta 3 de los 200 bindings disponibles.

Reglas normativas que el panel obliga a declarar:

- **El índice es u32, sin alternativa compacta.** No hay `UINT8`/`UINT16` en
  `VertexFormat` y `write_buffer` exige múltiplo de 4: una columna u8 falla en
  3 de cada 4 recuentos de entidades.
- **Posición y material se extraen con un solo `query`.** Con dos queries y un
  arquetipo sin material en medio: **6 de 12 instancias con material
  equivocado** y 3 entidades desaparecidas. Determinista, sin excepción.
- El stream de material **duplica los `write_buffer` por frame** (8→16 con 8
  tablas) y sube la ocupación de `MAX_BYTES_PER_FRAME` del 57 % al 76 %.

Límites reales: **2048 capas**, 16384 de dimensión, 200 texturas muestreadas por
etapa, 1000 bindings, 8 bind groups. La opción A no se queda corta por capas,
sino por uniformidad y por memoria.

## 2. PNG: los dos números heredados eran falsos

Publiqué «1.733 ms» y «suelo de 391 ms» heredados del panel de 5a. **Los dos son
falsos**, y el primero es refutable sin depender de esta máquina:

| Afirmación | Medido |
|---|---|
| PNG 2048² Paeth, desfiltrado ingenuo | **10.098 ms** (p90 10.696, n=15) |
| Bucle Python que solo **copia** los 16,78 MB | **770 ms** (46 ns/byte) |
| Cuerpo Paeth desnudo | **5.321 ms** (317 ns/byte) |
| Mejor versión vectorizada | **328 ms** — no es un suelo |
| `zlib.decompress` | 61,4 ms (confirma los ~64 heredados) |

Los 1.733 ms exigirían **~3 bytecodes por byte** para un predictor que necesita
quince. El suelo de 770 ms de cualquier bucle por byte queda declarado para que
nadie vuelva a publicar un número por debajo.

El suelo real no se expresa en «optimizar» sino en **ops numpy por paso**: 13
ops = 475 ms, 9 con LUT = 328 ms, 4 = 174 ms.

Hallazgo colateral útil: la heurística estándar de libpng elige **Average** sobre
contenido fotográfico (2.047 de 2.048 filas), que cuesta la mitad. El presupuesto
declara **dos cifras**: típico y peor caso.

### El criterio de 1 s, medido de punta a punta

Con el `AssetServer` real y el frame loop corriendo:

| Formato | Latencia total | Veredicto |
|---|---|---|
| TGA | 521 ms | cumple |
| PNG adaptativo (real) | 704 ms | cumple |
| PNG Paeth (peor caso) | **1.348 ms** | **incumple por 1,35×** |
| QOI | **3.445 ms** | **rechazado** |

**QOI se elimina** con nota de rechazo: 54× TGA, y la razón es estructural
—serial píxel a píxel con estado, no vectorizable—, no de implementación.

Y un hallazgo que no esperaba: **el servidor hashea el fuente 4–5 veces por
recarga** a 2,7 ms/MB. Para un TGA de 16,8 MB son 258 ms, el **50,1 %** de su
latencia total — más que decodificar (13,3 %) y generar mipmaps (23,3 %) juntos.
Bajar de 4–5 hashes a 1 devuelve ~194 ms. Es deuda de 5a que 5c cobra.

> **Enmienda (implementación de 5c, S10).** Este párrafo estaba **medio
> equivocado y su conclusión no se puede aplicar**. Contados con un espía sobre
> `content_hash` en proceso limpio: **1 hash** por la ruta directa y **3–4** por
> la del vigilante, no «4–5» a secas — el número dependía del camino, y el
> diseño no distinguía los caminos. Y el reparto de la latencia sale muy por
> debajo de lo publicado: **26,5–40,9 %** en TGA y **2,4–28,4 %** en PNG, no el
> 50,1 %.
>
> Sobre todo, **«bajar a 1 hash» no es una optimización disponible**: de los 3–4
> del camino del vigilante, dos son las observaciones que exige el antirrebote
> —y el propio diseño las justifica con 6 lecturas incompletas de 7 al guardar—
> y el tercero es el que produce la clave del cocinado. Reutilizar ese último
> significaría cocinar unos bytes y nombrarlos con el hash de otros, que es
> exactamente el envenenamiento de caché de §7. **La deuda queda cerrada por
> inexistente**, no por arreglada.

Hay además un **suelo de latencia del servidor de 8–10 frames (125–160 ms)**
antes de cocinar nada, que hay que restar del presupuesto antes de repartirlo.

La salida 3 del borrador —enmendar la Constitución para admitir un códec
nativo— queda **cerrada, no condicional**: con TGA a 521 ms y PNG real a 704 ms,
el criterio se cumple sin tocar la lista blanca.

## 3. Memoria: la compresión existe, pero el motor no la pide

**Incógnita cerrada en positivo, con un matiz que casi se lleva la sección por
delante.** Dos jueces publicaron que `texture-compression-bc` no estaba
disponible. Miraron `device.features` y concluyeron sobre el adaptador. El
sintetizador lo resolvió ejecutando:

```
texture-compression-bc EN EL ADAPTADOR:        True   (Vulkan / Iris Plus)
texture-compression-bc EN EL DEVICE DEL MOTOR: False
BC1 con el device del motor: GPUValidationError
    "Texture format Bc1RgbaUnorm can't be used due to missing features"
```

**El hardware la tiene; el motor no la pide.** `_FEATURE_MAP`
(`_wgpu.py:53-64`) no la mapea, y `wanted` solo pide lo que está en ese dict.
Es una línea — y sin ella la sección se habría caído por una causa autoinfligida
que se leería como «el hardware no soporta BC».

Verificado de extremo a extremo: 10 formatos BC creados, escritos, leídos byte a
byte idénticos, y un array BC1 de 4 capas renderizado con un draw, 4/4 capas
correctas por píxeles.

Números normativos del cocinado: **13,5 ms/MiB** nivel 0, **22,1 ms/MiB** cadena
completa, **354 ms** por textura 2048², factor **8,00× exacto**.

- Algoritmo: **min/max por canal**. El PCA queda **rechazado con número**: 2,16×
  de tiempo, 14,1× de pico de memoria, +0,00 dB donde importa.
- **Lista de exclusión por tipo de asset.** BC1 sí a albedo, difusas y normales
  (43,4 y 42,1 dB). **No** a UI, texto ni bordes duros saturados: **13,0 dB**,
  basura visible. Hace falta una marca por asset que el borrador no contemplaba.
- Aritmética corregida: con los mipmaps que §4 declara obligatorios, cincuenta
  texturas 2048² RGBA8 son **1.067 MiB**, no los 800 que escribí; con BC1, 133.
- El RSS real puede ser **2× los téxeles** si las subidas se agrupan en un submit
  (la piscina de staging se retiene): 511,7 MiB medidos para 256 MiB de téxeles.
- **La recarga en caliente NO codifica BC1**: +269 ms p50 sobre un presupuesto ya
  comprometido. Sube RGBA8+mips (65,5 ms) y BC1 queda para el cocinado offline.
  Así el criterio de 1 s deja de depender de la compresión.

## 4. Mipmaps: confirmado y barato

**65,7 ms (4,10 ms/MiB)**, 19 % del cocinado BC1, +28,6 % de disco. Dos notas de
implementación con número:

- La cadena se construye con **sumas por slices, no `reshape+sum`**: 71,5 ms
  frente a 308,7 ms, salida bit a bit idéntica. **4,63×** por elegir mal.
- Los niveles por debajo de 4×4 en BC **sí se escriben** si el extent de copia se
  **alinea a bloque**. Un juez publicó «no hay vía»; el sintetizador encontró la
  que no probó: declarar `size=(4,4,1)` en vez del extent lógico. Los 12 niveles
  de una 2048² se escriben. `copy_buffer_to_texture` no admite esa vía —
  `write_texture` es el único camino.

## 5. Entrada: la justificación estaba equivocada

Escribí que el sondeo contradice Constitución §5 por coste. **Falso**: sondear
100 teclas cuesta 143–177 µs, el 6,6–11,8 % del «resto». **Cabe.**

Lo que condena el sondeo es que es **incorrecto**: una pulsación que empieza y
acaba en el mismo frame deja `get_key` a 0, así que `just_pressed` es
inimplementable; `STICKY_KEYS` es consume-on-read y muere con varios lectores; y
glfw no ofrece sondeo para scroll ni para texto.

El coste de callbacks es **lineal en eventos** (2,0–2,8 µs/evento, de los que
solo 134–157 ns es el cuerpo Python: el trampolín ctypes es **18,6×**), no
constante — así que hace falta **tope por frame y plan de descarte**.

- `InputState` inmutable por frame cuesta 2,08 µs y 60 objetos/s contra §5.
  Gratis con vistas numpy readonly sobre un objeto preasignado (0,129 µs).
- Representación: `bytearray` en el callback, consolidación con ufuncs y `out=`.
  **Prohibido `ndarray[k] = action` en el callback** (el doble de coste).
- **Foco resuelto:** glfw 3.4 sintetiza RELEASE al perder el foco y filtra el
  KEYUP tardío. El callback de foco llega **antes** que los RELEASE.
- **Deuda de plataforma, y explota justo donde duele:**
  `glfw.set_*_callback(win, None)` **no desregistra** en pyGLFW 2.10.2 — instala
  un trampolín que envuelve el entero 0, y el siguiente evento lanza
  `TypeError: 'int' object is not callable` dentro de `poll_events`. Es decir:
  revienta exactamente al recargar en caliente la capa que registró los
  callbacks, que es la promesa central del motor.

## 6. Lo que le falta a la RHI (5c, salvo lo marcado)

**El párrafo de cierre del borrador queda borrado.** Escribí que las extensiones
son aditivas y no rompen llamadas existentes. Es cierto solo en el sentido
vacío: **`write_texture` no tiene ni un call site en todo el repositorio.**

| Hueco | Qué hace falta |
|---|---|
| **Vistas de textura** (nuevo; desbloquea dos filas) | Objeto vista con `base_mip_level` / `mip_level_count` / `dimension` / `array_layer_count`. Los attachments dejan de consumir `texture.view`: una vista de todos los mips **no es renderizable**. Se crean y cachean fuera del frame (25,7 µs/vista) |
| **Dimensión de vista en `BindingType`** (**bloqueante de la opción A**) | Hoy `_intern_bgl` emite `entry["texture"] = {}`, que significa `view_dimension="2d"`. Peor: como la dimensión no vive en el descriptor, `2d` y `2d-array` **comparten entrada de caché** y el array falla por acierto de caché. Regla a escribir: *el internado es correcto si y solo si todo eje que WebGPU hornea en el layout es campo del descriptor.* Arregla de paso `R32_UINT`, que **ya falla hoy** |
| **`write_texture` completo** | `(texture, data, *, bytes_per_row, mip_level=0, origin=(0,0,0), size=None, rows_per_image=None)`. Validación en Python antes de tocar wgpu: **`bytes_per_row=0` y `rows_per_image=0` abortan el proceso** (exit 127, panic no capturable desde Python). Y hoy **descarta datos en silencio**: pasarle 4 capas escribe la capa 0 y deja tres a cero sin lanzar nada. En formatos de bloque se cuenta **en bloques** |
| **`mip_levels` / `array_layers`** en `create_texture` | Más los accesores en el ABC y ensanchar los tipos de `create_bind_group` y attachments |
| **Sampler** (partido en dos) | `SamplerDesc`: `address_mode_*`, `mip_filter`, `anisotropy`, `lod_min/max_clamp` — aditivos de verdad, validando que `anisotropy > 1` exige filtros lineales. `BindingType`: el sampler de **comparación** (shadow maps) es un eje del layout, no del sampler |
| **Formatos comprimidos** | Añadir `texture-compression-bc` a `_FEATURE_MAP`; sustituir `bytes_per_pixel: int` por descripción de bloque (BC1 son 0,5 B/píxel); validar múltiplo de bloque; declarar `read_texture` **no soportado** en BC (devuelve 4× los bytes; imposible por debajo de 128 px) |
| **Ciclo de vida** (nuevo) | `Texture` no expone `destroy`. Con destroy explícito: 0,00 MiB/recarga sobre 30. Sin él: 1,18 MiB/recarga, monótono |
| **`RGBA8_UNORM_SRGB`** | No existe (solo la variante BGRA) y un albedo PNG es sRGB |

La subida **troceada es obligatoria, y hoy es inexpresable**: una 2048² RGBA8
cuesta 3,09 ms de CPU y 4,6 ms dentro de un frame real, contra un presupuesto de
render de 1,5 ms. Trocear sale casi gratis (+4 % con K=16).

Y el aviso que más me interesa: **el hueco crítico de la fase no está en la
RHI.** Un pipeline con textura y sampler ya funciona hoy, verificado por píxeles.
El hueco está en el pipeline de assets: `import_glb` ignora `TEXCOORD_0` aunque
`read_accessor` sabe leerlo, `MeshAsset` no tiene material, `import_glb` no
recibe ruta base, `AssetServer.load` cablea `kind='mesh'`, y **las tres formas de
referenciar imagen del estándar están soportadas al 0 % — y las tres importan
sin error**.

## 7. Deuda de 5a que 5b cobra (el panel la volvió bloqueante)

**La caché cocinada se envenena sola con el bump que la fase obligaría.**
`server.py:179` construye la clave con el hash del **fuente**, no del cocinador:
al subir `MESH_VERSION` el `.glb` no cambia, no se recocina, y `read_mesh`
rechaza. **3 de 3 arranques en FAILED, permanente.** `_prune_cooked` no lo borra
y borrar `assets.json` no arregla.

Y la variante silenciosa, peor: un cocinado **más ancho** leído con un
`VERTEX_FLOATS` menor **no da error en ninguno de los cuatro tamaños probados** y
devuelve vértices e índices incorrectos con un `triangle_count` plausible.

Correcciones que entran en 5b:

- Clave de cocinado con la **versión del cocinador**: `{id}-{MESH_VERSION}-{hash}`.
- `read_mesh` comprueba el `VERTEX_FLOATS` de cabecera contra el del módulo.
- `_prune_cooked` poda por **sufijo declarado por cada cocinador** (hoy hace
  `glob("*.mmesh")`, así que un `.mtex` huérfano no se poda jamás: `.motor/cooked`
  llegó a 134,2 MB tras cinco ediciones de **una** textura).
- El barrido de `stat()` sale del hilo del frame. **Aquí está explicada la deuda
  que declaré en el informe de 5a**: `poll()` cuesta **0,115–0,123 ms por asset
  vigilado**, y `_check_changes()` corre **fuera** del `budget_ms`. Con 8
  vigilados ya se supera el presupuesto en la mediana; con 64, 7,4–8,1 ms.
- `InstancedMeshFeature` **no valida la forma de la malla**: un `MeshAsset` de 8
  floats con pipeline de stride 24 cubre 4.096 de 4.096 píxeles, sin excepción
  ni aviso, solo un color distinto.
- La feature no tiene ruta de reconstrucción por recarga: `version`, `snapshot` y
  `Handle` aparecen **cero veces** en `src/engine/render/`.

Corrección a un hallazgo normativo de 5a: **`zlib.decompress` sí suelta el GIL
periódicamente.** La retención atómica vale para `json.loads`. Una recarga no
congela el frame 400 ms: lo trocea en atragantamientos de hasta 11 ms.

## 8. Criterios de salida, reescritos

Los del borrador no eran falsables. Dos fallos, ambos ejecutados por el panel:

- **El criterio 4 se medía con un instrumento ciego.** `Engine(headless=True)`
  lanza `RuntimeError` en `add_feature`: el **100 % del trabajo de esta fase es
  inobservable** en la corrida que el criterio nombraba. `extract_ms` y
  `render_cpu_ms` salen 0,0 en 21 de 21 corridas. Y la línea base dispersa
  **1,90×** sobre el mismo commit (1,069–2,027 ms), más que cualquier regresión
  plausible.
- **El criterio 3 (`draws == 1`) no medía materiales.** Pasa hoy con cero código
  de esta fase; pasa con los 16 materiales **iguales**; y pasa con **cero
  instancias en pantalla**. Además el contador es ciego al camino indirecto.

### Fase 5b

1. Un `.glb` real en pantalla, **verificado por píxeles**.
2. Dos mallas distintas con `draws ≤ nº de mallas` y las cuatro instancias en su
   sitio, verificado por píxeles.
3. Recarga en caliente de malla **p50 ≤ 1 s sobre ≥15 muestras** (el arnés de
   5a medía con n=3, por debajo de la barra del propio proyecto).
4. `poll()` **p99 ≤ 0,5 ms** con todos los assets de la escena vigilados y su
   número declarado.
5. `input_ms` p99 medido **como delta** sobre el `events_ms` de hoy.
6. Actualizar el motor sobre un `.motor/cooked` preexistente **no deja ningún
   asset en FAILED ni publica datos incorrectos**.

### Fase 5c

1. 16 materiales con `draws == 1` **y 16 colores distintos leídos del render
   target** — la segunda mitad es la que el criterio viejo no tenía.
2. Recarga en caliente de textura punta a punta, con el formato declarado.
3. Memoria declarada como **RSS pico del proceso**, no como suma de téxeles.
4. Factor de compresión conseguido.
5. Equivalencia **bit a bit** del desfiltrado vectorizado contra el ingenuo —
   un desfiltrado incorrecto es silencioso.

## 9. Estado de las mediciones

Todas las cifras **absolutas** de esta campaña se tomaron con otros agentes
midiendo en la misma máquina de 4 núcleos, sin estado térmico frío declarado:
**no cumplen Constitución §4.1 y no son normativas hasta re-medirse en proceso
limpio.** Eso incluye los tiempos de subida, de cocinado, de decodificación, de
entrada y de `poll()`.

Sí son normativos: los hechos deterministas de API y límites, las verificaciones
por píxeles, los tamaños en bytes, y **los cocientes pareados** (19,2× ingenuo
/vectorizado, 54× QOI/TGA, 3,94× memoria uniforme/clases, 4,63× mipmaps, 8,00×
de compresión). La refutación de los 1.733 ms también es normativa: sus dos
cotas inferiores se midieron en el mismo proceso, y la contención solo puede
subirlas.

**No medido, dicho para que el recorte no se lea como cobertura:** el coste GPU
de muestrear tres arrays frente a uno; la opción C ejercitada de verdad; el
sangrado del atlas; el escalado del cocinado por lotes; PNG entrelazado; `.gltf`
de texto con ficheros sueltos; y la subida desde un hilo distinto del principal,
que es donde este diseño acabará queriendo ponerla.
