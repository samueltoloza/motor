# Fase 26 · Bloque 101 · Cámara lenta y avance de un paso

Propuesta al panel sobre `ee89d92`. Tras integrar teclado y mando, usar el
reloj fijo de la partida para practicar y examinar saltos y transportes sin
cambiar las reglas de la física. La hoja de ruta anterior termina en el
bloque 100. Se mantienen los límites del [diseño de fase](fase26-v1.md).

## Propuesta

- Sólo en modo manual, B en el teclado o el mando alterna entre velocidad
  normal y un cuarto de la normal. Cada pulsación altera la escala a partir
  del próximo intervalo activo, conservando la fracción acumulada y la
  intención de salto. La pausa conserva la velocidad. R vuelve a la normal.
- En pausa voluntaria, X en el teclado o el mando avanza exactamente un
  paso de 1/60 s y conserva la pausa. Aceptar dirección y salto de esa
  muestra. Ninguna pulsación genera una repetición por estar retenida.
  X fuera de pausa y B en pausa se ignoran. Mostrar el estado en el título.
- El cierre, la suspensión por cambio de ventana o desconexión, el reinicio
  y la orden de pausa o reanudación tienen precedencia. La suspensión de
  seguridad nunca permite pasos sueltos. Conservar la coherencia de los
  contadores del reloj, el informe, la meta y las caídas.

## Criterios de salida

- T14. Igualdad de estado físico por paso entre partida normal, lenta y
  pausada con pasos sueltos. Cubrir fracciones e intervalos grandes,
  ráfagas, descartes, cambios de escala, reinicio, salto y final de ruta.
- T15. Entrada de teclado y mando con pulsaciones breves o sostenidas,
  órdenes simultáneas, reconexión y pérdida de foco. Verificar que ni la
  seguridad de T6–T12 ni la ruta automática cambian.
- T16. Verificar el título, el dibujo y los contadores del informe desde
  el bucle real. Una inspección en pausa nunca acredita la vuelta de una
  interrupción. Incluir instrucciones para probarlo en el PC.
- T17. Banco en serie sin ventana, por parejas alternadas con suelo fijo,
  dispersión y perfil. Comparar trabajo equivalente y detectar controles
  negativos que ignoren las órdenes de tiempo. Conservar T1–T13 y C20.

El diseño y los cambios pasan por panel y revisión con refutación.
El mando físico y la fluidez con GPU dedicada se comprueban aparte en
el PC. No se publican cambios por indicación del director.
