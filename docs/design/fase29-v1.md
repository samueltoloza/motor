# Fase 29 · Resolución interna del Valle del Arco

Base local `0c0382f`. El [informe anterior](../fase28-informe.md)
registró 4,31 dibujos por segundo a 801 × 603 con D3D12 por CPU.
Para bajar el coste de rasterizar el valle hoy hay que reducir la
ventana. El motor ya ofrece `OffscreenTarget` y `Upscale`. Se propone
integrarlos para que el jugador pueda conservar el tamaño de lectura y
el encuadre al reducir el detalle de la imagen.

## Diseño propuesto al panel

Ofrecer `--escala-render` como porcentaje entero de 25 a 100, fijo
durante la partida, con `--manual` y `--ventana`. El valor por omisión
es 100. Con 100 se conserva la salida directa, sin textura intermedia
ni pase adicional. Para valores menores, redondear cada eje al entero
más cercano, con las mitades hacia arriba y al menos un píxel. Usar el
formato de la superficie para la textura intermedia y ampliar con el
filtro lineal del motor. El porcentaje se aplica a cada eje. La
proyección se calcula sobre la ventana física. El juego, la cámara y
la interpolación no deben depender de la escala.

El tamaño físico, el de la escena y la profundidad se coordinan en
`LevelSurface` antes de abrir el frame. Reutilizar recursos si se repite
el tamaño interno. Suspender la presentación si un eje físico vale
cero. La sustitución debe permitir recuperación tras una excepción.
La captura y la cadencia corresponden a la imagen terminada. Informar
de la escala y los tamaños de escena y ventana al principio y al final.

## Criterios de salida

- R1. Validar la opción, los límites, los tamaños extremos e impares
  y el redondeo. Mantener el dibujo original a escala completa. Probar
  al menos 25, 50, 75 y 100, en directo e interpolado. Conservar los
  siete hitos en 585 pasos, las marcas y las matrices de la fase 28.
- R2. Comprobar los píxeles con ventana real sobre el adaptador
  disponible. Comparar la imagen ampliada con una referencia de
  filtrado independiente, incluidos origen, bordes, canales y respuesta
  sRGB. Detectar inversión, muestreo equivocado y textura obsoleta.
  Mantener la captura a tamaño de ventana. El juego normal debe tener
  cero lecturas y cero creaciones dentro del frame.
- R3. Verificar la reutilización, cambios consecutivos, tamaño nulo,
  reanudación, fallos de asignación, de enlace y de superficie,
  recuperación y cierre. La cadencia debe distinguir tamaño de escena
  y tamaño físico y contar solo dibujos terminados.
- R4. Medir el coste estable sin ventana frente al camino de fase 28,
  con calentamiento, parejas AB/BA y cinco rondas. Investigar una
  diferencia mediana superior a 0,01 ms. Medir por separado el dibujo
  real en la misma ventana y postura a dos escalas, con terminación
  observable, e informar del coste del pase de ampliación y del efecto
  sobre la imagen. Publicar p50, p99, cocientes por ronda, dispersión,
  estado térmico y perfil. El resultado del servidor no permite afirmar
  60 FPS en GPU física.

No se introduce regulación automática de la calidad, cambio del modo
de pantalla ni nuevas dependencias. Una sola entrega tras el panel,
la implementación, la revisión con refutación, el informe y el CI
completo. Identificadores nuevos en inglés y textos en español.
Commit local y ZIP de fuentes verificado. Sin publicación.
