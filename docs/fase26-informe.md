# Fase 26 · Tiempo y controles del Valle del Arco

**Cierre local, 25 de diciembre de 2026.** Bloques 96–98 sobre `0318146`, 99 sobre `32f7a3d`,
100 sobre `6d67e7c`, 101 sobre `ee89d92`, 102 sobre `b432dfb`, 103 sobre
`4aae64a`, 104 sobre `373d769` y 105 sobre `d1cc567`. La prioridad elegida
para la apertura es que la velocidad del juego dependa del tiempo transcurrido.
Sigue pendiente la [medición en frío del PC](fase25-prueba-pc.md) de la fase 25.

[Diseño](design/fase26-v1.md) · [Panel](design/fase26-v1-panel.md) ·
[Enmiendas](design/fase26-v2.md) · [ADR-0009](adr/ADR-0009-tiempo-valle.md) ·
[ADR-0010](adr/ADR-0010-diagnosticos-recursos.md) ·
[Revisión y refutación](fase26-revision.md) · [Verificación en PC](fase26-bloque105-pc.md).

## Qué se puede probar

En un PC Windows con `uv`, descomprime el ZIP en una carpeta nueva. Abre
PowerShell donde estén `uv.lock` y `pyproject.toml`. Prepara el entorno
con `uv sync --locked --python 3.14 --group dev`. Con el entorno activo
puedes usar los comandos siguientes. Sin activarlo, sustituye `python`
por `.\.venv\Scripts\python.exe`.

```powershell
python -m scripts.verificar_fase26 --headless
python -m scripts.verificar_fase26 --ventana
python -m games.plataformas.jugar_valle --manual
python -m games.plataformas.jugar_valle --manual --informe
python -m games.plataformas.jugar_valle --manual --mando --informe
python -m games.plataformas.jugar_valle --ventana
python -m games.plataformas.jugar_valle --ventana --cadencia
python -m games.plataformas.jugar_valle --manual --cadencia
python -m benchmarks.fase26_valle --headless --perfil
python -m benchmarks.fase26_control --headless --perfil
python -m benchmarks.fase26_control --headless --mando --perfil
python -m benchmarks.fase26_tiempo --headless --perfil
python -m benchmarks.fase26_marca --headless --perfil
python -m benchmarks.fase26_cadencia --headless --perfil
python -m benchmarks.fase26_estabilidad --headless --perfil
python -m pytest tests/test_bloque105.py tests/test_bloque104.py tests/test_terrain.py tests/test_assets.py tests/test_puertas_absolutas.py tests/test_layering.py tests/test_bloque103.py tests/test_bloque102.py tests/test_bloque101.py tests/test_bloque100.py tests/test_bloque99.py tests/test_jugabilidad.py tests/test_input.py tests/test_fase26.py tests/test_slice.py::TestSeparacionMotorJuego --hardware
```

En manual, mantén W para avanzar. Con el personaje apoyado, pulsa y suelta
espacio. Pulsa P sobre la balsa y comprueba que el título indica pausa y que
la escena queda quieta. Espera unos segundos y vuelve a pulsar P. La balsa
debe continuar desde el mismo punto. R reinicia incluso en pausa voluntaria.
Para [practicar un tramo](fase26-bloque102-pc.md), pulsa C para marcar
y Z para volver. En mando usa LB y RB. Ambas órdenes dejan el juego en pausa.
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

## 102 · Marca de práctica en memoria

[Diseño](design/fase26-bloque102-v1.md) · [Panel](design/fase26-bloque102-panel.md) ·
[Revisión](fase26-revision.md) · [Guía para el PC](fase26-bloque102-pc.md).

**T18.** Se comparó cada paso físico con una partida directa después de
dos retornos y dos desvíos de ocho pasos en sentidos opuestos. Se marcó
al inicio, en vuelo tras saltar en el paso 13, en hielo, en lodo y sobre la
balsa, en los pasos 0, 40, 250, 320 y 480 respectivamente. La llegada fue
idéntica en el paso 585, o en el 586 tras el salto. Las placas conservaron
el efecto aplicado. En tres repeticiones por placa, el personaje mantuvo
90 de vida tras las brasas y 8,7 m/s de velocidad vertical en el primer
paso después del impulso. Los dos mundos con desplazamientos pendientes de
0,2 y 0,3 m transportaron al personaje según su propia trayectoria.

**T19.** C o LB sustituye la marca y Z o RB vuelve a una copia independiente.
Ambas órdenes pausan y cancelan cualquier salto pendiente. Al recuperar una
marca a escala ¼ se conservaron los siete descartes posteriores, el reloj
de pared llegó a siete ciclos y el de simulación volvió al paso 1. Fueron
necesarios cuatro intervalos de 1/60 s para avanzar de nuevo tras reanudar.
Una caída conserva la marca y R o Y la borra. La seguridad al cambiar de
ventana o desconectar el mando se verificó también con botones retenidos
y una cola saturada de 512 eventos.

