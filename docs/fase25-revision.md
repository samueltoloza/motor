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

## Segunda intervención sobre 3b81ba6

Tres revisores atacaron el audio, la física y el render. Se intentó
refutar sus casos con pruebas del producto. Las seis pruebas de arranque,
ángulos y actualización de poses fallaron antes de corregir sus causas.
Después pasaron las seis y el control histórico de consumo del transporte.
Los controles funcionales se ejecutaron sin control térmico. Para las
medidas de tiempo y la dispersión véase el [informe](fase25-informe.md).

| Hipótesis | Reproducción independiente y resolución |
| --- | --- |
| Arranque del consumidor | En dos arranques interrumpidos antes de crear el hilo, el cierre intentó esperar un hilo sin iniciar. Un fallo justo después de abrir dejaba un consumidor vivo. Se publica el hilo tras arrancar, se cierran ambos extremos al fallar y se comprueba el reintento. |
| Exceso de mezclas | Con ocho plazas, dos cebados producían diez bloques. Se consumen cuatro anillos sin render y se comprueban 40 mezclas exactas, contando el cebado. También se fuerza un error de mezcla y se verifica su causa al cerrar. |
| Ángulos mutables | Al reutilizar el mismo escalar de NumPy con un giro de π/2, el ojo quedaba a 8,485281 m del esperado. Se guardan los dos valores como números de Python y se contrasta el brazo con una cámara nueva. |
| Inversa obsoleta | Cambiar la coordenada del llamante desplazaba la fuente 10 m sin actualizar la inversa. La vía de doce componentes toma una copia escalar tanto al añadir como al mover. |
| Dos cambios de pose | Mover la plataforma de 0 a 1 y a 2 antes del paso transportaba sólo 1 m. El mundo escalar conserva la pose de la primera escritura hasta consumir el paso. Se comprueban 2 m y cero transporte adicional en reposo. |
| Caja y altura | Semilla 2026, cero discrepancias contra la base en 8.000 búsquedas y 4.000 consultas de contactos, 1.465 con varios contactos. Dos cuerpos, giro de 0,793 rad y 150 pasos sin diferencias entre matriz y traslación. |
| Profundidad interpolada | El control de 10.000 triángulos da error máximo de 2,84·10⁻¹⁴ con perspectiva. Interpolar linealmente supera 0,01 en 9.973. Se añadió la comparación de píxeles PBR con control de escena iluminada. |
| Ventana sin trabajo | Un doble podía declarar un fotograma con cero dibujos. Se contrasta cada fotograma con el número de submallas y se exige una instancia por dibujo. El servidor confirmó 12 + 1 + 3. También se rechazan esperas incompatibles con la duración del fotograma. |
| Falso positivo de máquina | Un adaptador remoto presentado como integrado pasaba el filtro. Se reproduce en prueba y se rechaza. Con dos rondas veinte veces más lentas la mediana por sí sola podía dar verde. El verificador marca la dispersión alta como resultado orientativo. |

Las cuatro anclas de mutación de audio se localizaron una vez cada una.
Las pruebas de arranque fuerzan cebado, apertura y productor activo. El
desplazamiento de azimut se valida con la escena real. La campaña completa
de mutación del juego queda fuera de esta intervención. No se probó el
dispositivo PortAudio de una máquina física.

El primer CI integral de esta intervención dio 2.135 aprobados, una
omisión, cuatro fallos esperados y un fallo en la auditoría de separación
motor/juego. La convención de esa auditoría rechaza los accesos a métodos
privados también en el código del juego. Se ajustaron los dos nombres del
productor y el ancla de C04. Sin cambiar el auditor, pasaron los 15 casos
de separación y del productor. Cada ancla de audio apareció una sola vez.
La comprobación de separación se incluyó también en el script para el PC.
