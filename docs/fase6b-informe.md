# Informe de Fase 6b — cierre del slice (GPU, presupuesto, release)

**Fecha:** 2026-08-04 · **Diseño:** [cierre-v1.md](design/cierre-v1.md) ·
**Panel:** [cierre-v1-panel.md](design/cierre-v1-panel.md)
Máquina de referencia: i7-1065G7 + Iris Plus, Windows 10, CPython 3.14.6.
Deriva térmica **no controlada** (portátil pasivo; el barrido usa pausas de
enfriado de 30 s, que no es lo mismo que máquina fría). **Ningún absoluto de este
informe es normativo**: lo son los cocientes pareados con su control nulo.

## 1. Lo que entrega la fase

1. **La RHI entrega todas las muestras de GPU resueltas** (`drain_gpu_timings`,
   `gpu_timings_dropped`, `gpu_timestamp_period_ns`), en vez de una ranura que se
   sobrescribe sola.
2. **El arnés del slice publica p99, GC, warmup y el suelo de la plataforma**, y
   mide la GPU por label de pass con su contador de pérdidas.
3. **S14** valida el instrumento de GPU con prueba de escala y control nulo.
4. **S13** re-deriva el número sostenible sobre la mediana, round-robin, con
   control nulo y enfriado.
5. **El criterio 6 ejerce cinco ataques**, incluido el camino de GPU desde el
   wheel instalado, que nunca se había ejercido.
6. `LICENSE`, `py.typed` y `games/` dentro del wheel.

## 2. Criterios de salida

| # | Criterio | Resultado |
|---|---|---|
| **A** | El instrumento de GPU discrimina carga | ✅ **3 de 3 corridas**, con las cotas reescritas tras la revisión (§8): cociente 4× **3,567–3,838** contra nulo **0,982–1,024**, rangos disjuntos; 0 ceros exactos; `K_p50` **0,255–0,312** contra techo 4,0; periodo 52,0833 ns. Y ahora **caza el sabotaje**: atribución desplazada, carga inyectada en el nulo y periodo del fallback, las tres, ejecutadas |
| **B** | Ninguna muestra resuelta se pierde | ✅ **0 perdidas** en las 6 corridas de S14, las 3 del slice con ventana y la del wheel; `timestamp_overflow = 0` (y se declara que esa rama **no es ejercitable**: el slice emite un solo pass etiquetado) |
| **C** | El veredicto CPU/GPU, publicado y justificado | ✅ **manda la CPU por 15,2×–16,1×**, decidido sobre el **cociente de medianas** y no sobre dos p99 absolutos: **0,0621–0,0660** en 6 corridas, dispersión 1,06×. Ver §3 |
| **D** | p99 de los cuatro tramos, headless y con GPU | ✅ los cuatro, más `gc_ms` p99, frames con GC, `N`, warmup declarado y suelo de plataforma **emparejado con la mediana del frame** (§8). Con el suelo honesto, la regla de publicabilidad dispara: **el p99 del motor NO es publicable en 6 de 6 corridas** |
| **E** | Número sostenible re-derivado sobre la mediana | ❌ **falla**, y por dos motivos distintos: no hubo máquina fría (solo pausas de 30 s), y **el barrido no resuelve** (§4) |
| **F** | Criterio 6 verificado por un tercero con encargo de romperlo | ⚠️ los cinco ataques se ejecutan y pasan, y la revisión adversarial demostró que **dos de ellos no probaban nada** (§8). Corregidos y verificados con sabotaje: el manifiesto caza un wheel sin `engine/render` (5 módulos), el ataque 4 usa el intérprete real y el 5 exige `draws > 0`. Pero **el arreglo lo verifiqué yo** |
| **G** | Release preparado y verificado, sin publicar | ❌ **no se cumple**: el nombre de distribución sigue sin decidir. Ver §7 |

**Cuatro de siete.** Y los tres que fallan no fallan por poco.

