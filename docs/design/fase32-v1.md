# Fase 32 · El Valle como cliente de Engine

## Contrato propuesto antes de programar

El juego todavía conduce su propia ventana en jugar_valle. El ejemplo corto
ya usa Engine. Pasamos tanto la ruta determinista como la sesión interactiva
a Engine.run con un único GameClock. El anfitrión que ya abrió ventana,
entrada, dispositivo y LevelSurface (subclase de RenderSurface) puede
prestárselos al motor. Conserva su propiedad, incluso si algo falla. Las
capturas aisladas de bancos conservan su API. La partida normal entrega las
matrices de cámara y móviles a una RenderFeature dentro de la secuencia del
motor, con la misma escala, profundidad, encuadre y color de fondo.

Un muestreo de controles por iteración después del bombeo. Permitir en contexto
inyectar el intervalo medido, cancelar antes del presupuesto y omitir el dibujo
en segundo plano. El reloj confirma cada paso una sola vez. La sesión conserva
su API autónoma para reproducción y compara ambas rutas con los mismos datos.
Compartir salto pendiente, pausa, pérdida de foco, paso único, marcas, muerte,
fin a mitad de tanda y cambio de escala al final del intervalo anterior.
Capturar el estado anterior al último paso y invalidar historia tras cortes.
El diagnóstico debe distinguir CPU activa de espera de envío al driver.

## Criterios de refutación

- 585 pasos hasta la victoria, los siete hitos en orden, coincidencia de estado
  con la referencia, audio del ejemplo sin underruns. Cero doble avance incluso
  en tandas de ocho, sin pasos al cerrar, un cierre por propietario.
- Probar en ventana escala nativa y reducida y los casos de suspensión,
  interrupción, interpolación, mando simulado y registros existentes. Separar
  p50/p99 de espera y CPU. Medir CPU en proceso headless con pares alternos y
  control nulo. CI local completo con hardware.
- Un comando reproducible de PC archiva datos de F25 en frío, F29, F30 y F31,
  adaptador, mando y F32. El director autoriza continuar sin el acta física
  en el servidor. No confundir adaptador de software con aceptación de PC.
