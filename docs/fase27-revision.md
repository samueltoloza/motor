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

## Bloque 108

### Reproducción de la pared

Los seis controles de giro de [I9](../tests/test_block108.py) fallaron
antes del cambio. Al repetirlos tras acortar el brazo se corrigió un
error de transcripción de la referencia. El registro de `936b0d1`
da ocho cruces en el giro 444 a la derecha (pasos laterales 40–47) y
otros ocho en el 446 (39–46). Los giros 442 y 448 dan siete cada uno.
Las maniobras 450 derecha y 444 izquierda comprueban margen de contacto
sin oclusión previa.

En 2.592 parejas se compararon la partida directa y la interpolada.
El primer impacto por fuerza bruta sobre todos los triángulos dio un
error máximo de longitud de 4,45 × 10⁻¹⁵ m. La lectura de cada corte
entregó el ojo, la balsa y el personaje del último paso. Se contrastaron
los otros 2.543 pares en tres fracciones contra toda la malla. El plano
de la pared se verificó además a intervalos de 0,001. Cero omisiones.

Un revisor cambió los arranques a los 25 pasos impares de 421 a 469 en
ambas direcciones. La repetición independiente conservó el mismo recuento
y añadió un contraste del punto medio con toda la malla.

| Lado | Pares | Cruces físicos antes / después | Cortes | Brazos < 0,8 m | Mínimo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Izquierdo | 1.350 | 2 / 0 | 26 | 7 | 0,586835 m |
| Derecho | 1.350 | 25 / 0 | 24 | 32 | 0,336714 m |

El mínimo de los giros originales corresponde solo a esa muestra.
Los 50 cortes adicionales coincidieron con el oráculo del plano.
El control con 24, 30, 60, 72, 90, 120, 144, 165 y 240 Hz sintéticos
y velocidades normal y de un cuarto ejerció marcas, retornos y descartes.
En 2.192 posturas de la primera revisión, 889 mezcladas, no hubo cambios
de simulación entre modos, matrices no finitas ni cruces de S8.

### Rayo sobre la diagonal

La revisión de la primera implementación encontró una omisión anterior
al bloque en la consulta vectorizada. En el caso de la prueba
`test_i10_ray_on_shared_edge` el colisionador escalar devolvía un brazo
de 0,093608353 m y la rejilla lo dejaba en 5 m. El primer impacto se
perdía por dos redondeos de signo contrario en una diagonal. La rejilla
con la opción de precisión dio 0,093608350 m. Un rayo a 10⁻⁵ m por fuera
del borde siguió libre.

- El revisor obtuvo 240 omisiones entre 4.000 rayos dirigidos a la
  diagonal de dos cuadrados a 0,15 y 0,49 m. La repetición con otras
  direcciones y semilla 108 obtuvo 189 y 101. Ambas series dieron cero
  omisiones con el cálculo en doble. La diferencia máxima con el escalar
  en la repetición fue 2,98 × 10⁻⁸ m.
- Se probaron 400 triángulos oblicuos, con las dos orientaciones, ambos
  caminos y márgenes variables. Ninguno de los 1.600 casos cruzó la
  cara. El error máximo del ojo en la rejilla fue 7,72 × 10⁻⁸ m.
- En la malla real se probaron tres series de 3.000 rayos de 5 m con
  semillas 108, 109 y 110. El contraste independiente de otras 9.000
  consultas con el escalar también coincidió. Para la ruta de serie se
  compararon distancia, índice y número de candidatos en las entradas
  de precisión simple y doble. Los 18.000 resultados fueron idénticos
  a `936b0d1`. Se compararon además 3.750 actualizaciones con cinco
  mínimos y cinco márgenes, con las dos consultas y sin geometría.

### Controles negativos y encuadre

Forzar el mínimo de 0,8 m hizo fallar las pruebas de los giros y el
[banco](../benchmarks/phase27_arm.py), que observó cero brazos cortos
en lugar de 42. Aplicar siempre 0,15 m de margen sí pasaba los primeros
controles. Se añadió la pareja de impactos a 0,4 y 2,75 m con margen de
0,25 m. Debe dar longitudes de 0,2 y 2,5 m, con un solo paso cercano.