> **Los ✅ de A, C, D y F son posteriores a la revisión adversarial (§8).** Antes
> de ella, A era cara o cruz —fallaba en la mitad de las corridas sobre datos
> sanos y pasaba sobre datos corruptos—, C estaba marcado en verde sobre un
> estadístico que no reproduce, D publicaba un suelo 4,96× subestimado y dos de
> los cinco ataques de F no probaban nada. Los cuatro ticks anteriores no valían.

## 3. El veredicto que la fase existía para dar: manda la CPU

Seis fases presupuestando solo CPU, y por fin hay número. Slice con ventana,
2.000 agentes, 600 frames tras 30 de warmup, **seis corridas con 20 s de
enfriado entre ellas**:

| | mediana | rango | dispersión |
|---|---|---|---|
| GPU total p50 (ms) | 0,2224 | 0,2197–0,2311 | 1,05× |
| GPU total p99 (ms) | 0,3334 | 0,3252–0,3488 | 1,07× |
| `python_total` p50 (ms) | 3,5296 | 3,4839–3,5399 | 1,02× |
| `python_total` p99 (ms) | 6,0622 | 5,3449–11,0853 | **2,07×** |
| **cociente GPU/CPU sobre medianas** | **0,0630** | **0,0621–0,0660** | **1,06×** |
| cociente GPU/CPU sobre p99 | 0,0542 | 0,0302–0,0653 | **2,16×** |

**La CPU manda por 15,2×–16,1×**, y `manda == "cpu"` en 6 de 6 corridas por las
dos vías. El cuello está en Python, no en el dibujo.

### La corrección que impuso la revisión, y por qué importa

La versión anterior de este apartado publicaba **«cociente p99 = 0,056 / 0,060 /
0,069, dispersión ±10 %»** sobre tres corridas. La revisión adversarial midió 13
corridas y **ninguna cayó en esa banda**: el rango real del cociente de p99 es
9,17×, y el mínimo que yo publiqué quedaba por encima del máximo medido.

El defecto no era el número: era **el estadístico**. Marqué el criterio en verde
sobre un cociente de dos p99 **absolutos** mientras la cabecera de este mismo
informe dice que ningún absoluto es normativo, el §9 recuerda que 0 de 77
corridas cumplían un p99 absoluto, y el propio arnés lleva escrito en un
comentario que «el p99 va al lado como dispersión, NUNCA como umbral». Tres
avisos míos, ignorados por mí.

Remedido sobre medianas, que es lo que la Constitución §4.1 exige: **1,06× de
dispersión contra 2,16×**. El veredicto ahora lo decide `suma_p50 > cpu_p50` y el
de p99 se publica al lado como diagnóstico.

Esto **no cierra** la pregunta de si el frame cabe en pared: sigue sin medirse el
reloj *present-to-present*, y en una iGPU CPU y GPU comparten bus. Una lente de
la revisión lo midió por su cuenta —p99 de 18,9 a 42,4 ms contra 16,6 de
presupuesto, dominado por `acquire_wait`— pero **ese hallazgo no pasó por el
refutador y sigue siendo una hipótesis**. Si aguanta, «manda la CPU» explicaría
solo el 20–25 % del p99 real.

## 4. El número de agentes: el barrido no resuelve

S13, 2 rondas × **6 puntos**, round-robin con orden invertido en rondas impares,
20 s de enfriado antes de cada corrida (12 corridas, 295 s):

| punto | p50 mediana (ms) | rango p50 | p99 mediana |
|---|---|---|---|
| 2.000 | 1,8343 | 1,787–1,882 | 5,22 |
| 3.000 | 2,2859 | 2,085–2,487 | 6,11 |
| 4.000 | 2,4131 | 2,108–2,719 | 5,81 |
| 5.000 | 2,1197 | 2,103–2,136 | 3,56 |
| **nulo** (2.000) | 1,9457 | 1,806–2,085 | 3,56 |
| **positivo** (20.000) | **5,6745** | 5,070–6,279 | 8,50 |

### El control positivo, que es lo que cambia la conclusión

