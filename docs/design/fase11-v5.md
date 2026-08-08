# Fase 11 — El motor deja de ser una demo técnica (v5)

**Diseño v5.** Corrige los diez bloqueantes del
[panel de la v4](fase11-v4-panel.md). **Alcance mantenido por decisión del
director** — con la advertencia de §9, que va escrita porque el panel trajo
evidencia en contra.

Historia: [v1](fase11-v1.md) rechazada · [v2](fase11-v2.md) · [v3](fase11-v3.md)
· [v4](fase11-v4.md) rechazada · **v5**.

---

## 1. La tesis, y hasta dónde llega

> **Hoy este motor no puede hacer un videojuego, y la razón no es el
> rendimiento.** Es que nada puede girar.

Verificado: `src/engine/render/vertex.py:47` — `instance_world(pos, ipos) = pos *
0.5 + ipos`. Tres floats por instancia, escala **0,5 constante metida en el
WGSL**, sin rotación y sin jerarquía.

**El panel objetó que esa tesis explica 4 de los 17 subsistemas, y tiene razón.**
La corrección no es inflar la tesis: es admitir que la fase tiene **dos mitades
con dos razones distintas**, y que eso es una decisión de alcance, no una tesis.

| Mitad | Razón | Subsistemas |
|---|---|---|
| **Poder representar un mundo que se mueve** | nada gira, no hay raycast, no hay animación | 21, 22, 23a, 23b, 24, 25, 26, 27, 28 |
| **Que quepa y se pueda comprobar** | 8,0971 ms contra 6,0 a la escala declarada; tres deudas de instrumento medidas | 16–20, 29, 30, 31, 32, 33 |

Las dos mitades **no comparten tesis, comparten calendario**. Está dicho.

---

## 2. Los subsistemas

El panel encontró que faltaba uno (el dibujo indirecto) y que otro eran dos (el
importador y el skinning son trabajos distintos). **Partirlo no añade trabajo:
lo hace visible.** El alcance es el que el director fijó; contado honestamente
son **diecinueve piezas**.

| # | Subsistema | Unidad |
|---|---|---|
| 16 | `engine.native` — frontera, carga, degradación a Python puro | U1 |
| 17 | Colisión nativa — el kernel medido, promovido a `src/` | U1 |
| 18 | Construcción — script reproducible, artefacto fuera de git | U1 |
| 19 | `asignar_objetivos` medido por dentro | U1 |
| 20 | Consulta `nearest` nativa | U1 |
| **21** | **Transform completo** — rotación y escala, en **tres streams** | U2 |
| **22** | **Física de juego** — velocidad, masa, gravedad, raycast | U2 |
| **23a** | **Importador de esqueletos y clips** — nodos, skins, animaciones, tercer tipo de asset, relación 1:N | U3 |
| **23b** | **Skinning en GPU** — con el bump de layout, en su propio commit | U3 |
| **24** | **Partículas GPU-driven** | U3 |
| **33** | **Dibujo indirecto en la RHI** — *el que faltaba* | U3 |
| **25** | **Escenas y prefabs** — incluye `World.clear()` y reciclado de índices | U4 |
| **26** | **Entrada de juego** — gamepad y mapeo de acciones | U5 |
| **27** | **Audio de juego** — atenuación por distancia (**buses y música fuera**) | U5 |
| **28** | **Tiempo de juego** — pausa por partición del `Schedule` | U5 |
| 29 | Lectura de backbuffer | U6 |
| 30 | Readback asíncrono del picking | U6 |
| 31 | Estado de módulo declarable (cierra C5(d) de la Fase 10) | U7 |
| 32 | Barrido de escala y techo | U7 |

**Recortes de contenido que el panel forzó:**

- **«Buses y música» sale del 27.** El panel midió que la música choca con el
  invariante del ADR-0007 §3 (ningún hilo retiene el GIL más de un plazo de
  bloque): PCM crudo son **65,9 MiB por 3 minutos estéreo**, y eso es una
  decisión de cocinado con criterio propio. Queda la atenuación, que sí es
  pequeña y sí está autorizada.
- **La aserción que liga los cuatro `VERTEX_FLOATS`** entra como prerrequisito de
  23b. Hoy están en cuatro espacios de nombres **sin nada que los ate**, y el
  panel demostró que subirlo a 16 a medias tumba 15 de 50 tests **sin avisar**.

