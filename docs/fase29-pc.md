# Fase 29 · Elegir la resolución interna en tu PC

Extrae `motor-fase29.zip` en una carpeta nueva. Abre PowerShell en
`motor-fase29`, junto a `pyproject.toml` y `uv.lock`. Usa Windows,
el controlador de tu GPU y CPython con GIL 3.14.5 o posterior de la
serie 3.14. Con `uv` instalado, prepara el entorno.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -V
```

El ZIP usa la cámara Python. Si tienes las herramientas de C++ de
Visual Studio y quieres medir la variante nativa, ejecuta
`.\.venv\Scripts\python.exe -m scripts.build_native`. Mantén la misma
variante durante cada comparación.

## Jugar

Empieza con el dibujo directo al 100 %. Cierra con Escape antes de
ejecutar la siguiente partida. Prueba primero el 75 % y después el
50 %. Elige el valor más alto que te permita jugar con comodidad.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia --escala-render 75
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia --escala-render 50
```

La ventana predeterminada es de 1280 × 720. Puedes añadir
`--resolucion 1920x1080` si cabe en tu pantalla. El porcentaje de
`--escala-render` es un entero de 25 a 100 aplicado a cada eje de
la escena. La escala se elige al iniciar el juego. Mantén el mismo
tamaño de ventana mientras comparas los distintos porcentajes.

| Escala | Escena en una ventana de 1280 × 720 | Píxeles de escena |
| ---: | ---: | ---: |
| 100 | 1280 × 720 | 921.600 |
| 75 | 960 × 540 | 518.400 |
| 50 | 640 × 360 | 230.400 |
| 25 | 320 × 180 | 57.600 |

Reducir la escala pierde detalle en líneas finas y contornos. Hay un
coste adicional de ampliar la imagen a la ventana. El resultado depende
de la GPU, la carga de CPU y la sincronización de la pantalla.

1. Usa WASD y espacio para saltar cerca de la pared del arco. Pulsa C
   para marcar y pausar. Observa los bordes de la balsa, la cabeza y
   las franjas de color. Pulsa P, avanza y recupera la marca con Z.
2. En pausa, cambia la ventana a formato vertical y después a panorámico.
   Comprueba que la cabeza sigue redonda, los colores se conservan y
   al volver al tamaño inicial se recupera el mismo encuadre. Minimiza
   y restaura. Suelta las direcciones antes de reanudar con P.
3. Para repetir con movimiento interpolado añade `--interpolar` a los
   tres comandos. Para probar un mando añade `--mando` en modo manual.
   Deja las palancas en reposo al conectarlo. Usa A para saltar, LB
   para marcar, RB para volver y Start para reanudar.
4. Al salir, guarda cada `build/fase26-cadencia-*.json`. Comprueba
   `adaptador`, `tipo` y `backend`. Si figura CPU, el juego está usando
   renderizado por software. Anota GPU, Hz del monitor, resolución y
   versión de la cámara. Compara `normal.p50_ms`, `normal.p99_ms` y
   `pasos_descartados` en partidas con el mismo recorrido.

El informe registra `escala_render_pct`, `tamano_inicial_px`,
`tamano_final_px`, `escena_inicial_px` y `escena_final_px`.
`cambios_de_tamano` cuenta las variaciones físicas y
`cambios_de_escena_px` las internas entre imágenes terminadas. Pueden
diferir por redondeo. La cadencia es el intervalo de CPU entre dibujos.
La latencia del mando a la pantalla requiere una medida física aparte.

## Comprobar la instalación

Ejecuta las órdenes de una en una. La ruta automática con ventana
debe completar los siete hitos en 585 pasos. Deja terminar las pruebas
de ventana sin moverla.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase29.py tests/test_phase29_pixels.py --hardware -ra
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --resolucion 801x603 --escala-render 50 --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --resolucion 401x601 --escala-render 75 --cadencia --interpolar
```

## Medir el efecto en tu gráfica

Cierra el juego y deja enfriar el equipo. Mide primero CPU sin ventana.
Después mide cada escala en la misma ventana. Para reproducir las
mediciones del servidor usa 801 × 603. Para elegir una escala en tu
equipo añade la misma `--resolucion` a cada medición con ventana.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.phase29_scale --headless --perfil
.\.venv\Scripts\python.exe -m benchmarks.phase29_scale --ventana --escala-render 75 --pares 12
.\.venv\Scripts\python.exe -m benchmarks.phase29_scale --ventana --escala-render 50 --pares 12
.\.venv\Scripts\python.exe -m benchmarks.phase29_scale --ventana --escala-render 25 --pares 12
```

Cada pareja alterna el orden de A, dibujo directo, y B, dibujo a la
escala elegida. Un cociente B/A inferior a uno indica menos tiempo en
B. Comprueba que la diferencia se mantenga en las cinco rondas y valora
si compensa la pérdida de detalle. El banco desactiva la sincronización
vertical y espera a la cola con una lectura mínima por dibujo. El juego
normal evita esa lectura. Si faltan marcas temporales del adaptador,
la cifra de tiempo del pase de ampliación puede no estar disponible.

[Resultados del servidor](fase29-informe.md) ·
[Pruebas de ventana y foco](fase28-pc.md).
