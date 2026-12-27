# Fase 27 · Panel de cierre

Tres revisiones y contraste independiente antes de implementar el
[diseño](fase27-cierre.md). CPython 3.14.5, sin ventana y temperatura
sin controlar. Son pruebas de geometría sobre posturas de `a6fb2c4`.

## Los contactos que llegan tarde

El primer revisor reprodujo dos acercamientos repentinos a la derecha.
En 447 + 39 el brazo pasa de 5 a 0,529 m sin corte. En 448 + 40 pasa de
5 a 0,617 m con corte. Con 30° de preparación desde el primer contacto
quedan seis posturas fuera. Subir esa meta no ayuda cuando el brazo sigue
libre. Prolongar el rayo detectó superficies a 5,018–5,024 m y 5,106–5,112 m.
La distancia mínima en el recorrido central fue 7,947 m.

El segundo revisor contrastó la cadencia. Saltarse el límite de tres
pasos exigió hasta 34,15° en un dibujo. Anticipar solo por desplazamiento
lateral activó las 42 rutas sin acortamiento. Un segundo rayo desplazado
0,34 m a un lado resolvió los giros con 213 avisos y conservó las 42
rutas. Se prefiere extender la consulta ya hecha por el valle.

## Margen y límites

El tercer revisor midió 555 posturas con vértices fuera en 27.261 pasos
oblicuos. Quedaron 73 al preparar a 30° con el primer contacto. De estas,
30 necesitaban más de 60° de inclinación, con un máximo geométrico de
61,58°. Se admite llegar a 62° junto a una pared. El campo visual sigue
siendo de 60°. Los 43 casos restantes requerían preparar antes el giro.

El contraste independiente proyectó una esfera de radio 0,34 m. El
semidiámetro angular vertical es el arco seno del radio dividido por la
distancia en YZ al centro. Se reservaron 0,25° hasta el borde y se limitó
la entrada a 29,5° desde el menor de los tres ángulos previos. Este
límite cubre también una inversión de marcha. El centro sigue teniendo
prioridad si no hay espacio para el margen.

| Alcance del rayo | Posturas con esfera fuera en 98 giros | En 27.261 pasos oblicuos |
| ---: | ---: | ---: |
| 5,15 m | 0 | 27 |
| 5,50 m | 0 | 4 |
| 5,70 m | 0 | 1 |
| 5,75 m | 0 | 0 |
| 6,00 m, preparación gradual | 0 | 0 |

Se elige la última opción para suavizar el umbral. Se prepara desde 6 m
y se alcanza la meta de 30° a 5,5 m. Si la cabeza lo necesita se aumenta
la meta. Solo un impacto hasta los 5 m originales modifica el brazo.
Hacer opcional el margen de detección para conservar las demás cámaras.
En cuatro de los 42 giros sin acortamiento se anticipa un obstáculo
cercano. Mantener la referencia de la ruta recta y medir el coste del
rayo, los cambios entre imágenes y el recorte de la malla en la revisión.

## Enmienda tras refutar el rumbo fijo de dibujo

La revisión amplió la prueba a 10.858 pasos con salto y cambios de
dirección. En 132 se recortaba la cabeza lateralmente. En 128 de ellos
ninguna inclinación era suficiente. Incluso la profundidad máxima de
algún vértice en YZ era insuficiente para su desplazamiento en X.

Se ensayó en memoria un giro horizontal solo para el dibujo. Con el
semicampo horizontal H de la ventana 16∶9, distancia D al centro y
radio protegido R, el desplazamiento lateral admisible al mirar a la
altura del centro es sen(H) × √(D² − R²) − cos(H) × R. Girar lo justo
para alcanzarlo y recalcular la inclinación con la nueva profundidad.
Con R de 0,345 m quedaron 52 recortes horizontales de esfera. Con 0,35 m
el margen mínimo fue de 0,06 mm. Se adopta 0,36 m, con margen mínimo
simulado de 9,8 mm y giro máximo de 19,06°. Limitar el giro visual a 20°.
Comprobar en el pintor la mezcla, las marcas y el retorno al rumbo recto.
Se mantienen el rumbo de la física, las entradas, el ojo y la proyección.
