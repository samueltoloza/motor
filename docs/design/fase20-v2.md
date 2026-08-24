# Fase 20 — diseño v2: superficies

**Versión 2, escrita después del [panel](fase20-v1-panel.md).** El v1 proponía la
dirección correcta en las tres preguntas que el panel juzgaba, y la defendía con
argumentos que no se sostienen. Y su aparato de verificación no arbitraba: de sus
diez criterios, **ninguno sobrevivió intacto**.

Lo que sigue conserva el alcance y reescribe todo lo demás. Cada número de este
documento sale de un reproductor ejecutado y está en el acta del panel.

**La fase sigue siendo la que abre un género.** Diecinueve fases construyeron un
motor de simulación: miles de agentes vectorizados sobre un plano, colisión de
círculos en XZ, terreno de altura por columna. Nada de eso sabe qué es una pared.

---

## 0. Lo que el panel cambió

| decisión del v1 | qué dijo el panel | qué hace el v2 |
|---|---|---|
| Rejilla **porque reutilizamos `SpatialGrid`** | `SpatialGrid` indexa **un** elemento en **una** celda; un triángulo necesita 2,5–186 entradas. `TriangleGrid` se escribe entero | Rejilla **porque es 3,2–4,2× más rápida a M=1 y su construcción cuesta 14,9× menos**. §3.2 |
| El tamaño de celda, sin mencionar | El eje que decide **no es la densidad, es `cs`/detalle**. La rejilla cruza y pierde con un 10 % de concentración, y **la mediana es la heurística equivocada** | `cell_size` es parámetro declarado con guarda de ocupación. §2 |
| Subpasos, con «el presupuesto se lo comen» como riesgo nº 1 | Los subpasos escalan **lineal** (×1,94 al doblar k). Lo que no cabe es **un solo subpaso a 1.000 cuerpos**: 4,11 ms | Subpasos, y el riesgo cambia de fila. §6 |
| `S6` con **1.000 cuerpos**, sin declarar cuántos mueve el producto | 1.000 cuerpos con k=2 son **7,93 ms** — 1,3× el presupuesto de Python **entero** | **`M_move` declarado.** §2 y §4 |
| Consultas por lotes, prohibiendo la forma escalar | A M=1 **Python puro gana ×21,7**, y el §2 Nivel B de la Constitución dice exactamente eso | **Camino doble con M de cruce declarada.** §3.3 |
| Plataformas por transformada local | Correcto y gana ×2,95–28,3. Pero **el caso de dos no es de consulta, es de transporte** | Transformada local **más política de fuente única**. §3.5 |
| Cada plataforma, su propia consulta | 64 plataformas sueltas: 7,82 ms. Agrupadas: **0,214 ms, ×39,8** | El lote es sobre **cuerpos × instancias**. §3.5 |
| Sabotaje de `S2`: «quitar el anillo» | Con inserción por caja **no hay anillo que quitar**: 0 de 10.000 | Sabotaje: **inserción por centroide**, 517 por 1.000. §4 |
| Sin criterio de paredes | `find_walls` **tiene radio** y pierde contactos desde `r/cs` = 0,10. El anillo tampoco vale: se rompe a 1,5 | **`S2b`** nuevo, y **dilatación por la caja del cuerpo en la consulta**. §3.2 |
| `engine.collision` en L2 | `test_layering` nombra los paquetes uno a uno: **un paquete nuevo sin su entrada no dispara ningún test** | **`S11`** nuevo. §4 |
| Mallas «reales importadas por glTF» | No existen: todo el repo son 12 y 5 triángulos. Y **`import_glb` ignora las transformadas de nodo** | Geometría **procedimental declarada**, y la deuda del importador con nombre. §1 |
| Cámara en el paquete de render | `import engine.render` mete `engine.rhi` en `sys.modules` | **`engine.camera` en L3**, y devuelve puntos, no matrices. §3.6 |
| Audio: «el mezclador admite alimentarse» | Solo **mono**, y `.reshape(-1)` mete un estéreo aplanado sin excepción ni contador | El 68 declara escala y downmix. §3.7 |
| 8.000–12.000 líneas | Mezclaba cociente de *stock* con cociente de *flujo* | Recalculado: **14.700–19.000**. §7 |

---

## 1. El alcance

Seis subsistemas y un producto que los ejercita. **Sin cambios respecto del v1** —
el panel no encontró nada mal cortado en el alcance, solo en cómo se verifica.

