# Fase 27 · Movimiento visual del Valle del Arco

**Apertura local, 26 de diciembre de 2026.** Bloque 106 sobre `0a36c7e`.
La fase sigue en curso. [Diseño](design/fase27-v1.md) ·
[Panel](design/fase27-v1-panel.md) · [ADR-0011](adr/ADR-0011-interpolacion-valle.md) ·
[Revisión y refutación](fase27-revision.md) · [Pruebas en PC](fase27-bloque106-pc.md).

## Qué cambia

La opción `--interpolar` dibuja el ojo de la cámara, la balsa y el
personaje en un instante común entre dos pasos completos. El valle sigue
simulando a 60 Hz. El dibujo directo se conserva por defecto. Se eligió
esta apertura porque la [fase 26](fase26-informe.md) dejó documentada la
repetición de posturas al dibujar más veces de las que avanza la física.

En la raíz del proyecto, con el entorno de desarrollo activo, se puede
comparar el movimiento con estos comandos.

```powershell
python -m games.plataformas.jugar_valle --ventana --cadencia
python -m games.plataformas.jugar_valle --ventana --cadencia --interpolar
python -m games.plataformas.jugar_valle --manual --interpolar
python -m pytest tests/test_phase27.py --hardware -ra
python -m benchmarks.phase27_view --headless --perfil
```

La implementación nueva emplea identificadores en inglés, también en
el juego, las pruebas y el banco. Se conservan las interfaces anteriores
y el texto en español. [Vista](../games/plataformas/valley_view.py) ·
[Sesión](../games/plataformas/jugar_valle.py) ·
[Reloj](../src/engine/core/gametime.py) ·
[Origen físico](../src/engine/collision/dynamic.py).

## I1 e I2 · Movimiento, matrices y partida

Repeticiones de la postura en un segundo de marcha una vez disponible el
primer par de pasos, según la cadencia sintética de dibujo. La columna
de cámara lenta corresponde a un cuarto de velocidad.

| Dibujos/s | Directo | Interpolado | Directo en lenta | Interpolado en lenta |
| ---: | ---: | ---: | ---: | ---: |
| 30 | 0 | 0 | 15 | 0 |
| 60 | 0 | 0 | 45 | 0 |
| 120 | 60 | 0 | 105 | 0 |
| 144 | 84 | 0 | 129 | 0 |

Se contrastó la posición dibujada con un cálculo de pasos y fracciones
por división entera y una referencia física directa. Las ocho series
repitieron la traza de 585 pasos con siete hitos, sin descartes. El
primer dibujo y la llegada muestran el estado físico. En 30 Hz, donde
un dibujo puede abarcar dos pasos, se usa el par final de pasos de la
tanda. El informe de cadencia sigue contando intervalos sin paso aunque
cambie la postura dibujada.

Se probó un salto y una balsa desplazada 0,375 m en el mundo. Las tres
matrices recibidas por el pintor se contrastaron al 25 %, 50 % y 75 %
del paso. En ventana se verificó que la captura a mitad del salto en la
balsa coincidía píxel por píxel con la referencia intermedia, con 16
llamadas de dibujo. Al pausar cambió la imagen para mostrar el paso
físico completo. El servidor usa Microsoft Basic Render Driver con D3D12
por CPU.

## I3 · Cortes

La pausa, la pérdida de foco, el retorno a una marca, el paso suelto y
el reinicio presentan la posición física y descartan la pareja de
posturas anterior. Al recibir un segundo de demora se ejecutaron ocho
pasos y se descartaron 52. La sesión esperó un nuevo paso antes de volver
a mezclar. En una tanda de 8,5 pasos sin pérdida se conservó el resto de
medio paso. Una llegada anticipada en el primer paso de una tanda también
mostró la postura final exacta. Los controles negativos y casos límite
están en la [revisión](fase27-revision.md).

## I4 · Medición en el servidor

Windows x64, CPython 3.14.5 con GIL, cámara nativa activa y estado térmico
sin controlar. [Banco](../benchmarks/phase27_view.py) en CPU sin ventana,
144 Hz sintéticos. Dos sesiones en el mismo proceso, mismos intervalos,
orden AB/BA invertido entre rondas, una ronda de calentamiento y cinco de
1.404 parejas. Se cronometra el avance de la sesión junto con la
preparación de las tres matrices. Se compara la física fuera del tiempo
medido y se intercala el bloque de referencia cada 72 ciclos.

A representa el dibujo directo y B el interpolado. Los tiempos están en
milisegundos. Las dos columnas centrales de comparación se calculan por
pareja antes de obtener la mediana.

| Ronda | p50 A / B | p99 A / B | Mediana B/A | Mediana B−A | Suelo | p90/p10 suelo |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0,01490 / 0,03005 | 0,62080 / 0,62036 | 1,9796 | 0,01460 | 2,5020 | 1,048 |
| 2 | 0,01510 / 0,03090 | 0,79184 / 0,76548 | 1,9652 | 0,01460 | 2,5227 | 1,052 |
| 3 | 0,01490 / 0,03010 | 0,67810 / 0,86216 | 1,9795 | 0,01470 | 2,2498 | 1,036 |
| 4 | 0,01490 / 0,03030 | 0,61071 / 0,60802 | 1,9654 | 0,01460 | 2,6219 | 1,060 |
| 5 | 0,01510 / 0,03010 | 0,62538 / 0,66618 | 1,9793 | 0,01470 | 2,4877 | 1,053 |

La mediana del incremento fue **0,0146 ms por dibujo**, por debajo de
0,10 ms. A 144 Hz la mayoría de ciclos no ejecutan física, por lo que
el coste mediano casi se duplica. Las medianas de p99 fueron 0,62538 y
0,66618 ms. La variación del p99 desaconseja deducir una tasa de
presentación de estas cifras. El perfil separado contó 585 guardados
de postura, 1.401 mezclas y 2.808 llamadas nativas entre ambas rutas.
Se acumularon 0,006 s en el guardado y 0,032 s en la preparación del
dibujo interpolado.

## Integración del bloque 106

Las 80 pruebas conjuntas de cámara, reloj del valle y movimiento visual
pasaron con `--hardware`. En el CI completo del servidor,
`.\scripts\check.ps1 -Hardware` terminó con código 0. Pasaron Ruff, el
formato de 358 archivos, el arranque del ECS y **2.496 pruebas en
1.311,57 s**, incluidas las 19 de la apertura. Hubo una omisión y tres
fallos esperados previos. El ensayo opcional sin GIL quedó pendiente al
faltar el intérprete de `.venv-t`.

Se repitió la cuenta de posturas a las cuatro frecuencias y ambas escalas
con la extensión nativa activa. Las tres posiciones por separado dieron
las cifras de la tabla. También se revisaron los identificadores definidos
en los seis archivos de Python frente a la base de la fase.

## Alcance pendiente

El dibujo interpolado queda un paso por detrás del tiempo de juego.
Equivale a 16,67 ms de pared a velocidad normal y 66,67 ms en cámara
lenta. Se mantiene abierta la verificación de oclusiones entre posturas
y la evaluación del control y el rendimiento con GPU y mando físicos.
La entrega se conserva en local hasta nueva indicación.
