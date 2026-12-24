# Fase 26 · Bloque 99 · Interrupciones de la partida manual

Propuesta al panel sobre `32f7a3d`. La fase anterior dejó reloj, controles y
verificación sintética en los bloques 96–98. Este incremento se concentra
en el tiempo que transcurre mientras el usuario cambia de ventana. Mantiene
los límites del [diseño de fase](fase26-v1.md). La medición de la fase 25
en el PC y la autorización para publicar siguen pendientes.

## Objetivo

Cambiar de aplicación durante un salto o un trayecto en balsa debe conservar
la partida. La escena se detiene al perder el foco o minimizarse. Al volver
se muestra la partida en pausa y se espera una pulsación de P para continuar.
No se reanuda sin una orden del jugador. La versión automática conserva su
uso como banco desatendido.

## Diseño propuesto

- La capa de plataforma publica el estado inicial de la ventana y los cambios
  relevantes en la muestra de entrada. Registrar una interrupción aunque el
  foco salga y vuelva durante un único bombeo. Respetar los flancos y las
  liberaciones de los demás usuarios de `Input`. Evitar consultas nativas
  repetidas por dibujo.
- El valle consume el aviso antes de la simulación manual. Diferenciar pausa
  voluntaria, interrupción y retorno. La entrada previa no puede provocar
  un salto, reinicio o movimiento al regresar. No dibujar en segundo plano
  ni esperar activamente. Se sigue atendiendo la salida.
- Instrumentación opcional del juego real para la comprobación en PC. Al
  salir, generar un resumen local sin pulsaciones crudas ni datos personales.
  Incluir tramos de suspensión, pasos, descartes, reinicios, dibujos,
  adaptador y causa de salida. Distinguir cobertura incompleta de éxito.
  Mantener separado el banco de coste de F25.

## Criterios falsables

- T6. Al partir sin foco o minimizado, perderlo y recuperarlo, incluso en
  una sola lectura, no se ejecutan pasos ni se acumula tiempo de recuperación.
  Cubrir anidamiento de eventos, cola saturada y pausa manual previa.
- T7. Durante un cambio de ventana, posición, cámara, balsa, vida y apoyos
  no cambian. Un salto pendiente se descarta. R, P y movimiento previos a
  la vuelta no pueden reactivarse inadvertidamente. Un P nuevo reanuda sin
  deuda. Cerrar o pulsar Escape sigue teniendo prioridad.
- T8. Validar el informe contra el bucle con acciones sintéticas y con
  ventana. Un informe de una sesión sin pérdida de foco o que termina sin
  reanudar no acredita la prueba manual. No se publica nada fuera del equipo.
- T9. Conservar la trayectoria de la ruta automática, T1–T5 y los consumidores
  previos de la entrada. Medir en serie el coste incremental sin GPU, publicar
  control y dispersión, añadir instrucciones concretas para el PC y someter
  el bloque a revisión con refutación antes del commit local.
