# Revisión adversarial — Fases 7 y 8

Síntesis de seis lentes, con re-ejecución propia de todo lo marcado «corruptor» y del hallazgo más grave de cada lente. `[S]` = reproducido por mí, en mi propio banco, con salida pegada. Sin GPU, sin ventana, sin cronometraje (ningún hallazgo de abajo depende del reloj: todos son hechos estructurales, comparaciones de salida contra fuerza bruta O(n²) / `argsort` estable / teoría cerrada, o números publicados que se recalculan). BLAS a 1 hilo. numpy 2.5.1, CPython 3.14.6.

## Veredicto — sí, hay que arreglar dos cosas antes de seguir

**C1 y C2. El resto puede esperar a la fase siguiente, pero estas dos no, y una de ellas contradice a los dos refutadores que la tocaron.**

1. **C1 — la clave de la rejilla se calcula en int32, y existe un régimen en el que el fallo es SILENCIOSO.** Los refutadores de L1 y L2, por caminos independientes, concluyeron lo mismo: «al desbordar siempre revienta, es ruidoso, gravedad media». **Eso es falso, y lo he acotado exactamente.** El fallo es silencioso **si y solo si `n+1` es potencia de dos** — porque entonces `n+1` divide a 2³², el `np.mod` sigue recuperando el índice y `orden` sale como permutación válida, mientras el *agrupamiento* es basura. Medido: `nearest()` devuelve **300/300 respuestas erróneas, `sin_objetivo`=0, sin excepción**, contra 0/300 de la misma rejilla arreglada sobre la misma escena. Eso es exactamente la categoría «salida incorrecta sin que nada avise», y es la que ambos refutadores declararon inexistente tras barrer cientos de configuraciones. El arreglo es una línea y su control nulo da salida idéntica.

2. **C2 — la recarga en caliente apaga la física del slice para siempre y los tres asertos del test de recarga pasan igual.** Reproducido: 700 frames con `pares_resueltos_total = 0` y los solapes agente-agente pasando de **158 a 6.149**, con `conservación=ok`, `recolecciones subieron=ok`, `generation>0=ok`. Y además la rejilla «autorrecuperada» pierde su parametrización: `cell_size` cae de 18,97 a 12,0. El camino es el que `slice-v1.md:249` declara como criterio.

Todo lo demás son guardas que no guardan, controles que no controlan y dos frases de informe que no describen lo que se hizo. Ninguno invalida un veredicto publicado de las Fases 7 u 8: el criterio A sigue cumpliendo aunque se corrija el conversor (+1,71 % contra un umbral del 2 %), y la escala de 1.000 agentes sobrevive.

---

## Defectos confirmados

### C1 — `SpatialGrid.rebuild`: la clave se evalúa en int32; con `n+1` potencia de dos el resultado es incorrecto EN SILENCIO
**Gravedad: corruptor.** `src/engine/spatial/grid.py:147`, con `cell_of` (:111) devolviendo int32.
**Confirmado por dos lentes independientes (L1 y L2). Ambos refutadores lo rebajaron a «media» por «no es silencioso». Refuto la refutación.** [S]

Mecanismo (reproducido):
```
cell_of dtype = int32  valores = [0 57599]  n_cells = 57600
np.multiply(int32[57599], 40001, out=int64) -> -1990949697  exacto = 2304017599  OVERFLOW = True
```

