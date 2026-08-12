# Estado del motor — informe transversal

**Fecha:** 2026-08-09 · **Fases 0–11 cerradas** · **1.024 tests** con `--hardware`

Este documento reúne, en un solo sitio, **qué hay implementado y qué mide cada
pieza**. No sustituye a los informes de fase: cada número de aquí sale de uno de
ellos y enlaza a él. Lo que añade es la vista de conjunto — qué se optimizó, con
qué factor, y qué sigue sin cerrarse.

**Máquina de referencia, la misma en las doce fases:** Intel Core i7-1065G7 (Ice
Lake, 4c/8t) · 16 GB · Intel Iris Plus (iGPU) · Windows 10 · CPython 3.14.6
(MSVC, GIL) · numpy 2.5.1 · wgpu-py 0.31.1 · glfw 2.10.2.

**Estado térmico: portátil de refrigeración pasiva, no controlado salvo donde se
dice.** Es una condición, no una excusa: la Constitución §4.1 exige declararla, y
en esta máquina la deriva térmica llega a un factor 2 en GPU. Por eso ningún
absoluto de este documento es normativo por sí solo — lo son los **cocientes
pareados con su control nulo** y las **medianas con su dispersión**.

---

## 1. Qué hay, en material

| Paquete | Ficheros | Líneas | Qué es |
|---|---|---|---|
| `engine.render` | 19 | 6.557 | Features, pases, PBR, sombras, post, raymarcher, partículas, skinning, transform |
| `engine.assets` | 11 | 3.490 | Identidad, cocinado, glTF, texturas, esqueletos, servidor, recarga en caliente |
| `engine.rhi` | 4 | 2.753 | Abstracción de WebGPU. **El único módulo que importa wgpu** |
| `engine.ecs` | 8 | 1.846 | Arquetipos columnar, queries duales, command buffers, prefabs y escenas |
| `engine.physics` | 3 | 947 | Colisión, solver Jacobi, verificadores, velocidad/masa/gravedad |
| `engine.platform` | 4 | 901 | Ventana, entrada, mando |
| `engine.runtime` | 2 | 801 | El bucle de frame y la raíz de composición |
| `engine.spatial` | 3 | 773 | Rejilla uniforme, raycast |
| `engine.core` | 8 | 764 | Config, relojes, log, política de GC |
| `engine.audio` | 5 | 721 | Mezclador, panoramización, atenuación |
| `engine.native` | 4 | 666 | Frontera ctypes y envoltorios del Nivel C |
| `engine.serial` | 3 | 617 | Guardado, carga, checksum, scratch de módulo |
| `engine.picking` | 2 | 549 | Pase de identificadores y consulta asíncrona |
| `engine.text` | 2 | 509 | Atlas de glifos |
| `engine.jobs` | 3 | 480 | Scheduler declarativo, ejecutores |
| `engine.ai` | 3 | 361 | Utilidad y decisión vectorizada |
| `engine.light`, `.compute`, `.ui` | 7 | 809 | Luces, kernels de compute, interfaz inmediata |

| | |
|---|---|
| **Motor** (`src/engine`, Python) | **23.568 líneas** |
| **Nivel C** (`src/engine/native/*.c`) | **664 líneas** |
| **Tests** | **20.657 líneas** · 1.024 tests |
| **Bancos** (`benchmarks/`) | **9.529 líneas** · 39 ficheros |
| **Juegos** (`games/`) | **3.613 líneas** |
| **Documentación** (`docs/`) | **14.860 líneas** |

La proporción que importa: **hay casi tantas líneas de test y banco (30.186) como
de motor y juego (27.845)**. No es celo — es que en once fases el modo de fallo
dominante no ha sido escribir código incorrecto, sino **medirlo con un
instrumento que no podía verlo fallar**.

---

## 2. La arquitectura, y qué la sujeta

Cuatro capas, con la regla verificada por tests de importación en subproceso
(`tests/test_layering.py`):

