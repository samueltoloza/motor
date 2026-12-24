# Fase 26 · decisiones de implementación

Rige [v1](fase26-v1.md) con estas precisiones del [panel](fase26-v1-panel.md).

- T1. Conservar el paso de 1/60 s del motor. El margen de 10⁻¹² se expresa
  en pasos y sólo resuelve el borde entero del acumulador. Probar un intervalo
  claramente anterior. Las entradas y resultados intermedios no finitos se
  rechazan antes de alterar los contadores. Conservar el vaciado por exceso
  de ocho pasos.
- T2. El juego toma la muestra tras bombear y evita un segundo bombeo en el
  pintor. Ejes de la última muestra durante la tanda. Se guarda como máximo
  un salto hasta el primer paso, incluso si ya se soltó la tecla.
- T3. Orden de prioridad de cierre, reinicio manual, cambio de pausa,
  simulación y dibujo. P pausa y reanuda. R vuelve al inicio sin pausa.
  Una transición no acumula tiempo ni salto y la vista inicial es válida
  antes de mover el cuerpo. Pausar se indica en la barra de título.
- T4. Probar meta y caída dentro de cada tanda. Al cortar, el contador del
  reloj se ajusta a los pasos realmente ejecutados sin cargar el resto como
  pérdidas por exceso. La pérdida manual permite reiniciar al dibujo siguiente.
  En modo automático cortar por meta, caída o 1.200 pasos. No usar fechas
  objetivo acumuladas para dormir tras un parón.
- T5. La ruta sin GPU conserva su oráculo de un paso por llamada. Contrastar
  los pasos y trayectorias completas, además del tiempo por paso con suelo
  intercalado. El banco y el informe de la fase 25 siguen identificando las
  reservas de hardware. Los monitores de cadencia alta se simulan en pruebas
  deterministas. El rendimiento del PC queda fuera de los datos del servidor.
