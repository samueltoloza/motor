# Fase 21 — diseño v2: que se vea

**Versión 2, escrita después del [panel](fase21-v1-panel.md).** El v1 acertó el
objetivo y falló en casi todo lo demás: **seis de sus ocho criterios no
arbitraban**, cuatro de sus cinco sabotajes no separaban, y **los tres supuestos
de reutilización que declaraba como «sin verificar» eran falsos**.

El hito no cambia: **un nivel hecho fuera del repositorio, cargado y visible**.
Cambia todo lo que hay debajo, y una cosa que el v1 no contemplaba en ningún
sitio: **el subsistema 72 arrastra una enmienda a `engine.rhi`, que es L0**.

---

## 0. Lo que el panel cambió

| decisión del v1 | qué midió el panel | qué hace el v2 |
|---|---|---|
| «`InstancedMeshFeature` sirve con una instancia» | Sirve para **una malla grande** (2,1 M triángulos, 1 draw) pero **el material es por instancia**: 3 submallas → **1 color** | Camino de dibujo **por submalla**, con enmienda a la RHI. §4.3 |
| «`MeshAsset.submeshes` llega al renderer» | **Campo muerto**: cero consumidores | El 72 lo pone a trabajar, y `R2` lo comprueba |
| «`MaterialTable` puede no admitir material sin textura» | Lo admite y **lo pinta blanco**: el fallo es mudo | El 71 lleva `baseColorFactor` **hasta el WGSL**. §4.2 |
| El 70 es «composición de matrices, aplanado» | **Seis trampas más**, y una invisible: la escala negativa invierte el winding y **los recuentos por clase no cambian** | §4.1, y `R1` gana el brazo de normales |
| El 71 es «mapeo» | **3 de 11 campos caben**; `baseColorFactor` no tiene hueco | §4.2 |
| El presupuesto «da» | K=16 → **1,421 ms** contra 1,5. Con 5 materiales ya se va el 59 % | La enmienda lo baja a 1,9 µs/submalla. §4.3 |
| Si hay que recortar, cae el 71 | Recortar el 71 **no salva el hito**: el nivel se ve blanco y `R3` deja de arbitrar | El corte es **el número de materiales del nivel**, no el subsistema. §9 |
| `R1`…`R8` | Seis no arbitran, cuatro sabotajes no separan | Los ocho reescritos. §5 |
| `R7` «observables con suelo distinto de cero» | **No escribía ni uno** | Los cinco, escritos. §6 |

---

## 1. El alcance

Cinco subsistemas, una enmienda a L0 y el slice.

| entra | qué es |
|---|---|
| **70 — el grafo de nodos** | `scenes`/`nodes`, composición de matrices, **winding**, **normales por inversa-transpuesta**, pila explícita, precedencia `matrix`, política de escena con respaldo, y descomposición rígida/escala del nodo dinámico |
| **71 — materiales desde el asset** | `baseColorFactor` **hasta el WGSL**, `metallic`/`roughness`, texturas por bufferView y `data:`, política de clases de tamaño, rechazo explícito de JPEG |
| **72 — dibujar el nivel** | Feature de malla estática por submalla, **más la enmienda a `engine.rhi`** |
| **73 — la cámara conectada** | `FollowCamera` → matriz de vista del frame |
| **74 — el slice visible** | `games/plataformas` con ventana y el nivel desde un `.glb` |

**La enmienda a L0, declarada.** `draw_indexed` de la RHI expone `index_count` e
`instances`; `wgpu-py` expone además `first_index`, `base_vertex` y
`first_instance`. Se añaden los tres. **No amplía la lista blanca del Nivel A**
—sigue siendo `wgpu-py`, y la Constitución §2 exige que viva «aislado tras
interfaces propias del motor», que es exactamente lo que se está tocando—, pero
**sí toca la frontera de plataforma** y por eso va escrito aquí y no colado dentro
del 72. Su validación es propia: el camino indirecto ya la tiene porque un offset
mal puesto **cuelga el driver**.

**Fuera, y con nombre:**

- **La cápsula**, con input y animación: invalida los números de la Fase 20 y va
  en su propia fase.
