# Fase 14 — panel del diseño v1

**Seis jueces, 54 hallazgos, 53 con número ejecutado.** Doce pasaron por
refutador; **nueve quedaron refutados o degradados** y tres sobrevivieron
intactos. Reparto de severidad tal como se emitió: **13 bloqueantes, 19 graves,
11 medios, 10 leves, 1 hipótesis** (la única sin número, y marcada como tal por
su propio juez).

| | |
|---|---|
| Jueces | 6, todos con acta |
| Hallazgos | **54**, 53 con número ejecutado |
| Pasaron por refutador | 12 (el 22 %) |
| **Refutados o degradados** | **9** — 4 a «refutado», 4 a leve, 1 a medio |
| Sobrevivieron intactos | **3**, los tres bloqueantes |
| **Sin refutar por recorte** | **20 de gravedad alta** (bloqueantes + graves) |

**El recorte fue mío y estaba declarado**: dos refutadores por juez, y los seis
jueces emitieron entre 4 y 8 hallazgos graves o bloqueantes cada uno. De los que
sí pasaron, **ninguno salió indemne** —o se cayeron o se agrandaron—, así que la
tasa de supervivencia de los otros 20 **no se puede inferir**.

**Y un fallo de instrumento que es mío y hay que escribirlo**: trunqué a 120.000
caracteres el JSON que recibía el sintetizador, así que **el acta entera del juez
`regresión` no llegó a la síntesis** y la de `presupuesto` llegó cortada. Se
recuperaron del diario del panel y están incorporadas aquí. El sintetizador, sin
saberlo, escribió su recuento sobre 42 hallazgos de 5 jueces. Es exactamente el
modo de fallo que esta fase existe para arreglar —un instrumento que no ve lo que
dice medir— cometido montando el instrumento que iba a arreglarlo.

---

## 1. Los bloqueantes que quedan en pie

### B1 — La premisa que sostiene el lote entero es falsa: son 18 bases, no «1 a 3»

*(juez `lote` + juez `regresión`, y el refutador que intentó tumbarlo lo
**agrandó**)*

El §4/52(b) dice que «el número de ticks base distintos entre los N clientes está
acotado por la dispersión del RTT — típicamente **1 a 3**, no 50». Es la frase de
la que cuelga todo: si son pocos, la máscara de cambio global se computa una vez
por base y el eje que se recorre en Python es corto.

**El propio §4/51 la contradice y no me di cuenta.** Si un tick solo es base
usable cuando llegan sus 9 fragmentos, la probabilidad es 0,8⁹ = 0,1342, y de ahí
salen las bases dispersas. Tres mediciones independientes coinciden:

| quién | bases distintas |
|---|---|
| juez `lote` | 18 [12..24] |
| juez `regresión`, 1.000 ticks × 5 semillas | **18 [17..18]** |
| refutador, Monte Carlo 5×300 y fórmula cerrada E = 17,78 | **18 [10..23]**, p90 20 |

**«1 a 3» solo sale con pérdida ≤ 1 % (mediana 2) o con un fragmento (mediana
3).** Y el efecto sobre el criterio, medido pareado:

| B (bases distintas) | cociente lote/bucle | N2 exige |
|---|---|---|
| 1 | 0,039 [0,027..0,051] | ≤ 0,25 ✅ |
| 3 | 0,109 [0,060..0,114] | ✅ |
| **18** *(el que producen los parámetros normativos de la fase)* | **0,549 [0,465..0,618]** | **✗** |

El refutador, con la lectura literal de (b) —máscara sobre las 20.000— lo midió
peor todavía: **1,3104 [1,0846..1,6322] a B=18**, o sea el lote **pierde**. Y con
un control nulo que el diseño no tenía: la variante que recorre solo el CSR es
casi insensible a B (0,7988 → 0,8430).

**El diseño se aprueba a sí mismo montando el banco a B=1 y el producto corre a
B=18.**

### B2 — Las bajas ordenadas rompen N1 por construcción

*(juez `regresión`, sin refutar)*

El §4/52(d) saca las bajas con una diferencia de conjuntos sobre claves `int64`,
y eso las devuelve **ordenadas**. `_diff` las devuelve hoy en el orden de
almacenamiento de la base, que es el **orden del anillo de celdas** de
`within_radius` y no es ascendente. Los `NetId` de baja viajan en el paquete en
ese orden.

