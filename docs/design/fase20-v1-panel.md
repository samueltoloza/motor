# Fase 20 — panel de jueces sobre el diseño v1

**Fecha:** 2026-08-24 · **Sobre:** [`fase20-v1.md`](fase20-v1.md) · **Resultado:** el diseño **no pasa**; se reescribe en [`fase20-v2.md`](fase20-v2.md)

Cuatro jueces, tres rondas, **cero líneas de producción escritas**. Tres de ellos
midieron con reproductores ejecutados; uno leyó el diseño contra el código y contra
la Constitución. Ninguno tocó el repositorio.

**El resultado en una línea:** de los diez criterios del v1, **ninguno sobrevive
intacto** — cuatro no podían suspender, dos dependían de constantes que el diseño
no declaraba, dos tenían el sabotaje roto, uno medía el objeto equivocado y uno
cazaba el fallo equivocado. Y las **tres preguntas del panel se respondieron con
números**: las tres confirman la dirección propuesta y **corrigen el argumento con
el que se defendía**.

---

## 0. Método, y por qué las rondas fueron en serie

La Constitución §4.4 prohíbe medir con otros procesos trabajando, y la Fase 17
cuantificó la sensibilidad de esta máquina a contención ajena en **×3,09**. Tres
jueces midiendo a la vez en cuatro núcleos habrían producido números inservibles.
Por eso: ronda 1 (juez 1 midiendo + juez 4 leyendo, que no consume CPU), ronda 2
(juez 2 solo), ronda 3 (juez 3 solo).

**No se pudo limpiar la máquina.** Los tres medidores declararon contención de
fondo (13–38 %) y el reloj clavado en **1.298 de 1.498 MHz — 86,6 % del nominal**
durante toda la sesión. Consecuencia, y es la que gobierna la lectura de todo lo
que sigue:

> **Los cocientes pareados son la evidencia. Los absolutos son cota indicativa.**

Comprobado, no supuesto: el juez 1 obtuvo `bvh/rejilla = 3,02` y `3,03` en dos
corridas independientes, mientras los absolutos se movían hasta ×3. Y las tres
ventanas se anclaron entre sí con la misma medida —`find_floor` a M=1.000 sobre
50.000 triángulos—: **0,73 ms** (juez 1), **1,41 ms** (juez 2, inflación ×1,93),
**0,80 ms** (juez 3, inflación ×1,14).

**Todo absoluto de este acta está inflado en un factor de 1,1 a 1,9 y hay que
remedirlo con la máquina quieta antes de convertirlo en puerta.**

---

## 1. Pregunta 1 — ¿rejilla uniforme o BVH?

**Veredicto: rejilla. Y el argumento del v1 era el equivocado.**

| escenario | rejilla | BVH | cociente pareado |
|---|---|---|---|
| M=1 (lo que el slice ejecuta), malla uniforme | 0,190 ms | 0,668 ms | **3,45×** [1,35–5,56] |
| M=1, malla desigual | 0,171 ms | 0,628 ms | **3,59×** [2,03–5,18] |
| M=1.000, malla uniforme | 1,068 ms | 7,109 ms | **5,82×** |
| M=1.000, malla desigual, celda al detalle | 2,316 ms | 7,496 ms | **3,24×** |
| **construcción del índice** | **94,8 ms** | **1.415,0 ms** | **14,9×** |

Corrección: **0 discrepancias** contra fuerza bruta en las dos estructuras, sobre
3 mallas × 3 tamaños de celda × 8 semillas, con alturas bit a bit idénticas
(máx |Δ| = 0,000e+00). Fuerza bruta a M=1.000 contra 43.808 suelos: 6.474,9 ms.

### Lo que el v1 no preveía

**El eje que decide no es la desigualdad de densidad: es `cell_size` dividido por
el tamaño del detalle local.** Con la celda dimensionada por la geometría exterior
y las consultas en el interior denso:

| triángulos concentrados | ρ densidad | bvh/rejilla | ocupación máx. de celda |
|---|---|---|---|
| 0 % | 0 | 3,030 | 23 |
| **10 %** | 2,1 | **1,065** ← cruce | 36 |
| 20 % | 4,8 | 0,884 | 48 |
| 90 % | 171 | 0,386 | 103 |