La ley del régimen silencioso, que nadie había aislado (`s3_potencia2.py`), mundo 2791×2791, celda 1,0:
```
  n= 1022 n+1_pot2=False desborda=True  perm=False (indices fuera de rango) -> RUIDOSO
  n= 1023 n+1_pot2=True  desborda=True  perm=True  agrupamiento_correcto=False  <- SILENCIOSO
  n= 1024 n+1_pot2=False desborda=True  perm=False -> RUIDOSO
  n= 2047 n+1_pot2=True  desborda=True  perm=True  agrupamiento_correcto=False  <- SILENCIOSO
  n= 4095 n+1_pot2=True  desborda=True  perm=True  agrupamiento_correcto=False  <- SILENCIOSO
  n= 8191 n+1_pot2=True  desborda=True  perm=True  agrupamiento_correcto=False  <- SILENCIOSO
```
4 de 4 potencias de dos silenciosas; 7 de 7 no-potencias ruidosas. Y el caso apareció **solo** en mi barrido aleatorio de 300 configuraciones (1 de 300: `lado=2791 n=4095`), que es por qué los dos barridos anteriores lo dieron por inexistente:
```
caso: lado=2791 n=4095 n_cells=7789681 cmax*(n+1)=31898554368
  es permutacion valida            : True
  bit-identico al argsort estable  : False
  posiciones que difieren          : 4093 de 4095
  celdas[orden] es NO DECRECIENTE  : False    (1801 inversiones)
  celdas cuyo bloque contiene indices de OTRA celda: 4092 de 4094
  ninguna excepcion lanzada: True
```

Consecuencia sobre el consumidor que **no** pasa por `_expandir` — control pareado de salida, misma escena, misma `rings`, roto contra arreglado (el arreglo = `cell_of(...).astype(np.int64)`):
```
  n= 1023 lado=1500 n+1_pot2=True  prod=  2302872576 desb=True
       SpatialGrid: erroneas=299/300 sin_objetivo=3
       GridInt64  : erroneas=  3/300 sin_objetivo=3
  n= 4095 lado=2791 n+1_pot2=True  prod= 31889993728 desb=True
       SpatialGrid: erroneas=300/300 sin_objetivo=0     <-- SIN EXCEPCION, SIN FALLBACK
       GridInt64  : erroneas=  0/300 sin_objetivo=0
  n=  511 lado=1500 (CONTROL NULO, no desborda)
       SpatialGrid: erroneas= 15/300   GridInt64: erroneas= 15/300   (identico)
```

Lo que sí concedo a los refutadores, y hay que decirlo: **por el camino de `CollisionWorld` el fallo es ruidoso siempre**, incluso en el régimen potencia-de-dos, porque `_expandir` deriva conteos del agrupamiento y explota (`ValueError: repeats may not contain negative values`, 4/4 casos con n=1023 a lados 1500/1600/1800/2000). Y las configuraciones **enviadas** caben con margen: MUNDO=110 → 57.600 celdas, n máximo publicado 20.000, producto 1,10e9 contra 2,147e9 (margen 1,95×). Verificado: n=20.000 en la rejilla del slice sale bit-idéntico al `argsort` estable.

**Arreglo mínimo:** `cell_of` devuelve int64 (`(cz.astype(np.int64) * self.cells_x + cx)`), que es lo que el resto del camino ya asume. Más una validación en `__init__` de `SpatialGrid` —hoy no hay ninguna sobre `n_cells`— y una guarda explícita `n_cells * (capacidad+1) < 2**31` en `CollisionWorld`. **No** sirve el aserto `np.bincount(orden).max()==1` que L1 propone: en el régimen silencioso `orden` **sí** es permutación y el aserto pasa; el invariante que hay que comprobar es `np.all(np.diff(celda_de_punto[orden]) >= 0)`.

---

### C2 — `importlib.reload` apaga `colisionar` para siempre, en silencio, y el test de recarga lo bendice
**Gravedad: alta.** `games/colonia/gameplay.py` (`_fisica = None` de módulo; `colisionar` hace `return` si es None). Test ciego: `tests/test_slice.py::test_sobrevive_a_una_recarga_en_caliente_en_medio`. Hallazgo de L6. [S]

```
--- ANTES DE LA RECARGA (300 frames con colisionar) ---
  frames de fisica          = 300
  pares_resueltos_total     = 55131
  estaticos_resueltos_total = 5047
  solapes agente-agente     = 158
  grid.cell_size            = 18.973665961010276
  tras importlib.reload -> g._fisica is None: True
--- DESPUES DE LA RECARGA (700 frames mas) ---
  frames de fisica          = 0
  pares_resueltos_total     = 0
  solapes agente-agente     = 6149
  grid.generation           = 88  grid.cell_size = 12.0     <-- la rejilla TAMPOCO se recupera entera
--- los tres asserts del test existente ---
  conservacion rota?   False | recolecciones subio? True | generation > 0? True
  => el test PASA con la fisica 700 frames apagada
```

