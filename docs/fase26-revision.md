# Fase 26 · Revisión adversarial del primer incremento

Tres revisores independientes. Se comprobó primero el comportamiento de
`0318146` en el [panel](design/fase26-v1-panel.md). Después del primer cambio
se intentó refutar las afirmaciones de T1–T5. Las pruebas numéricas usan
intervalos sintéticos o fallos introducidos en memoria, sin inferencia sobre
el rendimiento de una GPU. Estado térmico del servidor sin controlar.

## Reproductores y decisiones

| Hipótesis | Reproductor y resultado | Acción |
| --- | --- | --- |
| Reducir la precisión del acumulador | En 1.440 lecturas a 144 Hz, la escala `np.float32(1)` dio 599 pasos frente a 600. Cuatro intervalos de precisión simple dieron 5 frente a 6 | Convertir intervalo, escala y duración del paso a `float` antes de operar. Comprobar ambos casos |
| Pausa y reinicio admitían tiempo inválido | Con un paso previo, NaN movía el contador de pared de 1 a 2 y al reiniciar borraba la partida | Rechazar el intervalo antes de cambiar la sesión. Verificar por separado que la partida y el reloj se conservan |
| Una traza correcta podía terminar demasiado pronto | Una sesión al doble de velocidad sobrevivía las seis comparaciones de trayectoria. A 60 Hz llegaba en 293 dibujos. El control al 90 % llegaba en 650 y el banco lo aceptaba | Comprobar el paso alcanzado tras cada dibujo y el dibujo exacto de llegada. Exigir el fallo del banco con los factores 0,9 y 2 |
| Un cierre incompleto dejaba recursos vivos | Dos revisores reprodujeron de forma independiente que fallar al crear la RHI dejaba abierta la ventana. Un fallo al crear materiales dejaba también la RHI. Fallar al cerrar un móvil impedía los cierres restantes | Registrar cada recurso al adquirirlo. Cubrir fallo en contexto, tabla, construcción de la pieza y cierre de los tres pases. Comprobar también excepciones de entrada |
| Llegar con la ventana oculta podía parecer un éxito de presentación | Con un doble que omite todos los dibujos, la simulación llega a meta igualmente | Publicar ciclos de ventana y dibujos emitidos por separado. La comprobación real de imagen exige una escena no uniforme e idéntica en dos dibujos en pausa |

La primera ejecución de refutación dejó ocho pruebas de regresión en rojo.
En la siguiente, dos pruebas de liberación seguían fallando porque el doble
de superficie simulaba un formato de profundidad. Se usó el formato de
color real `RGBA8_UNORM` para alcanzar las rutas de error correctas. Después
pasaron los cuatro sabotajes de recursos y los dos del banco.

## Controles y límites

- El juez del reloj comparó 42.255 prefijos con aritmética racional en 15
  frecuencias y nueve escalas. Cero diferencias en pasos y contadores para
  los escalares nativos. Las 353 frecuencias de la regresión integrada se
  comprueban con intervalos constantes a escala 1.
- Dos ejecuciones de la secuencia W, salto breve, pausa de 36 s, P y R
  juntos y cierre dieron 11 sondeos, diez intentos de dibujo, cuatro pasos,
  un salto y cero descartes. Escape breve y cierre prioritario dieron cero
  pasos extra. El contador del reloj mantiene los 52 descartes de un parón
  de un segundo incluso si luego se reinicia la partida manual.
- Una pulsación en el primer paso de la partida, antes de adquirir apoyo,
  no hace saltar al personaje. La entrega del flanco en el siguiente paso
  respeta la misma regla de apoyo que el modo directo. No hay salto
  automático almacenado hasta el aterrizaje.
- Al restar marcas absolutas flotantes, un intervalo representado justo
  por debajo del paso puede retrasar un dibujo. Con origen de un millón de
  segundos se observaron 280 prefijos retrasados entre 600 a 60 Hz. La suma
  al cabo de diez segundos sí dio 600. La garantía por prefijo se refiere
  exclusivamente a las cadencias sintéticas con deltas constantes.