La rejilla cruza y pierde con solo un **10–20 % de los triángulos concentrados**,
que no es un caso construido: es un nivel con un interior modestamente detallado.
**El contra que el v1 declaraba «caso construido» era real.** Lo que la salva es
que su degradación desaparece si se le deja elegir la celda — sus candidatos van de
8,4 a 83,7 sobre la *misma* malla.

**Y la heurística obvia es la equivocada.** Dimensionar la celda por la mediana de
la extensión del triángulo falla exactamente en el rango 10–30 % de concentración
(cocientes 1,08 y 0,64). Hay que usar un **percentil bajo** y publicar la
**ocupación máxima de celda** como guarda: pasa de 23 a 118 y predice el desastre
antes de medir un milisegundo.

### El modelo de coste, medido

- **La rejilla está limitada por candidatos**: coste plano de 22–28 ms por 100
  candidatos sobre un factor 14 de candidatos. `rejilla(M=1000) ≈ 0,9 ms + 0,23 ms
  × cand`.
- **El BVH en numpy está limitado por el recorrido**: multiplicar los candidatos
  por 10,6 solo multiplica el tiempo por 1,9. Suelo de ~6 ms de recorrido que **no
  se quita afinando** — de ahí que un BVH con SAH no cerraría la brecha.
- **Punto de cruce: ~30 candidatos por consulta.** Verificado directamente:
  rejilla 7,768 ms contra BVH 7,496 (cociente 0,97, empate).

### Dos hallazgos que el v1 no tenía

**`find_floor` sin cota inferior es O(plantas por debajo).** «El suelo más alto por
debajo» convierte a toda planta inferior en candidata legítima — en *cualquier*
índice: los candidatos crecen ×7,2 en la rejilla y **×9,0 en el BVH** de 1 a 32
plantas. Declarar una ventana `max_drop` y filtrar por la caja Y del triángulo da
**×3,01 con 0 discrepancias**.

**La memoria de la rejilla es O(mundo²/cs²).** 26 MB en un mundo de 1.000 unidades;
**1,57 GB y 40,6 s de construcción** en uno de 8.000. El BVH: 1,54 MB siempre. Es
el límite de escala que hay que escribir, no descubrir en la Fase 22.

### La apuesta por lotes, validada con número

**336× de caída del coste por cuerpo entre M=1 y M=1.000** (241,90 µs/cuerpo contra
0,73). Con el aviso que abre la pregunta 2: a M=1 el suelo puro ya cuesta 0,19–0,24
ms sobre un techo de gameplay de 1,5 ms.

**Declarado como hipótesis por el propio juez:** se juzgó «BVH en numpy», no «BVH».
En C el coste de recorrido desaparece y la comparación podría invertirse.

---

## 2. Pregunta 2 — ¿subpasos o barrido analítico?

**Veredicto: subpasos, por un margen medido de ~3×. Y el v1 tenía mal identificado
el riesgo.**

| núcleo, por candidato | × núcleo de subpaso, pareado |
|---|---|
| barrido, solo el plano | 0,13–0,30 |
| **barrido, aritmética completa** | **2,4–2,6** [1,24–3,48] |

El barrido necesita 3–4 iteraciones de deslizamiento (**hipótesis declarada**, no
medida), lo que sitúa el cruce en **k ≈ 5,4–7,2**. Las constantes de plataformas
exigen **k = 2–3**. El barrido pierde por 2,5–3,5× y cuesta mucho más código — y
encima seguiría necesitando resolución de penetración para la deriva en float32.

### El invariante que sustituye a las constantes ausentes

La fuga la gobierna un solo número adimensional:

**ρ = k · r / (v_max · dt)**

| ρ | fugas en 320.000 pruebas cuerpo-frame |
|---|---|
| 0,50 | 8.063 – 16.295 |
| 0,86 | 2.715 |
| **1,00** | **0 – 1** (frontera) |
| **≥ 1,20** | **0** |

Dos controles que lo sostienen: repetido con recolección por **fuerza bruta** las
fugas son idénticas (53/53, 308/308, 605/605) — es túnel real, no fallo del índice;
y con 1, 2, 3, 4 y 8 pasadas de resolución la cuenta no se mueve — **el número de
pasadas y el de subpasos son ejes independientes**.

