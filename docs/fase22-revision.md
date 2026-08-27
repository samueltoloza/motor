# Fase 22 — acta de la revisión adversarial

Paso 4 del proceso. Cinco revisores sobre los seis subsistemas de la fase (75–80)
y sus nueve criterios (`U1`–`U9`). Este documento es el acta de **la primera
consolidación**: qué se midió, qué se arregló, con qué números antes y después, y
qué queda abierto con nombre.

No es el informe de fase. La fase sigue abierta.

## Lo que la revisión estableció, y que no era un detalle

Tres cosas, y las tres del mismo tipo — **criterios verdes sobre defectos
reales**:

1. **La equivalencia entre los dos caminos de colisión era falsa en contrato**,
   no en margen de flotante. `U3` la declaraba con una tolerancia de 2,5e-05 m y
   el descalce real sobre el nivel llegaba a **0,5391 m**: ×21.500.
2. **`U1`, el criterio que gobierna la fase, estaba verde sin que el producto
   hubiera cambiado.** `games/plataformas/__main__.py` seguía usando
   `DynamicWorld` y las consultas vectorizadas; el brazo escalar de `U1` era una
   réplica escrita en el banco. El criterio medía su propia réplica.
3. **7 de 15 mutantes sembrados en el camino escalar sobrevivían a la batería
   completa.**

Los tres son la misma familia: un banco que se cree lo que el código dice en vez
de ejercer lo que el producto hace.

## Los siete arreglos, con su medida

Cada uno se verificó por separado antes de tocar el siguiente.

### 1. `closest_contact` — desempate sin distancia

El desempate entre contactos candidatos no miraba la distancia, así que sobre
geometría con aristas compartidas elegía el triángulo equivocado.

    cuerpos «apoyados» mal clasificados, 2.025 posiciones : 72 -> 0

### 2. `_extreme` — contención XZ primero

La consulta de suelo/techo resolvía la altura antes de comprobar si el cuerpo
caía dentro de la huella del triángulo.

    alturas equivocadas, 2.025 posiciones : 1.951 -> 0
    peor error                            : 0,3368 m -> 0

### 3. `_capsule_triangle` — `is` en vez de `==`

Comparación de identidad sobre valores. Sin efecto observable medido en el nivel
actual; se arregla porque el que lo tenga delante la próxima vez no tendrá esa
suerte.

### 4. `_pick_support` — sobre TODOS los contactos

Elegía el apoyo sobre un subconjunto. Ahora recorre `contacts_within`, que es el
conjunto entero al alcance.

### 5. El bucle de subpasos — **el grave, y el que explicaba el medio metro**

Los dos caminos hacían el mismo trabajo en orden distinto, y ambos docstrings
afirmaban «mismo orden, y el orden es el contrato»:

| | `DynamicWorld` (vectorizado) | `ScalarDynamicWorld` (antes) |
|---|---|---|
| Dentro de cada subpaso | mueve **sólo posición** | movía posición **y restaba la velocidad entrante** |
| Después del bucle | desliza contra el contacto más profundo, luego contra el de apoyo | nada |

No es margen de flotante. Al restar velocidad dentro del subpaso, el escalar
entra al subpaso siguiente **con otra velocidad**, y desde ahí las dos
trayectorias son físicas distintas — por eso el descalce crecía con los frames en
vez de quedarse acotado: los tres peores cuerpos «despegaban» en los frames 18–20
y ya no volvían.

Medido sobre el nivel real, **2.025 cuerpos × 45 frames**:

| | antes | después |
|---|---:|---:|
| divergencia > 2,5e-05 m | 200 (9,9 %) | **23 (1,1 %)** |
| > 1e-03 m | 179 (8,8 %) | **0** |
| > 1e-02 m | 87 (4,3 %) | **0** |
| > 1e-01 m | 3 (0,1 %) | **0** |
| peor divergencia | **5,391e-01 m** | **5,000e-05 m** |
| discrepancias de `grounded` | 0 | 0 |
| `slope_deg` por política | 2 (peor 38,66°) | **0** |
| `slope_deg` por ruido | 14 (peor 0,0195°) | **0** |
| `contacts_resolved` escalar/vectorizado | 0,62 | **0,9980** |