**Trabajo que estaba escondido y ahora está listado:** el 25 incluye
`World.clear()` y el reciclado de índices en `spawn_batch` (hoy
`alloc_fresh_block` **ignora la free-list a propósito**); el 28 incluye la
partición del `Schedule` en simulación e interfaz.

---

## 3. Dependencias

```
21 transform ──┬─→ 22 física de juego      (normales de contacto)
               ├─→ 23b skinning            (el hueso necesita dónde aplicarse)
               ├─→ 24 partículas           (orientación del quad)
               ├─→ 25 prefabs              (un prefab lleva transform)
               └─→ 27 atenuación           (el oyente necesita posición)

23a importador ─→ 23b skinning             (sin esqueleto no hay qué deformar)
33 indirecto ───→ 24 partículas            (sin él, C15 es inalcanzable)
19 medir ───────→ 20 atacar
16 frontera ────→ 17 colisión nativa
31 scratch ─────→ 25 prefabs               (el checksum es su oráculo)
22 raycast ─────→ (Fase 12: navegación)
```

Cinco de estas flechas **no estaban dibujadas en la v4**. La que más duele:
**31 → 25**, porque el 31 vivía en U7, la unidad que caía primero, y el 25 se
apoya en su oráculo.

---

## 4. Unidades y orden de recorte

**Reordenado por coste real, que es lo que el panel exigió.** El orden de la v4
iba por valor percibido y ponía a caer primero lo barato y valioso, dejando lo
caro para el final.

| Orden de caída | Unidad | Contenido | Por qué ahí |
|---|---|---|---|
| **1.º** | **U3** | 23a, 23b, 24, 33 | Lo más caro y lo más incierto: el importador es casi una fase, y el layout de vértices tiene precedente de haber partido una |
| **2.º** | **U4** | 25 escenas | Toca el asignador de entidades y el contrato de generaciones |
| **3.º** | **U5** | 26, 27, 28 | El 28 exige partir el `Schedule`; los otros dos son pequeños de verdad |
| **4.º** | **U6** | 29, 30 | Instrumento: barato y valioso |
| **5.º** | **U7** | 31, 32 | Cierra la única deuda viva de la Fase 10 |
| **nunca** | **U1 + U2** | 16–22 | Es la fase |

### Y una honestidad que la v4 no tenía

**El recorte protege el calendario, no C1.** El panel lo demostró: ninguna unidad
recortable corre en el banco de 5.000 agentes headless con el que C1 se juzga.

Lo que protege a C1 es otra cosa: **C1 solo depende de U1 y U2**, y esas no se
recortan. Si C1 falla, no se arregla recortando — se arregla publicando la escala
a la que sí se cumple (M1).

---

## 5. El transform, con la aritmética corregida

El panel encontró **tres errores de aritmética y un recorte que no existe**.
Corregido:

| | Bytes por instancia | A 20.000, por frame | A 60 Hz |
|---|---|---|---|
| Hoy (`vec3f`) | 12 B | 240 KB | 14 MiB/s |
| **Transform completo** (pos 12 + cuaternión 16 + escala 12) | **40 B** | **781,2 KB** | **44,7 MiB/s** |

**3,33×, no 2,7×.**

### Lo que de verdad cuesta, medido

**Yo vigilaba los bytes y el coste está en el entrelazado.** A 5.000 instancias,
coste marginal sobre el camino de hoy:

| Cómo se escriba el mismo transform de 40 B | Coste |
|---|---|
| Un stream entrelazado en numpy | +0,134 a +0,197 ms |
| **Tres streams separados** | **+0,032 a +0,052 ms** |
| Columna ya entrelazada en el ECS | +0,0093 ms … **pero la física paga 8,06×** |

De los 0,134 ms del camino entrelazado, **0,114 son numpy y 0,018 son los
bytes**. Cambiar a tres streams ahorra **4–6× más que cualquiera de los recortes
que la v4 proponía**, y sale gratis: `GEOMETRY_LAYOUTS` ya declara dos streams
por instancia.

**Decisión: tres streams.** Y la columna pre-entrelazada se descarta con número —
convierte la posición en vista *strided* y mueve el coste a la ruta caliente.

