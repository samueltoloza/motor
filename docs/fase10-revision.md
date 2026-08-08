<!-- Paso 4 del proceso de fase (CLAUDE.md). Panel de 13 agentes: seis buscadores
con ángulos distintos, un refutador por ángulo con sesgo «refutado si hay duda» y
una síntesis. 2026-08-07. -->

# Revisión adversarial de la Fase 10

Seis ángulos (pases, RHI, render, picking, L2, instrumentos) produjeron 24 hallazgos que sobrevivieron a refutación con código ejecutado. Ninguno pasó intacto: el refutador tumbó la mitad grave de siete de ellos, corrigió cinco números publicados por los propios buscadores y bajó de gravedad nueve. La clase de defecto que domina no es el fallo ruidoso: es **el observable que miente sin lanzar** —recuentos de un frame anterior, punteros a una textura que ya no existe, un origen de lectura desplazado en silencio, un checksum que cambia sin que cambie el mundo— acompañada de su gemela instrumental, **el banco de pruebas que elige justo el caso en el que su propio defecto es indetectable** (cuatro veces en esta fase: x=600 sobre 1280, z iguales en el borde de la UI, arquetipo de la misma firma, y los tests de picking que calientan con dos steps).

## Hallazgos confirmados, por gravedad

### CRÍTICO

**1. `PickingFeature.extract` usa los recuentos de instancias del frame ANTERIOR**
`src/engine/picking/feature.py:275` · `src/engine/render/instanced.py:898` · `src/engine/runtime/engine.py` (bucle de extract por orden de registro)
Número ejecutado: frame del spawn a 256×256 (65.536 texeles): `_rangos=[(0,4),(4,4)]` contra `instances_by_group` real `(8,4)`; 5.304 píxeles con identificador ambiguo compartido por dos cubos, de los cuales **2.652 (4,05 % del búfer) resuelven a una entidad existente pero equivocada**. Mapa id→(resuelta, real, px): 5→(4,8,1300), 6→(5,9,1352), 7→(6,10,1352), 8→(7,11,1300). Frame anterior y siguiente: 0 píxeles mal.
Síntoma: el usuario hace clic sobre un cubo el frame en que aparecen entidades nuevas y selecciona **otro cubo, vivo y plausible**. No hay excepción, ni log, ni contador que suba. Es exactamente la invariante que el docstring de `extract()` dice imponer.
Corrección: calcular los identificadores base dentro del pase de picking a partir de los recuentos vigentes en `render()`, o forzar que picking se extraiga después de la malla (orden explícito de dependencia, no orden de registro).

### ALTO

**2. El primer frame el pase de identificadores no dibuja nada**
`src/engine/render/instanced.py:941` (`drawable_groups()` filtra por `g.instances` truthy) · `src/engine/picking/feature.py:15-17`
Número ejecutado: tras el PRIMER `engine.step(1/60, tick=True)`: `picking.draws=0`, `picking._rangos=[]`, **0 texeles no vacíos de 65.536**, con `instances_by_group=(4,4)` reales y 3 draws emitidos en el frame. Frame estable posterior: 5.202 texeles no vacíos.
Síntoma: durante el primer frame `pick()` devuelve `None` para cualquier píxel sobre una escena llena de objetos. Ceguera total de un frame. Ningún test lo ve porque todos calientan con 2+ steps.
Corrección: la misma que [1] — es su subcaso extremo; con los recuentos vigentes el filtro deja de vaciarse.

**3. `read_texture_region` devuelve píxeles de otra columna cerca del borde derecho**
`src/engine/rhi/_wgpu.py:1330-1340` · contrato en `src/engine/rhi/api.py:424`
Número ejecutado: `(tex_w=1280, x=1279, w=1)` → origen 1216, ancho 64; `(1280,1240,1)` → 1216; `(1370,1369,1)` → 1306; `(100,50,10)` → origen 36, ancho 64. Con datos `arange+1000` eso devuelve 6056 donde debía 6119, y 6056 donde debía 6080. Llamantes en todo el repo: 2, ambos en `tests/test_compute.py`.
Síntoma: pides el píxel de la columna 1279 y `leido[0]` es el de la 1216, sin aviso. La rama de realineado desplaza el origen pasado a `read_texture` pero no se lo dice al llamante.
Corrección: devolver el origen realineado junto con los datos, o reindexar internamente para que `leido[0]` sea siempre el píxel pedido.

**4. `executed_passes` conserva el frame anterior cuando `begin_frame()` devuelve `None`**
`src/engine/runtime/engine.py:432` y `:523` · contrato en `src/engine/rhi/_wgpu.py:1157-1166`
Número ejecutado: frame 1 → `executed=(('scene',1))`, abiertos `['scene']`. Frame 2 (begin_frame None) → 0 pases abiertos, `draws=0`, y `executed_passes` **sigue siendo** `(('scene',1))`, con el criterio C0 `executed==declared` dando `True`.
Síntoma: con la ventana minimizada el motor no dibuja nada y el único observable que distingue el plan de lo ocurrido afirma que se ejecutó el plan completo. C0 pasa sobre un frame que no existió.
Corrección: resetear `_executed_passes` a `()` al entrar en `step()`, antes del `if frame is None`.
Recorte declarado: el camino `None` se emuló según el contrato leído; no se verificó con ventana real minimizada.

### MEDIO

