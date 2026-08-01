# Informe de Fase 5b — Mallas desde asset, entrada y deuda

**Fecha:** 2026-07-31 · **Estado:** cerrada (revisión adversarial incluida)
Máquina de referencia: i7-1065G7 + Iris Plus, Windows 10, CPython 3.14.6.
Todos los números de este informe se re-midieron **con las correcciones de la
revisión ya aplicadas**. Deriva térmica no controlada: máquina pasiva, corridas
seguidas; los rangos publicados llevan ese ruido dentro.

## 1. Lo que cierra esta fase

Hasta 5a el pipeline de assets terminaba en memoria: se podía cargar un `.glb`
en 0,3 ms y **no se podía ver**. Aquí se cierra el circuito, y además se cobra
la deuda que el panel declaró bloqueante.

Entregado: la feature de render consume un `AssetHandle` con recarga y aserción
de forma; varias mallas distintas agrupadas por arquetipo; entrada de teclado y
ratón con cámara libre; y cuatro correcciones al sistema de assets de 5a.

## 2. El invariante estaba mal enunciado

Llevaba cuatro fases escribiendo que el eje del motor es «una sola llamada de
dibujo». Es falso y el enunciado era peligroso: llevaba a fusionar mallas o a
abandonar el eje en cuanto la escena tuviera dos modelos.

El invariante real es **`draws` de orden O(assets), no O(entidades)**. Un cambio
de malla completo cuesta 6,581 µs medidos, o sea que caben 227 mallas en el
presupuesto de render de 1,5 ms.

La demo lo enseña: **`draws = 2` para 48 instancias** repartidas en dos grupos
de 24. Cada grupo tiene su propio stream de instancias, que es lo que permite un
draw por malla sin `first_instance` —que la RHI v1 no expone—; dentro de cada
grupo se sigue emitiendo un solo draw para todas las tablas.

Lo que **no** se hizo, con número: meter la malla como columna del ECS. Agrupar
10⁵ instancias por malla cuesta 1,205 ms con 8 mallas (80 % del presupuesto) y
8,147 ms con 128 (543 %). Se agrupa por **tags**, que ya están en la firma del
arquetipo desde la enmienda de ADR-0004.

## 3. Criterios de salida

| Criterio | Resultado |
|---|---|
| 1. Un `.glb` real en pantalla, verificado por píxeles | ✅ el test comprueba que el quad pinta **dentro de su silueta** y que fuera sigue el clear: verifica geometría, no que «algo» apareciera |
| 2. Dos mallas con `draws ≤ nº de mallas` | ✅ **2 draws, 2 mallas**, `instances_by_group == (1, 1)` — si el tag no filtrara, ambos grupos verían las dos entidades |
| 3. Recarga de malla p50 ≤ 1 s sobre ≥15 muestras | ✅ **p50 281,8 ms · p90 361,3 · rango 234,0–434,8** (15 muestras, 13,7 MiB) |
| 4. `poll()` p99 ≤ 0,5 ms con todos los assets vigilados | ⚠️ **p50 0,0231 ms**, pero entre **0 y 3 de 200** sondeos superan 0,5 ms según la corrida (máximo observado 0,75 ms) |
| 5. `input_ms` **p99** medido con el instrumento que el criterio nombra | ✅ **p99 192–242 µs · p50 34–44 µs** (3 corridas, ventana real, modo DEV) |
| 6. Actualizar sobre un `.motor/cooked` preexistente | ✅ **0 de 3 arranques en FAILED** tras subir la versión del cocinador (antes: 3 de 3, permanente) |

El criterio 3 se midió con **15 muestras y no 3**. El arnés de 5a usaba n=3, que
la Constitución §4.3 no admite: sin dispersión no hay medición. Con n=3 no
existía ni p90 ni rango que publicar.

## 4. La deuda de 5a, cobrada

El panel la declaró bloqueante y tenía razón: los tres primeros fallos podían
corromper el trabajo del usuario.

**La caché cocinada se envenenaba sola.** La clave llevaba solo el hash del
*fuente*, así que al subir `MESH_VERSION` el `.glb` no cambiaba, no se
re-cocinaba y `read_mesh` rechazaba: **3 de 3 arranques en FAILED**, permanente,
sin que la poda lo borrase ni sirviera borrar la base de datos. Ahora la versión
del cocinador va en la clave — y subí `MESH_VERSION` a 2 en el mismo commit *a
propósito*, como primera prueba real de que el arreglo funciona.

