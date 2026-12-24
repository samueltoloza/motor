# Fase 26 · Tiempo y controles del Valle del Arco

**En curso. Primer incremento local sobre `0318146`.** La prioridad elegida
para la apertura es que la velocidad del juego dependa del tiempo transcurrido.
Sigue pendiente la [medición en frío del PC](fase25-prueba-pc.md) de la fase 25.

[Diseño](design/fase26-v1.md) · [Panel](design/fase26-v1-panel.md) ·
[Enmiendas](design/fase26-v2.md) · [ADR-0009](adr/ADR-0009-tiempo-valle.md) ·
[Revisión y refutación](fase26-revision.md).

## Qué se puede probar

En un PC Windows con `uv`, descomprime el ZIP en una carpeta nueva. Abre
PowerShell donde estén `uv.lock` y `pyproject.toml`. Prepara el entorno
con `uv sync --locked --python 3.14 --group dev`. Con el entorno activo
puedes usar los comandos siguientes. Sin activarlo, sustituye `python`
por `.\.venv\Scripts\python.exe`.

```powershell
python -m games.plataformas.jugar_valle --manual
python -m games.plataformas.jugar_valle --ventana
python -m benchmarks.fase26_valle --headless --perfil
python -m pytest tests/test_fase26.py --hardware
```

En manual, mantén W para avanzar. Con el personaje apoyado, pulsa y suelta
espacio. Pulsa P sobre la balsa y comprueba que el título indica pausa y que
la escena queda quieta. Espera unos segundos y vuelve a pulsar P. La balsa
debe continuar desde el mismo punto. R reinicia incluso en pausa. Escape sale.
Al cerrar se imprimen ciclos de ventana, dibujos y pasos descartados por
demora. El modo automático recorre el mismo nivel y cierra en la meta.

## 96 · Reloj fijo y trayectoria

Antes, en cuatro segundos se avanzaban 9,399 m a 30 Hz y 19,399 m a 60 Hz.
Ahora la partida llama al mismo `Partida.paso` tantas veces como determina
`GameClock`, hasta ocho. Las 353 cadencias enteras entre 8 y 360 Hz dieron
600 pasos en diez segundos sintéticos con intervalos constantes. La ruta
termina al alcanzar la meta, antes de diez segundos.

| Hz simulados | Ciclos hasta la meta | Pasos ejecutados | Descartados |
| ---: | ---: | ---: | ---: |
| 24 | 234 | 585 | 0 |
| 30 | 293 | 585 | 0 |
| 60 | 585 | 585 | 0 |
| 120 | 1.170 | 585 | 0 |
| 144 | 1.404 | 585 | 0 |

T1 contrasta seis recorridos completos, incluido 15 Hz, con la referencia
sin ventana. Se comprueban posición, velocidad, vida, hitos, transporte,
origen de la balsa, cámara y apoyo en cada uno de los 585 pasos.

## 97 · Entrada, pausa y detención

- **T2.** Se leen los eventos antes del paso. La muestra de dirección se usa
  durante toda la tanda. El salto breve se conserva si no hay paso y se
  consume una vez, incluso si el personaje aterriza a mitad de tanda.
- **T3.** La imagen de pausa inicial coincide píxel por píxel en dos dibujos
  con 16 submallas. La partida no avanza en ninguno. La entrada pendiente se
  descarta al pausar o reiniciar y el intervalo de pausa no se recupera.
- **T4.** Tras un segundo de demora se ejecutan ocho pasos y se registran
  52 descartes. Sin puente se corta al paso 161. Al saltar en el paso 13 y
  mantener avance se llega en el 586 sin necesitar los hitos de la ruta
  automática. El límite de 1.200 pasos del modo automático se respeta dentro
  de la tanda.

## 98 · Medición en servidor

T5 en CPython 3.14.5, sin GPU concurrente ni control térmico. Cinco rondas
sobre el mismo nivel, 585 pasos por brazo y ronda. Se invierte el orden entre
pasos y entre rondas. Se intercala el suelo cada 60 pasos. Se mide la
simulación directa y la sesión automática que solicita un paso por intervalo.
El coste de entrada de teclado, el dibujo y el sueño de la ventana quedan
fuera del intervalo medido.

| Ronda | p99 directo (ms) | p99 con reloj (ms) | Con reloj / directo | Con reloj / suelo |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0,7864 | 0,8869 | 1,1279 | 0,3740 |
| 2 | 0,6711 | 0,6559 | 0,9773 | 0,2366 |
| 3 | 0,7621 | 0,7132 | 0,9358 | 0,2873 |
| 4 | 0,6935 | 0,6429 | 0,9271 | 0,2519 |
| 5 | 0,8272 | 1,0324 | 1,2480 | 0,4059 |

Medianas de p99 de 0,7621 ms y **0,7132 ms con reloj**, por debajo de los
1,5 ms de simulación. Suelo mediano de 2,5272 ms y dispersión p90/p10 de
1,186. El cociente cruza 1 y varía entre 0,9271 y 1,2480. Estas medidas no
permiten afirmar una mejora o una penalización estable. El perfil separado
acumuló 0,388 s en 585 llamadas a la sesión, 0,376 s en el paso de la partida
y 0,005 s en el reloj. Los tiempos acumulados incluyen su instrumentación.

En la última ejecución con ventana del servidor hubo **75 ciclos y 75
dibujos**. Se llegó a los siete hitos en 585 pasos, con 44,922 m recorridos,
1,035 m de transporte y 100 de vida. Hubo 1.401 descartes por demora,
frente a 1.478 en la prueba anterior. Con renderizado por software el límite
de ocho pasos protege la respuesta del bucle y se pierde tiempo de juego.
Los dibujos de la tabla son sintéticos. Los 60 FPS de presentación en la
GPU del PC siguen sin verificar.

## Pruebas de integración

El CI local `scripts/check.ps1 -Hardware` terminó con código 0 en el servidor.
Ruff y formato pasaron en 339 archivos. En 1.182,50 s se aprobaron **2.174
pruebas**, incluidas las 38 de esta fase. Una omisión de lectura del atlas
de sombras y cuatro fallos esperados previos (coste de clústeres, dos de red
y terreno) permanecen registrados. Cero fallos inesperados. El smoke del ECS
pasó. El chequeo informativo sin GIL no pudo ejecutarse porque `.venv-t`
apunta a un intérprete 3.14.3 ausente del servidor.

## Deuda y alcance

La fase queda abierta localmente. Para contrastar sensaciones de control
y fluidez falta probar el modo manual en el PC con aceleración gráfica.
La entrada se agrupa por dibujo. La posición visual se toma del último
paso ejecutado, sin interpolación entre dos posturas. La partida sigue
usando el pintor compartido del juego y no migra aún al bucle de `Engine`.
La publicación remota queda pendiente de autorización.