**5. El test de lectura por región elige el único x que hace el defecto indetectable**
`tests/test_compute.py:314` (x=600 sobre 1280) y `:331`
Número ejecutado: 2 tests tocan `read_texture_region`; **0 de 2 entran en la rama de realineado** (verificado: `(1280,600,1)` → origen 600, sin corrección). El aserto compara solo `leido[0]` y `len>=64`; nunca que el origen sea el pedido.
Síntoma: el defecto [3] pasa el banco entero en verde. Cero cobertura de la única lógica no trivial de la función.
Corrección: parametrizar el test con x cerca del borde (1279) y asertar el origen efectivo, no solo el valor.

**6. `read_buffer(size=0)` devuelve el buffer entero en vez de cero bytes**
`src/engine/rhi/_wgpu.py:1294` (la guarda solo rechaza `size < 0`) · `wgpu/backends/wgpu_native/_api.py:3919`
Número ejecutado: `if not size: data_length = buffer.size - buffer_offset`. Con un buffer de 16 uint32 (64 B), `read_buffer(size=0)` da `data_length=64` y `len(mv)=64`, no 0.
Síntoma: un tamaño calculado que sale 0 devuelve datos viejos plausibles sin lanzar nada.
Corrección: rechazar `size == 0` en la guarda, o traducirlo explícitamente a un `memoryview` vacío.
Marcado como HIPÓTESIS y no contado: que `offset=1`/`offset=size` lancen `ValueError` de wgpu en vez de `RhiValidationError`.

**7. `AccumulateFeature` no tiene `resize()`**
`src/engine/render/raymarch/acumulador.py:221` (bind groups construidos una sola vez en `build()`) · `src/engine/runtime/engine.py:255` · contraejemplo bueno en `src/engine/render/post.py:309`
Número ejecutado: `'resize' in AccumulateFeature.__dict__` = `False`. Tras `ray.resize(1920,1080)`: fuente = `Tex#4 960x540`, `acc.destinos = [(640,360),(640,360)]`, y la textura dentro del bind group sigue siendo `Tex#1 640x360` — la vieja.
Síntoma: redimensionas la ventana con acumulación activa y la imagen se congela. La textura vieja sigue viva por refcount, así que no salta ninguna validación, y `reiniciar()` no la arregla.
Corrección: implementar `resize()` que recree destinos y rehaga los dos bind groups, como hace `TonemapFeature`.

**8. `RaymarchBlit` congela el ping-pong del acumulador**
`src/engine/render/fullscreen.py:233` (guarda el `OffscreenTarget` concreto) · `games/gargantua/cine.py:284`
Número ejecutado: el blit queda bindeado a `destinos[0]` permanentemente (identidad `True` antes y después de `resync()`). RMSE(mostrado vs vigente)/media: n=1 105,886 %; n=3 14,293 %; n=5 7,806 %; n=17 2,115 %; n=65 0,542 %; pares 0,000 %.
Síntoma: la previsualización en ventana parpadea entre la muestra n y la n−1, con hasta 14 % de desviación con n bajo. Sin error ni excepción.
Refutado de este mismo hallazgo: la "pantalla negra permanente" NO es alcanzable — con `mpp=1` no existe `AccumulateFeature`, y el PNG entregable sale de `acumulador.target`, que es correcto. Escrituras reales sobre 200 frames: mpp=2 `{1:100,0:100}`, mpp=3 `{1:133,0:67}`; en ningún caso `destinos[0]` queda a 0.
Corrección: que `RaymarchBlit` consulte `self._source.target` en cada `build`/render en vez de capturarlo una vez.

**9. `SumReduction` con un workgroup que no es potencia de dos pierde sumandos en silencio**
`src/engine/compute/kernels.py:61-69` (`paso = {workgroup}u / 2u`, división entera)
Número ejecutado: N=2¹⁶+17 float32 (semilla 7), esperado 32903,5890, tolerancia 1e-5: w=64 → 32903,5890 (err 0,000000, OK); w=32 → OK; **w=96 → 21977,2261 (err rel 0,332072)**; w=48 → 21977,2261; w=100 → 21060,8072 (err 0,359924).
Síntoma: la suma sale un tercio corta, el dispatch es válido, el kernel no lanza y el número es plausible. El docstring "log2(64) = 6 pasos" documenta una invariante que el código no impone.
Corrección: validar potencia de dos en el constructor, o generar el bucle de reducción con el `next_pow2` real.
Matiz: ningún llamante del repo pasa un `workgroup` distinto del valor por omisión; latente.

**10. `AudioRing` desgarra bloques: la copia queda fuera del candado en push Y en pop**
`src/engine/audio/mixer.py:136` (push) y `:152` (pop)
Número ejecutado: bucle apretado, prof=8/bloque=256, 3×3 s: 4/79.053 (0,0051 %), 1/88.436 (0,0011 %), 4/81.196 (0,0049 %); valores mezclados N y N+8, la firma exacta de la vuelta del anillo. Amplificado (prof=2/bloque=8192), 4×3 s: 0,233 / 0,181 / 0,235 / 0,272 %. **Patrón de uso real (productor 60 Hz, consumidor 48 kHz), 3×5 s: 0/938 en las tres, 0,000 %, underruns=0.**
Corrección del número: el 0,007–0,011 % reclamado NO se reproduce; el real es 3–10× menor y con dispersión de factor 4,6 entre corridas, no 1,6. Portátil pasivo, corridas consecutivas sin enfriar.
Síntoma: un bloque de audio contiene muestras de dos escrituras distintas — chasquido. En el régimen real de la Fase 10 la tasa medida es **cero**.
Corrección: meter la copia dentro del candado; cuesta microsegundos y el hilo del frame no es tiempo real.

