# Estado del motor — informe transversal

**Fecha de revisión** 2026-12-27 · Último informe de [Fase 37c](fase37c-informe.md). Sigue pendiente el [acta física de GPU y mando](fase32-pc.md).

### [Fase 37c](fase37c-informe.md) · Compatibilidad sin GIL

En Windows, CPython 3.14.11t importó GLFW, NumPy, wgpu y el núcleo sin activar el GIL, ejecutó un frame y cerró la aplicación. El CI repite esta comprobación con un entorno opcional independiente.

### [Fase 37b](fase37b-informe.md) · Presupuesto de física 3D

Con la extensión nativa recompilada, el paso restaurado de la figura articulada midió 0,432 ms de mediana y 0,653 ms de p99 en el servidor. Se mantuvieron dos subpasos y ocho iteraciones, con igualdad de estado frente a Python.

### [Fase 37](fase37-informe.md) · Subsistemas de propósito general

El motor incorpora NavMesh con A*, dinámica de cuerpos rígidos 3D, streaming Ogg Vorbis y Opus, catálogos i18n y módulos Lua y WebAssembly. La demostración de los cinco subsistemas funciona sin ventana. Se verificaron el solucionador nativo de Windows y la referencia portable en Windows y Linux.

### [Fase 36](fase36-informe.md) · Repetición de partidas del Valle

ReplayTape conserva las órdenes de juego y permite verificar la simulación sin ventana. La prueba física del PC guarda y vuelve a ejecutar la sesión manual. La repetición cubre el caso de diagnóstico del Valle.

### [Fase 35](fase35-informe.md) · Distribución, escenas, red y editor

El paquete arcomotor-engine incorpora lectura progresiva de zonas, transporte autenticado opcional y editor de niveles con grafo de acciones. Instalación y 39 pruebas de paquete y RHI en verde en Windows y Linux. La matriz de GitHub añade macOS. Sin publicación en PyPI.

### [Fase 34](fase34-informe.md) · Iluminación de niveles, materiales e interfaz

Los niveles pueden compartir PBR, IBL y cascadas con las instancias. El motor descarta rangos fuera de cámara, comparte texturas y permite editar campos y navegar por teclado y mando. Comprobaciones de píxeles y navegación simulada. La medición en PC sigue separada.

### [Fase 33](fase33-informe.md) · PNG nativo y colisión por instancias

El desfiltrado PNG opcional en C libera el GIL. DynamicWorld comparte la consulta entre instancias de una rejilla y permite hornear transformaciones afines. 15 recargas de 2048² por debajo de 1 s en el servidor. La referencia Python sigue disponible.

### [Fase 32](fase32-informe.md) · El Valle sobre Engine

El Valle del Arco comparte el reloj, la presentación y la escala interna del motor. La cadencia separa CPU activa y espera de envío. Ruta de 585 pasos y siete hitos validada en servidor. La prueba física queda preparada para el PC por indicación del director.

> **Este documento llegó a estar dos fases atrasado.** Decía «Fases 0–19 · 1.668
> tests» con la 20 y la 21 cerradas, y nadie lo notó hasta que la Fase 21 se
> cerró y lo apuntó como deuda suya. Queda escrito porque es el mismo modo de
> fallo que el §7 describe para los criterios: **un instrumento que no se mira no
> avisa de que no se está mirando.**

Este documento reúne, en un solo sitio, **qué hay implementado y qué mide cada
pieza**. No sustituye a los informes de fase: cada número de aquí sale de uno de
ellos y enlaza a él. Lo que añade es la vista de conjunto — qué se optimizó, con
qué factor, y qué sigue sin cerrarse.

**Máquina de referencia histórica** Intel Core i7-1065G7 (Ice
Lake, 4c/8t) · 16 GB · Intel Iris Plus (iGPU) · Windows 10 · CPython 3.14.6
(MSVC, GIL) · numpy 2.5.1 · wgpu-py 0.31.1 · glfw 2.10.2.

La fase 25 se midió en otro equipo con Python 3.14.5 y adaptadores de
pantalla básico y remoto de Microsoft. Los tiempos en ventana no son
comparables con los de la Iris Plus.

**Estado térmico: portátil de refrigeración pasiva, no controlado salvo donde se
dice.** Es una condición, no una excusa: la Constitución §4.1 exige declararla, y
en esta máquina la deriva térmica llega a un factor 2 en GPU. Por eso ningún
absoluto de este documento es normativo por sí solo — lo son los **cocientes
pareados con su control nulo** y las **medianas con su dispersión**.

---

## 1. Qué hay, en material

| Paquete | Ficheros | Líneas | Qué es |
|---|---|---|---|
| `engine.render` | 23 | 8.985 | Features, pases, PBR, sombras y cascadas, post, raymarcher, partículas, skinning, transform, terreno, **nivel por submalla** |
| `engine.assets` | 12 | 4.816 | Identidad, cocinado, glTF **con grafo de nodos y materiales**, texturas, esqueletos, heightmaps, servidor, recarga en caliente |
| `engine.net` | 10 | 3.896 | Identidad de red, protocolo, transporte, interés, formato de cable, delta, servidor y cliente |
| `engine.rhi` | 4 | 3.001 | Abstracción de WebGPU. **El único módulo que importa wgpu** |
| `engine.collision` | 7 | 4.222 | Malla de triángulos, rejilla SAT 2D, consultas, rayos, cápsula y reglas por superficie |
| `engine.geometry` | 8 | 3.964 | Sólidos, `pipe`, topología, simplificación, vista PNG, jerarquía, terrenos y cocinado de niveles |
| `engine.ecs` | 8 | 1.846 | Arquetipos columnar, queries duales, command buffers, prefabs y escenas |
| `engine.light` | 4 | 1.141 | Luces, clustering Forward+, IBL difuso y especular |
| `engine.anim` | 5 | 1.041 | Contactos, mezcla por peso, grafo con *stride warping*, root motion |
| `engine.physics` | 3 | 947 | Colisión de círculos, solver Jacobi, verificadores, velocidad/masa/gravedad |
| `engine.audio` | 6 | 918 | Mezclador, panoramización, atenuación, **decodificador WAV** |
| `engine.platform` | 4 | 937 | Ventana, entrada, mando |
| `engine.spatial` | 3 | 878 | Rejilla uniforme, raycast, consulta por radio |
| `engine.serial` | 4 | 858 | Guardado, carga, checksum, scratch de módulo y su arena por-`World` |
| `engine.runtime` | 2 | 801 | El bucle de frame y la raíz de composición |
| `engine.core` | 8 | 793 | Config, relojes, log, política de GC |
| `engine.native` | 4 | 747 | Frontera ctypes y envoltorios del Nivel C |
| `engine.terrain` | 3 | 553 | Heightmap, muestreo bilineal, gradiente, malla por chunks |
| `engine.picking` | 2 | 549 | Pase de identificadores y consulta asíncrona |
| `engine.text` | 2 | 509 | Atlas de glifos |
| `engine.jobs` | 3 | 480 | Scheduler declarativo, ejecutores |
| `engine.ai` | 3 | 361 | Utilidad y decisión vectorizada |
| `engine.compute` | 2 | 289 | Kernels de compute |
| `engine.camera` | 2 | 294 | Cámara de seguimiento con rayos vectorizados o escalares |
| `engine.ui` | 3 | 251 | Interfaz inmediata |

**Dos paquetes nuevos en dos fases**, los dos de la [20](fase20-informe.md): `engine.collision`, que es
lo que separa un motor de agentes sobre un plano de uno que sabe qué es una pared,
y `engine.camera`. Ni la Fase 21 ni la 22 añadieron paquete: creció `assets`,
`render` y, en la 22, `collision`.

| | |
|---|---|
| **Motor** (`src/engine`, Python) | **43.101 líneas** · 136 ficheros |
| **Nivel C** (`src/engine/native/*.c`) | **713 líneas** |
| **Tests** | **52.182 líneas** · 120 ficheros |
| **Bancos** (`benchmarks/`) | **17.176 líneas** · 66 ficheros Python |
| **Juegos** (`games/`) | **7.435 líneas** · 25 ficheros |

En Python hay **69.358 líneas de pruebas y bancos frente a 50.536 de motor y
juegos** (37,2 % más). Se cuentan todos los `.py` de esos cuatro directorios.

La Fase 14 lo enseñó en un cociente extremo: 294 líneas de producción contra
2.870 de instrumento, **9,8×**. Y aquí hay que declarar la unidad, porque la
serie no se sostenía: el **+382 contra +960** que la Fase 15 publicó no reproduce
con ningún recorte del repositorio. Medido con un comando único y escrito
—`git diff --shortstat <cierre anterior> <cierre> -- src games` frente a
`-- tests benchmarks`, **líneas netas**— la serie real es:

| Fase | Producción | Instrumento | Cociente |
|---|---|---|---|
| 15 | +652 | +2.250 | 3,45× |
| 16 | +792 | +2.638 | 3,33× |
| 17 | +159 | +1.315 | 8,3× |
| 18 | +371 | +1.371 | 3,70× |
| 19 | +466 | +711 | 1,53× |
| **20** | **+3.630** | **+2.795** | **0,77×** |
| **21** | **+1.988** | **+5.275** | **2,65×** |

El salto de la 17 no es celo: es una fase **del instrumento**, donde la producción
que se toca es la del juego que mide y todo lo demás son bancos y tests. El
cociente alto es lo que se espera cuando lo que se construye es el aparato.

**Los dos extremos nuevos dicen cosas distintas y conviene no confundirlos.** El
0,77× de la Fase 20 es el más bajo de la serie y **no significa que se midiera
poco**: su oráculo de fuerza bruta (269 líneas) vive en `src/` porque la
Constitución §2 lo quiere conservado como referencia, así que cuenta como
producción. El 2,65× de la 21 tampoco es celo: **más de la mitad del instrumento
de esa fase se escribió después de que el código estuviera hecho**, arreglando
criterios que no arbitraban —cinco de seis— y cerrando el punto ciego de las
puertas por absoluto. Es instrumento que existe porque el instrumento anterior
falló, no porque la fase fuera cuidadosa.

No es celo. Es que en veintitrés fases el modo de fallo dominante no ha sido
escribir código incorrecto, sino **medirlo con un instrumento que no podía verlo
fallar**. La Fase 15 lo llevó al extremo —sus **cinco criterios nuevos aprobaban
el código sin el mecanismo que existían para medir**— y la 16 lo repitió en el
instrumento nuevo: el testigo de replicación de su propio lazo certificaba
**el 0,72 %** del estado que decía verificar.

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
| 11 | **La tabla inversa deja de seguir a la edad de la sesión** (memoria, no tiempo) | 8.004.008 B | **8.192 B** | **×977** | 18 |
| 12 | **La cadencia por cliente** (llamadas de red, no tiempo) | 50,0 llam/tick | **25,0** | **×2**, con 0 fallbacks | 18 |
| 13 | **Retirar la espera activa de OpenMP** (`OMP_WAIT_POLICY=PASSIVE`) | 22,3061 ms | **17,3219 ms** | **×1,2897** [1,2497..1,3888], nulo 1,0421 | 18 |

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

### Render CPU — el reparto de 1,5 ms, y el primer banco que consigue arbitrarlo

Los números salen de [`R6`](fase21-informe.md) y [`S6`](fase20-informe.md), con su
JSON en `docs/fase21-r6.json` y `docs/fase20-s28.json`.

| Qué | Medido | Puerta | Fase |
|---|---|---|---|
| **`R6`** — coste **incremental** de dibujar el nivel | **0,2372 suelos** (0,3256 ms) | 1,0892 suelos — margen **×4,6** | 21 |
| | 131.072 triángulos · 16 submallas · 5 emisiones en 2 pasadas · 125 llamadas RHI | | |
| **`S6`** — movimiento de 16 cuerpos | 1,1229 suelos | 1,0119 — **rojo** | 20 |
| **`S6`** — consulta de 1.000 cuerpos | 2,5549 suelos | 0,7387 — **rojo por ×3,46** | 20 |

**`R6` es el primer banco de presupuesto que arbitra en esta máquina en cuatro
fases**, y lo que hizo falta para conseguirlo es la parte reutilizable:

1. **Medir el incremental, no el total.** El ruido del régimen —vsync, apertura
   de pasadas, bucle de frames— vale **2,823 de dispersión con nada dibujado**.
   Está en los dos brazos, así que al restar **se cancela**; juzgar el total
   obligaba a que ese ruido cupiera dentro de una puerta, y no cabe ni puede.
2. **Tres brazos intercalados** —`vacío A`, `nivel`, `vacío B`— con la posición
   rotada cada tres rondas, y **un bloque de suelo detrás de cada brazo**. Medir
   el denominador una sola vez, justo tras el `finish()` del frame caro, lo
   inflaba **×1,30** y siempre a favor de aprobar.
3. **Que la corrida arbitre lo decide el IC95 de su propia señal** (14,1 % de
   anchura, límite 40 %), remuestreando rondas completas. La versión anterior lo
   decidía un control nulo que **no ordena las corridas por precisión**: una
   pasaba el nulo al 3,0 % con un IC95 del 55 %, y otra lo fallaba al 30,2 % con
   el mejor IC95 de todas.
4. **Retirar la banda de deriva.** Ver más abajo — es una propiedad de esta
   máquina, no de este banco.

