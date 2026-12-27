# Fase 37b · Física 3D dentro del presupuesto de 1,5 ms

[Diseño](design/fase37b-v1.md) · [Panel](design/fase37b-panel.md) · [ADR-0026](adr/ADR-0026-fisica-3d.md) · [Revisión](fase37b-revision.md) · [Banco](../benchmarks/phase37b_rigid.py)

En el servidor de referencia, el paso restaurado bajó de **3,256 a
0,432 ms de mediana** con la extensión recompilada, una aceleración de
**7,54 veces**. El p99 de **0,653 ms** deja 0,847 ms de margen sobre
la partida de 1,5 ms. Esta partida es compartida con otros trabajos
de CPU. Se midió únicamente la física de la escena indicada.

## Repetir en Windows

Con CPython 3.14.5 o posterior de la serie 3.14, uv y Visual Studio
Build Tools con C++ x64, desde el repositorio actualizado y sin procesos
que mantengan cargado el binario anterior, ejecutar en PowerShell

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m scripts.build_native
.\.venv\Scripts\python.exe -m pytest tests/test_phase37b.py tests/test_phase37.py
.\.venv\Scripts\python.exe -m benchmarks.phase37b_rigid --headless --perfil
```

El banco exige la extensión actual y compara las dos rutas nativas
antes de medir. Sale con error si difieren los estados iniciales o
finales de referencia, si cambia la carga o si la mediana o el p99
agregado del paso restaurado superan 1,5 ms. Las pruebas unitarias
comprueban el comportamiento sin fijar tiempos absolutos en CI.

## Método

Xeon Bronze 3106, Windows, CPython 3.14.5 con GIL, MSVC /O2, sin ventana.
Estado térmico sin control ni lectura independiente de temperatura.
No se certifica arranque en frío ni latencia de tiempo real. Se conservaron
todas las muestras, incluidas las interrupciones del servidor.

Se reprodujo la [escena original](fase37-informe.md) con once sólidos,
plano, diez pivotes, impulso (12, 0, 9) al torso y 160 pasos de preparación.
Se miden los mismos setters de restauración y un paso completo de 1/60 s
con dos subpasos y ocho iteraciones por subpaso. El resultado tiene 18
contactos. A usa el recorrido de la fase 37 y el núcleo de impulsos
compartido. B usa el paso completo en C. Los dos mundos comparten una
instantánea de entrada y se alterna el orden dentro de cada par.
Cinco rondas de 200 pares en un proceso y otras cinco para el control B/B.
Se elige el índice redondeado de 0,99 × (n − 1) en las muestras ordenadas.

## Resultados

Tiempos en ms. Los puntos decimales reproducen la salida del banco.

| Comparación | A p50/p99 | B p50/p99 | Medianas B/A por ronda | Delta pareada | Suelo | Dispersión |
|---|---|---|---|---|---|---|
| Paso B/A | 3.25585/4.93240 | 0.43195/0.65280 | 0.13223 · 0.13240 · 0.13242 · 0.13276 · 0.13230 | -2.824600 | 2.4663 | 1.068 |
| Control B/B | 0.41350/0.64510 | 0.41225/0.78180 | 1.00135 · 1.00061 · 0.99791 · 0.99743 · 0.99416 | -0.000400 | 2.5079 | 1.105 |

| Serie de 1.000 pasos | p50 | p99 | p99 por ronda | Más de 1,5 ms |
|---|---|---|---|---|
| B con restauración | 0.43195 | 0.65280 | 0.6376 · 0.6656 · 0.5158 · 0.5051 · 0.8336 | 3 |
| B en control nulo | 0.41225 | 0.78180 | 0.4833 · 0.5002 · 1.1526 · 0.4769 · 0.5308 | 2 |
| B sin restauración | 0.31400 | 0.37540 | 0.3394 · 0.3362 · 0.3665 · 0.3808 · 0.3837 | 0 |

La última fila mide 1.000 actualizaciones consecutivas sin reponer
la postura. Se observaron de 13 a 26 contactos. El perfil de 200 pasos
restaurados atribuyó 0,041 de 0,135 s al paso C y 0,034 s a la validación
de vectores durante la restauración. El cambio no reduce iteraciones,
no duerme cuerpos ni guarda poses entre pasos.

Se repitió también la función original `physics(False)` del banco F37
con 12 pares por ronda y 18 contactos en ambos brazos. La referencia
Python dio 17,16310/19,92420 ms frente a 0,46255/0,61360 ms de B.
Cocientes por ronda 0,02687 · 0,02720 · 0,02695 · 0,02682 · 0,02649.
Suelo 2,5461 y dispersión 2,432. Control B/B 1,01264 · 1,00317 ·
0,98821 · 1,01333 · 0,94114 con suelo 2,5824 y dispersión 1,123.
El dictamen se basa en los 1.000 pares de la comparación nativa.

## Alcance

La extensión es opcional y se construye localmente. Al actualizar desde
la fase 37 hay que recompilarla para obtener esta mejora. El wheel
portable conserva la referencia. Las subclases con comportamiento propio
mantienen el recorrido anterior. Los tiempos no se extrapolan a otras
escenas, equipos, capas de render o al coste global del juego.

## CI local

En Windows se compiló `rigid_ext` con MSVC y se ejecutaron 209 pruebas
específicas de la fase 37, de esta optimización y de idioma. Pasaron las 209.
El CI completo `./scripts/check.ps1 -Hardware` terminó con código 0.
Pasaron Ruff, formato y arranque ECS. Pytest registró
`2894 passed, 1 skipped, 3 xfailed in 1438.10s`. La comprobación informativa sin GIL
quedó sin ejecutar porque falta el intérprete de `.venv-t`.
