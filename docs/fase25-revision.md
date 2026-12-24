# Fase 25 · revisión adversarial y refutación

La primera ronda dividió la implementación entre tres revisores. La segunda
contrastó las hipótesis con ejecuciones distintas. El responsable reprodujo
los casos de contacto, inventario y control manual. Un revisor distinto del
autor del hallazgo comprobó las dos geometrías de precisión y orientación.
Las magnitudes de esta tabla son funcionales, con estado térmico sin controlar.
Los tiempos del banco se recogen aparte en el informe.

| Caso | Reproductor y veredicto | Cambio y prueba |
| --- | --- | --- |
| A1, inventario | Dos revisores sustituyeron la colisión del puente por un adorno manteniendo el ID. Confirmado en una tercera ejecución. Quedó 1/7, z=8,184 m e y=−2,007 m | Inventario de cuerpos y fuente. `test_revision_inventario_no_admite_adorno_en_vez_de_puente` |
| A2, orientación | Caja de volumen 8 y otra de −1. Confirmados volumen 7 y dos caras superiores que clasificaban como techo | Auditoría de orientación por componente, con control de cavidad legítima. `test_revision_una_componente_invertida_y_una_cara_degenerada` |
| A3, móvil | Una traslación de 10⁴⁰ m llegó finita en doble y se convirtió en infinito en la matriz de dibujo. Confirmado | Límite de representación antes de construir la malla. `test_revision_geometria_que_no_cabe_en_float32` |
| A4, camino | En x=10⁸ m una cinta de un metro tenía sólo dos posiciones distintas y dos caras degeneradas. Confirmado | Validar el ancho después de trasladar en precisión simple, misma regresión que A3 |
| A5, visual | Cubo más cara [0,0,0]. El informe declara 12 válidas, una degenerada y estanqueidad. Confirmado | Exigir cero caras degeneradas en cada sólido declarado, misma regresión que A2 |
| C1, velocidad | Una regla de otro tipo activaba fricción global NaN y devolvía tres NaN. Con −1 aceleraba de 1 a 1,30 m/s. Confirmado | Validación antes de consumir el desplazamiento. `test_revision_friccion_rechazada_antes_de_transporte` |
| C2, contacto | Un cuadrado de dos tipos en x=0,0001 y 0,0002 daba 3 en el vectorizado y 4 en el escalar. Confirmado. En x=0 y 0,001 coincidían | Desempatar con distancia cuadrada en doble y luego fuente e índice. `test_revision_borde_de_material` |
| C3, rayo | Un rayo por la diagonal interior devolvía infinito a 1,568081 m de la superficie. Confirmado | Margen baricéntrico 10⁻¹². Prueba de diagonal, vecino exterior y 512 rayos contra el camino vectorizado |
| C4, cápsula | La prueba heredada U7 invirtió los extremos. La distancia cuadrada pasó de 0,090000 a 0,152344. Confirmado | Ordenar los extremos y acotar el atajo al eje vertical. Se conserva la prueba heredada |
| J1, salto | Saltar en el paso 24 acabó en la muralla con 1,035 m de transporte y 0/7 hitos. Confirmado en 720 pasos | Meta manual por posición, apoyo y transporte. Las sondas de la ruta automática siguen siendo obligatorias. `test_revision_salto_en_modo_manual` |

Control adicional del revisor de física con semilla 45. En 5.000 triángulos
con el eje vertical ordenado y la cara bajo el segmento, el atajo frente al
cálculo completo produjo cero errores de distancia cuadrada superiores a
10⁻¹⁰ y un máximo de 3,55·10⁻¹⁵. Este control no cubría la inversión de U7.

La ventana de la demo conserva un destino de profundidad de tamaño fijo. La
revisión comprobó con una ventana simulada de 900×900 que reutilizar el aspecto
1280×720 daba un factor horizontal de 0,5625. El valle abre la ventana con
tamaño fijo. El cambio de tamaño del juego anterior queda fuera del alcance.

Controles destructivos sólo en memoria o en directorios temporales. El GLB
publicado conserva el puente, la balsa y los materiales físicos.