**`v_max_fall` tiene que ser obligatoria.** Sin cota de caída la velocidad no está
acotada y **ningún k fijo basta**: un pozo de 200 m alcanza 62,5 m/s y fuga con
k=1; uno de 400 m alcanza 88,5 m/s y fuga con k=1 **y con k=2**.

### El presupuesto: la fase no cabe como el v1 la declaraba

Absolutos reconstruidos desde el ancla limpia del juez 1:

| M | variante | ms reconstruido | contra el listón de 1,0 ms |
|---|---|---|---|
| 1 | `find_floor` | 0,215 | 0,2× |
| 1 | `move_and_slide` k=2 | **1,23** | **1,2× ✗** |
| 1.000 | `find_floor` | 0,73 | 0,7× |
| 1.000 | `move_and_slide` k=1 | **4,11** | **4,1× ✗** |
| 1.000 | **`move_and_slide` k=2** | **7,93** | **7,9× ✗** |

7,93 ms es **5,3× el presupuesto de gameplay** (1,5 ms) y **1,3× el presupuesto de
Python entero por frame** (6,0 ms, Constitución §4).

**Y no son los subpasos.** Escalan lineal exacto: 1,00 / 1,94 / 2,93 / 3,81 / 5,51
para k = 1, 2, 3, 4, 6. Lo que cuesta es que **una sola ronda de `move_and_slide`
vale 5,63× una ronda de `find_floor`** — el núcleo de penetración
(`closest_point_triangle`, ~40 operaciones numpy en 3D contra ~15 en 2D del test de
arista). El multiplicador k viene *después* de ese 5,63. **Y ese 5,63 se midió sin
las paredes que `S6` exige: es cota inferior.**

### El hallazgo que salva al slice

Un subpaso a M=1 lanza **433 llamadas a numpy para 8 candidatos útiles — 54
lanzamientos por candidato**. Todo coste de arranque:

| M | numpy por lotes | Python escalar | cociente |
|---|---|---|---|
| **1** | 0,5548 ms | **0,0256 ms** | **Python ×21,7** |
| 16 | 2,0219 | 0,3372 | Python ×5,6 |
| **64** | 1,5400 | 1,6350 | **cruce** |
| 1.000 | 7,6776 | 25,4420 | numpy ×3,4 |

Con el camino escalar, el slice (M=1, k=2) cuesta **~0,05 ms en vez de 1,23**.

**Y corrige una lectura equivocada de la Constitución en el v1.** El §2 del diseño
prohibía la forma escalar citando *«numpy escalar es más lento que Python puro»*.
El Nivel B prohíbe el **acceso elemento-a-elemento a arrays numpy**, y lo justifica
diciendo que Python puro es más rápido: el v1 usó la frase para prohibir justo lo
que la frase recomienda. Medido: **×21,7 a favor de Python puro a M=1**, con
0,00e+00 de discrepancia posicional.

### Corrección, antes de que los tiempos signifiquen nada

- `closest_point_triangle` contra oráculo por muestreo baricéntrico denso (240
  subdivisiones, triángulos casi degenerados incluidos): **≤ el oráculo en 400/400**,
  exceso máximo 4,667e-06 (ruido de float32).
- Rejilla contra fuerza bruta sobre la caja cerrada, 500 cuerpos, tres radios:
  **discrepancia posicional y de velocidad 0,000e+00**.
- **Penetración residual contra número de pasadas**: 3,455e-01 · 1,582e-01 ·
  **4,470e-07** · 3,576e-07 · 2,980e-07 para 1, 2, **3**, 4, 6 pasadas. **Tres
  pasadas resuelven las esquinas hasta el épsilon de float32.** Más no compra nada.
- Camino escalar contra camino numpy: ≤ 6,1e-05 m hasta M=256. A M=1.000 aparece
  **un desempate** —dos contactos de penetración idéntica y dos `argmax` que eligen
  distinto— con 2,4e-02 m de diferencia. Benigno, pero **obliga a declarar el
  criterio de desempate** si se quiere reproducibilidad entre los dos caminos.

---

## 3. Pregunta 3 — plataformas móviles