**La lección de plataforma, que gobierna a todos los bancos:** el protocolo de dos
corridas —una caracteriza el suelo, otra juzga contra él— **pide una estabilidad
que este portátil no tiene**. Bajo trabajo sostenido de GPU se calienta de forma
monótona, así que una referencia tomada en frío y un veredicto tomado después
derivan hacia arriba **siempre**: medido, con las tres puertas en verde, la
corrida salió SIN VEREDICTO por deriva **1,1653**. Hoy cada corrida juzga contra
el suelo que ella misma midió, pareado ronda a ronda. **Lo que se pierde con eso,
declarado:** el escalado uniforme queda cubierto, el **desigual no** — si la
contención de GPU castiga la emisión del nivel más que a los flops de numpy, el
cociente sube sin que el suelo lo compense.

`S6` sigue **sin arbitrar**, y por otra vía: su dispersión de suelo sale 1,696
sobre un límite de 1,30. Sus dos brazos están rojos con la máquina como esté.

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

### Red

El servidor tiene un presupuesto propio y distinto: **tick de 50 ms (20 Hz)**,
sobre la terna normativa de la Fase 13 —20.000 entidades, 0,347 ent/m², radio de
interés 24 m—.

| Partida, a los 50 clientes declarados | Máquina tranquila | Máquina cargada |
|---|---|---|
| Interés (`InterestSet`) | 4,7 ms | 51,6 ms |
| **Delta (serialización por cliente)** | **14,2 ms** | **149,3 ms** |
| Total de red, **sin simular todavía** | 18,8 ms · **37 %** | 200,9 ms · **400 %** |

**El número de clientes que caben no es publicable en esta máquina** —cuatro
barridos dieron una banda de 10 a 200— pero la atribución sí, y no cambia en
ninguno: **el muro es el delta**, entre 3,5× y 4,4× el coste del interés.

**Y la Fase 14 midió dónde está el muro dentro del delta, que no es donde la
Fase 13 supuso.** Aquélla dijo «un `encode` de Python por cliente y tick», o sea
la forma del bucle. Codificar los 50 clientes a la vez —verificado byte a
byte— compra solo **1,2×–1,5×**, y el desglose dice por qué:

| partida del codificador por lotes | % |
|---|---|
| **el diff** (`searchsorted`, `argsort`, comparar columnas) | **73 %** |
| conversión de columnas en lote | 9 % |
| rebanar y pegar por cliente | 10 % |
| vuelta atrás a la foto | 5 % |

**El coste es por PAR cliente-entidad, no por cliente**, y agrupar llamadas no lo
quita. Reunir las columnas —lo que aquel diseño optimizaba— cuesta el **0,8 %**.

**La Fase 15 lo intentó por los dos caminos que quedaban, y ninguno pasa.**
Quitar la comparación de columnas —el 59-60 % del diff— con un marcado por
entidad da **0,6640×**, IC90 [0,6101..0,7027] contra una puerta de 0,60:
**NO SUPERADO**, y con el estadístico correcto, no con la banda que antes lo
dejaba «sin veredicto». Y reabrir el lote con el diff ya abaratado da **0,8798×**
[0,8087..0,9836] contra la puerta de 0,25 — el número que aquel commit publicó
como 1,0519× no reproduce en 22 corridas de dos revisores independientes.

**Y la Fase 16 encontró un tercer rediseño que las dos anteriores no habían
probado —y tampoco paga.** Sustituir la ordenación por una **tabla inversa densa**
da **0,8482×** contra una puerta de 0,60, con el camino de ordenación conservado
como oráculo byte a byte. El panel del diseño había predicho 0,6044× y la
predicción salió **falsa**; lo que sí funcionó fue el criterio de alcance escrito
antes de medir —«si no baja del 0,60, la escalada no se abre»—, que disparó sin
discusión.

Con eso son **tres** rediseños algorítmicos medidos —lote 0,88×, marcado 0,6640×,
tabla densa 0,8482×— y ninguno paga el peldaño. Lo que queda es la escalada de la
Constitución **§2** —la frontera nativa; §3 es *runtime normativo*, y este
documento y el diseño de la Fase 16 la citaban cambiada—: vectorizar el eje que
no colapsa y, si no, Cython o mypyc antes que C, con el camino puro conservado de
oráculo.

**Y la condición previa sigue sin cumplirse, aunque haya cambiado de forma.** La
Fase 16 le dio al 56 su primer productor fuera de `src/engine/net/`
—`games/colonia/red.py`, 50 clientes sobre `LocalLink`—, pero el juego ejecutable
`games/colonia/__main__.py` **no importa `engine.net`**, y ese lazo, medido, emite
**0 deltas**: 251 de 301 encodes caen al fallback de foto completa. El 59-60 % que
el 56 dice haber quitado sigue sin estar quitado en el producto, y el criterio de
bytes que lo vigilaba **no podía fallar** —el fallback acota `bytes_delta <=
bytes_foto` por construcción: rango dinámico del criterio, **0,14 %**—.

Con el `sim` normativo fijado **por comando** (`games.colonia 20000 --headless`,
física ON), la Fase 14 publicó:

```
  sim   19,1703 ms · suelo de plataforma 20,8315 ms  ->  sim/suelo = 0,9203
  interes 4,9000 ms · serializacion 12,0319 ms
  serializacion/sim = 0,6276x   ->  SIN VEREDICTO
  red/sim = 0,8832x · interes/sim 0,2556x
```

**Lo que impide publicar la puerta es el suelo, no la aritmética**: mientras el
suelo de plataforma no se distinga de la simulación, cualquier presupuesto que
use `sim` de denominador queda sin veredicto por construcción.

**La Fase 15 intentó arreglarlo y produjo un suelo que no era un suelo**: se
recalibraba contra la mediana del frame hasta caer en [0,95..1,05], así que valía
lo que el frame **por construcción** —`suelo_iteraciones` de 12 a **753..1594**
entre corridas del mismo commit, y `sim/suelo` mediana **1,0879** con **0 de 6**
por encima del 1,5 que la regla de publicabilidad pide—. La Fase 16 lo cambió por
**trabajo fijo y declarado**: `SUELO_ITERACIONES` × 2 × `SUELO_MUESTRA` =
**720.000 flops** por muestra, con la identidad comprobada en el CI para que subir
el trabajo sin declararlo rompa la batería. Así separa **11,39×** donde el
suelo-espejo separaba 1,02×.

**Y mientras tanto las dos puertas de la colonia se habían aflojado 1,7–2,1×.**
Los umbrales 15,6 y 31,2 salían de dividir por un suelo de 0,1925 ms **sin corrida
publicada en el repositorio**, cuando el denominador que el código divide de verdad
mide 0,3802 ms [0,3076..0,4740] n=31 · 0,3325 [0,2459..0,4480] n=14 · 0,3982 n=4.
Presupuesto efectivo: 15,6 × 0,3982 = **6,21 ms** donde la Constitución §4 dice
**3,0** —a 3.000 agentes `partida_ecs_3ms` salía True en 8 de 8 corridas con
`sim_p50` mediana 4,1560 ms, un régimen que suspendía en 8 de 8—. Hoy las dos
puertas son una **conjunción**: el cociente sobre el suelo fijo **y** el
presupuesto efectivo ≤ el absoluto del §4, con
`partida_ecs_presupuesto_efectivo_ms` publicado al lado del booleano. Un
denominador que crece ya no compra margen.

**El defecto del espejo se cambió por el contrario, y la Fase 17 lo cerró.** La 16
dejó el suelo en 12 iteraciones fijas —un listón **195,6× más corto** que el
frame—; la 17 lo subió a **96 iteraciones y 5.760.000 flops por muestra**, con lo
que mide en el **30–39 % del presupuesto del §4** y **separa 2,71–2,90×** entre
3.000 y 20.000 agentes.

**Y con el suelo honesto, la deuda 23 se cierra y aparece la conclusión de
fondo.** El bloque **no contamina** el frame que acompaña —`0,9999
[0,9858..1,0163]`, contra el `0,9650 [0,6297..1,2983]` sin veredicto de la Fase
15—, pero **el brazo del cociente de las dos puertas no llegó a arbitrar en 48 de
48 corridas** (1,29–2,61 contra un umbral de 3,03). Lo que mueve el veredicto es
la deriva térmica del denominador: **en esta máquina, a estas escalas, la puerta
del presupuesto no la decide el motor**.

Tres números de la máquina que la Fase 17 midió y que ahora son constantes del
proyecto:

| | |
|---|---|
| Dispersión intrínseca del suelo | **1,041** (la máquina sola) |
| Sensibilidad a contención ajena | **×3,09** (cinco lazos de CPU: 0,8438 → 2,6058 ms) |
| Dependencia de la escala del frame | **ninguna**: 0,8817 ms a 2.000 agentes contra 0,8888 a 20.000 |

El tercero es lo que legitima dividir por él. El segundo tiene consecuencia
operativa inmediata y está en la Constitución §4 por derecho propio: **no medir ni
correr el CI mientras haya otros procesos trabajando**. Dos criterios cambian de
veredicto bajo carga sin declararlo — el P6 de red y el C7 de la Fase 13.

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
| **IBL difuso** | Energía bajo entorno constante | **0,0163 %** (puerta 1 %) · sabotaje 210,71 % |
| **IBL especular** | Rugosidad 1 converge al difuso | **0,0263 %** (puerta 2 %) · sabotaje 139,89 % |
| **Forward+** | Mismo píxel que el forward | **≤ 1 nivel** de 255, con 0 luces descartadas |
| **Cascadas** | Salto en la frontera | **0,241 niveles** (puerta 2) · ruido propio 0,958 |
| **Sombras de punto** | Téxeles fuera de una caja cerrada | **0** (puerta 4) · luz dentro 4.510 niveles |
| **Terreno** | Altura sobre la ruta de producción | **0,000133 cm** (puerta 1 cm) · sabotaje 10,00 cm |
| | Pendiente contra el gradiente bilineal | sobre relieve p95 **30,84°**, máx 64,52° |

### Animación

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Mezcla** | `blend(A, A, w)` sobre cuaterniones aleatorios | **1 ULP** (puerta 4) |
| | Norma del cuaternión mezclado a 90° | **0,999999966** · sabotaje 0,707336 |
| **Grafo** | Deslizamiento del pie con *foot locking* | **2,068 %** (puerta 30 %) · sabotaje 27,558 % |
| | Lo que el lock **tapa** | 33,178 % — sin publicarlo, el criterio no distingue «no patina» de «alguien lo corrige cada frame» |
| **Root motion** | Recorrido contra el clip | **0,0000 %** (puerta 0,5 %) |

### Red

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Identidad** | Colisiones cruzando el proceso | **0** · sabotaje (índice crudo) 59.800 |
| | Memoria del mapa | **10.000** entradas donde el histórico son 69.800 |
| **Cable** | Bytes por entidad replicada | **25,00** planos (puerta 60) · suelo 16 B |
| **Interés** | Fuera del radio / dentro omitidas | **0 / 0** · vistas 617,7 contra 627,9 previstas |
| **Delta** | Peso contra la foto completa | **0,7367** (puerta 0,85) · sabotaje 1,0000 |
| **Replicación** | Cliente contra servidor, 60 frames | **0,000000 m** · sin el scratch, 0,700023 m |
| **Caudal** | 50 clientes a 20 Hz, con cuantización | **8,84 MB/s** (puerta 10) · sin interés 500,00 |

**Los tres que no arbitraban se reemitieron en la Fase 14**, sobre el lazo real:

| Pieza | Criterio nuevo | El número |
|---|---|---|
| **Transporte** | N5: divergencia contra el servidor **en ese tick**, 20 % de pérdida, 9 fragmentos | **0,000000 m** · sabotaje **infinita** |
| **Interés en el borde** | N7: conjunto contra **fuerza bruta**, clientes en filo y esquina | **0 / 0** · ciego en el filo 20.405 de más |
| **Delta** | N6: ratio de bytes a retraso 2 y con pérdida | **SIN VEREDICTO** — el sabotaje pesa **menos** (0,7327 contra 0,9382) |
| **Autoridad** | N4: la base la decide el servidor, no el cliente | fotos **56 contra 1** · bytes 1,37× |

Y **el acuse del 46 ya tiene consumidor de producción** (`acked_sequences`): los
mutantes que sobrevivían al banco de producto bajan de **7 a 3**, y los tres que
quedan están nombrados —`was_acked` y `latest_acked` son API muerta, y el vuelco
de `sequence_newer` no lo alcanza ningún banco—.

**Y la autoridad del 51 no era autoridad hasta la Fase 15.** `ack` y `ack_bits`
los escribe el cliente: el 51 cerró el camino por la carga y dejó abierto el de
la cabecera, y el 58 añadió una ficha **sin retirar el viejo**, así que hubo dos
autoridades sobre `acked_tick` y ganaba la débil —`acked_tick = 9` con cero ticks
aplicados, 5 de 5 semillas—. Lo cerró la Fase 15:

| Pieza | Criterio | El número |
|---|---|---|
| **Autoridad** | N3: la prueba de recepción no se fabrica | **0 de 40** secuencias plausibles la consiguen · con el camino viejo, `delivered_tick = 6` |
| | N3: ni tirando fragmentos | 30 de 90 datagramas aceptados, **0 mensajes reensamblados, `acked_tick = None`** (con ficha por tick: 29 de 30) |
| **Sesión** | N4: un tercero no entra en la sesión ajena | **20 de 20** órdenes legítimas · el sabotaje —sesión por dirección— da **0 de 20 y +20 rancios** |
| | N4: el saludo no es un generador ni un amplificador | 200 saludos falsificados → **1 sesión, 0 B de estado, 0,867×** (antes: 13.485,6× sobre socket real) |
| **Higiene** | N6: las fichas no crecen con la partida | **32 vivas** a los ticks 100/200/400, horizonte 40 (antes: lineal, 344 MiB/h con 50 clientes) |
| | N6: una prueba repetida no confirma nada | `acked_tick` sigue en `None` (antes: **+33 ticks** de adelanto) |
| | N6: el cliente vuelve tras un corte | **17 ticks aplicados** tras un corte de 35 (antes: **NUNCA**) |

