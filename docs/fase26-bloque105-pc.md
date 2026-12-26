# Fase 26 · Verificación en el PC

Usa una sola copia de **motor-fase26-bloque105.zip** para todas las pruebas.
Descomprímela en una carpeta nueva y abre PowerShell dentro de
`motor-fase26`, junto a `pyproject.toml` y `uv.lock`. No necesitas Git.
Todo se guarda en esta carpeta. Los comandos no suben resultados.

## Preparar una vez

Instala las dependencias con `uv` y CPython 3.14 estándar con GIL, versión
3.14.5 o posterior dentro de la serie 3.14.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -V
```

Si vas a medir el presupuesto de 60 FPS de la fase 25, deja enfriar primero
el equipo después de la instalación. Conéctalo a la corriente, cierra otras
cargas y usa una sesión local con GPU. Ejecuta antes de los demás bancos
`.\scripts\verificar_fase25.ps1 -EnFrio` siguiendo la
[guía de medición en frío](fase25-prueba-pc.md). Omite la parte de extracción
de cualquier guía anterior. La fase 26 no requiere instalar otro ZIP.

## Comprobar la fase completa

En una sesión de escritorio, deja que las ventanas de prueba se cierren solas.
La última reproduce la ruta automática. No la minimices ni la cierres a mano.

```powershell
.\.venv\Scripts\python.exe -m scripts.verificar_fase26 --ventana
$LASTEXITCODE
```

El [verificador](../scripts/verificar_fase26.py) ejecuta la ruta sin ventana,
las pruebas seleccionadas con hardware y la ruta con dibujo. Deben aparecer
siete hitos en 585 pasos y la salida `victoria`. Cada ejecución genera una
carpeta nueva `build/fase26-cierre-*` con `pruebas.xml` y, si hubo ventana,
`build/fase26-cadencia-*.json`. Conserva la carpeta, el modelo de CPU y GPU,
la resolución, la frecuencia de pantalla y el estado térmico.

| Código del verificador | Interpretación |
| --- | --- |
| 0 | Superada la selección pedida. Con `--ventana`, hubo intervalos medidos en una GPU identificada como física |
| 1 | Falló el recorrido, una prueba, la lectura del informe o su validación. Consulta la consola y el XML |
| 2 | Faltan dibujos comparables o no se identificó una GPU física. Comprueba el adaptador y si estás en una sesión remota. También aparece con opciones de línea de comandos no válidas |

Para un servidor o para aislar el trabajo de CPU se usa el otro modo.
Excluye explícitamente los casos que abren ventanas o requieren gráficos.

```powershell
.\.venv\Scripts\python.exe -m scripts.verificar_fase26 --headless
$LASTEXITCODE
```

## Probar el teclado, el mando y la vuelta al juego

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --informe --cadencia
$LASTEXITCODE
```

1. Avanza con W hasta ver movimiento. Suelta W, cambia a otra aplicación
   con Alt+Tab y regresa. Espera a que el título muestre la pausa. Pulsa P
   y vuelve a avanzar hasta que veas movimiento.
2. Pulsa B, camina unos segundos a ¼ de velocidad y pulsa C. Anota el paso
   de la marca. En pausa pulsa X una vez. El título debe avanzar un paso.
   Pulsa Z para recuperar el paso y la postura marcados.
3. Pulsa P para continuar, B para recuperar la velocidad normal y R para
   reiniciar. La marca desaparece. Sal con Escape.
4. Si tienes mando, repite con el dispositivo en el primer puesto y los
   controles inicialmente sueltos. Añade `--mando` al comando. Reanuda
   tras Alt+Tab con **Start sin P**. Usa la cruceta o palanca, B, LB,
   X y RB. Después de completar la vuelta, desconecta el mando, comprueba
   la pausa y continúa con P. Sal con Escape.

La consola indica los dos JSON de esta sesión en `build`. En el manual
busca `resultado = comprobado`, al menos una comprobación completa,
cero dibujos en segundo plano y al menos una vuelta con Start si usaste
mando. En cadencia busca `medido`, intervalos en ambas velocidades y
totales de ciclos, dibujos, pasos y descartes iguales a los del manual.
Un código 2 del modo manual indica una vuelta incompleta. Un 1 indica fallo.
La desconexión del mando por sí sola no demuestra un cambio de ventana.

## Repetir las mediciones

Ejecuta los bancos de CPU uno por uno sin juegos abiertos. Elige
`--headless` en todos. Para revisar C14, el criterio de posiciones fijas
y los 32.000 agentes, sigue [el procedimiento de terreno](fase26-bloque104-pc.md).
Para comparar monitores o frecuencias repite la ruta de
[la prueba de cadencia](fase26-bloque103-pc.md) tres veces por configuración.
Conserva la mediana, el rango y los descartes. El tiempo entre dibujos lo
mide la CPU. Para acreditar el presupuesto de 60 FPS hace falta el banco
en frío indicado al principio.
