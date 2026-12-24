# Panel y enmiendas del bloque 99

Rige el [diseño](fase26-bloque99-v1.md) con estas precisiones. Tres jueces
sobre `32f7a3d`, CPython 3.14.5, sin GPU. Son controles funcionales con
tiempo sintético, estado térmico sin controlar.

1. A los 480 pasos, sobre la balsa, un intervalo de un segundo sin entrada
   ejecutó ocho pasos, descartó 52 y desplazó al personaje 0,618530 m, a la
   balsa 0,084965 m y al ojo 0,649213 m. Un salto pendiente en tierra llevó
   la altura a 1,663333 m. Dos repeticiones y refutación independiente
   idénticas. Suspender antes del reinicio por caída. Comparar el primer
   paso posterior con el control neutro que conserva la inercia.
2. Al perder y recuperar el foco en un solo bombeo con pulsaciones breves,
   P, R y Escape conservan los tres flancos. Tras 512 eventos previos se
   perdieron los tres, incluidos los seis cambios de estado del reproductor.
   Conservar estado inicial, foco, minimización y un aviso de interrupción
   independiente del tope. Escape conserva el flanco de salida aun saturado.
   Respetar los datos de otros consumidores. Desregistrar con funciones
   inertes. Bloquear las direcciones retenidas hasta una liberación.
3. En el bucle de producto, una secuencia con pérdida y retorno dio nueve
   pasos y dos dibujos ocultos. Con reinicio se ejecutaron dos pasos y la
   última partida sólo cuenta uno. En un modelo con 259 secuencias, 201
   dejaban una interrupción sin comprobar aunque se había pulsado P.
   Medir acumulados y exigir interrupción después de progreso visible,
   retorno mostrado en pausa, P nuevo y paso visible posterior de la misma
   partida. Una interrupción no resuelta impide acreditar la sesión.
4. El banco anterior terminó cinco rutas y una vuelta pareada incluso al
   sabotear la entrada y el modo manual. Añadir control pareado con entrada
   y partida manual, sin GPU ni esperas, e incluir el monitor opcional.

T6–T9 se aceptan con estas condiciones. El modo automático sigue atendiendo
la salida. No se suspende al cambiar de aplicación.
