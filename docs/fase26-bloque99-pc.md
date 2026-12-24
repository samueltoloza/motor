# Cambio de ventana en el Valle del Arco

Esta comprobación usa el teclado, la ventana y el adaptador de tu PC.
Dura menos de un minuto una vez instalado el entorno. Es independiente
de la [medición de rendimiento de la fase 25](fase25-prueba-pc.md).

## Abrir el juego en Windows

Descomprime `motor-fase26-bloque99.zip` en una carpeta nueva y abre
PowerShell dentro de `motor-fase26`, donde están `uv.lock` y `pyproject.toml`.
Con `uv` disponible, prepara el entorno de Python 3.14 estándar (3.14.5 o
posterior) e inicia la comprobación.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --informe
```

## Comprobar una interrupción

1. Si arranca en pausa, activa la ventana, espera a que se vea el valle
   y pulsa P una vez. Deja que la partida avance un segundo.
2. Camina con W y, mientras avanzas, cambia a otra aplicación con Alt+Tab.
   Suelta W allí. Deja pasar varios segundos y vuelve al valle.
3. Comprueba que el título indica pausa y el personaje sigue en el mismo
   lugar. Espera un momento sin tocar el teclado. La imagen debe seguir
   quieta. Si estás en la balsa también debe estar detenida.
4. Pulsa y suelta P ya en la ventana del juego. La partida continúa desde
   ese punto. Puede conservar la inercia previa. Prueba otra pulsación de
   W y comprueba que responde. Espera a ver movimiento antes de salir.
5. Puedes repetir la secuencia minimizando y restaurando la ventana.
   Termina cada vuelta antes de iniciar la siguiente. Sal con Escape y
   consulta el código en PowerShell con `$LASTEXITCODE`.

## Leer el resultado

La consola imprime la ruta de un archivo local
`build\fase26-manual-<número>.json`. Incluye adaptador, tipo, backend,
ciclos de ventana, dibujos, pasos y contadores de la prueba. No guarda las
teclas pulsadas. El modo normal sin `--informe` no genera el archivo.

| Código | Resultado | Qué significa |
| ---: | --- | --- |
| 0 | `comprobado` | Hubo avance dibujado, interrupción, pausa visible, reanudación y un paso dibujado en la misma partida. Todas las vueltas iniciadas se completaron. |
| 2 | `incompleto` | Faltó alguna de esas etapas. Repite desde el inicio, sin reiniciar con R en mitad de una vuelta. |
| 1 | `fallo` | El monitor detectó una incoherencia, por ejemplo un cambio de posición en pausa o un dibujo en segundo plano. Conserva el JSON y la salida de consola. |

Si el juego arranca sin foco, la activación inicial queda registrada y
hace falta otra vuelta completa para acreditar la prueba. Un cambio de
ventana muy rápido puede tener cero ciclos ocultos. Los dibujos en segundo
plano deben ser cero. Los descartes por demora son acumulados de toda la
sesión, incluidos los intervalos visibles. La comprobación verifica la
continuidad y los envíos de dibujo. La fluidez y lo que se ve físicamente
en pantalla se comprueban en el PC.
