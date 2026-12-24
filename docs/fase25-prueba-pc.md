# Comprobar el Valle del Arco en un PC con GPU

El servidor usa Microsoft Basic Render Driver sobre CPU. En él se verifican los
píxeles, la lógica y la alimentación del audio. Para comprobar el tiempo de
presentación y la CPU con dibujo hace falta ejecutar el mismo nivel en el PC.

## Preparación en Windows

1. Copia el ZIP de la fase al PC y descomprímelo en una carpeta nueva. Abre
   PowerShell en la carpeta que contiene `pyproject.toml`, `uv.lock` y `scripts`.
   El ZIP incluye el nivel y los recursos versionados. El entorno virtual se
   crea en el PC. No hace falta acceder a GitHub ni copiar la carpeta del servidor.
2. Con `uv` disponible, instala las versiones del proyecto. Se necesita CPython
   3.14 estándar, desde la 3.14.5, y acceso a los paquetes o una caché local.

   ```powershell
   uv sync --locked --python 3.14 --group dev
   ```

3. Inicia sesión delante del PC. Si hay dos GPU, elige la de alto rendimiento
   para `.venv\Scripts\python.exe` en la configuración de gráficos de Windows.
   Conecta el portátil a la corriente. Cierra otras cargas y deja enfriar la
   máquina antes de iniciar el banco.

## Prueba automática

Desde esa misma carpeta ejecuta el comando siguiente una vez. Mantén las
ventanas visibles y deja que se cierren solas. El banco abre varias ventanas.

```powershell
.\scripts\verificar_fase25.ps1 -EnFrio
```

El indicador `-EnFrio` declara el estado al inicio de la sesión. El programa no
lee sensores. Puedes omitirlo para obtener sólo un diagnóstico. El script
ejecuta en serie cinco vueltas sin GPU, cinco con ventana y después las pruebas
de ruta, sombras, iluminación directa y PBR, y audio con y sin dibujo.
El audio utiliza un consumidor sin salida sonora. El test comprueba su
alimentación y el azimut. No requiere altavoces.

Conserva la carpeta `build\fase25-pc-AAAAMMDD-HHMMSS` que imprime el script.
Los resultados son locales. Para revisar la ejecución basta con compartir esa
carpeta. Si el banco se interrumpe antes de terminar, conserva también el
mensaje de PowerShell.

| Archivo | Qué revisar |
| --- | --- |
| `simulacion.json` | 2.925 pasos, p99 por vuelta, mediana ≤1,5 ms, suelo y dispersión |
| `ventana.json` | GPU, backend, resolución, 16 dibujos por fotograma, cinco vueltas de 585 fotogramas y sus tiempos |
| `pruebas.xml` y `pruebas.txt` | Casos aprobados, fallos, omisiones y porcentaje de bloques sin alimentar |

En ventana se solicitan 1280×720 y sincronización vertical desactivada. Se
excluyen 30 fotogramas de calentamiento. El estimador de CPU resta las esperas
de adquisición, envío y presentación de cada fotograma, calcula el p99 y suma
la mediana de envío, conforme a `RhiFrameStats`. Para estimar render se resta
también el paso de simulación. Incluye trabajo nativo y posibles desprogramaciones
del hilo. El tiempo de pared conserva todas las esperas. Las cinco vueltas se
resumen con la mediana de cada medida.

- El objetivo de CPU estimada es ≤6 ms y el de render estimado ≤1,5 ms. Para
  60 FPS se exige una media de al menos 60 y p99 de pared ≤16,667 ms.
- Si aparece Microsoft Basic Render Driver, una sesión remota o un adaptador
  desconocido, el banco deja el diagnóstico de adaptador y se detiene antes de
  medir la ventana. Revisa la sesión local y el controlador de la GPU.
- El script devuelve 0 si pasan pruebas y presupuestos con inicio en frío y
  dispersión acotada. Devuelve 2 para una medición orientativa por temperatura
  o dispersión. Usa 1,30 como aviso de ruido del suelo (p90/p10) y también
  como precaución sobre máximo/mínimo entre vueltas para el p99 en suelos y
  los tres p99 de ventana. Si se excede, conserva esa corrida y repite en
  reposo. Un presupuesto excedido o un fallo de ejecución produce un error.

## Recorrido manual opcional

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual
```

Usa WASD y espacio. Cruza el puente, pasa bajo el arco, deja que la balsa
te transporte y llega al patio. R reinicia y Escape sale. Esta sesión conserva
la sincronización del juego y queda fuera de los tiempos del banco.
