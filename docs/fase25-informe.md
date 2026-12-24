# Fase 25 · Valle del Arco

**Fase 25 local, 24 de diciembre de 2026.** V1–V5 verificados. Los cuatro
casos de V7 pasan en el servidor. V6 queda bajo el límite de simulación
en la mediana de las rondas. La validación en frío con GPU física se hace
con la [prueba para el PC](fase25-prueba-pc.md). Publicación remota pendiente
de autorización. [Diseño](design/fase25-v1.md) · [Panel](design/fase25-v1-panel.md)
· [Enmiendas](design/fase25-v2.md) · [Decisión de arquitectura](adr/ADR-0008-niveles.md)
· [Revisión adversarial](fase25-revision.md).

## Qué se puede ejecutar

Con el entorno del proyecto activado, `python -m games.plataformas.jugar_valle`
recorre el nivel sin ventana. Añadir `--ventana` dibuja la ruta y `--manual`
permite jugar. Usar WASD para moverse, espacio para saltar, R para reiniciar y
Escape para salir. Hay que atravesar el arco, viajar sobre la balsa y entrar
en el patio hasta la línea dorada. El modo automático exige siete apoyos de
control además de llegar a la meta.

`python -m games.plataformas.valle --png valle.png` cocina la receta, recarga
y valida el GLB y muestra cuatro vistas ortográficas en un PNG. Para probar
sin reemplazar el fichero versionado se puede añadir `--salida copia.glb`.

| Subsistema | Entrega |
| --- | --- |
| 90 | Pares visuales y físicos en un GLB. Agrupación por material y separación de móviles. La demo previa conserva R5 |
| 91 | Tipo y parámetro por triángulo, apoyo escalar y vectorizado con fuente e índice, umbral y fricción efectivos en el escalar. El juego aplica daño e impulso |
| 92 | `LevelGroup` compone piezas y grupos mediante giro y traslación. Las cuatro torres comparten receta |
| 93 | `height_patch` y `path_strip`, relieve, dos cauces, caminos, escaleras, arco extruido y pinos con semilla |
| 94 | `compile_level`, `load_level`, inventario de cuerpos, orientación por componente, vista conjunta con `preview_mesh` |
| 95 | Recorrido de cápsula en tercera persona por el puente, hielo, barro, portón cubierto y balsa. Modo manual y reproducción con el mismo paso fijo |

## Pruebas funcionales

- **V1.** Semilla 25, 120 piezas, 2.923.184 bytes. El test recocina en dos
  procesos y compara cada byte con el fichero versionado. Una semilla distinta
  modifica el bosque. Se inyectan fallos de rol, posición, ID, fuente, tipo,
  caras, volumen, inventario y precisión.
- **V2.** Incluida la balsa, 22.898 triángulos visuales frente a 2.498 de
  colisión, **89,09 % menos**. Aun excluyendo los 2.016 de adorno quedan
  20.882 frente a 2.498, un **88,04 % menos**. La prueba cambia el detalle de
  2 a 0, compara las tres esquinas de cada cara física, sus canales, la traza
  completa y los candidatos de cada paso. A radio de 0,5 m y celda de 0,75 m,
  deduplicando por paso, fuente y cara, el p95 es 21 frente a 42,8 para la
  malla visual unificada. Los máximos son 31 y 51. El p95 interpola posiciones
  de la muestra. Es una consulta de caja XZ antes del filtro vertical.
- **V3.** A 15° con μ=0,5 y fricción global nula, la misma superficie con dos
  identificadores decide si la pendiente se puede andar. El control exige
  más de 5 m de deriva frente a menos de 20 cm en 120 pasos. El apoyo cambia de
  respuesta sin alterar la clase por normal. Las placas roja y amarilla
  quitan 10 puntos una vez por entrada e impulsan a 9 m/s respectivamente.
- **V4.** 7/7 hitos en 585 pasos a 60 Hz simulados, 44,922 m de recorrido
  y 1,035 m transportados según el motor. Retirar el puente detiene la ruta
  tras el primer hito. Una balsa desplazada no deja un suelo invisible.
- **V5.** El test de ventana compara píxeles con cámara fija y coloca la
  balsa fuera de plano y en dos posiciones distintas. El modo manual tiene
  pruebas de movimiento, salto y llegada al patio por la API de simulación.
  No se realizó una sesión de juego humano con teclado.