Confirmo también el hecho de cobertura de L6: `colisionar` tiene **cero llamantes** fuera de `games/colonia/__main__.py:217`; el helper `_correr` del propio test de recarga no lo incluye en su lista de sistemas.

**Arreglo mínimo:** que `colisionar` **lance** en vez de retornar cuando `_fisica is None` (es lo que `asignar_objetivos` ya hace ante un segundo arquetipo; no hay otro llamante que romper, y `--sin-fisica` ni siquiera mete el sistema en el schedule). Y que el test de recarga corra `colisionar` y asserte `stats_fisica()['frames'] > 0` después. Aparte, la pérdida de `cell_size` 18,97→12,0 es un segundo defecto del mismo tipo que ninguno de los dos arreglos toca.

---

### C3 — `px_por_rs` invierte la convención del propio shader: el criterio A es circular y esconde una sombra +1,70 % grande
**Gravedad: alta.** `games/gargantua/medir.py:136-160` contra `gargantua.py:233-241`. Hallazgo de L3. [S] (bisección RK4 propia, N=200.000, φ_max=60, con la inicialización del shader `du = -cr/(r0·ct)`)

```
     D | theta_borde(biseccion RK4) | theta(px_por_rs) | theta_GR estatico | ODE/GR-1
   30.0 | 0.08670030                | 0.08670030       | 0.08525015        |  +1.701 %
   20.0 | 0.13021673                | 0.13021673       | 0.12695533        |  +2.569 %
   13.0 | 0.20089429                | 0.20089429       | 0.19321148        |  +3.976 %
   10.0 | 0.26191963                | 0.26191963       | 0.24904151        |  +5.171 %

  D= 30.0 px del shader=104.302 | con px_por_rs = 2.59808 r_s (-0.0000 %) | con la tetrada GR = 2.64249 r_s (+1.7095 %)
  D= 13.0 px del shader=244.369 | con px_por_rs = 2.59808 r_s (-0.0000 %) | con la tetrada GR = 2.70416 r_s (+4.0833 %)
```
Idénticos a **ocho cifras** entre la bisección de la ODE y el `asin` de `px_por_rs`, en las cuatro distancias. El shader construye `dir` en una base cartesiana euclídea, o sea usa un ángulo de **coordenada** donde hace falta el de la **tétrada del observador estático** (falta el factor 1/√(1−r_s/r) en la componente radial). El verificador comparte el error, así que publica −0,0000 %.

Lo que **no** sostengo, siguiendo a su refutador: «el criterio A no puede fallar nunca» es falso — A sí caza el sabotaje de curvatura cero. El enunciado exacto es: *A es ciego al mapa píxel→b porque el conversor lo comparte*. Y ningún veredicto se cae: con el conversor GR, D=30 da +1,71 %, por debajo del umbral del 2 %; solo suspendería acercando la cámara.

**Arreglo mínimo:** derivar el conversor de la teoría cerrada del observador, `sin θ = b_c·√(1−r_s/D)/D`, y corregir el shader aparte. Escalar solo el shader **no** rompe la circularidad. Y hay que quitar de `docs/fase8-informe.md` §3 la frase de que el +0,364 % está «verificado en test»: el test solo compara `px_por_rs` contra `D·tan θ`, nunca contra la geometría.

---

### C4 — `_criterios` publica B1 y B2 sobre un radio inventado, sin marca; y con eso `criterio_G` puede declarar «cazada» a dos imágenes idénticas
**Gravedad: media.** `games/gargantua/__main__.py`, rama `except MedicionInvalida: radio_px = min(img.shape[:2]) / 6.0`. Hallazgo de L6. [S]