**T20.** Con ventana real del servidor, entradas e intervalos sintéticos,
los dos retornos reprodujeron la imagen del paso 1 píxel por píxel. Las
dos capturas del salto en el paso 2 coincidieron entre sí y diferían de la
marca. El JSON registró 12 ciclos, 11 dibujos, una captura de estado, dos
vueltas a la marca, dos avances en pausa y cero reinicios o descartes.
Se ejecutaron cinco pasos en total aunque la última trayectoria terminó
en el paso 3. El resultado de cambio de ventana exige además reanudar y
progresar en primer plano. Una vuelta a la marca por sí sola no lo acredita.

**T21.** Servidor con CPython 3.14.5, sin ventana y con temperatura sin
controlar. Se ejecutó una ronda de calentamiento y cinco rondas de 300
pares por operación, alternando el orden por pareja y ronda. El control
es esperar en pausa en el paso 480. El tramo medido incluye consolidar la
entrada de teclado y procesarla con un segundo simulado de espera, siempre
sin avance físico. Se excluyen el envío de eventos, la preparación, el
informe, el dibujo, los controles de estado, X tras cada vuelta y Z para
preparar la captura siguiente. Cada 60 pares se intercaló fuera del tiempo
medido el trabajo fijo de 5.760.000 operaciones de coma flotante.

Primera serie, antes de declarar los campos de la marca de forma explícita
para el auditor de separación entre juego y motor.

| Orden | Ronda | p99 espera (ms) | p99 orden (ms) | Orden/espera | Orden/suelo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Marcar | 1 | 0,0925 | 0,2306 | 2,4927 | 0,0896 |
| | 2 | 0,0914 | 0,2217 | 2,4249 | 0,0860 |
| | 3 | 0,0916 | 0,2296 | 2,5052 | 0,0884 |
| | 4 | 0,3919 | 0,8993 | 2,2947 | 0,3241 |
| | 5 | 0,1011 | 0,3136 | 3,1029 | 0,1178 |
| Volver | 1 | 0,0914 | 0,2376 | 2,5993 | 0,0931 |
| | 2 | 0,1150 | 0,3323 | 2,8889 | 0,1295 |
| | 3 | 0,0910 | 0,4175 | 4,5900 | 0,1628 |
| | 4 | 0,0912 | 0,2308 | 2,5303 | 0,0888 |
| | 5 | 0,0991 | 0,4160 | 4,1969 | 0,1599 |

Las medianas de p99 fueron 0,0925 y **0,2306 ms** para marcar, 0,0914 y
**0,3323 ms** para volver. La cuarta ronda de captura fue la más lenta
en ambos brazos. Se conservan todas las rondas. Los suelos medianos fueron
2,6477 y 2,5764 ms, con dispersión p90/p10 de 1,094 y 1,045. Copiar el
estado tiene un coste medible que se paga sólo al ejecutar la orden.
El perfil separado registró 901 copias en 0,319 s acumulados, de los
cuales 0,219 s corresponden a la copia profunda de la cámara y 0,066 s
a las bifurcaciones del mundo. Incluye operaciones de preparación y control.

Tras la [corrección de integración](fase26-revision.md) se repitió el
mismo ensayo en serie sobre el código final.

| Orden | Ronda | p99 espera (ms) | p99 orden (ms) | Orden/espera | Orden/suelo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Marcar | 1 | 0,1019 | 0,2431 | 2,3846 | 0,0940 |
| | 2 | 0,0997 | 0,2287 | 2,2936 | 0,0892 |
| | 3 | 0,0903 | 0,2280 | 2,5250 | 0,0891 |
| | 4 | 0,0916 | 0,2218 | 2,4214 | 0,0868 |
| | 5 | 0,0910 | 0,2338 | 2,5690 | 0,0926 |
| Volver | 1 | 0,0780 | 0,2419 | 3,0998 | 0,0950 |
| | 2 | 0,0923 | 0,2292 | 2,4823 | 0,0895 |
| | 3 | 0,0903 | 0,2368 | 2,6219 | 0,0930 |
| | 4 | 0,0922 | 0,2455 | 2,6618 | 0,0950 |
| | 5 | 0,1123 | 0,4063 | 3,6179 | 0,1578 |

