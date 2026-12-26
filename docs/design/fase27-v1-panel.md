# Fase 27 · Panel del bloque 106

Tres revisiones independientes sobre `0a36c7e`. [Propuesta](fase27-v1.md).
CPython 3.14.5 con GIL, sin ventana, temperatura sin controlar. Los
reproductores usan la física del valle y tiempos sintéticos. Se aceptan
I1–I4 con las siguientes precisiones verificadas antes de implementar.

## Reloj y último paso

El primer juez registró entre los segundos uno y dos de marcha 0, 0, 60
y 84 posturas repetidas a 30, 60, 120 y 144 Hz. A un cuarto de velocidad
fueron 15, 45, 105 y 129. La repetición local dio las mismas cuentas en
cada componente. El cociente de la fracción del reloj se separó del
oráculo racional a lo sumo 7,50 × 10⁻¹⁵. Se acotará la lectura porque
reducir el paso fijo a la mitad con 0,9 pasos acumulados dio 1,8.

La mezcla usa el penúltimo paso físico. Usar el dibujo anterior a 30 Hz
desplazaría al personaje entre 0,00222 y 0,08774 m en la ruta. Recibir
8,5 pasos dejó medio paso válido. Recibir 9 o 60 descartó 1 o 52. Cortar
solo cuando el contador aumente, hasta disponer de otro par válido.

## Cortes y entrada

El segundo juez observó que salir de la ventana, volver y pulsar P
evitaron las tres llamadas a `SesionValle.avanzar`. Se reprodujo con
`Input` en la balsa, paso 480, con restos de ¼, ½ y ¾. Reutilizar el
par al reanudar desplazaría hacia atrás 0,083626 m al personaje, 0,006991 m
a la balsa y 0,083347 m al ojo en las tres series. El controlador debe
invalidar la historia incluso en un ciclo sin dibujo. Las órdenes C, X y Z
conservan el resto. Deben mostrar la postura física. Se confirmó la
llegada anticipada desde 584 con 8,5 pasos disponibles y medio paso de
resto. La imagen final debe mostrar el paso 585.

## Observación visual

El tercer juez confirmó avance y arriba constantes y cero acortamientos
en las 586 posturas de la ruta. El salto introduce la variación vertical
ausente en el recorrido automático. En el paso 480 la repetición midió
0,112917 m en el personaje y 0,014643 m en el ojo. Se contrastará también
una traslación de balsa impuesta al mundo, independiente del guion.

Con 144 intervalos desde los pasos 60 y 460 y ambas velocidades, el
oráculo de interpolación lineal redujo las repeticiones a cero en las
cuatro series. Al mover solo el ojo también quedaron en cero, aunque
las matrices de balsa y personaje se desviaron hasta 0,02777 y 0,07912.
Se compararán las tres posturas y las matrices. El arranque queda fuera
de esa cuenta porque todavía falta el primer par de pasos.
