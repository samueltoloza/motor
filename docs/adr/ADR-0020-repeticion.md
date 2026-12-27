# ADR-0020 · Repetición de partidas del Valle

Decisión de la fase 36.

## Decisión

El consumidor es la prueba de juego manual del Valle. Alguien que informe
de una trayectoria distinta tras reconectar un mando debe poder repetir
la simulación en el servidor. Se guarda una cinta local de órdenes y se
verifica cada ciclo. Esta es la única ampliación de subsistemas de la
fase. La interfaz del motor es independiente del Valle.

`engine.runtime.ReplayTape` recibe un identificador de 16 bytes y un ancho
de orden entre 1 y 4.096 bytes. El juego decide cómo serializar sus mandos
y qué estado comparar. `record` recibe el intervalo efectivo, los bytes de
orden y los del estado final. `play` suministra las órdenes a `apply`,
mantiene el `update` original y compara los resultados de `observe`. La
presentación y el modo sin reloj fijo reciben el mismo intervalo que los
controles. Con GameClock la simulación mantiene su paso fijo y sus reglas
de reanudación.

## Contrato de archivo

Little endian. Cabecera ARCORPL1, identificador, tamaño de orden uint16 y
número de ciclos uint32. Cada registro contiene segundos float64, CRC32 de
estado y la orden completa. El CRC32 final cubre cabecera y registros.
Se valida la longitud y el intervalo de 0 a 86.400 segundos. El límite de
32 MiB se aplica a los registros. La grabación en memoria evita E/S durante
la partida. Al salir se crea un archivo exclusivo. Si el proceso termina
abruptamente antes del guardado, se pierde lo capturado. Los controles
de integridad sirven para detectar errores accidentales. Usar grabaciones
de procedencia conocida.

El Valle usa la versión de reglas VALLEY01, el CRC32 del GLB y el modo de
juego. Un cambio incompatible de reglas debe actualizar el identificador.
La orden ocupa 18 bytes, dos ejes float64 y una máscara uint16 con
acciones o transiciones de interrupción, espera y reanudación. Se graba
después de combinar y filtrar las entradas. No se guardan textos tecleados,
modelo del dispositivo, vídeo ni capturas de pantalla.

En cada ciclo, tras aplicar la escala, se comparan reloj y fracción,
pasos y descartes, pausa, salto pendiente, marca y escala de la reserva,
estado terminal, progreso, vida, pose, velocidad, distancia, balsa,
contacto y cámara simulada. Los valores espaciales se redondean a
unidades de 10⁻⁵ antes del cálculo del testigo. Dos valores a lados
distintos de un umbral pueden discrepar aunque la distancia sea menor
que esa unidad. La primera discrepancia se informa en ciclos desde 1.

## Alternativas y límites

Una foto final pierde la causa del cambio. Una serie de posiciones
ocultaría los fallos de simulación. Los ciclos de pared permiten
reproducir un paso de simulación varias veces al volver a una marca.
La cinta reproduce decisiones y física, sin reconstruir callbacks de
hardware ni la interpolación visual. El testigo cubre campos seleccionados,
no todo el estado interno del motor. No se promete determinismo de coma
flotante entre todas las arquitecturas. La verificación permite descubrir
esas diferencias. No hay subida automática, cuenta ni analítica externa.
