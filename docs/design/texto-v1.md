# Diseño — Fase 9: texto y overlay de métricas (`engine.text`)

**Estado:** diseño, pendiente de panel. **Sale de:** lo que el slice pide.

## 1. Por qué esta

`games/colonia` **no puede decir nada**. Se observa por el color de los cubos, y
eso está declarado como limitación desde la Fase 6. Cada número de este proyecto
—los 2,5968 r_s de la sombra, los 1.091.801 pares candidatos, los 6.075 de
recolección— se lee de un JSON **después** de la corrida. No existe forma de ver
una métrica mientras pasa.

Y eso choca con el nicho que la Constitución §1 declara: *«REPL e introspección
completa dentro del juego en ejecución»*. El hot reload existe desde la Fase 5a.
La introspección **no**, y no puede existir sin texto en pantalla.

Para el género declarado —colony sims, estrategia, roguelikes— el texto no es un
adorno: **es el género**. Un colony sim sin UI es un salvapantallas, que es
exactamente lo que el slice es hoy.

### Y lo que tensiona del motor, que es lo que la hace buena fase

Tres cosas que el motor **nunca ha probado**:

1. **Un asset generado en caliente.** Todo lo que existe pasa por el pipeline de
   cocinado de la Fase 5a. Un atlas de glifos se construye en ejecución.
2. **Contenido que cambia entero cada frame.** Hasta ahora solo se han subido a
   GPU columnas del ECS, que cambian *de valor* pero no *de tamaño ni de
   contenido*. Una cadena de texto se reescribe entera.
3. **Muchos draws pequeños**, que es exactamente donde la Constitución §4 pone el
   límite: «centenares, no decenas de miles».

## 2. El problema de verdad: no hay con qué rasterizar una fuente

**La lista blanca del Nivel A está cerrada** (Constitución §2) y contiene cuatro
entradas: `wgpu-py`, `glfw`, `numpy` y un backend de audio por fijar. **No hay
freetype, ni PIL, ni fontTools, ni nada que sepa leer un TTF.** La stdlib de
Python tampoco.

Ampliar la lista **exige enmienda constitucional**. Así que esta fase no puede
empezar por «cargamos una fuente»: tiene que decidir de dónde salen los glifos, y
esa es la decisión que puede refundarla — el equivalente al GIL de `json.loads`
de la Fase 5.

## 3. Lo que entra en v1

- **Fuente y atlas**: los glifos, su rasterización a una textura y sus métricas.
- **Batch de texto**: una cadena → geometría → **un solo draw**.
- **UI en modo inmediato mínima**: etiqueta, panel, barra. Sin retención, sin
  layout automático, sin entrada de teclado en widgets.
- **Overlay de métricas del slice**, que es el consumidor y el criterio.
- La instrumentación con su control nulo y su sabotaje, desde el primer día.

**Y como primera tarea, la línea base en máquina fría**, igual que la Fase 7
absorbió la del reloj de pared. Lleva **ocho fases pendiente**: todos los
presupuestos absolutos del proyecto están medidos en caliente, y la Constitución
§4.1 exige la mediana **con la máquina fría y el estado térmico declarado**. Es
media hora y cierra un agujero sistémico, no una fase aparte.

## 4. Las decisiones que el panel tiene que juzgar

### 4.1 ¿De dónde salen los glifos? — **la que puede matar la fase**

Cuatro caminos, y ninguno es obvio:

| camino | coste | qué renuncia |
|---|---|---|
| **(a) Atlas cocinado fuera y versionado** | cero código de rasterizado | alguien lo genera con una herramienta externa; el repo gana un binario que nadie puede regenerar |
| **(b) Fuente de mapa de bits embebida** (5×7 u 8×8 como datos) | ~50 líneas de datos | un solo tamaño y estilo; bloques al escalar |
| **(c) Fuente vectorial definida en código** + rasterizador de scanline propio en numpy | ~150 líneas de trazos + ~150 de rasterizado | solo los glifos que se dibujen a mano; no es una fuente real |
| **(d) Parser TTF + rasterizador propios**, Python puro | 300–500 líneas, subsistema | nada, pero es una fase entera por sí solo |

