# Fase 28 · Ventana y encuadre adaptables del Valle del Arco

26 de diciembre de 2026 · Base local `d3fa1ce` · Windows x64,
CPython 3.14.5 con GIL y extensión nativa de cámara.
Microsoft Basic Render Driver, D3D12 por CPU.

Al no haber un alcance posterior fijado en la hoja de ruta, se eligió
extender la comprobación de encuadre de la fase 27 a ventanas de varios
formatos y cerrar la deuda 61 de lectura de píxeles. El cambio se entrega
como una sola fase local. La publicación queda pendiente de autorización.

[Diseño](design/fase28-v1.md) · [Panel previo](design/fase28-panel.md) ·
[Decisión](adr/ADR-0012-ventana-valle.md) · [Revisión](fase28-revision.md) ·
[Prueba en PC](fase28-pc.md).

## Uso

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --resolucion 801x603 --cadencia
```

El tamaño inicial sigue en 1280 × 720 y el modo directo sigue por
omisión. Se puede añadir `--interpolar`. Se admiten tamaños iniciales
de 1 a 8192 por eje en el modo manual y la ruta automática con ventana.
El pintor sigue la dimensión física tras el sondeo. Las tres matrices
comparten el mismo encuadre y la profundidad se sustituye al cambiar
el tamaño válido. Un eje nulo permite seguir procesando entrada sin
presentar imágenes. La pérdida de foco conserva la pausa manual.

## V1 · Lecturas en el borde derecho

La extensión de la región pedida para alinear filas perdía píxeles.
Con una textura de 1366 × 5 de enteros consecutivos se leyó desde la
segunda fila durante tres filas. El adaptador devolvió los mismos bytes
que la matriz de referencia tras la corrección.

| Ancho leído | Bytes pedidos | Antes | Ahora |
| ---: | ---: | ---: | ---: |
| 1 | 12 | 8 | 12 |
| 65 | 780 | 692 | 780 |
| 1366 | 16.392 | 1.536 | 16.392 |
| 20, control interior | 240 | 240 | 240 |

La captura completa de 321 × 187 pasó de una excepción de índice a
240.108 bytes RGBA exactos. También se leyeron 65 columnas y una sola columna
en el borde derecho. En CPU se comprobaron 36.864 regiones de textura
con tres orígenes por ancho de 1 a 4096 y tres formatos, además de
78 capturas de superficie RGBA y BGRA. Se contabilizan los bytes
compactos recibidos de la cola. La alineación interna de la copia
corresponde a wgpu.

## V2 · Superficie, profundidad y dibujos

Se alternaron 1280 × 720, 801 × 601, tamaño cero, 801 × 601 y dos veces
640 × 720. En seis ciclos se terminaron cinco imágenes, se contaron
dos cambios visibles y se crearon tres profundidades. Se destruyeron
las tres una vez cada una, incluida la última al cerrar. La restauración
tras área cero reutilizó la profundidad anterior. El caso de superficie
no disponible quedó sin captura anterior ni dibujo inventado.

La prueba con ventana, en ambos modos de movimiento, reprodujo el salto
junto a la pared. Pasó por 641 × 359, 801 × 603, 640 × 480, 301 × 501,
491 × 491, 997 × 401 y de vuelta a 641 × 359. Se pidió 777 × 555
antes de 801 × 603 sin dibujar entre ambas peticiones. En cada imagen
se comprobaron las dimensiones efectivas de profundidad, superficie y
captura, las tres matrices, 16 llamadas de dibujo y cero creaciones
dentro del frame. La primera y la última captura coincidieron byte por
byte. El siguiente dibujo ordinario conservó la profundidad y añadió
cero bytes de lectura.

## V3 · Encuadre y resultado del juego

La cobertura incluye 1280 × 720, 1024 × 768, 720 × 720, 720 × 1280,
2560 × 1080 y 801 × 603. Se usaron 54 pasos por giro y 100 fracciones
por paso. Se contrastó la esfera de la cabeza con los seis planos
y cada terna de matrices con la referencia de 16∶9 ajustada por escala.

| Pasos de inicio | Giros | Posturas | Cortes de seguridad | Recortes | Error absoluto máximo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pares de 422 a 468 | 48 | 259.200 | 49 | 0 | 1,182 × 10⁻⁶ |
| Impares de 421 a 469 | 50 | 270.000 | 50 | 0 | 1,189 × 10⁻⁶ |

Se comprobaron 3.175.200 ternas de matrices. Los cortes evitan interpolar
a través de una pared. La ruta de 585 pasos alternó los seis formatos
en modo directo e interpolado. La cámara nativa y Python dieron matrices
idénticas en las 1.170 comparaciones. Se conservó el estado físico.

Las dos partidas con ventana alcanzaron los siete hitos en 585 pasos,
con 44,922 m recorridos, 1,035 m de transporte y 100 de vida. La posición
final fue (−0,435381, 0,9, −23,807406) m en ambos casos.

| Ruta automática en el servidor | Dibujos | Dibujos/s de CPU | p99 de intervalo, ms | Pasos descartados por demora |
| --- | ---: | ---: | ---: | ---: |
| Directa a 801 × 603 | 75 | 4,31 | 283,709 | 440 |
| Interpolada a 401 × 601 | 93 | 9,39 | 142,780 | 38 |

Cada fila es una ejecución funcional a un tamaño distinto. El reloj
descarta tiempo acumulado cuando el dibujo por software llega tarde.
Las dos rutas completaron la simulación. Estas filas no permiten
atribuir una mejora de rendimiento a la interpolación.

## V4 · Coste en CPU

Temperatura sin controlar. Dos series sin ventana, con calentamiento
y cinco rondas por serie. En cada muestra se compararon la proyección
original A y la sincronización de tamaño estable más la proyección
adaptable B. Se alternó AB/BA en el mismo proceso, con la misma postura,
a 1280 × 720. La prueba exige matrices idénticas. Cada ronda incluye
585 pares de ruta y 2.592 de giros. Los datos son medianas de cinco
rondas. Los tiempos están en milisegundos. B/A y B−A se calcularon
dentro de cada pareja.

| Serie | Caso | p50 A | p50 B | p99 A | p99 B | B/A | B−A |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Ruta | 0,00620 | 0,00680 | 0,01570 | 0,01537 | 1,1091 | 0,00070 |
| 1 | Giros | 0,00610 | 0,00670 | 0,01354 | 0,01022 | 1,0893 | 0,00060 |
| 2 | Ruta | 0,00600 | 0,00650 | 0,01132 | 0,01850 | 1,1053 | 0,00070 |
| 2 | Giros | 0,00590 | 0,00640 | 0,01280 | 0,01691 | 1,1053 | 0,00070 |

| Mediana o razón por ronda | 1 | 2 | 3 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Serie 1 · B/A ruta | 1,1250 | 1,0893 | 1,1091 | 1,0333 | 1,1607 |
| Serie 1 · B/A giros | 1,0893 | 1,1071 | 1,0339 | 1,1604 | 1,0333 |
| Serie 1 · suelo, ms | 2,4798 | 2,5052 | 2,5400 | 2,5615 | 2,5481 |
| Serie 1 · suelo p90/p10 | 1,041 | 1,035 | 1,054 | 1,048 | 1,047 |
| Serie 2 · B/A ruta | 1,1000 | 1,1250 | 1,1216 | 1,0862 | 1,1053 |
| Serie 2 · B/A giros | 1,1053 | 1,0877 | 1,1207 | 1,0933 | 1,1212 |
| Serie 2 · suelo, ms | 2,3810 | 2,3887 | 2,3805 | 2,3946 | 2,3899 |
| Serie 2 · suelo p90/p10 | 1,038 | 1,035 | 1,025 | 1,049 | 1,044 |

La dispersión de la primera serie impide sostener un porcentaje preciso.
En las diez rondas la diferencia mediana por grupo estuvo entre 0,00020
y 0,00095 ms, por debajo del umbral de investigación de 0,01 ms.
La segunda serie confirma el orden de magnitud. El p99 cambia entre
series. Estos datos no certifican un presupuesto absoluto en frío.

Los perfiles separados de las series 1 y 2 registraron 3.178 llamadas a
`sync` con 0,002 y 0,003 s acumulados. Las 6.354 proyecciones de ambas
variantes sumaron 0,062 y 0,071 s respectivamente en cada perfil.

### Ventana sobre D3D12 por CPU

Tras un calentamiento se alternaron dos tamaños con sincronización
vertical desactivada. Cada ronda incluyó la petición y el primer dibujo,
un dibujo estable y otro con captura. Duraciones de pared en ms.

| Tamaño | Cambio y dibujo | Dibujo estable | Dibujo con captura |
| --- | ---: | ---: | ---: |
| 641 × 359 | 22,897 | 139,124 | 299,090 |
| 801 × 603 | 17,492 | 240,058 | 495,141 |
| 641 × 359 | 19,359 | 135,974 | 286,750 |
| 801 × 603 | 18,194 | 218,238 | 513,884 |
| 641 × 359 | 18,988 | 139,751 | 297,915 |
| 801 × 603 | 24,213 | 215,343 | 488,589 |

El envío gráfico puede dejar trabajo pendiente para llamadas posteriores
y la lectura obliga a esperar. Estas duraciones describen la secuencia.
Restar las columnas para estimar el coste aislado de redimensionar o de
capturar sería incorrecto.

## Integración y límites

El CI completo con `.\scripts\check.ps1 -Hardware` terminó con código
0. Pasaron Ruff, la revisión de formato de 370 archivos, el arranque
del ECS y **2.617 pruebas en 1.284,08 s**. Se registraron una omisión
y tres fallos esperados, igual que en el cierre anterior. Las 28
pruebas añadidas pasaron. El entorno opcional `.venv-t` apunta a un
intérprete sin GIL ausente del servidor. Su comprobación informativa
de compatibilidad queda pendiente.

Se contrastaron los nombres de clases, funciones, argumentos y
variables de los once archivos Python con la base local. Los nuevos
identificadores están en inglés. La interfaz, los diagnósticos y las
claves de los informes mantienen el español.

Los comandos de reproducción están en la [guía para PC](fase28-pc.md).
Las pruebas de área nula y errores de recursos usan dobles. El servidor
prueba la ventana nativa y presenta mediante software. Quedan pendientes
la cadencia en frío con GPU física, la comodidad al mover la cámara y
la latencia con mando y monitor reales.