### El recorte de emergencia, con número

Los dos recortes de la v4 se retiran: «escala uniforme → 28 B» es en realidad 32,
y **«cuaternión en dos floats» no es representable** — tres grados de libertad no
caben en dos, y medido sobre 20.000 rotaciones el error angular es **p50 51,44°,
máximo 179,29°**. C10 lo falsaría por construcción.

**El recorte real, si hiciera falta:** cuaternión *smallest-three* cuantizado en
un `u32` — **4 B**, error p50 **0,0849°**, máximo 0,2070°. La mitad de bytes que
la propuesta rota, y sin perder rotación.

---

## 6. Criterios de salida

**Veintitrés criterios y una medición publicada.** El panel encontró que la v4
decía «dieciocho» cuando tenía veintidós, y que afirmaba independencia mientras
dos criterios se citaban entre sí. Aquí van contados, y las dependencias entre
ellos van **dibujadas** en vez de negadas.

### U1 — Presupuesto

**C1 — Presupuesto de simulación.** `python_total` p50 ≤ **6,0 ms** con 5.000
agentes, **headless**, mundo 220×220, radio 0,5, recursos = 0,4·N, con dispersión
publicada sobre **≥3 corridas** y estado térmico declarado. Hoy: 8,0971 ms.
- La física corre en **todos** los frames: `frames_con_fisica/frames` = 1,0,
  **con su propio sabotaje**: forzar física cada 4 frames tiene que suspender el
  criterio aunque el p50 baje a 5,13 ms (medido).
- **Sabotaje**: forzar numpy suspende (8,0971 ms medidos).
- **Qué NO mide, dicho aquí para que nadie lo confunda**: en headless
  `self.gfx = None` y todo el `extract` cuelga de `if self.gfx is not None`
  (`engine.py:197,463`), así que `extract_ms = 0.0`. **C1 no ve el transform.**
  Eso lo mide C2, y por eso son dos criterios y no una cláusula.

**C2 — Presupuesto de extracción, con el transform puesto.** Sobre un banco con
dispositivo real (sin render completo), la extracción de instancias con
transform de 40 B en tres streams cuesta **≤ 0,10 ms p50 a 5.000** y **≤ 0,25 ms
a 20.000**, pareado contra el camino de hoy.
- Umbral fijado desde lo medido por el panel (+0,032 a +0,052 a 5.000): deja
  ~2× de margen sobre lo conocido.
- **Se publica por variante de layout**, no solo antes y después: el mismo 40 B
  cuesta 0,0093, 0,032 o 0,197 ms según cómo se escriba, y un número sin el
  layout al lado no dice nada.
- **Sabotaje**: escribirlo entrelazado en un solo stream tiene que superar el
  umbral (medido: +0,134 a +0,197 ms).

**C3 — El kernel nativo resuelve la misma física.** Verificador **honesto**:
penetración residual dentro del 5 % de numpy, pares resueltos dentro del 1 %,
desviación de posición p99 ≤ 1 % del radio.
- **Sabotaje**: un kernel que mire solo la celda propia rompe las tres puertas.
- **Se vuelve a medir después del subsistema 22.** Añadir velocidad y masa cambia
  lo que el solver resuelve, así que el 1,2704 ms medido hoy **no vale** para el
  solver final. Es el mismo error que §5 corrigió para el transform.

**C4 — Determinismo, como guarda de regresión.** Mismo estado bit a bit tras 120
frames entre corridas, y **el resultado no depende del número de hilos**.
- **Ya está obtenido** (desviación 0,0 exacta entre 1, 2, 4 y 8 hilos, S19b), así
  que no es una puerta nueva: es una **guarda** que tiene que seguir verde tras
  el 22. Se declara como tal en vez de venderlo como logro de la fase.
- **Sabotaje**: acumulador compartido en vez de por hilo.

**C5 — El fallback en Python puro vive y se prueba.** El banco corre las dos
implementaciones y compara (es C3); el camino de numpy es el que se usa si la
biblioteca no está.
- **Sabotaje que sí muerde**: mutar el kernel nativo (por ejemplo, medio
  vecindario en vez de entero) tiene que hacer **fallar C3**, no pasar
  desapercibido. Borrar la biblioteca es la comprobación de C6, no el sabotaje
  de este.

