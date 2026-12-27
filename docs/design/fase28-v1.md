# Fase 28 · Ventana y encuadre adaptables en el Valle del Arco

Base local `d3fa1ce`. El [cierre anterior](../fase27-informe.md) midió
la cabeza completa a 16∶9. La ventana del valle desactiva el cambio de
tamaño, el pintor conserva el primer tamaño y la deuda 61 registra errores
de alineación en las lecturas de textura y superficie. Una ventana
redimensionable permite comprobar el encuadre en el PC con gráfica y
obliga a resolver la captura para cualquier anchura admitida.

## Propuesta al panel

Mantener 1280 × 720 como tamaño inicial y ofrecer `--resolucion ANCHOxALTO`
en ventana y manual. Leer la dimensión física de la ventana tras el
bombeo. Aplicar solo el último cambio antes del dibujo, coordinar
superficie, profundidad, proyección y captura. Liberar la profundidad
sustituida y cerrar incluso tras errores. Con una dimensión nula
suspender la presentación sin dejar una imagen o contador falso.
Conservar la política de foco, reloj, marcas, mando y cadencia.

Conservar como mínimo el encuadre de 16∶9. Aumentar el campo horizontal
en pantallas anchas y el vertical en las estrechas, con una única
proyección común para escenario, balsa y personaje. Usar el ángulo
vertical habitual de 60° en pantallas de 16∶9 o más anchas. En las demás
multiplicar la tangente de su semiángulo por (16/9)/aspecto. Conservar
la cámara física, el paso y el historial visual al cambiar de formato.

En la RHI alinear la separación en bytes entre filas de la copia y
conservar el rectángulo lógico pedido. Devolver los píxeles compactos.
Contrastar el ancho no múltiplo de 64 con el caso alineado y revisar el
contrato de contabilidad de lecturas. No leer la GPU en el camino de
juego habitual.

## Criterios de salida

- V1. Reproducir la pérdida en la versión anterior y demostrar la
  reparación con patrones por píxel y fila. Incluir orígenes distintos de
  cero, borde derecho, anchos de 1 a 4096 en CPU, tamaños no alineados en
  el adaptador disponible y canales RGBA/BGRA. Mantener las validaciones.
- V2. Probar arranque, ampliación, reducción, cambios consecutivos, área
  cero, reanudación y cierre. Verificar con ventana real que profundidad,
  superficie, captura y las tres matrices corresponden al tamaño físico
  actual. Comprobar que no se recrean recursos en dibujos estables.
- V3. Comparar ambos modos con la referencia de 16∶9, formatos 4∶3,
  cuadrado, vertical, panorámico y ancho impar. Verificar una escala
  uniforme por píxel, el salto junto a la pared, los 98 giros con 100 pesos
  por paso, las marcas, la cadencia y el recorrido de 585 pasos. Los siete
  hitos y las posiciones deben mantenerse con y sin la extensión.
- V4. Medir en CPU sin ventana, mismas muestras, alternancia AB/BA,
  calentamiento y cinco rondas. Publicar p50, p99, incrementos, razones,
  dispersión del suelo, estado térmico y perfil aparte. Investigar un
  incremento mediano superior a 0,01 ms por actualización de tamaño
  estable y proyección de tres matrices. Separar el coste de cambiar
  tamaño y de capturar del caso normal.
- Entregar el juego, la revisión con refutación, decisión de diseño,
  informe, guía de PC y ZIP de la fase comprobado. CI local completo y
  un único commit de cierre. Identificadores nuevos en inglés en todo
  el proyecto, textos en español. Sin publicación.

La prueba de comodidad, latencia real y frecuencia de presentación en
una GPU física sigue requiriendo el equipo de juego. Se conserva el modo
directo por defecto y se mantiene el alcance en la ventana del juego,
sin introducir un escalado interno de resolución.