```
L3  juego y sistemas de alto nivel   engine.ai, engine.physics, engine.picking, engine.ui
L2  motor puro, sin plataforma       engine.ecs, engine.assets, engine.spatial, engine.serial
L1  servicios con plataforma         engine.platform, engine.runtime, engine.jobs
L0  la única frontera con el mundo   engine.rhi (wgpu), engine.platform (glfw), engine.native (ctypes)
```

**Tres fronteras, y las tres están cerradas por un test que falla si se cruzan:**

| Frontera | Único módulo autorizado | Test |
|---|---|---|
| `wgpu` | `engine.rhi._wgpu` | `test_layering.py` |
| `glfw` | `engine.platform` | `test_layering.py` |
| `ctypes` | `engine.native` | `test_native.py::test_solo_engine_native_importa_ctypes` |

La tercera se añadió en la Fase 11 con el Nivel C. Importa porque el fallo que
evita **no se ve hasta que existe la máquina que lo sufre**: un `ctypes` en
`engine.physics` deja el motor sin arrancar en un equipo sin biblioteca nativa.

**Degradación explícita, no silenciosa.** `engine.native` distingue tres estados
que es fácil confundir y caro confundir: *no hay biblioteca* (normal, degrada a
numpy), *hay y no carga* (instalación rota, se publica el motivo), y *la pedí y no
está* (`nativo=True` **lanza**). Confundir los dos últimos es cómo se entrega un
motor cuatro veces más lento sin que nadie lo note.

---

## 3. Las optimizaciones, con su factor medido

Ordenadas por lo que ganaron. Todas pareadas intra-proceso con control nulo,
salvo donde se indica.

| # | Qué | Antes | Después | Factor | Fase |
|---|---|---|---|---|---|
| 1 | **Raycast a C** (`ray.c`) | 79,30 ms/1.000 rayos | 0,6–1,2 ms | **~110×** ¹ | 11 |
| 2 | **Colisión a C** (`colision.c`, 4 hilos) | 4,8771 ms | 1,2704 ms | **3,84×** | 11 |
| 2b | **`nearest` a C** (`nearest.c`), el 83,8 % de `asignar_objetivos` | — | — | ≥ 2× exigido y obtenido | 11 |
| 2c | *efecto conjunto de 2 y 2b en el frame (C1)* | 8,0971 ms | **4,83–5,39** | **1,6×** | 11 |
| 3 | **Animación vectorizada por lote** | 30,73 ms | 1,24 ms | **11,6×** ² | 11 |
| 4 | **Reciclado de índices en `spawn_batch`** | 500.000 ranuras | 5.000 | **100×** | 11 |
| 5 | **Compresión BC1 de texturas** | 22.370.048 B | 2.796.864 B | **8,00×** exacto | 5c |
| 6 | **Rejilla espacial vs. fuerza bruta** (raycast, numpy contra numpy) | — | — | 22,5× a 20.000 | 7/11 |
| 7 | **Picking por compute vs. readback** | 3,39 ms | 1,84 ms | **1,84×** | 10 |
| 8 | **`hit()` de UI vs. readback** | 1.695,6 µs | 15,2 µs | **111×** | 10 |
| 9 | **Rebuild de rejilla in-place** | — | — | 1,3–2,2× y 3,7–7,2× menos pico | 7 |
| 10 | **Vectorizado vs. bucle Python** | 10,9 ms | 87 µs | **~125×** a 131k filas | 1 |

¹ Máquina ociosa. Con la máquina cargada el cociente cae a 55×; ese factor dos
entre estados térmicos es la razón de que el número viva en `s23_raycast.py` con
su banda y no en un docstring.
² **Sin bajar a C.** La Constitución fija el orden de escalada —vectorizar
primero— y ahí ni siquiera se había hecho lo primero.

### La lección de la optimización 3

Componer poses **por nivel de profundidad** en vez de hueso a hueso **empeoró** el
caso de 5 huesos: 13,36 ms contra 10,17. Ese fallo fue el que reveló lo que
importaba: **el coste es por llamada a numpy, no por hueso**. Un esqueleto de 60
huesos tiene 16 niveles, así que cien personajes hacían 1.600 llamadas para
multiplicar 6.000 matrices de 4×4. `global_poses_many` posa *m* personajes con las
**mismas 16 llamadas** que uno solo.