La primera versión despejó el segmento, pero al contrastar las capturas
con el jugador y sin él **perdió píxeles del personaje en 20 de las
30 posturas** antes obstruidas. Ni el plano de la pared ni los vértices
proyectados bastaban para deducir qué se dibujaba. La repetición del paso
490 en ventana tras la [enmienda](design/fase27-bloque108-encuadre.md)
dio 132.007 píxeles del personaje. En el paso 200 de la ruta libre el
control dio 10.544. El contraste en ventana de la inclinación final se
hizo en el caso más corto del conjunto inicial. Para la batería completa
se verificó el centro de la cabeza por proyección.

Con la inclinación de cerca se comprobaron 100 pesos por pareja, del 0
al 99 %. En cada corte se usó el paso actual. Repetir el dibujo no
mutó la partida. En las 7.645 lecturas de menos de 1,10 m, el centro
entró en pantalla en 6.786. Quedó fuera en 859 lecturas de los giros
izquierdos 446, 448, 450 y 452. El control con la dirección original lo
dejaba fuera en las 7.645. No hubo pérdidas nuevas. Por debajo de 0,8 m
el recuento de centros fuera fue cero. Se midieron 13 cambios de más
de 30° en los 2.592 intervalos, todos en cortes de la mezcla.

Una transición lineal también pasaba los controles de extremos y centro.
Se incorporaron los cuartos de la curva. A 0,875 m el peso debe ser
27/32 y a 1,025 m debe ser 5/32. La prueba contrasta la dirección en
ambos sentidos y conserva la cámara física original.

## Bloque 109

### Referencia negativa

Sobre `87bb6db` fallaron los 14 casos iniciales sin ventana del
[nuevo bloque](../tests/test_block109.py). Se repitieron los 48 giros
desde el inicio de la partida. Los ocho pasos cuyo centro quedaba fuera
durante la transición original fueron todos hacia la izquierda.

| Pasos de avance | Pasos laterales afectados |
| ---: | --- |
| 446 | 53 |
| 448 | 51 y 52 |
| 450 | 49 y 50 |
| 452 | 46, 47 y 48 |

El oráculo del [panel](design/fase27-bloque109-panel.md) usó la posición
del ojo respecto al origen del personaje y calculó el ángulo hacia la
cabeza en YZ. El [banco](../benchmarks/phase27_framing.py) ejecutó el
reloj real y comprobó la altura, los dos límites laterales y la profundidad
con la matriz del personaje. El método incluye los cortes. Forzar la
regla anterior en las mismas posturas perdió 8.093 y 8.786 centros en
los grupos de 48 y 50 giros. La regla final no perdió ninguno.

### Intentos de refutación del encuadre

El revisor amplió la búsqueda a 58.813 pasos. En 31.552 con cambios de
dirección, frenada, avance, retroceso y salto, la primera implementación
eliminó las 4.101 pérdidas previas. Una batería adicional de 27.261 pasos
oblicuos descubrió dos entradas de más de 30° y ocho centros aún fuera
de pantalla. Se reprodujo la batería oblicua completa antes y después
de la corrección.

- Arranques en los pasos 442, 446, 452, 456, 460, 466, 472, 478, 484,
  490, 496, 502 y 508. Movimiento lateral de ±1, con avance de 0, −0,015,
  −0,05, −0,1, −0,15, −0,2, −0,25, −0,35, −0,45, −0,5, −0,6, −0,75,
  −1, 0,08, 0,15 y 0,25. Hasta 70 pasos por rama o hasta la caída.
- Con avance −0,75 al girar a la derecha se midieron 30,754° en
  466 + 53 y 30,608° en 472 + 56. Para mantener el límite de tres
  pasos se permite acercar el centro a un grado del borde inferior
  durante el cambio brusco. Las dos entradas quedaron en 29,5°.
- Las ocho pérdidas heredadas correspondían a brazos entre 2,506 y
  2,675 m. El objetivo de 15° sigue activo bajo 2,5 m. La corrección
  de borde se extiende a cualquier acortamiento. Se añadieron los dos
  giros críticos y la salida 496 + 70 con avance −0,6 a las pruebas.
- La comparación de los límites de proyección en esos 27.261 pasos
  dio 767 pérdidas con la regla de distancia, ocho en la primera
  implementación y cero en la final. Cero cambios mayores de 30° en
  la última ejecución. La batería de 31.552 pasos corresponde a la
  primera revisión y se informa por separado.