## V6 · Revisión de rendimiento sobre 3b81ba6

[Diseño y arbitraje del cierre](design/fase25-cierre.md). Se conservan la
geometría, las superficies, el número de subpasos y los criterios de victoria.
Se reutiliza la última caja de celdas por colisionador, con hasta 256 índices
en orden de primera visita y filtrado vertical por consulta. También se
descartan por caja los contactos lejanos, se calcula la inversa al cambiar
de pose, la balsa actualiza sólo la traslación y la cámara conserva la dirección
si no cambiaron sus ángulos. Las matrices de desplazamiento del dibujo
reutilizan el mismo espacio.

### Comparación pareada

En un proceso de CPython 3.14.5 se cargaron los módulos anteriores desde
`3b81ba6` y los revisados. Mismo nivel y dos partidas. Orden AB/BA alternado
por paso e invertido al iniciar la vuelta siguiente. Suelo cada 60 pasos,
sin GPU, estado térmico sin controlar. En los 585 pasos coincidieron los
9.945 valores de posición, velocidad, ojo, foco, transporte, hitos, fuente,
triángulo y tipo de superficie. Siete hitos y 1,035181593 m transportados.

| Ronda | p99 base (ms) | p99 revisado (ms) | Revisado / base |
| --- | ---: | ---: | ---: |
| 1 | 1,1817 | 0,7136 | 0,6039 |
| 2 | 1,1174 | 0,7099 | 0,6353 |
| 3 | 1,1513 | 0,7133 | 0,6196 |
| 4 | 1,1378 | 0,7032 | 0,6180 |
| 5 | 1,4190 | 0,8426 | 0,5938 |
| 6 | 1,1017 | 0,7015 | 0,6367 |
| 7 | 1,1273 | 0,7089 | 0,6288 |
| 8 | 1,1084 | 0,6990 | 0,6306 |
| 9 | 1,0389 | 0,6637 | 0,6388 |

Medianas del p99 de **1,1273 a 0,7089 ms** (−37,1 % en esta comparación).
Global p50 de 0,7102 a 0,4180 ms, p99 de 1,1361 a 0,7131 ms por 5.265
pasos por versión. Suelo p50 2,3804 ms y dispersión p90/p10 de 1,198.
La base también cumplió en esta sesión. Su variación entre sesiones explica
por qué la comparación se hizo dentro del mismo proceso.

### Recorrido final sin GPU

`python -m benchmarks.fase25_valle --headless --perfil`, sin control térmico.
Un calentamiento, cinco vueltas, 2.925 pasos. P99 en ms por vuelta de
0,6580 / 0,7745 / 0,6001 / 0,6270 / 1,4407. Divididos por el suelo de su
vuelta, 0,2736 / 0,3293 / 0,2332 / 0,2664 / 0,5795. **Mediana 0,6580 ms**
frente a 1,5 ms. Global p50 0,3538 ms y p99 0,7453 ms. Suelo 2,4479 ms,
dispersión 1,109. El máximo/mínimo de p99 en suelos fue 2,485. La última
vuelta muestra por qué se requiere repetir en frío para certificar valores
absolutos. En el perfil aparte, 7.605 consultas acumularon 0,056 s,
física 0,278 s y cámara 0,055 s. El perfil incluye instrumentación.

En ventana se identificó Microsoft Basic Render Driver, D3D12, tipo CPU,
1280×720. Una comprobación directa del primer fotograma registró 16 dibujos
y 16 instancias (12 del valle, 1 de la balsa y 3 del personaje). El banco
rechazó este adaptador al exigir GPU física. Queda pendiente la
[medición del PC](fase25-prueba-pc.md) de 6 ms de CPU total, 1,5 ms de
render y 60 FPS. El banco publica tiempos de pared y una estimación de CPU
basada en las esperas de la RHI. No se usó el reloj grueso de hilo para
decidir los presupuestos y no se introdujeron puertas absolutas en pytest.

Tras el CI se ejecutó también el verificador de PC en el servidor. Generó
los dos JSON y se detuvo antes de cronometrar el adaptador de software.
En esa sesión sin control térmico la simulación dio p99 de 1,1734 / 1,4723 /
0,8254 / 1,9320 / 2,2624 ms (0,4336 / 0,6007 / 0,3119 / 0,7752 / 0,8390
suelos). Mediana de 1,4723 ms, dos vueltas superiores al objetivo y
dispersión del suelo de 1,524. Se conserva como diagnóstico de variabilidad.

