# Fase 23 — acta del panel sobre el diseño v1

Cuatro jueces, todos ejecutando, **ninguno cronometrando** (restricción heredada
de la Fase 22: tres refutadores midiendo a la vez dispararon la dispersión de
esta máquina a 2,04 contra una frontera de 1,30). Los tiempos los tomé yo en
serie; el resto son conteos, ocupaciones, ángulos y distancias deterministas.

**Veredicto: el v1 se equivoca en su decisión más cara, en su premisa central, en
tres de sus números y en cuatro de sus siete criterios.** Es una destrucción
mayor que la del v1 de la Fase 22.

---

## 1. Lo que refuté yo mismo, ejecutando

Sesgo por defecto: refutado si hay duda. Lo de abajo **sobrevivió**.

### 1.1 Mis tres números estaban mal

    COL_TRI( : 785   COL_TRI_SPECIAL( : 94   TOTAL: 879
    suma declarada por los COL_TRI_INIT: 879

Mi `grep` no contaba `COL_TRI_SPECIAL`. **Un 10,7 % bajo**, y ese numerador entra
en `V3`. Peor: la tabla de tipos del propio §1 sumaba 879 mientras su titular
decía 785 — **el documento se contradecía consigo mismo** y no lo vi.

`SURFACE_WATER` tiene **cero referencias** en todo el `src/` de la referencia.
Escribí «el foso es `WATER`» como justificación mecánica y es falso: son suelo
corriente, y el nivel del agua sale de `gEnvironmentRegions`, no del triángulo.
Y me dejé `NOISE_SLIPPERY` fuera de la lista de cinco.

### 1.2 `R5` está verde sobre un defecto que introduje en la Fase 22

    al pintor (estatica)      : 680 triangulos
    colisionan y NO se dibujan:  32 triangulos  (4,5 % de la escena)
    R5 compara mundo[malla] contra mundo[grid].mesh -> las DOS son la estatica

La plataforma móvil del subsistema 79 entra en el mundo de colisión y **no la
dibuja nadie**. Mi riesgo 1 estaba en tiempo verbal equivocado: no es que el
defecto «se vuelva posible con dos mallas». **Ya pasa**, desde la fase anterior, y
ningún criterio lo cubre.

### 1.3 La rejilla ya está rota con la colisión REAL, antes de tocar los gráficos

    MAX_CELL_OCCUPANCY = 30

    castle_grounds     879 tri   ocup_max  54   FALLA
    bob               1060 tri   ocup_max  54   FALLA
    wf                 640 tri   ocup_max  47   FALLA
    ttm               1392 tri   ocup_max  58   FALLA
    hmc               2080 tri   ocup_max  49   FALLA
    bbh               2150 tri   ocup_max  61   FALLA
    ccm               1067 tri   ocup_max  56   FALLA
    castle_inside     2019 tri   ocup_max 102   FALLA

**8 de 8.** Con colisión pura, de cientos o pocos miles de triángulos — el tamaño
exacto que mi diseño usaba como razón para **no** abrir el subsistema espacial.

Y hay un **suelo que ninguna celda baja**: cuántas cajas XZ de triángulo cubren un
mismo punto.

    nivel            suelo por CAJA   por huella EXACTA   ganancia
    castle_grounds         16                 5            x3,20
    bob                    38                 6            x6,33   insatisfacible
    castle_inside          25                 6            x4,17
    bbh                    30                12            x2,50   insatisfacible

En `bob` y `bbh` el suelo está en o por encima de 30: **ninguna parametrización de
rejilla uniforme puede cumplir la puerta, nunca**. Pero la columna de la derecha
dice que la causa **no es la geometría, es la política de inserción**: la rejilla
mete cada triángulo en las celdas que toca su **caja**, no su **huella**.

`MAX_CELLS` es además un muro literal, no una degradación:

    celda 0.0879 -> 3.998.979 celdas, ocup 35
    celda 0.0800 -> ValueError  ->  el nivel NO CARGA

### 1.4 El producto no simula una cápsula: simula una esfera

    closest_contact_capsule, llamantes:
      src/engine : resolve.py (su propio modulo)
      games      : NINGUNO
      tests      : test_capsula.py, test_capsula_coste.py, test_u2_sin_numpy.py

**El subsistema 80 de la Fase 22 está entregado y sin llamante.** `U6` y `U7`
arbitran —eso lo verifiqué en su fase— pero arbitran sobre una pieza que el
producto no toca. Es el patrón del subsistema 48 en trabajo que cerré ayer.

Consecuencia sobre este diseño: mi §1 ancla la escala del mundo en
`BODY_HEIGHT = 1.8`, **un número que el cuerpo simulado no usa**. Con el cuerpo
real —esfera de 1,0 m— la conversión es 1 u = 0,00625 m y la explanada mide
**102,4 × 59,1 × 93,1 m**, no 184,3 × 106,3 × 167,6.

### 1.5 No hay rozamiento ni límite de pendiente

    deriva SIN entrada, 3 s:
      pendiente  0,2 grados ->  0,282 m
      pendiente  2,0 grados ->  2,816 m
      pendiente  9,5 grados -> 13,142 m

    pendiente que el cuerpo SUBE andando a 6 m/s:
      30 -> SUBE    60 -> SUBE    80 -> SUBE    86 -> bloqueado

*(La fila de 88° de mi arnés salió «SUBE» por un artefacto: el cuerpo se salió de
la rampa. No la cuento.)*

`NORMAL_Y_FLOOR = 0.01` hace suelo a todo lo que no sea vertical, y **no hay un
segundo umbral de gameplay**. En la referencia, `mario_floor_is_steep` compara
contra cos(30°) y **267 de 462 suelos de la explanada (57,8 %) lo superan**.

Consecuencias sobre los 184 m, y son de juego, no de motor:

- **La escalinata es decorado.** Se sube la colina en línea recta por la ladera de
  61,5° que tiene al lado.
- **No se puede estar quieto.** El césped real de la referencia tiene 0,2°.
- **Y vacía el subsistema 82**: `VERY_SLIPPERY` (78 tri) y `NOT_SLIPPERY` (130)
  no se distinguen cuando el mundo entero ya es hielo. Abrir 82 sin umbral de
  pendiente ni rozamiento es transportar una etiqueta que ningún llamante puede
  honrar — otra vez el subsistema 48.

---

## 2. Los hallazgos que NO refuté, y quedan como del panel

No los ejecuté yo por presupuesto. Van con esa marca.

| Hallazgo | De quién | Qué dice |
|---|---|---|
| El id de superficie **no puede implicar una clase**: la referencia parte floor/wall/ceiling por `normal.y` contra ±0,01 —**el mismo número que nuestro `NORMAL_Y_FLOOR`**— y el tipo sólo mueve el umbral de resbalón | J2 | Convierte «dos fuentes de verdad» en «una fuente y un parámetro». Es la mejor idea del panel |
| **126 tipos vivos** en el juego entero, hasta **82 en un solo nivel** (castle_inside). No los 10 de la explanada | J2 | El canal es uint8, y el número que lo decide no es el de §1 |
| El canal debe ir **por submalla sobre la malla de COLISIÓN**: 0,046 B/tri contra 12,796 del atributo de vértice. **Y por tanto 82 depende de 81**, que el v1 lista como independientes | J2 | ×278, y una dependencia que el §3 no declara |
| El 1,65 % de los triángulos lleva **parámetro de 16 bits** además del tipo (`COL_TRI_SPECIAL`) — **10,7 % en castle_grounds** | J2 | El canal no es un escalar |
| `SupportContact` **no lleva índice de triángulo**, así que `V5` no es implementable como está escrito | J2 | Y hace falta el par (fuente, triángulo): el índice suelto no identifica nada con fuentes dinámicas |
| Un triángulo degenerado **descoloca** un array de ids paralelo: `CollisionMesh` compacta y no publica la máscara | J2 | Mudo hasta que un exportador produzca uno |
| El cociente colisión/render varía **×3,3 entre niveles reales y en las dos direcciones** (lll 2,264 · hmc 0,691) | J1 | Mi premisa «hoy coinciden, mañana la visual crece» es falsa |
| Con dos mallas, un desfase de **25 cm** pasa `S10` entero en verde | J1 | «Amendar `R5`» no basta: hace falta nombrar el sustituto y su sabotaje |
| El mecanismo de `extras` **no basta**: `marked()` prueba presencia de clave y no rol; `import_glb` funde la escena entera y tiene 61 referencias en 15 ficheros; `MeshAsset` exige `VERTEX_FLOATS = 8` | J1 | Tres cambios de motor que el §3 daba por cableados |
| **Ocupación y candidatos por consulta se mueven en direcciones opuestas**: perseguir `V3` multiplica los candidatos medianos ×4,5 y el p99 ×2,7, y sigue fallando | J3 | `V3` mide la magnitud equivocada |
| La salida barata **no es un BVH**: rasterización conservadora al insertar. Entradas −33 % a −55 % | J3 | Pero 14 de 16 siguen fallando a la celda sugerida, y **bbh no pasa nunca** |
| `nbytes_estimate` subestima hasta **×4,99** (no cuenta `_counts`, cobra 8 B por entero de Python) | J3 | «La copia es el precio, y se declara» declara la quinta parte |
| **`y_bounds_of` tiene cero llamantes** (verificado por mí: 0 en games, 0 en tests) | J3 | Subsistema 48 dentro de la propia rejilla, a 8 B × celdas |
| El subsistema 82 **no alivia** la rejilla: filtrar no-sólidos baja la ocupación de 54 a 50 y en cinco niveles no la mueve | J3 | Refutación de una hipótesis que yo tenía |
| Las **constantes de movimiento** están al 55–78 % de la referencia, y **ningún factor de escala del mundo arregla las dos** | J4 | Ver §3 |
| **`V2` no puede llegar**: 1.200 frames a 6 m/s son 120 m; la explanada mide 184,3. Y `FRAMES_POR_TRAMO = 220` = 22 m, así que el guion avanzaría **por caducidad** | J4 | La precondición que escribí es prosa sin un brazo que la ejerza |
| **`V1` le atribuye a `R3` un defecto que no tiene** —`R3` ya lee profundidad— y propone el brazo que `R3` midió como **no discriminante**: cobertura 51,54 % (nivel) contra 69,55 % (triángulo gigante), el control cubre MÁS | J4 | Lo único que separa son los saltos internos: 1,0647 % contra 0,0000 % |
| **`V6` es tautológico**: sus tres números salen del mismo fichero del que el generador va a copiar | J4 | Hay que partirlo en caja (honesto) y alcanzabilidad (lo que el director pidió) |

## 3. Las constantes de movimiento, medidas contra la referencia

| Magnitud | Referencia | Nuestro | ratio |
|---|---|---|---|
| Velocidad de carrera | 10,800 m/s | `VELOCIDAD` 6,0 | **0,556** |
| Salto vertical v₀ | 14,175 m/s | `SALTO` 8,0 | **0,564** |
| Gravedad | 40,500 m/s² | `GRAVEDAD` 18,0 | **0,444** |
| Altura de salto / altura del cuerpo | **1,250** | **0,969** | 0,775 |
| Escalón sin saltar / altura del cuerpo | 15,6 % | 26,7 % | 1,71 |
| Pendiente que resbala | 30° | **ninguna** (86° medido) | — |

**No hay un factor de escala del mundo que arregle salto y velocidad a la vez**:
por salto habría que encoger la explanada a 142,8 m, por velocidad a 102,4. El
desajuste está en las constantes, no en el tamaño del nivel.

Para que las tres razones den 1,00 con la explanada de 184,3 m:
**`GRAVEDAD = -40.5`, `SALTO = 13.5`, `VELOCIDAD = 10.8`.** Con ellas el alcance
del salto sale 7,20 m, el mismo que el de Mario en carrera, y `ρ` sigue sano
(k=2, ρ=2,0 ≥ 1,2).

## 4. Lo que el panel deja decidido, y lo que no

**Decidido por medida** — va al v2 sin discusión:

1. El subsistema espacial **se abre**. Su alcance mínimo medido es cambiar la
   política de inserción (huella exacta en vez de caja) y redimensionar la celda
   contra **candidatos por consulta**, no contra ocupación.
2. `V3` deja de medir `max_occupancy` absoluta.
3. `V1` hereda el brazo de **saltos internos de profundidad**, no el de rango, y
   su saboteador es **el triángulo gigante**.
4. `V6` se parte en dos.
5. `V2` deriva sus frames de la longitud del recorrido, con un brazo que suspenda
   si algún tramo avanzó por caducidad.
6. El id de superficie **no puede implicar una clase**.
7. El subsistema 82 **depende del 81**.

**Decisiones que son del director** — el v2 no las puede tomar solo:

- **Cablear la cápsula**, o declarar que el cuerpo es una esfera y reescribir la
  escala del §1. Cambia el criterio de escalón un −21 % y cambia el tamaño del
  nivel que el subsistema 83 genera.
- **Umbral de pendiente y rozamiento**: sin ellos la explanada no tiene topología
  y el subsistema 82 no tiene llamante posible. El v1 los declaraba «juego» y el
  panel demuestra que la mitad es motor.
- **Las constantes de movimiento.** Cambiarlas a las de la referencia altera la
  sensación del juego que ya existe y todos sus observables.
