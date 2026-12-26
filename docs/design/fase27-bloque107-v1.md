# Fase 27 · Bloque 107 · Oclusiones entre pasos de cámara

Propuesta sobre `c89afcb`. Continúa la [apertura](fase27-v1.md) y la
[decisión de dibujo](../adr/ADR-0011-interpolacion-valle.md). El valle
puede mostrar un ojo intermedio obstruido aunque ambos pasos tengan
visibilidad. El recorrido automático por el centro del nivel no basta
para verificar este caso.

## Decisión propuesta al panel

Al terminar la última pareja física de una tanda que permita interpolar,
examinar una sola vez el espacio comprendido entre ambos focos amortiguados
y ambos ojos. Cualquier segmento foco–ojo de la mezcla está dentro de la
envolvente convexa de esos cuatro puntos. Filtrar candidatos con el índice
espacial estático de la cámara. Rechazar los triángulos separados de la
envolvente. Ante intersección o duda, mostrar el paso actual completo
hasta que haya otra pareja apta. Documentar los falsos positivos y el
coste. Esta protección se aplica automáticamente a `--interpolar`.

Se mantiene la decisión del bloque 106 de no consultar colisiones por
dibujo. Tampoco se adelanta el seguimiento, se modifica la física o se
añade historia a las marcas. Quedan fuera de la garantía los obstáculos
sin colisión estática, el volumen del plano cercano, la visibilidad de
cada parte del cuerpo y los extremos ya obstruidos por la distancia
mínima del brazo. Los nombres nuevos del código se escriben en inglés
también en el banco y las pruebas.

## Criterios de salida

- I5. Reproducir con la ruta anterior dos posturas físicas despejadas
  cuyo segmento visual intermedio corta una cara. Incluir un obstáculo
  estrecho que escape al muestreo de ¼, ½ y ¾, caras en ambos sentidos
  y un caso en la malla real. Verificar el segmento con un oráculo
  independiente en doble. Control negativo sin protección.
- I6. Para todas las parejas peligrosas de la batería, evitar toda nueva
  oclusión en las posturas entregadas. Comprobar la matriz base y las dos
  trasladadas, ausencia de cambios en la física, recuperación tras salir
  del obstáculo y preservación de pausas, marcas, descartes y llegada.
  Incluir casos despejados dentro de la misma caja y geometría degenerada
  de la envolvente. Publicar cuántas mezclas se impidieron.
- I7. Cero rechazos en la ruta automática despejada de 585 pasos.
  Conservar I1–I4 y sus controles. Como máximo una comprobación por
  pareja nueva apta para dibujar y ninguna por lectura, pausa o modo
  directo. Medir el desfase visible en tiempo simulado y dejar una
  comprobación de control y oclusiones en PC.
- I8. Comparar la protección con la mezcla anterior con datos idénticos
  sin GPU, orden AB/BA, calentamiento y cinco rondas, p50, p99, cocientes,
  dispersión y perfil aparte. Investigar un incremento mediano superior
  a 0,10 ms por pareja y verificar también el banco del bloque 106.
  Compilar solo si hay cambios nativos. Ejecutar pruebas de ventana y CI
  completo, publicar revisión e informe en el repositorio local. Comprobar
  el ZIP separado de los binarios. Sin acceso ni publicación en GitHub.
