# Fase 26 · Bloque 103 · Cadencia de dibujo del Valle del Arco

Propuesta al panel sobre `4aae64a`. Una sesión puede ejecutar 60 pasos
físicos por segundo y dibujar la misma postura varias veces. La consola
actual sólo da totales. Antes de cambiar cómo se dibuja interesa poder
medirlo en el PC. Se mantienen los límites de [la fase](fase26-v1.md).
La interpolación visual, la migración a Engine y los cambios de física
quedan fuera. Tampoco se cambia el banco de presupuesto de la fase 25.

## Propuesta

Añadir `--cadencia` opcional a `--ventana` y `--manual`, combinable con el
mando y el informe de interrupciones. Guardar un JSON local independiente
y mostrar un resumen. Usar sólo dibujos confirmados por el pintor. Indicar
qué se mide, adaptador, pasos y descartes. Separar velocidad normal y ¼.
Distinguir los intervalos sin avance físico de los de uno y varios pasos.
Contar el primer dibujo de cada tramo como referencia. Evitar atribuir
a la pantalla física o a la GPU tiempos observados desde el juego.

## Criterios propuestos

- T22. En cadencias sintéticas regulares e irregulares verificar contra
  una referencia independiente el número de dibujos, diferencias de pasos
  y tiempos, incluidos huecos sin dibujo y sobrecargas. Resumen con tasa
  de dibujo, mediana y p99. Control negativo que confunda ciclo y dibujo.
- T23. Pausas, suspensión, desconexión, B, X, reinicio, caída y C/Z no
  mezclan tramos ni producen pasos negativos o saltos falsos. El reloj,
  las órdenes, el criterio del informe de foco y la trayectoria permanecen
  iguales con y sin observación. Los datos insuficientes se identifican.
- T24. Verificar la CLI, la salida de consola y JSON, una ventana real,
  el último dibujo y la salida anticipada. Dejar guía de comparación en PC
  y declarar la diferencia entre las pruebas del servidor y del PC.
- T25. Coste acotado en memoria y sin trabajo de estadística por defecto.
  Banco pareado en serie, sin GPU, con suelo, dispersión y perfil. Probar
  que detecta un observador inoperante. Mantener T1–T21.

Panel previo, implementación individual y revisión con reproductores y
refutación independiente. Informe y commit en local. Sin publicación.
