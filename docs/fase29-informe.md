# Fase 29 · Resolución interna del Valle del Arco

26 de diciembre de 2026 · Base local `0c0382f` · Windows x64,
CPython 3.14.5 con GIL, cámara nativa, Microsoft Basic Render Driver
sobre D3D12 por CPU. Temperatura sin controlar.

La hoja de ruta terminaba en la fase 28. Se eligió como siguiente
objetivo permitir menos trabajo por píxel manteniendo el tamaño de
la ventana. En el servidor, con salida a 801 × 603, el dibujo al 50 %
y la espera de la cola tardaron una mediana de 92,02 ms frente a
288,19 ms al 100 %. La escena pierde detalle. La configuración por
omisión conserva la imagen directa a plena resolución.

[Diseño](design/fase29-v1.md) · [Panel previo](design/fase29-panel.md) ·
[Decisión](adr/ADR-0013-resolucion-valle.md) ·
[Revisión adversarial](fase29-revision.md) · [Guía para PC](fase29-pc.md).

## R1 · Escala y jugabilidad

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --escala-render 75 --cadencia
```

El jugador elige al abrir la partida un porcentaje entero de 25 a 100
para cada eje. La opción se admite con `--manual` o `--ventana`.
El tamaño de la escena se redondea al entero más cercano, con mitades
hacia arriba y al menos un píxel por eje visible. Se verificaron las
622.592 combinaciones de longitudes de 1 a 8192 y porcentajes admitidos.
La cámara conserva el aspecto de la ventana. La escala se mantiene al
restaurar una marca, pausar, reanudar o redimensionar.

Las dos partidas automáticas con ventana alcanzaron los siete hitos en
585 pasos, 44,922 m de recorrido, 1,035 m de transporte y 100 de vida.
La posición final en ambas fue (−0,435381, 0,9, −23,807406) m.

| Modo | Ventana | Escala | Escena | Dibujos | Dibujos/s de CPU | p99 en ms | Pasos descartados |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Directo | 801 × 603 | 50 % | 401 × 302 | 118 | 12,02 | 100,337 | 35 |
| Interpolado | 401 × 601 | 75 % | 301 × 451 | 142 | 14,57 | 84,490 | 35 |

Son recorridos funcionales a tamaños distintos. El reloj descartó tiempo
por demoras de presentación en software. La comparación de coste usa
parejas con idéntica ventana y postura en R4.

## R2 · Imagen y fidelidad

Se reprodujo el salto junto a la pared en ambos modos a 25, 50, 75 y
100 %. Cada prueba pasó de 321 × 187 a 322 × 188, luego a 211 × 301
y de vuelta a 321 × 187. El encuadre coincidió con la referencia de
la fase 28 en las tres matrices. Las capturas inicial y final fueron
iguales. Se verificó por separado el avance y el regreso a una marca.

A escala completa hubo 16 llamadas de dibujo y un pase. Al reducir la
escena hubo 17 llamadas y dos pases. Los dibujos estables verificados
sin captura añadieron cero bytes de lectura y cero creaciones dentro
del frame. La captura se obtuvo a la resolución física. Antes de la
ampliación, la escena a 321 × 183 coincidió exactamente con un dibujo
directo de ese tamaño.

Para medir el filtro se tomó la textura interna de la misma imagen
y se reconstruyó la ampliación en CPU por centros de texel, con bordes
limitados, conversión sRGB y alfa lineal. Se midió también la diferencia
con el dibujo directo al 100 %. La unidad es un nivel de canal de 8 bits.
RMSE es la raíz del promedio de los errores al cuadrado.

| Escala | Dimensiones internas | RMSE del filtro | p99 del filtro | Máximo del filtro | RMSE frente al 100 % | p99 frente al 100 % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 75 % | 601 × 452 | 0,036 | 0 | 1 | 3,394 | 8 |
| 50 % | 401 × 302 | 0,040 | 0 | 1 | 4,076 | 14 |
| 25 % | 200 × 151 | 0,051 | 0 | 2 | 5,737 | 27 |

La precisión del filtro y la pérdida de detalle son dos mediciones
distintas. Los errores máximos frente al dibujo directo fueron 178,
186 y 172 niveles respectivamente. Una buena reproducción del filtro
no recupera los detalles ausentes en la textura de menor tamaño.

## R3 · Recursos y cadencia

Al 50 %, siete ciclos con una suspensión dieron seis dibujos, cinco
intervalos, cuatro cambios físicos y dos internos. Se asignaron tres
profundidades y tres texturas de color, se crearon tres enlaces y se
reutilizaron el programa y el muestreador. Las seis texturas se
liberaron exactamente una vez. Se probaron los fallos de asignación
de profundidad, color, creación de vista y enlace y ajuste de superficie.
Se comprobó el reintento sin publicar un conjunto incompleto.
Los [casos de revisión](fase29-revision.md) incluyen 10.640 cambios
adicionales con fallos inyectados.

## R4 · Rendimiento

### CPU sin ventana

Cada una de dos series compara la sincronización estable de la fase 28
y la actual, seguidas del cálculo de las tres matrices. Se usó la misma
postura en cada pareja, con orden alternado AB/BA y calentamiento.
Cada ronda tiene 585 pares de ruta y 2.592 de giros. Se exigió igualdad
de matrices en los 3.177 pares. La tabla recoge medianas de cinco
rondas, en milisegundos, y las medianas de cocientes y diferencias
dentro de cada pareja.

| Escala B | p50 A | p50 B | p99 A | p99 B | B/A | B−A |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 % | 0,00630 | 0,00620 | 0,01680 | 0,01542 | 0,9875 | −0,00010 |
| 50 % | 0,00620 | 0,00620 | 0,01620 | 0,01682 | 0,9865 | −0,00010 |

| Dato por ronda | 1 | 2 | 3 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 % · B/A | 0,9877 | 0,9877 | 0,9873 | 0,9875 | 0,9836 |
| 100 % · suelo en ms | 2,2289 | 2,1982 | 2,2149 | 2,2042 | 2,2098 |
| 100 % · suelo p90/p10 | 1,333 | 1,051 | 1,041 | 1,040 | 1,054 |
| 50 % · B/A | 0,9853 | 0,9878 | 0,9865 | 0,9841 | 1,0000 |
| 50 % · suelo en ms | 2,6369 | 2,5906 | 2,5830 | 2,5911 | 2,5826 |
| 50 % · suelo p90/p10 | 1,039 | 1,042 | 1,030 | 1,060 | 1,026 |

No se observó el incremento mediano de 0,01 ms definido como umbral de
investigación. La diferencia está cerca de la resolución del cronómetro
y la primera ronda al 100 % tuvo dispersión elevada. No se concluye que
la sincronización sea más rápida. El perfil separado midió 3.178 llamadas
de sincronización del juego con 0,002 y 0,003 s acumulados, y 6.354
proyecciones con 0,060 y 0,063 s en las dos series.

### Dibujo en una ventana de 801 × 603

Se precargaron los recursos y se mantuvo una postura interpolada del
valle. En el mismo proceso y ventana se alternaron el dibujo directo A
y el dibujo reducido B. Después de dos parejas de calentamiento se
hicieron cinco rondas de doce parejas por escala. Se desactivó la
sincronización vertical. El tiempo incluye una lectura de control de
cuatro bytes tras cada dibujo para esperar a la cola. El juego normal
evita esa espera explícita. Las capturas de calidad quedaron fuera del
cronometraje. Las cifras en ms son medianas de cinco rondas. Cada
p99 de ronda usa solo doce muestras y se aproxima a su máximo.

| Escala B | p50 A | p50 B | p99 A | p99 B | B/A | B−A |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 75 % | 280,42 | 172,55 | 283,81 | 177,43 | 0,6168 | −108,05 |
| 50 % | 288,19 | 92,02 | 292,79 | 97,74 | 0,3184 | −195,65 |
| 25 % | 274,29 | 38,74 | 278,40 | 47,69 | 0,1397 | −233,98 |

| B/A por ronda | 1 | 2 | 3 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 75 % | 0,6099 | 0,6157 | 0,6174 | 0,6168 | 0,6199 |
| 50 % | 0,3246 | 0,3144 | 0,3245 | 0,3170 | 0,3184 |
| 25 % | 0,1397 | 0,1378 | 0,1455 | 0,1375 | 0,1498 |

Se recogieron las 180 marcas del pase de ampliación sin pérdidas ni
desbordamientos. Los tiempos p50 y p99 por pase en ms fueron 4,72 y
10,78 al 75 %, 4,78 y 11,93 al 50 %, y 5,59 y 11,21 al 25 %.
La última serie tiene mayor dispersión relativa. Las tres muestran
menos tiempo de dibujo y espera en este servidor. La prueba no
certifica 60 FPS ni mide la latencia de un monitor.

## Integración y límites

La primera ejecución completa encontró un fallo en la prueba de
separación entre motor y juego. El verificador rechazó la llamada a
un método privado de la propia superficie del juego. Se extrajo la
preparación de recursos a una función del módulo y se mantuvo intacto
el verificador. Pasaron las 86 pruebas de separación, resolución y
ventana. Se repitieron los bancos de CPU y de ventana. Las cifras
de este informe corresponden a la implementación corregida.

La segunda ejecución de `.\scripts\check.ps1 -Hardware` terminó con
código 0. Pasaron Ruff, la comprobación de formato de 374 archivos,
el arranque del ECS y **2.665 pruebas en 1.280,62 s**, incluidas las
48 nuevas. Hubo una omisión y tres fallos esperados, el mismo recuento
que en la fase anterior. La comprobación informativa de compatibilidad
sin GIL queda pendiente porque falta el intérprete de `.venv-t`.

Se revisaron los identificadores de los diez archivos Python frente a
la base local. Los nombres nuevos están en inglés. Los dobles de prueba
reproducen los atributos existentes del pintor. Los mensajes de usuario
y los campos de los informes de cadencia conservan el español.

Las pruebas de juego, la comparación de escalas y la preparación de la
cámara nativa están en la [guía para PC](fase29-pc.md). Queda pendiente
comprobar la carga en frío, la calidad visual y la respuesta de un
mando en un equipo con gráfica física. Se mantiene la publicación
pendiente de autorización.
