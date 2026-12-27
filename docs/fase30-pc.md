# Fase 30 · Prueba del núcleo en tu PC

El servidor presentó imágenes con Microsoft Basic Render Driver. En tu
PC interesa comprobar el nombre del adaptador, el funcionamiento del
controlador y la recuperación al redimensionar o minimizar. La prueba
funciona por sí sola sin cargar un nivel.

## Preparación

Extrae `motor-fase30.zip` en una carpeta nueva. Abre PowerShell en
`motor-fase30`, junto a `pyproject.toml` y `uv.lock`. Usa el controlador
de la tarjeta, `uv` y CPython con GIL 3.14.5 o posterior dentro de la
serie 3.14. El ZIP de fuentes usa la implementación Python de cámara.
La prueba del núcleo no necesita compilar la extensión.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -V
.\.venv\Scripts\python.exe -m examples.runtime_diagnostics --headless --frames 1200
```

La última línea es JSON. Espera `completed=1200`, `presented=0`,
`last_frame.status="headless"` y cero lecturas de imagen.

## Ventana y GPU

Ejecuta los comandos por separado. Mantén la ventana visible y sin
cambiar de tamaño durante estas tres comprobaciones.

```powershell
.\.venv\Scripts\python.exe -m examples.runtime_diagnostics --ventana --frames 600 | Tee-Object -FilePath motor100.txt
.\.venv\Scripts\python.exe -m examples.runtime_diagnostics --ventana --frames 600 --escala-render 50 | Tee-Object -FilePath motor50.txt
.\.venv\Scripts\python.exe -m examples.runtime_diagnostics --ventana --frames 5 --escala-render 50 --captura | Tee-Object -FilePath captura.txt
```

El campo `adapter` debe identificar tu GPU. Si aparece Microsoft Basic
Render Driver, revisa el controlador y la GPU asignada a ese intérprete
de Python en la configuración de gráficos de Windows. Prueba desde una
sesión local. La ventana dibuja un degradado con el rojo creciente
hacia la derecha y el verde creciente hacia arriba.

| Comprobación | 100 % | 50 % |
| --- | ---: | ---: |
| Tamaño físico inicial esperado | 801 × 451 | 801 × 451 |
| Tamaño de escena | 801 × 451 | 401 × 226 |
| Pases del último dibujo | 1 | 2 |
| Dibujos acumulados con 600 presentaciones | 600 | 1.200 |
| Recursos creados dentro de un frame | 0 | 0 |
| Bytes de imagen leídos sin pedir captura | 0 | 0 |

Si el tamaño físico difiere por el escalado del escritorio, usa
`last_frame.surface_size` como referencia. Al 50 % divide cada eje por
dos y redondea las mitades hacia arriba. Con `--captura` debe aparecer
un único píxel RGBA de ocho dígitos hexadecimales, `readback_bytes=4`
en total y cero lecturas en el último paso. Los percentiles de pared
incluyen esperas del controlador y como máximo los últimos 600 dibujos.

Para la prueba manual, arrastra los bordes, minimiza brevemente,
restaura y cierra la ventana. Mientras haya un eje a cero pueden
completarse más simulaciones que presentaciones. La imagen debe volver
sin bloqueos. El número de pasos es un máximo.

```powershell
.\.venv\Scripts\python.exe -m examples.runtime_diagnostics --ventana --frames 100000 --escala-render 75
.\.venv\Scripts\python.exe -m pytest tests/test_phase30.py tests/test_phase30_render.py --hardware -ra
```

## CPU y comprobación completa

Cierra las ventanas de prueba y deja que el equipo se enfríe. Anota el
modelo de CPU, el modo de energía y la temperatura si puedes consultarla.
Ejecuta el banco solo, antes de iniciar las demás pruebas.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.phase30_runtime --headless --perfil | Tee-Object -FilePath ciclo.txt
.\scripts\check.ps1 -Hardware
```

Conserva las cinco rondas con sus cocientes, incrementos y dispersión.
La comparación intercala un control mínimo y el paso del motor, con
y sin trabajo sintético. Si la dispersión del suelo excede 1,30, repite
sin carga concurrente. Para interpretar los resultados consulta el
[informe](fase30-informe.md).