```
  SANA   : A_radio_rs=2.6155  A_desviacion_pct=0.6694  B1_contraste=4.848  B2_lateralidad=1.0
  GUARDIAN DISPARADO (un solo pixel central a 60):
     A_radio_rs=None  A_error='el centro no es negro...'  A_sesgo_aparato_pct=0.0
     B1_contraste=4.848  B2_lateralidad=1.0  B2_radio_px=207.8
  claves de invalidez para B1/B2: NINGUNA
```
Y el falso «cazada», dos imágenes que difieren en **un píxel** y tienen la misma física:
```
  hi_R   B1_real_sana  B1_publicado_sana  B1_publicado_saboteada  separacion  cazada
   1.2         1.0000              1.000                   1.000         1.0  False
   1.4         4.8480              4.848                   1.000       4.848  True
   1.5         4.8480              4.848                   1.000       4.848  True
   1.6         4.8480              4.848                   4.848         1.0  False
```
El hueco es estrecho (anillos de 1,4–1,5 R, más estrechos que el 1,6 R del diseño) y en la corrida publicada de la Fase 8 las cuatro variantes tienen A válido, así que **ningún número publicado salió del fallback**. Es una mina armada.
**Arreglo mínimo:** si `radio_sombra_px` lanza, emitir `B1_contraste`/`B2_lateralidad` como `None` con su `B1_error`/`B2_error`. `sep()` ya trata `None` como «no obtenido»; no rompe nada aguas abajo. `_criterios` no tiene ni un test.

---

### C5 — `pares_resueltos` cuenta pares que no resuelve; `inactiva` da False para una física que no mueve nada; y el docstring promete un campo que no existe
**Gravedad: media.** `collision.py:314` (`resueltos += len(ci)` antes de calcular `seguro = dist > 1e-6`). Hallazgo de L1. [S]

```
  pares_candidatos=1999000 pares_resueltos=5997000
  desplazamiento_max=0.0  inactiva=False
  pos cambio? False  max|dpos|=0.0
  campos de PhysicsStats: [...'pares_resueltos','penetracion_max','desplazamiento_max',...]
  existe campo de coincidentes: False
```
Confirmo la parte refutada por su refutador: el criterio G **sí** caza al saboteador «NuncaSepara» (la separación de s16 es simétrica y además la guarda de residuo dispara), así que la gravedad «alta» no era. Queda: un contador que miente en escenas degeneradas, un docstring que promete `pares_coincidentes`, y `desplazamiento_max` medido sobre el acumulador y no sobre `pos`.
**Arreglo mínimo:** `resueltos += int(seguro.sum())` y añadir el campo prometido.

---

### C6 — el auditor de frontera perdió cuatro roturas al exceptuar `self`/`cls` léxicamente, y su propio control no se amplió
**Gravedad: media (defecto del aparato de medir).** `tests/test_slice.py::auditar`, rama (b), introducida en `fd26109`. Hallazgo de L6. [S]

```
  5-original (la del test)                   -> CAZA
  5-parametro renombrado a self              -> no caza
  5-rebind a un local 'self'                 -> no caza
  clase de juego que HEREDA del motor        -> no caza
  cls sobre clase del motor                  -> no caza
  getattr sobre privado (control positivo)   -> CAZA
  __dict__.get sin subscript                 -> no caza    (agujero preexistente, no regresion)
```
Es el patrón que este proyecto ya ha pagado tres veces: el instrumento se estrechó y su control no. Sigo a su refutador en que el riesgo es hoy hipotético: la única clase de `games/` con base es `GargantuaFeature(RenderFeature)`, y `RenderFeature` tiene `__slots__ = ()`.
**Arreglo mínimo:** sembrar las cuatro variantes en el `parametrize`. **No** aplicar el arreglo principal que L6 propone («exento solo si ninguna base viene de engine»): rompe `GargantuaFeature` con 31 falsos positivos.

---

### C7 — `penetracion_honesta` tiene un punto ciego fijo y determinista, y un NaN desaparece del mundo sin contador
**Gravedad: media.** `collision.py:559` (`np.random.default_rng(0).choice(...)`, RNG literal reconstruido en cada llamada; `self._rng` del constructor no se consume nunca) y `:569`. Hallazgo de L1. [S]