Los once los verifica una **campaña de mutantes** ejecutable
(`benchmarks/m58_mutantes_sesion.py`): doce mutantes, once mueren, el control
inocuo sobrevive.

**Y la Fase 16 cerró el lazo dentro del juego**: `games/colonia/red.py` monta un
servidor, un **cliente verificador real** y **49 espejos** que ejercen el
protocolo sin materializar el mundo —los 50 clientes declarados, sobre
`LocalLink`—.

| Pieza | Criterio | El número |
|---|---|---|
| **Replicación en el lazo** | P1: el cliente no diverge del servidor, **columna a columna** | sabotaje por columna sobre 8 ticks: `accion` **349** · `carga` 349 · `fatiga` 349 · `objetivo` 349 · filas ausentes 50. Antes del arreglo, ese mismo sabotaje daba **0 de 52** |
| **Emparejamiento** | P4: la tabla inversa densa contra la ordenación | **0,8482×** contra una puerta de 0,60 — **NO SUPERADO** en 6 de 6 corridas, con el camino de ordenación conservado de oráculo byte a byte |

**Lo que ese lazo NO verifica, y está dicho en la cabecera de su banco:** los 49
espejos devuelven la prueba **sin las guardas del cliente real**, y `LocalLink()`
va sin pérdida ni retraso — **la única red en la que U1 se ha medido es la
perfecta**. Y los dos «brazos» del criterio no son dos: dentro de `_diff`, elegir
por marca y elegir por columnas escogen el **100 %** de las entidades y
**discrepan 0 filas** en 55 llamadas con base. El subsistema 56 aporta **cero
medido**, no «poco».

La campaña de mutantes que el diseño de la fase declaró obligatoria —y que **no
existía** hasta que la revisión lo midió: ocho criterios cerrados, cero entradas—
cierra hoy en `benchmarks/m59_mutantes.py` con **7 mutantes muertos de 7, 2
controles vivos, `git status` idéntico antes y después, EXIT = 0**, tras arreglar
cuatro trampas del arnés de las que tres se leían como cobertura.

**Lo que estos números NO garantizan**: un atacante **on-path** ve la prueba y el
`connection_id` en claro —exige cifrar el canal— y una inundación de saludos
**desde muchas direcciones distintas** sigue gastando memoria hasta
`max_sessions = 200`, porque no hay cookie sin estado.

**Y C10 y C2 no ven la cabecera.** C10 publicaba `8,84 MB/s` de **carga útil**, y
por eso dio el mismo número antes y después de que el 58 subiera la cabecera un
86 %. Medido en el cable: **9,08 MB/s**, la cabecera es el 2,71 % del tráfico y la
holgura real son **0,92 MB/s** — el único denominador, donde antes había tres
(2,74 / 1,16 / 0,95, con un factor 2,36× entre los dos primeros). C2 sigue
publicando un suelo de 16 B cuando el del cable pasó de 30 a **42 B**.

### Superficies y cámara ([Fase 20](fase20-informe.md))

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Colisión de malla** | El cuerpo no atraviesa una pared en el nivel real | recorrido completo del recinto **sin escapar** |
| | Las tres consultas contra oráculo de fuerza bruta | el oráculo vive en `src/` por Constitución §2 |
| **Plataformas** | Solo transformadas rígidas, **con guarda** (`NotRigid`) | la revisión midió **6 m** de error de ida y vuelta con escala 2× |
| **Cámara** | No vive pegada a la nuca en el nivel real | el numerador **se congelaba en el frame 327**: la fracción bajaba del 54,5 % a 600 frames al 27,3 % a 1.200, así que hacía falta aflojar el umbral **y** elegir la longitud |
| **Audio** | Decodificador WAV derivado de la ley, no ajustado a ella | |

**Lo que la Fase 20 enseña y no está en su código:** la revisión adversarial
encontró **seis mutantes sembrados en el motor que pasaban la batería en verde**,
entre ellos el transporte de plataformas completamente muerto publicando su
observable **idéntico bit a bit**.

### Contenido desde fuera del código ([Fase 21](fase21-informe.md))

El hito: **un nivel hecho fuera del repositorio, cargado y visible.** Hasta la
Fase 20 toda la geometría era procedimental, porque `import_glb` ignoraba el
grafo de nodos y no importaba materiales.

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Grafo de nodos** (`R1`) | La geometría cae donde dice la escena | ignorar la transformada del padre separa **29,955 m** contra un suelo de 7,1e-06 |
| | Las normales por `M⁻ᵀ`, no por `M` | `ny` de −0,999945 a **−0,689296** |
| | El winding se invierte con `det < 0` | **12 de 96** triángulos opuestos, **con los recuentos por clase quietos** |
| | El recorrido es **lineal**, no exponencial | 43 nodos: 16.384 instancias en 392,4 ms → **1 en 0,3 ms** |
| **Materiales** (`R2`) | Cada submalla con el suyo, leído del buffer que el shader lee | intercambiarlos: **37/37 verde → 10 rojos** |
| **Dibujo del nivel** (`R3`) | Se lee **profundidad**, no color | con alpha 1,0 «píxeles no nulos» vale 100 % dibuje lo que dibuje |
| **Cámara** (`R4`) | Se proyecta **el cuerpo**, no el target | proyectar el target da 3,31e-04 px con la cámara buena y 1,59e-04 con el acortado apagado: **pasa el sabotaje** |
| **Malla única** (`R5`) | Lo que se ve y contra lo que se choca es el mismo objeto | winding invertido: **6 suelos pasan a 14** |
| **Fronteras** (`R8`) | Un paquete nuevo sin comprobación pone la batería roja | paquete vacío sembrado; borrar dos comprobaciones: **27 verdes → 4 cortes destapan** |

### El cuerpo, el apoyo y el régimen de un jugador solo ([Fase 22](fase22-informe.md))

El hito: **el frame del producto vuelve al presupuesto**. Un plataformas 3D simula
**un** cuerpo de jugador, y ése era justo el régimen que el camino vectorizado no
sirve: a M=1 el impuesto de crear arrays de un elemento domina el trabajo real.

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Frame del producto** (`U1`) | El bucle real cabe en los 1,5 ms del §4 | de **208–307 %** a **16–21 %** del presupuesto — y lo paga el producto, no una réplica del banco |
| **Camino escalar** (`U2`) | No toca numpy en ninguna de sus seis entradas | una trampa que lanza en cualquier acceso a `np`; la fuga más barata **no la distingue el cronómetro** (banda [0,890 · 2,011], cruza 1,0) |
| **Equivalencia** (`U3`) | Los dos caminos son el mismo motor | descalce de **0,5391 m → 5,000e-05 m**, factor 10.782; `contacts_resolved` 0,62 → **0,9980** |
| | El delta de plataforma no es pegajoso | sin `_consume`: el cuerpo acaba en **x=2,000 en vez de 1,000** |
| **Consultas con radio** (`U4`) | El borde tiene suelo | la consulta de punto: **19/19 sin suelo**, y con `max_drop=inf` **4,0000 m de error** |
| | `find_walls` no inventa paredes | contra la fuerza bruta, 8.100 posiciones: **112 = 112**, cero de más y cero perdidas |
| **Apoyo publicado** (`U5`) | Una sola definición, con fuente y pendiente | peor error de ángulo **2,3e-04°**; la normal del triángulo separa **17,5°** en una arista |
| | Y la usa el producto | `abs(vy)<0,6` dice «apoyado» con el cuerpo a **4,209 m** del suelo, 49 frames de 1.200 |
| **Cápsula** (`U6`, `U7`) | Ve lo que la esfera no ve, y su coste se publica | sin prueba de cruce: **0,40 m**; coste **×9,83 [8,10 · 11,26]** con su covariable |
| **Semántica del nodo** (`U8`) | Los `extras` llegan del fichero al consumidor | dos nodos marcados con tipos distintos, uno hijo de otro |
| **Nodo dinámico** (`U9`) | Sale vivo del cocinado, y su posición es dato **vivo** | geometría fantasma: **744 contra 712** triángulos; desplazarlo 6 m mueve la plataforma 6 m **según el motor** |
| **Puertas del importador** | Cinco guardas que existían y **no corrían** | Draco por `import_scene`: malla con `max\|posición\| = 0,0` **sin una línea de log**; 117 KB de JSON dan `RecursionError` |
| **Asset atado a su receta** | El `.glb` versionado es el que su cocinado produce | determinista: **el mismo sha256** en tres procesos; un vértice movido **1 cm** separa |
| **Mutantes** (`u10`) | 17 corridos, 17 con el veredicto esperado | 12 mueren; de los 5 que sobreviven, **ninguno es un hueco** — 2 controles, 1 reescritura, 1 de coste, 1 equivalente medido |

### Huella exacta, cápsula y rozamiento ([Fase 23, reencuadrada](fase23-informe.md))

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Huella exacta** (83) | `TriangleGrid` inserta por rasterización conservadora SAT 2D | 24 agujas: **9.874 → 1.356 entradas (−86,3 %)**, **0** discrepancias en 4.000 consultas |
| **Cápsula cableada** (84) | `ScalarDynamicWorld.step` usa la cápsula real de 1,8 m | hueco de 1,30 m: esfera llega a z=4,000, cápsula se frena en **z=1,500** |
| **Rozamiento y pendiente** (85) | Se para en pendiente suave y no sube ladera empinada | pendiente 0,2° en 3 s: **0,0022 m** con μ=0,3 contra **0,2818 m** sin rozamiento (×128) |

### Geometría sólida, topología y preview sin GPU ([Fase 24](fase24-informe.md))

| Pieza | Qué se garantiza | El número |
|---|---|---|
| **Topología y reparación** (`G1`, `G2`) | Auditoría de cubo con normales duras, detección de defectos y reparación completa | 36 vértices → 8 soldados, χ=2, V=1,0; cubo invertido **12 caras vueltas** con `orient_outward=True` |
| **Simplificación coplanar** (`G3`) | Reduce mallas coplanares preservando volumen y sin tapar huecos | cubo `n=8`: **768 → 12 tri** (22,17 ms, V=1,000000); parche con hueco intacto (**16 tri**) |
| **Sólidos y `pipe`** (`G4`–`G6`) | 9 primitivas/casos estancos, reflexión segura, `slice_plane` con tapa, DSL sin `eval` | todas `is_watertight=True`, `winding_conflicts=0`; `pipe` determinista y acotado por `max_ops` |
| **Preview PNG sin GPU** (`G7`) | Round-trip PNG bit a bit y cuadrícula 2×2 ortográfica con z-buffer | 4 cuadrantes distintos, *backface culling* verificado, malla vacía = 0 px de primer plano |
| **Circuito `.glb` y revisión adversarial** (`G8`) | `to_glb` válido sin paleta, `validate_glb_topology` sin colisiones y revisión de 2 tandas ([acta](fase24-revision.md)) | **37/37** confirmados y corregidos (**10 corruptores, 19 serios, 8 menores**); **13/14** mutantes reales muertos (`M7` redundante, `M15` control vivo) |

### Valle del Arco ([Fase 25](fase25-informe.md))

| Pieza | Prueba | Resultado |
|---|---|---|
| Escena dual | Cocinado y recarga con 120 piezas | 22.898 triángulos visuales y 2.498 físicos, incluyendo la balsa |
| Recorrido sin GPU | Cruce del puente, hielo, barro, paso cubierto y balsa | 7/7 hitos en 585 pasos, 1,035 m de transporte |
| Control negativo | Omitir la colisión del puente | Lo rechaza el inventario. Si se omite esa puerta, el personaje cae tras 1/7 |
| Presupuesto | 2.925 pasos sin GPU | p99 global de 0,7453 ms, 0,3044 suelos. Mediana de p99 de 0,6580 ms en el servidor |
| Regresiones | C5, C3 y alimentación del audio | Se recuperan las diferencias entre sombras sanas y rotas, la equivalencia de luces y el audio con dibujo |

### Tiempo y controles del valle ([Fase 26](fase26-informe.md))

El CI local con hardware en servidor aprobó 2.464 pruebas, con una omitida,
tres fallos esperados y cero fallos inesperados. Pasó el arranque del ECS.
El ensayo opcional sin GIL sigue pendiente por falta del intérprete.