```
within_radius, parámetros normativos: members NO ordenados en 50 de 50 clientes
  cliente 0: [995, 1188, 3444, 8777, 9531, 10428, 11733, 13419, 17152, 5078, ...]

base de 12 NetId, se van 5:
  _diff        -> [1188, 8777, 10428, 13419, 5828]   (orden de la base)
  setdiff1d    -> [1188, 5828, 8777, 10428, 13419]   (ordenado)
  paquetes de 40 B, byte a byte iguales: False
```

**N1 —igualdad byte a byte contra el codificador viejo— falla por construcción, y
falla justo por la vía en la que el lote es correcto.**

### B3 — N6 está invertido: el sabotaje pasa y el código correcto suspende

*(juez `criterios`; el refutador montó su propio banco, no pudo tumbarlo y lo
agrandó)*

En la condición exacta de N6 —retraso 2, sin pérdida, 120 ticks, 5 semillas:

```
  CORRECTO (delta contra la reconocida):  0,9339 [0,9332..0,9351]  SUSPENDE
  SABOTAJE (delta contra la ENVIADA):     0,7320 [0,7295..0,7338]  PASA
                                                    umbral 0,85
```

`fallbacks` = 0 en los dos brazos, así que no es CABLE-2 disfrazado. Robusto a
las dos lecturas de «retraso 2» y a la pérdida del 20 %. **Ningún rango se acerca
al umbral.**

Y el arreglo que yo proponía —cambiar el sabotaje— **no basta, y está medido**:
sin pérdida la tasa aplicable vale **1,0000 contra 1,0000** en los dos brazos. El
sabotaje solo se separa con el 20 % de pérdida dentro: 0,8305 [0,7458..0,8475]
contra 0,0168 [0,0084..0,0840], **49×**.

### B4 — N3: el denominador no está especificado y el interés solo ya lo agota

*(jueces `criterios` y `presupuesto`, independientes, ninguno refutado)*

«La colonia real a 20.000» no nombra una configuración, y las que existen
difieren **3,2×–5,9×**:

```
games.colonia 20000 --headless (física ON)  19,686 / 24,309 / 24,743 ms
s27_barrido_escala (sin colisionar)          7,586 ms [6,948..8,224]   -> 3,2x
el otro juez, por frame                     17,038 contra 2,906        -> 5,86x
```

Y lo que decide el criterio, pareado intra-proceso con 48 muestras por brazo:

| | |
|---|---|
| **interés / sim** *(con el delta en CERO)* | **0,8397 y 0,8103** |
| Presupuesto entero de N3 | 0,35 |
| **Delta máximo admisible** | **−9,32 y −9,20 ms — negativo** |

**N3 es inalcanzable aunque el lote funcione perfecto**, porque el 47 no está en
el alcance de la fase. Yo lo admití a medias en el §7 sin poner el número; el
número es que sobra presupuesto negativo.

Y un dato peor, del mismo juez: **el suelo de plataforma es el 70 %, 93 % y
105 % del `sim`** en tres corridas. En una, suelo 26,057 ms > sim 24,743 ms.

Además la población no casa: la colonia a 20.000 **agentes** simula **28.001
entidades en 220×220 (0,578 ent/m²)** contra las 20.000 en 240×240 (0,347) del
banco de red. **1,40× de población y 1,67× de densidad entre numerador y
denominador.**

### B5 — N5 está invertido: el sabotaje aplica MÁS ticks que el correcto

*(juez `criterios`, sin refutar)*

```
lazo real, 300 ticks, 8 semillas
  CORRECTO:   14,83 % [11,33..20,33]   (9 fragmentos/tick)
  SABOTAJE:   21,00 % [18,67..26,67]   (7 fragmentos/tick)
  separación: 0,71x — INVERTIDA
  DEGRADADO (base = acuse-3): 13,50 % [12,33..15,67], 100 % dentro de la banda del correcto
```

El sabotaje gana porque **sus deltas caben en menos fragmentos** y sobreviven
mejor a la pérdida. El estadístico de N5 —tasa aplicada— premia mandar menos, y
mandar mal es mandar menos.

### B6 — N7 suspende al código correcto: el ±5 % por cliente es ruido binomial

*(juez `criterios`, sin refutar)*

