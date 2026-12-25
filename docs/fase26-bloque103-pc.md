# Medir la cadencia de dibujo del Valle del Arco

Descomprime `motor-fase26-bloque103.zip` en una carpeta nueva del PC.
Abre PowerShell en la subcarpeta `motor-fase26`, junto a `pyproject.toml`
y `uv.lock`. Con `uv` y Python 3.14 estándar desde la versión 3.14.5,
prepara el entorno y ejecuta la ruta automática.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --ventana --cadencia
```

## Comparar dos configuraciones del PC

1. Anota la GPU, la frecuencia de la pantalla y si usas alimentación de
   red. Cierra las tareas pesadas. Deja que el juego llegue solo al patio.
2. Comprueba en la consola los siete hitos y los 585 pasos. La ruta acaba
   aunque algún ciclo se quede sin superficie. En el JSON revisa
   `adaptador`, `tipo`, `backend` y `salida`. Si el adaptador es de software,
   esa ejecución no acredita el rendimiento de la tarjeta gráfica.
3. Repite tres veces en condiciones parecidas. Si la pantalla admite dos
   frecuencias, repite a la segunda frecuencia con la misma resolución.
   Compara la mediana y el rango de cada serie. Guarda los JSON para poder
   revisar también las rondas lentas.

El juego imprime la ruta de cada archivo `build/fase26-cadencia-*.json`.
Puedes consultar la última ejecución desde la misma carpeta.

```powershell
$ultimo = Get-ChildItem -Path .\build -Filter 'fase26-cadencia-*.json' |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
$datos = Get-Content -LiteralPath $ultimo.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
$datos | Select-Object adaptador, tipo, backend, resultado, salida, ciclos, dibujos, pasos_totales, pasos_descartados
$datos.normal
$datos.lenta
```

## Comprobar el modo manual

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --cadencia
```

Camina unos segundos con W. Pulsa B y avanza en cámara lenta. Usa C para
marcar, X para avanzar un paso y Z para volver. Espera cinco segundos en
pausa y sigue con P. Sal con Escape. Debe haber intervalos en `normal` y
`lenta`. La espera en pausa queda fuera de ambos. El paso suelto sí cuenta
en `pasos_totales`. Puedes añadir `--mando` para usar el mando o
`--informe` para comprobar también el [regreso de otra ventana](fase26-bloque99-pc.md).
En ese caso se escriben dos informes y el de foco puede dar `incompleto`
si sólo mediste la cadencia.

## Leer los resultados

| Dato | Interpretación |
| --- | --- |
| `dibujos_por_segundo` | Intervalos activos divididos por el tiempo acumulado de esos intervalos. Se toma el tiempo en CPU al terminar cada dibujo |
| `p50_ms` y `p99_ms` | Mediana y percentil 99 de los últimos 8.192 intervalos de la velocidad indicada. Un p99 alto respecto a la mediana indica demoras ocasionales |
| `intervalos_percentiles` y `fuera_de_percentiles` | Cuántos intervalos entran en los percentiles y cuántos anteriores sólo cuentan en los totales |
| `sin_paso`, `un_paso`, `varios_pasos` | Dibujos consecutivos del mismo tramo separados por cero, uno o varios avances físicos |
| `ciclos_sin_dibujo` | Ciclos sin imagen nueva, incluidos los que transcurren en segundo plano en modo manual |
| `pasos_descartados` | Pasos que el reloj descartó al superar su límite de recuperación |

A 120 dibujos por segundo y 60 pasos físicos por segundo es normal repetir
posturas. Al dibujar a 30 se suelen agrupar dos pasos. La primera imagen
de cada tramo establece la referencia. Por ello los intervalos pueden ser
menos que los dibujos y `pasos_entre_dibujos` puede ser menor que el total
histórico. Una velocidad sin intervalos tiene tasas y percentiles nulos.

`medido` indica que hubo al menos un intervalo válido. `sin_datos` indica
que faltaron dibujos consecutivos comparables. `fallo` señala contadores
o tiempos incoherentes. La medición describe el ritmo del juego en CPU.
La pantalla puede presentar las imágenes a otro ritmo. Para comprobar
el presupuesto de la GPU, usa la [prueba en frío](fase25-prueba-pc.md).
