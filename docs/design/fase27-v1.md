# Fase 27 · Movimiento visual del Valle del Arco

Apertura local sobre `0a36c7e`. La [fase 26](../fase26-informe.md) cerró
los bloques 96–105. A 144 Hz registró 84 intervalos sin paso por segundo,
129 a un cuarto de velocidad. El dibujo repite la misma postura aunque
la cámara y los objetos estén en movimiento. La validación física en el
PC con gráfica y mando continúa pendiente.

## Bloque 106 · Interpolación opcional

Propuesta al panel. Añadir `--interpolar` para la ruta con ventana y el
modo manual. El modo actual sigue disponible por omisión. El reloj
publica una fracción de paso de solo lectura. Para el dibujo se mezclan
el último estado y el inmediatamente anterior con el peso de ese resto.
El coste visual es un paso de retraso respecto al tiempo de juego,
16,67 ms a velocidad normal y 66,67 ms de pared en cámara lenta.
La dirección de cámara es fija en este nivel. Se interpola el ojo y se
conservan avance y arriba. El origen de la balsa procede del mundo físico.

Solo la sesión de dibujo con la opción activa mantiene historia. Se
reutilizan los datos de salida. Se prohíbe ejecutar física, consultas de
colisión o seguimiento extra para dibujar. La postura interpolada no
puede entrar en una marca, en la detección de meta ni en las estadísticas
del reloj. Siguen vigentes la cámara en doble precisión y su fallback.

## Criterios de salida de la apertura

- I1. La fracción se mantiene entre cero y uno. Con cero pasos sobre un
  par válido cambia el peso, con varios pasos se usan los dos últimos.
  Contrastar coordenadas con una referencia independiente a 30, 60, 120 y
  144 Hz y a un cuarto de velocidad. Verificar desplazamientos en los tres
  componentes y comparar la matriz recibida por el renderizador.
- I2. Mantener la traza física, los siete hitos y la llegada en 585 pasos,
  con y sin la opción. Conservar saltos, tiempo descartado y contrato de
  cadencia. Medir explícitamente cuántas posturas se repiten en marcha a
  144 Hz y demostrar que el instrumento detecta el dibujo sin interpolar.
- I3. Mostrar el estado físico exacto al arrancar, pausar, inspeccionar
  con X, guardar o recuperar una marca, reiniciar, perder, descartar tiempo
  o finalizar. Invalidar el par en cada corte, incluso al perder el foco.
  Reanudar sin arrastrar una postura previa. Probar transiciones con el
  bucle de entrada, además del cálculo aislado.
- I4. Comparar en CPU los dos caminos del mismo recorrido con las tres
  matrices y sin GPU, orden AB/BA, calentamiento y cinco rondas. Publicar
  p50, p99, cocientes, dispersión y estado térmico. Investigar una mediana
  del incremento por dibujo superior a 0,10 ms. Medir el perfil aparte.
  Probar con el adaptador disponible, documentar la reproducción en PC,
  ejecutar el CI local completo y guardar un commit local.

## Alcance

La apertura entrega un modo observable del valle y su verificación.
La decisión de activarlo por defecto, el análisis de oclusiones entre
posturas, la medición con GPU física y la evaluación del control con mando
quedan abiertas. Sin extrapolación, cambios en el paso de simulación ni
migración al bucle de Engine. No se publica en GitHub.

## Convención de código de la fase

Por indicación del director, los nuevos nombres de clases, funciones,
atributos, parámetros y variables se escriben en inglés en el motor,
el juego, los bancos y las pruebas. Se conservan las interfaces ya
existentes. Los comentarios, mensajes y guías se escriben en español.