| entra | qué es |
|---|---|
| **63 — la malla y su rejilla** | Triángulos en SoA, clasificados por normal, indexados por caja XZ en celdas, con rango Y por celda |
| **64 — las tres consultas** | `find_floor`, `find_ceiling`, `find_walls`, con dilatación por radio en la consulta |
| **65 — movimiento resuelto** | Subpasos acotados por ρ, resolución unificada en 3 pasadas, **camino doble** numpy/escalar |
| **66 — geometría dinámica** | Mallas con transformada propia, consulta en espacio local, política de fuente única, lote por instancia |
| **67 — cámara de seguimiento** | Órbita amortiguada con colisión, en `engine.camera` (L3) |
| **68 — audio desde fichero** | Decodificador WAV sobre la biblioteca estándar, con escala y downmix declarados |
| **69 — el slice** | `games/plataformas`: un nivel, un cuerpo, cámara y sonido |

**Fuera, y con nombre:**

- **El controlador de personaje completo.** Las ~100 acciones del género son código
  de juego. El motor entrega lo que necesitan y el slice demuestra tres: correr,
  saltar, apoyarse.
- **OGG/Vorbis.** Exige dependencia y la lista blanca del Nivel A es cerrada
  (Constitución §2). Enmienda constitucional, decisión del director.
- **El kernel nativo de colisión.** El §2 lo condiciona a un banco que ahora **sí
  puede existir** — `S6` lo produce. Si `S6` suspende con `M_move`, la escalada se
  abre **en la fase siguiente**, por su orden y apuntando al núcleo de penetración,
  que es donde el panel midió el coste (5,63× una consulta), **no al índice**.
- **El grafo de nodos de glTF.** `import_glb` ignora las transformadas de escena, así
  que un nivel autorado se importaría con todas las mallas apiladas en el origen —
  y el oráculo de fuerza bruta comería la misma malla equivocada sin verlo. **Toda
  la geometría de esta fase es procedimental y está declarada como tal.** Arreglar
  el importador es deuda con nombre, no alcance de aquí.
- **Cápsula.** El cuerpo es **esfera**. Todo el panel se midió con esfera y sus
  umbrales no se extrapolan a cápsula. Cambiarlo es una fase posterior.
- **Plataformas con escala no uniforme.** Con escala, la esfera deja de ser esfera
  en espacio local y la transformada de §3.5 se rompe. Solo transformadas rígidas.
- **La UI.** Ya no es deuda: la Fase 19 la dejó en 0,546 ms para 1.000 widgets, ×462.

---

## 2. Las constantes declaradas

El panel demostró que **cinco criterios del v1 dependían de constantes que el
documento no escribía**, y que sin ellas el veredicto lo decide quien monta el
banco. Aquí están, antes de medir nada.

| constante | valor | de dónde sale |
|---|---|---|
| `dt` | **1/60 s** | paso fijo del motor |
| `BODY_RADIUS` | **0,5 m** | la fuga arranca en v ≈ r/dt: medido 15–20 m/s con r=0,25, 30–35 con r=0,5, 60–65 con r=1,0 |
| `V_MAX` | **30 m/s** | a 30 m/s y r=0,5, k=1 dio **1 fuga en 320.000**; a 35 m/s dio **2.715** |
| `V_MAX_FALL` | **30 m/s, obligatoria** | sin cota, la caída no está acotada y **ningún k fijo basta**: pozo de 400 m → 88,5 m/s → fuga con k=1 **y con k=2** |
| `SUBSTEPS` (k) | **2** = `ceil(1,2 · V_MAX · dt / BODY_RADIUS)` | ρ ≥ 1,2 dio **0 fugas** en 320.000 pruebas; ρ = 1,0 dio 1; ρ = 0,86 dio 2.715 |
| `RESOLVE_PASSES` | **3** | penetración residual 3,455e-01 → 1,582e-01 → **4,470e-07** m. La cuarta pasada no compra nada |
| `M_CROSSOVER` | **64** | el camino escalar gana por debajo, numpy por encima (medido: ×21,7 a M=1, cruce en 64) |
| **`M_MOVE`** | **16** | ver abajo |
| `cell_size` | **parámetro declarado por nivel**, dimensionado por el **p10–p25** de la extensión XZ del triángulo — nunca por la mediana | la mediana falla justo en el rango 10–30 % de concentración (cocientes 1,08 y 0,64) |
| `MAX_CELL_OCCUPANCY` | **30**, guarda | la ocupación pasa de 23 a 118 entre malla uniforme y desigual, y predice el desastre antes de medir un milisegundo |
| `SUPPORT_SKIN` / `SUPPORT_NY` | **0,02 m** / **0,5** | umbral de contacto soportante para la política de fuente única |