- **Animaciones y skins de glTF**, ya avisadas como ignoradas por el importador.
- **URI de imagen externa.** No por coste —es barata— sino por seguridad: un
  `../..` en un `.glb` descargado lee cualquier fichero del disco. Un `.glb` es
  autocontenido por definición.
- **`metallicRoughnessTexture`, normal maps, emisivo, oclusión, `alphaMode` y
  `doubleSided`**: seis de los once campos de un material glTF **no tienen destino
  en este motor**. Se declaran ignorados, con aviso, como ya hace el importador.
- **Iluminación nueva.** Esta fase **usa** lo de la Fase 10.
- **El lote por instancia del subsistema 66**, deuda de la 20.

---

## 2. Las constantes declaradas

La Fase 20 enseñó que un criterio sin sus constantes lo decide quien monta el
banco.

| constante | valor | de dónde sale |
|---|---|---|
| `EXTENSION_DEL_NIVEL_M` | **declarada por el asset**, publicada por el criterio | El umbral de `R1` es **relativo**: 1e-5 × extensión (el v2 dijo 1e-6 antes de medir; ver `R1`). Absoluto sobre float32 da ×1,01 de margen a 1.000 m y **suspende con la implementación correcta a 5.000** |
| `TOLERANCIA_NORMAL_RAD` | **1e-3** | El defecto `M` vs `M⁻ᵀ` produce hasta 86,72°; 1e-3 rad deja el ruido de float32 fuera con margen |
| `MATERIALES_DEL_NIVEL` | **5** | Con el camino nuevo caben ~128; con el viejo, 5 ya cuesta el 59 % del presupuesto. Es el número que se recorta si hay que recortar |
| `MAX_SIZE_CLASSES` | **4**, heredada | Un nivel de artista la agota. El 71 declara política de reescalado a clase común |
| `SUBMALLAS_DEL_BANCO` | **16** | Es donde el camino viejo cruza el presupuesto (1,421 ms). El banco mide ahí a propósito |
| `PASADAS_DE_GEOMETRIA` | **5** (escena + 4 cascadas) | `draw_geometry` se llama una vez por cascada; medir una sola pasada esconde el multiplicador |
| `RENDER_CPU_MS` | **1,5** | Constitución §4 |

---

## 3. Lo que hay hoy, corregido por el panel

| pieza | estado real | comprobado |
|---|---|---|
| `import_glb` | ignora `scenes`/`nodes` → **96 de 96 vértices mal**, caja 126,1× | panel §2.1 |
| Materiales de glTF | 0 % importado; **3 de 11 campos** tendrían destino | §2.6 |
| `MeshAsset.submeshes` | **campo muerto**, cero consumidores | §1 |
| `MaterialTable` | admite `add(None)` y pinta **blanco**; sin campo para color base | §1 |
| `InstancedMeshFeature` | malla grande **sí**; material **por instancia** | §1, §3.1 |
| `TerrainFeature` | **dibuja sin instanciar**, un draw por chunk: es la plantilla | §1 |
| `draw_indexed` de la RHI | sin `first_index`; `wgpu-py` **sí** lo tiene y **funciona en este adaptador** | §3.3 |
| `write_buffer` | **~10,5 µs, da igual el tamaño** | §3.2 |
| Los dos `.glb` del repositorio | **no tienen `nodes` ni `scenes`** | §2.3 |
| `DynamicMesh` | rechaza escala; **un espejo puro pasa como rígido** | §2.4 |

---

## 4. La forma

### 4.1 El 70: aplanar en el cocinado

**Confirmado por el panel, y no por gusto**: `CollisionMesh.__init__` no acepta
transformada, así que la geometría estática tiene que estar en mundo. Aplanar «en
el runtime» no evita la aritmética: la duplica, una vez para colisión y otra para
render — que es el modo de fallo que `R5` existe para impedir.

Lo que el aplanado incluye, todo con su número en el acta:

1. **Invertir el orden de los índices cuando `det(M) < 0`.** Sin esto, 4 de 4
   nodos espejo clasifican al revés y **los recuentos por clase no cambian**.
