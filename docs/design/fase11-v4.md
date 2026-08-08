# Fase 11 — El motor deja de ser una demo técnica (v4)

**Diseño v4. RECHAZADO por el panel de jueces** (2026-08-08):
[fase11-v4-panel.md](fase11-v4-panel.md). **Diez bloqueantes**, y el primero es
el mismo defecto estructural que el panel de la v1 encontró en su B2 y que yo
creía corregido: **C1 se mide `--headless`, donde el transform cuesta 0,0 ms y
0 bytes**, así que C1 y §5 no pueden ser ciertos a la vez.

El panel también salvó dos subsistemas —el backbuffer **sí** se puede leer, y las
partículas indirectas son alcanzables— y corrigió tres números de §5 que estaban
mal (son 40 B por instancia, no 32; y el recorte de «cuaternión en dos floats»
no es representable: error angular p50 de 51,44°).

**SUSTITUIDO por la [v5](fase11-v5.md)**, que corrige los diez bloqueantes y
mantiene el alcance por decisión del director, con la evidencia en contra escrita
en su §9.

Alcance elegido por el director: **diecisiete subsistemas en siete
unidades**. Sustituye a la [v3](fase11-v3.md) (diez), que sustituyó a la
[v2](fase11-v2.md) (cuatro), que reescribió la [v1](fase11-v1.md) tras su
[panel](fase11-v1-panel.md). Estado: *pendiente de panel*.

Es **1,5 veces la Fase 10**, que fue la mayor del proyecto.

---

## 1. La tesis, porque una lista no es una fase

Diecisiete subsistemas sin tesis se difieren a trozos: eso está en el historial.
La tesis de esta es:

> **Hoy este motor no puede hacer un videojuego, y la razón no es el
> rendimiento.** Es que nada puede girar.

Verificado en el código, no supuesto:

```
src/engine/render/vertex.py:47
    fn instance_world(pos: vec3f, ipos: vec3f) -> vec3f { return pos * 0.5 + ipos; }
```

**Una instancia lleva tres floats: su posición.** No hay rotación, no hay escala,
no hay jerarquía. Todo lo que el motor dibuja mira en la misma dirección para
siempre. Y sobre esa carencia se apilan las demás: la animación no tiene dónde
aplicarse, las partículas no pueden orientarse, la física no puede tener normales
de contacto, y una cámara en tercera persona no puede existir.

Junto a eso, tres carencias más verificadas: **no hay raycast** (ni disparar, ni
ver, ni apuntar), **no hay velocidad ni masa** (la colisión solo separa círculos
solapados), y **no hay animación** —aparece en trece módulos, todos en
comentarios—.

La fase entrega las tres cosas a la vez porque son la misma: **que el motor pueda
representar un mundo que se mueve**. Y las entrega **sin salirse del presupuesto
y con el instrumento para comprobarlo**, que es lo que la v3 ya tenía.

---

## 2. Los diecisiete subsistemas

| # | Subsistema | Unidad | Estado |
|---|---|---|---|
| **16** | `engine.native` — frontera, carga y degradación a Python puro | U1 | nuevo |
| **17** | Colisión nativa — el kernel medido, promovido a `src/` | U1 | **ya escrito** |
| **18** | Construcción — script reproducible, artefacto fuera de git | U1 | nuevo |
| **19** | `asignar_objetivos` medido por dentro | U1 | nuevo |
| **20** | Consulta `nearest` nativa | U1 | nuevo |
| **21** | **Transform completo** — rotación y escala por instancia | **U2** | nuevo |
| **22** | **Física de juego** — velocidad, masa, gravedad, **raycast** | **U2** | nuevo |
| **23** | **Animación esquelética** — skinning en GPU, clips, mezcla | **U3** | nuevo |
| **24** | **Partículas GPU-driven** — emisión, integración, dibujo indirecto | **U3** | nuevo |
| **25** | **Escenas y prefabs** — cargar, descargar, plantillas de entidad | **U4** | nuevo |
| **26** | **Entrada de juego** — gamepad y mapeo de acciones | **U5** | nuevo |
| **27** | **Audio de juego** — atenuación por distancia, buses, música | **U5** | nuevo |
| **28** | **Tiempo de juego** — pausa, escala de tiempo, temporizadores | **U5** | nuevo |
| **29** | Lectura de backbuffer | U6 | nuevo · **con riesgo** |
| **30** | Readback asíncrono del picking | U6 | nuevo |
| **31** | Estado de módulo declarable (cierra C5(d)) | U7 | nuevo |
| **32** | Barrido de escala y techo | U7 | nuevo |

