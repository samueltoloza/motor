# Fase 28 · Panel de diseño y refutación previa

Tres revisores sobre la [propuesta](fase28-v1.md) y la base `d3fa1ce`.
CPython 3.14.5, GIL, sin cronometrajes. La comprobación del adaptador
se hizo aparte en Microsoft Basic Render Driver, D3D12 por CPU.

## Lecturas

Con un patrón distinto por fila y columna, tres filas desde Y igual a
uno y anchos 1–4096, el primer juez obtuvo 3.969 lecturas erróneas
en RGBA8, 3.937 en RGBA16F y 3.825 en RGBA32F. La última columna de una
textura de 1.366 devolvió 8 bytes para 12 pedidos. Una lectura directa
con la cola instalada y dispositivo simulado devolvió las 12.288
regiones completas. El codificador recibió pasos de fila alineados.

Se contrastó en el adaptador con enteros consecutivos en una textura
RGBA8 de 1.366 × 5. Para anchos de 1, 65 y 1.366 en el borde derecho el
motor devolvió 8, 692 y 1.536 bytes de 12, 780 y 16.392. El control
interior de 20 píxeles fue correcto. La cola recibió el rectángulo
lógico y devolvió los bytes exactos en los cuatro casos. La captura
de una superficie BGRA de 321 × 187 produjo `IndexError`.

La cola ya alinea y compacta las filas. Usar esa operación con el
rectángulo original y el tamaño lógico de fila. Validar `COPY_SRC`,
conservar la conversión de canales y contabilizar los bytes devueltos
por la cola tanto en las regiones como en las capturas.

## Superficie y ciclo

El segundo juez usó dobles del pintor y la sesión. La repetición con
1.280 × 720, 801 × 601, 0 × 0, 801 × 601 y dos veces 640 × 720 dio
seis dibujos, ninguno redimensionado, una sola textura de profundidad y
cero liberaciones explícitas al cerrar. Rechazar el siguiente frame dejó
la captura anterior. Un fallo de reconfiguración publicó el tamaño nuevo
antes de que la superficie lo aceptara.

Aplicar el cambio al dibujar. Mantener la profundidad durante la
suspensión, reutilizarla al volver al mismo tamaño y sustituirla con
liberación explícita en los demás casos. Invalidar los resultados de la
lectura en cada intento. No saltarse un ciclo de entrada por observar
una dimensión cero. La pérdida de foco sigue teniendo su propia pausa.
Rechazar dimensiones negativas y conservar el tamaño tras un error.

## Proyección

El tercer juez reprodujo el salto de 444 pasos al frente, 34 a la
derecha y 11 más con salto en el primero. Se repitió su medición con la
malla de 266 vértices. Mantener 60° verticales con el aspecto actualizado
dejó fuera 38 vértices a 1.024 × 768, 91 a 720 × 720, 184 a 720 × 1.280
y 39 a 801 × 603 en dibujo directo. Con el semiángulo de la propuesta
se pasó a cero. Congelar la matriz original también oculta los recortes
aunque deforma la imagen. Contrastar la escala por píxel y las cuatro
columnas de cada una de las tres matrices.

El juez comparó 10.530 ternas entre nativa y Python, con la ruta de
585 pasos, nueve tamaños y dos modos. Obtuvo cero diferencias.
Se adopta el campo adaptable en el valle, manteniendo intacta la
proyección anterior de los otros usos del pintor.