Es la misma forma que tenía el problema de `nearest`: materializar candidatos.

### Lo que NO se optimizó, y por qué

- **La física en compute GPU** está medida y aplazada: 0,7129 ms contra 1,27 del
  camino nativo, contención de bus +2,2 %. Funciona. **No existía el problema que
  justificara romper el ECS como fuente de verdad.**
- **Los bundles de draws** ahorran solo ~30 % (2,1 ms para 2.000 draws): la escala
  viene de *instancing + indirect*, no de bundles. Medido en la Fase 1, y decidió
  la arquitectura entera del renderer.
- **El camino de buffers mapeados**: 2,8 ms contra 73 µs de `write_buffer` para
  1 MiB. `write_buffer` es el default correcto.

---

## 4. Los presupuestos, y dónde está cada uno

Presupuesto de frame: **16,67 ms** (60 Hz). Reparto declarado en la Constitución
§4: ECS ≤ 3 ms, extracción + render CPU ≤ 1,5 ms, **Python total ≤ 6 ms**.

| Escala | `python_total` p50 | Del presupuesto | Fase |
|---|---|---|---|
| 1.000 agentes (slice de la Fase 10) | **1,51–1,63 ms** | 9–10 % | 10 |
| 2.000 | **0,60 ms** ³ | 3,6 % | 11 |
| 5.000 (la escala declarada) | **0,84 ms** ³ / 4,83–5,39 ms ⁴ | 5 % / 32 % | 11 |
| 20.000 | **1,99 ms** ³ | 11,9 % | 11 |
| 32.000 (capacidad de la colonia) | **3,12 ms** ³ | **18,7 %** | 11 |

³ Barrido headless `s27_barrido_escala`, medido el 2026-08-09 con los arreglos de
la revisión dentro. Rango a 32.000: [2,7095 … 3,5225].
⁴ Banco de C1, cuatro corridas, escena completa del criterio con recursos y
física en todos los frames. La diferencia con el barrido es la escena, no el
motor.

**El techo NO se encontró.** El barrido llegó a 32.000 agentes con el frame al
18,7 % del presupuesto: lo que se agotó fue la escena. La Constitución §4 declara
un techo de diseño de ~5.000 entidades, cifra de la Fase 6b cuando
`asignar_objetivos` era el 56 % del frame y todo era Python. **Enmienda
ratificada por el director al abrir la Fase 13 y aplicada: de «~5.000» a
«≥ 32.000 medido».** El número viejo se conserva acotado al patrón que aquella
medida cubría —lógica por-entidad en bucle de Python, no vectorizada—, porque
para ese patrón sigue siendo cierto.

### GPU

| Escena | GPU p50 | Veredicto |
|---|---|---|
| Slice de la colonia (1.000 agentes, 1 pase) | 0,2148–0,2227 ms | **manda la CPU** por 12,6–12,9× |
| Slice completo (1280×720, 5 pases) | 1,0547 ms | manda la CPU, cociente 0,617 |
| Gargantua (raymarcher) | **3,79 ms** el pase | cabe |
| 50.000 cubos instanciados | 3,14 ms (fría) / 13,27 (saturada) | techo de la iGPU |

El **coste CPU de Python es independiente del número de instancias**: la GPU dobla
su tiempo de 3,2 a 6,0 ms al pasar de 50k a 100k cubos y Python ni se entera —
**18 llamadas RHI por frame, constantes**. Es la tesis GPU-driven del ADR-0003,
demostrada empíricamente en la Fase 2 y sostenida desde entonces.

---

## 5. Qué se verificó, por subsistema