### Las dependencias reales, que fijan el orden

```
21 transform ──┬─→ 22 física de juego (normales de contacto)
               ├─→ 23 animación      (el hueso necesita dónde aplicarse)
               └─→ 24 partículas      (orientación del quad)

19 medir ──────→ 20 atacar           (atacar sin medir es adivinar)
16 frontera ───→ 17 colisión nativa   (si no, es dependencia dura)
22 raycast ────→ (Fase 12: navegación)
```

**El 21 es el cuello de todo el bloque de juego.** Va primero.

---

## 3. Unidades y orden de recorte

| Unidad | Contenido | ¿Diferible? |
|---|---|---|
| **U1** — Presupuesto | 16, 17, 18, 19, 20 | **No.** Es lo que la v2 y v3 ya justificaron con número |
| **U2** — Lo que hace posible todo lo demás | 21 transform, 22 física de juego | **No.** Sin el 21 no hay U3 ni U4 |
| **U3** — Contenido animado | 23 animación, 24 partículas | Sí, **entera** |
| **U4** — Mundo | 25 escenas y prefabs | Sí |
| **U5** — Jugabilidad | 26 entrada, 27 audio, 28 tiempo | Sí, subsistema a subsistema |
| **U6** — Instrumento | 29 backbuffer, 30 picking asíncrono | Sí, cada uno por su lado |
| **U7** — Cierre | 31 scratch declarable, 32 techo | Sí |

**Orden de recorte declarado, de lo primero que cae a lo último:** U7 → U6 → U5
→ U4 → U3. **U1 y U2 no se recortan: son la fase.**

Si se recorta, se recorta **por unidad entera y se dice en el informe**. Media
animación no es nada.

---

## 4. Criterios de salida

Dieciocho. Todos falsables, todos con umbral y sabotaje, ninguno depende de otro
—que es el defecto que el panel encontró en la v1—.

### U1 — Presupuesto

**C1 — El presupuesto a la escala declarada.** `python_total` p50 ≤ 6,0 ms con
**5.000 agentes**, headless, mundo 220×220, radio 0,5, recursos = 0,4·N. Hoy:
8,0971 ms.
- **La física corre en TODOS los frames**: se publica `frames_con_fisica/frames`
  = 1,0. Sin la cláusula, el criterio se pasa con física cada 4 frames (5,13 ms
  medidos) sin que nadie gane nada.
- **Sabotaje**: forzar numpy suspende (8,0971 ms medidos).
- **Cláusula nueva de la v4**: el criterio se mide **con el transform completo
  puesto**, no con el motor de hoy. Rotación y escala engordan el buffer de
  instancia y eso cuesta; medirlo sin ellas sería medir otro motor (§5).

**C2 — El kernel nativo resuelve la misma física.** Verificador **honesto**:
penetración residual dentro del 5 % de numpy, pares resueltos dentro del 1 %,
desviación de posición p99 ≤ 1 % del radio.
- **Sabotaje**: un kernel que mire solo la celda propia rompe las tres puertas.

**C3 — Determinismo.** Mismo estado bit a bit tras 120 frames entre corridas, y
**el resultado no depende del número de hilos** (medido: desviación 0,0 exacta
entre 1, 2, 4 y 8).
- **Sabotaje**: acumulador compartido en vez de por hilo.