**El invariante que gobierna la fuga**, y que sustituye a «el número de subpasos»
como cosa a publicar:

> **ρ = k · BODY_RADIUS / (V_MAX · dt)**

### `M_MOVE = 16`, y por qué es la decisión que faltaba

El v1 escribía «1.000 cuerpos» en su criterio de presupuesto por inercia del resto
del motor, que mueve 32.000 agentes vectorizados sobre un plano. **Un plataformas 3D
no mueve mil cuerpos contra malla**: mueve al jugador y un puñado de cuerpos
activos; el resto puede seguir sobre el plano con la física que ya existe, medida y
cerrada desde la Fase 11.

Los números del panel, deflactados por la inflación de contención declarada (×1,9):

| `M_MOVE` | camino | k=2, estimado | contra 1,0 ms |
|---|---|---|---|
| 1 | escalar | **0,05 ms** | 5 % |
| **16** | **escalar** | **0,35 ms** | **35 %** |
| 32 | escalar | ~0,8 ms | 80 %, frontera |
| 64 | cualquiera | ~1,7 ms | **no cabe** |
| 1.000 | numpy | **7,93 ms** (sin deflactar: medido) | 1,3× el frame **entero** |

**Se declara 16 como listón normativo y 32 como objetivo publicado.** Sesenta y
cuatro no se promete: exige la escalada del §2 de la Constitución, y esta fase la
deja preparada en vez de abrirla.

**Y estos números hay que remedirlos.** Ninguna de las tres ventanas del panel tuvo
la máquina quieta; los absolutos vienen inflados entre ×1,1 y ×1,9, y **el 5,63× del
núcleo se midió sin las paredes** que `S6` sí exige. Son cota inferior.

---

## 3. La forma

### 3.1 Dónde vive cada cosa

Paquete nuevo **`engine.collision`**, en **L2** — motor puro, sin plataforma. No
cuelga de `engine.physics` (L3, dinámica de agentes) ni de `engine.spatial` (indexa
puntos, no superficies). Identificadores en inglés (Constitución §5b).

```
engine/collision/
    mesh.py        63  CollisionMesh: SoA de triángulos + clasificación
    grid.py        63  TriangleGrid: inserción por caja XZ, rango Y por celda
    queries.py     64  find_floor / find_ceiling / find_walls
    resolve.py     65  move_and_slide (numpy) + move_and_slide_scalar (Python)
    dynamic.py     66  DynamicMesh: transformada propia, consulta en local
engine/camera/
    follow.py      67  FollowCamera (L3) — devuelve eye/target/up, no matrices
engine/audio/
    decode.py      68  WAV sobre `wave` de la biblioteca estándar (L2)
```

**El 67 no puede vivir en `engine.render`**: importar ese paquete mete `engine.rhi`
en `sys.modules`, y un paquete L2 no podrá tocarlo. `FollowCamera` devuelve
posición, objetivo y vertical; el juego construye la matriz con el `look_to` que ya
existe. Así la cámara se prueba headless y sin frontera de plataforma.

### 3.2 La rejilla, y el parámetro que la decide

**Inserción por caja XZ**: cada triángulo entra en todas las celdas que corta su
proyección. Con eso, `find_floor` a **una sola celda es exacta** — 0 discrepancias
en 40.000 consultas a tres tamaños de celda, verificado dos veces por jueces
distintos. **No hay anillo de vecinas y no debe haberlo.**

Por triángulo se precomputa: los tres vértices, la normal, la constante del plano,
la caja XZ, el rango Y y la clase. Arrays paralelos `float32` C-contiguos.

**Las consultas con radio son otra cosa.** `find_walls` recoge por la **caja del
cuerpo dilatada por su radio**, no por la celda ni por un anillo fijo:

| `r/cs` | una celda | anillo 3×3 | caja dilatada |
|---|---|---|---|
| 0,10 | 6 pares perdidos | 0 | **0** |
| 1,00 | 390 | 0 | **0** |
| 1,50 | 676 | **44** | **0** |
| 2,00 | 967 | **202** | **0** |

El anillo aguanta hasta `r/cs` = 1,0 y se rompe después; la caja dilatada es exacta
en todo el barrido, toca menos celdas (2,1 candidatos por cuerpo contra 4,3) y
**cuesta ×1,803 menos**.

**Se dilata en la consulta, nunca en la inserción.** La inserción dilatada es ×1,68
más rápida y **correcta para exactamente un radio**: una rejilla construida con
margen 0,5 y consultada con radio 2,0 pierde **85 pares en silencio**. Es el modo de
fallo que `collision.py:558-562` ya documentó a base de sufrirlo, y el ×1,68 no lo
compra. Si algún día se dilata en inserción, será con el radio como parámetro
explícito de construcción y un `assert r <= pad` en la consulta.

