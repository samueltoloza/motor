# Precisión de la cámara de seguimiento por lotes

Corrección sobre `3a2f7ec`, después de la fase 26. El servidor midió una
diferencia horizontal equivalente a 0,501 píxeles a 3840 de ancho entre
la extensión y Python al centrar un objeto a 10.000 unidades del origen.

## Diseño

El motor usa vectores fila. Para una pieza con origen O y un ojo E, la
última fila de la matriz debe proyectar O − E. Calcular primero esa
diferencia en doble precisión evita sumar productos grandes de signo
opuesto ya redondeados. Normalizar la orientación y calcular la proyección
en doble, compartir los doce coeficientes lineales y redondear a float32
solo al escribir los buffers del renderizador. Para el nivel O es cero.
Aplicar el mismo principio en la ruta escalar Python, incluso cuando los
componentes de O sean escalares de NumPy.

Se conservan las firmas, `METH_FASTCALL`, los buffers del llamador, el
número de llamadas y las validaciones. No se añaden matrices Python por
imagen. Quedan fuera el almacenamiento de coordenadas en el mundo y el
cálculo del shader con vértices globales. Un dato que ya llegó redondeado
solo se puede proyectar con la precisión recibida.

## Criterios de salida

1. Reproducir con la extensión original el caso E = (10000, y, 10000),
   y = 5 y 10, con O − E = (2, −1, −3) sobre el eje óptico. Exigir una
   diferencia horizontal C/Python y un error de centrado inferiores a
   0,001 píxeles a 3840 × 2160 con la corrección.
2. Para ambas rutas, verificar las 16 entradas frente a una composición
   independiente en doble con coordenadas relativas y redondeo final
   (rtol y atol de 10⁻⁶). Cubrir origen, signos mixtos, 10⁴, 10⁶ y 10⁷,
   ángulos oblicuos, desplazamientos fraccionarios y varios objetos.
   Comprobar la invariancia al trasladar en común cámara y objetos con
   diferencias representables. Conservar las pruebas de errores y del valle.
3. Medir en CPU sin ventana el coste del lote del valle antes y después.
   Una ronda de calentamiento y cinco de al menos 5850 pares, orden alterno,
   p50, p99, dispersión y suelo. Investigar si la mediana del cociente
   nuevo/anterior supera 1,05 o se pierde la ventaja sobre Python.
4. Compilar dos veces con las herramientas del proyecto y comparar los
   binarios. Verificar qué extensión se carga, el recorrido de 585 pasos,
   el dibujo disponible en el servidor y el CI local con `-Hardware`.
   Publicar revisión, refutaciones, mediciones y límites antes del commit
   local. La publicación en GitHub queda pendiente de indicación expresa.
