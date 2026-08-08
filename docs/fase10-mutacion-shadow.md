# Campaña de mutación sobre `tests/test_shadow.py`

Segunda mitad de la deuda #5 de la [Fase 10](fase10-informe.md), después de
[la de PBR](fase10-mutacion-pbr.md). Mismo arnés
([`benchmarks/mutacion.py`](../benchmarks/mutacion.py)), veinte defectos
plausibles sobre `engine.render.shadow`, banco del criterio C6.

Artefacto crudo: [`fase10-mutacion-shadow.json`](fase10-mutacion-shadow.json).

## Resultado

| | Cazadas | Sobreviven |
|---|---|---|
| **Banco de partida** | **11 / 20** | 8 |
| **Banco de hoy** | **16 / 20** | 4, las cuatro justificadas con medición |

C6 arrancaba mejor que C7 —11 contra 10 de 20— y por una razón concreta: su
estadístico es la **posición del borde**, que es un número, no un parecido. Aun
así se le escapaba casi la mitad.

## Lo que sobrevivía

### La escena era simétrica en el eje del mapa

El eje U del mapa de sombra corre a lo largo de **z**, porque la luz viaja en el
plano XY. Y el cubo estaba en z = 0. Espejar la U del mapa **no cambiaba un solo
píxel**.

Es el mismo patrón que en PBR con el albedo blanco: el caso elegido degenera
justo la simetría que había que probar. Con el oclusor en z = 1,5 la mutación
cae a la primera.

### El sesgo de normal movía el borde y nadie miraba cuánto

La cuenta que fijó `DEFAULT_NORMAL_BIAS` estaba **en un comentario**. Medida y
ejecutada ahora (1 px = 0,00625 unidades de mundo):

| `normal_bias` | Error de borde | Predicho por «su propia magnitud» |
|---|---|---|
| 0,000 | **+0,000 px** | 0,00 |
| 0,004 | **−0,781 px** | −0,64 |
| 0,020 | **−3,124 px** | −3,20 |
| −0,004 (mutación) | **+0,695 px** | +0,64 |

Invertirle el signo mueve el borde **1,48 px**, y las dos mitades caben debajo
de la puerta de 1 px. El criterio no podía verlo; una sonda que compara contra
la magnitud del propio sesgo, sí.

### El resultado incómodo: los dos sesgos son redundantes

La mutación que pone `DEFAULT_DEPTH_BIAS` a cero sobrevivía. Medido en la escena
del criterio:

| `depth_bias` | `normal_bias` | Error de borde | Moteado |
|---|---|---|---|
| 0,0015 | 0,004 | −0,7809 px | 0,00 % |
| **0,0000** | 0,004 | **−0,7809 px** | 0,00 % |
| 0,0015 | **0,000** | +0,0000 px | 0,00 % |
| 0,0000 | 0,000 | +140,515 px | **25,00 %** |

**El sesgo de profundidad no cambia nada: idéntico a cuatro decimales.** Y no es
que la escena sea benévola — se midió también sobre un plano inclinado 40°, que
deja la normal a 5° del rasante respecto de la luz, que es justo el caso para el
que el módulo dice que existe:

| Inclinación | Sesgos | Moteado |
|---|---|---|
| 40° | 0,0015 / 0,004 | 0,00 % |
| 40° | **0,0000** / 0,004 | **0,00 %** |
| 40° | 0,0015 / **0,000** | **0,00 %** |
| 40° | 0,0000 / 0,000 | **30,50 %** |

Cada sesgo por su cuenta evita el acné; solo fallan **los dos a cero**. Es decir:
**el criterio C6 no justifica ninguno de los dos por separado, solo su
conjunción.** Se escribe como test (`test_el_acne_pide_los_dos_sesgos_a_cero`)
para que deje de ser una suposición, y se declara como deuda en vez de taparse.

### La guarda del `uv` no se ejecutaba nunca