La revisión adversarial dejó un hallazgo crítico sin refutar: **«el barrido no
resuelve» salía idéntico con el motor sustituido por `pass`**. Es cierto, lo
comprobé, y es grave: ese veredicto no distinguía *«hay efecto tapado por el
ruido»* de *«no hay efecto que medir»*, que es la diferencia entre un instrumento
sordo y un motor plano.

El punto de 20.000 agentes es el control positivo que faltaba: un efecto que
**tiene** que verse. Se ve, y con holgura: **+3,8402 ms contra un ruido propio
del control nulo de 0,2793 ms**, casi 14 veces mayor. El instrumento oye.

Con eso, la conclusión ya no es la misma frase:

- **El barrido sigue sin resolver** entre 2.000 y 5.000. La serie no es monótona
  —de 4.000 a 5.000 el coste **baja** 0,2934 ms— y el salto de 3.000 a 4.000
  (+0,1272 ms) cae por debajo del ruido del nulo.
- **Pero no es que la medición esté sorda.** El efecto entre 2.000 y 5.000 es
  genuinamente más pequeño que el ruido de esta máquina, y eso es un resultado,
  no una avería.
- Las cuatro escalas **cumplen** la mediana de 3,0 ms; 20.000 no (5,67).

**Lo publicable es la lista de escalas medidas que cumplen: 2.000, 3.000, 4.000 y
5.000.** No un rango con extremos: la versión anterior imprimía «RANGO
2.000–5.000», que era `min(ESCALAS)`–`max(ESCALAS)` —la constante del módulo— y
se habría publicado igual con 5.000 midiendo 500 ms. Ese era el segundo crítico
sin refutar, y también era cierto.

El «~4.000» del informe de Fase 6 **no se reproduce**, y no porque el motor haya
cambiado —la simulación sigue siendo bit-idéntica, 12.708 recolecciones y 3.177,0
almacenado—, sino porque aquel número salía de **una sola corrida por escala sin
control nulo**.

### La predicción registrada

El diseño enmendado registró: *«sobre la mediana con máquina fría, el número se
mantiene en 3.000–5.000; falla si cae fuera de ese rango»*. **Sigue sin poder
evaluarse**: no hubo máquina fría, y el barrido no produce un número. Se cumple
el **tercer desenlace** que el panel obligó a escribir (E9), en su variante «el
barrido no resuelve» — pero ahora con la causa identificada.

### Y el p99 del motor no es publicable

Con el suelo de plataforma corregido (§8), la regla de publicabilidad del diseño
[E7] dispara por primera vez: en **6 de 6 corridas con ventana**, el p99 del
motor **no se separa del suelo** más de lo que el suelo se separa de sí mismo
(`p99_sobre_suelo_ms` entre −4,57 y +2,30 ms). Dicho claro: **a 2.000 agentes, el
p99 de este motor es indistinguible de un bloque de coste constante que no
ejecuta motor alguno.** Es la confirmación, con mi propio arnés, de la enmienda 1
de la Constitución §4.

## 5. Los defectos que encontré implementando, todos en instrumentos

Sigue el patrón de la Fase 6: **el motor aguantó; fallaron las reglas y los
aparatos con los que me mido.**

- **El veredicto de S13 publicaba 5.000 agentes sobre datos donde 5.000 medía
  menos que 4.000.** Cogía «el mayor N que cumple» sin mirar si la serie tenía
  sentido. Ahora exige control nulo sano, monotonía y saltos por encima del
  ruido, y declara «no resuelve» cuando toca.
- **El control nulo de S14 era falso.** Indexaba las dos ramas por número de
  instancias, así que con `a == b` las dos escribían en la misma lista: cociente
  **exactamente 1,000**, un control comparándose consigo mismo, que hacía pasar
  el criterio A por construcción. El 1,000 exacto fue la delación; el nulo real
  es 0,992–1,013.
- **El auditor del criterio 4 me cazó rompiendo la frontera motor/juego**: usé
  `engine.gfx._ts_period` desde el arnés. Por eso el periodo del timestamp es
  ahora API pública (`gpu_timestamp_period_ns`) — es una cota publicable.