En la serie final, medianas de p99 de **0,2287 ms** al marcar y
**0,2419 ms** al volver frente a 0,0916 y 0,0922 ms en espera. Suelos
medianos de 2,5600 y 2,5706 ms y dispersión p90/p10 de 1,037 y 1,049.
El perfil dio 0,311 s en las 901 copias, 0,211 s en la cámara y 0,064 s
en la bifurcación del mundo. La variabilidad entre rondas impide atribuir
la diferencia entre series a la declaración de campos.

Se repitió también el banco de tiempo del bloque 101 para comprobar la
trayectoria, con una ronda de 588 pasos por modalidad. Los p99 fueron
0,7220 y 0,6888 ms para velocidad normal y cámara lenta, 0,7405 y
0,6924 ms para velocidad normal y avance en pausa. Los suelos fueron
2,5424 y 2,6086 ms con dispersión 1,203 y 1,388. Una ronda no permite
concluir que haya una variación de rendimiento frente al bloque anterior.

## Integración del bloque 102

El 25 de diciembre de 2026, tras corregir la declaración de campos de
la marca, `.\scripts\check.ps1 -Hardware` terminó con código 0. Ruff y
la comprobación de formato pasaron en 349 archivos. Se aprobaron **2.350
pruebas en 1.183,39 s**, incluidas las 50 nuevas. Hubo una omisión y los
cuatro fallos esperados anteriores en clústeres, red y terreno. Cero
fallos inesperados. Pasó la prueba de arranque del ECS. La comprobación
informativa sin GIL quedó sin ejecutar por falta del intérprete de
`.venv-t`. Los ensayos de ventana y mando del servidor no acreditan
rendimiento en GPU física ni una prueba con un dispositivo real.

## 103 · Medir la cadencia de dibujo

[Diseño](design/fase26-bloque103-v1.md) · [Panel](design/fase26-bloque103-panel.md) ·
[Revisión](fase26-revision.md) · [Guía de medición en el PC](fase26-bloque103-pc.md).

**T22.** La opción `--cadencia` mide cuánto tiempo pasa entre dos
finales de dibujo en CPU durante el juego activo. La tasa cubre toda
la sesión por velocidad. Los percentiles lineales se calculan al salir
con hasta 8.192 intervalos recientes por velocidad. Las dos series de
duraciones usan 128 KiB en total. Con 8.192 muestras de 100 ms seguidas
de 8.192 de 10 ms, la tasa global fue 18,1818 dibujos/s y los percentiles
recientes p50 y p99 fueron ambos de 10 ms.

Un segundo sintético con un dibujo de referencia en el instante inicial
dio las siguientes cantidades de intervalos. Las ternas indican cuántos
transcurrieron sin paso físico, con un paso y con varios, en ese orden.

| Dibujos/s | Velocidad normal | Velocidad ¼ |
| ---: | ---: | ---: |
| 30 | 0 / 0 / 30 | 15 / 15 / 0 |
| 60 | 0 / 60 / 0 | 45 / 15 / 0 |
| 120 | 60 / 60 / 0 | 105 / 15 / 0 |
| 144 | 84 / 60 / 0 | 129 / 15 / 0 |
| 240 | 180 / 60 / 0 | 225 / 15 / 0 |
| 360 | 300 / 60 / 0 | 345 / 15 / 0 |

**T23.** En 25 ciclos con pausa, X, C, Z, cambios de velocidad, pérdida
de foco, desconexión, caída y reinicio, se observaron 24 dibujos. Siete
se hicieron en pausa. Los ocho intervalos normales válidos abarcaron 11
pasos y los tres lentos otros dos. El total de 16 incluye además el paso
previo a la primera referencia y dos pasos sueltos. El jugador terminó en
el paso 1. El informe de foco dio `comprobado`. Dos ciclos seguidos sin
superficie durante juego continuo permitieron medir 17 pasos entre dibujos.
La misma falta de superficie durante una transición de pausa, marca,
reinicio o velocidad no generó ningún intervalo falso.

**T24.** En la ventana real con eventos y reloj de simulación inyectados
se comprobaron ambos informes en la misma partida. Ocho ciclos, siete
dibujos, cinco pasos históricos y cuatro intervalos activos. Al simular
un fallo de adquisición de la superficie quedaron seis dibujos y tres
intervalos, uno de ellos con dos pasos. La ruta sintética automática
completó 585 pasos en 74 ciclos con 74, 73 y cero dibujos según la
superficie disponible. En la última variante se comunicó `sin_datos`.

