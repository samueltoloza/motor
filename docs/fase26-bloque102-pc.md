# Repetir un salto o una maniobra en la balsa

Descomprime **motor-fase26-bloque102.zip** en una carpeta nueva del PC.
Abre PowerShell en la subcarpeta `motor-fase26`, donde están `pyproject.toml`
y `uv.lock`. Usa `uv` y Python 3.14 estándar desde la versión 3.14.5.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --informe
```

Para probar un mando, añade `--mando` a la segunda línea. Conéctalo en el
primer puesto de GLFW. Deja la palanca centrada y suelta todos los botones
al entrar en el juego, al volver de otra ventana y al reconectar el mando.

| Acción | Teclado | Mando |
| --- | --- | --- |
| Marcar y pausar | C | LB |
| Volver a la marca y pausar | Z | RB |
| Pausar o seguir | P | Start |
| Avanzar un paso de 1/60 s durante una pausa voluntaria | X | X |
| Moverse | WASD | Palanca izquierda o cruceta |
| Saltar | Espacio | A |
| Cambiar entre velocidad normal y ¼ | B | B |
| Reiniciar y borrar la marca | R | Y |

## Comprobación visual

1. Avanza con W, pulsa B y después C con los pies en el suelo. Anota el
   número de «Marca» del título. El juego debe estar en pausa a 0,25x.
2. Pulsa espacio y X juntos para saltar un paso. Suelta las dos teclas.
   Pulsa Z. Debes volver al paso marcado con la misma cámara. Repite el
   salto desde esa postura. Mantener Z pulsada sólo debe producir una vuelta.
3. Pulsa P para continuar y B para volver a velocidad normal. Sigue recto
   hasta subir a la balsa dorada. Pulsa C para sustituir la marca. Con W
   pulsada, avanza unos pasos con X. Vuelve con Z y repite. Comprueba que
   el personaje acompaña a la balsa y la cámara sigue la misma trayectoria.
4. Reanuda, camina hacia un lado hasta caer y espera al reinicio automático.
   Pulsa Z para regresar a la balsa. Después pulsa R. Debes aparecer al
   inicio, sin marca. Ahora Z debe dejarte seguir jugando.
5. Avanza unos segundos y cambia de ventana con Alt+Tab. Regresa y espera
   a ver la pausa. C, Z y X deben quedar bloqueadas. Suelta los controles,
   pulsa P para seguir y vuelve a avanzar antes de salir con Escape.
   Con `--mando`, usa Start sin P para reanudar.

La marca dura una sesión. El juego conserva una sola y la pierde al salir.
En el mando conviene mantener la pulsación hasta el siguiente dibujo y
soltar antes de repetirla.

## Leer el informe

Al salir, la consola indica el archivo `build/fase26-manual-*.json`.
Si has seguido la secuencia, comprueba que `marcas_creadas` es 2,
`vueltas_a_marca` es al menos 3 y `paso_marcado` queda en `null` tras R.
Los pasos ya ejecutados siguen en `pasos_totales` al volver. Cada vuelta
se cuenta aparte de `reinicios`.

El campo `resultado` evalúa el [regreso de otra ventana](fase26-bloque99-pc.md).
Requiere progreso visible antes y después de la interrupción. El código 0
indica `comprobado`, el 2 indica `incompleto` y el 1 indica `fallo`.
Practicar sólo con la marca puede dar `incompleto`. Para medir la GPU
física, sigue la [prueba en frío del PC](fase25-prueba-pc.md) desde la
misma carpeta.
