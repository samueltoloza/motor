# Fase 26 · Revisión adversarial

## Primer incremento · Bloques 96–98

Tres revisores independientes. Se comprobó primero el comportamiento de
`0318146` en el [panel](design/fase26-v1-panel.md). Después del primer cambio
se intentó refutar las afirmaciones de T1–T5. Las pruebas numéricas usan
intervalos sintéticos o fallos introducidos en memoria, sin inferencia sobre
el rendimiento de una GPU. Estado térmico del servidor sin controlar.

## Reproductores y decisiones

| Hipótesis | Reproductor y resultado | Acción |
| --- | --- | --- |
| Reducir la precisión del acumulador | En 1.440 lecturas a 144 Hz, la escala `np.float32(1)` dio 599 pasos frente a 600. Cuatro intervalos de precisión simple dieron 5 frente a 6 | Convertir intervalo, escala y duración del paso a `float` antes de operar. Comprobar ambos casos |
| Pausa y reinicio admitían tiempo inválido | Con un paso previo, NaN movía el contador de pared de 1 a 2 y al reiniciar borraba la partida | Rechazar el intervalo antes de cambiar la sesión. Verificar por separado que la partida y el reloj se conservan |
| Una traza correcta podía terminar demasiado pronto | Una sesión al doble de velocidad sobrevivía las seis comparaciones de trayectoria. A 60 Hz llegaba en 293 dibujos. El control al 90 % llegaba en 650 y el banco lo aceptaba | Comprobar el paso alcanzado tras cada dibujo y el dibujo exacto de llegada. Exigir el fallo del banco con los factores 0,9 y 2 |
| Un cierre incompleto dejaba recursos vivos | Dos revisores reprodujeron de forma independiente que fallar al crear la RHI dejaba abierta la ventana. Un fallo al crear materiales dejaba también la RHI. Fallar al cerrar un móvil impedía los cierres restantes | Registrar cada recurso al adquirirlo. Cubrir fallo en contexto, tabla, construcción de la pieza y cierre de los tres pases. Comprobar también excepciones de entrada |
| Llegar con la ventana oculta podía parecer un éxito de presentación | Con un doble que omite todos los dibujos, la simulación llega a meta igualmente | Publicar ciclos de ventana y dibujos emitidos por separado. La comprobación real de imagen exige una escena no uniforme e idéntica en dos dibujos en pausa |

La primera ejecución de refutación dejó ocho pruebas de regresión en rojo.
En la siguiente, dos pruebas de liberación seguían fallando porque el doble
de superficie simulaba un formato de profundidad. Se usó el formato de
color real `RGBA8_UNORM` para alcanzar las rutas de error correctas. Después
pasaron los cuatro sabotajes de recursos y los dos del banco.

## Controles y límites

- El juez del reloj comparó 42.255 prefijos con aritmética racional en 15
  frecuencias y nueve escalas. Cero diferencias en pasos y contadores para
  los escalares nativos. Las 353 frecuencias de la regresión integrada se
  comprueban con intervalos constantes a escala 1.
- Dos ejecuciones de la secuencia W, salto breve, pausa de 36 s, P y R
  juntos y cierre dieron 11 sondeos, diez intentos de dibujo, cuatro pasos,
  un salto y cero descartes. Escape breve y cierre prioritario dieron cero
  pasos extra. El contador del reloj mantiene los 52 descartes de un parón
  de un segundo incluso si luego se reinicia la partida manual.
- Una pulsación en el primer paso de la partida, antes de adquirir apoyo,
  no hace saltar al personaje. La entrega del flanco en el siguiente paso
  respeta la misma regla de apoyo que el modo directo. No hay salto
  automático almacenado hasta el aterrizaje.
- Al restar marcas absolutas flotantes, un intervalo representado justo
  por debajo del paso puede retrasar un dibujo. Con origen de un millón de
  segundos se observaron 280 prefijos retrasados entre 600 a 60 Hz. La suma
  al cabo de diez segundos sí dio 600. La garantía por prefijo se refiere
  exclusivamente a las cadencias sintéticas con deltas constantes.

## Bloque 99 · Interrupciones

Tres revisores contrastaron T6–T9 con los casos del [panel de
diseño](design/fase26-bloque99-panel.md). En el servidor se usaron
intervalos y eventos inyectados, en su mayoría sin ventana. Estado térmico
sin controlar. Las cifras siguientes son conteos funcionales.

| Prueba de refutación | Qué fallaba en la primera implementación | Corrección comprobada |
| --- | --- | --- |
| Una segunda interrupción coincide con Escape breve o cierre de ventana | Ambas salidas publicaban una vuelta completa e ignoraban la nueva pérdida. Dos repeticiones por salida del revisor y ambas variantes reproducidas en el bucle | Observar el último sondeo sin añadir un paso ni un dibujo. La segunda interrupción deja el resultado incompleto |
| Vuelta completa, R y nueva interrupción antes de avanzar | Una vuelta de dos bastaba para obtener éxito | Contar todas las interrupciones. Sólo se admite la activación inicial sin referencia previa y se exige al menos una vuelta posterior completa |
| Cambiar la orientación de cámara o alterar la vida sólo durante la espera | Se omitían los vectores de orientación. La secuencia 100, 99, 100, 100 de vida escapaba a la comparación en los extremos | Comprobar cada muestra suspendida y la reanudación, con copias de los vectores de cámara |
| Dibujo antiguo, vacío o contador que salta de cero a dos | Cuatro objetos de estadísticas con cero dibujos y cero instancias acreditaban la vuelta | Exigir un incremento unitario para contar un nuevo dibujo y estadísticas positivas. Sin dibujo no se acredita el progreso |
| Cupo lleno, P breve o soltar W y volver a pulsarla | Con 512 eventos previos se perdía P y una dirección podía seguir bloqueada | Reservar ambos flancos de las teclas elegidas por el juego. Cubrir el cupo lleno con y sin prioridad |
| Fallo en el séptimo registro de la ventana | Seis funciones seguían vinculadas a la entrada a medio construir | Los seis registros quedan inertes, sin instalar valores nulos |
| Entregar un intervalo inválido durante la interrupción | Se aceptaba NaN en cuatro estados de suspensión o retorno | Rechazar NaN, infinito y tiempos negativos antes de modificar el estado |
| Alternar cero y dos pasos | Tras el primer paso, 292 muestras de cero y 292 de dos alcanzaban el mismo final con 585 muestras | Exigir un paso por muestra y brazo, fuera del cronómetro. Rechazar también un informe que pierde los 585 dibujos |

La primera ejecución independiente reunió ocho casos en rojo en 4,14 s.
Las dos orientaciones, el reinicio intermedio, las dos formas de salir,
el tiempo inválido, el registro parcial y el banco alterado quedaron
cubiertos. Tras las correcciones pasaron **100 pruebas en 31,33 s** en
`tests/test_bloque99.py`, `tests/test_input.py` y `tests/test_fase26.py`
con `--hardware`, incluidos los controles adicionales de la tabla.

El revisor de entrada exploró 1.364 secuencias de actividad. Antes de la
corrección de prioridades también contrastó 145.187 eventos sin Escape en
420 muestras con `32f7a3d`, sin diferencias en las entradas previas. Otro
revisor ejecutó once secuencias por el bucle con ventana simulada, nueve
completas y dos interrumpidas por un reinicio, todas con cero descartes
y cero dibujos en segundo plano. La prueba con superficie real usó eventos
controlados. El teclado físico y Alt+Tab siguen pendientes en el PC.