**11. `Ui.hit` y `Ui.hit_many` discrepan cuando las coordenadas son `np.float64`**
`src/engine/ui/widgets.py:151` (`np.asarray(..., dtype=np.float32)`)
Número ejecutado: 11.955/20.000 discrepancias (**59,77 %**) con `np.float64`; 0/20.000 (0,00 %) con `float` de Python. NumPy 2.5.1, sin GPU. Mínimo: widget x=0,1 → `hit(np.float64(0.1), np.float64(0.5))` = −1 (NADA), `hit_many([[0.1,0.5]])` = `[0]`, `hit(0.1)` = 0.
Corrección del número: el 50,19 % afirmado depende del banco; el orden de magnitud es correcto, el valor exacto no se reproduce.
Síntoma: el mismo clic acierta o falla según por qué API entre. El docstring vende `hit_many` como la misma resolución en lote y no lo es; el banco pasa `float` de Python, el único tipo con el que ambas rutas coinciden.
Corrección: castear también el escalar de `hit` a float32 antes de comparar.

**12. `load()` acepta un mundo con arquetipos creados-y-vaciados y produce un mundo que NO es el guardado**
`src/engine/serial/formato.py:142` (`any(t.count for t in world._tables.values())`) · `World.snapshot()` en `src/engine/ecs/world.py`
Número ejecutado: origen `9f2158d0c0f678e0` (1 tabla) vs destino `06ea98c03ed4775b` (2 tablas), distintos; `load()` no lanza; `stats()` del destino: `entities=10, archetypes=2, empty_tables=1`. Control con arquetipo vaciado de la MISMA firma: ambos convergen en `9f2158d0c0f678e0` — que es exactamente el caso que cubre `tests/test_serial.py`, o sea **el banco esconde su propia mutación**.
Síntoma: cargas una partida, las 10 entidades quedan vivas y correctas, y el checksum de integridad dice que el mundo es otro. El daño es sobre el oráculo del subcriterio (a) de C5, no sobre el estado.
Corrección: filtrar por `count` en `snapshot()`, y que la guarda de `load()` exija tablas ausentes, no tablas vacías.

**13. C4 del azimut se verifica contra sí mismo (constantes compartidas)**
`src/engine/audio/panning.py:25-26` · `tests/test_audio.py:66`
Número ejecutado: mutación `AZIMUT_MAX 90.0 → 60.0` → `pytest tests/test_audio.py -q -p no:randomly` da **15 passed, 0 fallos**, pese a que a 60° la ley pasa de L=0,2588/R=0,9659 a L=0,0000/R=1,0000. Contra-mutación de la escala interna de `_normalizar` → **3 failed**.
Síntoma: se puede cambiar el dominio declarado del panorama y todo el banco sigue verde.
Refutado de este mismo hallazgo: el punto ciego es SOLO el par de constantes del dominio (decisión declarada en ADR-0007), no la ley — un error de escala en el código sí se caza.
Corrección: fijar los valores esperados como literales en el test, sin importar las constantes del módulo.
Mutaciones revertidas y verificadas con `git diff` vacío.

**14. La guarda del intervalo semiabierto de la UI no guarda: el banco (z iguales) esconde la mutación**
`src/engine/ui/widgets.py:110`
Número ejecutado: mutación `(x < self._x+self._ancho)` → `(x <= ...)`: `pytest tests/test_ui.py -q -p no:randomly` da **9 passed, 2 skipped**. Con z iguales (el banco actual) el clic en x=10.0 da `'der'` con código sano y con mutante; con z distinto (izq z=9,0, der z=0,0) da `'der'` sano y `'izq'` mutante.
Síntoma: el código de producción es correcto, pero una regresión en el borde exacto entre dos widgets pegados no la coge nadie.
Corrección: dar z distinto a los widgets del test de bordes.
Mutación revertida y verificada.

### BAJO

**15. La guarda de labels duplicados de `compose_sequence` solo compara PRE-SCENE contra PRE-SCENE**
`src/engine/render/passes.py:190-193` · guarda que revienta en `src/engine/rhi/_wgpu.py:426-429`
Número ejecutado: `compose` acepta las firmas `(('scene',0),('scene',1))`; al reventar: abiertos `['scene']`, cerrados `['scene']` — **0 pases sin `end()`, NO 1 como afirmaba el reclamante**; `finish()=False`, `executed_passes=()`.
Síntoma: una feature PRE_SCENE de clase `Scene` pasa el compose y explota con `RhiValidationError` en el primer frame. Ruidoso, imposible de no ver.
Corrección: sembrar el conjunto `seen` con `{scene_label, post_label}` — una línea.

**16. Un clic fuera de la textura de identificadores devuelve el objeto del borde en vez de VACÍO**
`src/engine/compute/kernels.py:232-234` (`apuntar` solo recorta a ≥0) y `:164` (`min(params.x, dims.x-1u)`)
Número ejecutado: 256×256, cámara ortográfica desplazada para que un cubo toque la columna 255. `pick_id(255,128)` → id=4, encontrados=9, entidad 3. `pick_id(256,128)`, `pick_id(756,128)` y `pick_id(1000000,128)` devuelven **los tres exactamente lo mismo**. Camino alternativo: `read_ids()[128,255]=4` y `read_ids()[128,256]` lanza `IndexError`.
Síntoma: la API no puede distinguir "clic fuera de la ventana" de "clic sobre el objeto del borde", y los dos caminos que C2 compara discrepan justo ahí.
Corrección: validar el rango en `apuntar` y devolver VACÍO fuera de la textura.