En un recorrido adicional con tiempo real del servidor, el adaptador
**Microsoft Basic Render Driver** utilizó CPU y D3D12. Marcó victoria
con siete hitos, 585 pasos, 79 dibujos y 1.444 pasos descartados por demora.
Los 78 intervalos activos sumaron 33,9352 s. Uno no tuvo paso, tres tuvieron
un paso y 74 agruparon varios. El máximo fue de ocho. Se observaron 2,30
dibujos/s con p50 de 436,13 ms y p99 de 854,30 ms. Se trata de una sola
comprobación funcional con renderizado por software, sin control térmico
ni estimación de dispersión entre recorridos. Para evaluar el equipo
con GPU sigue pendiente la [comparación en PC](fase26-bloque103-pc.md).

**T25.** En el servidor con CPython 3.14.5, en serie, sin ventana y con
temperatura sin controlar. Una ronda de calentamiento y cinco medidas.
Se alternó el orden de ambos brazos por pareja y por ronda, con una muestra
del suelo cada 60 ciclos. Cada brazo ejecutó 1.170 ciclos de 1/120 s
simulado hasta el paso 585. Ambos consolidan la entrada y ejecutan el
control manual. El segundo añade el informe de cadencia, incluida la
lectura de reloj y la anotación de control de cada instante. Se simula la
disponibilidad de la superficie fuera del intervalo medido. También se
excluyen el contraste físico por ciclo, los percentiles y la escritura.

| Ronda | p99 manual (ms) | p99 con observación (ms) | Con/sin observación | Con observación/suelo |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1,1435 | 1,7346 | 1,5170 | 0,6539 |
| 2 | 1,0212 | 1,0231 | 1,0019 | 0,3946 |
| 3 | 0,7271 | 0,7286 | 1,0020 | 0,3212 |
| 4 | 0,8691 | 0,9717 | 1,1181 | 0,3642 |
| 5 | 0,6870 | 0,8035 | 1,1696 | 0,3069 |

Medianas de p99 de **0,8691 y 0,9717 ms**. El suelo mediano fue
2,6075 ms y su dispersión p90/p10 fue 1,247. El coste observado varía
entre rondas. Los datos no justifican atribuirle un porcentaje estable.
En el perfil separado se acumularon 0,015 s en 1.170 observaciones y
0,003 s dentro de ellas en las 818 actualizaciones de intervalos.
Hubo 819 dibujos simulados y 351 ciclos sin dibujo. Se verificaron 350
intervalos sin paso, 351 con uno y 117 con dos, además de la tasa y ambos
percentiles mediante un cálculo independiente sobre los 819 instantes
registrados por el banco.

## Integración del bloque 103

El conjunto de entrada, jugabilidad, separación del motor y fase 26
aprobó **315 pruebas en 105,52 s**. El 25 de diciembre de 2026, la
tercera ejecución de `.\scripts\check.ps1 -Hardware` terminó con código 0.
Pasaron Ruff y formato en 352 archivos y el arranque del ECS.
**2.395 pruebas aprobadas en 1.209,71 s**, incluidas las 45 nuevas,
una omitida y los cuatro fallos esperados de clústeres, red y terreno.
No hubo fallos inesperados en esta ejecución. Faltó el intérprete de
`.venv-t` para el ensayo informativo sin GIL.

En los dos primeros intentos fallaron, por separado, una comparación de
coste de terreno y una carga concurrente de archivos. Ambos pasaron en la
tercera ejecución sin cambios en el código o los umbrales. Quedan
[documentadas las repeticiones y su dispersión](fase26-revision.md).
Las causas de la variación y de la espera de carga siguen sin aislar.

## 104 · Estabilidad y rendimiento

[Diseño](design/fase26-bloque104-v1.md) · [Panel](design/fase26-bloque104-panel.md) ·
[Revisión](fase26-revision.md) · [ADR-0010](adr/ADR-0010-diagnosticos-recursos.md) ·
[Guía del PC](fase26-bloque104-pc.md).

**T26. Terreno.** La caché transforma cada eje una vez en doble precisión.
Compara la celda ya recortada y convierte a precisión simple sólo la
fracción local. Reutiliza el espacio entre ejes, conserva las esquinas
hasta cambiar de celda y escribe la bilineal en el destino en cada paso.
Coincidieron todas las alturas verificadas con el muestreo directo. Para
32.000 agentes, los datos de los arrays persistentes pasan de 2.176.000
a 2.368.000 bytes en 15 búferes, **192.000 bytes adicionales**.

Medidas en serie en el servidor con CPython 3.14.5, sin ventana y sin
control térmico. El suelo es la mediana del trabajo fijo intercalado.
Su dispersión se expresa como p90/p10. Se ejecutó el criterio original
con `--runxfail` en ocho procesos antes de retirar la marca de fallo
esperado de C14. Cada ejecución usa el p50 global de 300 pasos en cinco
bloques de 60, con 32.000 agentes a 1,5 m/s y mediana de 1.013 recargas
por paso. Las dos últimas columnas corresponden a la otra prueba, con
posiciones fijas y 20 pares de muestreo completo y caché.