```
  par catastrofico colocado en dos indices que la muestra fija nunca elige (n=8000):
    penetracion_honesta  -> (0.9700455, 2569)
    penetracion_residual -> (1.0,       9636)
  un NaN en pos:
    warnings: ['invalid value encountered in cast']   <- desde grid.py:107, nadie lo captura
    resueltos=0  pen_max=0.0
    penetracion_honesta  -> (nan, 0)      <- CERO pares sobre tolerancia
    penetracion_residual -> (0.0, 0)
```
El aserto `assert sobre == 0` de `test_los_agentes_dejan_de_solaparse` pasa con el mundo lleno de NaN. `benchmarks/s16_fisica.py:209` usa este verificador a n=5.000, o sea con el 18 % de la población fuera de la muestra para siempre.
**Arreglo mínimo:** usar `self._rng`; contar los no finitos como violación (`~np.isfinite`) o añadir `agentes_no_finitos` a `PhysicsStats`; publicar la fracción muestreada junto al resultado.

---

### C8 — `radio_estatico` entra por dos sitios y nada comprueba que coincidan
**Gravedad: baja.** `collision.py:384-392` contra `:486`. Hallazgo de L1. [S]
```
  set= 3.0 step= 3.0 -> estaticos_resueltos=1 dist_final=3.5000 (teoria 3.5000)
  set= 0.5 step= 3.0 -> estaticos_resueltos=0 dist_final=2.5000 (teoria 3.5000)
  set= 1.0 step= 3.0 -> estaticos_resueltos=0 dist_final=2.5000 (teoria 3.5000)
```
El agente atraviesa el obstáculo y la física publica «cero estáticos resueltos». Nota: mi geometría rompe también en `set=1,0/step=3,0`, donde el refutador de L1 midió que aguantaba — el umbral depende de la escena, o sea que el modo de fallo es **menos** predecible de lo que su refutación concluyó. Sigue siendo baja porque los dos únicos llamantes usan la misma constante literal `RADIO_MONTON`.
**Arreglo mínimo:** guardar el radio en `set_estaticos` y quitar el parámetro de `step`.

---

### C9 — el control de `calibrar_estimador` no ejercita lo que dice ejercitar; el §7.3 del informe de Fase 8 declara arreglado algo que no lo está
**Gravedad: media (defecto del aparato + frase de informe falsa).** Confirmado por **dos lentes independientes** (L3 y L5). `medir.py:179-219`; `tests/test_gargantua.py::test_la_calibracion_ejercita_el_percentil`. [S]

Con el radio que el arnés le pasa de verdad (`med["radio_px"]`, no el ideal continuo):
```
  radio teorico continuo = 104.3018 px ; radio que el ARNES pasa (medido) = 105.0000 px
  r=105.0000 (el del arnes)  oc=0.00: +0.0000 %  oc=0.45: +0.0000 %  oc=3.00: +0.0000 %
  r=104.3018 (ideal continuo) oc=0.00: +0.1900 % oc=0.45: +0.1900 %  oc=3.00: +0.1900 %
  barrido de percentil (r del arnes, oc=0,45):
     p50= -0.4762  p60= -0.4762  p75= -0.3571  p90= +0.0000  p95= +0.0000  p99= +0.4762
  el test solo exige abs(sesgo) < 1.5 -> un control muerto (0,0) lo satisface: True
```
La banda ocluye azimutes horizontales y el p90 se lo llevan siempre los verticales: **`ocluir` no mueve el sesgo en el percentil que el criterio A usa**. La consecuencia sobre lo publicado es nula (`A_desviacion_corregida = A_desviacion − 0`), y el sesgo verdadero de un estimador azimutal por percentil sobre un círculo *es* cero — pero el control es incapaz de distinguirlo de uno roto, que es exactamente lo que §7.3 declara haber cerrado.
**Arreglo mínimo:** corregir la frase de §7.3, y hacer que el test exija que el sesgo **difiera** entre p75 y p99. **No** sustituir el control por el borde ondulado que L5 propone: inyectaría un sesgo espurio de ~1,25 pp sobre una sombra que es circular por construcción (Schwarzschild, sin espín).

---

### C10 — el estimador supone el centro en (W/2, H/2) y el centro real del fotograma está en (W/2−0,5, H/2−0,5)
**Gravedad: baja (mejora del instrumento, no número falso).** `medir.py:75`, `:244`, `:270`. Hallazgo de L4. [S]

