# Fase 31 · Simulación a paso fijo en el núcleo del motor

**2026-12-27 · Base local `842775a`.** Una sola entrega en local.

[Diseño](design/fase31-v1.md) · [Panel previo](design/fase31-panel.md) ·
[ADR-0015](adr/ADR-0015-simulacion-fija.md) · [Revisión adversarial](fase31-revision.md)
· [Pruebas en PC](fase31-pc.md).

## Resultado

`Engine(game_clock=GameClock())` permite que la simulación avance a su
propia frecuencia mientras la aplicación procesa los controles y presenta
una vez por iteración. La opción está integrada en `step` y en `run`.
Se conservan el modo anterior, el formato de mundo y el reloj externo.
El cambio se limita al motor, su sonda, el banco, las pruebas y la
documentación. No se modificaron juegos ni contenidos.

## T1 · Cadencia y determinismo

El control anterior hacía una simulación por iteración. Se ejecutó
un sistema ECS que acumula el índice de cada paso y se comparó la huella
completa del mundo con una referencia de 60 pasos. Los modos DEV y PERF
coincidieron en los cuatro casos. La suma fue 1.830, con los índices 1
a 60 exactamente una vez y cero descartes.

| Entrada en un segundo | Simulaciones en la base | Simulaciones integradas | Presentaciones lógicas |
| ---: | ---: | ---: | ---: |
| 30 | 30 | 60 | 30 |
| 60 | 60 | 60 | 60 |
| 120 | 120 | 60 | 120 |
| 144 | 144 | 60 | 144 |

La sonda independiente sin ventana dio 600 simulaciones en 1.440
iteraciones de 1/144 s. Estos intervalos se inyectaron para comprobar
la secuencia de pasos. No miden la frecuencia del monitor.

## T2 · Pausa, inspección y límite de trabajo

- Tras 60 iteraciones de pausa se conservaron el estado y las versiones
  de las tablas. Una presentación que escriba en el mundo puede alterar
  su huella.
- Se comprobó avance de un paso en pausa, rechazo de un segundo pedido,
  escala cero, media y doble, pérdida de la fracción al reanudar y
  conservación de la última muestra visual hasta el siguiente paso.
- Un segundo real simulado en el reloj de pared produjo 8 pasos y
  52 descartes. El intervalo normal posterior dio un paso. Un fallo
  durante el segundo paso de ese segundo dejó 1 confirmado y 59
  descartados. Los contadores se actualizan tras cada barrera.
- El nuevo gancho `before_frame` permite leer los flancos de entrada
  una vez. Parar, pausar o cambiar a escala cero durante el primero de
  cuatro pasos deja uno confirmado y tres descartados.

## T3 · Planificador y presentación

El planificador entregó dos objetos de etapa para 120 llamadas alternas
que antes producían 120 listas. Se conserva el orden original cuando se
seleccionan ambas fases. La selección acepta enumerados, conjuntos
mutables y generadores. Los dos ejecutores observaron las entidades
1, 2, 3 y 4 después de las barreras correspondientes. Los sistemas
marcados para hilo principal se aíslan en su propia etapa. Las pruebas
comprueban también la reutilización de estadísticas estables en PERF.

La sonda abrió una ventana de 640 × 240 con Microsoft Basic Render Driver.
Cada presentación visible carga 16 bytes con las posiciones de dos marcas.
Se verificó en capturas de pantalla que, al añadir medio intervalo, la
mitad superior conserva la posición confirmada y la inferior cambia.
En pausa dos imágenes completas coincidieron. El avance manual modificó
la imagen y al reanudar se evitó el retroceso entre muestras.

| Entrada | Simulaciones | Imágenes | Dibujos | Descartes | Lectura | Creaciones durante el frame |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 × 1/30 s | 60 | 30 | 30 | 0 | 0 B | 0 |
| 144 × 1/144 s | 60 | 144 | 144 | 0 | 0 B | 0 |
| 15 × 1/30 s y una captura puntual | 30 | 15 | 15 | 0 | 4 B | 0 |
| Reloj real, simulación a 20 Hz | 18 | 120 | 120 | 10 | 0 B | 0 |

La última ejecución incluyó esperas reales y registró descartes. El
servidor utiliza renderizado por software. Estos recuentos comprueban
el comportamiento de la cota y la presentación. Queda por medir la
cadencia en la GPU física del PC.

## T4 · Continuidad y recuperación

Tras guardar 120 iteraciones de medio paso, la partida contiene el índice
60. Una sesión con índice de aplicación 5 lo conserva al cargar. Se borran
la fracción y el paso solicitado antes de la carga. El paso 61 produjo
el mismo estado que la ejecución continua. Un archivo con índice negativo
ahora se rechaza antes de instalar las tablas. Se impide guardar o cargar
en medio de una simulación sin confirmar.

La cuarentena exige dos iteraciones completas con simulación y
presentación. Se probaron una recarga correcta, fallos de ambas fases
y una constante global sustituida. El plan anterior vuelve a ver los
símbolos previos. Los cambios ya aplicados a datos y los efectos externos
no se revierten automáticamente. La [revisión](fase31-revision.md)
incluye reproducciones, correcciones y límites de la recuperación.