**`find_floor` lleva `max_drop` declarado**, y `find_ceiling` su `max_rise`. Sin
cota inferior, «el suelo más alto por debajo» hace candidata a toda planta inferior
— los candidatos crecen ×7,2 en la rejilla y ×9,0 en un BVH. La ventana da **×3,01
con 0 discrepancias**.

**La rejilla publica dos observables por consulta**: `candidatos` (predice su coste
casi linealmente, 0,23 ms por candidato a M=1.000) y `max_occupancy` (la guarda del
§2). Sin el segundo, la degradación por celda mal dimensionada no se ve venir.

### 3.3 El camino doble, y la M de cruce

`move_and_slide` existe en dos versiones con la misma semántica:

- **`move_and_slide(points, ...)`**, numpy por lotes, para `M ≥ M_CROSSOVER`.
- **`move_and_slide_scalar(...)`**, Python puro, para `M < M_CROSSOVER`.

**No es una excepción a la Constitución §2 Nivel B: es la norma.** Ese nivel prohíbe
el acceso elemento-a-elemento **a arrays numpy** y lo justifica diciendo que Python
puro es más rápido. A M=1, un subpaso lanza **433 llamadas a numpy para 8 candidatos
útiles** y el camino escalar gana **×21,7**.

**El criterio de desempate se declara**: cuando dos contactos empatan en
penetración, gana **el índice de triángulo menor**. Sin fijarlo, los dos caminos
divergen (el panel midió 2,4e-02 m de diferencia por dos `argmax` que eligen
distinto) y la equivalencia entre ellos deja de ser comprobable.

### 3.4 La resolución

Subpasos acotados por ρ, y **3 pasadas de resolución por subpaso**. Los dos ejes son
independientes: con 1, 2, 3, 4 y 8 pasadas la cuenta de fugas no se mueve, y con k
creciente la penetración residual tampoco.

**La resolución es siempre unificada sobre la unión de todas las fuentes de
contacto, nunca secuencial por plataforma.** Resolver contra A y luego contra B deja
**12,6 cm de dependencia del orden con penetración residual exactamente cero** — un
defecto que ningún criterio de penetración puede ver, y por eso `S7c` trae un brazo
de permutación.

### 3.5 Geometría dinámica

**La consulta se transforma al espacio local de la plataforma** por la inversa de su
matriz. Cuesta O(1) por plataforma contra O(T) de reinsertar, gana entre ×2,95 y
×28,3, y es además **2,4× más precisa a 10 km del origen** porque en local las
coordenadas no crecen. Reinsertar no pierde por la matemática: el **93 %** de su
coste es reconstruir el índice.

**El lote es sobre cuerpos × instancias, no sobre cuerpos.** Cada plataforma
consultada por separado cuesta ~197 µs — el 20 % del listón de `S6` por una sola
plataforma con un solo cuerpo, que es lanzamiento de numpy, no trabajo. Agrupando
las instancias que comparten malla en una sola llamada: **64 plataformas pasan de
7,82 ms a 0,214 ms, ×39,8**, con candidatos verificados idénticos.

**Política de transporte, declarada:**

1. Un cuerpo está **soportado** por la fuente *j* si hay contacto a ≤ `r +
   SUPPORT_SKIN` cuya dirección de salida tiene `ny ≥ SUPPORT_NY`.
2. Entre las soportantes gana la del **punto de contacto más alto**. Empate por
   debajo de `SUPPORT_EPS_Y`: gana el **identificador estable menor**.
3. Se aplica **solo** el delta rígido de la elegida. El mundo estático es una fuente
   más, con delta cero.
4. La resolución de penetración es unificada (§3.4).

**Lo que cuesta no declararla**, medido: acumular los deltas da **402 metros de
desplazamiento en 10 segundos** con una plataforma girando y otra trasladando;
promediarlos, **456 metros**; no transportar pierde el apoyo en el primer frame.

**Declarado como hipótesis, no como hallazgo**: que «el más alto» bata a «el
primero» no se pudo medir — con esfera de r=0,5 el contacto doble solo sobrevive
mientras el escalón es menor de ~2 mm. El argumento es de autoría (no depender del
orden en que el nivel enumera las plataformas), no de medida.

### 3.6 La cámara

`FollowCamera` mantiene un brazo desde el objetivo, amortiguado, y lo **acorta hasta
el primer impacto** contra la malla. Vive en L3, consume `engine.collision`, y
devuelve `eye`, `target`, `up`.