Con el oráculo exacto —área del círculo cortado por el rectángulo, cuadratura de
2·10⁶ puntos, error < 1e−9:

| colocación | fuera del ±5 % | sd |
|---|---|---|
| **esquina** | **12/20 = 60,0 %** | 0,0753, p5..p95 = −11,00 %..+13,38 % |
| **filo** | **102/260 = 39,2 %** | 0,0554 |
| centro | 38/250 = 15,2 % | 0,0366 |

En **agregado** la desviación es +1,54 % (esquina) y +0,89 % (filo): el código es
correcto y el criterio lo suspende por cliente. Y `expected_views` ni siquiera
toma la posición del cliente.

### B7 — Las altas se pierden en silencio: la máscara global no las ve

*(juez `regresión`, sin refutar. **No estaba en ningún otro acta**)*

«El qué cambió es del mundo, no del cliente» solo es cierto para los **cambios**.
Una entidad que no cambió nada pero que **entra** en el interés de un cliente
tiene que viajar igual —hoy `_diff` la marca con `changed = ~known`— y una máscara
global `changed[members]` **no la ve**. El §4/52(d) solo nombra las bajas.

```
20.000 entidades, 50 clientes, 71,7 % móvil, latencia 2, 30 ticks
  altas nuevas-para-el-cliente:        63.436
  de ellas SIN cambio global:           4.707  = 7,42 %
  por cliente y tick:                    3,36 entidades que NUNCA se mandan
```

Son fantasmas al revés: entidades que el cliente debería ver y no materializa
nunca, y **ningún error las nombra**.

---

## 2. Lo que quedó refutado, con el número del refutador

- **«el 6× no sale, son 4,3–5,0×»** → **refutado**. En el régimen del que sale el
  14,2 ms heredado, lote byte a byte idéntico verificado, 6 corridas pareadas:
  **0,0932 · 0,1041 · 0,1078 · 0,1105 · 0,1169 · 0,1179** (8,5–10,7×), todas por
  debajo del 0,169 que el 6× exige. El 0,199–0,23 del juez se reprodujo
  exactamente con la variante *sort-bound* (`np.isin`/`argsort`) y **desapareció
  al sustituir la pertenencia por tabla booleana, sin cambiar un byte de salida**.
- **«las bajas son el 77 % del coste»** → **refutado**. Cinco implementaciones
  equivalentes (|bajas| = 1.825 idéntico en las cinco): `setdiff1d` **25,3 ms**;
  `isin` 5,66; `searchsorted` 1,07; **máscara booleana global 0,356
  [0,300..0,488]**. La máscara es **65–71×** más barata que la variante que el
  juez eligió. Y el arreglo que él proponía —mantener `members` ordenado— resulta
  **3× peor** que la máscara.
- **«el muro es el envío»** → **refutado, degradado a medio**. En cociente
  pareado el encode vale **2,147×** el camino de envío entero con socket real y
  **4,539×** con `LocalLink`. Sobrevive como medio con causa local:
  `Connection.send` ×50 cuesta 6,8–10,6 ms que el §4 no presupuesta, porque
  **`ack_bits()` se recalcula dentro del bucle de fragmentos** (32 iteraciones ×
  477 fragmentos/tick). Izarlo lo deja en **0,376× [0,203..0,476]**.
- **«el 51 no compra bytes»** → **refutado, degradado a leve**, y con un dato
  nuevo que va en la dirección contraria: contra el cliente **mentiroso** el 51
  cuesta **+6,41 %** de bytes (1,0641). Ése es el precio de cerrar CABLE-2, y hay
  que escribirlo.
- **«N6 es inalcanzable porque el 51 empeora la base»** → **refutado, degradado a
  leve**. Con matriz de pérdida compartida entre brazos, el 51 es **exactamente
  neutro**: diferencia **0,000000 en las 5 semillas**, C/B = 1,000000. Todo el
  empeoramiento es del régimen de pérdida. Sobrevive solo la frase de N6 «superarlo
  depende de que 51 mejore la base usable», que es **falsa**.
- **«N1 es inalcanzable por construcción»** → **refutado**. La divergencia se
  reproduce (61,3 % a 9 fragmentos) pero mide 51-OFF contra 51-ON, no lote contra
  bucle: `acked_tick` es **argumento** de `encode`, así que la base es entrada
  compartida. Control nulo con base inyectada: **2.400/2.400 paquetes byte a byte
  idénticos**.