## T5 · Coste del núcleo

Servidor Windows, Xeon Bronze 3106, 1.696 MHz informados, CPython 3.14.5
con GIL. Medición sin ventana y sin otras pruebas simultáneas. Equipo ya
utilizado para pruebas, sin lectura térmica ACPI disponible. No se
certifica un presupuesto absoluto en frío.

El banco `python -m benchmarks.phase31_clock --headless --perfil` usa dos
mundos PERF con 128 entidades cada uno. A coordina manualmente el reloj,
ambas selecciones del plan y las estadísticas mediante las API públicas.
B usa el ciclo integrado de `Engine.step` y sus controles de ciclo de vida,
confirmación y recuperación. Los dos utilizan el mismo planificador
actual. La comparación mide el coste de la integración frente al control
manual equivalente, no un cambio de velocidad global respecto de la
fase 30.

Se calentó 512 veces cada variante. Cada una de las cinco rondas usa
2.048 parejas en el mismo proceso, alternando AB/BA e invirtiendo el
inicio. Se tomaron dos medidas de suelo fijo cada 128 parejas. Tras
cada ronda se contrastaron los índices, las huellas ECS y el acumulado
de las vistas fuera del cronómetro. Incluido el calentamiento hubo
10.752 presentaciones por modalidad y 0, 4.480 o 21.504 simulaciones
respectivamente. Los perfiles se tomaron aparte.

| Serie | Entrada | Mediana B/A | Δ mediano por iteración | Suelo mediano | Dispersión p90/p10 |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Pausa | 1,4065 | 11,3 µs | 2,4485 ms | 1,065 |
| 1 | 144 Hz | 1,3539 | 11,4 µs | 2,4209 ms | 1,044 |
| 1 | 30 Hz | 1,2097 | 15,6 µs | 2,4348 ms | 1,043 |
| 2 | Pausa | 1,3964 | 11,1 µs | 2,4410 ms | 1,059 |
| 2 | 144 Hz | 1,3639 | 11,5 µs | 2,4312 ms | 1,061 |
| 2 | 30 Hz | 1,2043 | 15,2 µs | 2,2504 ms | 1,210 |
| 3 | 30 Hz | 1,2045 | 15,1 µs | 2,4885 ms | 1,065 |

En la primera serie se observó una ronda de 30 Hz con dispersión 1,328.
Se repitió el banco y una ronda de esa misma cadencia dio 1,491.
Tras terminar el CI se repitió solo el caso de 30 Hz en un proceso
sin ventana con `measure(30, False, 2048, 5, True)` del mismo banco.
Las cinco dispersiones quedaron entre 1,029 y 1,072. La mediana de
15,1 µs concuerda con las dos series anteriores.
Los tiempos p99 son sensibles a este ruido. El coste relativo es mayor
en pausa porque el control hace menos trabajo. Los incrementos medianos
quedaron por debajo de los 20 µs que el diseño fijó como umbral de
investigación.

En el perfil separado de la segunda serie a 30 Hz se registraron
2.048 iteraciones, 4.096 integraciones y 6.144 pasadas del plan. El tiempo
propio de `_step` fue 51 ms, el de `Schedule.run` 33 ms, el de integración
de la carga 32 ms y el de planificación del reloj 17 ms.

### Datos por ronda

A y B indican p50 / p99 en microsegundos. La razón y la diferencia se
calculan por pareja antes de tomar la mediana. La dispersión es p90/p10
del suelo medido en la ronda.