### 3.7 El audio

`decode.py` lee WAV con el módulo `wave` de la biblioteca estándar — cero
dependencias, la lista blanca del Nivel A no se toca. **Dos cosas que el mezclador
obliga a declarar**, porque hoy `Voice.__init__` hace `.reshape(-1)` y un estéreo
entra aplanado e intercalado sin excepción ni contador:

- **Escala**: PCM int16 → float32 dividiendo por **32768**.
- **Downmix**: estéreo → mono por **media de canales**, y la forma de la onda se
  **valida** en el decodificador; una onda de forma inesperada lanza, no se aplana.

---

## 4. Los criterios

Todos falsables, todos con sabotaje que **separa** —el panel demostró que decirlo no
basta—, todos con la metodología del §4 de la Constitución: mediana, dispersión,
estado térmico declarado, `--headless`, **y la máquina sin otros procesos
trabajando**.

`S1` — **La clasificación es exhaustiva y disjunta.**
*Forma fijada*: partición por **tres máscaras independientes**, no `np.select` ni
`if-elif-else` — con esas formas la partición es exhaustiva y disjunta *por
construcción* y el criterio no puede suspender (medido sobre 202.000 normales, pasa
con `>` y con `>=`).
*La malla del banco contiene por construcción* triángulos con normal-Y **exactamente**
en el umbral y a ±1 ULP. Una malla aleatoria no los produce nunca y sin ellos el
criterio es decorativo.
*Falla si*: un triángulo cae en dos clases o en ninguna.
*Sabotaje*: comparación no estricta en el umbral. Tiene que dejar los del umbral
**en dos clases** (medido: 2.000 de 2.000).
*Publica*: cuántos triángulos caen a menos de 1e-3 del umbral.

`S2` — **`find_floor` devuelve lo mismo que la fuerza bruta. Cero discrepancias.**
10.000 puntos × 20 semillas, malla procedimental con voladizos y suelos superpuestos,
a `cs` = 1, 2 y 4.
*Falla si*: una sola discrepancia.
*Sabotaje*: **insertar cada triángulo solo en la celda de su centroide**. Tiene que
dar **≥ 375 discrepancias por 1.000** (medido: 553,6 · 516,5 · 374,9 a cs 1, 2, 4).
*Nota*: el sabotaje del v1 —«quitar el anillo»— **no podía fallar**, porque con
inserción por caja no hay anillo.

`S2b` — **`find_walls` devuelve el mismo conjunto que la fuerza bruta, barriendo el
radio.** `r/cs` de 0,1 a 2,0. Comparación **de conjunto** (pares punto-triángulo), no
del reducido.
*Falla si*: un solo par perdido en cualquier punto del barrido.
*Sabotaje*: recoger de **una sola celda**. Tiene que dar ≥ 5 pares perdidos a
`r/cs` = 0,10 y ≥ 900 a 2,0 (medido: 6 y 967).
*Publica*: los pares verdaderos por punto del barrido — sin ese número, un «0
discrepancias» puede venir de un banco donde no había nada que encontrar.

`S3` — **`find_ceiling` distingue plantas.**
Malla de dos plantas; un punto entre pisos devuelve el techo de **su** piso.
*Falla si*: una discrepancia contra fuerza bruta.
*Sabotaje*: devolver el **máximo global** en vez del más cercano por encima.
*Publica*: el efecto de `max_rise` sobre los candidatos (la ventana da ×3,01 en la
consulta simétrica).

`S4` — **Un cuerpo no atraviesa una pared.**
Constantes del §2. **320.000 pruebas cuerpo-frame** (10.000 frames × 32 cuerpos),
dirección aleatoria **renormalizada a `V_MAX` cada frame**, dentro de una caja
cerrada de triángulos.
*Falla si*: una sola salida.
*Sabotaje*: `k = 1` **a ρ = 0,50**, no en la frontera. Tiene que dar del orden de
**16.000 fugas** (medido: 16.295 de 320.000). A ρ = 1,00 el sabotaje da 1 y no se
vería: por eso el sabotaje se hace donde separa.
*Brazo obligatorio de caída libre*: pozo con `V_MAX_FALL` desactivada. Tiene que
fugar (medido: 48 fugas a 200 m con k=1; 32 a 400 m **con k=2**).
*Control obligatorio*: repetir con recolección por **fuerza bruta**. Si las cuentas
difieren, la fuga es del índice y el criterio está mirando otra cosa (medido:
idénticas, 53/53, 308/308, 605/605).
*Publica*: **ρ**, no «el número de subpasos». El número suelto no dice nada.