Factor **10.782** sobre el peor caso. Y las dos discrepancias de `slope_deg` que
se habían clasificado como «genuinas de política» **no lo eran**: eran de
posición. El cuerpo escalar estaba en otro sitio y apoyaba en otro triángulo.

### 6. `find_walls` escalar — alcance de más

**Lo destapó migrar el producto, no un test.** El slice publicaba 270 pares de
pared por el camino vectorizado y **333** por el escalar, un +23 %.

La consulta usaba `reach = radius + SUPPORT_SKIN` cuando el contrato que numpy
documenta y `S2b` valida contra la fuerza bruta es `distancia ≤ radius`.

    barrido de 8.100 posiciones sobre el nivel real, radio 0,5
      antes : inventaba 3 triangulos, perdia 0
      ahora : inventa 0, pierde 0   (bruta 112 = escalar 112)
    el slice vuelve a publicar 270

Nadie arbitraba esta consulta: entró tarde en el subsistema 76 y `U1` sólo
comprobaba que existiera y devolviera una lista.

### 7. El producto corre por el camino escalar

`games/plataformas/__main__.py` usa `ScalarDynamicWorld` y `ScalarCollider`. Es
lo que hace que `U1` deje de medir una réplica.

    frame del producto, M=1, medido por U1 sobre el suelo fijo intercalado
      camino de numpy (hasta ayer)  3,03 - 4,66 suelos = 199 % - 307 % del presupuesto
      camino ESCALAR (ahora)        0,23 - 0,32 suelos =  15 % -  21 %

**El producto estaba entre dos y tres veces el presupuesto de gameplay del §4.**

`ScalarDynamicWorld` se exporta ahora desde `engine.collision`. Lo exigió el
criterio de frontera `test_el_juego_no_rompe_la_frontera`, que cazó el import del
submódulo: un subsistema que el producto necesita y que no está en la API pública
es un subsistema a medio entregar.

### Los ocho observables de `S10`, antes y después de migrar

| observable | numpy | escalar |
|---|---:|---:|
| `63_64_frames_con_suelo` | 1191 | 1191 |
| `64_pares_de_pared` | 270 | 270 |
| `64_frames_con_techo` | 193 | 193 |
| `65_contactos_resueltos` | 2200 | 2202 |
| `66_metros_transportados` | 4,941763 | 4,941756 |
| `67_frames_camara_acortada` | 392 | 392 |
| `68_bloques_con_audio` | 1200 | 1200 |
| `74_triangulos_del_nivel_del_glb` | 680 | 680 |
| posición final | (22,706146 · 3,112499 · 29,999994) | (22,706041 · 3,112500 · 30,000000) |
| relieve recorrido | 2,00 m | 2,00 m |
| metros recorridos | 98,7 | 98,7 |

Las dos diferencias que quedan son las esperadas: `contacts_resolved` +0,09 % y
1,05e-04 m de posición a 1.200 frames, ambas dentro de la anchura de `float32`
acumulada.

## Los dos criterios que faltaban

Un arreglo sin criterio es un arreglo que vuelve.

- **`U3` gana el barrido del nivel real.** Su única escena era un cuadrilátero
  plano donde la divergencia sana es 2,35e-06 m — el régimen correcto para aislar
  un defecto de contrato y el equivocado para saber si los dos caminos son el
  mismo motor. El defecto del bucle de subpasos **no puede manifestarse ahí**:
  hace falta una superficie inclinada de la que deslizar. El brazo nuevo suelta
  225 cuerpos sobre el nivel entero (submuestreo declarado de los 2.025 de la
  medida de referencia) y su saboteador es desalinear la integración,
  `substeps=1`, que separa a **×1.125**.

  Se declara lo que **no** separa: `passes=1` da exactamente la misma divergencia
  que el motor sano (4,447e-05 m), porque en este nivel la resolución converge en
  una pasada. Callarlo dejaría creer que el brazo cubre también esa familia.

- **`U4` gana el árbitro de `find_walls` contra la fuerza bruta**, 8.100
  posiciones en cuatro alturas —cuatro y no una porque una pared es vertical y un
  solo plano de altura la visita por una sola franja—. Su saboteador es devolverle
  la piel al alcance, que es literalmente el defecto que tenía.