| Serie | Suelo (ms) | Dispersión | p50 (ms) | p99 (ms) | p50/suelo | Mediana todos/caché | Mín.–máx. |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2,5465 | 1,081 | 0,9736 | 2,3910 | 0,3823 | 7,75 | 6,43–10,01 |
| 2 | 2,6264 | 1,055 | 1,0101 | 1,1548 | 0,3846 | 5,43 | 4,51–6,63 |
| 3 | 2,5334 | 1,352 | 1,0131 | 1,8946 | 0,3999 | 6,83 | 5,34–8,81 |
| 4 | 2,5647 | 1,056 | 1,0029 | 1,1580 | 0,3911 | 5,62 | 4,58–9,01 |
| 5 | 2,5468 | 1,063 | 0,9852 | 1,4272 | 0,3869 | 5,47 | 4,13–8,77 |
| 6 | 2,5335 | 1,068 | 0,9612 | 1,1989 | 0,3794 | 5,86 | 4,80–7,57 |
| 7 | 2,4850 | 1,061 | 0,9738 | 1,4289 | 0,3919 | 5,74 | 4,29–7,27 |
| 8 | 2,5291 | 1,035 | 0,9756 | 1,0918 | 0,3857 | 5,22 | 2,32–7,38 |

Las ocho series quedaron entre el 75 % y el 79 % del límite de **0,506**
suelos. La mediana pareada superó **2** en todas. La dispersión de la
tercera serie superó 1,30. Se mantiene como diagnóstico según el criterio
original. Queda pendiente repetir la medición en el PC del usuario.

**T27. Recursos.** El bucle de E/S publica cada resultado antes de enviar
la excepción al escritor de diagnósticos. Al retener el registro de un
archivo dañado, el GLB sano pasó de seguir pendiente tras 200 sondeos
a estar listo en dos. Se verificaron ambos órdenes de petición, el
cierre, el reinicio y la recarga tras reparar el archivo. Si se satura
la cola de registro, el contador `diagnostics_dropped` permite detectar
pérdidas de diagnósticos. Los siete resultados de la ráfaga de prueba
se entregaron incluso con tres descartes de registro. Una escritura
externa bloqueada puede mantener vivo al escritor auxiliar tras el plazo
de cierre. Las pruebas reproducen un mecanismo suficiente para la espera
del bloque 103. La causa concreta de aquel incidente sigue sin confirmar.

**T28. Comparación con la caché del bloque 103.** Se cargó el módulo de
`373d769` y la versión actual en el mismo proceso. Tras una ronda de
calentamiento se midieron cinco series de 300 pasos. Se alternó el orden
por paso y ronda sobre la misma escena móvil. Las comprobaciones y el
muestreo del suelo cada 60 pasos se hicieron fuera del intervalo medido.
En cada par de columnas figuran primero la versión anterior y después
la actual. La razón se calcula para cada pareja antes de resumirla.

| Ronda | p50 (ms) | p99 (ms) | Razón p50 [p10–p90] | Suelo (ms) | Dispersión | p50/suelo |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1,8402 / 1,1314 | 4,6731 / 5,6162 | 1,6045 [1,3767–1,9603] | 2,6258 | 1,2885 | 0,7008 / 0,4309 |
| 2 | 1,6704 / 1,0259 | 3,2789 / 2,4664 | 1,6492 [1,4741–1,8396] | 2,4555 | 1,1394 | 0,6803 / 0,4178 |
| 3 | 1,6591 / 1,0326 | 3,0475 / 1,6036 | 1,6301 [1,4573–1,8202] | 2,5656 | 1,1672 | 0,6467 / 0,4025 |
| 4 | 1,6050 / 1,0067 | 2,9944 / 1,7084 | 1,6198 [1,4752–1,8375] | 2,5626 | 1,6712 | 0,6263 / 0,3929 |
| 5 | 1,6261 / 1,0280 | 2,5932 / 1,6095 | 1,6084 [1,4645–1,7948] | 2,5097 | 1,2056 | 0,6480 / 0,4096 |

La mediana de p50 bajó de **1,6591 a 1,0326 ms**, un 37,8 %. La mediana
de p99 pasó de 3,0475 a 1,7084 ms, aunque la primera ronda empeoró en
p99. Coincidieron los recuentos de recargas. La mayor diferencia de
altura entre versiones en esta escena fue de 1,522 mm.

**Muestreo directo frente a caché actual.** El banco reproducible
`benchmarks.fase26_estabilidad` usa el mismo protocolo con controles de
movimiento, reloj, recargas y alturas. Ambos métodos reciben las mismas
posiciones móviles de sólo lectura. Mediana de 1.013 cruces por paso.