`S5` — **La penetración residual, con puerta.**
2.000 cuerpos colocados penetrando caras, aristas y esquinas, verificados **contra
fuerza bruta después de resolver**.
*Falla si*: la residual con `RESOLVE_PASSES` supera **1e-5 m** (medido: 4,470e-07).
*Publica*: la tabla completa por número de pasadas, y el **caos multicontacto** — 3
cuerpos de cada 10.000 divergen hasta 6,76e-2 m entre dos caminos matemáticamente
equivalentes, porque «el contacto más profundo» amplifica 1e-7 hasta 3 cm. No es
defecto de la transformada (reinsertar se aleja igual de la referencia float64):
es del resolvedor, y sin publicarlo se lee como que no existe.

`S6` — **El movimiento cabe en el presupuesto, no solo la consulta.**
*Listones declarados antes de medir*:
- **`M_MOVE` = 16 cuerpos** ejecutando `move_and_slide` completo con k del §2,
  incluyendo **suelo y paredes**: **≤ 1,0 ms**.
- 1.000 cuerpos ejecutando solo `find_floor`: **≤ 0,3 ms**.
*Se mide con la máquina quieta.* Los números del panel están inflados ×1,1–1,9 por
contención y **no valen como puerta**.
*Publica el desglose* —recolección de candidatos / núcleo de penetración /
reducción— en ms y en %. El coste no está en el índice sino en el núcleo (5,63× una
consulta), y sin desglose una escalada futura arrancaría apuntando al sitio
equivocado.
*Publica también*: la M de cruce medida entre los dos caminos, y cuál usa el slice.
*Y publica el objetivo*: el mismo banco a `M = 32`, sin puerta.

`S7a` — **Transporte fiel. Puerta dura, sin gravedad.**
600 frames sobre una plataforma que traslada a ≥ 2 m/s **y** gira a ≥ 1 rad/s, con
gravedad desactivada y el cuerpo a **ρ ≥ 1,0 m del eje de giro** — el radio es
parte del criterio, no detalle del banco: **sobre el eje el delta rotacional es
exactamente cero y ningún sabotaje separa** (medido: 0,0000 contra 0,0000).
*Falla si*: la posición en el marco local deriva más de **1 mm** (el camino correcto
mide 0,013 mm, margen ×77).
*Sabotaje 1*: aplicar solo el delta de traslación. **≥ 100 cm** (medido: 287,67).
*Sabotaje 2*: transportar integrando `v + ω×r` por Euler en vez de aplicar la
transformada rígida. **≥ 5 cm** (medido: 6,82 a ρ=1,5; 10,22 a ρ=1,9). Éste es el
que importa: es el error que una implementación honesta comete de verdad.

`S7b` — **Apoyo con gravedad. Número publicado, sin puerta.**
La misma prueba con g = −9,81.
*Publica*: la deriva, **el control nulo con la plataforma quieta** (medido:
0,00000 cm) y **la misma prueba con la placa sin teselar** (medido: 0,0009 cm). Sin
esos dos controles, los 0,8 cm se leen como error de transporte y son artefacto del
resolvedor: gravedad × teselación, con crecimiento lineal de 0,0904 cm/s.

`S7c` — **Dos plataformas a la vez.**
Dos placas coplanarias en contacto, cuerpo en la costura tocando las dos, 600 frames,
en **tres configuraciones obligatorias**: (i) traslaciones opuestas ±2 m/s; (ii)
misma traslación; (iii) una gira 1 rad/s y la otra traslada 2 m/s.
*Falla si se cumple cualquiera*:
- **C1 — pérdida de apoyo**: un solo frame sin fuente soportante habiendo plataforma
  debajo (medido: `sum`, `mean` y `none` lo pierden en el frame 1 de (i)).
- **C2 — deriva en el marco elegido**: más de 1 cm en 600 frames (medido: `sum`
  deriva 16,7 cm en (ii); la política correcta, 0,2 cm en (iii)).
- **C3 — dependencia del orden**: ejecutar con las **dos permutaciones** de la lista
  de plataformas y comparar; más de **1e-4 m** de diferencia suspende. Es el brazo
  que caza la resolución secuencial — **12,6 cm con penetración residual 0,0000**.
*Sabotaje*: sumar los deltas de todas las plataformas en contacto. **≥ 100 m** en la
configuración (iii) (medido: 402,4 contra 3,8 del camino correcto).
*Publica*: qué fuente eligió la política en cada frame, cuántos frames hubo empate, y
el escalón a partir del cual el contacto doble deja de existir (medido: 2 mm con
esfera de r = 0,5).

