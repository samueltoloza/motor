# Fase 27 · Movimiento visual del Valle del Arco

**Cierre técnico local, 26 de diciembre de 2026.** La fase cubre el
movimiento del personaje, la balsa y la cámara con y sin interpolación.
La validación del servidor incluye la ventana sobre D3D12 por CPU. Quedan
pendientes la evaluación en el PC con gráfica y mando y la publicación.

[Diseño](design/fase27-v1.md) · [Criterios de cierre](design/fase27-cierre.md) ·
[Panel](design/fase27-cierre-panel.md) · [ADR-0011](adr/ADR-0011-interpolacion-valle.md) ·
[Revisión y refutación](fase27-revision.md#cierre-de-la-fase-27) ·
[Guía para el PC](fase27-pc.md).

## Cierre local

La presentación inicial sigue siendo directa. Con `--interpolar` se
eliminan las 84 repeticiones de postura por segundo a 144 Hz sintéticos,
129 en cámara lenta, a cambio de un paso de retraso. Equivale a 16,67 ms
de pared en marcha normal y a 66,67 ms a un cuarto. Se conserva la opción
para comparar la comodidad y el control en el PC. En ambos modos se
alcanzan los siete hitos en 585 pasos y se mantiene la física de la ruta.

La cámara detecta obstáculos hasta un metro más allá de su brazo de 5 m.
El aviso prepara la vista al entrar en una esquina. Solo el alcance
original decide cuándo acortar el brazo. El dibujo reserva espacio para
la cabeza completa y permite un giro horizontal limitado al saltar muy
cerca de una pared. Las marcas conservan la orientación para repetir el
movimiento. La enmienda final parte de `a6fb2c4`.

### Resultados de encuadre

En vez de contar solamente centros, se contrastó la esfera completa con
las seis caras del volumen de visión a 16∶9. La columna anterior cuenta
posturas físicas con algún vértice de la malla fuera. La última comprueba
la esfera completa durante el dibujo entre pasos. Un corte de seguridad
presenta la postura actual completa.

| Giros | Posturas | Con recorte antes | Con recorte ahora | Cortes | Dibujos con recorte |
| --- | ---: | ---: | ---: | ---: | ---: |
| 48, desde pasos pares | 2.592 | 52 | 0 | 49 | 0 de 259.200 |
| 50, desde pasos impares | 2.700 | 49 | 0 | 50 | 0 de 270.000 |

Los 36 recortes en las 74 posturas más próximas del grupo par se redujeron
a cero. En 27.261 pasos oblicuos se pasó de 555 a cero. En 10.858 pasos
con cambios de dirección y saltos, de 963 a cero. En esta última batería
hubo 147 posturas con giro horizontal de dibujo y ninguna en los 98
giros de la tabla. Se confirmó la imagen de una marca de salto en ventana.

El [barrido de oclusiones](../benchmarks/phase27_occlusion.py) conservó
los 22 cortes a la izquierda y los 27 a la derecha en los giros pares.
Ninguna de esas posturas físicas presentó un cruce del segmento de
seguimiento. Que la cabeza quepa en la proyección no garantiza que la
geometría del nivel deje visible cada píxel.

### Cambios de orientación

El máximo por paso de los 98 giros fue de 29,376° al acercarse y 4° al
salir. La entrada anterior llegaba a 28,496°. La protección de la silueta
cuesta hasta 0,88° adicionales en el máximo de la muestra. Se repitió el
cálculo a velocidad normal con 100 desfases por frecuencia y los cortes
observados en cada pareja. Los valores son los máximos en grados entre
dos imágenes consecutivas de ambos grupos.

| Hz | Directo, entrada / salida | Interpolado, entrada / salida |
| ---: | ---: | ---: |
| 24 | 29,394 / 12,000 | 29,389 / 10,000 |
| 30 | 29,384 / 8,000 | 29,384 / 8,000 |
| 60 | 29,376 / 4,000 | 29,376 / 5,120 |
| 120 | 29,376 / 4,000 | 29,376 / 4,560 |
| 144 | 29,376 / 4,000 | 29,376 / 4,467 |

Los 4° de vuelta por paso describen la recuperación ordinaria. Tras un
salto y un cambio repentino de distancia, conservar la cabeza en pantalla
exigió hasta 8,947° en la batería ampliada. La anticipación también puede
inclinar la cámara ante paredes que nunca llegan a acortar el brazo.
La [revisión](fase27-revision.md#cierre-de-la-fase-27) detalla esas
excepciones y los casos de control negativo.

### Coste del cierre

Windows x64, CPython 3.14.5 con GIL y cámara nativa. CPU sin ventana,
temperatura sin controlar. Una ronda de calentamiento y cinco rondas
pareadas AB/BA, con orden invertido entre rondas y perfil aparte. Cada
columna de tiempo es la mediana de cinco resultados en ms. Los cocientes
y diferencias se calculan por pareja antes de tomar medianas.

| Medición | p50 A / B | p99 A / B | B−A | Mediana B/A de cada ronda | Suelo p90/p10 |
| --- | ---: | ---: | ---: | --- | ---: |
| Encuadre, ruta | 0,00620 / 0,00770 | 0,01832 / 0,01841 | 0,00160 | 1,2131 · 1,2500 · 1,2131 · 1,2727 · 1,2295 | 1,029–1,054 |
| Encuadre, giros | 0,00650 / 0,00810 | 0,01369 / 0,02941 | 0,00210 | 1,3462 · 1,3390 · 1,3390 · 1,3473 · 1,3500 | 1,029–1,054 |
| Aviso 1, ruta | 0,04530 / 0,04560 | 0,11883 / 0,11283 | 0,00070 | 1,0154 · 1,0188 · 1,0111 · 1,0170 · 1,0138 | 1,021–1,179 |
| Aviso 1, giros | 0,06715 / 0,08250 | 0,16081 / 0,20459 | 0,01050 | 1,1249 · 1,1522 · 1,1294 · 1,1317 · 1,1379 | 1,021–1,179 |
| Aviso 2, ruta | 0,04500 / 0,04560 | 0,11136 / 0,11496 | 0,00060 | 1,0137 · 1,0188 · 1,0133 · 1,0181 · 1,0136 | 1,028–1,226 |
| Aviso 2, giros | 0,06715 / 0,08385 | 0,16430 / 0,20865 | 0,01040 | 1,1373 · 1,1476 · 1,1337 · 1,1211 · 1,1448 | 1,028–1,226 |
| Interpolar en ruta | 0,01650 / 0,03345 | 0,78868 / 0,95053 | 0,01690 | 1,9741 · 1,9742 · 2,0000 · 1,9816 · 1,9931 | 1,044–1,160 |

- [Encuadre](../benchmarks/phase27_framing.py) compara la curva de
  distancia y el controlador de cierre con posiciones ya calculadas.
  Se incluyeron las tres matrices en 585 parejas de ruta y 2.592 de
  giros. Las 3.177 actualizaciones acumularon 0,028 s en el perfil y
  las preparaciones 0,006 s. Se mantuvo el incremento por debajo de
  0,01 ms por pareja.
- [Aviso](../benchmarks/phase27_arm.py) contrasta el mismo brazo sin
  mínimo, con detección de 5 y 6 m. Incluye 585 parejas de ruta y
  324 de giros. El coste del rayo se investigó por superar 0,01 ms
  en giros. El alcance mayor elevó los candidatos de 2.464 a 3.958.
  Comprobar la caja XZ redujo los ensayos de intersección a 543 y
  1.359 respectivamente. Se separó la caché de última celda de las
  dos variantes para que no se expulsasen entre sí. En la prueba de
  diagnóstico con caché compartida el incremento mediano fue 0,02325 ms.
  Con cachés independientes se midieron 0,01050 y 0,01040 ms en dos
  series. No se movió el ojo en ninguna pareja. En la segunda serie
  las 1.818 consultas acumularon 0,099 s en el perfil.
- [Interpolación](../benchmarks/phase27_view.py) compara dibujo directo
  y mezclado a 144 Hz con simulación y matrices, 1.404 parejas por
  ronda. El incremento quedó por debajo de 0,10 ms por ciclo. El perfil
  contó 1.401 preparaciones de mezcla en 0,035 s acumulados. El p99
  incluye el coste de los ciclos con física. Estos tiempos no miden
  la latencia del mando ni la presentación de la GPU.

Los tres bancos tienen alcances diferentes. Sus medianas no se suman
para predecir el tiempo de un fotograma.

### Integración de la fase

El CI local completo con `.\scripts\check.ps1 -Hardware` terminó con
código 0. Pasaron Ruff, el formato de 366 archivos, el arranque del ECS y
**2.589 pruebas en 1.372,90 s**. Hubo una omisión y tres fallos esperados.
Las 26 pruebas de cierre incluyen la captura del salto junto a la pared.
El entorno opcional `.venv-t` apunta a un intérprete sin GIL ausente
del servidor. Su comprobación de compatibilidad queda pendiente.

Se revisaron los identificadores nuevos de los once archivos Python
respecto a `a6fb2c4`. Las clases, funciones, parámetros y variables
nuevas están en inglés. Se conserva la interfaz pública previa del valle.
La entrega local se distribuye en `motor-fase27.zip` sin binarios de
extensiones. La publicación requiere indicación del director.

## Registro de desarrollo

Las mediciones siguientes conservan las decisiones y límites observados
en cada versión previa. La referencia para jugar y validar la entrega
es el [cierre local](#cierre-local).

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

## Bloque 108

**Distancia de cámara y encuadre de cerca, 26 de diciembre de 2026.**
Sobre `936b0d1`. [Diseño](design/fase27-bloque108-v1.md) ·
[Panel](design/fase27-bloque108-panel.md) ·
[Enmienda de encuadre](design/fase27-bloque108-encuadre.md) ·
[Decisión](adr/ADR-0011-interpolacion-valle.md) ·
[Revisión](fase27-revision.md#bloque-108) ·
[Pruebas en PC](fase27-bloque108-pc.md).

### I9 · Cámara física frente a la pared

El valle pide `FollowCamera(distance=5.0, min_distance=None)` en los dos
modos de dibujo. El ojo se retira del impacto 0,15 m o la mitad del
espacio disponible, lo que sea menor. Al desaparecer la pared se recupera
el brazo nominal. La amortiguación del foco se mantiene. El valor
predeterminado del motor sigue siendo un mínimo rígido de 0,8 m.

Se repitieron los 48 giros originales. En cada lado se empieza tras
422 a 468 pasos al frente, de dos en dos, y se dan 54 pasos laterales.
Se comprobó el primer impacto y el segmento contra la malla completa en
doble precisión. Las dos sesiones conservaron el mismo estado físico.
La [auditoría del plano](../benchmarks/phase27_occlusion.py) comprobó
los extremos y 999 fracciones interiores por pareja.

| Lado | Pares | Paso actual obstruido antes / ahora | Cortes antes / ahora | Brazo < 2,5 m | Brazo < 0,8 m | Mínimo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Izquierdo | 1.296 | 0 / 0 | 22 / 22 | 94 | 4 | 0,668240 m |
| Derecho | 1.296 | 30 / 0 | 53 / 27 | 109 | 38 | 0,341483 m |

Se resolvieron los **30 cruces físicos**. En doce pasos adicionales se
acortó el brazo para respetar el margen. De las 33 parejas que tenían
algún extremo obstruido, 26 admiten ahora la mezcla y siete siguen
necesitando el corte entre pasos. Junto con las 42 del bloque anterior
suman 49. Probar solo los cuartos habría omitido nueve. Ninguna de las
2.543 parejas aceptadas presentó obstrucción en el oráculo de toda la
malla al 25 %, 50 % o 75 %. Se conservan los siete hitos en 585 pasos.

### I10 · Casos de contacto y compatibilidad

El [seguimiento](../src/engine/camera/follow.py) aplica la misma regla a
los dos colisionadores y conserva la orientación aunque una cara pase
por el foco. La [consulta por lotes](../src/engine/collision/queries.py)
permite calcular el impacto en doble con `precise=True`. La opción
evita perder la diagonal que comparten dos caras. El valle usa de
forma habitual el colisionador escalar.

Se compararon 18.000 resultados de la consulta predeterminada y 3.750
actualizaciones de cámara con mínimos numéricos frente a `936b0d1`.
Se conservaron los resultados exactos. Las [pruebas del bloque](../tests/test_block108.py)
cubren también los márgenes configurables, la recuperación en espacio
libre, el contacto nulo, los contadores y la repetición desde una marca.
Un paso con tres dibujos usó un solo rayo.

### I13 · Qué se ve cuando se acorta el brazo

En el paso 490 del giro 442 + 48 derecha, acortar el brazo sin inclinar
la vista dejó al personaje fuera del dibujo. Para medirlo se compararon
capturas de 1.280 × 720 con el personaje en su sitio y desplazado fuera
de la escena. Se contaron píxeles que cambiaban en algún canal. En el
servidor D3D12 por CPU se obtuvieron 5.220 con el mínimo anterior,
cero al acortar solamente y **132.007 con el ajuste de inclinación**.
Cada captura tuvo 16 llamadas de dibujo. La imagen final coincidió con
la referencia independiente a 60°.

El [adaptador de dibujo](../games/plataformas/valley_view.py) usa la
longitud del brazo en el instante presentado. Comienza a inclinar por
debajo de 1,10 m y llega a 60° al alcanzar 0,8 m. El ojo, el foco y la
dirección de seguimiento quedan intactos. Las 42 posturas físicas por
debajo de 0,8 m y las 4.203 lecturas de ese intervalo mantuvieron el
centro de la cabeza dentro de pantalla. La proyección del centro no
garantiza que se vea todo el cuerpo.

En la transición de 0,8 a 1,10 m el centro quedó fuera de pantalla en
**8 de 32 posturas** y en 859 de 3.442 lecturas. La vista sin inclinación
también lo dejaba fuera en esas lecturas. La variación angular máxima
sin corte fue 10,80° por paso y al cortar llegó a 41,67°.

### I11 · Coste en CPU

Windows x64, CPython 3.14.5 con GIL, cámara nativa disponible y temperatura
sin controlar. Se midió sin ventana. El [banco de seguimiento](../benchmarks/phase27_arm.py)
conserva las posiciones y los estados iniciales del recorrido y de seis
giros. Cada ronda repite 585 actualizaciones de ruta y 324 de giro por
variante. A emplea el mínimo rígido y B la regla nueva. Se alternó AB/BA
por muestra y se invirtió el orden inicial por ronda. Se excluyeron la
preparación de datos y la simulación común. Cada serie tiene una ronda
de calentamiento y cinco medidas. Los tiempos son medianas de las
rondas en ms. Las diferencias y cocientes se calculan por pareja.

| Serie y tramo | p50 A / B | p99 A / B | Mediana B−A | B/A en las cinco rondas |
| --- | ---: | ---: | ---: | --- |
| 1 · Ruta | 0,04400 / 0,04400 | 0,12978 / 0,14899 | 0,00000 | 1,0018 · 1 · 1 · 1 · 0,9977 |
| 1 · Giros | 0,07850 / 0,07965 | 0,20111 / 0,21982 | 0,00000 | 1,0021 · 1 · 1 · 1 · 0,9962 |
| 2 · Ruta | 0,04830 / 0,04820 | 0,12751 / 0,11692 | 0,00000 | 0,9980 · 0,9982 · 1,0016 · 1 · 1 |
| 2 · Giros | 0,08415 / 0,08375 | 0,20660 / 0,20511 | 0,00010 | 1,0012 · 1,0019 · 1,0007 · 1,0012 · 0,9971 |
| Final · Ruta | 0,04710 / 0,04710 | 0,12157 / 0,12113 | 0,00000 | 1 · 1 · 1 · 1 · 1,0021 |
| Final · Giros | 0,08295 / 0,08375 | 0,20195 / 0,19945 | 0,00000 | 1 · 1 · 0,9987 · 1 · 1,0019 |

Se repitió la primera serie por la dispersión del suelo. Los cocientes
p90/p10 fueron 1,553 · 1,103 · 1,051 · 1,121 · 2,019 en la primera,
1,080 · 1,066 · 1,099 · 1,064 · 1,064 en la segunda y
1,822 · 1,166 · 1,069 · 1,088 · 1,059 en la final tras la revisión.
La mediana del incremento quedó por debajo de 0,01 ms. El perfil aparte
registró 1.818 actualizaciones en 0,191 s, con 1.818 rayos en 0,110 s
incluidos. No se modificó código nativo.

En una medición adicional se proyectaron las tres matrices de los 909
pasos con y sin el adaptador de encuadre. El incremento mediano fue
**0,0006 ms por dibujo** en ruta y giros. El p50 pasó de 0,0072 a
0,0078 ms en ambos. Los p99 fueron 0,01831 / 0,01783 en la ruta y
0,01648 / 0,01980 en giros. B/A de ruta fue 1,08333 · 1,08219 · 1,08333 ·
1,08333 · 1,08333 y de giros 1,08929 · 1,09010 · 1,08929 · 1,08929 ·
1,08929. Dispersión del suelo entre 1,022 y 1,400. El perfil acumuló
0,001 s en las 909 preparaciones del encuadre.

Se repitieron los dos bancos anteriores con calentamiento y cinco rondas.
En el del bloque 107 el coste del barrido fue 0,02805 ms por pareja en
ruta y 0,03415 ms en giros. Los cocientes fueron 2,3341 · 2,3173 · 2,3430 ·
2,3237 · 2,3205 y 2,4822 · 2,5035 · 2,4818 · 2,4844 · 2,4953. El suelo
varió entre 1,051 y 1,646. El del bloque 106, incluida la simulación,
midió 0,01640 ms adicionales por ciclo al interpolar, p99 de 0,70301 /
0,92629 ms y cocientes 1,9460 · 1,9395 · 1,9494 · 1,9389 · 1,9544.
El suelo varió entre 1,038 y 1,474. Se conservaron las 84 repeticiones
directas y cero interpoladas a 144 Hz. Estos tiempos no miden la GPU.

### I12 · Integración local del bloque 108

Las pruebas seleccionadas sin GPU dieron 276 aciertos y cuatro casos de
ventana reservados para la ejecución completa. En el servidor,
`.\scripts\check.ps1 -Hardware` terminó con código 0. Pasaron Ruff,
el formato de 363 archivos, el arranque del ECS y **2.543 pruebas en
1.388,49 s**, incluidas las 21 nuevas. Hubo una omisión y tres fallos
esperados. La comprobación opcional sin GIL sigue pendiente por falta
del intérprete de `.venv-t`.

Se revisaron los identificadores añadidos en los siete archivos Python
frente a `936b0d1`. Las clases, funciones y variables nuevas se nombran
en inglés en el motor, el juego, los bancos y las pruebas.

## Bloque 109

**Encuadre en las esquinas, 26 de diciembre de 2026.** Sobre `87bb6db`.
[Diseño](design/fase27-bloque109-v1.md) ·
[Panel](design/fase27-bloque109-panel.md) ·
[Decisión](adr/ADR-0011-interpolacion-valle.md) ·
[Revisión y refutación](fase27-revision.md#bloque-109) ·
[Guía del PC](fase27-bloque109-pc.md).

El valle orienta la vista a partir del ángulo hacia el centro de la
cabeza y recupera poco a poco la inclinación normal. El ojo y el brazo
siguen donde los coloca la cámara física. Se conserva el dibujo directo
por defecto y se aplica el mismo cambio con `--interpolar`.

### I14 · Ocho posturas pendientes y batería ampliada

En los 48 giros originales se corrigieron las ocho posturas y las 859
lecturas de transición del bloque anterior. Se amplió el control a
todas las distancias y a otros 50 giros. Cada giro consta de 54 pasos
laterales. La auditoría utiliza 100 lecturas por pareja del 0 al 99 %
del paso. Si se rechaza la mezcla se entrega el paso actual. Se proyecta
el centro de la cabeza a 0,56 m de altura sobre el origen del jugador con
la matriz del pintor. Se comprueban ambas coordenadas de la pantalla
y la profundidad.

| Grupo | Pasos | Dibujos | Centros fuera antes / ahora | Cortes de mezcla |
| --- | ---: | ---: | ---: | ---: |
| 48 giros desde pasos pares | 2.592 | 259.200 | 8.093 / 0 | 49 |
| 50 giros desde pasos impares | 2.700 | 270.000 | 8.786 / 0 | 50 |

En las posturas físicas de los 48 giros se pasó de 84 centros fuera
a cero. El control independiente de 27.261 pasos con entradas oblicuas
pasó de 767 a cero. La auditoría de la pared conservó los 22 cortes
izquierdos y 27 derechos, sin obstrucciones del paso actual. El
recorrido central terminó con los siete hitos en 585 pasos y las tres
matrices coincidieron exactamente con el control anterior.

**Capturas en ventana.** Se contaron los píxeles que cambiaron al
desplazar solo al jugador fuera de la escena. D3D12 por CPU en el
servidor, 1.280 × 720 y 16 llamadas de dibujo por imagen.

| Giro | Inclinación antes / ahora | Píxeles del personaje antes / ahora |
| --- | ---: | ---: |
| 448 al frente y 52 a la izquierda | 18,47° / 39,78° | 2.323 / 47.060 |
| 442 al frente y 48 a la derecha | 60,00° / 46,75° | 132.007 / 88.014 |

El centro en pantalla no implica que se vea la cabeza completa. Al
proyectar sus 266 vértices en los 2.592 pasos se pasó de 141 posturas
con algún vértice fuera a 52. Dentro de las 74 posturas de menos de
1,10 m, el número con recorte parcial aumentó de **20 a 36**. En esas
74 posturas el máximo de vértices fuera en una sola imagen bajó de
262 a 94. Se midió la proyección, sin asumir que todos los vértices
dentro del encuadre se vean a través de la geometría del nivel.

### I15 · Variación de la inclinación

La [vista](../games/plataformas/valley_view.py) avanza una vez por paso.
El cambio ordinario se limita a 4°. Una pared que acerca el ojo de
golpe puede exigir una inclinación mayor para conservar el encuadre.
En los 48 giros pares hubo 19 cambios superiores a 4°, uno de ellos
sin corte del barrido. Los 13 saltos anteriores de más de 30° se
redujeron a cero. En los 50 giros adicionales se pasó de 15 a cero.

| Máximo por paso | Entrada | Salida |
| --- | ---: | ---: |
| Regla de distancia, grupo par | 41,67° | 41,67° |
| Ángulo y recuperación, grupo par | 28,50° | 4,00° |
| Ángulo y recuperación, grupo impar | 28,42° | 4,00° |

Se ensayaron 100 desfases de dibujo por frecuencia sobre las posturas
del grupo par a velocidad normal, con el calendario de cortes de cada
pareja. La tabla da el mayor cambio entre dos imágenes consecutivas
en grados, separado por sentido. A 24 Hz pueden caber tres pasos en
un dibujo. Los cortes también pueden saltar de una postura mezclada
al paso completo.

| Hz | Directo al acercarse / salir | Interpolado al acercarse / salir |
| ---: | ---: | ---: |
| 24 | 29,50 / 12,00 | 29,50 / 10,00 |
| 30 | 29,50 / 8,00 | 29,48 / 8,00 |
| 60 | 28,50 / 4,00 | 28,50 / 5,07 |
| 120 | 28,50 / 4,00 | 28,50 / 4,54 |
| 144 | 28,50 / 4,00 | 28,50 / 4,45 |

En el giro 444 + 47 derecha la vista está a 59,45°. Al liberarse el
brazo en el paso 48 comienza la recuperación. Vuelve a 18,33° en el
paso 58. Son once actualizaciones, 183,33 ms de juego. Los límites
observados dependen de la geometría y la cadencia. La prioridad del
encuadre puede superar la cota de tres pasos en otros recorridos.

### I16 · Marcas, lecturas y pausas

La [sesión](../games/plataformas/jugar_valle.py) conserva los tres
últimos ángulos para limitar la entrada a 29,5° en tres pasos. Una marca
guarda esos valores por separado de la física. La orientación de la
mezcla usa la misma fracción que el ojo, la balsa y el personaje.
Dibujar varias veces conserva el historial. Al pausar se muestra la
última orientación completa. Se corrigió además la reanudación externa
sin lecturas entre la pausa y la vuelta al juego.

Las [pruebas](../tests/test_block109.py) reproducen el retorno justo
después de una entrada y en medio de una recuperación. Se comprobaron
las tandas de ocho pasos y los 52 pasos descartados al recibir un segundo
de demora. A 144 Hz se mantuvieron las 84 repeticiones del dibujo
directo y cero al interpolar en el segundo de marcha medido.

### I17 · Coste de la actualización y del dibujo

Windows x64 con CPython 3.14.5, GIL, extensión nativa de cámara, sin
ventana y con temperatura sin controlar. El [banco](../benchmarks/phase27_framing.py)
repite las mismas posiciones y longitudes, con una ronda de calentamiento
y cinco medidas por serie. A usa la curva del bloque 108 y B actualiza
el controlador nuevo. Ambas proyectan las tres matrices. Quedan fuera
del tiempo la simulación común y las comprobaciones. Cada ronda incluye
585 parejas de la ruta y 2.592 de los giros. Se alternó AB/BA por pareja
y se invirtió el orden inicial al cambiar de ronda. Los tiempos son
medianas de las rondas en ms. Las diferencias y razones se calculan
por pareja antes de tomar medianas.

| Serie y tramo | p50 A / B | p99 A / B | B−A | B/A por ronda |
| --- | ---: | ---: | ---: | --- |
| 1 · Ruta | 0,00640 / 0,00740 | 0,01470 / 0,01734 | 0,00100 | 1,1364 · 1,1967 · 1,1341 · 1,1866 · 1,1290 |
| 1 · Giros | 0,00660 / 0,00760 | 0,01482 / 0,02109 | 0,00150 | 1,2459 · 1,2459 · 1,2500 · 1,2500 · 1,2459 |
| 2 · Ruta | 0,00640 / 0,00750 | 0,01168 / 0,01580 | 0,00120 | 1,1429 · 1,1935 · 1,1446 · 1,1746 · 1,1613 |
| 2 · Giros | 0,00670 / 0,00780 | 0,01665 / 0,02280 | 0,00150 | 1,2381 · 1,2581 · 1,2419 · 1,2419 · 1,2459 |

El p90/p10 del suelo fue 1,034 · 1,043 · 1,033 · 1,040 · 1,035 en la
primera serie y 1,032 · 1,027 · 1,036 · 1,061 · 1,069 en la segunda.
El incremento mediano de **0,0015 ms en giros** quedó por debajo del
umbral de 0,01 ms. La razón en ruta osciló entre 1,129 y 1,197. El
perfil aparte registró 3.177 avances en 0,010 s y 3.177 preparaciones
en 0,004 s acumulados. No hubo cambios en el código nativo.

Se repitieron los bancos anteriores con cinco rondas y perfil aparte.

| Medición | Incremento mediano en ms | B/A por ronda | p90/p10 del suelo |
| --- | ---: | --- | ---: |
| Brazo en ruta | 0,00000 | 1 · 1 · 1 · 1 · 1 | 1,030–1,072 |
| Brazo en giros | 0,00000 | 1 · 1,0012 · 1 · 1 · 1 | 1,030–1,072 |
| Barrido en ruta | 0,02930 | 2,3032 · 2,3052 · 2,3063 · 2,3011 · 2,3075 | 1,042–1,610 |
| Barrido en giros | 0,03470 | 2,4366 · 2,4532 · 2,4373 · 2,4464 · 2,4527 | 1,042–1,610 |
| Interpolación con simulación | 0,01640 | 2 · 2 · 2,0068 · 1,9865 · 2,0133 | 1,038–1,066 |

En la última fila el p99 directo e interpolado fue de 0,60622 y
0,67750 ms. La variación del suelo afecta especialmente a la serie
del barrido. Estas mediciones de CPU no incluyen la presentación.

### Integración local del bloque 109

Pasaron las 279 pruebas seleccionadas sin ventana en 134,28 s. Los cinco
casos de ventana de la fase se reservaron para el CI completo. En el
servidor, `.\scripts\check.ps1 -Hardware` terminó con código 0. Pasaron
Ruff, el formato de 365 archivos, el arranque del ECS y **2.563 pruebas
en 1.415,78 s**, incluidas las 20 nuevas. Hubo una omisión y tres fallos
esperados. La comprobación opcional sin GIL sigue pendiente por falta
del intérprete de `.venv-t`.

Se revisaron los nombres añadidos en los siete archivos Python frente
a `87bb6db`. Las clases, funciones y variables nuevas están en inglés.
Se mantuvieron los nombres de la interfaz existente del valle.

El [cierre de la fase](#cierre-local) sustituye los límites de
encuadre de esta versión y reúne la verificación final.