**Sesgo declarado: (c)**, con SDF para escalar. Es el único que **no añade
dependencia, no mete un binario opaco en el repo y escala sin verse a bloques**,
y para un HUD de dígitos y etiquetas cortas basta. Pero «basta» no es un número:
el panel tiene que medir **cuántos glifos necesita el overlay real**, cuánto
cuesta rasterizarlos y si un SDF de una fuente vectorial simple es legible a los
tamaños que el slice usa.

**(d) queda declarado como no-objetivo** salvo que el panel lo mida necesario.

### 4.2 ¿Un draw o muchos?

El objetivo es **un solo draw para todo el texto del frame**, con un atlas y un
buffer dinámico. Es lo que la Constitución §4 obliga («centenares, no decenas de
miles») y lo que hace que el criterio de llamadas sea trivialmente falsable.

La pregunta medible: ¿a partir de cuántos glifos deja de compensar reconstruir el
buffer entero cada frame? Y su alternativa —caché por cadena con invalidación—
¿compra algo, o es la caché de la Fase 6 otra vez, donde el mantenimiento del
índice costaba el 66–83 % del frame?

### 4.3 ¿Dónde vive? Y la lección de `engine.spatial`

La Fase 7 aprendió la regla: **si dos módulos de L3 necesitan la misma estructura
y ninguno es su dueño natural, la estructura es de L2**.

Aquí eso parte la fase en dos: **la fuente, el atlas y las métricas no saben nada
de GPU** —son datos, como una rejilla— así que serían **L2**. El batch, el
pipeline y el pase de dibujo tocan la RHI, así que son **L3**.

Pero la partición hay que justificarla con un segundo consumidor, no con
elegancia: el panel de la Fase 8 obligó a nombrarlo o admitir que no lo hay. Aquí
el candidato es el **cocinado**: si algún día se pre-cocina un atlas, lo hace
código sin GPU. Si eso no convence, va todo a L3.

### 4.4 ¿Modo inmediato o retenido?

**Sesgo declarado: inmediato.** El estado retenido es un subsistema (árbol,
invalidación, layout) y el slice necesita mostrar números, no gestionar ventanas.
La pregunta medible: ¿cuánto cuesta reconstruir la UI entera cada frame contra
mantenerla? Con overlay de decenas de widgets, probablemente nada; se mide.

### 4.5 ¿Cómo se mide que el texto es correcto?

Ésta es la decisión de instrumento, y la Fase 8 dejó la lección escrita con
sangre: **un verificador que comparte código con lo verificado firma su propio
certificado**. El conversor píxel→r_s se derivaba invirtiendo la fórmula del
shader y publicaba −0,0000 % por construcción.

Aquí la trampa equivalente es evidente: comparar el fotograma contra una
rasterización hecha con **el mismo rasterizador**. Eso no mide nada.

El camino que propongo, y que el panel tiene que romper o aprobar: medir el
**centroide de tinta de cada glifo** sobre el fotograma leído, y compararlo con
las posiciones de pluma que salen **de las métricas**, no del rasterizador. Son
dos cosas independientes.

## 5. Criterios de salida

Falsables en los dos sentidos. Los umbrales «(por medir)» se fijan tras el panel.