Disco exacto rasterizado como el shader (fragmento evaluado en el centro del píxel):
```
   resolucion |  centro repo (W/2,H/2) | centro alineado (W/2-.5) | informe §3
  640x  360 |   +0.6694 % r_px= 52.50 |   +0.6694 % r_px= 52.50 | +0,669
  1280x 720 |   +0.6694 % r_px=105.00 |   +0.1900 % r_px=104.50 | +0,669
  2560x1440 |   +0.1900 % r_px=209.00 |   +0.1900 % r_px=209.00 | +0,190
  3840x2160 |   +0.1900 % r_px=313.50 |   +0.0302 % r_px=313.00 | +0,190
```
La columna del repositorio reproduce **las cuatro cifras de la tabla §3**; la alineada no. El defecto existe y es unilateral. **Pero el titular NO se mueve:** el +0,190 % de 2560×1440 es idéntico con y sin arreglo, y la bandera `A_limitado_por_cuantizacion` sigue en True en las cuatro filas. **La afirmación de L4 de que 1440p pasaría a −0,026 % no reproduce** (L4 pintó su disco de control en espacio de índices, no donde el shader lo pone). Su refutador tenía razón.

---

## Hallazgos refutados

- **«El desbordamiento de la rejilla es alcanzable por la API pública tal cual se envía»** (L2). Falso: `lado=500` no lo usa nadie; todos los llamantes usan MUNDO=110. Verificado: n=20.000 en la rejilla del slice sale bit-idéntico. Lo que sí es alcanzable es escribir 40.000 en el arnés (2,208e9 > 2^31).
- **«La cota real es 4,29e9 veces más fácil de alcanzar»** (L2) y **«margen 1,6×»** (L1). Los dos números están mal. El margen real de la configuración publicada es **1,95×**, que es delgado y es la razón de arreglarlo, no las cifras alegadas.
- **«El criterio G no caza al saboteador NuncaSepara»** (L1). Refutado por su refutador y no lo reabro: la separación de s16 es simétrica (`max(a/b, b/a)`) y además la guarda de residuo dispara con 95.478×.
- **`cell_of` no recorta para |coord| ≥ 2,147e9** (L2, «alta»). Cierto estructuralmente, pero el umbral está a 2,4 millones de veces la peor coordenada alcanzable (881,6 en 400 frames de apelotonamiento máximo), y el arreglo literal que propone **introduce una regresión**: con el clip antes del cast, un NaN sale como −2³¹ en vez de la celda 0. Baja, e higiénica.
- **`RhiGridDesincronizada` y las cuatro propiedades públicas sin guarda** (L2, «alta»). Refutado. El 91,7 % está **escrito en el docstring del propio fichero** (`grid.py:10-16`); `CollisionWorld` no acepta una rejilla externa; y el arreglo por firma `id()`+`__array_interface__` es exactamente el patrón que `collision.py:365-374` documenta como medido a 5× peor.
- **Vistas con stride, `_racha` con n variable, basura en `_cuantos`, buffers que menguan** (L1, L2). Probados y refutados por sus propias lentes; no los reabro.
- **B2 cambia de significado en la órbita** (L3). Refutado por la propia lente: `derecha.y ≡ 0`, `arriba.y ≡ +0,99849` para todo azimut.
- **`sim ON < sim OFF` como prueba de imposibilidad física** (L5). Su refutador lo midió pareado intra-proceso: 0/7 rondas a n=1500 y 0/7 a n=2000. La inversión era artefacto del protocolo de 8 procesos separados de la propia alegación.
- **«El radio del fallback está +15,1 % mal por casualidad de 720p»** (L6). Refutado: el cociente es 1,1505 exacto en las cuatro resoluciones 16:9. Sesgo fijo, no accidente.
- **«El arreglo del centro baja 1440p a −0,026 %»** (L4). No reproduce (ver C10).

## Números de los informes que no reproducen

Ninguno de los números que reproduje sale falso. Lo que falla son **dos frases de método** y **una omisión de dispersión**:

