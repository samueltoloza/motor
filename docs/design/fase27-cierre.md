# Fase 27 · Diseño de cierre del movimiento visual del valle

Una sola entrega para el alcance pendiente sobre `a6fb2c4`. Se conservan
los resultados anteriores como referencias. El [informe](../fase27-informe.md)
registra 52 posturas con parte de la cabeza fuera en los 48 giros, 36 de
ellas en las 74 posiciones más próximas. En los otros 50 giros son 49.

## Propuesta al panel

El centro puede estar dentro y el borde inferior de la esfera salir del
cuadro. Usar su radio de 0,34 m y la distancia al centro en YZ para
calcular el ángulo que ocupa. Aplicar un margen geométrico al control de
inclinación, sin modificar el ojo, el cuerpo, la física, el campo de 60°
ni los cortes por oclusión. Al acercarse de golpe la corrección puede
pedir más de 40°. Contrastar una preparación gradual al primer contacto
con la pared frente a esperar a que el brazo sea corto. Verificar los
casos en que esa señal llega tarde. Evitar movimientos de cámara
innecesarios y oscilaciones. Ante límites incompatibles, priorizar el
centro, la continuidad angular y la estabilidad de la ruta libre.

## Criterios de salida de la fase

- Contrastar la proyección de la malla completa y el centro en los dos
  grupos, en pasos y mezclas. Reducir el recorte en ambos y buscar cero
  en los 98 giros. Informar cualquier caso residual y su causa. Mantener
  el centro en 529.200 dibujos, los 49 y 50 cortes y el control de pared.
- Comprobar el cambio por paso y por dibujo a 24, 30, 60, 120 y 144 Hz.
  Mantener entradas por debajo de 30° y la recuperación ordinaria de 4°
  por paso en los giros. Medir entradas oblicuas, salidas y pausas.
- Preservar los siete hitos en 585 pasos, las tres matrices de la ruta
  libre, las marcas, el reloj, la balsa, el salto, el mando simulado y
  el funcionamiento con y sin extensión de cámara. Validar en ventana.
- Medir el coste en CPU con calentamiento, cinco rondas pareadas AB/BA,
  dispersión, p50, p99 y perfil independiente. Revisar cualquier aumento
  mediano superior a 0,01 ms por pareja de encuadre y dibujo o 0,10 ms
  por ciclo al interpolar. Documentar la decisión sobre el modo inicial
  considerando el retraso de un paso y el alcance del servidor.
- Revisar adversarialmente, refutar con pruebas, integrar los resultados
  en el informe de fase y dejar una guía única para medir con GPU y
  mando físicos. Ejecutar el CI completo, guardar el cierre local y
  comprobar el ZIP extraído. Sin publicación hasta indicación expresa.
