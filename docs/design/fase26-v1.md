# Fase 26 · El tiempo y los controles del Valle del Arco

Apertura por indicación del director, desde `0318146`. La ejecución de V6
en frío con GPU física de la fase 25 sigue pendiente. Se conserva como
verificación independiente y no se atribuyen al PC resultados del servidor.
El trabajo y los commits se mantienen en local.

## Problema y alcance propuesto al panel

En `jugar_valle.jugar` se ejecuta un paso de 1/60 s por dibujo y se duerme
hasta una fecha objetivo. Cuando dibujar tarda 1/30 s la simulación avanza
a media velocidad. La cola del sistema se bombea dentro de `_Pintor.frame`,
después de leer la entrada. Un cambio de cadencia tampoco debe multiplicar
los saltos ni diferir la salida del juego.

96. Conectar el reloj fijo de `engine.core.GameClock` al modo interactivo y
    al recorrido con ventana. Consumir tiempo monótono real, limitar los pasos
    por dibujo con `MAX_STEPS` y distinguir pasos ejecutados de descartados.
    Mantener la integración física por `Partida.paso` y la ruta sin ventana.
97. Sondear eventos una vez antes de leer controles. Movimiento continuo,
    salto por flanco consumido una vez, pausa y reanudación con una tecla,
    reinicio y salida aun sin pasos. La pausa no mueve cámara ni plataforma.
98. Hacer reproducibles las comprobaciones en el servidor con cadencias
    sintéticas, controles de entrada y la geometría real. Publicar dispersión,
    coste y deuda. Mantener el banco de V6 de un paso y un dibujo como
    referencia de coste, independiente del tiempo real del juego.

## Criterios de salida

- T1. En diez segundos a 30, 60, 120 y 144 Hz el reloj debe producir 600
  pasos si no hay límite de recuperación. La ruta debe llegar al mismo paso
  con los siete hitos y la misma traza física que sin ventana. Control
  negativo con un paso por dibujo.
- T2. Un salto pedido en un dibujo sin pasos se conserva hasta el siguiente
  paso y nunca se repite dentro de la tanda. Probar pulsación y liberación
  entre dos dibujos. Los ejes se muestrean para la tanda completa.
- T3. Una pausa larga congela el mundo, cancela la entrada pendiente y
  permite seguir dibujando. Reanudar o reiniciar no recupera la pausa.
  Salir por teclado o cerrar la ventana no ejecuta otro paso.
- T4. Un parón de 1 s en juego activo ejecuta como máximo ocho pasos.
  Se informa de la pérdida. La meta, la caída y el límite de pasos detienen
  la tanda en el instante debido. Incluir prueba de reinicio y de cierre
  de los recursos ante excepción.
- T5. Banco sin GPU con reloj sintético y control pareado frente al paso
  directo. Conservar V1–V7, perfil y pruebas de regresión. Comprobar la
  ruta en ventana y dejar guía para repetir el control manual en PC.

## Límites

No se altera la frecuencia física, la escena, el contenido de las mallas ni
el contrato de guardado. Quedan fuera el editor, una migración completa al
bucle de Engine, la interpolación visual y la grabación persistente de
partidas. Una pausa de GPU no se puede convertir en fotogramas presentados
por medio de un reloj. Se distinguen ambas métricas.