1. **`docs/fase7-informe.md` §3, la frase «Medido por descomposición dentro del frame real del slice —no restando dos corridas ruidosas»**. Es exacta solo para la columna `física p50` (el `perf_counter` de `gameplay.py:681`). `SIN_FISICA = "--sin-fisica" in sys.argv` es constante de módulo (`__main__.py:46`) leída en `main()`, así que **`sim OFF` y `sim ON` solo pueden venir de dos procesos distintos**. Confirmado estructuralmente, sin medir. La conclusión («la escala es 1.000 agentes») sobrevive; lo que hay que marcar es que las columnas `disponible` y «¿cabe?» cruzan procesos. Ojo: el arreglo que L5 propone (`sim OFF ≔ sim ON − física`) es **más optimista** que el brazo OFF real y no debe aplicarse a una tabla de presupuesto.

2. **`docs/fase7-informe.md` §4.1, «3 pasadas es donde cruza la tolerancia»**. La tabla reproduce **bit a bit** con la semilla 5:
```
regimen         n         1         2         3         5         8
permanente    2000    0.0000    0.0000    0.0000    0.0000    0.0000
apelotonado   2000    0.2259    0.0526    0.0149    0.0013    0.0001
apelotonado   5000    0.7151    0.4346    0.3147    0.1550    0.0556
```
Pero `residuo()` nunca barre la semilla. Con 8 semillas, apelotonado n=2000, **4 de 8 no cruzan en 3**:
```
 semilla         1         2         3         5         8   cruce(tol=0,02)
       1    0.4215    0.2097    0.1131    0.0072    0.0036   5
       2    0.4493    0.2223    0.0993    0.0220    0.0023   8
       4    0.4481    0.2263    0.1624    0.0472    0.0148   8
       5    0.2259    0.0526    0.0149    0.0013    0.0001   3
  3 pasadas sobre 8 semillas: p10=0.0145 p50=0.0433 p90=0.1279 max=0.1624  (tolerancia 0,02)
```
Con mi submuestra de 8 semillas el **p50 = 0,0433 no cruza**; con las 12 del refutador de L5 el p50 = 0,0180 sí. O sea: la prescripción está en el filo y el informe publica cuatro decimales de una sola muestra, lo que Constitución §4.4 prohíbe. Añadir el barrido y publicar p10/p50/p90 por columna. *(No sostengo la frase de L5 «la semilla 5 cae en el p10»: es el rango 4/12.)*

3. **`docs/fase8-informe.md` §7 punto 3, «con oclusión lateral el percentil sí se ejercita»**: falso en el percentil que el criterio A usa (C9).

4. **`docs/fase8-informe.md` §3, «la lectura idéntica es el paso del estimador»**: la explicación es incompleta — parte de la identidad entre 640×360 y 1280×720 es el medio píxel de centrado (C10), no solo el paso de 0,5 px.

5. **`docs/fase8-informe.md` §3, el «+0,364 % verificado en test»**: el test compara `px_por_rs` contra `D·tan θ`, nunca contra la geometría del observador (C3).

## Pendiente de verificación con GPU — la lista para el CTO, en serie

Nada de esto se tocó: prohibido por el enunciado, y en paralelo daría basura.

