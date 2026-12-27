# Fase 28 · Probar la ventana del valle en el PC

Descomprime `motor-fase28.zip` en una carpeta nueva. Entra en
`motor-fase28`, donde están `pyproject.toml` y `uv.lock`, y abre PowerShell.
Usa Windows, el controlador de tu gráfica y CPython estándar con GIL
3.14.5 o posterior de la serie 3.14. Prepara el entorno con `uv`.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -V
```

La cámara Python funciona sin compilar. Para probar además la nativa,
si tienes las herramientas de C++ de Visual Studio, ejecuta
`.\.venv\Scripts\python.exe -m scripts.build_native` y repite la prueba.
Anota la variante utilizada.

## Cambiar el tamaño mientras juegas

Ejecuta los dos comandos por separado. El primero dibuja el último paso
físico y el segundo interpola el movimiento. Para jugar con mando añade
`--mando` y deja los controles en reposo al conectarlo.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --resolucion 801x603 --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --resolucion 801x603 --cadencia --interpolar
```

1. Usa WASD para avanzar hacia el arco. Pulsa C para guardar una marca
   y quedar en pausa. En el mando usa LB. Anota el paso del título.
2. Arrastra un borde hasta que la ventana sea vertical. Luego hazla
   cuadrada, panorámica y vuelve a maximizar y restaurar. El paso en
   pausa debe mantenerse. La cabeza debe verse redonda. En vertical se
   ve más por arriba y abajo, en panorámico más a los lados. Busca
   franjas, deformaciones, recortes y restos de imágenes anteriores.
3. Reanuda con P o Start. Prueba un salto con espacio o A del mando
   mientras giras junto a la pared. Recupera la marca con Z o RB.
   Repite el salto tras cambiar de tamaño. Prueba B para ir a un cuarto
   de velocidad y X para avanzar un único paso durante la pausa.
4. Minimiza, restaura y cambia de aplicación. Al volver a la partida
   manual, suelta las direcciones y pulsa P para reanudar. Con mando,
   desconéctalo en movimiento y comprueba la pausa de seguridad.
5. Cierra con Escape. Guarda los dos archivos
   `build/fase26-cadencia-*.json`. El nombre se mantiene por compatibilidad.
   Anota la GPU, el monitor, sus Hz, la escala de Windows y lo observado.
   Comprueba `adaptador`, `tipo`, `backend`, `interpolado`,
   `tamano_inicial_px`, `tamano_final_px` y `cambios_de_tamano`.
   Este último cuenta cambios entre dibujos terminados. Si dos cambios
   ocurren antes del siguiente dibujo, solo se observa el tamaño final.

El tamaño inicial predeterminado es 1280 × 720. Se admiten enteros de
1 a 8192 por eje con `--manual` o `--ventana`. Usa dimensiones que
quepan en tu pantalla. El sistema puede ajustar la petición. El juego
usa los píxeles que comunica la ventana. El informe mide intervalos de
CPU entre dibujos terminados. La latencia de botón a pantalla requiere
observar físicamente ambos extremos.

## Repetir las comprobaciones automáticas

Cierra el juego y ejecuta cada línea de forma independiente. Para medir
CPU, deja el PC en reposo antes de empezar. La última prueba cambia el
tamaño de una ventana real. Deja que termine sin tocarla.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase28.py tests/test_phase28_readback.py --hardware -ra
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --resolucion 801x603 --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --resolucion 401x601 --interpolar --cadencia
.\.venv\Scripts\python.exe -m benchmarks.phase28_viewport --headless --perfil --auditar
.\.venv\Scripts\python.exe -m benchmarks.phase28_viewport --ventana --rondas 6
```

Espera siete hitos en 585 pasos en cada partida. La auditoría comprueba
259.200 y 270.000 posturas en seis formatos. Exige cero recortes y
49 y 50 cortes de seguridad, respectivamente. Los tiempos de ventana
del [servidor](fase28-informe.md) proceden de un adaptador por CPU.
La experiencia en tu GPU queda por comprobar.
