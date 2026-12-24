# Panel de la fase 26 · antes de implementar

Tres jueces independientes sobre `0318146`. CPython 3.14.5 en el servidor,
sin GPU. Son conteos y distancias con tiempo sintético, sin inferencia de
rendimiento. Estado térmico sin controlar.

1. **Reloj.** Diez segundos constantes a 30, 60, 120 y 144 Hz produjeron
   600, 600, 600 y 599 pasos. A 144 Hz se retrasaron 120 prefijos. El
   responsable reprodujo los 599 también a 24, 48 y 72 Hz. En el panel,
   redondear una sola ULP dejó errores en 149 de 353 cadencias. Un margen
   absoluto de 10⁻¹² pasos en la frontera dio 600 en las 353. Con un
   segundo de parón el reloj entrega ocho y descarta 52, también si se
   reanuda antes de consumir el tiempo de pausa. NaN e infinito dañan el
   acumulador. Validar antes de mutar.
2. **Entrada.** Dos repeticiones idénticas. La orden de cierre y Escape
   sostenido permitieron un paso extra. Pulsar y soltar Escape en el mismo
   bombeo no salió. La siguiente lectura reutiliza el objeto de entrada y
   borra el flanco de salto. Entre cero y un paso se debe guardar el valor
   del flanco. Al crear una partida el ojo está en el origen y el jugador
   detrás del ojo, con w de −21. Iniciar la vista sin paso físico da w de
   5,50331. Este hallazgo lo confirmaron dos jueces y el responsable.
3. **Trayecto.** Al completar por inercia ocho pasos en la última tanda
   se obtiene victoria en el paso 592, con 0,583333 m de error de posición,
   0,073167 m en la balsa y 0,583334 m en el ojo. El primer paso de esa
   tanda ya es la meta. A 30 Hz se anuncian 586 pasos en 293 dibujos.
   El responsable reprodujo además el defecto previo de jugar un paso por
   dibujo. Tras cuatro segundos son 9,399322 m a 30 Hz y 19,399322 m a 60 Hz.

El panel condiciona la implementación a las [enmiendas de v2](fase26-v2.md).
