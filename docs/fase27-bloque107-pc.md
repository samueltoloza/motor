# Fase 27 · Bloque 107 · Cámara junto a paredes en PC

Extrae `motor-fase27-bloque107.zip` en una carpeta nueva. Abre PowerShell
en `motor-fase27`, junto a `pyproject.toml` y `uv.lock`. Esta copia incluye
el bloque 106. Los comandos de prueba trabajan en local.

## Preparar y comprobar

Usa CPython 3.14 estándar, versión 3.14.5 o posterior de esa serie.
Si necesitas crear el entorno con las dependencias del proyecto, ejecuta
`uv sync --locked --python 3.14 --group dev`. Con las herramientas de C++
de Visual Studio puedes compilar la extensión opcional mediante
`.\.venv\Scripts\python.exe -m scripts.build_native`. El ZIP incluye los
fuentes. El juego también funciona con la cámara Python.

Ejecuta los comandos de uno en uno y cierra el juego al medir CPU.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase27.py tests/test_block107.py --hardware -ra
.\.venv\Scripts\python.exe -m benchmarks.phase27_occlusion --headless --perfil --auditar
.\.venv\Scripts\python.exe -m benchmarks.phase27_view --headless --perfil
```

El primer comando incluye una captura en el paso 502 de la partida y
otra con la mezcla que antes atravesaba la sala derecha. La prueba de
ventana exige que la nueva imagen coincida con el paso físico visible
y difiera de la mezcla anterior.

El segundo comando compara cinco rondas de cálculo de cámara y luego
audita 24 giros por lado. Los recuentos esperados con el nivel incluido
son los siguientes.

| Giro | Parejas | Cruces nuevos evitados | Parejas con algún extremo tapado | Paso actual tapado |
| --- | ---: | ---: | ---: | ---: |
| Izquierda | 1.296 | 22 | 0 | 0 |
| Derecha | 1.296 | 20 | 33 | 30 |

Los 30 casos de la última columna se producen con el brazo de la cámara
física a 0,8 m. Son una limitación conocida incluso al desactivar la
interpolación. El tercer comando mide también la simulación. Comprueba
que la ruta termine con siete hitos en 585 pasos y el tramo medido a
144 Hz conserve 84 repeticiones directas y cero al interpolar.

## Comparar el control y la imagen

Usa la misma pantalla, frecuencia y resolución en ambas partidas. Si
tienes mando puedes añadir `--mando` a los dos comandos.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia --interpolar
```

1. Avanza hacia la balsa con W. Pulsa C para guardar una marca y P para
   continuar. Desplázate a la derecha con D y observa la esquina de la sala.
   Usa Z y P para repetir el giro. En la otra dirección usa A.
2. Repite con B a un cuarto de velocidad. En la esquina se permite un
   cambio directo al paso actual. Al apartarte, el movimiento se suaviza
   de nuevo. La cámara, el personaje y la balsa deben pasar juntos al
   mismo instante. Puedes pausar con P y avanzar con X para distinguir una
   obstrucción que ya existe en la física.
3. Compara también el inicio de un salto y un cambio de dirección en
   terreno libre. Si percibes retraso, anota la frecuencia de pantalla,
   velocidad de juego, dispositivo, modo de dibujo y paso aproximado.
   Escape sale y guarda el informe de cadencia en `build/`.

Para reproducir exactamente los giros sin depender de la duración de las
pulsaciones usa `--auditar`. El caso amplio se produce tras 460 pasos al
frente y 42 a la derecha. El caso breve requiere 454 y 40. La cadencia
registrada mide intervalos de dibujo completados en CPU. La latencia
desde el botón hasta la pantalla requiere una medida externa.