### Simulación y datos

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **ECS** | Sobrecoste sobre numpy a mano, pareado | **+7 %** vectorizado · +25 % escalar |
| | Vistas C-contiguas sin copia al render | contrato con test |
| | Anti-ABA por generación saturante | el slot que agota generación **se retira** |
| **Scheduler** | Etapas por conflicto de recursos, no por orden | análisis estático sin ejecutar cuerpos |
| **Física** | Kernel nativo = kernel numpy | **desviación 0,0 exacta** (C3 pedía 5 %) |
| | Determinismo entre 1, 2, 4 y 8 hilos | **0,0 exacta** |
| | Los agentes dejan de solaparse | 0 pares sobre tolerancia tras 120 frames |
| | Caída libre contra `½·g·t²` | **0,000 %** con Verlet de velocidad |
| **Raycast** | Índice idéntico a la fuerza bruta | **0 discrepancias**, 20 semillas × 1.000 rayos |
| **Serialización** | Mundo cargado bit-idéntico | checksum desde el **mundo**, no desde el volcado |
| | Convergencia guardar→cargar→guardar | en **el primer paso** |
| | Comportamiento tras cargar | **0 de 400** agentes divergen |
| **Escenas** | 100 ciclos de crear/destruir 5.000 | 5.000 ranuras = las del ciclo 1, **igualdad exacta** |

### Render

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Transform** | Silueta donde la geometría dice | dentro de **1 px** a 0/30/45/90/137° |
| | Normal por inversa traspuesta | **< 0,5°** contra `np.linalg.inv`, 7 casos |
| **Sombras** | Error de borde | **−0,781 px** (puerta 1 px), moteado 0,00 % |
| **PBR** | Conservación de energía | 0,0000–0,5371 % de error según rugosidad |
| **Post/HDR** | Curva de tonemap una vez | **0,0594 %** (puerta 0,5 %) |
| | Destino sRGB8 | **0,65 niveles** (puerta 1,5) |
| **Iluminación** | Atenuación `1/d²` | **0,0950 %** (puerta 1 %) |
| **Skinning** | Vértices contra la referencia de CPU | **< 1e-4** relativo a la diagonal |
| **Partículas** | Readback por frame | **0 bytes**, con 100.000 partículas |
| **Raymarcher** | Sombra del agujero negro | **2,5968 r_s** contra 2,598076 teóricos: **−0,048 %** |
| | Independencia de resolución | idéntico de 720p a 2160p |
| **Texto** | Draws por número de glifos | **1** a 10, 100 y 1.000 glifos |
| **Picking** | 512 clics contra el fotograma | **0 desajustes** |

### Plataforma y contenido

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Assets** | Recarga en caliente punta a punta | p50 **259–282 ms** (13,7 MiB, incluye re-cocinado) |
| | Textura TGA / PNG | p50 **37,2 ms** / 383,6 ms |
| | Cargar un cocinado (memmap) | **0,73 ms** |
| **Audio** | Error de azimut sobre el búfer | **4,06 × 10⁻⁶ grados** |
| | Potencia total al barrer | **0,000000 dB** |
| | *Underruns* con el motor alimentando | **0 de 226** |
| | Atenuación por distancia | error **< 1 %** sobre la década |
| **Entrada** | Misma acción, teclado y mando | secuencia completa pulsar–mantener–soltar |
| **Tiempo** | 60 frames de pausa | checksum **bit-idéntico** |
| | Escala 0,5 × 120 frames | **los mismos 60 pasos**, bit a bit |

---

## 6. Lo que no está cerrado

### Criterios que no arbitran (Fase 11)

No fallan: **su sabotaje no separa de su camino sano**, y un criterio así no
verifica nada.

- **C16 — presupuesto de GPU.** El veredicto cambia de signo entre corridas a
  50.000 partículas (1,56× / 1,46× contra una puerta de 1,5×): la línea base se
  mueve un 13 % y el margen es del 4 %. **La dispersión de la máquina es mayor que
  lo que se mide.** Lo que sí queda establecido: el presupuesto es **25.000
  partículas** a 800×500, y el sabotaje suspende por 14–15×.
- **C22 — el picking no bloquea el frame.** La puerta literal se cumple y los tres
  rangos se solapan (0–0,41 % / 0–1,04 % / 0–0,16 %). Subir la carga hasta que
  separe sería elegir el banco por su resultado.