2. **Normales por `M⁻ᵀ`**, con guarda para matriz singular (escala 0 en un eje).
3. **Recorrido con pila explícita** y detección de ciclo/DAG: el recursivo revienta
   a 1.000 nodos.
4. **`matrix` manda sobre TRS**, o 1.004 unidades de diferencia.
5. **Política de escena declarada, con respaldo**: sin `scenes`, el comportamiento
   de hoy. Los dos `.glb` del repositorio no las tienen y hay tres consumidores.
6. **Mallas huérfanas fuera**: hoy entran como geometría fantasma en la colisión.
7. **El nodo dinámico se descompone en rígida × escala**, y la escala se hornea en
   los vértices locales. `DynamicMesh` rechaza la escala, y una plataforma
   autorada la lleva casi siempre.
8. **El nodo se marca con `extras`** —`{"motor": {"dynamic": true}}`— y, como
   respaldo, por prefijo del nombre. Que Blender lo exporte es **hipótesis
   declarada**: no se ha visto.

**Y el aplanado multiplica la geometría** —×25 con 300 nodos, ×266 con 8.000—.
Para el nivel del slice es irrelevante y se dice; la salida de emergencia
—agrupar nodos que reusan malla como instancias del 66— queda **nombrada**.

### 4.2 El 71: el color base llega hasta el shader

`MaterialTable` guarda `(clase|capa)` y `(metallic, roughness, declarado, pad)`.
El `pad` es **un** float y `baseColorFactor` son **cuatro**: no caben. Las dos
rutas son ensanchar el buffer PBR o añadir uno nuevo; **el panel decide en la
implementación, midiendo**, y el diseño declara que **el 72 paga el WGSL**.

Sin esto, `R3` no puede arbitrar: los materiales salen blancos y lo que distingue
los colores del framebuffer es **la iluminación**, no los materiales — medido, con
tres materiales blancos salen cinco colores.

Más: **política de clases de tamaño** (reescalado a clase común, con el 3,94× de
memoria que el propio módulo documenta como el motivo de no subir todo), y
**rechazo de `image/jpeg` por mimeType** con un mensaje que diga qué hacer, en vez
de caer en la rama de TGA.

### 4.3 El 72: por submalla, con la enmienda

**La plantilla es `TerrainFeature`**, no `InstancedMeshFeature`: un draw por
trozo, sin instanciación, con el uniforme escrito una vez.

Con `first_index` y `first_instance`, el nivel se dibuja con **un buffer de
vértices, uno de índices y uno de instancias escrito una sola vez**, y K draws con
su rango. Medido: **1,9 µs por submalla contra 15**, entre ×7,1 y ×8,5, y **cero
`write_buffer` por frame** — que es de donde salía el coste, porque una llamada
cuesta ~10,5 µs escriba 4 bytes o 12.

**El camino de dibujo se comparte con las sombras.** `draw_geometry` es «la única
definición» a propósito: una versión por submalla que no lo sea deja la sombra
proyectada desde una geometría distinta de la dibujada. Es un fallo mudo y sus
docstrings existen para impedirlo.

### 4.4 El 73: la cámara

`FollowCamera` sigue en L3 devolviendo puntos. Quien compone la matriz es el juego
o `engine.render`; `engine.camera` **no puede importar render** sin arrastrar la
RHI, y eso está atado por `test_layering` desde la Fase 20.

---

## 5. Los criterios

Reglas normativas, heredadas de la Fase 20 y **incumplidas las cuatro por el v1**:
todo sabotaje se ejecuta antes de escribirlo y se publica cuánto separó; ningún
observable lo escribe el banco ni el asset; ninguna referencia comparte código con
lo que juzga; y el banco visita el régimen del defecto.