- **Tres puntos donde la codificación mataba al instrumento**: el verificador de
  instalación, el test de humo del slice y los dos benchmarks decodificaban la
  salida del hijo con la página de códigos del sistema. El hilo lector moría con
  `UnicodeDecodeError` en la primera tilde y dejaba `stdout` a `None` **con
  código de salida 0**: parecía que el arnés no había escrito nada.

## 6. Criterio 6: cinco ataques, uno penetró

El ataque 2 del panel era real: **el wheel llevaba 0 de 4 ficheros de `games/`**,
y `python -m games.colonia` desde una instalación limpia daba
`ModuleNotFoundError`. El criterio 6 pasaba igualmente porque
`verificar_instalacion.py` **copiaba los `.py` del juego a un directorio temporal
y les reescribía el import**: el verificador rodeaba el defecto que existía para
detectar.

Ahora `games` viaja en el wheel (56 entradas, con `py.typed` y `LICENSE`) y el
script ejecuta el paquete instalado. Los cinco ataques pasan, incluido el quinto,
que no existía:

```
   con ventana, adaptador : Intel(R) Iris(R) Plus Graphics
   muestras de GPU        : 600 (perdidas 0)
   GPU total p50          : 0.0939 ms · manda la cpu
```

**El wheel dibuja.** Es la primera vez.

## 7. Release: parado, y por qué

**No se publica nada.** Decisión del usuario, tomada durante la fase.

El bloqueo técnico sigue en pie y es anterior a esa decisión: **`motor` está
ocupado en PyPI** —57 versiones, la última la 3.7.1, driver asíncrono de MongoDB
para Tornado y asyncio—, así que `pip install motor` entrega otra cosa.
Verificado contra `pypi.org/pypi/motor/json`. Candidatos libres comprobados el
mismo día: `motor-engine`, `motor-py`, `motor3d`, `forja-engine`, `pyforja`.

Lo que sí queda hecho: `LICENSE` (se declaraba MIT sin fichero), `py.typed`,
`games/` en el wheel, `CHANGELOG.md` con la deuda declarada, y los artefactos
construidos e inspeccionados. Falta **elegir el nombre**, y con él la versión.

## 8. La revisión adversarial: ocho defectos, los ocho en instrumentos

19 agentes, 6 lentes con refutación que ejecuta. **72 hallazgos brutos → 8
confirmados** (0 críticos: el refutador bajó los cinco que las lentes marcaron
como tales), 2 refutados ejecutando y **61 sin refutar por presupuesto**, que
siguen siendo hipótesis y no se cuentan. Informe completo en
[`fase6b-revision.md`](fase6b-revision.md).

**Los ocho estaban en instrumentos de autoverificación. Ninguno en el motor. Y
los ocho los introdujo esta fase**, o sea la fase que decía haber corregido ese
patrón de la Fase 6.

### El criterio A tenía los dos defectos opuestos a la vez

**No podía fallar por lo que importa.** Moviendo la atribución de la muestra
antes de `frame.finish()` —el off-by-one que el comentario del propio bucle
advierte— el instrumento se quedaba recuperando el **12 % de la señal** y el
script imprimía **PASA en 3 de 3**. El control nulo es ciego a eso por
construcción: con `a == b`, atribuir mal es inocuo.

**Y fallaba cuando no debía.** La cota iba contra `max(todas)`, una sola muestra
extrema: en 18 corridas del script intacto cruzaba el techo **en la mitad**, y en
3 de cada 4 fallos el máximo salía **del propio control nulo** (115,7 ms contra
su mediana de 1,75). Esa cola es espera del swapchain, no el reloj — justo lo que
el diseño dice que no hay que confundir con un periodo mal leído.