**C6 — La frontera nativa está aislada.** Con la biblioteca **oculta**, el motor
arranca y la suite entera pasa salvo los tests marcados `requires_native`.
- Se simula la máquina sin toolchain **renombrando el artefacto**, no exigiendo
  una segunda máquina que el proyecto no tiene.
- **Sabotaje**: un `import ctypes` fuera de `engine.native` falla el test de
  capas, como ya pasa con wgpu y glfw.

**C7 — La construcción es reproducible, y «reproducible» está definido.** Dos
construcciones consecutivas desde limpio producen un artefacto con **el mismo
hash**; si no lo producen, se publica qué varía y por qué.
- Falla diciendo qué falta cuando no hay toolchain. Artefacto fuera de git.
- Flags publicados con su porqué: `/O2` sí; `/fp:fast` **no** —reasociar sumas
  cambiaría lo que C3 compara—.
- **Sabotaje**: añadir `/fp:fast` tiene que cambiar el hash **y** mover el
  resultado de C3.

**C8 — `asignar_objetivos`, medido por dentro y con la suma cerrada.** Reparto
publicado (rejilla, `nearest`, re-derivación de destinos, desempate) y **la suma
de las partidas cierra el total dentro del 5 %**.
- **Sabotaje**: inflar artificialmente una partida tiene que romper el cierre.
  Sin esto, un reparto puede ser plausible y no sumar — el defecto de la Fase 9,
  donde un número publicado no lo reproducía el repositorio.

**C9 — `asignar_objetivos` baja ≥ 2× a 5.000 agentes**, con **identidad exacta**
de los objetivos asignados contra el camino de numpy.
- **La cláusula de sustitución de la v4 se retira.** El panel tenía razón: un
  criterio que se cambia por otro que la propia medición elige no es falsable, y
  dejaba indefinido el contenido de la unidad no recortable. El criterio es sobre
  **el sistema**, no sobre `nearest`: qué parte se ataque lo dirá C8, y el
  umbral no cambia.
- **Sabotaje**: un anillo de vecindad de menos cambia los índices **y** empeora
  `fraccion_con_destino` (hoy 0,957).
- **Riesgo declarado**: la identidad exacta presupone que el desempate en C
  reproduce el de numpy con distancias calculadas en otro orden. Si no se
  reproduce, se publica la tasa de discrepancia y se decide con el número
  delante — no se ablanda el criterio a posteriori.

### U2 — Transform y física de juego

**C10 — Una entidad rotada está donde la geometría dice.** Un cubo con rotación
conocida (90° en cada eje y una compuesta) proyecta sus vértices **dentro de
1 px a 1280×720** de la predicción analítica, medido sobre el fotograma HDR.
- **Sabotaje 1**: ignorar la rotación → separación ≥ 100 px con 90°.
- **Sabotaje 2**: aplicar la rotación **después** de la traslación (el orden
  invertido) desplaza en vez de girar, y también separa.
- La escala se mide igual: factor 2 duplica la extensión proyectada.

**C11 — El raycast acierta lo que la fuerza bruta.** Sobre 1.000 rayos
aleatorios, el **primer impacto** coincide **exactamente** con la comprobación
contra todas las entidades.
- **Sabotaje**: un raycast que no recorra las celdas en orden de distancia
  devuelve un impacto más lejano.
- Se publica el coste por rayo y el cociente contra la fuerza bruta.

**C12 — La caída libre cae como la física dice**, con **`dt` fijado en 1/60** y
declarado en el criterio. Error ≤ 1 % sobre `h = ½·g·t²` tras 60 frames.
- El panel encontró que sin fijar `dt` el criterio es manipulable: a 1/240 el
  mismo Euler explícito da ≈0,42 % y **aprueba**.
- **El integrador declarado es semi-implícito (Euler simpléctico)**, y se dice
  aquí porque la v4 hablaba de «el integrador declarado» sin declararlo.
- **Sabotaje**: Euler explícito a dt = 1/60 da ≈1,67 % y **suspende**.

### U3 — Contenido animado

**C13 — El importador lee el esqueleto.** Sobre un `.glb` con esqueleto conocido:
jerarquía de nodos, `inverseBindMatrices`, `JOINTS_0`/`WEIGHTS_0` y los canales
de animación se leen **con identidad exacta** contra los datos del fichero.
- **Sabotaje**: ignorar la transformación de nodo padre desplaza los huesos hijos
  de forma medible.