`R1` — **El grafo coloca la geometría donde dice la escena.**
El `.glb` trae **tres niveles de anidamiento con escala no uniforme en al menos un
nodo**, una malla usada por **dos** nodos, otra por **ninguno**, y **un nodo con
`scale=(−1,1,1)`**. La referencia lee el JSON con `json.loads` y **no importa nada
de `engine.assets`** — ni `parse_glb`, ni `read_accessor`, ni un helper de TRS.
*Falla si*: (a) la desviación de posición supera **1e-5 × la extensión declarada
del nivel** —relativa, no absoluta; el v2 escribió 1e-6 **antes de medir el suelo**,
y medido resultó dejar la puerta a solo ×32 del ruido intrínseco de guardar
vértices en float32 contra una referencia en float64. A 1e-5 hay **×322 sobre el
ruido y ×108.000 bajo el defecto**, que es lo que se le pide a una puerta—; (b) la desviación angular de una **normal**
supera `TOLERANCIA_NORMAL_RAD` contra la referencia `M⁻ᵀ`; (c) **la coherencia
entre la normal geométrica y la del vértice** no es positiva en todos los
triángulos; (d) el conjunto de instancias no coincide.
*Sabotajes, los cuatro ejecutados*: ignorar la transformada del padre (**29,955 m**
contra un suelo de 7,1e-06); transformar la normal con `M` (`ny` de −0,999945 a
**−0,689296**); **no invertir el winding con `det < 0`** (**12 de 96** triángulos
con la normal opuesta, mientras los recuentos por clase **no se mueven**);
recorrer `meshes` en vez de `scenes`.
*Publica*: la extensión del nivel, el margen puerta/desviación, nodos, instancias
emitidas y huérfanas descartadas.

`R2` — **Cada submalla se dibuja con su material.**
El `.glb` trae **cuatro o más primitivas y tres materiales, con dos primitivas
compartiendo material**.
*Falla si*: (a) dos submallas con materiales distintos comparten slot; **(b) dos
submallas con el mismo material tienen slots distintos** —sin esta dirección el
mapeo identidad pasa sin leer nada, medido—; (c) el `baseColorFactor` de cada
material no aparece **en el buffer que el shader lee**, comparado contra el JSON
con tolerancia 1/255.
*Sabotajes ejecutados*: todo al slot 0; **el mapeo identidad**; `baseColorFactor`
ignorado.

`R3` — **El nivel se ve, y se ve lo que es.**
Se lee el **buffer de profundidad**, no el de color: con `clear_value` de alpha
1,0 —todos los del repositorio— «píxeles no nulos» vale 100 % dibuje lo que
dibuje.
*Falla si*: (a) la cobertura de profundidad cae por debajo del umbral, **fijado
después de medir las dos ramas sobre el nivel real y dentro de la banda que las
separa**, con el margen a los dos lados publicado; (b) el histograma de
profundidad tiene menos de N modas; (c) con los materiales forzados a albedo
idéntico, el framebuffer **no cambia** al restaurar los reales.
*Controles*: cámara al cielo → cobertura 0; **y una escena de un solo triángulo
gigante donde está el nivel, que tiene que SUSPENDER** — sin ese segundo control,
un triángulo pasa con 100 % de cobertura y 0 % al cielo, medido.

`R4` — **La cámara apunta a donde dice.**
Se proyecta **el cuerpo**, no `camera.target`: proyectar el target es una
identidad, y con la cámara correcta da 3,31e-04 px mientras el acortado
desactivado da 1,59e-04 y **pasa**.
*Falla si*: (a) el cuerpo proyectado sale de una caja declarada alrededor del
centro; (b) `shortened_frames` vale 0 en un recorrido que pasa tras una pared;
(c) un test **segmento-triángulo independiente**, sin usar el `raycast` que la
cámara usa, encuentra el segmento cortado.
*Sabotajes*: `grid=None` (**350,54 → 166,66 px**, y 371 → 0 frames acortados);
`yaw` congelado; e invertir `look_to` **comprobando que el resultado no es NaN
antes de compararlo**, porque `NaN > umbral` es `False` y pasaría.
**El sabotaje del `up` mundial se retira**: `FollowCamera.up` **es** el `up`
mundial, bit a bit, y no separa.

`R5` — **La malla que se ve y la malla contra la que se choca son la misma.**
Sobre los objetos que **el slice construye**, no un par que el banco fabrica.
*Falla si*: (a) `CollisionMesh.count + degenerate_dropped ≠` triángulos del
`MeshData` —así un degenerado del asset no suspende un pipeline correcto, que hoy
da 19 contra 20—; (b) el **multiconjunto de triángulos orientados** difiere:
`(v0,v1,v2)` en orden. Sin la orientación, el winding invertido pasa y la
clasificación se da la vuelta (**6 suelos pasan a 14**); (c) el `MeshAsset` de la
colisión no es el mismo objeto que el del render.
*Sabotaje*: invertir el winding en el camino de render.

