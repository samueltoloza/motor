# Fase 27 · Bloque 108 · Cámara de cerca en el PC

Extrae `motor-fase27-bloque108.zip` en una carpeta nueva. Abre PowerShell
en `motor-fase27`, junto a `pyproject.toml` y `uv.lock`. Esta copia incluye
los bloques 106, 107 y 108. La protección junto a paredes se activa en
el valle tanto en dibujo directo como con `--interpolar`.

## Entorno

Usa CPython estándar de la serie 3.14, versión 3.14.5 o posterior. Si
necesitas crear el entorno del proyecto, ejecuta este comando con uv.

```powershell
uv sync --locked --python 3.14 --group dev
```

El ZIP incluye el código fuente. Puedes probar la cámara en Python o, si
tienes las herramientas de C++ de Visual Studio, compilar la extensión
opcional con `.\.venv\Scripts\python.exe -m scripts.build_native`.

## Reproducir los giros con precisión

Cierra el juego antes de medir la CPU. Ejecuta cada línea por separado.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase27.py tests/test_block107.py tests/test_block108.py --hardware -ra
.\.venv\Scripts\python.exe -m benchmarks.phase27_arm --headless --perfil
.\.venv\Scripts\python.exe -m benchmarks.phase27_occlusion --headless --auditar
.\.venv\Scripts\python.exe -m benchmarks.phase27_view --headless
```

La prueba de ventana del bloque 108 avanza 442 pasos hacia el frente y
48 a la derecha. Compara la imagen con el personaje y sin él, con y sin
la inclinación de cerca. Debe detectar píxeles del personaje en la vista
corregida. El ensayo del brazo repite seis giros y la ruta central. Debe
obtener 42 longitudes bajo 0,8 m en los giros y cero en la ruta.

La auditoría más amplia prueba 24 giros por lado con estos resultados.

| Giro | Parejas | Oclusiones del paso actual | Cortes de mezcla | Pasos bajo 0,8 m | Mínimo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Izquierda | 1.296 | 0 | 22 | 4 | 0,668240 m |
| Derecha | 1.296 | 0 | 27 | 38 | 0,341483 m |

Un corte muestra el último paso físico porque mezclarlo con el anterior
podría atravesar una pared. En la ruta central se mantienen los siete
hitos en 585 pasos y el tramo medido a 144 Hz pasa de 84 repeticiones a
cero al interpolar.

## Comparar la respuesta en pantalla

Conserva la misma resolución y frecuencia en ambas partidas. Si tienes
mando, puedes añadir `--mando` a las dos líneas.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia --interpolar
```

1. Avanza con W hacia la balsa. Pulsa C para guardar una marca y P para
   continuar. Prueba un giro hacia la derecha con D. Vuelve a la marca
   con Z y usa P para repetir con A hacia la izquierda.
2. Al arrimarte a una esquina observa si el personaje se mantiene a la
   vista. Comprueba también el cambio de inclinación al recuperar la
   distancia. Con B puedes jugar a un cuarto de velocidad. En pausa,
   X avanza un paso y el título muestra su número.
3. Repite en el lado izquierdo. En los giros que empiezan entre los
   pasos 446 y 452 el centro de la cabeza puede quedar bajo el borde al
   salir del tramo corto. Anota si se pierde el personaje completo o se
   percibe un salto de cámara, junto al número de paso y modo de dibujo.
4. Compara el inicio de un salto en terreno libre. Anota GPU, frecuencia,
   dispositivo de entrada y escala de velocidad. Escape cierra el juego
   y deja el informe de cadencia en `build/`.

La cadencia observa dibujos terminados en CPU. Para medir la latencia
entre la pulsación y la imagen de pantalla hace falta una medida externa.
