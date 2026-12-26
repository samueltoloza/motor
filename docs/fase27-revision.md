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

## Bloque 107 · Oclusiones entre pasos

Tres revisores examinaron el [diseño](design/fase27-bloque107-v1.md)
después de implementar la protección. Se repitieron los hallazgos con
la física real del nivel y oráculos separados de la consulta de barrido.
CPython 3.14.5 con GIL, temperatura sin controlar. Las pruebas geométricas
se hicieron sin ventana. Los tiempos pareados van en el [informe](fase27-informe.md#bloque-107).

### Geometría y controles negativos

- El revisor geométrico cortó la envolvente por el plano z = 0 y recortó
  el resultado por los tres semiplanos de un triángulo. En las semillas
  107, 215 y 502 obtuvo 1.013, 1.089 y 1.058 intersecciones sobre 3.000
  casos por semilla. Incluyó puntos fijos, segmentos inmóviles y barridos
  planos y espaciales. Cero discrepancias. Otros 10.800 cruces construidos
  sobre caras oblicuas a escalas de 30, 10⁴ y 10⁶ dieron cero omisiones.
- Antes del cambio, las cinco regresiones al girar en el valle fallaron.
  El oráculo de S8 confirmó que ambos extremos estaban despejados y el
  segmento intermedio chocaba contra la malla. Las cinco pasan con el
  barrido. La misma comprobación verifica que se recupera la interpolación
  en el par siguiente y que dibujar varias veces conserva la física.
- El banco se ejecutó deliberadamente con `check_visibility` anulado.
  Rechazó la primera trayectoria lateral, donde esperaba cortes en los
  pasos laterales 40 y 48 y obtuvo cero. En la ventana, el fotograma de la
  pared con protección coincidió con la postura actual y difirió de la
  mezcla sin protección.

### Rechazos y oclusiones físicas

Se cruzaron 48 trayectorias con los dos lados de la sala. Para cada
pareja, el auditor contrasta 999 fracciones interiores y los dos extremos
con la cara en z = −12. La repetición local empleó además el oráculo de
fuerza bruta de S8 sobre toda la malla para clasificar los extremos.

| Lado | Parejas | Cortes | Cruces con extremos libres | Omitidos al probar solo cuartos | Algún extremo obstruido | Actual obstruido |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Izquierdo | 1.296 | 22 | 22 | 3 | 0 | 0 |
| Derecho | 1.296 | 53 | 20 | 4 | 33 | 30 |

Se verificó que los 75 cortes entregaban las tres posiciones físicas.
De los 42 cruces con extremos libres, ninguno se omitió. No se observaron
cortes extra frente a este oráculo. La muestra discreta sirve para
contrastar los resultados del barrido, sin asumir que vea cualquier
obstáculo arbitrariamente estrecho.

**Deuda confirmada.** En los 33 pares de la derecha con alguna postura
tapada, 29 tenían obstruido el primer extremo, 30 el último y 26 ambos.
La longitud del brazo actual en las 30 posturas finales obstruidas fue
0,8 m en todos los casos. El límite inferior del seguimiento conserva
esa distancia aunque la pared esté más cerca. El modo directo comparte
este comportamiento. Se mantiene la garantía del bloque 106 de presentar
el estado físico al cortar y se deja registrada la decisión pendiente
sobre el mínimo del brazo.

### Integración con el reloj

Con las semillas 106–108, intervalos de cero a cien octavos de paso y
cambios de velocidad, las tres partidas manuales necesitaron 158, 170
y 177 ciclos. Hubo 109, 122 y 129 consultas respectivamente. Cero
rechazos en el trayecto central y física idéntica al modo directo hasta
el paso 585. Alternar cero y cuatro lecturas por ciclo no cambió la
cuenta. Tres series de foco, práctica, descartes y caída no efectuaron
consultas en esos cortes. Las [pruebas](../tests/test_block107.py)
comprueban además el salto, las matrices y la frecuencia de consulta
sin depender de la velocidad del equipo.

### Frontera entre juego y motor

La primera ejecución del CI detectó una infracción en `valley_view.py`.
El juego importaba `SegmentSweep` desde el módulo interno
`engine.collision.sweep`. Se añadió la clase a la API pública de
[`engine.collision`](../src/engine/collision/__init__.py) y se actualizó
la importación del juego y de sus pruebas. La comprobación de la frontera
pasó sin modificar su regla. En la repetición de `TestSeparacionMotorJuego`
y del bloque 107 pasaron 34 casos. La prueba de ventana se ejecuta con
`-Hardware` en la validación completa.
