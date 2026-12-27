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

## Enmienda del bloque 109 · Inclinación por paso y recuperación

La curva del bloque 108 daba el mismo ángulo a dos posturas con la
misma longitud, aunque la cabeza estuviera a alturas distintas en
pantalla. Al liberar el brazo de golpe el dibujo también cambiaba de
dirección hasta 41,67° en un paso. Se sustituye la curva por un
[controlador de la sesión](../../games/plataformas/valley_view.py).

El controlador avanza una vez por paso de simulación. En el plano YZ
el ángulo hacia la cabeza se obtiene con las diferencias de altura y
profundidad entre el ojo y el centro de la esfera del personaje. Por
debajo de la mitad de la longitud nominal se intenta mantener la cabeza
15° por debajo del centro vertical. Al alejarse se vuelve a orientar
la vista como el brazo. La cámara física sigue mirando en su dirección
original en todo momento.

El giro ordinario se limita a 4° por paso. Con el brazo acortado se
corrige la dirección si el centro dista más de 26° de la horizontal de
la imagen. Se limita la entrada a 29,5° acumulados en tres pasos para
las cadencias que agrupan actualizaciones. Se puede ceder hasta tres
grados de margen inferior antes de dar prioridad al encuadre. La
inclinación final se mantiene entre el ángulo normal y 60°. El
[panel](../design/fase27-bloque109-panel.md) cuantifica el compromiso
entre el salto angular y la parte de la cabeza que queda fuera.

Cuando se permite mezclar, el ángulo usa el mismo peso que el ojo y
los orígenes del personaje y la balsa. El rechazo del barrido presenta
los tres orígenes y la orientación actuales. El historial de ángulos
pertenece a la sesión. Cada marca conserva una copia inmutable de los
tres valores para reproducir la transición. La pareja de posiciones se
descarta al marcar y al volver. La simulación y los datos de colisión
siguen siendo independientes del encuadre.

El [reloj](../../src/engine/core/gametime.py) cuenta las llamadas a
`resume()` que vacían el acumulador. Si el anfitrión pausa y reanuda
entre dos lecturas, la sesión detecta el cambio y evita dibujar la
postura anterior con peso cero. No se ha añadido un segundo avance
del reloj ni una consulta de colisión por dibujo.

Los ángulos se eligieron para el valle y su campo vertical de 60°.
El centro proyectado puede permanecer en cuadro con parte del cuerpo
recortada. Los [resultados](../fase27-informe.md#bloque-109) delimitan
las maniobras y frecuencias medidas.

## Decisión de cierre de la fase 27

La [revisión](../fase27-revision.md#cierre-de-la-fase-27) encontró recortes
con el centro de la cabeza dentro del cuadro. La solución de cierre
sustituye las reglas de encuadre anteriores. La simulación mantiene
su paso, el rumbo físico y el origen de los controles. La presentación
directa sigue siendo la inicial. Su respuesta evita el coste de un paso
de retraso. Quien priorice la continuidad visual dispone de
`--interpolar` tanto en la ruta automática con ventana como en manual.

### Aviso de obstáculo

`FollowCamera` acepta `probe_margin`, con valor inicial cero. En el valle
el [rayo](../../src/engine/camera/follow.py) de 5 m detecta hasta 6 m
en la misma consulta escalar. `obstacle_distance` da la distancia al
primer impacto o infinito tras un reinicio, en ausencia de impacto y
al desactivar la consulta. Solo se retira el ojo si la pared está dentro
del alcance físico. Los contadores describen el brazo real.

Con `TriangleGrid` la distancia se devuelve en precisión simple. En el
caso ambiguo que redondea a la longitud nominal se contrasta el límite
original. La caja de búsqueda del rayo preciso se redondea hacia fuera
para conservar los extremos en una frontera de celda. La prueba de
intersección conserva su alcance. El camino escalar aprovecha los límites
XZ de cada triángulo antes de calcular el impacto.

### Orientación de dibujo

La [vista](../../games/plataformas/valley_view.py) prepara una inclinación
de 30° al detectar una pared. El peso aumenta linealmente de cero a uno
entre 6 y 5,5 m. Puede inclinarse más si la cabeza lo requiere. Para el
campo vertical de 60° se resta al semiángulo de 30° el radio
angular de la cabeza y un margen de 0,25°. Se conserva además una
separación máxima de 26° al centro cuando hay espacio.

Se limita el incremento a 29,5° desde el mínimo de las tres
inclinaciones previas. Si los límites son incompatibles, la prioridad
es conservar el centro a un grado del borde inferior dentro del máximo
de 62°. La recuperación habitual es de 4° por paso. Un salto seguido
de un corte puede exigir una salida más rápida para no recortar la parte
superior de la cabeza.

En saltos muy próximos a una pared el [panel](../design/fase27-cierre-panel.md)
encontró posturas para las que ninguna inclinación resuelve el recorte
lateral. Al alcanzar el borde de la ventana de referencia 16∶9 se permite
un giro horizontal visual de hasta 20° y se recalcula la profundidad.
El paso guarda los dos ángulos de giro necesarios para mezclar. Una
marca conserva el giro actual junto con las tres inclinaciones. Tras el
retorno se descarta la pareja anterior. El dibujo solo lee estos valores.

### Alcance

No se estrecha el campo de visión ni se desplaza la física al recuperar
el encuadre. La protección del segmento corresponde al foco y al ojo.
Que la esfera se proyecte entera no implica que todo el personaje sea
visible a través del escenario. Las mediciones se refieren a la geometría
y al formato ensayados. La prueba de comodidad en pantalla y con mando
físico se describe en la [guía del PC](../fase27-pc.md).