**17. `LightSet` acepta `capacity < MAX_LIGHTS` pero el WGSL declara un array de tamaño fijo**
`src/engine/light/lights.py:97` y `:184-194` · `src/engine/render/instanced.py:584` y comentario en `:855`
Número ejecutado: `wgsl_lighting()` emite `array<vec4f, 34u>` = **544 B fijos**; `LightSet(capacity=c).nbytes` = [64, 96, 160, 288, 544] para c=[1,2,4,8,16]. Déficits: 480 B (88,2 % del array sin respaldo), 448, 384, 256, 0. Único capacity coherente: 16. Ocurrencias de `InstancedMeshFeature` con capacity<16 en el repo: **0**.
Síntoma: la guarda del constructor promete el rango [1,16] del que solo el 16 sirve.
Corrección: derivar `MAX_LIGHTS` del WGSL de la instancia, o fijar el rango del constructor a {16}.
HIPÓTESIS no ejecutada: que wgpu rechace ruidosamente el bind group (haría falta GPU).

**18. Un widget con `z=NaN` se lleva todos los clics**
`src/engine/ui/widgets.py:48` (`__post_init__` valida ancho y alto, no z)
Número ejecutado: 2 órdenes de registro probados, **2/2 devuelven el widget z=NaN** en vez del z=5,0; `hit_many` da `[1]` y `[0]` respectivamente, coincidiendo con `hit`. No lanza.
Síntoma: ni el z declarado ni el orden de registro deciden nada — lo contrario de lo que promete el docstring de `hit`.
Corrección: validar `isfinite(z)` en `__post_init__`.
Matiz: ningún camino del motor produce ese NaN; el reproductor lo construye a mano.

**19. Una sola voz con azimut NaN anula la mezcla entera y ningún contador sube**
`src/engine/audio/panning.py` (`ganancias`, `np.clip` no acota NaN) · `src/engine/audio/mixer.py` (`Voice.__init__`, `Mixer.mezclar`)
Número ejecutado: con 9 voces buenas y 1 con azimut NaN, **512/512 muestras NaN (100 %)**; `voces_activas=10`; `push=True`; `pop=True` con 512 NaN; `underruns=0`. `ganancias(nan)=(nan, nan)`.
Síntoma: silencio (o ruido) absoluto sin que ningún contador lo delate. Una voz se lleva a las otras nueve por el `+=` sobre el búfer compartido.
Corrección: validar finitud de azimut y ganancia en `Voice.__init__`.
Matiz: el NaN hay que inyectarlo; la ruta alegada (normalizar un vector de longitud cero) no está demostrada.

**20. C2 dice ≥500 clics y solo 80 tocan una entidad**
`tests/test_picking.py`
Número ejecutado (GPU, Intel Iris Plus, corrida breve, driver desactualizado en el arranque): la escena cubre **42.436 de 262.144 píxeles = 16,19 %**; con `default_rng(11)` salen exactamente **512 comprobados = 432 fondo + 80 sobre entidad + 0 ambiguos**.
Síntoma: el criterio se lee como 512 comprobaciones de identidad y son 80.
Refutado en parte: los 432 clics de fondo no son vacíos —comprueban que `resolve()` devuelve `None`, que es donde caería un identificador fantasma— y la aserción literal es `comprobados >= 500`. Es una sobre-lectura del criterio publicado.
Corrección: acotar aparte el número de clics que caen sobre entidad.

**21. El «< 10⁻¹²°» de C4 es el camino analítico, no el búfer**
`tests/test_audio.py:29`
Número ejecutado (37 puntos del barrido, sin GPU): peor error por el búfer, `azimut_de_bloque(_bloque_de(az))` = **4,058458984e-06°**; camino analítico `azimut_de_ganancias(ganancias(θ))` = 1,4210854715e-14°.
Síntoma: la tabla publica ocho órdenes de magnitud menos de error del que tiene el camino que el criterio dice medir. Defecto de documentación: la puerta es 1° y el margen real son cinco órdenes.
Corrección: publicar 4,06e-06° y decir de qué camino sale.

**22. El control nulo publicado de C1 no se reproduce**
`tests/test_compute.py` (cabecera)
Número ejecutado: `_control_nulo(_datos())` tres veces sin GPU → `(1,6080649410920667e-07, 1,830078125)` idéntico en las tres, determinista, semilla 7, sin dispersión que publicar. La cabecera publica **2,381e-07 = 2,74 eps: un 32 % por encima**.
Síntoma: un número de la cabecera que no sale al ejecutarlo. El argumento del criterio (tolerancia 1e-5 > 10× el control) se sostiene igual.
Corrección: actualizar el número publicado.

**23. Dos tests sin GPU marcados `gpu+window`: el CI por defecto se los salta**
`tests/test_raymarch.py`, `tests/test_ui.py` (marcado a nivel de clase)
Número ejecutado: `jitter_halton(0..64)` da 64 puntos únicos en [−0,5, 0,5] con cuadrantes `[[16,16],[17,15]]` (mín 15 ≥ 12); `TestDibujo::test_se_dibuja_en_orden_de_z_creciente` pasa contra `_OverlayFalso`. Ambos pasan sin adaptador. `pytest tests/test_ui.py tests/test_raymarch.py -q` muestra los skips (`ss...sssssssssss`).
Síntoma: cobertura que existe y no corre. Efecto colateral de agrupar por clase, no decisión declarada.
Corrección: bajar el marcado de la clase al método.

## Lo que el refutador tumbó

**La pantalla negra permanente del raymarcher.** El mecanismo del blit congelado es real, pero el síntoma catastrófico no es alcanzable: `cine.py:284` fija `acumular = muestras_por_posicion > 1`, así que con mpp=1 —el único caso donde `reiniciar()` cae cada frame— no existe `AccumulateFeature` y el blit lee `raymarch.target` directo. El «200/200 frames negros» solo sale forzando `reiniciar()` por frame CON acumulador, combinación que el juego no construye. Enseña que un mecanismo correcto no basta: hay que exhibir el llamante.

