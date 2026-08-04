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
| **A** | El instrumento de GPU discrimina carga | ✅ cociente 4× **3,140–3,296** contra control nulo **0,992–1,013**, rangos disjuntos; 0 ceros exactos; K máximo observado **0,39** contra techo 4,0 |
| **B** | Ninguna muestra resuelta se pierde | ✅ **0 perdidas** en las 6 corridas de S14, las 3 del slice con ventana y la del wheel; `timestamp_overflow = 0` (y se declara que esa rama **no es ejercitable**: el slice emite un solo pass etiquetado) |
| **C** | El veredicto CPU/GPU, publicado y justificado | ✅ **manda la CPU**: cociente `GPU p99 / python_total p99` = **0,056 / 0,060 / 0,069** en tres corridas. Ver §3 |
| **D** | p99 de los cuatro tramos, headless y con GPU | ✅ los cuatro, más `gc_ms` p99, frames con GC, `N`, warmup declarado y **suelo de plataforma medido en la misma sesión** |
| **E** | Número sostenible re-derivado sobre la mediana | ❌ **falla**, y por dos motivos distintos: no hubo máquina fría (solo pausas de 30 s), y **el barrido no resuelve** (§4) |
| **F** | Criterio 6 verificado por un tercero con encargo de romperlo | ⚠️ los cinco ataques se ejecutan y pasan, y **uno penetró de verdad** (§6); pero el diagnóstico lo hizo el panel y **el arreglo lo verifiqué yo** |
| **G** | Release preparado y verificado, sin publicar | ❌ **no se cumple**: el nombre de distribución sigue sin decidir. Ver §7 |

**Cuatro de siete.** Y los tres que fallan no fallan por poco.

## 3. El veredicto que la fase existía para dar: manda la CPU

Seis fases presupuestando solo CPU, y por fin hay número. Slice con ventana,
2.000 agentes, 600 frames tras 30 de warmup, tres corridas:

| | corrida 1 | corrida 2 | corrida 3 |
|---|---|---|---|
| GPU total p50 (ms) | 0,2119 | 0,2170 | 0,2102 |
| GPU total p99 (ms) | 0,3343 | 0,3599 | 0,3419 |
| `python_total` p99 (ms) | 5,542 | 5,232 | 6,101 |
| **cociente GPU/CPU p99** | **0,060** | **0,069** | **0,056** |

**La CPU manda por un factor de ~16**, con una dispersión entre corridas del
±10 %. El umbral que el diseño original ponía —«falla si GPU p99 > 16,6 ms»— **no
podía dispararse nunca** a esta escala, que es justo por lo que el panel lo
sustituyó por el cociente.

Esto **no cierra** la pregunta de si el frame cabe en pared: sigue sin medirse el
reloj *present-to-present*, y en una iGPU CPU y GPU comparten bus. Lo que sí
cierra es la duda estructural: **el cuello está en Python, no en el dibujo.**

## 4. El número de agentes: el barrido no resuelve

S13, 3 rondas × 5 puntos, round-robin con orden invertido en rondas impares,
30 s de enfriado antes de cada corrida (15 corridas, 500 s):

| punto | p50 mediana (ms) | rango p50 | p99 mediana |
|---|---|---|---|
| 2.000 | 2,8228 | 2,744–2,937 | 12,32 |
| 3.000 | 2,5876 | 2,493–3,444 | 11,63 |
| 4.000 | 2,7122 | 2,179–3,715 | 16,80 |
| 5.000 | 4,0810 | 2,335–4,718 | 31,92 |
| **nulo** (2.000) | 2,6453 | 1,807–3,199 | 12,56 |

Tres cosas, y cada una basta para no publicar un número:

- **La serie no es monótona.** De 2.000 a 3.000 el coste **baja** 0,235 ms. Más
  carga no puede costar menos: el experimento está midiendo otra cosa.
- **Los tres saltos entre escalas caen por debajo del ruido del control nulo.**
  El nulo —trabajo idéntico, mismo tratamiento térmico— tiene un ancho propio de
  **1,3916 ms**, mayor que la diferencia entre 2.000 y 4.000 agentes.
- **No hubo máquina fría**, que es lo que la Constitución §4.1 exige.

**Lo publicable es un rango: 2.000–5.000 agentes** en esta máquina. El «~4.000»
del informe de Fase 6 **no se reproduce**, y no porque el motor haya cambiado
—la simulación sigue siendo bit-idéntica, 12.708 recolecciones y 3.177,0
almacenado—, sino porque aquel número salía de **una sola corrida por escala sin
control nulo**.

### La predicción registrada

El diseño enmendado registró: *«sobre la mediana con máquina fría, el número se
mantiene en 3.000–5.000; falla si cae fuera de ese rango»*. **No se puede
evaluar**: no hubo máquina fría y el barrido no produce un número. Se cumple en
cambio el **tercer desenlace** que el panel obligó a escribir (E9) —«ninguna
escala pasa el criterio tal como estaba escrito»—, en su variante «el barrido no
resuelve». Que ese desenlace estuviera previsto es la única parte buena.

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

## 8. Lo que esta fase NO cubrió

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

## 9. Estado de la Fase 6 del roadmap

**Sigue abierta**, y ahora se sabe exactamente por qué:

- «presupuesto completo en p99»: **el roadmap contradice a la Constitución
  §4.1**, y esta fase midió que la Constitución tiene razón en esta máquina
  —0 de 77 corridas del panel cumplían un p99 absoluto a ninguna escala,
  incluida carga nula sin motor—. El roadmap hay que corregirlo, no cumplirlo.
- «slice jugable»: el número de agentes es un rango, no un número.
- «primer release público»: bloqueado por el nombre, y parado por decisión.

## 10. Verificación

- **307 tests** con `--hardware`, ruff y formato limpios.
- Dos tests nuevos en la RHI: que drenar no pierde ninguna muestra resuelta
  (reproducido: la foto pierde el 9,2 % offscreen y sin vsync, el caso más
  favorable) y que no drenar sube el contador en vez de crecer sin límite.
- Cuatro asertos nuevos en el test de humo del slice: warmup publicado, `N`
  publicado, `p99 >= p50` y suelo de plataforma presente.
