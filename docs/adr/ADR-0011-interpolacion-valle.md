# ADR-0011 · Dibujo entre pasos físicos en el valle

**Adoptada en la apertura de la fase 27.** Complementa el
[reloj de la fase 26](ADR-0009-tiempo-valle.md). El
[panel](../design/fase27-v1-panel.md) observó 84 posturas repetidas en
144 intervalos normales y 129 en cámara lenta.

## Decisión

El modo opcional `--interpolar` conserva la postura inmediatamente
anterior al último paso de la tanda. El peso de la postura actual es
la fracción restante de `GameClock`. Se usa el mismo peso para el ojo,
el personaje y la balsa, con la orientación fija de este nivel. Las
posiciones se interpolan antes de proyectar. El pintor recibe los mismos
tipos de datos que necesita para componer las tres matrices por lotes.

El estado visual pertenece a la sesión y queda fuera de la partida y de
las copias de práctica. Al pausar, interrumpir, reiniciar, marcar, volver,
perder tiempo por el límite del reloj o llegar al final se descarta el
par. Se presenta el estado físico exacto hasta el siguiente paso ordinario.
Cambiar de velocidad conserva la fracción que ya avanzó el reloj.

## Alternativas y consecuencias

Extrapolar usando la velocidad predeciría mal contactos, frenadas y
saltos. Avanzar la cámara por dibujo afectaría a su amortiguación y
duplicaría consultas de colisión. Mezclar desde el dibujo anterior
alargaría el intervalo al cambiar la frecuencia de pantalla.

La interpolación introduce un paso de retraso respecto al tiempo de
juego, hasta 16,67 ms a velocidad normal o 66,67 ms a un cuarto. Se
mantiene la presentación directa por defecto. El segmento entre dos
ojos válidos podría atravesar geometría. Se mantiene abierta la evaluación
de oclusiones y del control en PC antes de cambiar el valor por defecto.

## Enmienda del bloque 107 · Protección de la línea de visión

El [panel](../design/fase27-bloque107-panel.md) encontró dos pasos
despejados cuya mezcla atravesaba la sala derecha solo entre las
centésimas 95 y 96 de la rejilla de prueba. Examinar instantes fijos
puede omitir todo el cruce.

Se usa el segmento de S8 entre `target` y `eye` de la cámara física.
Con un peso temporal t y una posición u sobre el segmento, los pesos de
los cuatro extremos son (1−t)(1−u), (1−t)u, t(1−u) y tu. Son no
negativos y suman uno. Por ello, si la envolvente convexa de los cuatro
puntos está libre, todos los segmentos interpolados también lo están.

Se consulta una vez al cerrar la última pareja física apta de la tanda.
La rejilla y las cajas acotan los triángulos candidatos. Se buscan ejes
separadores entre cada triángulo y la envolvente, incluidos ejes en el
plano para puntos coplanares. El margen de contacto es 10⁻⁶ m. No se
invierten matrices ni se exige que la envolvente tenga volumen positivo.

Si se detecta contacto se descarta el par completo. El pintor recibe el
último paso físico de los tres objetos hasta que vuelva a existir una
pareja segura. Así se evita repetir consultas en cada dibujo. El coste
es una posible discontinuidad de un paso y un rechazo conservador si la
envolvente abarca más espacio que el barrido real.

El [barrido](../../src/engine/collision/sweep.py) se limita a la malla
estática de seguimiento. Se mantiene el mínimo del brazo físico. Un
extremo ya obstruido puede seguir tapado. La decisión tampoco garantiza
la visibilidad del cuerpo completo, del plano cercano ni de geometría
exclusivamente visual.

## Enmienda del bloque 108 · Distancia y encuadre junto a una pared

En el valle se permite `FollowCamera(min_distance=None)`. Se resta al
primer impacto el menor de dos valores, el margen de contacto y la mitad
de la distancia disponible. Reducir el mínimo a otra constante volvería
a fallar ante una pared más próxima. El mínimo numérico conserva su
comportamiento para los demás usuarios. Cuando el foco está en una cara,
la longitud puede ser cero. La vista usa `forward` incluso en ese caso.
La variante nueva con `TriangleGrid` solicita `raycast(precise=True)` para
evitar omisiones sobre la arista compartida entre dos caras. El valle
emplea la misma consulta escalar que antes.

Se mantiene el movimiento del foco y la dirección física. El pintor
recibe una dirección de dibujo que depende de la longitud instantánea.
Con el rumbo y la inclinación del brazo fijos, la longitud de la mezcla
es la mezcla de las longitudes. Por eso el [adaptador de vista](../../games/plataformas/valley_view.py)
puede usar la misma fracción que los tres orígenes. A partir de 1,10 m
se conserva la orientación normal. Al acercarse hasta 0,8 m la inclinación
aumenta hasta 60° con peso cúbico de pendiente nula en ambos extremos.
Un brazo más corto mantiene los 60°. La pausa, las marcas y el modo
directo usan la longitud del último paso físico.

La [enmienda del diseño](../design/fase27-bloque108-encuadre.md)
responde a una pérdida de píxeles comprobada al acortar el brazo.
Se conserva la protección del segmento foco–ojo en la malla estática.
El campo de visión del pintor abarca otros rayos que pueden encontrar
obstáculos. En los cortes puede cambiar la inclinación bruscamente y
en parte de la transición el personaje aún puede salirse de pantalla.
El [informe](../fase27-informe.md#bloque-108) cuantifica estos límites.
