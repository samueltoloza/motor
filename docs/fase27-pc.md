# Fase 27 · Probar la cámara en el PC

Descomprime `motor-fase27.zip` en una carpeta nueva. Abre PowerShell
dentro de `motor-fase27`, junto a `pyproject.toml` y `uv.lock`.
El paquete incluye juego, pruebas, bancos y documentación. El ZIP
funciona con la cámara Python. La compilación nativa es opcional.

## Preparar el entorno

Usa CPython 3.14 estándar con GIL, versión 3.14.5 o posterior de esa serie.
Con `uv` instalado, ejecuta estas líneas desde la raíz del proyecto.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -V
```

Si tienes las herramientas de C++ de Visual Studio y quieres probar la
extensión, compílala con `.\.venv\Scripts\python.exe -m scripts.build_native`
y repite las pruebas. Anota si usaste la extensión o la cámara Python.

## Jugar y comparar

Ejecuta cada partida por separado. Mantén la ventana inicial de 1.280 × 720
y la misma frecuencia de pantalla. Para usar el mando añade `--mando` a
los dos comandos y deja las palancas en reposo al conectarlo.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia --interpolar
```

1. Avanza con W hacia la balsa. Pulsa C para guardar una marca y P
   para reanudar. Con mando usa LB y Start. Prueba un giro a la derecha
   con D y otro a la izquierda con A. Z o RB recupera la marca en pausa.
2. Cerca de las paredes, salta con espacio o A del mando mientras
   caminas de lado. La cámara puede inclinarse y girar un poco hacia el
   personaje. Comprueba si puedes verlo y dirigirlo con comodidad.
   Al alejarte de los obstáculos la vista debe volver al rumbo normal.
3. Pulsa B para jugar a un cuarto de velocidad. Guarda una marca en
   mitad del salto. Con X avanza un paso en pausa. Vuelve a la marca y
   repite la misma entrada. Compara la imagen y el paso en el título.
4. Cambia de ventana y vuelve. Suelta las direcciones, reanuda con P y
   comprueba que la imagen no retrocede. Si usas mando, desconéctalo
   durante un movimiento y verifica la pausa de seguridad.
5. Cierra con Escape. Guarda cada `build/fase26-cadencia-*.json` con el
   modo que usaste. El nombre corresponde al instrumento de la fase 26.
   Anota GPU, frecuencia, dispositivo, modo, número del paso y cualquier
   salto o recorte percibido. Compara la respuesta al saltar y girar.

La interpolación retrasa la imagen un paso. Son 16,67 ms a velocidad
normal y 66,67 ms a un cuarto. El informe mide intervalos de dibujo en
CPU. Medir la latencia desde el botón hasta la imagen requiere observar
también el mando y la pantalla, por ejemplo con una cámara externa.

## Repetir la verificación automática

Cierra el juego antes de medir la CPU. Ejecuta las órdenes de una en una.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase27.py tests/test_block107.py tests/test_block108.py tests/test_block109.py tests/test_phase27_framing.py --hardware -ra
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle
.\.venv\Scripts\python.exe -m benchmarks.phase27_framing --headless --auditar --perfil
.\.venv\Scripts\python.exe -m benchmarks.phase27_arm --headless --aviso --perfil
.\.venv\Scripts\python.exe -m benchmarks.phase27_occlusion --headless --auditar
.\.venv\Scripts\python.exe -m benchmarks.phase27_view --headless --perfil
```

| Comprobación | Referencia del servidor |
| --- | --- |
| Ruta central | Siete hitos en 585 pasos |
| Encuadre | Cero recortes de esfera en 259.200 y 270.000 dibujos |
| Mezcla | 49 y 50 cortes de seguridad en los dos grupos |
| Brazo | Mismo ojo y misma longitud con y sin aviso anticipado |
| Pared | 22 cortes a la izquierda y 27 a la derecha en 48 giros |
| Marcha a 144 Hz | 84 posturas repetidas en directo y cero al interpolar |

El ensayo de ventana `test_window_jump_at_wall` reproduce automáticamente
444 pasos al frente, 34 a la derecha y 11 más a la derecha saltando
en el primero de los últimos 11. Contrasta la imagen antes y después
de volver a la marca. Los tiempos del [informe](fase27-informe.md)
son del servidor y pueden cambiar en tu equipo.
