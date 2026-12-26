# Fase 26 · Bloque 105 · Auditoría de cierre local

Propuesta sobre `d1cc567`. Comprobar juntas las promesas de los bloques
96–104. El [diseño inicial](fase26-v1.md), sus [enmiendas](fase26-v2.md)
y los criterios T6–T29 siguen vigentes. El cierre abarca el código y la
verificación posible en este servidor. Quedan separadas las pruebas en
el equipo del usuario y la publicación, que no se ha autorizado.

## Criterios propuestos al panel

- T30. En un recorrido reproducible sin ventana, combinar cambios de
  cadencia, mandos y teclado, pausa de seguridad, cámara lenta, marca,
  recuperación y paso suelto. Contrastar cada paso ejecutado y la llegada
  con una referencia de física directa. Detectar al menos un defecto
  deliberado aunque el resultado final parezca correcto.
- T31. Auditar las transiciones entre controles y los informes de foco
  y cadencia del bucle real. Contrastar contadores, exclusión de pausas
  y huecos, reinicios y salida con eventos e instantes conocidos. Probar
  que observar no altera la partida y que un informe inválido es visible.
- T32. Revisar los arreglos de estabilidad del bloque 104 bajo presión
  y en los bordes del contrato. Conservar C10 y C14, ambos umbrales y la
  semántica de carga y apagado. Refutar los hallazgos con ejecutables y
  añadir regresiones de los que se confirmen.
- T33. Repetir las comprobaciones T1–T29, bancos de coste y perfilado
  en serie sin GPU. Publicar p99, comparaciones pareadas, dispersión,
  limitaciones y estado térmico. Ejecutar el CI completo con hardware y
  comprobar el ZIP desde una carpeta nueva. Entregar una guía única
  para repetir el cierre en PC, con criterios observables y separación
  entre simulación, renderizado por software y medición en GPU física.

## Límites

Sin nuevos modos de juego, cambio de escena ni relajación de umbrales.
El panel precede a la implementación. Después se realizan la revisión
adversarial, la refutación, el informe de fase y el commit local. Conservar
la deuda identificada y su evidencia. Sin contacto con GitHub.