**Un cocinado más ancho se leía mal en silencio.** La comprobación de
truncamiento solo detecta el fichero *corto*; en la dirección contraria devolvía
vértices e índices incorrectos con un `triangle_count` plausible. El layout
viaja ahora en la cabecera.

**La poda solo miraba `*.mmesh`**, así que el cocinado de cualquier otro tipo de
asset no se podaba jamás — el panel llevó `.motor/cooked` a 134 MB con cinco
ediciones de *una* textura. Ahora se poda todo lo no referenciado, y —tras la
revisión— **el cocinado obsoleto se borra al publicar su reemplazo**, no solo al
arrancar: el caso de los 134 MB era intra-sesión y mi primera corrección no lo
tocaba.

**La feature no validaba la forma de la malla.** Una de 8 floats por vértice en
el pipeline de stride 24 cubría 4.096 de 4.096 píxeles **sin excepción y sin
aviso**, solo con un color distinto. El layout estaba escondido en un
`stride=24` escrito a mano; ahora `VERTEX_FLOATS` es explícito y se valida en el
camino de **subida**, no solo al arrancar, porque un asset recargado puede
cambiar de forma entre versiones.

### El vigilante: tres intentos y un número de plataforma

`poll()` era lineal en el número de assets vigilados: 0,115 ms por asset, y
`_check_changes()` corría **fuera** del `budget_ms`. Con 8 assets ya se rompían
los 0,5 ms en la mediana. Es la causa de los 15/200 sondeos fuera de presupuesto
que quedaron declarados en el informe de 5a.

1. **Meterlo dentro del presupuesto no bastó**: acotado por el plazo, el
   vigilante lo consumía *entero* cada frame — 200/200 sondeos en el límite. Un
   presupuesto es un techo para el trabajo necesario, no un objetivo que llenar.
2. **Con una ración del 25 %** bajó a 14/200, pero el p99 seguía fuera.
3. El desglose por fases mostró que el vigilante **era** el p99 (1,08 de 1,13 ms),
   que el GC no tenía nada que ver, que un `os.stat` suelto nunca pasa de
   246 µs, y que el barrido solo visitaba 1–3 assets por sondeo pero costaba
   0,15 ms por un `stat` de 0,054 — el resto era coste fijo de llamada y
   recuperación del GIL tras la syscall.

La respuesta correcta no era afinar la ración sino **sacar el barrido entero del
hilo del frame**, que es lo que el diseño de 5a ya mandaba y yo cumplí a medias:
moví el hash y dejé el `stat`. Resultado con 32 assets vigilados: **p50 0,2194 →
0,0148 ms**, y el coste dejó de crecer con el número de assets.

**Número de plataforma que queda declarado**, corregido tras la revisión:
`os.stat` en Windows cuesta **37,6–40,4 µs de mediana** con una cola larguísima
—**p99 187–232 µs, max 249–366**— sobre 6 rondas × 500 muestras en proceso
limpio. Es un orden de magnitud más que en Linux. Cualquier vigilante por sondeo
de ficheros es inviable en el hilo del frame en esta plataforma, y la corrección
del p99 refuerza esa conclusión en vez de debilitarla.

El test que fija el invariante **no mide tiempo**: cuenta `os.stat` por hilo y
exige cero en el principal. Una medición temporal en CI habría sido inestable;
ésta captura la propiedad real.

## 5. Entrada: la justificación del diseño estaba equivocada

Escribí que el sondeo contradice Constitución §5 por coste. **Falso, medido:**
sondear 100 teclas cuesta **128,85 µs** con ventana real — cabe de sobra en la
partida «resto». Lo que condena el sondeo es que es **incorrecto**:

- Una pulsación que empieza y acaba en el mismo frame deja `get_key` a cero, así
  que `just_pressed` es *inimplementable* sondeando.
- `STICKY_KEYS` lo arregla pero es *consume-on-read*: con dos sistemas leyendo la
  misma tecla, uno se queda sin ella.
- glfw no ofrece sondeo alguno para scroll ni texto.

**Y me pasó lo mismo escribiendo el test**: mi primera implementación derivaba
los flancos restando el frame anterior, así que perdía entera la pulsación que
empieza y acaba dentro del mismo frame — exactamente el fallo que acababa de
declarar inaceptable. Los flancos se guardan ahora aparte del estado físico.

También me autocorregí un incumplimiento de §5: la docstring afirmaba «no asigna
nada» y `np.frombuffer` construía **seis ndarray por frame**. Las vistas se
crean una vez.

