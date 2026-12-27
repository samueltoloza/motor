# Fase 30 · Revisión adversarial y refutación

Tres revisores ejecutaron casos independientes sobre la implementación.
Se repitieron los hallazgos en procesos locales antes y después de cada
corrección. Las inyecciones de fallo se hicieron con dobles del dispositivo
o del controlador. Los píxeles, el cambio de tamaño y la recuperación
tras captura inválida se comprobaron además en una ventana real.

## Ciclo del motor

| Reproductor | Antes de corregir | Repetición final |
| --- | --- | --- |
| Solicitar dos pasos y llamar a `step(tick=True)` desde el observador | 4 ticks, 2 muestras de aplicación y 4 de motor | La llamada recursiva falla. Al capturar el error se completan 2, 2 y 2 |
| Llamar a `close`, `run(1)` o `app.shutdown` desde el cargador PERF | GC desactivado tras el cierre y entre 29.923 y 29.925 objetos congelados | 3 errores controlados, GC activo y 0 objetos congelados |
| Llamar a `run(0)` desde la activación de un plugin | 111 llamadas de activación y error de recursión | Una llamada, rechazo inmediato y cierre |
| Solicitar apagado de la aplicación durante la actualización o la observación | 3 simulaciones incluso después de detener la aplicación | 1 simulación, 1 observación y cierre |
| Llamar a `close` desde la desactivación | 1 activación y 2 desactivaciones | 1 y 1 |
| Límite −1 e intervalo entero `10**400` | Un plugin llegó a activarse y el intervalo produjo `OverflowError` | Ambos casos producen `ValueError` con 0 activaciones |

El revisor del ciclo también recorrió 96 combinaciones de modo, política
de GC, GC previo, congelación previa y puntos de fallo sin reentrada.
Las 96 conservaron el estado original. La batería comprueba por separado
el contexto de plugin y la congelación ajena. Quien llama directamente a
`Engine.close()` durante un paso recibe un error. Para salir al terminar
la iteración se usa `app.request_stop()`.

## Superficie y RHI

- Al solicitar un backbuffer de un frame abandonado, el controlador
  recibió 1 adquisición y 0 presentaciones. La repetición final dio
  0 y 0. El frame antiguo tampoco puede cerrar el siguiente.
- Un fallo al crear la vista dejaba 1 adquisición sin presentar.
  Al fallar la presentación o el mapeo posterior se observaron
  2 intentos de presentación por adquisición y 4 bytes RGBA visibles
  pese a la excepción. Tras corregirlo, los tres casos registran
  1 adquisición, 1 intento de presentación y ninguna captura publicada.
- Una excepción al retirar profundidad tras pasar de 801 × 603 a
  312 × 410 dejaba el POST asociado a una textura destruida al volver al
  tamaño inicial. Se reprodujo con 0 avisos. Al invalidar la notificación
  tras el fallo se recibe 1 aviso antes del siguiente dibujo. También se
  prueba una excepción en la propia operación de reenlace.
- Dos peticiones de 5 × 2 y 8 × 1 sustituían la primera en silencio.
  La segunda ahora se rechaza y llega al dispositivo la región de 5 × 2.
- El control adicional del revisor cubrió 510 transiciones, 105
  suspensiones y 304 fallos de preparación recuperados. Contó 1.067
  texturas destruidas una vez. Este control distingue la preparación
  fallida de un fallo al retirar recursos ya sustituidos.

## Integración y medición

El revisor de integración contó 0, 1, 2 y 1.200 pasos reales al solicitar
esas longitudes. Inyectó fallos en inspección, preparación y arranque de
audio y actualización. Los 4 casos terminaron en STOPPED. Se repitió la
ruta completa y se instrumentaron las llamadas públicas en la batería.

El reloj sintético dio parejas en microsegundos A = [1, 10, 100] y
B = [2, 100, 200]. La razón de medianas daba 10. Al calcular primero
cada razón y tomar su mediana se obtiene 2. Este caso quedó convertido
en prueba y se repitió antes de las cinco rondas del [informe](fase30-informe.md).

Las pruebas de fallo no miden rendimiento. No se provocó una pérdida
física de dispositivo. El adaptador del servidor ejecutó las pruebas
funcionales por software. La [guía de PC](fase30-pc.md) cubre la GPU
física pendiente.
