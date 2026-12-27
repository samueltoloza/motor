# Fase 33 · Panel previo

El panel reprodujo 64 consultas y 256 contactos para 64 placas y tres
cuerpos. El desempate eligió la fuente 1 en ambos apoyos. Con una geometría
distinta repetí 64 consultas, 512 contactos para dos cuerpos y un triángulo.
Hay múltiples entradas por triángulo. Se conserva su orden y multiplicidad.
Confirmé que matrices con NaN y última fila no homogénea pasaban la entrada
rígida. Se exige finitud y forma afín, y tras reflejar la malla se invierte
el orden de los vértices para conservar la orientación de la normal.

El segundo revisor observó que el PNG de 1 × 1 gris admite dos o tres bytes
y rechaza uno. Se conserva la tolerancia del lector. Repetí dos empates
Paeth con resultados 0 y 3 y una media de 192 que exige sumar en entero
ancho. El filtro inválido en la sexta fila señala el índice 5 para los cuatro
tamaños de píxel. Pruebas de valores, sin medición de tiempos.