*(Nota: B2 —el orden de las bajas— sí rompe N1, y por otra vía. Los dos hallazgos
no se contradicen: uno mide la base, el otro el orden.)*

---

## 3. Los graves que no llegaron a refutador

De los 20 sin refutar, los cuatro que más cambian el diseño:

**G1 — La memoria del §52(a) está invertida.** Comparé dos **topes** que ninguno
de los dos esquemas alcanza. En el régimen observado:

```
  len(_pending) por cliente:  mediana 3, máx 3   (MAX_PENDING=80 nunca se roza)
  por-cliente, los 50 juntos: 2,07 MiB   (mediana 4,7 MiB, pico 7,3 bajo pérdida)
  foto de mundo:              mediana 14,3 MiB, pico 32,9 MiB   (tope 38,15)
  cociente mundo/por-cliente: 3,05x PEOR
```

La razón está en la poda: un `_pending` por cliente se vacía en cuanto **ese**
cliente acusa; una foto de mundo no se puede tirar hasta que **ninguno** de los 50
la necesite — y el §51 hace que un cliente pase decenas de ticks sin base usable.
El argumento que sobrevive a la medida no es «menos memoria», es **«memoria
independiente del número de clientes»**.

**G2 — N4 está en rojo antes de empezar, y no lo declaré.** El §3 añade la
latencia de acuse de 2 ticks; eso hace saltar por sí sola la vuelta atrás de
CABLE-2, **con cero pérdida y un acuse perfectamente veraz**:

```
  300 ticks x 50 clientes, latencia 2, pérdida 0 %, acuse veraz
    interior:  fallbacks mediana 151 [134..160]  = 1,01 %
    filo:      fallbacks mediana 532 [461..667]  = 3,55 %   <- donde N7 obliga a ponerlos
    latencia 0: 0
```

Y el vigilante está mal elegido: `fallbacks` **cae 720×** mientras la fracción de
fotos **sube** 7 puntos. Se mueve en la dirección opuesta al daño.

**G3 — El alcance del acuse no llega.** `ACK_WINDOW = 32` → 33 secuencias;
`_prune` guarda 40. Alcance hacia atrás: **3,67 / 4,44 ticks a F=9**, 1,83 / 2,22
a F=18. Con la latencia normativa de 2 ticks, a F=14 la ventana útil mide **0,36
ticks**. Medido: el 51 encuentra base usable en **131,5/300 ticks a F=9** y
**22/300 a F=14**, contra 298/300 del camino de hoy. Hacen falta ~90 secuencias
de memoria contra las 32 de hoy.

**G4 — CABLE-4 queda sin cubrir, y N1 no lo ejercita nunca.** La guarda es
`base_ids.size == 0`; con una foto de **mundo** la base tiene 20.000 filas
**siempre**, así que la guarda queda muerta y el estado peligroso se traslada a
«la rebanada base del cliente *i* está vacía». Medido: **0 vistas vacías en 3.000
pares cliente-tick**, mínimo 554 en el interior y 149 en el filo. **N1 ejercitaría
esa ruta exactamente 0 veces.**

---

## 4. Lo que el panel NO pudo medir

- **20 hallazgos de gravedad alta sin refutador** (recorte de 2 por juez,
  declarado en el log de la corrida). Todos los que pasaron o se cayeron o se
  agrandaron; la supervivencia de los otros 20 no se puede inferir.
- **Un acta entera no llegó a la síntesis por truncación mía** (`regresión`), y
  otra llegó cortada (`presupuesto`). Recuperadas del diario e incorporadas — pero
  el sintetizador razonó sin ellas.
- **La única hipótesis sin número del panel**: el prototipo del lote indexa la
  foto de mundo **por posición** y da por buena una correspondencia índice→`NetId`
  estable entre ticks, cuando el `_diff` real hace `argsort` + `searchsorted` por
  cliente **precisamente porque el ECS borra con swap-remove**. El coste del
  remapeo global no se midió. **Todos los cocientes del lote son, por tanto, cotas
  optimistas en un mundo con bajas.**
