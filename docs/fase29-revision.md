# Fase 29 · Revisión adversarial y refutación

Tras la implementación, tres revisores ejecutaron casos independientes
en CPU. Se reprodujeron los errores antes de corregirlos y se añadieron
regresiones. Las medidas de tiempo se hicieron después, en el
[informe](fase29-informe.md).

## Ventana, tamaños y vida de recursos

Con los tamaños enteros que entrega la ventana, el primer revisor
ejecutó 10.640 cambios, con semilla 29033. Hubo 8.273 tamaños válidos,
2.367 suspensiones y 21.424 texturas liberadas exactamente una vez.
Inyectó errores de superficie, color, profundidad y enlace. Al repetir
la operación recuperó el tamaño solicitado sin enlaces obsoletos.

**Primera vista de una textura.** Se repitió el fallo de la llamada
nativa `create_view` al asignar primero la profundidad y luego el color.
Cuando la vista de profundidad fallaba, la única textura quedaba sin
liberación explícita. Cuando fallaba la vista de color, se liberaba
solo la profundidad. El constructor de la textura aún no había devuelto
un objeto al juego. La RHI libera ahora el recurso nativo en esa ruta.
Al repetir se obtuvieron una liberación de una y dos de dos.

**Tamaños por API.** Se entregó la lista de tamaño 801 × 603 y después
se sustituyeron sus componentes por 306 × 512. Se mantuvieron el dibujo
de 401 × 302 y la superficie anterior con las dimensiones publicadas
ya cambiadas. El cálculo con un `uint16` de 4096 al 50 % produjo 82
en lugar de 2048. También pasaban dimensiones fraccionarias y NaN en
el dispositivo simulado. Se normalizan los dos ejes con aritmética de
enteros Python y se conserva una tupla inmutable. La repetición produjo
306 × 512, escena de 153 × 256 y el eje correcto de 2048.

El caso de enlace del [panel](design/fase29-panel.md) se convirtió
en una prueba que observa el grupo utilizado por la llamada de dibujo.
Al fallar, tanto la fuente declarada como la enlazada mantienen el
origen anterior. Preparar otro pase comparte programa y muestreador.
Una textura 2D sencilla pasó de tres vistas de color y dos de profundidad
a una de cada tipo. Se verificó por separado la selección de un
subrecurso en texturas con varios niveles o capas.

## Entrada y cadencia

El segundo revisor probó 512 combinaciones de opciones del juego.
Se admitieron 288, se rechazaron 224 y no hubo discrepancias con
las reglas de la consola. Probó los 76 porcentajes enteros en ambos
modos de movimiento. Las 1.216 ternas de matrices, 608 suspensiones,
760 cambios físicos y 708 cambios internos coincidieron con la
referencia. Se liberaron las 1.708 texturas creadas.

**Valores equivalentes a 100.** La llamada programática a `jugar`
aceptaba 100,0, un complejo de parte imaginaria cero y dos escalares
numpy que comparan iguales a 100. En los cuatro casos se alcanzó
el constructor del pintor. Tras validar antes de elegir la ruta
directa, los cuatro produjeron `ValueError` antes de abrir la ventana.
Se registra la escala solicitada incluso si la sesión se cierra antes
de presentar su primera imagen.

## Imagen y mediciones

El tercer revisor introdujo valores inválidos en capturas y tiempos.

- Un NaN en una captura de coma flotante permitía devolver tres NaN
  sin lanzar una excepción. También se aceptaba una textura con tamaño
  distinto del publicado. Se repitieron ambos casos. Ahora se verifican
  formato, dimensiones calculadas, forma y tipo de los canales.
- Una imagen uniforme puede concordar con su propia ampliación aunque
  la escena esté vacía. Se añadió un dibujo directo independiente de
  321 × 183, con contraste comprobado, que debe coincidir byte por
  byte con la escena interna de 642 × 366 al 50 %. Se verifica además
  que moverse altere la captura y que recuperar la marca la restaure.
- Las entradas con tiempos nulos o NaN generaban cocientes inválidos.
  Repetir un único índice en cuatro muestras podía reducir el recuento
  a una de una. Se exige una secuencia continua, se contrasta el total
  esperado y se rechazan muestras duplicadas o no finitas. El signo
  menos tipográfico falló al codificar la salida en CP1252 en la
  posición 87. El resumen usa ahora el guion ASCII y prueba la salida.
- Una matriz completa de 3840 × 2160 con cuatro canales de doble
  precisión ocuparía 253,125 MiB. La referencia limita los cálculos
  en coma flotante a bandas de 64 filas. Se conservan los píxeles
  finales para comparar y calcular percentiles. Las lecturas de
  auditoría se ejecutan fuera del camino normal de juego.

## Integración con la separación entre juego y motor

El primer CI detectó un acceso a `self._replace` durante el cambio de
tamaño. El verificador de la frontera admite el estado privado declarado
por la clase y rechazó esta llamada a un método. Se extrajo la creación
y preparación de los dos destinos a `_prepare_targets`, que recibe el
contexto por parámetro y devuelve los recursos listos para publicar.
No se cambiaron las reglas ni las pruebas de separación. El conjunto
dirigido tras la corrección pasó las 86 pruebas.

## Resultado

Las [pruebas de control](../tests/test_phase29.py) y las
[pruebas de imagen](../tests/test_phase29_pixels.py) suman 48 casos.
La repetición junto con la ventana anterior, la cadencia y la RHI
dio 159 aprobaciones. Las condiciones de fallo de recursos se inyectaron
en dobles. La ventana usa D3D12 por CPU. La inspección con monitor y
mando reales se describe en la [guía para PC](fase29-pc.md).
