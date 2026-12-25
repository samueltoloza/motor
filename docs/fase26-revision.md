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

## Bloque 100 · Mando

Tres revisores contrastaron la implementación con el [panel
previo](design/fase26-bloque100-panel.md). Se usaron entradas controladas,
sin mando físico ni GPU en los reproductores de revisión. Estado térmico
sin controlar. La ventana con dibujo real se probó en la integración.

| Caso | Resultado antes de corregir | Refutación y decisión |
| --- | --- | --- |
| Sostener el avance durante pausa voluntaria, reinicio o caída | Tras nueve pasos antes y después de la transición, la diferencia con W era 0,310022 m en pausa y 0,2316 m al reiniciar o caer. Al soltar y volver a pulsar, 8/8 casos coincidían | Se reprodujeron las tres diferencias. Mantener las direcciones como en teclado. Exigir el centro tras una suspensión de seguridad |
| Volver con Start, pausar con P antes de avanzar y reanudar con P | Se atribuía a Start una vuelta con dos pasos en 2/2 repeticiones. El control sin paso final sí quedaba incompleto | Una segunda pausa antes de ver progreso anula la vuelta. Cubierto con siete muestras y con control de reanudación directa |
| Forzar la intención de Start sin dispositivo | El informe acreditó una vuelta con cero muestras conectadas | Contrastar conexión, habilitación y pulsación de Start del dispositivo. La inyección falsa da fallo |
| Sustituir A por pulsación y liberación de espacio en el mismo ciclo | Se aceptaban las 588 muestras porque no quedaba ninguna tecla retenida | Verificar también los flancos de teclado en el brazo del mando. El sabotaje se rechaza en el paso 13 |
| Aplicar cero y dos pasos a los tres recorridos a partir del paso 21 | 284 muestras vacías y 284 dobles por brazo dieron una traza común y una meta aparentemente válida | Comprobar índice de paso físico y reloj en cada muestra. La primera irregularidad se rechaza en el paso 21 |
| Mantener una vista permanente de los ejes en `Gamepad` | Fallaron cuatro copias o serializaciones de dos fuentes. Al reemplazar el array, un eje bruto de 0,59 podía leerse como cero | Retirar la vista del objeto público y comprobar la copia independiente. Las vistas reutilizadas del juego sólo existen en su adaptador local |

La refutación independiente produjo seis pruebas fallidas en 4,72 s y
otras dos en 2,15 s antes de corregir. Después pasaron **168 pruebas en
39,09 s**, con `--hardware`, incluidos los ocho casos y las suites de
entrada, jugabilidad, fase 26 y bloque 99.

Los revisores realizaron también los siguientes controles.

- 16.384 combinaciones de WASD, cruceta y palanca sin diferencias superiores
  a 10⁻⁷ con el cálculo independiente del vector. 4.500 muestras del adaptador
  de plataforma con llamadas nativas simuladas (semillas 9, 26 y 100) sin
  divergencias de pulsaciones, ejes o conexión frente a `6d67e7c`.
- 600 secuencias con 120 órdenes de liberación para cada una de cinco
  formas de interrupción. Cero pasos, descartes u órdenes imprevistos.
  Una consulta por ciclo visible y cero en los 360 ciclos ocultos.
- Con el bucle del juego, reloj y ventana simulados, 589 dibujos por
  recorrido para 588 pasos, 46,062 m, 100 de vida y cero diferencias entre
  teclado, palanca y cruceta. Se contaron 0, 589 y 589 consultas al mando.
  La muestra inicial en reposo permite aceptar la primera orden. Mantener
  la palanca inclinada desde la conexión impide que se active hasta soltarla.
  La consola identifica los hitos como sondas de la ruta automática cuando
  se juega a mano, pues se puede llegar al patio sin tocarlas todas.
