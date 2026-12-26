# Cámara por lotes · Revisión adversarial y refutación

25 de diciembre de 2026. [Diseño](design/camara-precision-v1.md) y
[panel previo](design/camara-precision-panel.md). Las comprobaciones de
exactitud se ejecutaron en el servidor con CPython 3.14.5, NumPy 2.5.1 y
temperatura sin controlar. Los tiempos pareados van en el
[informe](camara-precision-informe.md).

## Regresión detectada al cambiar la precisión

**Confirmada y corregida.** Con avance y arriba iguales a (1, 3, 5),
la primera compilación en doble (`85e54936`) emitía una matriz. El binario
original rechazaba ese ejemplo. Al normalizar solo el avance antes de
calcular el producto vectorial, el redondeo introducía una dirección
lateral diminuta que luego se ampliaba hasta longitud uno.

Para intentar refutarlo se recorrieron los 216 vectores enteros con
componentes de 1 a 6. La primera corrección y el binario original
aceptaban indebidamente 33 cada uno, pero cambiaban 12 casos en cada
sentido. Repetir con el vector arriba opuesto reprodujo los 33 errores.
Ahora el cruce se calcula con las entradas originales y después se
normalizan el avance y la derecha, tanto en C como en Python.

Con el binario definitivo `f965d29b`, ambas rutas rechazaron los 648
casos con arriba igual a v, −v o 2v. El revisor también comprobó que
648 casos casi paralelos seguían dando matrices finitas. Se añadió una
prueba permanente con los tres factores. Se mantiene la comprobación
de norma cero, sin introducir un umbral angular arbitrario.

## Exactitud y memoria

- Un revisor usó Gram-Schmidt y `Decimal` con precisión de 54 dígitos,
  excepto para la tangente de `math`. Probó 600 matrices por semilla
  (311, 516 y 975), con ejes oblicuos, fracciones y escalas entre 10⁴ y
  2⁴⁷. Las 1.800 cumplieron las tolerancias absoluta y relativa de 10⁻⁶.
  Los máximos absolutos de las tres series quedaron entre 3,56 y
  5,30 × 10⁻¹⁵. En sus casos centrados el máximo por serie estuvo entre
  4,08 y 7,75 × 10⁻¹³ píxeles. El error máximo de profundidad normalizada
  estuvo entre 8,80 × 10⁻⁸ y 1,03 × 10⁻⁷.
- El segundo revisor contrastó las 1.755 matrices de la partida con otras
  1.200 de tipos mixtos (semilla 4821). Diferencia mínima y máxima C/Python
  de cero en las 2.955 matrices. Los centinelas alrededor de las vistas se
  conservaron. Se verificaron entradas inválidas, aridad y buffers.
- La repetición independiente comparó el binario original, el corregido
  y Python en el mismo proceso. Se usaron 125 cámaras por escala y semilla,
  una matriz base y tres piezas con orígenes de tipos distintos, y dos
  centinelas de valor −187,25 alrededor de cada salida. La referencia
  construyó dos matrices en float64 en el espacio local de cada pieza y
  redondeó al final. Todos los centinelas se conservaron.

Matrices fuera de tolerancia sobre 500 por celda en el binario original.
Las dos rutas corregidas dieron cero en todas las celdas.

| Escala por eje | Semilla 26 | Semilla 27 | Semilla 4821 |
| ---: | ---: | ---: | ---: |
| 25 | 63 | 56 | 61 |
| 10⁴ | 387 | 383 | 386 |
| 10⁶ | 386 | 384 | 383 |
| 10⁷ | 381 | 384 | 380 |
| 2⁴⁰ | 379 | 383 | 392 |

Las 7.500 matrices corregidas coincidieron con la referencia redondeada.
La escala de 2⁴⁰ es un control sintético con ojo en doble precisión.
Los recuentos miden componentes de matriz, sin inferir de ellos una
cantidad de píxeles visibles.

## Control de los propios ensayos

Una primera prueba situaba el ojo en −10⁷·(2, −1, −3) + (1, 0, 0) y
almacenaba el resultado en float32. Ese formato ya había perdido la
unidad lateral al entrar en la función. Se conservó el ojo en float64 para
ese ensayo analítico. El reproductor del valle sigue usando los vectores
float32 reales. Con la prueba corregida y el código previo al arreglo,
cinco de las seis pruebas nuevas de precisión fallaron y las 15 existentes
pasaron. La validación de paralelismo añadió otras dos pruebas después.