Coste del cuerpo de `update()` aislado: **6,6 µs p50, p99 28,7–63,1, max
31,1–159,0** sobre 5 corridas limpias. Es útil para atribuir coste, **no** para
cerrar el criterio 5 — para eso vale `input_ms`, arriba.

Sobre el tope de eventos, con el número que faltaba: el `if` del cupo vive
**dentro** del callback, o sea después del trampolín de ctypes, que es el 89 %
del coste. Descartar un evento solo ahorra **0,314 µs de 4,68 (el 6,7 %)**, y el
coste del frame sigue creciendo con los eventos del SO aunque el tope esté
saturado. Mi docstring prometía que «una ráfaga anómala no puede convertirse en
un pico de frame» y eso era **falso**. Lo que el tope acota de verdad es el
trabajo de escritura en los búferes de flanco — y solo es defendible mantenerlo
ahora que el estado físico ya no depende de él.

Deuda de plataforma que queda por escrito: `glfw.set_*_callback(win, None)` **no
desregistra** en pyGLFW 2.10.2 — instala un trampolín que envuelve el entero 0 y
el siguiente evento lanza `TypeError: 'int' object is not callable` dentro de
`poll_events`. Revienta justo al recargar en caliente la capa que registró los
callbacks. Se deja un callback inerte, y hay test de regresión.

## 6. Deuda declarada

- **`poll()` sigue rozando el presupuesto**: entre 0 y 3 de 200 sondeos superan
  0,5 ms según la corrida. La causa restante es contención de GIL con el
  IOThread, no trabajo del hilo del frame.
- El **coste por evento del benchmark S8 mide el cuerpo Python del callback**, no
  el evento completo: el arnés invoca `_on_key` directamente y salta el trampolín
  de ctypes, que el panel midió 18,6× más caro.
- **`Engine(headless=True)` sigue sin admitir features**, así que el trabajo de
  render es inobservable en headless. El criterio de CPU no puede medirse ahí, y
  por eso se reescribió. Sigue siendo un instrumento ciego pendiente de arreglar.
- La demo corre en **modo DEV con el GC cíclico activo** (se publica en el JSON,
  como manda la enmienda de la Fase 4): el hot reload exige DEV.
- Color estable por entidad: sigue siendo decorativo por slot.
- `.venv-t` corre 3.14.3, prohibida por Constitución §3.

## 7. Revisión adversarial

Seis lentes, cada hallazgo verificado por un refutador que ejecuta código con
sesgo por defecto a refutar. **33 verificados: 27 confirmados, 6 refutados**;
tras fundir duplicados, **22 defectos distintos**. Todos corregidos, todos con
su reproductor convertido en test.

El titular fue duro y justo: **el hot reload —el titular de esta fase— tenía
cuatro formas independientes de morir o de publicar dato equivocado, y ninguna
lanzaba una excepción.** Las cuatro se disparan justo en una sesión de editor
real; ninguna en la demo, que es lo único que yo había probado.

### Lo grave

