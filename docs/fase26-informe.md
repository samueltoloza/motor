# Fase 26 · Tiempo y controles del Valle del Arco

**En curso.** Bloques 96–98 sobre `0318146`, 99 sobre `32f7a3d`,
100 sobre `6d67e7c` y 101 sobre `ee89d92`. La prioridad elegida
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
python -m games.plataformas.jugar_valle --manual --informe
python -m games.plataformas.jugar_valle --manual --mando --informe
python -m games.plataformas.jugar_valle --ventana
python -m benchmarks.fase26_valle --headless --perfil
python -m benchmarks.fase26_control --headless --perfil
python -m benchmarks.fase26_control --headless --mando --perfil
python -m benchmarks.fase26_tiempo --headless --perfil
python -m pytest tests/test_fase26.py tests/test_bloque99.py tests/test_bloque100.py tests/test_bloque101.py tests/test_input.py tests/test_jugabilidad.py --hardware
```

En manual, mantén W para avanzar. Con el personaje apoyado, pulsa y suelta
espacio. Pulsa P sobre la balsa y comprueba que el título indica pausa y que
la escena queda quieta. Espera unos segundos y vuelve a pulsar P. La balsa
debe continuar desde el mismo punto. R reinicia incluso en pausa voluntaria.
Si cambias de ventana, vuelve y pulsa P antes de usar R. Escape sale.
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

## Pruebas de integración de los bloques 96–98

El CI local `scripts/check.ps1 -Hardware` terminó con código 0 en el servidor.
Ruff y formato pasaron en 339 archivos. En 1.182,50 s se aprobaron **2.174
pruebas**, incluidas las 38 de esta fase. Una omisión de lectura del atlas
de sombras y cuatro fallos esperados previos (coste de clústeres, dos de red
y terreno) permanecen registrados. Cero fallos inesperados. El smoke del ECS
pasó. El chequeo informativo sin GIL no pudo ejecutarse porque `.venv-t`
apunta a un intérprete 3.14.3 ausente del servidor.

## 99 · Interrumpir y recuperar la partida

[Diseño](design/fase26-bloque99-v1.md) · [Panel y enmiendas](design/fase26-bloque99-panel.md) ·
[Revisión](fase26-revision.md) · [Prueba en el PC](fase26-bloque99-pc.md).

**T6 y T7.** Con el control anterior, un segundo de ausencia en el paso
480 movía al personaje 0,618530 m sobre la balsa y descartaba 52 pasos.
Se repitió dos veces con el mismo resultado. En la versión nueva, seis
secuencias de pérdida de foco y minimización conservaron el estado de
la partida, incluidos apoyo, balsa, cámara y descartes. Tras P y dos
medios pasos, el primer paso completo coincidió con el control neutro.
La salida sigue disponible. El modo automático conserva el avance
desatendido.

**T8.** La prueba de ventana real en el servidor, con eventos y tiempo
inyectados, registró seis ciclos, dos pasos de simulación, cuatro dibujos,
dos ciclos ocultos sin dibujo, una vuelta completa y cero descartes.
El informe opcional exige progreso dibujado antes y después de la pausa
en la misma partida. Una segunda interrupción incompleta invalida el
resultado. Se registra la activación inicial por separado. Una mera pausa
voluntaria no acredita la prueba.

**T9.** Se comparó el control manual anterior con el actual, y luego el
actual con la contabilidad del informe. Ambos usan el mismo consolidador
de entrada y W mantenida. CPython 3.14.5 en servidor, sin ventana ni GPU
concurrente y sin control térmico. Cada par tuvo una ronda de calentamiento
y cinco rondas de 585 muestras por brazo. Se alternó el orden en cada paso
y cada ronda, con suelo fijo intercalado cada 60 pasos. Una muestra exige
un único paso. Se comprueba la meta y el estado final. El dibujo se simula
como entregado. Quedan fuera del intervalo medido el sondeo nativo, la
validación del pintor, las esperas, las pausas y la escritura del JSON.

| Par | Ronda | p99 A (ms) | p99 B (ms) | B/A | B/suelo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Anterior y actual | 1 | 1,1653 | 1,0652 | 0,9141 | 0,4167 |
| | 2 | 0,7576 | 0,7838 | 1,0346 | 0,3079 |
| | 3 | 0,8654 | 0,8957 | 1,0351 | 0,3461 |
| | 4 | 0,8708 | 0,8532 | 0,9798 | 0,3327 |
| | 5 | 0,7875 | 0,7810 | 0,9918 | 0,3007 |
| Actual y con informe | 1 | 0,6486 | 0,6750 | 1,0407 | 0,2626 |
| | 2 | 0,6619 | 0,6572 | 0,9928 | 0,2599 |
| | 3 | 1,0184 | 1,0795 | 1,0600 | 0,4161 |
| | 4 | 0,6856 | 0,7035 | 1,0261 | 0,2692 |
| | 5 | 0,6472 | 0,6758 | 1,0441 | 0,2815 |

El primer par dio medianas de p99 de 0,8654 y **0,8532 ms**, suelo mediano
2,5801 ms y dispersión p90/p10 de 1,071. El segundo dio 0,6619 y **0,6758
ms**, suelo 2,5651 ms y dispersión 1,130. Ambos rangos de B/A cruzan 1.
No hay evidencia de una mejora estable. El perfil separado de 585 pasos
acumuló 0,424 s en la ruta observada, 0,398 s en el control, 0,017 s en la
consolidación de entrada y 0,005 s en el par de llamadas al informe.

El recorrido automático con ventana alcanzó 7/7 hitos en 585 pasos,
44,922 m de recorrido, 1,035 m de transporte y 100 de vida. Se registraron
75 ciclos con 75 dibujos y **1.419 pasos descartados por demora** con
renderizado por software. Estos descartes corresponden al ensayo de carga
en el servidor. La comprobación de interrupciones usa un reloj controlado.

## Integración del bloque 99

En el servidor, `.\scripts\check.ps1 -Hardware` terminó con código 0.
Ruff y el formato pasaron en 343 archivos. En 1.237,22 s se aprobaron
**2.220 pruebas**, 46 más que al abrir la fase. Una prueba omitida, cuatro
fallos esperados previos (clústeres, dos de red y terreno) y cero fallos
inesperados. Pasó el chequeo de arranque del ECS. La prueba informativa
sin GIL sigue sin ejecutarse porque falta el intérprete al que apunta
`.venv-t`.

## 100 · Mando en la partida manual

[Diseño](design/fase26-bloque100-v1.md) · [Panel](design/fase26-bloque100-panel.md) ·
[Revisión](fase26-revision.md) · [Guía de prueba física](fase26-bloque100-pc.md).

**T10.** El modo manual admite un mando opcional en el puesto 0. Palanca
izquierda o cruceta para caminar, A para saltar, Start para pausar o seguir
e Y para reiniciar. Se respetan los toques breves del teclado. A plena
intensidad, palanca y cruceta coincidieron con W en cada uno de los 585
pasos. El modo automático y el teclado por defecto siguen sin sondear el
mando. El adaptador de plataforma copia botones y ejes en bloque. El cálculo
de flancos reutiliza los dos búferes de salida.

**T11.** La desconexión observada sobre la balsa, con un salto pendiente
en el paso 480, canceló el salto y conservó la partida sin descartes. Para
reconectar o recuperar el foco se exige una lectura en reposo. Se puede
seguir con P aunque falte el mando. Los controles cubren también pausa
voluntaria, caída, reinicio, eje no finito y pérdida y recuperación de
foco en el mismo sondeo.

**T12.** Desde el comando de juego hasta el JSON, la prueba con ventana
real del servidor registró siete ciclos, cinco dibujos, tres pasos, dos
ciclos en segundo plano sin dibujos ni lecturas del mando y una vuelta
completa reanudada con Start. Se inyectaron reloj, teclado, cambio de foco
y respuestas de GLFW. El mismo caso pasó con ventana simulada. Si se
solicita `--mando --informe`, una reanudación sólo con P no acredita
el mando. La desconexión se contabiliza aparte del cambio de ventana.

**T13.** En CPython 3.14.5 del servidor, sin ventana ni carga de GPU y
con temperatura sin controlar. Tras una ronda de calentamiento se midieron
cinco rondas intercaladas AB/BA, alternando por muestra y por ronda.
Ambos brazos consolidan teclado y ejecutan el ciclo manual. B añade
un mando simulado con contador de lecturas y teclado vacío. El movimiento
se interrumpe en los pasos 12–14 y el salto ocurre en el 13. Se compara
cada paso con los otros dos recorridos, incluido un tercero con órdenes
directas a la sesión. Comprobaciones y suelo fijo cada 60 pasos quedan
fuera del cronómetro. Se excluyen el controlador físico, el dibujo, las
esperas y el informe de ventana.

| Ronda | Pasos por brazo | p99 teclado (ms) | p99 mando (ms) | Mando/teclado | Mando/suelo |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 588 | 1,2959 | 1,5003 | 1,1577 | 0,5770 |
| 2 | 588 | 0,7032 | 0,9375 | 1,3332 | 0,3558 |
| 3 | 588 | 0,7856 | 0,8552 | 1,0886 | 0,3349 |
| 4 | 588 | 0,8819 | 1,0420 | 1,1816 | 0,3897 |
| 5 | 588 | 0,8674 | 0,8976 | 1,0348 | 0,3455 |

Medianas de p99 de **0,8674 ms con teclado** y **0,9375 ms con mando**.
El control de suelo dio 2,6156 ms de mediana y p90/p10 de 1,127. El brazo
con mando fue más lento en cinco de cinco rondas, con cocientes de 1,0348
a 1,3332. La diferencia relativa varía demasiado para atribuirle un
porcentaje fijo. La primera ronda alcanzó 1,5003 ms con entrada incluida.
Queda pendiente la validación en frío. En el perfil separado hubo 589
lecturas, contando la inicial en reposo. Acumularon 0,023 s, incluidos
0,017 s de actualización de la plataforma y 0,007 s de zona muerta
dentro de esa actualización.

## Integración del bloque 100

El 25 de diciembre de 2026, `.\scripts\check.ps1 -Hardware` terminó
con código 0. Ruff y el formato pasaron en 345 archivos. En 1.315,16 s
pasaron **2.258 pruebas**, incluidas las 38 nuevas. Se mantuvieron una
omisión y los cuatro fallos esperados de clústeres, red y terreno. Cero
fallos inesperados. Pasó el arranque del ECS. La comprobación informativa
sin GIL sigue pendiente porque el intérprete de `.venv-t` no está instalado
en el servidor.

## 101 · Cámara lenta y avance paso a paso

[Diseño](design/fase26-bloque101-v1.md) · [Panel](design/fase26-bloque101-panel.md) ·
[Revisión](fase26-revision.md) · [Guía para el PC](fase26-bloque101-pc.md).

**T14.** En la partida manual, B alterna entre 1 y ¼ de velocidad y X
ejecuta un paso de 1/60 s durante una pausa voluntaria. Al pulsar B, el
intervalo transcurrido conserva su escala previa. La fracción de paso y
el salto pendiente sobreviven al cambio. Un segundo de demora dio ocho
pasos y siete descartes a escala ¼, frente a ocho y 52 a velocidad normal.
La ruta de avance continuo sin salto coincidió en los 585 pasos normales
y los 2.340 ciclos lentos. Con salto en el paso 13 se llegó en el 586,
sin divergencias de posición, velocidad, vida, apoyos, transporte, balsa
o cámara. Se contrastaron también los 586 pasos sueltos en ambas escalas.

**T15.** Teclado y mando admiten B y X, con una sola orden por muestra.
Un botón retenido al conectar impide habilitar el mando hasta volver al
reposo. La pérdida de foco y la desconexión bloquean X hasta reanudar
y entrar de nuevo en pausa voluntaria. Un reinicio recupera la velocidad
normal. Si el personaje cae durante la inspección, queda visible hasta
que el jugador decida reiniciar o continuar.

**T16.** La prueba del servidor con ventana real e intervalos y entradas
inyectados registró 12 ciclos, 11 dibujos, ocho pasos totales, tres en
cámara lenta, uno en pausa, dos cambios de velocidad y cero descartes.
Al avanzar con X y saltar cambió la imagen. La captura siguiente, sin
otra orden, coincidió píxel por píxel. El título pasó del paso 5 al 6,
retiró X al perder el foco y conservó la indicación de cámara lenta
hasta volver a pulsar B. Los pasos sueltos se cuentan por separado
de los lentos. El informe sigue requiriendo una vuelta real de foco.

**T17.** Banco en serie en CPython 3.14.5, servidor sin carga de GPU y
temperatura sin controlar. Por cada par se hizo una ronda de calentamiento
y cinco medidas, con el orden alternado por muestra y por ronda. Cada
brazo consolida la entrada y procesa 588 ciclos de un paso físico cada uno.
La duración simulada de un ciclo es de 1/60 s a velocidad normal,
4/60 s a escala ¼ y un segundo en pausa con una pulsación de X. Se
excluyen dos ciclos iniciales de preparación, el envío de eventos
sintéticos, la comparación de cada muestra con `Partida.paso` directa,
el suelo intercalado cada 60 pasos, el informe y el dibujo. Las trayectorias
usan tres pasos sin dirección, 12–14, y salto en el 13. Se verifica también
que no hay avances durante la preparación.

| Par | Ronda | p99 normal (ms) | p99 modalidad (ms) | Modalidad/normal | Modalidad/suelo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cámara lenta | 1 | 0,8204 | 0,6824 | 0,8318 | 0,2527 |
| | 2 | 1,1733 | 0,8236 | 0,7020 | 0,3350 |
| | 3 | 0,7169 | 0,7240 | 1,0100 | 0,2765 |
| | 4 | 0,9907 | 0,7241 | 0,7310 | 0,2948 |
| | 5 | 0,7266 | 0,6531 | 0,8988 | 0,2538 |
| Paso en pausa | 1 | 0,6877 | 0,6817 | 0,9912 | 0,2577 |
| | 2 | 1,0446 | 1,0456 | 1,0010 | 0,3985 |
| | 3 | 0,7262 | 0,7351 | 1,0122 | 0,2784 |
| | 4 | 1,0953 | 0,7561 | 0,6902 | 0,2786 |
| | 5 | 0,6722 | 0,6732 | 1,0014 | 0,2566 |

Medianas de p99 de 0,8204 y **0,7240 ms** para el primer par, 0,7262 y
**0,7351 ms** para el segundo. Suelos de 2,5780 y 2,6368 ms y dispersión
p90/p10 de 1,133 y 1,056 respectivamente. Los dos intervalos de cocientes
cruzan 1. Los datos no muestran una mejora o penalización estable. El
perfil separado acumuló 1,532 s en 2.360 llamadas al control, con
1,474 s en la sesión. Las 588 llamadas a `step_once` acumularon 0,004 s.

## Integración del bloque 101

El 25 de diciembre de 2026, `.\scripts\check.ps1 -Hardware` terminó
con código 0. Ruff y el formato pasaron en 347 archivos. La suite aprobó
**2.300 pruebas en 1.268,96 s**, incluidas las 42 del nuevo bloque.
Quedaron una omisión y cuatro fallos esperados previos de clústeres,
red y terreno, sin fallos inesperados. Pasó el arranque del ECS.
La prueba informativa sin GIL no pudo ejecutarse por la ausencia del
intérprete al que apunta `.venv-t`.

## Deuda y alcance

La fase queda abierta localmente. Para contrastar sensaciones de control
y fluidez falta probar el modo manual en el PC con aceleración gráfica
y un mando físico en el primer puesto. Los eventos de mando que empiezan
y acaban entre dos lecturas pueden pasar inadvertidos.
La entrada se agrupa por dibujo. La posición visual se toma del último
paso ejecutado, sin interpolación entre dos posturas. La partida sigue
usando el pintor compartido del juego y no migra aún al bucle de `Engine`.
La publicación remota queda pendiente de autorización.
