# Probar el mando en el Valle del Arco

El bloque 100 permite usar teclado y mando en la misma partida. Las
pruebas del servidor usan entradas simuladas. En el PC se puede comprobar
el dispositivo físico, la ventana y la respuesta al jugar.

## Preparación en Windows

Descomprime `motor-fase26-bloque100.zip` en una carpeta nueva. Abre
PowerShell en `motor-fase26`, donde están `pyproject.toml` y `uv.lock`.
Usa `uv` con Python 3.14 estándar desde la versión 3.14.5. La instalación
necesita acceso a los paquetes o una caché local.

```powershell
uv sync --locked --python 3.14 --group dev
```

Para jugar sin generar informes, conecta el mando y ejecuta

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --mando
```

Se consulta el primer puesto de joystick de GLFW, que debe tener un
mapeo de mando estándar. Si tienes varios dispositivos, conecta primero el
que quieras usar. Al entrar al juego, deja la palanca centrada y suelta la
cruceta, A, Start e Y durante un instante. Haz lo mismo al reconectar el
mando o volver al juego después de cambiar de aplicación.

| Acción | Mando con disposición Xbox | Teclado |
| --- | --- | --- |
| Caminar | Palanca izquierda o cruceta | WASD |
| Saltar tras tocar suelo | A | Espacio |
| Pausar o seguir | Start o Menú | P |
| Reiniciar | Y | R |
| Salir | Cierre de ventana | Escape |

La dirección del teclado tiene prioridad, seguida por la cruceta y la
palanca. La palanca permite caminar más despacio. Si desconectas el mando
en plena partida, la simulación se detiene. Puedes seguir con P sin
reconectar. Al volver de una interrupción, suelta la dirección que tenías
pulsada al reanudar antes de volver a mover al personaje.

## Comprobar el cambio de ventana con el mando

Inicia una partida de diagnóstico.

```powershell
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual --mando --informe
```

1. Activa la ventana. Si arranca en pausa, suelta los controles y pulsa P.
   Camina unos segundos. Prueba primero con la palanca y luego con la
   cruceta. Comprueba que puedes saltar con A una vez apoyado.
2. Cambia a otra aplicación con Alt+Tab y espera unos segundos. Vuelve al
   valle. El título debe indicar pausa y la escena debe estar quieta.
3. Suelta los controles y espera a ver el valle. **Pulsa sólo Start**
   y suéltalo. Espera a ver que el juego avanza antes de volver a pausar,
   reiniciar o salir. Prueba a caminar de nuevo.
4. Opcionalmente, desconecta el mando mientras caminas. Comprueba la pausa.
   Pulsa P para seguir con teclado o reconecta, suelta los controles y
   pulsa Start de nuevo. Esta desconexión se cuenta aparte del cambio
   de ventana.
5. Deja que el juego avance, sal con Escape y consulta `$LASTEXITCODE`
   en la misma consola.

La consola muestra la ruta del JSON en `build`. El archivo incluye el
adaptador de vídeo y conteos, sin guardar las teclas ni los botones.
Para un resultado `comprobado` (código 0), verifica que
`muestras_con_mando_conectado` y `vueltas_con_start` sean mayores que cero,
que `dibujos_en_segundo_plano` sea cero y que cada cambio de ventana se
haya completado. Si desconectaste el mando en primer plano, comprueba
también `desconexiones_de_mando`.

Un resultado `incompleto` (2) significa que faltó alguna etapa. Si las
muestras con mando conectado quedan en cero, verifica qué dispositivo
ocupa el primer puesto y que Windows lo reconozca. Si hubo conexión,
repite con los controles en reposo al volver y usa Start sin P. Un
`fallo` (1) indica que el monitor detectó una incoherencia. Conserva el
JSON y la salida de consola.

Sin mando puedes ejecutar la [prueba de teclado](fase26-bloque99-pc.md)
desde esta misma copia omitiendo `--mando`. La [prueba de rendimiento con
GPU física](fase25-prueba-pc.md) es independiente de ambas.
