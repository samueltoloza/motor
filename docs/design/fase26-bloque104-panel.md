# Bloque 104 · Panel y refutación previa

Tres jueces sobre `373d769`. CPython 3.14.5, sin GPU, estado térmico
sin controlar. Las reproducciones deterministas de precisión y bloqueo
se repitieron por separado antes de adoptar las siguientes decisiones.
Los perfiles preliminares sólo orientan la implementación. El coste se
volverá a medir en serie. Rige el [diseño](fase26-bloque104-v1.md).

## Terreno

- En la escena de C14 hubo 31.830 y 31.829 alturas distintas del cálculo
  directo en las dos primeras posturas. Errores máximos de 1,327 y
  1,148 mm. En la última celda de una rejilla de 2 × 1.025 con desnivel de
  500 m, a 1.023,99997 téxeles del origen, el error llegó a 15,533 mm.
  Calcular una sola vez las coordenadas en doble precisión y convertir
  únicamente la fracción local a precisión simple.
- En 1.024 fronteras multiplicar por el inverso en lugar de dividir eligió
  47 y 152 celdas distintas con téxel de 0,1 y 0,7. Comparar las celdas
  recortadas igual que en el cálculo directo. Seis agentes quietos en los
  bordes dieron 6, 3 y 3 recargas en vez de 6, 0 y 0.
- Dos perfiles por línea de 100 pasos móviles situaron el cálculo repetido
  de fracciones en 727–740 µs de mediana. Eliminar el trabajo duplicado,
  las máscaras temporales de longitud completa y la copia final. Conservar
  la interpolación bilineal por paso incluso sin cambio de celda.
- El control existente pasó en dos de dos repeticiones al poner a cero
  las 32.000 alturas del paso 45, con error máximo de 29,482 m. También
  aceptó 32.000 recargas en vez de 978. Verificar cada postura y el número
  de cambios de celda con una referencia independiente fuera de la medida.
- Conservar los dos criterios de tiempo. Exigir ocho corridas del criterio
  de movimiento original para revisar el fallo esperado, como en la fase
  21. No alterar la semilla, los 300 pasos, el p50 global, el suelo o la
  comparación pareada de 20 rondas con los agentes quietos.

## Recursos

- Con dos órdenes de envío, retener el registro del error del GLB roto
  impidió publicar el sano aunque la lectura había terminado. Cuatro de
  cuatro bloqueos del panel y dos de dos en la refutación. En ésta el
  sano siguió en espera tras 200 sondeos y 1.128–1.147 ms. Sin retención
  quedó listo en dos sondeos y 5,434–5,685 ms. Se ha reproducido un
  mecanismo suficiente. Falta evidencia para identificarlo como la causa
  de la incidencia histórica.
- Compartir dos trabajadores de carga con dos escrituras lentas de log
  dejó esperando una tarea sana en dos repeticiones. Con un trabajador
  separado terminó en ambas. Conservar la excepción y su traza, publicar
  primero el resultado, separar los diagnósticos del bucle de E/S y de
  los trabajadores de carga. Acotar los diagnósticos pendientes y hacer
  visible cualquier pérdida sin perder resultados de recursos.
- Con una retención de 250 ms, un cierre con plazo de 25 ms tardó 251 y
  263 ms al intentar escribir sobre el mismo manejador. El apagado debe
  respetar el plazo incluso si ese manejador continúa ocupado. Mantener
  la propiedad y el apagado explícito del hilo de E/S.