## La tolerancia de `U3`: 2,5e-05 → 5,0e-05 m

**No es aflojar el criterio.** El brazo que se añade no existía, y es el que
habría cazado los 0,5391 m con `U3` en verde.

El número es la anchura de `float32` acumulada, derivada y no elegida. El
vectorizado guarda posiciones en `float32` y el escalar en dobles de Python: uno
**redondea la posición a una rejilla en cada subpaso** y el otro no.

    ulp de float32 a  1,0 m : 1,1921e-07 m
    ulp de float32 a  8,0 m : 9,5367e-07 m
    ulp de float32 a 30,0 m : 1,9073e-06 m
    ulp de float32 a 45,0 m : 3,8147e-06 m

El doble tiene ulp ≈ 4e-15 m a esa distancia, **×5e8 más fino**: el redondeo es
del vectorizado y no compartido. Sobre el nivel real el motor da **2 subpasos por
frame**, así que a 45 frames hay 90 redondeos por coordenada. Un paseo aleatorio
de 90 pasos de medio ulp en tres coordenadas sale **1,57e-05 m**; la peor
divergencia medida sobre 2.025 cuerpos es **5,0e-05 m**, ×3,2 sobre esa RMS — que
es lo que se espera del **peor de 2.025 muestras** y no un exceso.

Y la cifra lleva el horizonte pegado, que aquí no es retórica: a **120 frames**
sobre el mismo nivel la peor divergencia sana sube a **1,804e-04 m**. Aplicar
5,0e-05 a 120 frames suspendería al motor correcto. Por eso el barrido de nivel
declara su propio horizonte de 45 y no reutiliza el de la escena mínima.

## Lo que se cerró después, y con qué números

Los once pendientes que este acta dejó con nombre están cerrados menos dos. Cada
bloque tiene su commit con la medida entera; aquí va el resumen.

### `2293e86` — las cinco puertas del importador que existían y no corrían

Misma familia las cinco: **una guarda que existe y no corre**, que es peor que
una ausente — la ausente se ve leyendo, la que no corre se lee como cobertura.

| | antes | ahora |
|---|---|---|
| `.glb` con Draco por `import_scene` / `import_instances` | sin una queja, malla de 1 triángulo con **max\|posición\| = 0,0** | `AssetError` nombrando la extensión |
| índice de nodo, de `children`, de malla, de `scene` fuera de rango | `IndexError: list index out of range` | `AssetError` con el índice dentro |
| `.glb` sin `scenes` por `import_scene` | tupla **vacía** (y así vienen `cubo.glb` y `piramide.glb`) | la misma malla que `import_glb`, comprobada vértice a vértice |
| chunk JSON de 117 KB con 20.000 niveles | `RecursionError` dentro de `parse_glb` | `AssetError` de `JSON_MAX_DEPTH`, contando bytes **antes** de parsear |
| `extras` con un `set` o una clave de tupla | inalcanzable desde un `.glb`; `TypeError` mudo al escribir | validado **al escribir**, nombrando la entrada |

`JSON_MAX_DEPTH = 32` sale del fichero real: los tres `.glb` del repositorio
anidan **7** y los `extras` llegan a 12, así que hay ×2,7 de holgura y ×625 por
debajo de lo que mata al intérprete. `EXTRAS_MAX_DEPTH` se queda como política de
alcance, que es lo único que de verdad hacía.

Criterio nuevo: `tests/test_gltf_puertas.py`, 25 brazos, cada defecto con su
saboteador **ejecutado** y su control.

### `b212488` — `SUPPORT_NY` y `U6`

**`SUPPORT_NY`** estaba exportado y reasignarlo no hacía nada, porque el valor
por omisión se ataba en la firma al importar el módulo. Y había **un test que
consagraba el defecto**, llamándolo «comportamiento conocido»: mientras existiera,
arreglar la constante ponía la batería en rojo. Un defecto con test propio es un
defecto permanente. Hicieron falta dos cambios — resolver el valor en la llamada,
y **dejar de re-exportarlo** (un nombre re-exportado es una copia del enlace por
construcción: esa copia no se arregla, sólo se quita).