1. **El fotograma real contra el modelo sintético (C10 y C3).** Leer `feature.target.leer()` de una corrida real y comprobar (a) que el centroide de la región negra cae en (W/2−0,5, H/2−0,5); (b) que `radio_sombra_rs` con el centro corregido da 0,669/0,190/0,190/0,030 y no 0,669/0,669/0,190/0,190; (c) que la sombra medida contra el conversor de tétrada da ≈ +1,71 % a D=30, o sea que C3 es real en píxeles y no solo en la ODE.
2. **Criterio C**: 3,757 / 3,787 / 3,860 ms de GPU y el desglose por pase (`gargantua` 3,79 / `escena` 0,10).
3. **Criterio D**: p2p 16,62–16,65, p99 18,68–20,43, `frames_sin_present = 0`.
4. **Criterio E (contención)**: 0,9075× con nulo 0,9759. **Su protocolo está auditado y es insuficiente**: una sola ronda, sin p10/p50/p90 y **sin inversión de orden intra-par** (la rama `con` siempre en la posición 3 de bloque, `sin` siempre en la 4). Rehacerlo con ≥7 rondas alternando e invirtiendo, como ya hace `_pareado()` de s16. Hasta entonces el criterio E debe leerse como «no obtenido con la resolución declarada»; la conclusión negativa fuerte (el ×4 de la Fase 4 no reproduce) sí sobrevive.
5. **Tabla de sabotajes de §4 sobre fotogramas reales**: 2,6155 / 1,0088 / 2,711 / 1,761, y las separaciones B1 2,711× / B2 3,291×.
6. **§7b y §7c**: 17,57 % y 31,29 % de píxeles cambiados, y la cadena de gamma 90/255 → 13/255 (exige leer el backbuffer).
7. **`Upscale`/`OffscreenTarget` en ejecución**: `redimensionar()` devuelve True «para que el llamante re-bindee» y **no existe ni un llamante ni un test** en todo el árbol (`resincronizar` tiene cero llamantes). Hoy latente porque `GargantuaFeature` fija el tamaño en `build()`. Verificar en serie que no hay ruta de redimensionado viva.
8. **Fase 7 §6** (línea base del reloj de pared) y la tabla de resolución de `5152395` (3,90–35,81 ms).
9. **`tests/test_gargantua.py::TestConGpu`** y si `stats.draws` cuenta el draw del upscale.

## Lo que la revisión NO cubrió

**Recortes de las lentes** (declarados por ellas): L1 y L2 no tocaron nada de la Fase 8; L3, L4, L5 y L6 no midieron ningún tiempo; L4 no leyó los diseños ni auditó `hash31`/`capa_estrellas`/la banda galáctica ni la cadena sRGB; L5 no ejecutó §4.3 (cota y fallback, 8 filas) ni §5 (490 KB por frame con `tracemalloc`); L6 no auditó los paneles de diseño ni reprodujo el caso «un segundo arquetipo de agentes» en `colisionar`; nadie atacó `_dilatar_estaticos` con estáticos fuera del mundo, ni el aliasing de `_est_centros` cuando el llamante pasa un `float32` contiguo (`np.ascontiguousarray` no copia — hipótesis sin reproductor), ni la no-atomicidad de `rebuild` más allá de la inyección de `MemoryError`.

**Recortes míos, como sintetizador:**
- No reproduje **ningún tiempo**, de ninguna fase. Todas las tablas de coste de la Fase 7 (§3, §4.3, §6) y los cocientes pareados de s16/s15 quedan sin verificar por mí.
- No verifiqué el hallazgo de L3 sobre el `_Quemador` de s15 (publica el objetivo nominal, no el coste real): es cronometría y no se puede medir en paralelo. Queda como pendiente en serie, y es un eje x de curva publicada.
- No reabrí el hallazgo de L5 sobre `separa_por_2x_en_residuo` contradiciendo la prosa de §4.4 (el JSON dice `true`, el informe dice que no separa). Lo doy por confirmado de segunda mano: es baja, es una contradicción entre dos artefactos publicados, y el arreglo es exigir residuo **positivo** y por encima de la tolerancia.
- No exploré si el régimen silencioso de C1 tiene más familias además de `n+1` potencia de dos (probé 11 valores de n en una geometría; la ley encaja con la aritmética modular, pero no la demostré para todo `cmax`).
- No busqué otros puntos de excepción dentro de `rebuild` además del `np.empty` de la rama de crecimiento.
- `benchmarks/_escena_pared.py` y los `docs/design/*.md`: solo lectura, sin reproductor propio.

**Disciplina de árbol:** `git status --porcelain` → **VACÍO**. No se modificó ni un fichero del repositorio. Reproductores en `…\scratchpad\rev78\sintesis\` (`s1_fisica.py`, `s2_silencioso.py`, `s3_potencia2.py`, `s3b_fisica_silenciosa.py`, `s3c_diagnostico.py`, `s3e_nearest_control.py`, `s4_reload.py`, `s5_gargantua.py`, `s6_falsa_cazada.py`, `s7_ode.py`, `s8_residuo.py`, `s9_auditor.py`).