**Veredicto: la transformada al espacio local se sostiene y gana. Pero el caso de
dos plataformas no es un problema de consulta sino de transporte, y ahí no hay una
respuesta correcta que descubrir: hay una política que declarar.**

| | discrepancia de conjunto contra fuerza bruta |
|---|---|
| índice y test en local | **0** |
| transformar la malla a mundo y reindexar | **0** |

20 poses rígidas × 500 cuerpos, **38.738 pares de contacto**, 7 de ellos en el borde
exacto (rango dinámico publicado: el banco sí ejercita el borde).

| T triángulos | local | reinsertar | cociente |
|---|---|---|---|
| 128 | 0,1834 ms | 0,5216 ms | **2,95×** |
| 2.048 | 0,2064 | 1,3393 | **6,63×** |
| 32.768 | 0,7745 | 19,9999 | **28,31×** |

**Reinsertar no pierde por la matemática: el 93 % de su coste es reconstruir el
índice.** Y el camino local es además **2,4× más preciso a 10 km del origen**,
porque en local las coordenadas no crecen (1,087e-01 contra 2,585e-01 de error
contra referencia float64). A 100 km float32 se rompe para los dos.

### La política, y lo que cuesta no declararla

Dos placas coplanarias que se tocan, cuerpo en la costura tocando las dos, 600
frames:

| configuración | acumular deltas (`sum`) | promediar (`mean`) | no transportar | **fuente única** |
|---|---|---|---|---|
| (i) traslaciones opuestas ±2 m/s | pierde el apoyo, frame 1 | pierde, frame 1 | pierde, frame 1 | **apoyado** |
| (ii) misma traslación +2 m/s | **16,7 cm** de deslizamiento | 0,000 | −20,087 m | **0,000** |
| (iii) una gira 1 rad/s, otra traslada | **402,409 m** | **456,333 m** | 0,000 (sin apoyo real) | **3,834 m, deriva local 0,2 cm** |
| (iv) plataforma + suelo estático | monta en la placa | **4,150 m: ni una cosa ni otra** | se queda en el suelo | **monta en la placa** |

Los 402 metros en 10 segundos son realimentación positiva: el delta rotacional
crece con el radio, el cuerpo se aleja, el delta crece más.

**Política propuesta:** manda **una sola fuente** —la del contacto de soporte más
alto—, el mundo estático es una fuente más con delta cero, el empate se rompe por
identificador estable, y **la resolución de penetración es siempre unificada sobre
la unión de todas las fuentes, nunca secuencial**.

**Honestidad del juez:** lo MEDIDO es que *cualquier* política de elección única
bate a *cualquier* política de acumulación. Que «el más alto» bata a «el primero»
es **HIPÓTESIS**: con esfera de r = 0,5 el contacto doble solo sobrevive mientras el
escalón entre placas es menor de **~2 mm**, así que el banco no los pudo separar. El
argumento para «el más alto» es de autoría —no depender del orden en que el nivel
enumera las plataformas—, no de medida.

### El hallazgo que ningún criterio del v1 podía ver

Cuerpo encajado en una V entre dos placas. Resolver contra A y luego contra B, o al
revés:

| inclinación | residual unificada | residual `ab` | residual `ba` | **\|pos_ab − pos_ba\|** |
|---|---|---|---|---|
| 0,15 rad | 0,0000 mm | 0,0000 mm | 0,0000 mm | **0,12634 m** |
| 0,35 rad | 0,0000 mm | 0,0000 mm | 0,0000 mm | **0,12231 m** |

**12,6 cm de dependencia del orden con penetración residual exactamente cero.**
`S5` mide penetración y la penetración está resuelta en las tres variantes: es
invisible para él. Hace falta un criterio de permutación.

### `S7` era peor de lo que el lector adversarial vio

**Su sabotaje no separa en absoluto sobre el eje de giro:**

| radio al eje | correcto | saboteado (solo traslación) | separación |
|---|---|---|---|
| **0,00 m** | 0,0000 cm | **0,0000 cm** | **NO SEPARA** |
| 0,10 m | 0,0001 | 19,1785 | 19,18 |
| 1,50 m | 0,5606 | 287,6773 | 287,12 |