### Marcas, pausa y reloj

Se ejercitaron dos giros con y sin interpolar a 24, 30, 60, 72, 90,
120, 144, 165 y 240 Hz sintéticos y dos escalas. En 6.648 controles
de la primera revisión, con tres lecturas por control, se comprobaron
360 eventos de foco, 72 marcas, 216 retornos y 72 descartes. No se
alteró la física al leer. El error angular máximo frente a la referencia
por paso fue 8,17 × 10⁻⁷ grados.

La pausa externa reveló un caso distinto. En 444 + 50 derecha con
un cuarto de paso restante se dibujaban 50,448419°. Si el anfitrión
pausaba y reanudaba el reloj sin dibujar, la siguiente imagen volvía a
51,448419°. Leer durante la pausa sí daba los 47,448419° del último paso.
Se añadió `GameClock.resume_count` para descartar la pareja también
cuando ambas acciones ocurren entre lecturas. Las seis variantes del
revisor y la repetición local del caso con y sin dibujo coincidieron
en 47,448419°. La mezcla se reanuda con un nuevo paso apto.

Al guardar la marca en el paso lateral 40 del mismo giro hay que
restaurar el historial para respetar la cota al paso siguiente. En el
paso 50 se comprueba además la recuperación. El paso único entrega
43,448419°. Un segundo de demora desde el paso 47 ejecuta ocho pasos,
descarta 52 y muestra 27,448419°. Volver a una marca después de una
caída conserva la inclinación. El reinicio manual borra la marca.

### Sensibilidad de los controles

Redondear el peso de mezcla al cuarto más próximo superaba las primeras
pruebas. Se añadieron pesos de 0,10 y 0,37. En el giro 447 + 39 derecha,
con peso de 0,10, se esperan 20,639787° frente a los 18,334649° de ese
mutante. Es un cambio importante sin corte del barrido.

Se ajustaron los oráculos de dibujo de los bloques 107 y 108. Los cinco
casos de corte siguen cotejando las tres matrices, ahora frente a una
sesión directa con los mismos pasos. La comprobación de ventana compara
la misma inclinación en ambos lados de la pared. En la postura de brazo
nulo se mantiene el límite de 60°. En la entrada más corta se calcula el
ángulo necesario a partir del ojo y del centro de la cabeza. Se conserva
el control negativo con la dirección física y sin el personaje.

## Cierre de la fase 27

