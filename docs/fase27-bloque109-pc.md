# Fase 27 · Bloque 109 · Probar los giros de cámara en el PC

Extrae `motor-fase27-bloque109.zip` en una carpeta nueva y abre PowerShell
en `motor-fase27`, junto a `pyproject.toml` y `uv.lock`. Incluye los bloques
106 a 109. La nueva inclinación se aplica en los dos modos de dibujo.

## Preparación

Usa CPython 3.14 estándar, versión 3.14.5 o posterior de esa serie.
Si necesitas instalar las dependencias en un entorno nuevo, ejecuta
`uv sync --locked --python 3.14 --group dev`. Puedes jugar con la cámara
Python. Si prefieres compilar la extensión opcional, con las herramientas
de C++ de Visual Studio instaladas, ejecuta
`.\.venv\Scripts\python.exe -m scripts.build_native`.

## Repetir la comprobación automática

Cierra el juego antes de medir la CPU y ejecuta cada línea por separado.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase27.py tests/test_block107.py tests/test_block108.py tests/test_block109.py --hardware -ra
.\.venv\Scripts\python.exe -m benchmarks.phase27_framing --headless --perfil --auditar
.\.venv\Scripts\python.exe -m benchmarks.phase27_occlusion --headless --auditar
.\.venv\Scripts\python.exe -m benchmarks.phase27_view --headless
```

La prueba de ventana del bloque 109 avanza 448 pasos y gira 52 a la
izquierda. Contrasta la captura con la dirección prevista y compara
cuántos píxeles aporta el personaje con las dos reglas de encuadre.

El banco de encuadre compara la regla de distancia anterior con el
seguimiento angular. La auditoría repite 100 dibujos por paso lateral
en dos grupos de giros. Estos son los resultados de referencia.

| Giros | Dibujos | Centro de la cabeza fuera antes / ahora | Cambio máximo al acercarse / retirarse por paso |
| ---: | ---: | ---: | ---: |
| 48 | 259.200 | 8.093 / 0 | 28,50° / 4° |
| 50 | 270.000 | 8.786 / 0 | 28,42° / 4° |

El banco de oclusión debe mantener los 22 cortes a la izquierda y 27 a
la derecha en el grupo de 48 giros. Un corte muestra el último paso para
impedir que la cámara atraviese una pared. El recorrido central debe
mantener los siete hitos en 585 pasos y reducir las 84 repeticiones
de postura a cero al interpolar en la muestra a 144 Hz.

## Comparar la sensación al jugar

Usa la misma resolución y frecuencia en ambas partidas. Con mando
puedes añadir `--mando` a las dos líneas.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia --interpolar
```

1. Mantén W hacia la balsa. Pulsa C para marcar y P para continuar.
   Prueba A y D por separado. Vuelve con Z y reanuda con P para comparar
   las dos esquinas. En mando puedes marcar con LB y volver con RB.
2. Observa cómo se inclina la cámara junto a la pared y cómo vuelve al
   ángulo normal al alejarte. En algunos giros todavía se recorta parte
   de la cabeza. Comprueba si el cambio de vista dificulta el control.
3. Con B reduce la velocidad a un cuarto. Usa P para pausar y X para
   avanzar un paso. El título muestra el número de paso. Para una prueba
   de repetición, guarda una marca mientras la cámara vuelve a su ángulo
   normal. Avanza varios pasos con X y usa Z. La vista inicial y los
   pasos que repitas con las mismas entradas deben coincidir.
4. Repite una salida de la esquina tras cambiar de ventana. Al volver,
   reanuda con P. Compara también la respuesta al salto en terreno libre.

Escape cierra la partida y deja el informe de cadencia en `build/`.
Anota GPU, resolución, frecuencia, dispositivo de entrada, modo de
dibujo, número de paso y una descripción si percibes un salto o pierdes
de vista al personaje. La cadencia mide intervalos de dibujo en CPU.
Medir el tiempo desde el botón hasta la pantalla requiere una observación
externa.
