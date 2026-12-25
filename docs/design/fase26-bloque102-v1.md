# Fase 26 · Bloque 102 · Marca de práctica en el Valle del Arco

Propuesta al panel sobre `b432dfb`. La hoja de ruta anterior termina en
el bloque 101. Tras la cámara lenta y el paso suelto, permitir que el
jugador repita una maniobra desde la misma postura sin tener que recorrer
el valle entero. Mantener los límites de la [fase](fase26-v1.md). Una
marca local y volátil, sin archivos de partida ni grabación de entradas.

## Propuesta

- En manual, C o LB captura el estado actual y deja la partida en pausa.
  Una nueva marca sustituye a la anterior. Z o RB vuelve a la marca en
  pausa incluso si se ha reiniciado automáticamente tras una caída. R o Y
  reinicia y borra la marca. No se puede marcar una caída. Volver sin
  marca no interrumpe el juego.
- Atender primero la salida, la suspensión de seguridad, R y la pausa.
  La marca o vuelta válida consume la muestra sin tiempo de recuperación,
  salto pendiente ni movimiento. Ignorar las órdenes de práctica en
  segundo plano y durante la espera de seguridad. Mostrar en el título
  cuál es el paso marcado. Mantener disponible X para inspeccionar.
- Conservar el estado que determina el siguiente paso, incluidos contacto,
  transporte y amortiguación de cámara. Compartir sólo recursos reutilizables
  del nivel. El marcador no puede alterar la cronología de ciclos de pared
  ni el total histórico de descartes o trabajo ejecutado.

## Criterios observables

- T18. Restaurar repetidamente desde la balsa, en vuelo y sobre superficies
  con efectos. Igualdad exacta de la trayectoria frente a un control sin
  desvíos, desde la captura hasta la meta con las mismas órdenes. Incluir
  un control negativo que omita el estado de transporte. Sin reconstruir
  la geometría para marcar o volver.
- T19. Prioridades de teclado y mando, botones retenidos, pérdida de foco,
  desconexión y reinicio. Verificar pausa voluntaria, cámara lenta, paso
  suelto, cancelación de salto, caída y contadores de tiempo.
- T20. Informe y presentación en el juego. Distinguir vuelta, reinicio y
  pasos físicos, conservar el criterio de cambio de ventana y comprobar la
  imagen en una ventana real. Incluir guía para el PC.
- T21. Verificar el camino manual anterior, medir en serie el coste de marcar
  y volver con controles pareados, suelo, dispersión y perfil. Demostrar
  que el banco descubre un retorno incorrecto. Conservar T1–T17.

Panel previo y revisión adversarial con reproductores. La prueba física
en PC permanece separada. Commit sólo local por petición del director.
