# Fase 22 — informe: el motor que un plataformas 3D necesita

**Estado:** **CERRADA** el 2026-08-26 · seis subsistemas · **los nueve criterios arbitran** · deuda declarada abajo
**Tests:** 2.002 · `EXIT = 0` con `-Hardware` · lint y formato limpios
**Diseño:** [v2](design/fase22-v2.md) · **Panel:** [acta](design/fase22-v1-panel.md) · **v1:** [destruido, conservado](design/fase22-v1.md)
**Revisión:** [acta completa](fase22-revision.md) · **Mutantes:** `benchmarks/u10_mutantes.py`

La fase se abrió con una pregunta del director —qué le falta al motor para
reimplementar un plataformas 3D— y la respuesta no fue una lista de
características. Fue un número: **el frame del producto costaba entre el 199 % y
el 307 % del presupuesto de gameplay del §4**, y lo pagaba `DynamicWorld.step`
con la plataforma móvil, a M=1, creando arrays de un elemento.

Un motor de plataformas simula **un** cuerpo de jugador. Ése es su régimen, y era
justo el que el camino vectorizado no sirve.

Pero el resultado de fondo de esta fase tampoco es el camino escalar. Es que
**la revisión adversarial encontró tres criterios verdes sobre defectos reales**,
incluido `U1`, el que gobierna la fase: estaba en verde **midiendo una réplica
escrita en el banco** mientras el producto seguía por el camino viejo. La Fase 21
cerró con esa misma lección escrita como norma. La 22 volvió a incumplirla.

---

## 1. Qué entrega

| # | subsistema | dónde |
|---|---|---|
| **75** | `ScalarDynamicWorld` — mundo estático más plataformas, en Python puro | `engine/collision/dynamic.py` |
| **76** | Consultas escalares con radio: `find_floor`, `find_ceiling`, `find_walls` | `engine/collision/resolve.py` (`ScalarCollider`) |
| **77** | El contacto de apoyo publicado: fuente, normal, punto, distancia, pendiente | `engine/collision/dynamic.py` (`SupportContact`) |
| **78** | `extras` de nodo en el glTF, de ida y de vuelta | `engine/assets/gltf.py` |
| **79** | El nodo dinámico sale vivo del cocinado, con su malla en local | `engine/assets/gltf.py`, `games/plataformas/cocinar_nivel.py` |
| **80** | Cuerpo de cápsula: `closest_contact_capsule` | `engine/collision/resolve.py` |

Y dos piezas que la revisión obligó a añadir porque sin ellas los criterios no
podían arbitrar:

- **`ScalarDynamicWorld.source_origin`** — dónde está una fuente **según el
  motor**. No existía, así que un criterio sobre la posición de la plataforma
  sólo podía leer la cuenta que el bucle lleva en Python: el observable escrito
  por quien lo juzga.
- **`JSON_MAX_DEPTH`** — la cota de anidamiento del chunk JSON, comprobada
  **antes** de parsear.

## 2. El número que abre y cierra la fase

`U1` mide el frame real del producto —`step` con la plataforma móvil más las
**tres** consultas, M=1— contra el presupuesto de gameplay del §4, en unidades
del suelo fijo intercalado:

    camino de numpy (el de la Fase 21)   3,15 - 4,66 suelos = 208 % - 307 %
    camino ESCALAR (el de esta fase)     0,24 - 0,32 suelos =  16 % -  21 %

    puerta: 1,5179 suelos (los 1,5 ms del §4)
    ganancia: entre x13,1 y x14,7 segun el estado termico

**Ningún absoluto en milisegundos**, y no por ceremonia: durante el panel la
dispersión intrínseca de esta máquina salió **2,04** contra una frontera de 1,30.

El sabotaje de `U1` no hay que inventarlo: es literalmente el frame que el
producto pagaba antes de esta fase.

## 3. Los nueve criterios: qué arbitra cada uno