`S8` — **La cámara no cruza geometría, y no vive pegada a la nuca.**
El v1 pedía «el punto de vista no está dentro de un sólido», que **no puede fallar**
si la cámara acorta el brazo hasta el impacto, y que además exige un test de
interioridad indefinido sobre malla no estanca. Se sustituye por dos brazos
comprobables:
- **Brazo 1**: el **segmento** cámara-objetivo no corta ningún triángulo. Bien
  definido sin estanqueidad. *Falla si*: un solo frame lo viola. *Sabotaje*:
  desactivar el acortado — tiene que producir frames bloqueados, y se publica cuántos.
- **Brazo 2, con puerta**: la fracción de frames con el brazo acortado por debajo
  del **50 % del nominal** no pasa del **30 %**. Sin este brazo, el criterio no
  distingue una cámara buena de una que vive pegada a la nuca — es la lección del
  *foot locking*, que pasaba con 2,068 % de deslizamiento mientras tapaba un 33,178 %.

`S9` — **Un WAV suena, con la referencia declarada.**
*Declarado antes de medir*: escala **/32768**, downmix por media de canales, y el
slice **monta un dispositivo** (`NullDevice` vale) para que `pop` se llame de verdad
— si no, `underruns` queda en 0 por construcción y esa mitad no arbitra.
*Falla si*: una muestra difiere de la referencia, **o** hay un underrun en 600 frames.
*Sabotaje*: en el **decodificador** —interpretar el orden de bytes al revés—, no
aguas abajo. El sabotaje del v1 desalineaba el índice de lectura de `Voice`, que está
**después** del decodificador: no cambia ni un bit de lo que produjo y tampoco
provoca underruns.
*Y un brazo de forma*: un WAV **estéreo** tiene que salir mono correcto, no aplanado.
Hoy `.reshape(-1)` lo aceptaría en silencio.

`S10` — **El slice existe, se juega, y cada subsistema tiene un observable con suelo
distinto de cero.**
El v1 pedía «un llamante en el ejecutable», y **el subsistema 48 tenía llamante y
emitía 0 deltas durante cuatro fases**. Tener llamante no es la condición.
*Umbrales escritos antes de correr, por subsistema*: `find_walls` devolvió ≥ N
contactos no vacíos; `move_and_slide` hizo ≥ k subpasos en ≥ m frames; la plataforma
transportó al cuerpo ≥ x metros acumulados; la cámara acortó el brazo en ≥ f frames;
el mezclador consumió ≥ b bloques con al menos una voz activa.
*Falla si*: cualquiera queda por debajo de su umbral.
*Se comprueba ejecutando el juego*, no leyendo imports.

`S11` — **La frontera de capas existe de verdad.**
`test_layering.py` nombra los paquetes uno a uno, así que **un paquete nuevo sin su
comprobación no dispara ningún test** y su capa es una afirmación del documento.
*Falla si*: `engine.collision` no tiene entrada propia con su lista de prohibidos —
que incluye `engine.physics`, `engine.render` y `engine.rhi`—, o si `engine.camera`
no tiene la suya.
*Y el trinquete del idioma*: la lista de `test_idioma.py` **solo encoge**.

---

## 5. El orden

1. **63, la malla y la rejilla**, con el oráculo de fuerza bruta escrito **antes**
   que el índice. Es lo que hizo que el raycast de la Fase 11 saliera correcto y son
   diez líneas.
2. **64, las consultas**, con `S2` y `S2b` desde el primer día.
3. **65, el movimiento**, con los dos caminos y su test de equivalencia.
4. **68, el audio.** En mitad de lo difícil a propósito: es corto, independiente, y
   da un frente terminado mientras el grande respira.
5. **66, las plataformas móviles**, con la política y el brazo de permutación.
6. **67, la cámara.** Consume 64; va después.
7. **69, el slice.** Crece desde el paso 2 —un cuerpo cayendo sobre un triángulo ya
   es slice— y se termina al final. **No se deja para el último día**: un producto
   que aparece al final es un producto que no gobernó ninguna decisión.

**`S6` se mide dos veces**: al terminar el 65, para saber pronto si `M_MOVE` cabe, y
al cerrar la fase con el slice montado. Si la primera medida suspende, la fase lo
declara y **no abre la escalada nativa dentro de sí misma**.

---

## 6. Riesgos declarados

La fila que el v1 tenía en primer lugar —«el presupuesto se lo comen los subpasos»—
**era falsa** y se sustituye por la que el panel midió.