| Ronda | p50 directa/caché (ms) | p99 directa/caché (ms) | Razón p50 [p10–p90] | Suelo (ms) | Dispersión | p50 caché/suelo |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3,8905 / 1,1185 | 6,2889 / 2,9732 | 3,388 [2,687–4,279] | 2,4890 | 1,095 | 0,4494 |
| 2 | 4,0312 / 1,1731 | 6,0987 / 2,1958 | 3,373 [2,775–4,142] | 2,5491 | 1,078 | 0,4602 |
| 3 | 3,7973 / 1,1319 | 5,8103 / 2,0442 | 3,214 [2,680–4,046] | 2,5166 | 1,095 | 0,4498 |
| 4 | 3,9896 / 1,1751 | 6,0058 / 1,7997 | 3,220 [2,762–4,143] | 2,5717 | 1,201 | 0,4570 |
| 5 | 4,0278 / 1,1744 | 13,5652 / 4,0944 | 3,319 [2,603–4,349] | 2,5501 | 2,925 | 0,4605 |

Medianas de p99 de 6,0987 y 2,1958 ms. La quinta ronda tuvo picos en
ambos métodos y una dispersión del suelo de 2,925. En el perfil separado
hubo 301 llamadas por método, 1,039 s acumulados en `sample` y 0,389 s
en `update`. De estos últimos, 0,176 s correspondieron a las 602
transformaciones de eje.

**T29. Cadencia del valle.** Se repitió el protocolo de T25 sin cambios
en la escena, las entradas o la física. Una ronda de calentamiento y cinco
medidas de 1.170 ciclos por variante, con orden alternado y sin ventana.

| Ronda | p99 manual (ms) | p99 con observación (ms) | Con/sin observación | Con observación/suelo |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 0,7850 | 0,9340 | 1,1898 | 0,3485 |
| 2 | 0,9514 | 0,8805 | 0,9255 | 0,3494 |
| 3 | 0,8233 | 0,8316 | 1,0100 | 0,3165 |
| 4 | 1,0672 | 0,8785 | 0,8232 | 0,3440 |
| 5 | 1,2380 | 1,2067 | 0,9748 | 0,4684 |

Medianas de p99 de 0,9514 y 0,8805 ms. Suelo mediano de 2,5972 ms,
dispersión de 1,103. La razón varía a ambos lados de 1, sin evidencia
de una mejora sistemática por observar la cadencia. El perfil separado
acumuló 0,015 s en las 1.170 llamadas a `registrar`.

## Integración del bloque 104

La selección de terreno, recursos, arquitectura, entrada y fase 26
aprobó **467 pruebas en 173,34 s** con `--hardware` en el servidor.
El 25 de diciembre de 2026, `.\scripts\check.ps1 -Hardware` terminó
con código 0. Pasaron Ruff, el formato de los 354 ficheros y la prueba
de arranque del ECS. **2.429 pruebas aprobadas en 1.269,69 s**, una
omitida y tres fallos esperados de clústeres y red. Cero fallos
inesperados. El entorno `.venv-t` carece del intérprete necesario para
el ensayo opcional sin GIL.

En la ejecución completa, C10 y C14 pasaron juntos. Con 10.000 agentes
durante 120 pasos, la desviación máxima frente a la rampa fue de
0,000105 cm y frente a la bilineal directa de 0,000000 cm. En C14 se
midieron 1,0348 ms de p50 y 4,5273 ms de p99. El p50 equivalió a 0,3458
suelos y la mediana de los 20 cocientes con posiciones fijas fue 4,01
(rango 0,97–5,60). La dispersión de 2,277 del suelo de 2,9923 ms y ese
rango amplio aconsejan usar las ocho series aisladas para estimar el
margen. Se mantienen los dos umbrales originales.

## 105 · Auditoría y cierre local

[Diseño](design/fase26-bloque105-v1.md) · [Panel](design/fase26-bloque105-panel.md) ·
[Revisión con refutación](fase26-revision.md) · [Guía única del PC](fase26-bloque105-pc.md).

**T30. Recorrido de principio a fin.** El bucle manual con superficie
simulada llegó a la meta en los mismos 585 pasos de la referencia física.
Se usaron teclado y mando simulado, intervalos de medio y de tres pasos y
medio, un cambio de aplicación, cámara lenta y práctica en la balsa.
Se compararon **586 posturas**, incluidas las dos ejecuciones del paso 481.
En los 357 ciclos hubo 356 dibujos y lecturas de mando, 109 pasos a ¼,
un paso suelto en pausa, una marca, una vuelta y cero descartes.
El recorrido coincidió con y sin observación. La revisión detectó los
seis cambios transitorios de prueba que conservaban la postura final.

