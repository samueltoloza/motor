# Informe de Fase 6 — Vertical slice con IA por-entidad

**Fecha:** 2026-08-01 · **Estado:** cerrada (revisión adversarial incluida).
Máquina de referencia: i7-1065G7 + Iris Plus, Windows 10, CPython 3.14.6.
Deriva térmica **no controlada**. Ningún absoluto de este informe es normativo:
lo son los cocientes pareados intra-proceso con su control nulo publicado.

## 1. Lo que entrega la fase

**Del motor** — `engine.ai` (L3, y **sin dependencias de L0**, que es lo que
permite validar el presupuesto de CPU headless):

1. **Utility AI por lotes** con la formulación fijada, curvas de respuesta y
   disponibilidad por acción.
2. **Time-slicing** con su instrumento de latencia y de cobertura.
3. **Consulta espacial de objetivo** con cota de candidatos, reconstrucción
   amortizada y fallback contable.

**Del juego** — `games/colonia`: agentes con necesidades que deciden, eligen el
montón libre más cercano, caminan, recolectan y depositan. Paquete separado, solo
API pública, verificado por un auditor estático.

**Tres defectos del motor** que el panel de diseño destapó (§6).

## 2. Criterios de salida

| Criterio | Resultado |
|---|---|
| **1a — CPU headless**, ECS ≤ 3,0 ms | ✅ a **4.000 agentes: 2,98 ms** (2.000: 1,96 · 3.000: 2,82). ❌ a 5.000 (3,11). Cifras **tras** los arreglos de la revisión, que encarecieron el frame |
| **1b — el conjunto con GPU** | ✅ a 4.000: sim 3,06 + extract 0,12 + render 0,72 = **4,05 ms**; Render CPU 0,84 ≤ 1,5 y total ≤ 6 |
| **2 — todos deciden en su ventana** | ✅ **latencia máxima 7 con S=8 y 0 sin decidir**, ahora medidos como **peor valor de la corrida** y no como foto final (§12) |
| **3 — el mundo cambia, observable** | ✅ 12.708 recolecciones, **84,6 % de agentes activos con destino en el PEOR frame** (suelo 80 %), conservación intacta. El 83,6 % anterior era falso: contaba 603 cadáveres (§12) |
| **4 — separación motor/juego** | ✅ auditor con las dos mitades (imports **y** atributos privados): 8 de 8 roturas sembradas, 0 falsos positivos. Cazó **una rotura real mía** |
| **5 — coste de la IA, pareado** | ⚠️ cociente **1,175** con control nulo **1,147**: sigue sin resolverse, pero ahora sobre un mundo VIVO (`never_decided=0`). El 1,0055 anterior se midió con el 87,5 % de la colonia inerte |
| **6 — instalable** | ✅ `uv build` → venv limpio → `pip install` → el slice corre **fuera del repositorio**. Script: `scripts/verificar_instalacion.py` |

**El slice sostiene ~4.000 agentes dentro del presupuesto**, no los ~20.000 que
la extrapolación de la decisión aislada sugería ni los 5.000 que publiqué antes
de la revisión. La diferencia es todo lo que no
es decidir, que es la mitad que el diseño v1 no modelaba.

## 3. La corrección al panel, con número

El panel prescribió dos cosas incompatibles para el kernel: `matmul` contra pesos
`(M,K)` **y** layout `(K,N)`. Medido pareado, con control nulo 1,027 y salidas
verificadas idénticas:

| Layout | ns/agente | cociente |
|---|---|---|
| `(N,K)` — features `(n,M)` × pesos `(M,K)`, `argmax` axis=1 | 55,3–63,1 | 1,00 |
| `(K,N)` — pesos `(K,M)` × features `(M,n)`, `argmax` axis=0 | 83,0–139,6 | **1,50–2,26×** |

Se implementa `(N,K)`. La razón es que el `argmax` sobre `axis=0` de un `(K,N)`
salta en memoria una vez por agente.

## 4. Los cuatro fallos que el slice encontró de sí mismo

Ninguno lo vio la vista: los cuatro los cazó un instrumento.

**La colonia congelada.** Con todas las consideraciones cerca de cero, todas las
puntuaciones valen casi lo mismo y `argmax` elige por el peso residual. La
primera política tenía tres consideraciones que valían 0 al arrancar y el peso
más alto de la fila viva era el de «descansar»: **los 3.000 agentes descansaron
para siempre**, con la conservación de recursos **intacta** y cero recolecciones.
Es exactamente el escenario que el panel predijo, y **el invariante solo lo
habría aprobado**. Una política de utility AI necesita una consideración que
empuje al estado de arranque.