| Pieza | Prueba | Resultado |
| --- | --- | --- |
| Tiempo fijo | Intervalos sintéticos constantes de 8 a 360 Hz | 600 pasos en 10 s en las 353 cadencias |
| Llegada | Desde 15 hasta 144 Hz, seis trayectorias completas | 585 pasos, misma posición, velocidad, cámara, balsa y apoyos en cada paso |
| Recuperación | Un segundo de demora | Ocho pasos ejecutados y 52 descartes visibles |
| Pausa | Ventana con cero pasos | Dos imágenes coincidentes, 16 dibujos de submallas por fotograma |
| [Cambio de ventana](fase26-bloque99-pc.md) | Ventana real con eventos sintéticos | Cuatro dibujos en seis ciclos, cero dibujos en los dos ciclos ocultos y cero descartes |
| Entrada manual y simulación | Cinco rondas de 585 pasos sin ventana | Mediana de p99 de 0,8532 ms. Cociente frente al control de 0,9141 a 1,0351 |
| [Mando del valle](fase26-bloque100-pc.md) | Cinco rondas de 588 pasos frente al teclado y una referencia independiente | Trayectorias iguales. Medianas de p99 de 0,8674 ms con teclado y 0,9375 ms con mando simulado |
| [Cámara lenta y paso suelto](fase26-bloque101-pc.md) | Ruta con salto en el paso 13 y comparación de imágenes | 586 pasos físicos idénticos. X cambia la imagen y queda detenida hasta la orden siguiente |
| [Marca de práctica](fase26-bloque102-pc.md) | Volver en vuelo, en hielo, en barro y en la balsa | Misma trayectoria hasta la meta. Dos vueltas al inicio del salto y dos avances sueltos reprodujeron las imágenes originales |
| [Cadencia de dibujo](fase26-bloque103-pc.md) | Un segundo simulado a 144 Hz con dibujo inicial | 84 intervalos sin paso y 60 de un paso a velocidad normal. En cámara lenta fueron 129 y 15 |
| [C14 de terreno](fase26-bloque104-pc.md) | 32.000 agentes, 300 pasos y ocho ejecuciones | 0,3794–0,3999 suelos frente a 0,506. Coincidencia exacta con la bilineal directa |
| [Diagnósticos de carga](adr/ADR-0010-diagnosticos-recursos.md) | Un GLB sano y otro dañado con el registro del error detenido | Malla sana disponible en dos sondeos en ambos órdenes |
| [Cierre de la fase](fase26-bloque105-pc.md) | Partida manual con teclado, mando simulado, pérdida de foco, velocidad lenta y vuelta a la marca | 586 posturas iguales a la referencia, 357 ciclos y 356 dibujos simulados hasta la meta en el paso 585 |
| [Cierre de recursos](fase26-revision.md) | Apagado inmediato y reintento de recarga al reiniciar | Cero respuestas perdidas en 90 cierres. Una malla modificada pasó de la versión 1 a la 2 sin volver a guardar |

### Cámara de seguimiento por lotes

La [corrección de precisión](camara-precision-informe.md) posterior a la
fase 26 redujo de 0,501013 a 0 píxeles la diferencia entre C y Python al
proyectar una pieza a 10.000 unidades del origen. En el servidor coincidieron
las 5.265 matrices del valle y los cinco pares de capturas por software.

### Movimiento visual del valle ([Fase 27](fase27-informe.md))

La sesión mantiene los 585 pasos físicos hasta la llegada. Con
`--interpolar`, en un segundo a 144 Hz sintéticos se pasó de 84 a cero
posturas repetidas en marcha normal y de 129 a cero a un cuarto de
velocidad. El coste adicional mediano en el servidor fue de 0,0169 ms
por ciclo de simulación y dibujo de matrices. El retraso de un paso
mantiene la interpolación como opción.

Una consulta por pareja descarta mezclas que podrían cruzar una pared.
La cámara del valle detecta hasta 6 m con un brazo de 5 m y usa
`min_distance=None`. El pintor ajusta la inclinación y, en saltos muy
próximos a una pared, puede orientar la vista hacia un lado. Las marcas
recuperan también esa orientación. No se altera la dirección de control.

A 16∶9 no se recortó la esfera de la cabeza en las 5.292 posturas y
529.200 dibujos de 98 giros. Tampoco hubo recortes en 27.261 pasos
oblicuos ni en otros 10.858 con cambios de dirección y saltos. Queda
comprobar la comodidad, el mando y la GPU en el [PC](fase27-pc.md).

### Ventana adaptable del valle ([Fase 28](fase28-informe.md))

El pintor aplica el tamaño físico antes de adquirir la superficie.
Un eje nulo suspende el dibujo. La profundidad se reutiliza al volver
al mismo tamaño. Los seis formatos conservan el campo de la vista
original de 16∶9. La captura devuelve RGBA compacto y su tráfico queda
registrado junto a las lecturas de texturas. El camino normal de juego
no necesita capturas. Ver [ADR-0012](adr/ADR-0012-ventana-valle.md).

### Resolución interna del valle ([Fase 29](fase29-informe.md))

La opción `--escala-render` reduce el número de píxeles de la escena
por eje. La cámara sigue el aspecto físico. Al 100 % hay un pase y
16 llamadas de dibujo. Entre 25 y 99 % se añaden un destino de color,
un pase y una llamada para ampliar la imagen a la ventana. En D3D12
por CPU, con una ventana de 801 × 603, la mediana de los cocientes
pareados de tiempo al 50 % frente al dibujo directo fue 0,3184. El
banco fuerza la terminación de ambas variantes con una lectura de
cuatro bytes. El juego normal evita esa lectura.
[ADR-0013](adr/ADR-0013-resolucion-valle.md).

### Ciclo y presentación del núcleo ([Fase 30](fase30-informe.md))

`Application.run` limita las iteraciones sin adelantar el reloj al salir.
`Engine.run` y `step` comparten el camino de actualización y render.
`FramePhaseStats` identifica el paso, sus tamaños y el resultado gráfico.
`RenderSurface` admite escala de 25 a 100 % y mantiene el destino HDR
a escala completa. Una captura se consume en un solo intento. La
[sonda](fase30-pc.md) ejercita el motor sin contenido de juego.

### Tiempo de simulación ([Fase 31](fase31-informe.md))

Con `GameClock` integrado, `Engine` confirma hasta ocho pasos fijos por
iteración y presenta una vez. A 30, 60, 120 y 144 Hz de entrada se
comprobaron las mismas 60 simulaciones y la misma huella del mundo en
un segundo. La pausa preserva la simulación mientras la presentación
respete el estado ECS. El guardado conserva el índice confirmado. El
planificador prepara las selecciones sin reconstruirlas en cada paso.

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

### Criterios que NO SE SUPERAN, declarados `xfail`

| Criterio | Medido | Umbral | Por qué |
|---|---|---|---|
| **F12-C4** — el coste crece con las luces visibles | **2,11–2,24×** | 1,3× | El pase de escena **no crece** con las luces declaradas; el compute de reparto sí, porque recorre las 256 para decidir cuáles tocan cada clúster |
| **F13-C4** — la red es una fracción de la simulación | **15,17–24,92×** | 0,35× | Un `encode` de Python **por cliente**, 50 llamadas por tick |
| **F14-N2** — el lote baja el coste de serializar | **0,67–0,85×** | 0,25× | El coste es por **par cliente-entidad**, no por cliente: agrupar llamadas compra 1,2–1,5×. El lote **no se entregó** |

**Los tres son `xfail`, y desde la Fase 16 el de C4 es `strict=True`.** Con
`strict=False`, el día que alguien lo arregle la batería sigue verde y la razón
escrita se queda como verdad — que es exactamente lo que pasó durante **cuatro
fases** con la ruta de `HeightMap` por `AssetServer`. La holgura lo permite: 62 %.
Y la razón de verdad para no arreglar C4 hoy tampoco era la que estaba escrita:
la compactación por `atomicAdd` **no conserva el orden**, y el motor de hoy sí, así
que el arreglo cambiaría la política de desbordamiento por clúster —hoy «gana el
índice menor», sin escribir en ningún sitio—.

**Y la Fase 16 añadió un NO SUPERADO que no es `xfail`**: P4, el emparejamiento
por tabla densa, mide **0,8482×** contra 0,60. No describe una promesa incumplida
del motor sino el **criterio de alcance** que decidió no abrir la escalada a Nivel
C, y por eso vive en el banco y en el informe, no en la batería.

#### C14 de terreno superado en el bloque 104

La [fase 26](fase26-informe.md) redujo el cálculo por eje a una sola
transformación y dejó el redondeo para la fracción local. En el servidor
las ocho ejecuciones de C14 quedaron entre 0,3794 y 0,3999 suelos frente
al límite original de 0,506. Se retiró la marca de fallo esperado.
Los datos siguientes describen la implementación y el equipo anteriores.

Durante seis fases `C14` comparó **milisegundos contra 0,5 sin denominador**. El
CI del cierre de la Fase 21 pasó de 4 xfailed a **3 xfailed + 1 xpassed** sin que
nadie tocara el terreno: la pasada iba rápida —el suelo fijo salió 0,7208 ms
contra una referencia de 0,9882— y la puerta cambió de color. Un criterio que
cambia de color con la velocidad de la máquina no dice nada sobre el motor.

Medido después sobre **ocho corridas**, con el suelo de la máquina oscilando
×1,50 entre ellas:

| | rango | oscila |
|---|---|---|
| suelo fijo de la máquina | 0,6897 .. 1,0337 ms | ×1,50 |
| los mismos datos en ms (puerta vieja) | 0,4411 .. 0,7536 | ×1,71 |
| **cociente (puerta nueva)** | **0,6046 .. 0,7290** | **×1,21** |

**La puerta vieja habría dado XPASS en 3 de las 8; la nueva en 0 de 8.** Por eso
el `xfail` pasó a `strict=True`: con denominador el cociente ya no depende de lo
rápida que vaya la pasada, así que si `C14` llega a pasar es una noticia sobre el
motor y el CI tiene que decirlo. Con `strict=False` no la dijo.

**Y el trinquete que existe para matar estas puertas no podía verla.** `TestN1`
reconoce un banco **por lo que imprime**, y un `assert` dentro de la batería no
imprime veredicto: las cuatro puertas por absoluto que el panel de la Fase 15
destapó estaban todas en `benchmarks/`. Hoy lo cubre
`tests/test_puertas_absolutas.py` —**cero puertas, sin lista de excepciones**—,
que barrió las otras dos que había (`test_backbuffer` ×2 y `test_scratch_arena`,
convertidas) y trae sus sabotajes ejecutados, porque **la primera versión del
detector dio cero sobre todo el repositorio y era falso**.

### Criterios emitidos SIN VEREDICTO, con el motivo

No es lo mismo que rojo. Es que **el instrumento no puede decidir**, y publicarlo
igualmente sería inventar precisión.

| Criterio | Medido | Por qué no hay veredicto |
|---|---|---|
| **F13-C7** — el techo de clientes | banda de **10 a 200** | Sobre esta máquina un techo absoluto no es publicable: 20× de dispersión contra la varianza de 1,52× esperada |
| **F14-N3a** — la serialización cabe en el `sim` | **0,6276×** (umbral 0,35) | `sim/suelo = 0,9203` contra el **1,5** que la regla exige. El suelo de plataforma no se distingue de la simulación |
| **F14-N6** — el delta pesa menos que la foto | correcto **0,9382**, sabotaje **0,7327** | El criterio está **invertido en su propio estadístico**: calcular el delta contra una base que el cliente no tiene produce paquetes más pequeños *por estar mal*. Mover el umbral no arregla el signo |
| **F20-S6** — el presupuesto de superficies | movimiento **1,1229**, consulta **2,5549** suelos | La dispersión del suelo sale **1,696** sobre un límite de 1,30: la máquina no estaba quieta. Los cocientes valen y **los dos están rojos**; el veredicto no |

**En la Fase 20, `S6` salió SIN VEREDICTO y la fase se cerró igual.** Eso
convirtió la puerta en un adorno: una puerta que no bloquea nada es un informe.
El banco de `R6` fijó **antes de medir** que SIN VEREDICTO bloquea el cierre, con
código 2 — y la corrida final arbitró, así que la regla no llegó a ejercitarse.

### Criterios que no arbitran

No fallan: **su sabotaje no separa de su camino sano**, o miden algo que no es el
producto. Un criterio así no verifica nada, y es peor que uno rojo porque parece
que sí.

**De la Fase 11:**

- **C16 — presupuesto de GPU.** El veredicto cambia de signo entre corridas a
  50.000 partículas (1,56× / 1,46× contra una puerta de 1,5×): la línea base se
  mueve un 13 % y el margen es del 4 %. **La dispersión de la máquina es mayor que
  lo que se mide.** Lo que sí queda establecido: el presupuesto es **25.000
  partículas** a 800×500, y el sabotaje suspende por 14–15×.
- **C22 — el picking no bloquea el frame.** La puerta literal se cumple y los tres
  rangos se solapan (0–0,41 % / 0–1,04 % / 0–0,16 %). Subir la carga hasta que
  separe sería elegir el banco por su resultado.

**De la Fase 13**, y son de otra clase — no es que el sabotaje no separe, es que
**el banco no mide el producto**:

- **C6 — el transporte recupera.** Su banco **reimplementa el delta dentro del
  test**. Llevado al lazo real con la población normativa la tasa aplicada cae de
  242/300 al **10–14 %**, y con 18 fragmentos a **0 de 101**. El separador entre
  el banco y el producto es la fragmentación, nada más. Y de ahí cuelga que
  `was_acked`, `FLAG_ACK` y `sequence_newer` **no los llame ningún módulo de
  producción**: ocho mutantes destructivos sobreviven al banco.
- **C3 — el delta pesa menos que la foto.** Solo separa con **latencia cero**: a
  retraso de acuse 2 da 0,9356 contra un umbral de 0,85. Y su brazo de sabotaje
  vale 1,0000 **por álgebra**, así que descansa entero en el brazo sano.
- **C5 — el interés no manda lo que no se ve.** El banco coloca a los clientes
  **lejos del borde**: dos implementaciones ciegas en el filo pasan 250 tests. No
  cubre el **36,7 % del mundo**.

**Los tres se reemitieron en la Fase 14 y hoy arbitran** (N5, N6, N7 — ver §5).
Quedan aquí porque son el registro contra el que se comprueba esa afirmación: los
criterios de la Fase 13 siguen en su sitio y no se borraron.