**Y la puerta de 1 cm era el suelo de ruido**: la implementación *correcta* deriva
0,53 cm (radio 0,5) y 0,81 cm (radio 1,5), margen ×1,24. Diagnosticado apagando
ingredientes: con la plataforma quieta, **0,00000**; sin gravedad, **0,00127**; con
la placa sin teselar, **0,00089**. **La deriva no es del transporte: es gravedad ×
teselación dentro del resolvedor** — el cuerpo se hunde 2,7 mm por frame y cuando el
punto más cercano cae en una arista interior de la teselación, la dirección de
salida tiene componente horizontal. Crecimiento lineal de 0,0904 cm/s.

### El coste que obliga a rediseñar la forma

**Una plataforma con un solo cuerpo cuesta 197 µs** — el 20 % del listón entero de
`S6`. Cuatro plataformas: 65 % del presupuesto antes de mirar el mundo estático. No
es trabajo, es lanzamiento de numpy. Agrupando las instancias que comparten malla en
una sola llamada, con candidatos verificados idénticos (72 = 72):

| instancias | sueltas | agrupadas | cociente | µs/plataforma |
|---|---|---|---|---|
| 4 | 0,4725 ms | 0,1473 ms | 3,14× | 118,1 → 36,8 |
| 16 | 2,0928 | 0,1849 | 11,61× | 130,8 → 11,6 |
| **64** | **7,8205** | **0,2144** | **39,81×** | 122,2 → **3,35** |

El v1 proclama que las consultas van por lotes y luego propone una arquitectura
donde **cada plataforma es su propio lote de tamaño uno**. El lote tiene que ser
sobre **cuerpos × instancias**.

---

## 4. La disputa del anillo, resuelta

El v1 declaraba el sabotaje de `S2` como «quitar el anillo de celdas vecinas». Los
jueces 1 y 4 llegaron por separado a que **con inserción por caja XZ no hay anillo
que quitar** — el juez 3 lo verificó de primera mano en vez de heredarlo: `find_floor`
a una sola celda, **0 discrepancias en 40.000 consultas** a cs = 1, 2 y 4.

**La objeción del director** —que `find_walls` tiene radio y ahí la conclusión no se
generaliza— **queda confirmada, y la respuesta correcta no era ninguna de las dos**:

| r/cs | pares reales | **una celda** | **anillo 3×3** | **caja dilatada por r** |
|---|---|---|---|---|
| 0,10 | 976 | **6 perdidos** | 0 | **0** |
| 0,50 | 1.326 | **159** | 0 | **0** |
| 1,00 | 1.135 | **390** | 0 | **0** |
| **1,50** | 1.187 | **676** | **44 perdidos** | **0** |
| **2,00** | 1.342 | **967** | **202 perdidos** | **0** |

La consulta a una celda pierde contactos **desde `r/cs` = 0,10**. El anillo fijo
aguanta hasta `r/cs` = 1,0 y **se rompe a partir de ahí**. La caja dilatada por el
radio es exacta en todo el barrido, toca menos celdas (2,1 candidatos por cuerpo
contra 4,3) y **cuesta ×1,803 menos que el anillo**. El anillo es peor por los dos
lados.

**El sabotaje correcto de `S2`: insertar cada triángulo solo en la celda de su
centroide.**

| cs | entradas (caja XZ) | entradas (centroide) | discrepancias por 1.000 |
|---|---|---|---|
| 1,0 | 2.681.965 | 49.808 | **553,6** |
| 2,0 | 861.586 | 49.808 | **516,5** |
| 4,0 | 329.644 | 49.808 | **374,9** |

Frente a los 34 por 1.000 de la Fase 11, esto da **517 por 1.000**: el criterio
recupera su capacidad de fallar con margen de sobra.

### Dilatar en la consulta, no en la inserción

La inserción dilatada es **×1,68 más rápida** [p10 1,48 – p90 2,80] a M=1.000, y su
coste de memoria es ruido con r = 0,5 (+0,9 MB sobre 6,49). **Pero es correcta para
exactamente un radio.** Rejilla construida con margen 0,5 y consultada con otros:

| r de consulta | pares reales | perdidos |
|---|---|---|
| 0,50 | 663 | 0 |
| 1,00 | 617 | **8** |
| 2,00 | 558 | **85** |

El día que haya un enemigo de r = 1,5 junto a un personaje de r = 0,5, empieza a
perder contactos **en silencio**. Es el modo de fallo que `collision.py:558-562` ya
documentó a base de sufrirlo. **El ×1,68 no compra eso.**

---

## 5. Los criterios del v1, uno a uno

| | ¿qué valor lo haría suspender? | veredicto |
|---|---|---|
| `S1` | Con `np.select`/`if-elif`: **ninguno** — exhaustiva y disjunta por construcción con `>` y con `>=` (medido, 202.000 normales). Con tres máscaras el veredicto **se invierte** | **NO ARBITRA** |
| `S2` | El criterio sí; **su sabotaje no** (0 de 10.000 sin anillo) | **SABOTAJE ROTO** |
| `S3` | Existe, pero **no trae sabotaje** pese a que el preámbulo lo promete a todos | INCOMPLETO |
| `S4` | Depende de `v_max`, `r` y `dt`, **que el diseño no declara**. Con constantes de plataformas ni el sano ni el saboteado fugan | **SIN CONSTANTES** |
| `S5` | Ninguno: el propio texto dice «no hay puerta». Y **no ve** los 12,6 cm de dependencia del orden | **NO ES CRITERIO** |
| `S6` | Mide una ronda de consulta; el producto hace **5,63·k** rondas de otra cosa | **OBJETO EQUIVOCADO** |
| `S7` | Media mitad. El sabotaje **no separa** sobre el eje; la puerta de 1 cm está a ×1,24 del camino correcto; «dos plataformas» no tiene condición de fallo escrita | **NO ARBITRA** |
| `S8` | **Ninguno**: una cámara que acorta el brazo hasta el impacto no puede estar dentro de un sólido. Y el test de interioridad no está definido sobre malla no estanca | **NO ARBITRA** |
| `S9` | Referencia no declarada (`/32768` contra `/32767` cambia el veredicto); underruns solo si el slice monta dispositivo, que no se dice; **y el sabotaje ataca aguas abajo del decodificador** | **SIN DECLARAR** |
| `S10` | Existe, pero **no captura el fallo del 48**, que tenía llamante y emitía 0 | **FALLO EQUIVOCADO** |

---

## 6. Hallazgos sobre el código existente

Todos `COMPROBADO` con ruta y línea por el lector adversarial:

| # | hallazgo | consecuencia |
|---|---|---|
| 1 | **`SpatialGrid` no sirve.** `cell_of` devuelve **una** celda por punto y `rebuild` hace `bincount` sobre esa clave: no hay forma de expresar «un elemento en N celdas», que es lo que un triángulo necesita (7,0× de dilatación medida). El único código que hace esa expansión, `CollisionWorld._dilatar_estaticos`, está en **L3** | `TriangleGrid` se escribe entero; la estimación del v1 no lo contemplaba |
| 2 | **`import_glb` ignora las transformadas de nodo.** Cero coincidencias de `nodes`, `scenes`, `matrix` en `gltf.py`. Un nivel autorado se importaría con todas las mallas apiladas en el origen — **y el oráculo de fuerza bruta comería la misma malla equivocada** | O el nivel es procedimental, o el 63 incluye aplanar el grafo |
| 3 | **No existen los activos.** Todo el `.glb` del repositorio: `cubo.glb` (12 triángulos) y `piramide.glb` (5). `S2`, `S3`, `S6` y `S10` dependen de mallas que no existen | Trabajo sin estimar del que dependen cuatro criterios |
| 4 | **El mezclador solo come mono.** `Voice.__init__` hace `.reshape(-1)`: un WAV estéreo entra aplanado e intercalado, al doble de frecuencia, **sin excepción ni contador**. No hay camino de streaming | El 68 declara el downmix y valida la forma |
| 5 | **`FlyCamera` no se reutiliza.** Sin objetivo, sin brazo, sin amortiguación, sin colisión; su `update` lee WASD directamente. Lo aprovechable son `look_to` y `perspective`, ~35 líneas. Y `import engine.render` mete `engine.rhi` en `sys.modules` | El 67 se escribe entero, **y no puede vivir en `engine.render`** sin arrastrar L0 |
| 6 | **El paquete nuevo llega sin su frontera.** `test_layering.py` nombra los paquetes uno a uno; **un paquete nuevo sin su comprobación no dispara ningún test**. El v1 no lo menciona | «L2» era una afirmación del documento, no una frontera |
| 7 | **La estimación del §6 no sale de sus propios números.** El 1,34× citado es cociente de *stock*; los de *flujo* son 3,45× / 3,33× / 8,3×. Con producción realista (3.400–4.400 líneas) el total a 3,33× es **14.700–19.000**, un 60 % por encima del techo publicado | Se recalcula |
| 8 | `penetracion_residual` es de `engine.physics` (**L3**) y trabaja sobre **círculos** | «Como ya hace» es referencia de forma, no reutilización |