| Hallazgo | Qué pasaba |
|---|---|
| **Un `submit` rechazado mataba el vigilante para siempre** | La bandera «barrido en vuelo» se ponía a `True` ignorando el booleano de `submit`; de un trabajo no encolado no llega resultado, así que la bandera no bajaba nunca. Un rechazo transitorio de un tick, y el hot reload dejaba de funcionar el resto del proceso. Cero excepciones, cero logs |
| **Un RELEASE descartado dejaba la tecla pulsada para siempre** | El cupo se comprobaba **antes** de escribir el estado físico, y nada reconcilia ese búfer con el teclado del SO. El personaje sigue corriendo indefinidamente. `TestTopeDeEventos` solo llenaba el cupo con PRESS —la dirección inocua— y por eso pasaba con el fallo dentro |
| **Dos guardados seguidos publicaban la malla anterior con la versión mayor** | `_on_watch_result` reenvía sin la guarda que `load()` sí tiene, el IOThread ejecuta con varios workers y el handle publicaba por orden de **terminación**. Falsificaba textualmente el comentario que decía «el consumidor jamás ve una versión nueva con un dato viejo» |
| **Un fichero bloqueado cegaba el vigilante para *todos* los assets** | El hash estaba fuera del `try`, así que el lock que muchos exportadores ponen mientras escriben abortaba el barrido entero: 24 barridos muertos seguidos y un asset sano quedándose con la malla vieja |
| **Renombrar un asset desconectaba su hot reload en silencio** | `_watch_paths` se congelaba en `watch()`; la base de datos soporta el renombrado pero el barrido seguía haciendo `stat` sobre la ruta muerta |
| **`.motor/cooked` crecía sin techo dentro de la sesión** | La poda solo corría en `start()`: 4,8 MB por guardado, 43,6 MB tras ocho ediciones de un asset. Y el docstring que lo justificaba era falso en la mitad que importa — los cocinados **huérfanos** sí se pueden borrar en caliente en Windows; el vigente no |
| **`MeshGroup(mesh=None)` atravesaba todo sin dibujar jamás** | Sin excepción y sin un solo registro ni en DEBUG, y con varios grupos el instrumento **mentía**: `draws = 1` con un grupo entero mudo. El caso realista es pasar `handle.get()` justo tras `load()`, cuando devuelve `None` por diseño |
| **Una malla degenerada mataba el motor de forma permanente** | `Engine.step` no envuelve `extract` en `try/except`, y la versión solo se consumía al final, así que el fallo se repetía en cada frame siguiente. Ahora se trata como *no dibujable* y se consume la versión |
| **`FlyCamera` con pitch ±90° daba una matriz de NaN** | El acotado vivía solo dentro de `update()`. El NaN llegaba al buffer de uniforms: pantalla en negro con `draws=1` y el motor creyendo que había dibujado. Causa raíz: `look_at` reconstruía la dirección restando dos float32 casi iguales |
| **`Engine.close()` no era «seguro tras excepción»** pese a afirmarlo | Ni un solo `try` en el método. Una feature que reventaba al cerrar dejaba vivos el dispositivo wgpu, la ventana, los callbacks y la `Application` en STARTED — y enmascaraba la excepción original |
| **Dos recargas dentro de la cuarentena filtraban el `Schedule` original** | Sus hilos sobrevivían a `engine.close()`. Cada par de guardados rápidos deja un pool más |
| **`_prune_cooked` abortaba `start()`** con dos procesos sobre el mismo proyecto (regresión que introduje en esta misma fase al cambiar `glob` por `iterdir`) |

Más `EngineContext` ganando un campo en medio de un dataclass posicional (la
firma vieja **seguía construyendo**, con todo desplazado), `step()` tras
`close()` mutando el mundo sin avisar, y `dropped_events` sin reiniciarse nunca.

### Las afirmaciones de este informe que eran falsas

Esto importa tanto como los defectos, y por eso está aquí y no escondido:

- **Cerré el criterio 5 con el instrumento equivocado.** Publiqué «6,6 µs p50»,
  que es el cuerpo de `update()` aislado en un banco con `gc.disable()` y
  ventana falsa. El criterio nombra `input_ms`, y el diseño pide el **p99**, no
  el p50. Medido de verdad: **p99 192–242 µs**.
- **Publiqué un p99 y un max de una sola corrida, sin dispersión.** Los 14,8 y
  30,4 µs de `update()` no se reproducen: sobre 5 corridas limpias el p99 va de
  28,7 a 63,1 y el max de 31,1 a 159,0.
- **El p99 de `os.stat` estaba 2–2,6× por debajo de la realidad**: no es 90,2 µs
  sino **187–232**, con max de 249–366. El p50 publicado sí era conservador, y
  la conclusión que ese número sostiene sale *reforzada*.
- **«Ahora se poda todo lo no referenciado»** era cierto sobre *qué* se poda y
  falso sobre *cuándo*: el caso de 134 MB era intra-sesión y seguía ocurriendo.
- Tres cifras distintas para el mismo sondeo de 100 teclas en tres sitios
  (128,85 / 143–177 / 83–96 µs reales). No es un defecto, pero es justo la clase
  de incoherencia que hace inauditable un informe.

### Lo que la revisión NO cubrió

Para que el recorte no se lea como cobertura: nadie re-midió el criterio 3, ni
el 6, ni los números de §2 (los 6,581 µs por cambio de malla y el 1,205 ms de la
alternativa por columna, sobre los que descansa entera la decisión de agrupar
por tags). Sin tocar: fuga real de **VRAM** tras N recargas —la que más caro
sale—, sesiones largas de hot reload sostenido, scroll y texto, layouts no
QWERTY, DPI, y la concurrencia IOThread↔frame más allá de los dos casos
hallados.

Una regla que adopto de la revisión: **ninguna ronda se cierra con «los tests
pasan»**. Los 176 pasaban con los 22 defectos dentro.