**Los que iban a depositar no se movían.** «Tener destino» exigía un objetivo
reservado, y el almacén no lo es: 278 recolecciones y **0 depósitos**.

**La consulta espacial corría para todos cada frame** en vez de por rebanada:
**10,04 ms de sim con 3.000 agentes**, o sea 3,3× el presupuesto entero del ECS.
El diseño lo prescribe y la primera implementación lo incumplió.

**Comida creada de la nada.** Con plazas múltiples por montón, varios agentes
comparten objetivo, y `cantidad[objetivos] -= 1` con índices **duplicados** resta
una sola vez mientras todas las cargas suben. Lo cazó el invariante de
conservación en los 600 frames — es justo para lo que está.

## 5. El coste de la IA no se puede resolver: es demasiado pequeño

El criterio 5 pide el coste pareado contra su ausencia. Con el instrumento que el
panel nombró —dos `Schedule` sobre un `World`, alternando **frame a frame** con
inversión intra-par, midiendo `sim_ms`—:

| | mediana | rango | 
|---|---|---|
| con IA / sin IA | **1,175** | 1,037–2,319 |
| control nulo (dos brazos idénticos) | **1,147** | 1,072–1,921 |

**El efecto sigue sin separarse del ruido del instrumento**, y esa es la
conclusión que se publica: la utility AI vectorizada y troceada **no es la
restricción activa**, que es lo que esta fase existía para averiguar.

> **Corrección tras la revisión adversarial.** Este apartado publicaba antes
> 1,0055 con control nulo 1,0435, y estaba **medido sobre un mundo inerte**: S12
> no incluía `colorear`, el único sistema que llama a `_turnos.advance()`, así
> que el turno se quedaba clavado en 0, el **87,5 % de la colonia no decidía
> nunca** y el cociente salía siempre de las mismas 250 filas calientes en caché
> — sesgado hacia abajo justo en la dirección de la conclusión. La conclusión
> aguanta; el número que la sostenía, no. S12 publica ahora `never_decided` y
> `turno_final` para que no pueda repetirse en silencio.

Nota metodológica que costó una iteración: alternar por **bloques** de 120 frames
daba un control nulo de **0,86 con rango 0,63–1,37** — más ruido que el efecto. Un
slice con estado hace que dos bloques consecutivos no vean el mismo mundo.
Alternando frame a frame, el control nulo baja a 1,04 con rango 0,97–1,06.

## 6. Los tres defectos del motor

**`reload_gameplay` no puede añadir sistemas y decía `ok=True`.** Reconstruye el
schedule desde `system_targets()` —la foto de *antes*—, así que un `@system` nuevo
se ignora. Ahora `ReloadReport` compara los declarados contra los del schedule.

**Y la otra mitad resultó peor de lo que el panel creía.** `importlib.reload`
reutiliza el `__dict__`, así que un `@system` **borrado del fuente no desaparece
del módulo**: se re-resuelve por nombre sin error y **sigue ejecutándose con su
cuerpo viejo**. Ni lanzaba ni se revertía. Se detecta por identidad del objeto:
una definición que el fuente nuevo ejecuta produce un objeto función nuevo; un
fantasma conserva el mismo (`mover is antes_mover` → False, `frenar is
antes_frenar` → True).

**`Engine.step()` no avanzaba el reloj de frames.** Dos entradas públicas que hay
que llamar en pareja, con un modo de fallo silencioso: un troceado que lea
`ctx.frame` sin avanzarlo no trocea nada y su instrumento daría PASA. Ahora
`step(dt, tick=True)`.

**`engine/__init__.py` no declaraba `__all__`**, del que depende el criterio 4.

## 7. Dos optimizaciones con número

**`nearest` iteraba por profundidad de celda**: decenas de llamadas de numpy sobre
arrays diminutos, que es un impuesto de ~1 µs cada una y no una optimización.
Reescrito para tomar todos los candidatos de una celda de golpe (`repeat` +
`lexsort`): **5,07 → 2,29 ms** de sim con la simulación **bit-idéntica** (10.066
recolecciones y 2.793 almacenado en las dos versiones).