**De la Fase 14**, y es una tercera clase — el criterio arbitra, pero **se midió
en el régimen donde su conclusión era cierta**:

- **N4, tal como se publicó al principio.** El cociente sabía a 7,09× con el 10 %
  de las entidades moviéndose; en el **71,7 %** que el §3 declara normativo son
  **1,373×**. Y el vigilante de fotos que aquel commit declaró inútil **sí separa
  ahí: 56 contra 1**. Corregido antes de cerrar la fase, pero es el hallazgo que
  más dice de este proyecto: la regla 7 de la Constitución incumplida por quien
  la estaba citando en el mismo fichero.

**De la Fase 16**, y son de la misma familia que los cinco de la 15 —de los ocho
criterios que la fase publica, **cinco no separan**—:

- **P1 / bytes — no puede fallar.** El fallback de `DeltaEncoder.encode` acota
  `bytes_delta <= bytes_foto` por construcción. Régimen normativo, 60 ticks:
  marcado 42.007.412 == columnas 42.007.412 == foto 42.007.412, **los tres bit a
  bit**. Desactivando el fallback: 1,0014× → NO SUPERADO. **Rango dinámico
  completo del criterio: 0,14 %.**
- **P1 / brazos — no son dos brazos.** `marcado` y `columnas` eligen el 100 % de
  las entidades los dos y discrepan **0 filas**.
- **P5 — cubre el 2,7 % de su alcance declarado**: 400 paquetes contra los 15.000
  del diseño, y ninguna línea modela pérdida, así que el scratch sucio no puede
  manifestarse.
- **P6 — el mismo commit da veredictos distintos**: SUPERADO en **2 de 5**
  corridas, semirango entre corridas 0,1194 contra una semianchura publicada de
  0,0367 (**3,25×**). Y su SIN VEREDICTO era `pytest.skip`, o sea **rc = 0**,
  contra la regla que la propia fase declaró normativa.
- **P7 — el guardián `convergio` no puede disparar en producción**:
  `suelo_sonda_convergio = True` en **31 de 31** corridas reales. La rama «la
  calibración no converge» es código muerto con un test que la cubre llamándola a
  mano. Lo que **sí** aguanta de P7 es el suelo fijo, que separa el motor real
  6,14× entre 3.000 y 20.000 agentes.

### Mediciones que no son reproducibles en esta máquina

- **F13-C7 — el techo de clientes.** Cuatro barridos dieron una banda de **10 a
  200 clientes**, contra la varianza de 1,52× que se esperaba: **20×**. Se
  comprobó contra el árbol anterior que no lo causaban los arreglos de la
  revisión. **El número absoluto no es publicable**; lo que sí lo es es la
  atribución —el delta rompe el tick en los cuatro— y que a los 50 clientes
  declarados la red se lleva del **37 % al 400 %** del tick con la simulación
  todavía sin correr.

### Deuda declarada, viva

**La Fase 19 cerró 24 entradas de esta lista por declaración y 2 por arreglo, y su propia revisión adversarial reabrió 2.** No arreglándolas:
**declarándolas**, que es una decisión de dirección y está tomada.

> **Y la revisión demostró que el criterio se aplicó mal en un caso, que es el más importante de la fase.** La entrada 13 cerraba «aceptando el riesgo» un lote de 19 hallazgos sin arbitrar; dentro había **dos corruptores de estado confirmados por ejecución** —hoy separados como 47 y 48—. Cerrar sin medir era defendible mientras el riesgo fuera desconocido; **dejó de serlo en cuanto alguien miró**, y nadie había mirado. La 13 y la 29 vuelven a estar abiertas.

El motivo es que la lista se autoalimentaba. Cada fase medía mejor, y medir mejor
descubre más cosas que medir: las fases 16, 17 y 18 fueron íntegramente de
instrumento y la deuda creció más rápido de lo que se cerraba. Con esas entradas
abiertas siempre iba a haber una fase siguiente «necesaria», y ninguna de ellas
acercaba el motor a tener un juego.

**El criterio, y se aplicó una a una y no en bloque:**

- **Se cierra** lo que es *cómo se mide el motor*: hallazgos sin arbitrar, bancos
  fuera del CI, controles nulos mal colocados, números que no reproducen, API
  muerta, listones por rederivar.
- **No se cierra** nada que sea **corruptor de estado**, capacidad que falta, o
  decisión que el director aún no ha tomado.
- **Cerrar sin arbitrar es aceptar el riesgo, no resolverlo**, y donde pasa está
  escrito así — las entradas 13 y 29 lo dicen con esas palabras.

Cada cierre lleva su motivo en la tercera columna. Un cierre sin motivo sería
exactamente lo que esta lista existe para impedir.