**«El picking selecciona otra entidad en 63 columnas» por `read_texture_region`.** Falso. `grep` sobre src, tests y games: cero llamantes en el motor; `picking/feature.py:325` usa `read_texture` sobre la textura entera. El defecto es real y silencioso, pero está latente en una API pública de L0, no activo en el juego.

**«C4 del azimut no verifica la ley».** La versión fuerte cae con una contra-mutación: cambiar la escala dentro de `_normalizar` rompe 3 tests, porque el decodificador no pasa por `_normalizar`. El punto ciego es solo el par de constantes del dominio —decisión declarada en ADR-0007—, no la ley. Enseña que la mutación que confirma un hallazgo no mide su alcance; hace falta la contra-mutación.

**«El desgarro del anillo de audio es crítico».** El régimen que produce desgarros (productor en bucle apretado) no es el contrato del subsistema. Con el patrón que documenta el propio módulo y el ADR-0007 —productor a 60 Hz, consumidor a ritmo de dispositivo— la tasa medida en 3×5 s es **cero de 2.814 bloques**, underruns 0. Sigue mereciendo arreglo, pero no por urgencia.

**«El label duplicado deja un pase sin `end()`».** Ejecutado: 0 pases sin `end()`. El pase PRE ya se cerró antes de que el paso SCENE choque contra la guarda. Lo que queda es el frame sin `finish()`, que es el mismo mecanismo del hallazgo [4], no uno nuevo.

**Cuatro sospechas de RHI que se cayeron al ejecutarlas.** (a) Una textura R32_UINT de 40×8 devuelve `[1 2 3 4]` correctos y exit 0: wgpu-py 0.31 gestiona la copia desalineada. (b) El internado de `BindGroupLayout` SÍ distingue STORAGE_BUFFER_RO de RW (`==` False, hash distinto). (c) `dispatch(0)` y negativo sí lanzan `RhiValidationError`. (d) Los timestamps de compute entran en el mismo pozo que los de render: 17 pases dan `passes=17`, `timestamp_overflow=1`, 16 etiquetas resueltas; correcto.

**Tres del ángulo de render.** `LightSet.clear()` deja filas por encima de `count` intactas pero el WGSL solo indexa `i < light_count()`: no explotable. El ShadowMap 1×1 por omisión no se muestrea (`if (shadow.enabled < 0.5) return 1.0` antes del `textureSampleCompare`). `needs_manual_encode` cubre correctamente todos los formatos que pueden ser destino de presentación real.

**Serial contra truncado: sano, y se dice para que el silencio no se lea como cobertura ausente.** Barridos los 399 truncados posibles por la cola de un fichero de 1.327 B: 63 dan `struct.error`, 336 dan `ValueError`, **0 de 399 cargan en silencio**. Único pero, cosmético: ninguno lanza `SaveError`, que es lo que el módulo documenta como su error de carga.

## Lo que NO se miró

- **GPU: casi nada.** Cuatro de los seis ángulos ejecutaron **cero** con GPU real o `--hardware`; usaron dobles en CPU del `GraphicsContext`. Solo picking (dos corridas <30 s) e instrumentos (una sesión de ~10 s a 512×512) tocaron la iGPU. Deliberado: Intel Iris Plus compartida con otros agentes en paralelo.
- **Ningún tiempo propio publicado, salvo el anillo de audio.** Todo lo demás son recuentos deterministas, así que no hay dispersión que publicar y el throttling del portátil pasivo no afecta a ningún número de este informe. Los reproductores de audio corrieron consecutivos sin enfriar, y ahí sí se publica la dispersión (factor 4,6 entre corridas).
- **Los números de GPU de los docstrings quedan SIN reproducir**: los 1,8401/3,3878 ms de C1, los 0,0868/0,0220 ms de C2, el 0,0594 % de C8, el 0,0950 % de C10, el radio 2,5968 r_s de C9 y los 7,03/4,01/1,36/0,43 % de la acumulación. Solo se verificaron números de CPU.
- **`tests/test_shadow.py`, `tests/test_pbr.py` y `tests/test_slice_completo.py`**: leídos por encima, sin campaña de mutación ni reproductor. Es el hueco más grande, y `test_pbr` es justo donde el panel de diseño ya dijo que «PBR no tiene luces».
- **La campaña de mutación fue de 3 mutantes** (intervalo de UI, snapshot sin recorte, AZIMUT_MAX), no exhaustiva. El de snapshot lo cazaron 3 tests: ese instrumento está bien.
- **`resize()` de `shadow.py`, `pbr.py` y `raymarch/`**: sin auditar. Solo se miró el del acumulador.
- **`SounddeviceDevice`** sin tocar (no arrancar PortAudio en paralelo). Queda sin verificar el orden de apagado real: `stop()` cierra el flujo pero `self._consumidos` lo incrementa el hilo de PortAudio sin candado — HIPÓTESIS, no ejecutada.
- **`src/engine/ui/feature.py`** (el emisor de quads) sin revisar: solo se miró `widgets.py`. Si el defecto del float64 tiene un gemelo en la conversión de coordenadas de pantalla, no se ha visto.
- **El cuarto subcriterio conductual de C5** (cargar y simular ≥100 frames contra simular ≥100 frames) NO se ejecutó. Es el más caro y el que el propio panel identificó como el que atrapa el scratch de módulo. Que no se mirara no significa que esté bien.
- **`read_texture_region` con `height>1`, `mip_levels>1` o `array_layers>1`**: sin probar. Tampoco RGBA32_FLOAT ni SAMPLER_NON_FILTERING contra GPU.
- **HIPÓTESIS declaradas y no contadas como hallazgo**: que `close()` fugue `scene_target`/`depth` (`engine.py:709-724` nunca los desliga); que `PickingFeature.resize()` antes de `build()` sea `AttributeError` (`picking/feature.py:210-215` con `_pick=None`); que `pick_id` con un frame del Engine ya abierto borre el render en curso con solo un warning (`_wgpu.py:1155-1162`); que encadenar un acumulador sobre otro congele el ping-pong igual que [8]; que las dos «puertas» de coste de `test_compute.py:301` y `test_picking.py:398` no puedan fallar por construcción; que `tests/test_raymarch.py:394` diga «1280×720, referencia 256 spp» cuando `_render` corre a 640×360 con referencia de 64 spp.
- **Dato suelto que se deja al panel, no elevado a hallazgo por estar documentado como decisión**: `ganancias(180°)` y `ganancias(360°)` devuelven ambas `(6,1e-17, 1,0)` — una fuente detrás y una fuente al frente suenan idénticas y ambas al lado equivocado. `Voice` no valida el dominio.
- **Ningún fichero del repositorio fue modificado.** Las tres mutaciones temporales se aplicaron sobre una copia de `src` en `C:\Users\PCP53\AppData\Local\Temp\claude\scratch-revision\repo` con `PYTHONPATH` apuntando allí (verificado imprimiendo `engine.ui.widgets.__file__`); las dos que sí tocaron el árbol real están revertidas y verificadas con `git diff` vacío.