| Serie | Hz | Ronda | A µs | B µs | B/A | Δ µs | Suelo ms | Dispersión |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Pausa | 1 | 27,900 / 61,400 | 39,200 / 73,600 | 1,4065 | 11,30 | 2,4347 | 1,041 |
| 1 | Pausa | 2 | 27,900 / 62,200 | 39,200 / 78,400 | 1,4065 | 11,30 | 2,4525 | 1,084 |
| 1 | Pausa | 3 | 27,800 / 62,300 | 39,200 / 77,700 | 1,4079 | 11,40 | 2,4500 | 1,075 |
| 1 | Pausa | 4 | 27,800 / 61,100 | 39,200 / 81,500 | 1,4086 | 11,40 | 2,4520 | 1,065 |
| 1 | Pausa | 5 | 27,900 / 64,500 | 39,200 / 83,600 | 1,4065 | 11,30 | 2,4565 | 1,041 |
| 1 | 144 | 1 | 31,100 / 90,800 | 42,600 / 106,900 | 1,3549 | 11,50 | 2,4235 | 1,040 |
| 1 | 144 | 2 | 31,100 / 89,800 | 42,300 / 105,400 | 1,3548 | 11,40 | 2,4198 | 1,033 |
| 1 | 144 | 3 | 31,100 / 100,800 | 42,700 / 111,700 | 1,3539 | 11,40 | 2,4394 | 1,055 |
| 1 | 144 | 4 | 31,100 / 89,800 | 42,400 / 103,400 | 1,3528 | 11,40 | 2,4186 | 1,029 |
| 1 | 144 | 5 | 31,100 / 91,400 | 42,500 / 102,900 | 1,3537 | 11,40 | 2,4205 | 1,042 |
| 1 | 30 | 1 | 74,200 / 128,000 | 89,600 / 169,100 | 1,2097 | 15,60 | 2,4265 | 1,037 |
| 1 | 30 | 2 | 74,400 / 137,700 | 89,700 / 167,700 | 1,2085 | 15,50 | 2,4618 | 1,328 |
| 1 | 30 | 3 | 74,400 / 118,300 | 89,900 / 135,100 | 1,2100 | 15,60 | 2,4358 | 1,037 |
| 1 | 30 | 4 | 74,200 / 117,100 | 89,500 / 135,200 | 1,2086 | 15,50 | 2,4222 | 1,026 |
| 1 | 30 | 5 | 74,100 / 116,400 | 89,600 / 134,500 | 1,2107 | 15,60 | 2,4332 | 1,037 |
| 2 | Pausa | 1 | 28,000 / 61,800 | 39,100 / 76,600 | 1,3970 | 11,10 | 2,5119 | 1,049 |
| 2 | Pausa | 2 | 28,000 / 59,900 | 39,100 / 72,600 | 1,3964 | 11,10 | 2,4494 | 1,051 |
| 2 | Pausa | 3 | 28,100 / 60,500 | 39,200 / 72,700 | 1,3964 | 11,10 | 2,4369 | 1,055 |
| 2 | Pausa | 4 | 28,000 / 60,500 | 39,200 / 72,600 | 1,3972 | 11,10 | 2,4213 | 1,023 |
| 2 | Pausa | 5 | 28,000 / 59,800 | 39,100 / 75,500 | 1,3964 | 11,10 | 2,4236 | 1,037 |
| 2 | 144 | 1 | 30,800 / 90,100 | 42,400 / 106,200 | 1,3660 | 11,60 | 2,4401 | 1,062 |
| 2 | 144 | 2 | 30,900 / 91,500 | 42,300 / 110,800 | 1,3639 | 11,50 | 2,4381 | 1,107 |
| 2 | 144 | 3 | 30,800 / 90,400 | 42,300 / 105,700 | 1,3627 | 11,50 | 2,4303 | 1,041 |
| 2 | 144 | 4 | 30,800 / 87,800 | 42,200 / 102,500 | 1,3639 | 11,50 | 2,4266 | 1,032 |
| 2 | 144 | 5 | 30,900 / 96,700 | 42,400 / 110,700 | 1,3627 | 11,60 | 2,4286 | 1,051 |
| 2 | 30 | 1 | 74,100 / 285,900 | 89,100 / 229,300 | 1,2019 | 15,00 | 2,5735 | 1,491 |
| 2 | 30 | 2 | 74,100 / 143,100 | 89,200 / 176,100 | 1,2054 | 15,20 | 2,1910 | 1,053 |
| 2 | 30 | 3 | 74,200 / 145,100 | 89,200 / 263,200 | 1,2043 | 15,20 | 2,2062 | 1,071 |
| 2 | 30 | 4 | 74,100 / 115,900 | 89,200 / 136,600 | 1,2053 | 15,25 | 2,1825 | 1,056 |
| 2 | 30 | 5 | 74,200 / 159,600 | 89,300 / 190,700 | 1,2039 | 15,20 | 2,4424 | 1,049 |
| 3 | 30 | 1 | 73,700 / 133,300 | 88,500 / 157,000 | 1,2021 | 14,90 | 2,4259 | 1,072 |
| 3 | 30 | 2 | 73,700 / 141,900 | 88,700 / 186,800 | 1,2052 | 15,20 | 2,5017 | 1,066 |
| 3 | 30 | 3 | 73,800 / 127,700 | 88,800 / 153,100 | 1,2024 | 15,00 | 2,4997 | 1,058 |
| 3 | 30 | 4 | 73,600 / 117,300 | 88,500 / 137,500 | 1,2050 | 15,10 | 2,4876 | 1,029 |
| 3 | 30 | 5 | 73,800 / 157,300 | 88,700 / 188,000 | 1,2045 | 15,10 | 2,4945 | 1,050 |

## Verificación y deuda

- Tras la revisión pasaron 491 pruebas dirigidas, incluidas las 48
  pruebas nuevas de la fase.
- El primer intento de CI se detuvo por ocho avisos de estilo. Tras
  ordenar las importaciones y los campos de `__slots__` y ajustar una
  anotación, `.\scripts\check.ps1 -Hardware` terminó con código 0.
  Pasaron el análisis de Ruff, el formato de 384 archivos, el arranque del
  ECS y **2.772 pruebas en 1.353,72 s**. Hubo una prueba omitida y tres
  fallos esperados. La comprobación informativa sin GIL queda pendiente
  porque el ejecutable Python 3.14t al que apunta `.venv-t` no existe.
- La inspección de identificadores de los doce archivos Python confirma
  que los nuevos nombres de clases, funciones y variables están en inglés.
- Queda la [verificación en el PC](fase31-pc.md) con su GPU y la prueba
  en frío. La publicación en GitHub está pendiente de autorización.