**T31. Informes de la partida.** El informe de foco reconoce un avance
cuando se muestra, incluso si el dibujo se retrasó hasta el ciclo siguiente.
Se contrastan las órdenes de pausa con la actuación del juego. Se cotejan
los ciclos, pasos y dibujos al cerrar. La cadencia rechaza lecturas inválidas,
categorías incompatibles y tiempos inutilizables. Los fallos de prueba
quedan visibles en la consola, el código de salida y los JSON. Las dos series
de 1.000 ciclos válidos de la revisión no produjeron falsos fallos.

**T32. Recursos y terreno.** El servidor entrega una respuesta por cada
petición aceptada al terminar el hilo de E/S. Se incluyen las peticiones
que aún no habían llegado al bucle y las tareas canceladas antes de
ejecutarse. Cero pérdidas de 90 en cierres inmediatos. La vigilancia
vuelve a leer el mismo cambio al reiniciar tras cancelar una recarga.
El hilo principal evita los avisos síncronos del registro compartido.
Se cuentan los diagnósticos perdidos y los tiempos de espera agotados
según el [ADR-0010](adr/ADR-0010-diagnosticos-recursos.md). La caché de
terreno conservó los umbrales de C14 y la igualdad de alturas de T26.

### T33 · Repetición de bancos y perfiles

Servidor con CPython 3.14.5, sin GPU concurrente ni control térmico.
Se ejecutaron en serie los siete comandos de la cabecera, con cinco
rondas por comparación, las dos variantes en el mismo proceso y orden
alternado por pareja y ronda. La ruta automática a 24, 30, 60, 120 y
144 Hz produjo 600 pasos en diez segundos. La meta llegó en 234, 293,
585, 1.170 y 1.404 dibujos simulados, sin descartes en las cinco series.

Las dos primeras columnas numéricas son las medianas de cinco p99 en
milisegundos. Cada cociente de la columna siguiente corresponde a una
ronda, en orden. El suelo es la mediana del trabajo de referencia de la
prueba. La última columna representa su dispersión p90/p10.

| Comparación A → B | p99 A (ms) | p99 B (ms) | B/A por ronda | Suelo (ms) | Dispersión |
| --- | ---: | ---: | --- | ---: | ---: |
| Paso directo → reloj | 0,6601 | 0,6652 | 0,5628 · 0,9768 · 0,9831 · 1,0077 · 1,2703 | 2,5606 | 1,051 |
| Entrada anterior → actual | 0,7922 | 0,8802 | 1,0964 · 0,9078 · 1,0763 · 1,1598 · 1,0584 | 2,5437 | 1,119 |
| Entrada actual → informe manual | 0,7749 | 0,7827 | 1,0384 · 1,0015 · 1,1389 · 1,0521 · 0,8252 | 2,5146 | 1,058 |
| Teclado → mando simulado | 0,8288 | 0,9109 | 1,1602 · 1,0868 · 1,1529 · 0,9493 · 1,0586 | 2,6273 | 1,170 |
| Normal → lenta | 0,9738 | 0,8651 | 1,2523 · 1,0432 · 0,9183 · 0,8884 · 0,7566 | 2,6663 | 1,196 |
| Normal → paso suelto | 0,7891 | 0,8114 | 0,7733 · 1,0599 · 1,1704 · 1,0344 · 0,8646 | 2,6222 | 1,137 |
| Espera → marcar | 0,0926 | 0,2445 | 2,6784 · 3,3720 · 2,7313 · 2,9681 · 2,4536 | 2,5812 | 1,052 |
| Espera → volver | 0,1130 | 0,3672 | 2,6170 · 2,6296 · 2,5849 · 9,5348 · 3,2487 | 2,5634 | 1,038 |
| Manual → con cadencia | 1,0248 | 0,9808 | 1,0044 · 1,2713 · 0,9328 · 0,9557 · 1,0501 | 2,6414 | 1,299 |

La variación entre rondas impide atribuir un coste porcentual fijo al
reloj, los controles o los informes. La vuelta a la marca alcanzó un
p99 de 1,5752 ms en la cuarta ronda y el control con cadencia llegó a
1,9814 ms en la primera. Se conservan ambos resultados. La marca y la
vuelta se miden como órdenes independientes, con 300 operaciones por
variante. En las tres primeras comparaciones hubo 585 pasos por variante,
588 en mando y controles de tiempo y 1.170 ciclos en cadencia.

Con 32.000 agentes en movimiento, 300 pasos y una mediana de 1.013
recargas por paso, la comparación pareada del cálculo directo y la
caché dio los siguientes resultados.