## Qué hacer antes de cerrar la fase

1. **Arreglar el orden de los recuentos de picking** (hallazgos 1 y 2). Es el único crítico, es corrupción silenciosa con entidad plausible y equivocada, y arregla dos hallazgos de una. Añadir un test que mire el PRIMER step, sin calentamiento.
2. **Resetear `_executed_passes` al entrar en `step()`** (hallazgo 4). Una línea, y devuelve la validez al observable con que se juzga C0 — que ahora mismo puede dar verde sobre un frame que no ocurrió.
3. **Corregir `read_texture_region` y su test** (hallazgos 3 y 5) y **rechazar `read_buffer(size=0)`** (6). Son la API pública de L0; están latentes hoy, activos en cuanto alguien los use.
4. **Dar `resize()` a `AccumulateFeature` y desacoplar `RaymarchBlit`** (7 y 8), y de paso auditar los `resize()` de `shadow.py`, `pbr.py` y `raymarch/`, que nadie miró.
5. **Meter la copia de `AudioRing` dentro del candado** (10) y **validar finitud** en `Voice` y en `Widget` (18, 19). Todo barato, todo cierra guardas que no guardan.
6. **Arreglar los cuatro bancos que esconden su propia mutación**: x cerca del borde en `test_compute` (5), z distinto en `test_ui` (14), literales en vez de constantes importadas en `test_audio` (13), filtro por `count` en `snapshot()` (12).
7. **Ejecutar el cuarto subcriterio de C5** (cargar y simular ≥100 frames contra simular ≥100). Es el que se recortó y el que el panel señaló como el que atrapa el scratch de módulo. La fase no debería cerrar sin él.
8. **Pasar la campaña de mutación por `test_shadow`, `test_pbr` y `test_slice_completo`**, los tres que quedaron sin auditar — con prioridad en `test_pbr`, donde el panel de diseño ya avisó de que «PBR no tiene luces».
9. **Reproducir o retirar los números de GPU publicados en docstrings** (C1, C2, C8, C9, C10 y los porcentajes de acumulación). Cuatro números de CPU ya se han caído al ejecutarlos (21, 22 y los dos corregidos en 10 y 11); no hay razón para suponer que los de GPU aguantan.
10. **Bajar de la clase al método los marcados `gpu+window`** de los dos tests que no necesitan adaptador (23), para que el CI por defecto los corra.
11. Los de gravedad baja y latentes —`compose_sequence` (15), `pick_id` fuera de rango (16), `LightSet.capacity` (17), potencia de dos en `SumReduction` (9)— pueden ir a deuda declarada en el informe de fase, siempre que se declaren: los cuatro son guardas que documentan invariantes que el código no impone.

---

## Estado de las correcciones (2026-08-07, tras la revisión)

| # | Hallazgo | Estado |
|---|---|---|
| 1 | Picking usa los recuentos del frame anterior | **ARREGLADO** |
| 2 | Ceguera del primer frame | **ARREGLADO** (mismo origen) |
| 3 | `read_texture_region` devuelve otra columna | **ARREGLADO** |
| 4 | `executed_passes` sobrevive a un frame que no ocurrió | **ARREGLADO** |
| 5–23 | El resto | **ARREGLADOS** (2026-08-08, ver abajo) |

## Cierre de los 19 restantes (2026-08-08, antes de abrir la Fase 11)

