# Fase 31 · Verificación del núcleo en un PC con GPU

El servidor utilizó Microsoft Basic Render Driver. La sonda se ejecuta
sin juego y permite comprobar el paso fijo y la interpolación en tu
tarjeta gráfica.

## Preparación

Extrae `motor-fase31.zip` en una carpeta nueva. Abre PowerShell dentro
de `motor-fase31`, junto a `pyproject.toml` y `uv.lock`. Usa Windows
con el controlador de tu GPU, `uv` y CPython con GIL 3.14.5 o posterior
de la serie 3.14. El ZIP de fuentes funciona sin compilar la cámara.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -V
.\.venv\Scripts\python.exe -m examples.simulation_clock --headless --hz 144 --frames 1440
```

En la última línea JSON comprueba 1.440 iteraciones, 600 simulaciones,
1.440 presentaciones lógicas y 0 descartes. Sin ventana no hay dibujos.
Los avisos de que los dos métodos de la sonda no admiten recarga en
caliente son informativos. Las pruebas de recarga emplean módulos
temporales con funciones de nivel superior.

## Comprobar el movimiento

```powershell
.\.venv\Scripts\python.exe -m examples.simulation_clock --ventana --tiempo-real --simulacion-hz 10 --frames 1800
```

La marca superior ámbar muestra la última posición confirmada. La inferior
turquesa interpola entre dos posiciones y lleva un paso de retraso.
Si la presentación supera los 10 Hz, la inferior debe moverse de forma
más continua. El ensayo termina al alcanzar el límite o cerrar la
ventana. Puedes cambiar el tamaño, minimizar y restaurar.

Comprueba el campo `adapter` al terminar. Si sigue apareciendo Microsoft
Basic Render Driver, revisa el controlador, inicia la prueba en una
sesión local y comprueba qué GPU tiene asignada el intérprete en Windows.
`--tiempo-real` utiliza el tiempo transcurrido. Un parón puede producir
pasos descartados cuando se rebasa la cota de ocho por iteración.

## Reproducción con intervalos conocidos

Ejecuta cada comando con la ventana visible. `--hz` inyecta intervalos
de entrada uniformes. No limita la frecuencia del monitor ni mide FPS.

```powershell
.\.venv\Scripts\python.exe -m examples.simulation_clock --ventana --hz 30 --frames 30
.\.venv\Scripts\python.exe -m examples.simulation_clock --ventana --hz 144 --frames 144
.\.venv\Scripts\python.exe -m examples.simulation_clock --ventana --hz 30 --frames 15 --captura
.\.venv\Scripts\python.exe -m examples.simulation_clock --headless --hz 60 --frames 120 --escala 0.5
```

| Caso | Simulaciones | Presentaciones lógicas | Dibujos con ventana disponible | Lectura |
| --- | ---: | ---: | ---: | ---: |
| Entrada de 30 Hz | 60 | 30 | 30 | 0 B |
| Entrada de 144 Hz | 60 | 144 | 144 | 0 B |
| Un píxel del primer dibujo | 30 | 15 | 15 | 4 B |
| Media velocidad sin ventana | 60 | 120 | 0 | 0 B |

Los cuatro casos deben indicar cero descartes y cero creaciones de
recursos dentro del frame. Para verificar la igualdad de imágenes en
pausa y las diferencias de interpolación ejecuta las pruebas de la fase.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_phase31.py tests/test_phase31_schedule.py tests/test_phase31_pixels.py --hardware -ra
```

## Medición de CPU

Cierra las ventanas de prueba, deja enfriar el equipo y anota el modelo,
el modo de energía y la temperatura si está disponible. Ejecuta primero
el banco sin ninguna otra carga y después, si quieres verificar todo el
proyecto, el CI local.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.phase31_clock --headless --perfil | Tee-Object -FilePath fase31-cpu.txt
.\scripts\check.ps1 -Hardware
```

Guarda las cinco rondas de cada cadencia. Si la dispersión del suelo
supera 1,30, repite sin carga concurrente y conserva ambas ejecuciones.
El [informe](fase31-informe.md) detalla qué compara cada ronda.
