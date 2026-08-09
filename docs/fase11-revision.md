# Fase 11 — revisión adversarial

Ámbito: commits `3821e50..af29ef0` (19 subsistemas, 49 ficheros, +6.188 líneas).
Panel: 7 buscadores y 7 refutadores, siete dimensiones (nativo, transform, física,
assets, gpu, runtime, criterios). Todo número de este informe fue **ejecutado** por
un refutador salvo donde se marca lo contrario.

## 1. Resumen

| | |
|---|---|
| Hallazgos brutos publicados | 28 |
| Confirmados sin matiz | 14 |
| Matizados (el defecto existe, la descripción no) | 13 |
| Refutados | 1 |
| Defectos únicos tras deduplicar | **23** |
| Aportaciones nuevas de los refutadores, sin contraste independiente | 3 |

Tres hallazgos describían el mismo defecto del raycast (`N1`, `S22-1`, `X1`), dos el
mismo `abs()` de `transform.py:162` (`T4`, `G2`) y dos el mismo `restore_all`
(`F2`, `X3`). De ahí 28 brutos → 23 defectos.

**La frase honesta.** Esta vez no dominó el fallo de cálculo: dominó *lo que no
tiene quién lo mire*. De los 23 defectos, **5 son el aparato de medir en sí**
(`N4`, `T2`, `G1`, `X2`, `X4`), **11 son trampas latentes en API pública que hoy no
tiene ni un llamante en el árbol** (`N2`, `N3`, `S22-2`, `S22-3`, `S22-4`, `T3`,
`NRM-1`, `H1`, `F1`, `F3`, `F4`) y sólo **7 tocan un camino que el motor recorre
hoy** (`T1`, `RAY-1`, `G3`, `SCR-1`, `H2`, `H3`, `H4`). El patrón de las ocho veces
anteriores volvió a aparecer entero: `C11` está en verde por la semilla 11, `C15`
por elegir 600/s a 1/60 (= 10,0 exacto), `C20` por un sistema de presentación que
sólo lee, `C14` porque el oráculo repite el error de la GPU, y el guardián de `C5`
(Fase 7/8) lleva vivo el camino nativo sin ejecutar ni una vez la línea de Python
que fue escrito para vigilar. Ninguno de los cinco falla al romperlos a propósito.

También quedó ruido: 13 de 28 hallazgos necesitaron matiz, y en cuatro casos
(`T4`, `T3`, `G2`, `F3`) el titular del buscador era **falso** aunque debajo hubiera
un defecto real.

## 2. Confirmados, por gravedad final

### Crítico

| id | título | fichero:línea | síntoma | el número (ejecutado por el refutador) |
|---|---|---|---|---|
| **T1** | Dos consultas asíncronas del mismo frame comparten el uniforme de picking: todas devuelven el punto de la ÚLTIMA | `src/engine/picking/feature.py:493` (uniforme en `compute/kernels.py:246`, compartido por las 16 ranuras en `feature.py:284`) | No lanza. `_pump_picks` encola N `apuntar(x,y)` + N dispatch en el mismo pase; las escrituras de cola se aplican antes del command buffer, así que los N dispatch leen el último punto. Devuelve un id vivo y plausible de otra pregunta | Escena del slice, 256x128, 6 frames de calentamiento. Bloqueante: A(0,0)=0, B(108,56)=4. Orden A,B → asinc A=4 (esperado 0), B=4. Orden B,A → B=0 (esperado 4), A=0. **2 de 4 respuestas mal (50 %), en los dos órdenes.** `benchmarks/s26_picking_asincrono.py:94` lanza 5 por frame y nunca comprueba los identificadores; `test_backbuffer.py:384` lanza 3 y sólo compara tickets |

### Alto

| id | título | fichero:línea | síntoma | el número (ejecutado por el refutador) |
|---|---|---|---|---|
| **RAY-1** (`N1`+`S22-1`+`X1`) | El raycast no puede alcanzar ningún impacto cuyo punto de contacto caiga fuera de la caja EXACTA de la rejilla; C11 pasa por suerte de semilla | `src/engine/spatial/raycast.py:145-158` y el `break` del DDA en `:232` y `:238`; espejo idéntico en `src/engine/native/ray.c:103-120` | No lanza. Los círculos asoman `r_max` fuera de la caja pero el recorte y el rango de índices no se inflan: devuelve NO_HIT, o un impacto más lejano, o un índice equivocado. **C y Python fallan idéntico**, así que la comprobación cruzada C↔Python es ciega por construcción; el único oráculo que lo ve es la fuerza bruta, que corre con una sola semilla | Escena literal de C11 (n=600, semilla 3, `_rayos` copiado): **3 de 20 semillas de rayo suspenden** (s=1, 13, 15 → 1/1000; s=11, la del test → 0/1000). Cruzada: C vs bruta 1/1000, Py vs bruta 1/1000, **C vs Py 0/1000**. Caso dirigido con origen DENTRO del mundo: rejilla y nativo `index=-1 t=inf`, bruta `index=0 t=29,7103`, contacto en x=60,2862. Muro pegado al borde (200 círculos r=1,5): **182/500 = 36,4 %**, contacto fuera de la caja 182/182; la misma escena desplazada +20 → 0. Densidad con el generador del test: n=5.000 → 1/1000, n=20.000 → 3/1000. Con la caja inflada al CONSTRUIR: 0/3000 en R=0,5, 1,0 y 1,9 |
| **N2** | `_step_nativo` copia `pos` cuando no es C-contiguo y resuelve sobre la copia: cero movimiento con los contadores diciendo la verdad del camino bueno | `src/engine/physics/collision.py:323-325` | No lanza, no registra. La capa de abajo YA se defiende (`NativeCollision.resolver` lanza `ValueError("pos no es C-contiguo…")`, con el comentario «es mejor negarse que devolver un resultado plausible») y `_step_nativo` desactiva esa defensa copiando antes. Viola el docstring de `step` («en su sitio»). `PhysicsStats.inactiva` sale False porque mira `pares_resueltos`, no desplazamiento | n=800, vista `(n,4)[:, :3]` float32. nativo=False → 668 agentes movidos, `max|delta|=1,001698`. nativo=True → **0 movidos, `max|delta|=0,000000`, con contadores IDÉNTICOS** (resueltos=1544, desp_max=1,001698, pen_max=0,933084, inactiva=False). Control contiguo: los dos mueven 668. Reachability hoy: **0 llamantes pasan un array no contiguo** (`CollisionWorld` ni siquiera está cableado a `runtime/engine.py`) |
| **G3** | `int(emission_per_second * dt)` trunca sin acumulador: toda tasa por debajo de los fps emite CERO partículas para siempre | `src/engine/render/particles.py:499` | No lanza, no registra, `readback_bytes` vale 0, el draw indirecto sale y la pantalla está vacía. El truncado no está en la lista de límites declarados del docstring. `test_emite_lo_que_dice_emitir` usa 600/s a 1/60 = 10,0 exacto, el único régimen donde es invisible | Contador leído de GPU tras 60 frames: 600/s → 600 (0,00 %); **59/s → 0 (100 %); 30/s → 0 (100 %); 100/s a 144 fps → 0 (100 %)**; 1000/s → 960 (4,00 % de caudal perdido). Con acumulador de resto: 59→59, 30→30, 100@144→41, 1000→1000. **`pytest tests/test_particulas.py --hardware`: 8 pasan con el bug y 8 con el arreglo** |
| **SCR-1** (`X3`+`F2`) | `restore_all` es asimétrico: falta una PIEZA y es error, falta un MÓDULO entero y es silencio | `src/engine/serial/scratch.py:171` (`set(data) - set(_REGISTRY)`, un solo sentido) **y** `src/engine/serial/formato.py:271` (`if pieces_:`) | No lanza. Un módulo declarado y ausente de la partida se salta sin aviso y su estado vivo sobrevive a la carga. Con W01/W02 `restore_all` **ni se llama**. Es la divergencia de la Fase 10 reabierta a granularidad de módulo | `load_game` de una partida sin scratch sobre el slice real: **15 de 400 agentes divergen (3,75 %)**, desplazamiento máx 1.168948, checksum distinto, **y `load()` no lanza**. Contraste con W03 completa (`python -m benchmarks.c5_conductual`): 0/400, checksum igual. Verificación independiente: fichero **W02 REAL construido a mano** (237 B, magic `MOTORW02`) → load no lanza, `scratch_modules=()`, el array declarado queda `[99,99,99,99]` en vez de `[1,2,3,4]`. Caso parcial (fichero trae `mod.a`, registro declara `a`+`b`): `mod.b` queda rancio en `[55,55]`. Control: un módulo que SOBRA sí lanza `ScratchMismatch`. Parche simétrico aplicado → `test_scratch.py`+`test_jugabilidad.py` 42/42 verdes igual: **cero cobertura en los dos sentidos** |