Arreglado: la cota va sobre la **mediana** (`K_p50` 0,255–0,312 contra techo 4,0,
margen de un orden), y se añaden las **cotas inferiores que faltaban** — banda
2,5–6,0 para el cociente de 4×, `|nulo − 1| ≤ 0,10`, y verificación directa del
periodo, que es lo que caza el fallback de 1,0 ns. Verificado saboteando:

| sabotaje | criterio A |
|---|---|
| ninguno (sano) | **PASA** |
| atribución desplazada un frame | **FALLA** (cociente 1,08–1,53) |
| +50 % de carga en la rama b del nulo | **FALLA** (nulo 1,29–1,44) |
| periodo del fallback (1,0 ns) | **FALLA** (periodo fuera de rango) |

El veredicto es ahora una **función pura** (`s14_gpu.veredicto` / `criterios`) y
los cuatro casos son tests que corren en CI **sin GPU**. Antes la lógica vivía
enterrada en un script que exige ventana, que es por lo que nada podía cazarla.

### El arnés decía «manda la CPU» con cero muestras de GPU

Con un adaptador sin `TIMESTAMP_QUERY`, `_resumen_gpu` publicaba `manda="cpu"` y
`cociente_p99 = 0.0` en 4 de 4 corridas. `gpu_descartadas` tampoco lo cazaba:
sin query set, nada llega siquiera a la cola. Ahora sin muestras **no hay
veredicto** (`manda = None`, `gpu = "NO MEDIDA (0 muestras)"`).

### Dos de los cinco ataques de instalación no probaban nada

- **El quinto ataque tenía sensibilidad cero al dibujo.** La revisión convirtió
  `InstancedMeshFeature.render` en un no-op —0 draws, 0 instancias, pantalla en
  el color de limpieza— y el ataque pasó **3 de 3**, con `modo="gpu"` y 600
  muestras de GPU: el motor abre el pass «escena» incondicionalmente, así que hay
  timestamps aunque no se dibuje nada. Ahora el arnés publica `draws_total` e
  `instancias_total` (vienen de `RhiFrameStats`, ya existían) y el ataque los
  exige. Medido: 600 draws y 1.200.000 instancias.
- **El manifiesto comprobaba 3 de 56 entradas.** Un wheel sin `engine/render`
  **entero** pasaba con las recolecciones bit-idénticas: el camino headless no
  importa `engine.render` en ningún momento. Ahora se compara contra el árbol
  fuente, módulo a módulo — 52 de 52. Verificado saboteando el wheel: caza los 5
  módulos que faltan.
- Y uno que ninguna lente vio, encontrado por un refutador: **el «intérprete
  base» del ataque 4 era el propio `.venv` del proyecto.** `sysconfig.get_config_var("BINDIR")`
  dentro de un venv devuelve el `Scripts` de ese mismo venv, existe, y el
  fallback no se tomaba nunca. El comentario decía «si el venv se crea desde otro
  venv esto no probaría nada»: era literalmente lo que pasaba en cada corrida.
- **`--sin-gpu` devolvía 0.** Un CI lee el código de salida, no la advertencia
  impresa. Ahora devuelve **2** y dice que el criterio 6 no se da por cumplido.

### El suelo de plataforma medía un bloque 19–39× más corto que el frame

Y la cola **no es una constante de la plataforma: es función de la ventana de
exposición**. Medido con el mismo código y los mismos arrays, cambiando solo las
iteraciones, el exceso p99−p50 crece de forma monótona: 0,96 → 1,80 → 2,81 →
5,08 → 4,77 ms para 12/24/48/96/184 iteraciones, con los extremos disjuntos.
Factor **4,96× de subestimación**. Un suelo de 0,26 ms informaba «0,1–0,3 ms»
donde el control honesto informa 9–21, y con eso la regla [E7] no podía disparar
jamás. Ahora se calibra contra la mediana del frame de la propia corrida y se
publican **objetivo y conseguido**. Consecuencia inmediata: §4.

### Y un test que fallaba según el orden de pytest