Con la caja de la luz por omisión, el suelo visible cabe **entero** dentro del
mapa: la caja cubre x ∈ [−4,66 … 6,66] sobre y = 0 y la cámara solo ve
x ∈ [−4 … 4]. Devolver «sombra» en vez de «iluminado» fuera del mapa —el
clásico «el mundo se oscurece al alejarse», que el propio código advierte en un
comentario— **pasaba el banco entero**. Con la caja encogida a 1,5 unidades se
caza.

## Lo que se añadió

| Test | Ancla | Mata |
|---|---|---|
| `test_el_sesgo_de_normal_mueve_el_borde_su_propia_magnitud` | el desplazamiento **es** el sesgo | S04, S05, S11, S13 |
| `test_el_acne_pide_los_dos_sesgos_a_cero` | cada sesgo solo ya basta | S04, S05, S17 |
| `test_la_sombra_cae_en_la_misma_z_que_su_oclusor` | la luz viaja en XY: z no se mueve | S02 |
| `test_lo_que_la_luz_no_alcanza_sigue_iluminado` | fuera del mapa ⇒ iluminado | S07 |
| `TestMatrizDeLaLuz` (3 tests, sin GPU) | normaliza, rechaza el nulo, es ortográfica | S16 |

## Los cuatro supervivientes, medidos uno a uno

Ninguno se declara «aceptable» por argumento. Los cuatro tienen número o
verificación:

**S06 — la guarda de `ndc.z` fuera de [0, 1]. Inerte en este hardware.** Se
quitó la guarda y se renderizó con la caja de la luz a `depth = 4`, donde las
esquinas del suelo caen **fuera** del rango de profundidad: la imagen sale
**idéntica a cinco decimales** (0,80664 / 0,09998 / 0,80664 en las tres zonas).
`textureSampleCompare` ya acota la referencia, así que lo que la guarda evita ya
no pasaba. Es defensa de portabilidad, no código vivo — y ahora está dicho con
la medición que lo demuestra, no con una suposición.

**S09 — el clip sin dividir por `w`. Identidad con esta luz.** La proyección
ortográfica deja la columna de w en `(0, 0, 0, 1)`, así que `clip.w = 1` siempre.
Queda anclado por `test_la_proyeccion_es_ortografica`, que documenta **cuándo
deja de ser cierto**: el día que haya un foco, la división pasa a ser necesaria y
esa mutación se volverá cazable.

**S10 — `DEFAULT_NORMAL_BIAS` a cero. Deuda declarada.** No rompe nada que el
criterio mida; de hecho el borde sale **mejor** (+0,000 px contra −0,781 px). Es
la otra cara de la redundancia de arriba: el valor por omisión no está
justificado por ninguna medición de este banco. Justificarlo pide una escena
donde el sesgo de normal sea el único que sirva, y no la hay.

**S19 — el destino del pase dimensionado como el framebuffer.** Verificado
leyendo el runtime: `RenderDestination.width/height` solo llega a `build()`, y
`ShadowMapFeature.build()` no lo consume —la textura se crea en `ShadowMap` con
`map.size`—. El campo es informativo para esta feature; mentir en él no cambia
nada hoy.

## Lo que la campaña deja escrito

C7 enseñó que **un criterio integral no ve lo que la integral cancela**. C6
enseña la variante geométrica: **un criterio posicional no ve lo que la simetría
de la escena cancela**. El eje U del mapa era invisible porque el oclusor estaba
en el centro; el signo del sesgo era invisible porque su efecto cabía dos veces
bajo la puerta.

Y deja un resultado que no favorece: **dos de los cuatro supervivientes son
parámetros por omisión que ninguna medición justifica**. El módulo los documenta
con una tabla y una explicación física correcta —el sesgo de profundidad no mueve
el borde, el de normal sí— pero **su necesidad no está medida**, solo la de que
no sean ambos cero. Un número explicado no es un número justificado.
