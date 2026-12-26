# Panel previo de precisión de la cámara

Dos revisiones independientes del [diseño](camara-precision-v1.md) sobre
`3a2f7ec`, seguidas de una repetición local con la extensión original
`aae0359c…`. CPython 3.14.5, NumPy 2.5.1. Estado térmico sin controlar.
Son cálculos deterministas, sin medidas de tiempo.

## Veredicto numérico

Se acepta calcular O − E antes de proyectar. Con E = (s, y, s),
d = (2, −1, −3), avance normalizado almacenado en float32 y O = E + d,
el error horizontal de C frente a Python para y en {5, 10} fue de
0,501013 px en ambos casos a s = 10⁴ y de 62,95079 a 63,99997 px a 10⁶.
Se comprobó por separado la base. Con avance d, E = −s·d + (1, 0, 0)
y aspecto 16/9, la entrada 12 vale −0,81064878 por geometría. C entregó
−0,81063026, −0,8524938 y −0,9742786 para s = 10⁴, 10⁶ y 10⁷.

Se intentó refutar que hiciera falta cambiar el orden de las operaciones.
Incluso la ruta de productos globales en doble desplazó el centro
−0,120721 px con s = 2⁴⁰, E = (s + ¼, −s + ⅛, s + ⅜) y dirección
O − E = (2,125, −1,25, −3). Se incluye este control sintético con entradas
dobles, que distingue la resta previa de un mero cambio de tipo.

## Veredicto de compatibilidad

La primera postura del valle usa vectores de cámara float32 y dos tuplas de
componentes Python. El pintor reutiliza vistas de 16 float32. Se conserva
ese contrato. A 10⁷, la abscisa centrada ocultó que C daba (z, w) = (4, 4,5)
en lugar de (3,642386, 3,7416575). Se comprobará también la profundidad.

La repetición con dos orígenes iguales en un mismo lote confirmó que
a 10⁶ la ruta escalar dio −4,46281 px verticales con un array float32 y
−0,0000124 px con una tupla. Además, al restar 10000000,125 de un escalar
NumPy float32 de valor 10000000 se obtuvo cero y convirtiéndolo primero a
float se obtuvo −0,125. Se acepta convertir explícitamente los escalares
antes de la aritmética. Los dos jueces aprueban el diseño con estos controles.
