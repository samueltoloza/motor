# Informe de Fase 5b — Mallas desde asset, entrada y deuda

**Fecha:** 2026-07-31 · **Estado:** implementación cerrada; **falta la revisión adversarial**
Máquina de referencia: i7-1065G7 + Iris Plus, Windows 10, CPython 3.14.6.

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
| 3. Recarga de malla p50 ≤ 1 s sobre ≥15 muestras | ✅ **p50 331,3 ms · p90 512,3 · rango 219,9–542,3** (15 muestras, 13,7 MiB) |
| 4. `poll()` p99 ≤ 0,5 ms con todos los assets vigilados | ⚠️ **p50 0,0269 ms**, pero entre **0 y 3 de 200** sondeos superan 0,5 ms según la corrida (máximo observado 0,75 ms) |
| 5. `input_ms` medido como delta sobre `events_ms` | ✅ **6,6 µs p50** de consolidación, el **0,44 %** de la partida «resto» |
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
ediciones de *una* textura. Ahora se poda todo lo no referenciado.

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

**Número de plataforma que queda declarado:** `os.stat` cuesta **53,7 µs de
mediana en Windows** (p99 90,2, max 246,3), un orden de magnitud más que en
Linux. Cualquier vigilante por sondeo de ficheros es inviable en el hilo del
frame en esta plataforma.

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
crean una vez. Coste final: **6,6 µs p50** (p99 14,8, max 30,4).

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

## 7. Pendiente para cerrar la fase

**La revisión adversarial (paso 4 del proceso) no se ha ejecutado.** Requiere
orquestación multiagente, que es de invocación explícita. Hasta que se haga, esta
fase no está cerrada según [CLAUDE.md](../CLAUDE.md).