| # | Criterio | Falla si |
|---|---|---|
| **A** | **El texto que se pide es el que sale** | el centroide de tinta de algún glifo se desvía de la posición de pluma derivada **de las métricas** más de **(por medir)** px; **o** el número de manchas de tinta conexas no coincide con el número de glifos no vacíos de la cadena. **El verificador no comparte código con el rasterizador**, y se publica en qué se diferencian |
| **B** | **Un draw, no uno por glifo** | `draws` del pase de texto crece con el número de glifos. Se publica draws y llamadas RHI para 10, 100 y 1.000 glifos: **tienen que ser constantes** |
| **C** | **El coste cabe en la partida de «resto»** | el sobrecoste del overlay, medido **pareado intra-proceso ON/OFF con inversión de orden y control nulo publicado**, supera **(por medir)** ms a la carga de glifos declarada; **o** el nulo no aterriza en 1,00 ± 0,10; **o** los rangos solapan con el nulo |
| **D** | **Asignación por frame bajo techo** | el pico por frame con `reset_peak()` **dentro del bucle** cruza el techo derivado del control nulo, con el neto al lado. El enunciado va sobre el **delta**, no el absoluto: la RHI ya asigna ~881 B por pase |
| **E** | **El atlas no se regenera por frame** | `regeneraciones_de_atlas` distinto de 0 tras el calentamiento; **o** no se publica |
| **F** | **El instrumento nace con su sabotaje** | no se ejecutan y publican **tres** corrupciones, con la regla de la Fase 7 (**la que no separa por 2× en el estadístico que el criterio usa no cuenta como cazada**): **(i)** índice de glifo desplazado un slot en el atlas —el texto sigue pareciendo texto—; **(ii)** avance horizontal a cero, todos los glifos encima; **(iii)** el pase dibuja un quad vacío, o sea `draws > 0` con cero tinta. La (iii) existe porque la Fase 8 midió que **`draws > 0` no significa «se vio»** |
| **G** | **El slice lo usa y se lee** | `games/colonia` no muestra en pantalla los contadores que hoy solo salen en el JSON; **o** los muestra y no se publica el coste añadido medido ON/OFF |
| **H** | **La línea base en frío**, la deuda de ocho fases | no se publica la mediana de `sim` y de `python_total` **con la máquina fría**, con el estado térmico declarado y el procedimiento de enfriado escrito, contra las mismas cifras en caliente. **Un presupuesto absoluto medido en caliente no cumple la Constitución §4.1** |

## 6. Lo que esta fase NO hace

- **Sin ampliar la lista blanca.** Ninguna dependencia nueva. Si el panel
  concluye que hace falta, eso es una enmienda constitucional y **no** entra por
  la puerta de atrás de una fase.
- **Sin parser TTF** salvo que §4.1 lo mida necesario.
- **Sin UI retenida, sin layout automático, sin widgets con foco ni entrada de
  teclado.** Etiqueta, panel y barra.
- **Sin internacionalización.** ASCII imprimible. Sin bidi, sin shaping, sin
  combinación de marcas.
- **Sin REPL.** El texto es la condición previa; el REPL es otra fase.
- **No arregla la deuda anterior** salvo lo que el criterio H obliga.

## 7. La deuda que se cierra aquí dentro

- **La línea base en frío** (criterio H), pendiente desde la Fase 1.
- **El criterio E de la Fase 8**, que quedó *no obtenido*: contención 0,8882 con
  nulo 0,9682 y rangos solapando. Con el overlay hay un segundo consumidor de CPU
  con el que rehacer el pareado, y **si el protocolo por bloques sigue sin
  resolver, se declara que este banco no puede medirlo** en vez de publicar otro
  número que solape.

## 8. Riesgos

- **Los glifos.** §4.1 es el riesgo real y el panel existe para acotarlo *antes*
  de escribir el rasterizador. Si ninguno de los cuatro caminos convence sin
  tocar la lista blanca, la fase se replantea.
- **El criterio A se mide sobre una imagen**, y la Fase 8 demostró dos veces que
  ahí es donde se esconden los errores: el estimador descentrado medio píxel y el
  conversor circular. El verificador de texto nace con esa sospecha encima.
- **La legibilidad no es un número.** «Se lee bien» no es falsable. Por eso el
  criterio A mide posiciones y conteo de manchas, no calidad percibida — y eso
  hay que decirlo: **esta fase no demuestra que el texto sea bonito**.
- **El alcance se estira solo.** Layout, widgets, foco, i18n y REPL están a un
  paso cada uno, y §6 existe para que ese paso sea explícito.