| # | Qué | Desde |
|---|---|---|
| 1 | ~~**Línea base en máquina fría**: todos los absolutos están medidos en caliente~~ | **cerrada en la Fase 19 (U5)**, Fase 1: el proyecto mide en caliente y **declara el estado térmico** en cada informe, que es lo que hace comparables los números. Una línea base en frío exige controlar la máquina, y esta es un portátil pasivo |
| 2 | ~~**La broad phase no se eligió midiendo**: se heredó la rejilla del panel sin rehacer el pareado contra sweep-and-prune~~ | **cerrada en la Fase 19 (U5)**, Fase 7: la rejilla cumple el presupuesto del §4 y ningún banco la señala como cuello. Rehacer el pareado contra sweep-and-prune es una fase de instrumento con cero efecto en el producto |
| 3 | ~~**`poll()` de assets**: 0–3 de 200 sondeos superan 0,5 ms~~ | **cerrada en la Fase 19 (U5)**, Fase 5a/5b: **0–3 de 200 sondeos** sobre 0,5 ms es un pico acotado y medido, y se acepta con su número. **El motivo original decía «corre fuera del frame crítico» y era falso**, y la revisión lo señaló: `runtime/engine.py:465` llama a `poll` **dentro** del frame. Lo que corre fuera es el IOThread |
| 4 | ~~**Los WGSL siguen en castellano**: §5b y su puerta cubren identificadores de Python; `cam.arriba` vive dentro de una cadena~~ | **cerrada en la Fase 19 (U5)**, Fase 11: los WGSL en castellano no los alcanza la puerta de la §5b y renombrarlos obliga a tocar cadenas dentro de shaders. **Norma que sí queda viva: el código nuevo va en inglés**, y el trinquete lo vigila desde la Fase 18 |
| 5 | ~~**La puerta del idioma es una lista a mano**: la categoría no se cierra añadiendo palabras. Lo que la hace útil es el trinquete, y ese sí funciona~~ | **cerrada en la Fase 19 (U5)**, Fase 11: cierto y **no arreglable por completo**: ninguna lista cierra la categoría. Lo que hace útil a esa puerta es el trinquete, y ese funciona — la Fase 18 lo demostró al arreglar su punto ciego con las constantes |
| 6 | **Sin jerarquía de prefabs, sin morph targets**, y `CUBICSPLINE` se rechaza en vez de aproximarse | Fase 11 |
| 7 | ~~El ejecutor paralelo con `phases` sin medir~~ | **cerrado en la Fase 18 por MEDICIÓN, no por implementación**: el ejecutor con `phases` da el mismo resultado **bit a bit** que el secuencial en las tres configuraciones, con control de discriminación (el filtro sí cambia el resultado). Y el mecanismo lo explica: el filtro se aplica dentro de `Schedule.run` y por entrada, sin recalcular etapas, y un sistema `Structural` queda aislado en etapa de un miembro, que se ejecuta en línea. **Lo que se publica en su lugar**: 0 sistemas de producto declaran `PRESENTATION` y 0 usan `ThreadPoolExecutor` fuera de los reexports, o sea que las dos construcciones son latentes |
| 8 | **El subsistema 44 (física con altura) no se hizo**, y con él C12 y C13 sin ejecutar. Arrastra el 31 % del kernel C y 138 tests que codifican la premisa del plano | Fase 12 |
| 9 | ~~C10 y C14 no se cumplen a la vez con la caché original~~ | Fase 12. Resuelta en el [bloque 104](fase26-informe.md) con alturas exactas y ocho ejecuciones dentro del presupuesto |
| 10 | ~~Los 17 hallazgos de revisión de la Fase 12 sin expediente~~ | **cerrado en la Fase 16** (P9): `docs/fase12-revision.md`, rehecho sobre el código de hoy. Las 16 correcciones están vivas, comprobadas por ejecución; 4 de ellas se reintrodujeron en esta fase porque el expediente las había dejado huérfanas |
| 11 | **La predicción y el streaming de zona salieron de la fase**: la simulación depende del orden de fila (45,47 m permutando filas) y un proceso no puede hostear dos `World` (10,85 m) | Fase 13 |
| 12 | **`Client._apply` no es atómico**. Ya no lo promete el docstring, pero el mundo local puede quedar a medias | **arreglada a medias, y se dice cuál**: si `_write` del juego lanza, el cliente **deshace las altas y las adopciones de ese paquete** —medido: de 60 entidades y 60 `NetId` huérfanos a cero— y lo cuenta en `rolled_back`. **Lo que no se deshace**: las bajas ya aplicadas, porque no se resucita una entidad que el juego borró, y las columnas escritas sobre entidades preexistentes. Eso lo barre la foto completa siguiente. **Sigue sin ser atomicidad y sigue sin llamarse así** |
| 13 | **19 hallazgos medios y leves de la Fase 13 sin refutar**: no pasaron por adversario y no tienen el mismo estatus | **REABIERTA en la revisión de la Fase 19.** El cierre violaba su propio criterio: dentro del lote había **dos corruptores de estado confirmados por ejecución**, hoy separados como entradas 47 y 48. Cerrar «aceptando el riesgo» era defendible mientras el riesgo fuera desconocido; dejó de serlo en cuanto alguien miró. **Quedan 17 sin arbitrar** | Fase 13 |
| 14 | ~~**Tres tests dependen del estado térmico sin declararlo**: `test_audio` C4Underruns, `test_shadow` C6 y el HUD de `test_slice_completo` fallan bajo carga y pasan en aislamiento~~ | **cerrada en la Fase 19 (U5)**, Fase 5b/11/13: los tres tests siguen dependiendo de la temperatura y se acepta. **El motivo original —«ahora está escrito aquí»— era circular** y la revisión lo señaló: declarar el defecto en el mismo texto que lo cierra no lo declara donde alguien lo va a leer, que es el propio test. La Fase 19 vio un cuarto caso en vivo: el C14 de terreno dio `xpass` en una corrida fría |
| 15 | ~~El servidor NO autentica al cliente~~ · ~~Sin `connection_id`~~ | **cerrados en la Fase 15** (N3 y N4) |
| 16 | ~~El 56 no tiene productor en producción~~ | **abierto a medias tras la Fase 16**: `games/colonia/red.py` es hoy productor de `DeltaEncoder` fuera de `src/engine/net/`, pero `games/colonia/__main__.py` **no importa `engine.net`** y el lazo emite **0 deltas** (ver 30). El 59-60 % sigue sin estar quitado en el producto |
| 17 | ~~**El contrato del 56 exige orden de fase** —«marcar antes de serializar»— sin escribir ni comprobar: 300 filas mutadas tarde dan **200 divergentes permanentes**. Inofensivo hasta que haya productor; corruptor en cuanto lo haya~~ | **arreglada en la Fase 19 (U4)**: el aviso del codificador nombra el contrato —«MARCAR ANTES DE SERIALIZAR»— y hay un test que lo exige. El motor no puede comprobar desde dentro en qué orden llama el juego; lo que sí puede es decir qué mirar cuando el marcado llega mal |
| 18 | ~~**`modified` desalineado por ORDEN pasa mudo**: el 66,5 % del conjunto enviado sale erróneo sin excepción ni contador. (Por tamaño sí revienta)~~ | **arreglada en la Fase 19 (U4)**: la comprobación va muestreada —una de cada 64— y encendida por omisión, con coste indistinguible de cero (0,9760 contra un nulo de 1,0819). Al cazarla, el codificador deja de fiarse del marcado y compara columnas: el cliente pasa de **257 entidades mal permanentes** a cero |
| 19 | ~~**N2b no caza su corruptor**: el mutante que hace que `encode` ignore `modified` en silencio pasa la batería entera (medido sobre los 1.514 de entonces)~~ | **cerrada en la Fase 19 (U5)**, Fase 15: **el mutante nunca fue un corruptor**: ignorar `modified` hace que el codificador compare columnas, que da el conjunto **correcto** y solo cuesta tiempo. El corruptor de verdad era el 18 —el marcado *desalineado*— y ese lo cierra U4 de la Fase 19 |
| 20 | ~~**Las cuatro puertas por absoluto**, resueltas salvo una: `partida_ecs_3ms` y `python_total_6ms` son hoy **conjunción** de cociente sobre suelo fijo Y presupuesto efectivo ≤ §4; `TICK_MS` retirada a informativa. Queda **`PRESUPUESTO_MS`**, y su salida ya no es enmendar el §4: **la dirección decidió el 2026-08-18 retirar el absoluto** y convertirla en conjunción como las otras dos —el «~5.000» del §4 está acotado por escrito a lógica en bucle de Python puro, y el techo global ya se enmendó a ≥ 32.000 medido en la Fase 11—. **Sin implementar**: el banco sigue comparando 3,0 ms y el registro sigue diciendo `enmienda`, que es el estado del código, no el de la decisión. Y el barrido ampliado destapó **dos más** (`s9_texturas` y `s10_materiales`, ambas contra 1.000 ms), sin salida decidida~~ | **cerrada en la Fase 19 (U5)**, Fase 12/15/16: la dirección decidió el 2026-08-18 retirar el absoluto, y la Fase 17 lo implementó en las puertas de la colonia. Lo que queda —`s9_texturas` y `s10_materiales` contra 1.000 ms— son bancos de arranque, no del frame |
| 21 | ~~**C14 publica 5,20×, que no reproduce** (5 corridas: 4,09..4,28), y su banda por ronda cruza el umbral 2,0: por la regla que la propia Fase 15 impone a N2a quedaría sin veredicto~~ | **cerrada en la Fase 19 (U5)**, Fase 15: **el 5,20× se retira** en vez de reproducirse: no reproduce (4,09–4,28 en cinco corridas) y su banda cruza el umbral. Un número que no reproduce no se arregla midiéndolo otra vez, se deja de publicar |
| 22 | **La foto completa de 20.000 entidades NO cabe**: el tope real es 255 × 1.170 = **298.350 B ≈ 17.545 entidades**, y no cabía tampoco antes del 58 | Fase 13/15 |
| 23 | ~~`sim_p50` de la Fase 15 no es comparable por el bloque de suelo intercalado~~ | **cerrado en la Fase 17** (P6): el bloque **no contamina** el frame que acompaña — `0,9999 [0,9858..1,0163]` sobre 300 pares, contra el `0,9650 [0,6297..1,2983]` sin veredicto de entonces. El intervalo es **diez veces más estrecho** |
| 24 | ~~**El coste de CPU del 58 quedó SIN VEREDICTO**: `step_once` con prueba / sin prueba da **1,0522 [0,8710..1,2873]**, banda que cruza 1,0~~ | **cerrada en la Fase 19 (U5)**, Fase 15: SIN VEREDICTO es el resultado correcto cuando el efecto no supera el ruido (1,0522 [0,8710..1,2873]). Está publicado como tal; insistir es pedirle a la máquina una resolución que no tiene |
| 25 | **Atacante on-path e inundación desde muchas direcciones**: fuera de alcance y escritos en el modelo de amenaza. Lo primero exige cifrar el canal; lo segundo, una cookie con `HMAC(secreto, source, época)` | Fase 15 |
| 26 | ~~**`m52b_lote.py` se importa por ruta y ningún test del CI lo toca** (`grep BatchEncoder tests/*.py` = 0). El 57 apoya su conclusión sobre él~~ | **cerrada en la Fase 19 (U5)**, Fase 14/15: mide un camino que **no se entregó** —el lote— y que dos fases midieron como no rentable. **El motivo original omitía la otra mitad de la deuda**, y la revisión lo señaló: `m57_lote_con_marcado.py:55` importa `BatchEncoder` de él, así que un banco sin CI es **dependencia** de otro cuyo 0,88× sí se publica |
| 27 | ~~**Los controles nulos del 56 y el 57 corren siempre en última posición**, fuera de la inversión de orden: barren 0,88-1,10 alrededor de un 1,00 teórico~~ | **cerrada en la Fase 19 (U5)**, Fase 15: cierto, y el efecto está acotado: los controles nulos de esas dos fases se leen como cota superior del ruido, no como su mediana. Las fases 17, 18 y 19 ya invierten el orden en todo lo que miden |
| 28 | ~~**`was_acked` y `latest_acked` son API pública muerta**: nadie las llama en producción. Hay un test que lo fija hasta que se cablee o se borre~~ | **cerrada en la Fase 19 (U5)**, Fase 14: `was_acked` y `latest_acked` son API pública sin llamantes. Borrarlas rompería a quien las use desde fuera y **conservarlas no cuesta nada**: no están en ningún camino caliente |
| 29 | **Hallazgos duros sin arbitrar**: 19 medios y leves de la Fase 14 sin refutar más 10 corruptores/graves por recorte declarado; **25 de 43** de la Fase 15; y **16 de 33** de la Fase 16. No están cerrados: están **sin medir**, y el historial de la propia revisión de la 16 dice que 7 de 7 gravedades arbitradas **bajaron** | **REABIERTA en la revisión de la Fase 19**, por el mismo motivo que la 13: se cerró con su mismo argumento. El revisor comprobó cuatro de los más duros (ACU-3, ACU-4, U1-01, 58-N4) y los cuatro **están arreglados**, pero no barrió los 41 restantes | Fase 14/15/16 |
| 30 | **El subsistema de delta no produce ni un delta en la colonia**: `deltas = 0`, **251 de 301** encodes caen al fallback de foto. Por eso el criterio de bytes de P1 no podía fallar —rango dinámico **0,14 %**—, y por eso el 8,84 MB/s de C10 se midió con **B=1** mientras el §3 declara **B=18** | Fase 16 |
| 31 | ~~**`_inverse_table` crece con la edad de la sesión**, no con lo que ve el cliente: 8,00 MB por codificador a NetId 1.000.000, **800 MB** a 100.000.000. Latente en la colonia (spawn solo de arranque), inmediato con altas — y el codificador es de motor~~ | **arreglada en la Fase 18 (U4)**: la tabla se acota por un techo de memoria declarado (`MAX_TABLE_BYTES`) y por encima se cae al emparejamiento por ordenación. De **8.004.008 B a 8.192**, ×977, y ya no crece con la edad de la sesión |
| 32 | ~~**Los cuatro bancos de U2 congelan el conjunto de entidades**, así que ninguno podía ver el 31: 0 de 4 mueven el contador de NetId. Con altas por tick, el 0,8482× de P4 vale **2,2187×** con el mismo trabajo útil~~ | **cerrada en la Fase 19 (U5)**, Fase 16: los cuatro bancos congelaban el conjunto para poder ver la 31, y la 31 está arreglada. **El motivo original decía que «el motivo desapareció con ella» y la revisión midió que no**: el régimen con altas sigue empeorando el cociente **~15–19 %** con el techo puesto, porque la reasignación por tick de `_inverse_table` sigue ahí. Se cierra igual —es coste, no corrupción— pero por esa razón y no por la otra |
| 33 | ~~El suelo de plataforma es un listón corto~~ | **cerrado en la Fase 17** (subsistema 62): 96 iteraciones, 5.760.000 flops, **30–39 % del presupuesto del §4** y separa **2,71–2,90×** entre 3.000 y 20.000 agentes |
| 34 | ~~**Los 49 espejos del lazo devuelven la prueba sin las guardas del cliente real**, y `LocalLink()` va sin pérdida ni retraso: **la única red en la que U1 se ha medido es la perfecta**~~ | **cerrada en la Fase 19 (U5)**, Fase 16: los espejos del lazo son permisivos y eso puede tapar un defecto del cliente real. Se acepta: el lazo con `LocalLink` sin pérdida es un banco de conducta, y las guardas del cliente las cubren sus propios tests |
| 35 | **El brazo del cociente de las dos puertas no arbitra**: no llegó a decidir en **48 de 48 corridas** (1,29–2,61 contra un umbral de 3,03). Lo que mueve el veredicto es la deriva térmica del denominador, así que la puerta del presupuesto **no la decide el motor**. No se arregla con otra vuelta de instrumento. **La Fase 18 lo intentó por otra vía —quitando la contaminación que el propio motor producía con la espera activa— y no bastó: 0 de 10 veredictos, deriva mediana 1,332 contra una guarda de 1,10** | Fase 17/18 |
| 36 | ~~**El CI no es reproducible bajo carga**: el P6 de `test_net_client` y el C7 de la Fase 13 cambian de veredicto según lo que corra al lado, y ninguno lo declara. El número que lo explica: **×3,09** de sensibilidad del suelo a contención ajena~~ | **cerrada en la Fase 19 (U5)**, Fase 13/16/17: no se arregla con instrumento: la máquina es un portátil pasivo con **×3,09** de sensibilidad a contención. Lo que queda es la **regla operativa**, y esa sí es normativa: *no se mide nada mientras haya otra cosa corriendo* |
| 37 | ~~**`p99_publicable` necesita rederivar su listón**: no se rompió, **cambió de pregunta**. Con el suelo nuevo da False estable a 2.000 agentes —el motor cuesta menos que el bloque, 0,588 contra 0,816 ms— y SIN VEREDICTO a 20.000, con el cociente 2,396 entre la cola p10 del suelo (2,3156) y la p90 (3,0095)~~ | **cerrada en la Fase 19 (U5)**, Fase 17: `p99_publicable` **cambió de pregunta, no se rompió**, y su listón nuevo es la cola del propio suelo. Rederivarlo es otra vuelta de instrumento sobre un criterio que ya no decide nada del producto |
| 38 | ~~**P4, P5 y P6 viven en `benchmarks/s17_suelo.py`, que el CI no corre**, y **P8, P9 y P10 no tienen mutante** — declarado en el arnés para que «7 de 7 mueren» no se lea como «los diez están cubiertos»~~ | **cerrada en la Fase 19 (U5)**, Fase 17: los criterios del suelo viven fuera del CI **a propósito**: meter cronómetros en `pytest` empeora justo lo que la 36 declara. Y P8/P9/P10 sin mutante está escrito en el arnés, que era lo que hacía falta |
| 39 | ~~**La recarga en caliente por PNG no cumple el segundo a 2048²**: 6.726,7 ms, 6,7× por encima. Descubierto al decidir la salida de una puerta que llevaba fuera del registro desde la Fase 5c~~ | **cerrada en la Fase 19 (U5)**, Fase 5c/17: es **coste de desarrollo, no de publicación** —la recarga en caliente no existe en el juego empaquetado, y desde la Fase 19 el empaquetado existe y se puede comprobar—. **El número estaba mal**, y la revisión lo midió: 6.726,7 era `420,42 × 16`, aritmética sobre una medida a 512², no una medición a 2048². Medido a 256/512/1024 la cadena es lineal (1.819–2.039 ms/Mpx) y extrapola a **7.632–8.551 ms**, o sea **7,6–8,6×** por encima del segundo, no 6,7× |
| 40 | **`HILOS_POR_OMISION = 4` no se ha revalidado** tras cambiar la descomposición del kernel a carriles fijos. Su justificación («4 y no 8, medido en S19b») se tomó sobre bandas de filas con acumulador por hilo, que ya no es cómo reparte. En el barrido de la revisión 8 salió mejor que 4 en las dos escalas (2,2498 contra 2,3117 ms y 9,4591 contra 10,2942), pero **con la máquina al 53 % eso no es arbitrable**: hay que rehacerlo en reposo | Fase 18 |
| 41 | **El paralelismo efectivo del kernel está acotado a 8 carriles**, y el pool cuesta `n × 8 × 8 B` **siempre** — ×8 respecto de lo que costaba con un hilo. Pedir más de 8 hilos se recorta y queda registrado en `hilos_pedidos`. Unificar las dos matemáticas costó además pasar de 5,7071 ms (escalar) a 6,1866 con un hilo, 7 de 8 pares | Fase 18 |
| 42 | **`OMP_WAIT_POLICY` es una política process-global sin opt-in**, contra el punto 3 del ADR-0006. Declarada como enmienda con su medición y su riesgo: un anfitrión que cargue otro runtime de OpenMP *después* se lo encuentra en `PASSIVE`. **Si el motor se distribuye embebido, hay que revisitarla** | Fase 18 |
| 43 | ~~**U1, U0 y U4 publican cifras sin banco en el repositorio.** Tienen tests, que atan la conducta, pero no un reproductor que publique el número — que es lo que la regla 13 de esa misma fase exige. U2 y U8 sí lo dejaron (`m65_delta_retirado.py`, `m64_cadencia.py`)~~ | **cerrada en la Fase 19 (U5)**, Fase 18: U1, U0 y U4 de la Fase 18 tienen **tests que atan la conducta**, que es lo que impide la regresión. Un banco publica el número; el test protege el motor, y es el segundo el que hace falta |
| 44 | ~~**Quince constantes castellanas heredadas en once módulos** (Constitución §5b), que el trinquete de idioma no veía: su troceador desmenuzaba los identificadores TODO_EN_MAYÚSCULAS en letras sueltas, así que era **ciego a todas las constantes del motor**. El trinquete está arreglado y las quince declaradas; falta renombrarlas~~ | **cerrada en la Fase 19 (U5)**, Fase 18: renombrar quince constantes por once módulos ajenos a cualquier frente es trabajo mecánico sin efecto. **La norma viva es la de la 4**: el código nuevo en inglés, con el trinquete arreglado vigilándolo |
| 45 | **`needs_baseline` es inerte**: se declara `True`, nadie la escribe y nadie la lee. Con cadencia puesta, un cliente que entra a mitad de partida espera hasta `k−1` ticks por su primera foto sin que nada lo trate distinto | Fase 18 |
| 46 | ~~**La cadencia introduce latencia por cliente**: de 1 a `k` ticks, o sea de 50 a 100 ms a 20 Hz con `k=2`. Es decisión de producto y por eso el motor trae **cadencia 1** por omisión, pero el compromiso no está resuelto: quien la active la paga~~ | **cerrada en la Fase 19 (U5)**, Fase 18: **no es deuda: es un compromiso declarado.** La cadencia cuesta latencia y por eso el motor trae `cadence = 1` por omisión. Quien la active elige pagarla |
| 47 | ~~**CABLE-6 — corrupción silenciosa de posiciones en el cable.** `WireSchema.pack` no valida rango antes de `astype(int16)`. Medido con el esquema **exacto** de la colonia (`FieldSpec("pos", "int16", width=3, scale=100.0)`): **400,00 m → −255,36 m**, −400 → +255,36, **5.000 → −242,88**. Cero excepciones, cero contadores. Latente hoy solo porque el mundo de la colonia es ±110 m: **cualquier juego con mundo > 327,67 m corrompe posiciones en silencio**~~ | **arreglada**: `WireSchema.pack` valida rango antes del `astype` y **lanza** con el tipo, la escala y qué hacer. Se lanza y no se recorta: recortar sería igual de silencioso, solo que con otro número equivocado |
| 48 | ~~**LAZO-6 — el servidor entra en estado terminal permanente.** `Server.advance` guarda contra `elapsed < 0` pero no contra NaN ni inf (`isnan`/`isfinite`: 0 ocurrencias en `src/engine/net/`). Medido: tras **un solo** `advance(nan)`, los 5 de 5 `advance(0.20)` siguientes lanzan y `tick` queda congelado en 0. **El servidor no vuelve a tickear jamás**~~ | **arreglada**: `Server.advance` rechaza lo no finito **antes de tocar el acumulador**, así que el error es del llamante y el servidor sigue vivo. Medido: tras el `advance(nan)`, 5 de 5 llamadas normales vuelven a correr y el tick avanza |
| 49 | ~~**`import_glb` ignora las transformadas de nodo**~~ | **cerrada en la Fase 21 por arreglo** (subsistema 70 + `R1`), Fase 20: ignorar la transformada del padre separa **29,955 m** contra un suelo de 7,1e-06, con la referencia leyendo el JSON por `json.loads` |
| 50 | ~~**`test_layering` no tiene meta-guardián**~~ | **cerrada en la Fase 21 por arreglo** (`R8`), Fase 20: paquete vacío sembrado y batería en rojo; borrar dos comprobaciones deja **27 verdes → 4 cortes destapan** |
| 51 | ~~**El listón de `consulta_1000` de `S6` está inventado**: 0,3 ms escrito con los 0,73 del panel ya medidos~~ | **cerrada el 2026-08-25 por decisión de dirección**, Fase 20: el 0,3 retirado, el **0,73 medido** en su lugar. **No indulta**: la consulta sigue roja por **×3,46** |
| 52 | **El lote por instancia del subsistema 66: medido y no implementado.** El panel midió **×39,81** con 64 plataformas (7,8205 ms → 0,2144); el código consulta una vez por instancia | Fase 20 |
| 53 | ~~**`ScalarCollider` no tiene variante dinámica**~~ | **cerrada en la Fase 22 por arreglo** (subsistema 75 + `U1`): `ScalarDynamicWorld` escrito **y el producto migrado a él**. El frame pasa del **208–307 %** del presupuesto de gameplay al **16–21 %**. Migrarlo destapó dos defectos que ningún test veía |
| 54 | ~~**El cuerpo es esfera, no cápsula**~~ | **cerrada en la Fase 22 por arreglo** (subsistema 80 + `U6`, `U7`): `closest_contact_capsule` con su coste publicado — **×9,83 [8,10 · 11,26]** sobre la esfera, con la covariable (pruebas finas) al lado. El primer número que publiqué, ×2,96, **subestimaba por ×3,33**: su referencia era la misma función |
| 55 | **Solo transformadas rígidas en plataformas**, hoy con guarda `NotRigid` en vez de supuesto mudo —la revisión midió **6 m** de error con escala 2×—, pero la capacidad sigue fuera | Fase 20 |
| 56 | **N materiales que comparten imagen gastan N capas de textura**: **8,0× de VRAM** medido (2.731 KiB contra 349.524 B) y 72 subidas en vez de 9. No se arregla porque exige **contar referencias** en `_liberar`, en el camino de recarga en caliente de la Fase 5c — el único trozo de `materials.py` que la revisión declaró **no** haber auditado | Fase 21 |
| 57 | **El hueco de 1,73 contra 1,5**: `MOVIMIENTO_MS` 1,0 más `CONSULTA_MS` 0,73 pasan del techo de gameplay del §4. Los dos brazos miden escalas distintas y el banco no los suma, así que **no es una puerta que falte: es un hueco declarado**. De dónde sale la diferencia es decisión de dirección | Fase 21 |
| 58 | **`base_vertex` no se puede acotar desde la capa RHI**: es el único de los cinco parámetros de `draw_indexed` que ni la RHI ni el driver validan —`base_vertex=4` dibuja otra banda y `1000` no dibuja nada, **las dos con éxito**—. Acotarlo necesita el stride y `WgpuPipeline` solo guarda los layouts. **Declarado en el docstring en vez de prometido** | Fase 21 |
| 59 | ~~**El nodo dinámico se aplana como estático**~~ | **cerrada en la Fase 22 por arreglo** (subsistemas 78 y 79 + `U8`, `U9`): sale como nodo propio, con su malla en local, su transformada y sus `extras`. **Y su posición es dato vivo**: desplazarla en el `.glb` mueve observables, comprobado con `source_origin`, que el motor no publicaba |
| 60 | **Resuelta en la [fase 30](fase30-informe.md).** `correr()` usa `Engine.run` tanto sin ventana como con presentación. Se verifica la llamada a cada paso y se conserva la ruta de referencia. | Fase 21 |
| 61 | **Resuelta en la [fase 28](fase28-informe.md).** `read_texture_region` y `_read_backbuffer` conservan la región lógica y delegan la alineación de cada fila en la cola. | Fase 21 |
| 62 | **El guardián de puertas por absoluto tiene su alcance declarado**: cierra el punto ciego de `TestN1` sobre `tests/` —cero puertas, sin excepciones— pero solo mira `assert` con comparación. Una puerta con `pytest.approx` o dentro de un helper que lanza es invisible, un umbral que sea una **llamada** lo descarta por no-constante, y no ve tiempos leídos de un JSON | Fase 21 |
| 63 | **Pendiente repetir C14 en el portátil de referencia.** En la fase 22 hubo un `XPASS(strict)` en el CI y cinco fallos aislados con 119 %, 126 %, 116 %, 109 % y 127 % del umbral. La dispersión entre 2,06 y 3,04 superó la referencia de 1,30. Las ocho ejecuciones de la nueva caché del bloque 104 corresponden al servidor. | Fase 22. [Procedimiento de repetición](fase26-bloque104-pc.md) |
| 64 | **El desempate por distancia de `closest_contact` puede ser código muerto.** Entró para arreglar 72 discrepancias de apoyo y era cierto entonces; el arreglo posterior de `_pick_support` absorbió su trabajo. Medido: **0 diferencias en 16.813 contactos de 100.800 posiciones**, batería completa sin fallos, 484 cuerpos idénticos. **No se retira**: «no encontré un caso» no es «no existe ninguno», y el coste está cronometrado en ×1,00 | Fase 22 |
| 65 | **Los 23 cuerpos de `U3` entre 2,5e-05 y 5,0e-05 m** de divergencia entre los dos caminos. Es ruido de `float32` acumulado y está dentro del régimen que la tolerancia declara, pero conviene que se sepa que existen: el peor de 2.025 es exactamente el listón | Fase 22 |
| 66 | **Cerrada en F25.** En `test_backbuffer.py::TestC21` (×2) el canal verde de 0,5 lineal da 187,516 sRGB. Se admiten sólo 187 o 188 con los otros bytes exactos | Fase 24 |
| 67 | **Corregida en F25**. Profundidad en cascadas y clústeres, productor de audio independiente del dibujo. [Resultados y control](fase25-informe.md) | Observados en F25 |
| 68 | **Presupuesto del valle**. Mediana de p99 bajo 1,5 ms en el servidor, con variación entre sesiones. Falta la [medición en frío en PC](fase25-prueba-pc.md) para validar CPU y 60 FPS con GPU | Fase 25 |
| 69 | **Control y dibujo en el PC**. Falta comprobar el mando físico, el cambio de aplicación y la cadencia con aceleración gráfica. [Procedimiento](fase26-bloque105-pc.md) | Fase 26 |

