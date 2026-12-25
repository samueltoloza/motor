# Fase 26 · Bloque 100 · Mando en el Valle del Arco

Propuesta sobre `6d67e7c`. La hoja de ruta anterior termina en el bloque 99.
El motor ya ofrece `Gamepad` y una fuente inyectable. La partida del valle
sólo consume el teclado. Llevar el mando al bucle real permite comprobar
juntos el reloj fijo, los controles y la suspensión ya implantados.

## Decisión propuesta al panel

Activar desde `--manual --mando` el primer puesto estándar de la plataforma.
Palanca izquierda analógica y cruceta para desplazarse, A para saltar,
Start para pausar o seguir e Y para reiniciar. Mantener el teclado, incluido
Escape. Muestrear el mando una vez por ciclo en primer plano tras atender
la salida. El teclado por defecto y el automático no deben abrir el mando.

La prioridad de movimiento es teclado, cruceta y palanca. Resolver cada
vector como unidad. Conservar los flancos breves de teclado y la zona
muerta radial del motor. Unir órdenes simultáneas antes del reloj. Al
activar o reconectar, exigir punto muerto y botones de juego sueltos
antes de aceptar órdenes. Suspender de forma segura si se pierde un
mando conectado. Debe poderse seguir con el teclado aun sin mando.
Al volver de otra ventana exigir la misma intención nueva que en T6–T8.
Distinguir las desconexiones de las pérdidas de foco en el informe.

## Criterios observables

- T10. Frente al teclado, equivalencia de la trayectoria con avance pleno
  por palanca o cruceta, salto único en una tanda y a través de un ciclo
  sin pasos, pausa y reinicio. Cubrir diagonal, intensidad intermedia,
  oposición y mezcla de dispositivos.
- T11. Evitar órdenes fantasma al conectar, perder el foco, reanudar
  y desconectar. Conservar cámara, balsa, física, contadores y prioridad
  de salida. Controlar salto pendiente y orden de liberación de botones.
- T12. Probar el bucle real con una fuente de mando controlada, con y sin
  ventana. Verificar el diagnóstico de foco y la ausencia de sondeos en
  modos ajenos. Registrar lo suficiente para identificar si el juego
  recibió mando durante la prueba. Incluir prueba reproducible en PC.
- T13. Comparar el coste de teclado y mando en serie, sin ventana, por
  parejas alternadas, con suelo, dispersión, perfil y control negativo
  que detecte una ruta que ignore el mando. Conservar T1–T9 y C18.

No se cambian la física ni los recursos visuales. El sondeo del mando sólo
puede observar pulsaciones presentes en una muestra. El servidor no
acredita el controlador físico ni la fluidez en la GPU del PC. El diseño
y la revisión pasan por panel, la implementación queda en una sola mano
y el commit se mantiene en local por petición del director.