`R6` — **El render del nivel cabe en el presupuesto.**
Cociente contra el suelo fijo **y** absoluto del §4, con **cuatro arreglos** sobre
el banco de `S6`, los cuatro medidos como rotos:
1. **La deriva se acota por los dos lados** (0,90 ≤ deriva ≤ 1,10). Hoy solo hay
   techo, y una medida de 0,90 ms sale ROJA con el suelo a 0,70.
2. **El suelo se caracteriza en el régimen de `R6`**, con la GPU dibujando.
3. **`CONSULTA_MS` se rederiva o se retira** antes de heredarse.
4. **El número de llamadas RHI lleva su puerta, y no basta**: con K=64 son 462
   llamadas —«centenares», cumple el ADR-0003— y **6 ms**. Se publican
   **milisegundos por pasada de geometría y número de pasadas**.
*Y se escribe qué pasa si sale SIN VEREDICTO*: en la Fase 20 salió y la fase se
cerró igual. O bloquea, o no es una puerta.
*Se mide a `SUBMALLAS_DEL_BANCO` y con `PASADAS_DE_GEOMETRIA`.*

`R7` — **El slice se ve y se juega.** Sus cinco observables, en el §6.

`R8` — **Las fronteras siguen cerradas, y el meta-guardián entra.**
Son **9** paquetes sin entrada, y `engine.assets` —donde viven el 70 y el 71— es
uno de ellos.
*Falla si*: un paquete de `engine` no tiene comprobación de capas.
*Sabotaje*: **añadir un paquete vacío a `src/engine/` y comprobar que la batería
se pone roja.** Sin ese sabotaje es una lista de excepciones que crece.

---

## 6. Los cinco observables de `R7`

Cada uno con su versión mal escrita al lado, porque en la Fase 20 tres de siete
medían lo que el guion había puesto.

| # | el **mal** | el **honesto** | vale cero si… |
|---|---|---|---|
| 70 | «nodos aplanados» — lo escribe el **asset** | **`desplazamiento_maximo_por_nodo_m`** y la **extensión de la caja del nivel** | el aplanado está muerto → **0,0 m** y la caja colapsa |
| 71 | «materiales del `.glb`» o «slots creados» — el mapeo identidad los produce sin leer nada | **`colores_base_distintos_en_la_tabla`**, leídos **del buffer que el shader lee** | el 71 está muerto → **0 colores** |
| 72 | «draws emitidos» o «bytes subidos» — valen 1 y >0 dibuje lo que dibuje | **`fraccion_de_profundidad_escrita`** y **modas del histograma de profundidad** | nada subido → **0,0**; un triángulo → 1 moda |
| 73 | `frames`, o `shortened_frames` que la cámara calcula con el mismo `raycast` que usa | **`frames_con_el_cuerpo_en_pantalla`**, **`desviacion_maxima_del_cuerpo_px`** y **`frames_con_el_segmento_cortado`** medido aparte | la cámara desconectada → **0** |
| 74 | `frames` corridos, o triángulos de un nivel escrito en Python | **`triangulos_del_nivel_procedentes_del_glb`**, más `metros_recorridos` y `relieve_recorrido_m` | nivel procedimental → **0** |

El 74 es el slice, así que su observable tiene que ser una propiedad que **ninguno
de los otros cuatro produzca** — y `triangulos_del_nivel_procedentes_del_glb` lo
es.

---

## 7. El orden

1. **La enmienda a la RHI**, primero y sola: son decenas de líneas, su test y su
   validación. Todo lo demás del 72 se apoya en ella.
2. **70, el grafo**, con `R1` y su referencia en `json.loads` escrita antes.
3. **El `.glb` de prueba**, que va con el 70: 250–350 líneas, sin dependencias
   nuevas, y el repositorio ya trae la mitad en `examples/visor_glb.py`.