| riesgo | mitigación |
|---|---|
| **El núcleo de penetración, no los subpasos.** Una ronda de `move_and_slide` cuesta 5,63× una consulta, y los subpasos escalan lineal (×1,94 al doblar k) | `M_MOVE = 16` declarado, camino escalar por debajo del cruce, y `S6` medido pronto (§5) |
| **El 5,63× se midió sin paredes y con la máquina sucia** | `S6` se remide con la máquina quieta y con las tres consultas. Los números del panel son **cota inferior** |
| **La celda mal dimensionada**: la rejilla cruza y pierde con un 10 % de concentración, y la heurística obvia falla ahí | `cell_size` por p10–p25, `MAX_CELL_OCCUPANCY = 30` como guarda publicada por consulta |
| **La memoria de la rejilla es O(mundo²/cs²)**: 1,57 GB y 40 s de construcción en un mundo de 8.000 unidades con detalle fino | Límite de escala **declarado**. Para el nivel del slice es irrelevante y se dice; el día que apriete, la respuesta es el BVH, no afinar la rejilla |
| **La tentación de bajar a C.** Ahora `S6` produce el banco que el §2 pide, y eso la hace más fuerte | La escalada se abre **en la fase siguiente**, por su orden, y apuntando al núcleo — no al índice. El precedente: la animación ganó 11,6× sin salir de numpy |
| **La tentación de traducir la referencia externa** | Especificación de comportamiento y constantes; el código se escribe aquí. Y su modelo de resolución es un **antimodelo** para `S4` |
| **El slice se queda en demo técnica** | `S10` con observables de suelo distinto de cero, no «tiene llamante» |
| **La fase se llena de «ya que estamos»** (las 100 acciones) | El §1 deja fuera el controlador completo por nombre. Lo que aparezca se anota, no se hace |
| **La máquina** | ×3,09 de sensibilidad a contención, deriva térmica de factor 2 en GPU. Pareado, control nulo, serializado, **y sin otros procesos trabajando** (§4). El panel no pudo cumplir esto último y por eso sus absolutos no son puertas |

---

## 7. Capacidad estimada

El v1 publicó 8.000–12.000 líneas **mezclando un cociente de stock con uno de
flujo**, que es el defecto que decía estar corrigiendo. Rehecho:

- La base es correcta y el panel la contó: `engine.physics` (947) + `engine.spatial`
  (878) = **1.825 líneas**, y hacen menos que esto.
- Producción realista, contando lo que el v1 dejaba fuera de su propia cuenta —
  núcleo de colisión, cámara, audio y slice—: **3.400–4.400 líneas**.
- Cociente de **flujo** de las fases recientes: 3,45× (F15), 3,33× (F16), 8,3× (F17).
  Con 3,33×: **14.700–19.000 líneas** en total.

Es una fase grande, mayor que la 11. **La línea de corte, escrita antes de empezar:**
si hay que recortar, se recorta por el final del orden del §5 —cámara (67) primero,
luego plataformas móviles (66)—, **nunca los criterios ni el slice**. Un subsistema
menos es una fase más corta; un criterio menos es una fase que no sabe si funcionó.

---

## 8. Lo que el panel no pudo medir, y esta fase hereda

Se repite aquí porque un recorte silencioso se lee como cobertura completa, y porque
son las primeras cosas que la implementación tiene que cerrar:

1. **Ninguna medida del panel se hizo con la máquina quieta.** Inflación ×1,1–1,9.
   **Todo absoluto es cota inferior hasta que `S6` lo remida.**
2. **`find_walls` y `find_ceiling` no entraron en ningún banco de coste.** El 5,63×
   del núcleo se midió solo contra `find_floor`.
3. **No hay geometría real.** Todo sintético y bimodal por construcción; una malla de
   artista tiene distribución continua y **el punto de cruce de la rejilla depende de
   esa forma**. La dirección de los resultados es geométrica y no debería moverse;
   las magnitudes sí.
4. **El barrido analítico solo se midió por su aritmética** (2,4–2,6× el núcleo del
   subpaso), sin selección de caso ni degeneraciones: es **un suelo**. Y su `n_iter`
   de 3–4 es hipótesis de literatura — con 2, el cruce bajaría a k ≈ 3,6.
5. **Todo es esfera, no cápsula.** El umbral de 2 mm del contacto doble no se
   extrapola.
6. **«El más alto» contra «el primero»** como política de soporte: no separables en
   este banco. Se elige por autoría, no por medida.
7. **Un BVH nativo** probablemente gane a la rejilla: el BVH de numpy está limitado
   por recorrido, no por candidatos. Hipótesis declarada, no medida — y fuera de
   alcance por §2.
