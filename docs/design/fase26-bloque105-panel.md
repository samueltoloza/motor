# Panel del bloque 105 · Acuerdos previos a la implementación

Tres revisiones del [diseño](fase26-bloque105-v1.md) sobre `d1cc567`.
Servidor, CPython 3.14.5, sin ventana y sin control térmico. Las demoras
se inducen para contrastar el orden de las operaciones.

## Recorrido combinado

Dos recorridos llegaron al paso 585 incluso tras desviar al personaje
7,78 mm en el primer paso 481. Volver a la marca del 480 borró la prueba
de ese desvío. Comparar cada una de las 586 posturas históricas con un
paso directo, además de la secuencia de índices. Repetir con los dos
informes activados y desactivados. Usar la entrada del juego y una fuente
de mando controlada. Mantener el control negativo de desviación transitoria.

## Foco y cadencia

- En el juego a un cuarto de velocidad, perder la superficie en el ciclo
  que ejecuta un paso y mostrarlo en el siguiente dio seis informes
  incompletos en seis pruebas. El contraste independiente confirmó las
  tres combinaciones de huecos a velocidad normal y lenta. Conservar el
  avance hasta que se vea. Cortar esa espera en las transiciones.
- En dos repeticiones por dispositivo, ignorar la pausa de P o Start dejó
  pasar 13 pasos en vez de tres con resultado comprobado. Comprobar la
  intención desde el dispositivo, la pausa y la reanudación.
- Saltar la última comprobación del informe de foco, inflar los pasos
  entre dibujos o suministrar un instante ausente o no finito también
  pasó en dos de dos intentos por defecto. Comparar informes con los
  contadores del juego y marcar el fallo sin romper la salida JSON.

## Cargas y terreno

- En tres series de 30 cierres inmediatos quedaron sin resultado 27, 27 y
  26 solicitudes. Con el bucle retenido mediante una señal se perdieron
  cuatro de cuatro en cada una de tres repeticiones independientes. Sin
  avisar al bucle, las cuatro quedaron en cola en las tres repeticiones.
  Contabilizar cada aceptación, incluso si la tarea nunca empezó, y
  comprobar el reintento al reiniciar.
- Denegar el arranque del escritor rompió el cierre en tres pruebas y
  en las dos de contraste. Un manejador lento también bloqueó el cierre
  entre 172,363 y 177,667 ms al pedir 15 ms. En una recarga con registro
  compartido, tres sondeos de 1 ms tardaron 220,716–234,053 ms. Dos
  contrastes con el bloqueo reducido a 160 ms tardaron 165,584 y 165,975 ms.
  Conservar resultados y contadores sin escribir desde el hilo del juego.
- Coincidieron las 186.624 alturas y los recuentos de 22.961, 22.665 y
  22.908 recargas en tres series, semillas 211–213, con escalas, vistas
  invertidas, extremos e invalidación. Mantener la caché y sus criterios.

## Entrega

Las seis guías del 99 al 104 nombran seis archivos distintos. Proporcionar
un solo ZIP y una guía que permita verificar la copia extraída sin Git.
Mantener la prueba en frío antes de los bancos intensivos, y documentar
cómo distinguir un resultado comprobado, uno incompleto y un fallo.