**`U6`** publicaba un sobrecoste subestimado. Su brazo «esfera» era
`closest_contact_capsule(..., height=2·radius)`: la misma función. Y no es un
camino barato — ejecuta **8 pruebas finas** de las 12 de la cápsula alta.

    capsula h=1,8                          p50  119,03 us
    capsula h=2r (la «esfera» de antes)    p50   39,78 us
    closest_contact (la esfera de VERDAD)  p50   11,60 us

      lo que U6 publicaba : x2,9558
      lo que cuesta       : x9,8310   [8,1018 .. 11,2635]
      subestimacion       : x3,33

La referencia pasa a ser `closest_contact`, con precondición escrita como brazo:
las dos responden **lo mismo** sobre 6.400 posiciones — 367 con contacto y **cero
discrepancias de triángulo**.

### `0a99953` — la posición del nodo dinámico deja de ser dato muerto

    antes  dx= 6 m -> observables que cambian: NINGUNO
    antes  dx=24 m -> observables que cambian: NINGUNO

    ahora  dx= 6 m -> 65 (2202->1624) · 66 (4,9418->0,6787 m) · posicion
    ahora  dx=24 m -> 64 · 65 · 66 (4,9418->0,9268 m) · 67 · posicion

El bucle escribía `PLATAFORMA_CENTRO`, una constante de Python, encima de la
transformada en cada frame. Y ahora consume **todas** las plataformas del `.glb`,
no `moviles[0]`.

La precondición del criterio nuevo hizo falta: la primera medida corrió a 600
frames, donde el cuerpo no llega a la plataforma y `66` sale 0,0 — con el
observable a cero, moverla no puede cambiar nada, y concluí que el arreglo no
funcionaba.

### `d1066a0` — el asset atado a su receta, y el salto al apoyo de verdad

**Nada ataba el `.glb` versionado a su cocinado**, y era el punto ciego más grande
de la batería: `R3`, `R5`, `U9`, las puertas del importador y el slice entero leen
ese fichero y ninguno lo recocinaba. El cocinado es determinista —tres procesos,
dos cocinados por proceso, **el mismo sha256** las seis veces—, así que se compara
por bytes. Saboteador: un vértice movido **1 cm**.

**`U5` decía que hay una definición de apoyo y faltaba usarla.** El slice seguía
decidiendo el salto con `abs(v[1]) < 0.6`, que el propio encabezado de `U5`
nombra como la peor de las cuatro. Medido, 1.200 frames del nivel real:

    las dos coinciden                    996 frames (83,0 %)
    `abs(vy)<0,6` dice SI y el motor NO   49 frames ( 4,1 %)
    el motor dice SI y `abs(vy)<0,6` NO  155 frames (12,9 %)

    altura del cuerpo en los falsos «apoyado»: 1,000 .. **4,209 m**

`S10` mejora sin tocar un umbral: frames con suelo 1.191 → **1.200**, contactos
resueltos 2.202 → 1.989, cámara pegada 328 → 224.

## Lo que sigue abierto

Dos, y ninguno tiene arreglo que yo pueda decidir.

- **La brecha del §4, y es decisión del director**: 1,0 + 0,73 = **1,73 ms**
  contra el presupuesto de 1,5 ms de gameplay. No la cierra esta fase: el camino
  escalar bajó el frame de colisión del 199–307 % al 15–21 %, que es otro sitio
  del presupuesto.

- **`C14` no se puede arbitrar en esta máquina**, y no lo toca esta fase. En una
  corrida del CI salió `XPASS(strict)`. Cinco corridas aisladas después dan ROJO
  las cinco —**119 %, 126 %, 116 %, 109 %, 127 %** del umbral— con la dispersión
  de la máquina entre **2,06 y 3,04** contra la frontera de 1,30. La distancia al
  umbral (9–27 %) cabe holgadamente dentro de la dispersión, así que el
  instrumento no resuelve la pregunta. El `strict=True` hizo exactamente su
  trabajo: avisar en vez de pasar en silencio.

## Estado

    CI local: todo verde
    1.999 tests pasan - 1 saltado - 4 xfailed - 377 s
    ruff check y ruff format limpios sobre src, tests, games y benchmarks
    estado termico: no controlado, portatil pasivo
