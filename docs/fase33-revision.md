# Fase 33 · Revisión adversarial

Los revisores comprobaron 500 combinaciones de píxeles, 1.000 formas
de entrada y 2.048 puntos con doce transformaciones y traslaciones de hasta
un millón. El lote y la consulta individual dieron los mismos resultados.
Repetí en tests los filtros, anchos, extremos de tamaño, rutas de respaldo y
empates. El código de compilación devolvía éxito sin fuente. Lo reproduje
con un nombre inexistente y ahora devuelve error. Una instalación sin
extensión sigue siendo válida y se probó anulando la importación en otro
proceso.

La escala 10⁹ produjo normales nulas y 10⁻¹² dio 0,9870838 en Y.
Reproduje ambos casos en dos triángulos. Se rechazan las normales no
unitarias tras el horneado antes de construir la rejilla. Se conservan
las pruebas de reflexión, etiquetas y transporte. Tras estas correcciones
y la especialización SSE2 pasaron 46 casos de PNG y colisión.

El primer control nulo de PNG tuvo una recarga de 1.034 ms. Por ello se
especializó Paeth para cuatro canales y se midieron de nuevo por separado
el kernel y quince recargas completas.