- **Contradicción sobre F (fragmentos por paquete), no resuelta**: tres jueces que
  ejecutaron el codificador real midieron **10.675 B / 11.116 B → 10 fragmentos**;
  el juez `acuse` derivó **15.466 B → 14** de 618×25+16. Los que corrieron el
  código dicen **F ≈ 10**. La v2 no puede escribir «≥ 9».
- **Ningún absoluto de esta sesión es publicable.** El mismo brazo `bucle` a 50
  clientes dio **34,9 / 44,9 / 51,9 / 58,6 ms** en corridas sucesivas de un juez,
  **2,3×** en otro, y **82,176 ms con rango [10,317..171,965] — 16,7× dentro de
  una sola corrida** en un tercero.

---

## 5. Veredicto sobre las dos predicciones falsables del §5

### (a) «el lote baja el delta de 14,2 ms a ≤ 2,4 ms» — **NO CONFIRMADA**

Cuatro mediciones pareadas del mismo cociente, todas con salida byte a byte
verificada, y todas incompatibles porque **miden regímenes distintos**:

| condición | cociente lote/bucle |
|---|---|
| mundo estático (el de `TestC7`, de donde sale el 14,2 ms), tabla booleana, B=1 | **0,093–0,118** → 1,56 ms |
| mundo estático, pertenencia *sort-bound* (`np.isin`) | 0,2282 [0,1450..0,3335] |
| mundo moviéndose 71,7 % (el de `TestC4`) | 0,2955 [0,2010..0,3630] / 0,2344 |
| mundo moviéndose, misma primitiva en los dos brazos, B=1 | **0,6753 [0,5211..0,8541]** |
| **ídem, B=18** *(el régimen normativo)* | **1,3104 [1,0846..1,6322]** — el lote PIERDE |
| partida «qué cambió» aislada, B=18 | 0,549 [0,465..0,618] |

Los extremos ejecutaron bien; miden cosas distintas. Y **el número heredado está
tomado en un régimen que no es el del producto**: el banco del que salen los
14,2 ms manda **800 B/tick para 50 clientes = 16,0 B/cliente = 0,9 filas de una
vista de 631**. Es decir, mide el coste de decir «no ha cambiado nada». Con el
mundo moviéndose el mismo banco manda **387.467 B/tick**.

### (b) «si el residuo por cliente domina, el muro no era el que digo» — **TUMBADA por adelantado**

Cuatro mediciones independientes: **3,3–6,1 %**, **3,9–4,3 %**, **4–5 %**, y
**0,79 % [0,71..0,87]** contra el bucle entero. El riesgo del §7 «puede dominar —
sin medir» **se cierra antes de escribir una línea**.

Y el panel dice **dónde sí está el coste**, que no es donde el diseño señala:

```
  searchsorted / pertenencia:  1,8577 ms [1,0623..2,0888]
  dos sorts:                   0,6938 ms [0,6629..0,8875]
  bajas:                       1,3810 ms [1,0973..2,0702]
                               ---------------------------
                               ~4,6 de ~5,3 ms
  reunir las columnas (lo que el §4/52(c) señala):  0,0297 + 0,0151 = 0,8 %
```

**El diseño apunta a la partida que cuesta el 0,8 %.**

---

## 6. Qué tiene que cambiar en la v2

1. **§4/52(b): elegir entre el 51 y el 52.** El 0,8^F del §51 implica **18 bases
   [10..23]**, no «1 a 3». O el servidor **impone base común** —declarando el
   coste en bytes de las fotos a los rezagados—, o (b) deja de recorrer las 20.000
   y recorre el CSR. **B pasa a parámetro normativo de N2.**
2. **§4/52(c): las altas.** La máscara de filas a mandar es `changed[members] |
   altas`, no `changed[members]`. El punto (d) produce **las dos** direcciones de
   la diferencia de CSR.
3. **§4/52(d): restituir el orden de las bajas** —un `argsort` de vuelta sobre las
   posiciones del CSR base— y contabilizarlo. Nombrar la implementación: **máscara
   booleana global (0,282–0,356 ms)**, no `setdiff1d` (18–25 ms). Y anotar que el
   CSR **no viene ordenado**.
4. **§2: retirar la analogía con `global_poses_many`.** Está medido que el coste
   del lote **sigue creciendo lineal en clientes**: 10 → 2,498 ms · 50 → 12,516 ·
   100 → 22,238 · 200 → 59,974 (0,250 / 0,250 / 0,222 / 0,300 ms por cliente).
   N2 se enuncia como lo que su umbral mide.
