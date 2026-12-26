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

## Bloque 107

**Oclusiones de cámara entre pasos, 26 de diciembre de 2026.** Sobre
`c89afcb`. [Diseño](design/fase27-bloque107-v1.md) ·
[Panel](design/fase27-bloque107-panel.md) ·
[Decisión](adr/ADR-0011-interpolacion-valle.md) ·
[Revisión](fase27-revision.md) · [Guía del PC](fase27-bloque107-pc.md).

### I5 e I6 · Cuándo se descarta una mezcla

Con `--interpolar`, el [barrido](../src/engine/collision/sweep.py)
contrasta la envolvente de los dos ojos y los dos focos con la malla
estática. Si una cara puede cruzar la línea de visión, la cámara, el
personaje y la balsa pasan juntos al estado físico actual. Se conserva
ese estado hasta la siguiente pareja válida. El juego mantiene el modo
directo por defecto y los mismos controles.

Se reprodujeron **42 cruces entre extremos despejados y se evitaron los
42**. Siete se habrían omitido probando únicamente ¼, ½ y ¾. El caso
del paso 494, tras avanzar 454 pasos y girar a la derecha durante 40,
solo apareció en las centésimas 95 y 96. El servidor comprobó en ventana
la transición del paso 501 al 502 con 16 llamadas de dibujo. La imagen
protegida fue idéntica a la de la postura física segura y distinta de la
mezcla obstruida.

Las 2.592 parejas de los 48 giros produjeron 75 cortes. Los otros 33
corresponden a parejas que ya tenían algún extremo obstruido. En 30 de
ellas la cámara física actual seguía obstruida a su distancia mínima de
0,8 m. El barrido no corrige esos extremos. Tampoco modela el volumen
del plano cercano ni objetos exclusivamente visuales.

### I7 · Frecuencia de consulta y respuesta al salto

En la ruta central las comprobaciones por pareja fueron 292 a 30 Hz y
584 a 60 y 144 Hz, con cero cortes. A 144 Hz hubo 1.401 dibujos con
pareja apta. Conservar la decisión ahorró 817 consultas. Se mantuvieron
los siete hitos en 585 pasos y la traza de la simulación.

Se pidió un salto al inicio de un ciclo, en reposo y con el acumulador
vacío. Cada celda muestra el primer ciclo con ascenso físico y el
primero con ascenso dibujado, contando desde uno. Se comprobó un cambio
vertical superior a 10⁻⁶ m.

| Frecuencia sintética | Normal | A un cuarto de velocidad |
| ---: | ---: | ---: |
| 30 Hz | 1 / 1 | 2 / 3 |
| 60 Hz | 1 / 2 | 4 / 5 |
| 120 Hz | 2 / 3 | 8 / 9 |
| 144 Hz | 3 / 3 | 10 / 10 |

Entre los pasos 50 y 75, la separación entre cuerpo dibujado y físico
a 144 Hz varió entre 0,006944 y 0,083333 m. Estos datos describen
el instante simulado. Queda pendiente medir en PC la respuesta desde la
pulsación hasta la pantalla.

### I8 · Coste de proteger la línea de visión

En el servidor Windows x64 con CPython 3.14.5 y cámara nativa, sin
ventana y con temperatura sin controlar, se hicieron dos series
independientes del [banco de oclusión](../benchmarks/phase27_occlusion.py).
Cada serie tuvo un calentamiento y cinco rondas. Cada pareja usó la misma
postura y un peso de ½. A proyectó la mezcla lineal y B incluyó la decisión
del barrido. Se alternó AB/BA y se invirtió el orden inicial por ronda.
La medida excluye la física y la copia previa del foco. El banco
del bloque 106 cubre también esas operaciones.

Cada ronda incluye 584 pares de la ruta y 270 de cinco giros. Los tiempos
se expresan en ms. p99 se indica como A / B. Las razones e incrementos
son medianas de cocientes y diferencias individuales por pareja.

