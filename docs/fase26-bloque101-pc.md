# Probar la cámara lenta y el avance paso a paso

Descomprime `motor-fase26-bloque101.zip` en una carpeta nueva. En PowerShell,
entra en `motor-fase26`, junto a `pyproject.toml` y `uv.lock`. Para preparar
el entorno necesitas `uv` y Python 3.14 estándar desde la versión 3.14.5.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual
```

Si usas mando, añade `--mando` a la segunda línea. El juego consulta el
primer puesto estándar de GLFW. Suelta los controles al iniciar, volver
de otra aplicación o reconectar. Las letras de los botones corresponden a
la disposición de Xbox.

| Acción | Teclado | Mando |
| --- | --- | --- |
| Alternar velocidad normal y un cuarto de velocidad | B | B |
| Pausar o continuar | P | Start |
| Avanzar 1/60 s en pausa voluntaria | X | X |
| Iniciar un salto en un paso suelto desde el suelo | Espacio y X | A y X |
| Moverse durante el paso | WASD | Palanca izquierda o cruceta |
| Reiniciar a velocidad normal | R | Y |

## Comprobación visual

1. Avanza por el valle y pulsa B. El título indica «Cámara lenta 0,25x».
   Camina y salta. El tiempo del juego avanza a un cuarto del ritmo normal.
   Otra pulsación de B recupera la velocidad normal.
2. Entra en cámara lenta y pulsa P. El título muestra la pausa y el número
   de paso. Mantén una dirección y pulsa X. Comprueba que el número aumenta
   en uno y la imagen se detiene. Mantener X pulsada debe producir un único
   avance. Suelta y vuelve a pulsar para repetir.
3. Con los pies en el suelo, pulsa espacio y X juntos. El salto debe
   comenzar en ese paso. Prueba a soltar espacio y repetir sólo X.
   Pulsa P para seguir a la velocidad anterior. La balsa también se puede
   inspeccionar de esta forma. Si caes durante un paso, R reinicia.
4. Cambia de aplicación con Alt+Tab. Al regresar, comprueba que X no
   aparece en el título ni mueve al personaje. Primero debes continuar
   con P o Start. Después puedes volver a pausar voluntariamente.
5. Pulsa R y comprueba que el título vuelve a la velocidad normal. Sal
   con Escape.

El juego filtra las pulsaciones de mando por muestra. En un equipo que
dibuje despacio, mantén los botones del salto y el paso juntos hasta ver
el avance. Los movimientos de cámara y de las plataformas se calculan
a la misma frecuencia física que los del personaje.

## Comprobación con informe

Añade `--informe` al arranque manual para generar un JSON en `build`. Tras
probar los controles, reanuda, deja que el personaje avance, cambia de
ventana, vuelve, espera a ver la pausa y pulsa P. Si usaste `--mando`,
reanuda con Start sin P. Deja avanzar la partida antes de salir con Escape.

Los campos `pasos_en_camara_lenta`, `pasos_en_pausa` y
`cambios_de_velocidad` recogen toda la sesión, incluidos los reinicios.
Cada paso suelto cuenta una sola vez, incluso si se pausó en cámara lenta.
`escala_final` vale 1 o 0,25. El reinicio restablece la escala sin sumar
una pulsación de B.

El resultado del informe sigue evaluando el [cambio de ventana](fase26-bloque99-pc.md).
Sin ese recorrido puede decir `incompleto` aunque los nuevos controles
funcionen. El código 0 acredita la vuelta, 2 indica que falta una etapa y
1 señala una incoherencia. La [comprobación del mando](fase26-bloque100-pc.md)
y la [medición de rendimiento de la GPU](fase25-prueba-pc.md) se pueden
hacer desde esta misma copia.
