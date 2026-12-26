# Bloque 104 · Comprobar estabilidad y rendimiento en el PC

Descomprime `motor-fase26-bloque104.zip` en una carpeta nueva. Abre
PowerShell en `motor-fase26`, junto a `pyproject.toml` y `uv.lock`.
Prepara el entorno con `uv` y Python estándar 3.14 desde la versión 3.14.5.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m pytest tests/test_bloque104.py tests/test_assets.py::TestAssetServer tests/test_terrain.py --tb=short
```

## Terreno y carga sin ventana

Cierra los juegos y las aplicaciones pesadas antes de medir. Ejecuta los
comandos de uno en uno. Anota el procesador y si el PC estaba frío al
comenzar. Deja el juego cerrado durante esta medición.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.fase26_estabilidad --headless --perfil
.\.venv\Scripts\python.exe -m benchmarks.fase26_cadencia --headless --perfil
```

El primer banco compara la caché con el cálculo completo sobre las mismas
32.000 posiciones en movimiento y verifica cada altura y cada recarga.
El segundo comprueba el coste de recoger la cadencia del valle. Compara
la mediana y el rango de las cinco rondas. La salida indica la dispersión
del trabajo de referencia o «suelo». Por encima de 1,30 conviene revisar
si había otras cargas y conservar el resultado al repetir.

Para contrastar el criterio C14 con las ocho series del servidor, ejecuta

```powershell
foreach ($ronda in 1..8) {
    Write-Output "Ronda $ronda"
    .\.venv\Scripts\python.exe -m pytest tests/test_terrain.py::TestC14 --tb=short
    if ($LASTEXITCODE -ne 0) { break }
}
```

C14 compara la mediana global de 300 pasos con el suelo intercalado.
El límite es 0,506. En otra prueba, con las posiciones fijas, la mediana
de los 20 cocientes entre el muestreo completo y la caché debe superar 2.
El banco móvil y el control de posiciones fijas tienen cargas distintas.

Las pruebas de recursos generan un GLB sano y uno dañado en carpetas
temporales. Se espera que el primero quede listo incluso mientras el
registro del fallo del segundo está detenido. La prueba comprueba también
que el error y su traza se conserven.

## Comprobar la tarjeta gráfica

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --cadencia
```

Comprueba los siete hitos en 585 pasos y revisa en el JSON qué adaptador
se utilizó. Para comparar configuraciones de pantalla sigue la
[guía de cadencia](fase26-bloque103-pc.md). La [medición de la GPU en frío](fase25-prueba-pc.md)
y la [prueba del mando físico](fase26-bloque100-pc.md) son independientes.