**C4 — El fallback en Python puro vive y se prueba.** Requisito del ADR-0002 que
la enmienda no relaja.
- **Sabotaje**: borrar la biblioteca no rompe ningún test que no declare
  `requires_native`.

**C5 — La frontera nativa está aislada.** El motor arranca y pasa la suite
entera **sin la biblioteca**, en una máquina sin toolchain. Ningún módulo fuera
de `engine.native` importa `ctypes`.
- **Sabotaje**: un `import ctypes` en `engine.physics` falla el test de capas.

**C6 — La construcción es reproducible.** Falla diciendo qué falta; artefacto
fuera de git; flags publicados con su porqué (`/O2` sí, `/fp:fast` **no** —
reasociar sumas cambiaría lo que C2 compara).

**C7 — `asignar_objetivos`, medido por dentro.** Reparto publicado (rejilla,
`nearest`, re-derivación de destinos, desempate). **Sin puerta de rendimiento a
propósito**: la puerta es que exista el número, y es requisito de C8.

**C8 — La consulta `nearest` nativa da los mismos objetivos.** Índices
**idénticos** a numpy (son enteros y la consulta es determinista) y el sistema
baja **≥ 2×** a 5.000 agentes.
- **Sabotaje**: un anillo de menos cambia los índices y empeora
  `fraccion_con_destino` (hoy 0,957).
- **Cláusula de sustitución**: si C7 dice que `nearest` no es la partida
  dominante, este criterio se cambia por el de la que sí lo sea, y se dice.

### U2 — Transform y física de juego

**C9 — Una entidad rotada está donde la geometría dice.** Un cubo con rotación
conocida (90° en cada eje por separado, y una compuesta) proyecta sus vértices
**dentro de 1 px a 1280×720** de la predicción analítica, medido sobre el
fotograma HDR.
- **Sabotaje 1**: ignorar la rotación deja los vértices en su sitio original —
  separación ≥ 100 px con una rotación de 90°.
- **Sabotaje 2**: aplicar la rotación **después** de la traslación (el clásico
  orden invertido) desplaza el objeto en vez de girarlo, y también separa.
- La escala se mide igual: un factor 2 duplica la extensión proyectada.

**C10 — El transform no se come el presupuesto.** El coste de extracción por
instancia se publica **antes y después**, y el frame a 5.000 agentes sigue
cumpliendo C1.
- Hoy son 12 B por instancia (`vec3f`); con rotación (cuaternión) y escala pasan
  a 32 B: **2,7×**. A 20.000 instancias son 640 KB por frame contra 240 KB.
- **Se publica el número medido, no el estimado**, y si no cabe se declara qué se
  recortó (por ejemplo, escala uniforme en un float en vez de tres).

**C11 — El raycast acierta lo que la fuerza bruta.** Sobre 1.000 rayos aleatorios
contra la escena de la colonia, el **primer impacto** coincide **exactamente**
con el que devuelve la comprobación contra todas las entidades.
- **Sabotaje**: un raycast que no recorra las celdas en orden de distancia
  devuelve un impacto más lejano — tiene que fallar.
- Se publica el coste por rayo y el cociente contra la fuerza bruta.

**C12 — La caída libre cae como la física dice.** Un cuerpo sin obstáculos
recorre `h = ½·g·t²` con error ≤ 1 % tras 60 frames.
- **Sabotaje**: integrar con Euler explícito en vez del integrador declarado
  cambia el error de forma medible y se publica la diferencia.

### U3 — Contenido animado

**C13 — El skinning coloca los vértices donde el esqueleto dice.** Una malla con
un esqueleto conocido y una pose conocida: los vértices que devuelve la GPU
coinciden con la transformación calculada en CPU dentro de **10⁻⁴** en unidades
de mundo.
- **Sabotaje 1**: pesos sin normalizar (suman ≠ 1) desplazan los vértices de
  forma medible.
- **Sabotaje 2**: aplicar los huesos en el orden equivocado de la jerarquía.
- La mezcla de dos clips se comprueba en el punto medio contra la interpolación
  analítica de las poses.