Se contrastó la [propuesta de cierre](design/fase27-cierre.md) con el
[panel](design/fase27-cierre-panel.md) y se repitieron los casos que
cuestionaban la geometría, las pausas y las marcas. Windows x64, CPython
3.14.5 con GIL. Las pruebas geométricas emplean pasos fijos y tiempos
sintéticos. Las cifras de coste y dispersión están en el
[informe](fase27-informe.md#cierre-local).

### El centro no basta

Con la pose tras 442 pasos al frente y 48 a la derecha, la dirección
anterior de 46,752629° mantenía el centro en cuadro, aunque la esfera
rebasaba el borde inferior. El [banco](../benchmarks/phase27_framing.py)
contrasta la esfera con los seis planos de la matriz del personaje. Para
cada plano se resta al producto del centro por la ecuación del plano
el radio multiplicado por la norma de su normal. Una distancia no
positiva señala el recorte. Los ensayos de regresión además proyectan
los 266 vértices de la malla del pintor y comparan capturas de ventana.

En 447 + 39 y 448 + 40 a la derecha, el primer contacto habría llegado
tarde. La detección adelantada deja el brazo a 5 m hasta el impacto y
permite preparar el dibujo. Se confirmó también el coste visual en giros
sin acortamiento. Ocurrió en cuatro de 42, desde 440 y 441 a ambos lados.
Después de invertir el movimiento en 441 + 54 derecha, el rayo perdió
la pared en el paso lateral 61. En directo la inclinación pasó a 26°,
22° y 18,335°. A 60 Hz interpolados se vio esa secuencia un paso después.

### Maniobras oblicuas y saltos

Se repitió la batería de 27.261 pasos descrita en la revisión anterior.
El punto de partida `a6fb2c4` recortaba la malla en 555. El nuevo
encuadre la mantuvo entera. Se conservaron los ojos, las distancias y
los cortes. Se midieron 29,499768° de entrada máxima en 466 + 53 a la
derecha con avance −0,75. Se contrastaron 2.684.500 lecturas de los
pasos posteriores al primero de cada una de las 416 ramas. No hubo
recortes de esfera. La repetición con la corrección horizontal confirmó
un giro lateral nulo en los 27.261 pasos.

En otra batería se avanzaron 442, 444, 446, 450, 452, 456, 460, 464, 466
y 470 pasos. Desde cada inicio se caminaron 34, 38, 42, 46, 50 o 54
pasos a cada lado. Desde cada una de esas 120 posiciones se probaron
seis ramas de hasta 17 pasos, con parada al perder la partida.

- Con salto inicial, caminar al frente, hacia atrás, invertir el lado
  o seguir en la misma dirección lateral.
- Sin salto, combinar el mismo lado con retroceso o invertirlo y avanzar.

En 10.858 pasos medidos, las posturas con algún vértice fuera pasaron
de 963 a 132 al modificar solo la inclinación. En 128 casos la anchura
mínima proyectada de un vértice ya sobrepasaba el borde aun usando la
profundidad máxima posible en YZ. Por eso se incorporó el giro lateral
de dibujo y se repitió la batería completa. El resultado final fue de
cero recortes de vértices y cero de esfera, con 147 giros laterales y
un máximo de 19,056635°. En las 141 parejas admitidas con giro lateral
en al menos un extremo se repitieron 100 pesos por pareja. Las 14.100
proyecciones mantuvieron todos los vértices dentro. Los máximos absolutos
normalizados fueron 0,977942 en X y 0,990309 en Y, con límite 1.

**Límite de recuperación.** En siete pasos se sobrepasaron los 4° de
salida, todos con corte de la mezcla. El máximo fue 8,947443° al avanzar
444 pasos, desplazarse 34 a la derecha y retroceder 16 saltando al
principio del retroceso. La variación máxima entre dos direcciones de
dibujo consecutivas por paso en las 720 ramas fue de 29,396272°.

### Reloj, marcas y repetición

Antes de la enmienda horizontal se ensayaron 360 inversiones. En 16 se
anticipó una pared sin llegar a acortar el brazo. Se midieron dos salidas
de 4,04854° y 4,00133° por el margen superior. En 80 combinaciones de
cuatro inversiones, cinco frecuencias, dos velocidades y ambos modos se
repitieron 6.576 entregas, incluidas 2.692 interpoladas. No se encontraron
diferencias de estado, orientación o matrices al volver a una marca.

Tras la enmienda se guardó una marca en el salto de 444 + 34 + 11 a la
derecha, con el mayor giro lateral registrado. Se contrastaron 18 pasos
tras el retorno en cada modo y se recuperó la imagen inicial píxel por
píxel en ventana. Forzar el rumbo recto recorta la esfera. El reinicio
borra la corrección lateral y la marca.

### Límites de celda del rayo

Un revisor encontró que prolongar el rayo podía cambiar una colisión
ya existente en `TriangleGrid`. Partiendo de una cara en Z igual a cero,
con altura de foco cero, rumbo 2,7 rad y orientación vertical cero, el
brazo medía cero a 5 m de alcance y 5 m al detectar hasta 6 m. A 2,8 rad
se invertía el resultado. Se reprodujeron 94 discrepancias entre 181
direcciones con origen en la cara y 97 desplazando el origen 10⁻⁸ m.
El radio de búsqueda en doble precisión se redondeaba a la baja al
entrar en la rejilla. Tras redondear hacia el exterior se repitieron
los 362 pares sin ninguna diferencia ni omisión.

En trece planos se ensayaron 3.001 rumbos por plano entre 2,4 y 3,1
radianes. En los 39.013 pares se pasó de 18.850 diferencias a cero.
En otros 3.168 pares se confirmó la igualdad de ojo, brazo y contadores
con reinicios y alternancia de consultas. El filtro de cajas del camino
escalar conservó los resultados en 85.239 rayos frente a la referencia,
incluidos 13.500 sobre geometría desplazada a 10⁴, 10⁶ y 10⁷ m.

Los [casos de regresión](../tests/test_phase27_framing.py) incluyen el
límite de precisión simple que podría convertir una pared de aviso en
un contacto físico, las fronteras de celda, el retorno de la cámara y
la comparación negativa de centro y esfera.