### Registro inicial de V6, antes de la revisión

CPython 3.14.5, NumPy 2.5.1, Windows. Se corrigieron las rutas de instalación
de la copia local de `.venv` que aún apuntaban a otra máquina. Estado térmico
sin controlar. No hay constancia de arranque en frío. Windows identifica
adaptadores básico y remoto de Microsoft.

`python benchmarks/fase25_valle.py` mide el paso del producto sin GPU con la
cámara, respuesta de control, transporte, física y avance de hitos. El recuento
de candidatos y el perfil se ejecutan aparte. Una vuelta de calentamiento y
cinco medidas, 2.925 pasos cronometrados, con suelo fijo intercalado.

| Ronda | p99 del paso (ms) | p99 dividido por su suelo |
| --- | ---: | ---: |
| 1 | 1,3208 | 0,5139 |
| 2 | 1,4428 | 0,5382 |
| 3 | 2,0093 | 0,7607 |
| 4 | 2,8324 | 1,0863 |
| 5 | 1,9715 | 0,7201 |

Global p50 0,7191 ms, p99 1,9412 ms. Suelo p50 2,6364 ms y dispersión
p90/p10 de 1,102. Las cinco rondas quedan por debajo de 1,5179 suelos.
La mediana del p99 es 1,9715 ms y **supera 1,5 ms en este equipo**. La
variabilidad entre vueltas impide sostener una ganancia estable. El primer
perfil señaló el coste del rayo vectorizado para una sola cámara y las pruebas
de aristas de cápsula. Se incorporaron un rayo escalar, cajas precalculadas y
un atajo para caras enteramente por encima o por debajo del segmento. En el
perfil final de 585 pasos, 0,603 s acumulados en física y 0,167 s en cámara
sobre 0,909 s en el paso. El perfil incluye instrumentación.

El banco con `--ventana` completó 585 dibujos a 1280×720. Una vuelta de
diagnóstico dio p99 de 31,25 ms de CPU del hilo y 768,51 ms de pared,
incluidos controlador y presentación. La CPU del hilo incluye trabajo nativo
y su contador es grueso. La lectura no aísla Python. En esa vuelta se
ejecutaron comprobaciones auxiliares y aún se usaba la caja cuadrada del rayo.
El recorrido demuestra funcionamiento. **No se acreditan 60 FPS ni el
presupuesto de Python total de 6 ms**. Hace falta medir en un equipo con
aceleración gráfica representativa.

## V7 · Resolución de los cuatro fallos

En este backend, interpretar la componente w de la posición del fragmento
como profundidad recíproca seleccionaba siempre la primera cascada en las
ocho filas medidas. El vértice ahora envía su propia w, interpolada en
perspectiva. La sombra usa esa profundidad y el agrupamiento recibe su
recíproco en los dos modos de iluminación. El audio de la escena mantiene
un productor independiente con ocho huecos y parada explícita, conforme a
la [enmienda de audio](adr/ADR-0007-audio.md).

| Caso | Control tras la corrección | Resultado |
| --- | --- | --- |
| C5, sabotaje | Sano 0,241 niveles, caja fija sin mezcla 18,731 | Se detecta la costura por encima de 2 |
| C5, banda | 18,731 sin banda frente a 3,212 con banda | Reducción de 5,8× |
| C3, clústeres | 20.056 componentes RGB diferentes pasan a 0 en la comparación de diagnóstico | Clásico y PBR pasan el límite original de 1 nivel |
| Audio con dibujo | De 363/804 bloques vacíos a 2/835 en la prueba aislada | 0,2395 % frente al límite de 15 % |

La prueba de audio usa `NullDevice` con reloj real. Mide entrega y posición,
sin certificar el controlador de sonido físico del PC. Los controles sobre
errores de arranque, mutaciones y adaptadores figuran en la
[revisión adversarial](fase25-revision.md).

### CI local tras las correcciones

`scripts/check.ps1 -Hardware` terminó con código 0. Ruff y formato de
337 archivos pasaron, **2.136 pruebas aprobadas, una omitida, cuatro
fallos esperados y cero fallos inesperados** en 1.092,23 s. Pasó el
smoke del ECS. La omisión es la lectura directa del atlas de profundidad.
Los cuatro `xfail` ya existentes corresponden al coste de agrupamiento
de luces, dos presupuestos de red y el muestreo de terreno C14. Son
distintos de las cuatro regresiones resueltas. C14 dio 0,6742 suelos
contra 0,506 y dispersión 1,622. Se mantuvieron sus marcas y límites.