- Incluye la relación **1:N fuente→cocinado** y el tercer tipo de asset: hoy
  `_SUFIJO_COCINADO` solo tiene `mesh` y `texture`.

**C14 — El skinning coloca los vértices donde el esqueleto dice.** Los vértices
que devuelve la GPU coinciden con la transformación calculada en CPU dentro del
**10⁻⁴ relativo a la diagonal de la caja envolvente** —no en unidades absolutas,
que en el origen aprueban siempre—.
- **El esqueleto de prueba es asimétrico y de ≥3 niveles**, y eso es parte del
  criterio: el panel recordó que la Fase 10 encontró **cuatro veces** el banco
  que elige el caso donde su propio defecto es indetectable.
- **Sabotaje 1**: pesos sin normalizar. **Sabotaje 2**: huesos en el orden
  equivocado de la jerarquía — que solo separa si el esqueleto es asimétrico.
- **Prerrequisito listado**: la aserción que liga los cuatro `VERTEX_FLOATS`, y
  el bump de layout **en su propio commit**.

**C15 — Las partículas viven en la GPU y no vuelven.** 100.000 partículas con
emisión, integración y **dibujo indirecto**, con **cero bytes de readback por
frame** (contador publicado).
- **Sabotaje**: traer el recuento a CPU reproduce el coste del readback y rompe
  el criterio.
- Se declara qué no hace: sin ordenación por profundidad, o con ella y su coste.
- **Depende de C16**: el coste por partícula sin presupuesto de GPU no es una
  puerta.

**C16 — El presupuesto de GPU del frame.** *El criterio que la v4 no tenía y el
panel echó en falta.* Con partículas y skinning activos, la suma de los pases de
GPU del slice se mantiene **≤ 1,5× la del slice de la Fase 10** (0,6094 ms
medidos), y se publica el veredicto `manda` y el cociente GPU/CPU.
- La Fase 8 tuvo un criterio así y la v4 lo perdió. U3 mete **dos cargas nuevas
  de GPU** y C1 es headless: sin C16, nadie las mira.
- **Sabotaje**: subir las partículas a 1.000.000 tiene que suspenderlo.

### U4 — Mundo

**C17 — Cargar y descargar cien veces no acumula.** El oráculo **no es el RSS
solo**, porque el proyecto ya midió que `destroy` de una textura array devuelve
**0,0 MiB al proceso** (Fase 5c) — un RSS estable no prueba nada.
- **Puerta primaria, contable y exacta**: tras 100 ciclos, `len(_generations)`,
  la free-list y las tablas vivas del `World` vuelven a su valor del ciclo 1.
  Hoy **no**: medido, `spawn_batch` deja 500.000 slots tras 100 ciclos de 5.000
  y el RSS crece **+125,15 %** contra +2,30 % del camino escalar.
- **Puerta secundaria**: RSS dentro del 5 %, publicada con su matiz de texturas.
- **Trabajo listado**: `World.clear()` y reciclado de índices en el camino
  masivo; hoy `alloc_fresh_block` **ignora la free-list a propósito**
  (`entity.py:49-55`).
- **Sabotaje**: volver al `alloc_fresh_block` de hoy reproduce el +125,15 %.

### U5 — Jugabilidad

**C18 — La misma acción desde teclado y desde mando produce el mismo evento**,
**para pulsaciones que abarcan ≥1 frame** — dominio declarado.
- El panel verificó que en glfw el gamepad es **sondeo obligatorio** (el único
  callback es conexión/desconexión) y que `input.py` está construido sobre la
  tesis contraria: «`just_pressed` es inimplementable sondeando». El caso
  sub-frame **no es cumplible** y prometerlo sería inventar.
- **Sabotaje**: leer la tecla directamente en el gameplay hace que el remapeo no
  tenga efecto.
- **Se declara**: con doble de mando no se ejerce código de gamepad real. Eso
  queda como limitación publicada, no como cobertura.