5. **§3: fijar el `sim` por comando**, no por nombre: sistemas, física ON/OFF,
   unidad = **tick de red de 50 ms**, población y densidad iguales a las del
   numerador, y publicar `suelo_p50_ms` al lado (hoy el **70–105 %** del `sim`).
6. **§3: fijar F midiendo** —tres bancos con el codificador real dan **10**— y con
   él la probabilidad real de tick entero.
7. **§3: añadir «fracción que cambia por tick = 71,7 %» como normativo**, y
   **re-medir los 14,2 ms bajo él** antes de fijar ningún presupuesto.
8. **§4: abrir partida de envío con presupuesto** y declarar **sobre qué enlace**
   se mide: entre `LocalLink` (0,233 ms) y socket real (6,5–11,5 ms) hay **28×**.
9. **§4/51: declarar el alcance del acuse** como parámetro normativo (hacen falta
   ~90 secuencias contra las 32 de hoy), o publicar la tasa de foto forzada.
10. **N6: incorporar la pérdida del 20 %** como condición normativa, o declararse
    medición sin sabotaje. Sin pérdida no discrimina (1,0000 vs 1,0000).
11. **N5: cambiar el separador** de «tasa aplicada» a **divergencia acumulada** con
    umbral, y añadir el brazo degradado como tercer sabotaje.
12. **N7: aplicar el ±5 % sobre la media de los k clientes** y sustituir el oráculo
    por conteo de fuerza bruta.
13. **N4: definir «camino sano» con tasa**, no con cero, y cambiar el vigilante a
    «fracción de paquetes que salen como foto» + `dropped_bases`.
14. **N1: declarar que la base va inyectada** (mismo tick base, mismas columnas,
    mismo conjunto de interés) y **canonizar el orden de las bajas** en los dos
    brazos. Con eso es ejecutable: control nulo **2.400/2.400 idénticos**.
15. **N2: regla de publicabilidad y umbral coherente.** Los 2,4 ms sobre 14,2
    exigen **0,169**; N2 pide 0,25 (48 % por encima). El control nulo bucle/bucle
    mide **0,9967 [0,9436..1,1847]** y **1,0604 [0,6744..1,4088]**: dispersión de
    ±18 % a ±40 %. Si la banda cruza el umbral, **sin veredicto**.
16. **§5: convertir la primera predicción en cociente pareado**, porque los
    absolutos de la F13 no reproducen: interés **13,16–14,27 ms** contra 4,7
    heredados (2,8–3,0×), delta **43,38–46,76** contra 14,2 (3,1–3,3×), con el
    denominador **dentro** de su banda. Y **cerrar la segunda predicción: el
    residuo es el 0,8–6,1 %, refutada antes de empezar**.
17. **§7: nombrar los tests que hay que reescribir.** `DeltaEncoder` **se conserva**
    —es el oráculo de N1 y el brazo A de N2, no puede borrarse—, el alcance real
    son **30 tests de 31** en dos ficheros (14 vía el ayudante `_montar`), y
    `test_una_base_vacia_no_revienta` hay que reescribirlo contra la rebanada
    vacía, que es donde el estado se alcanza de verdad.
18. **§5b: el pseudocódigo va en inglés.** `key = client * n_entities + entity`,
    `base_view`, `current_view`. Y decir que **el trinquete de idioma no cubre este
    vocabulario** —`n_entidades`, `vista_base`, `clave`, `lote`, `bajas`,
    `cambiado`: **ninguno detectado**— así que aquí la §5b se verifica leyendo.
19. **Forzar `np.int64` en la clave.** No desborda por la fórmula sino porque el
    `owner` sale de `np.repeat(np.arange(K))`; `(int32) * (int 20000)` da **int32**
    en numpy 2.5.1 y desborda a 107.374 clientes.
20. **Deuda que la fase se lleva gratis, medida, y que vale más que el lote
    entero**: quitar `np.isin` de `delta.py:213` a favor de `searchsorted`
    (**11,91 ms → 0,90 ms** sobre 30.900 elementos) e izar `ack_bits()` fuera del
    bucle de fragmentos (**0,376×**).