---

## 7. Lo que el panel NO pudo medir

Se publica porque un recorte silencioso se lee como cobertura completa.

1. **Malla real.** Ninguna de las tres rondas usó geometría de artista: no existe en
   el repositorio. Toda la geometría es sintética y bimodal por construcción,
   mientras la de un nivel real es continua. **El punto de cruce de la pregunta 1
   depende de esa forma.** La *dirección* de los resultados es geométrica y no
   debería moverse; las magnitudes sí.
2. **`find_walls` y `find_ceiling` en el presupuesto.** El 5,63× de la pregunta 2 se
   midió solo contra `find_floor`. `S6` pide suelo **y** paredes: **cota inferior**.
3. **El barrido analítico correcto.** Solo se midió su aritmética, sin la selección
   de caso ni las degeneraciones. **El 2,4–2,6× es un suelo.** Y su `n_iter = 3–4`
   es hipótesis de literatura, no medición: con `n_iter = 2` el cruce bajaría a
   k ≈ 3,6.
4. **Cápsula.** Todo se midió con **esfera**. El umbral de 2 mm del contacto doble
   es de esfera y no se extrapola; una cápsula tiene el pie más ancho.
5. **«El más alto» contra «el primero»** como política de soporte: no separables en
   este banco. HIPÓTESIS.
6. **Transformadas no rígidas.** Con escala no uniforme la esfera deja de ser esfera
   en espacio local y la propuesta se rompe. Supuesto declarado, no medido.
7. **Rotación sobre eje no vertical con cuerpo apoyado**, rozamiento, y transferencia
   de cantidad de movimiento al soltarse de una plataforma en marcha.
8. **p99 de frame real**: no hay implementación de la que sacarlo. Se publican
   medianas con IQR y p10/p90, según §4.1.
9. **Máquina limpia.** Ninguna de las tres ventanas la tuvo. **Todo absoluto de este
   acta hay que remedirlo antes de convertirlo en puerta.**
10. **Un BVH nativo** sin el impuesto de recorrido de numpy probablemente gane a la
    rejilla. HIPÓTESIS declarada, no medida.
11. Una **anomalía no monótona** en el banco de caída libre (`v_max_fall` 45 → 16
    fugas, 60 → 0), causada por cuerpos que arrancan a la misma altura y caen en fase
    correlacionada: N efectivo ~2–3 en vez de 40. **Ese banco está infrapotenciado y
    su fila no sostiene ningún veredicto.**

---

## 8. Prototipos

En el scratchpad de la sesión, **ninguno tocó el repositorio** (verificado con
`git status` por los tres medidores):

`proto.py` · `correctness.py` · `bench.py` … `bench7.py` (pregunta 1) ·
`slide.py` · `corr_slide.py` · `benchA*.py` · `benchB*.py` · `benchC.py` ·
`benchD.py` · `benchE.py` · `corr_py.py` (pregunta 2) ·
`walls.py` · `corrB.py` · `benchW.py` · `s2sab.py` · `plat.py` · `corrA*.py` ·
`sim.py` · `drift.py` · `benchP2.py` · `final.py` · `final2.py` (pregunta 3 y anillo) ·
`s1.py` · `s2.py` (lector adversarial).

Son desechables y no se incorporan al repositorio: lo que sobrevive de ellos son los
**números** de este acta y los criterios del [`v2`](fase20-v2.md).