**C19 — El sonido se atenúa como la ley declarada.** Ley `1/d²` con **distancia
de referencia `d₀` = 1,0 declarada**, error ≤ 1 % sobre una década desde `d₀`,
medido **del búfer de salida**.
- **Reconciliación obligatoria con la Fase 10**: su subcriterio exige potencia
  total constante ≤ 0,5 dB, y con atenuación esa constancia se enuncia
  **normalizada a la ganancia de distancia**. Los dos criterios se publican
  juntos o el test existente se rompe al añadir el 27.
- **Sabotaje**: `1/d` en vez de `1/d²` se desvía de forma medible sobre la
  década.
- Requiere posición de mundo en la voz y un oyente, que hoy no existen: **está
  listado**. Y la enmienda a `mixer.py:58` se escribe, porque su frase era
  condicional («sin criterio que la mida») y este criterio es esa medida.

**C20 — El tiempo de juego se detiene y se escala.** Con pausa, el checksum del
mundo tras 60 frames es **bit-idéntico** al inicial.
- **La pausa es «no ejecutar los sistemas de simulación», no `dt = 0`.** El panel
  midió que con `dt = 0` los datos no se mueven ni un bit **y el checksum sí
  cambia** (versiones 2 → 62), porque `write=` incrementa la versión al entregar
  la tabla y las versiones viajan en el checksum. Exige partir el `Schedule`, y
  eso está listado en el 28.
- **Decisión que el panel dejó sin tomar, y aquí se toma**: en pausa el contador
  de frame de **simulación se congela** y el de pared no. `save_game` guarda el
  de simulación, que es el que la Fase 10 demostró que hace falta para el
  comportamiento (15/400 → 0/400).
- **Sabotaje**: un sistema de simulación que lea el reloj de pared rompe la
  identidad del checksum.
- La escala de tiempo se comprueba con **paso fijo acumulado**: 120 frames a 0,5
  producen los mismos 60 pasos, **bit-idénticos** — no «dentro de 10⁻⁶», que el
  panel demostró que no corresponde a ninguna implementación posible.

### U6 — Instrumento

**C21 — La imagen final es observable.** La RHI gana lectura de backbuffer, y con
ella **el test que caza el defecto que hoy nadie puede ver**.
- **Sabotaje ya identificado y con nombre**:
  `C17-tonemap-de-la-fuente-equivocada` sobrevivió a la campaña de mutación del
  slice por falta de este camino. El criterio se cumple cuando esa mutación pasa
  a estar cazada.
- **El riesgo se retira: el panel lo demostró.** Superficie con `COPY_SRC`,
  lectura **entre el submit y el present**. Verificado por color, no por «no
  lanzó»: un clear a (0,25 · 0,5 · 0,75) da BGRA (225, 187, 137, 255).
- **Tres restricciones que la RHI tiene que imponer, no documentar**: leer tras
  el `present()` **panica en Rust y mata el intérprete**; leer antes del submit
  **devuelve ceros en silencio**; los píxeles vienen en **BGRA y ya codificados
  en sRGB**. Las tres son modos de fallo que un test escribiría mal por defecto.
- Coste publicado: 3,65 ms una región de 64×64, 8,90 ms el frame. **Instrumento
  de test, no de frame.**

**C22 — El picking no bloquea el frame.** Encadenar **cinco** consultas en un
frame mantiene la **tasa** de bloques de audio perdidos ≤ la de una sola
consulta, con **≥3 repeticiones y dispersión publicada**.
- La v4 comparaba 18/296 contra 6/379 sin decir si era cuenta o tasa: 6,1 %
  contra 1,6 %. **Es tasa.**
- **Sabotaje**: volver al camino bloqueante reproduce el 6,1 %.
- Se publica la latencia añadida en frames: es parte del resultado.

### U7 — Cierre

**C23 — C5(d) de la Fase 10, obtenido.** **0 de 400 agentes divergen** tras
guardar y cargar sobre el slice real, con el scratch de módulo declarado por el
gameplay. Hoy: 15/400.
- **Sabotaje**: omitir una pieza del scratch reproduce la divergencia.
- **Riesgo medido**: reiniciar el scratch empeora **diez veces** (216/400).

### Medición publicada (no es criterio)

**M1 — El techo.** Se barre la escala hasta que falla y se publica la máxima que
cumple, con dispersión. Si supera los ~5.000 de la Constitución §4, se propone la
enmienda **con el número**.
- **No es un criterio porque no puede fallar**, y el panel tenía razón en
  señalarlo. Va como medición publicada, que es lo que es.