| # | Hallazgo | Cómo se cerró |
|---|---|---|
| 5 | El banco de lectura por región elegía el único `x` alineado | Parametrizado sobre seis `x`, con los del borde |
| 6 | `read_buffer(size=0)` devolvía el buffer entero | Cero es cero: `memoryview` vacío, con test |
| 7 | `AccumulateFeature` sin `resize()` | Implementado; recrea destinos y los dos bind groups, y reinicia |
| 8 | `RaymarchBlit` congelaba el ping-pong | Sigue `source.target` por identidad, **en `render()`** |
| 9 | `SumReduction` perdía sumandos con workgroup no potencia de dos | Validado en el constructor |
| 10 | `AudioRing` copiaba fuera del candado | Copia dentro, en `push` y en `pop` |
| 11 | `hit` y `hit_many` discrepaban en `np.float64` | `hit` castea a float32, como el lote |
| 12 | Una tabla vacía cambiaba la huella del mundo | `snapshot()` salta las tablas con `count == 0` |
| 13 | C4 verificaba el dominio contra sus propias constantes | Literales en el banco, ±90° del ADR-0007 |
| 14 | El test de bordes de la UI usaba z iguales | z distintos: el borde exacto ya discrimina |
| 15 | `compose_sequence` no comparaba contra `scene`/`post` | El conjunto nace sembrado con los dos |
| 16 | Un clic fuera de la ventana devolvía el objeto del borde | Guarda de rango en `pick_id` → VACÍO |
| 17 | `LightSet` aceptaba capacidades sin respaldo en el WGSL | Solo `MAX_LIGHTS`; el resto se rechaza |
| 18 | Un widget con `z=NaN` se llevaba todos los clics | `isfinite(z)` en `__post_init__` |
| 19 | Una voz con azimut NaN anulaba la mezcla entera | Finitud comprobada al construir la voz |
| 20 | C2 publicaba 512 clics y 80 tocaban entidad | Los dos números se cuentan y se publican aparte |
| 21 | El «< 10⁻¹²°» de C4 era el camino analítico | Publicado 4,06 × 10⁻⁶° y de qué camino sale |
| 22 | El control nulo de C1 no se reproducía | Publicado 1,608 × 10⁻⁷ = 1,83 eps |
| 23 | Dos tests sin GPU marcados `gpu+window` | Marcado bajado al método; el jitter, a su propia clase |

Cada arreglo lleva su test, y **cuatro de ellos corrigen a la vez un banco que
escondía su mutación** (12, 13, 14 y 20): el de `test_serial` vaciaba un
arquetipo de la misma firma que otro poblado, el de `test_audio` importaba las
constantes que decía verificar, el de la UI daba z iguales a los widgets
pegados, y el de C2 sumaba en un solo contador dos criterios distintos.

Las cuatro campañas de mutación se reejecutaron tras los cambios sin
variación: **19/20** en PBR, **16/20** en sombras, **17/20** en el slice y
**7/7** en el PBR por material.

**Cómo se arregló el crítico.** La causa raíz no estaba en el picking: el `Engine`
recorre las features en orden de **registro** para extraer y en orden de **etapa**
para dibujar, así que una feature PRE-ESCENA que dependa de lo que extrae una de
ESCENA lee siempre el frame anterior. En vez de reordenar la extracción —que
volvería a romperse con la siguiente dependencia—, los identificadores base se
escriben ahora en `render()`, que ocurre después de **todas** las extracciones por
construcción del bucle del frame. El orden de registro deja de importar. Los
uniformes se dimensionan en `build()` con `InstancedMeshFeature.group_count`, que
es fijo desde el constructor; antes se creaban en `extract()` a partir de
`drawable_groups()`, que el primer frame está vacío — de ahí la ceguera.

Verificado por el ponente antes y después:

```
ANTES  frame 0: rangos []            | reales [6, 2] | ids 0    | draws 0
DESPUÉS frame 0: rangos [(0,6),(6,2)] | reales [6, 2] | ids 3990 | draws 2
```

**Los tres bancos nuevos.** `test_picking` mira ahora el **primer** step sin
calentamiento, y comprueba que los rangos declarados coinciden con lo dibujado;
`test_pases` fuerza el camino de `begin_frame() → None`; `test_compute`
parametriza la lectura por región sobre seis valores de `x`, incluidos los del
borde, en vez del único que ya caía alineado.

**Mutación ejecutada sobre los tres arreglos**, cada una revertida y verificada:
devolver los bases a `extract()` tumba 3 tests de picking; quitar el vaciado de
`_executed_passes` tumba el test nuevo de C0; devolver el bloque alineado sin
recortar tumba 3 de las 6 parametrizaciones. **590 tests con `--hardware`.**


---

## Reproducción de los números de GPU (2026-08-07)

El recorte más grande de la revisión era que **ningún número de GPU se había
reproducido**. Reproducidos los quince, con `scratchpad/reproducir_gpu.py`.
Estado térmico: portátil pasivo, corridas consecutivas después de una sesión
larga de GPU, sin enfriar entre medidas.

### Deterministas: los diez salen clavados

| Criterio | Publicado | Medido | Desviación |
|---|---|---|---|
| C10 ley 1/d² | 0,0950 % | 0,0950 % | +0,05 % |
| C10 sabotaje lineal | 894,9171 % | 894,9171 % | 0,00 % |
| C8 curva 1× | 0,0594 % | 0,0594 % | +0,04 % |
| C8 sabotaje 2× | 46,8750 % | 46,8750 % | 0,00 % |
| C8 sRGB (niveles) | 0,65 | 0,65 | +0,68 % |
| C8 doble gamma (niveles) | 73,14 | 73,14 | 0,00 % |
| C7 horno compensado | 0,5366 % | 0,5366 % | 0,00 % |
| C7 sin compensar α=1 | 69,2383 % | 69,2383 % | 0,00 % |
| C7 sin compensar α=0,05 | 0,2441 % | 0,2441 % | +0,02 % |
| C6 borde sano | −0,781 px | −0,781 px | +0,02 % |
| C6 acné | +140,515 px | +140,515 px | 0,00 % |
| C6 despegue | −80,000 px | −80,000 px | 0,00 % |
| C9 radio de sombra | 2,5968 r_s | 2,5968 r_s | 0,00 % |
| Acumulación 1/4/16/64 spp | 7,03 / 4,01 / 1,36 / 0,43 % | idénticos | ≤ 0,15 % |