| | qué pregunta | qué lo separa |
|---|---|---|
| `U1` | ¿vuelve el frame del producto al presupuesto? | el camino de numpy, a 208–307 % |
| `U2` | ¿el camino escalar toca numpy? | una trampa que lanza en cualquier acceso a `np` |
| `U3` | ¿los dos caminos de colisión son el mismo motor? | desalinear los subpasos (×1.125) y no consumir el delta (1,0 m) |
| `U4` | ¿las consultas responden en el borde y no inventan paredes? | la consulta de punto, y devolverle la piel al alcance |
| `U5` | ¿hay **una** definición de apoyo y la usa el producto? | la normal del triángulo (17,5°) y `abs(vy)<0,6` (4,2 m en el aire) |
| `U6` | ¿cuánto cuesta la cápsula sobre la esfera? | publica ×9,83 con su covariable; la referencia mala subestima ×3,33 |
| `U7` | ¿la cápsula ve lo que la esfera no ve? | quitar la prueba de cruce (0,40 m) y el casquete |
| `U8` | ¿llega la semántica del nodo del fichero al consumidor? | perder los `extras` de los hijos, devolver siempre el mismo tipo |
| `U9` | ¿sale el nodo dinámico vivo del cocinado, y su posición es dato vivo? | geometría fantasma (32 triángulos) y cablear la posición (24 m) |

Más tres criterios que la revisión obligó a escribir y que no estaban en el
diseño: el árbitro de `find_walls` contra la fuerza bruta, las cinco puertas del
importador (`tests/test_gltf_puertas.py`, 25 brazos) y el asset atado a su receta
(`tests/test_asset_cocinado.py`).

## 4. La revisión adversarial: lo que estableció

El acta completa está en [`fase22-revision.md`](fase22-revision.md). Tres cosas,
y las tres del mismo tipo:

1. **La equivalencia entre los dos caminos era falsa en contrato**, no en margen
   de flotante. `U3` la declaraba con 2,5e-05 m de tolerancia y el descalce real
   llegaba a **0,5391 m**: ×21.500.
2. **`U1` estaba verde sin que el producto hubiera cambiado.**
3. **7 de 15 mutantes sembrados sobrevivían a la batería completa.**

### 4.1 El bucle de subpasos: medio metro con los dos docstrings jurando lo mismo

Los dos caminos hacían el mismo trabajo en orden distinto, y los dos afirmaban
«mismo orden, y el orden es el contrato»: el escalar restaba la velocidad
entrante **dentro** de cada subpaso, el vectorizado sólo después del bucle. No es
margen de flotante — el escalar entra al subpaso siguiente con otra velocidad, y
desde ahí son físicas distintas. Por eso el descalce crecía con los frames.

Medido sobre el nivel real, **2.025 cuerpos × 45 frames**:

| | antes | después |
|---|---:|---:|
| divergencia > 1e-03 m | 179 (8,8 %) | **0** |
| peor divergencia | **5,391e-01 m** | **5,000e-05 m** |
| `slope_deg` por política | 2 (peor 38,66°) | **0** |
| `contacts_resolved` escalar/vectorizado | 0,62 | **0,9980** |

Factor **10.782**. Y las dos discrepancias de `slope_deg` que yo había
clasificado como «genuinas de política» **no lo eran**: eran de posición.

### 4.2 Migrar el producto destapó lo que ningún test veía

`find_walls` escalar alcanzaba `radius + SUPPORT_SKIN` cuando el contrato es
`distancia ≤ radius`. El slice publicaba **333 pares de pared en vez de 270**.
Nadie arbitraba esa consulta: entró tarde en el subsistema 76 y `U1` sólo
comprobaba que existiera y devolviera una lista.

Y el criterio de frontera del proyecto rechazó el import: `ScalarDynamicWorld` no
estaba en `engine.collision`. Un subsistema que el producto necesita y que no
está en la API pública está a medio entregar.

### 4.3 Cinco guardas del importador que existían y no corrían