4. **71, los materiales**, con `R2` y el WGSL.
5. **72, dibujar**, con `R3` y sus dos controles.
6. **`R6` medido pronto**, al terminar el 72.
7. **73, la cámara**, con `R4`.
8. **74, el slice**, que crece desde el paso 5.
9. **`R8` y el meta-guardián**, en cualquier momento.

---

## 8. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **La enmienda a L0 rompe algo** | Va primero y sola, con su test. Un offset mal puesto **cuelga el driver**: la validación es parte del entregable |
| **El presupuesto no da ni con la enmienda** | `R6` medido al terminar el 72 (§7.6). Si no cabe, se declara y **no se abre ninguna escalada dentro de esta fase** |
| **`R6` sale SIN VEREDICTO como `S6`** | Está escrito en el criterio qué pasa entonces. La máquina dispersa 1,789 hoy y `R6` mide **con la GPU dibujando**, donde el §4.4 midió ×4,2 |
| **El umbral de `R3` se fija mal** | Se fija **después** de medir las dos ramas sobre el nivel real y dentro de la banda, con el margen a los dos lados publicado. El nivel de prueba del panel era inventado y su banda no se hereda |
| **El WGSL del color base toca más de lo previsto** | Es la parte del 71 con menos base: hay dos rutas y ninguna medida. Se mide antes de elegir |
| **Blender no exporta `extras`** | Hipótesis declarada. Respaldo por prefijo de nombre, y se aceptan los dos |
| **La tentación de arreglar la cámara o la cápsula** | El §1 las deja fuera por nombre |
| **La máquina** | Todo cociente pareado; los absolutos, cota indicativa. El panel no consiguió máquina fría en **4 de 7** corridas |

---

## 9. Capacidad, y la línea de corte corregida

La Fase 20 estimó 14.700–19.000 y salieron ~6.100: se pasó ×2,5. Aquí, por
comparación y declarado como tal:

- **Enmienda RHI**: decenas de líneas más su test.
- **70**: el núcleo son ~110 líneas medidas por el panel; con el estilo de este
  repositorio, **250–400**. Más el `.glb` de prueba, **250–350**.
- **71**: el mapeo es corto; el WGSL y la política de clases, no. **300–500**.
- **72**: el grande. **400–700**.
- **73 y 74**: **200–400** entre los dos.

**Producción 1.400–2.400 líneas; total 3.000–5.000.**

**La línea de corte del v1 era falsa.** Recortar el 71 no salva el hito: el nivel
se ve blanco entero y `R3` deja de arbitrar, porque su brazo de materiales pierde
el sujeto. El corte de verdad es **`MATERIALES_DEL_NIVEL`**, que se puede bajar de
5 a 2 sin tocar ningún subsistema ni ningún criterio. Después, y solo después,
cae el **73** —cámara fija en el slice—, y entonces `R4` **se declara caído con
él**, no se deja en la lista.

**Nunca los criterios, nunca el slice, y nunca la enmienda a la RHI**, que es de
lo que depende que el presupuesto se cumpla.

---

## 10. Las reglas que esta fase ya no puede volver a incumplir

El v1 las escribió en su §8 y las incumplió las cuatro en su §4. Aquí van con lo
que costó cada una:

1. **Un sabotaje se ejecuta antes de escribirlo.** El del `up` mundial era un
   **no-op bit a bit**.
2. **Un observable que escribe el banco o el asset no observa el motor.** «Nodos
   aplanados» sigue valiendo N con el aplanado muerto.
3. **Una referencia que comparte código con lo juzgado no es una referencia.** «Sin
   usar el importador» no prohibía reusar su helper de TRS.
4. **Un banco que no visita el régimen del defecto pasa en verde.** El asset de
   `R1` —rotación y traslación— era **justo** el régimen donde `M⁻ᵀ = M`.
5. **Una puerta absoluta sobre una magnitud que escala con el mundo es un suelo de
   ruido.** 1e-4 da ×1,01 de margen a 1.000 m.
6. **Una reutilización se comprueba leyendo el código antes de escribirla.** Tres
   de las del v1 eran falsas, y van seis en dos fases.