### Tiempos: dos defectos de publicación, ningún defecto de código

**El coste del raymarcher estaba publicado con OTRA cámara.** Los cuatro valores
salían ~10 % bajos y **todos en el mismo sentido**, que descarta la térmica —la
térmica sube—. Medido: con la cámara del demo de la Fase 8 (D = 30, inclinación
0,055) el pase cuesta **15,79 ms**, que reproduce el 15,98 publicado dentro del
1,2 %; con la cámara del propio módulo de cine (D = 34, inclinación 0,16) cuesta
**14,64 ms**. La tabla vivía en `cine.py` diciendo «lo que la máquina da» sobre
una configuración que ese módulo no usa. Republicada con la cámara declarada:
14,69 / 25,80 / 32,68 / 58,50 ms.

**Los números de C1 se publicaron sin dispersión.** Tres corridas dan compute
p50 2,03 ms [1,63 … 2,26], CPU 3,58 ms [3,45 … 5,00] y cociente 0,45 [0,41 …
0,65]. El 0,5432 publicado **cae dentro del rango**, así que no era falso: era un
número de una sola corrida, que en esta máquina es lo mismo que no tener número
(Constitución §4.3). Republicado con su banda.

**C2 aguanta**: delta de GPU +0,024 ms [+0,022 … +0,027] contra +0,0220
publicado —tres corridas dentro de 0,005 ms—, y delta de encode +0,106 ms
[+0,060 … +0,167] contra +0,0868, con un factor 2,8 de dispersión que es de la
máquina y no del pase. Republicados con su banda.

### Lo que esto cambia

Ninguno de los quince números era **incorrecto**. Dos eran **irreproducibles**:
uno por publicarse sin la configuración que lo produce y otro por publicarse sin
banda. Es exactamente la clase de defecto que la revisión predijo al declarar el
recorte, y confirma la regla del proyecto: sin dispersión publicada no hay
medición, y un tiempo sin su configuración tampoco.


---

## Cuarto subcriterio de C5, ejecutado contra el slice real (2026-08-07)

Era el otro recorte grande. `tests/test_serial.py` ya lo comprobaba, pero con
una regla de simulación **sin estado de módulo**, así que allí converge por
construcción: no hay nada que perder. El panel escribió este subcriterio por
otra cosa, y hay que ejecutarlo donde duele.

Banco: `benchmarks/c5_conductual.py`, artefacto en `docs/fase10-c5d.json`.
400 agentes y 120 recursos del slice de la colonia, con sus seis sistemas en el
mismo orden que registra el juego. Se simulan 60 frames, se guarda, y se
comparan 120 frames más entre el mundo vivo y el cargado. **El estado ECS
cargado es idéntico al guardado** (checksum `07df05a86abe004f`, verificado antes
de simular). Determinista: tres corridas, los mismos números.

| Brazo | Agentes que divergen | Desplazamiento máx | Acciones distintas |
|---|---|---|---|
| Cargado, scratch **tal como quedó** | **21 / 400 (5,25 %)** | 5,250 | 2 |
| Cargado + **contador de frame restaurado** | **15 / 400 (3,75 %)** | 1,169 | 0 |
| Cargado + scratch **reiniciado** | **216 / 400 (54,00 %)** | 19,831 | 9 |

### VEREDICTO: C5 subcriterio (d) NO OBTENIDO sobre el slice real

Y el experimento localiza a los culpables, que son **dos y ninguno está en el
mundo**:

1. **El contador de frame del `Engine`.** `asignar_objetivos` reconstruye la
   rejilla con `ctx.frame % _RECONSTRUIR_CADA` y `decidir` trocea por turnos
   marcando con `int(ctx.frame)`. Un mundo cargado empieza en el frame 0 y
   ejecuta **otra fase del troceado** aunque el estado ECS sea idéntico.
   Restaurarlo baja la divergencia de 21 a 15 agentes: explica el **29 %**.
2. **El scratch de módulo del gameplay.** Es el resto. Y el brazo de control
   demuestra algo que no esperaba: **reiniciarlo lo empeora diez veces** —de 21
   a 216 agentes—. El scratch no es basura que convenga limpiar: es estado del
   que la simulación depende. Ni conservarlo ni borrarlo reproduce el brazo
   vivo.

### Lo que esto significa para la fase

El formato de guardado **no tiene ningún defecto**: los tres primeros
subcriterios de C5 pasan y el estado ECS viaja bit a bit. Lo que falla es la
premisa de que el mundo sea la partida, que es exactamente lo que el panel
predijo con la frase «el mundo no es la partida» y por lo que exigió un cuarto
subcriterio conductual en vez de conformarse con el checksum.

La deuda queda declarada con su magnitud, y con la parte que sí es del motor
separada de la que es del juego:

- **Del motor**: el contador de frame no viaja en el guardado. Es acotado y
  arreglable — `save`/`load` tendrían que aceptar el estado del anfitrión.
- **Del juego**: `_destinos`, `_turnos`, `_grid`, `ALMACEN` y los contadores de
  `games/colonia/gameplay.py`. El propio brazo de control lo enseña: la función
  que los limpia está **enumerada a mano**, y esa enumeración es el defecto —
  no hay forma de preguntarle al módulo qué estado tiene, así que el día que
  alguien añada una pieza y no la ponga ahí, la partida cargada se comportará
  distinto sin que nada lo diga.
