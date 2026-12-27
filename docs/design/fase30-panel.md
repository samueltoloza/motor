# Fase 30 · Panel previo y refutación

Sobre la [propuesta](fase30-v1.md) y la base `133ec15`, tres revisores
ejecutaron pruebas independientes sin ventana ni medidas de tiempo.
Se repitieron los casos en el servidor antes de implementar.

## Ciclo de aplicación

Al pedir 0, 1 y 6 iteraciones se observaron 1, 2 y 7 ticks. Con el
contador restaurado a 5 y límite 6 solo se ejecutó una simulación.
Desde 450 se ejecutaron cero. También se admitían −1, True y 2,7.
Se confirmó el caso de 0, 1, 5 y 450 y los tres límites inválidos.
Aplicar un presupuesto relativo en Application antes del tick.
Registrar la duración real aunque la simulación use intervalo fijo.

Un fallo forzado en la construcción del plan dejó la aplicación en
STARTED, con una activación de plugin y ninguna desactivación. Al
terminar normalmente, el plugin recibió EngineContext y luego
Application. Conservar el contexto de activación y proteger la
inicialización, los errores de arranque y la salida de la aplicación.
La petición de cierre detectada durante el sondeo debe impedir que se
ejecute otra simulación.

## Superficies y datos observados

El segundo revisor observó seis profundidades para arranque y cinco
cambios de tamaño, sin liberaciones explícitas. Se repitió el arranque
y se pasó de una a dos asignaciones, con cero liberaciones del primer
recurso. Forzar un fallo al abrir el dispositivo dejó la ventana sin
destruir. Arrancar HDR sin POST dejó la aplicación en STARTED, con cero
cierres de ventana o dispositivo.

Se simularon tres pasos. El segundo no obtuvo una superficie y el
tercero no solicitó captura. Los tres publicaron los mismos cuatro
bytes RGBA. Al provocar un error de sondeo siguieron visibles la
captura, la firma de escena y siete dibujos. Limpiar antes de cada
intento, consumir la solicitud una sola vez y publicar tras terminar.
Un error durante la grabación debe permitir un nuevo tamaño antes del
siguiente frame. En HDR conservar la identidad que conoce el POST
y reintentar las notificaciones pendientes antes de dibujar.

## Ejemplo de integración

El tercer revisor midió cero llamadas a Engine en el recorrido
anterior. Dos ejecuciones de 1.200 pasos dieron 18 de 20 observables
iguales. Los otros dos dependen del reloj del consumidor de audio.
Una ejecución adicional confirmó 1.180 apoyos de suelo, 270 pares de
pared, 194 observaciones de techo, 1.745 contactos, 4,946952548 m
de transporte, 328 pasos de cámara acortada, 1.200 bloques de audio
con energía y 97,252977865 m recorridos.

Comenzar el guion en uno en lugar de cero conserva sus ocho umbrales
pero cambia los contactos a 1.769. Contrastar la posición, el transporte
y el recorrido con la referencia. Verificar por ejecución que el ciclo
y los pasos proceden de Engine. Conservar la comprobación de identidad
de la malla y los contratos de los bancos anteriores.