**C14 — Las partículas viven en la GPU y no vuelven.** N = 100.000 partículas
con emisión, integración y dibujo **indirecto**, con **cero bytes de readback por
frame** (contador publicado) y coste de GPU publicado por partícula.
- **Sabotaje**: traer el recuento a CPU para decidir el `draw` reproduce el coste
  del readback (1,0463 ms medidos para 240 KB) y rompe el criterio.
- Se declara qué **no** hace: sin ordenación por profundidad, o con ella y su
  coste medido.

### U4 — Mundo

**C15 — Cargar y descargar una escena cien veces no crece la memoria.** El RSS
tras 100 ciclos queda dentro del **5 %** del RSS tras el primero.
- **Sabotaje**: no liberar las texturas de la escena descargada reproduce el
  crecimiento — y este proyecto ya midió que `destroy` de una textura array
  **devuelve 0,0 MiB al proceso** (Fase 5c), así que el criterio tiene que contar
  recursos, no solo bytes.
- Un prefab instanciado N veces produce N entidades con los mismos componentes y
  distinta identidad: se comprueba con el checksum del ECS.

### U5 — Jugabilidad

**C16 — La misma acción desde teclado y desde mando produce el mismo evento.**
Con un doble de mando (sin hardware), `saltar` disparado por tecla y por botón
llega idéntico al gameplay, y **remapear** cambia el origen sin tocar el juego.
- **Sabotaje**: leer la tecla directamente en el gameplay hace que el remapeo no
  tenga efecto — un test lo caza.

**C17 — El sonido se atenúa como la ley declarada.** La ganancia sigue la ley
publicada (`1/d` o `1/d²`, se declara cuál) con error ≤ 1 % sobre una década de
distancia, medido **del búfer de salida**, igual que hizo C10 de la Fase 10 con
la luz.
- **Sabotaje**: atenuación lineal se desvía de forma medible, y se publica el
  número.

**C18 — El tiempo de juego se detiene y se escala.** Con pausa, el estado del
mundo tras 60 frames es **bit-idéntico** al inicial. Con escala 0,5, el avance en
120 frames iguala al de 60 frames sin escalar dentro de 10⁻⁶.
- **Sabotaje**: usar el reloj de pared en algún sistema hace que la pausa no pare
  ese sistema — el checksum lo caza.
- El reloj de la simulación y el de la interfaz se separan: la interfaz sigue
  viva en pausa, y eso se comprueba.

### U6 — Instrumento

**C19 — La imagen final es observable.** La RHI gana lectura de backbuffer, y con
ella **el test que caza el defecto que hoy nadie puede ver**.
- **Sabotaje ya identificado y con nombre**:
  `C17-tonemap-de-la-fuente-equivocada` sobrevivió a la campaña de mutación del
  slice **por falta de este camino**. El criterio se cumple cuando esa mutación
  pasa a estar cazada.
- **Riesgo**: wgpu puede no permitir `COPY_SRC` sobre la textura del swapchain.
  Spike de apertura; si no se puede, U6 se recorta a la mitad y se declara.

**C20 — El picking no bloquea el frame.** Encadenar **cinco** consultas en un
frame no pierde más bloques de audio que una sola (hoy: **18 de 296** contra
6/379).
- **Sabotaje**: volver al camino bloqueante reproduce los 18/296.
- Se publica la latencia añadida en frames: es parte del resultado.

### U7 — Cierre

**C21 — C5(d), obtenido.** **0 de 400 agentes divergen** tras guardar y cargar
sobre el slice real, con el scratch de módulo declarado por el gameplay (hoy:
15/400).
- **Sabotaje**: omitir una pieza del scratch reproduce la divergencia — es lo que
  hace verificable la lista declarada.
- **Riesgo medido**: reiniciar el scratch empeora **diez veces** (216/400).

**C22 — El techo, con número.** Se barre la escala hasta que falla y se publica
la máxima que cumple, con dispersión. Si supera los ~5.000 de la Constitución §4,
se propone la enmienda **con el número**; si no llega, se dice igual.
- **La escala máxima es un resultado, no un aprobado.** 20.000 vuelve a su papel
  de **control positivo**.