**El tamaño de celda se deriva de la densidad**, no es constante. Con celda fija
el slice escalaba superlinealmente —2,29 ms a 3.000 agentes, 6,31 a 10.000 y
**36,2 a 20.000**, porque a 22.000 recursos había 55 por celda y cada agente
comparaba contra ~1.375. Dimensionada a ~4 candidatos por celda, 20.000 agentes
bajan a **4,15 ms: 7,6×**.

## 8. Deuda declarada

- **La tasa de fallback de la consulta espacial** era del 66–80 % y **terminal**
  (§12); con el vagabundeo del fallback baja a 0,67 a 5.000 agentes y la colonia
  ya no se para. Sigue siendo alta a escalas grandes: es escasez real de
  montones, no un bloqueo. Antes, en las escalas
  medidas: la escena está saturada y cada consulta fallida gasta su anillo de
  celdas. Está **publicada** por el arnés, no escondida. Bajarla exige más
  plazas, más montones o un fallback que amplíe el radio.
- **Un solo arquetipo de agente.** Con varios, `[turno::S]` deja de repartir a
  todos y el criterio 2 deja de salir gratis. Es la grieta que el panel señaló y
  que esta fase tampoco cierra.
- **El LOD de simulación no se construyó** (el panel lo bajó a pregunta) y el
  slice **no lo necesitó**: la decisión no es la restricción activa (§5).
- **`world.snapshot()` sigue sin existir**, y por eso el criterio 5 no puede
  restaurar el mundo entre brazos.
- **Sin UI, texto ni selección**: «jugable» sigue siendo la rebaja declarada a
  *simulador observable y controlable*.
- El nombre de distribución `motor` **podría estar ocupado en PyPI**; sin red
  para comprobarlo. El criterio 6 no exige publicar.

## 9. Estado de las mediciones

Normativos: los cocientes pareados con control nulo publicado —el layout del
kernel (1,50–2,26×), el coste de la IA (1,175 contra nulo 1,147)— y los cruces
estructurales (0 agentes sin decidir, 0 frames con conservación rota, 8 de 8
roturas cazadas).

**No medido:** el tiempo de GPU (todo lo de esta fase es CPU de Python; que el
frame quepa en 6 ms no dice que quepa en 16,6 de pared); el escalado del slice
completo por encima de 20.000 agentes; varios arquetipos de agente; el
multi-hilo; la memoria con el asignador; y la recarga en caliente **durante** el
slice con GPU.

## 12. La revisión adversarial: cuatro de seis criterios estaban comprometidos

13 agentes, 6 lentes con refutación cruzada. **28 hallazgos → 18 confirmados**
(2 críticos, 5 altos, 5 medios, 6 bajos), 6 refutados ejecutando — entre ellos el
algoritmo de `nearest`, que aguantó 1.644 casos contra oráculo en dos lentes
independientes.

**Los defectos no estaban en los patrones del motor. Estaban en los instrumentos
con los que me verifiqué a mí mismo**, y por eso los 304 tests estaban en verde.

### Los dos críticos

**Los agentes cuyo montón se agotaba quedaban muertos para siempre.** El filtro
`cantidad > 0` los descartaba *antes* de la rama que suelta el objetivo, así que
conservaban una reserva sobre un montón vacío: `asignar_objetivos` no los miraba,
`mover` no los movía y `decidir` les daba RECOLECTAR eternamente. Sin excepción,
sin log, con la conservación intacta. **Y el criterio 3 los contaba como agentes
con destino**: 4.106 de 4.910 publicados (83,6 %, PASA) contra 3.503 vivos
(71,3 %, FALLA). El criterio pasaba su propio suelo del 80 % **solo por contar
603 cadáveres**.

**El fallback de la consulta espacial era un estado absorbente.** Los agentes
convergían al almacén, agotaban los montones de su ventana de celdas, la consulta
fallaba, la celda no cambiaba y volvía a fallar. A 2.500 frames: última
recolección en el **1213**, 36 % de la comida sin tocar, 561 montones con plaza
libre y ninguno al alcance, y `14400.0 == 14400.0` de conservación. El arnés
publicaba en el frame 630, **580 antes del último latido**.

Y al arreglarlos apareció un tercer camino de muerte, este de la política: un
agente con reserva pero lejos **no tenía ninguna acción que le empujara a
caminar** —«buscar» solo puntuaba sin objetivo, «recolectar» solo estando
encima—, así que ganaba «descansar», que lo deja quieto. Última recolección en el
frame **53** de 2.500. Las consideraciones `tengo_que_ir` y `en_el_objetivo` son
ahora complementarias por construcción: entre las dos cubren a todo agente que no
esté depositando.