---

## 7. El proceso, y lo que ha encontrado

Cada fase recorre siete pasos obligatorios: **diseño escrito → panel de jueces →
implementación → revisión adversarial → informe → commit → push con el CI en
verde**. El panel juzga el diseño *antes de la primera línea de código*. El
séptimo paso existe porque faltaba: la Fase 11 entera se cerró en local y se
acumularon 38 commits sin subir.

**Lo que el panel ha atrapado antes de implementar, en veintitrés fases:** un esquema
de timestamps inimplementable (F2), un `world.iter` con proxies vivos a 3× el
presupuesto —medido, no opinado: 1.081 ns/entidad— (F3), el GIL retenido por
`json.loads` que refundó la arquitectura de assets (F5), una escala objetivo
autoimpuesta por una cita invertida (F11), en la F13 **seis de los ocho
criterios de salida a la vez** —uno de ellos, C1, aprobado por su propio sabotaje
con nota perfecta—, en la F14 la **premisa central del diseño**, derribada con
una cifra que el propio documento escribía una página antes: «1 a 3 ticks base
distintos» contra los **18** que su §51 implicaba, y en la F16 **la hipótesis
central otra vez** —el brazo agrupado que el v1 daba por ganador es **1,55–1,88×
MÁS LENTO**, IC90 [1,3196..1,9484]— junto con el descubrimiento de que **el suelo
del 55 se recalibraba hasta valer lo que el frame**, que era lo que tenía
bloqueado a U3. Y en la **F17**, dos frentes enteros **antes de escribir una
línea**: el suelo de la técnica de U2 queda *en* su propio umbral (0,5979–0,6763
contra 0,60), y el subsistema 44 entra con el presupuesto gastado —física llana en
**10,3388 ms** contra los 3,0 del §4— sobre un producto que no usa el terreno.

En la **F20** derribó los **diez** criterios del diseño antes de escribir una
línea. Y en la **F21**, los **ocho**: seis no arbitraban, cuatro de sus cinco
sabotajes no separaban, y **los tres supuestos de reutilización que el diseño
declaraba «sin verificar» eran falsos** — el material de `InstancedMeshFeature`
viaja por instancia, `MeshAsset.submeshes` era un campo muerto con cero
consumidores, y el presupuesto no daba por el camino propuesto (K=16 submallas,
**1,421 ms** contra 1,5). De ahí salió una enmienda a `engine.rhi` que el diseño
no contemplaba en ningún sitio, medida en el propio adaptador: exponer
`first_index` y `first_instance` baja el coste a **1,9 µs por submalla contra
15**. **Van seis reutilizaciones falsas en dos fases.**

**Lo que la revisión adversarial ha atrapado después:** **23 en la Fase 11**,
**33 en la 12**, **45 en la 13**, **61 en la 14**, **64 en la 15**, **76 en la
16**, **68 en la 17**, **~60 en la 21** y **37 en la 24** (**37/37 confirmados**:
10 corruptores, 19 serios, 8 menores; 0 refutados; [acta](fase24-revision.md)) — todos con número ejecutado.

**Aquí hay que declarar la unidad, porque hay dos series y no son la misma.** La
de arriba cuenta **hallazgos**; el proceso escrito en `CLAUDE.md` maneja otra que
cuenta **defectos confirmados** y se mueve entre 10 y 24. De la Fase 21 se sabe
en las dos: **~60 hallazgos, unos 29 confirmados en la banda seria o crítica**.
Contra la serie de hallazgos está en mitad de la banda; contra la de confirmados
**se sale por arriba**, y en la dirección peor — el grueso no estaba en el motor,
estaba en el aparato que dice si el motor funciona.

**Las fases 18, 19 y 20 no figuran en la serie de hallazgos**, y no porque no
tuvieran revisión: es que sus informes no publicaron el recuento en esta unidad.
Se dice en vez de interpolarlo.

Y una tendencia que dice algo del método: los refutadores tumbaron **2 de 26** en
la Fase 13, **1 de 17** en la 14, **0 de 18** en la 15, **1 de 17** en la 16 y
**2 de 14** en la 17, con las gravedades movidas **todas a la baja** en las cuatro
últimas.

**Y en la Fase 17 los refutadores hicieron algo que no habían hecho nunca: traer
el arreglo.** Dos de los tres no se limitaron a confirmar o tumbar — midieron la
formulación alternativa y la ejecutaron. La guarda de validez que impide aflojar
el §4 y los tres factores que cierran el trinquete **salieron del refutador, con
sus mutantes muertos antes de proponerlos**. Cuanto mejor apunta el revisor,
menos trabajo le queda al refutador — pero el refutador sigue haciendo falta para
saberlo, y que no tumbe nada es el peor resultado posible para el revisado.

**Y una regla de operación que la Fase 13 aprendió a base de perderla**: la
revisión se lanza **en dos tandas** —las áreas primero, los refutadores después—.
De una sola vez, el panel se quedó sin sesión con los refutadores y la síntesis
sin correr, y la refutación es lo primero que se pierde siendo la mitad que da
valor: en la Fase 13 tumbó 2 de 26 hallazgos, corrigió 10 gravedades en los dos
sentidos, y en un caso **agrandó** el hallazgo al intentar tumbarlo.

### El modo de fallo dominante de este proyecto, y cómo ha mutado

No es escribir código incorrecto. Es **escribir un banco que no puede ver fallar
lo que juzga**. Van veintiuna fases y la forma concreta ha cambiado nueve veces:

| Fase | La forma que tomó |
|---|---|
| hasta la 11 | **el banco elige el caso donde su defecto es indetectable** — una semilla, un régimen sin truncado, mallas axiales |
| 12 | **el criterio mide media ruta** — C4 sumaba solo el pase que no puede crecer; C14 se evaluaba sobre la mediana del mejor bloque |
| 13 | **el banco mide un simulacro del producto** — C6 reimplementa el delta dentro del test, y el mecanismo que justifica no lo llama nadie |
| **14** | **volvió a la primera** — N4 se midió al 10 % de fracción móvil, el único régimen donde su conclusión era cierta |
| **15** | **el criterio aprueba el código SIN el mecanismo** — los cinco a la vez: quitar la ficha del cable dejaba la batería entera en verde |
| **16** | **el criterio no puede fallar por construcción** — una guarda acota el resultado (P1/bytes, recorrido total 0,14 %), el sabotaje no cambia ni un valor (`carga` nace en `np.zeros`), o el mutante edita una copia que nadie importa (`games` no vive en `src`) |
| **17** | **el criterio mide un artefacto con precisión creciente** — P6 pareaba frames con periodo 2 contra un motor que reconstruye la rejilla cada 8, así que **75 de 76 rebuilds caían en un solo brazo**: más muestras estrechaban el intervalo alrededor del número equivocado |
| **20** | **el sabotaje no separa, y nadie lo comprobó** — seis mutantes sembrados en el motor pasaban la batería en verde, entre ellos el transporte de plataformas **completamente muerto** publicando su observable **idéntico bit a bit** |
| **21** | **la referencia sale del mismo sitio que la cosa juzgada** — cinco de seis criterios tenían un brazo que no arbitraba, y en cuatro el oráculo compartía código o datos con el motor. El caso puro: el recorrido del grafo era exponencial **y el oráculo tenía el mismo defecto**, así que `R1` no podía cazarlo jamás |
| **21 bis** | **la puerta mide la máquina** — `C14` comparaba ms contra 0,5 sin denominador y se puso verde sola cuando la pasada fue rápida. Y **el trinquete que existe para matar eso no podía verla**, porque reconoce un banco por lo que imprime |

La tercera es la peor, porque el banco puede estar impecable y el producto no
tener nada que ver con él. Lo que la destapó fue **cerrar el lazo**: hasta que no
hubo un cliente que consumiera lo que el servidor manda, no había forma de saber
que el banco y el producto habían dejado de ser lo mismo.

**Y la cuarta fila es la que obliga a reescribir esta sección entera.** Hasta la
Fase 14 se podía contar como una progresión: cada fase descubría una forma más
sutil que la anterior. No lo es. La 14 arregló la forma de la 13 —los tres
criterios que medían un simulacro hoy arbitran— **y cometió la forma de la 11**,
la más antigua y la más burda: elegir el régimen en el que la conclusión sale.

Lo hizo, además, en un fichero que citaba la regla que lo prohíbe. No hace falta
mala fe: se elige el parámetro «para que el banco separe», y eso *es* elegir la
escena por su resultado. La lección operativa cabe en una línea:

> **Un parámetro normativo no se ajusta para que el banco separe. Si a la
> fracción normativa el criterio no separa, el resultado es que no separa.**

**Y la quinta fila cierra el argumento de que esto sea una progresión.** La Fase
15 no descubrió una forma más sutil: descubrió que las cinco anteriores compartían
una raíz. El banco se escribe **contra el mecanismo que uno acaba de poner, en
vez de contra el fallo que el código podría cometer**. Por eso N3 aprobaba un
árbol sin ficha, N4 daba 20 de 20 con el código de antes del 58, y N1 leía un
diccionario escrito en el propio test.

Lo que separa las dos cosas no es más cuidado al escribir el banco: es **romper el
código a propósito y comprobar que el banco lo nota**. La Fase 15 dejó la campaña
como paso obligatorio antes de cerrar, y su primera corrida encontró que **tres de
los arreglos de esa misma fase sobrevivían**: el código estaba arreglado y el test
no estaba escrito.

> **Un mecanismo sin sabotaje ejecutado no está verificado, aunque lo haya
> escrito quien conoce el fallo.**

**Y la Fase 16 midió el límite de esa defensa: la campaña también puede sobrevivir
por vacío.** De los cuatro defectos que hubo que arreglar en el arnés de
`m59_mutantes.py` antes de creer su «7 de 7», **tres se leían exactamente igual
que la cobertura**: el mutante editaba una copia de `games/` que nunca se
importaba —y por eso el **control inocuo también sobrevivía**, no por ser
inocuo—, otro sustituía una sonda que devuelve 12 por una constante que vale 12, y
un tercero mutaba el `assert` en vez del producto, o sea apagaba a su propio
detector. Y en el mismo frente, el sabotaje de una columna que nace en `np.zeros`
y nadie mueve **no cambiaba ni un valor**.

> **Un sabotaje que no cambia un valor y un mutante que edita código que nadie
> importa producen el mismo verde que un motor correcto. Lo que separa los tres es
> un control que falle: si el control no muere, la campaña no midió nada.**

Solo en la Fase 11 fueron seis casos de la primera forma:

| Criterio | Por qué no podía ver su defecto |
|---|---|
| C11 raycast | una sola semilla; con 20, tres suspendían |
| C15 partículas | 600/s a 1/60 = **10,0 exacto**, el único régimen sin truncado |
| C14 skinning | el oráculo repetía el error de la GPU: coincidían a 2,98e-8 y los dos estaban a **60,945°** de lo correcto |
| C10 transform | todas las mallas con normales axiales y escala uniforme |
| C20 pausa | el banco eligió un sistema de presentación de **solo lectura** |
| C5 física | el guardián llevaba dos fases corriendo solo en C, sin ejecutar la línea de Python que fue escrito para vigilar |

Y arreglándolos, **tres veces mi propio banco tampoco discriminaba**; en la Fase
15 volvieron a ser tres, esta vez sobre arreglos recién escritos. Por eso la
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
7. **La escena es parte del criterio** (Fase 12, confirmada en la 13). El mismo
   sabotaje de C2 **aprueba los dos umbrales** sobre dos componentes inventados y
   los suspende sobre la colonia; y C11 no separaba **0,000°** sobre rampas.
8. **Un umbral absoluto que cae dentro de la banda térmica no es un criterio**
   (Fase 13). Se expresa como **cociente pareado** —medido: 1,83× más estable que
   la fracción de un presupuesto, y 4,2× contra 1,64× frente a los absolutos— y
   si el veredicto cambia entre las colas p10 y p90 se emite **sin veredicto**
   con el motivo.
9. **Sobre esta clase de máquina un TECHO absoluto no es publicable** (Fase 13).
   C7 dio una banda de 20× donde se esperaba 1,52×. Lo que sí es publicable son
   los cocientes y las **atribuciones**: qué partida se rompe no cambió en
   ninguno de los cuatro barridos.
10. **Un estadístico tiene que medir lo que su nombre dice** (Fase 13). El
    barrido del 47 usó tres antes de acertar: el cociente de µs/cliente —que baja
    con `k` por pura aritmética—, el residuo del ajuste —que aquí lo domina el
    ruido, 4,6 % a 51,0 % en siete corridas— y por fin el recorrido entre
    extremos, que aguanta 10 de 10.
11. **Un parámetro normativo no se ajusta para que el banco separe** (Fase 14).
    N4 se publicó en 7,09× con el 10 % de las entidades moviéndose; en el 71,7 %
    normativo son **1,373×**, y el vigilante que aquel commit declaró inútil sí
    separaba —56 contra 1—. Es la regla 7 otra vez, y esta vez la incumplió quien
    la citaba en el mismo fichero.
12. **Una campaña de mutación corre sobre un árbol AISLADO** (Fase 14). Sobre el
    compartido, tres corridas de la misma batería en el mismo commit dieron
    **0, 2 y 4 fallos**, y un `finally` no sobrevive a un `kill`: un agente dejó
    `udp.py` mutado. El barrido levanta su `git worktree` y comprueba que no tocó
    el repositorio.
13. **Un resultado que solo existió en la sesión que lo produjo no cuenta**
    (Fase 14). Un commit afirmó «4 mutantes, 0 sobreviven» con la campaña corrida
    desde un directorio temporal y sin guardar — el mismo reproche que esa fase le
    hacía a la 12 con sus 17 hallazgos sin expediente. Es el paso 7 del proceso
    —una fase que solo existe en una máquina no está cerrada— aplicado a las
    mediciones.
14. **La banda de un criterio es el INTERVALO DE CONFIANZA del estimador, no la
    dispersión de la muestra** (Fase 15). N2a publicaba el p10-p90 de los
    cocientes por ronda, que describe cómo varían las rondas entre sí y **no
    encoge al medir más**: anchura 0,383 con n=12 y 0,329 con n=40, y **11 de 11
    corridas sin veredicto**. Con el IC bootstrap de la mediana pareada la
    anchura baja a 0,0926 y el veredicto existe — y es **NO SUPERADO**. Un
    criterio que no puede concluir por construcción no es un criterio: es una
    excusa con formato de número.
15. **Un criterio se comprueba contra el fallo, no contra el mecanismo**
    (Fase 15). Los cinco criterios nuevos de esa fase aprobaban el código **sin**
    el mecanismo que existían para medir: quitar la ficha del cable dejaba la
    batería entera en `rc = 0`. Todo criterio nuevo entra con su mutante, y el
    mutante corre **antes de cerrar la fase**.
16. **Un registro escrito a mano no ata nada** (Fase 15). N1 recorría un
    diccionario dentro del propio test: un banco con umbral por absoluto de 8,0
    ms imprimía «SUPERADO» y el criterio pasaba 6 de 6. Lo que se declara se
    **descubre** —quien publica veredicto declara contra qué— y lo declarado se
    contrasta con la constante que el código usa de verdad.
17. **Un sabotaje tiene que cambiar un valor, y hay que contar cuántos** (Fase 16).
    Corromper `carga` poniéndola a cero daba **0 divergencias**, y la causa no era
    el testigo: la columna nace en `np.zeros` y ningún agente la mueve en 8 ticks.
    En `accion`, 7 de 399 filas tenían algo que romper. Corrompiendo por **suma**,
    el mismo testigo da 349 por columna. Un sabotaje se valida por el número de
    valores que movió, no por leer su código.
18. **Un criterio acotado por una guarda no tiene rango dinámico** (Fase 16). El
    fallback de `encode` acota `bytes_delta <= bytes_foto` **por construcción**: el
    criterio de bytes de P1 salía SUPERADO con **0 deltas emitidos** y su recorrido
    completo era del **0,14 %**. Antes de publicar un criterio hay que medir
    **cuánto puede moverse**, no solo si pasa.
19. **Un desglose que no discrimina se lee igual que uno que sí** (Fase 16). El
    recuento «por columna» sumaba en las cinco a la vez cuando la fila faltaba:
    con el bucle reducido a `pos`, seguía dando **50 en las cinco**. Un testigo que
    dice «todo roto» sin haber comparado nada pasa por exhaustivo.
20. **Un test que lee el texto fuente no detecta ningún fallo de comportamiento**
    (Fase 16). El único test que tocaba la ruta de `HeightMap` por `AssetServer`
    comprobaba que **seis cadenas** estuvieran escritas en `server.py`: la ruta no
    se ejecutó de punta a punta **en cuatro fases**, y cargar cualquier `.r16` por
    el servidor lanzaba `AttributeError` dentro del hilo del frame con el estado ya
    publicado. Medido: con un `raise RuntimeError` como primera sentencia de la
    rama, **176 tests** de los siete ficheros que tocan `AssetServer` seguían
    pasando.
21. **Una predicción de alcance escrita antes de medir es lo único que impide
    racionalizar después** (Fase 16, y es la única de esta lista que salió de
    acertar). El v2 declaró «si el emparejamiento por tabla no baja del 0,60 del de
    ordenación, U4 no se abre» **antes de la primera medición**. P4 dio **0,8482**
    y el frente quedó fuera del alcance sin discusión.

22. **Un criterio puede medir un artefacto con precisión creciente** (Fase 17). El
    de contaminación pareaba frames alternos contra un motor que reconstruye la
    rejilla **cada 8**: por aritmética, **75 de 76 rebuilds** caían en un solo
    brazo. Subir el `n` estrechaba el intervalo **alrededor del número
    equivocado** —de ahí un `1,0048` publicado con anchura 0,067—. Con el periodo
    del muestreo coprimo con el del motor, la contaminación real es **cero**. Antes
    de estrechar un intervalo hay que preguntarse **con qué periodicidad del
    sistema medido está resonando el muestreo**.
23. **Atar un producto no ata sus factores** (Fase 17). El trinquete del suelo ataba
    `iteraciones × muestra × 2`, que es una hipérbola: 96→960 y 30.000→3.000 dejan
    el producto intacto y mueven el coste real **×3,538** con la batería verde. Se
    atan los factores —llamadas, bytes movidos, tipo— y cada mutante muere por el
    suyo.
24. **Una tolerancia dentro de una conjunción es un techo más alto** (Fase 17).
    Cambiar `cociente ≤ K **y** K × suelo ≤ absoluto` por `cociente ≤ K **y**
    deriva ≤ tolerancia` sube el techo real a `absoluto × tolerancia`: medido, **16
    de 40 corridas aprobaban** donde la regla anterior aprobaba **0 de 40**. La
    respuesta correcta a «el denominador se ha ido» no es ensanchar el techo: es
    **SIN VEREDICTO**. Y un umbral derivado se **redondea hacia abajo**, o el
    redondeo mismo afloja el presupuesto.
25. **Medir con la máquina cargada produce hallazgos falsos** (Fase 17). Cuatro de
    los seis cargos arbitrados de su revisión cayeron por eso, y la propia fase
    midió el factor: **×3,09** de sensibilidad del suelo a contención ajena contra
    **1,041** de dispersión intrínseca. Los revisores que miden tiempo **se
    serializan**, y el CI no se corre con agentes trabajando.