Peor que una guarda ausente: la ausente se ve leyendo, la que no corre se lee
como cobertura. Un `.glb` con Draco entraba por `import_scene` **sin una queja**
y salía con un `MeshAsset` de geometría a **0,0**; los índices fuera de rango
daban `IndexError` mudo; `import_scene` perdía un `.glb` sin `scenes` —que es
como vienen `cubo.glb` y `piramide.glb`—; `EXTRAS_MAX_DEPTH` decía proteger de
una recursión que reventaba el intérprete y corría **después** de `json.loads`
(117 KB bastan para `RecursionError`); y dos de sus cuatro guardas son
**inalcanzables desde un `.glb`**, porque `json.loads` no puede producir una
clave que no sea `str`.

### 4.4 Los criterios que no arbitraban, y uno que consagraba su defecto

- **`U6`** publicaba un sobrecoste subestimado **×3,33**: su brazo «esfera» era
  la misma función con el segmento degenerado, y esa cápsula degenerada no es un
  camino barato —ejecuta 8 pruebas finas de las 12—. Contra `closest_contact`, la
  esfera de verdad, el coste es **×9,83 [8,10 · 11,26]**.
- **`SUPPORT_NY`** estaba exportado y reasignarlo no hacía nada. Y había **un
  test que consagraba el defecto**, llamándolo «comportamiento conocido»:
  mientras existiera, arreglar la constante ponía la batería en rojo. **Un
  defecto con test propio es un defecto permanente.**
- **`U5`** decía que hay una definición de apoyo y era alcanzable, mientras el
  producto seguía decidiendo el salto con `abs(v[1]) < 0.6` — la que su propio
  encabezado nombra como la peor de las cuatro. Medido, 1.200 frames: dice
  «apoyado» con el cuerpo a **4,209 m del suelo** en 49 frames, y **niega** un
  apoyo real en 155.
- **`U9`** decía que el nodo dinámico sale vivo del cocinado, y desplazarlo
  **24 m** en el `.glb` no movía ningún observable: el bucle escribía una
  constante de Python encima de la transformada en cada frame.

### 4.5 La campaña de mutantes, y los dos huecos que destapó

    17 mutantes corridos, 17 con el veredicto esperado
      12 MUEREN · 5 SOBREVIVEN (2 controles, 1 reescritura, 1 de coste, 1 equivalente)

El número no es lo importante. Lo importante es que **buscar los detectores
destapó dos huecos reales**, los dos del mismo tipo catalogado:

- **El banco que no visita el régimen.** Quitar `_consume()` sobrevivía a la
  batería completa —2.000 tests, cero fallos— y no era equivalente: el cuerpo
  acaba en **x=2,000 en vez de 1,000**. Ningún banco lo veía porque
  `set_transform` ya actualiza `previous` y todos lo llaman una vez por frame.
- **El observable escrito por quien lo juzga.** Cablear la plataforma a la
  constante **sobrevivía a `U9`**, el criterio escrito dos commits antes
  expresamente para cazarlo: detectaba que la casa del `.glb` afectaba a *algo*,
  no que la plataforma estuviera donde el fichero dice.

Y un mutante **equivalente declarado**: el desempate por distancia de
`closest_contact` ya no cambia nada —0 diferencias en 16.813 contactos de 100.800
posiciones— porque el arreglo de `_pick_support` absorbió su trabajo. **No se
retira**: «no encontré un caso» no es «no existe ninguno». Queda como pregunta
abierta, que es más honesto que borrarlo por corazonada o que fingir que un
criterio lo vigila.

## 5. La tolerancia de `U3`: 2,5e-05 → 5,0e-05 m

**No es aflojar el criterio**, y merece decirse porque tiene toda la pinta. El
brazo que se añadió con ella —el barrido del nivel real— no existía, y es el que
habría cazado los 0,5391 m con `U3` en verde.