Tras los tres arreglos, a 2.500 frames: **última recolección en el frame 2472**,
almacenado 10.383 y la comida del mundo bajando de forma monótona.

### Los instrumentos, que es lo que de verdad falló

| Instrumento | Qué medía en realidad |
|---|---|
| Criterio 2 | Una **foto del estado final**: una corrida sana y otra con 570 de 630 frames congelados publicaban `latencia=7, nunca=0` **idénticos** |
| Criterio 4 | El auditor **no cazaba 6 de 8** formas de romper la frontera: la misma violación sembrada se volvía invisible escribiéndola `import ... as ...` |
| Criterio 5 | S12 no incluía `colorear`, **el único sistema que avanza el turno**: el 87,5 % de la colonia no decidía nunca, y el cociente se medía sobre un mundo inerte y sobre las mismas 250 filas calientes en caché |
| `test_no_asigna_memoria` | Medía **crecimiento neto**, invisible a todo temporal creado y liberado en el frame: el kernel prohibido lo pasaba con 3.024 B de neto y 130 KB de pico |
| `_turnos` en los tests | Global de módulo sin reset: el criterio 2 daba verde con 437 de 500 agentes sin decidir, según el orden de ejecución |

Los cinco están corregidos y **con el defecto convertido en test**: latencia y
cobertura se acumulan sobre la corrida, el auditor cubre `import as`, `getattr`,
`__dict__`, `vars` e `import_module` (14 roturas sembradas), S12 publica
`never_decided`, el guardián de memoria mide el pico con el techo entre los dos
valores medidos, y una *fixture* resetea el troceado.

### El test que el diseño exigía y no existía

`slice-v1.md §4` pide para el criterio 3 «≥1.000 frames con **una recarga en
caliente en medio**». Ese test tenía **cero coincidencias de `reload`**. Era el
que habría cazado que `_destinos` y `_grid` son estado de módulo: `importlib`
los re-ejecuta mientras `ag.objetivo` sobrevive en el mundo, así que los agentes
con reserva viva salían al almacén con el destino a (0,0,0) — y el informe de
recarga decía `ok=True`. Ahora `_destinos` se **re-deriva** de la reserva cada
frame y la rejilla se reconstruye si `generation == 0`.

### Otros arreglos con consecuencia

- **`reload.py` comparaba un subconjunto contra el total**, con las dos caras del
  error: recargar lo que devuelve `GameplayWatcher.changed()` reportaba como
  borrados los sistemas de los módulos no recargados; y dos sistemas homónimos en
  módulos distintos colapsaban, así que borrar uno **seguía corriendo** con
  `ok=True`. Ahora se comparan pares `(módulo, qualname)`.
- **Fuga de plazas**: pasar a DEPOSITAR soltaba el objetivo sin devolver la
  plaza. 153 fugas naturales en 800 frames y 166 montones con comida y cero
  plazas al final.
- **La rejilla no se construía en los frames 1..7** (`% 8` nunca ve el frame 0
  porque `step(tick=True)` avanza el reloj antes): el 100 % del primer ciclo
  fallaba.
- **Un NaN en cualquier columna hacía elegir la acción prohibida** sin warning.
- **Un segundo arquetipo dejaba media colonia inerte en silencio**; ahora lanza.
- `actions_out` truncaba en silencio si K no cabía en su dtype; `decide` no
  validaba la longitud de las columnas; `nearest` no detectaba que el número de
  objetivos hubiera cambiado desde el `rebuild`; y el vaivén en Z de la nevada
  era `cos(sin(x))`, que **nunca cambia de signo** (0 de 7.198.002 deltas
  negativos).

### Lo que la revisión NO cubrió

- **Nadie ejecutó `scripts/verificar_instalacion.py`: el criterio 6 sigue sin
  verificación independiente** (lo ejecuté yo al implementarlo, no un tercero).
- **Cero mediciones de rendimiento del kernel**: los cocientes de §3 y §5 —el
  1,50–2,26× del layout, el 0,93× de las curvas, el 1,16–1,37× de la
  disponibilidad— siguen sin verificar por nadie más.
- Ni un microsegundo de tiempo de GPU en toda la fase, otra vez.
- Spawn/despawn de `Recurso` en caliente con `ag.objetivo` apuntando a un índice
  reindexado — declarado por la propia lente como «el escenario más probable de
  corrupción restante».
- El desbordamiento u32 de `recolecciones` y el límite de f32 de `almacenado`.
