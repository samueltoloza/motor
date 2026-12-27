# ADR-0012 · Tamaño físico y encuadre del Valle del Arco

**Aceptada el 26 de diciembre de 2026.** Ver [diseño](../design/fase28-v1.md)
y [panel](../design/fase28-panel.md).

## Contexto

El valle usaba una ventana fija. El pintor conservaba la profundidad
y la relación de aspecto iniciales. Al habilitar el cambio de tamaño,
la vista a 60° verticales recorta al personaje en formatos estrechos.
La lectura de una superficie de 321 × 187 podía fallar al acercarse
al borde derecho.

## Decisión

El sistema de ventanas guarda el último tamaño físico recibido. El
pintor lo consulta antes de adquirir cada imagen. `LevelSurface.sync`
reutiliza la profundidad si el tamaño sigue siendo válido. Al cambiar,
prepara una profundidad, solicita el ajuste de la superficie y publica el
conjunto tras la aceptación. Si falla, descarta la textura candidata.
El contexto de la RHI exige dimensiones enteras y los cambios entre
imágenes. Un eje a cero suspende la presentación. La entrada sigue
activa y la política de pausa por pérdida de foco sigue en el juego.

El valle conserva el rectángulo visible de 16∶9 sin estirar los píxeles.
Si el aspecto es al menos 16/9, mantiene 60° verticales. En los demás
casos usa `2 atan(tan(30°) × (16/9) / aspecto)` como ángulo vertical.
La cámara que protege la cabeza del personaje sigue usando el campo
horizontal mínimo. El escenario, la balsa y el personaje comparten
proyección en cada dibujo. Se mantiene el ángulo anterior para los
otros usos del pintor. Cambiar de tamaño conserva la simulación y
el estado de [interpolación](ADR-0011-interpolacion-valle.md).

Las lecturas dan a la cola de wgpu el origen, la extensión y los bytes
lógicos por fila. La cola se ocupa de alinear la copia y devuelve filas
compactas. La RHI conserva el formato original de las texturas y entrega
capturas de pantalla en RGBA con la codificación original. El contador
incluye los bytes compactos de ambas lecturas. El relleno interno de la
cola queda fuera de esta cifra.

## Alternativas y consecuencias

Fijar la proyección deformaba el personaje. Conservar solo la altura
de la vista perdía parte de la cabeza. La opción elegida mantiene toda
la vista base a costa de reducir su escala en formatos extremos.
Un cambio de tamaño puede requerir una nueva profundidad. En pausa
por tamaño nulo se retiene la última hasta restaurar o cerrar. Un
dibujo ordinario no requiere capturar la imagen.

El arranque conserva 1280 × 720 y acepta `--resolucion ANCHOxALTO`
de 1 a 8192 por eje. Este límite de entrada evita peticiones iniciales
desproporcionadas y no cambia la resolución del monitor. El tamaño
efectivo depende de la ventana y el adaptador.