El número es la anchura de `float32` acumulada, derivada y no elegida: el
vectorizado **redondea la posición a una rejilla en cada subpaso** y el escalar
trabaja en dobles.

    ulp de float32 a 30 m : 1,9073e-06 m      doble a 30 m : ~4e-15 m  (x5e8 mas fino)
    2 subpasos/frame x 45 frames = 90 redondeos
    paseo aleatorio 3D de 90 pasos de medio ulp = 1,57e-05 m
    peor de 2.025 cuerpos medidos               = 5,00e-05 m   (x3,2 sobre la RMS)

Y lleva el horizonte pegado: a **120 frames** la peor divergencia sana sube a
**1,804e-04 m**. Aplicar 5,0e-05 ahí suspendería al motor correcto.

## 6. Deuda declarada

- **La brecha del §4 sigue abierta y es decisión del director**: 1,0 + 0,73 =
  **1,73 ms** contra el presupuesto de 1,5 ms de gameplay. Esta fase no la
  cierra: el camino escalar bajó el frame de *colisión* del 208–307 % al 16–21 %,
  que es otro sitio del presupuesto.
- **`C14` no se puede arbitrar en esta máquina**, y no lo toca esta fase. Salió
  `XPASS(strict)` una vez bajo la carga del CI completo; cinco corridas aisladas
  después dan ROJO las cinco —**119 %, 126 %, 116 %, 109 %, 127 %**— con la
  dispersión entre **2,06 y 3,04** contra la frontera de 1,30. La distancia al
  umbral cabe dentro de la dispersión.
- **`e3` puede ser código muerto**, medido y sin retirar. Ver §4.5.
- **El slice no usa el bucle del `Engine`.** Deuda que viene de la Fase 20 y que
  esta fase tampoco paga: portarlo sería reescribirlo con los siete observables
  de física en el aire.
- **Los 23 cuerpos de `U3`** que quedan por encima de 2,5e-05 y por debajo de
  5,0e-05 son ruido de formato, no de contrato. Están dentro del régimen que la
  tolerancia declara, pero conviene que se sepa que existen.

## 7. Lo que esta fase dice del proceso

La Fase 21 cerró escribiendo que cinco de sus seis criterios tenían un brazo que
no arbitraba, y lo dejó como norma. La Fase 22 **volvió a incumplirla con la
norma delante**, y el patrón fue exactamente el mismo: la referencia salía del
mismo sitio que la cosa juzgada.

Tres formas concretas, todas de esta fase:

1. **`U1` medía su propia réplica.** El brazo escalar era código escrito en el
   banco, no el producto. Un criterio que gobierna una fase tiene que medir lo
   que se entrega, no una copia de lo que se entrega.
2. **`U6` se comparaba consigo mismo** por otra ruta: la cápsula degenerada es la
   misma función.
3. **`U9` leía lo que el guion escribía.** Y esto lo cometí **dos commits después
   de escribir el criterio para cazarlo**, lo que dice que la norma escrita no
   basta: hace falta el mutante.

Y una lección nueva, del propio método:

**Un mutante que sobrevive no es siempre un hueco.** De los cinco que sobreviven
aquí, tres lo hacen legítimamente. Confundir «sobrevive» con «no cubierto»
habría llevado a escribir tres criterios que no miden nada — que es la forma de
inflar la batería sin subir la cobertura. El arnés distingue `NO APLICA` de
`SOBREVIVE` por la misma razón, y esa distinción me cazó cuatro mutantes mal
escritos en esta misma campaña.

**Y el orden importó.** Los cinco arreglos del primer bloque se verificaron uno a
uno antes de tocar el siguiente, y eso permitió atribuir cada número a su causa:
sin ello, los 0,5391 m y las 1.951 alturas equivocadas habrían salido en la misma
medida y no habría forma de saber cuál arreglaba qué. Dos veces creí que un
arreglo no funcionaba y en las dos el error estaba en **mi medida** —600 frames
donde el cuerpo no llega a la plataforma, una aserción que miraba la normal
sintética en vez de la posición—. Un banco roto y un motor roto se leen igual.
