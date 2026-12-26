# Fase 27 · Panel previo del bloque 108

Sobre `936b0d1`, tres jueces y reproducción local con CPython 3.14.5,
sin ventana y con temperatura sin controlar. Se acepta el [diseño](fase27-bloque108-v1.md)
con controles de contacto, encuadre y compatibilidad.

## Contacto y proyección

El panel ensayó 19 distancias, dos orientaciones y dos consultas. Su
modelo eliminó los 40 cruces de esa batería. La refutación usó otros
19 valores entre 0 y 5,2 m, con 36 cruces estrictos antes y cero
después en 76 consultas. Se incluyó la transición en 0,30 m para
un margen de 0,15 m. El error máximo del ojo en precisión simple fue
3,25 × 10⁻⁷ m redondeado hacia arriba. Los cuatro impactos en el origen
dieron longitud nula. Validar distancia nominal y margen finitos
positivos en la opción nueva. Mantener los mínimos numéricos.

Cuando el ojo coincide con el foco, restarlos no da la dirección de
vista. El pintor ya consume `forward`. Se reprodujeron con brazo cero
tres determinantes entre −0,168786 y −0,168783, y diferencia máxima
cero entre las matrices nativas y las de Python.

## Giros y barrido

Se volvió a calcular el primer impacto sobre toda la malla en doble
precisión a partir del foco real. Se contrastó el barrido con 1.001
fracciones sobre el plano de la sala en cada pareja. La predicción
coincidió con el juez en ambos lados.

| Lado | Oclusiones físicas antes / después | Cortes antes / después | Longitudes < 0,8 m | Mínimo en m |
| --- | ---: | ---: | ---: | ---: |
| Izquierdo | 0 / 0 | 22 / 22 | 4 | 0,668240 |
| Derecho | 30 / 0 | 53 / 27 | 38 | 0,341483 |

Hay doce longitudes que cambian para conservar el margen incluso sin
cruce previo. En la maniobra de 442 pasos hacia delante y 48 a la
derecha se exige una captura y al siguiente paso se debe recuperar
la mezcla. Conservar el barrido entre pasos para los 49 pares en riesgo.

## El encuadre es una comprobación distinta

Se proyectaron los 300 vértices de los 588 triángulos del personaje en
las 30 posturas obstruidas. En nueve posturas iniciales quedaba entero
por debajo del encuadre. En las otras 21 todos los vértices dentro del
encuadre quedaban tras la pared. En las 30 posturas propuestas el
máximo de y + w de los vértices proyectados va de −0,498 a −0,107.
Esto deja la malla completa bajo el borde inferior. Comprobar en
ventana y mantener abierta la cuestión del encuadre. Cambiar la
orientación invalidaría la hipótesis de dirección constante de los
bloques 106 y 107 y requiere su propio diseño.
