# Fase 25 · diseño aprobado con las enmiendas del panel

Rige [v1](fase25-v1.md) con estas precisiones del [panel](fase25-v1-panel.md).

- V1. Inventario de ruta independiente, cajas por pareja en coordenadas comunes
  (tolerancia absoluta de 1 mm), traslaciones para móviles. La jerarquía se
  expande al cocinar. El identificador físico es constante por nodo de colisión,
  con uint8 de tipo y uint16 de parámetro. La máscara de degenerados se aplica
  también a ambos canales. Conservar índice local en ambos mundos y publicar en
  el escalar el umbral que realmente usa la fricción.
- V2. Contar también sin decoración. Mismas posiciones, radio y celda en ambas
  corridas, deduplicar por consulta, fuente y triángulo. Contar fuera del reloj.
- V3/V4. Dos umbrales con igual fricción local y fricción global nula. Eventos
  por entrada, hitos con apoyo y transporte real. La intervención del jugador
  no anula la pendiente cuando el contacto dice que resbala.
- V5. Matriz trasladada con el origen real del motor para el pase móvil.
  Contrastar píxeles con cámara fija. Entrada manual y automática comparten tick.
- V6. Separar p99 del tick sin dibujo del coste CPU con emisión de render.
  Publicar la dispersión sobre suelo intercalado y el estado térmico. Si el
  backend o la variabilidad impiden arbitrar un presupuesto, queda explícito.
- V7. C21 acepta sólo los dos redondeos contiguos de 187,516 en el canal verde
  (mantener exactos los otros tres). C14 y audio se vuelven a medir con sus
  criterios originales.