---

## 7. Riesgos declarados

| Riesgo | Qué se sabe | Mitigación |
|---|---|---|
| **El alcance va contra la evidencia del historial** | Una sola fase grande entregada intacta (la 10, con 11 piezas); todo lo anterior a ~5 se partió o cerró con criterios caídos | §9. Decisión del director, declarada |
| **C1 no ve el transform** | Verificado: headless anula el `extract` | Son dos criterios (C1 y C2), medidos donde cada uno se ve |
| **El recorte no protege C1** | Ninguna unidad recortable corre en su banco | Declarado en §4. Lo que protege a C1 es que solo depende de U1+U2 |
| **1,2704 ms es de otro solver** | El 22 añade velocidad y masa | C3 se vuelve a medir tras el 22 |
| **El importador es casi una fase** | No lee nodos, skins ni animaciones; assets 1:1 con dos tipos | Partido en 23a/23b; U3 cae **primera** |
| **`VERTEX_FLOATS` en cuatro sitios sin atar** | Subirlo a medias tumba 15 de 50 tests sin avisar | Aserción como prerrequisito de 23b |
| **La identidad exacta de C9 puede no darse** | El desempate en C calcula distancias en otro orden | Se publica la tasa de discrepancia y se decide con el número |
| **`RhiFrameStats.instances` con dibujo indirecto** | Deja de ser calculable sin readback | El 33 lo redefine o lo declara ciego. Un contador que miente es peor que no tenerlo |
| **El remapeo de `entity_ref` es un TODO** | Un prefab con relaciones internas no sobrevive a guardar/cargar | Declarado: los prefabs de esta fase **no llevan referencias entre entidades** |

---

## 8. Lo que promete y lo que no

**Promete, sin condición** (vive en U1+U2, que no se recortan):

- La colisión de 5.000 agentes por debajo de los 4,88 ms de numpy —el 1,27 ms
  medido hay que re-medirlo tras el 22—.
- Que las cosas puedan **girar y escalarse**, y que el raycast acierte.

**Promete solo si su unidad sobrevive al recorte** —y la v4 prometía esto sin
condición, que era su contradicción más limpia—: personajes animados (U3),
partículas (U3), escenas que se cargan (U4), sonido que se aleja (U5), un mando
que responde (U5), pausa (U5).

**No promete**:

- Que C1 se cumpla. Es la apuesta; si falla, M1 publica la escala a la que sí.
- Que exista un mando de verdad probado: C18 usa un doble, y está declarado.
- Buses de audio ni música: **fuera del alcance** por el invariante de GIL.
- Prefabs con referencias entre entidades: el remapeo es un TODO de la Fase 3.
- Nada por encima del techo que salga de M1.

---

## 9. La decisión de alcance, contra la evidencia

**El panel trajo evidencia de que esto no aterriza, y el director decidió
mantenerlo. Queda escrito aquí para que el informe de fase pueda contrastarse
contra esta página.**

| Fase | Piezas | ¿Cerró su alcance? |
|---|---|---|
| 5 | assets | **no** — se partió en 5a, 5b, 5c |
| 6 | slice de IA | **no** — hubo que abrir la 6b |
| 7 | física | **3 de 8 criterios caídos** |
| 9 | texto y overlay | sí, pero **6 de 10 criterios rehechos** tras la revisión |
| **10** | **11 subsistemas** | **sí, sin diferir ninguno** |
| **11 v5** | **19 piezas, 23 criterios** | — |

La única muestra de fase grande entregada intacta es la inmediatamente anterior,
tras nueve fases de aprender. **19/11 = 1,73× en piezas y 23/13 = 1,77× en
criterios.**

**Qué haría distinto el resultado, si lo hace:** que el orden de recorte de §4
esté ahora por coste real y no por valor percibido, que las dependencias
escondidas estén dibujadas, y que U1+U2 —lo único que C1 necesita— sean seis
subsistemas y no diecinueve.

**Y la predicción falsable, que es lo que convierte esto en algo comprobable en
vez de una advertencia:** si el historial manda, **U3 caerá entera** y la fase
cerrará con 15 piezas o menos. El informe de fase dirá si pasó, y esta página
estará ahí para compararlo.