`gpu_timings_dropped` es acumulativo y la fixture es de módulo; el test lo
comparaba contra **0 absoluto** y fallaba 3 de 3 si pytest lo colectaba después
del test que desborda la cola a propósito, con un `assert 38 == 0` que acusa al
motor de pérdidas causadas por otro test. El test de al lado ya usaba el patrón
del delta; este no.

### Los dos críticos que la revisión dejó sin refutar: los refuté yo, y eran ciertos

Los dos eran de S13 y los dos comprometían el §4 entero. Están corregidos y son
tests: el rango calculado en vez de escrito a mano, y el **control positivo** que
separa «no hay efecto» de «el instrumento está sordo».

## 9. Lo que esta fase NO cubrió

- **Máquina fría.** Ni una sola medición. Todos los absolutos están inflados y
  la dispersión entre corridas es del orden de la señal que se busca.
- **Reloj de pared *present-to-present* y fps sostenidos.** «Cabe en el frame»
  sigue siendo una suma de percentiles de CPU.
- **`present_wait_ms` / `acquire_wait_ms`**, que son el control cruzado natural
  del criterio C: leídos por la RHI, nunca publicados.
- **Pareado intra-proceso entre escalas de CPU**: no implementable sin tocar
  `gameplay.py`, cuyo estado vive en singletons de módulo dimensionados a
  `CAPACIDAD`. El sustituto son procesos separados con control nulo.
- **`WARMUP = 30` es insuficiente** (el panel midió que el régimen llega hacia el
  frame ~119). Se publica el warmup, pero no se ha corregido.
- Desbordamiento de `MAX_TIMESTAMP_PASSES` y ruta sin `TIMESTAMP_QUERY`: ninguna
  rama ejercitada.
- **Otras plataformas**: cero. El wheel es `py3-none-any` con dependencias
  nativas por plataforma.
- Los cocientes del kernel de IA, el criterio 5 y el spawn/despawn en caliente
  siguen como deuda desde la Fase 6.

## 10. Estado de la Fase 6 del roadmap

**Sigue abierta**, y ahora se sabe exactamente por qué:

- «presupuesto completo en p99»: **el roadmap contradice a la Constitución
  §4.1**, y esta fase midió que la Constitución tiene razón en esta máquina
  —0 de 77 corridas del panel cumplían un p99 absoluto a ninguna escala,
  incluida carga nula sin motor—. El roadmap hay que corregirlo, no cumplirlo.
- «slice jugable»: el número de agentes es un rango, no un número.
- «primer release público»: bloqueado por el nombre, y parado por decisión.

## 11. Verificación

- **318 tests** con `--hardware`, ruff y formato limpios (307 antes de la
  revisión; los 11 nuevos fijan los defectos que encontró).
- Dos tests nuevos en la RHI: que drenar no pierde ninguna muestra resuelta
  (reproducido: la foto pierde el 9,2 % offscreen y sin vsync, el caso más
  favorable) y que no drenar sube el contador en vez de crecer sin límite.
- Cuatro asertos nuevos en el test de humo del slice: warmup publicado, `N`
  publicado, `p99 >= p50` y suelo de plataforma presente.
- **Once tests nuevos tras la revisión**, todos sobre los veredictos que antes
  no eran comprobables sin GPU: seis para el criterio A de S14 (sano, atribución
  desplazada, carga inyectada en el nulo, periodo del fallback, el máximo extremo
  que ya no tumba una corrida sana, y las cotas viejas que no se aflojaron) y
  cinco para el barrido de S13 (rango calculado, motor plano contra barrido que
  no resuelve, control nulo roto, el prefijo monótono y el número cuando sí
  resuelve).
- **Sabotajes ejecutados, no razonados**: tres contra el criterio A, uno contra
  el manifiesto del wheel, y el orden inverso de pytest que antes fallaba 3 de 3
  y ahora pasa 3 de 3.


## 12. Revisión adversarial, ejecutada con retraso — y lo que se arregló

El paso 4 del proceso no se hizo al cerrar esta fase. Se hizo el **2026-08-07**:
[`fase6b-revision.md`](fase6b-revision.md), catorce agentes, **39 hallazgos
confirmados** tras refutación con código ejecutado.