### Deuda declarada, viva

| # | Qué | Desde |
|---|---|---|
| 1 | **Línea base en máquina fría**: todos los absolutos están medidos en caliente | Fase 1 |
| 2 | **La broad phase no se eligió midiendo**: se heredó la rejilla del panel sin rehacer el pareado contra sweep-and-prune | Fase 7 |
| 3 | **`poll()` de assets**: 0–3 de 200 sondeos superan 0,5 ms | Fase 5a/5b |
| 4 | **Los WGSL siguen en castellano**: §5b y su puerta cubren identificadores de Python; `cam.arriba` vive dentro de una cadena | Fase 11 |
| 5 | **La puerta del idioma es una lista a mano**: la categoría no se cierra añadiendo palabras. Lo que la hace útil es el trinquete, y ese sí funciona | Fase 11 |
| 6 | **Sin jerarquía de prefabs, sin morph targets**, y `CUBICSPLINE` se rechaza en vez de aproximarse | Fase 11 |
| 7 | **El ejecutor paralelo con `phases` sin medir**: todo F1 se comprobó con el secuencial | Fase 11 |

---

## 7. El proceso, y lo que ha encontrado

Cada fase recorre seis pasos obligatorios: **diseño escrito → panel de jueces →
implementación → revisión adversarial → informe → commit**. El panel juzga el
diseño *antes de la primera línea de código*.

**Lo que el panel ha atrapado antes de implementar, en once fases:** un esquema de
timestamps inimplementable (F2), un `world.iter` con proxies vivos a 3× el
presupuesto —medido, no opinado: 1.081 ns/entidad— (F3), el GIL retenido por
`json.loads` que refundó la arquitectura de assets (F5), y una escala objetivo
autoimpuesta por una cita invertida (F11).

**Lo que la revisión adversarial ha atrapado después:** entre 10 y 24 defectos
confirmados por fase. Las dos últimas: **24 en la Fase 10**, **23 en la Fase 11**.

### El modo de fallo dominante de este proyecto

No es escribir código incorrecto. Es **escribir un banco que elige el caso donde
su propio defecto es indetectable**. Van once fases. Solo en la Fase 11 fueron
seis:

| Criterio | Por qué no podía ver su defecto |
|---|---|
| C11 raycast | una sola semilla; con 20, tres suspendían |
| C15 partículas | 600/s a 1/60 = **10,0 exacto**, el único régimen sin truncado |
| C14 skinning | el oráculo repetía el error de la GPU: coincidían a 2,98e-8 y los dos estaban a **60,945°** de lo correcto |
| C10 transform | todas las mallas con normales axiales y escala uniforme |
| C20 pausa | el banco eligió un sistema de presentación de **solo lectura** |
| C5 física | el guardián llevaba dos fases corriendo solo en C, sin ejecutar la línea de Python que fue escrito para vigilar |

Y arreglándolos, **tres veces mi propio banco tampoco discriminaba**. Por eso la
campaña de mutación no es una formalidad del proceso: **es la única parte que
comprueba el resto.**

### Reglas de medición que salieron de equivocarse

Están en la Constitución §4 porque cada una costó una corrida inválida:

1. **Absolutos sobre la MEDIANA, nunca p99.** En esta máquina, 0 de 77 corridas
   cumplen un p99 absoluto a ninguna escala — **incluida carga nula sin motor**.
2. **Pareado intra-proceso, muestra a muestra.** Dos procesos no comparten datos
   ni perfil térmico; en la Fase 3, esa diferencia superaba al efecto medido y el
   control *absolvía* al ECS por error.
3. **Número PAR de rondas con inversión de orden.** Sin ella, el calentamiento se
   atribuye entero al camino que corre segundo.
4. **Dispersión publicada, siempre.** Sin dispersión no hay medición.
5. **Estado térmico declarado.**
6. **Un número sin su configuración es tan irreproducible como uno sin banda.** Es
   la lección de la Fase 9, repetida por tercera vez en la 11 con el «114,2×» que
   ningún banco del repositorio producía.
