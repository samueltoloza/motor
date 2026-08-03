## Recuento

| | |
|---|---|
| Hallazgos recibidos | 28 (27 defectos + 1 resultado negativo) |
| Con veredicto de refutador | 22 → **16 confirmados**, 5 exagerados, 1 resultado negativo sostenido |
| **Sin veredicto (los adjudiqué yo, ejecutando)** | **6 → 6 confirmados** (1 de ellos duplicado) |
| Duplicados fusionados entre lentes | 2 pares (agente clavado ×2, fuga de plazas ×2) |
| Fusiones por causa raíz común | 3 (recarga/estado de módulo, `reload.py:221`, NaN/−1e30) |
| **Confirmados que publico** | **18** (2 críticos, 5 altos, 5 medios, 6 bajos) |
| Exagerados o ya declarados | 4 |
| Refutados por ejecución (no se publican) | 6: algoritmo de `nearest` correcto (1.644 casos contra oráculo, 2 lentes independientes), aritmética del GEMM, tileabilidad de `texturas._ruido`, centinela −1 con `out=` sin signo (lanza), desbordamiento u8 de `plazas`, colisión de `_destinos` entre arquetipos |

Verificaciones propias (reproductores en `C:\Users\PCP53\AppData\Local\Temp\claude\C--Users-PCP53-Documents-Motor\15c3b19b-e330-463d-ba35-8d0a5c46c1e0\scratchpad\rev6\sintetizador\`: `v_lente4.py`, `v_muerte.py`, `v_criterio3.py`). Repo intacto.

---

## Confirmados

### 1. CRÍTICO — Los agentes cuyo montón se agota quedan muertos para siempre, y el criterio 3 los cuenta como sanos
`games/colonia/gameplay.py:420-446` · *fusión: lente 3 H1 (sin veredicto) + lente 6 H1 (confirmado crítico por ablación)*

`hay = rec.cantidad[objetivos] > 0` filtra a esos agentes **antes** de la rama `suelta`, así que nunca se les limpia `ag.objetivo`. Con `objetivo != SIN_OBJETIVO`, `asignar_objetivos` no los mira, `mover` no los mueve y `decidir` les da RECOLECTAR eternamente. Ni excepción, ni log, y la conservación de comida intacta.

Causalidad probada por **ablación** (lente 6): una sola línea (soltar objetivo con `cantidad<=0`) lleva los atascados del 15,8 % al 0,5 % y sube recolecciones +10,9 % y almacenado +7,4 % a 1.200 frames.

**Verificado por mí en la configuración exacta que publica el informe** (5.000 agentes, 630 pasos, semilla 3; `recolecciones=14024` y `almacenado=3482.0` reproducen el informe dígito a dígito):

```
quieren (accion != DESCANSAR) = 4910
fraccion_con_destino PUBLICADA = 4106/4910 = 0.836  -> suelo 0.80: PASA
...de esos, con objetivo MUERTO  = 603
fraccion con destino VIVO       = 3503/4910 = 0.713  -> suelo 0.80: FALLA
```

**El criterio 3 de salida de la fase pasa su propio suelo del 80 % solo porque el instrumento cuenta 603 cadáveres como agentes con destino.** No está en §8 ni lo vio el panel.

### 2. CRÍTICO — El fallback de la consulta es un estado ABSORBENTE: la colonia se para poco después de que el arnés deje de mirar
`games/colonia/gameplay.py:361` · *lente 3 H2, sin veredicto — adjudicado por mí*

`nearest` devuelve −1 y el juego solo lo **cuenta**: no amplía el anillo, no reintenta, no mueve al agente. Los agentes convergen al almacén, los montones de su ventana `rings=2` se agotan, la consulta falla, la celda no cambia, y falla otra vez: para siempre.

**Mi corrida (3.000 agentes, 2.500 frames, headless, escena y orden de sistemas del arnés):**

```
frame | recol  almac | atascados dist_media_almacen montones_vivos plazas_libres | fallback_acum
  630 |   8809   2208 |    360     36.25       771    713 | 4528/9510  = 0.476
 1200 |   9155   7914 |    474     11.38       728    650 | 64064/73086 = 0.877
 2500 |   9158   9114 |    476      9.68       727    561 | 399545/408919 = 0.977

ultima recoleccion en el frame 1213; ultimo deposito en el frame 1563 (de 2500)
comida sin tocar: 5242 de 14400 = 36.4% en 727 montones vivos
conservacion: 14400.0 contra 14400.0 inicial
agentes a menos de 8 u del almacen: 2535 de 3000 (mediana 1.46 u)
montones vivos con plaza libre: 561; DENTRO de la ventana del almacen (~38 u): 0
acciones finales (buscar/recolectar/depositar/descansar): [2129, 476, 1, 394]
```

2.129 agentes buscando y fallando cada frame, 476 clavados (hallazgo 1), el 36 % de la comida sin tocar, **conservación perfecta (14400.0 == 14400.0)**: el invariante del criterio 3 da verde sobre una colonia muerta, y el arnés publica en el frame 630, unos 580 frames antes del último latido. §8 declara el 66-80 % de fallback como impuesto de rendimiento; es **terminal**, no un impuesto. Mecanismo distinto del hallazgo 1 y aditivo con él (la ablación de la lente 6 muestra que arreglar solo el 1 **empeora** el fallback a 89,2 %).

### 3. ALTO — El criterio 5 (S12) mide un mundo con 7/8 de la población inerte
`benchmarks/s12_coste_ia.py:38-39` · *lente 4 H1, sin veredicto — adjudicado por mí*

El único sistema que llama a `_turnos.advance()` es `colorear` (`gameplay.py:477`), y S12 no lo incluye en ninguno de sus dos brazos. El turno se queda clavado en 0: `decidir` re-decide siempre `0::8` y `asignar_objetivos` consulta solo esa rebanada.

**Mi corrida** (S12 real importado, 2.000 agentes, 1 ronda × 40 frames + 20 de calentamiento):

```
colorear en CON_IA? False | en SIN_IA? False
turno final de _turnos      : 0
never_decided(2000)         : 1750        <- 87,5 %
claves del JSON con 'decid' : []          <- el JSON no publica ni turno ni never_decided
```

El cociente 1,0055 del que el informe §5 concluye «la IA no es la restricción activa» está medido sobre eso, y siempre sobre las mismas 250 filas calientes en caché — sesgo hacia abajo justo en la dirección de la conclusión. La lente añade, ejecutado, que meter `colorear` en los dos brazos **no basta**: con el pareado alternante cada brazo avanza el turno en sus propios frames y siguen 1.000 de 2.000 sin decidir; hace falta un scheduler por brazo.

### 4. ALTO — `reload.py:221` compara un subconjunto contra el total y tira el módulo: falso positivo *y* falso negativo
`src/engine/assets/reload.py:221-232` · *fusión: lente 5 H2 (confirmado alto) + H3 (confirmado medio), misma línea y misma corrección*

`en_schedule = {qual for _, qual in schedule.system_targets()}` descarta el módulo, y `declarados` solo mira los módulos que se pasaron a `reload_modules()`.

**(a) Falso positivo.** Recargar el subconjunto que devuelve `GameplayWatcher.changed()` —el consumo natural de la API— reporta como borrados todos los sistemas de los módulos no recargados:
```
WARNING ... registrados que ya no existen: rebotar
watcher.changed() : ['mod_a_h2']   systems_removed : ('rebotar',)   ok : False
hasattr(mod_b_h2,'rebotar') : True   delta por frame TRAS recargar : 6.5  (SIGUE corriendo)
```
**(b) Falso negativo, con control pareado.** Dos sistemas homónimos en módulos distintos colapsan en una entrada del set; borrar uno del fuente no se detecta:
```
system_targets(): (('mod_a_h3','paso'), ('mod_b_h3','paso'))
systems_removed: ()   systems_changed: False   ok: True   (ni un WARNING)
delta tras la recarga: 101.0   <- el sistema BORRADO sigue corriendo
CONTROL, el mismo codigo con el sistema llamado 'saltar': systems_removed ('saltar',)  ok False
```
Es exactamente el defecto que 09ca733 declara haber cerrado, derrotado por una colisión de nombres. Defecto **nuevo** de esta fase, heredado del enunciado del diseño (`slice-v1.md §2.4`); los tests no lo cogen porque los tres usan un único módulo. La corrección es comparar pares `(módulo, qualname)`, información que `system_targets()` ya devuelve.

### 5. ALTO — Tras `reload_gameplay` (ok=True) el estado de módulo se pierde: destinos a cero y rejilla al literal
`games/colonia/gameplay.py:246` y `:271` · *fusión: lente 1 H1 (alto) + H2 (medio), misma causa raíz*

`_destinos` y `_grid` son buffers de módulo; `importlib.reload` los re-ejecuta mientras `ag.objetivo` y `rec.plazas` sobreviven en el mundo. Viola la **enmienda E14 del propio panel** («el estado de juego que no es por-entidad vive en una entidad singleton o en un módulo que NO se pasa a reload_gameplay»).

```
antes del reload      con_reserva=256 destino==(0,0,0)=  0 | cell=12.7017 celdas=17x17 gen=25
reload ok=True rolled_back=False error='' added=() removed=() orphans=()
tras reload_gameplay  con_reserva=256 destino==(0,0,0)=256 | cell=12.0000 celdas=20x20 gen=0
frames 201..207: 100 % de fallback | frame 208: primer rebuild
+3000 frames: cell=12.0000  <- la cota de candidatos NO se recupera nunca
```
Con recarga temprana (frame 30, mundo fresco) el daño es mayor: **1.535 de 3.000 agentes (51 %) desviados al almacén y déficit de recolección del 42 %** en el frame 230. El refutador acota honestamente lo transitorio: el daño se autocura (frame 3200 el brazo recargado va por delante) y las plazas caen igual sin recarga (control 3107→2168 contra 3056→2110: es agotamiento, no filtración). Lo **permanente** es la cota de candidatos: a 20.000 agentes el literal da 20,00 candidatos/celda contra 4,13 de la rejilla dimensionada, 5× el `OBJETIVOS_POR_CELDA=4.0` declarado, el régimen que `gameplay.py:257-266` dice haber corregido.

**El diseño (`slice-v1.md:249`, criterio 3) exige un test de ≥1.000 frames «con una recarga en caliente en medio». Ese test no existe: cero coincidencias de `reload|recarga` en `tests/test_slice.py`.** Es el que lo habría cazado.

### 6. ALTO — El instrumento del criterio 2 es una foto del estado final, no un máximo sobre la corrida
`games/colonia/__main__.py:218-219` · *lente 4 H2, sin veredicto — adjudicado por mí*

`_ultimo` solo guarda la última marca por fila, y el arnés lee `max_latency`/`never_decided` una vez después del bucle. Cualquier hambruna transitoria se borra en cuanto el troceado se recupera durante los últimos S frames. **Mi reproductor** (S=8, N=500, 630 frames):

```
sana                        FINAL latencia_max=7 never_decided=0 || SOBRE LA CORRIDA never_decided_max=437 (frame 1)
congelada 570 de 630 frames FINAL latencia_max=7 never_decided=0 || SOBRE LA CORRIDA never_decided_max=437 (frame 570)
```

Números publicados **idénticos** entre una corrida sana y una con 9,6 s de juego y 7/8 de la colonia sin decidir. Y no es teórico: el hallazgo 3 demuestra que en esta misma fase ya existe un arnés con el turno congelado.

### 7. ALTO — El auditor del criterio 4 no caza 6 de 8 formas de romper la frontera
`tests/test_slice.py:70-75` · *lente 4 H3, sin veredicto — adjudicado por mí*

La rama `ast.Import` solo marca nombres con un componente `_`; la rama `ast.ImportFrom` sí marca submódulos internos. **Mi ejecución del `auditar` real:**

```
CAZA  SEMBRADO from engine.render.instanced import MeshData
PASA  import engine.render.instanced as ri
PASA  import engine.ecs.world
PASA  getattr(world, '_tables')
PASA  world.__dict__['_tables']
PASA  vars(e)['_clock']
PASA  importlib.import_module('engine.rhi._wgpu')
PASA  los tres a la vez
ri.MeshData resuelve de verdad: True
```

**La misma violación que el test siembra se vuelve invisible reescribiéndola `import ... as ...`**, y el símbolo privado queda igual de accesible. El informe declara «8 de 8 roturas sembradas, 0 falsos positivos»: cierto, pero el conjunto sembrado no cubre ni `import X as Y` ni el acceso dinámico. El test pasa en verde y el criterio 4 se lee como verificado.

### 8. MEDIO (ALTO latente) — Fuga monótona de plazas: pasar a DEPOSITAR suelta el objetivo sin devolver la plaza
`games/colonia/gameplay.py:380` · *fusión: lente 3 H3 (confirmado alto) + lente 6 H2 (exagerado, medio)*

`ag.objetivo[depositando] = SIN_OBJETIVO` borra la reserva sin el `rec.plazas[...] += 1` que sí hace `recolectar`. Camino legal y frecuente de la política. Probado por **dos vías independientes**:
- Conteo de transiciones en la escena real (3.000 ag, 800 fr): **153 fugas naturales, 1 sola con la plaza devuelta**; ejemplo frame 38, agente 838 suelta el montón 834 con `carga=2`, `comida_monton=12`, plazas 1→1.
- **Ablación**: añadir solo esa devolución da **fuga = 0 en los siete checkpoints**. Una línea explica el 100 %.

Los dos refutadores fijan la magnitud y la acotan honestamente: 88 plazas de 4.800 (1,8 %) en la ventana del criterio, 326-677 a 1.200-2.500 frames; **acotada por 4·n_recursos, no «sin techo»**; y la tasa de fallback baja solo 1,3 puntos al eliminarla, o sea que **no** hace peor la deuda de §8 como afirmaba la lente 6. Lo que sí importa: al final quedan **166 montones con comida y cero plazas libres** (23 % de los vivos), capacidad perdida de forma permanente y silenciosa; y la fuga está **enmascarada por el hallazgo 1** — arreglando solo el 1, la fuga se dispara a 669 de 4.800 (13,9 %) con 171 montones vivos invisibles. Arreglar el 1 sin este empeora mucho el segundo.

### 9. MEDIO — La rejilla no se reconstruye nunca en los frames 1..7: el 100 % del primer ciclo falla
`games/colonia/gameplay.py:338`

`int(ctx.frame) % 8 == 0` espera ver el frame 0, pero `Engine.step(dt, tick=True)` hace `clock.tick()` antes de leer `frame_index` (`engine.py:277-299`), así que el primer frame que ven los sistemas es el 1. Efecto colateral del tercer defecto de motor que la propia fase arregló.

```
frame_index tras start(), ANTES del primer step: 0 | generation tras configurar_grid: 0
frame 1..7:  375 pedidos  375 sin_candidato  100.0%
frame 8:  REBUILD  375 pedidos  0 sin_candidato
```
El refutador **matiza el «peor de lo declarado»**: el cociente pareado 43,96 %/19,88 % de la lente es a 3.000 agentes, escala que el informe no publica. A la escala y montaje del informe (5.000 ag, 630 fr, brazo A reproduce `recolecciones=14024`/`almacenado=3482`): **65,95 % tal cual contra 60,59 % con la rejilla pre-construida** — el arranque explica 3.520 de 17.809 fallos (19,8 %), no «más de la mitad». La deuda declarada está ligeramente inflada, no equivocada. El daño es al instrumento, no a la simulación.

### 10. MEDIO — `test_no_asigna_memoria_por_decision` pasa con el kernel prohibido que dice vigilar
`tests/test_ai.py:93`

Mide **crecimiento neto** entre dos snapshots de `tracemalloc`; todo temporal asignado y liberado dentro del frame es invisible. Kernel ingenuo escrito desde cero (temporal `(n,K)` por consideración + `arange` por frame) pasado por copia literal del cuerpo del test, estable en 3 corridas:

```
UtilityBrain   crecimiento=4544 B | pico sobre la base= 30344 B
KernelIngenuo  crecimiento=3024 B | pico sobre la base=130224 B   (4,3x)
umbral n*8 = 16000  ->  AMBOS PASAN
```
El umbral se justificó por el `(n,1)` del `take_along_axis`, temporal que tampoco cuenta en el neto: la aserción real es «ruido < 16000». Es el único guardián de Constitución §5 para todo el subsistema de IA y no guarda nada. El kernel enviado **sí** cumple §5 (1.517 B de pico por decisión): es un guardián vacío, no un defecto vivo.

### 11. MEDIO — Un NaN en cualquier columna de features hace elegir la acción PROHIBIDA, sin excepción
`src/engine/ai/utility.py:148-153` · *fusión con el hallazgo del −1e30 como magnitud, misma raíz y mismo arreglo*

El NaN se propaga por el matmul a las K puntuaciones, sobrevive a `scores += penal` y `argmax` devuelve el índice 0. Columna `[0.1, 0.2, nan, 0.4]`, K=3, `unavailable[:,0]=True` → acciones `[2, 2, 0, 2]`: el agente con NaN elige la 0, prohibida, **sin warning** (aislado con `catch_warnings(record=True)` + `np.seterr(all='warn')`). El motor también lo fabrica solo: `QUADRATIC(1e20)` desborda a inf en f32 y `0.0*inf` da NaN — aunque **ese** camino sí emite dos `RuntimeWarning`, así que el silencio total solo se da con el NaN inyectado por el llamante. Segundo brazo, misma raíz: −1e30 es una magnitud, no un centinela; con una feature de 1e30 e `INVERSE`, la prohibida empata con la disponible y gana por índice (barrido propio: 1e22…1e28 eligen bien; solo desde 1e30 falla).

**Alcanzabilidad desde el juego: nula**, medida y no deducida — 630 llamadas reales de `games.colonia 3000 --headless`: `cols_no_finitas=0`, `max_abs_feature=1.0`, `llamadas_con_unavailable=0`. Es defecto de la API pública del motor, que es lo que la fase publica como pieza de primera clase.

### 12. MEDIO — `_turnos` es un global de módulo que ningún test resetea: el oráculo del criterio 2 depende del orden de los tests
`tests/test_slice.py:224` + `games/colonia/gameplay.py:147` · *lente 4 H4, sin veredicto — adjudicado por mí*

`test_ningun_agente_se_queda_sin_decidir` arranca con las filas ya marcadas por `test_conserva_los_recursos_y_ademas_progresa`. **Mi reproductor evalúa los asertos reales del test** tras una corrida previa de 400 frames y una segunda de 40 con el troceado congelado:

```
ASERTOS REALES DEL TEST: never_decided(500)==0 (exige 0) · max_latency(40,500)==0 (exige <=8) -> PASA
agentes que REALMENTE decidieron en esos 40 frames: 63 de 500
```

Latencia **perfecta** y cero sin decidir mientras 437 de 500 no decidieron ni una vez. Hoy queda enmascarado porque 40 frames re-marcan todo; si el troceado regresara, el test seguiría en verde.

### 13. BAJO — Con un segundo arquetipo, media colonia queda inerte sin un log
`games/colonia/gameplay.py:330, 404-406`

`pos_ag, ag = agentes[0]` / `rec = recursos[0]` / `(col,) = colonias[0]` descartan las tablas restantes, mientras `necesidades`, `decidir`, `mover` y `colorear` sí iteran todas. Con dos tablas: `tabla 1: n=1500 con_objetivo=0 carga_total=0 desplaz_max=0.0` — 1.500 agentes que ni deciden destino ni recolectan ni **se mueven**; recolecciones 8.786 → 4.777. No alcanzable sin cambiar el juego, y §8 declara «un solo arquetipo» como deuda. **Lo que sí es peor que lo declarado es el modo de fallo**: §8 sugiere degradación de latencia; lo real es media colonia inerte. Y el instrumento que §8 nombra miente en la otra dirección: `never_decided(3000)=1500` es aliasing de filas entre tablas (la latencia sigue diciendo 7), no la medida de quién decidió.

### 14. BAJO — El vaivén en z de la nevada es `cos(sin(x))`: nunca cambia de signo
`examples/nieve.py:88-93`

Aliasing de buffer `out=`: la línea 88 deja `sin(giro·t+fase)` en `seno` y la 93 le aplica `cos` encima. `cos(sin(x)) ∈ [0,5403, 1]`, siempre positivo. Confirmado por dos vías, una de ellas cargando `examples/nieve.py` tal cual y corriendo **su** sistema `caer` en un Engine headless:

```
delta z por frame: min=+0.006493 max=+0.037998 | fraccion NEGATIVA = 0 / 7.198.002
CONTROL sobre x (usa sin, no cos(sin)): fraccion negativa = 1.198.525 / 2.398.997 = 0.4996
```
El comentario de la línea 92 y el mensaje del commit 688b4a8 prometen volumen; la nevada entera se traslada una caja por minuto. Demo, no motor: coste estético.

### 15. BAJO — `nearest` con N distinto del último `rebuild`: revienta al menguar, invisible al crecer
`src/engine/ai/spatial.py:153`

```
crece 4->8: salida=[2] idx_real_min=7 gen=1     <- silencioso Y equivocado
mengua 8->4: IndexError: index 4 is out of bounds for axis 0 with size 4
```
`generation` existe y nadie lo consulta; no hay comprobación de que `len(objetivos_xz)` coincida con lo indexado. En colonia los recursos se crean una vez y no se destruyen: deuda de contrato de API pública.

### 16. BAJO — `actions_out[:] = elegidas` trunca en silencio si el dtype de salida no da de sí
`src/engine/ai/utility.py:157`

K=300, acción ganadora 299: con `int64` sale `[299,...]`, con `uint8` sale `[43,...]` (299 & 0xFF), sin excepción ni warning (numpy 2.5.1). `decide()` valida capacidad y número de columnas —las dos que lanzarían igual— y no la única que corrompe estado. Latente: 630 llamadas reales dan `K_vistos={4}`, `dtypes={'uint8'}`, 0 fuera de rango.

### 17. BAJO — `decide()` no valida la longitud de las columnas: una de largo 1 se difunde a los n agentes
`src/engine/ai/utility.py:141`

Columna de 50 sobre n=10 lanza `ValueError`; columna de **1** se difunde y los 10 agentes salen con la misma acción. El refutador **refuta** una de las tres sub-afirmaciones: `unavailable` 1-D interpretado como `(K,)` no es laguna, es el contrato publicado en el docstring. Y el escenario propuesto para `games/colonia` no ocurre: `long_mismatch=0` en 630 llamadas reales, porque `_features[j][:k]` construye `k` una vez.

### 18. BAJO — `fraccion_con_destino` no publica su denominador
`games/colonia/__main__.py:90`

Con la función real importada: `activos 1 / con destino 1 -> 1.000 PASA`. El otro instrumento del criterio (`recolecciones > 0`) es acumulado y solo exige un positivo. Hoy el denominador está sano (2.791 de 3.000) y el número no miente — el sesgo vivo del criterio 3 es el del hallazgo 1, en el **numerador**. Apunte adyacente: el diseño §4 pide el suelo del 80 % «sobre la mediana de ≥600 frames» y el arnés lo muestrea **una vez** al final (`__main__.py:224`).

---

## Exagerados o ya declarados

- **`libre` con dtype entero se usa como índice** (`spatial.py:155`): real, pero la silenciosidad depende de la geometría, no del dtype — con ~1 objetivo/celda (el régimen del juego) lanza `IndexError` en los tres dtypes enteros, y el caso «realista» que propone (`rec.plazas` u8) lanza en las dos geometrías. Robustez de API, **bajo**.
- **Con todas las acciones prohibidas devuelve la acción 0** (`utility.py:150`): reproducido, pero el juego nunca pasa `unavailable` (0 de 630 llamadas), y el centinela −1 que reclama no cabe en el `uint8` que el diseño prescribe. Laguna de documentación, **bajo**.
- **Recarga que reutiliza el `.pyc` viejo** (`reload.py:200`): el «PARA SIEMPRE» es falso —la siguiente edición recompila y recupera el valor (`FACTOR=9.0 delta=9.0`)— y la ventana real es dos guardados en el mismo segundo entero con tamaño idéntico, no «el mismo segundo que la carga». Es el caché de bytecode de CPython, no código de esta fase. Merece **una línea en §8**; no es crítico.
- **`nevar(base, 0)` altera el 43 % de los texeles + `_reloj` de módulo** (`texturas.py:111`): la mitad (a) se confirma cifra a cifra pero `nevar` **no la llama nadie** (cero importaciones de `games.colonia.texturas` en todo el árbol); la mitad (b) exige montar dos Engine con `examples/nieve.py` cargado como librería, montaje que el repo no hace, y el estado de módulo es la arquitectura declarada de la fase.

---

## Lo que NO se cubrió

**Recortes por lente (declarados por sus autores):**

- **Rejilla espacial:** no se ejecutó la suite completa; el pareado del arranque se midió a 3.000 agentes, no a las escalas de 10.000/20.000 donde el informe publica el 66-80 %; no se midieron tiempos (la cota de 5× candidatos/celda se publica como aritmética, no como ms); no se fuzzeó NaN/inf sistemáticamente (el cast NaN→int32 emite `RuntimeWarning` y apila en la celda 0, sin perseguir si el juego puede generar NaN en `Pos`); no se probaron `rings` negativos ni `cell_size`/`extent` degenerados.
- **`utility.py`:** cero mediciones de rendimiento — **todos los cocientes del informe §3 y §5 quedan sin verificar** (1,50-2,26× del layout, 0,93× de las curvas, 1,16-1,37× de la disponibilidad); no se probó concurrencia/reentrancia de los buffers compartidos, ni aliasing entre columnas y buffers internos, ni pesos no contiguos/float64, ni la interacción con el hot reload. Nota no reportada como hallazgo: `LOGISTIC` emite `RuntimeWarning: overflow` con x < −6,9 (resultado correcto, pero bajo `-W error` el motor revienta).
- **`gameplay.py`:** no se ejecutó el desbordamiento u32 de `col.recolecciones` (inalcanzable, queda como hipótesis sin número); **no se probó spawn/despawn de `Recurso` en caliente con `ag.objetivo` apuntando a un índice reindexado — declarado por la propia lente como «el escenario más probable de corrupción restante»**; nada por GPU; ninguna medición de rendimiento.
- **Instrumentos:** **no se ejecutó `scripts/verificar_instalacion.py` — el criterio 6 queda sin verificar** (requiere `uv build`, escribe en `dist/` y necesita red); no se inyectó una fuga lenta contra `frames_con_conservacion_rota`; no se midió el límite de f32 de `Colonia.almacenado`; no se exploró `current(n)`/`_ultimo` multi-arquetipo. Nota ejecutada y no reportada: la **ganancia** de S12 está mal calibrada (delta 2,33 ms para un lastre de 1,14 ms, 2,0×; 0,673 ms para 0,159 ms, 4,2×) y el control nulo salió 1,15 contra el 1,04 del informe — **ningún `coste_ia_ms` absoluto es creíble sin re-medir en máquina en reposo**.
- **Motor:** no se verificó el caso **con GPU + recarga** (si las features L3 registran métodos ligados, `non_reloadable()` lanzaría antes de llegar a los hallazgos 4a/4b); no se ejecutó `topological_order` con ciclos reales, ni `orphan_components`, ni el rollback del registro global, ni `visor_glb.py`, ni `functools.wraps` sobre un `@system`.
- **Fallos silenciosos:** todo el trabajo sobre el slice a 3.000 agentes (el informe publica a 5.000/10.000/20.000); **el motor modificado entero sin lente** en esa pasada; no se leyeron `test_ai.py`/`test_slice.py` como código; nada de GPU/render (`InstancedMeshFeature`, `MaterialTable`, subida de texturas, mips); no se midió la deriva de acumulación f32 de `almacenado` contra la tolerancia absoluta de 0,5. Anotado sin reportar: `cell_size=0.001` sobre `extent=200` revienta con `MemoryError` (149 GiB) — ruidoso, y no hay cota superior declarada sobre `n_cells`.

**Recortes míos como sintetizador:** no ejecuté `pytest tests -q --hardware` (la lente 5 lo hizo: 304 passed, exit 0, sin regresión); no re-verifiqué los hallazgos ya confirmados con reproductor pegado por su refutador salvo los seis sin veredicto y el criterio 3; no medí nada con GPU ni ningún tiempo absoluto (hay revisores en paralelo sobre la misma iGPU); mi corrida larga del hallazgo 2 es a 3.000 agentes, no a 5.000 ni 20.000.