**La respuesta al encargo principal.** Este informe admitía dos veces haber
verificado sus propios arreglos (§8, y el criterio F: «el arreglo lo verifiqué
yo»). El veredicto del tercero es más incómodo que «los arreglos eran falsos»:
eran **correctos y estrechos**. Cada uno atado al síntoma que lo motivó, ninguno
atado a la clase de fallo que su documentación reclama.

**Arreglado:**

| qué | estaba | está |
|---|---|---|
| criterio **F**, ataque 5 | **aprobaba una colonia invisible**: con `render` en no-op daba `draws_total=600`, cero problemas, porque el HUD de la Fase 9 satura el contador él solo | corre con `--sin-hud` y exige `draws >= frames`. `instancias_total` se degrada a cobertura de *extract*: **nunca fue testigo de dibujo** |
| anillo de staging | `unmap()` dentro del `try`: **un** fallo transitorio lo envenenaba para siempre (11 usos, 0 unmaps, 1 muestra) | `unmap()` en `finally`, entrada marcada `quemada`, contador `gpu_staging_quemadas`, y un test sin GPU que lo cubre |
| guardián del veredicto | `gpu_vistos` contaba el frame del instrumento: cobertura 199,83 % | el pase `hud-captura` no entra en `gpu_vistos` |
| `s13_cierre.py` | la Fase 7 encendió la física y el banco no se enteró: medía otro motor y el barrido da hoy `escalas_que_cumplen = []` | pasa `--sin-fisica`, con el checksum que lo demuestra (12.708 / 3.177,0 idéntico al árbol de cierre) |
| ROADMAP y CHANGELOG | **publicaban los dos críticos ya retractados**, y el CHANGELOG viaja en el sdist | retractados donde se leen, no solo aquí |

**El criterio D, rehecho.** Su aparato tenía tres defectos y los tres están
corregidos:

- El **calibrador solo sabía subir** —cortaba en `coste >= objetivo*0,9` y el
  paso era siempre creciente—, así que un sobrepaso no tenía vuelta: apuntando a
  4,02 ms consiguió 6,81 y se quedó ahí. Ahora es **bidireccional**, con banda por
  los dos lados, y publica `suelo_calibracion_convergio`.
- El listón se medía **de una vez**, y `cola_suelo` dispersa 5,39× contra 1,50×
  del motor: 3,6 veces más que la señal que arbitra. Ahora el suelo se mide en
  **seis bloques** y se publica la dispersión del propio listón
  (`suelo_cola_p10_p50_p90_ms`, `suelo_cola_dispersion`).
- El veredicto era **un booleano contra una sola cola**. Ahora se evalúa con la
  cola **p10** y con la **p90**, y **solo se emite si las dos coinciden**. Si
  cambia según qué bloque tocó, no hay veredicto: `None` y el motivo.

Medido en tres corridas headless de 800 agentes tras el arreglo: el calibrador
converge en las tres (ajuste 0,847 / 0,999 / 1,068), y el veredicto sale **`None`
en dos de las tres** porque cambia entre la cola p10 y la p90. **Ese es el
resultado correcto**: la regla ahora se niega a arbitrar cuando el listón no lo
aguanta, en vez de emitir una moneda. La corrida estable dio `False`, que es la
dirección que el informe publicaba.

Lo que **ya no se sostiene** es la cifra de cabecera «el p99 del motor NO es
publicable en 6 de 6 corridas»: con el instrumento arreglado, la mayoría de las
corridas **no permiten emitir veredicto**. No debe citarse.

Y ahora hay **cuatro tests** sobre la regla —antes no había ninguno—, sobre una
función pura extraída a propósito para poder probarla.

**Lo que NO se ha rehecho.** El **criterio E** sigue fallado, pero por una causa distinta de la
publicada: la regla es **anticonvergente** —potencia 85,8 % con `n`=2 y 0,1 % con
`n`=50— así que ni más rondas ni mejor control térmico lo arreglarían.
