# Fase 37b · Revisión adversarial y refutación

Tres revisores ejecutaron pruebas sobre la extensión compilada.
Los [casos de regresión](../tests/test_phase37b.py) se ejecutan también
en el trabajo de Windows de la matriz de plataformas.

## Fallos reproducidos y corregidos

- Un mundo derivado que devuelve cero contactos en `detect()` perdía
  ese comportamiento. La refutación con una esfera a 0,4 m arrojó
  Y de 0,39795625 m en Python y 0,43911875 m con el paso nativo.
  Un cuerpo que anula la inercia inversa terminó con 1 rad/s en Y
  frente a 0 en Python. Se conservó el recorrido anterior para tipos
  derivados. Tras corregirlo se obtuvo 0,39795625 m y 0 rad/s en
  ambas vías. La retirada del último cuerpo derivado rehabilita el lote.
- Dos esferas en Y igual a ±10³⁰⁸ m producían cero contactos en Python y
  una excepción en C al desbordar la resta. Ahora se descartan los
  pares separados en Y o Z antes de calcular la norma. La comparación
  estricta conserva el contacto tangente. La misma reproducción dio
  cero contactos en ambos mundos.

## Comprobaciones adicionales

- El revisor de geometría comprobó 63.588 contactos en 1.200 mundos
  con empates de barrido, estáticos y rotaciones cercanas al umbral de
  paralelismo. Una repetición independiente con 200 mundos, planos
  inclinados, siete sólidos y dos uniones confirmó la geometría y el
  orden de 10.409 contactos frente a `detect()`.
- El revisor de precisión comparó 1.200 pasos en 240 mundos con fuerzas,
  giros, cajas, esferas y uniones. En la refutación se contrastaron 500
  pasos en 100 mundos entre Python y C, con rotaciones aleatorias,
  pivotes o distancias, posiciones del orden de 10⁶ m y giros iniciales
  de hasta 150 rad/s por eje. Cero diferencias de estado o de anclajes.
- Las pruebas cubren los umbrales de separación de 0,9 y 1,1 nm,
  la subdivisión del giro cerca de 15 rad/s, cambios de índices, contactos
  coincidentes y crecimiento del búfer. Una trayectoria de 180 pasos
  de la figura compara posición, velocidad, giro, cuaternión, ejes,
  fuerzas, pares, contactos y errores de articulación con la referencia.
- El revisor del banco confirmó que la versión anterior de la extensión
  sigue resolviendo impulsos y que el banco exige el nuevo símbolo.
  Se comprobó también la ruta sin extensión. No se ejecutaron pruebas
  con GPU física ni se midió el rendimiento en otros procesadores.
