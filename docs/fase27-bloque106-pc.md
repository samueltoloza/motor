# Fase 27 · Probar el movimiento del valle en PC

Descomprime `motor-fase27-inicio.zip` en una carpeta nueva. Abre PowerShell
dentro de `motor-fase27`, junto a `pyproject.toml` y `uv.lock`. El ZIP de la
fase 26 es anterior. Si el entorno todavía no existe, ejecuta
`uv sync --locked --python 3.14 --group dev`.
Usa Python 3.14.5 o posterior dentro de la serie 3.14.

## Comprobar el equipo

Con las herramientas de C++ de Visual Studio puedes compilar la extensión
de cámara para tu intérprete con el primer comando. La aplicación también
puede dibujar mediante Python cuando la extensión está ausente.

```powershell
.\.venv\Scripts\python.exe -m scripts.build_native
.\.venv\Scripts\python.exe -m pytest tests/test_phase27.py tests/test_camera.py --hardware -ra
.\.venv\Scripts\python.exe -m benchmarks.phase27_view --headless --perfil
```

Cierra el juego mientras mides la CPU. Espera 84 repeticiones con dibujo
directo y cero con interpolación en el segundo medido a 144 Hz sintéticos.
El banco calcula las matrices sin enviar trabajo a la GPU.

## Comparar el recorrido automático

Usa la misma pantalla, resolución y frecuencia para las dos pasadas. Si
puedes elegir 120 o 144 Hz es más fácil observar la diferencia. A 60 Hz
prueba también la velocidad lenta durante la partida manual.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --cadencia
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --cadencia --interpolar
```

En las dos pasadas comprueba que el personaje llega al patio con 7/7 hitos
en 585 pasos y la misma vida y posición. Observa el puente, el paso bajo
el arco y el desplazamiento sobre la balsa. La imagen final debe mostrar
la llegada. Conserva los dos JSON de cadencia que se generan en `build/`.
Sus intervalos sin paso cuentan la actividad de la física. Con la
interpolación puede cambiar la imagen durante esos intervalos.

## Comprobar el control

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --interpolar --cadencia
```

1. Mantén W y salta con espacio. Alterna velocidad normal y lenta con B.
   Fíjate en la respuesta al cambiar de dirección. El dibujo usa un paso
   de retraso, equivalente a 16,67 ms o 66,67 ms de pared respectivamente.
2. En la balsa, pulsa C para marcar. Con X avanza un paso y con Z vuelve
   a la marca. La pausa debe mostrar la postura física exacta. Al
   reanudar con P la balsa no debe retroceder.
3. Cambia de aplicación y vuelve. Reanuda con P, suelta W y vuelve a
   pulsarla. Reinicia con R y comprueba que la cámara vuelve al inicio.
4. Repite sin `--interpolar`. Si tienes mando, añade `--mando` a ambas
   pasadas. Compara el control y anota cualquier salto de cámara u objeto
   que tape al personaje, con el tramo y la velocidad.

La prueba en el servidor usa D3D12 por software. Quedan pendientes la
valoración del control, las oclusiones y el rendimiento en GPU física.
