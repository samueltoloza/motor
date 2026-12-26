# Fase 27 · Bloque 108 · Brazo de cámara junto a la pared

Sobre `936b0d1`. El [bloque 107](../fase27-informe.md#bloque-107) eliminó
los cruces que introducía el dibujo entre pasos. En 30 de los 2.592 pasos
laterales el ojo físico actual quedaba detrás de la pared. El mínimo
rígido de 0,8 m ganó incluso con un impacto a 0,491 m del foco.

## Decisión propuesta al panel

Permitir `FollowCamera(min_distance=None)` para prescindir del mínimo
rígido solo donde el juego lo pide. Activarlo en la partida del valle,
incluido el modo directo. Mantener el mínimo de 0,8 m por defecto y la
semántica de todos los mínimos numéricos válidos. Aplicar la misma
regla al impacto de la rejilla y al del colisionador escalar. Para
distancia d al primer impacto, restar el menor de `skin` y d/2. Exigir
un margen positivo y finito en el modo nuevo. Si d es cero, conservar
el foco y el sentido de vista incluso con longitud nula. Si el rayo
está libre, recuperar toda la longitud nominal sin arrastrar el recorte.

No cambiar el seguimiento del foco, orientación, simulación, dibujo
por defecto ni la prueba entre pasos. Reutilizar el único rayo físico.
Se evalúa el segmento foco–ojo de S8 a escala del nivel. El volumen del
personaje y del plano cercano, un foco dentro de un sólido, obstáculos
dinámicos y la latencia física de pantalla quedan fuera de la garantía.
Contabilizar cuánto se acerca el ojo y contrastar el encuadre en ventana.

## Criterios de salida

- I9. Reproducir con mínimo rígido las 30 oclusiones y reducirlas a cero
  en las 48 maniobras de 54 pasos. Contrastar con el oráculo de S8 sobre
  toda la malla y con el plano de la sala. Publicar distancias, pasos por
  debajo de 0,8 m y cambios en el número de cortes. Comprobar también
  extremos e interiores dibujados, con y sin interpolación.
- I10. Cubrir ambas consultas, caras en los dos sentidos, mínimo explícito,
  contacto a menos del margen, en el foco, transición de margen y retorno
  libre. Verificar matrices finitas, contadores, repetición desde marca,
  poses tras pausa y equivalencia de la simulación. Mantener I1–I8, los
  siete hitos en 585 pasos y el control negativo de la imagen en ventana.
- I11. Comparar el coste de las dos reglas sobre los mismos datos de juego,
  sin GPU, calentamiento y cinco rondas pareadas AB/BA con p50, p99,
  cocientes, dispersión y perfil separado. Investigar un aumento mediano
  mayor de 0,01 ms por actualización. Ningún rayo adicional por dibujo.
  Identificadores nuevos en inglés en todos los archivos de código.
- I12. Revisión con refutación, informe, decisión, guía de PC, CI local con
  ventana y verificación del ZIP extraído sin extensión nativa. Sin acceso
  a GitHub ni publicación.
