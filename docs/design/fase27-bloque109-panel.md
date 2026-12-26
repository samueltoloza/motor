# Fase 27 · Panel de diseño del bloque 109

Tres revisores de [la propuesta](fase27-bloque109-v1.md) y refutación
independiente sobre `87bb6db`. CPython 3.14.5, sin ventana, temperatura
sin controlar. Los resultados de esta página corresponden al modelo
previo a la implementación.

## Geometría

Al extender la auditoría a todas las distancias, el centro de la cabeza
quedó fuera en 84 de los 2.592 pasos. En los 100 pesos por pareja hubo
8.093 pérdidas, incluidas las 859 de la transición. Los 48 giros pares
empiezan tras 422 a 468 pasos de avance. En los 50 impares se parte de
421 a 469. En ambos grupos se caminan 54 pasos a cada lado.

Se estima el ángulo hacia el centro de la cabeza en el plano vertical de
la cámara. Con el límite ordinario de 4° por paso, el margen de rescate
a 27° del centro y el objetivo a 15° se obtuvieron cero pérdidas en
529.200 lecturas. La entrada máxima pasó de 41,665° a 27,496° en los
giros pares. El rescate es necesario incluso en parejas aptas para
interpolar. En el giro 447 a la derecha, paso 39, el cambio fue 22,051°
sin corte. Probar la ventana en el giro 448 a la izquierda, paso 52.
La dirección del bloque 108 daba una altura proyectada de −1,273 con el
borde inferior en −1.

## Cadencia y enmienda

Con un paso por dibujo, el resultado anterior evita saltos superiores
a 30°. No basta cuando el reloj entrega varios pasos. Se reprodujo un
salto de 31,496° al pasar del paso lateral 39 al 41 del giro 444 a la
derecha. Se probaron estos cambios en la serie par.

| Regla de entrada | Máximo en dos pasos | Máximo en tres | Posturas con parte de la cabeza fuera entre las 74 cercanas |
| --- | ---: | ---: | ---: |
| Límite ordinario de 4°, rescate a 27° | 31,496° | 35,496° | 36 |
| Límite de 2°, rescate a 27° | 29,496° | 31,496° | 52 |
| Límite de 1,2°, rescate a 27° | 28,696° | 29,896° | 62 |
| Límite de 4°, rescate a 26° y cota de tres pasos | 29,500° | 29,500° | 36 |

El revisor propuso una cota a dos pasos. La repetición la amplió a tres
para abarcar también 24 Hz. Se adopta la última fila. Para el paso i,
la inclinación hacia abajo se limita a la de i−3 más 29,5°. Se admite
una excepción para mantener la cabeza a 26° o menos del centro vertical,
a 4° del borde. Se conserva el intervalo de inclinación entre la vista
normal y los 60°. Se usa el criterio de brazo corto de la cámara, la
mitad de los 5 m nominales. En espacio libre se vuelve a la vista normal
a un máximo de 4° por paso. La cota de tres pasos es una preferencia,
sin garantía para geometrías arbitrarias o pausas largas.

## Historial

Para aplicar la cota, sustituir el único ángulo propuesto para la marca
por los tres últimos valores del controlador. Se guardan por valor,
separados de la física y de la pareja de interpolación. Comprobar una
marca justo después del cambio pronunciado y otra en la recuperación.
El giro 444 derecha tiene un corte en el paso 48. En el 50 la longitud
es 3,762 m y la inclinación aún es 47,448°. Con resto de un cuarto del
paso se dibujan 50,448°. Marcar debe mostrar 47,448° y un paso suelto
debe dar 43,448°. Una tanda de ocho pasos desde el 47 debe llegar a
27,448°, incluso al descartar el exceso tras un segundo de demora.

Se actualizan las referencias de dirección de los bloques 107 y 108.
Seguir contrastando las tres matrices de las posturas seguras, la
diferencia frente a las mezclas obstruidas, el centro en pantalla y la
captura con el personaje. Se mantiene el control anterior de distancia
como referencia negativa en el banco.