| Serie · ronda | Ruta p99 | B/A | B−A | Giros p99 | B/A | B−A | Suelo | p90/p10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 · 1 | 0,06093 / 0,10490 | 2,3609 | 0,02770 | 0,05051 / 0,40504 | 2,5182 | 0,03245 | 2,5696 | 1,128 |
| 1 · 2 | 0,07189 / 0,17379 | 2,3873 | 0,02775 | 0,04155 / 0,38062 | 2,5388 | 0,03270 | 2,6029 | 1,138 |
| 1 · 3 | 0,06418 / 0,14137 | 2,3871 | 0,02850 | 0,05224 / 0,38078 | 2,5878 | 0,03430 | 2,6327 | 2,124 |
| 1 · 4 | 0,06994 / 0,33405 | 2,4293 | 0,02890 | 0,07929 / 0,43260 | 2,5375 | 0,03370 | 2,6981 | 1,556 |
| 1 · 5 | 0,06952 / 0,40840 | 2,4055 | 0,02810 | 0,12151 / 0,41877 | 2,5540 | 0,03435 | 2,5907 | 1,351 |
| 2 · 1 | 0,06074 / 0,10699 | 2,3641 | 0,02790 | 0,06425 / 0,37685 | 2,5270 | 0,03415 | 2,5815 | 1,055 |
| 2 · 2 | 0,05386 / 0,11126 | 2,3600 | 0,02880 | 0,07014 / 0,37398 | 2,5484 | 0,03350 | 2,6103 | 1,057 |
| 2 · 3 | 0,05676 / 0,12620 | 2,3657 | 0,02820 | 0,05696 / 0,42512 | 2,5473 | 0,03410 | 2,4974 | 1,069 |
| 2 · 4 | 0,04812 / 0,11124 | 2,3829 | 0,02800 | 0,03871 / 0,41112 | 2,5414 | 0,03435 | 2,5993 | 1,311 |
| 2 · 5 | 0,04546 / 0,10346 | 2,3716 | 0,02800 | 0,06521 / 0,37686 | 2,5338 | 0,03315 | 2,3266 | 1,279 |

Se repitió la serie porque la dispersión del suelo superó 1,30 en tres
rondas. Se conservan ambas series. En la segunda aún hubo una ronda con
1,311. Las medianas de p50 en la ruta fueron 0,02100 / 0,04920 ms y
0,02110 / 0,04900 ms. En los giros fueron 0,02170 / 0,05570 ms y
0,02200 / 0,05535 ms. El coste mediano adicional por pareja fue
**0,0281 y 0,0280 ms en la ruta**, y **0,0337 y 0,0341 ms en los giros**.
En ambos casos se mantuvo por debajo del umbral de 0,10 ms. El perfil
separado registró 854 barridos con 0,058 s acumulados y 67 pruebas
geométricas detalladas con 0,010 s incluidas en ese tiempo.

El banco de 1.404 ciclos del bloque 106 comparó el modo directo con la
interpolación protegida, incluida la simulación. Medianas de p50 de
0,0156 / 0,0324 ms y de p99 de 0,63598 / 0,72906 ms. Los cinco
cocientes B/A fueron 1,9944, 1,9859, 2,0127, 1,9812 y 2,0132. El
incremento mediano fue 0,0158 ms por ciclo y la dispersión del suelo
varió de 1,046 a 1,242. Hubo 84 repeticiones directas y cero con
interpolación en el segundo de marcha medido a 144 Hz.

### Integración del bloque 107

Pasaron las 87 pruebas específicas de cámara y de ambos bloques con
`--hardware`. La primera ejecución completa detectó una importación
interna desde el juego. Tras exponer `SegmentSweep` en la API pública
de `engine.collision`, se repitió `.\scripts\check.ps1 -Hardware` desde
el inicio. El CI terminó con código 0. Pasaron Ruff, el formato de 361
archivos, el arranque del ECS y **2.522 pruebas en 1.313,85 s**. Hubo una
omisión y tres fallos esperados. El ensayo opcional sin GIL sigue
pendiente por falta del intérprete de `.venv-t`.

Se revisaron los nombres añadidos frente a `c89afcb` en los seis
archivos Python del bloque. Las clases, funciones y variables nuevas
están en inglés. Se conservaron los nombres de las interfaces existentes.

## Alcance pendiente

El dibujo interpolado queda un paso por detrás del tiempo de juego.
Equivale a 16,67 ms de pared a velocidad normal y 66,67 ms en cámara
lenta. Queda pendiente revisar el mínimo del brazo físico y evaluar
el control y el rendimiento con GPU y mando físicos.
La entrega se conserva en local hasta nueva indicación.
