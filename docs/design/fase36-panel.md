# Fase 36 · Panel previo

Tres revisores ejecutaron pruebas de entrada, tiempo y cámara. Contrasté
los resultados en el servidor.

- Con diez ciclos a izquierda o derecha confirmé resúmenes idénticos en los
  29 campos de InformeManual. X terminó en −0,286722 y +0,286722 metros.
  El panel también obtuvo dos informes comprobados con interrupción y
  separación de 0,364711 m. Una reproducción debe guardar las órdenes
  efectivas del juego después de aplicar sus filtros.
- En Engine, 0,03 y 0,97 veces el intervalo fijo produjeron 0 y 1 pasos.
  Al convertir intervalos a float32 fueron 0 y 0. Mantener doble precisión.
- Después de seis pasos y medio, la pose y el reloj coinciden con o sin
  flanco de salto. El siguiente medio intervalo da alturas de 0,9 y
  1,0129167 m. El testigo debe incluir el flanco y la fracción.
- En el paso 444 verifiqué balsa de fuente 1 y triángulo 10. Tras marcar,
  avanzar, volver y avanzar, los ciclos 446 y 448 comparten el paso 445
  y 0,020486859 m de transporte. Indexar la cinta por ciclos de pared.
  Verificar después de aplicar el cambio de velocidad del intervalo.

Sin bancos temporales en el panel. Se mantiene el alcance de un solo
subsistema con un consumidor real.