---

## 5. El acoplamiento que hay que vigilar

**El transform y el presupuesto tiran en direcciones contrarias**, y es el único
acoplamiento fuerte de la fase:

| | Hoy | Con transform completo |
|---|---|---|
| Bytes por instancia | 12 B (`vec3f`) | 32 B (posición + cuaternión + escala) |
| A 20.000 instancias, por frame | 240 KB | **640 KB** |
| A 60 Hz | 14 MiB/s | **37 MiB/s** |

El motor gana rotación y **pierde presupuesto de extracción** — y este proyecto
ya midió que `write_buffer` de 1 MiB cuesta 73 µs. Por eso **C1 se mide con el
transform puesto**: medirlo sin él sería aprobar un motor que no es el que se
entrega.

Si no cabe, el recorte declarado es **escala uniforme** (un float en vez de tres,
28 B) o **rotación comprimida** (dos floats por cuaternión unitario, 24 B), y se
dice cuál se eligió y por qué.

---

## 6. Riesgos declarados

| Riesgo | Qué se sabe | Mitigación |
|---|---|---|
| **Diecisiete subsistemas es demasiado** | La Fase 10 entregó once sin diferir ninguno; esto es 1,5× | Orden de recorte por unidad entera (§3), y U1+U2 blindadas |
| **El transform se come el presupuesto** | 2,7× de bytes por instancia | C1 se mide con él puesto; recortes declarados (§5) |
| **El backbuffer puede no existir** | Hipótesis: el swapchain quizá no admita `COPY_SRC` | Spike de apertura y recorte declarado |
| **El skinning arrastra el layout de vértices** | La Fase 5b ya midió que `VERTEX_FLOATS` 6→8 envenena la caché cocinada y partió una fase en dos | El layout se decide **antes** de U3, en el diseño, no durante |
| **Dos implementaciones de la física que divergen** | Coste real del Nivel C | C2 las compara en cada suite |
| **`nearest` puede no ser la partida dominante** | No medido — es lo que C7 dirá | C8 tiene cláusula de sustitución |
| **La escena y los prefabs tocan el ECS** | `spawn_batch` y los arquetipos son de la Fase 3 | C15 usa el checksum como oráculo, que ya existe |
| **El scratch declarado puede quedar incompleto** | La enumeración a mano **es** el defecto que la Fase 10 encontró | C21 exige el sabotaje de omitir una pieza |

---

## 7. Lo que este diseño promete y lo que no

**Promete** que al final de la fase el motor puede representar un mundo que se
mueve: cosas que giran, personajes que se animan, partículas, escenas que se
cargan, sonido que se aleja y un mando que responde.

**Promete** la colisión de 5.000 agentes en 1,27 ms, porque ya está medida.

**No promete** que el frame entero baje de 6,0 ms **con el transform puesto**:
ese es exactamente el acoplamiento de §5 y es la apuesta de C1.

**No promete** el backbuffer: puede que la plataforma no deje.

**No promete** navegación ni networking. La navegación necesita el raycast del
22 y es Fase 12; el networking va después del editor, como dice el roadmap.

---

## 8. La GPU, en el expediente

Medida por el [panel](fase11-v1-panel.md) y guardada:

| Medida | Valor |
|---|---|
| Rejilla uniforme completa en compute | 0,1646 ms |
| Física completa en GPU (rejilla + 3 pasadas) | **0,7129 ms** |
| Contención de bus sobre el render | +2,2 %, umbral 20 % |
| Readback de 20.000 posiciones | 1,0463 ms |

La vía funciona; lo que no existía era el problema que justificara romper el ECS
como fuente de verdad. **El subsistema 24 —partículas GPU-driven— es su primer
consumidor legítimo**: estado que nace, vive y se dibuja en la GPU sin volver,
que es exactamente lo que la v1 proponía… para los datos que sí lo piden.
