# Fase 27 · Bloque 109 · Encuadre y cambios de inclinación

Base local `87bb6db`. El [bloque 108](../fase27-informe.md#bloque-108)
resolvió los obstáculos físicos y mantuvo la cabeza en cuadro con el
brazo por debajo de 0,8 m. La referencia reproducida dejó fuera el centro
de la cabeza en ocho de las 32 posturas de transición, con 859 lecturas
fuera. Hubo 13 cambios de inclinación de más de 30°, nueve al inclinar
hacia abajo y cuatro al recuperar la vista. El máximo fue 41,67°.

## Propuesta al panel

Sustituir la curva que solo conoce la longitud del brazo por un control
del ángulo hacia la cabeza y de la velocidad de inclinación. Mantener
el ojo, el rumbo, el campo vertical de 60°, el rayo físico y la decisión
de la pareja del bloque 107. En el plano vertical YZ el ángulo hacia la
cabeza es el arco tangente de dos argumentos, con la diferencia de
alturas hasta el centro de la cabeza y la distancia en Z. Este centro
está a 0,56 m por encima de la posición del jugador.

Ensayar como objetivo una cabeza unos 15° por debajo del centro de la
imagen al acercarse, con la inclinación limitada entre la normal del
valle y 60°. Dejar la vista normal en la ruta libre. Limitar el cambio
ordinario a 4° por paso fijo. Si una pared acerca el ojo de golpe, dar
prioridad al encuadre y aplicar solo la corrección necesaria para
mantener un margen respecto al borde vertical. Contrastar un límite
de 27° respecto al centro con la proyección real. Evaluar los instantes
intermedios y ajustar el margen según los resultados del panel.

Guardar las inclinaciones anterior y actual en la sesión, separadas de
la física. Avanzar una vez por paso. Al dibujar usar el mismo peso que
para ojo y cuerpo cuando se admita la pareja. Si se corta, mostrar la
inclinación y posiciones del paso actual. Conservar un único ángulo
de la marca para recuperar exactamente la vista. Nunca acumular por
lecturas ni añadir consultas de colisión. Dejar constancia en el ADR.

## Criterios de salida

- I14. Eliminar las ocho pérdidas de centro y las 859 lecturas fuera
  del cuadro en el intervalo anterior. Mantener los 42 pasos de brazo
  corto y verificar todos los pasos laterales de los 48 giros, con
  100 pesos por pareja. Contrastar los 50 giros impares por separado.
  Usar la matriz del personaje, el plano cercano, una referencia
  geométrica independiente y una captura de ventana con control negativo.
  El centro en pantalla no garantiza la visibilidad de toda la malla.
- I15. Reducir a cero los 13 cambios físicos de inclinación por encima
  de 30° en los 48 giros. Publicar máximos separados de entrada y salida,
  casos que superan el límite ordinario y tiempo de recuperación.
  Medir también lo entregado al dibujar, incluidos cortes. No amortiguar
  el ojo a través de la pared ni alterar la decisión del barrido.
- I16. Reproducir exactamente desde una marca a mitad de la recuperación,
  verificar reinicio, foco, pausa, paso suelto, pérdida de tiempo,
  tandas y lecturas repetidas. Mantener los siete hitos en 585 pasos,
  la física y la ruta automática, incluido el control de 144 Hz. Actualizar
  las referencias de ángulo sustituidas por la decisión nueva con
  oráculos independientes para conservar los controles anteriores.
- I17. Medir sin GPU el coste frente al bloque 108, mismas muestras,
  calentamiento, cinco rondas AB/BA, p50, p99, cocientes, dispersión y
  perfil aparte. Investigar un aumento mediano mayor de 0,01 ms por
  pareja de actualización y dibujo. Revisión adversarial con refutación,
  informe, pruebas de ventana, CI local completo y ZIP sin binarios
  comprobado. Identificadores nuevos en inglés, textos en español.
  Sin publicación ni acceso a GitHub.