### Medio

| id | título | fichero:línea | síntoma | el número (ejecutado por el refutador) |
|---|---|---|---|---|
| **N4** | `out_cells` cuenta PASOS del DDA, no celdas abiertas: el instrumento que dice distinguir «acertó» de «acertó mirándolo todo» no ve un x21,8 | `src/engine/native/ray.c:146,154,197`; doc del contrato en `src/engine/spatial/raycast.py:65`; puerta en `tests/test_motion.py:466-470` | El resultado del raycast es correcto (el anillo es conservador); lo que falla es el aparato de medir el coste. Cada paso abre `(2*ring+1)^2` celdas y `visited` sube 1 por paso. `benchmarks/s23_raycast.py` usa RADIO=0.5 uniforme en sus cuatro llamadas: el punto ciego exacto | Rejilla 900 celdas, umbral del test 180. r uniforme 1,0: ring=1, `cells.max()=12`, 0,465 ms/1000 rayos. 599 guijarros r=1,0 + 1 roca r=40: ring=20, anillo=1681, **`cells.max()=12` (idéntico, ni un punto)**, 10,137 ms/1000 rayos = **x21,8**. Celdas realmente abiertas por el peor rayo: 12·1681 = **20.172 = 22,4 veces la rejilla entera** con el instrumento marcando 12 contra 180. (El x6,9 del buscador salía de una roca más pequeña que la declarada) |
| **T2** | La inversa traspuesta de `instance_normal` no la verifica NADA: la mutación `n/safe → n*safe` sobrevive a la suite entera | `src/engine/render/transform.py:163` | El código publicado es CORRECTO; lo roto es el banco. Todas las mallas usadas tienen normales alineadas al eje y/o escala uniforme, y en esos dos casos `n/s` y `n*s` normalizan al mismo vector | Suite con la mutación: **953 tests, 0 fallos** (idéntica a la base). Cubo con normal (0.707,0.707,0), escala (1,4,1), luz cenital: sano 0.2424, mutado 0.9697 → **factor 4,000x**, silueta idéntica (1764 px). Control A escala uniforme (2,2,2): 0.7070 / 0.7070 → 1,000x. Control B normal (0,1,0) + escala (2,0.05,2), el caso exacto de `test_la_normal_gira_con_el_objeto`: 1.0000 / 1.0000 → 1,000x. **El banco es ciego por las dos condiciones a la vez** |
| **G1** | El oráculo de C14 repite el error de la GPU: `skin_cpu` y el WGSL transforman la normal con la matriz del vértice, no con su inversa traspuesta; y el aviso prometido no existe | `src/engine/render/skinning.py:106` (WGSL `nn = nn + weight * (m * n)`) y `:155` (`acc_n += w * einsum(nor, m)`) | No lanza, no avisa. El docstring dice que la escala «detectarlo es barato, así que se avisa»: `_log` se crea en `:59` y **no se usa en las 347 líneas** | Hueso `diag(1,4,1) @ Rz(30°)`, normal (0, 0.6, 0.8): GPU `[-0.4743, 0.8216, 0.3162]`, oráculo `skin_cpu` `[-0.4743, 0.8216, 0.3162]`, correcta `[-0.0921, 0.1596, 0.9829]` → **60,945° de error en AMBAS ramas**, GPU vs oráculo `max|diff| = 2,980e-08` contra una puerta de 1e-4 relativo. Avisos del motor: `[]` (canal verificado vivo con un CONTROL propio). Alcanzable por el camino normal: metiendo escala (1,3,1) en un nodo del glb del propio test, el ratio de valores singulares sube a 3,0 en los joints afectados para los 5 nodos. Nota: `tests/test_skinning.py` menciona «scale»/«escala` **cero veces**, así que C14 hoy no ejerce escala |
| **NRM-1** (`G2`+`T4`) | `instance_normal` descarta el signo de la escala con `abs()`: la inversa traspuesta de `diag(s)` es `diag(1/s)`, no `diag(1/|s|)` | `src/engine/render/transform.py:162` | Error real y silencioso de la función, pero **enmascarado** por un problema mayor: el volteo de bobinado contra el `cull=BACK` cableado en `instanced.py:743`. Arreglar el signo no cambia un píxel hoy | WGSL del motor en GPU: espejo X con normal +X → GPU (1,0,0) vs correcto (-1,0,0), **180,00°**; oblicua 73,74°; no uniforme (-2,1,0.5) 21,24°. Con `sign(escala+1e-30)*max(abs(escala),1e-6)`: los cinco casos a **0,00°**. End-to-end (102.400 px, ambiente 0.25 + 1 direccional): control 0.8857 / espejo X 0.2500 / espejo Z 0.2500 **con el bug y con el arreglo, delta 0.0000**. `pytest tests/test_transform.py --hardware`: 31 pasan en los dos casos → C10 no puede arbitrar el signo. Malla cerrada en espejo: **no desaparece** (1764 px, pick_id=1); sólo desaparece la losa de una cara. Cero usos de escala negativa en `src/`, `tests/` y ejemplos |
| **S22-3** | `_resolver_estáticos` ignora `inv_mass`: un cuerpo de masa infinita es empujado por los obstáculos | `src/engine/physics/collision.py:482` | `step` aplica `inv_mass` en el bucle agente-agente y llama a `_resolver_estaticos(pos, radio_estatico)` sin pasarlo; ese camino escribe `pos[:,0] += acc_x` con empuje completo sobre TODOS | Cuerpo único con `inv_mass=[0.0]` contra estático en x=0,6, `radio_estatico=0,5`: `pos_x` pasa de 0.0 a **-0.4000000059604645**, `estaticos_resueltos=1` — cede el empuje entero, como si w=1. Aplicado el arreglo correcto: **0 de 107 tests cambian de estado** (cobertura nula: ningún test llama a `step` con `inv_mass` Y `radio_estatico` a la vez). Latente: 0 usos de `inv_mass` en `src/` y `games/` |
| **S22-2** | Con masas, `pares_resueltos` vuelve a contar pares que NO se movieron: usa `seguro` en vez de `mov` | `src/engine/physics/collision.py:428` | Cuando `w_i + w_j == 0` el par se cuenta como resuelto y no se mueve nada. Es el modo de fallo que el docstring de `:424-427` declara haber eliminado, reintroducido por la rama de masas. La física es correcta (dos masas infinitas no deben moverse); lo roto es el contador | 800 props con w=0 solapados: **`pares_resueltos=2397`, `desplazamiento_max=0.0`, `inactiva=False`**. Refutado «ninguna guarda dispara»: `penetracion_residual` sobre esa misma escena da `pen_max=0.4000` con 799 pares sobre tolerancia. Latente: 0 usos de `inv_mass` en el árbol |
| **H2** | La relación 1:N no llega a `assets.json`: la poda del arranque borra el cocinado del OTRO tipo y se re-importa en cada sesión | `src/engine/assets/database.py:192` (`_refrescar_kind`) con `src/engine/assets/server.py:317` (`_prune_cooked`) y `:539` | `AssetRecord` tiene UN `kind` y UN `cooked` por fuente. No hay corrupción: el asset publicado es correcto siempre. Es desperdicio silencioso, específico de la relación 1:N que estrena la fase | 6 sesiones secuenciales sobre un `.glb` que NO cambia: escrituras `['mesh','skel']`, luego `['mesh']` x5 → **re-cocinado en 5 de 5 arranques posteriores (100 %)**. Control con un solo kind: sesiones 2-4 = **0 escrituras**. Poda: `assets.json = ['mskel']`, `_prune_cooked()` borró 1, dir = `['.mskel']`. Coste: cocinar med 1,994 ms vs leer med 0,579 ms → **1,415 ms de sobrecoste por arranque** (1,025 en cubo.glb, 0,838 en piramide.glb). El test que lo roza sin cogerlo: `test_los_dos_cocinados_son_ficheros_distintos` (`tests/test_skeleton.py:506`) mira el directorio DENTRO de la misma sesión |
| **H3** | El cocinado tira los clips y los pesos: por el servidor de assets no hay forma de llegar a ellos | `src/engine/assets/server.py:473` — `esqueleto, _clips, _piel = import_skeleton(...)` | `import_skeleton` lee y valida canales de animación y JOINTS_0/WEIGHTS_0, y el cocinador los descarta en la asignación. Un personaje cargado por `AssetServer` se posa en reposo pero no se anima ni se deforma. La vía cerrada sí **lanza** en la frontera de la API | `import_skeleton` del glb de banco: 1 clip (1 canal, 1,00 s) y pesos (4,4)+(4,4). `.mskel` resultante: **616 bytes**; `read_skeleton` devuelve 8 slots, **0 clips, 0 pesos**. `_SUFIJO_COCINADO = ['mesh','skeleton','texture']`; `load(kind='clip')` y `load(kind='skin')` → `AssetError`. Con el logger raíz a DEBUG durante un cocinado completo: **0 líneas mencionan clip/anim/peso/descarte** → descarte 100 % silencioso. El mensaje del commit U3 (`0ecf3e7`) dice que el importador «cocina a un `.mskel`» los canales de animación: **es factualmente falso** |
| **H4** | `World.clear()` no invalida los `CommandBuffer` pendientes: la entidad reservada sobrevive al cambio de escena | `src/engine/ecs/world.py:500` (`clear`) con `:234` (`_reserve_entity`) y `src/engine/ecs/prefab.py:224` (`Scene.load`) | `clear()` recorre `_entity_table` buscando `t is not None`, y las reservadas tienen `None` por construcción: su generación nunca avanza, así que `_allocator.matches(g)` sigue devolviendo True. Contra el docstring literal («Vacía el mundo: ninguna entidad viva») | Escena A → `cb.spawn` reserva el índice 3 → `Escena B.load(world)` → `world.apply(cb)` **no lanza** y deja vivos `[1,2,3]` con el fantasma (3,0) llevando `xyz=[9,9,9]` dentro de la escena B; `_stats_skipped_commands=1` (salta el despawn caduco y materializa el spawn caduco). Fuga: 10/50/200 ciclos → **20/100/400 ranuras perdidas**, free-list=0. Atenuante medido: con `discard()`, 50 ciclos → free-list=2, 0 perdidas. `clear()` dentro de un query sí está guardado (`EcsStructuralError`). Cobertura: `tests/test_escenas.py` llama a `clear()` 13 veces y a `commands()` **cero** |
| **X2** | C15: `readback_bytes` no cuenta readbacks, cuenta llamadas a `alive_reading_gpu`. Un readback real por frame deja el criterio en verde | `src/engine/render/particles.py:547` (contador) / `tests/test_particulas.py:119` (la puerta) | El estadístico se incrementa en UN sitio, dentro del método que hace la lectura: sólo puede detectar su propio camino. Se ve sin mutar nada: el `_frame()` del banco llama a `target.read()` en los 60 frames y el contador sigue a 0. No hay defecto vivo — es una puerta ciega a una regresión futura | Mutación de 3 líneas (`read_buffer` de los 16 B de ARGS en `ParticleFeature.extract`): **`pytest tests/test_particulas.py --hardware` → 8 passed, `readback_bytes=0`**. Coste (100.000 partículas, 240 frames tras 60 de calentamiento), **3 pares A/B interleavados**: hoy 2.0256/2.0593/1.9640 ms p50 vs mutado 3.7728/3.3215/3.3140 → **+86 %, +61 %, +69 %**. (Corrección: la base 1,69-1,72 ms del buscador no se reproduce; base propia antes de mutar 2.87/2.39/2.80 ms) |
| **F1** | La pausa no es bit-idéntica si un sistema de PRESENTATION toca el mundo: C20 pasa porque su banco eligió un sistema de sólo lectura | `src/engine/jobs/schedule.py:275`; banco en `tests/test_jugabilidad.py:346` | Defecto del aparato de medir, no del motor: `systems.py:33-36` pre-declara por escrito que «si un sistema de esos escribe en el mundo… es correcto que se note». Lo que no tiene condiciones es el enunciado de C20 | 60 frames de pausa, 4 formas de sistema PRESENTATION: sólo lee (el del banco) → bit-idéntico **True**; graba comandos y no graba nada → **True**; declara `write=` sin iterar → **True**; spawn+despawn saldo cero → **False** (generaciones 0→60, free-list 0→1). Rompedor más canónico: cámara que itera una vista de escritura, **datos idénticos True, bit-idéntico False, versiones 1→61**. Refutado el mecanismo alegado: el análisis Structural SÍ separa los dos sistemas que graban comandos —`(('sim_spawner',), ('ui_rotulos','mover'))`—. Latente al 100 %: **0 apariciones de `SystemPhase.PRESENTATION` y 0 de `records_commands=True`** en `src/`, `games/` y `benchmarks/` |
| **F4** | `ModuleScratch.field` no valida el tipo: un atributo `None` u objeto escribe un PUNTERO del proceso en la partida, y el diagnóstico al cargar manda al sitio equivocado | `src/engine/serial/scratch.py:96` | `save` devuelve éxito con dtype object; al cargar, el `ValueError` de numpy se reetiqueta en `formato.py:266` como «fichero W03 truncado en el scratch» y **el fichero está intacto**. Segundo síntoma: `restore` reconstruye con `type(actual)(...)`, el tipo del valor VIVO, no el dtype guardado | Matriz de 8 tipos: sólo `None` y un objeto arbitrario dan dtype object; **`str` NO** (dtype `<U4`, ida y vuelta real por fichero correcta: 'hola'→'XXXX'→'hola'); una lista ya falla ruidosamente en `snapshot`. Con `None`: save OK, cola del fichero `...400b7beff97f0000` (un puntero), load → `SaveError '…fichero W03 truncado en el scratch'`. Determinismo: dos `save()` del mismo estado → bytes iguales **True**. `type(actual)`: 2.5 (float64) → **2** (truncado), True (bool) → **1**, 3 (int) → **3.0** |

### Bajo

| id | título | fichero:línea | síntoma | el número (ejecutado por el refutador) |
|---|---|---|---|---|
| **N3** | `colision_resolver_mt` escribe fuera de dos arrays de pila de tamaño 64; `hilos` sólo se valida con `hilos < 1` | `src/engine/native/colision.c:241-244`; validación en `src/engine/native/colision.py:98-99` | UB real en C. El daño queda **confinado a los contadores**: las posiciones no se tocan. Ventana genuinamente silenciosa 65..128, no 65..256 | n=400, cpus=8. Hilos 1..64: candidatos=463, resueltos=392, pen=0,908195, desp=0,708634 (constante). **hilos=65 → candidatos=460, resueltos=-4545820873877094008**; 80 → 458384229924211; 128 → 4791464250569497; **256 → `OSError: access violation`** (refutado el «EXIT=0 sin una sola excepción»). Posiciones con hilos 4/65/80/128: **bit a bit idénticas, `max|delta|=0,000e+00`**. Reachability: `CollisionWorld` construye `NativeCollision` sin pasar `hilos` (defecto 4), tests parametrizan hasta 8, la máquina tiene 8 núcleos |
| **T3** | `getattr(caster,'instance_layout',BASE_LAYOUT)` es un fallback mudo y el desajuste no lo caza ni WebGPU ni el banco | `src/engine/render/shadow.py:286` (y duplicado en `src/engine/picking/feature.py:208`) | El fallback está **muerto, no armado**: los 4 sitios de construcción pasan siempre un `InstancedMeshFeature`, que tiene la property. Es hueco de cobertura y de robustez, no fallo vivo. `vertex.py` afirma que el desajuste pasa «a ser imposible de construir»: no lo es | Suite con `layout = BASE_LAYOUT` forzado en los dos ficheros: **953 tests, 0 fallos**. Oclusor girado 90° sobre Y, escala (1,0.5,0.25), luz a 45°: borde analítico x=2.7500, sano x=2.7475 (err -0.0025), con `BASE_LAYOUT` x=2.9951 (err +0.2451) → **39,6 px** contra una puerta C6 de 1 px. Casters reales sin `instance_layout`: **0 de 4** |
| **S22-4** | Masa inversa negativa: `motion.integrate` se defiende, el solver no | `src/engine/physics/collision.py:449` | `motion.py:101` documenta y filtra `w < 0`; el solver sólo comprueba `suma > 0`, así que `fi = wi/suma` sale negativo. Es un teletransporte único, **no** autopropulsión sostenida | `w=[1.0,-0.5]` → `pos_x=[-0.800000011920929, 0.20000001788139343]`, el centro del par salta de 0.3 a -0.3 (**0,6 m de la nada**); tras 20 frames sigue clavado en [-0.8, 0.2]. `w=[-1.0,1.0]` → sin separar, resueltos=3, pen_max=0.4. `masses_to_inverse` sí blinda masa negativa y NaN; **0 usos de `inv_mass` en `src/` y `games/`** |
| **H1** | `global_poses` con `levels=()` no compone con el padre: devuelve las matrices LOCALES en silencio | `src/engine/assets/skeleton.py:227` y `:264`; default en `:89` | El fallback es **código muerto**: los dos constructores del motor (`import_skeleton:433`, `read_skeleton:575`) pasan siempre `levels`. Queda una trampa en API pública (`SkeletonAsset` está en `__all__` y `levels` tiene default `()`). El arreglo correcto es BORRAR el fallback, no hacer que componga | Mutando `:227` y `:264` para que el fallback lance `RuntimeError`: **95 tests verdes con `--hardware`, cero excepciones → 0 rutas del motor lo alcanzan**. Síntoma aislado (cadena de 3 huesos, raíz girada 90° en Z): con `levels` → `[[0,0,0],[-0,10,0],[-5,10,0]]`; con `levels=()` → `[[0,0,0],[10,0,0],[0,5,0]]`, desviación **7,071069240570068**, error máx de matriz **10,0**. Secundarios confirmados: `global_poses` de 0 nodos → `IndexError`; `write_skeleton` escribe 480 B de un esqueleto no agrupado por nivel y `read_skeleton` lo rechaza con `AssetError` |
| **F3** | `GameClock.advance` con escala negativa devuelve pasos NEGATIVOS y `sim_frame` retrocede, sin publicarlo en `dropped_steps` | `src/engine/core/gametime.py:82` | `wall_dt < 0` se rechaza (`:92`) pero `scale < 0` no. Falta una validación de entrada en una API recién publicada, asimétrica con la que sí existe | escala=-1, 120 frames: pasos min/max **-1/-1**, suma -120, **`sim_frame=-90`**, `dropped_steps=0`, pasos realmente corridos **0** (congelación silenciosa). Refutada la mitad grave: `Engine.save_game` (`runtime/engine.py:373`) pasa `self.app.clock.frame_index`, que es un `FrameClock`; **`GameClock` aparece 0 veces en `runtime/engine.py`**, así que el `ValueError` de `formato.py:141` no se alcanza. Autorrefutado y confirmado: escala 1e-9 x 100.000 frames → `_acc = 1,6666666666690964e-06`, acotado |
| **X4** | La puerta del idioma tiene falsos negativos: `RAICES` es una lista a mano y toda raíz fuera de ella pasa como inglés | `tests/test_idioma.py:47` | La limitación está DECLARADA en el docstring del propio test. El trinquete que promete sujetar (que la deuda listada no crezca) funciona | Roto a propósito: `_masa_nueva = 1` en `physics/motion.py` → **`pytest tests/test_idioma.py` PASA**; `_semilla_nueva = 1` (raíz conocida) → FALLA. 35 identificadores castellanos no cazados en 19 ficheros. **Refutado el titular**: de esos 19, **15 ya están en DEUDA** — `particles.py` entre ellos (`test_idioma.py:313`, 5 entradas), igual que `skinning.py` (:329), `formato.py` (:355) y `grid.py` (:376). El conjunto que la puerta da por limpio llevando castellano es de **4 identificadores en 4 ficheros**: `native/__init__.py 'cargado'`, `physics/motion.py 'masa'`, `render/shadow.py 'arriba'`, `ui/__init__.py 'dibujar'` |

### Aportaciones de los refutadores, sin contraste independiente

Tres defectos aparecieron **mientras se refutaba otra cosa**. Tienen número
ejecutado, pero **nadie los ha refutado a ellos**: trátense como confirmados de
primera mano, no como veredicto de panel.

| id | qué | número |
|---|---|---|
| **R-a** | `PickingFeature.render` (`src/engine/picking/feature.py:363-368`) enlaza sólo los buffers 0, 1 y 2 — no usa `draw_geometry`, que enlaza los cinco — mientras su pipeline se construye con el layout del caster (`:208`). Con un caster que declare rotación o escala, el pase de picking **revienta en el primer frame** | `GPUValidationError: "Currently set RenderPipeline with 'picking' label requires vertex buffer 3 to be set"`, con `rot_vb` y `scale_vb` existiendo. Es el defecto contrario al que describía T3, y más grave |
| **R-b** | El guardián de C5 (Fase 7/8), `test_pares_resueltos_no_cuenta_lo_que_no_separa`, usa `_mundo(n)` sin `nativo=False`: corre el camino en C y **nunca ejecuta la línea de Python que fue escrito para vigilar** | Reintroducido el defecto original (`resueltos += len(ci)`): los **107 tests de `test_physics`+`test_motion`+`test_native` siguen VERDES**; con `nativo=False` el mismo assert da 958800 y falla. El aparato de medir de C5 está muerto desde que existe el camino nativo |
| **R-c** | El «114,2x / 0,694 ms» del commit `9c7cec8` **no lo produce ningún banco del repo**: `s23_raycast.py` importa `raycast` y `raycast_brute_force`, nunca `raycast_many`; la tabla vive sólo en los docstrings (`s23:27`, `s27:29`) | Mismo escenario del banco (MUNDO=60, CELDA=2, n=5.000, 1.000 rayos), 3 corridas: C p50 **0,4044 / 0,4241 / 1,0645 ms**; Python p50 32,17 / 40,04 / 46,23 ms; cociente **79,6x / 94,4x / 43,4x**. Ni el absoluto (0,694) ni el cociente (114,2) caen en la dispersión |

## 3. Los refutados

Uno solo cayó entero, pero **13 de 28 necesitaron matiz** y en cuatro el titular era
falso. El panel fue ruidoso en la descripción, no en la detección.

- **G4 — `_validate_indirect` no valida el contenido del buffer indirecto** (REFUTADO
  del todo). Tres razones ejecutadas. (a) La función cumple exactamente lo que su
  docstring promete: sin flag INDIRECT, offset 6, offset -4 y bloque de 16 B fuera de
  buffer → `RhiValidationError` en los 4 casos; offset válido → no lanza. La frase «un
  millón de instancias por un offset mal puesto» está acotada al OFFSET. (b) Validar
  el contenido en CPU exige leer un buffer que escribe la GPU con `atomicAdd`, o sea
  el readback que C15 prohíbe (`readback_bytes = 0` **es** el criterio). (c) La misma
  carga por la **API directa** cuesta lo mismo y tampoco valida: 20 M de instancias →
  156,8 ms directo vs 143,8 ms indirecto. No es un agujero de `draw_indirect`: es lo
  que tarda una iGPU. Los 4.000 M / TDR eran extrapolación declarada.
- **T4, «una instancia con escala negativa desaparece de la escena y del picking»** —
  titular falso: con `cube_mesh()` del propio motor, escala (-1,1,1) dibuja **1764 px,
  los mismos que (1,1,1)**, y el picking devuelve `pick_id=1` con 1764 texeles. Sólo
  desaparece la losa de una cara, que es el único caso que el buscador midió. La regla
  «número impar de ejes negativos» tampoco describe lo medido: (-1,-1,1) tiene
  determinante +1 y aun así da 0 px en la losa. Sobrevive sólo la mitad del `abs()`
  (→ **NRM-1**).
- **F1, «el modelo Structural no cubre la mutación estructural»** — refutado: el
  análisis SÍ separa en etapas distintas los dos sistemas que graban comandos.
- **F2, «dos mundos, un registro» y «el 21/400 de C23 sigue abierto»** — el registro es
  global **a propósito** y está escrito en `scratch.py:54-56`; y por el camino real de
  `games.colonia.gameplay` el hueco no es alcanzable (declarados y ausentes = `()`).
  Lo que sí es alcanzable es el camino W01/W02, y ese es **SCR-1**.
- **F3, «`sim_frame` viaja en la partida y revienta `save()`»** — falso a nivel de
  cableado: `Engine.save_game` pasa un `FrameClock`, no un `GameClock`.
- **X4, «`particles.py`, un fichero que la puerta da por limpio»** — falso: está en
  DEUDA con 5 entradas.
- **X1, «dilatar la caja reduce 19→3, no lo cierra»** — artefacto del parche del
  buscador (dilató el test de losas dejando el rango de índices del DDA sin dilatar).
  Dilatando al construir: 0/3000 en los tres radios. Pero cuidado, el refutador de
  criterios lo matiza al revés: inflar **sólo** el recorte de losas arregla las
  semillas 13 y 15 y **no** la 1, porque ese rayo nace dentro de la caja y el recorte
  ni se ejecuta. **Hay que inflar la caja al construir, no parchear `:145-158`.**
- **Autorrefutados por los propios buscadores, con número**: el anillo
  `ceil(r_max/cell)` **es suficiente** (0/4000 discrepancias en 5 configuraciones);
  `np.divide(..., where=mov)` **no** deja memoria sin inicializar (`np.zeros_like`
  precede a la división); `instance_count` **no** puede desbordar el buffer `vivas`
  (máximo medido 4.113 con capacidad 4.113 y emisión 1e9/s); el orden
  reiniciar/simular aguanta 300 frames con 0 desviaciones; la divergencia
  float32/float64 en rayos tangentes existe sólo dentro de `|desplazamiento| <=
  1,25e-6` (76/500 en la tangente exacta, **0/500** a 1,25e-3); la recarga en caliente
  con dos tipos **sí** recarga los dos; `global_poses_many` contra `global_poses` con
  esqueleto asimétrico: sin hallazgo; 30 semillas x 220 pasos de fuzz del ECS:
  **0 fallos** sobre 5 invariantes; `nearest.c` contra numpy en 9 escenas adversas:
  **0 discrepancias**.

## 4. Hipótesis sin ejecutar

**No cuentan como hallazgos.** Se listan para que nadie las lea como cobertura.

1. **`/arch:AVX2` y la rama «existe pero no carga»** (`engine/native/__init__.py`). La
   hipótesis es que en una CPU sin AVX2 el `.dll` carga bien con `ctypes.CDLL` y muere
   con instrucción ilegal, no con `OSError`, así que la rama de fallback no lo
   cubriría. **No hay máquina para demostrarlo.**
2. **`scripts/build_native.py` no se ejecutó**: ni el hash reproducible de dos
   construcciones ni los flags están verificados por el panel.
3. **Sombra de un objeto en espejo**: el pase de sombra usa `cull=NONE`, luego el
   objeto invisible seguiría proyectando. **No medido.**
4. **Extrapolación del coste de re-cocinado de H2 a un asset grande**: el refutador
   midió 1,415 / 1,025 / 0,838 ms sobre los glb disponibles y **declara que no
   extrapola**.
5. **Colisión de dos `Prefab` distintos con el mismo `name` en una `Scene`**
   (`Scene.load` los concatena bajo la misma clave aunque tengan firmas distintas):
   visto leyendo, **no ejecutado**.
6. **`penetracion_residual` ciego al NaN en una escena limpia**: el experimento no
   discriminó (la escena publicaba 385 pares sobre tolerancia por causas legítimas).

## 5. Lo que se recortó

Agrupado por dimensión. Nada de esto está auditado.

**Nativo.** `build_native.py` y toda la cadena de compilación. `colision.c` leído
entero pero ejercitado sólo por el eje multihilo y el envoltorio: la equivalencia
numérica numpy↔C del kernel de colisión a varias escalas se dio por cubierta por C3 y
no se reprodujo. Rendimiento del multihilo bajo contención real y estado térmico (la
máquina tenía varios agentes corriendo la suite en paralelo): los 0,465/10,137 ms de
N4 son cocientes de la misma corrida, **no absolutos comparables con el banco**.
`src/engine/spatial/grid.py` más allá de lo que tocan los kernels (`rebuild` y la
clave combinada, fuera). Nota metodológica: la suite sin `.dll` (736 pasan / 217 skip)
muestra que **sólo 20 tests de 953 ejercitan de verdad el Nivel C**.

**Transform.** No se comparó contra un worktree real en `46198d1`: revertir el shader
en memoria a la forma de la Fase 10 aísla el subsistema 21 (**0 de 3.686.400 valores
distintos, diff máx 0,000e+00** — la afirmación de «bit a bit idéntico» se sostiene
para ese subsistema) pero no dice nada de los otros 18. `_grow` no copia
`rot_vb`/`scale_vb`: se montó el caso multi-tabla (4 entidades, 2 arquetipos, sin
hallazgo) pero **no se forzó un crecimiento a mitad de vida** con entidades ya
dibujadas. Ancho de banda de los dos streams nuevos y los 781,2 KB/frame a 20.000 del
diseño: sin verificar. De `picking/feature.py`, el anillo de 16 ranuras, `resolve`,
`_rangos` y el redimensionado: sin tocar. `skinning.py` y `particles.py` como
consumidores del layout de instancia: sin mirar.

**Física.** `integrate` con `dt` patológico: **medido pero no elevado** por falta de
un llamante que lo produzca — `dt=-1/60` integra hacia atrás sin quejarse
(`pos_y=-0.00136`, `vel_y=+0.1634`), `dt=NaN` deja pos y vel enteros en NaN, `dt=inf`
deja `vel_y=-inf` y `pos=NaN`; ninguno lanza. `w=0` con velocidad atraviesa cualquier
cosa (600 m/s a `dt=1/60` = 10,00 m por paso contra un diámetro de contacto de 1,0 m):
declarado intencional en el docstring, pero **sin guarda ni contador**. Kernel nativo
de colisión y su reparto 50/50: sin mirar.

**Assets.** Nada con GPU: `render/skinning.py` sólo leído, el camino 23b y el bump de
layout sin medir. Ningún coste medido: ni `global_poses_many` contra los 21,4 ms
declarados, ni `Table.clear()` conservando capacidad, ni **RSS en ciclos de
`Scene.load`** (C17 se comprobó sólo por invariantes, no por memoria). Del servidor:
contrapresión de `_recook` con la cola llena, `dependents_of` con dos tipos, y el
renombrado/movimiento de un fuente 1:N. No se corrió la suite completa ni
`scripts/check.ps1`.

**GPU.** Mezcla/blend en `_wgpu.py`: ni un solo caso de `BlendMode` más allá de que
ADDITIVE dibuja; el ALPHA con partículas sin ordenar (artefacto que el propio módulo
declara) **sin medir**. Todo `tests/test_backbuffer.py` y el camino de lectura del
backbuffer (393 líneas nuevas). `draw_indexed_indirect` y el bloque de 20 B, incluido
el caso inverso que `_validate_indirect` sí deja pasar reinterpretando `first_index`
como `first_vertex`. El banco de C16 y su puerta de presupuesto a 50.000 partículas.
`dispatch_indirect`.

**Runtime.** `phases` bajo el **ejecutor PARALELO**: todo F1 está medido con
`SequentialExecutor`, y la interacción con `executor.prepare(self._stages)` —que
recibe las etapas SIN filtrar y no se vuelve a llamar— queda sin comprobar. Recarga en
caliente de verdad (`importlib.reload` + `system_targets`/`non_reloadable`): sólo
leída. W03 con la colonia real de 400 agentes: todos los reproductores usaron mundos
de 4-8 entidades. `checksum()` por dentro: se mide que cambia, no de dónde viene.

**Criterios.** **C2** (`benchmarks/s22_extraccion_transform.py`) sin reejecutar — es el
único criterio que mide el transform y el diseño declara que C1 no lo ve. **C10, C13,
C14, C17, C18, C21 y C22 sin mutar**: leídos sus tests, ninguna mutación aplicada.
`s25_presupuesto_gpu` (C16), `s26_picking_asincrono` (C22) y `s27_barrido_escala` (M1)
sin reejecutar: los 0,6094 ms del presupuesto, el 6,1 % vs 1,6 % del picking, los «2,0
frames de latencia», los «188 del sRGB» y toda la tabla del barrido (0,767 → 3,998 ms)
siguen **sin verificar**. C12 y el 11,6x de la animación sin reejecutar, pese a que
`test_motion.py:13` admite por escrito que el integrador «se desvía de la misma
magnitud que su propio sabotaje, con el signo cambiado». Y un hilo abierto sin número
de impacto: `GameClock` y el parámetro `phases=` de `Schedule.run` **no los llama nadie
en producción** (0 usos fuera del módulo y de `engine/core/__init__.py`); el bucle real
sigue en `engine.py:470` sin pausa y con el contador de PARED, así que C20 se verifica
entero sobre un arnés que el test construye a mano.

**Contaminación del entorno, declarada.** Durante la sesión del auditor de criterios,
`src/engine/render/transform.py` estuvo mutado por otro agente del panel. Sus corridas
con `--hardware` fueron sólo de `test_particulas.py` (que no depende de ese shader),
pero **la suite base sin hardware se corrió con ese fichero mutado**. Al cierre, todos
los agentes reportan `git status --short` limpio.

## 6. Qué hacer, priorizado

### Crítico

1. **T1 — picking asíncrono.** Dar a cada una de las 16 ranuras su **propio buffer
   uniforme** (hoy `self._pick.uniform` es uno solo y está en los 16 bind groups,
   `feature.py:284`) y escribir el punto en el uniforme de la ranura antes de su
   dispatch. Borrar el comentario de `feature.py:487-492`, que afirma lo contrario de
   lo que hace el código. Y añadir al banco S26 la comprobación de **identificadores**,
   no sólo de tickets.

### Alto

2. **RAY-1 — caja del raycast.** Inflar la caja **al construir la rejilla**
   (`ceil(r_max/cell)*cell`), no parchear el recorte de losas: inflar sólo
   `raycast.py:145-158` deja vivo el caso del rayo que nace dentro de la caja. El
   mismo cambio hay que llevarlo al `break` del DDA (`:232`, `:238`) y al espejo en
   `ray.c:103-120`. Y **C11 debe correr con varias semillas** o con la escena
   muro-pegado-al-borde: hoy la comprobación C↔Python es ciega por construcción y la
   fuerza bruta es el único oráculo.
3. **N2 — `pos` no contiguo.** Borrar la copia de `collision.py:323-325` y dejar que
   suba el `ValueError` de `NativeCollision.resolver`, que ya está escrito y dice
   justo esto. Test: `step` sobre una vista `(n,4)[:, :3]` con `nativo=True` debe
   lanzar o mover lo mismo que `nativo=False`.
4. **G3 — emisión de partículas.** Acumulador de resto en `particles.py:499`. Test con
   30/s a 60 fps (hoy emite 0) y con 1000/s (hoy pierde el 4 %); el 600/s del banco no
   puede quedarse como único caso.
5. **SCR-1 — `restore_all`.** Dos parches, no uno: (a) comparación simétrica en
   `scratch.py:171` (`set(_REGISTRY) - set(data)`), y (b) `formato.py:271` debe llamar
   a `restore_all` **también** cuando no hay piezas, para que una partida W01/W02
   contra un registro no vacío sea un error explícito y no un silencio. Decidir por
   escrito qué debe pasar con W01/W02: hoy la compatibilidad anunciada produce estado
   rancio.

### Medio (una línea cada uno)

- **R-a** — `PickingFeature.render` debe enlazar los cinco vertex buffers (usar
  `draw_geometry`) o construir su pipeline con `BASE_LAYOUT`; hoy revienta con
  cualquier caster que declare rotación o escala.
- **N4** — mover el incremento de `visited` dentro del doble bucle del anillo, o
  renombrar el contador y corregir el contrato de `raycast.py:65`; añadir al banco
  `s23_raycast.py` un caso de radios heterogéneos.
- **T2** — test con normal diagonal Y escala no uniforme a la vez; la mutación
  `n/safe → n*safe` tiene que fallar.
- **G1** — o se implementa la inversa traspuesta en el WGSL y en `skin_cpu`, o se
  emite el aviso que el docstring promete (`_log` existe y no se usa) y se añade a
  C14 un caso con escala; hoy el oráculo aprueba dos resultados igualmente falsos.
- **NRM-1** — `sign(escala)*max(abs(escala),1e-6)` en `transform.py:162`; y decidir
  aparte si el espejo se soporta (hace falta voltear el front-face, no basta la
  normal).
- **S22-3** — pasar `inv_mass` a `_resolver_estaticos` y anular `acc` donde `w<=0` (3
  líneas); un test que llame a `step` con `inv_mass` **y** `radio_estatico` a la vez.
- **S22-2 / R-b** — `resueltos += int(mov.sum())` en `collision.py:428`, **y** arreglar
  el guardián: `test_pares_resueltos_no_cuenta_lo_que_no_separa` debe parametrizar
  `nativo=False` además de `True`, o no vigila nada.
- **H2** — `AssetRecord` necesita `cooked` y `content_hash` **por kind**; `_prune_cooked`
  debe considerar vivos todos los cocinados del registro. Test con **dos sesiones**
  (`AssetServer(tmp_path)` nuevo), no una.
- **H3** — o se cocinan clips y piel (`_SUFIJO_COCINADO` + `write_skeleton`/`read_skeleton`),
  o se declara la deuda por escrito y se registra el descarte; hoy es 100 % silencioso
  y el mensaje del commit `0ecf3e7` dice lo contrario de lo que ocurre.
- **H4** — `clear()` debe avanzar la generación de las entidades **reservadas**, no
  sólo de las vivas; test que cruce `commands()` con `Scene.load`.
- **X2** — contar el readback en `read_buffer` de la RHI, no en `alive_reading_gpu`;
  hoy el contador mide llamadas a un método.
- **F1** — enunciar C20 con su condición, o hacer que la pausa filtre también los
  comandos diferidos; y añadir al banco un sistema PRESENTATION que toque el mundo.
- **F4** — validar el dtype en `field()` (rechazar `object`) y reconstruir en `restore`
  con el **dtype guardado**, no con `type(actual)`.

### Bajo

`N3` (cota real en `hilos`, `por_hilo[]` dimensionado o en heap) · `T3` (borrar el
`getattr` con default, o cubrirlo) · `S22-4` (guarda `w >= 0` simétrica con
`motion.py:101`) · `H1` (borrar el fallback `levels or (...)`, y `global_poses` de 0
nodos no debe lanzar `IndexError`) · `F3` (rechazar `scale < 0`, simétrico con
`wall_dt < 0`) · `X4` (añadir las 4 raíces que faltan: `cargado`, `masa`, `arriba`,
`dibujar`) · `R-c` (corregir o retirar el «114,2x / 0,694 ms» de los docstrings de
`s23`/`s27` y del commit `9c7cec8`: ningún banco lo produce).


---

## 7. Contraste del director (no del panel)

Reejecutado por mí sobre la máquina **ociosa**, después de que el panel terminara.
El árbol quedó limpio (`git status`: solo este fichero) y la suite entera pasa:
**953 tests, CI local con hardware en verde**.

**T1 confirmado, y es mío.** Reproducido tal cual, con el slice a 256×128 y seis
frames de calentamiento:

```
orden ((0,0),(108,56)): bloqueante {0, 4}  asíncrono {4, 4}   MAL 1/2
orden ((108,56),(0,0)): bloqueante {4, 0}  asíncrono {0, 0}   MAL 1/2
```

Las dos consultas devuelven la respuesta del **último** punto, en los dos órdenes.
Es un defecto del subsistema 30 que introduje al lanzar varias por frame para
arreglar la latencia de 121,5 frames — arreglé una cosa y rompí otra, y ningún
test lo cogió porque `test_backbuffer.py` compara **tickets** y no identificadores.

**R-c matizado, y la mitad que importa sigue siendo mía.** El refutador midió
79,6×/94,4×/43,4× y concluyó que ni el absoluto ni el cociente caen en la
dispersión. Esa medición está contaminada y el propio informe lo declara en §5:
la máquina tenía varios agentes corriendo la suite en paralelo. Con la máquina
ociosa, tres corridas:

| corrida | C | Python | cociente |
|---|---|---|---|
| 1 | 0,7724 ms | 84,94 ms | 110,0× |
| 2 | 0,6282 ms | 76,33 ms | 121,5× |
| 3 | 1,1699 ms | 91,04 ms | 77,8× |

El 114,2× y los 0,694 ms **sí caen** en esa dispersión: el número no era falso.
Lo que era falso es la forma de publicarlo — **una sola corrida, sin banda, y
desde un script que borré**. Ningún banco del repositorio lo reproduce, que es
exactamente la lección de la Fase 9 («un número sin su configuración es tan
irreproducible como uno sin banda») repetida por tercera vez. El arreglo no es
cambiar el número: es que `s23_raycast.py` mida `raycast_many` y publique la
dispersión.

**Sobre las tres aportaciones sin contraste (R-a, R-b, R-c).** Se aceptan como lo
que dice el informe —confirmadas de primera mano, no veredicto de panel—. R-b es
la más incómoda de las tres: el guardián de un criterio de la Fase 7 lleva muerto
desde que existe el camino nativo, y eso no lo introdujo esta fase; lo destapó.
