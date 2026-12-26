# Bloque 108 · Enmienda de encuadre antes de la segunda iteración

La [previsión del panel](fase27-bloque108-panel.md) sobre el encuadre
no bastaba para decidir si se perdían píxeles. La captura a 442 + 48,
comparando con el mismo dibujo sin el jugador, dio 5.220 píxeles de
personaje con el mínimo anterior y cero con la primera implementación.
Se incorpora un criterio para impedir esa regresión en este bloque.

## Propuesta

Conservar el rayo físico y el barrido del [diseño inicial](fase27-bloque108-v1.md).
Separar la dirección de dibujo del valle cuando el brazo esté por debajo
del metro. Inclinar la vista hacia abajo al acercarse al mínimo anterior
de 0,8 m y alcanzar 60° sobre la horizontal a esa distancia. Usar una
transición continua con pendiente nula en los dos umbrales. El modelo
del personaje tiene la cabeza a 0,56 m del centro y el foco está a 1,6 m.
La diferencia de altura explica el metro elegido para el inicio.
No variar el rumbo, la posición del ojo, el campo de visión ni el estado
físico. La mezcla usa la longitud de brazo en el instante dibujado.
Evitar consultas adicionales, incluido durante el dibujo directo.

## I13 · No perder al personaje por acercar el ojo

- En los 42 pasos acortados proyectar el centro de la cabeza con las
  matrices del pintor. Debe quedar dentro de los límites de la pantalla
  y delante del plano cercano. Comprobar el contacto nulo, los umbrales,
  la transición en ambos sentidos y las lecturas intermedias.
- Verificar por diferencia de capturas que el jugador sí aporta píxeles
  en la postura de menor brazo del conjunto. Incluir control negativo con
  la dirección original, que en esa postura lo deja fuera de cuadro.
- Mantener las matrices de los bloques anteriores en los recorridos
  normales, observar la latencia y el coste sin GPU. El encuadre de la
  cabeza no demuestra visibilidad completa o ausencia de geometría
  interpuesta a lo largo de todo el nuevo campo de visión.

## Dictamen de la enmienda

Dos revisores y la repetición independiente obtuvieron 42/42 centros
en pantalla con 60°. El umbral superior de 1 m todavía dejaba 12
centros fuera en el intervalo de 0,8 a 1 m. Se adopta **1,10 m** para
iniciar la transición. En el giro 444 a la izquierda, el juez pasó de
107 muestras de centro fuera a cero en los pasos 47–54, tomando 99
fracciones interiores por paso apto. Ampliar hasta 1,5 m reducía el salto
angular sin corte a 5,32° pero cambiaba dos matrices de referencia del
bloque 107. Se mantienen esos controles. En un corte de visibilidad puede
haber un salto de hasta 41,67° hacia abajo o al recuperar la vista.

## Precisión de la rejilla

La revisión también reprodujo una omisión anterior al calcular en
precisión simple un impacto a 0,187217 m sobre la diagonal de dos
triángulos. Cada cara excluía el rayo por una coordenada baricéntrica
negativa de magnitud inferior a 10⁻⁸. En la nueva modalidad se comprobará
en doble el impacto de la rejilla, con la tolerancia de borde del camino
escalar. Mantener el cálculo previo de los mínimos numéricos y comprobar
que una trayectoria exterior al borde sigue libre.