| Ronda | p99 directa/caché (ms) | Mediana directa/caché [p10–p90] | Suelo (ms) | Dispersión | p50 caché/suelo |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 6,6327 / 1,9999 | 3,589 [2,573–4,154] | 2,7364 | 1,146 | 0,4078 |
| 2 | 6,0514 / 1,8870 | 3,107 [2,624–3,919] | 2,5780 | 1,075 | 0,4418 |
| 3 | 6,0485 / 1,8009 | 2,957 [2,480–4,120] | 2,5840 | 1,068 | 0,4344 |
| 4 | 4,9695 / 1,7981 | 3,123 [2,680–4,034] | 2,5156 | 1,070 | 0,4400 |
| 5 | 8,3929 / 2,9747 | 3,473 [2,801–4,136] | 2,5665 | 1,381 | 0,4482 |

Las medianas de p99 fueron 6,0514 y 1,8870 ms. La dispersión del suelo
superó 1,30 en la quinta serie. Los perfiles se ejecutaron aparte.
En la ruta automática se acumularon 0,361 s en 585 pasos físicos y 0,005 s
en el avance del reloj. El informe manual acumuló 0,013 y 0,004 s antes
y después de los 585 pasos. Leer el mando llevó 0,023 s en 589 llamadas.
El paso suelto del reloj acumuló 0,004 s en 588 llamadas. Hubo 901 copias
de práctica en 0,316 s y 1.170 observaciones de cadencia en 0,018 s.
En terreno, 301 llamadas a cada método acumularon 1,089 s en el muestreo
directo y 0,386 s en la caché.

### Cobertura del cierre

| Criterios | Evidencia reproducible |
| --- | --- |
| T1–T5 | [Reloj, entrada, ruta y llegada](../tests/test_fase26.py) y banco de ruta |
| T6–T9 | [Interrupciones](../tests/test_bloque99.py) y banco de control manual |
| T10–T13 | [Mando simulado](../tests/test_bloque100.py) y comparación con teclado |
| T14–T17 | [Cámara lenta y paso suelto](../tests/test_bloque101.py) y banco de tiempo |
| T18–T21 | [Marca y vuelta](../tests/test_bloque102.py) y banco de práctica |
| T22–T25 | [Cadencia](../tests/test_bloque103.py) y comprobación de intervalos |
| T26–T29 | [Estabilidad](../tests/test_bloque104.py), [terreno](../tests/test_terrain.py) y [recursos](../tests/test_assets.py) |
| T30–T33 | [Recorrido e informes](../tests/test_bloque105.py), cierre de recursos y [verificador del PC](../scripts/verificar_fase26.py) |

### Integración del bloque 105

En el servidor, `.\scripts\check.ps1 -Hardware` terminó con código 0.
Pasaron Ruff, el formato de los 355 archivos, el arranque del ECS y
**2.464 pruebas en 1.264,97 s**. Se omitió una y se conservaron tres
fallos esperados anteriores de clústeres y red. Cero fallos inesperados.
La prueba informativa sin GIL sigue sin intérprete en `.venv-t`.

El verificador de cierre en modo `--headless` terminó con código 0,
siete hitos en 585 pasos y **496 pruebas aprobadas en 122,80 s**. Las
seis pruebas de la selección que requieren gráficos se excluyen en este
modo. Para repetirlas desde la copia extraída se usa `--ventana`. Los
dos modos guardan un informe XML independiente en una carpeta nueva.

C14 se ejecutó sin marca de fallo esperado. Su p50 de 0,9763 ms
equivalió a 0,3804 suelos frente al límite de 0,506. El p99 fue de
4,1560 ms y el suelo de 2,5667 ms con dispersión de 1,859. Con posiciones
fijas, la mediana de los 20 cocientes dio 3,62 frente al mínimo de 2,
con un rango de 3,17 a 7,52. La dispersión aconseja tomar como referencia
las series aisladas del bloque 104 para estimar el margen.

## Deuda y alcance

Se cierra la implementación local de los bloques 96–105. Para contrastar sensaciones de control
y fluidez falta probar el modo manual en el PC con aceleración gráfica
y un mando físico en el primer puesto. La [marca de práctica](fase26-bloque102-pc.md)
sólo existe dentro de la sesión. No se graban partidas ni secuencias de
órdenes. Los eventos de mando que empiezan
y acaban entre dos lecturas pueden pasar inadvertidos.
La entrada se agrupa por dibujo. La posición visual se toma del último
paso ejecutado, sin interpolación entre dos posturas. La partida sigue
usando el pintor compartido del juego y no migra aún al bucle de `Engine`.
La publicación remota queda pendiente de autorización.
