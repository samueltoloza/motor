# Fase 27 · Revisión adversarial y refutaciones

Bloque 106, servidor Windows x64, CPython 3.14.5 con GIL. Sin control
térmico. Las pruebas numéricas usaron el nivel real sin ventana. Los
tiempos se midieron aparte en el [informe](fase27-informe.md).

## Hallazgos corregidos

**Fracción del reloj.** Tras acumular 0,25 pasos, cambiar públicamente
`fixed_dt` a un valor negativo producía una fracción negativa. La
repetición con cero, un paso negativo, infinito y NaN obtuvo
`ZeroDivisionError`, −0,25, 0 y 1. Se aplica la misma validación del
paso que en `advance`. Los cuatro casos ahora lanzan `ValueError`.
Cuando el paso válido se reduce, el peso queda acotado a uno.

**Pausa ordenada al reloj desde fuera del controlador.** La ruta de
teclado limpiaba la historia. Una pausa directa del reloj seguida de un
dibujo en pausa y una reanudación recuperaba la pareja anterior. Dos
revisores midieron retrocesos de 0,028419 a 0,028496 m. Repetido tras
2,5 pasos, el error de balsa pasó de 0,028470 m a cero. La presentación
en pausa descarta también esa pareja. La primera imagen al reanudar
queda en el mismo punto.

**Falso positivo del banco.** Un revisor restauró las posiciones físicas
de la balsa y del personaje después de cada mezcla. Cambiar solo el ojo
bastaba para que las matrices parecieran distintas. La repetición confirmó
que pasaban los 1.404 pares. Ahora el banco mide también la continuidad
individual de los tres orígenes fuera del intervalo cronometrado. Dos
pruebas introducen deliberadamente el dibujo directo y la mezcla de solo
el ojo. Ambas variantes quedan detectadas.

**Coste de leer la balsa.** Retener los resultados de 144 lecturas de
`source_origin` dio 144 tuplas distintas. Se añadió
`write_source_origin` para guardar la posición en una lista reutilizable.
Ambos métodos consultan la misma transformación de la fuente. Se comprueba
el identificador ausente, la capacidad del destino y la conservación de
un cuarto elemento. El dibujo directo sigue usando su interfaz anterior.

## Controles que no cambiaron la física

- El juez de tiempo contrastó dos sesiones con las semillas 106–108.
  Las 888 imágenes de tres rutas incluyeron de 38 a 48 cambios de
  velocidad y de 48 a 62 descartes por ruta. Los errores máximos de
  fracción estuvieron entre 1,44 y 1,94 × 10⁻¹⁵. La desviación máxima de
  posición fue 3,55 × 10⁻¹⁵ m. Las tres rutas terminaron en el paso 585.
- El juez de vista contrastó 288 y 277 muestras de cadencia irregular
  con las semillas 106 y 2026. Se alcanzaron los siete hitos. Los máximos
  de ambas series fueron 3,55 × 10⁻¹⁵ m en el ojo y el personaje y
  1,78 × 10⁻¹⁵ m en la balsa.
- El juez de control ejerció 75 cortes con foco, minimización, órdenes de
  práctica y reinicio desde la balsa. Cero discrepancias. En 27 posturas
  entre pasos se observaron diferencias respecto al estado físico de
  0,007124 a 0,0625 m. La repetición tras perder y recuperar el foco con
  restos de ¼, ½ y ¾ dio cero error al reanudar en el paso 480.
- Después de los arreglos se contrastaron 540 ciclos manuales con saltos
  y cambios de velocidad en tres series de 180 ciclos, semillas 31, 89 y
  197. Se ejecutaron 160, 152 y 168 pasos respectivamente. Se mantuvieron
  idénticos los estados físicos y se reutilizaron las mismas tres salidas
  de la vista mientras cambiaba la altura dibujada.

Las pruebas de regresión se conservan en
[`test_phase27.py`](../tests/test_phase27.py). La evaluación con una GPU
física y la comprobación de oclusiones en el segmento entre dos posiciones
del ojo quedan abiertas.