El smoke opcional sin GIL sigue sin poder ejecutarse. El entorno
`.venv-t` apunta a CPython 3.14.3 de otra máquina. Se conserva la
advertencia y el script devuelve explícitamente 0 después de superar
las comprobaciones obligatorias, conforme al ADR-0001. La publicación
en GitHub queda reservada al director.

### Registro inicial de V7, antes de la revisión

Los controles anteriores a los cambios reprodujeron únicamente los dos
fallos de C21 en el canal verde. El audio tuvo 0/226 bloques sin alimentar
frente a 226/226 en el control negativo. C14 de terreno dio el fallo esperado
con 0,6147 suelos frente a 0,506 y dispersión 3,452. Se conserva su marca
estricta. En C21 se admiten 187 y 188 como las dos cuantizaciones vecinas del
verde 187,516. Los otros tres canales siguen siendo exactos.

El CI con hardware (`scripts/check.ps1 -Hardware`) tardó 1.230,89 s y dio
2.114 pruebas aprobadas, una omitida, cuatro fallos esperados y cinco fallos.
Para distinguir regresiones se extrajo `bf2cbef` mediante `git archive`, se
verificaron las rutas de importación y se volvieron a ejecutar sólo esos cinco
casos, con el mismo intérprete y la misma biblioteca nativa. **Los cinco
fallaron también en la fase 24**. El fallo esperado de C14 se mantuvo en la
corrida completa (0,6174 suelos, dispersión 1,225).

| Caso | Fase 25 inicial | Control sobre fase 24 | Estado en 3b81ba6 |
| --- | --- | --- | --- |
| C5, sabotaje de sombras | 0,076 niveles frente al mínimo de 2 | 0,076 | Abierto |
| C5, mezcla de cascadas | 0,076 niveles con y sin banda | 0,076 en ambos casos | Abierto |
| C3, iluminación por clúster | máximo 250 de 255, 20.055 componentes con error mayor que 1 | Mismos valores | Abierto |
| Audio con render del juego de prueba | 267/725 bloques vacíos (36,83 %) | 363/815 (44,54 %) | Abierto, umbral 15 % |
| Reproducibilidad del binario nativo | No se encontró cl.exe | Mismo error | Corregido y verificado |

El entorno de Visual Studio 18 publicaba `Path`. El constructor buscaba
exclusivamente `PATH`. Se corrigió la búsqueda y se añadieron pruebas de
ambas grafías. Después pasaron los **43 casos** de `TestConstruccion` y
`tests/test_fase25.py` con hardware, incluida la recompilación doble. Esta
repetición selectiva no sustituye el resultado integral anterior. Los cuatro
fallos abiertos conservan sus criterios originales. Reproducirlos en la base
descarta que sean exclusivos del cambio, sin establecer por sí solo su causa.

La última repetición de los cinco casos dio uno aprobado (MSVC) y los
cuatro fallos descritos. El audio con dibujo dio 363/804 bloques vacíos.
Ruff y formato pasaron. El CI sin GPU completó 1.851 pruebas aprobadas,
272 omitidas y tres fallos esperados en 590,22 s. El smoke del ECS pasó.
El smoke informativo de Python sin GIL no pudo iniciarse porque `.venv-t`
apunta al intérprete 3.14.3 de otro equipo. El script imprimió su mensaje de
éxito pero el envoltorio que leyó `$LASTEXITCODE` conservó el 103 de esa
última comprobación opcional. La prueba sin GIL queda sin verificar.

El registro anterior corresponde a `3b81ba6`. Las correcciones y nuevas
medidas se detallan al comienzo de V6 y V7.

## Alcance que se mantiene

La expansión de grupos duplica mallas en el GLB. El soporte de móviles se
limita a traslación y la cámara consulta los estáticos. Las alturas de las
lomas se subdividen sin cambiar la forma física. El río y el foso son
visuales. No se simulan líquidos ni se incorpora un editor o recarga en
caliente de niveles. La comprobación de cajas no demuestra equivalencia
geométrica en todo el dominio. Las pruebas de recorrido cubren la ruta
central y las placas, no todas las trayectorias posibles.
